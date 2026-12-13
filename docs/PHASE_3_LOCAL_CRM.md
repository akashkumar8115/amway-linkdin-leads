# Phase 3 — Local CRM and qualification scoring

## Delivered
- Workspace-scoped contact records stored in local SQLite.
- Contact fields for name, LinkedIn URL, company, role, experience, industry, location, stage, connection status, accepted date, follow-up date, next action, source and notes.
- Profile data JSON field for workspace-specific/custom attributes.
- Duplicate detection by normalized LinkedIn profile URL within a workspace. Existing record is returned; duplicate submission does not create a second row.
- Campaign rule evaluation: required-rule failure = rejected; missing required data = needs_review; otherwise qualified. Preferred rules contribute a weighted percentage score.
- Contact list/search and filters for campaign, qualification status, stage, connection status, accepted date range and follow-up date range.
- Contact create, detail, update and qualification recalculation APIs.
- Dashboard contact entry, search, stage update and qualification visibility.

## API
- GET /api/v1/contacts?workspace_id=... (supports optional filters)
- POST /api/v1/contacts
- GET /api/v1/contacts/{contact_id}
- PATCH /api/v1/contacts/{contact_id}
- POST /api/v1/contacts/{contact_id}/recalculate

## Qualification behavior
- Missing required information is **needs_review**, not an automatic rejection.
- A clearly failed required rule is **rejected**.
- If required rules pass and no required fields are missing, the contact is **qualified**.
- Preferred-rule matches contribute to a weighted score (0–100).
- This is deterministic rule evaluation, not AI profile verification. Review imported/user-entered data before acting.

## Local data and safety
- Contact data remains in the local SQLite database configured by PLATFORM_DATABASE_PATH.
- Do not commit actual contact records, workbook exports, phone numbers or private notes to GitHub.
- No LinkedIn auto-send, private-message scraping, CAPTCHA bypass or stealth automation is included. External actions remain manual and user-controlled.

## Next phase
Phase 4: import/export the existing Excel workbook safely, targeting only the selected workspace tab (Amway: `Network List self`), preview rows before import, preserve other tabs/unknown columns, and export workspace-specific reports.
