import json
import tempfile
import unittest
from pathlib import Path

from auditclean_core import Frame, ShapeMismatch
from auditclean_eval import (cell_correctness, guardrail_scores, repair_metrics, step_effect)
from auditclean_eval.__main__ import main

COLS = ["c1", "c2"]
DIRTY = Frame.from_rows(COLS, [["a", "1"], ["b", "2"], ["c", "3"], ["d", "4"]])
CLEAN = Frame.from_rows(COLS, [["a", "1"], ["B", "2"], ["C", "3"], ["d", "4"]])
# r0c2 damaged, r1c1 correct repair, r2c1 wrong fix
REPAIRED = Frame.from_rows(COLS, [["a", "9"], ["B", "2"], ["cc", "3"], ["d", "4"]])


class RepairMetricTests(unittest.TestCase):
    def test_worked_example(self):
        m = repair_metrics(DIRTY, CLEAN, REPAIRED)
        self.assertEqual((m.n_cells, m.n_errors, m.n_correct), (8, 2, 6))
        self.assertEqual((m.n_changed, m.n_correct_repairs, m.n_wrong_fixes, m.n_damaged,
                          m.n_unfixed), (3, 1, 1, 1, 0))
        self.assertAlmostEqual(m.precision, 1 / 3)
        self.assertAlmostEqual(m.recall, 1 / 2)
        self.assertAlmostEqual(m.f1, 0.4)
        self.assertAlmostEqual(m.damage_rate, 1 / 6)
        self.assertEqual(m.net_gain, 0)

    def test_noop_cleaner(self):
        m = repair_metrics(DIRTY, CLEAN, DIRTY)
        self.assertEqual((m.n_changed, m.n_unfixed, m.n_damaged), (0, 2, 0))
        self.assertEqual((m.precision, m.recall, m.f1, m.damage_rate), (1.0, 0.0, 0.0, 0.0))

    def test_perfect_cleaner(self):
        m = repair_metrics(DIRTY, CLEAN, CLEAN)
        self.assertEqual((m.precision, m.recall, m.f1, m.damage_rate), (1.0, 1.0, 1.0, 0.0))

    def test_normalize_ignores_whitespace(self):
        padded = Frame.from_rows(COLS, [["a ", "1"], ["B", "2"], ["C", "3"], ["d", "4"]])
        self.assertEqual(repair_metrics(DIRTY, CLEAN, padded).n_damaged, 1)
        self.assertEqual(repair_metrics(DIRTY, CLEAN, padded, normalize=str.strip).n_damaged, 0)

    def test_shape_mismatch(self):
        with self.assertRaises(ShapeMismatch):
            repair_metrics(DIRTY, CLEAN, Frame.from_rows(COLS, [["a", "1"]]))


class StepAndGuardrailTests(unittest.TestCase):
    def test_step_effects(self):
        good = Frame.from_rows(COLS, [["a", "1"], ["B", "2"], ["c", "3"], ["d", "4"]])
        bad = Frame.from_rows(COLS, [["a", "9"], ["b", "2"], ["c", "3"], ["d", "4"]])
        self.assertEqual(step_effect(DIRTY, good, CLEAN).fixed, 1)
        self.assertFalse(step_effect(DIRTY, good, CLEAN).harmful)
        e = step_effect(DIRTY, bad, CLEAN)
        self.assertEqual((e.fixed, e.broken, e.harmful), (0, 1, True))
        self.assertEqual(step_effect(DIRTY, REPAIRED, CLEAN).lateral, 1)

    def test_guardrail_scores(self):
        s = guardrail_scores([True, True, False, False], [True, False, True, False])
        self.assertEqual((s.tp, s.fp, s.fn, s.tn), (1, 1, 1, 1))
        self.assertEqual((s.precision, s.recall), (0.5, 0.5))

    def test_cell_correctness_vector(self):
        v = cell_correctness(CLEAN, REPAIRED)
        self.assertEqual(len(v), 8)
        self.assertEqual(sum(v), 6)  # r0c2 damaged, r2c1 wrong


class CliTests(unittest.TestCase):
    def test_cli_prints_metrics(self):
        import contextlib
        import io
        with tempfile.TemporaryDirectory() as d:
            paths = {}
            for name, frame in {"dirty": DIRTY, "clean": CLEAN, "repaired": REPAIRED}.items():
                paths[name] = Path(d) / f"{name}.csv"
                frame.to_csv(paths[name])
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = main(["--dirty", str(paths["dirty"]), "--clean", str(paths["clean"]),
                           "--repaired", str(paths["repaired"])])
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(buf.getvalue())["n_damaged"], 1)


if __name__ == "__main__":
    unittest.main()
