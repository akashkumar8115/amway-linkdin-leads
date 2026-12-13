"""Phase 5: campaign-scoped manual outreach workflows.

This module stores workflow preferences and message drafts. It deliberately
contains no LinkedIn client, browser automation, or send-message endpoint.
Every external action remains manual and user-controlled.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.storage import connect, get_record

router = APIRouter(prefix="/api/v1", tags=["manual-outreach"])

WORKFLOW_DEFAULTS = {
    "connection_requests": True,
    "existing_connections": True,
    "accepted_connection_openers": True,
    "replies_followups": True,
}
WORKFLOW_LABELS = {
    "connection_requests": "Connection requests",
    "existing_connections": "Existing connections",
    "accepted_connection_openers": "Newly accepted connections",
    "replies_followups": "Replies and follow-ups",
}
DRAFT_TYPES = set(WORKFLOW_DEFAULTS)


def _ensure_tables() -> None:
    with connect() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS campaign_outreach_settings (
          campaign_id TEXT PRIMARY KEY REFERENCES campaigns(id) ON DELETE CASCADE,
          workflows_json TEXT NOT NULL,
          approval_mode TEXT NOT NULL DEFAULT 'every',
          updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS outreach_drafts (
          id TEXT PRIMARY KEY,
          campaign_id TEXT NOT NULL REFERENCES campaigns(id) ON DELETE CASCADE,
          contact_id TEXT NOT NULL REFERENCES contacts(id) ON DELETE CASCADE,
          workflow TEXT NOT NULL,
          body TEXT NOT NULL,
          status TEXT NOT NULL DEFAULT 'pending_approval',
          approved_at TEXT,
          manually_completed_at TEXT,
          created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
          updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS idx_outreach_drafts_campaign
          ON outreach_drafts(campaign_id, status, created_at);
        """)


@router.on_event("startup")
def initialize_outreach_storage() -> None:
    _ensure_tables()

# Create the auxiliary tables at import time as well; the main app uses a lifespan hook.
_ensure_tables()


def _campaign(campaign_id: str) -> dict[str, Any]:
    campaign = get_record("campaigns", campaign_id)
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")
    return campaign


def _settings(campaign_id: str) -> dict[str, Any]:
    with connect() as db:
        row = db.execute(
            "SELECT workflows_json, approval_mode, updated_at FROM campaign_outreach_settings WHERE campaign_id=?",
            (campaign_id,),
        ).fetchone()
    workflows = dict(WORKFLOW_DEFAULTS)
    if row:
        workflows.update(json.loads(row["workflows_json"]))
    return {"campaign_id": campaign_id, "workflows": workflows,
            "approval_mode": row["approval_mode"] if row else "every",
            "updated_at": row["updated_at"] if row else None}


@router.get("/campaigns/{campaign_id}/outreach-settings")
def get_outreach_settings(campaign_id: str) -> dict[str, Any]:
    _campaign(campaign_id)
    return _settings(campaign_id)


class OutreachSettingsUpdate(BaseModel):
    workflows: dict[str, bool]
    approval_mode: str = "every"


@router.put("/campaigns/{campaign_id}/outreach-settings")
def put_outreach_settings(campaign_id: str, payload: OutreachSettingsUpdate) -> dict[str, Any]:
    _campaign(campaign_id)
    if payload.approval_mode != "every":
        raise HTTPException(status_code=422, detail="Phase 5 supports approval_mode='every' only.")
    if set(payload.workflows) != DRAFT_TYPES:
        raise HTTPException(status_code=422, detail="Provide all four workflow flags.")
    with connect() as db:
        db.execute("""
          INSERT INTO campaign_outreach_settings(campaign_id, workflows_json, approval_mode)
          VALUES(?, ?, 'every')
          ON CONFLICT(campaign_id) DO UPDATE SET
            workflows_json=excluded.workflows_json, approval_mode='every',
            updated_at=CURRENT_TIMESTAMP
        """, (campaign_id, json.dumps(payload.workflows)))
    return _settings(campaign_id)


class OutreachDraftCreate(BaseModel):
    contact_id: str
    workflow: str
    body: str = Field(min_length=1, max_length=5000)


@router.get("/campaigns/{campaign_id}/outreach-drafts")
def list_outreach_drafts(campaign_id: str, workflow: str | None = None,
                         status: str | None = None) -> list[dict[str, Any]]:
    _campaign(campaign_id)
    query = "SELECT * FROM outreach_drafts WHERE campaign_id=?"
    params: list[Any] = [campaign_id]
    if workflow:
        if workflow not in DRAFT_TYPES:
            raise HTTPException(status_code=422, detail="Unsupported workflow.")
        query += " AND workflow=?"; params.append(workflow)
    if status:
        query += " AND status=?"; params.append(status)
    query += " ORDER BY created_at DESC"
    with connect() as db:
        return [dict(row) for row in db.execute(query, params).fetchall()]


@router.post("/campaigns/{campaign_id}/outreach-drafts", status_code=201)
def create_outreach_draft(campaign_id: str, payload: OutreachDraftCreate) -> dict[str, Any]:
    campaign = _campaign(campaign_id)
    if payload.workflow not in DRAFT_TYPES:
        raise HTTPException(status_code=422, detail="Unsupported workflow.")
    settings = _settings(campaign_id)
    if not settings["workflows"].get(payload.workflow, False):
        raise HTTPException(status_code=409, detail="This campaign workflow is disabled.")
    contact = get_record("contacts", payload.contact_id)
    if not contact:
        raise HTTPException(status_code=404, detail="Contact not found.")
    if contact["workspace_id"] != campaign["workspace_id"]:
        raise HTTPException(status_code=400, detail="Contact belongs to another workspace.")
    if contact.get("campaign_id") not in (None, campaign_id):
        raise HTTPException(status_code=400, detail="Contact belongs to another campaign.")
    draft_id = str(uuid4())
    with connect() as db:
        db.execute("""
          INSERT INTO outreach_drafts(id, campaign_id, contact_id, workflow, body, status)
          VALUES(?, ?, ?, ?, ?, 'pending_approval')
        """, (draft_id, campaign_id, payload.contact_id, payload.workflow, payload.body.strip()))
        row = db.execute("SELECT * FROM outreach_drafts WHERE id=?", (draft_id,)).fetchone()
    return dict(row)


@router.post("/outreach-drafts/{draft_id}/approve")
def approve_outreach_draft(draft_id: str) -> dict[str, Any]:
    with connect() as db:
        row = db.execute("SELECT * FROM outreach_drafts WHERE id=?", (draft_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Draft not found.")
        if row["status"] != "pending_approval":
            raise HTTPException(status_code=409, detail="Only pending drafts can be approved.")
        db.execute("""
          UPDATE outreach_drafts SET status='approved', approved_at=?, updated_at=CURRENT_TIMESTAMP
          WHERE id=?
        """, (datetime.now(timezone.utc).isoformat(), draft_id))
        updated = db.execute("SELECT * FROM outreach_drafts WHERE id=?", (draft_id,)).fetchone()
    return dict(updated)


@router.post("/outreach-drafts/{draft_id}/record-manual-action")
def record_manual_action(draft_id: str) -> dict[str, Any]:
    """Record that the user completed the LinkedIn action outside this app."""
    with connect() as db:
        row = db.execute("SELECT * FROM outreach_drafts WHERE id=?", (draft_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Draft not found.")
        if row["status"] != "approved":
            raise HTTPException(status_code=409, detail="Approve the draft before recording a manual action.")
        db.execute("""
          UPDATE outreach_drafts SET status='completed_manually',
            manually_completed_at=?, updated_at=CURRENT_TIMESTAMP WHERE id=?
        """, (datetime.now(timezone.utc).isoformat(), draft_id))
        updated = db.execute("SELECT * FROM outreach_drafts WHERE id=?", (draft_id,)).fetchone()
    return dict(updated)


@router.post("/outreach-drafts/{draft_id}/dismiss")
def dismiss_outreach_draft(draft_id: str) -> dict[str, Any]:
    with connect() as db:
        row = db.execute("SELECT * FROM outreach_drafts WHERE id=?", (draft_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Draft not found.")
        if row["status"] not in {"pending_approval", "approved"}:
            raise HTTPException(status_code=409, detail="This draft can no longer be dismissed.")
        db.execute("UPDATE outreach_drafts SET status='dismissed', updated_at=CURRENT_TIMESTAMP WHERE id=?",
                   (draft_id,))
        updated = db.execute("SELECT * FROM outreach_drafts WHERE id=?", (draft_id,)).fetchone()
    return dict(updated)
