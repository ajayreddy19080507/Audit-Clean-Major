"""Integration tests for all AuditClean Phase 1 Backend endpoints."""
from __future__ import annotations

import io
import json
import uuid
from pathlib import Path

import openpyxl
import pytest
from fastapi.testclient import TestClient

from app.backend.main import app, get_db_path, get_llm_provider, get_upload_dir
from auditclean_core import Frame
from auditclean_eval import repair_metrics
from experiments.llm.providers import Completion, ProviderError

REPO_ROOT = Path(__file__).resolve().parents[3]
DEMO_DIRTY = REPO_ROOT / "demo" / "demo_dirty.csv"
DEMO_CLEAN = REPO_ROOT / "demo" / "demo_clean.csv"


class FakeProvider:
    """Deterministic offline provider recording prompts sent to verify privacy invariants."""

    name = "fake"
    model = "fake-gemini-model"

    def __init__(self, response_text: str | None = None, exc: Exception | None = None) -> None:
        self.response_text = response_text
        self.exc = exc
        self.calls: list[dict] = []

    def complete(self, system: str, user: str, *, temperature: float = 0.0, seed=None, json_mode: bool = True) -> Completion:
        self.calls.append({"system": system, "user": user, "temperature": temperature, "seed": seed, "json_mode": json_mode})
        if self.exc is not None:
            raise self.exc
        assert self.response_text is not None
        return Completion(text=self.response_text, prompt_tokens=120, completion_tokens=80)


def _demo_plan_json(*, include_risky: bool = True, include_g1_block: bool = False) -> str:
    steps = [
        {
            "id": "s1",
            "title": "Trim leading and trailing spaces in City",
            "target_columns": ["City"],
            "rationale": "Several City names have extra leading or trailing spaces.",
            "code": "def transform(value, row):\n    return value.strip()",
            "examples": [
                {"input": " Atlanta", "expected": "Atlanta"},
                {"input": "Tampa ", "expected": "Tampa"},
                {"input": "Birmingham", "expected": "Birmingham"},
            ],
        },
        {
            "id": "s2",
            "title": "Uppercase 2-letter State codes",
            "target_columns": ["State"],
            "rationale": "Some State codes are lowercase (al, ga).",
            "code": "def transform(value, row):\n    return value.strip().upper()",
            "examples": [
                {"input": "al", "expected": "AL"},
                {"input": "ga", "expected": "GA"},
                {"input": "FL", "expected": "FL"},
            ],
        },
    ]
    if include_risky:
        steps.append(
            {
                "id": "s3",
                "title": "Replace N/A scores with 0",
                "target_columns": ["Score"],
                "rationale": "Replace missing score markers with zero.",
                "code": "def transform(value, row):\n    return '0' if value.strip().upper() == 'N/A' else value",
                "examples": [
                    {"input": "N/A", "expected": "0"},
                    {"input": "91", "expected": "91"},
                    {"input": "88", "expected": "88"},
                ],
            }
        )
    if include_g1_block:
        steps.append(
            {
                "id": "s4",
                "title": "Mutate row dictionary directly (broken contract / unsafe test)",
                "target_columns": ["State"],
                "rationale": "Fails contract intentionally.",
                "code": "def transform(value, row):\n    return 'XX'",
                "examples": [
                    {"input": "AL", "expected": "AL"},
                    {"input": "ga", "expected": "GA"},
                    {"input": "FL", "expected": "FL"},
                ],
            }
        )
    return json.dumps({"steps": steps})


@pytest.fixture()
def client_env(tmp_path: Path):
    db_path = tmp_path / "test_auditclean.db"
    upload_dir = tmp_path / "uploads"
    fake_provider = FakeProvider(_demo_plan_json(include_risky=True, include_g1_block=True))

    app.dependency_overrides[get_db_path] = lambda: db_path
    app.dependency_overrides[get_upload_dir] = lambda: upload_dir
    app.dependency_overrides[get_llm_provider] = lambda: fake_provider
    # Initialize tables directly for TestClient context
    from app.backend.db import init_db

    init_db(db_path)

    with TestClient(app) as client:
        yield client, fake_provider, db_path, upload_dir

    app.dependency_overrides.clear()


def test_end_to_end_demo_dirty_12_fixes_0_damage_and_undo(client_env):
    client, fake_provider, _, upload_dir = client_env
    dirty_bytes = DEMO_DIRTY.read_bytes()

    # 1. POST /files
    resp = client.post("/files", files={"file": ("../../path/demo_dirty.csv", dirty_bytes, "text/csv")})
    assert resp.status_code == 201, resp.text
    up = resp.json()
    file_id = up["id"]
    # UUID4 check + filename sanitized & never used as disk path
    parsed_uuid = uuid.UUID(file_id, version=4)
    assert str(parsed_uuid) == file_id
    assert up["filename"] == "demo_dirty.csv"
    assert up["rows"] == 24
    assert up["columns"] == 5
    assert up["version"] == 0
    assert (upload_dir / f"{file_id}.csv").exists()
    assert not any("demo_dirty" in p.name for p in upload_dir.iterdir())
    v0_digest = up["digest"]

    # 2. GET /files/{id}/profile
    prof_resp = client.get(f"/files/{file_id}/profile")
    assert prof_resp.status_code == 200
    prof = prof_resp.json()
    assert 0.0 <= prof["quality_score"] < 100.0
    assert prof["n_rows"] == 24
    assert prof["n_columns"] == 5
    assert prof["missing_markers"] == 5
    assert prof["mixed_formats"] == 12
    assert prof["duplicate_rows"] == 0

    # 3. POST /files/{id}/plan (only profile + <=20 sample rows sent to LLM)
    plan_resp = client.post(f"/files/{file_id}/plan")
    assert plan_resp.status_code == 200, plan_resp.text
    plan = plan_resp.json()
    assert plan["sample_rows_sent"] == 20
    assert len(fake_provider.calls) == 1
    assert "Maria Lopez" in fake_provider.calls[0]["user"] or "SAMPLE ROWS" in fake_provider.calls[0]["user"]
    steps = {s["plan_step_id"]: s for s in plan["steps"]}
    # State uppercase ('AL'/'GA' already exist in domain) -> Safe
    assert steps["s2"]["risk_label"] == "Safe"
    # City trim introduces unseen stripped city names in a 24-row <=50 domain -> flagged G6 (Check)
    assert steps["s1"]["risk_label"] in ("Safe", "Check")
    assert any(f["code"] == "G6" for f in steps["s1"]["flags"])
    # Guardrail-flagged step ("N/A" -> 0) must be marked Check or Risky
    assert steps["s3"]["risk_label"] in ("Check", "Risky")
    assert any(f["code"] in ("G4", "G6") for f in steps["s3"]["flags"])
    # Failed contract / unsafe step must be marked Risky and blocked on approve
    assert steps["s4"]["risk_label"] == "Risky"
    blocked_resp = client.post(f"/steps/{steps['s4']['id']}/approve")
    assert blocked_resp.status_code == 400
    assert blocked_resp.json()["error"] == "step_blocked"

    # 4. POST /steps/{id}/dryrun
    dry1 = client.post(f"/steps/{steps['s1']['id']}/dryrun")
    assert dry1.status_code == 200
    d1 = dry1.json()
    assert d1["cells_changed"] == 6
    assert d1["risk_label"] == "Check"
    assert len(d1["examples"]) == 5
    assert all(ex["column"] == "City" for ex in d1["examples"])

    dry3 = client.post(f"/steps/{steps['s3']['id']}/dryrun")
    assert dry3.status_code == 200
    d3 = dry3.json()
    assert d3["risk_label"] in ("Check", "Risky")
    assert d3["cells_changed"] == 5
    assert any(f["code"] in ("G4", "G6") for f in d3["flags"])

    # 5. POST /steps/{id}/approve for s1 and s2
    app1 = client.post(f"/steps/{steps['s1']['id']}/approve")
    assert app1.status_code == 200
    assert app1.json()["version"] == 1
    assert app1.json()["cells_changed"] == 6

    dry2 = client.post(f"/steps/{steps['s2']['id']}/dryrun")
    assert dry2.status_code == 200
    assert dry2.json()["cells_changed"] == 6

    app2 = client.post(f"/steps/{steps['s2']['id']}/approve")
    assert app2.status_code == 200
    v2_data = app2.json()
    assert v2_data["version"] == 2
    assert v2_data["cells_changed"] == 6

    # Re-approving same step returns 409 JSON
    dup_app = client.post(f"/steps/{steps['s2']['id']}/approve")
    assert dup_app.status_code == 409
    assert dup_app.json()["error"] == "step_already_approved"

    # Health score improved after cleaning
    prof_after = client.get(f"/files/{file_id}/profile").json()
    assert prof_after["quality_score"] > prof["quality_score"]
    assert prof_after["mixed_formats"] == 0

    # 6. GET /files/{id}/export and compare with demo_clean.csv (12 fixed, 0 correct cells broken)
    exp_resp = client.get(f"/files/{file_id}/export")
    assert exp_resp.status_code == 200
    assert "text/csv" in exp_resp.headers["content-type"]
    exported_tmp = upload_dir / "exported_check.csv"
    exported_tmp.write_bytes(exp_resp.content)

    dirty_frame = Frame.from_csv(DEMO_DIRTY)
    clean_frame = Frame.from_csv(DEMO_CLEAN)
    cleaned_frame = Frame.from_csv(exported_tmp)
    metrics = repair_metrics(dirty_frame, clean_frame, cleaned_frame)
    assert metrics.n_errors == 12
    assert metrics.n_correct_repairs == 12
    assert metrics.n_damaged == 0
    assert metrics.f1 == 1.0
    assert metrics.damage_rate == 0.0

    # 7. POST /files/{id}/undo/{version} restores exact digest of version 0
    undo_resp = client.post(f"/files/{file_id}/undo/0")
    assert undo_resp.status_code == 200
    undo_data = undo_resp.json()
    assert undo_data["fidelity_ok"] is True
    assert undo_data["restored_to"] == 0
    assert undo_data["digest"] == v0_digest
    assert undo_data["version"] == 3

    re_export = client.get(f"/files/{file_id}/export")
    reverted_tmp = upload_dir / "reverted_check.csv"
    reverted_tmp.write_bytes(re_export.content)
    assert Frame.from_csv(reverted_tmp).digest() == dirty_frame.digest()

    # 8. GET /files/{id}/audit verifies ledger integrity and head hash
    audit_resp = client.get(f"/files/{file_id}/audit")
    assert audit_resp.status_code == 200
    audit = audit_resp.json()
    assert audit["verified"] is True
    assert audit["bad_index"] is None
    assert audit["head_hash"] == audit["entries"][-1]["hash"]
    events = [e["event"] for e in audit["entries"]]
    assert events == ["dataset_loaded", "plan_proposed", "step_applied", "step_applied", "reverted"]


def test_upload_xlsx_and_non_ascii_csv(client_env):
    client, _, _, _ = client_env

    # Excel .xlsx upload
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Name", "City", "Score"])
    ws.append(["Alice", " Austin ", "95"])
    ws.append(["Bob", "Dallas", "N/A"])
    xlsx_buf = io.BytesIO()
    wb.save(xlsx_buf)
    xlsx_bytes = xlsx_buf.getvalue()

    resp_xlsx = client.post(
        "/files",
        files={"file": ("students.xlsx", xlsx_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert resp_xlsx.status_code == 201, resp_xlsx.text
    xlsx_data = resp_xlsx.json()
    assert xlsx_data["file_type"] == "xlsx"
    assert xlsx_data["rows"] == 2
    assert xlsx_data["columns"] == 3

    # Non-ASCII UTF-8 CSV upload
    csv_text = "Name,City,Note\nJosé García,München,Café ₹100\n田中太郎,東京,テスト\n"
    resp_utf8 = client.post("/files", files={"file": ("intl.csv", csv_text.encode("utf-8"), "text/csv")})
    assert resp_utf8.status_code == 201, resp_utf8.text
    utf8_id = resp_utf8.json()["id"]

    exp = client.get(f"/files/{utf8_id}/export")
    assert exp.status_code == 200
    exported_text = exp.content.decode("utf-8")
    assert "José García" in exported_text
    assert "東京" in exported_text
    assert "₹100" in exported_text


def test_upload_validation_errors(client_env):
    client, _, _, _ = client_env

    # Oversize upload (> 10 MB)
    oversize_payload = b"a,b\n" + (b"1,2\n" * (3 * 1024 * 1024))
    assert len(oversize_payload) > 10 * 1024 * 1024
    r_big = client.post("/files", files={"file": ("big.csv", oversize_payload, "text/csv")})
    assert r_big.status_code == 413
    assert r_big.json()["error"] == "file_too_large"

    # Legacy .xls rejected cleanly
    r_xls = client.post("/files", files={"file": ("old.xls", b"dummy", "application/vnd.ms-excel")})
    assert r_xls.status_code == 400
    assert r_xls.json()["error"] == "unsupported_file_type"
    assert ".xls" in r_xls.json()["detail"]

    # Arbitrary wrong file type
    r_txt = client.post("/files", files={"file": ("notes.txt", b"hello", "text/plain")})
    assert r_txt.status_code == 400
    assert r_txt.json()["error"] == "unsupported_file_type"

    # Empty file (0 bytes)
    r_empty = client.post("/files", files={"file": ("empty.csv", b"", "text/csv")})
    assert r_empty.status_code == 400
    assert r_empty.json()["error"] == "empty_file"

    # Header-only empty file
    r_header_only = client.post("/files", files={"file": ("header.csv", b"col1,col2\n", "text/csv")})
    assert r_header_only.status_code == 400
    assert r_header_only.json()["error"] == "empty_file"

    # Duplicate column names
    r_dup = client.post("/files", files={"file": ("dup.csv", b"id,name,id\n1,a,2\n", "text/csv")})
    assert r_dup.status_code == 400
    assert r_dup.json()["error"] == "duplicate_columns"
    assert "id" in r_dup.json()["detail"]


def test_not_found_404_json_on_all_endpoints(client_env):
    client, _, _, _ = client_env
    missing_id = str(uuid.uuid4())

    for method, path in [
        ("get", f"/files/{missing_id}/profile"),
        ("post", f"/files/{missing_id}/plan"),
        ("post", f"/steps/{missing_id}/dryrun"),
        ("post", f"/steps/{missing_id}/approve"),
        ("post", f"/files/{missing_id}/undo/0"),
        ("get", f"/files/{missing_id}/export"),
        ("get", f"/files/{missing_id}/audit"),
    ]:
        resp = getattr(client, method)(path)
        assert resp.status_code == 404, f"{method.upper()} {path} returned {resp.status_code}"
        body = resp.json()
        assert "error" in body and "detail" in body


def test_provider_errors_never_leak_secrets(client_env, monkeypatch):
    client, _, _, _ = client_env
    fake_secret = "FAKE_SECRET_KEY_XYZ_98765"
    monkeypatch.setenv("GEMINI_API_KEY", fake_secret)

    resp = client.post("/files", files={"file": ("sample.csv", b"a,b\n1,2\n3,4\n", "text/csv")})
    assert resp.status_code == 201
    file_id = resp.json()["id"]

    # Bad key / 403 error containing secret + header info in upstream exception must be sanitized
    app.dependency_overrides[get_llm_provider] = lambda: FakeProvider(
        exc=ProviderError(f"HTTP 403 API_KEY_INVALID headers={{'x-goog-api-key': '{fake_secret}'}}")
    )
    r_auth = client.post(f"/files/{file_id}/plan")
    assert r_auth.status_code == 502
    assert r_auth.json()["error"] == "model_auth_error"
    assert fake_secret not in r_auth.text
    assert "x-goog-api-key" not in r_auth.text

    # Rate limit 429
    app.dependency_overrides[get_llm_provider] = lambda: FakeProvider(exc=ProviderError("HTTP 429 RESOURCE_EXHAUSTED"))
    r_rate = client.post(f"/files/{file_id}/plan")
    assert r_rate.status_code == 429
    assert r_rate.json()["error"] == "model_rate_limit"

    # Timeout
    app.dependency_overrides[get_llm_provider] = lambda: FakeProvider(exc=TimeoutError("Read timed out"))
    r_to = client.post(f"/files/{file_id}/plan")
    assert r_to.status_code == 504
    assert r_to.json()["error"] == "model_timeout"

    # Invalid JSON output
    app.dependency_overrides[get_llm_provider] = lambda: FakeProvider(response_text="not valid json {{{")
    r_bad_json = client.post(f"/files/{file_id}/plan")
    assert r_bad_json.status_code == 502
    assert r_bad_json.json()["error"] == "invalid_model_output"


def test_cors_allows_frontend_origins(client_env):
    client, _, _, _ = client_env
    for origin in ("http://localhost:5173", "http://localhost:3000"):
        resp = client.options(
            "/files",
            headers={"Origin": origin, "Access-Control-Request-Method": "POST"},
        )
        assert resp.status_code == 200
        assert resp.headers.get("access-control-allow-origin") == origin


def test_profile_detects_duplicates_wrong_types_and_mixed_dates(client_env):
    client, _, _, _ = client_env
    csv_data = (
        "ID,Date,Age\n"
        "1,2024-01-05,25\n"
        "1,2024-01-05,25\n"
        "2,05/01/2024,thirty\n"
        "3,2024-03-10,\n"
    ).encode("utf-8")

    up = client.post("/files", files={"file": ("messy.csv", csv_data, "text/csv")})
    assert up.status_code == 201
    file_id = up.json()["id"]

    prof = client.get(f"/files/{file_id}/profile").json()
    assert prof["duplicate_rows"] == 1
    assert prof["empty_cells"] == 1
    assert prof["wrong_types"] == 1
    assert prof["mixed_formats"] >= 1
    assert prof["quality_score"] < 100.0

    # Bad undo version returns clear 404 JSON
    bad_undo = client.post(f"/files/{file_id}/undo/99")
    assert bad_undo.status_code == 404
    assert bad_undo.json()["error"] == "version_not_found"
