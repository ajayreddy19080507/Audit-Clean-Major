"""FastAPI application for AuditClean Phase 1 Backend."""
from __future__ import annotations

import io
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Iterator

from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse

from .config import ALLOWED_ORIGINS, DB_PATH, UPLOAD_DIR
from .db import get_conn, init_db, load_chain
from .schemas import (
    ApproveResponse,
    AuditResponse,
    DryRunResponse,
    ErrorResponse,
    FileUploadResponse,
    HealthProfileResponse,
    PlanResponse,
    UndoResponse,
)
from .services.cleaning import (
    approve_step,
    default_provider_factory,
    dryrun_step,
    generate_plan,
    get_audit_log,
    undo_to_version,
)
from .services.files import (
    AppError,
    compute_health_profile,
    create_file_record,
    frame_to_csv_bytes,
)


def get_db_path() -> Path:
    return DB_PATH


def get_upload_dir() -> Path:
    return UPLOAD_DIR


def get_db(db_path: Path = Depends(get_db_path)) -> Iterator[Any]:
    with get_conn(db_path) as conn:
        yield conn


def get_llm_provider() -> Any:
    return default_provider_factory()


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db(get_db_path())
    yield


app = FastAPI(title="AuditClean API", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(AppError)
async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content=ErrorResponse(error=exc.error, detail=exc.detail).model_dump(),
    )


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content=ErrorResponse(error="http_error", detail=str(exc.detail)).model_dump(),
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content=ErrorResponse(error="validation_error", detail="Invalid request parameters.").model_dump(),
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    return JSONResponse(
        status_code=500,
        content=ErrorResponse(error="internal_error", detail="An unexpected server error occurred.").model_dump(),
    )


@app.post("/files", response_model=FileUploadResponse, status_code=201)
async def upload_file(
    file: UploadFile = File(...),
    conn: Any = Depends(get_db),
    upload_dir: Path = Depends(get_upload_dir),
) -> FileUploadResponse:
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(65536)
        if not chunk:
            break
        total += len(chunk)
        if total > 10 * 1024 * 1024:
            raise AppError(413, "file_too_large", "File size exceeds the maximum allowed limit of 10 MB.")
        chunks.append(chunk)
    return create_file_record(conn, b"".join(chunks), file.filename, upload_dir=upload_dir)


@app.get("/files/{file_id}/profile", response_model=HealthProfileResponse)
def get_file_profile(file_id: str, conn: Any = Depends(get_db)) -> HealthProfileResponse:
    loaded = load_chain(conn, file_id)
    if loaded is None:
        raise AppError(404, "file_not_found", f"File '{file_id}' was not found.")
    file_row, chain = loaded
    return compute_health_profile(
        file_id=file_id,
        filename=str(file_row["filename"]),
        version=int(file_row["current_version"]),
        frame=chain.head,
    )


@app.post("/files/{file_id}/plan", response_model=PlanResponse)
def plan_file_cleaning(
    file_id: str,
    conn: Any = Depends(get_db),
    provider: Any = Depends(get_llm_provider),
) -> PlanResponse:
    return generate_plan(conn, file_id, provider)


@app.post("/steps/{step_id}/dryrun", response_model=DryRunResponse)
def dryrun_cleaning_step(step_id: str, conn: Any = Depends(get_db)) -> DryRunResponse:
    return dryrun_step(conn, step_id)


@app.post("/steps/{step_id}/approve", response_model=ApproveResponse)
def approve_cleaning_step(step_id: str, conn: Any = Depends(get_db)) -> ApproveResponse:
    return approve_step(conn, step_id)


@app.post("/files/{file_id}/undo/{version}", response_model=UndoResponse)
def undo_file_version(file_id: str, version: int, conn: Any = Depends(get_db)) -> UndoResponse:
    return undo_to_version(conn, file_id, version)


@app.get("/files/{file_id}/export")
def export_cleaned_csv(file_id: str, conn: Any = Depends(get_db)) -> StreamingResponse:
    loaded = load_chain(conn, file_id)
    if loaded is None:
        raise AppError(404, "file_not_found", f"File '{file_id}' was not found.")
    file_row, chain = loaded
    csv_bytes = frame_to_csv_bytes(chain.head)
    stem = Path(str(file_row["filename"])).stem or "cleaned"
    safe_stem = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in stem)
    return StreamingResponse(
        io.BytesIO(csv_bytes),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="cleaned_{safe_stem}.csv"'},
    )


@app.get("/files/{file_id}/audit", response_model=AuditResponse)
def get_file_audit(file_id: str, conn: Any = Depends(get_db)) -> AuditResponse:
    return get_audit_log(conn, file_id)
