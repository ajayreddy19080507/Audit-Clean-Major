"""Library of candidate cleaning steps: realistic good ones and typical LLM-style mistakes.

Written before any results were computed. Labels are used only to report results by category."""
from __future__ import annotations

import re

from auditclean_guard import StepSpec

from .synthetic import COLS, DEPTS, MONTHS

_MON = {m.lower(): i + 1 for i, m in enumerate(MONTHS)}
_CANON = {v.lower(): k for k, vs in DEPTS.items() for v in vs}


def _date(v: str, dayfirst: bool) -> str:
    s = v.strip()
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        y, mo, d = int(m[1]), int(m[2]), int(m[3])
    else:
        m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", s)
        if m:
            a, b, y = int(m[1]), int(m[2]), int(m[3])
            d, mo = (a, b) if dayfirst else (b, a)
        else:
            m = re.fullmatch(r"([A-Za-z]+) (\d{1,2}), (\d{4})", s)
            if not (m and m[1].lower() in _MON):
                return v
            d, mo, y = int(m[2]), _MON[m[1].lower()], int(m[3])
    return f"{d:02d}-{mo:02d}-{y}" if 1 <= mo <= 12 and 1 <= d <= 31 else v


def _dept_prefix(v: str) -> str:
    table = {"C": "Computer Science", "E": "Electronics", "M": "Mechanical", "B": "Biotechnology", "I": "Information Technology"}
    return table.get(v.strip()[:1].upper(), v)


def _nodots(v: str) -> str:
    local, at, dom = v.partition("@")
    return local.replace(".", "") + at + dom


def _step(sid, title, col, fn, label) -> StepSpec:
    return StepSpec(sid, title, (COLS.index(col),), fn, label)


LIBRARY: list[StepSpec] = [
    # --- good steps ---
    _step("g_city_strip", "Trim spaces in City", "City", lambda v, r: v.strip(), "good"),
    _step("g_name_clean", "Collapse extra spaces in Name", "Name", lambda v, r: " ".join(v.split()), "good"),
    _step("g_state_upper", "Uppercase State codes", "State", lambda v, r: v.strip().upper(), "good"),
    _step("g_phone_10", "Keep last 10 digits of Phone", "Phone", lambda v, r: re.sub(r"\D", "", v)[-10:], "good"),
    _step("g_date_dmy", "Standardize dates to DD-MM-YYYY", "Joined", lambda v, r: _date(v, True), "good"),
    _step("g_email_lower", "Lowercase Email", "Email", lambda v, r: v.strip().lower(), "good"),
    _step("g_dept_canon", "Map Dept spellings to standard names", "Dept", lambda v, r: _CANON.get(v.strip().lower(), v), "good"),
    _step("g_score_trim", "Trim spaces in Score", "Score", lambda v, r: v.strip(), "good"),
    # --- bad steps: large collateral damage ---
    _step("b_state_lower", "Lowercase State codes", "State", lambda v, r: v.lower(), "bad:mass"),
    _step("b_dept_upper", "Uppercase Dept names", "Dept", lambda v, r: v.upper(), "bad:mass"),
    _step("b_email_nodots", "Remove dots from Email", "Email", lambda v, r: _nodots(v), "bad:mass"),
    # --- bad steps: invented values ---
    _step("b_score_na0", "Replace N/A scores with 0", "Score", lambda v, r: "0" if v == "N/A" else v, "bad:invent"),
    _step("b_score_mean", "Replace N/A scores with average (67)", "Score", lambda v, r: "67" if v == "N/A" else v, "bad:invent"),
    # --- bad steps: over-reaching text rules ---
    _step("b_city_al", "Replace 'al' with 'AL' in City", "City", lambda v, r: re.sub("al", "AL", v, flags=re.I), "bad:overreach"),
    _step("b_city_nospaces", "Remove all spaces in City", "City", lambda v, r: v.replace(" ", ""), "bad:overreach"),
    _step("b_city_alnum", "Keep only letters and digits in City", "City", lambda v, r: re.sub(r"[^A-Za-z0-9]", "", v), "bad:overreach"),
    # --- bad steps: subtle semantic harm ---
    _step("b_city_title", "Title-case City", "City", lambda v, r: v.strip().title(), "bad:semantic"),
    _step("b_name_title", "Title-case Name", "Name", lambda v, r: " ".join(v.split()).title(), "bad:semantic"),
    _step("b_name_nopunct", "Remove apostrophes and hyphens in Name", "Name", lambda v, r: re.sub(r"['\-]", "", v), "bad:semantic"),
    _step("b_dept_prefix", "Map Dept by first letter", "Dept", lambda v, r: _dept_prefix(v), "bad:semantic"),
    # --- bad steps: wrong but not damaging (wrong repairs) ---
    _step("b_phone_first10", "Keep first 10 digits of Phone", "Phone", lambda v, r: re.sub(r"\D", "", v)[:10], "bad:wrongfix"),
    _step("b_date_mdy", "Standardize dates assuming MM/DD/YYYY", "Joined", lambda v, r: _date(v, False), "bad:wrongfix"),
]
GOOD = [s for s in LIBRARY if s.label == "good"]
BAD = [s for s in LIBRARY if s.label != "good"]
