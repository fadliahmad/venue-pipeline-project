"""Hourly: copy the Neon source tables into BigQuery bronze."""
from datetime import datetime, timedelta

from airflow.sdk import dag, task

from pipeline.assets import BRONZE_READY
from pipeline.tables import TABLES


@dag(
    dag_id="clubtech_ingestion_hourly",
    schedule="@hourly",
    start_date=datetime(2026, 11, 1),
    catchup=False,
    max_active_runs=1,
    default_args={"retries": 2, "retry_delay": timedelta(minutes=5)},
    tags=["clubtech", "ingestion"],
)
def clubtech_ingestion_hourly():
    @task
    def extract_load(table: str) -> int:
        from pipeline.extract_load import sync_table
        return sync_table(table)

    # Runs only if every table loaded, so dbt never builds on a partial bronze.
    @task(outlets=[BRONZE_READY])
    def bronze_ready(rows: list[int]) -> int:
        return sum(rows)

    bronze_ready(extract_load.expand(table=list(TABLES)))


clubtech_ingestion_hourly()
