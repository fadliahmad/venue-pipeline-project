"""Settings from the environment. Local runs read .env; Docker passes the same file via env_file."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("'\""))


def resolve(path: str) -> Path:
    p = Path(path)
    return p if p.is_absolute() else ROOT / p


_load_dotenv(ROOT / ".env")
if "GOOGLE_APPLICATION_CREDENTIALS" in os.environ:
    os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = str(resolve(os.environ["GOOGLE_APPLICATION_CREDENTIALS"]))

OUTPUT_ROOT = resolve(os.environ.get("OUTPUT_ROOT", "."))
OUTBOX_DIR = OUTPUT_ROOT / "outbox"
STATEMENTS_DIR = OUTPUT_ROOT / "statements"
ALERTS_DIR = OUTPUT_ROOT / "alerts"


def env(name: str) -> str:
    return os.environ[name]
