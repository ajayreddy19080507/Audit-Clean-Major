# AuditClean: 60-second viva demo

**One-line message:** *Find & Replace can fix errors, but it cannot tell a mistake from a good cell. AuditClean shows every change first and blocks the risky ones.*

## Files
| File | Use |
|---|---|
| `demo_dirty.csv` | The messy file. Open it in Excel or Google Sheets and upload it to AuditClean |
| `demo_clean.csv` | Ground truth. Keep it hidden until the results slide |
| `demo_find_replace_quick.csv`, `demo_find_replace_careful.csv`, `demo_auditclean.csv` | Outputs of each approach, for scoring |
| `make_demo.py` | Rebuilds everything and prints the numbers below |

## The dataset (synthetic, 24 rows x 5 columns, 120 cells)
**12 planted errors, everything else is correct:**
- 6 lowercase state codes (`al`, `ga`) at Excel rows 3, 6, 8, 10, 13, 14.
- 6 City values with stray leading or trailing spaces at rows 5, 9, 15, 16, 23, 24.

**Three traps are hidden in the 108 good cells:**
1. Good text that contains `al` or `ga`: James **Wal**ker, Ana **Al**varez, Va**l**dosta, Palm Beach, 412 Valley Rd, Gainesville, Gadsden.
2. Good cities with real internal spaces: Palm Beach, Daytona Beach, Fort Lauderdale, Alexander City.
3. `N/A` in Score means "unknown". A real score of 0 is different.

## The walkthrough (about 60 seconds)
| Time | Do | Say / point at |
|---|---|---|
| 0:00 | Open `demo_dirty.csv` in Excel | "12 problems: 6 lowercase states, 6 stray spaces. Everything else is correct." |
| 0:05 | **Trap 1.** Click one cell, press Ctrl+H, Find `al`, Replace `AL`, Replace All. Then `ga` to `GA` | "It fixed 3 state codes." Point at Wal**ker** to WALker, VALdosta, PALm Beach, VALley Rd, GAinesville. "Replace is case-insensitive and matches inside words." |
| 0:17 | **Trap 2.** Select the City column, replace a space with nothing | "Stray spaces gone, but Daytona Beach is now DaytonaBeach. It can't tell stray from real." |
| 0:27 | **Trap 3.** Select Score, replace `N/A` with `0` | "Five unknown scores are now fake zeros." |
| 0:35 | Switch to AuditClean, upload `demo_dirty.csv` | "Same file. The AI proposes three small functions." |
| 0:40 | Plan review: reject the flagged `N/A to 0` step, approve the other two, apply | "It was flagged for changing 38% of the column and inventing a value. I rejected it." |
| 0:50 | Diff explorer, then Audit | "Exactly 12 cells changed, each tied to a step. The log is hash-chained and I can revert." |
| 0:58 | Show the results table | See below |

Excel tips: with a single cell selected, Replace All searches the whole sheet. Google Sheets: Edit, Find and replace, leave "Match case" unchecked (the default), which behaves the same way.

## Results (computed with `auditclean_eval`)
| Approach | Errors fixed | Good cells broken | Damage rate | F1 |
|---|---|---|---|---|
| Find & Replace, quick (whole sheet) | 12 / 12 | **23 / 108** | **21.3%** | 0.51 |
| Find & Replace, careful (scoped per column) | 12 / 12 | 9 / 108 | 8.3% | 0.73 |
| AuditClean (2 approved, 1 rejected) | 12 / 12 | **0 / 108** | **0%** | 1.00 |

Quick user, step by step: `al to AL` fixed 3 and broke 15; `ga to GA` fixed 3 and broke 2; removing spaces in City fixed 6 and broke 1 more (Alexander City, Palm Beach and Fort Lauderdale were already damaged by the `al` step); `N/A to 0` broke 5. Even the careful user breaks 9 cells, because spaces and `N/A` cannot be handled by a plain replace.

## Be upfront: likely examiner questions
- **"Isn't this rigged?"** Yes, it is a designed demo that exposes known weak spots of Replace. The careful row shows what a skilled user avoids and what remains. The paper's evidence comes from the benchmark experiments, not from this demo.
- **"Excel has TRIM()."** True, and it is the right tool for spaces. But it is a different tool for each problem, with no preview of the changes and no undo log. AuditClean picks the transformation per column, shows the diff, and records it.
- **"100% for AuditClean looks suspicious."** The AI output here is scripted to show the workflow. In real runs the model sometimes proposes bad steps, which is exactly what the guardrails and the damage-rate metric measure.

## Reproduce
```bash
PYTHONPATH=libs python3 demo/make_demo.py
PYTHONPATH=libs python3 -m auditclean_eval --dirty demo/demo_dirty.csv --clean demo/demo_clean.csv --repaired demo/demo_find_replace_quick.csv
```
