"""Rule-based stand-in for an LLM, used ONLY for smoke tests of the runner (never report its output as LLM results)."""
from __future__ import annotations

import json
import re


def _data_blocks(user: str) -> list:
    return [json.loads(b) for b in re.findall(r"<<<DATA\n(.*?)\nDATA>>>", user, flags=re.S)]


def mock_responder(system: str, user: str) -> str:
    blocks = _data_blocks(user)
    if "SAMPLE ROWS" in user:  # planner
        cols = [c["name"] for c in blocks[0]["columns"]]
        steps = [{"id": f"s{i + 1}", "title": f"Trim spaces in {c}", "target_columns": [c], "rationale": "stray spaces",
                  "code": "def transform(value, row):\n    return value.strip()",
                  "examples": [{"input": " x ", "expected": "x"}, {"input": "y", "expected": "y"}]}
                 for i, c in enumerate(cols[:3])]
        if len(cols) > 1:  # one deliberately over-reaching step
            steps.append({"id": "s9", "title": f"Remove all spaces in {cols[1]}", "target_columns": [cols[1]], "rationale": "spaces",
                          "code": "def transform(value, row):\n    return value.replace(' ', '')",
                          "examples": [{"input": "a b", "expected": "ab"}]})
        return json.dumps({"steps": steps})
    rows = [[v.strip() for v in r] for r in blocks[0]["rows"]]  # direct edit
    return json.dumps({"rows": rows})
