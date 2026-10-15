"""Mandatory lead qualification.

Rules, in order:
1. Credible current employment is required.
2. Qualifying professional experience must be at least 12 calendar months.
3. A current full-time degree is a rejection when EXCLUDE_FULL_TIME_STUDENTS is set.
4. The current role must match the existing target-role keywords.

A quality score never overrides a failed mandatory rule.
Missing or contradictory evidence returns REVIEW_REQUIRED. Dates are never invented.

Experience precision is month-level. A stated month and year count as that calendar
month. A day is used only when both ends state a day, and one month is subtracted
when the end day is earlier than the start day. A year with no month is not
rewritten as January and does not add months. A failed parse stays unknown; it is
not stored as zero. Zero is returned only after at least one month-precision range
was parsed and the qualifying total is actually zero, including internships and
other excluded kinds that were parsed and then left out.

Overlapping qualifying jobs are merged before they are summed, so the overlap is
counted once. Career gaps are not employment and are not added. Internships, college
projects, bootcamps, coursework, and personal projects are not qualifying experience
unless COUNT_INTERNSHIPS is enabled for internships only. Education dates are never
read as jobs. A company named only in the headline is not a current role.

Freelance and contract work are not treated as standard employment unless
ALLOW_FREELANCE_AS_EMPLOYMENT or ALLOW_CONTRACT_AS_EMPLOYMENT is enabled.
Founder experience counts only when ALLOW_FOUNDER_AS_EMPLOYMENT is enabled.
A clearly ended last role with no current role is REJECTED (not currently employed).
"""

from __future__ import annotations

import calendar
import re
from datetime import date

EXCLUDE_FULL_TIME_STUDENTS = True
ALLOW_WORKING_PART_TIME_STUDENTS = True
COUNT_INTERNSHIPS = False
ALLOW_FOUNDER_AS_EMPLOYMENT = True
ALLOW_FREELANCE_AS_EMPLOYMENT = False
ALLOW_CONTRACT_AS_EMPLOYMENT = False
MIN_QUALIFYING_MONTHS = 12

DECISION_QUALIFIED = "QUALIFIED"
DECISION_REJECTED = "REJECTED"
DECISION_REVIEW = "REVIEW_REQUIRED"

DATE_VALID = "VALID_DATES"
DATE_MISSING_SECTION = "MISSING_EXPERIENCE_SECTION"
DATE_MISSING_START = "MISSING_START_DATE"
DATE_CURRENT_WITHOUT_START = "CURRENT_ROLE_WITHOUT_START_DATE"
DATE_UNPARSEABLE = "UNPARSEABLE_DATE"
DATE_CONFLICTING = "CONFLICTING_DATES"
DATE_NO_CURRENT_ROLE = "NO_VERIFIABLE_CURRENT_ROLE"
DATE_YEAR_ONLY = "YEAR_ONLY_RANGE"
DATE_SECTION_UNRESOLVED = "EXPERIENCE_SECTION_UNRESOLVED"
DATE_BLANK_CARD = "BLANK_EXPERIENCE_CARD"
DATE_SHORT_TEXT = "SHORT_TEXT_WITHOUT_SECTION"
DATE_CAPTURE_INCOMPLETE = "EXPERIENCE_CAPTURE_INCOMPLETE"

_MONTHS = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}
_MONTH_PATTERN = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
    r"jul(?:y)?|aug(?:ust)?|sep(?:t|tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
)
_PRESENT = r"present|current|currently|now|ongoing|till date|to date"
_SECTION_HEADERS = (
    "about",
    "experience",
    "education",
    "projects",
    "licenses & certifications",
    "licenses and certifications",
    "skills",
    "activity",
    "publications",
    "volunteering",
)
_TARGET_ROLE_KEYWORDS = (
    "software engineer", "software developer", "sde", "developer",
    "backend", "back-end", "fullstack", "full stack", "full-stack",
    "artificial intelligence", "machine learning", "deep learning", "ml engineer",
    "data engineer", "data scientist", "data analyst", "analytics",
    "devops", "site reliability", "sre", "platform engineer",
    "product manager", "product management",
    "operations", "program manager", "strategy",
    "founder", "co-founder", "cofounder",
    "tech lead", "technical lead", "engineering lead",
    "engineer",
)
_NEGATIVE_CURRENT_ROLE_KEYWORDS = (
    "human resources",
    "talent acquisition",
    "recruiter",
    "sales executive",
    "business development associate",
    "bda",
    "hr",
)
_DEGREE_PATTERN = (
    r"\b(?:b\.?\s*tech|b\.?\s*e\.?\b|b\.?\s*c\.?\s*a|m\.?\s*c\.?\s*a|"
    r"m\.?\s*b\.?\s*a|m\.?\s*tech|m\.?\s*sc|b\.?\s*sc|b\.?\s*com|"
    r"bachelor|master|mba|undergraduate|postgraduate|ph\.?\s*d|degree)\b"
)


def normalize_profile_text(text):
    value = (text or "").replace("\u2013", "-").replace("\u2014", "-").replace("•", "\n")
    value = value.replace("\r", "\n")
    value = re.sub(r"[ \t]+", " ", value)
    value = re.sub(r"\n{3,}", "\n\n", value)
    return value.strip().lower()


def _contains_keyword(text, keyword):
    text = f" {(text or '').lower()} "
    keyword = (keyword or "").strip().lower()
    if not keyword:
        return False
    return bool(re.search(r"(?<!\w)" + re.escape(keyword) + r"(?!\w)", text))


def _header_at_start(line):
    """Return (header, remainder) when a section name starts the line."""
    blocked = {"with", "in", "of", "for", "and", "from", "to"}
    for header in sorted(_SECTION_HEADERS, key=len, reverse=True):
        if line == header:
            return header, ""
        if re.fullmatch(rf"{re.escape(header)}(?:\s*·\s*\d+|\s*\(\d+\))?", line):
            return header, ""
        for separator in (" - ", ":", " ", "-"):
            prefix = header + separator
            if not line.startswith(prefix):
                continue
            rest = line[len(prefix):].strip()
            first = rest.split(" ", 1)[0] if rest else ""
            if first in blocked:
                return None, ""
            return header, rest
    return None, ""


def _line_mixes_experience_and_education(line):
    has_experience = bool(re.search(r"(?<!\w)experience(?!\w)", line or ""))
    has_education = bool(re.search(r"(?<!\w)education(?!\w)", line or ""))
    return has_experience and has_education


def _loose_employment_dates(text):
    """A date-shaped token outside a known section. A lone year is not enough."""
    return bool(re.search(
        rf"(?:{_MONTH_PATTERN})\s+\d{{4}}|\d{{4}}\s*(?:-|to)\s*(?:(?:{_PRESENT})|\d{{4}})|\b(?:{_PRESENT})\b",
        text or "",
    ))


def _split_sections(normalized_text):
    lines = [line.strip() for line in (normalized_text or "").splitlines()]
    sections = {"_preamble": []}
    current = "_preamble"
    ambiguous = False
    saw_experience = False
    experience_closed = False
    header_set = set(_SECTION_HEADERS)
    for line in lines:
        if not line:
            continue
        if line in header_set:
            header = line
            rest = ""
        elif _line_mixes_experience_and_education(line):
            ambiguous = True
            sections.setdefault("_preamble", []).append(line)
            current = "_preamble"
            continue
        else:
            header, rest = _header_at_start(line)
            if not header:
                sections.setdefault(current, []).append(line)
                continue
        if saw_experience and header != "experience":
            experience_closed = True
        if header == "experience":
            saw_experience = True
        current = header
        sections.setdefault(current, [])
        if rest:
            sections[current].append(rest)
    result = {name: "\n".join(lines).strip() for name, lines in sections.items()}
    if ambiguous:
        result["experience"] = ""
        result["_experience_state"] = "unresolved"
    elif not result.get("experience") and _loose_employment_dates(result.get("_preamble", "")):
        result["_experience_state"] = "unresolved"
    elif experience_closed:
        result["_experience_closed"] = "True"
    return result


def structured_experience_text(scraped_data):
    """Experience card text only. Flat main text is not a substitute."""
    scraped_data = scraped_data or {}
    if scraped_data.get("section_read") != "structured":
        return ""
    sections = scraped_data.get("sections") or {}
    return str(sections.get("experience") or "").strip()


def classify_experience_capture(scraped_data):
    """Say how Experience evidence was captured. These states are not interchangeable."""
    scraped_data = scraped_data or {}
    if structured_experience_text(scraped_data):
        return "structured_card"
    combined = normalize_profile_text(
        f"{scraped_data.get('headline') or ''}\n{scraped_data.get('full_text') or ''}"
    )
    sections = _split_sections(combined)
    if sections.get("experience") and sections.get("_experience_state") != "unresolved":
        return "flat_experience"
    supplied = scraped_data.get("sections") or {}
    structured = scraped_data.get("section_read") == "structured"
    if structured and "experience" in supplied and not str(supplied.get("experience") or "").strip():
        return "blank_card"
    if structured and "experience" not in supplied:
        return "card_missing"
    if sections.get("_experience_state") == "unresolved":
        return "flat_unresolved"
    recognized = [name for name in _SECTION_HEADERS if sections.get(name)]
    if not recognized and len(scraped_data.get("full_text") or "") < 50:
        return "short_text"
    return "experience_absent"


def _capture_evidence(capture):
    """The measured capture state. A short combined string must not replace it."""
    return {
        "blank_card": DATE_BLANK_CARD,
        "card_missing": DATE_MISSING_SECTION,
        "flat_unresolved": DATE_SECTION_UNRESOLVED,
        "short_text": DATE_SHORT_TEXT,
        "experience_absent": DATE_MISSING_SECTION,
    }.get(capture, DATE_MISSING_SECTION)


def _experience_region_closed(text):
    """True when this same text has a heading after Experience. No other signal is used."""
    normalized = normalize_profile_text(text)
    parsed = _split_sections(normalized)
    if parsed.get("_experience_closed"):
        return True
    if any(_line_mixes_experience_and_education(line) for line in normalized.splitlines()):
        return False
    if parsed.get("experience"):
        return False
    prefixed = _split_sections("experience\n" + normalized)
    if any(_line_mixes_experience_and_education(line) for line in ("experience\n" + normalized).splitlines()):
        return False
    return bool(prefixed.get("_experience_closed"))


def experience_bounds(scraped_data, capture):
    """closed, open, or unavailable. A qualifying date does not make an open section closed."""
    scraped_data = scraped_data or {}
    if capture == "structured_card":
        text = structured_experience_text(scraped_data)
    elif capture == "flat_experience":
        text = normalize_profile_text(
            f"{scraped_data.get('headline') or ''}\n{scraped_data.get('full_text') or ''}"
        )
    else:
        return "unavailable"
    if capture == "structured_card":
        # A date in the card is Experience text. It is unresolved only when the
        # card itself mixes Experience and Education on one line.
        lines = normalize_profile_text(text).splitlines()
        if any(_line_mixes_experience_and_education(line) for line in lines):
            return "unavailable"
        return "closed" if _experience_region_closed(text) else "open"
    parsed = _split_sections(text)
    if parsed.get("_experience_state") == "unresolved":
        return "unavailable"
    if parsed.get("_experience_closed"):
        return "closed"
    return "open"


def sections_from_profile_cards(parts, headline=""):
    """Turn named card text into sections. An omitted Experience card is absent."""
    chunks = [headline or ""]
    supplied = parts or {}
    for name in _SECTION_HEADERS:
        text = str(supplied.get(name) or "").strip()
        if not text:
            continue
        chunks.append(name)
        chunks.append(text)
    sections = _split_sections(normalize_profile_text("\n".join(chunks)))
    if "experience" not in supplied:
        sections["experience"] = ""
        sections["_experience_state"] = "absent"
    elif not str(supplied.get("experience") or "").strip():
        sections["experience"] = ""
        sections["_experience_state"] = "unresolved"
    return sections


def _month_index(year, month):
    return year * 12 + month


def _safe_date(year, month, day=1):
    if month < 1 or month > 12 or year < 1970 or year > 2100:
        return None
    last_day = calendar.monthrange(year, month)[1]
    if day < 1 or day > last_day:
        return None
    return date(year, month, day)


def _parse_one_date(token):
    """Return (date_or_none, precision, invalid). precision is 'day', 'month', or 'year'."""
    raw = (token or "").strip().lower().rstrip(".,")
    if not raw or re.search(rf"^(?:{_PRESENT})$", raw):
        return None, "present", False

    match = re.fullmatch(rf"(\d{{1,2}})\s+({_MONTH_PATTERN})\s+(\d{{4}})", raw)
    if match:
        parsed = _safe_date(int(match.group(3)), _MONTHS[match.group(2)[:3]], int(match.group(1)))
        return parsed, "day", parsed is None

    match = re.fullmatch(rf"({_MONTH_PATTERN})\s+(\d{{4}})", raw)
    if match:
        parsed = _safe_date(int(match.group(2)), _MONTHS[match.group(1)[:3]], 1)
        return parsed, "month", parsed is None

    match = re.fullmatch(r"(\d{1,2})/(\d{4})", raw)
    if match:
        parsed = _safe_date(int(match.group(2)), int(match.group(1)), 1)
        return parsed, "month", parsed is None

    match = re.fullmatch(r"(\d{4})", raw)
    if match:
        parsed = _safe_date(int(match.group(1)), 1, 1)
        return parsed, "year", parsed is None

    return None, "unknown", True


def _parse_range(fragment):
    match = re.search(
        rf"(?P<start>\d{{1,2}}\s+{_MONTH_PATTERN}\s+\d{{4}}|{_MONTH_PATTERN}\s+\d{{4}}|\d{{1,2}}/\d{{4}}|\d{{4}})"
        rf"\s*(?:-|to)\s*"
        rf"(?P<end>{_PRESENT}|\d{{1,2}}\s+{_MONTH_PATTERN}\s+\d{{4}}|{_MONTH_PATTERN}\s+\d{{4}}|\d{{1,2}}/\d{{4}}|\d{{4}})",
        fragment,
        flags=re.I,
    )
    if not match:
        return None
    start, start_precision, start_invalid = _parse_one_date(match.group("start"))
    end_token = match.group("end")
    is_current = bool(re.fullmatch(rf"(?:{_PRESENT})", end_token.strip().lower()))
    if is_current:
        return {
            "start": start,
            "end": None,
            "is_current": True,
            "start_precision": start_precision,
            "end_precision": "present",
            "invalid": start_invalid or start is None,
            "raw": match.group(0),
        }
    end, end_precision, end_invalid = _parse_one_date(end_token)
    invalid = start_invalid or end_invalid or start is None or end is None or end < start
    return {
        "start": start,
        "end": end,
        "is_current": False,
        "start_precision": start_precision,
        "end_precision": end_precision,
        "invalid": invalid,
        "raw": match.group(0),
    }


def _employment_kind(context):
    text = context or ""
    if _contains_keyword(text, "internship") or _contains_keyword(text, "intern"):
        return "internship"
    if any(_contains_keyword(text, word) for word in ("freelance", "freelancer", "self-employed", "self employed")):
        return "freelance"
    if _contains_keyword(text, "contract") or _contains_keyword(text, "contractor"):
        return "contract"
    if any(_contains_keyword(text, word) for word in ("founder", "co-founder", "cofounder")):
        return "founder"
    if any(_contains_keyword(text, word) for word in ("bootcamp", "coursework", "personal project", "college project")):
        return "non_professional"
    return "full_time"


def _kind_counts(kind):
    if kind == "internship":
        return COUNT_INTERNSHIPS
    if kind == "founder":
        return ALLOW_FOUNDER_AS_EMPLOYMENT
    if kind == "freelance":
        return ALLOW_FREELANCE_AS_EMPLOYMENT
    if kind == "contract":
        return ALLOW_CONTRACT_AS_EMPLOYMENT
    if kind == "non_professional":
        return False
    return True


def _range_problem(parsed):
    """Separate a reversed range from a date that could not be read."""
    if not parsed or not parsed.get("invalid"):
        return ""
    start = parsed.get("start")
    end = parsed.get("end")
    if start is not None and end is not None and end < start:
        return DATE_CONFLICTING
    return DATE_UNPARSEABLE


def _line_date_problem(line):
    """Classify a line that did not produce an employment range."""
    text = (line or "").strip()
    if not text:
        return ""
    has_present = bool(re.search(rf"\b(?:{_PRESENT})\b", text))
    has_date_token = bool(re.search(rf"{_MONTH_PATTERN}|\b\d{{4}}\b|\b\d{{1,2}}/\d{{4}}\b", text))
    if has_present and not has_date_token:
        return DATE_CURRENT_WITHOUT_START
    if has_date_token:
        single_start = re.fullmatch(rf"(?:{_MONTH_PATTERN})\s+\d{{4}}|\d{{4}}|\d{{1,2}}/\d{{4}}", text)
        if single_start:
            return DATE_MISSING_START
        return DATE_UNPARSEABLE
    return ""


def _date_snippet(line):
    """The date token on a line, without the surrounding job text."""
    match = re.search(
        rf"((?:\d{{1,2}}\s+)?(?:{_MONTH_PATTERN})\s+\d{{4}}|\d{{1,2}}/\d{{4}}|\b(?:{_PRESENT})\b|\b\d{{4}}\b)",
        line or "",
    )
    return (match.group(0) if match else "")[:80]


def parse_employment_dates(profile_text, sections=None):
    """Parse explicit employment ranges. Education and project ranges are not jobs."""
    normalized = normalize_profile_text(profile_text)
    sections = sections or _split_sections(normalized)
    experience = sections.get("experience", "")
    confidence = "high" if "experience" in sections and sections.get("experience") != "" else "low"
    if confidence == "low":
        # No Experience body. A date left in the preamble is an extraction gap,
        # not proof that the profile has no Experience section.
        state = sections.get("_experience_state") or ""
        if state == "unresolved":
            status = DATE_SECTION_UNRESOLVED
            confidence = "unresolved"
        elif state == "blank":
            status = DATE_BLANK_CARD
        elif state == "short_text":
            status = DATE_SHORT_TEXT
        else:
            status = DATE_MISSING_SECTION
        unparsed = []
        if status == DATE_SECTION_UNRESOLVED:
            for line in (sections.get("_preamble") or "").splitlines():
                found = _parse_range(line)
                raw = (found or {}).get("raw") or ""
                if not raw and _loose_employment_dates(line):
                    raw = _date_snippet(line)
                raw = (raw or "")[:80]
                if raw and raw not in unparsed:
                    unparsed.append(raw)
        return {
            "spans": [],
            "invalid": False,
            "section_confidence": confidence,
            "date_evidence": [status],
            "skipped_education_dates": [],
            "unparsed_date_strings": unparsed,
        }

    spans = []
    invalid = False
    evidence = []
    skipped_education = []
    unparsed_dates = []
    lines = [line for line in experience.splitlines() if line.strip()]
    for index, line in enumerate(lines):
        parsed = _parse_range(line)
        if parsed is None:
            problem = _line_date_problem(line)
            if problem and problem not in evidence:
                evidence.append(problem)
            if problem:
                snippet = _date_snippet(line)
                if snippet and snippet not in unparsed_dates:
                    unparsed_dates.append(snippet)
            continue
        context = "\n".join(lines[max(0, index - 3): index + 1])
        degree_nearby = bool(re.search(_DEGREE_PATTERN, context))
        about_or_education_line = bool(re.search(r"(?<!\w)(?:education|about)(?!\w)", line))
        if degree_nearby or about_or_education_line or re.search(r"expected graduation|graduation date|graduated", context):
            raw_date = (parsed.get("raw") or "")[:80]
            if raw_date and raw_date not in skipped_education:
                skipped_education.append(raw_date)
            continue
        parsed["kind"] = _employment_kind(context)
        parsed["title"] = lines[index - 1].strip() if index else ""
        parsed["context"] = context
        parsed["month_known"] = (
            parsed.get("start_precision") in {"month", "day"}
            and parsed.get("end_precision") in {"month", "day", "present"}
        )
        problem = _range_problem(parsed)
        if problem:
            invalid = True
            if problem not in evidence:
                evidence.append(problem)
        elif not parsed["month_known"]:
            if DATE_YEAR_ONLY not in evidence:
                evidence.append(DATE_YEAR_ONLY)
        spans.append(parsed)
    if any(span.get("month_known") and not span.get("invalid") for span in spans):
        evidence.insert(0, DATE_VALID)
    elif not spans and not evidence:
        evidence.append(DATE_MISSING_START)
    return {
        "spans": spans,
        "invalid": invalid,
        "section_confidence": confidence,
        "date_evidence": evidence,
        "skipped_education_dates": skipped_education,
        "unparsed_date_strings": unparsed_dates,
    }


def _span_months(span, as_of):
    if span.get("invalid") or span.get("start") is None:
        return None
    start = span["start"]
    if span.get("is_current"):
        end = as_of
        end_precision = "day"
    else:
        end = span.get("end")
        end_precision = span.get("end_precision")
        if end is None:
            return None
    if end < start:
        return None
    months = (end.year - start.year) * 12 + (end.month - start.month)
    if span.get("start_precision") == "day" and end_precision == "day" and end.day < start.day:
        months -= 1
    return max(months, 0)


def calculate_qualifying_experience_months(spans, as_of=None):
    """Merge overlapping qualifying spans. Gaps and excluded kinds are not counted."""
    as_of = as_of or date.today()
    intervals = []
    excluded_internships = 0
    excluded_other = 0
    excluded_intervals = []
    invalid = False

    def _exclude(span, reason):
        excluded_intervals.append({
            "date": (span.get("raw") or "")[:80],
            "reason": reason,
        })

    for span in spans or []:
        if span.get("invalid"):
            invalid = True
            start = span.get("start")
            end = span.get("end")
            if start is not None and end is not None and end < start:
                _exclude(span, DATE_CONFLICTING)
            else:
                _exclude(span, DATE_UNPARSEABLE)
            continue
        if span.get("month_known") is False or span.get("start_precision") == "year" or span.get("end_precision") == "year":
            # A bare year is not rewritten as January.
            _exclude(span, DATE_YEAR_ONLY)
            continue
        if not _kind_counts(span.get("kind")):
            if span.get("kind") == "internship":
                excluded_internships += 1
                _exclude(span, "internship")
            else:
                excluded_other += 1
                _exclude(span, span.get("kind") or "excluded_kind")
            continue
        months = _span_months(span, as_of)
        if months is None:
            invalid = True
            _exclude(span, DATE_UNPARSEABLE)
            continue
        start_index = _month_index(span["start"].year, span["start"].month)
        if span.get("is_current"):
            end_marker = as_of
        else:
            end_marker = span["end"]
        end_index = _month_index(end_marker.year, end_marker.month)
        if span.get("start_precision") == "day" and end_marker.day < span["start"].day:
            end_index -= 1
        if end_index < start_index:
            invalid = True
            continue
        intervals.append((start_index, end_index))

    intervals.sort()
    merged = []
    for start, end in intervals:
        if not merged or start > merged[-1][1]:
            merged.append([start, end])
        else:
            merged[-1][1] = max(merged[-1][1], end)
    total = sum(end - start for start, end in merged)
    if intervals:
        months = total
    elif excluded_internships or excluded_other:
        # The dates parsed, and every counted kind was excluded. This zero is real.
        months = 0
    else:
        # Nothing verifiable was parsed. Do not report that as zero experience.
        months = None
    return {
        "months": months,
        "invalid": invalid,
        "overlap_adjusted": len(intervals) != len(merged) or any(end > start for start, end in intervals),
        "counted_spans": len(intervals),
        "excluded_internships": excluded_internships,
        "excluded_nonstandard": excluded_other,
        "excluded_intervals": excluded_intervals,
        "merged_intervals": merged,
    }


def _education_blocks(sections):
    return sections.get("education", "")


def classify_education_status(profile_text, sections=None, as_of=None):
    """Classify education without treating a finished degree or a stray 'student' as current."""
    as_of = as_of or date.today()
    normalized = normalize_profile_text(profile_text)
    sections = sections or _split_sections(normalized)
    education = _education_blocks(sections)
    about = "\n".join(part for part in (sections.get("about", ""), sections.get("_preamble", "")) if part)
    projects = sections.get("projects", "")
    searchable = "\n".join(part for part in (education, about) if part)
    codes = []

    if re.search(
        r"\bfresher\b|fresh graduate|seeking (?:my )?first (?:job|role)|looking for (?:my )?first (?:job|role)",
        searchable,
    ):
        return {"status": "fresher", "reason_codes": ["FRESHER"], "evidence": "fresher_or_first_role"}

    part_time = bool(re.search(
        r"part[-\s]?time|executive (?:mba|degree)|working professional|distance learning|weekend",
        searchable,
    ))
    pursuing = bool(re.search(
        r"currently (?:pursuing|studying|enrolled)|currently a (?:full[-\s]?time )?student|"
        rf"\bpursuing\b.{{0,48}}(?:{_DEGREE_PATTERN})|(?:{_DEGREE_PATTERN}).{{0,48}}\bpursuing\b|"
        r"undergraduate student|college student|full[-\s]?time student",
        searchable,
        flags=re.I,
    ))
    expected = re.search(r"expected graduation(?:\s+in)?\s+(\d{4})", searchable)
    ongoing_range = False
    completed_range = False
    for line in education.splitlines():
        parsed = _parse_range(line)
        if parsed is None:
            continue
        if parsed.get("is_current"):
            ongoing_range = True
        elif parsed.get("end") and parsed["end"] < date(as_of.year, as_of.month, 1):
            completed_range = True

    degree_present = bool(re.search(_DEGREE_PATTERN, education or searchable))
    if pursuing and part_time:
        return {"status": "part_time_student", "reason_codes": ["PART_TIME_STUDENT"], "evidence": "part_time_study"}
    if ongoing_range and part_time:
        return {"status": "part_time_student", "reason_codes": ["PART_TIME_STUDENT"], "evidence": "part_time_date_range"}
    if pursuing or (ongoing_range and degree_present):
        return {"status": "full_time_student", "reason_codes": ["FULL_TIME_STUDENT"], "evidence": "current_degree"}
    if expected and not completed_range and not pursuing:
        return {
            "status": "unclear",
            "reason_codes": ["UNCLEAR_EDUCATION"],
            "evidence": f"expected_graduation_{expected.group(1)}",
        }
    if completed_range or (degree_present and not pursuing and not ongoing_range):
        return {"status": "completed", "reason_codes": [], "evidence": "completed_degree"}
    if projects and re.search(r"\bstudent\b", projects) and not re.search(r"\bstudent\b", searchable):
        return {"status": "not_student", "reason_codes": [], "evidence": "student_only_in_projects"}
    if not education and not pursuing:
        return {"status": "unknown", "reason_codes": [], "evidence": "no_education_section"}
    return {"status": "unknown", "reason_codes": ["UNCLEAR_EDUCATION"], "evidence": "education_ambiguous"}


def _current_role_text(sections, spans):
    headline = sections.get("_preamble", "")
    current_bits = [span.get("context", "") for span in spans if span.get("is_current") and not span.get("invalid")]
    return "\n".join([headline, *current_bits]).strip()


def classify_current_employment(profile_text, sections=None, parsed=None, as_of=None):
    as_of = as_of or date.today()
    normalized = normalize_profile_text(profile_text)
    sections = sections or _split_sections(normalized)
    parsed = parsed or parse_employment_dates(normalized, sections)
    spans = parsed.get("spans") or []
    codes = []

    if re.search(r"\b(?:currently )?unemployed\b|\bbetween jobs\b", normalized):
        if not any(span.get("is_current") and not span.get("invalid") for span in spans):
            return {"status": "unemployed", "reason_codes": ["UNEMPLOYED"], "evidence": "explicit_unemployed"}

    current_spans = [span for span in spans if span.get("is_current") and not span.get("invalid")]
    qualifying_current = [span for span in current_spans if _kind_counts(span.get("kind"))]
    if qualifying_current:
        return {"status": "current", "reason_codes": [], "evidence": "open_employment_range"}

    if current_spans and all(span.get("kind") == "internship" for span in current_spans):
        return {"status": "internship_only", "reason_codes": ["INTERNSHIP_ONLY"], "evidence": "current_internship"}

    if current_spans and all(span.get("kind") in {"freelance", "contract"} for span in current_spans):
        return {
            "status": "nonstandard_current",
            "reason_codes": ["NONSTANDARD_EMPLOYMENT"],
            "evidence": current_spans[0].get("kind") or "nonstandard",
        }

    ended = [span for span in spans if not span.get("is_current") and not span.get("invalid") and span.get("end")]
    if ended and not current_spans:
        latest_end = max(span["end"] for span in ended)
        if latest_end < date(as_of.year, as_of.month, 1):
            return {"status": "not_current", "reason_codes": ["NOT_CURRENTLY_EMPLOYED"], "evidence": "last_role_ended"}

    if parsed.get("invalid"):
        codes.append("INVALID_DATES")
    if parsed.get("section_confidence") != "high":
        headline = sections.get("_preamble", "")
        if re.search(r"\b(?:at|@)\b", headline) and re.search(r"engineer|developer|founder|manager", headline):
            return {
                "status": "headline_only",
                "reason_codes": ["HEADLINE_ONLY", "MISSING_EMPLOYMENT_DATES"],
                "evidence": "headline_without_experience_section",
            }
        return {"status": "unknown", "reason_codes": ["UNCLEAR_EMPLOYMENT"], "evidence": "no_experience_section"}

    if not spans:
        return {"status": "unknown", "reason_codes": ["MISSING_EMPLOYMENT_DATES"], "evidence": "experience_without_dates"}
    if parsed.get("invalid"):
        return {"status": "unknown", "reason_codes": ["INVALID_DATES"], "evidence": "reversed_or_invalid_dates"}
    return {"status": "unknown", "reason_codes": ["UNCLEAR_EMPLOYMENT"], "evidence": "employment_not_established"}


def classify_role_relevance(current_role_text):
    text = normalize_profile_text(current_role_text)
    if not text:
        return {"status": "unknown", "reason_codes": ["UNCLEAR_ROLE"], "matched": []}
    negative = [word for word in _NEGATIVE_CURRENT_ROLE_KEYWORDS if _contains_keyword(text, word)]
    matched = [word for word in _TARGET_ROLE_KEYWORDS if _contains_keyword(text, word)]
    if matched and not negative:
        return {"status": "relevant", "reason_codes": [], "matched": matched}
    if matched and negative:
        # Current text contains both a target title and a negative title.
        return {"status": "unknown", "reason_codes": ["MIXED_CURRENT_ROLE"], "matched": matched}
    if negative and not matched:
        return {"status": "not_relevant", "reason_codes": ["ROLE_NOT_RELEVANT"], "matched": negative}
    if matched:
        return {"status": "relevant", "reason_codes": [], "matched": matched}
    return {"status": "not_relevant", "reason_codes": ["ROLE_NOT_RELEVANT"], "matched": []}


def _format_month_index(index):
    month = index % 12
    year = index // 12
    if month == 0:
        month = 12
        year -= 1
    return f"{year:04d}-{month:02d}"


def build_date_diagnostic(parsed, experience, employment_status, sections=None):
    """Compact parse evidence. Date strings only; no profile body or contact text."""
    parsed = parsed or {}
    experience = experience or {}
    sections = sections or {}
    spans = parsed.get("spans") or []
    date_strings = []
    parsed_intervals = []
    for span in spans:
        raw = (span.get("raw") or "")[:80]
        if raw and raw not in date_strings:
            date_strings.append(raw)
        if span.get("invalid") or span.get("month_known") is False:
            continue
        parsed_intervals.append({
            "date": raw,
            "current": bool(span.get("is_current")),
            "kind": span.get("kind") or "",
        })
    for raw in parsed.get("unparsed_date_strings") or []:
        if raw not in date_strings:
            date_strings.append(raw)
    excluded = list(experience.get("excluded_intervals") or [])
    for raw in parsed.get("skipped_education_dates") or []:
        excluded.append({"date": raw[:80], "reason": "education_date"})
    for line in (sections.get("education") or "").splitlines():
        found = _parse_range(line)
        if not found or not found.get("raw"):
            continue
        raw = found["raw"][:80]
        if any(item.get("date") == raw for item in excluded):
            continue
        excluded.append({"date": raw, "reason": "not_in_experience_section"})
    months = experience.get("months")
    statuses = list(parsed.get("date_evidence") or [])
    if employment_status != "current" and DATE_NO_CURRENT_ROLE not in statuses:
        statuses.append(DATE_NO_CURRENT_ROLE)
    counted = []
    for start, end in experience.get("merged_intervals") or []:
        counted.append(f"{_format_month_index(start)}..{_format_month_index(end)}")
    return {
        "experience_section_detected": parsed.get("section_confidence") == "high",
        "entries_extracted": len(spans),
        "date_strings": date_strings,
        "parsed_intervals": parsed_intervals,
        "counted_ranges": counted,
        "excluded": excluded,
        "qualifying_months": "unknown" if months is None else months,
        "statuses": statuses,
    }


def format_date_diagnostic(diagnostic):
    """One log line. It never includes the profile body."""
    diagnostic = diagnostic or {}
    dates = ",".join(diagnostic.get("date_strings") or []) or "none"
    intervals = ",".join(
        f"{item.get('date')}[{item.get('kind')}]" for item in (diagnostic.get("parsed_intervals") or [])
    ) or "none"
    excluded = ",".join(
        f"{item.get('date') or 'undated'}:{item.get('reason')}" for item in (diagnostic.get("excluded") or [])
    ) or "none"
    statuses = ",".join(diagnostic.get("statuses") or []) or "none"
    line = (
        f"section={bool(diagnostic.get('experience_section_detected'))} "
        f"entries={diagnostic.get('entries_extracted', 0)} "
        f"dates={dates} intervals={intervals} "
        f"counted={','.join(diagnostic.get('counted_ranges') or []) or 'none'} "
        f"excluded={excluded} "
        f"months={diagnostic.get('qualifying_months', 'unknown')} "
        f"status={statuses}"
    )
    return line[:500]


def evaluate_profile_qualification(profile_name, scraped_data, as_of=None, quality_score=None, quality_label="", tags=None):
    """Return QUALIFIED, REJECTED, or REVIEW_REQUIRED. Never promote a review to qualified."""
    as_of = as_of or date.today()
    scraped_data = scraped_data or {}
    headline = scraped_data.get("headline") or ""
    full_text = scraped_data.get("full_text") or ""
    combined = normalize_profile_text(f"{headline}\n{full_text}")
    capture = classify_experience_capture(scraped_data)
    if capture == "structured_card":
        sections = sections_from_profile_cards(scraped_data.get("sections") or {}, headline)
    else:
        sections = _split_sections(combined)
        if scraped_data.get("section_read") == "structured":
            card_sections = sections_from_profile_cards(scraped_data.get("sections") or {}, headline)
            for name in _SECTION_HEADERS:
                if name != "experience" and card_sections.get(name):
                    sections[name] = card_sections[name]
        if capture == "blank_card":
            sections["experience"] = ""
            sections["_experience_state"] = "blank"
        elif capture == "card_missing":
            sections["experience"] = ""
            sections["_experience_state"] = "absent"
        elif capture == "short_text":
            sections["experience"] = ""
            sections["_experience_state"] = "short_text"
    bounds = experience_bounds(scraped_data, capture)
    missing = []
    reason_codes = []

    if len(combined) < 20 and capture not in {"structured_card", "flat_experience"}:
        detailed = _capture_evidence(capture)
        return _result(
            DECISION_REVIEW,
            [detailed],
            "Profile text is empty or too thin to judge employment.",
            employment="unknown",
            education="unknown",
            months=None,
            role="unknown",
            missing=["profile_text"],
            score=quality_score,
            quality=quality_label,
            tags=tags,
            name=profile_name,
            date_evidence=[detailed],
            date_diagnostic={
                "experience_section_detected": False,
                "entries_extracted": 0,
                "date_strings": [],
                "parsed_intervals": [],
                "counted_ranges": [],
                "excluded": [],
                "qualifying_months": "unknown",
                "statuses": [detailed],
            },
            text_outcome="EMPTY_PROFILE",
            experience_bounds="unavailable",
        )

    education = classify_education_status(combined, sections, as_of=as_of)
    parsed = parse_employment_dates(combined, sections)
    employment = classify_current_employment(combined, sections, parsed, as_of=as_of)
    experience = calculate_qualifying_experience_months(parsed.get("spans") or [], as_of=as_of)
    role_source = _current_role_text(sections, parsed.get("spans") or [])
    role = classify_role_relevance(role_source or headline)
    if bounds == "open":
        evidence = parsed.setdefault("date_evidence", [])
        if DATE_CAPTURE_INCOMPLETE not in evidence:
            evidence.append(DATE_CAPTURE_INCOMPLETE)
    date_evidence = list(parsed.get("date_evidence") or [])
    if employment["status"] != "current" and DATE_NO_CURRENT_ROLE not in date_evidence:
        date_evidence.append(DATE_NO_CURRENT_ROLE)
    date_diagnostic = build_date_diagnostic(parsed, experience, employment["status"], sections)

    if education["status"] == "fresher":
        reason_codes.append("FRESHER")
    if education["status"] == "full_time_student" and EXCLUDE_FULL_TIME_STUDENTS:
        reason_codes.append("FULL_TIME_STUDENT")
    if education["status"] == "part_time_student" and not ALLOW_WORKING_PART_TIME_STUDENTS:
        reason_codes.append("PART_TIME_STUDENT_EXCLUDED")
    reason_codes.extend(education.get("reason_codes") or [])

    reason_codes.extend(employment.get("reason_codes") or [])
    reason_codes.extend(
        code for code in date_evidence
        if code != DATE_VALID
    )
    if parsed.get("invalid") or experience.get("invalid"):
        reason_codes.append("INVALID_DATES")
    if employment["status"] == "current" and experience.get("months") is None:
        reason_codes.append("MISSING_EMPLOYMENT_DATES")
        missing.append("employment_dates")
    if employment["status"] == "current" and experience.get("months") is not None and experience["months"] < MIN_QUALIFYING_MONTHS:
        reason_codes.append("INSUFFICIENT_EXPERIENCE")
    if employment["status"] in {"unknown", "headline_only"}:
        missing.append("current_employment")
    if education["status"] in {"unclear", "unknown"} and "UNCLEAR_EDUCATION" in (education.get("reason_codes") or []):
        missing.append("education_status")
    if role["status"] == "not_relevant":
        reason_codes.append("ROLE_NOT_RELEVANT")
    if role["status"] == "unknown":
        reason_codes.extend(role.get("reason_codes") or ["UNCLEAR_ROLE"])
        missing.append("current_role")

    # Deduplicate while preserving order.
    seen = set()
    ordered = []
    for code in reason_codes:
        if code not in seen:
            seen.add(code)
            ordered.append(code)

    hard_reject = {
        "FRESHER",
        "FULL_TIME_STUDENT",
        "PART_TIME_STUDENT_EXCLUDED",
        "UNEMPLOYED",
        "NOT_CURRENTLY_EMPLOYED",
        "INTERNSHIP_ONLY",
        "INSUFFICIENT_EXPERIENCE",
        "ROLE_NOT_RELEVANT",
    }
    review_codes = {
        "UNCLEAR_EDUCATION",
        "UNCLEAR_EMPLOYMENT",
        "MISSING_EMPLOYMENT_DATES",
        "HEADLINE_ONLY",
        "INVALID_DATES",
        "NONSTANDARD_EMPLOYMENT",
        "UNCLEAR_ROLE",
        "MIXED_CURRENT_ROLE",
        "EMPTY_PROFILE",
        DATE_MISSING_SECTION,
        DATE_MISSING_START,
        DATE_CURRENT_WITHOUT_START,
        DATE_UNPARSEABLE,
        DATE_CONFLICTING,
        DATE_NO_CURRENT_ROLE,
        DATE_YEAR_ONLY,
        DATE_SECTION_UNRESOLVED,
        DATE_BLANK_CARD,
        DATE_SHORT_TEXT,
        DATE_CAPTURE_INCOMPLETE,
    }
    # These rejects mean the captured Experience section was the whole section.
    # An open section can still hide a later role, so they stay observations.
    exhaustive_rejects = {
        "UNEMPLOYED",
        "NOT_CURRENTLY_EMPLOYED",
        "INTERNSHIP_ONLY",
        "INSUFFICIENT_EXPERIENCE",
        "ROLE_NOT_RELEVANT",
    }
    reject_hits = [code for code in ordered if code in hard_reject]
    if bounds == "open" or DATE_SECTION_UNRESOLVED in date_evidence:
        reject_hits = [code for code in reject_hits if code not in exhaustive_rejects]
    review_hits = [code for code in ordered if code in review_codes]

    months = experience.get("months")
    if reject_hits:
        decision = DECISION_REJECTED
        primary = reject_hits[0]
    elif review_hits or employment["status"] != "current" or role["status"] != "relevant" or months is None or months < MIN_QUALIFYING_MONTHS:
        decision = DECISION_REVIEW
        primary = (review_hits or ["INSUFFICIENT_EVIDENCE"])[0]
        if decision == DECISION_REVIEW and "INSUFFICIENT_EVIDENCE" not in ordered and not review_hits:
            ordered.append("INSUFFICIENT_EVIDENCE")
    else:
        # Part-time study is allowed only alongside verified current employment.
        if education["status"] == "part_time_student" and employment["status"] != "current":
            decision = DECISION_REVIEW
            primary = "UNCLEAR_EMPLOYMENT"
        else:
            decision = DECISION_QUALIFIED
            primary = "MEETS_MANDATORY_RULES"

    if quality_score is not None and quality_score >= 80 and decision != DECISION_QUALIFIED:
        # Score is metadata only. It must not change the decision.
        pass

    human = _human_reason(decision, primary, months, employment["status"], education["status"], role["status"])
    return _result(
        decision,
        ordered or [primary],
        human,
        employment=employment["status"],
        education=education["status"],
        months=months,
        role=role["status"],
        missing=sorted(set(missing)),
        score=quality_score,
        quality=quality_label,
        tags=tags,
        name=profile_name,
        date_evidence=date_evidence,
        date_diagnostic=date_diagnostic,
        experience_bounds=bounds,
    )


def employment_diagnostic_fixtures():
    """Synthetic employment text. These are not live profiles."""
    completed = "Education\nB.Tech\n2016 - 2020\n"
    return (
        {
            "name": "section absent",
            "headline": "Software Engineer at Acme",
            "full_text": "About\nSoftware Engineer at Acme since college.\n" + completed,
            "expect_status": DATE_MISSING_SECTION,
            "expect_months": "unknown",
            "expect_decision": DECISION_REVIEW,
        },
        {
            "name": "section without dates",
            "headline": "Software Engineer",
            "full_text": "Experience\nSoftware Engineer\nAcme · Full-time\n" + completed,
            "expect_status": DATE_MISSING_START,
            "expect_months": "unknown",
            "expect_decision": DECISION_REVIEW,
        },
        {
            "name": "jan 2024 present",
            "headline": "Software Engineer",
            "full_text": "Experience\nSoftware Engineer\nAcme · Full-time\nJan 2024 – Present\n" + completed,
            "expect_status": DATE_VALID,
            "expect_months": 24,
            "expect_decision": DECISION_QUALIFIED,
        },
        {
            "name": "year only",
            "headline": "Software Engineer",
            "full_text": "Experience\nSoftware Engineer\nAcme · Full-time\n2022 - Present\n" + completed,
            "expect_status": DATE_YEAR_ONLY,
            "expect_months": "unknown",
            "expect_decision": DECISION_REVIEW,
        },
        {
            "name": "education date beside a job",
            "headline": "Software Engineer",
            "full_text": (
                "Experience\nSoftware Engineer\nAcme · Full-time\nJan 2022 - Present\n"
                "Graduated\nJan 2016 - Dec 2020\nSkills\nPython\n"
            ),
            "expect_status": DATE_VALID,
            "expect_months": 48,
            "expect_decision": DECISION_QUALIFIED,
            "excluded_reason": "education_date",
        },
        {
            "name": "internship only",
            "headline": "Software Engineer",
            "full_text": (
                "Experience\nSoftware Engineer Intern\nAcme · Internship\n"
                "Jan 2024 - Present\nEducation\nB.Tech\n2018 - 2022\n"
            ),
            "expect_status": DATE_VALID,
            "expect_months": 0,
            "expect_decision": DECISION_REJECTED,
            "excluded_reason": "internship",
        },
        {
            "name": "overlapping jobs",
            "headline": "Software Engineer",
            "full_text": (
                "Experience\nSoftware Engineer\nAcme · Full-time\nJan 2023 - Present\n"
                "Backend Engineer\nBeta · Full-time\nJun 2024 - Present\n" + completed
            ),
            "expect_status": DATE_VALID,
            "expect_months": 36,
            "expect_decision": DECISION_QUALIFIED,
        },
        {
            "name": "conflicting dates",
            "headline": "Software Engineer",
            "full_text": "Experience\nSoftware Engineer\nAcme · Full-time\nDec 2024 - March 2023\n" + completed,
            "expect_status": DATE_CONFLICTING,
            "expect_months": "unknown",
            "expect_decision": DECISION_REVIEW,
        },
        {
            "name": "exactly 12 months",
            "headline": "Software Engineer",
            "full_text": "Experience\nSoftware Engineer\nAcme · Full-time\nJan 2025 - Present\n" + completed,
            "expect_status": DATE_VALID,
            "expect_months": 12,
            "expect_decision": DECISION_QUALIFIED,
        },
        {
            "name": "less than 12 months",
            "headline": "Software Engineer",
            "full_text": "Experience\nSoftware Engineer\nAcme · Full-time\nFeb 2025 - Present\n" + completed,
            "expect_status": DATE_VALID,
            "expect_months": 11,
            "expect_decision": DECISION_REJECTED,
        },
        {
            "name": "present without start",
            "headline": "Software Engineer",
            "full_text": "Experience\nSoftware Engineer\nAcme · Full-time\nPresent\n" + completed,
            "expect_status": DATE_CURRENT_WITHOUT_START,
            "expect_months": "unknown",
            "expect_decision": DECISION_REVIEW,
        },
    )


def diagnose_employment_fixtures():
    """Evaluate the synthetic fixtures. No network and no browser."""
    rows = []
    for fixture in employment_diagnostic_fixtures():
        result = evaluate_profile_qualification(
            "Asha Rao",
            {"headline": fixture["headline"], "full_text": fixture["full_text"]},
            as_of=date(2026, 1, 15),
        )
        rows.append((fixture, result))
    return rows


def _human_reason(decision, primary, months, employment, education, role):
    month_text = "unknown" if months is None else str(months)
    return (
        f"{decision}: {primary}. employment={employment}; education={education}; "
        f"qualifying_months={month_text}; role={role}."
    )


def _result(decision, reason_codes, reason, employment, education, months, role, missing, score, quality, tags, name, date_evidence=None, date_diagnostic=None, text_outcome="", experience_bounds="unavailable"):
    return {
        "decision": decision,
        "reason_codes": reason_codes,
        "reason": reason,
        "current_employment_status": employment,
        "education_status": education,
        "qualifying_experience_months": months,
        "role_relevance": role,
        "missing_evidence": missing,
        "date_evidence": list(date_evidence or []),
        "date_diagnostic": date_diagnostic or {},
        "text_outcome": text_outcome or "",
        "experience_bounds": experience_bounds or "unavailable",
        "score": score,
        "quality": quality or "",
        "tags": list(tags or []),
        "profile_name": name or "",
    }
