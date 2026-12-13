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
origins = [item.strip() for item in os.getenv(
    "PLATFORM_CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000"
).split(",") if item.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": APP_NAME, "version": "0.1.0"}


@app.get("/api/v1/system/status")
def system_status() -> dict[str, Any]:
    return {
        "api": "online",
        "storage": "local_sqlite",
        "agent": "not_registered",
        "external_actions": "manual_user_controlled",
    }


@app.get("/api/v1/workspaces")
def workspaces() -> list[dict[str, Any]]:
    return list_records("workspaces")


@app.post("/api/v1/workspaces", status_code=201)
def add_workspace(payload: WorkspaceCreate) -> dict[str, Any]:
    return create_record("workspaces", {
        "id": str(uuid4()), "name": payload.name.strip(),
        "description": payload.description, "status": "active",
    })


@app.get("/api/v1/workspaces/{workspace_id}")
def workspace_detail(workspace_id: str) -> dict[str, Any]:
    record = get_record("workspaces", workspace_id)
    if not record:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return record


@app.get("/api/v1/accounts")
def accounts(workspace_id: str | None = None) -> list[dict[str, Any]]:
    return list_records("accounts", workspace_id=workspace_id)


@app.post("/api/v1/accounts", status_code=201)
def add_account(payload: AccountCreate) -> dict[str, Any]:
    if not get_record("workspaces", payload.workspace_id):
        raise HTTPException(status_code=404, detail="Workspace not found")
    return create_record("accounts", {
        "id": str(uuid4()), **payload.model_dump(),
    })


@app.get("/api/v1/campaigns")
def campaigns(workspace_id: str | None = None) -> list[dict[str, Any]]:
    return list_records("campaigns", workspace_id=workspace_id)


@app.post("/api/v1/campaigns", status_code=201)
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


@app.patch("/api/v1/workspaces/{workspace_id}")
def patch_workspace(workspace_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    allowed = {"name", "description", "status"}
    updates = {key: value for key, value in payload.items() if key in allowed}
    if not updates:
        raise HTTPException(status_code=400, detail="No supported fields supplied")
    record = update_record("workspaces", workspace_id, updates)
    if not record:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return record


@app.patch("/api/v1/accounts/{account_id}")
def patch_account(account_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    allowed = {"label", "platform", "profile_identifier", "status"}
    updates = {key: value for key, value in payload.items() if key in allowed}
    if not updates:
        raise HTTPException(status_code=400, detail="No supported fields supplied")
    record = update_record("accounts", account_id, updates)
    if not record:
        raise HTTPException(status_code=404, detail="Account not found")
    return record


@app.get("/api/v1/campaigns/{campaign_id}/qualification-rules")
def qualification_rules(campaign_id: str) -> list[dict[str, Any]]:
    if not get_record("campaigns", campaign_id):
        raise HTTPException(status_code=404, detail="Campaign not found")
    return list_records("qualification_rules", campaign_id=campaign_id)


@app.post("/api/v1/qualification-rules", status_code=201)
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


@app.patch("/api/v1/qualification-rules/{rule_id}")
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


@app.delete("/api/v1/qualification-rules/{rule_id}", status_code=204)
def remove_qualification_rule(rule_id: str) -> None:
    if not delete_record("qualification_rules", rule_id):
        raise HTTPException(status_code=404, detail="Qualification rule not found")
