"""forever-db 릴리스 단계(foreverdb.py)와 교차 검증 규칙 시험. 작은 합성 JSON 만 쓴다(실제 릴리스·네트워크 없음)."""
from __future__ import annotations

import copy
import gzip
import hashlib
import json
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import build as B  # noqa: E402
import foreverdb as FDB  # noqa: E402
import overrides as OV  # noqa: E402
import validate as VD  # noqa: E402

DATA = {
    "meta": {"hash": "abc123"},
    "npc": {"10": ["Hogger", None, 11, 11, 1], "20": ["Vendor Bob", "Trade Goods", 30, 30, 0],
            "900": ["New Forever Mob", "Guard", 40, 41, 0]},
    "obj": {"5": ["Chest"], "905": ["Forever Crate"]},
    "item": {"100": ["Thing", 2, 10, 15, 4, 1, 5, 1234, -1, 0, 0, -1, None, None],
             "901": ["Forever Sword", 3, 20, 25, 2, 7, 13, 5678, -1, 0, 0, -1, None, None]},
    "quest": {"7": ["Kobold Camp", 5, 4], "902": ["Forever Quest", 30, 28]},
    "drop": {"100": [[10, 2500], [20, 0], [30, 5]] + [[1000 + k, 10] for k in range(45)]},
    "odrop": {"100": [[5, 9000]]},
    "skin": {"100": [[10, 500]]},
    "gold": {"10": [120, 50, 300, 40]},
    "vend": {"100": [20, 21]},
    "vp": {"20": {"100": [150, 1, None, None]}},
    "vendx": {"21": {"100": {"p": 140, "s": 5, "r": ["Requires Level 4"]}}},
    "spf": {"TaxiNodes": {"1": {"name": "Node A", "map": 0}}, "Portals": {"1": {"name": "Portal", "seconds": 5}},
            "Food": {"1": 117}},
    "taxi": {"2": ["Stormwind", 0, -8832.7, 478.6, 109.6, 1025, 0, 541]},
    "spm": {"c900": {"1429": [500, 250]}, "c10": {"1429": [100, 100]}, "o905": {"1411": [10, 990]}},
    "loc": {"koKR": {"npc": {"10": "호거", "900": "포에버 몹", "20": "Vendor Bob"}, "npcsub": {"900": "경비병"},
                     "obj": {"905": "포에버 상자"}, "item": {"901": "포에버 검"}, "quest": {"902": "Forever Quest", "7": "코볼트 야영지"},
                     "taxi": {"2": "스톰윈드"}}},
    "qwk": {"7": [600, 3]},
}
SCHEMA = """
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT); INSERT INTO meta VALUES('generated_at','b1');
CREATE TABLE npcs(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, subname_ko TEXT, subname_en TEXT, level_min INTEGER,
  level_max INTEGER, rank INTEGER, zone_id INTEGER, ui_map_id INTEGER, friendly_to TEXT, npc_flags INTEGER, quest_starts TEXT,
  quest_ends TEXT, origin TEXT, layers TEXT);
CREATE TABLE objects(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, zone_id INTEGER, ui_map_id INTEGER, quest_starts TEXT,
  quest_ends TEXT, origin TEXT, layers TEXT);
CREATE TABLE items(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, quality INTEGER, icon_file_id INTEGER, item_level INTEGER,
  required_level INTEGER, class_id INTEGER, subclass_id INTEGER, inventory_type INTEGER, buy_price INTEGER, npc_drops TEXT,
  vendors TEXT, origin TEXT, layers TEXT);
CREATE TABLE quests(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, level INTEGER, min_level INTEGER, origin TEXT, layers TEXT);
CREATE TABLE names_ko(kind TEXT NOT NULL, id INTEGER NOT NULL, name_ko TEXT, name_en TEXT, in_data INTEGER, PRIMARY KEY(kind, id));
CREATE TABLE sources(entity_kind TEXT NOT NULL, entity_id INTEGER NOT NULL, source TEXT, sha TEXT, license TEXT,
  PRIMARY KEY(entity_kind, entity_id));
CREATE TABLE locations(kind TEXT, id INTEGER, role TEXT, area_id INTEGER, ui_map_id INTEGER, x REAL, y REAL, zone_name_ko TEXT,
  status TEXT, origin TEXT);
INSERT INTO npcs(id, name_ko, name_en, level_min, level_max, rank, origin) VALUES(10, '호 거', 'Hogger', 11, 12, 1, 'base'),
  (20, NULL, 'Vendor Bob', 30, 30, 0, 'base'), (30, '다른 몹', 'Other', 5, 5, 0, 'base');
INSERT INTO objects(id, name_en, origin) VALUES(5, 'Chest', 'base');
INSERT INTO items(id, name_en, quality, item_level, required_level, class_id, subclass_id, inventory_type, buy_price, npc_drops,
  vendors, origin) VALUES(100, 'Thing', 2, 15, 10, 4, 1, 5, 150, '[10, 20]', '[20, 99]', 'base');
INSERT INTO quests(id, name_ko, name_en, level, min_level, origin) VALUES(7, '코볼트 야영지', 'Kobold Camp', 5, 3, 'base');
INSERT INTO names_ko VALUES('npc', 77777, '어딘가', 'Somewhere', 0);
"""


def make_db(path: Path) -> None:
    con = sqlite3.connect(path)
    con.executescript(SCHEMA)
    con.commit()
    con.close()


class TestBuildRows(unittest.TestCase):
    def test_rows(self):
        local = {"npc_drops": {(100, 10), (100, 20), (100, 30)}, "vendors": {(100, 20)},
                 "ids": {"npc": {10, 20, 30}, "obj": {5}, "item": {100}, "quest": {7}}}
        r = FDB.build_rows(DATA, local)
        drops = {(x[0], x[1]): x for x in r["drop"]}
        npc = json.loads(drops[(100, "npc")][2])
        self.assertEqual(npc[:2], [[10, 2500], [1000, 10]])             # 확률 0(20)은 뺀다, 내림차순
        self.assertEqual(npc[-1], [30, 5])
        self.assertEqual(drops[(100, "npc")][3:], (FDB.DROP_CAP + 1, 47))   # 상위 40 + 우리 npc_drops 에 있는 30(순위 밖)
        self.assertEqual(r["drop_local_pairs"], 2)
        self.assertIn((100, "object"), drops)
        self.assertIn((100, "skin"), drops)
        vend = {(x[0], x[1]): x for x in r["vend"]}
        self.assertEqual(vend[(100, 20)][2:], (150, 1, None, 1))         # vp: [npc][item]
        self.assertEqual(vend[(100, 21)][2:], (140, 5, '["Requires Level 4"]', None))
        self.assertEqual(sorted(x[0] for x in r["travel"]), ["Portals", "TaxiNodes"])   # Food 등은 가져오지 않음
        self.assertEqual(r["taxi"][0][:3], (2, "Stormwind", "스톰윈드"))
        self.assertEqual([x[0] for x in r["new"]["npc"]], [900])
        self.assertEqual(r["new"]["npc"][0][2:], ("포에버 몹", "경비병"))
        self.assertEqual(r["new"]["quest"][0][2], None)                 # 한글이 아닌 koKR 값은 버림
        self.assertNotIn("qwk", json.dumps(r, ensure_ascii=False))     # 주간 소요(qwk)는 안 씀


class TestApply(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="wowf_fdb_"))
        self.db = self.dir / "local.sqlite"
        make_db(self.db)
        self.pin = {"version": "2026.12.03.70", "sha256": "f" * 64}

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def q(self, sql):
        con = sqlite3.connect(self.db)
        try:
            return con.execute(sql).fetchall()
        finally:
            con.close()

    def test_apply_and_reapply(self):
        rep = FDB.apply(self.db, DATA, self.pin, log=lambda *a: None)
        self.assertEqual(rep["new_rows"], {"npc": 1, "obj": 1, "item": 1, "quest": 1})
        rep2 = FDB.apply(self.db, DATA, self.pin, log=lambda *a: None)
        self.assertEqual(rep2["new_rows"], rep["new_rows"])
        self.assertEqual(self.q("SELECT COUNT(*) FROM npcs")[0][0], 4)              # 다시 해도 중복 없음
        self.assertEqual(self.q("SELECT name_en, level_min, origin FROM npcs WHERE id=10")[0], ("Hogger", 11, "base"))   # 안 덮어씀
        self.assertEqual(self.q("SELECT name_ko, subname_ko, level_max FROM npcs WHERE id=900")[0], ("포에버 몹", "경비병", 41))
        self.assertEqual(self.q("SELECT quality, required_level, item_level, class_id, inventory_type, icon_file_id FROM items "
                                "WHERE id=901")[0], (3, 20, 25, 2, 13, 5678))
        self.assertEqual(self.q("SELECT kind, ui_map_id, x, y FROM locations ORDER BY kind")[0], ("npc", 1429, 50.0, 25.0))
        self.assertEqual(len(self.q("SELECT * FROM locations")), 2)               # 우리 행(10)의 spm 은 넣지 않음
        self.assertEqual(self.q("SELECT name_ko FROM names_ko WHERE kind='npc' AND id=77777")[0][0], "어딘가")   # 다른 색인 보존
        self.assertEqual(self.q("SELECT COUNT(*) FROM names_ko WHERE kind='npc' AND id=900")[0][0], 1)
        self.assertEqual(self.q("SELECT source FROM sources WHERE entity_kind='item' AND entity_id=901")[0][0],
                         "foreverdb@2026.12.03.70")
        self.assertEqual(self.q("SELECT avg_copper, kills FROM fdb_npc_gold")[0], (120, 40))
        self.assertEqual(self.q("SELECT value FROM meta WHERE key='foreverdb_version'")[0][0], "2026.12.03.70")

    def test_validate_rules(self):
        FDB.apply(self.db, DATA, self.pin, log=lambda *a: None)
        pol = copy.deepcopy(OV.load_policy())
        for c in pol["cross_checks"]:
            c["min_source_rows"] = 0
        con = sqlite3.connect(self.db)
        try:
            rep, rows = VD.run(VD.Ctx(con, fdb=DATA), pol)
        finally:
            con.close()
        r = {x["rule_id"]: x for x in rep}
        self.assertEqual(r["foreverdb_npc_fields"]["examples"], [{"id": 10, "field": "level_max", "stored": 12, "other": 11}])
        self.assertEqual(r["foreverdb_quest_fields"]["examples"], [{"id": 7, "field": "min_level", "stored": 3, "other": 4}])
        self.assertEqual(r["foreverdb_item_fields"]["disagree"], 0)       # 포에버 전용 행(901)은 비교 대상이 아님
        self.assertEqual(r["foreverdb_npc_name_ko"]["disagree"], 0)       # '호 거' 대 '호거': 띄어쓰기 무시
        self.assertEqual(r["foreverdb_vendor_pairs"]["examples"], [{"id": 100, "field": "vendors", "stored": 99, "other": None}])
        self.assertEqual((r["foreverdb_vendor_price"]["compared"], r["foreverdb_vendor_price"]["disagree"]), (2, 1))
        self.assertTrue(VD.ok_of(rep))


class TestKoreanFill(unittest.TestCase):
    """한국어 보강: 우리 값이 비어 있고 pfQuest·VMaNGOS·cMaNGOS 에 없는 id 만. 덮어쓰지 않고 value_fills 와 ko_source 를 남긴다."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="wowf_fdb_ko_"))
        self.db = self.dir / "local.sqlite"
        con = sqlite3.connect(self.db)
        con.executescript(SCHEMA + "ALTER TABLE quests ADD COLUMN objectives_ko TEXT;"
                          "INSERT INTO npcs(id, name_en, origin) VALUES(250001, 'Delta Mob', 'delta'), (250002, 'Classic Too', 'delta'),"
                          " (250003, 'English Only', 'delta');"
                          "INSERT INTO quests(id, name_en, origin) VALUES(94001, 'Delta Q', 'delta'), (94002, 'Classic Q', 'delta');")
        con.commit()
        con.close()
        self.data = {"src": {"npc": {"10": 116, "250001": 4, "250002": 4 | 64, "250003": 12},
                             "quest": {"94001": 12, "94002": 4 | 16}},
                     "loc": {"koKR": {"npc": {"10": "다른 이름", "250001": "델타 몹", "250002": "클래식 번역", "250003": "English"},
                                      "qtext": {"94001": {"d": "설명", "o": "델타 목표를 해야 합니다."},
                                                "94002": {"o": "클래식 목표"}}}}}
        self.pin = {"version": "v9", "sha256": "0" * 64}

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_fill(self):
        out = FDB.fill_korean(self.db, self.data, self.pin)
        self.assertEqual((out["npc_name_ko"], out["quest_objectives_ko"]), (1, 1))
        con = sqlite3.connect(self.db)
        try:
            got = dict(con.execute("SELECT id, name_ko FROM npcs"))
            self.assertEqual(got[250001], "델타 몹")
            self.assertIsNone(got[250002])                                  # pfQuest 에도 있는 id: 클래식 번역 가능성 → 안 채움
            self.assertIsNone(got[250003])                                  # 한글이 아님
            self.assertEqual(got[10], "호 거")                               # 우리 값은 덮어쓰지 않음
            self.assertEqual(con.execute("SELECT objectives_ko, ko_source FROM quests WHERE id=94001").fetchone(),
                             ('["델타 목표를 해야 합니다."]', "foreverdb@v9"))
            self.assertIsNone(con.execute("SELECT objectives_ko FROM quests WHERE id=94002").fetchone()[0])
            self.assertEqual(con.execute("SELECT COUNT(*), MIN(policy_id) FROM value_fills").fetchone(),
                             (2, "ko_fill_foreverdb_delta_only"))
            self.assertIsNone(con.execute("SELECT COUNT(*) FROM value_overrides").fetchone() if
                              con.execute("SELECT 1 FROM sqlite_master WHERE name='value_overrides'").fetchone() else None)
        finally:
            con.close()
        out2 = FDB.fill_korean(self.db, self.data, self.pin)                # 다시 해도 같은 결과
        self.assertEqual((out2["npc_name_ko"], out2["quest_objectives_ko"]), (1, 1))
        con = sqlite3.connect(self.db)
        try:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM value_fills").fetchone()[0], 2)
            con.execute("UPDATE npcs SET name_ko='클라이언트 이름', ko_source='client-wdb' WHERE id=250001")   # 더 강한 출처
            con.commit()
        finally:
            con.close()
        out3 = FDB.fill_korean(self.db, self.data, self.pin)
        self.assertEqual(out3["npc_name_ko"], 0)                            # 강한 출처 값은 건드리지 않음
        con = sqlite3.connect(self.db)
        try:
            self.assertEqual(con.execute("SELECT name_ko FROM npcs WHERE id=250001").fetchone()[0], "클라이언트 이름")
        finally:
            con.close()

    def test_object_item_names(self):
        con = sqlite3.connect(self.db)
        con.executescript("INSERT INTO objects(id, name_en, origin) VALUES(905000, 'Delta Crate', 'delta'), (905001, 'Classic Box', 'base');"
                          "INSERT INTO items(id, name_en, origin) VALUES(905100, 'Delta Sword', 'delta'), (905101, 'Named', 'base');"
                          "UPDATE items SET name_ko='있는 이름' WHERE id=905101;")
        con.commit()
        con.close()
        data = dict(self.data)
        data["src"] = dict(self.data["src"], obj={"905000": 4, "905001": 4 | 16}, item={"905100": 2 | 4, "905101": 2})
        data["loc"] = {"koKR": dict(self.data["loc"]["koKR"], obj={"905000": "델타 상자", "905001": "클래식 상자"},
                                    item={"905100": "델타 검", "905101": "다른 이름"})}
        out = FDB.fill_korean(self.db, data, self.pin)
        self.assertEqual((out["objects_name_ko"], out["items_name_ko"]), (1, 1))
        con = sqlite3.connect(self.db)
        try:
            got = dict(con.execute("SELECT id, name_ko FROM objects WHERE id >= 905000"))
            self.assertEqual(got, {905000: "델타 상자", 905001: None})              # 클래식 원천에도 있는 id 는 안 채움
            got = dict(con.execute("SELECT id, name_ko FROM items WHERE id >= 905100"))
            self.assertEqual(got, {905100: "델타 검", 905101: "있는 이름"})          # 우리 값은 덮어쓰지 않음
            self.assertEqual(con.execute("SELECT COUNT(*) FROM value_fills WHERE table_name IN ('objects','items')").fetchone()[0], 2)
        finally:
            con.close()
        self.assertEqual(FDB.fill_korean(self.db, data, self.pin)["objects_name_ko"], 1)   # 다시 해도 같음

    def test_policy_rule(self):
        r = next(x for x in OV.load_policy()["rules"] if x["id"] == FDB.KO_POLICY)
        self.assertEqual((r["rule"], r["audit"]), ("fill_only", False))
        self.assertIn("WDB", r["sources_in_priority_order"][0])


class TestFetchAndPin(unittest.TestCase):
    def test_fetch_checks_sha(self):
        d = Path(tempfile.mkdtemp(prefix="wowf_fdb_f_"))
        try:
            blob = gzip.compress(json.dumps(DATA).encode())
            good = {"version": "v1", "sha256": hashlib.sha256(blob).hexdigest()}

            class R:
                def __init__(self, rc=0):
                    self.returncode, self.stdout, self.stderr = rc, b"", b""

            def fake_run(cmd, **kw):
                out = Path(cmd[cmd.index("-D") + 1]) / FDB.FDB_ASSET
                out.write_bytes(blob)
                return R()

            p = FDB.fetch(good, d, run=fake_run, log=lambda *a: None)
            self.assertEqual(FDB.load(p)["meta"]["hash"], "abc123")
            self.assertEqual(FDB.fetch(good, d, run=lambda *a, **k: self.fail("캐시가 있으면 받지 않는다")), p)
            with self.assertRaises(FDB.ForeverDbError):                    # 릴리스가 바뀌면 실패
                FDB.fetch({"version": "v2", "sha256": "0" * 64}, d, run=fake_run, log=lambda *a: None)
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_release_info(self):
        class R:
            def __init__(self, out):
                self.returncode, self.stdout, self.stderr = 0, json.dumps(out).encode(), b""

        def fake_run(cmd, **kw):
            if cmd[:3] == ["gh", "release", "view"]:
                return R({"body": "ForeverDB 2026.12.03.70, built ... Hash 093c0d847abe7feb. See", "targetCommitish": "main",
                          "publishedAt": "x", "assets": [{"name": "forever.json.gz", "size": 5, "digest": "sha256:" + "a" * 64}]})
            return R([{"name": "v2026.12.03.70", "commit": {"sha": "c" * 40}}])

        info = FDB.release_info(run=fake_run)
        self.assertEqual((info["version"], info["commit"], info["sha256"], info["data_hash"]),
                         ("2026.12.03.70", "c" * 40, "a" * 64, "093c0d847abe7feb"))

    def test_real_lock(self):
        lock = B.load_lock()
        pin = lock.get("foreverdb")
        self.assertEqual((pin["repo"], pin["asset"], len(pin["sha256"])), (FDB.FDB_REPO, FDB.FDB_ASSET, 64))
        src = next(s for s in lock["sources"] if s["repo"] == FDB.FDB_REPO)
        self.assertEqual(src["sha"], pin["commit"])
        self.assertEqual([f["path"] for f in src["files"]], FDB.FDB_LICENSE_FILES)
        for name in ("ForeverDB-LICENSE-DATA.txt", "ForeverDB-LICENSE-AllTheThings.txt", "ForeverDB-LICENSE-pfQuest.txt",
                     "ForeverDB-LICENSE-DropTables.txt"):
            self.assertTrue((HERE / "licenses" / name).is_file(), name)

    def test_skip_without_pin(self):
        d = Path(tempfile.mkdtemp(prefix="wowf_fdb_s_"))
        try:
            self.assertIn("skipped", B.apply_foreverdb({"sources": []}, d, d / "x.sqlite", log=lambda *a: None))
            self.assertIn("skipped", B.apply_foreverdb({"foreverdb": {"version": "v", "sha256": "0"}}, d, d / "x.sqlite",
                                                       log=lambda *a: None, network=False))
        finally:
            shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
