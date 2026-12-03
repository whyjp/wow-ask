"""wowsims/forever(MIT) 아이템 능력치 단계 단위 시험. 작은 합성 db.json/proto 만 쓴다(실제 파일·네트워크 없음)."""
from __future__ import annotations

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
import wowsims as WS  # noqa: E402

PROTO = """syntax = "proto3";
enum Stat {
	// Primary attributes
	StatStrength = 0;
	StatAgility = 1;
	StatStamina = 2;

	StatArmor = 27;
}

enum ItemType {
	ItemTypeUnknown = 0;
}
"""
DB = {"items": [
    {"id": 3041, "name": "Blunderbuss", "quality": 2, "reqLvl": 26, "weaponSpeed": 2.8,
     "scalingOptions": {"0": {"weaponDamageMin": 24, "weaponDamageMax": 46, "unroundedDps": 12.678571, "stats": {"1": 4},
                              "ilvl": 31}}},
    {"id": 720, "name": "Brawler Gloves", "quality": 3, "reqLvl": 23, "setName": "Set X", "randomSuffixOptions": [5],
     "scalingOptions": {"0": {"stats": {"0": 8, "2": 7, "27": 62}, "ilvl": 28}}},
    {"id": 999, "name": "Not Local", "quality": 4, "scalingOptions": {"0": {"ilvl": 60}}}]}
LEFTOVER = {"items": [{"id": 720, "name": "dup", "quality": 0, "scalingOptions": {"0": {"stats": {"0": 1}}}},
                      {"id": 25, "name": "Worn Shortsword", "quality": 1, "reqLvl": 1, "weaponSpeed": 1.9,
                       "scalingOptions": {"0": {"weaponDamageMin": 1, "weaponDamageMax": 3, "ilvl": 2}}}]}


class TestParse(unittest.TestCase):
    def test_stat_enum(self):
        self.assertEqual(WS.parse_stat_enum(PROTO), {0: "Strength", 1: "Agility", 2: "Stamina", 27: "Armor"})
        with self.assertRaises(WS.WowsimsError):
            WS.parse_stat_enum("enum ItemType {\n}\n")

    def test_item_rows(self):
        rows = WS.item_rows(DB, LEFTOVER, WS.parse_stat_enum(PROTO), "wowsims@abc")
        self.assertEqual(json.loads(rows[3041]["stats"]), {"Agility": 4})
        self.assertEqual((rows[3041]["weapon_min_damage"], rows[3041]["weapon_max_damage"], rows[3041]["weapon_dps"],
                          rows[3041]["weapon_speed"]), (24, 46, 12.68, 2.8))
        self.assertEqual(json.loads(rows[720]["stats"]), {"Strength": 8, "Stamina": 7, "Armor": 62})   # db.json 우선
        self.assertEqual((rows[720]["random_suffix"], rows[720]["item_set_name"]), (1, "Set X"))
        self.assertEqual(rows[25]["stats_source"], "wowsims@abc:leftover")
        self.assertIsNone(rows[25]["stats"])

    def test_unknown_stat_fails(self):
        bad = {"items": [{"id": 1, "quality": 1, "scalingOptions": {"0": {"stats": {"77": 3}}}}]}
        with self.assertRaises(WS.WowsimsError):
            WS.item_rows(bad, None, WS.parse_stat_enum(PROTO), "t")


class TestApply(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="wowf_ws_"))
        self.db = self.dir / "local.sqlite"
        con = sqlite3.connect(self.db)
        con.executescript(
            "CREATE TABLE items(id INTEGER PRIMARY KEY, name_en TEXT, quality INTEGER, item_level INTEGER,"
            " required_level INTEGER);"
            "CREATE TABLE sources(entity_kind TEXT NOT NULL, entity_id INTEGER NOT NULL, source TEXT, sha TEXT,"
            " license TEXT, PRIMARY KEY(entity_kind, entity_id));"
            "INSERT INTO items VALUES(3041, 'Blunderbuss', 2, 31, 26), (720, 'Brawler Gloves', NULL, NULL, 23),"
            " (25, 'Worn Shortsword', NULL, 2, 1), (5, 'No Stats', NULL, NULL, NULL);"
            "INSERT INTO sources VALUES('item', 3041, 'QuestieDB@x + wago:ItemSparse@71139', 'x', 'GPL');")
        con.commit()
        con.close()

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def _apply(self):
        ref = {3041: (2, 31, 26), 720: (3, 28, 22), 7: (1, 1, 1)}     # 720 요구 레벨만 다름, 7 은 wowsims 에 없음
        return WS.apply(self.db, json.dumps(DB), json.dumps(LEFTOVER), PROTO, "abcdef1234567890" * 2 + "abcdef12",
                        log=lambda *a: None, reference=ref)

    def test_apply_and_idempotent(self):
        rep = self._apply()
        self.assertEqual((rep["wowsims_items"], rep["joined"], rep["not_in_local"]), (4, 3, 1))
        self.assertEqual((rep["quality_null_before"], rep["quality_filled"], rep["quality_null_after"]), (3, 2, 1))
        ag = rep["agree"]                                             # ItemSparse 기준과 비교(로컬 열이 아니라)
        self.assertEqual((ag["compared"], ag["quality"], ag["item_level"], ag["required_level"]), (2, 2, 2, 1))
        self.assertEqual(ag["differ"], [{"id": 720, "field": "required_level", "itemsparse": 22, "wowsims": 23}])
        self.assertEqual(WS.apply(self.db, json.dumps(DB), None, PROTO, "f" * 40, log=lambda *a: None)["agree"]["compared"], 0)
        rep2 = self._apply()                                          # 다시 적용해도 같은 결과(열을 비우고 채움)
        self.assertEqual(rep2["with_stats"], rep["with_stats"])
        con = sqlite3.connect(self.db)
        try:
            self.assertEqual(con.execute("SELECT quality, item_level, stats FROM items WHERE id=720").fetchone(),
                             (3, 28, json.dumps({"Armor": 62, "Stamina": 7, "Strength": 8}, sort_keys=True)))
            self.assertEqual(con.execute("SELECT weapon_max_damage, random_suffix FROM items WHERE id=3041").fetchone(),
                             (46.0, None))
            self.assertIsNone(con.execute("SELECT stats_source FROM items WHERE id=5").fetchone()[0])
            src = con.execute("SELECT source FROM sources WHERE entity_id=3041").fetchone()[0]
            self.assertEqual(src.count("wowsims@abcdef1"), 1)            # 두 번 적용해도 출처는 한 번
            self.assertIn("wowsims@abcdef1", con.execute("SELECT source FROM sources WHERE entity_id=25").fetchone()[0])
            self.assertEqual(con.execute("SELECT value FROM meta WHERE key='wowsims_sha'").fetchone()[0][:7], "abcdef1")
        finally:
            con.close()


class TestBuildWiring(unittest.TestCase):
    def test_skip_without_lock_or_cache(self):
        d = Path(tempfile.mkdtemp(prefix="wowf_ws_b_"))
        try:
            self.assertIn("skipped", B.apply_wowsims({"sources": []}, d, d / "x.sqlite", log=lambda *a: None))
            lock = {"sources": [{"repo": WS.WS_REPO, "sha": "f" * 40, "files": [{"path": p} for p in WS.WS_FILES]}]}
            self.assertIn("skipped", B.apply_wowsims(lock, d, d / "x.sqlite", log=lambda *a: None))
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_pin_uses_ws_pin(self):
        d = Path(tempfile.mkdtemp(prefix="wowf_ws_pin_"))
        try:
            p = d / "lock.json"
            lock = {"schema": 1, "sources": [{"repo": "Questie/QuestieDB"}, {"repo": "Questie/Questie"}]}
            B.write_json(p, lock)
            seen = []
            orig = B.resolve_source
            B.resolve_source = lambda repo, ref, files, role, log=print: seen.append((repo, ref, tuple(files))) or {
                "repo": repo, "ref": ref, "sha": ref, "files": [{"path": f, "blob_sha": "0" * 40, "size": 1} for f in files]}
            try:
                src = B.pin_wowsims(lock, p, log=lambda *a: None)
            finally:
                B.resolve_source = orig
            self.assertEqual(seen, [(WS.WS_REPO, WS.WS_PIN, tuple(WS.WS_FILES))])
            self.assertEqual(B.load_lock(p)["sources"][-1]["repo"], WS.WS_REPO)
            self.assertEqual(B.load_lock(p)["sources"][0]["repo"], "Questie/QuestieDB")   # 인덱스 규약 유지
            self.assertEqual(src["sha"], WS.WS_PIN)
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_real_lock_pins_files(self):
        ws = B.wowsims_source(B.load_lock())
        self.assertIsNotNone(ws)
        self.assertEqual(ws["sha"], WS.WS_PIN)
        self.assertEqual([f["path"] for f in ws["files"]], WS.WS_FILES)


if __name__ == "__main__":
    unittest.main()
