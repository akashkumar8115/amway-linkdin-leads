"""Offline section-boundary fixtures. No browser and no LinkedIn requests."""

from datetime import date

import profile_qualification as pq
import linkedin_bot

AS_OF = date(2026, 1, 15)


def _decide(body, headline="Software Engineer", sections=None, section_read=None):
    scraped = {"headline": headline, "full_text": body}
    if section_read:
        scraped["section_read"] = section_read
        scraped["sections"] = sections or {}
    return pq.evaluate_profile_qualification("Asha Rao", scraped, as_of=AS_OF)


def test_heading_on_its_own_line_still_qualifies():
    result = _decide(
        """
        Experience
        Software Engineer
        Acme · Full-time
        Jan 2024 - Present
        Education
        B.Tech
        2016 - 2020
        """
    )
    assert result["decision"] == pq.DECISION_QUALIFIED
    assert result["qualifying_experience_months"] == 24
    assert pq.DATE_VALID in result["date_evidence"]


def test_heading_and_job_on_the_same_line_are_not_treated_as_a_missing_section():
    result = _decide(
        """
        Experience Software Engineer
        Acme · Full-time
        Jan 2024 - Present
        Education
        B.Tech
        Jan 2016 - Dec 2020
        """
    )
    assert result["qualifying_experience_months"] == 24
    assert result["decision"] == pq.DECISION_QUALIFIED
    assert pq.DATE_MISSING_SECTION not in result["date_evidence"]
    assert "jan 2016 - dec 2020" not in result["date_diagnostic"]["date_strings"]


def test_multiple_jobs_after_an_inline_heading():
    result = _decide(
        """
        Experience Software Engineer
        Acme · Full-time
        Jan 2020 - Jan 2022
        Backend Engineer
        Beta · Full-time
        Jan 2023 - Present
        Education
        B.Tech
        2016 - 2020
        """
    )
    assert result["qualifying_experience_months"] == 60
    assert len(result["date_diagnostic"]["parsed_intervals"]) == 2
    assert result["decision"] == pq.DECISION_QUALIFIED


def test_education_dates_before_and_after_experience_are_not_jobs():
    before = _decide(
        """
        Education
        B.Tech
        Jan 2016 - Dec 2020
        Experience
        Software Engineer
        Acme · Full-time
        Jan 2022 - Present
        Skills
        Python
        """
    )
    after = _decide(
        """
        Experience
        Software Engineer
        Acme · Full-time
        Jan 2022 - Present
        Education
        B.Tech
        Jan 2016 - Dec 2020
        """
    )
    for result in (before, after):
        assert result["qualifying_experience_months"] == 48
        assert result["decision"] == pq.DECISION_QUALIFIED
        assert "jan 2016 - dec 2020" not in result["date_diagnostic"]["date_strings"]


def test_no_experience_section_stays_missing_when_other_sections_are_clear():
    result = _decide(
        """
        About
        Builds backend services.
        Education
        B.Tech
        Jan 2016 - Dec 2020
        """
    )
    assert result["qualifying_experience_months"] is None
    assert pq.DATE_MISSING_SECTION in result["date_evidence"]
    assert pq.DATE_SECTION_UNRESOLVED not in result["date_evidence"]
    assert result["decision"] == pq.DECISION_REVIEW


def test_dates_without_any_section_boundary_are_unresolved_not_zero():
    result = _decide("Software Engineer\nAcme\nJan 2024 - Present")
    assert result["qualifying_experience_months"] is None
    assert pq.DATE_SECTION_UNRESOLVED in result["date_evidence"]
    assert pq.DATE_MISSING_SECTION not in result["date_evidence"]
    assert pq.DATE_VALID not in result["date_evidence"]
    assert result["date_diagnostic"]["parsed_intervals"] == []
    assert "jan 2024 - present" in result["date_diagnostic"]["date_strings"]
    assert result["decision"] == pq.DECISION_REVIEW


def test_inline_experience_without_dates_stays_unknown():
    result = _decide(
        """
        Experience Software Engineer
        Acme · Full-time
        Education
        B.Tech
        2016 - 2020
        """
    )
    assert result["qualifying_experience_months"] is None
    assert pq.DATE_MISSING_START in result["date_evidence"]
    assert result["decision"] == pq.DECISION_REVIEW


def test_inline_present_without_a_start_date_is_unknown():
    result = _decide(
        """
        Experience Software Engineer
        Acme · Full-time
        Present
        Education
        B.Tech
        2016 - 2020
        """
    )
    assert result["qualifying_experience_months"] is None
    assert pq.DATE_CURRENT_WITHOUT_START in result["date_evidence"]
    assert result["decision"] != pq.DECISION_QUALIFIED


def test_inline_internship_is_not_qualifying_employment():
    result = _decide(
        """
        Experience Software Engineer Intern
        Acme · Internship
        Jan 2024 - Present
        Education
        B.Tech
        2018 - 2022
        """
    )
    assert result["qualifying_experience_months"] == 0
    assert result["decision"] == pq.DECISION_REJECTED
    assert "INTERNSHIP_ONLY" in result["reason_codes"]


def test_mixed_experience_and_education_on_one_line_is_unresolved():
    result = _decide("Experience Education Jan 2024 - Present 2016 - 2020")
    assert result["qualifying_experience_months"] is None
    assert pq.DATE_SECTION_UNRESOLVED in result["date_evidence"]
    assert result["decision"] == pq.DECISION_REVIEW
    rendered = pq.format_date_diagnostic(result["date_diagnostic"])
    assert "Jan 2024" not in result["date_diagnostic"]["date_strings"] or result["decision"] != pq.DECISION_QUALIFIED
    assert "user@" not in rendered


def test_experience_with_phrase_is_not_a_section_heading():
    result = _decide(
        """
        About
        Experience with teaching and mentoring.
        Education
        B.Tech
        2016 - 2020
        """
    )
    assert pq.DATE_VALID not in result["date_evidence"]
    assert result["decision"] != pq.DECISION_QUALIFIED


def test_structured_cards_separate_experience_from_education():
    result = _decide(
        "Jan 2016 - Dec 2020 padding so the flat text is not the source of truth",
        sections={
            "experience": "Software Engineer\nAcme · Full-time\nJan 2024 - Present",
            "education": "B.Tech\nJan 2016 - Dec 2020",
        },
        section_read="structured",
    )
    assert result["qualifying_experience_months"] == 24
    assert result["experience_bounds"] == "open"
    assert result["decision"] == pq.DECISION_REVIEW
    assert pq.DATE_CAPTURE_INCOMPLETE in result["date_evidence"]
    assert "jan 2016 - dec 2020" not in result["date_diagnostic"]["date_strings"]


def test_structured_cards_without_an_experience_card_are_absent():
    result = _decide(
        "Jan 2024 - Present\nThis flat date must not be promoted to a job.",
        sections={"education": "B.Tech\nJan 2016 - Dec 2020"},
        section_read="structured",
    )
    assert result["qualifying_experience_months"] is None
    assert pq.DATE_MISSING_SECTION in result["date_evidence"]
    assert pq.DATE_VALID not in result["date_evidence"]
    assert result["decision"] == pq.DECISION_REVIEW


def test_empty_experience_card_is_an_extraction_gap():
    result = _decide(
        "Software Engineer at Acme with enough surrounding profile text.",
        sections={"experience": "   ", "education": "B.Tech\n2016 - 2020"},
        section_read="structured",
    )
    assert result["qualifying_experience_months"] is None
    assert pq.DATE_BLANK_CARD in result["date_evidence"]
    assert pq.DATE_MISSING_SECTION not in result["date_evidence"]
    assert result["decision"] == pq.DECISION_REVIEW


class _FakeDriver:
    def __init__(self, payload):
        self.payload = payload

    def execute_script(self, script):
        assert "click" not in script.lower()
        return self.payload


def test_section_reader_returns_cards_without_clicking():
    cards = linkedin_bot.read_profile_section_cards(_FakeDriver({
        "sawAnchor": True,
        "found": {
            "experience": "Software Engineer\nJan 2024 - Present",
            "education": "B.Tech\n2016 - 2020",
        },
    }))
    assert "Jan 2024 - Present" in cards["experience"]
    assert linkedin_bot.read_profile_section_cards(_FakeDriver({"sawAnchor": False, "found": {}})) is None
