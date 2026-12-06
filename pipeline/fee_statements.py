"""Monthly fee statements per venue, plus the reconciliation with finance's control totals."""
import csv
import logging
from datetime import date, datetime, time, timedelta
from html import escape
from zoneinfo import ZoneInfo

from pipeline import bq, checks, render
from pipeline.alerts import Alert, AlertSet
from pipeline.settings import STATEMENTS_DIR

log = logging.getLogger(__name__)


def month_bounds(month: str, tz: str):
    year, mon = map(int, month.split("-"))
    first = date(year, mon, 1)
    nxt = date(year + (mon == 12), mon % 12 + 1, 1)
    zone = ZoneInfo(tz)
    return datetime.combine(first, time.min, zone), datetime.combine(nxt, time.min, zone)


def statement_rows(month: str):
    statements = {r["venue_id"]: r for r in bq.query(
        f"select * from {bq.table('gold', 'fct_fee_statements')} where statement_month = @m", m=month)}
    lines = {}
    for r in bq.query(f"select * from {bq.table('gold', 'fct_fee_statement_lines')} "
                      "where statement_month = @m order by rate_effective_from", m=month):
        lines.setdefault(r["venue_id"], []).append(r)
    pending = {r["venue_id"]: r for r in bq.query(f"""
        select venue_id, count(*) as payments, sum(amount) as amount
        from {bq.table('silver', 'std_payments')}
        where payment_month_local = @m and status = 'pending' and venue_id is not null
        group by venue_id""", m=month)}
    return statements, lines, pending


def rate_periods(month: str, lines: list[dict]) -> list[tuple[date, date]]:
    """The days of the month each rate line covers: from its start (or the 1st) to the
    day before the next rate starts (or the month end). Lines are sorted by start."""
    start, end = month_bounds(month, "UTC")
    first, last = start.date(), end.date() - timedelta(days=1)
    starts = [max(l["rate_effective_from"], first) for l in lines]
    ends = [s - timedelta(days=1) for s in starts[1:]] + [last]
    return list(zip(starts, ends))


def _day_range(a: date, b: date) -> str:
    return f"{a:%-d}–{b:%-d %b}" if a.month == b.month else f"{a:%-d %b}–{b:%-d %b}"


def render_statement(venue, month, s, lines, pending, as_of) -> str:
    """The Clubtech-branded statement in templates/fee_statement.html. Every value is escaped."""
    ccy = venue["currency"]
    month_name = f"{date(*map(int, month.split('-')), 1):%B %Y}"
    periods = rate_periods(month, lines)
    rows = "".join(
        f'<tr><td>{_day_range(a, b)}</td><td><span class="rate">{l["rate_pct"]:g}%</span></td>'
        f'<td class="num">{render.amount(l["net_paid"], ccy)}</td>'
        f'<td class="num">{render.amount(l["fee_amount_unrounded"], ccy)}</td></tr>'
        for l, (a, b) in zip(lines, periods))
    rates = [f"{l['rate_pct']:g}%" for l in lines]
    rate_summary = (f"Rate {rates[0]}" if len(rates) == 1
                    else "Rates " + " then ".join(rates) + f" from {periods[1][0]:%-d %b}")
    notes = []
    if pending:
        notes.append(f"{pending['payments']} payment(s) totalling {ccy} {render.amount(pending['amount'], ccy)} "
                     f"were still pending and are not included. If they are completed, they count in "
                     f"{month_name} and we will send a corrected statement.")
    return render.brand_page(
        "fee_statement.html",
        title=escape(f"{venue['venue_name']}: fee statement {month}"),
        venue_name=escape(venue["venue_name"]),
        month_name=month_name,
        timezone=escape(venue["timezone"]),
        currency=escape(ccy),
        # The brief asks for the fee rounded to two decimals, so always show both.
        fee_amount=f"{s['fee_amount']:,.2f}",
        rate_summary=escape(rate_summary),
        paid_charges=render.amount(s["paid_charges"], ccy),
        paid_refunds=render.amount(s["paid_refunds"], ccy),
        net_paid=render.amount(s["net_paid"], ccy),
        charge_count=render.number(s["charge_count"]),
        refund_count=render.number(s["refund_count"]),
        line_rows=rows,
        notes=render.notes_section(notes),
        data_as_of=f"{as_of:%Y-%m-%d %H:%M}",
    )


def build_month(month: str) -> dict:
    known, freshness, as_of = checks.venues(), checks.venue_freshness(), checks.data_as_of()
    statements, lines, pending = statement_rows(month)
    folder = STATEMENTS_DIR / month
    folder.mkdir(parents=True, exist_ok=True)
    summary, outcomes = [], {}

    for venue_id, venue in sorted(known.items()):
        alerts = AlertSet("fee_statement", month, venue_id)
        start, end = month_bounds(month, venue["timezone"])
        checks.period_complete(alerts, venue_id, venue["timezone"], start, end, as_of,
                               freshness.get(venue_id, {}).get("last_activity_at"), month)
        for alert in checks.dq_issues("fee_statement", venue_id, month=month):
            alerts.add(alert)
        s = statements.get(venue_id)
        path = folder / f"{venue_id}.html"
        if s is None and not alerts.held:
            alerts.add(Alert("no_payments", "alert", f"no paid payments in {month}; fee is zero", venue_id))

        if alerts.held:
            path.unlink(missing_ok=True)
            alerts.write("HELD: statement not written")
            outcomes[venue_id] = "held"
        else:
            if s:
                path.write_text(render_statement(venue, month, s, lines.get(venue_id, []),
                                                 pending.get(venue_id), as_of))
            alerts.write(f"ISSUED with {len(alerts.alerts)} alert(s)")
            outcomes[venue_id] = "issued"
        summary.append({"venue_id": venue_id, "venue_name": venue["venue_name"], "month": month,
                        "currency": venue["currency"], "status": outcomes[venue_id],
                        "paid_charges": s["paid_charges"] if s else 0, "paid_refunds": s["paid_refunds"] if s else 0,
                        "net_paid": s["net_paid"] if s else 0,
                        "fee_amount": f"{s['fee_amount']:.2f}" if s and outcomes[venue_id] == "issued" else ""})

    _write_csv(folder / "fee_statements.csv", summary)
    reconcile(month, folder)
    global_alerts = AlertSet("fee_statement", month, "_global")
    for alert in checks.dq_issues("fee_statement", None, month=month):
        global_alerts.add(alert)
    global_alerts.write("No statement affected")
    return outcomes


def reconcile(month: str, folder) -> None:
    rows = bq.query(f"select * from {bq.table('gold', 'rpt_fee_reconciliation')} "
                    "where statement_month = @m order by venue_id", m=month)
    if not rows:
        return
    _write_csv(folder / "reconciliation_vs_finance.csv", rows)
    alerts = AlertSet("fee_statement", month, "_reconciliation")
    for r in rows:
        if r["reconciliation_status"] != "match":
            alerts.add(Alert("finance_reconciliation", "alert",
                             f"ours {r['our_fee']} {r['our_currency']}, finance {r['finance_fee']} "
                             f"{r['finance_currency']}, difference {r['difference']} ({r['reconciliation_status']})",
                             r["venue_id"]))
    alerts.write(f"{sum(r['reconciliation_status'] == 'match' for r in rows)} of {len(rows)} venues match finance")


def _write_csv(path, rows: list[dict]) -> None:
    with open(path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
