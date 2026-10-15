"""Pipeline checks. Offline fixtures only; no browser and no outreach."""

from datetime import date

import profile_qualification as pq
import linkedin_bot

AS_OF = date(2026, 1, 15)


def _flat(body, headline="Software Engineer"):
    return pq.evaluate_profile_qualification(
        "Asha Rao",
        {"headline": headline, "full_text": body},
        as_of=AS_OF,
    )


def test_twelve_and_more_than_twelve_verified_months_qualify():
    twelve = _flat(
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
    longer = _flat(
        """
        Experience
        Software Engineer
        Acme · Full-time
        Jan 2022 - Present
        Education
        B.Tech
        2016 - 2020
        """
    )
    assert twelve["qualifying_experience_months"] == 12
    assert twelve["decision"] == pq.DECISION_QUALIFIED
    assert longer["qualifying_experience_months"] == 48
    assert longer["decision"] == pq.DECISION_QUALIFIED


def test_under_twelve_months_is_rejected():
    result = _flat(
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
    assert result["qualifying_experience_months"] == 11
    assert result["decision"] == pq.DECISION_REJECTED


def test_past_employment_without_a_current_role_is_rejected():
    result = _flat(
        """
        Experience
        Software Engineer
        Acme · Full-time
        Jan 2018 - Jan 2022
        Education
        B.Tech
        2014 - 2018
        """,
        headline="",
    )
    assert result["decision"] == pq.DECISION_REJECTED
    assert "NOT_CURRENTLY_EMPLOYED" in result["reason_codes"]


def test_active_student_and_fresher_are_rejected():
    student = _flat(
        """
        Experience
        Software Engineer
        Acme · Full-time
        Jan 2020 - Present
        Education
        B.Tech
        Currently pursuing B.Tech
        2023 - Present
        """
    )
    fresher = _flat(
        """
        About
        Fresher looking for my first job
        Education
        B.Tech
        2022 - 2026
        """,
        headline="",
    )
    assert student["decision"] == pq.DECISION_REJECTED
    assert "FULL_TIME_STUDENT" in student["reason_codes"]
    assert fresher["decision"] == pq.DECISION_REJECTED
    assert "FRESHER" in fresher["reason_codes"]


def test_missing_section_missing_dates_and_unresolved_boundary_stay_in_review():
    missing = _flat(
        """
        About
        Builds backend services.
        Education
        B.Tech
        Jan 2016 - Dec 2020
        """
    )
    no_dates = _flat(
        """
        Experience
        Software Engineer
        Acme · Full-time
        Education
        B.Tech
        2016 - 2020
        """
    )
    unresolved = _flat("Software Engineer\nAcme\nJan 2024 - Present")
    conflict = _flat(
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
    for result in (missing, no_dates, unresolved, conflict):
        assert result["decision"] == pq.DECISION_REVIEW
        assert result["qualifying_experience_months"] is None
    assert pq.DATE_MISSING_SECTION in missing["date_evidence"]
    assert pq.DATE_MISSING_START in no_dates["date_evidence"]
    assert pq.DATE_SECTION_UNRESOLVED in unresolved["date_evidence"]
    assert pq.DATE_CONFLICTING in conflict["date_evidence"]


def test_education_dates_and_about_dates_do_not_qualify():
    mixed = _flat(
        """
        Education
        B.Tech
        Jan 2016 - Dec 2020
        Experience
        Software Engineer
        Acme · Full-time
        Jan 2024 - Present
        Skills
        Python
        """
    )
    about = _flat(
        """
        About
        Shipped a campus project Jan 2020 - Present
        Education
        B.Tech
        2016 - 2020
        """
    )
    assert mixed["qualifying_experience_months"] == 24
    assert mixed["decision"] == pq.DECISION_QUALIFIED
    assert "jan 2016 - dec 2020" not in mixed["date_diagnostic"]["date_strings"]
    assert about["qualifying_experience_months"] is None
    assert about["decision"] == pq.DECISION_REVIEW
    assert pq.DATE_VALID not in about["date_evidence"]


def test_internship_only_and_headline_without_a_job_do_not_qualify():
    internship = _flat(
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
    headline = _flat(
        """
        About
        Open to work.
        Education
        B.Tech
        2016 - 2020
        """,
        headline="Software Engineer at Acme",
    )
    assert internship["decision"] == pq.DECISION_REJECTED
    assert internship["qualifying_experience_months"] == 0
    assert headline["decision"] == pq.DECISION_REVIEW
    assert headline["qualifying_experience_months"] is None
    assert headline["current_employment_status"] != "current"


def test_overlaps_are_merged_and_gaps_are_not_filled():
    overlap = _flat(
        """
        Experience
        Software Engineer
        Acme · Full-time
        Jan 2020 - Jan 2021
        Software Engineer
        Beta · Full-time
        Jan 2020 - Present
        Education
        B.Tech
        2014 - 2018
        """
    )
    gap = _flat(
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
        """
    )
    assert overlap["qualifying_experience_months"] == 72
    assert len(overlap["date_diagnostic"]["counted_ranges"]) == 1
    assert overlap["decision"] == pq.DECISION_QUALIFIED
    assert gap["qualifying_experience_months"] == 48
    assert len(gap["date_diagnostic"]["counted_ranges"]) == 2
    assert gap["decision"] == pq.DECISION_QUALIFIED


def test_local_evaluator_forwards_structured_cards_and_ignores_score():
    flat = (
        "About\nBuilds services and likes the work.\n"
        "Education\nB.Tech\n2016 - 2020\n"
    )
    scraped = {
        "headline": "Software Engineer at Acme | NIT",
        "full_text": flat,
        "section_read": "structured",
        "sections": {
            "experience": "Software Engineer\nAcme · Full-time\nJan 2020 - Present\nSkills\nPython",
            "education": "B.Tech\n2016 - 2020",
        },
    }
    local = linkedin_bot.evaluate_profile_locally("Asha Rao", scraped)
    direct = pq.evaluate_profile_qualification("Asha Rao", scraped, as_of=date.today())
    assert local["decision"] == direct["decision"] == pq.DECISION_QUALIFIED
    assert local["status"] == "YES"

    without_cards = linkedin_bot.evaluate_profile_locally(
        "Asha Rao",
        {"headline": scraped["headline"], "full_text": flat},
    )
    assert without_cards["score"] >= 65
    assert without_cards["decision"] == pq.DECISION_REVIEW
    assert without_cards["status"] != "YES"
    assert without_cards["qualifying_experience_months"] is None


def test_calendar_month_examples_match_the_index_difference():
    """Month totals are end index minus start index. Jan 2022 through Jan 2026 is 48, not 49."""
    reference = date(2026, 1, 1)

    def decide(body, headline="Software Engineer"):
        return pq.evaluate_profile_qualification(
            "Asha Rao",
            {"headline": headline, "full_text": body},
            as_of=reference,
        )

    current = decide(
        """
        Experience
        Software Engineer
        Acme · Full-time
        Jan 2022 - Present
        Education
        B.Tech
        2016 - 2020
        """
    )
    gap = decide(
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
        headline="Software Engineer",
    )
    overlap = pq.evaluate_profile_qualification(
        "Asha Rao",
        {"headline": "Software Engineer", "full_text": """
        Experience
        Software Engineer
        Acme · Full-time
        Jan 2020 - Present
        Backend Engineer
        Beta · Full-time
        Jun 2024 - Present
        Education
        B.Tech
        2014 - 2018
        """},
        as_of=reference,
    )
    adjacent = pq.evaluate_profile_qualification(
        "Asha Rao",
        {"headline": "", "full_text": """
        Experience
        Software Engineer
        Acme · Full-time
        Jan 2020 - Dec 2020
        Software Engineer
        Beta · Full-time
        Jan 2021 - Dec 2021
        Education
        B.Tech
        2014 - 2018
        """},
        as_of=reference,
    )
    touching = pq.evaluate_profile_qualification(
        "Asha Rao",
        {"headline": "", "full_text": """
        Experience
        Software Engineer
        Acme · Full-time
        Jan 2020 - Jan 2021
        Software Engineer
        Beta · Full-time
        Jan 2021 - Jan 2022
        Education
        B.Tech
        2014 - 2018
        """},
        as_of=reference,
    )
    same_month = pq.evaluate_profile_qualification(
        "Asha Rao",
        {"headline": "", "full_text": """
        Experience
        Software Engineer
        Acme · Full-time
        Jan 2024 - Jan 2024
        Education
        B.Tech
        2016 - 2020
        """},
        as_of=reference,
    )
    assert current["qualifying_experience_months"] == 48
    assert current["decision"] == pq.DECISION_QUALIFIED
    assert gap["qualifying_experience_months"] == 48
    assert len(gap["date_diagnostic"]["counted_ranges"]) == 2
    assert overlap["qualifying_experience_months"] == 72
    assert len(overlap["date_diagnostic"]["counted_ranges"]) == 1
    assert overlap["decision"] == pq.DECISION_QUALIFIED
    # Jan–Dec crosses 11 month steps, so two back-to-back calendar years are 22, kept as two ranges.
    assert adjacent["qualifying_experience_months"] == 22
    assert len(adjacent["date_diagnostic"]["counted_ranges"]) == 2
    assert adjacent["decision"] == pq.DECISION_REJECTED
    assert touching["qualifying_experience_months"] == 24
    assert len(touching["date_diagnostic"]["counted_ranges"]) == 1
    assert same_month["qualifying_experience_months"] == 0
    assert same_month["decision"] != pq.DECISION_QUALIFIED
    assert pq.DATE_VALID in same_month["date_evidence"]


def test_flat_text_dates_cannot_replace_structured_experience_cards():
    scraped = {
        "headline": "Software Engineer at Acme",
        "full_text": """
            Experience
            Software Engineer
            Old Co · Full-time
            Jan 2010 - Present
            About
            Jan 2020 - Present
        """,
        "section_read": "structured",
        "sections": {
            "experience": "Software Engineer\nAcme · Full-time\nFeb 2025 - Present",
            "education": "B.Tech\n2016 - 2020",
            "about": "A project note from Jan 2020 - Present",
        },
    }
    result = pq.evaluate_profile_qualification("Asha Rao", scraped, as_of=date(2026, 1, 15))
    local = linkedin_bot.evaluate_profile_locally("Asha Rao", scraped)
    direct_today = pq.evaluate_profile_qualification("Asha Rao", scraped, as_of=date.today())
    assert result["qualifying_experience_months"] == 11
    assert result["decision"] == pq.DECISION_REVIEW
    assert result["experience_bounds"] == "open"
    assert pq.DATE_CAPTURE_INCOMPLETE in result["date_evidence"]
    assert "jan 2010 - present" not in result["date_diagnostic"]["date_strings"]
    assert "jan 2020 - present" not in result["date_diagnostic"]["date_strings"]
    assert local["decision"] == direct_today["decision"]
    assert local["qualifying_experience_months"] == direct_today["qualifying_experience_months"]
    assert local["date_diagnostic"]["date_strings"] == direct_today["date_diagnostic"]["date_strings"]


def test_short_main_text_uses_a_structured_experience_card():
    scraped = {
        "headline": "",
        "full_text": "x",
        "section_read": "structured",
        "sections": {
            "experience": "Software Engineer\nAcme · Full-time\nJan 2022 - Present",
            "education": "B.Tech\n2016 - 2020",
        },
    }
    assert len(scraped["full_text"]) < 50
    assert linkedin_bot.main_text_is_too_thin(scraped) is False
    result = pq.evaluate_profile_qualification("Asha Rao", scraped, as_of=date(2026, 1, 15))
    assert result["experience_bounds"] == "open"
    assert result["decision"] == pq.DECISION_REVIEW
    assert pq.DATE_CAPTURE_INCOMPLETE in result["date_evidence"]
    assert result["qualifying_experience_months"] == 48


def test_short_main_text_with_an_undated_experience_card_stays_in_review():
    scraped = {
        "headline": "Software Engineer at Acme | NIT",
        "full_text": "short",
        "section_read": "structured",
        "sections": {"experience": "Software Engineer\nAcme · Full-time"},
    }
    assert linkedin_bot.main_text_is_too_thin(scraped) is False
    result = pq.evaluate_profile_qualification("Asha Rao", scraped, as_of=date(2026, 1, 15))
    local = linkedin_bot.evaluate_profile_locally("Asha Rao", scraped)
    assert result["qualifying_experience_months"] is None
    assert result["decision"] == pq.DECISION_REVIEW
    assert pq.DATE_MISSING_START in result["date_evidence"]
    assert local["status"] != "YES"
    assert local["score"] >= 65


def test_short_main_text_with_only_a_past_job_is_rejected():
    scraped = {
        "headline": "Software Engineer",
        "full_text": "short",
        "section_read": "structured",
        "sections": {
            "experience": "Software Engineer\nAcme · Full-time\nJan 2018 - Jan 2022",
            "education": "B.Tech\n2014 - 2018",
        },
    }
    assert linkedin_bot.main_text_is_too_thin(scraped) is False
    result = pq.evaluate_profile_qualification("Asha Rao", scraped, as_of=date(2026, 1, 15))
    assert result["experience_bounds"] == "open"
    assert result["decision"] == pq.DECISION_REVIEW
    assert pq.DATE_CAPTURE_INCOMPLETE in result["date_evidence"]
    assert result["qualifying_experience_months"] == 48


def test_short_main_text_without_an_experience_card_stays_blocked():
    short = {
        "headline": "Software Engineer at Acme | NIT",
        "full_text": "short",
    }
    education_only = {
        "headline": "Software Engineer at Acme | NIT",
        "full_text": "short",
        "section_read": "structured",
        "sections": {"education": "B.Tech\nJan 2016 - Dec 2020"},
    }
    assert linkedin_bot.main_text_is_too_thin(short) is True
    assert pq.classify_experience_capture(short) == "short_text"
    assert linkedin_bot.main_text_is_too_thin(education_only) is False
    assert pq.classify_experience_capture(education_only) == "card_missing"
    local = linkedin_bot.evaluate_profile_locally("Asha Rao", short)
    absent = pq.evaluate_profile_qualification("Asha Rao", education_only, as_of=date(2026, 1, 15))
    assert local["status"] != "YES"
    assert local["decision"] != pq.DECISION_QUALIFIED
    assert absent["decision"] == pq.DECISION_REVIEW
    assert pq.DATE_MISSING_SECTION in absent["date_evidence"]
    assert absent["qualifying_experience_months"] is None


def test_long_main_text_without_experience_evidence_stays_in_review():
    scraped = {
        "headline": "Software Engineer at Acme",
        "full_text": "About\n" + ("Builds backend services. " * 5),
    }
    assert len(scraped["full_text"]) >= 50
    assert linkedin_bot.main_text_is_too_thin(scraped) is False
    result = pq.evaluate_profile_qualification("Asha Rao", scraped, as_of=date(2026, 1, 15))
    assert result["decision"] == pq.DECISION_REVIEW
    assert result["qualifying_experience_months"] is None
    assert pq.DATE_MISSING_SECTION in result["date_evidence"]


def test_short_flat_experience_section_is_qualified_without_a_card():
    body = "Experience\nSDE\nJan 2022 - Present"
    scraped = {"headline": "SDE", "full_text": body}
    assert len(body) < 50
    assert pq.classify_experience_capture(scraped) == "flat_experience"
    assert linkedin_bot.main_text_is_too_thin(scraped) is False
    result = pq.evaluate_profile_qualification("Asha Rao", scraped, as_of=date(2026, 1, 15))
    assert result["experience_bounds"] == "open"
    assert result["decision"] == pq.DECISION_REVIEW
    assert pq.DATE_CAPTURE_INCOMPLETE in result["date_evidence"]
    assert result["qualifying_experience_months"] == 48


def test_short_dates_without_a_section_boundary_stay_unresolved():
    scraped = {"headline": "Software Engineer at Acme", "full_text": "Jan 2022 - Present"}
    assert pq.classify_experience_capture(scraped) == "flat_unresolved"
    result = pq.evaluate_profile_qualification("Asha Rao", scraped, as_of=date(2026, 1, 15))
    assert result["decision"] == pq.DECISION_REVIEW
    assert result["qualifying_experience_months"] is None
    assert pq.DATE_SECTION_UNRESOLVED in result["date_evidence"]
    assert pq.DATE_VALID not in result["date_evidence"]


def test_blank_card_uses_a_bounded_flat_section_and_ignores_an_unbounded_date():
    bounded = {
        "headline": "SDE",
        "full_text": "Experience\nSDE\nJan 2022 - Present",
        "section_read": "structured",
        "sections": {"experience": "   ", "education": "B.Tech\n2016 - 2020"},
    }
    unbounded = {
        "headline": "Software Engineer at Acme",
        "full_text": "About\nJan 2020 - Present",
        "section_read": "structured",
        "sections": {"experience": ""},
    }
    bounded_result = pq.evaluate_profile_qualification("Asha Rao", bounded, as_of=date(2026, 1, 15))
    unbounded_result = pq.evaluate_profile_qualification("Asha Rao", unbounded, as_of=date(2026, 1, 15))
    assert pq.classify_experience_capture(bounded) == "flat_experience"
    assert bounded_result["experience_bounds"] == "open"
    assert bounded_result["decision"] == pq.DECISION_REVIEW
    assert pq.DATE_CAPTURE_INCOMPLETE in bounded_result["date_evidence"]
    assert bounded_result["qualifying_experience_months"] == 48
    assert pq.classify_experience_capture(unbounded) == "blank_card"
    assert unbounded_result["decision"] == pq.DECISION_REVIEW
    assert unbounded_result["qualifying_experience_months"] is None
    assert pq.DATE_BLANK_CARD in unbounded_result["date_evidence"]
    assert pq.DATE_VALID not in unbounded_result["date_evidence"]


def test_short_flat_section_without_a_current_role_is_not_qualified():
    scraped = {
        "headline": "",
        "full_text": "Experience\nSDE\nJan 2018 - Jan 2022",
    }
    assert len(scraped["full_text"]) < 50
    result = pq.evaluate_profile_qualification("Asha Rao", scraped, as_of=date(2026, 1, 15))
    assert result["experience_bounds"] == "open"
    assert result["decision"] == pq.DECISION_REVIEW
    assert pq.DATE_CAPTURE_INCOMPLETE in result["date_evidence"]
    assert result["qualifying_experience_months"] == 48



