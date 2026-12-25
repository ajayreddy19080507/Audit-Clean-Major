# AuditClean Phase 1 Backend

FastAPI + SQLite backend for AuditClean. All data mutations pass through `libs/auditclean_core` (`Frame`, `Patch`, `SnapshotChain`, `Ledger`), guardrail checks use `libs/auditclean_guard`, and LLM planning/sandboxing reuse `experiments/llm`.

## Prerequisites

- Python 3.12+ (tested on Python 3.13)
- Run commands from the repository root (`auditclean-starter-Major Proj/`)

## Installation

Install backend dependencies:

```powershell
py -m pip install -r app/backend/requirements.txt
```

## Configuration

Set your Gemini API key via environment variable (never stored in files or returned by the API):

```powershell
$env:GEMINI_API_KEY="your-api-key"
```

Optional environment variables:
- `AUDITCLEAN_MODEL` (default: `gemini-3.5-flash-lite`)
- `AUDITCLEAN_DB_PATH` (default: `app/backend/data/auditclean.db`)
- `AUDITCLEAN_UPLOAD_DIR` (default: `app/backend/uploads`)

## Start the Server

From the repository root:

```powershell
$env:PYTHONPATH="libs;."
py -m uvicorn app.backend.main:app --reload --port 8000
```

Interactive API docs will be available at `http://localhost:8000/docs`.
CORS is enabled for `http://localhost:5173` and `http://localhost:3000`.

## Running Tests

Run the existing core/guardrail/sandbox tests (68 tests):

```powershell
py tasks.py test
```

Run the backend API test suite (uses an offline fake model provider; no API key required):

```powershell
py -m pytest app/backend/tests -v
```

## Security & Sandbox Note (Windows vs Linux/Docker)

- Every AI-generated cleaning function (`def transform(value, row)`) is checked against the AST allowlist and executed inside an isolated subprocess (`experiments/llm/sandbox.py`).
- **Windows limitation**: On Windows, POSIX `resource` memory limits (`RLIMIT_AS`) are not enforced by the OS, although the execution **time limit** (`timeout`) and **AST code allowlist** still apply.
- **Linux / Docker**: Running the backend inside Linux or a Docker container (e.g. `--network none --read-only --memory 512m --pids-limit 64`) enforces the full memory, CPU, PID, and filesystem isolation limits.
