"""consistency.py 분류 규칙 시험(합성 점)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import consistency as C  # noqa: E402


class TestClassify(unittest.TestCase):
    def test_fdb_points(self):
        self.assertEqual(C.fdb_points({"1453": [764, 637, 766, 604, 5]}), {1453: [(76.4, 63.7), (76.6, 60.4)]})

    def test_agree_and_subset(self):
        o = {1: [(10.0, 10.0)]}
        self.assertEqual(C.classify_location(o, {1: [(10.5, 10.0)]}), "agree")
        self.assertEqual(C.classify_location(o, {1: [(10.0, 10.0), (50.0, 50.0)]}), "ours_subset")
        self.assertEqual(C.classify_location({1: [(10.0, 10.0), (50.0, 50.0)]}, {1: [(10.0, 10.0)]}), "theirs_subset")

    def test_disjoint_and_map(self):
        self.assertEqual(C.classify_location({1: [(10.0, 10.0)]}, {1: [(40.0, 40.0)]}), "disjoint")
        self.assertEqual(C.classify_location({1: [(10.0, 10.0)]}, {2: [(10.0, 10.0)]}), "map_disjoint")

    def test_1721_fdb_points_are_on_our_path(self):
        """1721: forever-db 점 두 개는 우리 정적 spawn 과 멀지만(6~9%) 순찰 경로 꼭짓점이다."""
        path = [(76.42, 63.67), (76.6, 60.44), (75.83, 63.05)]
        r = C.classify_location({1453: [(73.78, 54.65)]}, {1453: [(76.4, 63.7), (76.6, 60.4)]}, {1453: path})
        self.assertEqual(r, "on_our_path")
        self.assertEqual(C.classify_location({1453: [(73.78, 54.65)]}, {1453: [(76.4, 63.7), (76.6, 60.4)]}), "disjoint")


if __name__ == "__main__":
    unittest.main()
