"""Runs the real LLM benchmark. See docs/LLM_RUNNER.md.

  export GEMINI_API_KEY=...            # never commit keys
  PYTHONPATH=libs:. python3 -m experiments.llm.run_llm --provider gemini --model <model-id> --datasets hospital beers flights

Smoke test without any API:  make llm-smoke   (mock provider; its results are labelled MOCK and never feed the paper)."""
from __future__ import annotations

import argparse
import json
import math
import platform
import random
import subprocess
import time
from dataclasses import asdict
from pathlib import Path
from statistics import mean, pstdev

from auditclean_eval import cell_correctness, holm_adjust, mcnemar_p, paired_counts, repair_metrics

from .datasets import NOTES as DATASET_NOTES
from .datasets import load_dataset
from .mock import mock_responder
from .prompts import prompt_hash
from .providers import CachedProvider, GeminiProvider, MockProvider, Meter, OpenAICompatProvider, ProviderError
from .systems import propose_plan, run_direct_edit, run_pipeline

SYSTEMS = ["noop", "direct_edit", "codegen_auto", "codegen_contracts", "guard", "review"]
MODE_OF = {"codegen_auto": "auto", "codegen_contracts": "contracts", "guard": "guard", "review": "review"}
PAIRS = [("review", "direct_edit"), ("review", "codegen_auto"), ("guard", "direct_edit")]


def build_provider(a, meter):
    if a.provider == "mock":
        inner = MockProvider(mock_responder)
    elif a.provider == "gemini":
        inner = GeminiProvider(a.model)
    else:
        inner = OpenAICompatProvider(a.model, a.base_url)
    return CachedProvider(inner, a.cache_dir, a.cache_mode, meter, min_interval=a.min_interval)


def git_commit():
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, timeout=5).stdout.strip() or None
    except Exception:
        return None


def agg(vals):
    return {"mean": mean(vals), "std": pstdev(vals) if len(vals) > 1 else 0.0, "min": min(vals), "max": max(vals), "n": len(vals)}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--provider", choices=["gemini", "openai", "mock"], required=True)
    ap.add_argument("--model", default="", help="model id (required for gemini/openai); check the provider's current model list")
    ap.add_argument("--base-url", default="http://localhost:11434/v1", help="for --provider openai (Ollama default shown)")
    ap.add_argument("--datasets", nargs="+", default=["hospital", "beers", "flights"])
    ap.add_argument("--data-dir", default="data/raw")
    ap.add_argument("--systems", nargs="+", default=SYSTEMS, choices=SYSTEMS)
    ap.add_argument("--repeats", type=int, default=5)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--k-sample", type=int, default=20)
    ap.add_argument("--max-steps", type=int, default=10)
    ap.add_argument("--chunk", type=int, default=25, help="rows per call for the direct-edit baseline")
    ap.add_argument("--max-rows", type=int, default=None, help="seeded row subsample per dataset (cuts cost)")
    ap.add_argument("--reviewer-accuracy", type=float, default=1.0)
    ap.add_argument("--direct-repeats", type=int, default=1, help="how many repeats to run the direct-edit baseline (it does not depend on the sampled rows, so 1 is enough and saves most API calls)")
    ap.add_argument("--max-calls", type=int, default=None, help="stop if more live API calls would be needed")
    ap.add_argument("--min-interval", type=float, default=0.0, help="seconds between live calls (e.g. 4 for a 15 requests/minute limit)")
    ap.add_argument("--cache-dir", default=None)
    ap.add_argument("--cache-mode", choices=["readwrite", "replay", "off"], default="readwrite")
    ap.add_argument("--out", default=None)
    ap.add_argument("--dry-run", action="store_true", help="print the number of API calls and exit")
    ap.add_argument("--selftest", action="store_true", help="send one tiny request to check key, model and connectivity")
    a = ap.parse_args(argv)
    if a.provider != "mock" and not a.model:
        ap.error("--model is required for this provider")
    mock = a.provider == "mock"
    a.cache_dir = a.cache_dir or ("results/llm_cache_mock" if mock else "results/llm_cache")
    a.out = a.out or ("results/llm_mock" if mock else "results/llm")
    meter = Meter(max_calls=a.max_calls)
    provider = build_provider(a, meter)

    if a.selftest:
        c = provider.complete("Reply with the JSON object {\"ok\": true} and nothing else.", "ping", json_mode=True)
        print("reply:", c.text.strip()[:200], "| tokens:", c.prompt_tokens, c.completion_tokens)
        return 0
    data = {}
    for ds in a.datasets:
        data[ds] = load_dataset(ds, a.data_dir, a.max_rows, a.seed)
    if a.dry_run:
        planner = len(a.datasets) * a.repeats
        direct = sum(-(-len(d[0].rows) // a.chunk) for d in data.values()) * min(a.repeats, a.direct_repeats) if "direct_edit" in a.systems else 0
        print(f"planner calls: {planner}, direct-edit calls: {direct}, total <= {planner + direct} (cache hits are free)")
        return 0

    out_dir = Path(a.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    runs, kept = [], {}
    t_start = time.time()
    try:
      for ds, (dirty, clean) in data.items():
          for r in range(a.repeats):
              seed = a.seed + r
              steps, plan_info = ([], {})
              if any(s in MODE_OF for s in a.systems):
                  pb = meter.snapshot()
                  steps, plan_info = propose_plan(provider, dirty, a.k_sample, seed, a.max_steps)
                  pa = meter.snapshot()
                  plan_info["tokens"] = {"prompt": pa["prompt_tokens"] - pb["prompt_tokens"], "completion": pa["completion_tokens"] - pb["completion_tokens"]}
              for name in a.systems:
                  if name == "direct_edit" and r >= a.direct_repeats:
                      continue
                  before = meter.snapshot()
                  t0 = time.time()
                  info = {}
                  if name == "noop":
                      out = dirty
                  elif name == "direct_edit":
                      out, info = run_direct_edit(provider, dirty, a.chunk, seed)
                  else:
                      out, info["steps"] = run_pipeline(dirty, clean, steps, MODE_OF[name], a.reviewer_accuracy, random.Random(f"rev-{ds}-{seed}"))
                  m = repair_metrics(dirty, clean, out)
                  after = meter.snapshot()
                  rec = {"dataset": ds, "repeat": r, "system": name, **{k: v for k, v in asdict(m).items()},
                         "seconds": round(time.time() - t0, 2), "plan": plan_info if name in MODE_OF else {}, "info": info,
                         "tokens_prompt": after["prompt_tokens"] - before["prompt_tokens"] + (plan_info.get("tokens", {}).get("prompt", 0) if name in MODE_OF else 0),
                         "tokens_completion": after["completion_tokens"] - before["completion_tokens"] + (plan_info.get("tokens", {}).get("completion", 0) if name in MODE_OF else 0)}
                  runs.append(rec)
                  if r == 0:
                      kept[(ds, name)] = cell_correctness(clean, out)
                  print(f"{ds:10s} r{r} {name:18s} F1 {m.f1:.3f} P {m.precision:.3f} R {m.recall:.3f} damage {m.damage_rate:.4f}", flush=True)
    except ProviderError as e:
        msg = str(e)
        if "budget" in msg or "429" in msg or "quota" in msg.lower():
            print(f"\nSTOPPED: {msg}\nNothing is lost: finished calls are saved in the cache ({meter.calls} live calls this session). "
                  "Run the SAME command again later (tomorrow if your daily quota is used up); cached calls are free and it continues where it stopped.")
            return 3
        raise
    with open(out_dir / "runs.jsonl", "w", encoding="utf-8") as fh:
        for rec in runs:
            fh.write(json.dumps(rec) + "\n")
    summary = {"config": {"provider": a.provider, "model": a.model or "mock-1", "repeats": a.repeats, "k_sample": a.k_sample,
                          "max_steps": a.max_steps, "chunk": a.chunk, "max_rows": a.max_rows, "reviewer_accuracy": a.reviewer_accuracy,
                          "temperature": 0.0, "prompt_hash": prompt_hash(), "git_commit": git_commit(), "python": platform.python_version(),
                          "datasets": a.datasets, "dataset_notes": dict(DATASET_NOTES), "systems": a.systems, "mock": mock, "usage": meter.snapshot(),
                          "seconds": round(time.time() - t_start, 1)}, "datasets": {}}
    for ds in a.datasets:
        d = {"systems": {}, "mcnemar_repeat0": {}}
        for name in a.systems:
            rs = [x for x in runs if x["dataset"] == ds and x["system"] == name]
            d["systems"][name] = {k: agg([x[k] for x in rs]) for k in ("f1", "precision", "recall", "damage_rate", "net_gain", "tokens_prompt", "tokens_completion", "seconds")}
        summary["datasets"][ds] = d
    for x, y in PAIRS:
        if x in a.systems and y in a.systems:
            ps = []
            for ds in a.datasets:
                b, c = paired_counts(kept[(ds, x)], kept[(ds, y)])
                ps.append(mcnemar_p(b, c))
                summary["datasets"][ds]["mcnemar_repeat0"][f"{x}_vs_{y}"] = {"only_first_right": b, "only_second_right": c, "p": ps[-1]}
            for ds, adj in zip(a.datasets, holm_adjust(ps)):
                summary["datasets"][ds]["mcnemar_repeat0"][f"{x}_vs_{y}"]["p_holm"] = adj
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    main_run = not mock and out_dir == Path("results/llm")  # side runs (local model, tuning) must not replace the paper's table
    if main_run:
        Path("results").mkdir(exist_ok=True)
        Path("results/llm_results.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"\nwrote {out_dir}/summary.json" + (" and results/llm_results.json" if main_run else "") + f" | live calls {meter.calls}, cache hits {meter.cache_hits}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
