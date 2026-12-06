"""Copy the source tables from Neon into BigQuery bronze.

Every run replaces each bronze table with a full snapshot. The tables are small
(a few thousand rows), and a snapshot also picks up rows the source edits or
deletes in place, which a watermark on updated_at would miss: payments has no
updated_at at all. Bronze keeps the data as it is in the source, duplicates and
all; cleaning happens in dbt so every fix is visible in SQL.

The source is opened read-only. Nothing in this pipeline writes to it.
"""
import logging
import os
import tempfile
from datetime import datetime, timezone

import psycopg2
import pyarrow as pa
import pyarrow.parquet as pq
from google.api_core.exceptions import NotFound
from google.cloud import bigquery

from pipeline import bq
from pipeline.settings import env
from pipeline.tables import TABLES, Table

log = logging.getLogger(__name__)

# A snapshot that loses more than this share of rows is probably a broken
# extract, not real deletes. Refuse to replace bronze with it.
MAX_ROW_DROP = 0.10

ARROW_TYPES = {
    "STRING": pa.string(), "DATE": pa.date32(), "NUMERIC": pa.decimal128(38, 9),
    # Source columns are timestamp without time zone, documented as UTC.
    "TIMESTAMP": pa.timestamp("us", tz="UTC"),
}


def source_connection():
    conn = psycopg2.connect(env("NEON_DATABASE_URL"))
    conn.set_session(readonly=True)
    return conn


def bronze_table_id(table: Table) -> str:
    return f"{env('BQ_PROJECT_ID')}.{env('BQ_DATASET_BRONZE')}.{table.name}"


def arrow_schema(table: Table) -> pa.Schema:
    fields = [(name, ARROW_TYPES[kind]) for name, kind in table.columns]
    return pa.schema(fields + [("_extracted_at", ARROW_TYPES["TIMESTAMP"])])


def bigquery_schema(table: Table) -> list:
    fields = [bigquery.SchemaField(name, kind) for name, kind in table.columns]
    return fields + [bigquery.SchemaField("_extracted_at", "TIMESTAMP")]


def extract(conn, table: Table, path: str) -> int:
    schema = arrow_schema(table)
    columns = ", ".join(name for name, _ in table.columns)
    with conn.cursor() as cur:
        cur.execute(f'SELECT {columns} FROM "{env("SOURCE_SCHEMA")}"."{table.name}"')
        rows = cur.fetchall()
    conn.commit()
    extracted_at = datetime.now(timezone.utc)
    data = {name: [row[i] for row in rows] for i, (name, _) in enumerate(table.columns)}
    data["_extracted_at"] = [extracted_at] * len(rows)
    pq.write_table(pa.table(data, schema=schema), path)
    return len(rows)


def check_row_drop(client, table: Table, new_rows: int) -> None:
    try:
        previous = client.get_table(bronze_table_id(table)).num_rows
    except NotFound:
        return
    if previous and new_rows < previous * (1 - MAX_ROW_DROP):
        raise ValueError(f"{table.name}: {previous} rows would become {new_rows}. "
                         "Refusing to replace bronze; check the source first.")


def ensure_dataset(client) -> None:
    dataset = bigquery.Dataset(f"{env('BQ_PROJECT_ID')}.{env('BQ_DATASET_BRONZE')}")
    dataset.location = env("BQ_LOCATION")
    client.create_dataset(dataset, exists_ok=True)


def sync_table(name: str) -> int:
    table = TABLES[name]
    client = bq.client()
    ensure_dataset(client)
    conn = source_connection()
    try:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, f"{table.name}.parquet")
            rows = extract(conn, table, path)
            check_row_drop(client, table, rows)
            config = bigquery.LoadJobConfig(source_format=bigquery.SourceFormat.PARQUET,
                                            schema=bigquery_schema(table),
                                            write_disposition=bigquery.WriteDisposition.WRITE_TRUNCATE)
            with open(path, "rb") as f:
                client.load_table_from_file(f, bronze_table_id(table), job_config=config).result()
    finally:
        conn.close()
    log.info("%s: loaded %s rows into bronze", table.name, rows)
    return rows


def sync_all() -> dict:
    return {name: sync_table(name) for name in TABLES}
