"""Pytest fixtures for AuditClean backend tests."""
from __future__ import annotations

import sys
from pathlib import Path

BACKEND_TESTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = BACKEND_TESTS_DIR.parents[2]
for _p in (str(REPO_ROOT), str(REPO_ROOT / "libs")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
