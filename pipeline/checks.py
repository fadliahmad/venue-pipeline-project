"""Gates that decide whether a report or statement is published or held.

Most checks are rows in gold dq_issues (built by dbt). This module adds the ones
that depend on the period being published: is the data complete for that period?
"""
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from pipeline import bq
from pipeline.alerts import Alert, AlertSet
from pipeline.venues import VENUE_TIMEZONES


def data_as_of() -> datetime:
    return bq.query(f"select data_as_of from {bq.table('gold', 'meta_data_freshness')}")[0]["data_as_of"]


def venue_freshness() -> dict:
    rows = bq.query(f"select * from {bq.table('gold', 'meta_venue_freshness')}")
    return {r["venue_id"]: r for r in rows}


def venues() -> dict:
    return {r["venue_id"]: r for r in bq.query(f"select * from {bq.table('silver', 'std_venues')}")}


def local_day_bounds(day: date, tz: str) -> tuple[datetime, datetime]:
    zone = ZoneInfo(tz)
    start = datetime.combine(day, time.min, zone)
    return start, datetime.combine(day + timedelta(days=1), time.min, zone)


def dq_issues(job: str, venue_id: str | None, *, day: date | None = None, month: str | None = None) -> list[Alert]:
    """dq_issues rows for one venue (or the venue-less ones when venue_id is None) and one period.

    A row dated to a day belongs to that day's report; a row dated to a month to
    that month's statement; a row with neither applies to every period.
    """
    rows = bq.query(f"""
        select * from {bq.table('gold', 'dq_issues')}
        where applies_to in (@job, 'all') and coalesce(venue_id, '') = @venue_id
        order by severity, check_name, entity_id
    """, job=job, venue_id=venue_id or "")

    def in_period(r):
        undated = r["affected_date"] is None and r["affected_month"] is None
        if day is not None:
            return undated or r["affected_date"] == day
        return undated or r["affected_month"] == month

    return [Alert(r["check_name"], r["severity"], r["detail"], r["venue_id"], r["entity_id"])
            for r in rows if in_period(r)]


def period_complete(alerts: AlertSet, venue_id: str, tz: str, start: datetime, end: datetime,
                    as_of: datetime, last_activity: datetime | None, label: str) -> None:
    """Hold unless the data covers the whole period and the venue's feed is alive in it."""
    if as_of < end:
        alerts.add(Alert("period_not_complete", "hold",
                         f"data reaches {as_of:%Y-%m-%d %H:%M} UTC, but {label} ends "
                         f"{end:%Y-%m-%d %H:%M} {tz}; wait for newer data", venue_id))
    elif last_activity is None or last_activity < start:
        seen = f"{last_activity:%Y-%m-%d %H:%M} UTC" if last_activity else "never"
        alerts.add(Alert("venue_feed_stopped", "hold",
                         f"no booking or payment activity since {seen}, while data for other venues reaches "
                         f"{as_of:%Y-%m-%d %H:%M} UTC; a report of zeros would be wrong. Check the venue's feed",
                         venue_id))


def config_drift(alerts: AlertSet, known: dict) -> None:
    """The scheduler's venue list must match the venues table."""
    for venue_id, venue in known.items():
        if venue_id not in VENUE_TIMEZONES:
            alerts.add(Alert("venue_not_scheduled", "alert",
                             f"{venue_id} ({venue['venue_name']}) is in venues but has no daily report DAG; "
                             "add it to pipeline/venues.py", venue_id))
        elif VENUE_TIMEZONES[venue_id] != venue["timezone"]:
            alerts.add(Alert("venue_timezone_changed", "alert",
                             f"{venue_id} is scheduled in {VENUE_TIMEZONES[venue_id]}, but venues says "
                             f"{venue['timezone']}; dates use the venues table, the 07:00 send time does not",
                             venue_id))
    for venue_id in VENUE_TIMEZONES.keys() - known.keys():
        alerts.add(Alert("venue_missing", "alert", f"{venue_id} is scheduled but not in venues", venue_id))
