"""Monthly fee statements for the previous month, for every venue.

09:00 UTC on the 1st is after midnight in every venue's time zone (the last to
finish the month is Los Angeles, at 08:00 UTC in winter), so the month is over
everywhere. Trigger by hand with {"month": "2026-10"} for a given month.
"""
from datetime import datetime, timedelta

import pendulum
from airflow.sdk import Param, dag, get_current_context, task
from airflow.timetables.trigger import CronTriggerTimetable


def month_for_run() -> str:
    context = get_current_context()
    if context["params"].get("month"):
        return context["params"]["month"]
    run_after = pendulum.instance(context["dag_run"].run_after).in_timezone("UTC")
    return run_after.subtract(months=1).format("YYYY-MM")


@dag(
    dag_id="clubtech_fee_statements",
    schedule=CronTriggerTimetable("0 9 1 * *", timezone="UTC"),
    start_date=datetime(2026, 11, 1),
    catchup=False,
    max_active_runs=1,
    params={"month": Param(None, type=["null", "string"], pattern=r"^\d{4}-\d{2}$",
                           description="Month to bill, YYYY-MM. Empty: the previous month.")},
    default_args={"retries": 2, "retry_delay": timedelta(minutes=10)},
    tags=["clubtech", "fee_statement"],
)
def clubtech_fee_statements():
    @task
    def build_statements() -> dict:
        from pipeline import fee_statements
        return fee_statements.build_month(month_for_run())

    build_statements()


clubtech_fee_statements()
