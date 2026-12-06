"""Recompute the gold numbers from the Neon source in plain Python and compare.

Shares no SQL with dbt: deduplication, time zones and rate lookup are written
again here from the brief, so a mistake in one is unlikely to repeat in the other.
Needs the same .env as the pipeline, and gold built by `python -m pipeline.cli dbt`.
"""
from collections import defaultdict
from datetime import date, timezone
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

import pytest

from pipeline import bq
from pipeline.extract_load import source_connection
from pipeline.settings import env

MONTH = "2026-10"
REPORT_DATE = date(2026, 11, 16)


def fetch(sql):
    conn = source_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(sql.replace("{schema}", env("SOURCE_SCHEMA")))
            return cur.fetchall()
    finally:
        conn.close()


@pytest.fixture(scope="module")
def source():
    venues = {v: (tz, ccy) for v, tz, ccy in fetch("select venue_id, timezone, currency from {schema}.venues")}
    rates = fetch("select venue_id, rate_pct, effective_from, effective_to from {schema}.fee_rates")
    # Latest version of each booking, by updated_at.
    bookings = {}
    for row in fetch("select booking_id, venue_id, created_at, updated_at, booking_date, status, amount, currency "
                     "from {schema}.bookings order by updated_at"):
        bookings[row[0]] = row
    payments = set(fetch("select payment_id, booking_id, created_at, type, status, amount, currency "
                         "from {schema}.payments"))
    return venues, rates, bookings, payments


def local_date(ts, tz):
    return ts.replace(tzinfo=timezone.utc).astimezone(ZoneInfo(tz)).date()


def test_fee_statements_match_independent_calculation(source):
    venues, rates, bookings, payments = source
    fees = defaultdict(Decimal)
    for _, booking_id, created_at, typ, status, amount, _ in payments:
        venue = bookings[booking_id][1]
        if status != "paid" or venue not in venues:
            continue
        day = local_date(created_at, venues[venue][0])
        if day.strftime("%Y-%m") != MONTH:
            continue
        [rate] = [r for v, r, start, end in rates if v == venue and start <= day and (end is None or day < end)]
        fees[venue] += (amount if typ == "charge" else -amount) * rate / 100
    expected = {v: f.quantize(Decimal("0.01"), ROUND_HALF_UP) for v, f in fees.items()}

    actual = {r["venue_id"]: r["fee_amount"] for r in bq.query(
        f"select venue_id, fee_amount from {bq.table('gold', 'fct_fee_statements')} where statement_month = @m",
        m=MONTH)}
    assert actual == expected


def test_daily_metrics_match_independent_calculation(source):
    venues, _, bookings, _ = source
    expected = defaultdict(lambda: {"new_bookings": 0, "booked_value": Decimal(0), "cancellations": 0, "visits": 0})
    for _, venue, created_at, updated_at, booking_date, status, amount, currency in bookings.values():
        if venue not in venues:
            continue
        tz, venue_ccy = venues[venue]
        status = status.strip().lower()
        if local_date(created_at, tz) == REPORT_DATE:
            expected[venue]["new_bookings"] += 1
            if currency == venue_ccy:
                expected[venue]["booked_value"] += amount
        if status == "cancelled" and local_date(updated_at, tz) == REPORT_DATE:
            expected[venue]["cancellations"] += 1
        if status == "completed" and booking_date == REPORT_DATE:
            expected[venue]["visits"] += 1

    actual = {r.pop("venue_id"): r for r in bq.query(
        f"select venue_id, new_bookings, booked_value, cancellations, visits "
        f"from {bq.table('gold', 'agg_venue_daily')} where report_date = @d", d=REPORT_DATE)}
    # A venue with nothing on the date may have no row, or a row of zeros.
    def nonzero(metrics):
        return {v: m for v, m in metrics.items() if any(m.values())}
    assert nonzero(actual) == nonzero(expected)
