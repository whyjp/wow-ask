"""이동 답 정비 시험(fix/route-dup): 지역 이름 도착은 그 지역 비행 지점으로, 비행 방향별 시간, 근처 시설 이름·지역명, 지도 번호 비노출,
같은 퀘스트 이름이 괄호에 되풀이되는 현상. 합성 소형 DB, 네트워크 없음, LLM 없음."""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "wowf_db"))

import wask.autolink as AL  # noqa: E402
import wask.claude_runner as CR  # noqa: E402
import wask.local_mcp as LM  # noqa: E402
import wask.routing_geo as G  # noqa: E402
import test_routing_geo as TG  # noqa: E402

B103 = (0, 0.0, 2314.6, -6941.6, -3470.8)      # 지도 103: 지도 102 의 서쪽 이웃(먼 지역)


def make_zone_db(path: Path) -> None:
    """스톰윈드→저습지 모양: 출발 근처 비행 지점 A(지도 101), 중간 B(지도 102, 지도 번호 없음), 그 지역 지점 C(지도 103).
    A→B 259초, B→A 210초(방향마다 다르다), B→C 128초, C→B 89초."""
    TG.make_db(path)
    con = sqlite3.connect(path)
    con.execute("DELETE FROM taxi_nodes")
    con.execute("DELETE FROM taxi_paths")
    wa, wb, wc = G.to_world(TG.B101, 40, 50), G.to_world(TG.B102, 50, 50), G.to_world(B103, 10, 50)
    wd, we = G.to_world(B103, 50, 50), G.to_world(B103, 40, 50)      # D: 지역 중심 바로 위인데 비행 간선이 없다. E: 중심에 가깝지만 느린 지점
    con.executemany("INSERT INTO taxi_nodes VALUES (?,?,?,?,?,?,?,?,NULL,NULL,?,NULL)", [
        (1, "Node A", "갑 비행장", 0, wa[1], wa[2], 0, 1, None), (2, "Node B", "을 비행장", 0, wb[1], wb[2], 0, 1, None),
        (3, "Node C", "병 항구 (먼지역)", 0, wc[1], wc[2], 0, 1, 103),
        (4, "Node D", "정 간선없는 곳 (먼지역)", 0, wd[1], wd[2], 0, 1, 103), (5, "Node E", "무 야영지 (먼지역)", 0, we[1], we[2], 0, 1, 103)])
    con.executemany("INSERT INTO taxi_paths VALUES (?,?,?,?,?)", [
        (1, 2, 1, 0, 210), (2, 1, 2, 0, 259), (3, 2, 3, 0, 128), (4, 3, 2, 0, 89),
        (5, 2, 5, 0, 300), (6, 5, 2, 0, 250)])      # 반대 방향 행이 먼저 나오는 순서
    con.execute("INSERT INTO ui_map_bounds VALUES (103,0,0.0,2314.6,-6941.6,-3470.8,3)")
    con.execute("INSERT INTO areas VALUES ('uimap', 103, '먼지역', 'Far zone', NULL)")
    con.execute("INSERT INTO areas VALUES ('area', 31, '먼지역', 'Far zone', 0)")
    con.execute("INSERT INTO npcs VALUES (8, '그리핀 갑', 'Gryphon A', '그리핀 조련사', 'Gryphon Master', 'A', 8), "
                "(9, '그리핀 을', 'Gryphon B', '그리핀 조련사', 'Gryphon Master', 'A', 8)")
    con.execute("INSERT INTO locations(kind, id, role, ui_map_id, x, y, status) VALUES ('npc', 8, 'spawn', 101, 41, 50, 'ok'), "
                "('npc', 9, 'spawn', 102, 50, 50, 'ok')")
    con.commit()
    con.close()


class ZoneFlight(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="wowf_routedup_"))
        cls.db = cls.dir / "z.sqlite"
        make_zone_db(cls.db)
        cls.plain = cls.dir / "p.sqlite"
        TG.make_db(cls.plain)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def call(self, name, args, db=None, known=None, **kw):
        srv = LM.LocalServer(db or self.db, **kw)
        if known is not None:
            srv._profile_ids = lambda cat, key: set(known) if cat == "taxi" else None     # 프로필의 아는 비행 지점
        r = srv.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}})["result"]
        t = r["content"][0]["text"]
        return r["isError"], (t if r["isError"] else json.loads(t)), t

    ARGS = {"from": {"npc": 1}, "to": {"place": "먼지역"}}

    def test_zone_name_destination_arrives_by_the_zone_flight_point(self):
        for known in (None, [1, 2, 3]):
            err, d, raw = self.call("local_route", self.ARGS, known=known, faction="Alliance")
            self.assertFalse(err)
            self.assertEqual(d["to"]["basis"], "zone_flight_node")
            self.assertNotIn("zone_flight", d)                       # 쓸 수 있으면 사실 키 없이 추천 경로 자체에 반영
            fl = [l for l in d["legs"] if l["mode"] == "flight"]
            self.assertEqual(len(fl), 1, "비행 구간은 하나(두 경로를 나란히 주지 않는다)")
            self.assertEqual((fl[0]["from"], fl[0]["to"], fl[0]["hops"]), ("갑 비행장", "병 항구 (먼지역)", 2))
            self.assertEqual(fl[0]["seconds"], 259 + 128)              # 방향별 실제 시간(반대 방향 210 이 새지 않는다)
            self.assertNotEqual((d["legs"][-1]["mode"], d["legs"][-1].get("yards")), ("walk", 0))   # 0야드 걷기는 뺀다
            for k in ("alternatives", "alternative", "options"):
                self.assertNotIn(k, d)

    def test_unknown_zone_flight_point_is_one_structured_fact(self):
        err, d, raw = self.call("local_route", self.ARGS, known=[1, 2], faction="Alliance")
        self.assertEqual(d["to"]["basis"], "map_center")
        self.assertEqual(d["zone_flight"], {"name": "무 야영지 (먼지역)", "known": False})      # 간선 없는 지점(정)은 후보가 아니다
        fl = [l for l in d["legs"] if l["mode"] == "flight"]
        self.assertEqual([(l["from"], l["to"]) for l in fl], [("갑 비행장", "을 비행장")])
        self.assertEqual(fl[0]["seconds"], 259)

    def test_best_of_all_usable_zone_points_not_the_one_nearest_the_center(self):
        err, d, raw = self.call("local_route", self.ARGS, faction="Alliance")       # 모두 발견: E(중심에 가까움 559초)보다 C(387초)
        self.assertEqual([l["to"] for l in d["legs"] if l["mode"] == "flight"], ["병 항구 (먼지역)"])
        self.assertEqual(d["total_seconds"], round(d["legs"][0]["seconds"] + 387))
        self.assertNotIn("정 간선없는 곳 (먼지역)", raw)                              # 간선 없는 지점은 도착지가 되지 않는다

    def test_any_known_zone_point_is_enough(self):
        err, d, raw = self.call("local_route", self.ARGS, known=[1, 2, 5], faction="Alliance")   # 1순위(E)만 알고 C 는 모름
        self.assertNotIn("zone_flight", d)
        self.assertEqual([l["to"] for l in d["legs"] if l["mode"] == "flight"], ["무 야영지 (먼지역)"])
        err, d, raw = self.call("local_route", self.ARGS, known=[1, 2, 3], faction="Alliance")   # 1순위(E)를 모르고 C 만 앎
        self.assertNotIn("zone_flight", d)
        self.assertEqual([l["to"] for l in d["legs"] if l["mode"] == "flight"], ["병 항구 (먼지역)"])

    def test_zone_without_flight_point_keeps_the_old_answer(self):
        err, d, raw = self.call("local_route", {"from": {"npc": 1}, "to": {"place": "나지역"}}, faction="Alliance")
        self.assertEqual(d["to"]["basis"], "map_center")
        self.assertNotIn("zone_flight", d)

    def test_horde_cannot_use_alliance_zone_flight_point(self):
        err, d, raw = self.call("local_route", self.ARGS, faction="Horde")
        self.assertEqual(d["to"]["basis"], "map_center")
        self.assertNotIn("zone_flight", d)
        self.assertNotIn("flight", [l["mode"] for l in d["legs"]])

    def test_flight_edges_use_the_real_direction_first(self):
        con = sqlite3.connect(self.db)
        g = G.build_graph(con, "Alliance", ("walk", "flight"), None)
        con.close()
        a_to_b = [e for e in g["edges"]["t1"] if e[0] == "t2"]
        self.assertEqual([e[1] for e in a_to_b], [259], "2→1 행(210)을 반대 방향으로 채우면 안 된다")
        self.assertEqual([e[1] for e in g["edges"]["t2"] if e[0] == "t1"], [210])
        # 반대 방향 행이 없는 쌍만 같은 시간으로 채운다
        con = sqlite3.connect(self.plain)
        g = G.build_graph(con, "Alliance", ("walk", "flight"), None)
        con.close()
        self.assertEqual([e[1] for e in g["edges"]["t2"] if e[0] == "t1"], [100])

    def test_responses_without_a_zone_point_are_byte_identical_to_before(self):
        """변경 전 응답의 sha256(앞 16자). 합성 DB(test_routing_geo.make_db)에서 비행·걷기·지역 이름 도착·거리."""
        def h(name, args, **kw):
            return hashlib.sha256(self.call(name, args, db=self.plain, **kw)[2].encode()).hexdigest()[:16]
        self.assertEqual(h("local_route", {"from": {"npc": 1}, "to": {"npc": 3}}, faction="Alliance"), "b01515936e758673")
        self.assertEqual(h("local_route", {"from": {"npc": 1}, "to": {"npc": 3}, "mount": "100"}, faction="Horde"), "1bf5a55cb1996605")
        self.assertEqual(h("local_route", {"from": {"npc": 1}, "to": {"place": "나지역"}}, faction="Alliance"), "426ff00fe7dfcba0")
        self.assertEqual(h("local_distance", {"from": {"npc": 1}, "to": {"quest": 77}}), "447f3135ea73c0ce")

    def test_size_limit(self):
        err, d, raw = self.call("local_route", self.ARGS, faction="Alliance")
        self.assertLessEqual(len(raw.encode("utf-8")), 12 * 1024)


class NearestNames(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="wowf_routedup_"))
        cls.db = cls.dir / "z.sqlite"
        make_zone_db(cls.db)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def call(self, name, args, **kw):
        r = LM.LocalServer(self.db, **kw).handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                                  "params": {"name": name, "arguments": args}})["result"]
        return r["content"][0]["text"]

    def test_next_gryphon_master_has_name_and_zone_name(self):
        t = self.call("local_distance", {"from": {"ui_map_id": 101, "x": 40, "y": 50}, "nearest": "flight_master", "limit": 2},
                      faction="Alliance")
        res = json.loads(t)["results"]
        self.assertEqual([r["name"] for r in res], ["그리핀 갑", "그리핀 을"])
        self.assertEqual([r["map_name"] for r in res], ["가지역", "나지역"])      # 지도 번호만으로는 말할 수 없다

    def test_nearest_results_are_harvested_as_npc_entities(self):
        t = self.call("local_distance", {"from": {"npc": 1}, "nearest": "flight_master", "limit": 2}, faction="Alliance")
        st: dict = {}
        AL.harvest_local(t, st)
        self.assertEqual(st["g:9"]["ko"], "그리핀 을")
        self.assertEqual(st["g:9"]["map"], 102)
        self.assertEqual(set(st), {"g:8", "g:9"})

    def test_tool_strings_never_carry_a_bare_map_id(self):
        """사용자 답으로 새는 값(이름·문장 문자열)에 지도 번호가 없다. ui_map_id 키 값은 도구 내부용이다."""
        outs = [self.call("local_route", {"from": {"ui_map_id": 101, "x": 40, "y": 50}, "to": {"place": "먼지역"}}, faction="Alliance"),
                self.call("local_route", {"from": {"npc": 1}, "to": {"ui_map_id": 102, "x": 50, "y": 50}}, faction="Alliance"),
                self.call("local_distance", {"from": {"ui_map_id": 101, "x": 40, "y": 50}, "nearest": "flight_master"}, faction="Alliance"),
                self.call("local_distance", {"from": {"ui_map_id": 101, "x": 40, "y": 50}, "to": {"npc": 9}})]
        pat = re.compile(r"지도 ?(?:ID ?)?\d{3,5}|\d{3,5}번 지도")

        def strings(x):
            if isinstance(x, str):
                yield x
            elif isinstance(x, list):
                for y in x:
                    yield from strings(y)
            elif isinstance(x, dict):
                for v in x.values():
                    yield from strings(v)
        for t in outs:
            for s in strings(json.loads(t)):
                self.assertIsNone(pat.search(s), s)

    def test_point_label_is_the_map_name_not_the_map_id(self):
        d = json.loads(self.call("local_route", {"from": {"ui_map_id": 101, "x": 40, "y": 50}, "to": {"npc": 9}}, faction="Alliance"))
        self.assertEqual(d["from"]["name"], "가지역")
        self.assertEqual(d["legs"][0]["from"], "가지역")


class Scrub(unittest.TestCase):
    def test_bare_map_id_phrase_from_the_report(self):
        self.assertEqual(AL.strip_plain_coords("스톰윈드에서 다음으로 가까운 그리핀 조련사는(같은 대륙 지도 1436, 약 1830야드)입니다", "스톰윈드"),
                         "스톰윈드에서 다음으로 가까운 그리핀 조련사는(약 1830야드)입니다")
        self.assertEqual(AL.strip_plain_coords("엘윈 숲, 지도 ID 1429에서", None), "엘윈 숲에서")

    def test_no_empty_parentheses_left(self):
        t = AL.strip_plain_coords("다음 조련사는 (같은 대륙 지도 1436)입니다", None)
        self.assertNotIn("(", t)
        self.assertNotIn("1436", t)

    def test_prose_with_map_and_numbers_is_untouched(self):
        for keep in ("지도 14개를 모았다", "지도 상자 1436개", "비행 지도에서 확인", "지도 2024년 개정판", "보물 지도 1234 를 찾았다"):
            self.assertEqual(AL.strip_plain_coords(keep, None), keep)

    def test_next_gryphon_master_line_end_to_end(self):
        t = json.dumps({"source": "QuestieDB@x", "kind": "nearest", "nearest": "flight_master", "results": [
            {"npc": 523, "name": "토르", "title": "그리핀 조련사", "ui_map_id": 1436, "x": 56.55, "y": 52.64, "map_name": "서부 몰락지대"}]},
            ensure_ascii=False)
        st: dict = {}
        line = "[다음 그리핀] 다음 조련사는 {g:523}(같은 대륙 지도 1436, 약 1830야드)입니다."
        # 수집 전(변경 전 동작): 확인된 ID 가 없어 토큰이 지워지고 이름이 사라진다
        gone = CR.finalize_refs({"lines": [line], "entities": dict(st)})
        self.assertNotIn("523", gone["lines"][0])
        AL.harvest_local(t, st)
        res = CR.finalize_refs({"lines": [line], "entities": st})
        self.assertIn("{g:523}", res["lines"][0])                        # 토큰이 남아 화면에서 이름(토르)으로 보인다
        res = AL.apply(res, entities=st, cur_zone="스톰윈드")
        self.assertNotIn("1436", res["lines"][0])
        self.assertEqual([r["id"] for r in res["refs"]], [523])


class NameEcho(unittest.TestCase):
    ENTS = {"q:335": {"k": "q", "id": 335, "ko": "귀족을 위한 술", "lv": 30}, "q:60": {"k": "q", "id": 60, "ko": "비단 옷감 기부", "lv": 60}}

    def clean(self, line):
        return AL.cleanup_line(line, self.ENTS)

    def test_token_repeated_in_parentheses_with_extra_info(self):
        self.assertEqual(self.clean("{q:60}({q:60}, 최소 레벨 26)"), "{q:60}(최소 레벨 26)")

    def test_plain_name_repeated_in_parentheses_with_extra_info(self):
        self.assertEqual(self.clean("{q:335}(귀족을 위한 술, 최소 레벨 25)"), "{q:335}(최소 레벨 25)")

    def test_other_parentheses_are_kept(self):
        self.assertEqual(self.clean("{q:335}(최소 레벨 25)"), "{q:335}(최소 레벨 25)")
        self.assertEqual(self.clean("{q:335}(다른 퀘스트, 최소 레벨 25)"), "{q:335}(다른 퀘스트, 최소 레벨 25)")
        self.assertEqual(self.clean("{q:335}({q:60}, 최소 레벨 25)"), "{q:335}({q:60}, 최소 레벨 25)")

    def test_existing_self_reference_still_collapses(self):
        self.assertEqual(self.clean("{q:60}({q:60})"), "{q:60}")
        self.assertEqual(self.clean("{q:335}(귀족을 위한 술)"), "{q:335}")


class Classify(unittest.TestCase):
    def test_travel_chips_reach_the_location_harness(self):
        import wask.categories as C
        for q in ("저습지 가려면 최단거리는?", "가장 가까운 그리폰"):
            self.assertEqual(C.plan_for(q).categories, ["location"], q)

    def test_go_to_without_place_context_is_not_location(self):
        import wask.categories as C
        for q in ("마법사로 가려면 특성 뭐 찍어?", "화염 저항 가려면 몇 필요해?", "길드 가려면 어떻게 해?"):
            self.assertNotIn("location", C.plan_for(q).categories, q)

    def test_location_note_fits_and_says_the_route_ends_at_the_flight_point(self):
        import wask.categories as C
        self.assertIn("더 걸을 수 있다", C.LOCATION_ROUTE_NOTE)
        self.assertLessEqual(len(C.LOCATION_HARNESS), 1000)


if __name__ == "__main__":
    unittest.main()
