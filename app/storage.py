"""SQLite persistence for the local-first platform."""
from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / "data" / "platform.sqlite3"
TABLES = {"workspaces", "accounts", "campaigns", "qualification_rules"}


def database_path() -> Path:
    configured = os.getenv("PLATFORM_DATABASE_PATH", "").strip()
    path = Path(configured).expanduser() if configured else DEFAULT_DB
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def connect() -> sqlite3.Connection:
    connection = sqlite3.connect(database_path(), timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA journal_mode = WAL")
    return connection


def initialize_database() -> None:
    with connect() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS workspaces (
            id TEXT PRIMARY KEY, name TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS accounts (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            label TEXT NOT NULL, platform TEXT NOT NULL DEFAULT 'linkedin',
            profile_identifier TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'not_connected',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS campaigns (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            account_id TEXT REFERENCES accounts(id) ON DELETE SET NULL,
            name TEXT NOT NULL, objective TEXT NOT NULL,
            daily_review_target INTEGER NOT NULL DEFAULT 12,
            configuration_json TEXT NOT NULL DEFAULT '{}',
            status TEXT NOT NULL DEFAULT 'draft',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS qualification_rules (
            id TEXT PRIMARY KEY,
            campaign_id TEXT NOT NULL REFERENCES campaigns(id) ON DELETE CASCADE,
            field TEXT NOT NULL, operator TEXT NOT NULL,
            value_json TEXT NOT NULL DEFAULT 'null',
            is_required INTEGER NOT NULL DEFAULT 0,
            weight INTEGER NOT NULL DEFAULT 1,
            is_enabled INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS idx_accounts_workspace ON accounts(workspace_id);
        CREATE INDEX IF NOT EXISTS idx_campaigns_workspace ON campaigns(workspace_id);
        CREATE INDEX IF NOT EXISTS idx_rules_campaign ON qualification_rules(campaign_id);
        """)


def _decode(row: sqlite3.Row) -> dict[str, Any]:
    result = dict(row)
    if "configuration_json" in result:
        result["configuration"] = json.loads(result.pop("configuration_json") or "{}")
    if "value_json" in result:
        result["value"] = json.loads(result.pop("value_json") or "null")
    for key in ("is_required", "is_enabled"):
        if key in result:
            result[key] = bool(result[key])
    return result


def list_records(table: str, workspace_id: str | None = None, campaign_id: str | None = None) -> list[dict[str, Any]]:
    if table not in TABLES:
        raise ValueError("Unsupported table")
    query = f"SELECT * FROM {table}"
    clauses, params = [], []
    if workspace_id and table in {"accounts", "campaigns"}:
        clauses.append("workspace_id = ?")
        params.append(workspace_id)
    if campaign_id and table == "qualification_rules":
        clauses.append("campaign_id = ?")
        params.append(campaign_id)
    if clauses:
        query += " WHERE " + " AND ".join(clauses)
    query += " ORDER BY created_at DESC"
    with connect() as db:
        return [_decode(row) for row in db.execute(query, tuple(params)).fetchall()]


def get_record(table: str, record_id: str) -> dict[str, Any] | None:
    if table not in TABLES:
        raise ValueError("Unsupported table")
    with connect() as db:
        row = db.execute(f"SELECT * FROM {table} WHERE id = ?", (record_id,)).fetchone()
    return _decode(row) if row else None


def create_record(table: str, record: dict[str, Any]) -> dict[str, Any]:
    if table not in TABLES:
        raise ValueError("Unsupported table")
    values = dict(record)
    if "configuration" in values:
        values["configuration_json"] = json.dumps(values.pop("configuration"))
    if "value" in values:
        values["value_json"] = json.dumps(values.pop("value"))
    for key in ("is_required", "is_enabled"):
        if key in values:
            values[key] = int(values[key])
    columns = list(values)
    placeholders = ", ".join("?" for _ in columns)
    names = ", ".join(columns)
    with connect() as db:
        db.execute(f"INSERT INTO {table} ({names}) VALUES ({placeholders})",
                   tuple(values[column] for column in columns))
    return get_record(table, record["id"]) or record


def update_record(table: str, record_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
    if table not in TABLES:
        raise ValueError("Unsupported table")
    if not get_record(table, record_id):
        return None
    values = dict(updates)
    if "configuration" in values:
        values["configuration_json"] = json.dumps(values.pop("configuration"))
    if "value" in values:
        values["value_json"] = json.dumps(values.pop("value"))
    for key in ("is_required", "is_enabled"):
        if key in values:
            values[key] = int(values[key])
    if not values:
        return get_record(table, record_id)
    assignments = ", ".join(f"{key} = ?" for key in values)
    with connect() as db:
        db.execute(f"UPDATE {table} SET {assignments}, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                   list(values.values()) + [record_id])
    return get_record(table, record_id)


def delete_record(table: str, record_id: str) -> bool:
    if table not in TABLES:
        raise ValueError("Unsupported table")
    with connect() as db:
        cursor = db.execute(f"DELETE FROM {table} WHERE id = ?", (record_id,))
        return cursor.rowcount > 0
