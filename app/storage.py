"""SQLite persistence for the local-first platform."""
from __future__ import annotations
import json, os, sqlite3
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / "data" / "platform.sqlite3"
TABLES = {"workspaces", "accounts", "campaigns", "qualification_rules", "contacts"}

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
          id TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
          status TEXT NOT NULL DEFAULT 'active', created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
          updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS accounts (
          id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
          label TEXT NOT NULL, platform TEXT NOT NULL DEFAULT 'linkedin',
          profile_identifier TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'not_connected',
          created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS campaigns (
          id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
          account_id TEXT REFERENCES accounts(id) ON DELETE SET NULL, name TEXT NOT NULL,
          objective TEXT NOT NULL, daily_review_target INTEGER NOT NULL DEFAULT 12,
          configuration_json TEXT NOT NULL DEFAULT '{}', status TEXT NOT NULL DEFAULT 'draft',
          created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS qualification_rules (
          id TEXT PRIMARY KEY, campaign_id TEXT NOT NULL REFERENCES campaigns(id) ON DELETE CASCADE,
          field TEXT NOT NULL, operator TEXT NOT NULL, value_json TEXT NOT NULL DEFAULT 'null',
          is_required INTEGER NOT NULL DEFAULT 0, weight INTEGER NOT NULL DEFAULT 1,
          is_enabled INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
          updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS contacts (
          id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
          campaign_id TEXT REFERENCES campaigns(id) ON DELETE SET NULL,
          full_name TEXT NOT NULL, profile_url TEXT NOT NULL DEFAULT '',
          normalized_profile_url TEXT NOT NULL DEFAULT '', company TEXT NOT NULL DEFAULT '',
          current_role TEXT NOT NULL DEFAULT '', experience_months INTEGER,
          industry TEXT NOT NULL DEFAULT '', location TEXT NOT NULL DEFAULT '',
          qualification_status TEXT NOT NULL DEFAULT 'needs_review', qualification_score INTEGER NOT NULL DEFAULT 0,
          stage TEXT NOT NULL DEFAULT 'new', connection_status TEXT NOT NULL DEFAULT 'not_sent',
          accepted_at TEXT, next_action TEXT NOT NULL DEFAULT '', follow_up_at TEXT,
          source TEXT NOT NULL DEFAULT 'manual', notes TEXT NOT NULL DEFAULT '',
          profile_json TEXT NOT NULL DEFAULT '{}',
          created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE INDEX IF NOT EXISTS idx_accounts_workspace ON accounts(workspace_id);
        CREATE INDEX IF NOT EXISTS idx_campaigns_workspace ON campaigns(workspace_id);
        CREATE INDEX IF NOT EXISTS idx_rules_campaign ON qualification_rules(campaign_id);
        CREATE INDEX IF NOT EXISTS idx_contacts_workspace ON contacts(workspace_id);
        CREATE INDEX IF NOT EXISTS idx_contacts_campaign ON contacts(campaign_id);
        CREATE UNIQUE INDEX IF NOT EXISTS idx_contacts_profile_unique
          ON contacts(workspace_id, normalized_profile_url) WHERE normalized_profile_url <> '';
        """)

def _decode(row: sqlite3.Row) -> dict[str, Any]:
    result = dict(row)
    for column, key, default in (("configuration_json","configuration","{}"),("value_json","value","null"),("profile_json","profile_data","{}")):
        if column in result: result[key] = json.loads(result.pop(column) or default)
    for key in ("is_required","is_enabled"):
        if key in result: result[key] = bool(result[key])
    return result

def list_records(table: str, workspace_id: str | None = None, campaign_id: str | None = None,
                 qualification_status: str | None = None, stage: str | None = None,
                 connection_status: str | None = None, accepted_from: str | None = None,
                 accepted_to: str | None = None, follow_up_from: str | None = None,
                 follow_up_to: str | None = None, search: str | None = None) -> list[dict[str, Any]]:
    if table not in TABLES: raise ValueError("Unsupported table")
    query=f"SELECT * FROM {table}"; clauses=[]; params=[]
    if workspace_id and table in {"accounts","campaigns","contacts"}: clauses.append("workspace_id = ?"); params.append(workspace_id)
    if campaign_id and table in {"qualification_rules","contacts"}: clauses.append("campaign_id = ?"); params.append(campaign_id)
    if table == "contacts":
        for col,val in (("qualification_status",qualification_status),("stage",stage),("connection_status",connection_status)):
            if val: clauses.append(f"{col} = ?"); params.append(val)
        for col,op,val in (("accepted_at",">=",accepted_from),("accepted_at","<=",accepted_to),("follow_up_at",">=",follow_up_from),("follow_up_at","<=",follow_up_to)):
            if val: clauses.append(f"{col} {op} ?"); params.append(val)
        if search:
            clauses.append("(full_name LIKE ? OR current_role LIKE ? OR company LIKE ? OR profile_url LIKE ?)")
            params.extend([f"%{search}%"]*4)
    if clauses: query += " WHERE " + " AND ".join(clauses)
    query += " ORDER BY created_at DESC"
    with connect() as db: return [_decode(row) for row in db.execute(query,tuple(params)).fetchall()]

def get_record(table: str, record_id: str) -> dict[str, Any] | None:
    if table not in TABLES: raise ValueError("Unsupported table")
    with connect() as db: row=db.execute(f"SELECT * FROM {table} WHERE id = ?",(record_id,)).fetchone()
    return _decode(row) if row else None

def find_contact_by_profile(workspace_id: str, normalized_url: str) -> dict[str, Any] | None:
    if not normalized_url: return None
    with connect() as db: row=db.execute("SELECT * FROM contacts WHERE workspace_id=? AND normalized_profile_url=?",(workspace_id,normalized_url)).fetchone()
    return _decode(row) if row else None

def create_record(table: str, record: dict[str, Any]) -> dict[str, Any]:
    if table not in TABLES: raise ValueError("Unsupported table")
    values=dict(record)
    for source,target in (("configuration","configuration_json"),("value","value_json"),("profile_data","profile_json")):
        if source in values: values[target]=json.dumps(values.pop(source))
    for key in ("is_required","is_enabled"):
        if key in values: values[key]=int(values[key])
    columns=list(values); placeholders=", ".join("?" for _ in columns); names=", ".join(columns)
    with connect() as db: db.execute(f"INSERT INTO {table} ({names}) VALUES ({placeholders})",tuple(values[c] for c in columns))
    return get_record(table,record["id"]) or record

def update_record(table: str, record_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
    if table not in TABLES: raise ValueError("Unsupported table")
    if not get_record(table,record_id): return None
    values=dict(updates)
    for source,target in (("configuration","configuration_json"),("value","value_json"),("profile_data","profile_json")):
        if source in values: values[target]=json.dumps(values.pop(source))
    for key in ("is_required","is_enabled"):
        if key in values: values[key]=int(values[key])
    if not values: return get_record(table,record_id)
    assignments=", ".join(f"{key} = ?" for key in values)
    with connect() as db: db.execute(f"UPDATE {table} SET {assignments}, updated_at=CURRENT_TIMESTAMP WHERE id=?",list(values.values())+[record_id])
    return get_record(table,record_id)

def delete_record(table: str, record_id: str) -> bool:
    if table not in TABLES: raise ValueError("Unsupported table")
    with connect() as db:
        cursor=db.execute(f"DELETE FROM {table} WHERE id=?",(record_id,))
        return cursor.rowcount>0
