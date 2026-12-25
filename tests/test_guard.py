import random
import unittest

from auditclean_core import CellChange, Frame, Ledger, Patch, SnapshotChain, apply_patch, diff
from auditclean_eval import cluster_bootstrap_ci, repair_metrics
from auditclean_guard import Policy, StepSpec, dry_run, evaluate
from experiments.step_library import BAD, GOOD, LIBRARY
from experiments.synthetic import COLS, make_table


def codes(flags):
    return {f.code for f in flags}


class GuardrailTests(unittest.TestCase):
    T = Frame.from_rows(["a", "b"], [["x", "1"], ["y", "2"], ["z", "N/A"], ["w", "4"]])

    def step(self, fn, col=0):
        return StepSpec("s", "t", (col,), fn)

    def test_narrow_correct_step_has_no_flags(self):
        self.assertEqual(codes(evaluate(self.T, self.step(lambda v, r: v.strip()))), set())

    def test_g2_blast_radius(self):
        flags = evaluate(self.T, self.step(lambda v, r: v.upper()))
        self.assertIn("G2", codes(flags))
        self.assertNotIn("G2", codes(evaluate(self.T, self.step(lambda v, r: "X" if v == "x" else v))))

    def test_g4_imputation_and_blanks(self):
        self.assertIn("G4", codes(evaluate(self.T, self.step(lambda v, r: "0" if v == "N/A" else v, 1))))
        self.assertIn("G4", codes(evaluate(self.T, self.step(lambda v, r: "" if v == "w" else v))))

    def test_g5_type_drift(self):
        self.assertIn("G5", codes(evaluate(self.T, self.step(lambda v, r: "one" if v == "1" else v, 1))))

    def test_g6_domain_drift(self):
        self.assertIn("G6", codes(evaluate(self.T, self.step(lambda v, r: "q" if v == "x" else v))))
        self.assertNotIn("G6", codes(evaluate(self.T, self.step(lambda v, r: "y" if v == "x" else v))))

    def test_g7_idempotence(self):
        self.assertIn("G7", codes(evaluate(self.T, self.step(lambda v, r: v + "!"))))

    def test_g8_determinism(self):
        rng = random.Random(1)
        self.assertIn("G8", codes(evaluate(self.T, self.step(lambda v, r: v + str(rng.random())))))

    def test_g1_scope_on_handmade_patch(self):
        patch = Patch((CellChange(0, 1, "1", "9"),))
        self.assertIn("G1", codes(evaluate(self.T, self.step(lambda v, r: v), patch=patch)))

    def test_policy_threshold_is_configurable(self):
        s = self.step(lambda v, r: v.upper())
        self.assertNotIn("G2", codes(evaluate(self.T, s, policy=Policy(max_change_ratio=1.0))))


class SyntheticTests(unittest.TestCase):
    def test_deterministic_and_aligned(self):
        a, b = make_table(5), make_table(5)
        self.assertEqual(a, b)
        dirty, clean = a
        self.assertEqual(dirty.shape, clean.shape)
        self.assertEqual(dirty.columns, tuple(COLS))
        self.assertNotEqual(dirty, clean)

    def test_error_rate_is_reasonable(self):
        d, c = make_table(0, 500)
        m = repair_metrics(d, c, d)
        self.assertTrue(0.05 < m.n_errors / m.n_cells < 0.25)

    def test_good_steps_never_break_cells_in_isolation(self):
        from auditclean_eval import step_effect
        for seed in range(10):
            d, c = make_table(seed)
            for s in GOOD:
                e = step_effect(d, apply_patch(d, dry_run(d, s)), c)
                self.assertEqual(e.broken, 0, (s.id, seed))

    def test_library_labels(self):
        self.assertEqual(len(LIBRARY), len(GOOD) + len(BAD))
        self.assertTrue(all(s.label.startswith("bad:") for s in BAD))


class IntegrityTests(unittest.TestCase):
    def test_anchor_detects_truncation_and_rewrite(self):
        led = Ledger()
        for i in range(6):
            led.append("llm", "e", {"i": i}, ts="t")
        anchor = led.head
        self.assertEqual(led.verify(anchor), (True, None))
        trunc = Ledger(led.entries[:4])
        self.assertEqual(trunc.verify(), (True, None))        # bare chain cannot see truncation
        self.assertEqual(trunc.verify(anchor), (False, 4))    # anchored chain can

    def test_cluster_bootstrap(self):
        clusters = [(1, 0)] * 20
        lo, hi = cluster_bootstrap_ci(clusters, lambda t: t[0] / (t[0] + t[1]), n_boot=100)
        self.assertEqual((lo, hi), (1.0, 1.0))


if __name__ == "__main__":
    unittest.main()
