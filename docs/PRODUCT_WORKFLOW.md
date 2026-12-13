# Product workflow and workspace data model

The platform is a generic personal workflow tool. A workspace represents a company, project, personal use case or initiative (for example Amway, SKDS or INTOPIE). Each workspace has independent campaigns, qualification rules, contacts, conversation history, drafts and reporting.

## Intended workflow
1. Select workspace.
2. Select an explicitly registered account.
3. Create a campaign and configure audience criteria.
4. Review candidate profiles and available evidence.
5. Evaluate required, preferred and informational qualification rules.
6. Save qualified contacts to the workspace CRM.
7. Load permitted conversation history and clearly mark completeness.
8. Generate a contextual message draft using verified profile name and stored conversation context.
9. Review/edit/copy the draft and open the relevant profile.
10. Perform any external LinkedIn action manually.
11. Record the actual outcome and date in the CRM.
12. Review follow-ups and workspace reports.

## Follow-up date handling
Users can manually record a connection acceptance date, choose a date range (for example previous 7 or 30 days), and filter contacts for review. The platform must distinguish user-entered dates from dates verified from a source. It must never fabricate an acceptance date.

## Draft personalization
Use a profile's verified display name only when available. Missing names must produce a neutral greeting or request user review. Templates are editable per workspace and campaign. Avoid fabricated familiarity, false shared interests or wording intended to disguise automation.

## External-action policy
The application can prepare drafts and track actions. It does not automate connection requests or message sends, imitate human input to evade detection, or retry uncertain sends. A user must complete the external action in LinkedIn and then record the outcome.
