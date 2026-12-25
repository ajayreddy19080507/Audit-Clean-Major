"""Raha + Baran (Mahdavi et al.) on the same files, scored with AuditClean's metrics.

Needs the authors' code: git clone https://github.com/BigDaMa/raha   and   pip install numpy pandas scipy scikit-learn
matplotlib prettytable mwparserfromhell beautifulsoup4 py7zr
  python run_raha_baran.py <path-to-raha-clone> <data/raw> <out.json> <dataset> <seed> [<seed> ...]
Set PYTHONHASHSEED=0 for repeatable runs. Each stage may ask for 20 labelled rows (the authors' default), answered from the clean file: these are SUPERVISED baselines."""
import json
import random
import sys
import tempfile
import time
from pathlib import Path

raha_dir, data_dir, out_file, name = sys.argv[1:5]
seeds = [int(s) for s in sys.argv[5:]]
sys.path.insert(0, raha_dir)
sys.path.insert(1, str(Path(__file__).resolve().parents[2] / "libs"))
import numpy  # noqa: E402
import raha  # noqa: E402

from auditclean_core import Frame  # noqa: E402
from auditclean_eval import repair_metrics  # noqa: E402


def main():
    raw = Path(data_dir) / name
    dirty, clean = Frame.from_csv(raw / "dirty.csv"), Frame.from_csv(raw / "clean.csv")
    clean = Frame(dirty.columns, clean.rows)
    results = json.loads(Path(out_file).read_text()) if Path(out_file).exists() else {}
    for seed in seeds:
        random.seed(seed)
        numpy.random.seed(seed)
        tmp = Path(tempfile.mkdtemp())
        dirty.to_csv(tmp / "dirty.csv")
        clean.to_csv(tmp / "clean.csv")  # same headers as the dirty file; Raha compares by position
        dd = {"name": name, "path": str(tmp / "dirty.csv"), "clean_path": str(tmp / "clean.csv")}
        t0 = time.time()
        det = raha.Detection()
        det.VERBOSE = det.SAVE_RESULTS = False
        detected = det.run(dd)
        data = raha.dataset.Dataset(dd)
        data.detected_cells = dict(detected)
        cor = raha.Correction()
        cor.VERBOSE = cor.SAVE_RESULTS = False
        fixes = cor.run(data)
        rows = [list(r) for r in dirty.rows]
        for (i, j), v in fixes.items():
            rows[i][j] = v
        repaired = Frame.from_rows(dirty.columns, rows)
        repaired.to_csv(Path(out_file).with_name(f"{name}_{seed}_repaired.csv"))  # input for experiments.run_guarded_edits --baran-dir
        m = repair_metrics(dirty, clean, repaired)
        results[f"{name}/{seed}"] = {"f1": m.f1, "precision": m.precision, "recall": m.recall, "damage_rate": m.damage_rate, "fixed": m.n_correct_repairs,
                                     "wrong": m.n_wrong_fixes, "damaged": m.n_damaged, "detected": len(detected), "labelled_rows": 40, "seconds": round(time.time() - t0, 1)}
        print(name, seed, results[f"{name}/{seed}"], flush=True)
        Path(out_file).write_text(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
