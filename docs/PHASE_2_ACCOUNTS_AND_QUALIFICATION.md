# Phase 2 — Accounts and configurable qualification

## Added in this phase
- Workspace-scoped account records (label, platform, profile identifier, status).
- Campaign qualification rules stored in SQLite.
- Rule fields are configurable strings so future workspaces are not limited to one industry.
- Supported operators: equals, not_equals, contains, not_contains, greater_than, greater_than_or_equal, less_than, less_than_or_equal, is_set, is_not_set, in.
- Rule properties: value, required/preferred, weight (1–100), enabled/disabled.
- CRUD endpoints for qualification rules and a patch endpoint for account metadata.
- Workspace/account consistency check when creating campaigns.
- Dashboard forms for workspace, account, campaign and qualification-rule management.

## API
- GET/POST /api/v1/accounts
- PATCH /api/v1/accounts/{account_id}
- GET /api/v1/campaigns
- POST /api/v1/campaigns
- GET /api/v1/campaigns/{campaign_id}/qualification-rules
- POST /api/v1/qualification-rules
- PATCH /api/v1/qualification-rules/{rule_id}
- DELETE /api/v1/qualification-rules/{rule_id}

## Rule example
```json
{
  "campaign_id": "campaign-id",
  "field": "experience_months",
  "operator": "greater_than_or_equal",
  "value": 12,
  "is_required": true,
  "weight": 5,
  "is_enabled": true
}
```

## Important scope boundary
This phase stores criteria; it does not yet evaluate real LinkedIn profiles or discover prospects. Account records are configuration records, not authenticated LinkedIn sessions. No LinkedIn connection/message sending or private conversation scraping is implemented.

## Local verification
```bash
pytest -q
```
Run frontend checks from the web repository:
```bash
pnpm typecheck
pnpm build
```
