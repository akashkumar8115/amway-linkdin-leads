# Personal Network Platform — Phase 1

## Scope
This branch adds the first local control-plane foundation while preserving the existing Selenium workflow. It does not change the existing bot's outbound-action implementation.

### Included
- FastAPI application in `app/main.py`.
- SQLite persistence in `app/storage.py`.
- Workspace, account-record and campaign configuration endpoints.
- Health and system status endpoints.
- Initial API tests.

### Local run
```bash
python -m pip install -r requirements.txt
uvicorn --env-file .env app.main:app --host 127.0.0.1 --port 8000 --reload
```

OpenAPI docs: http://127.0.0.1:8000/docs

### Environment
- `PLATFORM_DATABASE_PATH`: optional SQLite file path.
- `PLATFORM_CORS_ORIGINS`: comma-separated local frontend origins.
- Copy `.env.example` settings into `.env`; keep any existing private credentials there.

The API is intended to bind to loopback for local development. Do not expose it publicly. Authentication and remote access are later milestones and must be completed before any non-local deployment.

### Safety and workflow
The API manages records and configuration. It does not provide unattended LinkedIn send endpoints. Draft review, user approval and manual external action recording will be implemented in later phases.

### Current limitations
- Authentication is not implemented yet.
- Agent registration/heartbeat is represented in system status but not implemented.
- Workspace members and role enforcement are not implemented.
- SQLite schema currently covers workspaces, accounts and campaigns only.
- The existing CRM migration and Google Sheets reconciliation are not included in this phase.
