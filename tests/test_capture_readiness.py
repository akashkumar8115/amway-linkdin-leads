"""Capture-status checks. Offline fixtures only; qualification rules are not changed here."""

import inspect
from datetime import date

import linkedin_bot
import profile_qualification as pq

AS_OF = date(2026, 1, 15)


def _evaluate(scraped):
    return pq.evaluate_profile_qualification("Asha Rao", scraped, as_of=AS_OF)


def test_empty_page_text_is_not_loaded_and_not_qualified():
    scraped = {"headline": "", "full_text": ""}
    result = _evaluate(scraped)
    assert pq.classify_experience_capture(scraped) == "short_text"
    assert linkedin_bot.main_text_is_too_thin(scraped) is True
    assert result["decision"] == pq.DECISION_REVIEW
    assert result["qualifying_experience_months"] is None
    assert result["text_outcome"] == "EMPTY_PROFILE"
    assert pq.DATE_SHORT_TEXT in result["date_evidence"]
    assert "EMPTY_PROFILE" not in result["reason_codes"]
    assert pq.DATE_VALID not in result["date_evidence"]
    assert result["decision"] != pq.DECISION_QUALIFIED


def test_page_not_loaded_follows_raw_text_length_not_a_load_signal():
    """The status is full_text under 50 characters with no recognized section."""
    short = {"headline": "Software Engineer at Acme", "full_text": "a" * 49}
    boundary = {"headline": "", "full_text": " " * 50}
    assert pq.classify_experience_capture(short) == "short_text"
    assert pq.classify_experience_capture(boundary) == "experience_absent"
    short_result = _evaluate(short)
    boundary_result = _evaluate(boundary)
    assert short_result["decision"] == pq.DECISION_REVIEW
    assert pq.DATE_SHORT_TEXT in short_result["date_evidence"]
    assert "PAGE_TEXT_NOT_LOADED" not in short_result["date_evidence"]
    assert short_result["qualifying_experience_months"] is None
    assert boundary_result["decision"] == pq.DECISION_REVIEW
    assert pq.DATE_MISSING_SECTION in boundary_result["date_evidence"]
    assert pq.DATE_SHORT_TEXT not in boundary_result["date_evidence"]
    assert boundary_result["qualifying_experience_months"] is None


def test_short_bounded_experience_text_is_still_qualified():
    scraped = {"headline": "SDE", "full_text": "Experience\nSDE\nJan 2022 - Present"}
    assert len(scraped["full_text"]) < 50
    assert pq.classify_experience_capture(scraped) == "flat_experience"
    assert linkedin_bot.main_text_is_too_thin(scraped) is False
    result = _evaluate(scraped)
    assert result["experience_bounds"] == "open"
    assert result["decision"] == pq.DECISION_REVIEW
    assert pq.DATE_CAPTURE_INCOMPLETE in result["date_evidence"]
    assert result["qualifying_experience_months"] == 48
    assert pq.DATE_SHORT_TEXT not in result["date_evidence"]


def test_delayed_experience_heading_without_dates_stays_in_review():
    scraped = {
        "headline": "Software Engineer at Acme",
        "full_text": "Experience\nSoftware Engineer\nAcme · Full-time",
    }
    assert pq.classify_experience_capture(scraped) == "flat_experience"
    result = _evaluate(scraped)
    assert result["decision"] == pq.DECISION_REVIEW
    assert result["qualifying_experience_months"] is None
    assert pq.DATE_MISSING_START in result["date_evidence"]
    assert pq.DATE_VALID not in result["date_evidence"]


def test_incomplete_page_without_anchors_cannot_qualify():
    scraped = {
        "headline": "Software Engineer at Acme",
        "full_text": "About\nBuilds backend services for a startup team.",
    }
    assert pq.classify_experience_capture(scraped) == "experience_absent"
    result = _evaluate(scraped)
    assert result["decision"] == pq.DECISION_REVIEW
    assert result["qualifying_experience_months"] is None
    assert pq.DATE_MISSING_SECTION in result["date_evidence"]
    assert pq.DATE_SHORT_TEXT not in result["date_evidence"]


def test_blank_experience_card_stays_blank_when_flat_text_has_no_section():
    scraped = {
        "headline": "Software Engineer at Acme",
        "full_text": "About\nOpen to work since Jan 2020.",
        "section_read": "structured",
        "sections": {"experience": "   ", "about": "Open to work since Jan 2020."},
    }
    assert pq.classify_experience_capture(scraped) == "blank_card"
    assert linkedin_bot.main_text_is_too_thin(scraped) is False
    result = _evaluate(scraped)
    assert result["decision"] == pq.DECISION_REVIEW
    assert result["qualifying_experience_months"] is None
    assert pq.DATE_BLANK_CARD in result["date_evidence"]
    assert pq.DATE_MISSING_SECTION not in result["date_evidence"]
    assert pq.DATE_SHORT_TEXT not in result["date_evidence"]
    assert pq.DATE_VALID not in result["date_evidence"]


def test_missing_experience_anchor_does_not_count_other_card_dates():
    scraped = {
        "headline": "Software Engineer at Acme",
        "full_text": "Education\nB.Tech\nJan 2022 - Present",
        "section_read": "structured",
        "sections": {"education": "B.Tech\nJan 2022 - Present", "about": "Student"},
    }
    assert "experience" not in scraped["sections"]
    assert pq.classify_experience_capture(scraped) == "card_missing"
    result = _evaluate(scraped)
    assert result["decision"] != pq.DECISION_QUALIFIED
    assert result["qualifying_experience_months"] is None
    assert pq.DATE_MISSING_SECTION in result["date_evidence"]
    assert pq.DATE_VALID not in result["date_evidence"]
    assert pq.DATE_BLANK_CARD not in result["date_evidence"]


def test_unbounded_date_stays_unresolved_until_the_short_text_return():
    surrounded = {"headline": "Software Engineer at Acme", "full_text": "Jan 2022 - Present"}
    tiny = {"headline": "", "full_text": "Jan 2022 - Present"}
    blank_and_empty = {
        "headline": "",
        "full_text": "",
        "section_read": "structured",
        "sections": {"experience": " "},
    }
    surrounded_result = _evaluate(surrounded)
    tiny_result = _evaluate(tiny)
    blank_result = _evaluate(blank_and_empty)
    assert pq.classify_experience_capture(surrounded) == "flat_unresolved"
    assert surrounded_result["decision"] == pq.DECISION_REVIEW
    assert surrounded_result["qualifying_experience_months"] is None
    assert pq.DATE_SECTION_UNRESOLVED in surrounded_result["date_evidence"]
    assert pq.DATE_VALID not in surrounded_result["date_evidence"]
    # Combined text under 20 characters adds EMPTY_PROFILE separately.
    assert pq.classify_experience_capture(tiny) == "flat_unresolved"
    assert pq.classify_experience_capture(blank_and_empty) == "blank_card"
    assert tiny_result["decision"] == pq.DECISION_REVIEW
    assert blank_result["decision"] == pq.DECISION_REVIEW
    assert tiny_result["qualifying_experience_months"] is None
    assert blank_result["qualifying_experience_months"] is None
    assert tiny_result["text_outcome"] == "EMPTY_PROFILE"
    assert blank_result["text_outcome"] == "EMPTY_PROFILE"
    assert pq.DATE_SECTION_UNRESOLVED in tiny_result["date_evidence"]
    assert pq.DATE_BLANK_CARD in blank_result["date_evidence"]
    assert pq.DATE_MISSING_SECTION not in tiny_result["date_evidence"]
    assert pq.DATE_MISSING_SECTION not in blank_result["date_evidence"]
    assert "EMPTY_PROFILE" not in tiny_result["reason_codes"]
    assert "EMPTY_PROFILE" not in blank_result["reason_codes"]


def test_captured_fragment_cannot_qualify_without_twelve_current_months():
    under = {
        "headline": "",
        "full_text": "Experience\nSoftware Engineer\nFeb 2025 - Present",
        "section_read": "structured",
        "sections": {"experience": "Software Engineer\nFeb 2025 - Present"},
    }
    student = {
        "headline": "Software Engineer",
        "full_text": "Experience\nSoftware Engineer\nJan 2022 - Present\nEducation\nB.Tech\n2022 - Present",
    }
    under_result = _evaluate(under)
    student_result = _evaluate(student)
    assert under_result["experience_bounds"] == "open"
    assert under_result["decision"] == pq.DECISION_REVIEW
    assert pq.DATE_CAPTURE_INCOMPLETE in under_result["date_evidence"]
    assert under_result["qualifying_experience_months"] == 11
    assert student_result["decision"] == pq.DECISION_REJECTED
    assert "FULL_TIME_STUDENT" in student_result["reason_codes"]


def test_qualification_record_omits_the_profile_body():
    private = "private-note-should-not-be-stored"
    scraped = {
        "headline": "Software Engineer at Acme",
        "full_text": f"About\n{private}\nBuilds services.",
    }
    result = _evaluate(scraped)
    diagnostic = pq.format_date_diagnostic(result["date_diagnostic"])
    assert private not in diagnostic
    assert private not in result["reason"]
    assert "full_text" not in result
    assert len(diagnostic) <= 500


def test_closed_experience_section_still_uses_the_existing_qualification_rules():
    closed_current = {
        "headline": "Software Engineer",
        "full_text": "Experience\nSoftware Engineer\nAcme · Full-time\nJan 2022 - Present\nEducation\nB.Tech\n2016 - 2020",
    }
    closed_past = {
        "headline": "Software Engineer",
        "full_text": "Experience\nSoftware Engineer\nAcme · Full-time\nJan 2018 - Jan 2022\nEducation\nB.Tech\n2014 - 2018",
    }
    closed_short = {
        "headline": "Software Engineer",
        "full_text": "Experience\nSoftware Engineer\nAcme · Full-time\nFeb 2025 - Present\nSkills\nPython",
    }
    current = _evaluate(closed_current)
    past = _evaluate(closed_past)
    short = _evaluate(closed_short)
    assert current["experience_bounds"] == "closed"
    assert current["decision"] == pq.DECISION_QUALIFIED
    assert current["qualifying_experience_months"] == 48
    assert past["experience_bounds"] == "closed"
    assert past["decision"] == pq.DECISION_REJECTED
    assert "NOT_CURRENTLY_EMPLOYED" in past["reason_codes"]
    assert short["experience_bounds"] == "closed"
    assert short["decision"] == pq.DECISION_REJECTED
    assert short["qualifying_experience_months"] == 11


def test_sibling_card_does_not_make_an_open_experience_card_complete():
    scraped = {
        "headline": "Software Engineer",
        "full_text": "x",
        "section_read": "structured",
        "sections": {
            "experience": "Software Engineer\nAcme · Full-time\nJan 2022 - Present",
            "education": "B.Tech\n2016 - 2020",
        },
    }
    result = _evaluate(scraped)
    assert result["experience_bounds"] == "open"
    assert result["decision"] == pq.DECISION_REVIEW
    assert pq.DATE_CAPTURE_INCOMPLETE in result["date_evidence"]
    assert result["qualifying_experience_months"] == 48


def test_experience_card_does_not_count_about_or_education_dates():
    separated = {
        "headline": "",
        "full_text": "",
        "section_read": "structured",
        "sections": {
            "experience": (
                "Software Engineer\nAcme · Full-time\nJan 2022 - Present\n"
                "Education\nB.Tech\nJan 2018 - May 2022"
            ),
        },
    }
    degree_without_header = {
        "headline": "Software Engineer",
        "full_text": (
            "Experience\nSoftware Engineer\nAcme · Full-time\nJan 2022 - Present\n"
            "B.Tech\nJan 2018 - May 2022\nSkills\nPython"
        ),
    }
    about_date = {
        "headline": "Software Engineer",
        "full_text": (
            "Experience\nSoftware Engineer\nAcme · Full-time\nJan 2022 - Present\n"
            "About the team since Jan 2010 - Present\nSkills\nPython"
        ),
    }
    mixed = {
        "headline": "",
        "full_text": "x",
        "section_read": "structured",
        "sections": {"experience": "Experience Education Jan 2022 - Present"},
    }
    separated_result = _evaluate(separated)
    degree_result = _evaluate(degree_without_header)
    about_result = _evaluate(about_date)
    mixed_result = _evaluate(mixed)
    assert separated_result["experience_bounds"] == "closed"
    assert separated_result["decision"] == pq.DECISION_QUALIFIED
    assert separated_result["qualifying_experience_months"] == 48
    assert "jan 2018 - may 2022" not in separated_result["date_diagnostic"]["date_strings"]
    assert degree_result["decision"] == pq.DECISION_QUALIFIED
    assert degree_result["qualifying_experience_months"] == 48
    assert "jan 2018 - may 2022" not in degree_result["date_diagnostic"]["counted_ranges"]
    assert about_result["qualifying_experience_months"] == 48
    assert about_result["decision"] == pq.DECISION_QUALIFIED
    assert not any("2010" in item for item in about_result["date_diagnostic"]["counted_ranges"])
    assert mixed_result["decision"] == pq.DECISION_REVIEW
    assert mixed_result["qualifying_experience_months"] is None
    assert pq.DATE_SECTION_UNRESOLVED in mixed_result["date_evidence"]
    assert pq.DATE_VALID not in mixed_result["date_evidence"]


def test_profile_scrape_still_uses_the_existing_read_only_capture():
    source = inspect.getsource(linkedin_bot.scrape_profile_data)
    script = linkedin_bot.PROFILE_SECTION_JS
    assert "scrollBy(0, 500)" in source
    assert "getElementById" in script
    assert ".click(" not in script
