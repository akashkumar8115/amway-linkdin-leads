# LinkedIn Lead Workflow

This project is a local Selenium assistant for reviewing LinkedIn profiles,
checking conversation history, and preparing follow-ups or connection requests.
It uses the LinkedIn session in a dedicated Chrome profile. The bot will type a
message or invitation note into LinkedIn, but **it will not click Send until
you confirm in the terminal**.

> Use this only with your own account and in line with LinkedIn's terms and
> limits. The bot deliberately stops when it sees restriction or limit signals;
> it does not try to bypass them.

## Requirements

- Linux desktop with Google Chrome or Chromium installed.
- Python and the packages in [`requirements.txt`](./requirements.txt).
- A terminal that can accept keyboard input while the bot is running.
- A LinkedIn account that you can log into in the bot's Chrome window.

The default debug Chrome profile is `~/chrome-linkedin-debug`, and the remote
debugging port is `9222`. This is separate from your normal Chrome profile.

## Start the bot

From the project directory:

```bash
source venv/bin/activate
python -m pip install -r requirements.txt
python linkedin_bot.py
```

If no Chrome debugging session is available, the script attempts to start
Chrome on `127.0.0.1:9222` and opens LinkedIn. Log in **in that Chrome window**;
the bot waits for the login. Keep the bot's terminal open because message and
connection confirmations are entered there.

The bot uses ordinary profile search and recent-connection pages. A LinkedIn
search or invitation restriction is a stop condition, not a reason to switch
to a different search engine or account.

## Daily run behavior

1. The bot checks the CRM action count for the current local date.
2. It collects connections LinkedIn indicates were accepted in the last seven
   days and puts them first in the queue.
3. It searches three segments selected by a daily rotation. The segment list
   includes NIT/IIT/BITS alumni, software engineering, backend, full-stack,
   AI/ML, data, DevOps, product, operations, founder, startup, and tech lead.
4. For each candidate, it identifies the available relationship action,
   locally evaluates profile text, and checks the conversation before preparing
   any message.
5. It stops after 12 outbound actions for the local day or immediately when a
   restriction/warning is detected.

The search is capped at three LinkedIn result pages per selected segment and up
to 25 new profiles per segment. These are candidate-discovery caps, not a
promise that LinkedIn will show that many results.

The 12-action cap is shared by sent messages and sent connection requests.
A message/request that was sent but whose delivery cannot be verified is counted
conservatively. Declined, timed-out-before-send, or otherwise unsent drafts do
not count as outbound actions. The cap is not a guarantee that an action is
permitted by LinkedIn.

## Profile quality and tags

The evaluator reads profile headline and page text locally; it does not use an
LLM. The current score is calculated as follows:

- 40 points if at least one supported target role or specialist tag is found.
- 25 points for the NIT/IIT/BITS alumni tag.
- 10 points per specialist tag, up to 20 points total. Specialists are Backend,
  Fullstack, AI/ML, Data, and DevOps.
- 10 points for Startup experience.
- Final score is capped at 100.

Score bands are **A+** (80–100), **A** (65–79), **B** (40–64), and **C** (0–39).
The bot considers A+, A, and B scores eligible; C scores are not sent outreach.
Profiles containing excluded role terms such as recruiter, HR, sales executive,
or business development associate are rejected regardless of score.

Tags recorded by the evaluator:

- NIT/IIT/BITS alumni
- Software Engineer
- Backend
- Fullstack
- AI/ML
- Data
- DevOps
- Product
- Operations
- Founder
- Startup
- Tech Lead

These are keyword-based signals, not verified facts. Review a lead and its
profile before approving outreach.

## Relationship and conversation handling

The bot uses the visible LinkedIn profile controls to distinguish a profile
where messaging is available from a prospect with a Connect action or a pending
request. It does not infer a relationship when those controls are missing or
unclear.

- **Recent acceptance / existing connection:** inspect the conversation history
  and decide whether an opening or a reply is appropriate.
- **New prospect:** prepare a connection request if Connect is available.
- **Pending connection:** do not send another request.
- **Unknown relationship:** skip the profile.
- **Existing conversation:** only continue when the latest message's sender can
  be identified. Unknown sender direction is always skipped.
- **Unrecognized conversation stage:** skip rather than guess or repeat a pitch.

When history supports it, the message funnel can prepare an opening, side-gig
discussion, motivation question, call invite, soft exit, clarification, or a
single gentle follow-up. A follow-up is considered after five days without a
reply; a previous follow-up is not sent again unless the other person replies
and the conversation advances.

## Terminal confirmation controls

For each message, the draft appears in the LinkedIn chat and in the terminal.
Choose one of:

- `y` — approve sending the currently displayed chat text.
- `n` — decline this message; leave the lead eligible for a later review.
- `e` — edit in the LinkedIn chat, press Enter in the terminal when finished,
  inspect the text the bot re-reads, then confirm or decline.
- `s` — skip the lead and mark it `SKIPPED_BY_USER`; the bot will not contact it
  again automatically.

The same choices are offered before a connection request is sent. For `e`, edit
the invitation note in LinkedIn; the bot re-reads the note before requesting
final approval. If there is no note field, edit is unavailable and the request
is not sent by that choice.

Confirmation waits up to 60 seconds for each terminal response. A timeout,
invalid input, empty/unreadable edited message, or failed final verification
never counts as approval. If the bot has already clicked Send but cannot verify
delivery, the result is held for manual review and counted conservatively
against the daily cap to avoid a duplicate send.

## Safety stops and skipped cases

The bot halts the current run when it detects text indicating a LinkedIn account
restriction, unusual activity, security verification, or a search/invitation
limit. It also stops when it cannot verify the page state after a restriction
check. It does not continue to other profiles after a hard stop.

Other cases that do not send an outreach action include:

- A request already marked Pending/Requested/Invitation sent.
- An invitation that requires the recipient's email.
- A profile that fails the local relevance/quality filter.
- A profile or conversation whose identity, relationship, or message direction
  cannot be verified.
- A declined or timed-out confirmation.

## CRM and logs

The bot creates `linkedin_leads.db` in the project directory. It contains:

- `leads`: one row per profile URL, including name, headline, score, quality,
  tags, relationship, status, source, and action/follow-up timestamps.
- `action_events`: an append-only record of logged actions, stage, time, and
  details.
- `crm_meta`: one-time migration state.

On first initialization, existing rows from `sent_log.txt` are imported into
the CRM. The legacy tab-separated log continues to be appended for compatibility.
The database migration is marked complete after this first import; back up both
files before manually changing them.

Important CRM states include:

- Relationships: `NEW_PROSPECT`, `CONNECTION_PENDING`, `RECENTLY_CONNECTED`,
  `EXISTING_CONNECTION`, `ACTIVE_CONVERSATION`, and `UNKNOWN_RELATIONSHIP`.
- Lead statuses: `FOLLOW_UP_DUE`, `FOLLOW_UP_SENT`, `PENDING_REVIEW`,
  `DISQUALIFIED`, `OUTREACH_SKIPPED`, and `SKIPPED_BY_USER`, alongside
  relationship-derived statuses.

`PENDING_REVIEW` means the bot will not automatically try that lead again.
Check LinkedIn and the corresponding CRM event manually before changing a
record; do not assume a pending review means either sent or unsent.

## Daily report

At the end of the run—or when it exits early—the terminal report shows:

- Outbound actions against the 12-action daily cap.
- Today's actions by type.
- CRM lead counts by quality, relationship, and status.

## Troubleshooting

- **Chrome not found:** install Chrome or Chromium and ensure its executable is
  available on `PATH`.
- **Chrome debug session failed:** close any stale bot-owned debug Chrome
  session and run the script again. The expected endpoint is
  `127.0.0.1:9222`.
- **Login not detected:** log into LinkedIn in the Chrome window opened by the
  script, not another browser profile.
- **No confirmation prompt appears:** the bot may have skipped the profile due
  to quality, relationship, pending-request, conversation-direction, or
  restriction checks. Review the phase logs and CRM.
- **PENDING_REVIEW:** inspect the conversation/request in LinkedIn and the CRM
  event before taking any manual action.

The workflow depends on LinkedIn's page layout and labels, which can change.
Do not treat a successful syntax or local CRM check as evidence that a live
LinkedIn action was completed correctly.


## UI reliability and conversation-history safeguards

- Page navigation has a bounded 25-second load timeout. If non-critical resources keep loading, the remaining page load is stopped and the visible document is checked before continuing.
- People Search waits for result cards or an explicit empty-results state instead of relying only on a fixed sleep. If the page never becomes inspectable, the current query is stopped and logged as a UI failure.
- Messaging search re-queries the search field while waiting, because LinkedIn may replace the input node during rendering. Search-result selection is bounded and the selected conversation recipient must still be verified.
- Conversation history is read from the currently rendered/visible conversation content. If the history panel cannot be verified, the workflow skips the draft instead of assuming the conversation is empty.
- A verified empty history may prepare an opening draft. An unavailable history may not.
- UI recovery never retries a send whose outcome is uncertain. Uncertain delivery remains a manual-review case to prevent duplicate messages.
- These checks are best-effort against a changing website UI. They cannot guarantee that LinkedIn will always load or that every historical message is present in the rendered page.
