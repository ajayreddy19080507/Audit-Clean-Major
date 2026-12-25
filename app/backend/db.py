"""SQLite persistence layer for files, snapshots, ledger entries, and cleaning steps."""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from auditclean_core import CellChange, Frame, Ledger, LedgerEntry, Patch, Snapshot, SnapshotChain

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS files (
    id TEXT PRIMARY KEY,
    filename TEXT NOT NULL,
    file_type TEXT NOT NULL,
    columns_json TEXT NOT NULL,
    base_rows_json TEXT NOT NULL,
    base_digest TEXT NOT NULL,
    current_version INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    file_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    step_id TEXT NOT NULL,
    patch_json TEXT NOT NULL,
    digest TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (file_id) REFERENCES files(id) ON DELETE CASCADE,
    UNIQUE (file_id, version)
);

CREATE TABLE IF NOT EXISTS ledger_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    file_id TEXT NOT NULL,
    seq INTEGER NOT NULL,
    ts TEXT NOT NULL,
    actor TEXT NOT NULL,
    event TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    prev_hash TEXT NOT NULL,
    hash TEXT NOT NULL,
    FOREIGN KEY (file_id) REFERENCES files(id) ON DELETE CASCADE,
    UNIQUE (file_id, seq)
);

CREATE TABLE IF NOT EXISTS steps (
    id TEXT PRIMARY KEY,
    file_id TEXT NOT NULL,
    plan_step_id TEXT NOT NULL,
    title TEXT NOT NULL,
    target_columns_json TEXT NOT NULL,
    rationale TEXT NOT NULL,
    code TEXT NOT NULL,
    examples_json TEXT NOT NULL,
    risk_label TEXT NOT NULL,
    flags_json TEXT NOT NULL,
    contract_ok INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL,
    last_dryrun_digest TEXT,
    last_patch_json TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (file_id) REFERENCES files(id) ON DELETE CASCADE
);
"""


def init_db(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as conn:
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.executescript(SCHEMA_SQL)
        conn.commit()


@contextmanager
def get_conn(db_path: Path) -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(db_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def serialize_patch(patch: Patch) -> str:
    return json.dumps([[c.row, c.col, c.old, c.new] for c in patch.changes], ensure_ascii=False)


def deserialize_patch(raw: str) -> Patch:
    items = json.loads(raw)
    return Patch(tuple(CellChange(int(r), int(c), str(o), str(n)) for r, c, o, n in items))


def insert_ledger_entry(conn: sqlite3.Connection, file_id: str, entry: LedgerEntry) -> None:
    conn.execute(
        """
        INSERT INTO ledger_entries (file_id, seq, ts, actor, event, payload_json, prev_hash, hash)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            file_id,
            entry.seq,
            entry.ts,
            entry.actor,
            entry.event,
            json.dumps(entry.payload, ensure_ascii=False),
            entry.prev_hash,
            entry.hash,
        ),
    )


def insert_snapshot(conn: sqlite3.Connection, file_id: str, snap: Snapshot, created_at: str) -> None:
    conn.execute(
        """
        INSERT INTO snapshots (file_id, version, step_id, patch_json, digest, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (file_id, snap.version, snap.step_id, serialize_patch(snap.patch), snap.digest, created_at),
    )


def load_file_row(conn: sqlite3.Connection, file_id: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM files WHERE id = ?", (file_id,)).fetchone()


def load_ledger(conn: sqlite3.Connection, file_id: str) -> Ledger:
    rows = conn.execute(
        "SELECT seq, ts, actor, event, payload_json, prev_hash, hash FROM ledger_entries WHERE file_id = ? ORDER BY seq ASC",
        (file_id,),
    ).fetchall()
    entries = [
        LedgerEntry(
            seq=int(r["seq"]),
            ts=str(r["ts"]),
            actor=str(r["actor"]),
            event=str(r["event"]),
            payload=json.loads(r["payload_json"]),
            prev_hash=str(r["prev_hash"]),
            hash=str(r["hash"]),
        )
        for r in rows
    ]
    return Ledger(entries)


def load_chain(conn: sqlite3.Connection, file_id: str) -> tuple[sqlite3.Row, SnapshotChain] | None:
    file_row = load_file_row(conn, file_id)
    if file_row is None:
        return None
    columns = tuple(json.loads(file_row["columns_json"]))
    base_rows = tuple(tuple(r) for r in json.loads(file_row["base_rows_json"]))
    base = Frame(columns, base_rows)
    ledger = load_ledger(conn, file_id)

    # Construct SnapshotChain cleanly without appending a duplicate dataset_loaded event:
    # SnapshotChain.__init__ appends dataset_loaded to an empty ledger; if we already have persisted entries,
    # instantiate with a fresh throwaway Ledger and restore exact persisted _snaps, _head, and ledger.
    chain = SnapshotChain.__new__(SnapshotChain)
    chain.base = base
    chain.ledger = ledger
    chain._snaps = []
    chain._head = base

    snap_rows = conn.execute(
        "SELECT version, step_id, patch_json, digest FROM snapshots WHERE file_id = ? ORDER BY version ASC",
        (file_id,),
    ).fetchall()
    for sr in snap_rows:
        patch = deserialize_patch(sr["patch_json"])
        from auditclean_core import apply_patch

        chain._head = apply_patch(chain._head, patch)
        chain._snaps.append(
            Snapshot(
                version=int(sr["version"]),
                step_id=str(sr["step_id"]),
                patch=patch,
                digest=str(sr["digest"]),
            )
        )
    return file_row, chain
