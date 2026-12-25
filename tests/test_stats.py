import unittest

from auditclean_eval import bootstrap_ci, holm_adjust, mcnemar_p, paired_counts


class StatsTests(unittest.TestCase):
    def test_paired_counts(self):
        self.assertEqual(paired_counts([True, True, False, False], [True, False, True, False]), (1, 1))

    def test_mcnemar_exact_known_values(self):
        self.assertAlmostEqual(mcnemar_p(0, 5), 0.0625)
        self.assertAlmostEqual(mcnemar_p(1, 9), 2 * 11 / 1024)
        self.assertEqual(mcnemar_p(3, 3), 1.0)
        self.assertEqual(mcnemar_p(0, 0), 1.0)

    def test_mcnemar_large_n_is_sensible(self):
        self.assertLess(mcnemar_p(100, 300), 1e-10)
        self.assertGreater(mcnemar_p(1000, 1010), 0.5)

    def test_holm(self):
        out = holm_adjust([0.01, 0.04, 0.03])
        for got, want in zip(out, [0.03, 0.06, 0.06]):
            self.assertAlmostEqual(got, want)

    def test_bootstrap(self):
        self.assertEqual(bootstrap_ci([1.0, 1.0, 1.0], n_boot=200), (1.0, 1.0))
        lo, hi = bootstrap_ci([0.1, 0.2, 0.3, 0.4, 0.5], n_boot=2000)
        self.assertTrue(0.1 <= lo < hi <= 0.5)


if __name__ == "__main__":
    unittest.main()
