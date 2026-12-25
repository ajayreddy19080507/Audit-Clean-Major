"""Rebuilds the viva demo: dataset, three 'cleaned' outputs and their metrics.

Run from the starter-kit root:  PYTHONPATH=libs python3 demo/make_demo.py

The data is synthetic and the AuditClean output is the scripted result of two approved steps
(trim City, uppercase State) and one rejected, flagged step ("N/A" -> 0). It illustrates the
design difference; it is NOT experimental evidence for the paper.
"""
import json
import re
from dataclasses import asdict
from pathlib import Path

from auditclean_core import Frame
from auditclean_eval import repair_metrics, step_effect

OUT = Path(__file__).parent
COLS = ["Customer", "City", "State", "Address", "Score"]
CLEAN = [
    ["Maria Lopez", "Birmingham", "AL", "12 Oak St", "91"],
    ["James Walker", "Dothan", "AL", "412 Valley Rd", "88"],
    ["Priya Nair", "Mobile", "AL", "7 Bay Ave", "N/A"],
    ["Omar Hassan", "Montgomery", "AL", "230 Main St", "76"],
    ["Chloe Martin", "Tuscaloosa", "AL", "55 River Rd", "95"],
    ["Daniel Kim", "Huntsville", "AL", "9 Elm St", "N/A"],
    ["Ana Alvarez", "Alexander City", "AL", "17 Palmetto Dr", "84"],
    ["Ethan Brooks", "Atlanta", "GA", "301 Peachtree St", "79"],
    ["Sofia Rossi", "Savannah", "GA", "22 Bull St", "90"],
    ["Liam O'Connor", "Macon", "GA", "640 Cherry St", "N/A"],
    ["Noor Ahmed", "Valdosta", "GA", "18 Patterson St", "86"],
    ["Grace Chen", "Gainesville", "GA", "73 Green St", "93"],
    ["Hugo Silva", "Albany", "GA", "4 Slappey Blvd", "81"],
    ["Isabel Gonzalez", "Miami", "FL", "1200 Brickell Ave", "N/A"],
    ["Tom Baker", "Tampa", "FL", "88 Bayshore Blvd", "77"],
    ["Leila Farouk", "Palm Beach", "FL", "5 Ocean Blvd", "89"],
    ["Ravi Patel", "Pensacola", "FL", "31 Palafox St", "92"],
    ["Emma Stone", "Daytona Beach", "FL", "640 Seabreeze Blvd", "N/A"],
    ["Marcus Reed", "Gadsden", "AL", "15 Broad St", "83"],
    ["Nina Salazar", "Fort Lauderdale", "FL", "9 Las Olas Blvd", "87"],
    ["Kofi Mensah", "Augusta", "GA", "27 Walton Way", "94"],
    ["Zoe Turner", "Jacksonville", "FL", "360 Riverside Ave", "78"],
    ["Ben Carter", "Orlando", "FL", "14 Orange Ave", "85"],
    ["Hana Sato", "Calhoun", "GA", "2 Court St", "80"],
]
# Planted errors (0-based row index): 6 lowercase state codes, 6 stray spaces in City.
STATE_LOWER = {1: "al", 4: "al", 6: "al", 8: "ga", 11: "ga", 12: "ga"}
CITY_SPACE = {3: "Montgomery ", 7: " Atlanta", 13: " Miami", 14: "Tampa ", 21: "Jacksonville ", 22: " Orlando"}

DIRTY = [list(r) for r in CLEAN]
for i, v in STATE_LOWER.items():
    DIRTY[i][2] = v
for i, v in CITY_SPACE.items():
    DIRTY[i][1] = v


def replace_all(rows, find, repl, cols=None):
    """Excel / Google Sheets 'Replace All' defaults: case-insensitive substring match."""
    pat = re.compile(re.escape(find), re.I)
    return [[pat.sub(lambda m: repl, v) if cols is None or c in cols else v
             for c, v in enumerate(r)] for r in rows]


def per_cell(rows, col, fn):
    return [[fn(v) if c == col else v for c, v in enumerate(r)] for r in rows]


def frame(rows):
    return Frame.from_rows(COLS, rows)


# Quick user: Ctrl+H, Replace All on the whole sheet (City selected for the space fix).
OPS = [("al -> AL", "al", "AL", None), ("ga -> GA", "ga", "GA", None),
       ("remove spaces (City only)", " ", "", {1}), ("N/A -> 0", "N/A", "0", None)]
quick, ops_log, cur = DIRTY, [], DIRTY
for name, f, r, cols in OPS:
    nxt = replace_all(cur, f, r, cols)
    e = step_effect(frame(cur), frame(nxt), frame(CLEAN))
    ops_log.append({"operation": name, "fixed": e.fixed, "broken": e.broken})
    cur = nxt
quick = cur

# Careful user: every replace scoped to the column it was meant for.
careful = replace_all(DIRTY, "al", "AL", {2})
careful = replace_all(careful, "ga", "GA", {2})
careful = replace_all(careful, " ", "", {1})
careful = replace_all(careful, "N/A", "0", {4})

# AuditClean (scripted): s1 trim City, s2 uppercase State; s3 "N/A -> 0" flagged (G2, G6) and rejected.
audit = per_cell(DIRTY, 1, str.strip)
audit = per_cell(audit, 2, lambda v: v.strip().upper())

files = {"demo_dirty.csv": DIRTY, "demo_clean.csv": CLEAN, "demo_find_replace_quick.csv": quick,
         "demo_find_replace_careful.csv": careful, "demo_auditclean.csv": audit}
for name, rows in files.items():
    frame(rows).to_csv(OUT / name)

results = {}
for label, rows in [("Find & Replace (quick, whole sheet)", quick),
                    ("Find & Replace (careful, scoped per column)", careful),
                    ("AuditClean (2 approved, 1 rejected)", audit)]:
    m = repair_metrics(frame(DIRTY), frame(CLEAN), frame(rows))
    results[label] = asdict(m)
(OUT / "expected_metrics.json").write_text(json.dumps(
    {"quick_operations": ops_log, "results": results}, indent=2), encoding="utf-8")

for label, m in results.items():
    print(f"{label:46s} fixed {m['n_correct_repairs']:>2}/{m['n_errors']}  broke {m['n_damaged']:>2}/{m['n_correct']}"
          f"  precision {m['precision']:.2f}  F1 {m['f1']:.2f}  damage {m['damage_rate']:.1%}")
print()
for o in ops_log:
    print(f"  {o['operation']:28s} fixed {o['fixed']:>2}  broke {o['broken']:>2}")
