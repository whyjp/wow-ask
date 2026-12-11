"""gen_warm_ids.py 시험: 합성 DB 만 쓴다."""
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gen_warm_ids as G  # noqa: E402


def make_db(path: Path, n: int = 50) -> None:
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT)")
    con.execute("INSERT INTO meta VALUES('generated_at','2026-12-11T00:00:00')")
    for t in ("items", "spells", "quests", "objects"):
        con.execute(f"CREATE TABLE {t}(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT)")
    for i in range(1, n + 1):
        con.execute("INSERT INTO items VALUES(?,?,NULL)", (i, None if i % 2 else "채움"))      # 홀수만 빈 칸, 영어 이름 없음
    con.execute("INSERT INTO spells VALUES(7,'',NULL),(8,'주문',NULL)")
    con.execute("INSERT INTO objects VALUES(9,NULL,NULL)")
    con.commit()
    con.close()


class WarmIdsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="warm_ids_"))
        self.db = self.tmp / "local.sqlite"
        make_db(self.db)
        self.out = self.tmp / "WarmIds.lua"

    def test_only_empty_names(self):
        self.assertEqual(G.ensure(self.out, self.db), ["WarmIds.lua"])
        text = self.out.read_text(encoding="utf-8")
        self.assertIn("items = {\n    1,3,5,", text)
        self.assertIn("spells = {\n    7,\n  },", text)
        self.assertIn("quests = {\n  },", text)
        self.assertIn("objects = {\n    9,\n  },", text)
        self.assertNotIn(",2,", text)

    def test_rank_and_real_names_first(self):
        self.assertEqual([G.rank(n) for n in ("Campfire", "Unused Black Pants", "OLDRecruit's Belt", "Blackwing Mace1H[PH]",
                                              "Monster - Torch", "Doodad_Fire01", "<NYI> <TXT> Quest", "", None, "Shiny Green Apple")],
                         [0, 1, 1, 1, 1, 1, 1, 2, 2, 0])
        db2 = self.tmp / "order.sqlite"
        make_db(db2, 0)
        con = sqlite3.connect(db2)
        con.executemany("INSERT INTO objects VALUES(?,NULL,?)", [(1, "Doodad_Fire01"), (2, "Campfire"), (3, None), (4, "Monster - Torch"), (5, "Brazier")])
        con.commit()
        con.close()
        with G.GNI.open_db(db2) as c:
            self.assertEqual(G.collect(c)["objects"], [2, 5, 1, 4, 3, 9])

    def test_idempotent_and_check(self):
        G.ensure(self.out, self.db)
        before = self.out.read_bytes()
        self.assertEqual(G.ensure(self.out, self.db), [])
        self.assertEqual(self.out.read_bytes(), before)
        self.assertEqual(G.ensure(self.out, self.db, check=True), [])
        self.out.write_text("달라진 내용", encoding="utf-8")
        self.assertEqual(G.ensure(self.out, self.db, check=True), ["WarmIds.lua"])
        self.assertEqual(self.out.read_text(encoding="utf-8"), "달라진 내용")

    def test_trial_sample_spreads(self):
        ids = {"items": list(range(1, 101)), "spells": [5, 6]}
        s = G.sample(ids, 10)
        self.assertEqual(len(s["items"]), 10)
        self.assertEqual(s["items"][0], 1)
        self.assertGreater(s["items"][-1], 85)
        self.assertEqual(s["spells"], [5, 6])
        G.ensure(self.out, self.db, trial=5)
        self.assertEqual(self.out.read_text(encoding="utf-8").count("\n    1,"), 1)


if __name__ == "__main__":
    unittest.main()
