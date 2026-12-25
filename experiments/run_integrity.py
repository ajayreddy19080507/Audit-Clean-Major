"""E1: rollback fidelity over random histories. E2: ledger attack suite, without and with an anchor.

Run:  PYTHONPATH=libs:. python3 -m experiments.run_integrity
"""
from __future__ import annotations

import copy
import json
import platform
import random
import time
from dataclasses import replace
from pathlib import Path

from auditclean_core import Frame, Ledger, LedgerEntry, SnapshotChain, diff
from auditclean_core.ledger import GENESIS, _entry_hash

OUT = Path("results")


def rand_frame(rng):
    rows, cols = rng.randint(5, 60), rng.randint(2, 8)
    alphabet = ["a", "b", "c", "", " x", "42", "N/A", "Éa", "7,5"]
    return Frame.from_rows([f"c{i}" for i in range(cols)],
                           [[rng.choice(alphabet) for _ in range(cols)] for _ in range(rows)])


def rand_edit(rng, frame):
    rows = [list(r) for r in frame.rows]
    for _ in range(rng.randint(0, 12)):
        rows[rng.randrange(len(rows))][rng.randrange(len(frame.columns))] = rng.choice(["a", "z", "", "99", "fixed", "Ü"])
    return Frame.from_rows(frame.columns, rows)


def e1(n_histories: int, seed: int = 0) -> dict:
    rng = random.Random(seed)
    reverts = failures = ledger_bad = history_bad = steps = 0
    for _ in range(n_histories):
        chain = SnapshotChain(rand_frame(rng))
        for i in range(rng.randint(1, 10)):
            chain.commit(f"s{i}", diff(chain.head, rand_edit(rng, chain.head)))
            steps += 1
        for _ in range(rng.randint(1, 3)):
            before = chain.digests()
            target = rng.randrange(len(before))
            ok = chain.revert_to(target)
            reverts += 1
            failures += (not ok) or chain.head.digest() != before[target]
            history_bad += chain.digests()[: len(before)] != before
            ledger_bad += chain.ledger.verify(chain.ledger.head) != (True, None)
    return {"histories": n_histories, "steps_committed": steps, "reverts": reverts,
            "fidelity_failures": failures, "history_rewrites": history_bad, "ledger_failures": ledger_bad}


def build_ledger(rng, length):
    led = Ledger()
    for i in range(length):
        led.append(rng.choice(["llm", "user", "system"]), rng.choice(["plan", "approve", "apply", "revert"]),
                   {"i": i, "x": round(rng.random(), 6)}, ts=f"t{i}")
    return led


def rehash_from(entries, start):
    out = list(entries[:start])
    for i in range(start, len(entries)):
        e = entries[i]
        prev = out[-1].hash if out else GENESIS
        out.append(replace(e, seq=i, prev_hash=prev, hash=_entry_hash(i, e.ts, e.actor, e.event, e.payload, prev)))
    return out


def attack(entries, kind, rng):
    n = len(entries)
    e = copy.deepcopy(list(entries))
    i = rng.randrange(1, n - 1)
    if kind == "modify_payload":
        e[i] = replace(e[i], payload={**e[i].payload, "x": "tampered"})
    elif kind == "modify_actor":
        e[i] = replace(e[i], actor=("user" if e[i].actor != "user" else "system"))
    elif kind == "modify_timestamp":
        e[i] = replace(e[i], ts="t_edited")
    elif kind == "delete_middle":
        del e[i]
    elif kind == "delete_first":
        e = e[1:]
    elif kind == "reorder_swap":
        e[i], e[i + 1] = e[i + 1], e[i]
    elif kind == "insert_forged":
        e.insert(i, LedgerEntry(i, "t", "user", "approve", {}, e[i - 1].hash, "f" * 64))
    elif kind == "truncate_tail":
        e = e[: n - rng.randint(1, max(1, n // 2))]
    elif kind == "rewrite_forward":
        e[i] = replace(e[i], payload={**e[i].payload, "x": "tampered"})
        e = rehash_from(e, i)
    return e


KINDS = ["modify_payload", "modify_actor", "modify_timestamp", "delete_middle", "delete_first",
         "reorder_swap", "insert_forged", "truncate_tail", "rewrite_forward"]


def e2(trials: int, lengths=(5, 20, 100), seed: int = 1) -> dict:
    rng = random.Random(seed)
    res = {k: {"trials": 0, "detected_plain": 0, "detected_anchored": 0} for k in KINDS}
    for length in lengths:
        for _ in range(trials):
            led = build_ledger(rng, length)
            anchor = led.head
            for k in KINDS:
                bad = Ledger(attack(led.entries, k, rng))
                res[k]["trials"] += 1
                res[k]["detected_plain"] += not bad.verify()[0]
                res[k]["detected_anchored"] += not bad.verify(anchor)[0]
    return res


if __name__ == "__main__":
    t0 = time.time()
    r1, r2 = e1(10_000), e2(500)
    out = {"python": platform.python_version(), "seconds": round(time.time() - t0, 1), "e1_rollback": r1, "e2_ledger_attacks": r2}
    OUT.mkdir(exist_ok=True)
    (OUT / "integrity_results.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(r1))
    for k, v in r2.items():
        print(f"{k:18s} plain {v['detected_plain']}/{v['trials']}   anchored {v['detected_anchored']}/{v['trials']}")
