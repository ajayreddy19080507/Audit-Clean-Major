"""File ingestion, validation, health profiling, and CSV export services."""
from __future__ import annotations

import csv
import io
import json
import re
import uuid
import zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import openpyxl
from auditclean_core import Frame, SnapshotChain

from ..config import ALLOWED_EXTENSIONS, MAX_UPLOAD_BYTES, UPLOAD_DIR
from ..db import insert_ledger_entry
from ..schemas import ColumnProfile, FileUploadResponse, HealthProfileResponse
from experiments.llm.profile import pattern as value_pattern
from experiments.llm.profile import profile as llm_profile

_NUM_RE = re.compile(r"^\s*[-+]?\d+(\.\d+)?\s*$")
_MISSING_MARKERS = {"", "n/a", "na", "null", "none", "nan", "-", "unknown", "?"}


class AppError(Exception):
    """Application-level HTTP error rendered as clean JSON (never a stack trace)."""

    def __init__(self, status_code: int, error: str, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.error = error
        self.detail = detail


def sanitize_filename(raw_name: str | None) -> str:
    """Return a clean display filename; never used as a disk path."""
    normalized = (raw_name or "upload").replace("\\", "/")
    base = normalized.rsplit("/", 1)[-1]
    cleaned = "".join(ch for ch in base if ord(ch) >= 32 and ch not in {"\x7f", "\0"}).strip()
    return cleaned[:200] or "upload"


def _decode_csv_bytes(raw_bytes: bytes) -> str:
    if b"\x00" in raw_bytes:
        raise AppError(400, "invalid_csv", "Uploaded CSV contains null bytes and appears to be binary.")
    try:
        return raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            return raw_bytes.decode("cp1252")
        except UnicodeDecodeError as exc:
            raise AppError(400, "invalid_encoding", "CSV file encoding could not be decoded as UTF-8 or CP1252.") from exc


def _validate_header_and_rows(header: list[str], rows: list[list[str]]) -> Frame:
    if not header:
        raise AppError(400, "empty_file", "Uploaded file has no header columns.")
    seen: set[str] = set()
    for col in header:
        if col in seen:
            raise AppError(400, "duplicate_columns", f"Duplicate column name found: '{col}'. Column names must be unique.")
        seen.add(col)
    if not rows:
        raise AppError(400, "empty_file", "Uploaded file contains headers only and no data rows.")
    width = len(header)
    normalized_rows: list[tuple[str, ...]] = []
    for idx, r in enumerate(rows, start=2):
        if len(r) != width:
            raise AppError(400, "malformed_table", f"Row {idx} has {len(r)} cells, expected {width}.")
        normalized_rows.append(tuple(str(c) for c in r))
    return Frame.from_rows(header, normalized_rows)


def _parse_csv(raw_bytes: bytes) -> Frame:
    text = _decode_csv_bytes(raw_bytes)
    if not text.strip():
        raise AppError(400, "empty_file", "Uploaded CSV file is empty.")
    reader = csv.reader(io.StringIO(text, newline=""))
    all_rows = [row for row in reader]
    while all_rows and all_rows[-1] == []:
        all_rows.pop()
    if not all_rows:
        raise AppError(400, "empty_file", "Uploaded CSV file is empty.")
    return _validate_header_and_rows(all_rows[0], all_rows[1:])


def _parse_xlsx(raw_bytes: bytes) -> Frame:
    try:
        wb = openpyxl.load_workbook(io.BytesIO(raw_bytes), read_only=True, data_only=True)
    except (zipfile.BadZipFile, OSError, ValueError, KeyError) as exc:
        raise AppError(400, "invalid_xlsx", "Uploaded file could not be read as a valid .xlsx Excel workbook.") from exc
    try:
        ws = wb.active
        if ws is None:
            raise AppError(400, "empty_file", "Excel workbook has no active worksheet.")
        raw_rows: list[list[str]] = []
        for row in ws.iter_rows(values_only=True):
            str_row = ["" if v is None else str(v) for v in row]
            raw_rows.append(str_row)
    finally:
        wb.close()

    while raw_rows and all(cell == "" for cell in raw_rows[-1]):
        raw_rows.pop()
    if not raw_rows:
        raise AppError(400, "empty_file", "Uploaded Excel worksheet is empty.")

    header = list(raw_rows[0])
    while header and header[-1] == "" and all(len(r) < len(header) or r[len(header) - 1] == "" for r in raw_rows[1:]):
        header.pop()

    width = len(header)
    data_rows: list[list[str]] = []
    for idx, r in enumerate(raw_rows[1:], start=2):
        if len(r) < width:
            r = r + [""] * (width - len(r))
        elif len(r) > width:
            if all(c == "" for c in r[width:]):
                r = r[:width]
            else:
                raise AppError(400, "malformed_table", f"Row {idx} has {len(r)} cells, expected {width}.")
        data_rows.append(r)

    return _validate_header_and_rows(header, data_rows)


def parse_uploaded_file(raw_bytes: bytes, raw_filename: str | None) -> tuple[str, str, Frame]:
    """Validate extension, size, and contents; return (sanitized_name, file_type, Frame)."""
    sanitized_name = sanitize_filename(raw_filename)
    ext = Path(sanitized_name).suffix.lower()

    if ext == ".xls":
        raise AppError(400, "unsupported_file_type", "Legacy .xls files are not supported. Please convert and upload as .csv or .xlsx.")
    if ext not in ALLOWED_EXTENSIONS:
        raise AppError(400, "unsupported_file_type", f"Unsupported file type '{ext or 'unknown'}'. Only .csv and .xlsx files are allowed.")

    if len(raw_bytes) == 0:
        raise AppError(400, "empty_file", "Uploaded file is empty.")
    if len(raw_bytes) > MAX_UPLOAD_BYTES:
        raise AppError(413, "file_too_large", f"File size exceeds the maximum allowed limit of {MAX_UPLOAD_BYTES // (1024 * 1024)} MB.")

    frame = _parse_csv(raw_bytes) if ext == ".csv" else _parse_xlsx(raw_bytes)
    return sanitized_name, ext.lstrip("."), frame


def create_file_record(conn, raw_bytes: bytes, raw_filename: str | None, upload_dir: Path = UPLOAD_DIR) -> FileUploadResponse:
    """Ingest uploaded bytes, store raw file under uuid4, create version 0 SnapshotChain + Ledger."""
    sanitized_name, file_type, frame = parse_uploaded_file(raw_bytes, raw_filename)
    file_id = str(uuid.uuid4())

    upload_dir.mkdir(parents=True, exist_ok=True)
    disk_path = upload_dir / f"{file_id}.{file_type}"
    disk_path.write_bytes(raw_bytes)

    chain = SnapshotChain(frame)
    now = datetime.now(timezone.utc).isoformat()
    base_digest = frame.digest()

    conn.execute(
        """
        INSERT INTO files (id, filename, file_type, columns_json, base_rows_json, base_digest, current_version, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            file_id,
            sanitized_name,
            file_type,
            json.dumps(list(frame.columns), ensure_ascii=False),
            json.dumps([list(r) for r in frame.rows], ensure_ascii=False),
            base_digest,
            0,
            now,
        ),
    )
    for entry in chain.ledger.entries:
        insert_ledger_entry(conn, file_id, entry)

    return FileUploadResponse(
        id=file_id,
        filename=sanitized_name,
        file_type=file_type,  # type: ignore[arg-type]
        rows=frame.shape[0],
        columns=frame.shape[1],
        column_names=list(frame.columns),
        version=0,
        digest=base_digest,
    )


def compute_health_profile(file_id: str, filename: str, version: int, frame: Frame) -> HealthProfileResponse:
    """Build health report reusing experiments.llm.profile alongside quality score and format/type checks."""
    base_prof = llm_profile(frame)
    n_rows, n_cols = frame.shape
    duplicate_rows = n_rows - len(set(frame.rows))

    total_empty = 0
    total_missing_markers = 0
    total_mixed_formats = 0
    total_wrong_types = 0
    col_profiles: list[ColumnProfile] = []

    for j, col_meta in enumerate(base_prof["columns"]):
        vals = [r[j] for r in frame.rows]
        empty_cnt = int(col_meta["empty"])
        missing_cnt = int(col_meta["missing_markers"])
        space_cnt = int(col_meta["leading_trailing_space"])
        num_share = float(col_meta["numeric_share"])

        non_missing = [v for v in vals if v.strip() and v.strip().lower() not in _MISSING_MARKERS]

        # Detect type mismatches when column is predominantly numeric
        wrong_type_cnt = 0
        if num_share >= 0.5 and non_missing:
            wrong_type_cnt = sum(1 for v in non_missing if not _NUM_RE.match(v))

        # Detect mixed formats: whitespace issues + case/punctuation variants or minority pattern in structured columns
        clean_stripped = [v.strip() for v in non_missing]
        case_groups: dict[str, Counter[str]] = {}
        for v in clean_stripped:
            case_groups.setdefault(v.lower(), Counter())[v] += 1
        case_variant_cnt = 0
        for variants in case_groups.values():
            if len(variants) > 1:
                case_variant_cnt += sum(variants.values()) - variants.most_common(1)[0][1]

        pat_counts = Counter(value_pattern(v) for v in clean_stripped)
        pattern_outlier_cnt = 0
        is_symbolic_or_date = bool(clean_stripped) and all(
            all(ch.isdigit() or ch in "/-().+: " for ch in v) for v in clean_stripped
        )
        if is_symbolic_or_date and len(pat_counts) > 1:
            _, dom_count = pat_counts.most_common(1)[0]
            pattern_outlier_cnt = len(clean_stripped) - dom_count

        # Combine whitespace anomalies with case/symbolic-format anomalies
        mixed_cnt = min(len(vals), max(space_cnt, case_variant_cnt, pattern_outlier_cnt))
        if space_cnt and (case_variant_cnt or pattern_outlier_cnt):
            # Count cells with whitespace or format/case inconsistency without exceeding column size
            mixed_set_cnt = sum(
                1
                for v in vals
                if (v != v.strip())
                or (
                    v.strip()
                    and v.strip().lower() not in _MISSING_MARKERS
                    and v.strip().lower() in case_groups
                    and len(case_groups[v.strip().lower()]) > 1
                    and v.strip() != case_groups[v.strip().lower()].most_common(1)[0][0]
                )
            )
            mixed_cnt = min(len(vals), max(mixed_set_cnt, pattern_outlier_cnt))

        total_empty += empty_cnt
        total_missing_markers += missing_cnt
        total_mixed_formats += mixed_cnt
        total_wrong_types += wrong_type_cnt

        col_profiles.append(
            ColumnProfile(
                name=col_meta["name"],
                empty=empty_cnt,
                missing_markers=missing_cnt,
                distinct=int(col_meta["distinct"]),
                numeric_share=num_share,
                leading_trailing_space=space_cnt,
                mixed_formats=mixed_cnt,
                wrong_types=wrong_type_cnt,
                top_values=col_meta["top_values"],
                top_patterns=col_meta["top_patterns"],
            )
        )

    total_cells = max(1, n_rows * n_cols)
    issue_cells = total_empty + total_missing_markers + (duplicate_rows * n_cols) + total_mixed_formats + total_wrong_types
    quality_score = round(max(0.0, min(100.0, 100.0 * (1.0 - min(1.0, issue_cells / total_cells)))), 1)

    return HealthProfileResponse(
        file_id=file_id,
        filename=filename,
        version=version,
        n_rows=n_rows,
        n_columns=n_cols,
        quality_score=quality_score,
        empty_cells=total_empty,
        missing_markers=total_missing_markers,
        duplicate_rows=duplicate_rows,
        mixed_formats=total_mixed_formats,
        wrong_types=total_wrong_types,
        columns=col_profiles,
    )


def frame_to_csv_bytes(frame: Frame) -> bytes:
    buf = io.StringIO(newline="")
    writer = csv.writer(buf)
    writer.writerow(frame.columns)
    writer.writerows(frame.rows)
    return buf.getvalue().encode("utf-8")
