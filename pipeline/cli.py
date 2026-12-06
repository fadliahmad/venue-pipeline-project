"""Run the pipeline without Airflow, e.g. for the take-home's single run:

    python -m pipeline.cli all --date 2026-11-16 --month 2026-10
"""
import argparse
import logging
from datetime import date

from pipeline import daily_report, dbt, extract_load, fee_statements


def main() -> None:
    parser = argparse.ArgumentParser(prog="pipeline")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("extract", help="copy Neon source tables into BigQuery bronze")
    sub.add_parser("dbt", help="dbt build: silver, gold, tests")
    daily = sub.add_parser("daily", help="daily venue reports into outbox/")
    daily.add_argument("--date", required=True, type=date.fromisoformat, help="local report date")
    daily.add_argument("--venue", action="append", help="venue id; repeat for several (default: all)")
    fees = sub.add_parser("fees", help="monthly fee statements into statements/")
    fees.add_argument("--month", required=True, help="YYYY-MM")
    everything = sub.add_parser("all", help="extract, dbt, daily reports and fee statements")
    everything.add_argument("--date", required=True, type=date.fromisoformat)
    everything.add_argument("--month", required=True)
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    if args.command in ("extract", "all"):
        print(extract_load.sync_all())
    if args.command in ("dbt", "all"):
        dbt.build()
    if args.command in ("daily", "all"):
        print(daily_report.build_all(args.date, getattr(args, "venue", None)))
    if args.command in ("fees", "all"):
        print(fee_statements.build_month(args.month))


if __name__ == "__main__":
    main()
