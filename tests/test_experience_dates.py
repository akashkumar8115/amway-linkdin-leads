"""Local date fixtures. No browser and no LinkedIn requests."""

from datetime import date
from pathlib import Path

import profile_diagnostics as diag
import profile_qualification as pq

AS_OF = date(2026, 1, 15)
ROOT = Path(__file__).resolve().parents[1]


def _decide(body, headline="Software Engineer", as_of=AS_OF):
    return pq.evaluate_profile_qualification(
        "Asha Rao",
        {"headline": headline, "full_text": body},
        as_of=as_of,
    )


def test_month_to_present_counts_calendar_months_without_using_the_day():
    result = _decide(
        """
        Experience
        Software Engineer
        Acme · Full-time
        Jan 2024 – Present
        Education
        B.Tech
        2016 - 2020
        """
    )
    assert result["qualifying_experience_months"] == 24
    assert result["date_evidence"] == [pq.DATE_VALID]
    assert result["decision"] == pq.DECISION_QUALIFIED


def test_closed_month_range_does_not_invent_a_current_role():
    result = _decide(
        """
        Experience
        Software Engineer
        Acme · Full-time
        March 2023 - December 2024
        Education
        B.Tech
        2016 - 2020
        """,
        headline="",
    )
    assert result["qualifying_experience_months"] == 21
    assert pq.DATE_VALID in result["date_evidence"]
    assert pq.DATE_NO_CURRENT_ROLE in result["date_evidence"]
    assert result["decision"] == pq.DECISION_REJECTED
    assert "NOT_CURRENTLY_EMPLOYED" in result["reason_codes"]


def test_year_only_present_is_not_rewritten_as_january():
    result = _decide(
        """
        Experience
        Software Engineer
        Acme · Full-time
        2022 - Present
        Education
        B.Tech
        2016 - 2020
        """
    )
    assert result["qualifying_experience_months"] is None
    assert pq.DATE_YEAR_ONLY in result["date_evidence"]
    assert pq.DATE_VALID not in result["date_evidence"]
    assert result["decision"] == pq.DECISION_REVIEW


def test_present_without_a_start_date_is_not_zero_experience():
    result = _decide(
        """
        Experience
        Software Engineer
        Acme · Full-time
        Present
        Education
        B.Tech
        2016 - 2020
        """
    )
    assert result["qualifying_experience_months"] is None
    assert pq.DATE_CURRENT_WITHOUT_START in result["date_evidence"]
    assert pq.DATE_NO_CURRENT_ROLE in result["date_evidence"]
    assert result["decision"] == pq.DECISION_REVIEW


def test_missing_experience_section_is_not_stored_as_zero():
    result = _decide(
        """
        About
        Software Engineer at Acme since college.
        Education
        B.Tech
        Jan 2016 - Dec 2020
        """,
        headline="Software Engineer at Acme",
    )
    assert result["qualifying_experience_months"] is None
    assert pq.DATE_MISSING_SECTION in result["date_evidence"]
    assert pq.DATE_NO_CURRENT_ROLE in result["date_evidence"]
    assert result["decision"] == pq.DECISION_REVIEW
    assert result["current_employment_status"] != "current"


def test_experience_heading_without_dates_reports_a_missing_start():
    result = _decide(
        """
        Experience
        Software Engineer
        Acme · Full-time
        Education
        B.Tech
        Jan 2016 - Dec 2020
        """
    )
    assert result["qualifying_experience_months"] is None
    assert pq.DATE_MISSING_START in result["date_evidence"]
    assert result["decision"] == pq.DECISION_REVIEW


def test_education_dates_are_not_employment_dates():
    parsed = pq.parse_employment_dates(
        """
        Experience
        Software Engineer
        Acme
        Education
        B.Tech
        Jan 2016 - Dec 2020
        """
    )
    assert parsed["spans"] == []
    assert pq.DATE_MISSING_START in parsed["date_evidence"]
    assert pq.DATE_VALID not in parsed["date_evidence"]


def test_overlapping_jobs_count_the_covered_months_once():
    result = pq.calculate_qualifying_experience_months(
        [
            {
                "start": date(2023, 1, 1),
                "end": None,
                "is_current": True,
                "start_precision": "month",
                "end_precision": "present",
                "invalid": False,
                "kind": "full_time",
                "month_known": True,
            },
            {
                "start": date(2024, 6, 1),
                "end": None,
                "is_current": True,
                "start_precision": "month",
                "end_precision": "present",
                "invalid": False,
                "kind": "full_time",
                "month_known": True,
            },
        ],
        as_of=date(2026, 1, 15),
    )
    assert result["months"] == 36
    assert result["counted_spans"] == 2


def test_employment_gaps_are_not_filled_in():
    result = _decide(
        """
        Experience
        Software Engineer
        Acme · Full-time
        Jan 2020 - Jan 2021
        Software Engineer
        Beta · Full-time
        Jan 2023 - Present
        Education
        B.Tech
        2014 - 2018
        """,
        as_of=date(2025, 1, 15),
    )
    assert result["qualifying_experience_months"] == 36
    assert pq.DATE_VALID in result["date_evidence"]


def test_internship_only_history_parses_dates_and_counts_zero_qualifying_months():
    result = _decide(
        """
        Experience
        Software Engineer Intern
        Acme · Internship
        Jan 2024 - Present
        Education
        B.Tech
        2018 - 2022
        """
    )
    assert result["qualifying_experience_months"] == 0
    assert pq.DATE_VALID in result["date_evidence"]
    assert result["decision"] == pq.DECISION_REJECTED
    assert "INTERNSHIP_ONLY" in result["reason_codes"]


def test_conflicting_dates_stay_unknown_instead_of_zero():
    result = _decide(
        """
        Experience
        Software Engineer
        Acme · Full-time
        Dec 2024 - March 2023
        Education
        B.Tech
        2016 - 2020
        """
    )
    assert result["qualifying_experience_months"] is None
    assert pq.DATE_CONFLICTING in result["date_evidence"]
    assert pq.DATE_VALID not in result["date_evidence"]
    assert result["decision"] == pq.DECISION_REVIEW


def test_unparseable_date_stays_unknown_instead_of_zero():
    result = _decide(
        """
        Experience
        Software Engineer
        Acme · Full-time
        Jan 2024 - Febuary 2025
        Education
        B.Tech
        2016 - 2020
        """
    )
    assert result["qualifying_experience_months"] is None
    assert pq.DATE_UNPARSEABLE in result["date_evidence"]
    assert result["decision"] == pq.DECISION_REVIEW


def test_exactly_twelve_months_qualifies_and_eleven_does_not():
    twelve = _decide(
        """
        Experience
        Software Engineer
        Acme · Full-time
        Jan 2025 - Present
        Education
        B.Tech
        2016 - 2020
        """
    )
    eleven = _decide(
        """
        Experience
        Software Engineer
        Acme · Full-time
        Feb 2025 - Present
        Education
        B.Tech
        2016 - 2020
        """
    )
    same_month = _decide(
        """
        Experience
        Software Engineer
        Acme · Full-time
        Jan 2026 - Present
        Education
        B.Tech
        2016 - 2020
        """,
        as_of=date(2026, 1, 15),
    )
    assert twelve["qualifying_experience_months"] == 12
    assert twelve["decision"] == pq.DECISION_QUALIFIED
    assert eleven["qualifying_experience_months"] == 11
    assert eleven["decision"] == pq.DECISION_REJECTED
    assert same_month["qualifying_experience_months"] == 0
    assert pq.DATE_VALID in same_month["date_evidence"]
    assert same_month["decision"] == pq.DECISION_REJECTED


def test_day_boundary_subtracts_one_month_only_when_both_days_are_known():
    earlier_day = pq.calculate_qualifying_experience_months(
        [{
            "start": date(2025, 1, 15),
            "end": date(2026, 1, 14),
            "is_current": False,
            "start_precision": "day",
            "end_precision": "day",
            "invalid": False,
            "kind": "full_time",
            "month_known": True,
        }],
        as_of=date(2026, 1, 15),
    )
    same_day = pq.calculate_qualifying_experience_months(
        [{
            "start": date(2025, 1, 15),
            "end": date(2026, 1, 15),
            "is_current": False,
            "start_precision": "day",
            "end_precision": "day",
            "invalid": False,
            "kind": "full_time",
            "month_known": True,
        }],
        as_of=date(2026, 1, 15),
    )
    assert earlier_day["months"] == 11
    assert same_day["months"] == 12


def test_linkedin_duration_suffix_does_not_hide_the_range():
    result = _decide(
        """
        Experience
        Software Engineer
        Acme · Full-time
        Jan 2024 - Present · 2 yrs
        Education
        B.Tech
        2016 - 2020
        """
    )
    assert result["qualifying_experience_months"] == 24
    assert result["decision"] == pq.DECISION_QUALIFIED


def test_chat_handler_labels_do_not_treat_bare_true_as_sent():
    contract = diag.try_send_message_contract()
    assert "Ambiguous" in contract["true"]
    assert diag.diagnostic_chat_outcome(type_result="sent") == diag.SENT_CONFIRMED
    assert diag.diagnostic_chat_outcome(type_result="skipped") == diag.USER_DECLINED
    assert diag.diagnostic_chat_outcome(type_result="skip_lead") == diag.USER_DECLINED
    assert diag.diagnostic_chat_outcome(type_result="pending_review") == diag.CONFIRMATION_TIMEOUT
    assert diag.diagnostic_chat_outcome(type_result="send_uncertain") == diag.SEND_UNCERTAIN
    assert diag.diagnostic_chat_outcome(decision_action="wait") == diag.FUNNEL_SKIP
    assert diag.diagnostic_chat_outcome(legacy_return=False) == diag.UI_NOT_READY
    assert diag.diagnostic_chat_outcome(legacy_return="inmail") == diag.UI_NOT_READY
    assert diag.diagnostic_chat_outcome(legacy_return=True) == diag.SEND_UNCERTAIN
    assert diag.diagnostic_chat_outcome(exception_type="RuntimeError") == diag.CHAT_ERROR
    source = (ROOT / "linkedin_bot.py").read_text(encoding="utf-8")
    assert diag.try_send_message_callers(source) == ["process_profile"]


def test_employment_diagnostics_keep_missing_dates_unknown():
    for fixture, result in pq.diagnose_employment_fixtures():
        diagnostic = result["date_diagnostic"]
        assert fixture["expect_status"] in diagnostic["statuses"]
        assert diagnostic["qualifying_months"] == fixture["expect_months"]
        assert result["decision"] == fixture["expect_decision"]
        if fixture["expect_months"] == "unknown":
            assert result["qualifying_experience_months"] is None
            assert result["decision"] != pq.DECISION_QUALIFIED
        if fixture.get("excluded_reason"):
            assert any(item["reason"] == fixture["excluded_reason"] for item in diagnostic["excluded"])
        if fixture["name"] == "present without start":
            assert "present" in diagnostic["date_strings"]
        rendered = pq.format_date_diagnostic(diagnostic)
        assert fixture["full_text"] not in rendered
        assert "Acme" not in rendered


def test_overlap_is_one_counted_range():
    fixture, result = next(
        item for item in pq.diagnose_employment_fixtures() if item[0]["name"] == "overlapping jobs"
    )
    diagnostic = result["date_diagnostic"]
    assert len(diagnostic["parsed_intervals"]) == 2
    assert len(diagnostic["counted_ranges"]) == 1
    assert result["qualifying_experience_months"] == 36


def test_diagnostic_line_omits_contact_text():
    result = _decide(
        """
        Experience
        Software Engineer
        user@example.com 9999999999
        Jan 2024 - Present
        Education
        B.Tech
        2016 - 2020
        """
    )
    rendered = pq.format_date_diagnostic(result["date_diagnostic"])
    assert "user@example.com" not in rendered
    assert "9999999999" not in rendered
    assert "jan 2024 - present" in rendered
    assert result["qualifying_experience_months"] == 24

