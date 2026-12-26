import random
import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app/tools'))
from glimmer_cpu import CopyIndex, DraftPolicy, LocalWindow


class CpuControls(unittest.TestCase):
    def test_adaptation_with_and_without_cost_advantage(self):
        p = DraftPolicy(6)
        self.assertEqual(p.next_depth(), 7)
        for _ in range(4):
            p.observe(7, 6, 7, 1, 2)
        self.assertEqual(p.next_depth(), 15)
        self.assertEqual(p.next_depth(3), 3)
        for _ in range(4):
            p.observe(7, 0, 1, 5, 5)
        self.assertEqual([p.next_depth() for _ in range(5)], [0, 0, 0, 0, 7])
        with self.assertRaises(ValueError):
            p.observe(1, 2, 3, 0, 0)

    def test_lookup_matches_original_scan_and_truncation(self):
        rng = random.Random(395)
        idx = CopyIndex()
        for _ in range(100):
            line = [rng.randrange(15000) for _ in range(60)]
            for token in line + line[:19]:
                idx.append(token)
            self.assertEqual(idx.proposal(line[19]), line[20:35])
            for anchor in (line[19], rng.randrange(15000), 200000, -1):
                self.assertEqual(idx.proposal(anchor), idx.proposal(anchor, indexed=False))
            idx.truncate(len(idx.ids)-19)
            for token in line[:19]:
                idx.append(token, tagged=token == line[17])
            self.assertEqual(idx.proposal(line[19]), [])
        idx.truncate(0)
        self.assertEqual(max(idx.head), -1)

    def test_65536_boundary_cancel_and_old_edit(self):
        win = LocalWindow()
        for _ in range(1023):
            win.append(64)
        self.assertEqual(win.append(63)[-1], 65534)
        self.assertEqual(win.append(1), [65535])
        self.assertEqual(win.append(1), [0])
        self.assertTrue(win.truncate(65535))
        self.assertEqual(win.append(3), [65535, 0, 1])
        self.assertFalse(win.truncate(1024))
        self.assertEqual(win.length, 65538)
        self.assertTrue(win.truncate(0))
        self.assertEqual(win.append(2), [0, 1])
