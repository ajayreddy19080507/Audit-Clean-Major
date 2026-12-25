"""AI planning, sandboxed dry-run, guardrail evaluation, approval, and exact rollback."""
from __future__ import annotations

import json
import os
import sqlite3
import urllib.error
import uuid
from datetime import datetime, timezone
from typing import Any, Literal

from auditclean_core import Frame, Patch, PatchConflict, SnapshotChain
from auditclean_guard import Flag, evaluate

from ..config import DEFAULT_MODEL, MAX_PLAN_STEPS, SAMPLE_ROWS_K
from ..db import (
    deserialize_patch,
    insert_ledger_entry,
    insert_snapshot,
    load_chain,
    serialize_patch,
)
from ..schemas import (
    ApproveResponse,
    AuditEntryResponse,
    AuditResponse,
    CellDiffExample,
    DryRunResponse,
    GuardrailFlagSchema,
    PlanResponse,
    PlanStepResponse,
    UndoResponse,
)
from .files import AppError
from experiments.llm.plan import PlanStep, parse_plan, to_spec
from experiments.llm.profile import profile as llm_profile
from experiments.llm.profile import select_rows
from experiments.llm.prompts import planner_prompts, prompt_hash
from experiments.llm.providers import GeminiProvider, ProviderError
from experiments.llm.sandbox import SandboxError, sandbox_dry_run
from experiments.llm.systems import check_contracts


def default_provider_factory():
    """Build GeminiProvider using ONLY the GEMINI_API_KEY environment variable."""
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise AppError(
            503,
            "missing_api_key",
            "Model provider is not configured. Set the GEMINI_API_KEY environment variable.",
        )
    return GeminiProvider(model=DEFAULT_MODEL, api_key=api_key)


def _sanitize_provider_error(exc: Exception) -> AppError:
    """Convert provider failures to clean JSON errors without leaking API keys or headers."""
    raw = str(exc)
    key = os.environ.get("GEMINI_API_KEY", "")
    if key:
        raw = raw.replace(key, "[REDACTED]")
    low = raw.lower()

    if isinstance(exc, json.JSONDecodeError) or "invalid json" in low:
        return AppError(502, "invalid_model_output", "Model returned an invalid JSON response.")
    if any(tok in low for tok in ("401", "403", "api_key_invalid", "api key not valid", "unauthorized", "permission")):
        return AppError(502, "model_auth_error", "Model provider authentication failed. Check GEMINI_API_KEY.")
    if any(tok in low for tok in ("429", "rate limit", "quota", "resource_exhausted")):
        return AppError(429, "model_rate_limit", "Model provider rate limit or quota exceeded. Please try again later.")
    if isinstance(exc, TimeoutError) or "timed out" in low or "timeout" in low:
        return AppError(504, "model_timeout", "Model request timed out. Please try again.")
    if isinstance(exc, urllib.error.URLError) or "network error" in low or "connection" in low:
        return AppError(502, "model_network_error", "Unable to reach the model provider.")
    return AppError(502, "model_provider_error", "Model provider returned an error while generating the cleaning plan.")


def _classify_risk(contract_ok: bool, flags: list[Flag], sandbox_failed: bool = False) -> Literal["Safe", "Check", "Risky"]:
    if sandbox_failed or not contract_ok or any(f.severity == "block" for f in flags):
        return "Risky"
    if flags:
        return "Check"
    return "Safe"


def _evaluate_step(frame: Frame, step: PlanStep, columns: list[str]) -> tuple[bool, str, Patch | None, list[Flag], Literal["Safe", "Check", "Risky"]]:
    contract_ok, contract_reason = check_contracts(step, columns)
    spec = to_spec(step)
    try:
        patch = sandbox_dry_run(frame, spec)
        flags = evaluate(frame, spec, patch, runner=sandbox_dry_run)
        risk = _classify_risk(contract_ok, flags, sandbox_failed=False)
        return contract_ok, ("" if contract_ok else contract_reason), patch, flags, risk
    except SandboxError as exc:
        flags = [Flag("SANDBOX", "block", f"Sandbox error ({exc.kind}): {exc.message}")]
        return False, exc.kind, None, flags, "Risky"


def _step_row_to_plan_step(row: sqlite3.Row, columns: list[str]) -> PlanStep:
    target_names = json.loads(row["target_columns_json"])
    missing = [c for c in target_names if c not in columns]
    if missing:
        raise AppError(400, "unknown_column", f"Step targets unknown column '{missing[0]}'.")
    examples = tuple((str(inp), str(exp)) for inp, exp in json.loads(row["examples_json"]))
    return PlanStep(
        id=str(row["plan_step_id"]),
        title=str(row["title"]),
        targets=tuple(columns.index(c) for c in target_names),
        rationale=str(row["rationale"]),
        code=str(row["code"]),
        examples=examples,
    )


def _flags_to_schemas(flags: list[Flag]) -> list[GuardrailFlagSchema]:
    return [GuardrailFlagSchema(code=f.code, severity=f.severity, message=f.message) for f in flags]


def _serialize_flags(flags: list[Flag]) -> str:
    return json.dumps([{"code": f.code, "severity": f.severity, "message": f.message} for f in flags], ensure_ascii=False)


def generate_plan(conn: sqlite3.Connection, file_id: str, provider: Any) -> PlanResponse:
    """Profile + select 20 sample rows only, call LLM, validate JSON + AST, assess initial risk, persist steps."""
    loaded = load_chain(conn, file_id)
    if loaded is None:
        raise AppError(404, "file_not_found", f"File '{file_id}' was not found.")
    _, chain = loaded
    head = chain.head
    cols = list(head.columns)

    prof = llm_profile(head)
    samples = select_rows(head, SAMPLE_ROWS_K, seed=0)
    system_prompt, user_prompt = planner_prompts(prof, samples, MAX_PLAN_STEPS)

    try:
        completion = provider.complete(system_prompt, user_prompt, temperature=0.0, seed=0, json_mode=True)
    except AppError:
        raise
    except (ProviderError, urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        raise _sanitize_provider_error(exc) from exc
    except Exception as exc:
        raise _sanitize_provider_error(exc) from exc

    if not getattr(completion, "text", None) or not isinstance(completion.text, str):
        raise AppError(502, "invalid_model_output", "Model returned an empty response.")

    steps, issues = parse_plan(completion.text, cols, MAX_PLAN_STEPS)
    if not steps and issues:
        raise AppError(502, "invalid_model_output", f"Model returned an invalid cleaning plan: {', '.join(issues)}.")

    p_hash = prompt_hash()
    model_name = str(getattr(provider, "model", DEFAULT_MODEL))
    entry = chain.ledger.append(
        "llm",
        "plan_proposed",
        {
            "model": model_name,
            "prompt_hash": p_hash,
            "sample_rows": len(samples),
            "steps_proposed": len(steps),
            "issues": issues,
            "tokens_prompt": getattr(completion, "prompt_tokens", 0),
            "tokens_completion": getattr(completion, "completion_tokens", 0),
        },
    )
    insert_ledger_entry(conn, file_id, entry)

    now = datetime.now(timezone.utc).isoformat()
    step_responses: list[PlanStepResponse] = []
    for st in steps:
        step_uuid = str(uuid.uuid4())
        target_names = [cols[i] for i in st.targets]
        contract_ok, _, patch, flags, risk_label = _evaluate_step(head, st, cols)
        flags_json = _serialize_flags(flags)
        patch_json = serialize_patch(patch) if patch is not None else None
        head_digest = head.digest() if patch is not None else None

        conn.execute(
            """
            INSERT INTO steps (
                id, file_id, plan_step_id, title, target_columns_json, rationale, code, examples_json,
                risk_label, flags_json, contract_ok, status, last_dryrun_digest, last_patch_json, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                step_uuid,
                file_id,
                st.id,
                st.title,
                json.dumps(target_names, ensure_ascii=False),
                st.rationale,
                st.code,
                json.dumps([[inp, exp] for inp, exp in st.examples], ensure_ascii=False),
                risk_label,
                flags_json,
                1 if contract_ok else 0,
                "proposed",
                head_digest,
                patch_json,
                now,
            ),
        )
        step_responses.append(
            PlanStepResponse(
                id=step_uuid,
                plan_step_id=st.id,
                title=st.title,
                columns=target_names,
                rationale=st.rationale,
                risk_label=risk_label,
                flags=_flags_to_schemas(flags),
                contract_ok=contract_ok,
                status="proposed",
            )
        )

    return PlanResponse(
        file_id=file_id,
        model=model_name,
        prompt_hash=p_hash,
        sample_rows_sent=len(samples),
        issues=issues,
        steps=step_responses,
    )


def dryrun_step(conn: sqlite3.Connection, step_id: str) -> DryRunResponse:
    """Run sandboxed dry-run + guardrails G1-G8 against current head frame; return 5 diff examples."""
    step_row = conn.execute("SELECT * FROM steps WHERE id = ?", (step_id,)).fetchone()
    if step_row is None:
        raise AppError(404, "step_not_found", f"Step '{step_id}' was not found.")

    file_id = str(step_row["file_id"])
    loaded = load_chain(conn, file_id)
    if loaded is None:
        raise AppError(404, "file_not_found", f"File '{file_id}' was not found.")
    _, chain = loaded
    head = chain.head
    cols = list(head.columns)

    plan_step = _step_row_to_plan_step(step_row, cols)
    contract_ok, contract_reason, patch, flags, risk_label = _evaluate_step(head, plan_step, cols)

    examples: list[CellDiffExample] = []
    cells_changed = 0
    patch_json: str | None = None
    digest_snapshot: str | None = None
    if patch is not None:
        cells_changed = len(patch)
        patch_json = serialize_patch(patch)
        digest_snapshot = head.digest()
        for ch in patch.changes[:5]:
            examples.append(CellDiffExample(row=ch.row, column=cols[ch.col], before=ch.old, after=ch.new))

    new_status = step_row["status"] if step_row["status"] == "approved" else "dryrun_ready"
    conn.execute(
        """
        UPDATE steps
        SET risk_label = ?, flags_json = ?, contract_ok = ?, status = ?, last_dryrun_digest = ?, last_patch_json = ?
        WHERE id = ?
        """,
        (risk_label, _serialize_flags(flags), 1 if contract_ok else 0, new_status, digest_snapshot, patch_json, step_id),
    )

    return DryRunResponse(
        step_id=step_id,
        file_id=file_id,
        risk_label=risk_label,
        contract_ok=contract_ok,
        contract_reason=contract_reason,
        flags=_flags_to_schemas(flags),
        cells_changed=cells_changed,
        examples=examples,
    )


def approve_step(conn: sqlite3.Connection, step_id: str) -> ApproveResponse:
    """Commit step patch through SnapshotChain.commit and record in Ledger."""
    step_row = conn.execute("SELECT * FROM steps WHERE id = ?", (step_id,)).fetchone()
    if step_row is None:
        raise AppError(404, "step_not_found", f"Step '{step_id}' was not found.")
    if step_row["status"] == "approved":
        raise AppError(409, "step_already_approved", f"Step '{step_id}' has already been approved.")

    file_id = str(step_row["file_id"])
    loaded = load_chain(conn, file_id)
    if loaded is None:
        raise AppError(404, "file_not_found", f"File '{file_id}' was not found.")
    _, chain = loaded
    head = chain.head
    cols = list(head.columns)

    plan_step = _step_row_to_plan_step(step_row, cols)
    contract_ok, contract_reason, patch, flags, risk_label = _evaluate_step(head, plan_step, cols)

    block_flags = [f for f in flags if f.severity == "block"]
    if not contract_ok or patch is None or block_flags:
        reasons: list[str] = []
        if not contract_ok:
            reasons.append(f"contract test failed ({contract_reason or 'mismatch'})")
        reasons.extend(f"{f.code}: {f.message}" for f in block_flags)
        msg = "; ".join(reasons) or "Step failed sandbox execution."
        raise AppError(400, "step_blocked", f"Step cannot be applied: {msg}")

    if step_row["last_dryrun_digest"] == head.digest() and step_row["last_patch_json"]:
        cached_patch = deserialize_patch(str(step_row["last_patch_json"]))
        if cached_patch == patch:
            patch = cached_patch

    try:
        snap = chain.commit(plan_step.id, patch, actor="user")
    except PatchConflict as exc:
        raise AppError(409, "patch_conflict", str(exc)) from exc

    now = datetime.now(timezone.utc).isoformat()
    insert_snapshot(conn, file_id, snap, now)
    insert_ledger_entry(conn, file_id, chain.ledger.entries[-1])
    conn.execute("UPDATE files SET current_version = ? WHERE id = ?", (snap.version, file_id))
    conn.execute(
        """
        UPDATE steps
        SET status = 'approved', risk_label = ?, flags_json = ?, last_dryrun_digest = ?, last_patch_json = ?
        WHERE id = ?
        """,
        (risk_label, _serialize_flags(flags), head.digest(), serialize_patch(patch), step_id),
    )

    return ApproveResponse(
        step_id=step_id,
        file_id=file_id,
        version=snap.version,
        digest=snap.digest,
        cells_changed=len(patch),
        status="approved",
    )


def undo_to_version(conn: sqlite3.Connection, file_id: str, version: int) -> UndoResponse:
    """Restore exact version using SnapshotChain.revert_to (never rewrites history)."""
    loaded = load_chain(conn, file_id)
    if loaded is None:
        raise AppError(404, "file_not_found", f"File '{file_id}' was not found.")
    _, chain = loaded

    if not 0 <= version <= len(chain.snapshots):
        raise AppError(404, "version_not_found", f"Version {version} does not exist for file '{file_id}'.")

    ok = chain.revert_to(version, actor="user")
    new_snap = chain.snapshots[-1]
    now = datetime.now(timezone.utc).isoformat()

    insert_snapshot(conn, file_id, new_snap, now)
    insert_ledger_entry(conn, file_id, chain.ledger.entries[-1])
    conn.execute("UPDATE files SET current_version = ? WHERE id = ?", (new_snap.version, file_id))

    return UndoResponse(
        file_id=file_id,
        version=new_snap.version,
        restored_to=version,
        digest=new_snap.digest,
        fidelity_ok=ok,
    )


def get_audit_log(conn: sqlite3.Connection, file_id: str) -> AuditResponse:
    """Return tamper-evident Ledger entries, verification result, and head hash."""
    loaded = load_chain(conn, file_id)
    if loaded is None:
        raise AppError(404, "file_not_found", f"File '{file_id}' was not found.")
    _, chain = loaded
    verified, bad_index = chain.ledger.verify()
    entries = [
        AuditEntryResponse(
            seq=e.seq,
            ts=e.ts,
            actor=e.actor,
            event=e.event,
            payload=e.payload,
            prev_hash=e.prev_hash,
            hash=e.hash,
        )
        for e in chain.ledger.entries
    ]
    return AuditResponse(
        file_id=file_id,
        head_hash=chain.ledger.head,
        verified=verified,
        bad_index=bad_index,
        entries=entries,
    )
