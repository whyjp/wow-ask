"""도구 응답 확장(m1 진단 B 유형) 결정적 시험. 합성 소형 DB, 네트워크 없음, LLM 없음."""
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
sys.path.insert(0, str(HERE.parent / "wowf_db"))

import wask.local_mcp as LM  # noqa: E402

SCHEMA = """
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT); INSERT INTO meta VALUES('source_sha','abcdef0');
CREATE TABLE npcs(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, subname_ko TEXT, subname_en TEXT, level_min INTEGER,
  level_max INTEGER, rank INTEGER, zone_id INTEGER, ui_map_id INTEGER, friendly_to TEXT, npc_flags INTEGER, quest_starts TEXT,
  quest_ends TEXT, origin TEXT, layers TEXT, ko_source TEXT);
CREATE TABLE objects(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT);
CREATE TABLE items(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, quality INTEGER, item_level INTEGER, required_level INTEGER,
  class_id INTEGER, subclass_id INTEGER, npc_drops TEXT, object_drops TEXT, item_drops TEXT, vendors TEXT, quest_rewards TEXT, buy_price INTEGER,
  inventory_type INTEGER, min_faction_id INTEGER, min_reputation INTEGER, allowable_class INTEGER, stats TEXT, weapon_dps REAL);
CREATE TABLE locations(kind TEXT, id INTEGER, role TEXT, area_id INTEGER, ui_map_id INTEGER, x REAL, y REAL, zone_name_ko TEXT,
  status TEXT, origin TEXT);
CREATE TABLE areas(kind TEXT, id INTEGER, name_ko TEXT, name_en TEXT, parent_id INTEGER);
CREATE TABLE fdb_vendor_items(item_id INTEGER, npc_id INTEGER, price INTEGER, stack INTEGER, requirements TEXT, in_local INTEGER);
CREATE TABLE factions(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, side TEXT, parent_id INTEGER, reputation_index INTEGER);
CREATE TABLE ui_map_bounds(ui_map_id INTEGER PRIMARY KEY, continent_id INTEGER, x0 REAL, x1 REAL, y0 REAL, y1 REAL,
  map_type INTEGER);
INSERT INTO ui_map_bounds VALUES(1427, 0, -7400, -6300, -2700, -900, 3), (1428, 0, -8300, -7100, -3900, -800, 3),
  (1415, 0, -16000, 7000, -6000, 5000, 2), (1411, 1, 0, 100, 0, 100, 3);
INSERT INTO areas VALUES('uimap', 1427, '이글거리는 협곡', 'Searing Gorge', NULL), ('uimap', 1428, '불타는 평원', 'Burning Steppes', NULL);
INSERT INTO objects VALUES(2040, '미스릴 광맥', 'Mithril Deposit');
INSERT INTO npcs(id, name_ko, name_en, friendly_to, npc_flags) VALUES(500, '병참장교', 'Quartermaster', 'A', 4);
INSERT INTO factions VALUES(730, '스톰파이크 경비대', 'Stormpike Guard', 'Alliance', NULL, 1), (731, '빈 진영', 'Empty', NULL, NULL, 2),
  (732, '큰 진영', 'Big', NULL, NULL, 3);
INSERT INTO items(id, name_ko, name_en, quality, required_level, vendors, buy_price, inventory_type, min_faction_id, min_reputation)
  VALUES(10, '반지', 'Ring', 3, 60, '[500]', 120000, 11, 730, 7), (11, '물', 'Water', 1, 0, NULL, 25, 0, NULL, NULL),
        (12, '빵', 'Bread', 1, 5, '[501, 500]', 50, 0, NULL, NULL);
INSERT INTO fdb_vendor_items VALUES(11, 500, 20, 5, NULL, 1), (12, 500, NULL, NULL, '["Requires Level 5"]', 1);
CREATE TABLE quests(id INTEGER PRIMARY KEY, zone_id INTEGER, race_mask INTEGER);
CREATE TABLE dungeons(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, instance_kind TEXT, faction TEXT, level_min INTEGER,
  level_max INTEGER, entry_level INTEGER, max_players INTEGER, encounters TEXT);
CREATE TABLE dungeon_entrances(id INTEGER PRIMARY KEY, dungeon_id INTEGER, ui_map_name_ko TEXT, ui_map_name_en TEXT);
INSERT INTO dungeons VALUES(1, '낮은 던전', 'Low', 'dungeon', 'both', 15, 24, 10, 10, '[{"id": 1}]'),
  (2, '중간 던전', 'Mid', 'dungeon', 'both', 40, 47, NULL, 5, '[]'), (3, '높은 던전', 'High', 'dungeon', 'both', 55, 60, 48, 5, NULL),
  (4, '레이드', 'Raid', 'raid', 'both', 60, 60, NULL, 40, '[{"id": 2}, {"id": 3}]'), (5, '호드 던전', 'Horde', 'dungeon', 'Horde', 13, 18, 10, 10, NULL),
  (6, '전장', 'BG', 'battleground', 'both', 10, 60, NULL, 40, NULL);
INSERT INTO dungeon_entrances VALUES(1, 3, '불타는 평원', 'Burning Steppes');
INSERT INTO items(id, name_ko, name_en, quality, item_level, required_level, class_id, subclass_id, inventory_type, allowable_class, stats,
  weapon_dps, npc_drops, quest_rewards, vendors) VALUES
  (100, '판금 손목 갑', 'Plate Wrist A', 3, 63, 58, 4, 4, 9, -1, '{"Armor": 300, "Strength": 10}', NULL, '[700]', NULL, NULL),
  (101, '판금 손목 을', 'Plate Wrist B', 3, 66, 60, 4, 4, 9, NULL, '{"Armor": 320, "Strength": 15}', NULL, NULL, '[9]', NULL),
  (102, '천 손목', 'Cloth Wrist', 2, 60, 57, 4, 1, 9, NULL, '{"Armor": 30, "Intellect": 9}', NULL, '[700]', NULL, NULL),
  (103, '획득처 없는 판금', 'No Source', 4, 70, 60, 4, 4, 9, NULL, '{"Armor": 400, "Strength": 30}', NULL, NULL, NULL, NULL),
  (104, '성기사 전용', 'Paladin Only', 3, 65, 59, 4, 4, 9, 2, '{"Armor": 310, "Strength": 20}', NULL, '[700]', NULL, NULL),
  (105, '빠른 도끼', 'Fast Axe', 3, 30, 27, 2, 1, 17, NULL, '{"Strength": 5}', 25.5, NULL, NULL, '[600]'),
  (106, '느린 도끼', 'Slow Axe', 3, 32, 28, 2, 1, 17, NULL, '{"Strength": 9}', 20.0, '[700]', NULL, NULL),
  (107, '호드 상인 손목', 'Horde Wrist', 3, 50, 58, 4, 4, 9, NULL, '{"Armor": 200}', NULL, NULL, NULL, '[800]');
INSERT INTO npcs(id, name_ko, name_en, friendly_to, npc_flags) VALUES(800, '호드 상인', 'Horde Vendor', 'H', 4);
INSERT INTO npcs(id, name_ko, name_en, level_min, level_max, rank, friendly_to) VALUES(700, '정예 트롤', 'Elite Troll', 48, 50, 1, NULL),
  (701, '희귀 정예', 'Rare Elite', 52, 52, 2, NULL), (702, '아군 경비병', 'Guard', 55, 55, 1, 'H'), (703, '보통 몹', 'Mob', 45, 46, 0, NULL),
  (704, '보스 몹', 'Boss', 9999, 9999, 3, NULL), (705, '다른 지역 정예', 'Elsewhere', 30, 30, 1, NULL);
INSERT INTO areas VALUES('area', 47, '동부 내륙지', 'The Hinterlands', NULL), ('area', 354, '진타알로', 'Jintha''Alor', 47),
  ('area', 10, '그늘숲', 'Duskwood', NULL);
INSERT INTO areas VALUES('uimap', 1417, '아라시 고원', 'Arathi Highlands', NULL), ('uimap', 1445, '먼지진흙 습지대', 'Dustwallow Marsh', NULL);
"""


def make_db(path: Path) -> None:
    con = sqlite3.connect(path)
    con.executescript(SCHEMA)
    rows = [("object", 2040, "spawn", 1417, 10 + i * 0.1, 20.0, "ok") for i in range(30)]      # 앞쪽 30개는 한 지도
    rows += [("object", 2040, "spawn", 1445, 38.84 + i, 67.61, "ok") for i in range(6)]          # 뒤쪽 6개가 다른 지도
    con.executemany("INSERT INTO locations(kind, id, role, ui_map_id, x, y, status) VALUES (?,?,?,?,?,?,?)", rows)
    con.executemany("INSERT INTO items(id, name_ko, name_en, quality, min_faction_id, min_reputation) VALUES (?,?,?,1,732,?)",
                    [(2000 + i, f"우호 보상 {i}", f"Honored {i}", 5) for i in range(45)]
                    + [(3000 + i, f"확고 보상 {i}", f"Exalted {i}", 7) for i in range(3)])
    con.executemany("INSERT INTO locations(kind, id, role, area_id, ui_map_id, x, y, status) VALUES ('npc',?,'spawn',?,1425,1,1,'ok')",
                    [(700, 47), (700, 47), (701, 47), (702, 47), (703, 47), (704, 47), (705, 10)])
    con.commit()
    con.close()


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="wowf_to_"))
        cls.db = cls.dir / "a.sqlite"
        make_db(cls.db)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def call(self, name, args, **kw):
        r = LM.LocalServer(self.db, **kw).handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                                  "params": {"name": name, "arguments": args}})["result"]
        t = r["content"][0]["text"]
        return r["isError"], (t if r["isError"] else json.loads(t))


class Locations(Base):
    def test_summary_keeps_every_map(self):
        err, d = self.call("local_get", {"kind": "object", "id": 2040})
        self.assertFalse(err)
        data = d["data"]
        self.assertEqual(data["locations_total"], 36)
        self.assertEqual(len(data["locations"]), LM.MAX_LOCS)
        self.assertIn(1445, {p["ui_map_id"] for p in data["locations"]})       # 앞에서 자르면 빠지던 지도
        by = {m["ui_map_id"]: m for m in data["locations_by_map"]}
        self.assertEqual((by[1417]["count"], by[1445]["count"]), (30, 6))
        self.assertEqual(by[1445]["map_name"], "먼지진흙 습지대")
        self.assertEqual((by[1445]["x"], by[1445]["y"]), (38.84, 67.61))


class Sells(Base):
    def test_npc_sells_union_and_prices(self):
        err, d = self.call("local_npc", {"id": 500})
        self.assertFalse(err)
        self.assertEqual(d["sells_count"], 3)
        by = {x["id"]: x for x in d["sells"]}
        self.assertEqual(by[11]["price_basis"], "observed")                       # 상점 관측가가 클라이언트 값보다 먼저
        self.assertEqual(by[11]["price_text"], LM._money_ko(20))
        self.assertEqual(by[10]["price_basis"], "client")
        self.assertEqual(by[10]["required_reputation"], {"faction": "스톰파이크 경비대", "standing_ko": "확고한 동맹"})
        self.assertEqual(by[12]["requirements"], ["Requires Level 5"])            # QuestieDB와 forever-db 양쪽
        self.assertEqual([x["id"] for x in d["sells"]], [11, 12, 10])            # 요구 레벨 순


    def test_long_sells_list_keeps_high_level_rewards_after_size_fit(self):
        con = sqlite3.connect(self.db)
        try:
            for i in range(300, 340):                                    # 소모품 40개(요구 레벨 0)
                con.execute("INSERT INTO items(id, name_ko, name_en, quality, required_level, vendors, buy_price) VALUES(?, ?, ?, 1, 0, '[500]', 25)",
                            (i, f"소모품{i}", f"Consumable{i}"))
            con.commit()
        finally:
            con.close()
        try:
            err, d = self.call("local_npc", {"id": 500})
            self.assertEqual(d["sells_count"], 43)
            shown = [x["id"] for x in d["sells"]]
            self.assertEqual(shown[0], 10)                                  # 요구 레벨 60 보상이 맨 앞
            self.assertIn("높은 순", d["sells_note"])
            self.assertFalse(any("price_by_standing" in x for x in d["sells"]))   # 긴 목록은 행마다 단계별 표를 안 붙인다
        finally:
            con = sqlite3.connect(self.db)
            con.execute("DELETE FROM items WHERE id >= 300 AND id < 340")
            con.commit()
            con.close()


class Entrance(Base):
    def test_world_coords_projected_to_every_zone(self):
        import wask.routing_geo as G
        srv = LM.LocalServer(self.db)
        row = {"name_ko": "검은바위 나락", "name_en": "Blackrock Depths", "map_name_ko": None, "raid": 0, "level_min": 52,
               "level_max": 60, "max_players": 5, "ui_map_id": None, "x": None, "y": None, "coord_method": None,
               "coord_dist": None, "continent_id": 0, "world_x": -7178.1, "world_y": -928.6, "match_method": "name_en",
               "ui_map_name_ko": None, "ui_map_name_en": None}
        e = srv._entrance(row)
        cands = {c["ui_map_id"]: c for c in e["map_candidates"]}
        self.assertEqual(set(cands), {1427, 1428})                                # 지역 지도만(대륙 지도 1415, 다른 대륙 제외)
        b = (0, -7400, -6300, -2700, -900)
        x, y = G.to_map(b, -7178.1, -928.6)
        self.assertEqual((cands[1427]["x"], cands[1427]["y"]), (round(x, 2), round(y, 2)))
        self.assertEqual(cands[1427]["map_name"], "이글거리는 협곡")
        self.assertTrue(e["approx"])
        self.assertNotIn("questie_disagrees", e)                                  # 후보 둘: 경계 겹침
        e = srv._entrance(dict(row, world_x=-7000.0, world_y=-2000.0))            # 1427 하나에만 들어가는 점
        self.assertEqual([c["ui_map_id"] for c in e["map_candidates"]], [1427])
        self.assertTrue(e["questie_disagrees"])
        e = srv._entrance(dict(row, world_x=0.0, world_y=0.0))                    # 어느 지역에도 안 들어감
        self.assertNotIn("map_candidates", e)
        self.assertIn("월드 좌표만", e["location_note"])


class ListTool(Base):
    def test_appended_at_end_and_short(self):
        names = [t["name"] for t in LM.TOOLS]
        i = names.index("local_list")
        self.assertEqual(names[i - 2:i], ["local_distance", "local_route"])          # 기존 도구 위치 불변
        self.assertEqual(names[i + 1:], ["local_zone_xp", "local_npc_absent", "local_recipe_range",
                                         "local_quest_series", "wowf_io_lookup"])      # 그 뒤에 local_zone_xp, local_npc_absent, local_recipe_range, local_quest_series(docs/14 36절), wowf_io_lookup(37절)만 더해졌다
        self.assertLess(len(LM.TOOLS[i]["description"]), 220)

    def test_dungeons_by_level(self):
        err, d = self.call("local_list", {"kind": "dungeon", "level_min": 44, "level_max": 58}, faction="Alliance")
        self.assertFalse(err)
        self.assertEqual([x["id"] for x in d["dungeons"]], [2, 3])                 # 겹치는 범위만, 전장 제외
        self.assertEqual(d["dungeons"][1]["entrance_map"], "불타는 평원")
        err, d = self.call("local_list", {"kind": "dungeon"}, level=16, faction="Alliance")
        self.assertEqual([x["id"] for x in d["dungeons"]], [1])                    # 레벨 생략: 플레이어 레벨, 호드 던전 제외
        err, d = self.call("local_list", {"kind": "dungeon", "type": "raid"})
        self.assertEqual([(x["id"], x["boss_count"]) for x in d["dungeons"]], [(4, 2)])
        err, msg = self.call("local_list", {"kind": "dungeon", "level_min": 50, "level_max": 40})
        self.assertTrue(err)

    def test_dungeon_list_carries_same_status_text_as_local_dungeon(self):
        """077·024 출처 표기 체크: local_list 도 local_dungeon 처럼 포에버 확인 전이라는 문구를 응답에 싣는다."""
        err, d = self.call("local_list", {"kind": "dungeon", "level_min": 44, "level_max": 58}, faction="Alliance")
        self.assertEqual((d["status"], d["status_note"]), (LM.OM_STATUS, LM.OM_NOTE))
        self.assertIn("포에버 클라이언트 확인 전", d["status_note"])

    def test_gear_rows_have_one_line_source_summary(self):
        err, d = self.call("local_list", {"kind": "gear", "slot": "손목", "armor": "plate", "level_min": 55, "level_max": 60},
                           klass="WARRIOR")
        lines = {x["id"]: x["source_line"] for x in d["items"]}
        self.assertTrue(all(lines.values()))
        self.assertIn("몹 드롭", lines[100])
        self.assertTrue(all(x["source_line"].count(" / ") + 1 == len(x["sources"]) for x in d["items"]))
        import wask.local_mcp as M
        self.assertEqual(M._gear_source_line(["drop"], [{"name_ko": "늑대"}], 1), "몹 드롭(늑대)")           # 한 마리면 '등' 없음
        self.assertEqual(M._gear_source_line(["drop"], [{"name_ko": "늑대"}, {"name_ko": "곰"}], 3), "몹 드롭(늑대, 곰 등)")
        self.assertEqual(M._gear_source_line(["drop"], [{"name_ko": "늑대"}, {"name_ko": "곰"}], 2), "몹 드롭(늑대, 곰)")   # 획득처 종류마다 한 항목

    def test_gear_filters_and_sources(self):
        err, d = self.call("local_list", {"kind": "gear", "slot": "손목", "armor": "plate", "level_min": 55, "level_max": 60},
                           klass="WARRIOR")
        self.assertFalse(err)
        self.assertEqual([x["id"] for x in d["items"]], [101, 100, 107])            # 아이템 레벨 순, 천·획득처 없음·성기사 전용 제외
        self.assertEqual((d["excluded_no_source"], d["excluded_class"]), (1, 1))
        self.assertEqual(d["items"][1]["drop_from"][0]["id"], 700)
        args = {"kind": "gear", "slot": "손목", "armor": "plate", "level_min": 55, "level_max": 60}
        err, d = self.call("local_list", args, faction="Alliance")
        self.assertNotIn(107, [x["id"] for x in d["items"]])                         # 판매 NPC 가 모두 반대 진영
        self.assertEqual(d["excluded_faction"], 1)
        err, d = self.call("local_list", args, faction="Horde")
        self.assertIn(107, [x["id"] for x in d["items"]])
        err, d = self.call("local_list", {"kind": "gear", "slot": "손목"})
        self.assertEqual(d["filters"]["required_level"], [0, 100])                   # 레벨을 모르면 전체(0건으로 오독 방지)
        err, d = self.call("local_list", {"kind": "gear", "slot": "손목", "level_min": 55}, level=42)
        self.assertEqual(d["filters"]["required_level"], [55, 100])
        self.assertEqual(d["items"][0]["sources"], ["quest"])
        err, d = self.call("local_list", {"kind": "gear", "slot": "손목", "stat": "힘", "level_min": 55, "level_max": 60},
                           klass="PALADIN")
        self.assertEqual([x["id"] for x in d["items"]], [104, 101, 100])           # 힘 높은 순, 성기사는 104 포함
        err, d = self.call("local_list", {"kind": "gear", "slot": "양손", "level_min": 24, "level_max": 30})
        self.assertEqual([x["id"] for x in d["items"]], [105, 106])                 # 무기는 DPS 순
        self.assertEqual(d["items"][0]["sources"], ["vendor"])
        for bad in ({"slot": "꼬리"}, {"stat": "행운"}, {"armor": "wood"}, {"armor": ["plate"]}, {"armor": {"a": 1}},
                    {"slot": ["손목"]}, {"stat": 3}):
            err, msg = self.call("local_list", dict({"kind": "gear"}, **bad))
            self.assertTrue(err, bad)
            self.assertNotIn("내부 오류", msg, bad)                                  # 일반 예외 방어가 아니라 인자 검증으로 거절

    def test_elites_zone_level(self):
        err, d = self.call("local_list", {"kind": "elites", "zone": "진타알로"}, faction="Horde")
        self.assertFalse(err)
        self.assertEqual(d["zone"]["id"], 47)                                        # 하위 지역은 존으로 올려 본다
        self.assertEqual(d["asked_subzone"]["id"], 354)
        self.assertEqual([x["id"] for x in d["elites"]], [701, 700, 704])           # 보통 몹·아군·다른 지역 제외, ?? 레벨은 끝
        self.assertEqual(d["elites"][1]["spawns"], 2)
        self.assertEqual(d["elites"][2]["level"], "??")
        self.assertEqual(d["level_span"], [48, 52])
        self.assertEqual(d["friendly_excluded"], 1)
        self.assertIn("하위 지역", d["note"])


class FactionRewards(Base):
    def test_reverse_index(self):
        err, d = self.call("local_faction", {"id": 730})
        self.assertFalse(err)
        self.assertEqual(d["reward_items_count"], 1)
        self.assertEqual(d["reward_items"][0]["id"], 10)
        self.assertEqual((d["reward_items"][0]["standing_ko"], d["reward_items"][0]["slot_ko"]), ("확고한 동맹", "손가락"))
        err, d = self.call("local_faction", {"id": 731})
        self.assertNotIn("reward_items", d)

    def test_high_standing_kept_under_cap(self):
        err, d = self.call("local_faction", {"id": 732})                          # 우호 45개 + 확고한 동맹 3개(상한 40)
        self.assertEqual(d["reward_items_count"], 48)
        self.assertEqual(d["reward_items_by_standing"], {"확고한 동맹": 3, "우호적": 45})
        self.assertEqual([x["standing_ko"] for x in d["reward_items"][:3]], ["확고한 동맹"] * 3)
        self.assertEqual(len(d["reward_items"]), 40)
        self.assertTrue(d["reward_items_truncated"])


if __name__ == "__main__":
    unittest.main()
