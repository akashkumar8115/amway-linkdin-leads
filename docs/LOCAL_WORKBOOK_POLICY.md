# Local workbook and workspace data policy

The user's workbook is personal CRM data and must remain on the user's machine. This repository is public, so the real workbook, names, profile URLs, phone numbers, notes and conversation history must never be committed.

- Keep the source workbook in the local `data/` directory (ignored by Git).
- `data/templates/network_list_self_template.csv` is a blank header-only template.
- The Amway workspace may export to the existing `Network List self` tab.
- Other workspaces must use separately named tabs, for example `SKDS - Contacts` or `INTOPIE - Prospects`.
- The application database is the canonical local store; workbook tabs are workspace-specific import/export/reporting views.
- Import/export must preserve unknown columns and existing tabs, avoid overwriting user-entered fields, and record sync timestamps.
- Do not upload the workbook to a cloud database unless the user changes the local-only data decision.

The previously updated workbook is available in the user's local runtime at `/mnt/data/IBO_Resources_Akash_Network_List_self_updated.xlsx`. Copy it into the backend's local `data/` folder when setting up the local environment; it is intentionally excluded from version control.
