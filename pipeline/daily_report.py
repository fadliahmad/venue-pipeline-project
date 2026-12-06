"""Daily venue reports: one HTML file per venue for the previous local day, in outbox/."""
import logging
from datetime import date
from html import escape

from pipeline import bq, checks, render
from pipeline.alerts import AlertSet
from pipeline.settings import OUTBOX_DIR

log = logging.getLogger(__name__)

# Alerts the manager should see on the report itself, because they change how
# to read a number. The rest go to the data team only.
SHOWN_ON_REPORT = {"booking_currency_mismatch", "visit_outcome_missing", "duplicate_booking_rows",
                   "visit_on_closed_day"}


def report_path(venue_id: str, report_date: date):
    return OUTBOX_DIR / report_date.isoformat() / f"{venue_id}.html"


def metrics(venue_id: str, report_date: date) -> dict:
    rows = bq.query(f"select * from {bq.table('gold', 'agg_venue_daily')} "
                    "where venue_id = @venue_id and report_date = @day", venue_id=venue_id, day=report_date)
    empty = {"new_bookings": 0, "booked_value": 0, "booked_value_excluded_bookings": 0,
             "cancellations": 0, "visits": 0, "visits_unresolved": 0}
    return rows[0] if rows else empty


def render_report(venue: dict, report_date: date, m: dict, report_notes: list[str], as_of) -> str:
    """The Clubtech-branded report in templates/daily_report.html. Every value is escaped."""
    return render.brand_page(
        "daily_report.html",
        title=escape(f"{venue['venue_name']}: daily report {report_date}"),
        venue_name=escape(venue["venue_name"]),
        report_date=f"{report_date:%A %-d %B %Y}",
        timezone=escape(venue["timezone"]),
        new_bookings=render.number(m["new_bookings"]),
        currency=escape(venue["currency"]),
        booked_value=render.amount(m["booked_value"], venue["currency"]),
        cancellations=render.number(m["cancellations"]),
        visits=render.number(m["visits"]),
        notes=render.notes_section(report_notes),
        data_as_of=f"{as_of:%Y-%m-%d %H:%M}",
    )


def build_venue_report(venue_id: str, report_date: date, *, known=None, freshness=None, as_of=None) -> str:
    """Write one venue's report, or hold it. Returns 'sent' or 'held'."""
    known = known or checks.venues()
    freshness = freshness or checks.venue_freshness()
    as_of = as_of or checks.data_as_of()
    alerts = AlertSet("daily_report", report_date.isoformat(), venue_id)
    path = report_path(venue_id, report_date)

    venue = known.get(venue_id)
    if venue is None:
        alerts.add(checks.Alert("venue_missing", "hold", f"{venue_id} is not in the venues table", venue_id))
    else:
        start, end = checks.local_day_bounds(report_date, venue["timezone"])
        checks.period_complete(alerts, venue_id, venue["timezone"], start, end, as_of,
                               freshness.get(venue_id, {}).get("last_activity_at"),
                               f"{report_date} (local)")
        for alert in checks.dq_issues("daily_report", venue_id, day=report_date):
            alerts.add(alert)

    if alerts.held:
        path.unlink(missing_ok=True)  # never leave an older version in the outbox
        alerts.write("HELD: report not written")
        log.warning("%s %s: report held", venue_id, report_date)
        return "held"

    m = metrics(venue_id, report_date)
    report_notes = _notes(alerts, m, venue["currency"])
    if f"{report_date:%a}" in (venue.get("closed_days") or []):
        report_notes.insert(0, f"{venue['venue_name']} is listed as closed on {report_date:%A}s, "
                               "so no visits are expected. Bookings can still be made online.")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_report(venue, report_date, m, report_notes, as_of))
    alerts.write(f"SENT with {len(alerts.alerts)} alert(s): {path.relative_to(OUTBOX_DIR.parent)}")
    log.info("%s %s: report written to %s", venue_id, report_date, path)
    return "sent"


def _notes(alerts: AlertSet, m: dict, currency: str) -> list[str]:
    out = []
    if m["booked_value_excluded_bookings"]:
        out.append(f"{m['booked_value_excluded_bookings']} new booking(s) were recorded in a currency other than "
                   f"{currency}. They are counted as new bookings but left out of booked value while we "
                   "check them with you.")
    if m["visits_unresolved"]:
        out.append(f"{m['visits_unresolved']} booking(s) for this date are still marked confirmed, with no "
                   "visit or no-show recorded. They are not counted as visits.")
    shown = {a.check_name for a in alerts.alerts} & SHOWN_ON_REPORT - {"booking_currency_mismatch",
                                                                     "visit_outcome_missing"}
    if "duplicate_booking_rows" in shown:
        out.append("Some bookings appeared more than once in our system; each is counted once.")
    if "visit_on_closed_day" in shown:
        out.append("Visits were recorded on a day the venue is listed as closed; please check them.")
    return out


def build_global_alerts(report_date: date, known=None) -> None:
    """Problems that belong to no scheduled venue: unknown venues, scheduler config drift."""
    alerts = AlertSet("daily_report", report_date.isoformat(), "_global")
    for alert in checks.dq_issues("daily_report", None, day=report_date):
        alerts.add(alert)
    checks.config_drift(alerts, known or checks.venues())
    alerts.write("No venue report affected" if not alerts.held else "HELD")


def build_all(report_date: date, venue_ids=None) -> dict:
    known, freshness, as_of = checks.venues(), checks.venue_freshness(), checks.data_as_of()
    build_global_alerts(report_date, known)
    return {v: build_venue_report(v, report_date, known=known, freshness=freshness, as_of=as_of)
            for v in (venue_ids or sorted(known))}
