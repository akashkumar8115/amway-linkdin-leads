"""Local-first control API for the Personal Network Platform.

This API manages configuration and local records only. Browser automation and
external LinkedIn actions are deliberately not exposed as automatic send APIs.
Run on loopback during local development.
"""
from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from app.storage import initialize_database, list_records, create_record, get_record, update_record, delete_record
from app.api.router import api_router
from app.core.request_logging import RequestLoggingMiddleware

APP_NAME = "Personal Network Platform API"


class WorkspaceCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=1000)


class AccountCreate(BaseModel):
    workspace_id: str
    label: str = Field(min_length=1, max_length=100)
    platform: str = "linkedin"
    profile_identifier: str = ""
    status: str = "not_connected"


class QualificationRuleCreate(BaseModel):
    campaign_id: str
    field: str = Field(min_length=1, max_length=80)
    operator: str = Field(min_length=1, max_length=30)
    value: Any = None
    is_required: bool = False
    weight: int = Field(default=1, ge=1, le=100)
    is_enabled: bool = True


class QualificationRuleUpdate(BaseModel):
    field: str | None = Field(default=None, min_length=1, max_length=80)
    operator: str | None = Field(default=None, min_length=1, max_length=30)
    value: Any = None
    is_required: bool | None = None
    weight: int | None = Field(default=None, ge=1, le=100)
    is_enabled: bool | None = None


class CampaignCreate(BaseModel):
    workspace_id: str
    account_id: str | None = None
    name: str = Field(min_length=1, max_length=120)
    objective: str = "professional_networking"
    daily_review_target: int = Field(default=12, ge=1, le=500)
    configuration: dict[str, Any] = Field(default_factory=dict)


@asynccontextmanager
async def lifespan(_: FastAPI):
    initialize_database()
    yield


app = FastAPI(title=APP_NAME, version="0.1.0", lifespan=lifespan)
app.add_middleware(RequestLoggingMiddleware)
origins = [item.strip() for item in os.getenv(
    "PLATFORM_CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000"
).split(",") if item.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": APP_NAME, "version": "0.1.0"}


@api_router.get("/system/status")
def system_status() -> dict[str, Any]:
    return {
        "api": "online",
        "storage": "local_sqlite",
        "agent": "not_registered",
        "external_actions": "manual_user_controlled",
    }


@api_router.get("/workspaces")
def workspaces() -> list[dict[str, Any]]:
    return list_records("workspaces")


@api_router.post("/workspaces", status_code=201)
def add_workspace(payload: WorkspaceCreate) -> dict[str, Any]:
    return create_record("workspaces", {
        "id": str(uuid4()), "name": payload.name.strip(),
        "description": payload.description, "status": "active",
    })


@api_router.get("/workspaces/{workspace_id}")
def workspace_detail(workspace_id: str) -> dict[str, Any]:
    record = get_record("workspaces", workspace_id)
    if not record:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return record


@api_router.get("/accounts")
def accounts(workspace_id: str | None = None) -> list[dict[str, Any]]:
    return list_records("accounts", workspace_id=workspace_id)


@api_router.post("/accounts", status_code=201)
def add_account(payload: AccountCreate) -> dict[str, Any]:
    if not get_record("workspaces", payload.workspace_id):
        raise HTTPException(status_code=404, detail="Workspace not found")
    return create_record("accounts", {
        "id": str(uuid4()), **payload.model_dump(),
    })


@api_router.get("/campaigns")
def campaigns(workspace_id: str | None = None) -> list[dict[str, Any]]:
    return list_records("campaigns", workspace_id=workspace_id)


@api_router.post("/campaigns", status_code=201)
def add_campaign(payload: CampaignCreate) -> dict[str, Any]:
    if not get_record("workspaces", payload.workspace_id):
        raise HTTPException(status_code=404, detail="Workspace not found")
    if payload.account_id:
        account = get_record("accounts", payload.account_id)
        if not account:
            raise HTTPException(status_code=404, detail="Account not found")
        if account["workspace_id"] != payload.workspace_id:
            raise HTTPException(status_code=400, detail="Account belongs to a different workspace")
    return create_record("campaigns", {
        "id": str(uuid4()), "workspace_id": payload.workspace_id,
        "account_id": payload.account_id, "name": payload.name.strip(),
        "objective": payload.objective,
        "daily_review_target": payload.daily_review_target,
        "configuration": payload.configuration, "status": "draft",
    })


@api_router.patch("/workspaces/{workspace_id}")
def patch_workspace(workspace_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    allowed = {"name", "description", "status"}
    updates = {key: value for key, value in payload.items() if key in allowed}
    if not updates:
        raise HTTPException(status_code=400, detail="No supported fields supplied")
    record = update_record("workspaces", workspace_id, updates)
    if not record:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return record


@api_router.patch("/accounts/{account_id}")
def patch_account(account_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    allowed = {"label", "platform", "profile_identifier", "status"}
    updates = {key: value for key, value in payload.items() if key in allowed}
    if not updates:
        raise HTTPException(status_code=400, detail="No supported fields supplied")
    record = update_record("accounts", account_id, updates)
    if not record:
        raise HTTPException(status_code=404, detail="Account not found")
    return record


@api_router.get("/campaigns/{campaign_id}/qualification-rules")
def qualification_rules(campaign_id: str) -> list[dict[str, Any]]:
    if not get_record("campaigns", campaign_id):
        raise HTTPException(status_code=404, detail="Campaign not found")
    return list_records("qualification_rules", campaign_id=campaign_id)


@api_router.post("/qualification-rules", status_code=201)
def add_qualification_rule(payload: QualificationRuleCreate) -> dict[str, Any]:
    if not get_record("campaigns", payload.campaign_id):
        raise HTTPException(status_code=404, detail="Campaign not found")
    allowed = {"equals", "not_equals", "contains", "not_contains", "greater_than",
               "greater_than_or_equal", "less_than", "less_than_or_equal",
               "is_set", "is_not_set", "in"}
    if payload.operator not in allowed:
        raise HTTPException(status_code=422, detail="Unsupported rule operator")
    return create_record("qualification_rules", {
        "id": str(uuid4()), **payload.model_dump(),
    })


@api_router.patch("/qualification-rules/{rule_id}")
def patch_qualification_rule(rule_id: str, payload: QualificationRuleUpdate) -> dict[str, Any]:
    existing = get_record("qualification_rules", rule_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Qualification rule not found")
    updates = payload.model_dump(exclude_unset=True)
    allowed = {"equals", "not_equals", "contains", "not_contains", "greater_than",
               "greater_than_or_equal", "less_than", "less_than_or_equal",
               "is_set", "is_not_set", "in"}
    if "operator" in updates and updates["operator"] not in allowed:
        raise HTTPException(status_code=422, detail="Unsupported rule operator")
    return update_record("qualification_rules", rule_id, updates) or existing


@api_router.delete("/qualification-rules/{rule_id}", status_code=204)
def remove_qualification_rule(rule_id: str) -> None:
    if not delete_record("qualification_rules", rule_id):
        raise HTTPException(status_code=404, detail="Qualification rule not found")


# Phase 3 — workspace-scoped local CRM
from datetime import datetime
from urllib.parse import urlsplit, urlunsplit
from app.storage import find_contact_by_profile

class ContactCreate(BaseModel):
    workspace_id: str
    campaign_id: str | None = None
    full_name: str = Field(min_length=1, max_length=160)
    profile_url: str = Field(default="", max_length=500)
    company: str = Field(default="", max_length=160)
    current_role: str = Field(default="", max_length=160)
    experience_months: int | None = Field(default=None, ge=0, le=1200)
    industry: str = Field(default="", max_length=120)
    location: str = Field(default="", max_length=160)
    qualification_status: str = "needs_review"
    stage: str = "new"
    connection_status: str = "not_sent"
    accepted_at: str | None = None
    next_action: str = Field(default="", max_length=300)
    follow_up_at: str | None = None
    source: str = Field(default="manual", max_length=80)
    notes: str = Field(default="", max_length=5000)
    profile_data: dict[str, Any] = Field(default_factory=dict)

class ContactUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=160)
    profile_url: str | None = Field(default=None, max_length=500)
    company: str | None = None
    current_role: str | None = None
    experience_months: int | None = Field(default=None, ge=0, le=1200)
    industry: str | None = None
    location: str | None = None
    qualification_status: str | None = None
    stage: str | None = None
    connection_status: str | None = None
    accepted_at: str | None = None
    next_action: str | None = None
    follow_up_at: str | None = None
    notes: str | None = None
    profile_data: dict[str, Any] | None = None

def normalize_profile_url(value: str) -> str:
    if not value.strip(): return ""
    parsed=urlsplit(value.strip())
    host=(parsed.netloc or "").lower().removeprefix("www.")
    path=parsed.path.rstrip("/").lower()
    return urlunsplit(("https",host,path,"","")) if host else value.strip().lower()

def evaluate_contact(contact: dict[str, Any], rules: list[dict[str, Any]]) -> dict[str, Any]:
    profile={**contact.get("profile_data",{}), **{k:contact.get(k) for k in ("full_name","company","current_role","experience_months","industry","location")}}
    score=0; max_score=0; failed_required=False; missing_required=False; matched=[]
    for rule in rules:
        if not rule["is_enabled"]: continue
        field=rule["field"]; actual=profile.get(field); expected=rule.get("value"); op=rule["operator"]
        if op in {"is_set","is_not_set"}:
            present=actual is not None and actual != "" and actual != []
            passed=present if op=="is_set" else not present
        elif actual is None or actual == "":
            passed=None
        else:
            try:
                if op=="equals": passed=str(actual).casefold()==str(expected).casefold()
                elif op=="not_equals": passed=str(actual).casefold()!=str(expected).casefold()
                elif op=="contains": passed=str(expected).casefold() in str(actual).casefold()
                elif op=="not_contains": passed=str(expected).casefold() not in str(actual).casefold()
                elif op=="greater_than": passed=float(actual)>float(expected)
                elif op=="greater_than_or_equal": passed=float(actual)>=float(expected)
                elif op=="less_than": passed=float(actual)<float(expected)
                elif op=="less_than_or_equal": passed=float(actual)<=float(expected)
                elif op=="in": passed=str(actual).casefold() in {str(x).casefold() for x in (expected if isinstance(expected,list) else [expected])}
                else: passed=False
            except (TypeError,ValueError): passed=False
        if rule["is_required"] and passed is None: missing_required=True
        elif rule["is_required"] and passed is False: failed_required=True
        if passed is True and not rule["is_required"]: score += int(rule["weight"])
        if not rule["is_required"]: max_score += int(rule["weight"])
        matched.append({"rule_id":rule["id"],"field":field,"passed":passed})
    status="rejected" if failed_required else ("needs_review" if missing_required else ("qualified" if not rules or not any(r["is_required"] and not r["is_enabled"] for r in rules) else "qualified"))
    return {"qualification_status":status,"qualification_score":round(score/max_score*100) if max_score else (100 if status=="qualified" else 0),"rule_results":matched}

@api_router.get("/contacts")
def contacts(workspace_id: str, campaign_id: str | None = None, qualification_status: str | None = None,
             stage: str | None = None, connection_status: str | None = None,
             accepted_from: str | None = None, accepted_to: str | None = None,
             follow_up_from: str | None = None, follow_up_to: str | None = None,
             search: str | None = None) -> list[dict[str, Any]]:
    if not get_record("workspaces",workspace_id): raise HTTPException(status_code=404,detail="Workspace not found")
    return list_records("contacts",workspace_id=workspace_id,campaign_id=campaign_id,
        qualification_status=qualification_status,stage=stage,connection_status=connection_status,
        accepted_from=accepted_from,accepted_to=accepted_to,follow_up_from=follow_up_from,
        follow_up_to=follow_up_to,search=search)

@api_router.post("/contacts",status_code=201)
def add_contact(payload: ContactCreate) -> dict[str, Any]:
    if not get_record("workspaces",payload.workspace_id): raise HTTPException(status_code=404,detail="Workspace not found")
    if payload.campaign_id:
        campaign=get_record("campaigns",payload.campaign_id)
        if not campaign: raise HTTPException(status_code=404,detail="Campaign not found")
        if campaign["workspace_id"] != payload.workspace_id: raise HTTPException(status_code=400,detail="Campaign belongs to a different workspace")
    normalized=normalize_profile_url(payload.profile_url)
    duplicate=find_contact_by_profile(payload.workspace_id,normalized)
    if duplicate: return {**duplicate,"duplicate":True}
    record={"id":str(uuid4()),**payload.model_dump(),"normalized_profile_url":normalized}
    if payload.campaign_id:
        result=evaluate_contact(record,list_records("qualification_rules",campaign_id=payload.campaign_id))
        record.update({k:result[k] for k in ("qualification_status","qualification_score")})
    created=create_record("contacts",record)
    return {**created,"duplicate":False}

@api_router.get("/contacts/{contact_id}")
def contact_detail(contact_id: str) -> dict[str, Any]:
    record=get_record("contacts",contact_id)
    if not record: raise HTTPException(status_code=404,detail="Contact not found")
    return record

@api_router.patch("/contacts/{contact_id}")
def patch_contact(contact_id: str,payload: ContactUpdate) -> dict[str, Any]:
    existing=get_record("contacts",contact_id)
    if not existing: raise HTTPException(status_code=404,detail="Contact not found")
    updates=payload.model_dump(exclude_unset=True)
    if "profile_url" in updates: updates["normalized_profile_url"]=normalize_profile_url(updates["profile_url"])
    updated=update_record("contacts",contact_id,updates)
    if updated and updated.get("campaign_id"):
        result=evaluate_contact(updated,list_records("qualification_rules",campaign_id=updated["campaign_id"]))
        updated=update_record("contacts",contact_id,{k:result[k] for k in ("qualification_status","qualification_score")})
    return updated or existing

@api_router.post("/contacts/{contact_id}/recalculate")
def recalculate_contact(contact_id: str) -> dict[str, Any]:
    contact=get_record("contacts",contact_id)
    if not contact: raise HTTPException(status_code=404,detail="Contact not found")
    if not contact.get("campaign_id"): raise HTTPException(status_code=400,detail="Contact has no campaign")
    result=evaluate_contact(contact,list_records("qualification_rules",campaign_id=contact["campaign_id"]))
    return update_record("contacts",contact_id,{k:result[k] for k in ("qualification_status","qualification_score")}) or contact


# Phase 4 — local Excel workbook import/export.
import io
from fastapi import File, Form, UploadFile
from fastapi.responses import StreamingResponse
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

WORKBOOK_HEADERS = {
    "full_name": ("name", "full name", "contact name", "person", "lead name"),
    "profile_url": ("linkedin url", "linkedin profile", "profile url", "linkedin"),
    "company": ("company", "organization", "organisation", "current company"),
    "current_role": ("current role", "role", "designation", "job title", "title"),
    "experience_months": ("experience months", "experience (months)", "total experience months"),
    "industry": ("industry", "sector"),
    "location": ("location", "city", "region"),
    "stage": ("stage", "status", "lead status"),
    "connection_status": ("connection status", "connection"),
    "accepted_at": ("accepted at", "accepted date", "connection accepted date"),
    "follow_up_at": ("follow up", "follow-up date", "follow up date", "next follow up"),
    "next_action": ("next action", "action", "follow up action"),
    "notes": ("notes", "remarks", "description"),
}

def _header_key(value: Any) -> str:
    return " ".join(str(value or "").strip().lower().replace("_"," ").replace("-"," ").split())

def _sheet_records(sheet) -> tuple[list[Any], list[dict[str, Any]]]:
    headers=[cell.value for cell in sheet[1]]
    lookup={}
    for field,aliases in WORKBOOK_HEADERS.items():
        for idx,header in enumerate(headers):
            if _header_key(header) in aliases:
                lookup[field]=idx
                break
    if "full_name" not in lookup:
        raise HTTPException(status_code=422,detail="Selected sheet needs a Name or Full Name column.")
    rows=[]
    for row_number,values in enumerate(sheet.iter_rows(min_row=2,values_only=True),start=2):
        if not any(value is not None and str(value).strip() for value in values): continue
        item={"_row_number":row_number}
        for field,index in lookup.items():
            value=values[index] if index < len(values) else None
            if value is not None:
                if field=="experience_months":
                    try: value=int(float(value))
                    except (ValueError,TypeError): value=None
                elif field in {"accepted_at","follow_up_at"} and hasattr(value,"date"):
                    value=value.date().isoformat()
                else: value=str(value).strip()
            item[field]=value
        rows.append(item)
    return headers,rows

def _workbook_from_upload(contents: bytes):
    try: return load_workbook(io.BytesIO(contents))
    except Exception as exc: raise HTTPException(status_code=422,detail=f"Could not read .xlsx workbook: {exc}")

@api_router.post("/workbooks/preview")
async def preview_workbook(workspace_id: str = Form(...), sheet_name: str = Form(...),
                           file: UploadFile = File(...)) -> dict[str, Any]:
    if not get_record("workspaces",workspace_id): raise HTTPException(status_code=404,detail="Workspace not found")
    if not (file.filename or "").lower().endswith(".xlsx"): raise HTTPException(status_code=415,detail="Upload an .xlsx workbook.")
    contents=await file.read()
    if len(contents)>15*1024*1024: raise HTTPException(status_code=413,detail="Workbook must be 15 MB or smaller.")
    workbook=_workbook_from_upload(contents)
    if sheet_name not in workbook.sheetnames: raise HTTPException(status_code=404,detail="Selected worksheet not found.")
    headers,rows=_sheet_records(workbook[sheet_name])
    existing_urls={item["normalized_profile_url"] for item in list_records("contacts",workspace_id=workspace_id) if item.get("normalized_profile_url")}
    duplicate_count=0
    for item in rows:
        normalized=normalize_profile_url(item.get("profile_url") or "")
        item["duplicate_in_crm"]=bool(normalized and normalized in existing_urls)
        duplicate_count += int(item["duplicate_in_crm"])
    return {"sheet_name":sheet_name,"headers":headers,"total_rows":len(rows),
            "duplicate_rows":duplicate_count,"new_rows":len(rows)-duplicate_count,"preview":rows[:25]}

@api_router.post("/workbooks/import")
async def import_workbook(workspace_id: str = Form(...), sheet_name: str = Form(...),
                          campaign_id: str | None = Form(default=None), file: UploadFile = File(...)) -> dict[str, Any]:
    if not get_record("workspaces",workspace_id): raise HTTPException(status_code=404,detail="Workspace not found")
    if campaign_id:
        campaign=get_record("campaigns",campaign_id)
        if not campaign: raise HTTPException(status_code=404,detail="Campaign not found")
        if campaign["workspace_id"] != workspace_id: raise HTTPException(status_code=400,detail="Campaign belongs to a different workspace")
    if not (file.filename or "").lower().endswith(".xlsx"): raise HTTPException(status_code=415,detail="Upload an .xlsx workbook.")
    contents=await file.read()
    if len(contents)>15*1024*1024: raise HTTPException(status_code=413,detail="Workbook must be 15 MB or smaller.")
    workbook=_workbook_from_upload(contents)
    if sheet_name not in workbook.sheetnames: raise HTTPException(status_code=404,detail="Selected worksheet not found.")
    _,rows=_sheet_records(workbook[sheet_name])
    imported=updated=skipped=0
    for item in rows:
        item.pop("_row_number",None)
        full_name=item.pop("full_name",None)
        if not full_name: skipped+=1; continue
        profile_url=item.get("profile_url") or ""
        normalized=normalize_profile_url(profile_url)
        existing=find_contact_by_profile(workspace_id,normalized) if normalized else None
        data={k:v for k,v in item.items() if v is not None}
        data.update({"full_name":full_name,"workspace_id":workspace_id,"source":"excel_import"})
        if campaign_id: data["campaign_id"]=campaign_id
        if existing:
            # Import only fills empty fields; manually reviewed values are not overwritten.
            safe_updates={k:v for k,v in data.items() if k not in {"workspace_id","campaign_id","source","full_name"} and not existing.get(k)}
            if safe_updates: update_record("contacts",existing["id"],safe_updates)
            updated+=1
            continue
        data["id"]=str(uuid4()); data["normalized_profile_url"]=normalized
        data.setdefault("qualification_status","needs_review")
        data.setdefault("stage","new"); data.setdefault("connection_status","not_sent")
        data.setdefault("profile_data",{})
        if campaign_id:
            result=evaluate_contact(data,list_records("qualification_rules",campaign_id=campaign_id))
            data.update({k:result[k] for k in ("qualification_status","qualification_score")})
        try: create_record("contacts",data); imported+=1
        except Exception: skipped+=1
    return {"sheet_name":sheet_name,"imported":imported,"matched_existing":updated,"skipped":skipped,
            "note":"Only the selected worksheet was read. Other workbook tabs were not modified."}

@api_router.post("/workbooks/export")
async def export_workbook(workspace_id: str = Form(...), sheet_name: str = Form(...),
                          file: UploadFile = File(...)) -> StreamingResponse:
    if not get_record("workspaces",workspace_id): raise HTTPException(status_code=404,detail="Workspace not found")
    if not (file.filename or "").lower().endswith(".xlsx"): raise HTTPException(status_code=415,detail="Upload an .xlsx template workbook.")
    contents=await file.read()
    if len(contents)>15*1024*1024: raise HTTPException(status_code=413,detail="Workbook must be 15 MB or smaller.")
    workbook=_workbook_from_upload(contents)
    if sheet_name not in workbook.sheetnames: raise HTTPException(status_code=404,detail="Selected worksheet not found.")
    sheet=workbook[sheet_name]
    headers=[cell.value for cell in sheet[1]]
    normalized_headers=[_header_key(h) for h in headers]
    field_indexes={}
    for field,aliases in WORKBOOK_HEADERS.items():
        for idx,header in enumerate(normalized_headers):
            if header in aliases: field_indexes[field]=idx; break
    if "full_name" not in field_indexes:
        raise HTTPException(status_code=422,detail="Selected sheet needs a Name or Full Name column.")
    # Clear data rows only; retain the sheet, its headers, other tabs and workbook formatting.
    if sheet.max_row>1: sheet.delete_rows(2,sheet.max_row-1)
    contacts=list_records("contacts",workspace_id=workspace_id)
    for contact in contacts:
        row=[None]*len(headers)
        for field,index in field_indexes.items():
            value=contact.get(field)
            if value is not None: row[index]=value
        sheet.append(row)
    output=io.BytesIO(); workbook.save(output); output.seek(0)
    safe_name="network_contacts_export.xlsx"
    return StreamingResponse(output,media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition":f'attachment; filename="{safe_name}"'})


# Phase 5 — separate campaign workflows; all LinkedIn actions remain manual.
from app.outreach import router as outreach_router
api_router.include_router(outreach_router)

# One versioned entrypoint for all application APIs.
app.include_router(api_router)
