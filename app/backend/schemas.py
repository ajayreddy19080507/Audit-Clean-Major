"""Pydantic v2 request and response schemas for the AuditClean API."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class ErrorResponse(BaseModel):
    error: str
    detail: str


class FileUploadResponse(BaseModel):
    id: str
    filename: str
    file_type: Literal["csv", "xlsx"]
    rows: int
    columns: int
    column_names: list[str]
    version: int
    digest: str


class ColumnProfile(BaseModel):
    name: str
    empty: int
    missing_markers: int
    distinct: int
    numeric_share: float
    leading_trailing_space: int
    mixed_formats: int
    wrong_types: int
    top_values: list[list[Any]]
    top_patterns: list[list[Any]]


class HealthProfileResponse(BaseModel):
    file_id: str
    filename: str
    version: int
    n_rows: int
    n_columns: int
    quality_score: float = Field(..., ge=0.0, le=100.0)
    empty_cells: int
    missing_markers: int
    duplicate_rows: int
    mixed_formats: int
    wrong_types: int
    columns: list[ColumnProfile]


class GuardrailFlagSchema(BaseModel):
    code: str
    severity: str
    message: str


class PlanStepResponse(BaseModel):
    id: str
    plan_step_id: str
    title: str
    columns: list[str]
    rationale: str
    risk_label: Literal["Safe", "Check", "Risky"]
    flags: list[GuardrailFlagSchema] = Field(default_factory=list)
    contract_ok: bool
    status: str


class PlanResponse(BaseModel):
    file_id: str
    model: str
    prompt_hash: str
    sample_rows_sent: int
    issues: list[str] = Field(default_factory=list)
    steps: list[PlanStepResponse]


class CellDiffExample(BaseModel):
    row: int
    column: str
    before: str
    after: str


class DryRunResponse(BaseModel):
    step_id: str
    file_id: str
    risk_label: Literal["Safe", "Check", "Risky"]
    contract_ok: bool
    contract_reason: str
    flags: list[GuardrailFlagSchema]
    cells_changed: int
    examples: list[CellDiffExample]


class ApproveResponse(BaseModel):
    step_id: str
    file_id: str
    version: int
    digest: str
    cells_changed: int
    status: str


class UndoResponse(BaseModel):
    file_id: str
    version: int
    restored_to: int
    digest: str
    fidelity_ok: bool


class AuditEntryResponse(BaseModel):
    seq: int
    ts: str
    actor: str
    event: str
    payload: dict[str, Any]
    prev_hash: str
    hash: str


class AuditResponse(BaseModel):
    file_id: str
    head_hash: str
    verified: bool
    bad_index: int | None = None
    entries: list[AuditEntryResponse]
