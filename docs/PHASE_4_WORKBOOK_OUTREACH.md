# Phase 4 — Excel workbook integration

## Delivered
- Upload an .xlsx workbook for local processing.
- Preview selected worksheet rows before import (first 25 displayed in preview, with total/new/existing-match counts).
- Import selected worksheet into the selected workspace's local SQLite CRM.
- Duplicate matching by normalized LinkedIn profile URL.
- Matched records are updated only where the existing field is blank; reviewed data is not overwritten.
- Export workspace contacts into the selected worksheet of an uploaded template workbook.
- Other worksheets are retained; the export replaces data rows in the selected sheet while retaining its header row.
- Frontend controls for file selection, worksheet name, preview, import and export.
- Default sheet name is `Network List self`; choose a different sheet name for another workspace.

## Local API
- POST /api/v1/workbooks/preview (multipart: workspace_id, sheet_name, file)
- POST /api/v1/workbooks/import (multipart: workspace_id, sheet_name, optional campaign_id, file)
- POST /api/v1/workbooks/export (multipart: workspace_id, sheet_name, file)

## Important behavior and limitations
- Supports .xlsx only; .xls and .xlsm are not accepted.
- Maximum upload size is 15 MB.
- Import uses header names/aliases, not fixed column letters.
- Export requires the original workbook to be uploaded as a template. The server does not retain a permanent copy of the uploaded workbook.
- Export writes CRM data rows into the selected sheet; existing data rows in that selected sheet are replaced. Other sheets remain intact. Always keep a backup.
- For Amway choose workspace Amway and sheet `Network List self`. For other workspaces select their dedicated tab.
- Do not upload a workbook to GitHub; this endpoint processes it on the local FastAPI server.

## Next phase
Phase 5: daily outreach work queue, connection status/acceptance tracking, conversation notes and user-provided history, personalized message drafts, reply drafts, follow-up reminders, and date-range reporting. External LinkedIn sends remain manual and user-controlled.
