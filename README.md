# ClubTech venue reports and fee statements

A pipeline that copies the ClubTech database from Neon into BigQuery, models it with dbt, checks it,
and writes daily venue reports and monthly fee statements. Airflow schedules it.

```
Neon (clubtech_data, read-only)
  │  pipeline/extract_load.py                       Airflow: clubtech_ingestion_hourly
  ▼
BigQuery bronze_clubtech   raw copies, problems included
  │  dbt build: silver >> gold (models + tests)     Airflow: clubtech_dbt (when bronze is reloaded)
  ▼
BigQuery silver_clubtech   std_*: deduplicated, normalised, local dates
BigQuery gold_clubtech     agg_venue_daily, fct_fee_statements, dq_issues, rpt_fee_reconciliation, meta_*
  │  pipeline/daily_report.py, pipeline/fee_statements.py
  ▼
outbox/      daily reports           Airflow: clubtech_daily_report_<venue> (07:00 venue time)
statements/  fee statements + CSVs   Airflow: clubtech_fee_statements (1st of the month)
alerts/      what was held or flagged, and why
```

## Architecture

![Architecture flow diagram](docs/image/architecture.jpg)

| Layer | Contents | Built by |
|---|---|---|
| **Source** | Neon PostgreSQL, schema `clubtech_data`: `venues`, `bookings`, `payments`, `fee_rates`. Read-only | the take-home extract |
| **Bronze** | Full snapshot of each source table, problems included, plus `_extracted_at` | `pipeline/extract_load.py` |
| **Silver** | One row per entity, statuses normalised, local dates per venue, finance seed | `dbt/models/silver` |
| **Gold** | Daily metrics, fees, statements, data checks, reconciliation, freshness | `dbt/models/gold` |
| **Outputs** | `outbox/`, `statements/`, `alerts/`, in Clubtech-branded HTML | `pipeline/daily_report.py`, `pipeline/fee_statements.py` |

### Naming conventions

| Prefix | Layer | Meaning |
|---|---|---|
| None | Bronze | Same name as the source table |
| `std_` | Silver | Per-entity standardisation |
| `fct_` | Gold | Fact: one row per payment, statement line or statement |
| `agg_` | Gold | Aggregate: one row per venue and local date |
| `dq_` | Gold | Data quality: every problem found, with a `hold` or `alert` severity |
| `rpt_` | Gold | Built for one report: the reconciliation with finance |
| `meta_` | Gold | About the data itself: how far it reaches, per venue and overall |

There is no `dim_` table: the only dimension is the six venues, and silver `std_venues` already
holds them. The gold models that need venue details (statements, data checks, freshness) join to it.

## Data model

![Entity relationship diagram of the gold layer](docs/image/erd.jpg)

Both diagrams are generated from [docs/diagrams/](docs/diagrams/): `architecture.html` is drawn by hand,
and the ERD's columns come from BigQuery. After changing a gold model, redraw the ERD with
`.venv/bin/python docs/diagrams/render.py erd --refresh`.

## Walkthrough

This follows one run, on 6 December 2026, of the extract taken at 2026-11-17 18:00 UTC.

### 1. Source data in Neon

The take-home's MySQL dump is loaded into Neon, database `venue_data`, schema `clubtech_data`. The only
change was `DATETIME` to `TIMESTAMP`; row counts match the SQLite copy in the pack. The pipeline only
reads it.

<img src="docs/image/neon/source_bookings.jpg" alt="Source bookings table in Neon">

### 2. Pipeline in Airflow and dbt

`clubtech_ingestion_hourly` loads bronze and publishes `clubtech_bronze_ready`, which starts
`clubtech_dbt`. dbt builds and tests silver, then gold, and publishes an Asset after each layer. The
report DAGs run on their own schedules and read gold.

<table>
  <tr>
    <td width="50%"><img src="docs/image/airflow/dags_overview.jpg" alt="Airflow DAG list"></td>
    <td width="50%"><img src="docs/image/airflow/home_asset_events.jpg" alt="Airflow home page with asset events"></td>
  </tr>
  <tr>
    <td align="center"><b>DAG list.</b> One daily report DAG per venue, each on <code>0 7 * * *</code> in its own time zone. The runs shown were started by hand for 16 November.</td>
    <td align="center"><b>Asset events.</b> Bronze, then silver, then gold. Triggerer is red because this stack does not deploy one: the sensor reschedules instead of deferring.</td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/image/airflow/clubtech_dbt_overview.jpg" alt="clubtech_dbt overview"></td>
    <td width="50%"><img src="docs/image/airflow/task_instances.jpg" alt="Task instances across the DAGs"></td>
  </tr>
  <tr>
    <td align="center"><b><code>clubtech_dbt</code>.</b> Scheduled by <code>clubtech_bronze_ready</code>; <code>dbt_silver</code> then <code>dbt_gold</code>. <code>dbt_build</code> is from the first version of the DAG, before it was split.</td>
    <td align="center"><b>Task instances.</b> One <code>extract_load</code> per source table, then <code>bronze_ready</code>; each report DAG runs <code>wait_for_complete_data</code>, then <code>build_report</code>.</td>
  </tr>
</table>

| Check | Result |
|---|---|
| `clubtech_ingestion_hourly` | 4 of 4 `extract_load` tasks and `bronze_ready` succeeded |
| `dbt_silver` | 18 of 18 nodes passed, no warnings |
| `dbt_gold` | 24 of 24 nodes passed, no warnings |
| Daily reports, 16 Nov | 5 sent, V03 held |
| Fee statements, October | 6 issued |

### 3. Results in BigQuery

<table>
  <tr>
    <td width="50%"><img src="docs/image/bigquery/std_bookings_preview.jpg" alt="Preview of std_bookings"></td>
    <td width="50%"><img src="docs/image/bigquery/agg_venue_daily_preview.jpg" alt="Preview of agg_venue_daily"></td>
  </tr>
  <tr>
    <td align="center"><b><code>std_bookings</code>.</b> The V07 and empty-venue bookings are kept but flagged <code>is_known_venue = false</code>.</td>
    <td align="center"><b><code>agg_venue_daily</code>.</b> Rows for future dates only count confirmed bookings not yet visited.</td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/image/bigquery/fct_payment_fees_schema.jpg" alt="Schema of fct_payment_fees"></td>
    <td width="50%"><img src="docs/image/bigquery/fct_fee_statements_preview.jpg" alt="Preview of fct_fee_statements"></td>
  </tr>
  <tr>
    <td align="center"><b><code>fct_payment_fees</code>.</b> Each paid payment with its local date, month and the rate in effect that day.</td>
    <td align="center"><b><code>fct_fee_statements</code>.</b> One row per venue and local month: 6 venues, September to November.</td>
  </tr>
</table>

Row counts per layer show what each step did:

| Entity | Bronze | Silver | Gold |
|---|---:|---:|---:|
| Bookings | 7,428 | 7,419 | 7,416 new bookings in `agg_venue_daily` |
| Payments | 8,140 | 8,136 | 7,753 paid, in `fct_payment_fees` |

Silver removes 9 duplicate bookings and 4 duplicate payments. Gold leaves out the 3 bookings for unknown
venues, and the pending and void payments, which earn no fee. `dq_issues` holds 239 rows.

### 4. Outputs

<table>
  <tr>
    <td width="50%"><img src="docs/image/outputs/daily_report_v04.jpg" alt="Daily report for Bondi Terrace"></td>
    <td width="50%"><img src="docs/image/outputs/fee_statement_v01.jpg" alt="October fee statement for Sundara Beach Club"></td>
  </tr>
  <tr>
    <td align="center"><b>Daily report.</b> Bondi Terrace, 16 November. The note explains the 4 bookings recorded in IDR.</td>
    <td align="center"><b>Fee statement.</b> Sundara Beach Club, October, with the rate change on 15 October.</td>
  </tr>
</table>

### 5. Dashboard in Metabase

Metabase reads the silver and gold tables in BigQuery. The dashboard **ClubTech venue performance** has
four tabs; it is built by `metabase/setup_dashboard.py` (see [Dashboard (Metabase)](#dashboard-metabase)).

<table>
  <tr>
    <td width="50%"><img src="docs/image/metabase/dashboard_venue.jpg" alt="Venue tab for Bondi Terrace"></td>
    <td width="50%"><img src="docs/image/metabase/dashboard_all_venues.jpg" alt="All venues tab"></td>
  </tr>
  <tr>
    <td align="center"><b>Venue.</b> Bondi Terrace up to 16 November: 1,226 new bookings, AUD 630,085 booked, a 10.9% no-show rate, daily activity and its fee statements.</td>
    <td align="center"><b>All venues.</b> New bookings by week (the last point is a part week), venues side by side, and data freshness: Kata Shore Club is 76 hours behind, so its reports are held.</td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/image/metabase/dashboard_billing.jpg" alt="Billing tab"></td>
    <td width="50%"><img src="docs/image/metabase/dashboard_data_quality.jpg" alt="Data quality tab"></td>
  </tr>
  <tr>
    <td align="center"><b>Billing.</b> 3 of 6 venues match finance for October, the differences, and every statement by month. November is a part month in this extract.</td>
    <td align="center"><b>Data quality.</b> 239 issues from the data checks, all alerts. Most are visits with no outcome recorded; the list leaves those out.</td>
  </tr>
</table>

## Outputs from one run

Run on the extract taken at 2026-11-17 18:00 UTC, for report date 2026-11-16 and statement month 2026-10.

| Folder | Contents |
| --- | --- |
| [outbox/2026-11-16/](outbox/2026-11-16/) | Reports for V01, V02, V04, V05, V06. **V03 is held** (see data problems). |
| [statements/2026-10/](statements/2026-10/) | One HTML statement per venue, [fee_statements.csv](statements/2026-10/fee_statements.csv), [reconciliation_vs_finance.csv](statements/2026-10/reconciliation_vs_finance.csv) |
| [alerts/](alerts/) | One Markdown + JSON file per job, period and venue; `_global` for issues tied to no venue |
| [docs/bondi_minimum_spend_memo.md](docs/bondi_minimum_spend_memo.md) | Part 3: memo to Bondi Terrace's manager |

## How to run

You need a `.env` (copy `.env.example`), with a Neon connection string, a BigQuery project, and a
service account key in `secrets/gcp-service-account.json` that can create datasets and run jobs.

**Without Airflow** (fastest way to reproduce the outputs):

```bash
uv venv --python 3.12 .venv && uv pip install -r requirements-dev.txt
.venv/bin/python -m pipeline.cli all --date 2026-11-16 --month 2026-10   # extract, dbt build, reports, statements
.venv/bin/python -m pytest tests                                         # cross-checks against the source
```

Each step also runs alone: `pipeline.cli extract | dbt | daily --date … [--venue V04] | fees --month …`.

**With Airflow** (3.3.2, LocalExecutor):

```bash
docker compose up -d --build        # UI on http://localhost:${AIRFLOW_PORT:-8080}
docker compose exec airflow-scheduler airflow dags test clubtech_ingestion_hourly
docker compose exec airflow-scheduler airflow dags test clubtech_dbt
docker compose exec airflow-scheduler airflow dags test clubtech_daily_report_v04 -c '{"report_date": "2026-11-16"}'
docker compose exec airflow-scheduler airflow dags test clubtech_fee_statements -c '{"month": "2026-10"}'
```

DAGs start paused. Because the extract is frozen at 17 November, scheduled runs today would report on
dates the data does not cover, and the completeness check would hold them. Use the `report_date` and
`month` params to run for the extract's dates.

### Dashboard (Metabase)

Metabase runs in the same Compose stack, on `http://localhost:${METABASE_PORT:-3000}`. It stores its own
data in a `metabase` database in the Compose Postgres, created by `metabase/init-db.sh` the first time
the volume is made. It reads BigQuery with its own key, `secrets/metabase-sa.json`, which only needs
**BigQuery Job User** on the project. The dashboard is built from code:

```bash
docker compose up -d metabase
.venv/bin/python metabase/setup_dashboard.py
```

The script is safe to rerun. It gives the Metabase key read access to silver and gold (bronze stays
closed), finishes Metabase's first-run setup with `MB_ADMIN_EMAIL` and `MB_ADMIN_PASSWORD` from `.env`,
adds BigQuery, then creates or updates every question and the dashboard **ClubTech venue performance**.
To change a chart, edit its SQL in the script and run it again.

| Tab | What it shows |
|---|---|
| Venue | One venue (filter, default Bondi Terrace): new bookings, booked value, cancellations, visits, no-show rate, daily activity, weekly booked value, its fee statements |
| All venues | New bookings by week per venue, venues side by side, data freshness (V03's stopped feed) |
| Billing | How many venues match finance, the reconciliation, every fee statement by month |
| Data quality | Issues by check and severity, and the list of issues |

Money is never added across venues, because each venue has its own currency. Charts stop at the last
complete day in the data.

## Scheduling the daily reports at 07:00 local time

There is one DAG per venue, `clubtech_daily_report_<venue>`, with
`CronTriggerTimetable("0 7 * * *", timezone=<venue's IANA zone>)`. Airflow then follows daylight
saving (Sydney, Nicosia, Los Angeles) and the half-hour offset in Colombo (+05:30) by itself. A
single hourly UTC job would never fire at 07:00 in Colombo, and a fixed UTC cron drifts an hour
twice a year.

Each run reports on the previous day in the venue's time zone. It first waits (a sensor in
reschedule mode, up to 2 hours) until the data reaches the end of that local day. If it never does,
the report is held with a `period_not_complete` alert rather than sent with a partial day.

The DAG list comes from [pipeline/venues.py](pipeline/venues.py), because Airflow needs it when it
parses the DAGs. Every run compares it with the `venues` table and raises an alert if a venue is
missing or its time zone changed.

The fee statements run at 09:00 UTC on the 1st. By then the previous month is over in every venue's
time zone; Los Angeles is the last, at 07:00 or 08:00 UTC.

## Metric definitions and the calls I made

All dates are the venue's local date, from its IANA `timezone`. The source timestamps are UTC.

| Metric | Implementation | Call made |
| --- | --- | --- |
| New bookings | `created_at` falls on the date | Includes bookings made and cancelled the same day: they were still made that day. |
| Booked value | Sum of `amount` for those bookings | Only bookings in the venue's currency. Others are counted as new bookings, left out of the value, and flagged on the report. |
| Cancellations | `status = cancelled` and `updated_at` falls on the date | The source has no `cancelled_at`, so `updated_at` is the proxy. It is wrong if a cancelled booking is edited again later. |
| Visits | `booking_date` is the date and `status = completed` | `no_show` is not a visit. Bookings for the date still `confirmed` after the day ended are shown separately on the report. |
| Fee | Σ over paid payments of ±amount × rate in effect on the local payment date | Rounded once, on the monthly total, half away from zero. Pending and void payments earn no fee. |

## Checks, and what happens when one fails

Two kinds of check:

1. **dbt tests** check the modelling. dbt builds silver first, then gold; gold is not built when
   silver or its tests fail. They check unique and non-null keys, accepted values after cleaning,
   statement totals equal the payments they are built from, every new booking is counted exactly
   once, and no statement mixes currencies. A failure stops `dbt build`, so gold is not refreshed.
   The reports then read the previous gold, whose `data_as_of` is too old, so they are held by the
   completeness check instead of going out stale.
2. **Data checks** look at the data itself. Each problem is a row in
   [gold dq_issues](dbt/models/gold/dq_issues.sql), with a severity:
   - **hold**: the output it affects (one venue's report for one date, or one venue's statement for
     one month) is not written, and the alert says why. A report or statement that is wrong does
     more harm than one that is late.
   - **alert**: the output is written, with the problem handled as described, and the alert goes to
     the data team. Where the problem changes how to read a number, the report says so too.

| Check | Severity | Applies to | What we do |
| --- | --- | --- | --- |
| `period_not_complete` | hold | report, statement | Data does not reach the end of the local day or month yet. Wait, then hold. |
| `venue_feed_stopped` | hold | report, statement | The venue has no activity since the period started while other venues do. A report of zeros would be false. |
| `unknown_booking_status` | hold | report | A status we cannot map cannot be counted. |
| `conflicting_payment_rows` | hold | statement | Same payment_id with different contents: we do not know the real payment. |
| `payment_currency_mismatch` | hold | statement | A fee must be in the venue's currency; there are no exchange rates. |
| `fee_rate_missing` / `fee_rate_ambiguous` / `fee_rate_overlap` | hold | statement | Zero or several rates for a payment date. |
| `duplicate_booking_rows` | alert | report | Keep the latest version (by `updated_at`). |
| `duplicate_payment_rows` | alert | statement | Identical copies counted once. |
| `nonstandard_booking_status` | alert | report | `'Cancelled'`, `'cancelled '` read as `cancelled`. |
| `booking_unknown_venue` | alert | all | Left out of every report; listed in `_global`. |
| `booking_currency_mismatch` | alert | report | Counted as a new booking, left out of booked value, noted on the report. |
| `visit_outcome_missing` | alert | report | Bookings still `confirmed` after their date; not visits; noted on the report. |
| `visit_on_closed_day`, `visit_before_booking`, `refund_exceeds_charges`, `payment_without_booking` | alert | varies | None found in this extract; kept as guards. |
| `pending_payments` | alert | statement | Not billed; if paid later, the statement is too low. Noted on the statement. |
| `utc_offset_differs` | alert | all | `venues.utc_offset` is a fixed number and wrong during daylight saving. Not used. |
| `finance_reconciliation` | alert | statement | Our fee differs from finance's control total. |
| `venue_not_scheduled` / `venue_timezone_changed` | alert | all | The DAG list and the venues table disagree. |

Extract-load has its own guard: it will not replace a bronze table with a snapshot that has more than
10% fewer rows than the last one.

## Data problems found

| # | Problem | How I found it | Decision |
| --- | --- | --- | --- |
| 1 | **V03 Kata Shore Club stops on 14 Nov 13:42 UTC.** About 20 bookings a day before, none after, while every other venue continues to 17 Nov. | Its 16 Nov report came out as all zeros with 13 visits still `confirmed`; checked the last activity per venue. | **Hold** V03's 16 Nov report (`venue_feed_stopped`). Its October statement is unaffected and is issued. |
| 2 | 9 bookings duplicated: 6 V01 bookings as identical rows, 3 V02 bookings as an older `confirmed` and a newer `cancelled` version. All on 16 Nov. | `GROUP BY booking_id HAVING count(*) > 1` | Keep the latest `updated_at`. Without this, V01 and V02 overcount on 16 Nov. |
| 3 | 4 V06 payments duplicated as identical rows in October (985 USD of charges). | Same check on `payment_id`. | Count once. Finance did too: V06 matches. |
| 4 | 4 booking statuses not lower case or with trailing spaces (`'Cancelled'`, `'cancelled '`). | `SELECT DISTINCT '[' \|\| status \|\| ']'` | Trim and lower-case. Otherwise those cancellations are lost. |
| 5 | 3 bookings for venues not in `venues`: two for `V07`, one with an empty `venue_id` (`UNK-000001`). | Left join bookings to venues. | Leave out of reports, alert. |
| 6 | 4 Bondi (V04) bookings on 16 Nov have amount and currency in IDR (1.5M–2.7M IDR), while their payments are in AUD (270–435 AUD). | Booking currency vs venue currency; then their payments. | The booking rows are wrong, the payments right. Count them as new bookings, leave them out of booked value, say so on the report. Fees are unaffected (payments are AUD). |
| 7 | `venues.utc_offset` is a fixed value: wrong for Sydney before 4 Oct (+10, not +11), Nicosia before 25 Oct (+3, not +2), Los Angeles all of October (−7, not −8). | Compared it with the real offset of each payment's time zone. | Ignore it; use `timezone`. Using it would move payments near midnight into the wrong day and month: it changes V04, V05 and V06 October fees. |
| 8 | 190 venue-dates with bookings still `confirmed` after their visit date. | Bookings with `booking_date` in the past and `status = confirmed`. | Not counted as visits; noted on the report and alerted. |
| 9 | Pending charges in October at every venue (e.g. V01: 24 charges, 94.6M IDR). | Status counts per month. | Not billed; noted on the statement. |
| 10 | 16 Nov 2026 is a Monday, when V05 is closed: 0 visits but 8 new bookings. | Checked V05's zero visits against `closed_days`. | Not a problem: bookings are made online. No closed-day visits exist. |

## Reconciliation with finance

| Venue | Ours | Finance | Difference | Why |
| --- | ---: | ---: | ---: | --- |
| V01 | 111,997,925.00 IDR | 124,913,125.00 IDR | +12,915,200.00 | Rate change on 15 Oct (5% → 4%); see note |
| V02 | 963,951.00 LKR | 989,421.00 LKR | +25,470.00 | Finance included void charges |
| V03 | 374,634.43 THB | 374,634.42 THB | −0.01 | Rounding |
| V04 | 10,511.11 AUD | 10,511.11 AUD | 0 | |
| V05 | 2,485.20 EUR | 2,485.20 EUR | 0 | |
| V06 | 5,793.22 USD | 5,793.22 USD | 0 | |

**Note for finance (draft):**

> Three of six October fees match. For **Lagoon House Mirissa (V02)** the difference of 25,470 LKR is
> exactly 6% of 424,500 LKR in voided charges: your figure includes void payments, which were never
> collected, so we have left them out. For **Kata Shore Club (V03)** the exact fee is 374,634.425 THB;
> we round half up to .43 and you rounded down to .42. We suggest agreeing on one rule.
> For **Sundara Beach Club (V01)** the rate fell from 5% to 4% on 15 October. We apply 4% to payments
> made from 15 October (Bali time). Your figure is 12.9M IDR higher and close to 5% for almost the
> whole month; could you confirm which date you switched rates on?

*TODO: confirm the V01 explanation.* Finance's figure equals 5% on 2,437,162,500 IDR of the net plus 4%
on the remaining 76,375,000. No cut-off date reproduces it exactly: the closest is around
30 Oct 20:30 local. So it is not simply "5% all month" (that gives 125,676,875).

## Part 3: Bondi Terrace analysis

The memo is [docs/bondi_minimum_spend_memo.md](docs/bondi_minimum_spend_memo.md). The SQL behind it is in
[dbt/analyses/](dbt/analyses/), so it reads the same cleaned silver tables as the pipeline but creates
nothing in the warehouse:

```bash
.venv/bin/python -m pipeline.cli dbt   # if silver is not built yet
.venv/bin/dbt compile --project-dir dbt --profiles-dir dbt --select bondi_minimum_spend_before_after bondi_minimum_spend_weekly
# then run dbt/target/compiled/clubtech/analyses/*.sql in the BigQuery console
```

Choices in the analysis:

- **Visit date, not booking date.** No-shows and revenue only exist once the visit has happened.
  Grouped by booking date, the last weeks show almost no no-shows only because those visits are still
  in the future.
- **28 days before vs 28 after** (22 Sep – 19 Oct, 20 Oct – 16 Nov): the same number of each weekday
  on both sides. 16 Nov is the last complete day in the extract.
- **Other venues as a comparison**, for trends across the platform (no-shows fell everywhere). They are
  in other markets and seasons, so they are a rough guide, not a control group.
- **Significance:** Welch t-test for average value, two-proportion z-tests for no-show and cancellation
  rates, computed in the SQL.
- The 4 Bondi bookings recorded in IDR are left out; V03 is cut at 13 Nov, where its data stops.

## How I know the numbers are right

- **Independent recomputation** ([tests/test_crosscheck.py](tests/test_crosscheck.py)): reads the Neon source directly and
  recomputes the October fees and the 16 Nov metrics in plain Python with `zoneinfo`, sharing no SQL
  with dbt. Both match gold exactly.
- **Finance's control totals**: three venues match to the cent, and the other three differences have
  specific explanations (above). The V04, V05 and V06 matches only happen with IANA time zones and
  deduplicated payments; with the fixed `utc_offset`, or without deduplication, they stop matching.
  That confirms both decisions.
- **dbt tests** (42) for keys, accepted values, and totals that must agree between models.
- **Unit tests** ([tests/test_checks.py](tests/test_checks.py)) for local-day and month boundaries in daylight saving and at +05:30.
- **Airflow and CLI agree**: running the DAGs produced byte-identical statements, reports and alerts
  to the CLI run.

## Layout

```
dags/
  bigquery_ingestion_dags/   clubtech_ingestion_hourly: Neon to BigQuery bronze
  dbt_dags/                  clubtech_dbt: dbt_silver >> dbt_gold
  report_dags/               one daily report DAG per venue, monthly fee statements
pipeline/        extract-load, checks, alerts, report and statement builders, CLI
  templates/     Clubtech-branded HTML for reports and statements (brand.css shared; logo from clubtechglobal.com)
dbt/             models (silver, gold), tests, finance seed, analyses (Bondi)
metabase/        dashboard as code (setup_dashboard.py), Postgres init for Metabase's own database
docs/            Bondi Terrace memo; image/ diagrams and screenshots; diagrams/ diagram sources
tests/           pytest: cross-check against the source, period gates
outbox/ statements/ alerts/   outputs of one run
```

## Still to do

- Confirm the V01 reconciliation with finance.
- In production: send alerts to Slack/e-mail instead of files, and send reports by e-mail from `outbox/`.

## AI use

**Tool:** Claude Code, for setup, code, SQL, documentation and the deck draft.

My background is data analysis, extended into analytics engineering, so the initial setup and
ingestion were the hardest parts for me. That is where AI helped most. I kept the decisions that
need business context, and I checked every number myself.

| Part | AI helped with | My decisions and review |
|---|---|---|
| Initial setup | Docker Compose, Airflow 3, Neon to BigQuery ingestion | Checked the flow and ran it until it succeeded |
| Orchestration | Wrote the DAGs and the Asset | Separated ingestion, the dbt run and the reports; one DAG per venue at 07:00 local time |
| dbt | Initial setup, SQL checks to catch errors | Data model, SQL logic, naming, business rules, and what is held versus alerted |
| Metabase | Docker setup and the dashboard script | Which metrics and charts, and the review |
| Documentation | README, diagrams and deck draft | Narrative and final review |

**How I checked the output.** I did not take a number from the AI on trust. Each one goes through
the checks in [How I know the numbers are right](#how-i-know-the-numbers-are-right): an independent
recomputation from the source, finance's control totals, dbt tests and unit tests.

**Where AI got it wrong, and how I noticed:**

- **Fixed `utc_offset`.** The AI turned timestamps into local dates with `venues.utc_offset`. With
  that, the October fees for Bondi Terrace, Amathus Bay Club and Pacific Cove Club did not match
  finance. Sydney, Nicosia and Los Angeles changed offset during October, so the fixed number put
  payments near midnight on the wrong day and in the wrong month. I switched every date to the
  venue's IANA time zone, and all three matched.
- **Duplicate payments.** The AI's fee model counted every payment row, so Pacific Cove's
  4 duplicated October payments (USD 985 of charges) were billed twice and its fee was above
  finance's. Grouping by `payment_id` found the duplicates. They are now counted once, and the
  check `duplicate_payment_rows` raises an alert.

**What I take from it.** AI can generate a pipeline quickly, including the parts I found hardest.
That makes the human in the loop more important, not less: here, both mistakes were caught only by
knowing what finance's numbers should be. The most valuable skill is moving toward understanding
the business and its context.
