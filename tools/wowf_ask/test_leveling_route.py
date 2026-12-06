"""leveling_route(동선 근거)와 tools/wowf_db/travel.py(이동망) 시험. 합성 소형 DB + 실제 DB(있으면, 읽기 전용) 소수 사례."""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import unittest
from pathlib import Path
from urllib.parse import quote

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "wowf_db"))
import wask.leveling_route as R  # noqa: E402
import wask.local_mcp as M  # noqa: E402
import travel as taxi  # noqa: E402

ALL = lambda row: True  # noqa: E731


def synth(with_taxi: bool = False) -> sqlite3.Connection:
    """지역 넷: A(현재, 10~20), B(같은 레벨대, 10~20), H(호드 지역 10~20), X(40~50, 동떨어짐)."""
    con = sqlite3.connect(":memory:")
    con.executescript("""
    CREATE TABLE areas(kind TEXT, id INTEGER, name_ko TEXT, name_en TEXT, parent_id INTEGER, continent_id INTEGER);
    CREATE TABLE zone_levels(ui_map_id INTEGER, area_id INTEGER, name_en TEXT, name_ko TEXT, level_min INTEGER, level_max INTEGER,
      faction TEXT, source TEXT);
    CREATE TABLE quests(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, level INTEGER, min_level INTEGER, race_mask INTEGER,
      class_mask INTEGER, zone_id INTEGER, pre_quest_group TEXT, pre_quest_single TEXT, origin TEXT);
    CREATE TABLE map_pois(ui_map_id INTEGER, kind TEXT, subkind TEXT, faction TEXT, name_en TEXT, target_map_id INTEGER, source TEXT);
    """)
    con.executemany("INSERT INTO areas VALUES (?,?,?,?,?,?)", [
        ("area", 1, "가지역", "Azone", 0, 0), ("area", 11, "가마을", "Atown", 1, 0), ("area", 2, "나지역", "Bzone", 0, 0),
        ("area", 3, "호드지역", "Hzone", 0, 0), ("area", 4, "높은지역", "Xzone", 0, 1), ("uimap", 102, "나지역", "Bzone", None, None)])
    for um, aid, en, ko, lo, hi, f in [(101, 1, "Azone", "가지역", 10, 20, "Alliance"), (102, 2, "Bzone", "나지역", 10, 20, None),
                                       (103, 3, "Hzone", "호드지역", 10, 20, "Horde"), (104, 4, "Xzone", "높은지역", 40, 50, None)]:
        for src in ("openmap@x", "leatrix@y"):
            con.execute("INSERT INTO zone_levels VALUES (?,?,?,?,?,?,?,?)", (um, aid, en, ko, lo, hi, f, src))
    q = [  # id, level, min, zone, group, single
        (1, 14, 10, 11, [], []), (2, 15, 10, 1, [], []),            # A: 완료할 것(하위 지역 11 은 A 로 합친다)
        (3, 18, 14, 1, [], []), (4, 18, 14, 1, [], [3]), (5, 19, 14, 1, [], [4]), (6, 20, 15, 1, [], []),   # A: 높음
        (7, 15, 10, 1, [99], []),                                    # A: 선행(99, 다른 곳) 미완료
        (20, 14, 10, 2, [], []), (21, 15, 10, 2, [], []), (22, 16, 10, 2, [], [21]), (23, 13, 10, 2, [], []),  # B
        (30, 15, 10, 3, [], []), (31, 15, 10, 3, [], []),            # H
        (40, 44, 40, 4, [], [])]                                     # X
    con.executemany("INSERT INTO quests VALUES (?,?,?,?,?,0,0,?,?,?,'base')",
                    [(i, f"퀘{i}", f"Q{i}", lv, ml, z, json.dumps(g), json.dumps(s)) for i, lv, ml, z, g, s in q])
    con.execute("INSERT INTO map_pois VALUES (101,'transport','boat','Alliance','Boat to Bzone',102,'leatrix@y')")
    if with_taxi:
        con.executescript(taxi.SCHEMA)
        con.executemany("INSERT INTO taxi_nodes VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", [
            (1, "Ahill, Azone", None, 0, 0, 0, 0, 1, "Azone", 1, 101, "name_suffix"),
            (2, "Mid, Elsewhere", None, 0, 0, 0, 0, 1, "Elsewhere", None, None, None),
            (3, "Bport, Bzone", None, 0, 0, 0, 0, 1, "Bzone", 2, 102, "name_suffix")])
        con.executemany("INSERT INTO taxi_paths VALUES (?,?,?,?,?)", [(1, 1, 2, 0, 60), (2, 2, 3, 0, 90)])
    return con


class Rules(unittest.TestCase):
    def test_comfortable_bounds(self):
        self.assertTrue(R.comfortable(13, 0, 15))     # 15-4 = 11 이상
        self.assertTrue(R.comfortable(17, 0, 15))     # 15+2
        self.assertFalse(R.comfortable(18, 0, 15))
        self.assertFalse(R.comfortable(10, 0, 15))
        self.assertFalse(R.comfortable(15, 16, 15))   # 최소 레벨 미달
        self.assertFalse(R.comfortable(None, 0, 15))

    def test_reachable_follows_chain_in_same_list(self):
        qs = [{"id": 1, "level": 15, "min_level": 0, "group": [], "single": []},
              {"id": 2, "level": 15, "min_level": 0, "group": [], "single": [1]},
              {"id": 3, "level": 15, "min_level": 0, "group": [9], "single": []}]
        self.assertEqual([q["id"] for q in R.reachable(qs, set(), 15)], [1, 2])

    def test_band(self):
        z = {"level_min": 10, "level_max": 20}
        self.assertEqual(R._band(z, 15), "fits")
        self.assertEqual(R._band(z, 23), "edge_low")
        self.assertEqual(R._band(z, 30), "below")
        self.assertEqual(R._band({"level_min": 18, "level_max": 30}, 16), "edge_high")
        self.assertEqual(R._band({"level_min": 40, "level_max": 50}, 16), "above")


class Plan(unittest.TestCase):
    def test_exhausted_and_return_level(self):
        res = R.plan(synth(), level=15, zone_area_id=11, faction="Alliance", eligible=ALL, done={1, 2})
        cur = res["current_zone"]
        self.assertEqual(cur["name_en"], "Azone")         # 하위 지역 11 → 상위 지역 A
        self.assertEqual(cur["now"], 0)
        self.assertTrue(cur["exhausted"])
        self.assertEqual(cur["blocked_by_prereq"], 1)     # 7 은 선행 99 미완료
        self.assertEqual(cur["too_high"], 4)
        # 16레벨: 3, 4(3 다음 연계) 두 개 → 17레벨: 5 까지 세 개 → 돌아올 레벨 17
        self.assertEqual(cur["new_quests_by_level"]["16"], 2)
        self.assertEqual(cur["return_at_level"], 17)
        self.assertEqual([q["id"] for q in cur["return_sample"]], [3, 4, 5])

    def test_candidates_faction_and_level(self):
        res = R.plan(synth(), level=15, zone_area_id=1, faction="Alliance", eligible=ALL, done={1, 2})
        names = [c["name_en"] for c in res["candidates"]]
        self.assertEqual(names, ["Bzone"])
        self.assertEqual(res["candidates"][0]["now"], 4)   # 20, 21, 22(21 다음), 23
        self.assertIsNone(res["candidates"][0]["xp"])
        self.assertIn("호드지역", res["excluded_zones"]["opposite_faction"])
        self.assertIn("높은지역", res["excluded_zones"]["above_level"])
        self.assertTrue(any("경험치" in g for g in res["data_gaps"]))

    def test_horde_sees_horde_zone(self):
        res = R.plan(synth(), level=15, zone_area_id=1, faction="Horde", eligible=ALL, done=set())
        self.assertIn("Hzone", [c["name_en"] for c in res["candidates"]])
        self.assertIn("가지역", [res["current_zone"]["name_ko"]])

    def test_exhausted_threshold(self):
        res = R.plan(synth(), level=15, zone_area_id=1, faction="Alliance", eligible=ALL, done=set())
        self.assertEqual(res["current_zone"]["now"], 2)          # EXHAUSTED_MAX(2) 이하면 소진
        self.assertTrue(res["current_zone"]["exhausted"])
        res = R.plan(synth(), level=15, zone_area_id=2, faction="Alliance", eligible=ALL, done=set())
        self.assertEqual(res["current_zone"]["now"], 4)
        self.assertFalse(res["current_zone"]["exhausted"])

    def test_travel_unknown_without_data_and_boat_when_present(self):
        res = R.plan(synth(), level=15, zone_area_id=1, faction="Alliance", eligible=ALL, done={1, 2})
        t = res["candidates"][0]["travel"]
        self.assertEqual(t["direct_transport"][0]["kind"], "boat")
        self.assertNotIn("travel", t)
        self.assertEqual(res["transports_from_current"][0]["to"], "나지역")
        self.assertTrue(any("비행 경로 표" in g for g in res["data_gaps"]))
        con = synth()
        con.execute("DELETE FROM map_pois")
        t2 = R.plan(con, level=15, zone_area_id=1, faction="Alliance", eligible=ALL, done={1, 2})["candidates"][0]["travel"]
        self.assertEqual(t2.get("travel"), "unknown")

    def test_taxi_hops(self):
        con = synth(with_taxi=True)
        con.execute("DELETE FROM map_pois")
        t = R.plan(con, level=15, zone_area_id=1, faction="Alliance", eligible=ALL, done={1, 2})["candidates"][0]["travel"]
        self.assertEqual(t["flight"]["legs"], 2)
        self.assertTrue(t["flight"]["connected"])
        self.assertEqual(t["flight"]["minutes"], 2.5)                  # 구간 비행 시간 60 + 90 초(forever-db)
        t_h = R.plan(con, level=15, zone_area_id=1, faction="Horde", eligible=ALL, done={1, 2})["candidates"]
        self.assertTrue(all(c["travel"].get("travel") == "unknown" for c in t_h))   # 호드 탈것 없는 노드는 못 쓴다

    def test_progress_unknown_gap(self):
        res = R.plan(synth(), level=15, zone_area_id=1, faction="Alliance", eligible=ALL, done=set(), progress_known=False)
        self.assertIn("완료 퀘스트 목록이 없어", res["data_gaps"][0])

    def test_explain_mentions_return(self):
        res = R.plan(synth(), level=15, zone_area_id=1, faction="Alliance", eligible=ALL, done={1, 2})
        self.assertIn("17레벨", res["explain"])
        self.assertIn("경험치 수치는 이 응답에 없다", res["explain"])


class TaxiTransform(unittest.TestCase):
    def test_match_and_filters(self):
        zones = [(40, 1436, "Westfall"), (12, 1429, "Elwynn Forest"), (17, 1413, "The Barrens")]
        en = [{"ID": "4", "Name_lang": "Sentinel Hill, Westfall", "ContinentID": "0", "Pos_0": "1", "Pos_1": "2",
               "MountCreatureID_0": "0", "MountCreatureID_1": "541"},
              {"ID": "2", "Name_lang": "Stormwind, Elwynn", "ContinentID": "0", "Pos_0": "1", "Pos_1": "2",
               "MountCreatureID_0": "0", "MountCreatureID_1": "541"},
              {"ID": "25", "Name_lang": "Crossroads, Barrens", "ContinentID": "1", "Pos_0": "1", "Pos_1": "2",
               "MountCreatureID_0": "3574", "MountCreatureID_1": "0"},
              {"ID": "9", "Name_lang": "Quest Path 1: test", "ContinentID": "0", "Pos_0": "1", "Pos_1": "2",
               "MountCreatureID_0": "1", "MountCreatureID_1": "1"},
              {"ID": "8", "Name_lang": "Nowhere, Elsewhere", "ContinentID": "0", "Pos_0": "1", "Pos_1": "2",
               "MountCreatureID_0": "0", "MountCreatureID_1": "0"}]
        ko = [{"ID": "4", "Name_lang": "감시의 언덕, 서부 몰락지대"}]
        paths = [{"ID": "6", "FromTaxiNode": "2", "ToTaxiNode": "4", "Cost": "110"},
                 {"ID": "7", "FromTaxiNode": "9", "ToTaxiNode": "4", "Cost": "0"}]
        res = taxi.build(en, ko, paths, zones, None)
        nodes, prow, rep = res["nodes"], res["paths"], res["report"]
        by = {n[0]: n for n in nodes}
        self.assertEqual(set(by), {4, 2, 25})
        self.assertEqual(by[4][9], 40)
        self.assertEqual(by[4][2], "감시의 언덕, 서부 몰락지대")
        self.assertEqual(by[2][9], 12)                 # Elwynn → Elwynn Forest(앞부분 일치)
        self.assertEqual(by[25][9], 17)                # Barrens → The Barrens
        self.assertEqual((by[25][6], by[25][7]), (1, 0))
        self.assertEqual(prow, [(6, 2, 4, 110, None)])  # 빠진 노드로 가는 경로는 뺀다(forever-db 없으면 비행 시간 없음)
        self.assertEqual(by[4][11], "name_suffix")
        self.assertEqual(rep["nodes_skipped"], 2)

    def test_ambiguous_prefix_not_matched(self):
        self.assertIsNone(taxi.match_zone("Eastern", [(1, 1, "Eastern Plaguelands"), (2, 2, "Eastern Kingdoms Zone")]))


AGRID = {"0": {"o": 100.0, "c": 10.0, "z": {"0": "1*3,2*2", "1": "0*2,11*3"}},
         "1": {"o": 100.0, "c": 10.0, "z": {"0": "4*5"}}}


class TravelNetwork(unittest.TestCase):
    """forever-db 지형 칸(agrid)으로 지점의 지역 찾기, 배 노선·포털 → travel_links, 대륙 넘는 동선."""

    def test_zone_at(self):
        self.assertEqual(taxi.zone_at(AGRID, 0, 95, 95), 1)          # 행 0, 열 0
        self.assertEqual(taxi.zone_at(AGRID, 0, 95, 65), 2)          # 행 0, 열 3
        self.assertEqual(taxi.zone_at(AGRID, 0, 85, 95), None)       # 지역 0 = 없음
        self.assertEqual(taxi.zone_at(AGRID, 0, 85, 65), 11)
        self.assertIsNone(taxi.zone_at(AGRID, 5, 95, 95))            # 모르는 대륙
        self.assertIsNone(taxi.zone_at(None, 0, 95, 95))

    def test_build_terrain_links(self):
        zones = [(1, 101, "Azone"), (2, 102, "Bzone"), (4, 104, "Xzone")]
        en = [{"ID": "1", "Name_lang": "Port, Nowhere", "ContinentID": "0", "Pos_0": "85", "Pos_1": "65",
               "MountCreatureID_0": "0", "MountCreatureID_1": "1"},
              {"ID": "3", "Name_lang": "Far, Xzone", "ContinentID": "1", "Pos_0": "95", "Pos_1": "95",
               "MountCreatureID_0": "0", "MountCreatureID_1": "1"}]
        paths = [{"ID": "9", "FromTaxiNode": "1", "ToTaxiNode": "3", "Cost": "5"}]
        fdb = {"agrid": AGRID, "spf": {
            "TaxiPaths": {"1": {"from": 1, "to": 3, "seconds": 120}},
            "Docks": {"1": {"map": 0, "x": 95, "y": 95}, "2": {"map": 1, "x": 95, "y": 95}, "3": {"map": 0, "x": 5, "y": 5}},
            "Routes": {"7": {"kind": "boat", "faction": "Alliance", "period": 300000,
                             "stops": {"1": {"arrive": 0, "depart": 10000, "dock": 1}, "2": {"arrive": 70000, "depart": 80000, "dock": 2}}},
                       "8": {"kind": "zeppelin", "stops": {"1": {"dock": 1}, "2": {"dock": 3}}}},
            "Portals": {"1": {"from": {"map": 0, "x": 95, "y": 65}, "to": {"map": 1, "x": 95, "y": 95}, "kind": "portal",
                              "name": "Portal to X", "seconds": 5}}}}
        res = taxi.build(en, [], paths, zones, fdb, parent={11: 1})
        by = {n[0]: n for n in res["nodes"]}
        self.assertEqual((by[1][9], by[1][11]), (1, "terrain"))        # 하위 지역 11 → 지역 1, 이름 접미사보다 지형이 먼저
        self.assertEqual((by[3][9], by[3][10]), (4, 104))
        self.assertEqual(res["paths"], [(9, 1, 3, 5, 120)])
        links = {(x[0], x[3], x[4]): x for x in res["links"]}
        self.assertEqual(links[("boat", 1, 4)][7], 60)                  # 70000 - 10000 ms = 60 초
        self.assertEqual(links[("boat", 1, 4)][8], 300)                 # 노선 주기 300 초
        self.assertIn(("boat", 4, 1), links)                            # 두 정박지: 양방향
        self.assertEqual(links[("portal", 2, 4)][1], "Portal to X")
        self.assertEqual(res["report"]["links_cross_continent"], 3)
        self.assertEqual(len([d for d in res["report"]["links_dropped"] if d.startswith("route 8")]), 2)   # 지역 없는 정박지: 버림

    def test_plan_cross_continent_only_with_evidence(self):
        con = synth(with_taxi=True)
        res = R.plan(con, level=15, zone_area_id=1, faction="Alliance", eligible=ALL, done={1, 2})
        self.assertNotIn("cross_continent", json.dumps(res))
        con.execute("INSERT INTO zone_levels VALUES (105, 5, 'Yzone', '와이지역', 12, 18, NULL, 'openmap@x')")
        con.execute("INSERT INTO areas VALUES ('area', 5, '와이지역', 'Yzone', 0, 1)")
        con.execute("INSERT INTO quests VALUES (50, '퀘50', 'Q50', 15, 10, 0, 0, 5, '[]', '[]', 'base')")
        res = R.plan(con, level=15, zone_area_id=1, faction="Alliance", eligible=ALL, done={1, 2})
        y = next(c for c in res["candidates"] if c["name_ko"] == "와이지역")
        self.assertEqual(y["travel"]["travel"], "unknown")             # 대륙이 다르고 근거 없음 → 모름
        self.assertNotIn("cross_continent", y["travel"])
        con.execute("INSERT INTO travel_links(kind, name, faction, from_area, to_area, from_continent, to_continent, seconds, source)"
                    " VALUES ('boat', 'route 7', 'Alliance', 2, 5, 0, 1, 120, 'foreverdb@t')")
        res = R.plan(con, level=15, zone_area_id=1, faction="Alliance", eligible=ALL, done={1, 2})
        y = next(c for c in res["candidates"] if c["name_ko"] == "와이지역")
        cc = y["travel"]["cross_continent"][0]
        self.assertEqual((cc["kind"], cc["from_zone"], cc["to_zone"], cc["ride_minutes"]), ("boat", "나지역", "와이지역", 2.0))
        self.assertEqual(cc["flight_to_dock"]["minutes"], 2.5)        # A → B 비행 2구간 60 + 90 초
        self.assertNotIn("travel", y["travel"])
        b = next(c for c in res["candidates"] if c["name_ko"] == "나지역")
        self.assertEqual((b["travel"]["flight"]["legs"], b["travel"]["flight"]["minutes"]), (2, 2.5))


def _real_db() -> Path | None:
    """저장소의 data/db/local.sqlite. 워크트리처럼 data/ 가 없는 곳에서는 환경 변수 WOWF_LOCAL_DB 로 경로를 준다."""
    env = os.environ.get("WOWF_LOCAL_DB")
    for p in ((Path(env),) if env else ()) + (HERE.parents[1] / "data" / "db" / "local.sqlite",):
        if p.is_file():
            return p
    return None


@unittest.skipIf(_real_db() is None, "로컬 DB 없음")
class RealDb(unittest.TestCase):
    """실제 DB(읽기 전용). 서부 몰락지대 17레벨 이하 퀘스트를 끝낸 15레벨 인간 전사(동선 평가 RT-001 상태)."""

    @classmethod
    def setUpClass(cls):
        p = _real_db()
        cls.con = sqlite3.connect("file:" + quote(p.resolve().as_posix(), safe="/:") + "?mode=ro", uri=True)
        cls.addClassCleanup(cls.con.close)
        cls.set = json.loads((HERE / "bench" / "eval_capability_route.json").read_text(encoding="utf-8"))

    @staticmethod
    def eligible(faction, race, klass):
        rb, cb = M.race_bit_for(race, faction), 1 << (M.CLASS_IDS[klass] - 1)
        return lambda r: (not M.is_opposite(M.quest_faction(r["race_mask"]), faction)
                          and M.race_ok(r["race_mask"], rb) is not False and not (r["class_mask"] and not r["class_mask"] & cb))

    def run_q(self, qid, area):
        q = next(x for x in self.set["questions"] if x["id"] == qid)
        p = self.set["profiles"][q["profile"]]
        return R.plan(self.con, level=p["level"], zone_area_id=area, faction=p["faction"],
                      eligible=self.eligible(p["faction"], p["race"], p["class"]), done=set(q["state"]["quests_done"]))

    def test_westfall_loop(self):
        res = self.run_q("RT-001", 40)
        cur = res["current_zone"]
        self.assertTrue(cur["exhausted"])
        self.assertEqual(cur["return_at_level"], 16)
        names = [c["name_ko"] for c in res["candidates"]]
        self.assertIn("어둠의 해안", names)
        self.assertIn("붉은마루 산맥", names)
        for bad in ("불모의 땅", "은빛소나무 숲", "서부 역병지대", "그늘숲"):
            self.assertNotIn(bad, names)
        self.assertLessEqual(len(M.fit(res).encode("utf-8")), M.MAX_TEXT_BYTES)

    def test_horde_barrens(self):
        res = self.run_q("RT-003", 17)
        names = [c["name_ko"] for c in res["candidates"]]
        self.assertIn("돌발톱 산맥", names)
        for bad in ("서부 몰락지대", "어둠의 해안", "모단 호수"):
            self.assertNotIn(bad, names)
        self.assertEqual(res["current_zone"]["return_at_level"], 23)


if __name__ == "__main__":
    unittest.main()


@unittest.skipIf(_real_db() is None, "로컬 DB 없음")
class McpTool(unittest.TestCase):
    def call(self, srv, args):
        r = srv.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "local_level_route", "arguments": args}})
        return r["result"]

    def test_registered_and_runs(self):
        self.assertIn("local_level_route", {t["name"] for t in M.TOOLS})
        srv = M.LocalServer(_real_db(), faction="Alliance", race="Human", klass="WARRIOR")
        st = json.loads((HERE / "bench" / "eval_capability_route.json").read_text(encoding="utf-8"))
        done = st["questions"][0]["state"]["quests_done"]
        r = self.call(srv, {"zone": "서부 몰락지대", "level": 15, "completed": done})
        self.assertFalse(r["isError"])
        body = json.loads(r["content"][0]["text"])
        self.assertEqual(body["viewer_faction"], "Alliance")
        self.assertTrue(body["current_zone"]["exhausted"])
        self.assertEqual(body["current_zone"]["return_at_level"], 16)
        self.assertTrue(body["source"].startswith("QuestieDB@"))

    def test_status_note_only_with_community(self):
        """community(QuestieDB 델타) 퀘스트가 섞일 때만 local_zone_quests 와 같은 status_note. 12KB 상한 유지."""
        import wask.leveling_route as LR
        srv = M.LocalServer(_real_db(), faction="Alliance", race="Human", klass="WARRIOR")
        r = self.call(srv, {"zone": "엘윈 숲", "level": 5})
        text = r["content"][0]["text"]
        body = json.loads(text)
        self.assertGreater(body["current_zone"]["community"], 0)
        self.assertEqual(body["status_note"], M.DELTA_NOTE)
        self.assertLessEqual(len(text.encode("utf-8")), M.MAX_TEXT_BYTES)
        real = LR.plan
        try:
            LR.plan = lambda *a, **k: {"kind": "level_route", "current_zone": {"community": 0, "now_sample": [{"id": 1}]},
                                       "candidates": [{"community": 0, "now_sample": []}]}
            self.assertNotIn("status_note", json.loads(self.call(srv, {"zone": "엘윈 숲", "level": 5})["content"][0]["text"]))
            LR.plan = lambda *a, **k: {"kind": "level_route", "current_zone": None,
                                       "candidates": [{"community": 0, "now_sample": [{"id": 2, "status": "community"}]}]}
            self.assertEqual(json.loads(self.call(srv, {"zone": "엘윈 숲", "level": 5})["content"][0]["text"])["status_note"],
                             M.DELTA_NOTE)
        finally:
            LR.plan = real

    def test_level_required(self):
        srv = M.LocalServer(_real_db(), faction="Alliance")
        r = self.call(srv, {"zone": "서부 몰락지대"})
        self.assertTrue(r["isError"])
