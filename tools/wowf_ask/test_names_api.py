"""대시보드 /api/names 와 LocalDb.resolve_names 테스트. 합성 SQLite 만 쓴다(질문 이력이 비어도 ID 를 이름으로 푼다)."""
import json
import sqlite3
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wask.localdb as localdb  # noqa: E402
import test_dashboard as td  # noqa: E402


def make_db(path: Path) -> None:
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT)")
    con.execute("CREATE TABLE quests(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT)")
    con.executemany("INSERT INTO quests VALUES(?,?,?)", [(169, "가스일조그 현상수배", "WANTED: Gath'Ilzogg"),
                                                         (98387, None, "Blackrock Blockade"), (5, None, None)])
    con.execute("CREATE TABLE names_ko(kind TEXT, id INTEGER, name_ko TEXT, name_en TEXT, in_data INTEGER)")
    con.execute("INSERT INTO names_ko VALUES('quest', 98387, '검은바위 봉쇄선(사전)', 'Blackrock Blockade', 1)")
    con.execute("CREATE TABLE quest_titles_ko(quest_id INTEGER PRIMARY KEY, title_ko TEXT, collected_at TEXT)")
    con.execute("INSERT INTO quest_titles_ko VALUES(7, '수집한 제목', 'x')")
    con.execute("INSERT INTO quest_titles_ko VALUES(169, '현상 수배: 가스일조그', 'x')")   # DB 이름과 충돌: 클라이언트 제목이 이긴다
    con.execute("INSERT INTO quests VALUES(7, NULL, 'Collected Quest')")
    con.execute("CREATE TABLE spells(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT)")
    con.execute("INSERT INTO spells VALUES(10, '눈보라', 'Blizzard')")
    con.execute("CREATE TABLE items(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT)")
    con.execute("INSERT INTO items VALUES(2589, '리넨 옷감', 'Linen Cloth')")
    con.execute("CREATE TABLE areas(kind TEXT, id INTEGER, name_ko TEXT, name_en TEXT, PRIMARY KEY(kind, id))")
    con.executemany("INSERT INTO areas VALUES(?,?,?,?)", [("uimap", 1433, "붉은마루 산맥", "Redridge Mountains"),
                                                          ("area", 1433, "엉뚱한 지역", "Wrong Area")])
    con.commit()
    con.close()


class ResolveNamesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import tempfile
        cls.tmp = Path(tempfile.mkdtemp(prefix="wowf_names_"))
        cls.db = cls.tmp / "local.sqlite"
        make_db(cls.db)
        cls.local = localdb.LocalDb.open(cls.db)

    @classmethod
    def tearDownClass(cls):
        import shutil
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_each_kind(self):
        r = self.local.resolve_names({"q": [169], "s": [10], "i": [2589], "m": [1433]})
        self.assertEqual(r["q"]["169"], {"ko": "현상 수배: 가스일조그", "en": "WANTED: Gath'Ilzogg"})   # 클라이언트 API 우선
        self.assertEqual(r["s"]["10"]["ko"], "눈보라")
        self.assertEqual(r["i"]["2589"]["en"], "Linen Cloth")
        self.assertEqual(r["m"]["1433"]["ko"], "붉은마루 산맥")        # kind='uimap' 행만(같은 id 의 area 행은 아님)

    def test_quest_korean_falls_back_to_dictionary_then_collected_titles(self):
        r = self.local.resolve_names({"q": [98387, 7]})
        self.assertEqual(r["q"]["98387"]["ko"], "검은바위 봉쇄선(사전)")
        self.assertEqual(r["q"]["7"], {"ko": "수집한 제목", "en": "Collected Quest"})

    def test_unknown_and_invalid_ids(self):
        r = self.local.resolve_names({"q": [424242, 0, -1, True, "7"], "x": [1]})
        self.assertEqual(r["q"], {})
        self.assertNotIn("x", r)

    def test_missing_table_gives_empty_kind(self):
        con = sqlite3.connect(self.db)
        con.execute("CREATE TABLE IF NOT EXISTS keep(a)")
        con.close()
        import tempfile
        d = Path(tempfile.mkdtemp(prefix="wowf_names2_"))
        try:
            p = d / "bare.sqlite"
            c = sqlite3.connect(p)
            c.execute("CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT)")
            c.commit()
            c.close()
            self.assertEqual(localdb.LocalDb.open(p).resolve_names({"s": [10], "m": [1]}), {"s": {}, "m": {}})
        finally:
            import shutil
            shutil.rmtree(d, ignore_errors=True)

    def test_caps_ids_per_kind(self):
        r = self.local.resolve_names({"i": list(range(1, 300))})
        self.assertLessEqual(len(r["i"]), localdb.LocalDb.NAME_MAX_IDS)


class NamesEndpointTest(unittest.TestCase):
    def setUp(self):
        self.e = td.Env()
        make_db(self.e.tmp / "local.sqlite")
        self.e.svc.local = localdb.LocalDb.open(self.e.tmp / "local.sqlite")

    def tearDown(self):
        self.e.close()

    def get(self, qs):
        r, b = self.e.get("/api/names" + qs)
        return r.status, (json.loads(b.decode("utf-8")) if r.status == 200 else b.decode("utf-8"))

    def test_resolves_without_any_query_history(self):
        self.assertEqual(self.e.get("/api/queries")[1].decode("utf-8").strip() in ("[]", ""), True)
        st, d = self.get("?q=169,98387&s=10&i=2589&m=1433")
        self.assertEqual(st, 200)
        self.assertEqual(d["q"]["169"]["ko"], "현상 수배: 가스일조그")
        self.assertEqual(d["s"]["10"]["ko"], "눈보라")
        self.assertEqual(d["m"]["1433"]["ko"], "붉은마루 산맥")

    def test_headers_and_read_only(self):
        r, _ = self.e.get("/api/names?s=10")
        self.assertEqual(r.getheader("Cache-Control"), "no-store")
        self.assertEqual(r.getheader("X-Content-Type-Options"), "nosniff")
        r2, _ = self.e.get("/api/names?s=10", method="POST")
        self.assertNotEqual(r2.status, 200)

    def test_bad_queries_rejected(self):
        for qs in ("?z=1", "?q=abc", "?q=1;2", "?q=1234567890", "?q=1&q=2", "?q=" + ",".join(str(i) for i in range(1, 102)),
                   "?q=-1", "?q=%EF%BC%91"):
            st, _ = self.get(qs)
            self.assertEqual(st, 400, qs)

    def test_empty_query_and_no_local_db(self):
        st, d = self.get("")
        self.assertEqual((st, d), (200, {}))
        self.e.svc.local = None
        st, d = self.get("?s=10")
        self.assertEqual((st, d), (200, {"s": {}}))

    def test_dashboard_js_uses_the_endpoint_for_memory_tables(self):
        js = (td.ds.STATIC_DIR / "app.js").read_text(encoding="utf-8")
        self.assertIn("/api/names?", js)
        self.assertIn("nameSpan('q', r.questID", js)
        self.assertIn("nameSpan('m', r.mapID", js)


if __name__ == "__main__":
    unittest.main()
