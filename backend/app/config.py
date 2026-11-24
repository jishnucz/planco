"""Runtime configuration from environment variables."""
from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_env_file(path: Path) -> None:
    """Minimal .env support (KEY=value lines). Real environment variables win."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


PUBLIC_COPY = os.environ.get("KBP_NO_ENV_FILE") == "1"  # a public server (Render, the showroom): no keys, no settings from the web
if not PUBLIC_COPY:  # a public copy (showroom) runs without the owner's API keys
    _load_env_file(BASE_DIR / ".env")
# the owner's plans (father_cp, rough_draw28, ...) live in testing/rundata: use it whenever it is there, so every way of
# starting the app (start.bat, the README command, an editor) opens the same plans; KBP_DATA_DIR still overrides
_OWNER_DATA = BASE_DIR.parent / "testing" / "rundata"
DATA_DIR = Path(os.environ.get("KBP_DATA_DIR") or (_OWNER_DATA if (_OWNER_DATA / "app.db").exists() else BASE_DIR / "data"))
DATABASE_URL = os.environ.get("DATABASE_URL", f"sqlite:///{(DATA_DIR / 'app.db').as_posix()}")
DATABASE_URL_UNPOOLED = os.environ.get("DATABASE_URL_UNPOOLED", "")  # Neon's direct connection: used for creating / upgrading tables
STORAGE_DIR = Path(os.environ.get("KBP_STORAGE_DIR", DATA_DIR / "artifacts"))
ANTHROPIC_MODEL = os.environ.get("KBP_ANTHROPIC_MODEL", "claude-opus-5-5")
AI_PROVIDER = os.environ.get("KBP_AI_PROVIDER", "auto")  # auto | anthropic | offline
TOKEN_TTL_HOURS = int(os.environ.get("KBP_TOKEN_TTL_HOURS", "72"))
SEED_DEMO = os.environ.get("KBP_SEED_DEMO", "0") == "1"  # test-only demo account: off unless asked for
FILES_IN_DB = os.environ.get("KBP_FILES_IN_DB") == "1"  # uploads also kept in the database (hosts whose disk is wiped on restart)
SECRET_KEY = os.environ.get("KBP_SECRET_KEY", "")  # encrypts people's own AI keys (Render generates it)
PUBLIC_URL = os.environ.get("KBP_PUBLIC_URL", "").rstrip("/")  # e.g. https://planco.example.in; else the address the request came to
CORS_ORIGINS = [o for o in os.environ.get("KBP_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if o]
MAX_MODEL_BYTES = int(os.environ.get("KBP_MAX_MODEL_BYTES", str(2 * 1024 * 1024)))
MAX_ROOMS_PER_FLOOR = int(os.environ.get("KBP_MAX_ROOMS_PER_FLOOR", "80"))
MAX_FLOORS = int(os.environ.get("KBP_MAX_FLOORS", "6"))
