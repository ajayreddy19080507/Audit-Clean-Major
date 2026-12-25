#!/usr/bin/env python3
"""Cross-platform task runner: works on Windows, macOS and Linux without `make`.

  py tasks.py test                              (Windows)      python3 tasks.py test      (macOS/Linux)
  py tasks.py llm-selftest --model <model-id>
  py tasks.py llm-dry      --model <model-id> [--args "--max-calls 300"]
  py tasks.py llm-trial    --model <model-id>
  py tasks.py llm-run      --model <model-id> [--args "--max-calls 1500"]
  py tasks.py llm-summary  [--dir results/llm]
  py tasks.py llm-smoke | integrity | synthetic | sensitivity | overhead | figures | paper | reproduce | demo-data
"""
import argparse
import os
import shlex
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable


def run(cmd, libs_only=False):
    env = dict(os.environ)
    paths = ["libs"] if libs_only else ["libs", "."]
    env["PYTHONPATH"] = os.pathsep.join(paths + ([env["PYTHONPATH"]] if env.get("PYTHONPATH") else []))
    env["PYTHONIOENCODING"] = "utf-8"
    print("+", " ".join(cmd), flush=True)
    rc = subprocess.run(cmd, cwd=ROOT, env=env).returncode
    if rc:
        sys.exit(rc)


def load_windows_user_env(name):
    """Windows: a variable saved with SetEnvironmentVariable(..., 'User') is not visible to programs that were already running
    (like an IDE). Read it straight from the user's registry so a restart is not needed. The value is never printed."""
    if os.name == "nt" and not os.environ.get(name):
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
                os.environ[name] = winreg.QueryValueEx(k, name)[0]
        except (OSError, ImportError):
            pass


def llm(extra, a, need_model=True):
    if need_model and not a.model:
        sys.exit("this task needs --model <model-id> (copy it from Google AI Studio's model list)")
    load_windows_user_env("GEMINI_API_KEY")
    if not os.environ.get("GEMINI_API_KEY"):
        sys.exit("GEMINI_API_KEY is not set. Never paste your key into a chat. Set it yourself in PowerShell:\n"
                 "  $k = Read-Host 'Paste key' -AsSecureString; [Environment]::SetEnvironmentVariable('GEMINI_API_KEY', "
                 "[System.Net.NetworkCredential]::new('', $k).Password, 'User')\n"
                 "(macOS/Linux: export GEMINI_API_KEY=...). Then run this task again.")
    base = [PY, "-m", "experiments.llm.run_llm", "--provider", "gemini", "--model", a.model]
    run(base + extra + (shlex.split(a.args, posix=os.name != "nt") if a.args else []))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("task")
    ap.add_argument("--model", default="")
    ap.add_argument("--args", default="", help="extra arguments passed to the runner, e.g. \"--max-calls 300\"")
    ap.add_argument("--dir", default="results/llm")
    a = ap.parse_args()
    m = lambda mod, *x: [PY, "-m", mod, *x]
    simple = {
        "test": m("unittest", "discover", "-s", "tests", "-v"),
        "integrity": m("experiments.run_integrity"),
        "synthetic": m("experiments.run_synthetic", "--trials", "300"),
        "sensitivity": m("experiments.run_sensitivity"),
        "guarded-edits": m("experiments.run_guarded_edits"),
        "overhead": m("experiments.run_overhead"),
        "llm-smoke": m("experiments.llm.run_llm", "--provider", "mock", "--datasets", "synthetic", "--repeats", "2"),
        "llm-summary": m("experiments.llm.summarize", a.dir),
    }
    t = a.task
    if t in simple:
        run(simple[t])
    elif t == "figures":
        run([PY, "paper/make_figures.py"])
    elif t == "paper":
        run([PY, "paper/build_paper.py"])
    elif t == "demo-data":
        run([PY, "demo/make_demo.py"], libs_only=True)
    elif t == "reproduce":
        for sub in ("integrity", "synthetic", "sensitivity", "overhead", "figures", "paper"):
            run([PY, "tasks.py", sub])
    elif t == "llm-selftest":
        llm(["--selftest"], a)
    elif t == "llm-dry":
        llm(["--dry-run", "--datasets", "hospital", "beers", "flights", "synthetic", "--repeats", "5"], a)
    elif t == "llm-trial":
        llm(["--datasets", "hospital", "--repeats", "1", "--max-rows", "200", "--out", "results/llm_trial"], a)
    elif t == "llm-run":
        llm(["--datasets", "hospital", "beers", "flights", "synthetic", "--repeats", "5"], a)
    else:
        sys.exit(f"unknown task {t!r}; run with -h to see the list")


if __name__ == "__main__":
    main()
