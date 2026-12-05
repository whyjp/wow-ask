"""name_coverage.py 시험. 합성 DB만 쓴다."""
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import name_coverage as C  # noqa: E402


def make_db(path: Path) -> None:
    con = sqlite3.connect(path)
    for t in ("quests", "npcs", "objects"):
        con.execute(f"CREATE TABLE {t} (id INTEGER, name_ko TEXT, origin TEXT)")
    for t in ("items", "spells"):
        con.execute(f"CREATE TABLE {t} (id INTEGER, name_ko TEXT)")
    con.executemany("INSERT INTO quests VALUES (?,?,?)",
                    [(1, "침낭", "base"), (2, "A Fur Trade", "delta"), (3, "", "delta"), (4, None, "traces")])
    con.executemany("INSERT INTO npcs VALUES (?,?,?)", [(1, "상인", "base"), (2, "Guard", "base")])
    con.execute("INSERT INTO objects VALUES (1, 'Mailbox', 'base')")
    con.execute("INSERT INTO items VALUES (1, '단검')")
    con.execute("INSERT INTO spells VALUES (1, '화염구')")
    con.commit()
    con.close()


class CoverageTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "t.sqlite"
        make_db(self.db)

    def tearDown(self):
        self.tmp.cleanup()

    def test_has_hangul(self):
        self.assertTrue(C.has_hangul("침낭"))
        self.assertTrue(C.has_hangul("Level 5 침낭"))
        self.assertFalse(C.has_hangul("Bedroll"))
        self.assertFalse(C.has_hangul(""))
        self.assertFalse(C.has_hangul(None))

    def test_measure_counts(self):
        m = C.measure(self.db)
        self.assertEqual((m["quest"]["total"], m["quest"]["ko"], m["quest"]["missing"]), (4, 1, 3))
        self.assertEqual(m["quest"]["pct"], 25.0)
        self.assertEqual(m["quest"]["missing_by_origin"], {"delta": 2, "traces": 1})
        self.assertEqual(m["npc"]["ko"], 1)
        self.assertEqual(m["object"]["ko"], 0)
        self.assertEqual(m["item"]["pct"], 100.0)
        self.assertNotIn("missing_by_origin", m["item"])

    def test_render_shows_change(self):
        before = C.measure(self.db)
        con = sqlite3.connect(self.db)
        con.execute("UPDATE quests SET name_ko='모피 거래' WHERE id=2")
        con.commit()
        con.close()
        text = C.render(C.measure(self.db), before)
        self.assertIn("+1", text)

    def test_empty_table_has_zero_pct(self):
        con = sqlite3.connect(self.db)
        con.execute("DELETE FROM spells")
        con.commit()
        con.close()
        self.assertEqual(C.measure(self.db)["spell"]["pct"], 0.0)

    def test_quest_npc_counts_only_givers_and_enders(self):
        self.assertNotIn("quest_npc", C.measure(self.db))          # starters/enders 열이 없는 DB
        con = sqlite3.connect(self.db)
        con.execute("ALTER TABLE quests ADD COLUMN starters TEXT")
        con.execute("ALTER TABLE quests ADD COLUMN enders TEXT")
        con.execute("INSERT INTO npcs VALUES (3, NULL, 'delta')")
        con.execute("UPDATE quests SET starters='{\"npc\": [1, 3], \"object\": []}', enders='{\"npc\": [3]}' WHERE id=1")
        con.commit()
        con.close()
        e = C.measure(self.db)["quest_npc"]
        self.assertEqual((e["total"], e["ko"], e["missing"], e["missing_ids"]), (2, 1, 1, [3]))

    def test_main_reports_missing_db(self):
        self.assertEqual(C.main(["--db", str(Path(self.tmp.name) / "none.sqlite")]), 2)


if __name__ == "__main__":
    unittest.main()
