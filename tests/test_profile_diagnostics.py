"""Local fixtures only. No LinkedIn session and no outbound clicks."""

from datetime import date

import profile_diagnostics as diag
import profile_qualification as pq
import linkedin_bot


def test_nit_token_does_not_match_nith():
    nith = diag.audit_role_tokens("Studied at NITH")
    nit = diag.audit_role_tokens("B.Tech, NIT Trichy")
    assert "alumni_nit" not in nith["positive"]
    assert "alumni_nit" in nit["positive"]
    assert "NIT/IIT/BITS alumni" not in linkedin_bot.profile_segment_tags("Studied at NITH")
    assert "NIT/IIT/BITS alumni" in linkedin_bot.profile_segment_tags("B.Tech from NIT")


def test_punctuation_role_tokens():
    tokens = diag.audit_role_tokens(
        "SDE-2@Dell, DevOps Engineer, Data Engineer, Data Scientist, AI/ML, Backend, Full Stack, Operations, Strategy, PM"
    )
    for name in (
        "sde",
        "devops",
        "data_engineer",
        "data_scientist",
        "ai_ml",
        "backend",
        "full_stack",
        "operations",
        "strategy",
        "pm",
    ):
        assert name in tokens["positive"]
    assert "Software Engineer" in linkedin_bot.profile_segment_tags("SDE-2@Dell")
    assert "AI/ML" in linkedin_bot.profile_segment_tags("AI/ML engineer")
    assert "Product" in linkedin_bot.profile_segment_tags("PM at Dell")
    assert "Product" not in linkedin_bot.profile_segment_tags("npm install failed")


def test_negative_tokens_stay_separate_from_positive_tokens():
    tokens = diag.audit_role_tokens("Software Engineer. Built a recruiter dashboard project.")
    assert "software_engineer" in tokens["positive"]
    assert "recruiter" in tokens["negative"]
    assert set(tokens["positive"]).isdisjoint(tokens["negative"])


def test_unrelated_recruiter_mention_does_not_reject_current_engineer():
    result = pq.evaluate_profile_qualification(
        "Asha Rao",
        {
            "headline": "Software Engineer",
            "full_text": """
                Experience
                Software Engineer
                Acme · Full-time
                Jan 2022 - Present
                Education
                B.Tech
                2016 - 2020
                Projects
                Campus recruiter portal for a student club
            """,
        },
        as_of=date(2026, 1, 15),
    )
    assert result["decision"] == pq.DECISION_QUALIFIED
    assert "ROLE_NOT_RELEVANT" not in result["reason_codes"]


def test_strategy_outside_the_current_role_does_not_force_yes_or_reject():
    thin = linkedin_bot.evaluate_profile_locally(
        "Asha Rao",
        {"headline": "", "full_text": "I like strategy games and operations research puzzles."},
    )
    assert thin["status"] != "YES"
    assert thin["decision"] == pq.DECISION_REVIEW


def test_empty_page_text_stays_review_required():
    result = linkedin_bot.evaluate_profile_locally("Asha Rao", {"headline": "", "full_text": ""})
    assert result["decision"] == pq.DECISION_REVIEW
    assert result["status"] == "REVIEW"


def test_missing_headline_with_dated_role_can_still_qualify():
    result = linkedin_bot.evaluate_profile_locally(
        "Asha Rao",
        {
            "headline": "",
            "full_text": """
                Experience
                Software Engineer
                Acme · Full-time
                Jan 2022 - Present
                Education
                B.Tech
                2016 - 2020
            """,
        },
    )
    assert result["decision"] == pq.DECISION_QUALIFIED


def test_url_normalization_duplicates_and_malformed_links():
    hrefs = [
        "https://www.linkedin.com/in/asha-rao/?miniProfileUrn=1",
        "/in/asha-rao/",
        "https://www.linkedin.com/in/asha-rao/detail/contact/",
        "https://www.linkedin.com/company/acme",
        "",
        "not a url",
        "https://www.linkedin.com/in/other-person",
    ]
    summary = diag.summarize_profile_links(hrefs, linkedin_bot.normalize_profile_url)
    assert summary["raw"] == 7
    assert summary["duplicates"] == 2
    assert summary["rejected"] == 3
    assert summary["normalized"] == [
        "https://www.linkedin.com/in/asha-rao/",
        "https://www.linkedin.com/in/other-person/",
    ]


def test_messaging_drawer_message_button_is_not_treated_as_the_header():
    audit = diag.selector_audit([
        {
            "text": "Message",
            "tag": "button",
            "aria_label": "Message Lakshmi",
            "href": "https://www.linkedin.com/messaging/thread/123",
            "displayed": True,
            "enabled": True,
            "containers": ["aside", "div.msg-overlay-conversation-bubble"],
        },
        {
            "text": "Message",
            "tag": "button",
            "aria_label": "Message Asha Rao",
            "href": "",
            "displayed": True,
            "enabled": True,
            "containers": ["main", "div.pvs-profile-actions"],
        },
        {
            "text": "Connect",
            "tag": "button",
            "aria_label": "Connect",
            "href": "",
            "displayed": True,
            "enabled": False,
            "containers": ["div.artdeco-modal", "div[role=dialog]"],
        },
    ])
    drawer, header, modal = audit["candidates"]
    assert "messaging_drawer" in drawer["zones"]
    assert drawer["header_only"] is False
    assert header["scope"] == "profile_header"
    assert modal["scope"] == "modal"
    assert audit["header"] == 1
    assert audit["non_header"] >= 1


def test_step_line_uses_the_debug_prefix():
    line = diag.step_line("profile", "final outcome", url="https://www.linkedin.com/in/asha/", outcome="REVIEW_REQUIRED")
    assert line.startswith("[STEP-DEBUG]")
    assert "REVIEW_REQUIRED" in line


NOW = __import__("datetime").datetime(2026, 10, 15, 12, 0)


def test_recent_accept_requires_wording_and_an_in_window_timestamp():
    cases = {
        "Asha accepted your invitation today": True,
        "Asha accepted your invitation yesterday": True,
        "Asha accepted your invitation 6 days ago": True,
        "Asha accepted your invitation 6d": True,
        "Asha accepted your invitation 1w": True,
        "Asha accepted your invitation 8 days ago": False,
        "Asha accepted your invitation Jan 1, 2020": False,
        "Asha accepted your invitation": False,
        "Asha viewed your profile today": False,
        "6d": False,
    }
    for text, expected in cases.items():
        assert linkedin_bot.text_looks_recent_accept(text, now=NOW) is expected, text
    assert linkedin_bot.classify_recent_accept_card("accepted your invitation today", now=NOW) == "accepted"
    assert linkedin_bot.classify_recent_accept_card("today", now=NOW) == "rejected_no_acceptance"
    assert linkedin_bot.classify_recent_accept_card("accepted your invitation", now=NOW) == "rejected_no_timestamp"
    assert linkedin_bot.classify_recent_accept_card("accepted your invitation 8 days ago", now=NOW) == "rejected_outside_window"


def test_message_selectors_stay_inside_the_profile_action_area():
    joined = " ".join(linkedin_bot.MESSAGE_XPATHS)
    assert "/messaging/thread/" not in joined
    assert "profileUrn" not in joined
    assert "//main//" not in joined
    assert linkedin_bot.classify_message_scope("global-nav messaging") == "not_profile_action"
    assert linkedin_bot.classify_message_scope("msg-overlay-list-bubble") == "not_profile_action"
    assert linkedin_bot.classify_message_scope("div pvs-profile-actions") == "profile_actions"
    assert linkedin_bot.classify_message_scope("main profile") == "unscoped"
    assert linkedin_bot.classify_message_scope("main entity-result recommend") == "not_profile_action"
    assert linkedin_bot.classify_message_scope("button") == "unscoped"


def test_unverified_draft_skips_confirmation_and_send(monkeypatch):
    asked = []
    sent = []
    monkeypatch.setattr(linkedin_bot, "STOP_RUN", False)
    monkeypatch.setattr(linkedin_bot, "linkedin_restriction_reason", lambda driver: "")
    monkeypatch.setattr(linkedin_bot, "type_into_compose", lambda *args, **kwargs: None)
    monkeypatch.setattr(linkedin_bot, "compose_leftover_text", lambda *args, **kwargs: "")
    monkeypatch.setattr(linkedin_bot, "assert_correct_thread", lambda *args, **kwargs: True)
    monkeypatch.setattr(
        linkedin_bot,
        "ask_send_confirmation",
        lambda *args, **kwargs: asked.append(True) or ("send", "hello"),
    )
    monkeypatch.setattr(linkedin_bot, "click_send_button", lambda *args, **kwargs: sent.append(True) or True)
    result = linkedin_bot.type_and_send_chat(object(), "hello there", "Asha", require_confirm=True)
    assert result == "draft_unverified"
    assert asked == []
    assert sent == []
    assert diag.diagnostic_chat_outcome(type_result=result) == diag.DRAFT_UNVERIFIED


def test_verified_draft_still_requires_manual_confirmation(monkeypatch):
    asked = []
    monkeypatch.setattr(linkedin_bot, "STOP_RUN", False)
    monkeypatch.setattr(linkedin_bot, "linkedin_restriction_reason", lambda driver: "")
    monkeypatch.setattr(linkedin_bot, "type_into_compose", lambda *args, **kwargs: object())
    monkeypatch.setattr(linkedin_bot, "compose_leftover_text", lambda *args, **kwargs: "hello there")
    monkeypatch.setattr(linkedin_bot, "assert_correct_thread", lambda *args, **kwargs: True)
    monkeypatch.setattr(linkedin_bot, "clear_compose_box", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        linkedin_bot,
        "ask_send_confirmation",
        lambda *args, **kwargs: asked.append(True) or ("skip", "hello there"),
    )
    result = linkedin_bot.type_and_send_chat(object(), "hello there", "Asha", require_confirm=False)
    assert result == "skipped"
    assert asked == [True]


def test_recent_accept_source_waits_for_a_profile_message_control():
    assert linkedin_bot.relationship_from_visible_actions(
        {"message": None, "connect": None, "degree": "1st"}, False, "recent-accept"
    ) == "EXISTING_CONNECTION"
    assert linkedin_bot.classify_profile_relationship({
        "degree": "1st",
        "message": True,
        "message_scope": "profile_actions",
        "source": "recent-accept",
    })["relationship"] == "RECENTLY_CONNECTED"


def test_connection_request_reports_the_daily_limit_stage_without_clicking(monkeypatch, capsys):
    clicked = []
    monkeypatch.setattr(linkedin_bot, "STOP_RUN", False)
    monkeypatch.setattr(linkedin_bot, "CONNECT_DISABLED_TODAY", False)
    monkeypatch.setattr(linkedin_bot, "sent_today_count", lambda: linkedin_bot.DAILY_ACTION_LIMIT)

    class _Connect:
        def click(self):
            clicked.append("connect")

    result = linkedin_bot.send_connection_request(object(), _Connect(), "https://www.linkedin.com/in/asha/")
    assert result == "SKIPPED"
    assert clicked == []
    assert "stage=daily_limit" in capsys.readouterr().out


def test_daily_outcomes_are_reported_separately_from_the_cap():
    summary = linkedin_bot.summarize_daily_actions([
        {"action": "message", "total": 2},
        {"action": "connect", "total": 1},
        {"action": "ui_failure", "total": 3},
        {"action": "skipped_user", "total": 1},
        {"action": "skipped_connection", "total": 1},
        {"action": "uncertain_send", "total": 1},
        {"action": "pending_review", "total": 1},
    ])
    assert summary == {
        "messages_sent": 2,
        "connection_requests": 1,
        "ui_failures": 3,
        "user_skips": 2,
        "uncertain": 1,
        "confirmation_holds": 1,
    }
    assert linkedin_bot.DAILY_ACTION_LIMIT == 12
