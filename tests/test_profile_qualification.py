"""Edge cases for the mandatory qualification gate."""

from datetime import date

import pytest

import profile_qualification as pq

AS_OF = date(2026, 1, 15)


def _decide(body, headline="Software Engineer", as_of=AS_OF, name="Asha Rao"):
    return pq.evaluate_profile_qualification(
        name,
        {"headline": headline, "full_text": body},
        as_of=as_of,
    )


def test_current_engineer_with_two_years_is_qualified():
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
    assert result["current_employment_status"] == "current"
    assert result["education_status"] == "completed"


def test_exactly_12_months_is_qualified():
    result = _decide(
        """
        Experience
        Software Engineer
        Acme · Full-time
        Jan 2025 - Present
        Education
        B.Tech
        2016 - 2020
        """,
        as_of=date(2026, 1, 15),
    )
    assert result["qualifying_experience_months"] == 12
    assert result["decision"] == pq.DECISION_QUALIFIED


def test_11_months_is_rejected():
    result = _decide(
        """
        Experience
        Software Engineer
        Acme · Full-time
        Feb 2025 - Present
        Education
        B.Tech
        2016 - 2020
        """,
        as_of=date(2026, 1, 15),
    )
    assert result["qualifying_experience_months"] == 11
    assert result["decision"] == pq.DECISION_REJECTED
    assert "INSUFFICIENT_EXPERIENCE" in result["reason_codes"]


def test_full_time_btech_student_is_rejected():
    result = _decide(
        """
        Education
        B.Tech Computer Science
        Currently pursuing B.Tech
        2023 - Present
        """,
        headline="",
    )
    assert result["decision"] == pq.DECISION_REJECTED
    assert "FULL_TIME_STUDENT" in result["reason_codes"]


def test_full_time_mba_while_employed_is_rejected():
    result = _decide(
        """
        Experience
        Software Engineer
        Acme · Full-time
        Jan 2020 - Present
        Education
        MBA
        Currently pursuing an MBA full-time
        2024 - Present
        """
    )
    assert result["decision"] == pq.DECISION_REJECTED
    assert "FULL_TIME_STUDENT" in result["reason_codes"]


def test_part_time_study_while_employed_is_qualified():
    result = _decide(
        """
        Experience
        Software Engineer
        Acme · Full-time
        Jan 2020 - Present
        Education
        Executive MBA
        Currently pursuing executive MBA part-time
        2024 - Present
        """
    )
    assert result["education_status"] == "part_time_student"
    assert result["decision"] == pq.DECISION_QUALIFIED


def test_completed_degree_does_not_reject():
    result = _decide(
        """
        Experience
        Software Engineer
        Acme · Full-time
        Jan 2022 - Present
        Education
        Bachelor of Technology
        2016 - 2020
        """
    )
    assert result["education_status"] == "completed"
    assert "FULL_TIME_STUDENT" not in result["reason_codes"]
    assert result["decision"] == pq.DECISION_QUALIFIED


def test_fresher_is_rejected():
    result = _decide(
        """
        About
        Fresher looking for my first job
        Education
        B.Tech
        2022 - 2026
        """,
        headline="",
    )
    assert result["decision"] == pq.DECISION_REJECTED
    assert "FRESHER" in result["reason_codes"]


def test_ended_job_with_no_current_role_is_not_qualified():
    result = _decide(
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
    assert result["decision"] != pq.DECISION_QUALIFIED
    assert "NOT_CURRENTLY_EMPLOYED" in result["reason_codes"]


def test_missing_employment_dates_need_review():
    result = _decide(
        """
        Experience
        Software Engineer
        Acme · Full-time
        Education
        B.Tech
        2014 - 2018
        """
    )
    assert result["decision"] == pq.DECISION_REVIEW
    assert "MISSING_EMPLOYMENT_DATES" in result["reason_codes"]


def test_title_without_dates_needs_review():
    result = _decide("About\nBuilds reliable backend services.", headline="Software Engineer at Acme")
    assert result["decision"] == pq.DECISION_REVIEW
    assert "HEADLINE_ONLY" in result["reason_codes"]


def test_internship_only_is_rejected():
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
    assert result["decision"] == pq.DECISION_REJECTED
    assert "INTERNSHIP_ONLY" in result["reason_codes"]


def test_overlapping_jobs_are_not_double_counted():
    result = _decide(
        """
        Experience
        Software Engineer
        Acme · Full-time
        Jan 2023 - Present
        Backend Engineer
        Beta · Full-time
        Jan 2023 - Present
        Education
        B.Tech
        2016 - 2020
        """,
        as_of=date(2025, 1, 15),
    )
    assert result["qualifying_experience_months"] == 24
    assert result["decision"] == pq.DECISION_QUALIFIED


def test_career_gaps_are_not_counted_as_employment():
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
    assert result["decision"] == pq.DECISION_QUALIFIED


def test_student_word_in_project_is_not_a_false_rejection():
    result = _decide(
        """
        Experience
        Software Engineer
        Acme · Full-time
        Jan 2022 - Present
        Education
        B.Tech
        2016 - 2020
        Projects
        Built a student portal for the campus
        """
    )
    assert "FULL_TIME_STUDENT" not in result["reason_codes"]
    assert result["decision"] == pq.DECISION_QUALIFIED


def test_former_recruiter_does_not_reject_current_engineer():
    result = _decide(
        """
        Experience
        Software Engineer
        Acme · Full-time
        Jan 2022 - Present
        Recruiter
        Old Co · Full-time
        Jan 2018 - Dec 2019
        Education
        B.Tech
        2014 - 2018
        """
    )
    assert "ROLE_NOT_RELEVANT" not in result["reason_codes"]
    assert result["decision"] == pq.DECISION_QUALIFIED


def test_expected_graduation_without_status_needs_review():
    result = _decide(
        """
        Education
        B.Tech
        Expected graduation 2027
        """,
        headline="",
    )
    assert result["decision"] == pq.DECISION_REVIEW
    assert "FULL_TIME_STUDENT" not in result["reason_codes"]
    assert "UNCLEAR_EDUCATION" in result["reason_codes"]


def test_founder_counts_and_freelance_does_not_auto_qualify():
    founder = _decide(
        """
        Experience
        Founder
        Acme · Full-time
        Jan 2022 - Present
        Education
        B.Tech
        2014 - 2018
        """,
        headline="Founder",
    )
    freelance = _decide(
        """
        Experience
        Software Engineer
        Self-employed · Freelance
        Jan 2022 - Present
        Education
        B.Tech
        2014 - 2018
        """
    )
    assert founder["decision"] == pq.DECISION_QUALIFIED
    assert freelance["decision"] == pq.DECISION_REVIEW
    assert "NONSTANDARD_EMPLOYMENT" in freelance["reason_codes"]
    assert freelance["decision"] != pq.DECISION_QUALIFIED


def test_reversed_dates_need_review():
    result = _decide(
        """
        Experience
        Software Engineer
        Acme · Full-time
        Jan 2025 - Jan 2020
        Education
        B.Tech
        2014 - 2018
        """
    )
    assert result["decision"] == pq.DECISION_REVIEW
    assert "INVALID_DATES" in result["reason_codes"]


def test_empty_profile_needs_review():
    result = pq.evaluate_profile_qualification("Asha Rao", {"headline": "", "full_text": ""})
    assert result["decision"] == pq.DECISION_REVIEW
    assert result["text_outcome"] == "EMPTY_PROFILE"
    assert pq.DATE_SHORT_TEXT in result["date_evidence"]
    assert "EMPTY_PROFILE" not in result["reason_codes"]


def test_high_score_cannot_override_a_failed_rule():
    import linkedin_bot

    evaluation = linkedin_bot.evaluate_profile_locally(
        "Asha Rao",
        {
            "headline": "Software Engineer at Acme | NIT",
            "full_text": """
                Experience
                Software Engineer
                Acme · Full-time
                Jan 2020 - Present
                Education
                B.Tech
                Currently pursuing B.Tech full-time
                2022 - Present
            """,
        },
    )
    assert evaluation["score"] >= 65
    assert evaluation["decision"] == pq.DECISION_REJECTED
    assert evaluation["status"] != "YES"


def test_leap_year_and_month_boundaries_are_conservative():
    leap = pq.calculate_qualifying_experience_months(
        [{
            "start": date(2020, 2, 29),
            "end": date(2021, 2, 28),
            "is_current": False,
            "start_precision": "day",
            "end_precision": "day",
            "invalid": False,
            "kind": "full_time",
        }],
        as_of=date(2021, 3, 1),
    )
    exact_year = pq.calculate_qualifying_experience_months(
        [{
            "start": date(2020, 3, 1),
            "end": date(2021, 3, 1),
            "is_current": False,
            "start_precision": "day",
            "end_precision": "day",
            "invalid": False,
            "kind": "full_time",
        }],
        as_of=date(2021, 3, 1),
    )
    boundary = pq.calculate_qualifying_experience_months(
        [{
            "start": date(2024, 1, 31),
            "end": date(2024, 3, 1),
            "is_current": False,
            "start_precision": "day",
            "end_precision": "day",
            "invalid": False,
            "kind": "full_time",
        }],
        as_of=date(2024, 4, 1),
    )
    assert leap["months"] == 11
    assert exact_year["months"] == 12
    assert boundary["months"] == 1


@pytest.fixture
def isolated_crm(tmp_path, monkeypatch):
    import linkedin_bot

    monkeypatch.setattr(linkedin_bot, "CRM_DB_PATH", tmp_path / "leads.db")
    monkeypatch.setattr(linkedin_bot, "SENT_LOG_PATH", tmp_path / "sent_log.txt")
    monkeypatch.setattr(linkedin_bot, "CRM_READY", False)
    return linkedin_bot


def test_re_evaluation_keeps_history(isolated_crm):
    bot = isolated_crm
    url = "https://www.linkedin.com/in/asha-rao"
    bot.initialize_crm()
    bot.crm_upsert_lead(url, name="Asha Rao", source="new")
    bot.crm_record_action(url, "message", stage="opening", details="prior outreach")
    bot.crm_update_relationship(url, "EXISTING_CONNECTION", status="ACTIVE_CONVERSATION")
    evaluation = {
        "decision": pq.DECISION_QUALIFIED,
        "reason": "still qualified",
        "reason_codes": ["MEETS_MANDATORY_RULES"],
        "current_employment_status": "current",
        "education_status": "completed",
        "qualifying_experience_months": 24,
        "role_relevance": "relevant",
        "missing_evidence": [],
    }
    bot.crm_save_qualification(url, evaluation)
    bot.crm_apply_qualification_status(url, "EXISTING_CONNECTION", "DISQUALIFIED")
    bot.crm_save_qualification(url, {**evaluation, "decision": pq.DECISION_REVIEW, "reason": "second pass"})

    with bot.crm_connect() as connection:
        leads = connection.execute("SELECT COUNT(*) AS total FROM leads").fetchone()["total"]
        events = connection.execute(
            "SELECT action, stage, details FROM action_events WHERE profile_url = ? ORDER BY id",
            (url,),
        ).fetchall()
    lead = bot.crm_get_lead(url)
    assert leads == 1
    assert any(row["action"] == "message" and "prior outreach" in row["details"] for row in events)
    assert lead["status"] == "ACTIVE_CONVERSATION"
    assert lead["qualification_decision"] == pq.DECISION_REVIEW
    assert sum(1 for row in events if row["action"] == "profile_reviewed") == 2


def test_duplicate_profiles_do_not_create_duplicate_rows(isolated_crm):
    bot = isolated_crm
    url = "https://www.linkedin.com/in/asha-rao"
    bot.crm_upsert_lead(url, name="Asha", headline="Engineer", score=70, quality="A", tags=["Software Engineer"])
    bot.crm_upsert_lead(url, name="Asha Rao", headline="Software Engineer", score=80, quality="A+", tags=["Backend"])
    with bot.crm_connect() as connection:
        total = connection.execute("SELECT COUNT(*) AS total FROM leads").fetchone()["total"]
    lead = bot.crm_get_lead(url)
    assert total == 1
    assert lead["name"] == "Asha Rao"
    assert lead["score"] == 80


def test_existing_schema_gains_columns_without_reset(isolated_crm):
    bot = isolated_crm
    with bot.crm_connect() as connection:
        connection.executescript(
            """
            CREATE TABLE leads (
                profile_url TEXT PRIMARY KEY,
                name TEXT NOT NULL DEFAULT '',
                headline TEXT NOT NULL DEFAULT '',
                score INTEGER,
                quality TEXT NOT NULL DEFAULT '',
                tags TEXT NOT NULL DEFAULT '[]',
                relationship TEXT NOT NULL DEFAULT 'UNKNOWN_RELATIONSHIP',
                status TEXT NOT NULL DEFAULT 'NEW_PROSPECT',
                source TEXT NOT NULL DEFAULT '',
                first_seen_at TEXT NOT NULL,
                last_seen_at TEXT NOT NULL,
                last_action TEXT NOT NULL DEFAULT '',
                last_action_at TEXT NOT NULL DEFAULT '',
                last_message_at TEXT NOT NULL DEFAULT '',
                follow_up_due_at TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL
            );
            """
        )
        connection.execute(
            """
            INSERT INTO leads (
                profile_url, name, relationship, status, first_seen_at, last_seen_at, updated_at
            ) VALUES ('https://www.linkedin.com/in/old', 'Old Lead', 'EXISTING_CONNECTION',
                      'ACTIVE_CONVERSATION', '2026-01-01 00:00:00', '2026-01-01 00:00:00',
                      '2026-01-01 00:00:00')
            """
        )
    bot.CRM_READY = False
    bot.initialize_crm()
    lead = bot.crm_get_lead("https://www.linkedin.com/in/old")
    assert lead["name"] == "Old Lead"
    assert lead["status"] == "ACTIVE_CONVERSATION"
    assert "qualification_decision" in lead
    assert lead["qualification_decision"] == ""


def test_reviewed_count_is_not_reported_as_qualified(isolated_crm):
    bot = isolated_crm
    bot.initialize_crm()
    for index in range(12):
        url = f"https://www.linkedin.com/in/person-{index}"
        bot.crm_upsert_lead(url, name=f"Person {index}")
        bot.crm_save_qualification(
            url,
            {
                "decision": pq.DECISION_REJECTED,
                "reason": "not enough experience",
                "reason_codes": ["INSUFFICIENT_EXPERIENCE"],
                "current_employment_status": "current",
                "education_status": "completed",
                "qualifying_experience_months": 11,
                "role_relevance": "relevant",
                "missing_evidence": [],
            },
        )
    counts = bot.qualification_daily_counts()
    assert counts["reviewed"] == 12
    assert counts[pq.DECISION_QUALIFIED] == 0
    assert counts[pq.DECISION_REJECTED] == 12
