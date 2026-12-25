"""Parse and validate the planner's JSON reply into steps that are safe to hand to the sandbox."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass

from auditclean_guard import StepSpec

from .sandbox import SandboxError, check_code


@dataclass(frozen=True)
class PlanStep:
    id: str
    title: str
    targets: tuple[int, ...]
    rationale: str
    code: str
    examples: tuple[tuple[str, str], ...]


def _no_local_execution(value, row):
    raise RuntimeError("LLM-written steps run only in the sandbox")


def to_spec(step: PlanStep) -> StepSpec:
    return StepSpec(step.id, step.title, step.targets, _no_local_execution, "llm", step.code)


def strip_fences(text: str) -> str:
    t = text.strip()
    m = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", t, flags=re.S)
    return m.group(1) if m else t


def parse_plan(text: str, columns: list[str], max_steps: int = 10) -> tuple[list[PlanStep], list[str]]:
    """Return (valid steps, issues). Issues are short codes such as 'invalid_json' or 's2:unknown_column:Foo'."""
    issues: list[str] = []
    try:
        data = json.loads(strip_fences(text))
    except json.JSONDecodeError:
        return [], ["invalid_json"]
    raw = data.get("steps") if isinstance(data, dict) else None
    if not isinstance(raw, list):
        return [], ["invalid_schema"]
    steps, seen = [], set()
    for i, s in enumerate(raw[:max_steps]):
        sid = str(s.get("id", f"s{i + 1}")) if isinstance(s, dict) else f"s{i + 1}"
        if not isinstance(s, dict) or not isinstance(s.get("code"), str) or not isinstance(s.get("target_columns"), list) or not s["target_columns"]:
            issues.append(f"{sid}:invalid_step")
            continue
        if sid in seen:
            sid = f"{sid}_{i}"
        missing = [c for c in s["target_columns"] if c not in columns]
        if missing:
            issues.append(f"{sid}:unknown_column:{missing[0]}")
            continue
        try:
            check_code(s["code"])
        except SandboxError as e:
            issues.append(f"{sid}:{e.kind}:{e.message[:60]}")
            continue
        ex = tuple((str(e.get("input", "")), str(e.get("expected", ""))) for e in s.get("examples", []) if isinstance(e, dict))
        seen.add(sid)
        steps.append(PlanStep(sid, str(s.get("title", sid))[:120], tuple(columns.index(c) for c in s["target_columns"]),
                              str(s.get("rationale", ""))[:300], s["code"], ex))
    if len(raw) > max_steps:
        issues.append(f"truncated_to_{max_steps}_steps")
    return steps, issues
