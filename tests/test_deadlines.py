"""The complaint deadline tool (offline)."""

from datetime import date

from bank_assist.deadlines import RULES, complaint_deadline

TODAY = date(2026, 12, 6)


def test_standard_complaint_is_due_30_days_after_receipt():
    r = complaint_deadline("2026-11-03", today=TODAY)
    assert r["due"] == "2026-12-03" and r["days"] == 30 and r["rule"] == "RG 271.56"
    assert r["days_left"] == -3
    assert "day 1 is 4 November 2026" in r["text"] and "passed 3 days ago" in r["text"]


def test_other_complaint_types_use_their_own_timeframe():
    assert complaint_deadline("2026-12-01", "default_notice", today=TODAY)["due"] == "2026-12-22"
    assert complaint_deadline("2026-12-01", "superannuation", today=TODAY)["due"] == "2027-01-15"
    assert {RULES[t].days for t in RULES} == {21, 30, 45}


def test_status_wording():
    assert "1 day away" in complaint_deadline("2026-11-07", today=TODAY)["text"]
    assert "That is today" in complaint_deadline("2026-11-06", today=TODAY)["text"]


def test_bad_input_gives_an_error_not_an_exception():
    assert "not a date" in complaint_deadline("3 November", today=TODAY)["error"]
    assert "after today" in complaint_deadline("2027-01-01", today=TODAY)["error"]
    assert "unknown complaint type" in complaint_deadline("2026-11-03", "mortgage", today=TODAY)["error"]


def test_without_a_date_the_tool_gives_just_the_rule():
    r = complaint_deadline(complaint_type="default_notice", today=TODAY)
    assert r["days"] == 21 and r["rule"] == "RG 271.86" and "due" not in r
    assert "no later than 21 calendar days after receiving the complaint (RG 271.86)" in r["text"]
