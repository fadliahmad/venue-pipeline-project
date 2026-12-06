"""One DAG per venue, each at 07:00 in the venue's own time zone, reporting on the previous local day.

A cron in the venue's time zone follows daylight saving (Sydney, Nicosia, Los
Angeles) and half-hour offsets (Colombo, +05:30) without any arithmetic here.
An hourly UTC DAG would never land on 07:00 in Colombo.

Trigger a run by hand with {"report_date": "2026-11-16"} to report on a given date.
"""
from datetime import date, timedelta

import pendulum
from airflow.sdk import Param, dag, get_current_context, task
from airflow.timetables.trigger import CronTriggerTimetable

from pipeline.venues import VENUE_TIMEZONES

# Wait this long after 07:00 for late data before holding the report.
WAIT_FOR_DATA = timedelta(hours=2)


def report_date_for_run() -> date:
    context = get_current_context()
    override = context["params"].get("report_date")
    if override:
        return date.fromisoformat(override)
    tz = context["dag"].timezone
    return pendulum.instance(context["dag_run"].run_after).in_timezone(tz).date() - timedelta(days=1)


def make_dag(venue_id: str, tz: str):
    @dag(
        dag_id=f"clubtech_daily_report_{venue_id.lower()}",
        schedule=CronTriggerTimetable("0 7 * * *", timezone=tz),
        start_date=pendulum.datetime(2026, 11, 1, tz=tz),
        catchup=False,
        max_active_runs=1,
        params={"report_date": Param(None, type=["null", "string"], format="date",
                                     description="Local date to report on. Empty: yesterday in the venue's time zone.")},
        default_args={"retries": 2, "retry_delay": timedelta(minutes=5)},
        tags=["clubtech", "daily_report", venue_id],
        doc_md=f"Daily report for {venue_id}, sent at 07:00 {tz}.",
    )
    def daily_report():
        @task.sensor(poke_interval=600, timeout=WAIT_FOR_DATA.total_seconds(), mode="reschedule")
        def wait_for_complete_data():
            """Done once the data reaches the end of the report day in the venue's time zone."""
            from airflow.sdk import PokeReturnValue

            from pipeline import checks
            _, end = checks.local_day_bounds(report_date_for_run(), tz)
            return PokeReturnValue(is_done=checks.data_as_of() >= end)

        # all_done: after the sensor times out, this still runs and holds the
        # report with a period_not_complete alert, rather than failing silently.
        @task(trigger_rule="all_done")
        def build_report() -> str:
            from pipeline import daily_report as builder
            day = report_date_for_run()
            builder.build_global_alerts(day)
            return builder.build_venue_report(venue_id, day)

        wait_for_complete_data() >> build_report()

    return daily_report()


for _venue_id, _tz in VENUE_TIMEZONES.items():
    make_dag(_venue_id, _tz)
