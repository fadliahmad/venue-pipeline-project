"""Unit tests for the period gates: no warehouse needed."""
from datetime import date, datetime, timezone

from pipeline import checks
from pipeline.alerts import AlertSet
from pipeline.fee_statements import month_bounds


def utc(*args):
    return datetime(*args, tzinfo=timezone.utc)


def gate(day, tz, as_of, last_activity):
    alerts = AlertSet("daily_report", day.isoformat(), "V00")
    start, end = checks.local_day_bounds(day, tz)
    checks.period_complete(alerts, "V00", tz, start, end, as_of, last_activity, str(day))
    return [a.check_name for a in alerts.alerts]


def test_local_day_uses_daylight_saving():
    # Sydney moved to +11:00 on 4 October 2026, so 16 November starts at 13:00 UTC the day before.
    start, end = checks.local_day_bounds(date(2026, 11, 16), "Australia/Sydney")
    assert start.astimezone(timezone.utc) == utc(2026, 11, 15, 13)
    assert end.astimezone(timezone.utc) == utc(2026, 11, 16, 13)


def test_half_hour_offset():
    start, _ = checks.local_day_bounds(date(2026, 11, 16), "Asia/Colombo")
    assert start.astimezone(timezone.utc) == utc(2026, 11, 15, 18, 30)


def test_holds_until_the_local_day_is_over():
    # Los Angeles' 16 November ends at 08:00 UTC on the 17th.
    assert gate(date(2026, 11, 16), "America/Los_Angeles", utc(2026, 11, 17, 7, 59), utc(2026, 11, 17, 7)) \
        == ["period_not_complete"]
    assert gate(date(2026, 11, 16), "America/Los_Angeles", utc(2026, 11, 17, 8), utc(2026, 11, 17, 7)) == []


def test_holds_when_the_venue_feed_stopped():
    assert gate(date(2026, 11, 16), "Asia/Bangkok", utc(2026, 11, 17, 18), utc(2026, 11, 14, 13, 42)) \
        == ["venue_feed_stopped"]


def test_month_bounds_in_local_time():
    start, end = month_bounds("2026-10", "Asia/Nicosia")
    assert start.astimezone(timezone.utc) == utc(2026, 9, 30, 21)   # +03:00 in summer
    assert end.astimezone(timezone.utc) == utc(2026, 10, 31, 22)    # +02:00 after 25 October
