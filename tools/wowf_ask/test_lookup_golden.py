"""조회 정답 세트(bench/lookup_golden.json) 시험. 모델 호출 없음. 이 PC 의 local.sqlite 가 없으면 건너뛴다."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "bench"))

import lookup_golden as G  # noqa: E402


class TestGoldenFormat(unittest.TestCase):
    """DB 없이도 도는 형식 시험."""

    def test_items_are_well_formed(self):
        items = G.load_golden()
        self.assertGreaterEqual(len(items), 50)
        ids = [i["id"] for i in items]
        self.assertEqual(len(ids), len(set(ids)), "항목 id 가 겹친다")
        for i in items:
            self.assertTrue(i.get("trap"), f"{i['id']}: 함정 설명(trap)이 없다")
            self.assertTrue(i["tool"].startswith("local_") and hasattr(G.LM.LocalServer, i["tool"]), f"{i['id']}: 없는 도구 {i['tool']}")
            self.assertTrue(i.get("error") or i.get("expect"), f"{i['id']}: 기대가 없다")

    def test_path_and_ops(self):
        body = {"a": [{"b": 1, "c": {"d": "xyz"}}, {"b": 2}], "n": 5, "s": [1, 2, 3]}
        self.assertEqual(G.values(body, "a[].b"), [1, 2])
        self.assertEqual(G.values(body, "a[0].c.d"), ["xyz"])
        self.assertEqual(G.values(body, "a[5].b"), [])
        ok = [["eq", "n", 5], ["has", "a[].b", 2], ["hasall", "a[].b", [1, 2]], ["absent", "a[].b", 9], ["exists", "a"], ["nokey", "z"],
              ["ge", "n", 5], ["le", "n", 5], ["ge", "s", 3], ["len_eq", "a[]", 2], ["contains", "a[0].c.d", "y"], ["sorted", "s[]"],
              ["first_has", "n", [4, 5]]]
        for c in ok:
            self.assertIsNone(G.check(body, c), c)
        bad = [["eq", "n", 6], ["has", "a[].b", 9], ["absent", "a[].b", 1], ["nokey", "n"], ["ge", "n", 6]]
        self.assertTrue(G.check(body, bad[0]) and G.check(body, bad[1]) and G.check(body, bad[2]) and G.check(body, bad[3])
                        and G.check(body, bad[4]))
        msg = G.check(body, ["eq", "n", 6])
        self.assertIn("[eq n 6]", msg)
        self.assertIn("실제 값: [5]", msg)          # 실패 메시지에 실제 값을 담는다


class TestGoldenOnRealDb(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = G.default_db()
        if not cls.db.is_file():
            raise unittest.SkipTest(f"local.sqlite 없음: {cls.db}")

    def test_all_items(self):
        n, fails = G.run_all(self.db)
        self.assertGreaterEqual(n, 50)
        self.assertEqual(fails, [], "조회 정답 세트가 어긋났다. DB 를 다시 빌드했다면 해당 항목의 기대값을 확인하세요:\n" + "\n".join(fails))


if __name__ == "__main__":
    unittest.main()
