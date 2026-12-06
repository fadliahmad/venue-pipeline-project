"""Run dbt with the settings from pipeline.settings, locally or inside Airflow."""
import os
import shlex
import shutil
import subprocess

from pipeline.settings import ROOT

DBT_DIR = ROOT / "dbt"

# Shared with dags/dbt_dags/clubtech_dbt.py, so the CLI builds the layers the same way.
SILVER_SELECT = '--select "resource_type:seed path:models/silver" --indirect-selection cautious'
GOLD_SELECT = '--select "path:models/gold"'


def dbt_bin() -> str:
    if os.environ.get("DBT_BIN"):
        return os.environ["DBT_BIN"]
    local = ROOT / ".venv" / "bin" / "dbt"
    return str(local) if local.exists() else (shutil.which("dbt") or "dbt")


def run(*args: str) -> None:
    cmd = [dbt_bin(), *args, "--project-dir", str(DBT_DIR), "--profiles-dir", str(DBT_DIR)]
    print("+", " ".join(cmd), flush=True)
    result = subprocess.run(cmd, env=os.environ.copy())
    if result.returncode != 0:
        raise RuntimeError(f"dbt {' '.join(args)} failed with exit code {result.returncode}")


def build() -> None:
    """Silver, then gold. Gold is not built if silver or its tests fail."""
    for selection in (SILVER_SELECT, GOLD_SELECT):
        run("build", *shlex.split(selection))

