"""dbt builds silver then gold, each time clubtech_ingestion_hourly finishes loading bronze.

A failing dbt test stops the run and GOLD_READY does not fire. Reports keep
reading the previous gold, whose data_as_of is then too old, so the completeness
gate holds them instead of publishing stale numbers.
"""
from datetime import datetime, timedelta

from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import dag

from pipeline.assets import BRONZE_READY, GOLD_READY, SILVER_READY
from pipeline.dbt import GOLD_SELECT, SILVER_SELECT

DBT = "/home/airflow/dbt-venv/bin/dbt"
DBT_DIR = "/opt/airflow/dbt"
DBT_ARGS = f"--project-dir {DBT_DIR} --profiles-dir {DBT_DIR}"


@dag(
    dag_id="clubtech_dbt",
    schedule=[BRONZE_READY],
    start_date=datetime(2026, 11, 1),
    max_active_runs=1,
    default_args={"retries": 1, "retry_delay": timedelta(minutes=5)},
    tags=["clubtech", "medallion", "dbt"],
)
def clubtech_dbt():
    # The finance seed lives in silver. Cautious selection leaves tests that also
    # read gold models for dbt_gold, which would otherwise run here against the
    # gold tables of the previous run.
    dbt_silver = BashOperator(
        task_id="dbt_silver",
        bash_command=f"{DBT} build {DBT_ARGS} {SILVER_SELECT}",
        outlets=[SILVER_READY],
        execution_timeout=timedelta(minutes=30),
    )

    dbt_gold = BashOperator(
        task_id="dbt_gold",
        bash_command=f"{DBT} build {DBT_ARGS} {GOLD_SELECT}",
        outlets=[GOLD_READY],
        execution_timeout=timedelta(minutes=30),
    )

    dbt_silver >> dbt_gold


clubtech_dbt()
