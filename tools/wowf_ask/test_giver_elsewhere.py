"""받는 곳과 하는 곳이 다른 퀘스트(local_zone_quests 의 also_here) 시험. 합성 DB·합성 프로필만 쓴다(계정, 캐릭터 정보 없음). 네트워크, LLM 없음.

증상: 퀘스트 분류 지역(quests.zone_id)이 스톰윈드인 「실종된 사신」은 그늘숲 NPC가 완료·시작하는 단계가 있어도 그늘숲 지역 퀘스트 목록에 안 나왔다.
key_quests 는 zone_id 기준을 그대로 두고, 다른 지역으로 분류됐지만 이 지역 NPC(시작·완료·목표)가 있는 퀘스트를 also_here 에 따로 싣는다.
실제 DB(WOWF_REAL_DB 또는 data/db/local.sqlite, 읽기 전용)가 있으면 그늘숲 사례를 합성 프로필로 확인한다.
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

import categories as C  # noqa: E402
import local_mcp as LM  # noqa: E402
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

    # (h) 한도: limit 와 상한 안에서 not_shown 과 이유
    def test_limit_and_not_shown(self):
        with mock.patch.object(LM.LocalServer, "ALSO_HERE_MAX", 6):
            ah = self.zq("베타")["also_here"]
            self.assertEqual(ah["shown"], 6)
            self.assertEqual(len(ah["items"]), 6)
            self.assertEqual(ah["not_shown"], ah["total"] - 6)
            self.assertEqual(ah["not_shown_reason"], "limit")
            self.assertEqual(self.zq("베타", limit=2)["also_here"]["shown"], 2)
        full = self.zq("베타")["also_here"]
        self.assertNotIn("not_shown", full)
        self.assertEqual(full["shown"], full["total"])

    # (i) 12KB: 기존 key_quests 는 그대로, 남는 바이트만 쓰고 못 실은 것은 이유 size
    def test_size_budget_leaves_key_quests_untouched(self):
        base = self.plain("베타", raw=True)
        with mock.patch.object(LM, "MAX_TEXT_BYTES", len(base.encode("utf-8")) + 700):
            b = json.loads(self.plain("베타", raw=True))
            r = self.zq("베타", raw=True)
            z = json.loads(r)
            self.assertLessEqual(len(r.encode("utf-8")), len(base.encode("utf-8")) + 700)
            self.assertEqual(z["key_quests"], b["key_quests"])                     # 프로필이 없으면 기존 목록 불변
            self.assertEqual(z.get("not_shown"), b.get("not_shown"))
            self.assertEqual(z.get("truncated_by_size"), b.get("truncated_by_size"))
            ah = z["also_here"]
            self.assertLess(ah["shown"], ah["total"])
            self.assertEqual(ah["not_shown_reason"], "size")
            self.assertEqual(ah["total"] - ah["shown"], ah["not_shown"])

    # (j) 새 키만 빼면 기존 응답과 같다(프로필 없음)
    def test_response_is_identical_except_the_new_key(self):
        for zone in ("알파", "베타", "감마"):
            with_ah, base = json.loads(self.zq(zone, raw=True)), self.plain(zone)
            with_ah.pop("also_here", None)
            self.assertEqual(with_ah, base, zone)
        self.assertEqual(self.zq("감마", raw=True), self.plain("감마", raw=True))             # 후보가 없으면 바이트까지 같다
        self.assertEqual(list(json.loads(self.zq("베타", raw=True)))[-1], "also_here")

    def test_key_position_is_before_roaming_note(self):
        z = self.zq("베타")
        self.assertEqual(list(z).index("also_here"), len(z) - 1)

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


class Harness(unittest.TestCase):
    ZONE_QS = ["그늘숲에서 할 수 있는 퀘스트 뭐 있어?", "지금 위치에서 할 퀘스트 알려줘", "이 지역 퀘스트 추천해줘", "여기서 깰만한 퀘스트 있어?",
               "스톰윈드에서 받을 퀘스트 알려줘"]
    OTHER_QS = ["호드 전사 퀘스트 선행이 뭐야", "엘윈 숲 퀘스트 목록", "이 근처 던전 어디야", "마나 물약 얼마야", "장의사의 신부 완료했어?",
                "여기서 파는 물약이 뭐야", "보상 반지 어디서 팔아?"]

    def test_notice_only_for_zone_quest_questions(self):
        for t in self.ZONE_QS:
            h = C.harness_for({"text": t})
            self.assertEqual(h.count(C.ZONE_QUEST_NOTICE), 1, t)
            self.assertEqual(h, C.harness_prompt(C.plan_for(t).categories, C.plan_for(t).mode) + C.ZONE_QUEST_NOTICE, t)    # 기본 하네스는 그대로, 꼬리만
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

    def test_stormwind_question_keeps_existing_list_and_size_limit(self):
        z, size = self.zq(zone="스톰윈드")
        self.assertLessEqual(size, LM.MAX_TEXT_BYTES)
        self.assertGreater(len(z["key_quests"]), 5)


if __name__ == "__main__":
    unittest.main()
