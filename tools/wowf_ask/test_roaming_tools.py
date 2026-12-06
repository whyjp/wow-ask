"""순찰(로밍) NPC 표기 시험: 퀘스트 시작/종료·NPC 응답에 roaming 경로 요약이 붙고, 로밍이 아닌 응답은 바이트 그대로다. 합성 DB."""
from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
DB_TOOLS = HERE.parent / "wowf_db"
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(DB_TOOLS))

import build as B  # noqa: E402
import wask.local_mcp as LM  # noqa: E402
import test_build as TB  # noqa: E402
import roaming as RM  # noqa: E402
import test_roaming as TR  # noqa: E402
from test_sells_list import TOOLS_SHA256  # noqa: E402

QID, PLAIN_QID, OBJ_QID = 20, 7, 21        # 20: 시작·종료가 순찰 NPC 1721 / 7: 코볼트 소탕(NPC 197, 정적)


def build_db(path: Path, with_roaming_table: bool = True) -> None:
    raw = dict(TR.RAW2)
    raw["data/Forever/foreverQuestDB.lua"] = TB.QUEST_DB.replace(
        "[9] = {\"Bad\"", '[20] = {"Roam Quest",{{1721}},{{1721}},1,2,nil,nil,nil,nil,nil,nil,nil,nil,nil,nil,nil,12},\n[21] = {"Kill Roamer",{{197}},{{197}},1,2,nil,nil,nil,nil,{{{1721}}},nil,nil,nil,nil,nil,nil,12},\n[9] = {"Bad"')
    t = B.transform(raw, log=lambda *a: None)
    if not with_roaming_table:
        t = dict(t, waypoints=[], roaming=[])
    B.write_sqlite(t, {"schema": 5, "source_sha": "abcdef0"}, path)
    con = sqlite3.connect(path)
    if not with_roaming_table:
        con.executescript("DROP TABLE roaming; DROP TABLE waypoints;")
    if with_roaming_table:                      # 지도 경계(이동망 단계가 만드는 표)를 넣고 야드·패턴을 채운다
        con.execute("CREATE TABLE ui_map_bounds(ui_map_id INTEGER PRIMARY KEY, continent_id INTEGER NOT NULL, x0 REAL NOT NULL, "
                    "x1 REAL NOT NULL, y0 REAL NOT NULL, y1 REAL NOT NULL, map_type INTEGER)")
        con.execute("INSERT INTO ui_map_bounds VALUES(1429, 0, 0, 1000, 0, 1000, 3)")
        con.commit()
        RM.apply_yards(path)
        con = sqlite3.connect(path)
    con.execute("CREATE TABLE areas(kind TEXT, id INTEGER, name_ko TEXT, name_en TEXT, parent_id INTEGER, continent_id INTEGER, "
                "exploration_level INTEGER, faction_group_mask INTEGER, flags INTEGER, PRIMARY KEY(kind, id))")
    con.execute("INSERT INTO areas VALUES('area', 12, '엘윈 숲', 'Elwynn Forest', NULL, 0, 1, 0, 0)")
    con.commit()
    con.close()


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="wowf_roam_"))
        cls.db, cls.old = cls.dir / "new.sqlite", cls.dir / "old.sqlite"
        build_db(cls.db)
        build_db(cls.old, with_roaming_table=False)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def raw(self, db, name, args):
        r = LM.LocalServer(db).handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                       "params": {"name": name, "arguments": args}})["result"]
        t = r["content"][0]["text"]
        self.assertFalse(r["isError"], t)
        self.assertLessEqual(len(t.encode("utf-8")), 12 * 1024)
        return t

    def call(self, name, args):
        return json.loads(self.raw(self.db, name, args))


class Roaming(Base):
    def test_tools_definition_unchanged(self):
        h = hashlib.sha256(json.dumps(LM.TOOLS[:-5], ensure_ascii=False, sort_keys=False).encode()).hexdigest()
        self.assertEqual([t["name"] for t in LM.TOOLS[-5:]], ["local_zone_xp", "local_npc_absent", "local_recipe_range",
                                                             "local_quest_series", "wowf_io_lookup"])      # 새 도구는 맨 끝에만 붙는다(docs/28)
        self.assertEqual(h, TOOLS_SHA256)

    def test_npc_roaming_keys_at_end(self):
        d = self.call("local_npc", {"id": 1721})
        keys = list(d)
        self.assertEqual(keys[-3:], ["roaming", "route", "roaming_note"])
        self.assertIs(d["roaming"], True)
        rt = d["route"]
        self.assertEqual((rt["x_range"], rt["y_range"]), ([70.5, 76.6], [54.95, 63.67]))
        self.assertTrue(rt["closed"])
        self.assertTrue(3 <= len(rt["points"]) <= 5)
        self.assertEqual(d["locations"], [{"ui_map_id": 1429, "x": 73.78, "y": 54.65}])      # 정적 좌표는 그대로(덮어쓰기 없음)

    def test_get_npc_has_roaming(self):
        d = self.call("local_get", {"kind": "npc", "id": 1721})
        self.assertTrue(d["data"]["roaming"])

    def test_quest_starter_and_ender_roaming(self):
        d = self.call("local_quest", {"id": QID})
        for k in ("starters", "enders"):
            self.assertEqual(len(d[k]), 1)
            self.assertTrue(d[k][0]["roaming"])
            self.assertEqual(list(d[k][0])[-3:], ["roaming", "route", "roaming_note"])
            self.assertIn("loc", d[k][0])

    def test_non_roaming_responses_byte_identical(self):
        """로밍 표가 있는 DB 와 없는 옛 DB 의 응답이 로밍 아닌 NPC·퀘스트에서 바이트까지 같다(키 순서 불변)."""
        for name, args in (("local_npc", {"id": 197}), ("local_npc", {"id": 240}), ("local_get", {"kind": "npc", "id": 197}),
                           ("local_quest", {"id": PLAIN_QID}), ("local_get", {"kind": "object", "id": 31})):
            self.assertEqual(self.raw(self.db, name, args), self.raw(self.old, name, args), (name, args))

    def test_zone_quests_marks_roaming(self):
        d = self.call("local_zone_quests", {"zone": "Elwynn Forest", "level": 2})
        q = next(x for x in d["key_quests"] if x["id"] == QID)
        self.assertTrue(q.get("ender_same_as_starter") or q["ender"]["roaming"])
        self.assertTrue(q["starter"]["roaming"])
        self.assertNotIn("roaming_note", q["starter"])                                 # 목록에서는 응답 끝에 한 번만
        self.assertEqual(list(d)[-1], "roaming_note")
        self.assertEqual(d["roaming_note"], LM.LocalServer.ROAM_NOTE)
        plain = next((x for x in d["key_quests"] if x["id"] == PLAIN_QID), None)
        if plain:
            self.assertNotIn("roaming", plain.get("starter", {}))

    def test_note_when_static_loc_on_other_map(self):
        other = self.dir / "other.sqlite"
        shutil.copy(self.db, other)
        con = sqlite3.connect(other)
        con.execute("UPDATE locations SET ui_map_id=1426 WHERE kind='npc' AND id=1721 AND role='spawn'")
        con.commit()
        con.close()
        d = json.loads(self.raw(other, "local_npc", {"id": 1721}))
        self.assertEqual(d["roaming_note"], LM.LocalServer.ROAM_NOTE_OTHER_MAP)
        self.assertEqual(self.call("local_npc", {"id": 1721})["roaming_note"], LM.LocalServer.ROAM_NOTE)
        self.assertIn("경로 위 또는 근처", LM.LocalServer.ROAM_NOTE)
        self.assertNotIn("경로 위 한 점", LM.LocalServer.ROAM_NOTE)

    def test_pattern_ko_softens_ambiguous_overlap(self):
        f = LM.LocalServer._pattern_ko
        self.assertIn("대체로 같은 길", f("out_and_back", 0.7, 1200))
        self.assertIn("애매", f("out_and_back", 0.7, 1200))
        self.assertNotIn("대체로", f("out_and_back", 0.95, 1200))
        self.assertIn("직선거리 약 1200야드", f("out_and_back", 0.95, 1200))
        self.assertIn("애매", f("loop", 0.5, 300))
        self.assertNotIn("애매", f("loop", 0.1, 300))
        self.assertIn("직선거리", f("one_way", 0.0, 80))

    def test_route_has_pattern_fields(self):
        rt = self.call("local_npc", {"id": 1721})["route"]
        self.assertEqual(rt["path_kind"], "loop")
        self.assertIn("순환", rt["pattern_ko"])
        self.assertEqual(list(rt)[-4:], ["far_bearing", "far_yards", "length_yards", "legs"])     # 기존 route 키 뒤에만 추가
        self.assertGreater(rt["length_yards"], rt["far_yards"])
        self.assertNotIn("walk_time", json.dumps(rt))                                       # 걷는 속도 자료가 없어 소요 시간 없음

    def test_quest_objective_roaming_npc(self):
        d = self.call("local_quest", {"id": OBJ_QID})
        self.assertEqual(list(d)[-1], "objective_npcs")
        o = d["objective_npcs"][0]
        self.assertEqual((o["id"], o["objective_kind"], o["roaming"]), (1721, "creature", True))
        self.assertIn("path_kind", o["route"])

    def test_quest_without_roaming_objective_has_no_key(self):
        self.assertNotIn("objective_npcs", self.call("local_quest", {"id": PLAIN_QID}))
        self.assertNotIn("objective_npcs", self.call("local_quest", {"id": QID}))             # 시작·종료만 로밍, 목표 NPC 없음

    def test_old_db_objective_compat(self):
        self.assertNotIn("objective_npcs", json.loads(self.raw(self.old, "local_quest", {"id": OBJ_QID})))
        con = sqlite3.connect(self.db)                                                    # 새 DB 에서 패턴 열만 없는 옛 형태
        self.assertTrue(con.execute("SELECT COUNT(*) FROM quest_objective_npcs WHERE quest_id=?", (OBJ_QID,)).fetchone()[0])
        con.close()

    def test_old_db_without_table_no_roaming(self):
        d = json.loads(self.raw(self.old, "local_npc", {"id": 1721}))
        self.assertNotIn("roaming", d)

    def test_pace_npc_not_roaming(self):
        self.assertNotIn("roaming", self.call("local_npc", {"id": 1800}))
        self.assertNotIn("roaming", self.call("local_npc", {"id": 1801}))


if __name__ == "__main__":
    unittest.main()
