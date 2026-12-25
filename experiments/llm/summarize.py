"""Plain-language summary of a runner output, to help you read the results honestly.

  PYTHONPATH=libs:. python3 -m experiments.llm.summarize [results/llm]      (default: results/llm)"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

NAMES = {"noop": "no cleaning", "direct_edit": "direct LLM edit", "codegen_auto": "code, auto-apply",
         "codegen_contracts": "code + contract tests", "guard": "AuditClean guard-reject", "review": "AuditClean guard + review"}


def summarize(summary: dict, runs: list[dict]) -> str:
    c = summary["config"]
    out = [f"Provider {c['provider']} / model {c['model']} | {c['repeats']} repeats | prompt hash {c['prompt_hash']}"
           + ("  *** MOCK: not a real LLM result ***" if c.get("mock") else ""),
           f"Live API calls {c['usage']['calls']}, cache hits {c['usage']['cache_hits']}, tokens in/out {c['usage']['prompt_tokens']:,}/{c['usage']['completion_tokens']:,}, {c['seconds']} s", ""]
    for ds, d in summary["datasets"].items():
        out.append(f"== {ds}")
        out.append(f"{'system':28s} {'F1':>13s} {'damage %':>14s} {'recall':>8s}")
        for s, m in d["systems"].items():
            out.append(f"{NAMES.get(s, s):28s} {m['f1']['mean']:6.3f}±{m['f1']['std']:.3f} {100 * m['damage_rate']['mean']:8.2f}±{100 * m['damage_rate']['std']:.2f} {m['recall']['mean']:8.3f}  (n={m['f1']['n']})")
        sy = d["systems"]
        if "review" in sy and "direct_edit" in sy:
            dd, dr = sy["direct_edit"]["damage_rate"]["mean"], sy["review"]["damage_rate"]["mean"]
            out.append(f"-> damage: guard+review {'lower' if dr < dd else 'NOT lower'} than direct edit ({100 * dr:.2f}% vs {100 * dd:.2f}%); "
                       f"F1: {'higher' if sy['review']['f1']['mean'] > sy['direct_edit']['f1']['mean'] else 'NOT higher'}")
        for pair, t in d.get("mcnemar_repeat0", {}).items():
            out.append(f"   McNemar {pair}: only-first-right {t['only_first_right']}, only-second-right {t['only_second_right']}, p={t['p']:.3g}, Holm p={t['p_holm']:.3g}")
        issues = Counter()
        invalid = chunks = 0
        for r in runs:
            if r["dataset"] != ds:
                continue
            for i in r.get("plan", {}).get("issues", []):
                issues[i.split(":")[1] if ":" in i else i] += 1
            if r["system"] == "direct_edit":
                invalid += r["info"].get("invalid_chunks", 0); chunks += r["info"].get("chunks", 0)
        if issues:
            out.append("   planner issues (all repeats): " + ", ".join(f"{k} x{v}" for k, v in issues.most_common()))
        if chunks:
            out.append(f"   direct-edit chunks the model got wrong (kept unchanged): {invalid}/{chunks}")
        out.append("")
    out.append("Reminder: report what you see, including datasets where AuditClean does not win; report Flights separately (ambiguous ground truth).")
    return "\n".join(out)


def main(argv=None):
    d = Path((argv or sys.argv[1:] or ["results/llm"])[0])
    summary = json.loads((d / "summary.json").read_text(encoding="utf-8"))
    runs = [json.loads(line) for line in (d / "runs.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    print(summarize(summary, runs))


if __name__ == "__main__":
    main()
