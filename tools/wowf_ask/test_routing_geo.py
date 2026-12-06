"""거리·경로(routing_geo, local_distance, local_route) 결정적 시험. 합성 소형 DB, 네트워크 없음, LLM 없음. docs/29 5절."""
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
import wask.routing_geo as G  # noqa: E402
import travel as TR  # noqa: E402

# 대륙 0: 지도 101(엘윈 숲 크기 3470.8 x 2314.6 야드), 102(서쪽 이웃). 대륙 1: 지도 201. 지도 301 은 경계 없음(던전).
B101 = (0, 0.0, 2314.6, 0.0, 3470.8)          # (대륙, x0, x1, y0, y1)
B102 = (0, 0.0, 2314.6, -3470.8, 0.0)
B201 = (1, 0.0, 2000.0, 0.0, 3000.0)

SCHEMA = """
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT); INSERT INTO meta VALUES('source_sha','abcdef0');
CREATE TABLE npcs(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, subname_ko TEXT, subname_en TEXT, friendly_to TEXT,
  npc_flags INTEGER);
CREATE TABLE objects(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT);
CREATE TABLE quests(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, starters TEXT, race_mask INTEGER);
CREATE TABLE locations(kind TEXT, id INTEGER, role TEXT, area_id INTEGER, ui_map_id INTEGER, x REAL, y REAL, zone_name_ko TEXT,
  status TEXT, origin TEXT);
CREATE TABLE areas(kind TEXT, id INTEGER, name_ko TEXT, name_en TEXT, parent_id INTEGER);
CREATE TABLE spells(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT);
CREATE TABLE abilities(id INTEGER PRIMARY KEY, spell_id INTEGER, class_mask INTEGER, race_mask INTEGER);
CREATE TABLE map_pois(ui_map_id INTEGER, kind TEXT, name_en TEXT, name_ko TEXT, x REAL, y REAL);
INSERT INTO npcs VALUES(1, '가', 'A', NULL, NULL, 'AH', 0), (2, '나', 'B', NULL, NULL, 'AH', 0), (3, '다', 'C', NULL, NULL, 'AH', 0),
  (4, '여관주인 갑', 'Inn A', '여관주인', 'Innkeeper', 'A', 128), (5, '여관주인 을', 'Inn H', '여관주인', 'Innkeeper', 'H', 128),
  (6, '던전 몹', 'D', NULL, NULL, 'AH', 0);
INSERT INTO locations(kind, id, role, ui_map_id, x, y, status) VALUES('npc', 1, 'spawn', 101, 40, 50, 'ok'),
  ('npc', 2, 'spawn', 101, 50, 50, 'ok'), ('npc', 3, 'spawn', 102, 50, 50, 'ok'), ('npc', 4, 'spawn', 101, 42, 50, 'ok'),
  ('npc', 5, 'spawn', 101, 41, 50, 'ok'), ('npc', 6, 'spawn', 301, 10, 10, 'ok'), ('npc', 3, 'spawn', 201, 10, 10, 'ok');
INSERT INTO quests VALUES(77, '퀘스트', 'Q', '{"npc": [2]}', 0);
INSERT INTO areas VALUES('uimap', 101, '가지역', 'Azone', NULL), ('uimap', 102, '나지역', 'Bzone', NULL), ('uimap', 201, '다대륙지역', 'Czone', NULL),
  ('uimap', 301, '던전', 'Dungeon', NULL),
  ('area', 11, '가지역', 'Azone', 0), ('area', 21, '다대륙지역', 'Czone', 0);
INSERT INTO spells VALUES(3567, '순간이동: 오그리마', 'Teleport: Orgrimmar'), (3565, '순간이동: 다르나서스', 'Teleport: Darnassus'),
  (18960, '순간이동: 달의 숲', 'Teleport: Moonglade');
INSERT INTO abilities VALUES(1, 3567, 128, 178), (2, 3565, 128, 77);           -- 마법사, 호드(178)/얼라이언스(77) 종족 마스크
INSERT INTO map_pois VALUES(101, 'spirit', 'Spirit Healer', '영혼의 치유사', 60, 50);
"""


def make_db(path: Path, link: bool = False) -> None:
    con = sqlite3.connect(path)
    con.executescript(SCHEMA + TR.SCHEMA)
    con.executemany("INSERT INTO ui_map_bounds VALUES (?,?,?,?,?,?,3)", [(101, *B101), (102, *B102), (201, *B201)])
    # 비행 지점: 1(지도 101 x=40 근처, 얼라이언스), 2(지도 102 근처, 얼라이언스), 3(호드 전용, 지도 101)
    w1 = G.to_world(B101, 40, 50)
    w2 = G.to_world(B102, 50, 50)
    con.executemany("INSERT INTO taxi_nodes VALUES (?,?,?,?,?,?,?,?,NULL,NULL,NULL,NULL)", [
        (1, "Node A", "지점 갑", 0, w1[1], w1[2], 0, 1), (2, "Node B", "지점 을", 0, w2[1], w2[2], 0, 1),
        (3, "Node H", "호드 지점", 0, w1[1], w1[2], 1, 0)])
    con.execute("INSERT INTO taxi_paths VALUES (1, 1, 2, 0, 100)")
    if link:
        d0 = G.to_world(B102, 50, 50)
        d1 = G.to_world(B201, 10, 10)
        con.execute("INSERT INTO travel_links(kind, name, faction, from_area, to_area, from_continent, to_continent, seconds, "
                    "wait_period, from_x, from_y, to_x, to_y, source) VALUES ('boat','route 7',NULL,11,21,0,1,60,300,?,?,?,?,'t')",
                    (d0[1], d0[2], d1[1], d1[2]))
    con.execute("INSERT INTO travel_teleports VALUES (1, 3567, 1, ?, ?, 21, 10000, 17031, 't')", G.to_world(B201, 10, 10)[1:])
    con.execute("INSERT INTO travel_teleports VALUES (2, 3565, 1, ?, ?, 21, 10000, 17031, 't')", G.to_world(B201, 14, 10)[1:])
    con.execute("INSERT INTO travel_teleports VALUES (3, 18960, 1, ?, ?, 21, 10000, NULL, 't')", G.to_world(B201, 12, 10)[1:])
    con.commit()
    con.close()


class Geo(unittest.TestCase):
    def test_round_trip(self):
        for x, y in ((0, 0), (12.34, 56.78), (100, 100)):
            c, wx, wy = G.to_world(B101, x, y)
            self.assertEqual(c, 0)
            mx, my = G.to_map(B101, wx, wy)
            self.assertAlmostEqual(mx, x, places=2)
            self.assertAlmostEqual(my, y, places=2)

    def test_known_distances(self):
        a, b = G.to_world(B101, 40, 50), G.to_world(B101, 50, 50)
        self.assertAlmostEqual(G.yards(a, b), 347.08, delta=0.5)         # 10% x 3470.8/100
        c = G.to_world(B102, 50, 50)                                     # 이웃 지도: 월드 좌표로
        self.assertAlmostEqual(G.yards(b, c), 3470.8, delta=0.5)
        self.assertIsNone(G.yards(b, G.to_world(B201, 10, 10)))          # 다른 대륙
        self.assertEqual(G.estimate(700)["walk_minutes"], round(700 / 7.0 / 60, 1))


class Tools(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="wowf_geo_"))
        cls.db, cls.db_link = cls.dir / "a.sqlite", cls.dir / "b.sqlite"
        make_db(cls.db)
        make_db(cls.db_link, link=True)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def call(self, name, args, db=None, **kw):
        r = LM.LocalServer(db or self.db, **kw).handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                                         "params": {"name": name, "arguments": args}})["result"]
        t = r["content"][0]["text"]
        return r["isError"], (t if r["isError"] else json.loads(t))

    def test_distance(self):
        err, d = self.call("local_distance", {"from": {"npc": 1}, "to": {"quest": 77}})
        self.assertFalse(err)
        self.assertTrue(d["same_map"])
        self.assertAlmostEqual(d["yards"], 347.1, delta=0.5)
        self.assertEqual(d["to"]["basis"], "quest_starter_npc")
        self.assertTrue(any("미검증" in a for a in d["assumptions"]))
        err, d = self.call("local_distance", {"from": {"npc": 2}, "to": {"npc": 3}})   # npc 3 은 두 대륙에 위치: 같은 대륙 쪽
        self.assertAlmostEqual(d["yards"], 3470.8, delta=0.5)
        err, d = self.call("local_distance", {"from": {"place": "가지역"}, "to": {"ui_map_id": 201, "x": 5, "y": 5}})
        self.assertIsNone(d["yards"])
        self.assertEqual(d["unknown"], "other_continent")
        err, msg = self.call("local_distance", {"from": {"npc": 6}, "to": {"npc": 1}})     # 던전 안 지도(경계 없음)
        self.assertTrue(err)
        err, msg = self.call("local_distance", {"from": {"ui_map_id": 301, "x": 1, "y": 1}, "to": {"npc": 1}})
        self.assertTrue(err)

    def test_nearest(self):
        err, d = self.call("local_distance", {"from": {"npc": 1}, "nearest": "innkeeper"}, faction="Alliance")
        self.assertEqual([r["npc"] for r in d["results"]], [4])                      # 호드 여관주인(5)은 뺀다
        self.assertAlmostEqual(d["results"][0]["yards"], 69.4, delta=0.5)
        err, d = self.call("local_distance", {"from": {"npc": 1}, "nearest": "spirit"})
        self.assertEqual(d["results"][0]["name"], "영혼의 치유사")

    def test_route_flight_and_faction(self):
        err, d = self.call("local_route", {"from": {"npc": 1}, "to": {"npc": 3}}, faction="Alliance")
        self.assertFalse(err)
        modes = [l["mode"] for l in d["legs"]]
        self.assertIn("flight", modes)
        fl = next(l for l in d["legs"] if l["mode"] == "flight")
        self.assertEqual((fl["from"], fl["to"], fl["seconds"], fl["hops"]), ("지점 갑", "지점 을", 100, 1))
        self.assertLess(d["total_seconds"], 3470.8 / 7.0)                           # 걷기만보다 빠르다
        err, d = self.call("local_route", {"from": {"npc": 1}, "to": {"npc": 3}}, faction="Horde")
        self.assertNotIn("flight", [l["mode"] for l in d["legs"]])                   # 호드: 얼라이언스 지점 못 씀
        err, d = self.call("local_route", {"from": {"npc": 1}, "to": {"npc": 3}, "mount": "100"}, faction="Horde")
        self.assertEqual([l["mode"] for l in d["legs"]], ["mount"])
        self.assertAlmostEqual(d["total_seconds"], G.yards(G.to_world(B101, 40, 50), G.to_world(B102, 50, 50)) / 14.0, delta=1)

    def test_cross_continent(self):
        err, d = self.call("local_route", {"from": {"npc": 1}, "to": {"ui_map_id": 201, "x": 50, "y": 50}}, faction="Alliance")
        self.assertEqual(d["unknown"], "no_cross_continent_link")                     # 노선 없음: 지어내지 않음
        self.assertNotIn("legs", d)
        err, d = self.call("local_route", {"from": {"npc": 1}, "to": {"ui_map_id": 201, "x": 50, "y": 50}}, db=self.db_link,
                           faction="Alliance")
        boat = next(l for l in d["legs"] if l["mode"] == "boat")
        self.assertEqual((boat["ride_seconds"], boat["wait_expected_seconds"], boat["seconds"]), (60, 150, 210))
        self.assertEqual(boat["from"], "가지역 배 타는 곳")
        self.assertTrue(any("주기의 절반" in a for a in d["assumptions"]))

    def test_teleport_mode(self):
        args = {"from": {"npc": 1}, "to": {"ui_map_id": 201, "x": 12, "y": 10}}
        err, d = self.call("local_route", args, faction="Horde")
        self.assertEqual(d["unknown"], "no_cross_continent_link")                     # 기본은 순간이동 안 씀
        err, d = self.call("local_route", dict(args, modes=["walk", "teleport"]), klass="MAGE", faction="Horde")
        self.assertEqual([l["mode"] for l in d["legs"]], ["teleport", "walk"])
        self.assertEqual(d["legs"][0]["seconds"], 10)
        err, d = self.call("local_route", dict(args, modes=["walk", "teleport"]), klass="WARRIOR", faction="Horde")
        self.assertEqual(d["unknown"], "no_cross_continent_link")                     # 전사는 마법사 순간이동 없음

    def test_teleport_faction_filter(self):
        args = {"from": {"npc": 1}, "to": {"ui_map_id": 201, "x": 12, "y": 10}, "modes": ["walk", "teleport"]}
        err, d = self.call("local_route", args, klass="MAGE", faction="Horde")
        self.assertEqual(d["legs"][0]["spell_id"], 3567)
        err, d = self.call("local_route", args, klass="MAGE", faction="Alliance")
        names = [l.get("spell_id") for l in d["legs"] if l["mode"] == "teleport"]
        self.assertEqual(names, [3565])                               # 반대 진영 오그리마 순간이동은 뺀다
        err, d = self.call("local_route", args, klass="MAGE", race="Human")             # 종족만 알아도 거른다
        self.assertEqual([l.get("spell_id") for l in d["legs"] if l["mode"] == "teleport"], [3565])
        err, d = self.call("local_route", dict(args, to={"ui_map_id": 201, "x": 12, "y": 10}), klass="DRUID", faction="Horde")
        self.assertEqual(d["unknown"], "no_cross_continent_link")                     # 직업 근거 없는 달의 숲은 지어내지 않음
        self.assertTrue(any("직업·진영·종족으로 걸렀다" in a for a in d["assumptions"]))
        err, d = self.call("local_route", args, faction="Alliance")                      # 직업 모름: 문구가 사실대로
        self.assertTrue(any("직업은 거르지 않았다" in a for a in d["assumptions"]))
        self.assertFalse(any("직업·진영·종족으로 걸렀다" in a for a in d["assumptions"]))

    def test_bad_arguments_are_tool_errors(self):
        cases = [
            ("local_route", {"from": {"npc": 1}, "to": {"npc": 2}, "mount": "50"}, "mount"),
            ("local_route", {"from": {"npc": 1}, "to": {"npc": 2}, "modes": ["walk", "fly"]}, "fly"),
            ("local_route", {"from": {"npc": 1}, "to": {"npc": 2}, "modes": "walk"}, "modes"),
            ("local_distance", {"from": {"npc": 1}, "nearest": "zzz"}, "nearest"),
            ("local_distance", {"from": {"npc": 1}, "nearest": "innkeeper", "limit": "a"}, "limit"),
            ("local_distance", {"from": {"npc": 1}, "nearest": "innkeeper", "limit": 0}, "limit"),
            ("local_distance", {"from": {"ui_map_id": 101, "x": "a", "y": 5}, "to": {"npc": 1}}, "x"),
            ("local_distance", {"from": {"ui_map_id": 101, "x": 150, "y": 5}, "to": {"npc": 1}}, "0~100"),
            ("local_distance", {"from": {"ui_map_id": 101, "x": 5, "y": -5}, "to": {"npc": 1}}, "0~100"),
            ("local_distance", {"from": {"ui_map_id": 101, "x": 5}, "to": {"npc": 1}}, "y"),
            ("local_distance", {"from": {"ui_map_id": 999999, "x": 5, "y": 5}, "to": {"npc": 1}}, "알 수 없는 지도"),
            ("local_distance", {"from": {"npc": "a"}, "to": {"npc": 1}}, "npc"),
            ("local_distance", {"from": {"place": 3}, "to": {"npc": 1}}, "place"),
        ]
        for name, args, word in cases:
            err, msg = self.call(name, args)
            self.assertTrue(err, (name, args))
            self.assertIn(word, msg, (name, args))
        err, msg = self.call("local_distance", {"from": {"ui_map_id": 301, "x": 1, "y": 1}, "to": {"npc": 1}})
        self.assertTrue(err)                                                          # 지도는 있으나(던전) 경계 없음
        self.assertNotIn("알 수 없는 지도", msg)
        err, d = self.call("local_distance", {"from": {"ui_map_id": 101, "x": 0, "y": 100}, "to": {"npc": 1}})
        self.assertFalse(err)                                                         # 경계값 0, 100 은 허용
        err, d = self.call("local_route", {"from": {"npc": 1}, "to": {"npc": 2}, "mount": None})
        self.assertFalse(err)

    def test_unexpected_exception_keeps_server_alive(self):
        import contextlib
        import io
        from unittest import mock
        srv = LM.LocalServer(self.db)
        msgs = [{"jsonrpc": "2.0", "id": i, "method": "tools/call",
                 "params": {"name": "local_distance", "arguments": {"from": {"npc": 1}, "to": {"npc": 2}}}} for i in (1, 2)]
        inp = io.BytesIO(b"".join(json.dumps(m).encode() + b"\n" for m in msgs))
        out = io.BytesIO()
        with mock.patch.object(LM.LocalServer, "local_distance", side_effect=KeyError("zzz")), \
                contextlib.redirect_stderr(io.StringIO()):
            LM.serve(srv, inp, out)
        resp = [json.loads(l) for l in out.getvalue().splitlines()]
        self.assertEqual([r["id"] for r in resp], [1, 2])                            # 첫 예외 뒤에도 다음 요청에 답한다
        self.assertTrue(all(r["result"]["isError"] for r in resp))
        self.assertIn("KeyError", resp[0]["result"]["content"][0]["text"])

    def test_tools_appended_at_end(self):
        # 도구 목록은 프롬프트 접두에 들어간다: 새 도구는 끝에 붙여 기존 도구 위치(캐시 접두)를 바꾸지 않는다
        names = [t["name"] for t in LM.TOOLS]
        i = names.index("local_distance")                       # 뒤에 더 붙는 도구는 있어도 앞쪽 순서는 그대로
        self.assertEqual(names[i - 3:i + 2], ["local_find_text", "local_catalog", "local_level_route", "local_distance",
                                              "local_route"])

    def test_descriptions_and_size(self):
        desc = {t["name"]: t["description"] for t in LM.TOOLS}
        for n in ("local_distance", "local_route"):
            self.assertLess(len(desc[n]), 220, n)
        err, d = self.call("local_distance", {"from": {"npc": 1}, "nearest": "innkeeper", "limit": 10})
        self.assertLessEqual(len(json.dumps(d, ensure_ascii=False).encode("utf-8")), LM.MAX_TEXT_BYTES)


if __name__ == "__main__":
    unittest.main()
