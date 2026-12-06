"""Build the ClubTech dashboard in Metabase from code.

    .venv/bin/python metabase/setup_dashboard.py

Idempotent: gives the Metabase service account (secrets/metabase-sa.json) read
access to the silver and gold datasets, finishes Metabase's first-run setup if
needed, adds BigQuery, then creates or updates the collection, every question and
the dashboard by name. Edit the SQL below and run it again.

Amounts are in each venue's own currency, so no question adds money across venues.
"""
import json
import sys
import time
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pipeline.settings import ROOT, env  # noqa: E402  (loads .env)

BASE = f"http://localhost:{env('METABASE_PORT')}"
DB_NAME = "ClubTech BigQuery"
COLLECTION = "ClubTech"
DASHBOARD = "ClubTech venue performance"
GOLD = f"`{env('BQ_PROJECT_ID')}.{env('BQ_DATASET_GOLD')}`"
SILVER = f"`{env('BQ_PROJECT_ID')}.{env('BQ_DATASET_SILVER')}`"

VENUES = [["V01", "Sundara Beach Club"], ["V02", "Lagoon House Mirissa"], ["V03", "Kata Shore Club"],
          ["V04", "Bondi Terrace"], ["V05", "Amathus Bay Club"], ["V06", "Pacific Cove Club"]]

# Optional date range on a DATE column, from the dashboard's From and To filters.
def dates(col: str) -> str:
    return f"[[and {col} >= {{{{start_date}}}}]] [[and {col} <= {{{{end_date}}}}]]"

# Only days that are over everywhere in the data: no half days, no future visit dates.
UP_TO_DATA = f"(select date(data_as_of) - 1 from {GOLD}.meta_data_freshness)"

# ---------------------------------------------------------------------------
# Questions. key: (name, display, sql, tags used, visualization settings)
# ---------------------------------------------------------------------------
CARDS = {
    # Tab 1: one venue
    "kpi_new": ("New bookings", "scalar", f"""
select sum(new_bookings) as new_bookings
from {GOLD}.agg_venue_daily
where venue_id = {{{{venue}}}} and report_date <= {UP_TO_DATA} {dates('report_date')}""", ["venue", "dates"], {}),
    "kpi_value": ("Booked value", "scalar", f"""
select concat(any_value(v.currency), ' ', format("%'.0f", cast(sum(d.booked_value) as float64))) as booked_value
from {GOLD}.agg_venue_daily as d
join {SILVER}.std_venues as v using (venue_id)
where d.venue_id = {{{{venue}}}} and d.report_date <= {UP_TO_DATA} {dates('d.report_date')}""", ["venue", "dates"], {}),
    "kpi_cancel": ("Cancellations", "scalar", f"""
select sum(cancellations) as cancellations
from {GOLD}.agg_venue_daily
where venue_id = {{{{venue}}}} and report_date <= {UP_TO_DATA} {dates('report_date')}""", ["venue", "dates"], {}),
    "kpi_visits": ("Visits", "scalar", f"""
select sum(visits) as visits
from {GOLD}.agg_venue_daily
where venue_id = {{{{venue}}}} and report_date <= {UP_TO_DATA} {dates('report_date')}""", ["venue", "dates"], {}),
    "kpi_noshow": ("No-show rate", "scalar", f"""
select safe_divide(countif(status = 'no_show'), countif(status in ('completed', 'no_show'))) as no_show_rate
from {SILVER}.std_bookings
where venue_id = {{{{venue}}}} and booking_date <= {UP_TO_DATA} {dates('booking_date')}""", ["venue", "dates"],
        {"column_settings": {'["name","no_show_rate"]': {"number_style": "percent", "decimals": 1}}}),
    "daily": ("Daily activity", "line", f"""
select report_date, new_bookings, cancellations, visits
from {GOLD}.agg_venue_daily
where venue_id = {{{{venue}}}} and report_date <= {UP_TO_DATA} {dates('report_date')}
order by report_date""", ["venue", "dates"],
        {"graph.dimensions": ["report_date"], "graph.metrics": ["new_bookings", "cancellations", "visits"],
         "graph.x_axis.title_text": "Local date", "graph.y_axis.title_text": "Bookings"}),
    "weekly_value": ("Booked value by week (venue currency)", "bar", f"""
select date_trunc(report_date, week(monday)) as week, sum(booked_value) as booked_value
from {GOLD}.agg_venue_daily
where venue_id = {{{{venue}}}} and report_date <= {UP_TO_DATA} {dates('report_date')}
group by week order by week""", ["venue", "dates"],
        {"graph.dimensions": ["week"], "graph.metrics": ["booked_value"], "graph.x_axis.title_text": "Week starting",
         "graph.y_axis.title_text": "Booked value"}),
    "venue_fees": ("Fee statements for this venue", "table", f"""
select statement_month as month, currency, charge_count as charges, refund_count as refunds,
       net_paid, rate_count as rates, fee_amount as fee
from {GOLD}.fct_fee_statements
where venue_id = {{{{venue}}}}
order by month""", ["venue"], {}),

    # Tab 2: all venues
    "all_weekly": ("New bookings by week and venue", "line", f"""
select date_trunc(d.report_date, week(monday)) as week, v.venue_name, sum(d.new_bookings) as new_bookings
from {GOLD}.agg_venue_daily as d
join {SILVER}.std_venues as v using (venue_id)
where d.report_date <= {UP_TO_DATA} {dates('d.report_date')}
group by week, v.venue_name order by week""", ["dates"],
        {"graph.dimensions": ["week", "venue_name"], "graph.metrics": ["new_bookings"],
         "graph.x_axis.title_text": "Week starting", "graph.y_axis.title_text": "New bookings"}),
    "all_summary": ("Venues side by side", "table", f"""
with daily as (
  select venue_id, sum(new_bookings) as new_bookings, sum(booked_value) as booked_value,
         sum(cancellations) as cancellations, sum(visits) as visits
  from {GOLD}.agg_venue_daily
  where report_date <= {UP_TO_DATA} {dates('report_date')}
  group by venue_id
), outcomes as (
  select venue_id,
         safe_divide(countif(status = 'no_show'), countif(status in ('completed', 'no_show'))) as no_show_rate
  from {SILVER}.std_bookings
  where is_known_venue and booking_date <= {UP_TO_DATA} {dates('booking_date')}
  group by venue_id
)
select v.venue_name as venue, v.currency, d.new_bookings, d.booked_value, d.cancellations, d.visits,
       safe_divide(d.cancellations, d.new_bookings) as cancellations_per_new_booking, o.no_show_rate
from {SILVER}.std_venues as v
left join daily as d using (venue_id)
left join outcomes as o using (venue_id)
order by v.venue_id""", ["dates"],
        {"column_settings": {'["name","no_show_rate"]': {"number_style": "percent", "decimals": 1},
                             '["name","cancellations_per_new_booking"]': {"number_style": "percent", "decimals": 1}}}),
    "freshness": ("Data freshness by venue", "table", f"""
select v.venue_name as venue, f.timezone, f.last_activity_at,
       timestamp_diff(m.data_as_of, f.last_activity_at, hour) as hours_behind,
       if(timestamp_diff(m.data_as_of, f.last_activity_at, hour) > 24, 'Feed stopped: reports held', 'OK') as status
from {GOLD}.meta_venue_freshness as f
join {SILVER}.std_venues as v using (venue_id)
cross join {GOLD}.meta_data_freshness as m
order by hours_behind desc""", [], {}),

    # Tab 3: billing
    "statements": ("Fee statements by month", "table", f"""
select statement_month as month, venue_name as venue, currency, paid_charges, paid_refunds, net_paid,
       rate_count as rates, fee_amount as fee
from {GOLD}.fct_fee_statements
order by month desc, venue_id""", [], {}),
    "reconciliation": ("Reconciliation with finance", "table", f"""
select r.statement_month as month, v.venue_name as venue, r.our_currency as currency, r.our_fee, r.finance_fee,
       r.difference, r.reconciliation_status as status
from {GOLD}.rpt_fee_reconciliation as r
left join {SILVER}.std_venues as v using (venue_id)
order by r.venue_id""", [], {}),
    "recon_status": ("Venues matching finance", "scalar", f"""
select format('%d of %d', countif(reconciliation_status = 'match'), count(*)) as matching
from {GOLD}.rpt_fee_reconciliation""", [], {}),

    # Tab 4: data quality
    "dq_total": ("Data issues found", "scalar", f"select count(*) as issues from {GOLD}.dq_issues", [], {}),
    "dq_hold": ("Data-check issues that hold an output", "scalar",
                f"select countif(severity = 'hold') as hold_issues from {GOLD}.dq_issues", [], {}),
    "dq_by_check": ("Issues by check", "row", f"""
select check_name, severity, count(*) as issues
from {GOLD}.dq_issues
group by check_name, severity
order by issues desc""", [],
        {"graph.dimensions": ["check_name", "severity"], "graph.metrics": ["issues"], "stackable.stack_type": "stacked"}),
    "dq_list": ("Issue list", "table", f"""
select severity, check_name, applies_to, coalesce(venue_id, '(none)') as venue_id,
       coalesce(cast(affected_date as string), affected_month, 'all periods') as period, entity_id, detail
from {GOLD}.dq_issues
where check_name != 'visit_outcome_missing'
order by severity desc, check_name, venue_id, period""", [], {}),
}

INTRO = ("**Daily venue figures, fees and data checks.** Every date is the venue's own local date, and "
         "amounts are in the venue's own currency, so money is never added across venues. "
         "Charts stop at the last complete day in the data.")


def template_tags(card_tags: list[str]) -> dict:
    tags = {}
    if "venue" in card_tags:
        tags["venue"] = {"id": "venue", "name": "venue", "display-name": "Venue", "type": "text",
                         "required": True, "default": "V04"}
    if "dates" in card_tags:
        for name, label in (("start_date", "From"), ("end_date", "To")):
            tags[name] = {"id": name, "name": name, "display-name": label, "type": "date"}
    return tags


class Metabase:
    def __init__(self):
        self.s = requests.Session()

    def call(self, method, path, **kw):
        r = self.s.request(method, f"{BASE}/api{path}", timeout=300, **kw)
        if r.status_code >= 400:
            raise RuntimeError(f"{method} {path}: {r.status_code} {r.text[:500]}")
        return r.json() if r.content else None

    def login(self):
        props = self.call("GET", "/session/properties")
        if props.get("setup-token") and not props.get("has-user-setup"):
            res = self.call("POST", "/setup", json={
                "token": props["setup-token"],
                "user": {"email": env("MB_ADMIN_EMAIL"), "password": env("MB_ADMIN_PASSWORD"),
                         "first_name": "ClubTech", "last_name": "Admin", "site_name": "ClubTech"},
                "prefs": {"site_name": "ClubTech", "site_locale": "en", "allow_tracking": False}})
            session = res["id"]
            print("first-run setup done")
        else:
            session = self.call("POST", "/session", json={"username": env("MB_ADMIN_EMAIL"),
                                                          "password": env("MB_ADMIN_PASSWORD")})["id"]
        self.s.headers["X-Metabase-Session"] = session

    def database(self) -> int:
        for db in self.call("GET", "/database")["data"]:
            if db["name"] == DB_NAME:
                return db["id"]
        key = (ROOT / "secrets" / "metabase-sa.json").read_text()
        db = self.call("POST", "/database", json={"engine": "bigquery-cloud-sdk", "name": DB_NAME, "details": {
            "project-id": env("BQ_PROJECT_ID"), "service-account-json": key,
            "dataset-filters-type": "inclusion",
            "dataset-filters-patterns": f"{env('BQ_DATASET_GOLD')},{env('BQ_DATASET_SILVER')}"}})
        print(f"added database {DB_NAME}")
        for _ in range(60):
            if self.call("GET", f"/database/{db['id']}").get("initial_sync_status") == "complete":
                break
            time.sleep(5)
        return db["id"]

    def collection(self) -> int:
        for c in self.call("GET", "/collection"):
            if c.get("name") == COLLECTION and not c.get("archived"):
                return c["id"]
        return self.call("POST", "/collection", json={"name": COLLECTION, "color": "#415ee2"})["id"]

    def items(self, collection_id: int, model: str) -> dict:
        res = self.call("GET", f"/collection/{collection_id}/items", params={"models": model})
        return {i["name"]: i["id"] for i in res["data"]}

    def cards(self, db_id: int, collection_id: int) -> dict:
        existing = self.items(collection_id, "card")
        ids = {}
        for key, (name, display, sql, tags, viz) in CARDS.items():
            body = {"name": name, "display": display, "collection_id": collection_id,
                    "visualization_settings": viz,
                    "dataset_query": {"type": "native", "database": db_id,
                                      "native": {"query": sql.strip(), "template-tags": template_tags(tags)}}}
            if name in existing:
                ids[key] = self.call("PUT", f"/card/{existing[name]}", json=body)["id"]
            else:
                ids[key] = self.call("POST", "/card", json=body)["id"]
        wanted = {name for name, *_ in CARDS.values()}
        for name, card_id in existing.items():
            if name not in wanted:  # renamed or removed from CARDS
                self.call("PUT", f"/card/{card_id}", json={"archived": True})
                print(f"archived old question: {name}")
        print(f"{len(ids)} questions")
        return ids

    def dashboard(self, collection_id: int, cards: dict) -> int:
        existing = self.items(collection_id, "dashboard")
        dash_id = existing.get(DASHBOARD) or self.call("POST", "/dashboard", json={
            "name": DASHBOARD, "collection_id": collection_id})["id"]

        parameters = [
            {"id": "venue", "name": "Venue", "slug": "venue", "type": "string/=", "sectionId": "string",
             "default": ["V04"], "required": True, "values_query_type": "list",
             "values_source_type": "static-list", "values_source_config": {"values": VENUES}},
            {"id": "start_date", "name": "From", "slug": "from", "type": "date/single", "sectionId": "date"},
            {"id": "end_date", "name": "To", "slug": "to", "type": "date/single", "sectionId": "date"},
        ]
        tabs = [{"id": -1, "name": "Venue"}, {"id": -2, "name": "All venues"},
                {"id": -3, "name": "Billing"}, {"id": -4, "name": "Data quality"}]
        layout = [  # (tab, card key or text, row, col, width, height)
            (-1, ("text", INTRO), 0, 0, 24, 2),
            (-1, "kpi_new", 2, 0, 5, 3), (-1, "kpi_value", 2, 5, 6, 3), (-1, "kpi_cancel", 2, 11, 4, 3),
            (-1, "kpi_visits", 2, 15, 4, 3), (-1, "kpi_noshow", 2, 19, 5, 3),
            (-1, "daily", 5, 0, 24, 7),
            (-1, "weekly_value", 12, 0, 12, 7), (-1, "venue_fees", 12, 12, 12, 7),
            (-2, "all_weekly", 0, 0, 24, 7),
            (-2, "all_summary", 7, 0, 24, 6),
            (-2, "freshness", 13, 0, 24, 5),
            (-3, "recon_status", 0, 0, 6, 3),
            (-3, ("text", "**Fee** = rate in effect on the local payment date × (paid charges − paid refunds), "
                          "rounded once per statement. The reasons for each difference with finance are in the README."),
             0, 6, 18, 3),
            (-3, "reconciliation", 3, 0, 24, 6),
            (-3, "statements", 9, 0, 24, 9),
            (-4, "dq_total", 0, 0, 6, 3), (-4, "dq_hold", 0, 6, 6, 3),
            (-4, ("text", "**hold**: the affected report or statement is not sent. **alert**: it is sent, and the "
                          "problem is handled as described. Bookings still marked confirmed after their date are "
                          "counted in the chart but left out of the list. Reports held because a venue's data stopped "
                          "(V03) are not data-check issues: see Data freshness on the All venues tab."), 0, 12, 12, 3),
            (-4, "dq_by_check", 3, 0, 24, 7),
            (-4, "dq_list", 10, 0, 24, 9),
        ]
        dashcards = []
        for i, (tab, what, row, col, w, h) in enumerate(layout):
            dc = {"id": -(i + 1), "dashboard_tab_id": tab, "row": row, "col": col, "size_x": w, "size_y": h}
            if isinstance(what, tuple):
                dc.update(card_id=None, parameter_mappings=[], visualization_settings={
                    "text": what[1], "virtual_card": {"name": None, "display": "text", "archived": False,
                                                       "dataset_query": {}, "visualization_settings": {}}})
            else:
                tags = CARDS[what][3]
                mappings = []
                if "venue" in tags:
                    mappings.append({"parameter_id": "venue", "card_id": cards[what],
                                     "target": ["variable", ["template-tag", "venue"]]})
                if "dates" in tags:
                    for p in ("start_date", "end_date"):
                        mappings.append({"parameter_id": p, "card_id": cards[what],
                                         "target": ["variable", ["template-tag", p]]})
                dc.update(card_id=cards[what], parameter_mappings=mappings, visualization_settings={})
            dashcards.append(dc)
        self.call("PUT", f"/dashboard/{dash_id}", json={
            "parameters": parameters, "tabs": tabs, "dashcards": dashcards,
            "description": "Daily venue figures, fee statements and data checks from the gold layer."})
        return dash_id


def grant_read_access() -> None:
    """READER on silver and gold for Metabase's key, using the pipeline's key (which owns
    the datasets). Bronze stays closed: dashboards only read cleaned data."""
    from google.cloud import bigquery
    from pipeline import bq
    reader = json.loads((ROOT / "secrets" / "metabase-sa.json").read_text())["client_email"]
    client = bq.client()
    for name in (env("BQ_DATASET_SILVER"), env("BQ_DATASET_GOLD")):
        ds = client.get_dataset(f"{env('BQ_PROJECT_ID')}.{name}")
        if any(e.entity_id == reader for e in ds.access_entries):
            continue
        ds.access_entries = [*ds.access_entries,
                             bigquery.AccessEntry(role="READER", entity_type="userByEmail", entity_id=reader)]
        client.update_dataset(ds, ["access_entries"])
        print(f"{name}: read access for {reader}")


def main():
    grant_read_access()
    mb = Metabase()
    mb.login()
    db_id = mb.database()
    collection_id = mb.collection()
    cards = mb.cards(db_id, collection_id)
    dash_id = mb.dashboard(collection_id, cards)
    print(f"dashboard: {BASE}/dashboard/{dash_id}")


if __name__ == "__main__":
    main()
