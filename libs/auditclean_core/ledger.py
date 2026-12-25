"""Tamper-evident audit ledger: each entry commits to the previous entry's hash."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

GENESIS = "0" * 64


def _canonical(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _entry_hash(seq: int, ts: str, actor: str, event: str, payload: dict, prev_hash: str) -> str:
    body = _canonical(
        {"seq": seq, "ts": ts, "actor": actor, "event": event,
         "payload": payload, "prev_hash": prev_hash}
    )
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class LedgerEntry:
    seq: int
    ts: str
    actor: str  # "llm" | "user" | "system"
    event: str
    payload: dict
    prev_hash: str
    hash: str


class Ledger:
    def __init__(self, entries: tuple[LedgerEntry, ...] | list[LedgerEntry] = ()) -> None:
        self._entries: list[LedgerEntry] = list(entries)

    @property
    def entries(self) -> tuple[LedgerEntry, ...]:
        return tuple(self._entries)

    def append(self, actor: str, event: str, payload: dict | None = None,
               ts: str | None = None) -> LedgerEntry:
        payload = dict(payload or {})
        ts = ts or datetime.now(timezone.utc).isoformat()
        prev = self._entries[-1].hash if self._entries else GENESIS
        seq = len(self._entries)
        entry = LedgerEntry(seq, ts, actor, event, payload, prev,
                            _entry_hash(seq, ts, actor, event, payload, prev))
        self._entries.append(entry)
        return entry

    @property
    def head(self) -> str:
        """Hash of the newest entry. Store it outside the ledger (e.g. in the exported report) as an anchor."""
        return self._entries[-1].hash if self._entries else GENESIS

    def verify(self, anchor: str | None = None) -> tuple[bool, int | None]:
        """Return (True, None) if the chain is intact, else (False, index_of_first_bad_entry).

        A bare hash chain detects edits, deletions and re-ordering, but not truncation of the newest
        entries or a full re-hash by someone who can run this code. Passing `anchor` (a previously
        recorded `head`) also detects both; a mismatch is reported as (False, len(entries))."""
        prev = GENESIS
        for i, e in enumerate(self._entries):
            expected = _entry_hash(e.seq, e.ts, e.actor, e.event, e.payload, e.prev_hash)
            if e.seq != i or e.prev_hash != prev or e.hash != expected:
                return False, i
            prev = e.hash
        if anchor is not None and anchor != prev:
            return False, len(self._entries)
        return True, None

    def to_jsonl(self) -> str:
        return "\n".join(
            _canonical({"seq": e.seq, "ts": e.ts, "actor": e.actor, "event": e.event,
                        "payload": e.payload, "prev_hash": e.prev_hash, "hash": e.hash})
            for e in self._entries
        )

    @classmethod
    def from_jsonl(cls, text: str) -> "Ledger":
        entries = [LedgerEntry(**json.loads(line)) for line in text.splitlines() if line.strip()]
        return cls(entries)
