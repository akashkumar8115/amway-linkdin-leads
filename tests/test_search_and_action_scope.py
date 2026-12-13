"""Offline checks for People Search card scoping and top-card action selection."""

import linkedin_bot
import profile_diagnostics as diag


def test_people_search_keeps_result_cards_and_drops_sidebar_links():
    summary = linkedin_bot.summarize_people_search_links(
        [
            {
                "href": "https://www.linkedin.com/in/asha-rao/?trk=people",
                "zone": "people_result",
                "displayed": True,
                "container": "LI reusable-search__result-container",
            },
            {
                "href": "https://www.linkedin.com/in/sidebar-person/",
                "zone": "excluded",
                "displayed": True,
                "container": "ASIDE scaffold-layout__aside",
            },
            {
                "href": "https://www.linkedin.com/in/recommended/",
                "zone": "excluded",
                "displayed": True,
                "container": "DIV recommend more-profiles",
            },
            {
                "href": "https://www.linkedin.com/in/hidden/",
                "zone": "people_result",
                "displayed": False,
                "container": "LI entity-result",
            },
            {
                "href": "https://www.linkedin.com/company/acme/",
                "zone": "people_result",
                "displayed": True,
                "container": "LI entity-result",
            },
            {
                "href": "https://www.linkedin.com/in/edit/",
                "zone": "people_result",
                "displayed": True,
                "container": "LI entity-result",
            },
            {
                "href": "https://www.linkedin.com/in/asha-rao/",
                "zone": "people_result",
                "displayed": True,
                "container": "LI entity-result",
            },
            {
                "href": "/in/unscoped-link/",
                "zone": "unscoped",
                "displayed": True,
                "container": "DIV unknown",
            },
        ]
    )
    assert summary["normalized"] == ["https://www.linkedin.com/in/asha-rao/"]
    assert summary["duplicates"] == 1
    assert summary["excluded_zone"] == 2
    assert summary["hidden"] == 1
    assert summary["unscoped"] == 1
    assert summary["rejected_malformed"] >= 2
    assert summary["empty_reason"] == ""


def test_people_search_empty_reason_when_only_excluded_zones():
    summary = linkedin_bot.summarize_people_search_links(
        [
            {
                "href": "https://www.linkedin.com/in/rail/",
                "zone": "excluded",
                "displayed": True,
                "container": "ASIDE",
            }
        ]
    )
    assert summary["normalized"] == []
    assert summary["empty_reason"] == "only_excluded_zones"


def test_search_zone_classifier_labels_result_and_excluded_containers():
    assert linkedin_bot.classify_search_link_zone("LI reusable-search__result-container") == "people_result"
    assert linkedin_bot.classify_search_link_zone("DIV entity-result") == "people_result"
    assert linkedin_bot.classify_search_link_zone("ASIDE scaffold-layout__aside") == "excluded"
    assert linkedin_bot.classify_search_link_zone("DIV people-you-may-know") == "excluded"
    assert linkedin_bot.classify_search_link_zone("DIV random") == "unscoped"


def test_malformed_and_query_urls_normalize_consistently():
    assert linkedin_bot.normalize_profile_url("https://www.linkedin.com/in/asha/?trk=x") == (
        "https://www.linkedin.com/in/asha/"
    )
    assert linkedin_bot.normalize_profile_url("https://www.linkedin.com/in/edit/") == ""
    assert linkedin_bot.normalize_profile_url("https://www.linkedin.com/in/detail/") == ""
    assert linkedin_bot.normalize_profile_url("/in/ravi-k/") == "https://www.linkedin.com/in/ravi-k/"
    assert diag.summarize_profile_links(
        ["https://www.linkedin.com/in/keep/", "https://www.linkedin.com/in/drop/"],
        normalize=lambda href: "https://www.linkedin.com/in/keep/" if "keep" in href else "",
    )["normalized"] == ["https://www.linkedin.com/in/keep/"]


def test_recommendation_under_main_is_not_a_profile_action():
    assert linkedin_bot.classify_message_scope(
        "BUTTON main section entity-result recommend more-profiles"
    ) == "not_profile_action"
    assert linkedin_bot.classify_message_scope(
        "MAIN div artdeco-card"
    ) == "unscoped"
    assert linkedin_bot.classify_message_scope(
        "DIV pvs-profile-actions pv-top-card"
    ) == "profile_actions"


def test_messaging_drawer_never_counts_as_profile_action():
    for blob in (
        "BUTTON msg-overlay-conversation-bubble",
        "DIV msg-overlay-list-bubble",
        "NAV global-nav messaging",
        "DIV msg-conversations-container",
    ):
        assert linkedin_bot.classify_message_scope(blob) == "not_profile_action"


def test_missing_top_card_message_is_safe_review_not_outreach():
    result = linkedin_bot.classify_profile_relationship(
        {
            "degree": "1st",
            "message": True,
            "message_scope": "unscoped",
            "connect": False,
            "pending": False,
            "more": True,
            "follow": False,
            "source": "new",
            "connect_scope": "",
        }
    )
    assert result["action"] == "none"
    assert result["outcome"] == "MESSAGE_ACTION_MISSING"

    main_only = linkedin_bot.classify_profile_relationship(
        {
            "degree": "2nd",
            "message": False,
            "connect": True,
            "connect_scope": "unscoped",
            "message_scope": "",
            "pending": False,
            "more": False,
            "follow": False,
            "source": "new",
        }
    )
    assert main_only["action"] == "none"
    assert main_only["outcome"] == "REVIEW_REQUIRED"


def test_daily_action_cap_remains_twelve():
    assert linkedin_bot.DAILY_ACTION_LIMIT == 12
    assert "8" != str(linkedin_bot.DAILY_ACTION_LIMIT)
