#!/bin/bash
# Runs once, when the Compose Postgres volume is first created: a role and a
# database for Metabase's own data, next to Airflow's metadata database.
set -euo pipefail
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<SQL
CREATE ROLE metabase LOGIN PASSWORD '${MB_DB_PASS}';
CREATE DATABASE metabase OWNER metabase;
SQL
