"""Outreach clicks stay behind the qualification gate. No browser and no live profile."""

import linkedin_bot


class _Button:
    def __init__(self, name, clicks, order):
        self.name = name
        self.clicks = clicks
        self.order = order

    def click(self):
        self.clicks.append(self.name)
        self.order.append(self.name)


def _closed_job(dates):
    return (
        "Experience\nSoftware Engineer\nAcme · Full-time\n"
        f"{dates}\nEducation\nB.Tech\n2014 - 2018"
    )


def _run(monkeypatch, full_text, actions, dry_run=False, degree="", lead=None, restriction=""):
    clicks = []
    order = []
    more = _Button("more", clicks, order)
    message = _Button("message", clicks, order)
    connect = _Button("connect", clicks, order)
    menu_item = _Button("menu-item", clicks, order)
    actions = dict(actions)
    actions.setdefault("own", False)
    actions.setdefault("message", None)
    actions.setdefault("connect", None)
    actions.setdefault("pending", None)
    actions.setdefault("more", None)
    actions.setdefault("follow", None)
    if actions["more"] is True:
        actions["more"] = more
    if actions["message"] is True:
        actions["message"] = message
        actions["message_scope"] = "profile_actions"
    if actions["connect"] is True:
        actions["connect"] = connect
        actions["connect_scope"] = "profile_actions"
    monkeypatch.setattr(linkedin_bot, "read_profile_degree", lambda driver, value=degree: value)

    monkeypatch.setattr(linkedin_bot, "STOP_RUN", False)
    monkeypatch.setattr(linkedin_bot, "CONNECT_DISABLED_TODAY", False)
    monkeypatch.setenv("LINKEDIN_BOT_DRY_RUN", "1" if dry_run else "")
    monkeypatch.setattr(linkedin_bot, "sent_today_count", lambda: 0)
    monkeypatch.setattr(linkedin_bot, "linkedin_restriction_reason", lambda driver, reason=restriction: reason)
    monkeypatch.setattr(linkedin_bot, "crm_get_lead", lambda url, saved=lead: saved)
    monkeypatch.setattr(linkedin_bot, "already_sent_url", lambda url: False)
    monkeypatch.setattr(linkedin_bot, "close_conversation_overlays", lambda driver: None)
    monkeypatch.setattr(linkedin_bot, "detect_profile_actions", lambda driver, timeout=10: actions)
    monkeypatch.setattr(linkedin_bot, "get_profile_name", lambda driver: "Asha Rao")
    monkeypatch.setattr(linkedin_bot, "human_pause", lambda low, high: None)
    monkeypatch.setattr(linkedin_bot, "find_displayed", lambda driver, xpaths, enabled=True: menu_item)
    monkeypatch.setattr(linkedin_bot, "crm_upsert_lead", lambda *args, **kwargs: None)
    monkeypatch.setattr(linkedin_bot, "crm_update_relationship", lambda *args, **kwargs: None)
    monkeypatch.setattr(linkedin_bot, "crm_save_qualification", lambda *args, **kwargs: None)
    monkeypatch.setattr(linkedin_bot, "crm_apply_qualification_status", lambda *args, **kwargs: None)
    monkeypatch.setattr(linkedin_bot, "_sheet_log", lambda *args, **kwargs: None)

    def scrape(driver):
        order.append("scrape")
        return {"headline": "Software Engineer", "full_text": full_text}

    def send_message(driver, message_btn, url, custom_msg=None):
        order.append("message")
        return True

    def send_connect(driver, connect_btn, url, note=None):
        order.append("connect")
        return None

    monkeypatch.setattr(linkedin_bot, "scrape_profile_data", scrape)
    monkeypatch.setattr(linkedin_bot, "try_send_message", send_message)
    monkeypatch.setattr(linkedin_bot, "send_connection_request", send_connect)
    linkedin_bot.process_profile(object(), "https://www.linkedin.com/in/asha-rao/")
    return clicks, order


def test_review_required_profile_makes_no_outreach_clicks(monkeypatch):
    clicks, order = _run(
        monkeypatch,
        "Experience\nSoftware Engineer\nJan 2022 - Present",
        {"more": True, "follow": True},
    )
    assert clicks == []
    assert order == ["scrape"]


def test_rejected_profile_makes_no_outreach_clicks(monkeypatch):
    clicks, order = _run(
        monkeypatch,
        _closed_job("Jan 2018 - Jan 2022"),
        {"more": True},
    )
    assert clicks == []
    assert order == ["scrape"]


def test_short_text_exit_makes_no_outreach_clicks(monkeypatch):
    clicks, order = _run(monkeypatch, "", {"more": True, "message": True})
    assert clicks == []
    assert order == ["scrape"]


def test_qualified_visible_message_uses_the_existing_send_path(monkeypatch):
    clicks, order = _run(
        monkeypatch,
        _closed_job("Jan 2022 - Present"),
        {"message": True, "more": True},
        degree="1st",
    )
    assert clicks == []
    assert order == ["scrape", "message"]


def test_qualified_more_only_profile_is_not_inferred_as_a_connection(monkeypatch):
    clicks, order = _run(
        monkeypatch,
        _closed_job("Jan 2022 - Present"),
        {"more": True},
    )
    assert clicks == []
    assert order == ["scrape"]


def test_pending_invitation_is_not_repeated(monkeypatch):
    clicks, order = _run(
        monkeypatch,
        _closed_job("Jan 2022 - Present"),
        {"pending": True, "more": True},
        degree="2nd",
    )
    assert clicks == []
    assert order == []


def test_second_degree_connect_does_not_open_message(monkeypatch):
    clicks, order = _run(
        monkeypatch,
        _closed_job("Jan 2022 - Present"),
        {"connect": True, "message": True, "follow": True},
        degree="2nd",
    )
    assert clicks == []
    assert order == ["scrape", "connect"]


def test_follow_only_qualified_profile_gets_no_outreach(monkeypatch):
    clicks, order = _run(
        monkeypatch,
        _closed_job("Jan 2022 - Present"),
        {"follow": True},
    )
    assert clicks == []
    assert order == ["scrape"]


def test_first_degree_without_message_does_not_search_for_a_chat(monkeypatch):
    clicks, order = _run(
        monkeypatch,
        _closed_job("Jan 2022 - Present"),
        {"more": True, "follow": True},
        degree="1st",
    )
    assert clicks == []
    assert order == ["scrape"]


def test_restriction_stops_before_qualification(monkeypatch):
    clicks, order = _run(
        monkeypatch,
        _closed_job("Jan 2022 - Present"),
        {"message": True},
        degree="1st",
        restriction="account restricted",
    )
    assert clicks == []
    assert order == []


def test_uncertain_submission_is_not_retried(monkeypatch):
    clicks, order = _run(
        monkeypatch,
        _closed_job("Jan 2022 - Present"),
        {"connect": True},
        degree="2nd",
        lead={
            "status": "NEW_PROSPECT",
            "last_action": "uncertain_send",
            "last_action_at": f"{linkedin_bot.today_key()} 09:00:00",
            "source": "new",
        },
    )
    assert clicks == []
    assert order == []


def test_dry_run_does_not_scrape_or_click(monkeypatch):
    clicks, order = _run(
        monkeypatch,
        _closed_job("Jan 2022 - Present"),
        {"more": True, "message": True},
        dry_run=True,
    )
    assert clicks == []
    assert order == []
