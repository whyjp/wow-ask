"""이동망 빌드 단계(build.apply_travel) 배선 시험. 변환 자체는 tools/wowf_ask/test_leveling_route.py 에서 본다."""
from __future__ import annotations

import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import build as B  # noqa: E402
import wago as W  # noqa: E402


class TestApplyTravel(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="wowf_tr_"))
        self.db = self.dir / "local.sqlite"
        sqlite3.connect(self.db).close()

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def csv(self, table, locale, text):
        p = W.cache_path(self.dir, table, locale)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def test_skips(self):
        lock = {"wago": {"build": W.WAGO_BUILD}, "sources": []}
        self.assertIn("skipped", B.apply_travel(lock, self.dir, self.db, log=lambda *a: None))      # CSV 없음
        self.csv("TaxiNodes", "enUS", "ID,Name_lang,ContinentID,Pos_0,Pos_1,MountCreatureID_0,MountCreatureID_1\n"
                                      "2,\"Stormwind, Elwynn\",0,1,2,0,541\n")
        self.csv("TaxiNodes", "koKR", "ID,Name_lang\n2,스톰윈드\n")
        self.csv("TaxiPath", "enUS", "ID,FromTaxiNode,ToTaxiNode,Cost\n")
        self.assertIn("zone_levels", B.apply_travel(lock, self.dir, self.db, log=lambda *a: None)["skipped"])
        con = sqlite3.connect(self.db)
        con.executescript("CREATE TABLE zone_levels(ui_map_id INTEGER, area_id INTEGER, name_en TEXT);"
                          "INSERT INTO zone_levels VALUES(1429, 12, 'Elwynn Forest');"
                          "CREATE TABLE areas(kind TEXT, id INTEGER, parent_id INTEGER);")
        con.commit()
        con.close()
        rep = B.apply_travel(lock, self.dir, self.db, log=lambda *a: None)           # forever-db 없음: 이름 접미사로
        self.assertEqual((rep["nodes"], rep["nodes_zone"]["name_suffix"], rep["fdb"]), (1, 1, False))
        con = sqlite3.connect(self.db)
        try:
            self.assertEqual(con.execute("SELECT name_ko, area_id, match FROM taxi_nodes").fetchone(), ("스톰윈드", 12, "name_suffix"))
            self.assertEqual(con.execute("SELECT COUNT(*) FROM travel_links").fetchone()[0], 0)
        finally:
            con.close()

    def test_bounds(self):
        import travel as TR
        um = [{"ID": "1429", "Type": "3"}, {"ID": "947", "Type": "1"}, {"ID": "301", "Type": "4"}, {"ID": "13", "Type": "2"}]
        assign = [{"UiMapID": "1429", "MapID": "0", "Region_0": "-10000", "Region_1": "-1000", "Region_3": "-7685.4", "Region_4": "2470.8"},
                  {"UiMapID": "1429", "MapID": "0", "Region_0": "0", "Region_1": "0", "Region_3": "10", "Region_4": "10"},   # 작은 할당
                  {"UiMapID": "947", "MapID": "0", "Region_0": "0", "Region_1": "0", "Region_3": "1", "Region_4": "1"},       # 세계 지도
                  {"UiMapID": "301", "MapID": "34", "Region_0": "0", "Region_1": "0", "Region_3": "1", "Region_4": "1"},      # 던전
                  {"UiMapID": "13", "MapID": "0", "Region_0": "5", "Region_1": "5", "Region_3": "5", "Region_4": "9"}]        # 넓이 0
        rows = TR.bounds(assign, um)
        self.assertEqual(rows, [(1429, 0, -10000.0, -7685.4, -1000.0, 2470.8, 3)])

    def test_lock_has_taxi_tables(self):
        files = {(f["table"], f["locale"]) for f in B.load_lock()["wago"]["files"]}
        self.assertLessEqual({("TaxiNodes", "enUS"), ("TaxiNodes", "koKR"), ("TaxiPath", "enUS")}, files)
        self.assertFalse((HERE / "TAXI.lock.json").exists())
        self.assertFalse((HERE / "taxi.py").exists())


if __name__ == "__main__":
    unittest.main()
