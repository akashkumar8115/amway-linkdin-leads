import sheet_sync


def test_opening_sets_only_the_story_date():
    fields = sheet_sync.stage_fields("opening", when="11 Oct 2026")
    assert fields["status"] == "In Progress"
    assert fields["dates"] == {"msawa": "11 Oct 2026"}
    assert fields["reason"] == ""


def test_side_gig_and_call_invite_use_their_own_columns():
    side = sheet_sync.stage_fields("side_gig", when="12 Oct 2026")
    call = sheet_sync.stage_fields("call_invite", when="13 Oct 2026")
    assert side["dates"] == {"mdrop": "12 Oct 2026"}
    assert call["dates"] == {"mg05": "13 Oct 2026"}
    assert "msawa" not in side["dates"]
    assert "msawa" not in call["dates"]


def test_follow_up_does_not_touch_tracking_dates():
    fields = sheet_sync.stage_fields("follow_up", when="14 Oct 2026")
    assert fields["status"] == "In Progress"
    assert fields["dates"] == {}


def test_soft_exit_is_a_drop_after_chat():
    fields = sheet_sync.stage_fields("soft_exit", reason="Soft Exit: Fresher focusing on learning")
    assert fields["status"] == "Dropped"
    assert fields["event"] == "SOFT_EXIT"
    assert fields["dates"] == {}
    assert "Fresher" in fields["reason"]


def test_sheet_date_has_no_leading_zero():
    from datetime import datetime

    assert sheet_sync.format_sheet_date(datetime(2026, 10, 8, 16, 26)) == "8 Oct 2026"


def test_historical_backfill_is_the_eight_sent_messages():
    assert len(sheet_sync.HISTORICAL_MESSAGES) == 8
    assert sheet_sync.HISTORICAL_MESSAGES[-1][0] == "Achyuta Nand Pandey"
