"""Small SQLite persistence layer for the local-first MVP."""
from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / "data" / "platform.sqlite3"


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
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS accounts (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id),
            label TEXT NOT NULL,
            platform TEXT NOT NULL DEFAULT 'linkedin',
            profile_identifier TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'not_connected',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS campaigns (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id),
            account_id TEXT REFERENCES accounts(id),
            name TEXT NOT NULL,
            objective TEXT NOT NULL,
            daily_review_target INTEGER NOT NULL DEFAULT 12,
            configuration_json TEXT NOT NULL DEFAULT '{}',
            status TEXT NOT NULL DEFAULT 'draft',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS idx_accounts_workspace ON accounts(workspace_id);
        CREATE INDEX IF NOT EXISTS idx_campaigns_workspace ON campaigns(workspace_id);
        """)


def _decode(row: sqlite3.Row) -> dict[str, Any]:
    result = dict(row)
    if "configuration_json" in result:
        result["configuration"] = json.loads(result.pop("configuration_json") or "{}")
    return result


def list_records(table: str, workspace_id: str | None = None) -> list[dict[str, Any]]:
    if table not in {"workspaces", "accounts", "campaigns"}:
        raise ValueError("Unsupported table")
    query = f"SELECT * FROM {table}"
    params: tuple[Any, ...] = ()
    if workspace_id and table != "workspaces":
        query += " WHERE workspace_id = ?"
        params = (workspace_id,)
    query += " ORDER BY created_at DESC"
    with connect() as db:
        return [_decode(row) for row in db.execute(query, params).fetchall()]


def get_record(table: str, record_id: str) -> dict[str, Any] | None:
    if table not in {"workspaces", "accounts", "campaigns"}:
        raise ValueError("Unsupported table")
    with connect() as db:
        row = db.execute(f"SELECT * FROM {table} WHERE id = ?", (record_id,)).fetchone()
    return _decode(row) if row else None


def create_record(table: str, record: dict[str, Any]) -> dict[str, Any]:
    if table not in {"workspaces", "accounts", "campaigns"}:
        raise ValueError("Unsupported table")
    values = dict(record)
    if "configuration" in values:
        values["configuration_json"] = json.dumps(values.pop("configuration"))
    columns = list(values)
    placeholders = ", ".join("?" for _ in columns)
    names = ", ".join(columns)
    with connect() as db:
        db.execute(
            f"INSERT INTO {table} ({names}) VALUES ({placeholders})",
            tuple(values[column] for column in columns),
        )
    return get_record(table, record["id"]) or record


def update_record(table: str, record_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
    if table not in {"workspaces"}:
        raise ValueError("Unsupported table")
    if not get_record(table, record_id):
        return None
    assignments = ", ".join(f"{key} = ?" for key in updates)
    values = list(updates.values()) + [record_id]
    with connect() as db:
        db.execute(
            f"UPDATE {table} SET {assignments}, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            values,
        )
    return get_record(table, record_id)
