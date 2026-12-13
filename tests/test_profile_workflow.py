"""Profile-first relationship and compose checks. No browser and no sends."""

import linkedin_bot


def _evidence(**overrides):
    evidence = {
        "degree": "",
        "message": False,
        "connect": False,
        "pending": False,
        "more": False,
        "follow": False,
        "source": "new",
        "message_scope": "",
        "connect_scope": "",
    }
    evidence.update(overrides)
    return evidence


def test_first_degree_with_profile_message_is_an_existing_connection():
    result = linkedin_bot.classify_profile_relationship(_evidence(
        degree="1st", message=True, message_scope="profile_actions"
    ))
    assert result["relationship"] == "EXISTING_CONNECTION"
    assert result["action"] == "message"


def test_second_degree_with_profile_connect_is_a_prospect():
    result = linkedin_bot.classify_profile_relationship(_evidence(
        degree="3rd", connect=True, connect_scope="profile_actions"
    ))
    assert result["relationship"] == "NEW_PROSPECT"
    assert result["action"] == "connect"
    assert result["outcome"] == ""


def test_pending_more_only_and_follow_only_do_not_infer_a_connection():
    pending = linkedin_bot.classify_profile_relationship(_evidence(degree="2nd", pending=True, connect=True, connect_scope="profile_actions"))
    more_only = linkedin_bot.classify_profile_relationship(_evidence(more=True))
    follow_only = linkedin_bot.classify_profile_relationship(_evidence(follow=True))
    sidebar = linkedin_bot.classify_profile_relationship(_evidence(
        degree="1st", message=True, message_scope="not_profile_action"
    ))
    assert pending["outcome"] == "PENDING_INVITATION"
    assert pending["action"] == "none"
    assert more_only["outcome"] == "REVIEW_REQUIRED"
    assert follow_only["outcome"] == "REVIEW_REQUIRED"
    assert sidebar["outcome"] == "MESSAGE_ACTION_MISSING"


def test_recent_notice_without_a_degree_is_not_messaged():
    result = linkedin_bot.classify_profile_relationship(_evidence(source="recent-accept", message=True, message_scope="profile_actions"))
    assert result["outcome"] == "REVIEW_REQUIRED"
    assert result["action"] == "none"


def test_sidebar_row_is_not_recipient_proof():
    sidebar = {"name": "Asha Rao", "kind": "header", "container": "msg-overlay-list-bubble"}
    profile = {"name": "Asha Rao", "kind": "header", "container": "pvs-profile-actions"}
    composer = {"name": "Asha Rao", "kind": "header", "container": "msg-overlay-conversation-bubble"}
    other = {"name": "Lakshmi Nair", "kind": "header", "container": "msg-overlay-conversation-bubble"}
    assert linkedin_bot.recipient_evidence_is_reliable(sidebar) is False
    assert linkedin_bot.recipient_evidence_is_reliable(profile) is False
    assert linkedin_bot.verified_recipient_open("Asha Rao", [sidebar, profile, other]) is False
    assert linkedin_bot.verified_recipient_open("Asha Rao", [composer]) is True


def test_degree_badge_parser_ignores_a_timestamp():
    assert linkedin_bot.parse_degree_badge("Asha Rao · 1st") == "1st"
    assert linkedin_bot.parse_degree_badge("2nd degree connection") == "2nd"
    assert linkedin_bot.parse_degree_badge("3rd+") == "3rd"
    assert linkedin_bot.parse_degree_badge("accepted your invitation 6d") == ""


def test_duplicate_candidates_stay_in_the_recent_queue_once():
    queue = linkedin_bot.build_profile_queue(
        ["https://www.linkedin.com/in/asha/", "https://www.linkedin.com/in/asha/"],
        ["https://www.linkedin.com/in/asha/", "https://www.linkedin.com/in/ravi/"],
    )
    assert queue == [
        ("recent-accept", "https://www.linkedin.com/in/asha/"),
        ("new", "https://www.linkedin.com/in/ravi/"),
    ]


def test_invitation_dialog_missing_does_not_ask_for_confirmation(monkeypatch):
    asked = []
    monkeypatch.setattr(linkedin_bot, "STOP_RUN", False)
    monkeypatch.setattr(linkedin_bot, "CONNECT_DISABLED_TODAY", False)
    monkeypatch.setattr(linkedin_bot, "sent_today_count", lambda: 0)
    monkeypatch.setattr(linkedin_bot, "human_pause", lambda *args: None)
    monkeypatch.setattr(linkedin_bot, "linkedin_restriction_reason", lambda driver: "")
    monkeypatch.setattr(linkedin_bot, "invitation_dialog_open", lambda driver: False)
    monkeypatch.setattr(linkedin_bot, "record_ui_failure", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        linkedin_bot,
        "confirm_connection_request",
        lambda *args, **kwargs: asked.append(True) or ("send", ""),
    )

    class _Button:
        def click(self):
            return None

    result = linkedin_bot.send_connection_request(object(), _Button(), "https://www.linkedin.com/in/asha/")
    assert result == "INVITATION_DIALOG_MISSING"
    assert asked == []


def test_invitation_decline_does_not_click_send(monkeypatch):
    sent = []
    monkeypatch.setattr(linkedin_bot, "STOP_RUN", False)
    monkeypatch.setattr(linkedin_bot, "CONNECT_DISABLED_TODAY", False)
    monkeypatch.setattr(linkedin_bot, "sent_today_count", lambda: 0)
    monkeypatch.setattr(linkedin_bot, "human_pause", lambda *args: None)
    monkeypatch.setattr(linkedin_bot, "linkedin_restriction_reason", lambda driver: "")
    monkeypatch.setattr(linkedin_bot, "invitation_dialog_open", lambda driver: True)
    monkeypatch.setattr(linkedin_bot, "mark_sent", lambda *args, **kwargs: None)
    monkeypatch.setattr(linkedin_bot, "_sheet_log", lambda *args, **kwargs: None)
    monkeypatch.setattr(linkedin_bot, "js_click", lambda *args, **kwargs: sent.append(True) or True)

    class _Chains:
        def __init__(self, driver):
            pass

        def send_keys(self, *args):
            return self

        def perform(self):
            return None

    monkeypatch.setattr(linkedin_bot, "ActionChains", _Chains)
    monkeypatch.setattr(
        linkedin_bot,
        "confirm_connection_request",
        lambda *args, **kwargs: ("skip", ""),
    )

    class _Driver:
        def execute_script(self, script, *args):
            return False

    class _Button:
        def click(self):
            return None

    monkeypatch.setattr(
        linkedin_bot,
        "find_displayed",
        lambda driver, xpaths, enabled=True: _Button() if any("Send" in item for item in xpaths) else None,
    )
    result = linkedin_bot.send_connection_request(_Driver(), _Button(), "https://www.linkedin.com/in/asha/")
    assert result == "USER_DECLINED"
    assert sent == []


def test_hidden_compose_field_is_not_usable():
    class _Hidden:
        def is_displayed(self):
            return False

        def get_attribute(self, name):
            return "true" if name == "contenteditable" else ""

    assert linkedin_bot.compose_element_is_usable(None) is False
    assert linkedin_bot.compose_element_is_usable("cdp") is False
    assert linkedin_bot.compose_element_is_usable(_Hidden()) is False


def test_draft_mismatch_does_not_ask_for_confirmation(monkeypatch):
    asked = []
    monkeypatch.setattr(linkedin_bot, "STOP_RUN", False)
    monkeypatch.setattr(linkedin_bot, "linkedin_restriction_reason", lambda driver: "")
    monkeypatch.setattr(linkedin_bot, "type_into_compose", lambda *args, **kwargs: object())
    monkeypatch.setattr(linkedin_bot, "compose_leftover_text", lambda *args, **kwargs: "different text")
    monkeypatch.setattr(linkedin_bot, "assert_correct_thread", lambda *args, **kwargs: True)
    monkeypatch.setattr(linkedin_bot, "clear_compose_box", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        linkedin_bot,
        "ask_send_confirmation",
        lambda *args, **kwargs: asked.append(True) or ("send", "hello"),
    )
    result = linkedin_bot.type_and_send_chat(object(), "hello there", "Asha", require_confirm=True)
    assert result == "draft_unverified"
    assert asked == []


def test_unavailable_chat_history_never_creates_an_opening_draft():
    result = linkedin_bot.decide_next_chat_action(
        "Asha Rao",
        {
            "count": 0,
            "full_text": "",
            "messages": [],
            "last_text": "",
            "last_from_self": None,
            "last_from_other": None,
            "history_status": "unavailable",
        },
        hook_message="Hey Asha",
        profile_url="https://www.linkedin.com/in/asha/",
    )
    assert result["action"] == "skip"
    assert "could not be verified" in result["reason"]


def test_verified_empty_chat_can_prepare_opening_draft():
    result = linkedin_bot.decide_next_chat_action(
        "Asha Rao",
        {
            "count": 0,
            "full_text": "",
            "messages": [],
            "last_text": "",
            "last_from_self": None,
            "last_from_other": None,
            "history_status": "verified_empty",
        },
        hook_message="Hey Asha",
        profile_url="https://www.linkedin.com/in/asha/",
    )
    assert result["action"] == "send"
    assert result["stage"] == "opening"
