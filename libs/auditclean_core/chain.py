"""Append-only snapshot chain with exact, verifiable rollback."""
from __future__ import annotations

from dataclasses import dataclass

from .frame import Frame
from .ledger import Ledger
from .patches import Patch, apply_patch, diff


@dataclass(frozen=True)
class Snapshot:
    version: int      # 1-based; version 0 is the original upload
    step_id: str
    patch: Patch
    digest: str       # digest of the table AFTER this patch


class SnapshotChain:
    """History is never rewritten: reverting appends a new patch that restores an old version."""

    def __init__(self, base: Frame, ledger: Ledger | None = None) -> None:
        self.base = base
        self.ledger = ledger if ledger is not None else Ledger()
        self._snaps: list[Snapshot] = []
        self._head = base
        self.ledger.append("system", "dataset_loaded",
                           {"digest": base.digest(), "shape": list(base.shape)})

    @property
    def head(self) -> Frame:
        return self._head

    @property
    def snapshots(self) -> tuple[Snapshot, ...]:
        return tuple(self._snaps)

    def digests(self) -> list[str]:
        """Digest of every version; index 0 is the original upload."""
        return [self.base.digest()] + [s.digest for s in self._snaps]

    def frame_at(self, version: int) -> Frame:
        if not 0 <= version <= len(self._snaps):
            raise IndexError(f"no version {version}")
        frame = self.base
        for snap in self._snaps[:version]:
            frame = apply_patch(frame, snap.patch)
        return frame

    def commit(self, step_id: str, patch: Patch, actor: str = "user") -> Snapshot:
        new = apply_patch(self._head, patch)
        snap = Snapshot(len(self._snaps) + 1, step_id, patch, new.digest())
        self._snaps.append(snap)
        self._head = new
        self.ledger.append(actor, "step_applied",
                           {"step_id": step_id, "version": snap.version,
                            "cells_changed": len(patch), "digest": snap.digest})
        return snap

    def revert_to(self, version: int, actor: str = "user") -> bool:
        """Restore `version` by appending a revert patch. Returns rollback fidelity:
        True iff the restored table's digest equals the digest recorded for that version."""
        target = self.frame_at(version)
        expected = self.digests()[version]
        patch = diff(self._head, target)
        restored = apply_patch(self._head, patch)
        snap = Snapshot(len(self._snaps) + 1, f"revert-to-{version}", patch, restored.digest())
        self._snaps.append(snap)
        self._head = restored
        ok = restored.digest() == expected
        self.ledger.append(actor, "reverted",
                           {"to_version": version, "version": snap.version,
                            "cells_changed": len(patch), "fidelity_ok": ok,
                            "digest": restored.digest()})
        return ok
