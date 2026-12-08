"""받는 곳과 하는 곳이 다른 퀘스트(local_zone_quests 의 also_here) 시험. 합성 DB·합성 프로필만 쓴다(계정, 캐릭터 정보 없음). 네트워크, LLM 없음.

퀘스트 분류 지역(quests.zone_id)이 스톰윈드인 「실종된 사신」은 그늘숲 NPC가 완료·시작하는 단계가 있어도 key_quests(zone_id 기준)에는 없다.
key_quests 는 zone_id 기준을 그대로 두고, 다른 지역으로 분류됐지만 이 지역 NPC(시작·완료·목표)가 있는 퀘스트를 also_here 에 따로 싣는다.
also_here 는 12KB 안에서 key_quests 보다 먼저 최소 건수를 확보하고(limit 가 커도 0건이 되지 않는다), 포에버 메모 꼬리까지 센 실제 바이트로 맞춘다.
실제 DB(WOWF_REAL_DB 또는 data/db/local.sqlite, 읽기 전용)가 있으면 그늘숲 사례와 전 지역 스윕을 합성 프로필로 확인한다.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import wask.categories as C  # noqa: E402
import wask.local_mcp as LM  # noqa: E402
import wask.prefetch as PF  # noqa: E402
import test_quest_progress as TQP  # noqa: E402
import test_sells_list as TS  # noqa: E402

ALLIANCE, HORDE = 1, 2            # race_mask 비트(Human, Orc)
A, B, B_SUB, C_ZONE = 777, 778, 779, 780

# 지역: 777 알파(A), 778 베타(B), 779 베타 하위(B 의 하위 지역), 780 감마(C)
AREAS = [(A, "알파", "Alpha", None), (B, "베타", "Beta", None), (B_SUB, "베타 하위", "Beta Sub", B), (C_ZONE, "감마", "Gamma", None)]
# NPC: id, 이름, 지역(locations.area_id, None 이면 위치 없음)
NPCS = [(9001, "알파 의뢰인", A), (9002, "베타 대리인", B), (9003, "베타 하위 대리인", B_SUB), (9005, "위치 없는 NPC", None),
        (9006, "베타 늑대", B), (9007, "감마 의뢰인", C_ZONE)]
OBJECTS = [(8001, "베타 표지판", B)]

# (id, 이름, 레벨, 분류 지역, 시작 NPC, 완료 NPC, 종족 마스크, 선행(단일), 다음 퀘스트)
QUESTS = [
    (5001, "받고 가기", 20, A, 9001, 9002, 0, [], None),           # 알파에서 받고 베타에서 완료: ender
    (5002, "늑대 사냥", 20, A, 9001, 9001, 0, [], None),           # 목표 몹(9006)이 베타: objective_npc
    (5003, "위치 모름", 20, A, 9001, 9005, 0, [], None),           # 완료 NPC 위치 없음: 목록에 없다
    (5004, "긴 이야기", 20, A, 9001, 9002, 0, [], 5005),           # 베타 단계가 이어지는 연퀘 3단계
    (5005, "긴 이야기", 20, A, 9002, 9002, 0, [5004], 5006),
    (5006, "긴 이야기", 20, A, 9002, 9003, 0, [5005], None),       # 하위 지역 NPC(779)도 베타 트리 안
    (5007, "호드 전용", 20, A, 9001, 9002, HORDE, [], None),
    (5008, "베타 분류", 20, B, 9001, 9002, 0, [], None),           # 분류가 베타: key_quests 에 있고 also_here 에는 없다
    (5009, "베타에서 받기", 20, A, 9002, 9001, 0, [], None),       # 시작만 베타: starter
    (5012, "이미 끝냄", 20, A, 9001, 9002, 0, [], None),
    (5034, "알파로 가는 길", 20, B, 9002, 9001, 0, [], None),      # 베타 분류인데 알파에서 완료
    (5040, "감마 일", 20, C_ZONE, 9007, 9007, 0, [], None),
    (5050, "어디서든 모름", 20, A, 9005, 9005, 0, [], None),       # 시작·완료 모두 위치 없음
] + [(5100 + i, f"여분 {i}", 10 + i, A, 9001, 9002, 0, [], None) for i in range(10)]        # 한도 시험용 10개
OBJECTIVE_NPCS = [(5002, 9006, "creature")]


def make_db(path: Path, locations: bool | str = True, objective_table: bool = True, entity_cols: bool = True, malformed: bool = True) -> None:
    con = sqlite3.connect(path)
    con.executescript("""
    CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
    CREATE TABLE areas(kind TEXT, id INTEGER, name_ko TEXT, name_en TEXT, parent_id INTEGER, continent_id INTEGER,
      exploration_level INTEGER, faction_group_mask INTEGER, flags INTEGER, PRIMARY KEY(kind, id));
    CREATE TABLE npcs(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, zone_id INTEGER, ui_map_id INTEGER, friendly_to TEXT);
    CREATE TABLE objects(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, zone_id INTEGER, ui_map_id INTEGER);
    """)
    ent = ", starters TEXT, enders TEXT" if entity_cols else ""
    con.execute("CREATE TABLE quests(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, level INTEGER, min_level INTEGER, "
                "race_mask INTEGER, class_mask INTEGER, zone_id INTEGER, starter_kind TEXT, starter_id INTEGER, ender_kind TEXT, "
                "ender_id INTEGER, next_quest INTEGER, objectives_en TEXT, objectives_ko TEXT, pre_quest_group TEXT, "
                f"pre_quest_single TEXT, origin TEXT, exclusive_to TEXT{ent})")
    con.executemany("INSERT INTO areas VALUES ('area', ?, ?, ?, ?, 0, 0, 0, 0)", AREAS)
    for nid, nm, area in NPCS:
        con.execute("INSERT INTO npcs VALUES (?, ?, ?, ?, NULL, 'AH')", (nid, nm, nm + " EN", area))
    for oid, nm, area in OBJECTS:
        con.execute("INSERT INTO objects VALUES (?, ?, ?, ?, NULL)", (oid, nm, nm + " EN", area))
    for qid, nm, lv, zone, st, en, mask, pre, nxt in QUESTS:
        vals = [qid, f"{nm}" if qid < 5100 else nm, f"Quest {qid}", lv, 1, mask, None, zone, "npc", st, "npc", en, nxt,
                '["Do it."]', f'["{nm} 목표 문장입니다."]', "[]", json.dumps(pre), "base", "[]"]
        if entity_cols:
            vals += [json.dumps({"npc": [st], "object": [], "item": []}), json.dumps({"npc": [en], "object": []})]
        con.execute(f"INSERT INTO quests VALUES ({','.join('?' * len(vals))})", vals)
    if entity_cols and malformed:       # 깨진 JSON 행(옛 DB·합성 DB): 오류 없이 지나가야 한다
        con.execute("INSERT INTO quests(id, name_ko, name_en, level, min_level, race_mask, zone_id, pre_quest_group, pre_quest_single, "
                    "origin, exclusive_to, starters, enders) VALUES (5011, '깨진 행', 'Broken', 20, 1, 0, ?, '[]', '[]', 'base', '[]', '', 'not json')", (A,))
    if locations:                       # "empty": 위치 표는 있지만 행이 없다
        con.execute("CREATE TABLE locations(kind TEXT, id INTEGER, role TEXT, area_id INTEGER, ui_map_id INTEGER, x REAL, y REAL, status TEXT)")
        con.execute("CREATE INDEX locations_kid ON locations(kind, id)")
        for nid, _nm, area in NPCS if locations is True else ():
            if area is not None:
                con.execute("INSERT INTO locations VALUES ('npc', ?, 'spawn', ?, ?, 10.5, 20.5, 'ok')", (nid, area, 1000 + area))
        for oid, _nm, area in OBJECTS if locations is True else ():
            con.execute("INSERT INTO locations VALUES ('object', ?, 'spawn', ?, ?, 30.5, 40.5, 'ok')", (oid, area, 1000 + area))
    if objective_table:
        con.execute("CREATE TABLE quest_objective_npcs(quest_id INTEGER NOT NULL, npc_id INTEGER NOT NULL, kind TEXT NOT NULL, item_id INTEGER)")
        con.executemany("INSERT INTO quest_objective_npcs VALUES (?, ?, ?, NULL)", OBJECTIVE_NPCS)
    con.commit()
    con.close()


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="wowf_also_"))
        cls.db = cls.dir / "s.sqlite"
        make_db(cls.db)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def zq(self, zone, db=None, profile=None, faction="Alliance", limit=30, level=20, raw=False):
        srv = LM.LocalServer(db or self.db, faction=faction, profile=profile)
        r = srv.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                        "params": {"name": "local_zone_quests", "arguments": {"zone": zone, "level": level, "limit": limit}}})["result"]
        self.assertFalse(r["isError"], r["content"][0]["text"])
        txt = r["content"][0]["text"]
        return txt if raw else json.loads(txt)

    def plain(self, *a, **k):
        """also_here 를 끈 기준 응답(기존 코드와 같다)."""
        with mock.patch.object(LM.LocalServer, "_zq_also_here", lambda self, *x: None):
            return self.zq(*a, **k)

    @staticmethod
    def ids(items):
        return [x["id"] for x in items]

    def profile(self, name, log=(), done=()):
        return TQP.write_profile(self.dir / f"{name}.json", [(i, 0, o) for i, o in log], done=list(done))


class AlsoHere(Base):
    def setUp(self):
        p = mock.patch.object(LM.LocalServer, "ALSO_HERE_MAX", 30)         # 순위·묶음 시험은 한도 없이 본다(한도는 따로)
        p.start()
        self.addCleanup(p.stop)

    # (a) 시작 지역 A, 완료·목표 NPC 가 B: B 질문에는 also_here, A 질문에는 기존대로 key_quests
    def test_other_zone_quest_shows_for_the_zone_where_it_is_done(self):
        b = self.zq("베타")
        ah = b["also_here"]
        by = {x["id"]: x for x in ah["items"]}
        self.assertEqual(by[5001]["basis"], "ender")
        self.assertEqual(by[5001]["starter"]["zone"], "알파")                    # 받은 곳
        self.assertEqual(by[5001]["ender"]["zone"], "베타")                      # 하는 곳
        self.assertTrue(by[5001]["ender"]["here"])
        self.assertEqual(by[5002]["basis"], "objective_npc")
        self.assertEqual([(n["id"], n["via"]) for n in by[5002]["objective_npcs"]], [(9006, "creature")])
        self.assertEqual(by[5009]["basis"], "starter")                            # 시작만 이 지역
        self.assertEqual(by[5009]["starter"]["zone"], "베타")
        self.assertEqual(by[5001]["objectives"], "받고 가기 목표 문장입니다.")
        keys = self.ids(b["key_quests"])
        self.assertIn(5008, keys)                                                 # 분류가 베타인 퀘스트는 기존 목록
        self.assertFalse(set(keys) & set(by))                                     # 두 목록은 겹치지 않는다
        self.assertNotIn(5008, by)
        a = self.zq("알파")
        self.assertIn(5001, self.ids(a["key_quests"]))                            # 시작 지역 기준 기존 목록은 그대로
        self.assertNotIn(5001, {x["id"] for x in (a.get("also_here") or {}).get("items", [])})
        self.assertEqual({x["id"]: x["basis"] for x in a["also_here"]["items"]}, {5034: "ender", 5008: "starter"})   # 베타로 분류됐지만 알파에서 완료·시작

    # (b) 위치 근거 없는 퀘스트는 지어내지 않고 넣지 않는다. 깨진 JSON 행도 오류 없이
    def test_no_location_evidence_is_excluded(self):
        ids = self.ids(self.zq("베타")["also_here"]["items"])
        self.assertNotIn(5003, ids)                                               # 완료 NPC 위치 없음, 시작은 알파
        self.assertNotIn(5050, ids)
        self.assertNotIn(5011, ids)                                               # starters='' enders='not json'
        self.assertNotIn(5040, ids)                                               # 감마 일은 알파·베타와 무관

    # (c) 같은 연퀘의 이어진 단계는 지금 단계만
    def test_series_collapses_to_the_current_step(self):
        ah = self.zq("베타")["also_here"]
        by = {x["id"]: x for x in ah["items"]}
        self.assertIn(5004, by)
        self.assertNotIn(5005, by)
        self.assertNotIn(5006, by)
        self.assertEqual(by[5004]["more_steps_here"], 2)
        self.assertEqual(ah["series_steps_collapsed"], 2)
        done = self.profile("c1", done=[5004])                                   # 5004 완료: 받을 수 있는 5005 가 대표
        by2 = {x["id"]: x for x in self.zq("베타", profile=done)["also_here"]["items"]}
        self.assertIn(5005, by2)
        self.assertNotIn(5004, by2)
        self.assertEqual(by2[5005]["more_steps_here"], 1)
        self.assertTrue(by2[5005]["available"])
        log = self.profile("c2", log=[(5005, "0/1 베타 대리인과 대화")], done=[5004])           # 일지에 5005: 그 단계만
        by3 = {x["id"]: x for x in self.zq("베타", profile=log)["also_here"]["items"]}
        self.assertIn(5005, by3)
        self.assertNotIn(5006, by3)

    # (d) 일지에 있는 퀘스트가 맨 위, 목표 진행도 함께
    def test_in_log_comes_first_with_progress(self):
        none = self.zq("베타")["also_here"]["items"]
        self.assertNotEqual(none[0]["id"], 5100 + 9)
        log = self.profile("d1", log=[(5109, "0/1 베타 대리인과 대화"), (5002, "3/8 베타 늑대 처치")])   # 레벨이 가장 먼 여분 퀘스트도 일지에 있으면 위로
        items = self.zq("베타", profile=log, level=20)["also_here"]["items"]
        self.assertEqual(set(self.ids(items)[:2]), {5002, 5109})
        by = {x["id"]: x for x in items}
        self.assertEqual(by[5002]["state"], "in_log")
        self.assertEqual(by[5002]["progress"]["remaining"], ["3/8 베타 늑대 처치"])
        done = self.profile("d2", log=[(5002, "8/8 베타 늑대 처치")])
        self.assertEqual(self.zq("베타", profile=done)["also_here"]["items"][0]["id"], 5002)

    # (e) 이미 완료한 퀘스트는 제외(기존 gate 규칙), 받을 수 없는 퀘스트는 뒤로
    def test_done_excluded_and_blocked_last(self):
        prof = self.profile("e1", done=[5012])
        ids = self.ids(self.zq("베타", profile=prof)["also_here"]["items"])
        self.assertNotIn(5012, ids)
        self.assertIn(5012, self.ids(self.zq("베타")["also_here"]["items"]))        # 프로필이 없으면 판정하지 않고 싣는다
        blocked = self.profile("e2", done=[])                                      # 완료 목록은 있고 5004 미완료: 5005 는 선행 미충족
        z = self.zq("베타", profile=blocked)["also_here"]["items"]
        by = {x["id"]: x for x in z}
        self.assertTrue(by[5004]["available"])
        self.assertNotIn(5005, by)

    # (f) 반대 진영·종족 필터가 새 목록에도 적용되고, 필터 건수는 기존 응답과 같다
    def test_faction_filter_applies_and_counters_unchanged(self):
        self.assertNotIn(5007, self.ids(self.zq("베타", faction="Alliance")["also_here"]["items"]))
        self.assertIn(5007, self.ids(self.zq("베타", faction="Horde")["also_here"]["items"]))
        for fac in ("Alliance", "Horde"):
            with_ah, base = self.zq("베타", faction=fac), self.plain("베타", faction=fac)
            for k in ("faction_filtered", "viewer_faction", "race_filtered"):
                self.assertEqual(with_ah.get(k), base.get(k), k)

    # (g) 위치 근거 없는 일지 퀘스트는 location_unknown 으로 따로 센다
    def test_in_log_location_unknown(self):
        log = self.profile("g1", log=[(5050, "0/1 어딘가"), (5003, "0/1 위치 모름")])
        ah = self.zq("베타", profile=log)["also_here"]
        self.assertEqual(ah["in_log_location_unknown"]["ids"], [5050])           # 5003 은 시작 NPC 위치가 있어 알파에 걸친다
        self.assertNotIn(5050, self.ids(ah["items"]))
        self.assertNotIn("in_log_location_unknown", self.zq("베타")["also_here"])      # 프로필이 없으면 키가 없다

    # (h) 한도: limit 와 상한 안에서 not_shown 과 이유(limit 가 상한보다 작으면 limit, 크면 cap)
    def test_limit_and_not_shown(self):
        with mock.patch.object(LM.LocalServer, "ALSO_HERE_MAX", 6):
            ah = self.zq("베타")["also_here"]
            self.assertEqual(ah["shown"], 6)
            self.assertEqual(len(ah["items"]), 6)
            self.assertEqual(ah["not_shown"], ah["total"] - 6)
            self.assertEqual(ah["not_shown_reason"], "cap")                         # limit 를 올려도 늘지 않는 상한
            self.assertIn("limit 를 올려도 늘지 않는다", ah["cap_note"])
            self.assertIn("6건", ah["cap_note"])
            self.assertEqual(self.zq("베타", limit=6)["also_here"]["not_shown_reason"], "cap")
            two = self.zq("베타", limit=2)["also_here"]
            self.assertEqual(two["shown"], 2)
            self.assertEqual(two["not_shown_reason"], "limit")                      # limit 를 올리면 늘어난다
            self.assertNotIn("cap_note", two)
            self.assertEqual(two["total"], ah["total"])                            # 전체 수는 항상 드러난다
        full = self.zq("베타")["also_here"]
        self.assertNotIn("not_shown", full)
        self.assertNotIn("cap_note", full)
        self.assertEqual(full["shown"], full["total"])

    # (i) 12KB: 후보가 있으면 also_here 최소 건수를 key_quests 보다 먼저 확보하고, 못 실은 것은 이유 size
    def test_size_budget_reserves_also_here_before_key_quests(self):
        base = self.plain("베타", raw=True)
        with mock.patch.object(LM, "MAX_TEXT_BYTES", len(base.encode("utf-8")) + 1800):
            r = self.zq("베타", raw=True)
            z = json.loads(r)
            self.assertLessEqual(len(r.encode("utf-8")), len(base.encode("utf-8")) + 1800)
            ah = z["also_here"]
            self.assertGreaterEqual(ah["shown"], LM.LocalServer.ALSO_HERE_RESERVE)       # 먼저 확보한 건수
            self.assertEqual(ah["shown"], len(ah["items"]))
            self.assertLess(ah["shown"], ah["total"])
            self.assertEqual(ah["not_shown_reason"], "size")
            self.assertIn("retry_hint", ah)
            self.assertEqual(ah["total"] - ah["shown"], ah["not_shown"])
            self.assertEqual(z["shown"], len(z["key_quests"]))                              # shown 과 목록 길이가 같다
            self.assertTrue(z["truncated_by_size"])
            self.assertEqual(z["not_shown"], z["total_quests"] - z["shown"])
        b, z = json.loads(self.plain("베타", raw=True)), self.zq("베타")                  # 한도에 여유가 있으면 기존 목록은 그대로
        self.assertEqual(z["key_quests"], b["key_quests"])
        self.assertEqual(z.get("not_shown"), b.get("not_shown"))

    # (j) 새 키만 빼면 기존 응답과 같다(프로필 없음)
    def test_response_is_identical_except_the_new_key(self):
        for zone in ("알파", "베타", "감마"):
            with_ah, base = json.loads(self.zq(zone, raw=True)), self.plain(zone)
            with_ah.pop("also_here", None)
            self.assertEqual(with_ah, base, zone)
        self.assertEqual(self.zq("감마", raw=True), self.plain("감마", raw=True))             # 후보가 없으면 바이트까지 같다

    def test_key_position_is_before_key_quests(self):
        """also_here 는 key_quests 바로 앞이다(사전 조회 블록 6KB 에서 뒤쪽이 잘려도 also_here 가 남는다). 기존 키의 상대 순서는 그대로."""
        z = self.zq("베타")
        keys = list(z)
        self.assertEqual(keys.index("also_here") + 1, keys.index("key_quests"))
        rest = [k for k in keys if k != "also_here"]
        self.assertEqual(rest, list(self.plain("베타")))

    # (k) 호환: 위치·시작/완료 열·목표 표가 없는 DB 에서도 오류 없이 기존 응답과 같다
    def test_old_dbs_are_unchanged(self):
        for name, kw in (("noloc", {"locations": "empty"}), ("nocols", {"entity_cols": False}), ("noobj", {"objective_table": False})):
            db = self.dir / f"{name}.sqlite"
            make_db(db, **kw)
            z = self.zq("베타", db=db)
            if name == "noobj":
                self.assertIn(5001, self.ids(z["also_here"]["items"]))
                self.assertNotIn(5002, self.ids(z["also_here"]["items"]))           # 목표 NPC 근거가 없으면 목표로는 찾지 못한다
            else:
                self.assertNotIn("also_here", z, name)
                self.assertEqual(z, self.plain("베타", db=db), name)

    def test_zero_candidates_leaves_no_key_and_survives_missing_tables(self):
        self.assertNotIn("also_here", self.zq("감마"))
        db = self.dir / "empty.sqlite"
        con = sqlite3.connect(db)
        con.executescript("CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT); "
                          "CREATE TABLE areas(kind TEXT, id INTEGER, name_ko TEXT, name_en TEXT, parent_id INTEGER, continent_id INTEGER, "
                          "exploration_level INTEGER, faction_group_mask INTEGER, flags INTEGER, PRIMARY KEY(kind, id)); "
                          "INSERT INTO areas VALUES ('area', 1, '빈 땅', 'Empty', NULL, 0, 0, 0, 0); "
                          "CREATE TABLE quests(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, level INTEGER, min_level INTEGER, "
                          "race_mask INTEGER, class_mask INTEGER, zone_id INTEGER, starter_kind TEXT, starter_id INTEGER, ender_kind TEXT, "
                          "ender_id INTEGER, next_quest INTEGER, objectives_en TEXT, objectives_ko TEXT, pre_quest_group TEXT, "
                          "pre_quest_single TEXT, origin TEXT, exclusive_to TEXT);")
        con.commit()
        con.close()
        z = self.zq("빈 땅", db=db)
        self.assertNotIn("also_here", z)
        self.assertEqual(z["total_quests"], 0)


def add_quest(con, qid, nm, lv, zone, st, en, pre=(), nxt=None, excl="[]", mask=0) -> None:
    """합성 DB 에 퀘스트 한 줄(make_db 와 같은 열)."""
    vals = [qid, nm, f"Quest {qid}", lv, 1, mask, None, zone, "npc", st, "npc", en, nxt, '["Do it."]', f'["{nm} 목표 문장입니다."]', "[]",
            json.dumps(list(pre)), "base", excl, json.dumps({"npc": [st], "object": [], "item": []}), json.dumps({"npc": [en], "object": []})]
    con.execute(f"INSERT INTO quests VALUES ({','.join('?' * len(vals))})", vals)


class AlsoHereBudget(Base):
    """12KB 한도에서 also_here 최소 건수 확보, 포에버 메모 꼬리까지 센 실제 크기, 항목 필드."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        con = sqlite3.connect(cls.db)
        for i in range(60):                                        # 분류가 베타인 퀘스트 60개: limit 가 크면 key_quests 가 12KB 를 채운다
            add_quest(con, 6000 + i, f"베타 일 {i}", 15 + i % 10, B, 9001, 9002)
        add_quest(con, 5200, "선행 알파 일", 20, A, 9001, 9001)                     # 알파 일(베타와 무관)
        add_quest(con, 5201, "막힌 베타 일", 20, A, 9001, 9002, pre=[5200])          # 5200 이 끝나야 받는다(이 지역에서 완료)
        con.execute("UPDATE quests SET exclusive_to='[5002,5009]' WHERE id=5001")      # 택일 퀘스트
        con.commit()
        cls.db_fn = cls.dir / "fn.sqlite"                           # 같은 DB + 포에버 메모(꼬리가 큰 경우)
        shutil.copyfile(cls.db, cls.db_fn)
        fc = sqlite3.connect(cls.db_fn)
        fc.execute("CREATE TABLE forever_notes(kind TEXT, id INTEGER, ord INTEGER, note_id TEXT, note TEXT, status TEXT, page TEXT)")
        for i in range(3):
            fc.execute("INSERT INTO forever_notes VALUES ('quest', ?, ?, ?, ?, 'verified', 'p')", (6005 + 10 * i, i, f"n{i}", "메모 문장입니다. " * 25))
        fc.commit()
        fc.close()
        con.close()

    def raw(self, zone="베타", db=None, **kw) -> str:
        return self.zq(zone, db=db, raw=True, **kw)

    def check_invariants(self, z: dict, txt: str, limit: int, label: str) -> None:
        self.assertLessEqual(len(txt.encode("utf-8")), LM.MAX_TEXT_BYTES, label)
        self.assertNotIn("truncated", z, label)                                  # 어디에서도 반으로 잘리지 않는다
        self.assertEqual(z["shown"], len(z["key_quests"]), label)                  # shown 과 목록 길이가 같다
        self.assertGreater(len(z["key_quests"]), 0, label)
        ah = z.get("also_here")
        if ah and ah["total"] > 0:
            cap = min(limit, LM.LocalServer.ALSO_HERE_MAX)
            self.assertGreaterEqual(len(ah.get("items", [])), min(2, cap, ah["total"]), label)   # 후보가 있으면 최소 2건
            self.assertEqual(ah["shown"], len(ah.get("items", [])), label)
            self.assertEqual(len(ah.get("items", [])) + ah.get("not_shown", 0), ah["total"], label)

    def test_large_limit_never_starves_also_here(self):
        log = self.profile("b1", log=[(5002, "3/8 베타 늑대 처치")], done=[5012])
        for pr_name, pr in (("none", None), ("log", log)):
            for fac in ("Alliance", "Horde"):
                for limit in (1, 3, 5, 8, 12, 15, 18, 20, 25, 30):
                    txt = self.raw(profile=pr, faction=fac, limit=limit)
                    self.check_invariants(json.loads(txt), txt, limit, f"{pr_name} {fac} limit={limit}")
        big = json.loads(self.raw(limit=30))
        self.assertTrue(big["truncated_by_size"])                                # key_quests 는 한도까지 채워진다
        self.assertGreaterEqual(big["also_here"]["shown"], LM.LocalServer.ALSO_HERE_RESERVE)
        self.assertEqual(big["also_here"]["not_shown_reason"], "size" if big["also_here"]["shown"] < 6 else "cap")

    def test_in_log_items_keep_priority_over_key_quests(self):
        log = self.profile("b2", log=[(5002, "3/8 베타 늑대 처치"), (5109, "0/1 베타 대리인과 대화"), (5100, "0/1 베타 대리인과 대화"),
                                      (5101, "0/1 베타 대리인과 대화"), (5102, "0/1 베타 대리인과 대화")])
        txt = self.raw(profile=log, limit=30)
        z = json.loads(txt)
        self.check_invariants(z, txt, 30, "log")
        got = {x["id"] for x in z["also_here"]["items"] if x.get("state")}
        self.assertEqual(got, {5002, 5109, 5100, 5101, 5102})                    # 일지의 퀘스트는 모두 먼저 실린다

    def test_forever_note_tail_is_counted_in_the_budget(self):
        """포에버 메모(꼬리)가 붙어도 도구 응답이 12KB 안이고 key_quests 가 반으로 잘리지 않는다(shown 과 목록 길이 일치)."""
        plain = self.raw(limit=30)
        for limit in (15, 20, 30):
            txt = self.call_text("베타", self.db_fn, limit)
            z = json.loads(txt)
            self.check_invariants(z, txt, limit, f"forever limit={limit}")
            self.assertIn("forever_note", z)
            self.assertEqual(list(z)[-2:], ["forever_note_use", "forever_note"])
        self.assertNotIn("forever_note", json.loads(plain))

    def call_text(self, zone, db, limit) -> str:
        srv = LM.LocalServer(db, faction="Alliance")
        r = srv.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                        "params": {"name": "local_zone_quests", "arguments": {"zone": zone, "level": 20, "limit": limit}}})["result"]
        self.assertFalse(r["isError"])
        return r["content"][0]["text"]

    def test_items_carry_the_same_fields_as_key_quests(self):
        prof = self.profile("b3", done=[])
        with mock.patch.object(LM.LocalServer, "ALSO_HERE_MAX", 30), mock.patch.object(LM, "MAX_TEXT_BYTES", 10 ** 6):      # 크기 한도 없이 항목 필드만 본다
            items = {x["id"]: x for x in self.zq("베타", profile=prof, level=20)["also_here"]["items"]}
        self.assertEqual(items[5001]["exclusive_with"], [5002, 5009])                # 택일
        self.assertTrue(items[5001]["chain_start"])                                  # 선행 퀘스트가 없는 시작점
        self.assertTrue(items[5004]["chain_start"])                                  # 연퀘 첫 단계
        self.assertEqual(items[5004]["next_quest"]["id"], 5005)
        self.assertEqual(items[5004]["next_quest"]["display_name"], "긴 이야기")
        self.assertEqual(items[5201]["blocked_by"][0]["id"], 5200)
        self.assertEqual(items[5201]["blocked_mode"], "any")
        self.assertIs(items[5201]["available"], False)
        self.assertNotIn("exclusive_with", items[5002])
        self.assertNotIn("next_quest", items[5002])
        self.assertEqual(items[5004]["next_quest"].keys(), {"kind", "id", "name_ko", "display_name"})

    # ---- 사전 조회 블록(6KB)용 줄임: also_here 는 key_quests 앞에 있어 6KB 에서 key_quests 쪽이 잘리므로 앞 3건만 싣고 못 실은 수를 밝힌다
    def block(self, body: str) -> str:
        tool = "mcp__wowlocal__local_zone_quests"
        call = PF.Call(tool, {"zone": "베타", "limit": 8}, "베타", ok=True, body=PF._trim_for_block(tool, body))
        return PF.PrefetchResult(calls=[call]).prompt_block()

    def test_trim_keeps_first_items_and_reports_the_rest(self):
        body = self.raw(limit=8)
        z = json.loads(body)
        self.assertGreater(len(z["also_here"]["items"]), PF.ZONE_BLOCK_ALSO_HERE)
        t = json.loads(PF._trim_zone_quests(body))
        box = t["also_here"]
        self.assertEqual([x["id"] for x in box["items"]], [x["id"] for x in z["also_here"]["items"]][:PF.ZONE_BLOCK_ALSO_HERE])
        self.assertEqual(box["shown"], PF.ZONE_BLOCK_ALSO_HERE)
        self.assertEqual(box["not_shown"], box["total"] - box["shown"])
        self.assertEqual(box["not_shown_reason"], "block")
        self.assertTrue(all("objectives" not in x for x in box["items"]))
        self.assertEqual(t["key_quests"], z["key_quests"])                           # 주 목록은 그대로
        self.assertEqual(list(t).index("also_here") + 1, list(t).index("key_quests"))
        for small in (self.raw("감마"), "not json"):                                  # also_here 가 없거나 JSON 이 아니면 그대로
            self.assertEqual(PF._trim_zone_quests(small), small)

    def test_block_keeps_also_here_when_the_tail_is_cut(self):
        block = self.block(self.raw(limit=8))
        self.assertLessEqual(len(block.encode("utf-8")), PF.MAX_BLOCK_BYTES)
        self.assertIn('"also_here"', block)
        for qid in (5001, 5002, 5004):
            self.assertIn(f'"id":{qid}', block)


class Harness(unittest.TestCase):
    ZONE_QS = ["그늘숲에서 할 수 있는 퀘스트 뭐 있어?", "지금 위치에서 할 퀘스트 알려줘", "이 지역 퀘스트 추천해줘", "여기서 깰만한 퀘스트 있어?",
               "스톰윈드에서 받을 퀘스트 알려줘"]
    OTHER_QS = ["호드 전사 퀘스트 선행이 뭐야", "엘윈 숲 퀘스트 목록", "이 근처 던전 어디야", "마나 물약 얼마야", "장의사의 신부 완료했어?",
                "여기서 파는 물약이 뭐야", "보상 반지 어디서 팔아?"]

    def test_notice_only_for_zone_quest_questions(self):
        for t in self.ZONE_QS:
            h = C.harness_for({"text": t})
            self.assertEqual(h.count(C.ZONE_QUEST_NOTICE), 1, t)
            # 기본 하네스는 그대로, 꼬리만(퀘스트 답 골격 뒤에 온다)
            self.assertEqual(h, C.harness_prompt(C.plan_for(t).categories, C.plan_for(t).mode) + C.QUEST_SHAPE_NOTICE + C.ZONE_QUEST_NOTICE, t)
        for t in self.OTHER_QS:
            self.assertNotIn(C.ZONE_QUEST_NOTICE, C.harness_for({"text": t}), t)
        self.assertNotIn(C.ZONE_QUEST_NOTICE, C.harness_for({"text": "퀘스트"}))

    def test_notice_is_short_and_names_the_field(self):
        self.assertLessEqual(len(C.ZONE_QUEST_NOTICE), 220)
        for w in ("also_here", "starter.zone", "not_shown"):
            self.assertIn(w, C.ZONE_QUEST_NOTICE)

    def test_no_eval_question_triggers_the_notice(self):
        d = json.loads((HERE / "bench" / "eval_capability.json").read_text(encoding="utf-8"))
        hits = [q["id"] for q in d["questions"] if C.zone_quest_signal(q["question"])]
        self.assertEqual(hits, [])

    def test_tools_and_base_prompt_definitions_unchanged(self):
        def sha(tools):
            return hashlib.sha256(json.dumps(tools, ensure_ascii=False, sort_keys=False).encode()).hexdigest()
        self.assertEqual(sha(LM.TOOLS[:-2]), TS.TOOLS_SHA256_WITH_RECIPE_RANGE)
        self.assertEqual(sha(LM.TOOLS[:-1]), TS.TOOLS_SHA256_WITH_QUEST_SERIES)
        self.assertEqual(sha(LM.TOOLS), TS.TOOLS_SHA256_WITH_WOWF_IO)


REAL = Path(os.environ.get("WOWF_REAL_DB") or HERE.parents[1] / "data" / "db" / "local.sqlite")


@unittest.skipUnless(REAL.is_file(), "로컬 DB(data/db/local.sqlite 또는 WOWF_REAL_DB)가 없으면 건너뜀")
class RealDb(unittest.TestCase):
    """실제 DB(읽기 전용) + 합성 프로필. 「실종된 사신」 1241~1250 은 분류 지역이 스톰윈드(1519)이고 1243~1245 는 그늘숲(10) NPC(순찰대원 바커스 840)가 관여한다."""

    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="wowf_also_real_"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def zq(self, profile=None, zone="그늘숲", faction="Alliance", level=28, limit=15):
        srv = LM.LocalServer(REAL, faction=faction, profile=profile)
        r = srv.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                        "params": {"name": "local_zone_quests", "arguments": {"zone": zone, "level": level, "limit": limit}}})["result"]
        self.assertFalse(r["isError"], r["content"][0]["text"])
        return json.loads(r["content"][0]["text"]), len(r["content"][0]["text"].encode("utf-8"))

    def test_missing_diplomat_step_appears_in_duskwood(self):
        z, size = self.zq()
        self.assertLessEqual(size, LM.MAX_TEXT_BYTES)
        keys = {q["id"] for q in z["key_quests"]}
        self.assertFalse(keys & {1241, 1242, 1243, 1244, 1245})                    # 분류 지역이 스톰윈드라 기존 목록에는 없다
        by = {x["id"]: x for x in z["also_here"]["items"]}
        self.assertIn(1243, by)                                                    # 완료 NPC 순찰대원 바커스(그늘숲)
        self.assertEqual(by[1243]["basis"], "ender")
        self.assertEqual(by[1243]["starter"]["zone"], "스톰윈드")                   # 받은 곳
        self.assertEqual(by[1243]["ender"]["zone"], "그늘숲")
        self.assertEqual(by[1243]["more_steps_here"], 2)                           # 1244, 1245 는 같은 연퀘의 이어진 단계
        self.assertFalse(set(by) & {1244, 1245})

    def test_synthetic_log_puts_the_step_on_top(self):
        prof = TQP.write_profile(self.dir / "r1.json", [(1243, 0, "0/1 순찰대원 바커스에게 쪽지 전달")], done=[1241, 1242])
        z, _ = self.zq(profile=prof)
        top = z["also_here"]["items"][0]
        self.assertEqual((top["id"], top["state"]), (1243, "in_log"))
        self.assertEqual(top["progress"]["remaining"], ["0/1 순찰대원 바커스에게 쪽지 전달"])
        mid = TQP.write_profile(self.dir / "r2.json", [(1244, 0, "")], done=[1241, 1242, 1243])        # 일지에 1244: 그 단계가 맨 위
        z2, _ = self.zq(profile=mid)
        self.assertEqual(z2["also_here"]["items"][0]["id"], 1244)
        self.assertEqual(z2["also_here"]["items"][0]["state"], "in_log")
        past = TQP.write_profile(self.dir / "r3.json", [], done=[1241, 1242, 1243, 1244, 1245])      # 모두 완료: 안 나온다
        z3, _ = self.zq(profile=past)
        self.assertFalse({1243, 1244, 1245} & {x["id"] for x in (z3.get("also_here") or {}).get("items", [])})

    def test_large_limit_keeps_the_missing_diplomat_without_a_profile(self):
        """프로필이 없어도 limit 를 크게 불러도 「실종된 사신」이 also_here 에 남는다(key_quests 가 12KB 를 채워도 최소 건수를 먼저 확보)."""
        for limit in (8, 15, 20, 30):
            z, size = self.zq(limit=limit)
            self.assertLessEqual(size, LM.MAX_TEXT_BYTES, limit)
            self.assertEqual(z["shown"], len(z["key_quests"]), limit)
            self.assertIn(1243, {x["id"] for x in z["also_here"]["items"]}, limit)
            self.assertGreaterEqual(z["also_here"]["shown"], 3, limit)

    def test_forever_tail_does_not_cut_key_quests_in_darnassus(self):
        """다르나서스(순찰 NPC 퀘스트와 포에버 메모가 함께 붙는 경우): shown 이 목록 길이와 같고 반으로 잘리지 않는다."""
        for limit in (8, 15, 20, 30):
            z, size = self.zq(zone="다르나서스", level=28, limit=limit)
            self.assertLessEqual(size, LM.MAX_TEXT_BYTES, limit)
            self.assertNotIn("truncated", z, limit)
            self.assertEqual(z["shown"], len(z["key_quests"]), limit)

    def test_zone_sweep_never_starves_also_here(self):
        """지역 9곳(환경변수 WOWF_FULL_SWEEP=1 이면 위치가 있는 모든 지역) x limit 8/15/30 x 프로필 유무 x 진영 2: 후보가 있으면 also_here 최소 2건, 12KB 이내, 목록 길이와 shown 일치."""
        zones = ["그늘숲", "스톰윈드", "가시덤불 골짜기", "엘윈 숲", "다르나서스", "던 모로", "저습지", "불모의 땅", "제프라스 섬"]
        if os.environ.get("WOWF_FULL_SWEEP"):                      # 위치가 있는 모든 지역(약 90곳, 5분 안팎)
            con = sqlite3.connect(f"file:{REAL.as_posix()}?mode=ro", uri=True)
            zones = [r[0] for r in con.execute("SELECT DISTINCT a.name_ko FROM areas a JOIN locations l ON l.area_id = a.id "
                                                "WHERE a.kind = 'area' AND a.name_ko IS NOT NULL ORDER BY a.id")]
            con.close()
        prof = TQP.write_profile(self.dir / "sw.json", [(1243, 0, "0/1 쪽지 전달")], done=[1241, 1242, 1274])
        seen_also = 0
        for fac in ("Alliance", "Horde"):
            for pr in (None, prof):
                srv = LM.LocalServer(REAL, faction=fac, profile=pr)
                for zone in zones:
                    for limit in (8, 15, 30):
                        r = srv.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                        "params": {"name": "local_zone_quests", "arguments": {"zone": zone, "level": 30, "limit": limit}}})["result"]
                        if r["isError"]:
                            continue
                        txt = r["content"][0]["text"]
                        z = json.loads(txt)
                        lab = f"{fac} {'prof' if pr else 'none'} {zone} limit={limit}"
                        self.assertLessEqual(len(txt.encode("utf-8")), LM.MAX_TEXT_BYTES, lab)
                        self.assertNotIn("truncated", z, lab)
                        self.assertEqual(z["shown"], len(z["key_quests"]), lab)
                        ah = z.get("also_here")
                        if ah and ah["total"] > 0:
                            seen_also += 1
                            self.assertGreaterEqual(len(ah.get("items", [])), min(2, limit, ah["total"]), lab)
                            self.assertEqual(len(ah.get("items", [])) + ah.get("not_shown", 0), ah["total"], lab)
        self.assertGreater(seen_also, 60 if len(zones) < 20 else 600)

    def test_prefetch_block_keeps_also_here_in_stormwind(self):
        tool = "mcp__wowlocal__local_zone_quests"
        srv = LM.LocalServer(REAL, faction="Alliance")
        r = srv.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                        "params": {"name": "local_zone_quests", "arguments": {"zone": "스톰윈드", "level": 28, "limit": PF.ZONE_QUEST_LIMIT}}})["result"]
        body = r["content"][0]["text"]
        ids = [x["id"] for x in json.loads(body)["also_here"]["items"]][:PF.ZONE_BLOCK_ALSO_HERE]
        call = PF.Call(tool, {"zone": "스톰윈드"}, "스톰윈드", ok=True, body=PF._trim_for_block(tool, body))
        block = PF.PrefetchResult(calls=[call]).prompt_block()
        self.assertLessEqual(len(block.encode("utf-8")), PF.MAX_BLOCK_BYTES)
        for qid in ids:
            self.assertIn(f'"id":{qid},', block)                                   # also_here 항목이 블록에 남는다
        self.assertGreaterEqual(block[block.index('"key_quests"'):].count('"chain_start"'), 3)      # 주 목록도 몇 건은 남는다

    def test_stormwind_question_keeps_existing_list_and_size_limit(self):
        z, size = self.zq(zone="스톰윈드")
        self.assertLessEqual(size, LM.MAX_TEXT_BYTES)
        self.assertGreater(len(z["key_quests"]), 5)


if __name__ == "__main__":
    unittest.main()
