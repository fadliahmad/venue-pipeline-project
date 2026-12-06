"""Render the README diagrams to docs/image/architecture.jpg and docs/image/erd.jpg.

    .venv/bin/python docs/diagrams/render.py              # both, ERD from the saved schema.json
    .venv/bin/python docs/diagrams/render.py --refresh    # first re-read the gold schema from BigQuery
    .venv/bin/python docs/diagrams/render.py erd          # only one of them

architecture.html is drawn by hand: edit it, then render. The ERD's columns come
from schema.json, so after changing a gold model run with --refresh. Needs Google
Chrome (set CHROME to its path if it is not in the default place) and Pillow.
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
OUT = ROOT / "docs" / "image"
CHROME = os.environ.get("CHROME", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
SIZES = {"architecture": (2800, 1290), "erd": (2700, 1440)}


def refresh_schema() -> None:
    """Columns and types of every gold table, plus the two silver tables the ERD shows."""
    sys.path.insert(0, str(ROOT))
    from pipeline import bq
    from pipeline.settings import env

    schema = {}
    for layer, only in (("gold", None), ("silver", {"std_venues", "finance_control_totals"})):
        rows = bq.query(f"""
            select table_name, column_name, data_type
            from `{env('BQ_PROJECT_ID')}.{env(bq.LAYERS[layer])}.INFORMATION_SCHEMA.COLUMNS`
            order by table_name, ordinal_position""")
        for r in rows:
            if only is None or r["table_name"] in only:
                schema.setdefault(r["table_name"], []).append([r["column_name"], r["data_type"]])
    (HERE / "schema.json").write_text(json.dumps(schema, indent=1) + "\n")
    print(f"schema.json: {len(schema)} tables")


def screenshot(html: Path, name: str) -> None:
    width, height = SIZES[name]
    with tempfile.TemporaryDirectory() as tmp:
        png = Path(tmp) / f"{name}.png"
        subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars",
                        "--force-device-scale-factor=1", "--virtual-time-budget=3000",
                        f"--window-size={width},{height}", f"--screenshot={png}", html.as_uri()],
                       check=True, capture_output=True)
        Image.open(png).convert("RGB").save(OUT / f"{name}.jpg", quality=90)
    print(f"docs/image/{name}.jpg")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("which", nargs="*", choices=list(SIZES), help="default: both")
    parser.add_argument("--refresh", action="store_true", help="re-read the schema from BigQuery first")
    args = parser.parse_args()
    which = args.which or list(SIZES)

    if "architecture" in which:
        screenshot(HERE / "architecture.html", "architecture")
    if "erd" in which:
        if args.refresh:
            refresh_schema()
        sys.path.insert(0, str(HERE))
        from erd import build_html
        html = build_html(json.loads((HERE / "schema.json").read_text()))
        # Written next to the logos so relative paths would also work; removed afterwards.
        page = HERE / "_erd.html"
        page.write_text(html)
        try:
            screenshot(page, "erd")
        finally:
            page.unlink()


if __name__ == "__main__":
    main()
