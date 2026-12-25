"""Layered sandbox for LLM-written step code: (1) AST allowlist, (2) isolated subprocess with limits.

This is defense in depth, not a proof of safety. For deployment also run the worker in a container with networking disabled
(for example `docker run --network none --read-only --memory 512m --pids-limit 64`)."""
from __future__ import annotations

import ast
import json
import os
import subprocess
import sys
from pathlib import Path

from auditclean_core import CellChange, Frame, Patch

ALLOWED_MODULES = {"re", "math", "datetime", "unicodedata", "string"}
BANNED_NAMES = {"eval", "exec", "compile", "open", "getattr", "setattr", "delattr", "globals", "locals", "vars", "dir",
                "input", "breakpoint", "exit", "quit", "help", "type", "object", "super", "classmethod", "staticmethod",
                "property", "memoryview", "bytearray", "print"}
BANNED_ATTRS = {"gi_frame", "gi_code", "gi_yieldfrom", "f_globals", "f_locals", "f_back", "f_builtins", "f_code",
                "cr_frame", "cr_code", "ag_frame", "ag_code", "tb_frame", "tb_next", "mro"}
BANNED_NODES = (ast.Global, ast.Nonlocal, ast.ClassDef, ast.AsyncFunctionDef, ast.AsyncFor, ast.AsyncWith, ast.With,
                ast.Await, ast.Yield, ast.YieldFrom, ast.Delete)
WORKER = Path(__file__).with_name("_worker.py")
MAX_CODE_CHARS = 4000


class SandboxError(Exception):
    def __init__(self, kind: str, message: str = "") -> None:
        super().__init__(f"{kind}: {message}")
        self.kind, self.message = kind, message


def check_code(code: str) -> None:
    """Raise SandboxError unless `code` is a small, allowlisted module defining transform(value, row)."""
    if not isinstance(code, str) or len(code) > MAX_CODE_CHARS:
        raise SandboxError("ast", "code missing or too long")
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        raise SandboxError("syntax", str(e))
    has_transform = False
    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            if node.name == "transform":
                a = node.args
                if [x.arg for x in a.args] != ["value", "row"] or a.vararg or a.kwarg or a.kwonlyargs or a.defaults:
                    raise SandboxError("ast", "transform must be def transform(value, row)")
                has_transform = True
        elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.Import, ast.ImportFrom)):
            pass
        elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            pass  # docstring
        else:
            raise SandboxError("ast", f"top-level {type(node).__name__} is not allowed")
    if not has_transform:
        raise SandboxError("ast", "no transform function")
    count = 0
    for node in ast.walk(tree):
        count += 1
        if count > 3000:
            raise SandboxError("ast", "code too complex")
        if isinstance(node, BANNED_NODES):
            raise SandboxError("ast", f"{type(node).__name__} is not allowed")
        if isinstance(node, ast.FunctionDef) and node.decorator_list:
            raise SandboxError("ast", "decorators are not allowed")
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] not in ALLOWED_MODULES:
                    raise SandboxError("ast", f"import {alias.name} is not allowed")
        if isinstance(node, ast.ImportFrom):
            if node.level != 0 or (node.module or "").split(".")[0] not in ALLOWED_MODULES or any(a.name == "*" for a in node.names):
                raise SandboxError("ast", f"from-import of {node.module} is not allowed")
        if isinstance(node, ast.Name) and (node.id in BANNED_NAMES or node.id.startswith("__")):
            raise SandboxError("ast", f"name {node.id} is not allowed")
        if isinstance(node, ast.Attribute) and (node.attr.startswith("__") or node.attr in BANNED_ATTRS):
            raise SandboxError("ast", f"attribute {node.attr} is not allowed")
        if isinstance(node, ast.arg) and node.arg.startswith("__"):
            raise SandboxError("ast", "dunder argument names are not allowed")
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and "__" in node.value:
            raise SandboxError("ast", "string constants containing '__' are not allowed")


def run_cells(code: str, frame: Frame, targets: tuple[int, ...], timeout: float = 30.0, mem_mb: int = 1024) -> list[str]:
    """Run transform() over every (row, target column) cell in an isolated subprocess; return outputs row-major."""
    check_code(code)
    job = json.dumps({"code": code, "columns": list(frame.columns), "rows": [list(r) for r in frame.rows],
                      "targets": list(targets), "mem_mb": mem_mb, "cpu_s": int(timeout)})
    env = {"PYTHONIOENCODING": "utf-8"}
    if os.environ.get("SYSTEMROOT"):
        env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
    try:
        proc = subprocess.run([sys.executable, "-I", str(WORKER)], input=job, capture_output=True, text=True,
                              timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        raise SandboxError("timeout", f"step exceeded {timeout:.0f} s")
    try:
        res = json.loads(proc.stdout)
    except json.JSONDecodeError:
        raise SandboxError("crash", (proc.stderr or "worker produced no result")[-200:])
    if not res.get("ok"):
        raise SandboxError("runtime", res.get("error", "unknown error"))
    return res["out"]


def sandbox_dry_run(frame: Frame, step) -> Patch:
    """Drop-in replacement for auditclean_guard.dry_run that executes `step.code` in the sandbox."""
    outs = iter(run_cells(step.code, frame, step.targets))
    changes = []
    for r, row in enumerate(frame.rows):
        for c in step.targets:
            new = next(outs)
            if new != row[c]:
                changes.append(CellChange(r, c, row[c], new))
    return Patch(tuple(changes))
