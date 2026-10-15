"""Google Sheet sync. Failures stay local and never stop the Selenium bot.

Network List only receives people who were actually messaged, or dropped
after a chat message (soft exit). Filter rejects stay on the logs tab.
"""

from __future__ import annotations

import csv
import json
import os
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ENV_PATH = ROOT / ".env"
FALLBACK_CSV = ROOT / "bot_logs.csv"
BACKFILL_MARKER = ROOT / ".sheet_backfill_done"

HISTORICAL_MESSAGES = (
    ("Lakshmi Manikanta Reddy Annem", "https://www.linkedin.com/in/lakshmi-manikanta-reddy-annem-89981221b/", "19 Sep 2026"),
    ("Kartikay Sambher", "https://www.linkedin.com/in/kartikay-sambher/", "19 Sep 2026"),
    ("Rana Rupal", "https://www.linkedin.com/in/ranarupal/", "21 Sep 2026"),
    ("Skand Gupta", "https://www.linkedin.com/in/skand-gupta-26b78b135/", "21 Sep 2026"),
    ("Nehal Singhal", "https://www.linkedin.com/in/nehal-singhal-1167491a2/", "21 Sep 2026"),
    ("Shashank Chauhan", "https://www.linkedin.com/in/shashank-chauhan-703747259/", "21 Sep 2026"),
    ("Remo Raymond", "https://www.linkedin.com/in/remo-raymond/", "24 Sep 2026"),
    ("Achyuta Nand Pandey", "https://www.linkedin.com/in/achyuta-nand-pandey-75b61122a/", "8 Oct 2026"),
)


def _load_env():
    if not ENV_PATH.exists():
        return
    for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _config():
    _load_env()
    return (
        os.environ.get("GOOGLE_SHEETS_WEBHOOK_URL", "").strip(),
        os.environ.get("SHEET_TOKEN", "").strip(),
    )


def format_sheet_date(when=None):
    moment = when or datetime.now()
    if isinstance(moment, str):
        return moment
    return moment.strftime("%d %b %Y").lstrip("0")


def stage_fields(stage, when=None, reason=""):
    """Map a sent funnel stage onto Network List columns. H-O are never set."""
    sent_on = format_sheet_date(when)
    if stage == "soft_exit":
        return {
            "status": "Dropped",
            "reason": reason or "Soft exit",
            "dates": {},
            "event": "SOFT_EXIT",
        }
    dates = {}
    if stage == "opening":
        dates["msawa"] = sent_on
    elif stage == "side_gig":
        dates["mdrop"] = sent_on
    elif stage == "call_invite":
        dates["mg05"] = sent_on
    return {"status": "In Progress", "reason": "", "dates": dates, "event": "ACTION_SUCCESS"}


def _fallback(kind, payload, error):
    safe = dict(payload)
    safe.pop("token", None)
    new_file = not FALLBACK_CSV.exists()
    with FALLBACK_CSV.open("a", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        if new_file:
            writer.writerow(["timestamp", "kind", "error", "payload"])
        writer.writerow([
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            kind,
            error,
            json.dumps(safe, ensure_ascii=False),
        ])


def _post(payload):
    webhook, token = _config()
    body = dict(payload)
    body["token"] = token
    if not webhook or not token:
        _fallback(payload.get("kind", ""), body, "webhook or token missing")
        return False
    data = json.dumps(body).encode("utf-8")
    request = urllib.request.Request(
        webhook,
        data=data,
        headers={"Content-Type": "application/json", "User-Agent": "linkedin-bot-sheet-sync"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=25) as response:
            raw = response.read().decode("utf-8", errors="replace")
        if '"ok":true' in raw.replace(" ", "") or '"ok": true' in raw:
            return True
        _fallback(payload.get("kind", ""), body, raw[:300])
        return False
    except urllib.error.HTTPError as exc:
        if exc.code == 403:
            detail = "Google returned 403. Redeploy the web app as Execute as Me, access Anyone, then use the new /exec URL."
        else:
            detail = f"HTTP {exc.code}"
        _fallback(payload.get("kind", ""), body, detail)
        return False
    except Exception as exc:
        _fallback(payload.get("kind", ""), body, str(exc))
        return False


def log_to_sheet(name, url, phase, event, detail):
    """Append one diagnostics row. Never raises."""
    try:
        return _post({
            "kind": "log",
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "name": name or "",
            "url": url or "",
            "phase": phase or "",
            "event": event or "",
            "detail": detail or "",
        })
    except Exception as exc:
        _fallback("log", {"name": name, "url": url, "detail": detail}, str(exc))
        return False


def sync_network_list(name, url, status="", flags="", relationship="C-list", dates=None, reason=""):
    """Upsert a messaged or chat-dropped prospect. Never raises."""
    try:
        return _post({
            "kind": "network",
            "name": name or "",
            "url": url or "",
            "relationship": relationship or "C-list",
            "flags": flags or "",
            "status": status or "",
            "dates": dates or {},
            "reason": reason or "",
        })
    except Exception as exc:
        _fallback("network", {"name": name, "url": url}, str(exc))
        return False


def flags_for(headline, tags, url):
    parts = [part for part in (headline or "", ", ".join(tags or []), url or "") if part]
    return " | ".join(parts)


def record_sent_message(name, url, stage, headline="", tags=None, reason="", when=None):
    """Network List + logs for a message that was actually sent."""
    fields = stage_fields(stage, when=when, reason=reason)
    synced = sync_network_list(
        name,
        url,
        status=fields["status"],
        flags=flags_for(headline, tags, url),
        dates=fields["dates"],
        reason=fields["reason"],
    )
    logged = log_to_sheet(
        name,
        url,
        f"Phase 5: {stage or 'message'}",
        fields["event"],
        reason or f"Sent {stage or 'message'}",
    )
    return synced and logged


def backfill_historical_messages():
    """Push the eight already-sent openings once. Later calls do nothing."""
    if BACKFILL_MARKER.exists():
        return True
    ok = True
    for name, url, sent_on in HISTORICAL_MESSAGES:
        fields = stage_fields("opening", when=sent_on)
        synced = sync_network_list(
            name,
            url,
            status=fields["status"],
            flags=url,
            dates=fields["dates"],
        )
        logged = log_to_sheet(
            name,
            url,
            "Phase 5: opening",
            "ACTION_SUCCESS",
            f"Backfill: opening already sent on {sent_on}",
        )
        ok = ok and synced and logged
    if ok:
        BACKFILL_MARKER.write_text("ok\n", encoding="utf-8")
    return ok
