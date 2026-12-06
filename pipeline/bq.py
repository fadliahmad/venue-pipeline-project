"""Small BigQuery helpers shared by the extract-load and the report builders."""
from datetime import date

from google.cloud import bigquery

from pipeline.settings import env

LAYERS = {"bronze": "BQ_DATASET_BRONZE", "silver": "BQ_DATASET_SILVER", "gold": "BQ_DATASET_GOLD"}


def client() -> bigquery.Client:
    return bigquery.Client(project=env("BQ_PROJECT_ID"), location=env("BQ_LOCATION"))


def table(layer: str, name: str) -> str:
    return f"`{env('BQ_PROJECT_ID')}.{env(LAYERS[layer])}.{name}`"


def _param(name, value):
    if isinstance(value, date):
        return bigquery.ScalarQueryParameter(name, "DATE", value)
    return bigquery.ScalarQueryParameter(name, "STRING", value)


def query(sql: str, **params) -> list[dict]:
    config = bigquery.QueryJobConfig(query_parameters=[_param(k, v) for k, v in params.items()])
    return [dict(row.items()) for row in client().query(sql, job_config=config).result()]
