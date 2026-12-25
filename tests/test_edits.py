import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "libs"))

from auditclean_core import Frame, Patch, apply_patch, diff  # noqa: E402
from auditclean_guard.edits import Evidence, edit_op, group_edits  # noqa: E402

COLS = ["City", "State", "Abv"]
DIRTY = Frame.from_rows(COLS, [["Dothan", "AL", "0.05"]] * 4 + [["Dothxn", "AL", "0.05%"], ["Macon", "GA", ""], ["Macon", "ga", "0.07"]])


def edited(changes):
    rows = [list(r) for r in DIRTY.rows]
    for r, c, v in changes:
        rows[r][c] = v
    return Frame.from_rows(COLS, rows)


class EditTests(unittest.TestCase):
    def test_operations(self):
        self.assertEqual(edit_op("a  b", "a b"), ("space",))
        self.assertEqual(edit_op("al", "AL"), ("case",))
        self.assertEqual(edit_op("0.05%", "0.05"), ("affix", "drop_suffix", "%"))
        self.assertEqual(edit_op("", "0.05"), ("fill",))
        self.assertEqual(edit_op("0.05", ""), ("blank",))
        self.assertEqual(edit_op("Dothxn", "Dothan"), ("value", "Dothxn", "Dothan"))

    def test_typo_fix_with_evidence_is_supported(self):
        (g,) = group_edits(DIRTY, edited([(4, 0, "Dothan")]))
        self.assertTrue(g.supported)

    def test_invented_values_and_blanks_are_never_supported(self):
        for change in ((5, 2, "0.05"), (0, 2, "")):
            (g,) = group_edits(DIRTY, edited([change]))
            self.assertFalse(g.supported)

    def test_unseen_value_is_unsupported(self):
        (g,) = group_edits(DIRTY, edited([(0, 0, "12/1 Dothan")]))
        self.assertFalse(g.supported)

    def test_groups_partition_the_diff_and_undo_exactly(self):
        prop = edited([(4, 0, "Dothan"), (4, 2, "0.05"), (6, 1, "GA"), (5, 2, "0.09")])
        groups = group_edits(DIRTY, prop)
        cells = [c for g in groups for c in g.changes]
        self.assertEqual(sorted((c.row, c.col) for c in cells), sorted((c.row, c.col) for c in diff(DIRTY, prop).changes))
        self.assertEqual(len({(c.row, c.col) for c in cells}), len(cells))
        for i, g in enumerate(groups):  # undo one group and keep the others
            rest = Patch(tuple(c for h in groups[:i] + groups[i + 1:] for c in h.changes))
            self.assertEqual(apply_patch(prop, g.patch.inverse()).digest(), apply_patch(DIRTY, rest).digest())

    def test_context_needs_enough_other_rows(self):
        ev = Evidence(DIRTY)
        self.assertTrue(ev.context(4, 0, "Dothan"))   # four other AL rows say Dothan
        self.assertFalse(ev.context(6, 1, "GA"))      # only one other Macon row


if __name__ == "__main__":
    unittest.main()
