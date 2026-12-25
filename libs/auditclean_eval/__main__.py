"""CLI: python -m auditclean_eval --dirty d.csv --clean c.csv --repaired r.csv [--strip]"""
from __future__ import annotations

import argparse
import json
from dataclasses import asdict

from auditclean_core.frame import Frame

from .metrics import repair_metrics


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m auditclean_eval",
                                description="Score a cleaned table against dirty and clean ground truth.")
    p.add_argument("--dirty", required=True)
    p.add_argument("--clean", required=True)
    p.add_argument("--repaired", required=True)
    p.add_argument("--strip", action="store_true", help="ignore leading/trailing whitespace")
    args = p.parse_args(argv)
    norm = str.strip if args.strip else (lambda s: s)
    m = repair_metrics(Frame.from_csv(args.dirty), Frame.from_csv(args.clean),
                       Frame.from_csv(args.repaired), normalize=norm)
    print(json.dumps(asdict(m), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
