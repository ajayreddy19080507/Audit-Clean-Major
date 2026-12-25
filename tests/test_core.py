import random
import tempfile
import unittest
from pathlib import Path

from auditclean_core import (Frame, Ledger, PatchConflict, ShapeMismatch, SnapshotChain,
                             apply_patch, diff)


def random_frame(rng, rows=30, cols=5):
    alphabet = ["a", "b", "c", "", " x", "42", "N/A"]
    return Frame.from_rows([f"c{i}" for i in range(cols)],
                           [[rng.choice(alphabet) for _ in range(cols)] for _ in range(rows)])


def random_edit(rng, frame):
    rows = [list(r) for r in frame.rows]
    for _ in range(rng.randint(0, 12)):
        r, c = rng.randrange(len(rows)), rng.randrange(len(frame.columns))
        rows[r][c] = rng.choice(["a", "z", "", "99", "fixed"])
    return Frame.from_rows(frame.columns, rows)


class PatchTests(unittest.TestCase):
    def test_diff_apply_roundtrip_and_inverse(self):
        rng = random.Random(1)
        for _ in range(50):
            a = random_frame(rng)
            b = random_edit(rng, a)
            p = diff(a, b)
            self.assertEqual(apply_patch(a, p), b)
            self.assertEqual(apply_patch(b, p.inverse()), a)

    def test_conflict_is_refused(self):
        a = Frame.from_rows(["x"], [["1"], ["2"]])
        patch = diff(a, Frame.from_rows(["x"], [["7"], ["2"]]))  # expects row 0 == "1"
        drifted = Frame.from_rows(["x"], [["5"], ["2"]])           # row 0 changed underneath
        with self.assertRaises(PatchConflict):
            apply_patch(drifted, patch)

    def test_shape_mismatch(self):
        with self.assertRaises(ShapeMismatch):
            diff(Frame.from_rows(["x"], [["1"]]), Frame.from_rows(["x"], [["1"], ["2"]]))

    def test_csv_roundtrip(self):
        f = Frame.from_rows(["a", "b"], [["1", "x,y"], ["", 'q"r']])
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "t.csv"
            f.to_csv(path)
            self.assertEqual(Frame.from_csv(path), f)


class ChainTests(unittest.TestCase):
    def test_rollback_fidelity_property(self):
        """Core invariant: reverting to ANY version reproduces that version's digest exactly."""
        for seed in range(25):
            rng = random.Random(seed)
            chain = SnapshotChain(random_frame(rng))
            for i in range(rng.randint(2, 8)):
                chain.commit(f"s{i}", diff(chain.head, random_edit(rng, chain.head)))
            recorded = chain.digests()
            target = rng.randrange(len(recorded))
            self.assertTrue(chain.revert_to(target))
            self.assertEqual(chain.head.digest(), recorded[target])
            self.assertEqual(chain.digests()[: len(recorded)], recorded)  # history preserved
            self.assertEqual(chain.ledger.verify(), (True, None))

    def test_bad_version(self):
        chain = SnapshotChain(Frame.from_rows(["x"], [["1"]]))
        with self.assertRaises(IndexError):
            chain.revert_to(5)


class LedgerTests(unittest.TestCase):
    def test_tamper_detection(self):
        led = Ledger()
        for i in range(5):
            led.append("llm", "plan", {"i": i}, ts=f"t{i}")
        self.assertEqual(led.verify(), (True, None))
        led.entries[2].payload["i"] = 999
        self.assertEqual(led.verify(), (False, 2))

    def test_jsonl_roundtrip(self):
        led = Ledger()
        led.append("user", "approve", {"step": "s1"}, ts="t0")
        led.append("system", "export", {}, ts="t1")
        again = Ledger.from_jsonl(led.to_jsonl())
        self.assertEqual(again.verify(), (True, None))
        self.assertEqual(again.entries, led.entries)

    def test_deleted_entry_detected(self):
        led = Ledger()
        for i in range(4):
            led.append("llm", "e", {"i": i}, ts="t")
        lines = led.to_jsonl().splitlines()
        broken = Ledger.from_jsonl("\n".join(lines[:1] + lines[2:]))
        self.assertFalse(broken.verify()[0])


if __name__ == "__main__":
    unittest.main()
