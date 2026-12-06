"""Airflow assets shared by the DAGs, so producer and consumer cannot drift apart."""
from airflow.sdk import Asset

BRONZE_READY = Asset("clubtech_bronze_ready")
# Silver and gold are built inside clubtech_dbt, so no DAG waits on these two.
# They show in the Assets view when each layer last refreshed with passing tests.
SILVER_READY = Asset("clubtech_silver_ready")
GOLD_READY = Asset("clubtech_gold_ready")
