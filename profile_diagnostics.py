"""Local, click-free diagnostics for profile filtering and selector scope.

These helpers do not open LinkedIn, do not click, and do not send outreach.
A header match is not proof that every live selector is safe.
"""

from __future__ import annotations

import re

POSITIVE_ROLE_TOKENS = (
    ("alumni_nit", r"\bnit\b"),
    ("alumni_iit", r"\biit\b"),
    ("alumni_bits", r"\bbits\b"),
    ("software_engineer", r"\bsoftware engineer\b"),
    ("sde", r"\bsde\b"),
    ("devops", r"\bdevops engineer\b|\bdevops\b"),
    ("data_engineer", r"\bdata engineer\b"),
    ("data_scientist", r"\bdata scientist\b"),
    ("ai_ml", r"\bai/ml\b|\bai ml\b|\bmachine learning\b"),
    ("backend", r"\bbackend\b|\bback-end\b"),
    ("full_stack", r"\bfull stack\b|\bfull-stack\b|\bfullstack\b"),
    ("operations", r"\boperations\b"),
    ("strategy", r"\bstrategy\b"),
    ("product_manager", r"\bproduct manager\b"),
    ("pm", r"\bpm\b"),
)

NEGATIVE_ROLE_TOKENS = (
    ("recruiter", r"\brecruiter\b"),
    ("human_resources", r"\bhuman resources\b|\bhr\b"),
    ("talent_acquisition", r"\btalent acquisition\b"),
    ("sales_executive", r"\bsales executive\b"),
)


def step_line(phase, message, **fields):
    extra = " ".join(f"{key}={fields[key]}" for key in fields)
    line = f"[STEP-DEBUG] phase={phase} {message}"
    if extra:
        line = f"{line} {extra}"
    return line


def normalize_profile_url(href):
    if not href or not isinstance(href, str):
        return ""
    href = href.split("?")[0].split("#")[0].strip()
    if href.startswith("/"):
        href = "https://www.linkedin.com" + href
    if "/in/" not in href:
        return ""
    parts = href.split("/in/")
    if len(parts) < 2:
        return ""
    slug = parts[1].strip("/").split("/")[0]
    if not slug or slug.lower() in {"edit", "detail"}:
        return ""
    return f"https://www.linkedin.com/in/{slug}/"


def summarize_profile_links(hrefs, normalize=None):
    """Count raw, normalized, duplicate, and rejected links. No network."""
    normalize = normalize or normalize_profile_url
    raw_count = len(hrefs or [])
    normalized = []
    rejected = 0
    duplicates = 0
    seen = set()
    for href in hrefs or []:
        clean = normalize_profile_url(href)
        if not clean:
            rejected += 1
            continue
        if clean in seen:
            duplicates += 1
            continue
        seen.add(clean)
        normalized.append(clean)
    return {
        "raw": raw_count,
        "normalized": normalized,
        "normalized_count": len(normalized),
        "duplicates": duplicates,
        "rejected": rejected,
    }


def _token_hits(text, rules):
    haystack = (text or "").lower()
    hits = []
    for name, pattern in rules:
        if re.search(pattern, haystack, flags=re.I):
            hits.append(name)
    return hits


def audit_role_tokens(text):
    """Positive and negative token hits stay in separate lists."""
    return {
        "positive": _token_hits(text, POSITIVE_ROLE_TOKENS),
        "negative": _token_hits(text, NEGATIVE_ROLE_TOKENS),
    }


def classify_action_candidate(candidate):
    """Classify a button snapshot. This does not click and is not 100% reliable."""
    containers = " ".join(candidate.get("containers") or []).lower()
    zones = []
    if any(hint in containers for hint in ("pvs-profile-actions", "pv-top-card")):
        zones.append("profile_header")
    if any(hint in containers for hint in ("msg-overlay", "msg-convo", "messaging-container", "msg-overlay-list-bubble")):
        zones.append("messaging_drawer")
    if "scaffold-layout__aside" in containers or re.search(r"\baside\b", containers):
        zones.append("sidebar")
    if any(hint in containers for hint in ("artdeco-modal", "role=dialog", "dialog")):
        zones.append("modal")
    if not zones:
        scope = "unknown"
    elif len(zones) == 1:
        scope = zones[0]
    else:
        scope = "ambiguous"
    return {
        "text": (candidate.get("text") or "")[:80],
        "tag": candidate.get("tag") or "",
        "aria_label": candidate.get("aria_label") or "",
        "href": candidate.get("href") or "",
        "displayed": bool(candidate.get("displayed")),
        "enabled": bool(candidate.get("enabled")),
        "scope": scope,
        "zones": zones,
        "header_only": scope == "profile_header",
    }


def selector_audit(candidates):
    classified = [classify_action_candidate(item) for item in candidates or []]
    visible = [item for item in classified if item["displayed"]]
    header = [item for item in visible if item["header_only"]]
    non_header = [item for item in visible if not item["header_only"]]
    return {
        "count": len(classified),
        "visible": len(visible),
        "enabled": sum(1 for item in visible if item["enabled"]),
        "header": len(header),
        "non_header": len(non_header),
        "ambiguous": any(item["scope"] == "ambiguous" for item in visible),
        "candidates": classified,
    }


def local_dry_run_fixtures():
    """Synthetic profiles only. Nothing here is fetched from LinkedIn."""
    return (
        {
            "name": "Empty page",
            "headline": "",
            "full_text": "",
            "expected_decision": "REVIEW_REQUIRED",
        },
        {
            "name": "NIT engineer",
            "headline": "Software Engineer at Acme",
            "full_text": """
                Experience
                Software Engineer
                Acme · Full-time
                Jan 2022 - Present
                Education
                B.Tech
                National Institute of Technology
                2016 - 2020
            """,
            "expected_decision": "QUALIFIED",
        },
        {
            "name": "NITH false alumni",
            "headline": "Analyst",
            "full_text": "Studied at NITH and likes strategy games.",
            "expected_decision": "REVIEW_REQUIRED",
        },
    )


SENT_CONFIRMED = "SENT_CONFIRMED"
USER_DECLINED = "USER_DECLINED"
CONFIRMATION_TIMEOUT = "CONFIRMATION_TIMEOUT"
UI_NOT_READY = "UI_NOT_READY"
SEND_UNCERTAIN = "SEND_UNCERTAIN"
DRAFT_UNVERIFIED = "DRAFT_UNVERIFIED"
FUNNEL_SKIP = "FUNNEL_SKIP"
CHAT_ERROR = "ERROR"

# try_send_message still returns True, False, or "inmail". These labels are for
# local reporting only and are not wired into the live send path.
TRY_SEND_MESSAGE_CALLERS = ("process_profile",)


def try_send_message_contract():
    """Document the live return values without calling the function."""
    return {
        "function": "try_send_message",
        "false": "The chat UI was not ready, the thread did not match, or the draft was empty. This is not a confirmed send.",
        "inmail": "The compose box was InMail. The caller may look for Connect afterward. This is not a message send.",
        "true": (
            "Ambiguous. The same True covers a funnel skip, a user decline, a confirmation timeout, "
            "an uncertain send, a do-not-contact mark, and a confirmed send."
        ),
        "inner_results": ("sent", "skipped", "skip_lead", "pending_review", "send_uncertain", "draft_unverified"),
        "callers_to_migrate": list(TRY_SEND_MESSAGE_CALLERS),
    }


def try_send_message_callers(source):
    """Find functions that call try_send_message. Source text only."""
    current = ""
    callers = []
    for line in (source or "").splitlines():
        match = re.match(r"def (\w+)\(", line.strip())
        if match:
            current = match.group(1)
            continue
        if "try_send_message(" in line and current and current != "try_send_message":
            callers.append(current)
    return callers


def diagnostic_chat_outcome(legacy_return=None, type_result=None, decision_action=None, exception_type=None):
    """Classify an already recorded chat result. Does not type, click, or send."""
    if exception_type:
        return CHAT_ERROR
    if type_result == "sent":
        return SENT_CONFIRMED
    if type_result == "draft_unverified":
        return DRAFT_UNVERIFIED
    if type_result == "send_uncertain":
        return SEND_UNCERTAIN
    if type_result == "pending_review":
        return CONFIRMATION_TIMEOUT
    if type_result in {"skipped", "skip_lead"}:
        return USER_DECLINED
    if decision_action and decision_action != "send":
        return FUNNEL_SKIP
    if legacy_return is True:
        # True alone cannot prove a send. The live function uses it for several endings.
        return SEND_UNCERTAIN
    return UI_NOT_READY
