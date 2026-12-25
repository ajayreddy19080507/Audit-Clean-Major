"""Backend configuration and import-path setup."""
from __future__ import annotations

import os
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent
APP_DIR = BACKEND_DIR.parent
REPO_ROOT = APP_DIR.parent
LIBS_DIR = REPO_ROOT / "libs"

for _p in (str(REPO_ROOT), str(LIBS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB
ALLOWED_EXTENSIONS = {".csv", ".xlsx"}
ALLOWED_ORIGINS = ["http://localhost:5173", "http://localhost:3000"]

DATA_DIR = Path(os.environ.get("AUDITCLEAN_DATA_DIR", str(BACKEND_DIR / "data")))
UPLOAD_DIR = Path(os.environ.get("AUDITCLEAN_UPLOAD_DIR", str(BACKEND_DIR / "uploads")))
DB_PATH = Path(os.environ.get("AUDITCLEAN_DB_PATH", str(DATA_DIR / "auditclean.db")))
DEFAULT_MODEL = os.environ.get("AUDITCLEAN_MODEL", "gemini-3.5-flash-lite")
SAMPLE_ROWS_K = 20
MAX_PLAN_STEPS = 10
