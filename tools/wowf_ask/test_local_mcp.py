"""local_mcp(wowlocal) 테스트. 네트워크 없이 tools/wowf_db 테스트 표본으로 작은 SQLite 를 만들어 서버를 subprocess 로 띄운다."""
import json
import os
import shutil
import sqlite3
import subprocess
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

SERVER = ["-m", "wask.local_mcp"]          # 자식은 모듈로 실행한다(작업 폴더가 코드 폴더이면 wask 를 찾는다)


def run_server(db, messages, timeout=20):
    payload = "".join((m if isinstance(m, str) else json.dumps(m, ensure_ascii=False)) + "\n" for m in messages)
    p = subprocess.run([sys.executable, "-X", "utf8", *SERVER, "--db", str(db)], input=payload.encode("utf-8"),
                       capture_output=True, timeout=timeout, cwd=str(HERE))
    return p.returncode, {r.get("id"): r for r in (json.loads(x) for x in p.stdout.decode("utf-8").splitlines() if x.strip())}


def call(i, name, arguments=None):
    return {"jsonrpc": "2.0", "id": i, "method": "tools/call", "params": {"name": name, "arguments": arguments or {}}}


INIT = [{"jsonrpc": "2.0", "id": 0, "method": "initialize",
         "params": {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"}]


def text(resp):
    return resp["result"]["content"][0]["text"]


def body(resp):
    assert not resp["result"]["isError"], text(resp)
    return json.loads(text(resp))


class TestLocalMcp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="wowf_local_"))
        cls.db = cls.dir / "local.sqlite"
        t = B.transform(dict(TB.RAW), log=lambda *a: None)
        B.write_sqlite(t, {"source": "QuestieDB", "source_sha": TB.SHA, "schema": 1}, cls.db)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def test_protocol_and_tools(self):
        rc, r = run_server(self.db, INIT + [{"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                                            {"jsonrpc": "2.0", "id": 2, "method": "nope"}, "not json"])
        self.assertEqual(rc, 0)
        self.assertEqual(r[0]["result"]["protocolVersion"], "2025-03-26")
        self.assertEqual(r[0]["result"]["serverInfo"]["name"], "wowlocal")
        self.assertTrue({"local_search", "local_get", "local_quest", "local_npc", "local_item"}
                        <= {t["name"] for t in r[1]["result"]["tools"]})
        self.assertEqual(r[2]["error"]["code"], -32601)
        self.assertEqual(r[None]["error"]["code"], -32700)

    def test_queries(self):
        rc, r = run_server(self.db, INIT + [
            call(1, "local_npc", {"name": "Marshal Dughan"}),
            call(2, "local_search", {"query": "더그"}),
            call(3, "local_quest", {"id": 7}),
            call(4, "local_item", {"name": "리넨"}),
            call(5, "local_get", {"kind": "npc", "id": 240}),
            call(6, "local_search", {"query": "marshal", "kind": "npc"}),
            call(7, "local_quest", {"name": "A Rogue's Deal"}),
        ])
        n = body(r[1])
        self.assertEqual((n["id"], n["name_ko"], n["source"]), (240, "치안대장 더그한", "QuestieDB@aaaaaaa"))
        self.assertEqual(n["locations"], [{"ui_map_id": 1429, "x": 42.11, "y": 65.93}])
        self.assertEqual([x["id"] for x in n["drops"]], [2589])
        s = body(r[2])
        self.assertEqual([(x["kind"], x["id"]) for x in s["results"]], [("npc", 240)])
        q = body(r[3])
        self.assertEqual(q["starters"][0]["id"], 197)
        self.assertEqual(q["starters"][0]["loc"][0]["ui_map_id"], 1429)
        self.assertEqual([x["id"] for x in q["reward_items"]], [3825])
        self.assertEqual(q["pre_quests"][0]["id"], 783)
        self.assertTrue(q["pre_quests"][0]["missing"])
        it = body(r[4])
        self.assertEqual(it["id"], 2589)
        self.assertEqual({x["id"] for x in it["dropped_by_npcs"]}, {197, 240})
        self.assertNotIn("quality", it)                              # QuestieDB 만 있는 DB: 품질 없음 + 안내
        self.assertIn("품질은 로컬 DB", it["note"])
        g = body(r[5])
        self.assertEqual(g["data"]["name_en"], "Marshal Dughan")
        self.assertEqual(len(body(r[6])["results"]), 2)               # 영어 부분 일치(대소문자 무시)
        q8 = body(r[7])
        self.assertNotIn("name_ko", q8)                               # 한국어 없으면 비움(영어 대체 없음)
        self.assertEqual(q8["trigger_locations"][0]["ui_map_id"], 1429)

    def test_injection_and_wildcards(self):
        rc, r = run_server(self.db, INIT + [
            call(1, "local_search", {"query": "%"}),
            call(2, "local_search", {"query": "_"}),
            call(3, "local_npc", {"name": "x' OR 1=1 --"}),
            call(4, "local_search", {"query": "a" * 200}),
            call(5, "local_get", {"kind": "npcs; DROP TABLE npcs", "id": 1}),
            call(6, "local_quest", {"id": True}),
            call(7, "local_npc", {"id": 240}),
        ])
        self.assertEqual(body(r[1])["count"], 0)
        self.assertEqual(body(r[2])["count"], 0)
        for i in (3, 4, 5, 6):
            self.assertTrue(r[i]["result"]["isError"], i)
        self.assertEqual(body(r[7])["id"], 240)                       # 표가 그대로 있다

    def test_read_only(self):
        before = self.db.stat().st_mtime_ns
        d = LM.LocalDb(self.db)
        with self.assertRaises(sqlite3.Error):
            d.con().execute("DELETE FROM npcs")
        self.assertEqual(self.db.stat().st_mtime_ns, before)

    def test_missing_db(self):
        rc, r = run_server(self.dir / "nope.sqlite", INIT + [call(1, "local_search", {"query": "x"})])
        self.assertTrue(r[1]["result"]["isError"])
        self.assertFalse((self.dir / "nope.sqlite").exists())

    def test_fit_caps_12kb(self):
        res = {"source": "QuestieDB@x", "items": [{"name": "가" * 50, "id": i} for i in range(2000)]}
        out = LM.fit(res)
        self.assertLessEqual(len(out.encode("utf-8")), LM.MAX_TEXT_BYTES)
        self.assertTrue(json.loads(out)["truncated"])
        big = LM.fit({"s": "가" * 10000})
        self.assertLessEqual(len(big.encode("utf-8")), LM.MAX_TEXT_BYTES)


class TestFaction(unittest.TestCase):
    """진영 필터. 표본 DB 에 호드 전용 퀘스트/같은 이름의 호드 NPC/공용 퀘스트를 더한다."""

    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="wowf_local_f_"))
        cls.db = cls.dir / "local.sqlite"
        t = B.transform(dict(TB.RAW), log=lambda *a: None)
        B.write_sqlite(t, {"source": "QuestieDB", "source_sha": TB.SHA, "schema": 1}, cls.db)
        con = sqlite3.connect(cls.db)
        con.execute("INSERT INTO quests(id, name_ko, name_en, race_mask, starters, enders) VALUES "
                    "(900, '호드 전용', 'Horde Only', 8589934770, '{\"npc\":[950]}', '{\"npc\":[950]}'),"
                    "(901, '공용 퀘스트', 'Shared Quest', 0, '{}', '{}'),"
                    "(902, '코볼트 소탕', 'Kobold Camp Cleanup H', 178, '{}', '{}'),"
                    "(903, '나엘 전용', 'NightElf Only', 8, '{}', '{}'),"
                    "(904, '타우렌 전용', 'Tauren Only', 32, '{}', '{}')")
        con.execute("INSERT INTO npcs(id, name_ko, name_en, friendly_to, quest_starts, quest_ends) VALUES "
                    "(950, '치안대장 더그한', 'Marshal Dughan', 'H', '[900]', '[]')")
        con.execute("UPDATE npcs SET quest_starts='[7,900,901]' WHERE id=240")
        con.execute("INSERT INTO names_ko VALUES ('quest',900,'호드 전용','Horde Only',1),"
                    "('quest',901,'공용 퀘스트','Shared Quest',1),('quest',902,'코볼트 소탕','Kobold Camp Cleanup H',1),"
                    "('npc',950,'치안대장 더그한','Marshal Dughan',1),"
                    "('quest',903,'나엘 전용','NightElf Only',1),('quest',904,'타우렌 전용','Tauren Only',1)")
        con.commit()
        con.close()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def run_f(self, messages, faction=None):
        args = [str(self.db)] + (["--faction", faction] if faction else [])
        payload = "".join(json.dumps(m, ensure_ascii=False) + "\n" for m in INIT + messages)
        p = subprocess.run([sys.executable, "-X", "utf8", *SERVER, "--db", *args], input=payload.encode("utf-8"),
                           capture_output=True, timeout=20, cwd=str(HERE))
        return {r.get("id"): r for r in (json.loads(x) for x in p.stdout.decode("utf-8").splitlines() if x.strip())}

    def test_classifiers(self):
        self.assertEqual(LM.quest_faction(0), "both")
        self.assertEqual(LM.quest_faction(None), "both")
        self.assertEqual(LM.quest_faction(4294967373), "Alliance")
        self.assertEqual(LM.quest_faction(8589934770), "Horde")
        self.assertEqual(LM.quest_faction(5), "Alliance")
        self.assertEqual(LM.quest_faction(130), "Horde")
        self.assertEqual(LM.quest_faction(77 | 178), "both")
        self.assertEqual(LM.quest_faction(1 << 40), "unknown")
        self.assertEqual([LM.npc_faction(v) for v in ("A", "H", "AH", None, "X")],
                         ["Alliance", "Horde", "both", "hostile", "unknown"])

    def test_no_faction_default(self):
        r = self.run_f([call(1, "local_search", {"query": "Marshal Dughan"}), call(2, "local_npc", {"id": 240})])
        s = body(r[1])
        self.assertNotIn("faction_filtered", s)
        self.assertEqual({x["id"] for x in s["results"]}, {240, 950})
        self.assertEqual({x["id"] for x in body(r[2])["quest_starts"]}, {7, 900, 901})

    def test_alliance_tool_arg(self):
        r = self.run_f([call(1, "local_search", {"query": "Marshal Dughan", "faction": "Alliance"}),
                        call(2, "local_npc", {"id": 240, "faction": "Alliance"}),
                        call(3, "local_search", {"query": "Dungeon Boss", "faction": "Alliance"}),
                        call(4, "local_npc", {"name": "Marshal Dughan", "faction": "Alliance"}),
                        call(5, "local_search", {"query": "x", "faction": "Elf"})])
        s = body(r[1])
        self.assertEqual([x["id"] for x in s["results"]], [240])
        self.assertEqual((s["faction_filtered"], s["viewer_faction"]), (1, "Alliance"))
        n = body(r[2])
        self.assertEqual({x["id"] for x in n["quest_starts"]}, {7, 901})      # 호드 전용 900 제외, 공용 유지
        self.assertEqual(n["faction_filtered"], 1)
        self.assertEqual({x["id"]: x["faction"] for x in n["quest_starts"]}, {7: "Alliance", 901: "both"})
        boss = body(r[3])["results"][0]
        self.assertEqual((boss["id"], boss["faction"]), (300, "hostile"))      # 몬스터는 제외하지 않음
        self.assertEqual(body(r[4])["id"], 240)
        self.assertTrue(r[5]["result"]["isError"])

    def test_server_arg_wins(self):
        r = self.run_f([call(1, "local_search", {"query": "Marshal Dughan", "faction": "Alliance"}),
                        call(2, "local_quest", {"name": "Kobold Camp Cleanup", "faction": "Alliance"}),
                        call(3, "local_quest", {"id": 7}),
                        call(4, "local_get", {"kind": "npc", "id": 240}),
                        call(5, "local_item", {"id": 3825}),
                        call(6, "local_quest", {"name": "A Rogue's Deal"})], faction="Horde")
        s = body(r[1])
        self.assertEqual([x["id"] for x in s["results"]], [950])
        self.assertEqual((s["viewer_faction"], s["faction_filtered"]), ("Horde", 1))
        q = body(r[2])
        self.assertEqual(q["id"], 902)                                         # 같은 이름의 얼라 퀘스트 7 은 제외
        q7 = body(r[3])                                                         # id 직접 조회: 제외 없이 표기
        self.assertEqual((q7["id"], q7["faction"], q7["opposite_faction"]), (7, "Alliance", True))
        g = body(r[4])["data"]
        self.assertEqual((g["faction"], g["opposite_faction"]), ("Alliance", True))
        it = body(r[5])
        self.assertEqual([x["id"] for x in it["reward_of_quests"]], [8])       # 보상 퀘스트 7(얼라) 제외
        self.assertEqual(it.get("sold_by", []), [])                           # 얼라 상인 240 제외
        self.assertEqual(it["faction_filtered"], 2)
        self.assertEqual(body(r[6])["faction"], "both")

    def run_r(self, messages, faction=None, race=None):
        extra = (["--faction", faction] if faction else []) + (["--race", race] if race else [])
        payload = "".join(json.dumps(m, ensure_ascii=False) + "\n" for m in INIT + messages)
        p = subprocess.run([sys.executable, "-X", "utf8", *SERVER, "--db", str(self.db), *extra],
                           input=payload.encode("utf-8"), capture_output=True, timeout=20, cwd=str(HERE))
        return {r.get("id"): r for r in (json.loads(x) for x in p.stdout.decode("utf-8").splitlines() if x.strip())}

    def test_race_ok(self):
        self.assertIs(LM.race_ok(0, 1), True)
        self.assertIs(LM.race_ok(4294967373, 8), True)        # 얼라 전체(+Forever 비트)
        self.assertIs(LM.race_ok(8589934770, 1), False)       # 호드 전체 → 인간 불가
        self.assertIs(LM.race_ok(8, 1), False)                # 나엘 전용 → 인간 불가
        self.assertIs(LM.race_ok(8, 8), True)
        self.assertEqual(LM.race_ok(1 << 32, 1), "unknown")   # 진영 비트만: 종족 판정 불가
        self.assertEqual(LM.race_ok(8, None), "unknown")
        self.assertEqual(LM.RACE_BITS["Scourge"], 16)

    def test_race_filter(self):
        q = {"query": "전용", "kind": "quest"}
        r = self.run_r([call(1, "local_search", dict(q, race="Human")),
                        call(2, "local_search", dict(q, race="Skyborne")),
                        call(3, "local_quest", {"id": 903, "race": "Human"}),
                        call(4, "local_search", q)])
        h = body(r[1])
        self.assertEqual((h["count"], h["race_filtered"], h["viewer_race"]), (0, 3, "Human"))
        self.assertNotIn("faction_filtered", h)
        u = body(r[2])
        self.assertEqual((u["count"], u["race_filtered"]), (3, 0))             # 모르는 토큰: 종족 필터 없음
        self.assertIn("race_note", u)
        d = body(r[3])                                                          # id 직접 조회: 표기만
        self.assertEqual((d["id"], d["race_ok"], d["opposite_race"]), (903, False, True))
        self.assertNotIn("race_filtered", body(r[4]))                           # 기본: 필터 없음

    def test_race_server_arg_wins_and_faction_combined(self):
        q = {"query": "전용", "kind": "quest"}
        r = self.run_r([call(1, "local_search", dict(q, race="Human"))], race="NightElf")
        ne = body(r[1])
        self.assertEqual([x["id"] for x in ne["results"]], [903])
        self.assertEqual((ne["viewer_race"], ne["race_filtered"], ne["results"][0]["race_ok"]), ("NightElf", 2, True))
        r = self.run_r([call(1, "local_search", q)], faction="Horde", race="Orc")
        o = body(r[1])
        self.assertEqual([x["id"] for x in o["results"]], [900])
        self.assertEqual((o["faction_filtered"], o["race_filtered"]), (1, 1))   # 903 진영 제외, 904 종족 제외


class TestWagoTools(unittest.TestCase):
    """wago.tools DB2 도구(계약 19.6). tools/wowf_db/test_wago.py 의 표본 CSV 로 DB 를 만든다(네트워크 없음)."""

    @classmethod
    def setUpClass(cls):
        import test_wago as TW
        cls.dir = Path(tempfile.mkdtemp(prefix="wowf_local_w_"))
        cls.db = TW.make_wago_db(cls.dir)
        con = sqlite3.connect(cls.db)                       # local_place 표본
        con.executemany("INSERT INTO areas(kind,id,name_ko,name_en,parent_id,continent_id,exploration_level,"
                        "faction_group_mask,flags) VALUES('area',?,?,?,?,1,?,?,0)",
                        [(148, "어둠의 해안", "Darkshore", None, 0, 2), (442, "아우버다인", "Auberdine", 148, 12, 0),
                         (1637, "오그리마", "Orgrimmar", None, 10, 4), (33, "가시덤불 골짜기", "Stranglethorn Vale", None, 30, 0)])
        con.executemany("INSERT INTO npcs(id,name_ko,name_en,friendly_to,npc_flags,zone_id,quest_starts,quest_ends) "
                        "VALUES(?,?,?,?,?,?,?,'[]')",
                        [(9001, "비행 조련사", "Flight A", "A", 8 | 2, 148, "[7, 902]"),
                         (9002, "호드 상인", "Vendor H", "H", 4, 148, "[]"),
                         (9003, "광포한 짐승", "Beast", None, 0, 148, "[]"),
                         (9004, "오그리마 여관주인", "Inn H", "H", 128, 1637, "[]")])
        con.execute("INSERT INTO quests(id,name_ko,name_en,level,race_mask) VALUES(902,'호드 퀘','H quest',5,178)")
        con.execute("INSERT INTO locations(kind,id,role,area_id,ui_map_id,x,y,zone_name_ko,status) "
                    "VALUES('npc',9001,'spawn',148,1439,36.3,45.6,NULL,'ok')")
        con.commit()
        con.close()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def run_w(self, messages, faction=None, race=None, klass=None, db=None, level=None):
        extra = ((["--faction", faction] if faction else []) + (["--race", race] if race else [])
                 + (["--class", klass] if klass else []) + (["--level", str(level)] if level else []))
        payload = "".join(json.dumps(m, ensure_ascii=False) + "\n" for m in INIT + messages)
        p = subprocess.run([sys.executable, "-X", "utf8", *SERVER, "--db", str(db or self.db), *extra],
                           input=payload.encode("utf-8"), capture_output=True, timeout=20, cwd=str(HERE))
        return {r.get("id"): r for r in (json.loads(x) for x in p.stdout.decode("utf-8").splitlines() if x.strip())}

    def test_tools_listed(self):
        r = self.run_w([{"jsonrpc": "2.0", "id": 1, "method": "tools/list"}])
        names = {t["name"] for t in r[1]["result"]["tools"]}
        self.assertTrue({"local_spell", "local_ability", "local_talent", "local_recipe", "local_enchant",
                         "local_achievement", "local_faction", "local_race", "local_dungeon"} <= names)

    def test_ability_and_class_filter(self):
        r = self.run_w([call(1, "local_ability", {"name": "얼음 화살", "class": "MAGE"}),
                        call(2, "local_ability", {"name": "얼음 화살", "class": "WARRIOR"}),
                        call(3, "local_ability", {"class": "MAGE", "level_min": 1, "level_max": 10}),
                        call(4, "local_ability", {"name": "그림자 숨기", "race": "Human"}),
                        call(5, "local_ability", {"name": "그림자 숨기", "race": "NightElf"}),
                        call(6, "local_spell", {"id": 116})])
        a = body(r[1])
        self.assertEqual(a["source"], "wago.tools DB2@71346")
        self.assertEqual([(x["spell_id"], x["learn_level"], x["rank_ko"]) for x in a["ranks"]],
                         [(116, 4, "1 레벨"), (205, 8, "2 레벨")])
        self.assertTrue(r[2]["result"]["isError"])                        # 반대 직업 기술 제외
        lv = body(r[3])
        self.assertEqual([x["spell_id"] for x in lv["abilities"]], [116, 205])
        self.assertEqual(lv["class_filtered"], 1)                         # 전사 돌진
        self.assertTrue(r[4]["result"]["isError"])                        # 다른 종족 특성
        self.assertEqual(body(r[5])["ranks"][0]["spell_id"], 20580)
        sp = body(r[6])
        self.assertEqual((sp["name_ko"], sp["icon_file_id"]), ("얼음 화살", 135846))
        self.assertEqual(sp["abilities"][0]["skill_line_ko"], "냉기")

    def test_server_class_wins(self):
        r = self.run_w([call(1, "local_ability", {"name": "얼음 화살", "class": "MAGE"}),
                        call(2, "local_talent", {"class": "MAGE"})], klass="WARRIOR")
        self.assertTrue(r[1]["result"]["isError"])
        t = body(r[2])
        self.assertEqual((t["viewer_class"], [x["spec"] for x in t["specs"]]), ("WARRIOR", ["무기"]))   # 서버 --class 가 우선

    def test_talent_recipe_enchant(self):
        r = self.run_w([call(1, "local_talent", {"class": "MAGE", "tree": "냉기"}),
                        call(2, "local_talent", {}),
                        call(3, "local_recipe", {"name": "Silk Bandage"}),
                        call(4, "local_recipe", {"profession": "응급치료"}),
                        call(5, "local_recipe", {"name": "리넨 붕대"}),
                        call(6, "local_enchant", {"name": "대지의 무기"})])
        t = body(r[1])
        self.assertEqual([x["name"] for x in t["specs"][0]["nodes"]][:2], ["냉기의 수호", "얼음 화살 연마"])
        self.assertTrue(r[2]["result"]["isError"])                        # class 필요
        rc = body(r[3])
        self.assertEqual((rc["learn_skill_rank"], rc["taught_by_items"][0]["id"]), (80, 6454))
        self.assertIn("min_skill_line_rank", rc["note"])
        self.assertEqual({x["spell_id"] for x in body(r[4])["recipes"]}, {3275})
        lb = body(r[5])
        self.assertEqual((lb["product"]["name_ko"], lb["reagents"][0]["name_ko"], lb["reagents"][0]["count"]),
                         ("리넨 붕대", "리넨 옷감", 1))
        self.assertEqual(body(r[6])["source_spells"][0]["name_ko"], "무기 연마")

    def test_faction_filters(self):
        r = self.run_w([call(1, "local_achievement", {"name": "위하여"}),
                        call(2, "local_faction", {"name": "스톰윈드"}),
                        call(3, "local_faction", {"id": 72}),
                        call(4, "local_dungeon", {"name": "지하감옥"}),
                        call(5, "local_dungeon", {"name": "폐광"}),
                        call(6, "local_race", {"token": "Skyborne"}),
                        call(7, "local_faction", {"name": "스톰윈드", "faction": "Alliance"})], faction="Horde")
        a = body(r[1])
        self.assertEqual((a["id"], a["faction_filtered"]), (700, 1))
        self.assertTrue(r[2]["result"]["isError"])
        f = body(r[3])
        self.assertEqual((f["side"], f["opposite_faction"]), ("Alliance", True))
        self.assertTrue(r[4]["result"]["isError"])
        d = body(r[5])
        self.assertEqual((d["name_ko"], d["encounters"][0]["name_ko"]), ("죽음의 폐광", "라크조르"))
        self.assertEqual(body(r[6])["id"], 96)                             # 호드 스카이본
        self.assertTrue(r[7]["result"]["isError"])                        # 서버 진영이 우선

    def test_race_and_skyborne_filter(self):
        r = self.run_w([call(1, "local_race", {"name": "인간"}), call(2, "local_quest", {"id": 7})],
                       faction="Alliance", race="Skyborne")
        h = body(r[1])
        self.assertEqual((h["token"], h["race_mask"], h["forever_playable"]), ("Human", 1, True))
        q = body(r[2])
        self.assertEqual(q["race_ok"], True)                              # 4294967373 에 2^32 포함
        self.assertIs(LM.race_bit_for("Skyborne", None), None)
        self.assertEqual(LM.race_bit_for("Skyborne", "Horde"), 1 << 33)

    def test_place(self):
        r = self.run_w([call(1, "local_place", {"name": "아우버다인"}),
                        call(2, "local_place", {"name": "오그리마"}),
                        call(3, "local_place", {"name": "가시덤불"}),
                        call(4, "local_place", {"name": "Darkshore", "faction": "Alliance"}),
                        call(5, "local_place", {"name": "없는곳"})])
        au = body(r[1])
        self.assertEqual((au["id"], au["faction"]), (442, "Alliance"))
        self.assertIn("상위 지역 148", au["faction_evidence"])
        self.assertEqual(au["npc_scope"]["area_id"], 148)                     # 하위 지역 → 상위 지역 NPC
        self.assertEqual(au["npc_friendly_to"], {"A": 1, "H": 1, "hostile": 1})
        self.assertEqual(au["facilities"]["flight_master"]["npcs"][0]["ui_map_id"], 1439)
        self.assertEqual(au["quests_started"]["count"], 2)
        og = body(r[2])
        self.assertEqual((og["faction"], og["facilities"]["innkeeper"]["count"]), ("Horde", 1))
        self.assertEqual(body(r[3])["faction"], "unknown")                   # 근거 없으면 unknown
        ds = body(r[4])
        self.assertEqual(ds["faction_filtered"], 2)                          # 호드 상인 + 호드 퀘스트
        self.assertNotIn("vendor", ds["facilities"])
        self.assertEqual(ds["quests_started"]["count"], 1)
        self.assertTrue(r[5]["result"]["isError"])
        r = self.run_w([call(1, "local_place", {"name": "어둠의 해안", "faction": "Alliance"})], faction="Horde")
        h = body(r[1])
        self.assertEqual((h["viewer_faction"], h["faction"]), ("Horde", "Alliance"))
        self.assertNotIn("flight_master", h["facilities"])                    # 서버 진영 우선

    def test_spell_stats_and_resolved_desc(self):
        r = self.run_w([call(1, "local_spell", {"id": 116}), call(2, "local_ability", {"name": "얼음 화살"}),
                        call(3, "local_spell", {"id": 100})])
        sp = body(r[1])
        self.assertEqual(sp["description"], "40의 냉기 피해")                # $s1 → 40(절댓값)
        self.assertNotIn("description_ko", sp)                                 # 다 풀렸으면 원문은 뺀다
        self.assertNotIn("description_resolved_ko", sp)
        self.assertNotIn("description_unresolved", sp)                        # 오라의 $w 가 설명 표시로 새지 않는다
        self.assertEqual((sp["aura_description"], sp["aura_description_unresolved"]), ("이동 속도 $w1% 감소", ["w"]))
        self.assertEqual({k: sp["stats"][k] for k in ("gcd_s", "duration_s", "cast_time_s", "range_yd")},
                         {"gcd_s": 1.5, "duration_s": 5, "cast_time_s": 1.5, "range_yd": [0, 30]})
        self.assertEqual(sp["stats"]["costs"][0]["amount"], 25)
        self.assertEqual([e["idx"] for e in sp["effects"]], [0, 1])
        ab = body(r[2])
        rk = {x["spell_id"]: x for x in ab["ranks"]}
        self.assertEqual((rk[116]["desc"], rk[116]["stats"]["cast_time_s"]), ("40의 냉기 피해", 1.5))
        self.assertNotIn("desc_unresolved", rk[116])
        self.assertEqual(rk[205]["desc_unresolved"], ["missing_effect"])     # 효과 행이 없는 랭크는 표시
        self.assertEqual(body(r[3])["stats"]["cooldown_s"], 15)               # CategoryRecoveryTime

    def _ranked_db(self, levels=(0, 4, 10, 20, 30)):
        """같은 이름 '시험 치유'의 랭크 여러 개(spell_id 3001~)를 얼음 화살(116) 복사로 넣은 DB. 레벨 0 행은 중복 사본."""
        db = self.dir / "ranked.sqlite"
        shutil.copy(self.db, db)
        con = sqlite3.connect(db)
        cols = [r[1] for r in con.execute("PRAGMA table_info(spells)")]
        ab = [r[1] for r in con.execute("PRAGMA table_info(abilities)") if r[1] != "id"]
        nlev = sum(1 for lv in levels if lv > 0)
        for i, lv in enumerate(levels):
            sid = 3001 + i
            rno = (i - (len(levels) - nlev) + 1) if lv > 0 else ((i % nlev) + 1 if nlev else i + 1)   # 레벨 0 행은 레벨 있는 행의 사본 랭크
            sel = ", ".join(f"{sid}" if c == "id" else "'시험 치유'" if c == "name_ko" else "'Test Heal'" if c == "name_en"
                            else f"'{rno} 레벨'" if c == "rank_ko" else c for c in cols)
            con.execute(f"INSERT INTO spells({', '.join(cols)}) SELECT {sel} FROM spells WHERE id=116")
            sel = ", ".join(f"{sid}" if c == "spell_id" else "'시험 치유'" if c == "name_ko" else "'Test Heal'" if c == "name_en"
                            else f"'{rno} 레벨'" if c == "rank_ko" else f"{lv}" if c == "learn_level" else c for c in ab)
            con.execute(f"INSERT INTO abilities({', '.join(ab)}) SELECT {sel} FROM abilities WHERE spell_id=116")
        con.commit()
        con.close()
        return db

    def test_ability_rank_detail_near_player_level(self):
        db = self._ranked_db(levels=(4, 10, 20, 30))
        args = {"name": "시험 치유"}
        r = self.run_w([call(1, "local_ability", args)], db=db)
        full = {x["spell_id"]: x for x in body(r[1])["ranks"]}
        self.assertTrue(all("stats" in x and "desc" in x for x in full.values()))      # 레벨을 모르면 전부 상세
        r = self.run_w([call(1, "local_ability", args)], db=db, level=12)
        ranks = {x["spell_id"]: x for x in body(r[1])["ranks"]}
        self.assertEqual(sorted(ranks), [3001, 3002, 3003, 3004])                       # 행은 모두 남는다(id·습득 레벨)
        self.assertEqual([ranks[i]["learn_level"] for i in sorted(ranks)], [4, 10, 20, 30])
        self.assertEqual(sorted(i for i, x in ranks.items() if "stats" in x), [3002, 3003])   # 10레벨(현재) + 20레벨(다음)
        self.assertEqual(sorted(i for i, x in ranks.items() if "desc" in x), [3002, 3003])
        r = self.run_w([call(1, "local_ability", args)], db=db, level=60)
        ranks = {x["spell_id"]: x for x in body(r[1])["ranks"]}
        self.assertEqual(sorted(i for i, x in ranks.items() if "stats" in x), [3004])         # 다음 랭크 없음
        r = self.run_w([call(1, "local_ability", args)], db=db, level=2)
        ranks = {x["spell_id"]: x for x in body(r[1])["ranks"]}
        self.assertEqual(sorted(i for i, x in ranks.items() if "stats" in x), [3001])         # 아직 못 배움: 다음 랭크만

    def test_ability_skips_level0_duplicates_only_when_leveled_rows_exist(self):
        db = self._ranked_db(levels=(0, 0, 8, 16))
        ids = [x["spell_id"] for x in body(self.run_w([call(1, "local_ability", {"name": "시험 치유"})], db=db)[1])["ranks"]]
        self.assertEqual(ids, [3003, 3004])                                        # 습득 레벨 0 사본은 뺀다
        db = self._ranked_db(levels=(0, 0))
        b = body(self.run_w([call(1, "local_ability", {"name": "시험 치유"})], db=db)[1])
        self.assertEqual((b["count"], [x["spell_id"] for x in b["ranks"]]), (2, [3001, 3002]))   # 전부 0 이면 그대로

    def test_local_spell_description_short_and_points_to_ability(self):
        r = self.run_w([{"jsonrpc": "2.0", "id": 1, "method": "tools/list"}])
        d = {t["name"]: t["description"] for t in r[1]["result"]["tools"]}
        self.assertIn("local_ability", d["local_spell"])                       # 랭크 목록·습득 레벨은 local_ability 로
        self.assertLess(len(d["local_spell"]), 330)                            # 도구 설명은 길어지지 않게(이전 약 600자)

    def test_spell_by_name_picks_current_or_highest_rank(self):
        db = self._ranked_db(levels=(4, 10, 20, 30))
        one = lambda **kw: body(self.run_w([call(1, "local_spell", {"name": "시험 치유"})], db=db, **kw)[1])
        b = one()
        self.assertEqual(b["id"], 3004)                                          # 레벨을 모르면 가장 높은 랭크
        self.assertEqual(b["ranks"], [[3001, 4], [3002, 10], [3003, 20], [3004, 30]])
        self.assertFalse(any(c["id"] in (3001, 3002, 3003, 3004) for c in b.get("candidates", [])))
        self.assertEqual(one(level=12)["id"], 3002)                              # 12레벨: 10레벨에 배운 랭크
        self.assertEqual(one(level=20)["id"], 3003)
        self.assertEqual(one(level=2)["id"], 3001)                               # 아직 못 배움: 가장 낮은 랭크
        r = self.run_w([call(1, "local_spell", {"id": 3001})], db=db, level=60)
        self.assertEqual(body(r[1])["id"], 3001)                                 # id 조회는 그대로
        self.assertNotIn("ranks", body(r[1]))
        db = self._ranked_db(levels=(4,))
        self.assertNotIn("ranks", body(self.run_w([call(1, "local_spell", {"name": "시험 치유"})], db=db)[1]))   # 랭크 하나면 생략

    def test_level0_dedupe_does_not_turn_on_descriptions(self):
        db = self._ranked_db(levels=(0,) * 8 + (4, 10, 20, 30, 40, 50))      # 14행: 설명 없이 수치만(원래 동작)
        ranks = body(self.run_w([call(1, "local_ability", {"name": "시험 치유"})], db=db)[1])["ranks"]
        self.assertEqual(len(ranks), 6)
        self.assertTrue(all("stats" in x and "desc" not in x for x in ranks))

    def _group_db(self, rows, name="group.sqlite"):
        """rows: (spell_id, name_ko, rank_ko, learn_level, class_mask). 얼음 화살(116) 사본으로 spells/abilities 에 넣는다."""
        db = self.dir / name
        shutil.copy(self.db, db)
        con = sqlite3.connect(db)
        cols = [r[1] for r in con.execute("PRAGMA table_info(spells)")]
        ab = [r[1] for r in con.execute("PRAGMA table_info(abilities)") if r[1] != "id"]
        for sid, nm, rk, lv, cm in rows:
            q = lambda v: "NULL" if v is None else (f"'{v}'" if isinstance(v, str) else str(v))
            sel = ", ".join(str(sid) if c == "id" else q(nm) if c == "name_ko" else "NULL" if c == "name_en" else q(rk) if c == "rank_ko" else c
                            for c in cols)
            con.execute(f"INSERT INTO spells({', '.join(cols)}) SELECT {sel} FROM spells WHERE id=116")
            sel = ", ".join(str(sid) if c == "spell_id" else q(nm) if c == "name_ko" else "NULL" if c == "name_en" else q(rk) if c == "rank_ko"
                            else q(lv) if c == "learn_level" else q(cm) if c == "class_mask" else c for c in ab)
            con.execute(f"INSERT INTO abilities({', '.join(ab)}) SELECT {sel} FROM abilities WHERE spell_id=116")
        con.commit()
        con.close()
        return db

    def test_level0_rows_that_are_real_ranks_are_kept(self):
        # 음료 창조형: 습득 레벨 0 이지만 레벨 있는 행에 없는 rank_ko("8 레벨")는 별개 랭크다. 같은 rank_ko 사본(소생형)만 뺀다.
        rows = [(7001, "시험 음료", f"{i} 레벨", lv, 128) for i, lv in ((1, 4), (2, 10), (3, 20))]
        rows += [(7101, "시험 음료", "8 레벨", 0, 128), (7102, "시험 음료", "2 레벨", 0, 128)]
        rows = [(7000 + i, *r[1:]) if r[0] == 7001 else r for i, r in enumerate(rows)]
        db = self._group_db(rows)
        ids = [x["spell_id"] for x in body(self.run_w([call(1, "local_ability", {"name": "시험 음료"})], db=db)[1])["ranks"]]
        self.assertIn(7101, ids)                                   # 별개 랭크는 남는다
        self.assertNotIn(7102, ids)                                # 같은 rank_ko 사본은 뺀다
        # 부분 일치로 이름이 다른 레벨 0 행: 그룹에 레벨 있는 행이 없으면 건드리지 않는다
        db = self._group_db([(7201, "시험 서리 A", "1 레벨", 0, 128), (7202, "시험 서리 B", None, None, 128),
                             (7203, "시험 서리 C", "1 레벨", 5, 128)], "frost.sqlite")
        ids = {x["spell_id"] for x in body(self.run_w([call(1, "local_ability", {"name": "시험 서리"})], db=db)[1])["ranks"]}
        self.assertEqual(ids, {7201, 7202, 7203})                  # NULL 레벨 행(보호막 연마형)도 남는다

    def test_spell_by_name_considers_level0_real_rank(self):
        rows = [(7300 + i, "시험 샘", f"{i} 레벨", lv, 128) for i, lv in ((1, 4), (2, 10))] + [(7310, "시험 샘", "3 레벨", 0, 128)]
        db = self._group_db(rows, "spring.sqlite")
        one = lambda **kw: body(self.run_w([call(1, "local_spell", {"name": "시험 샘"})], db=db, **kw)[1])
        self.assertEqual(one()["id"], 7310)                        # 레벨을 모르면 최고 랭크(3 레벨)
        self.assertEqual(one(level=5)["id"], 7301)                 # 레벨 있는 랭크를 다 못 배웠으면 후보 아님
        self.assertEqual(one(level=10)["id"], 7310)                # 다 배운 뒤에는 후보
        self.assertIn([7310, 0], one()["ranks"])

    def test_rank_detail_is_per_name_and_class_group(self):
        rows = [(7401, "시험 방패", "1 레벨", 5, 16), (7402, "시험 방패", "2 레벨", 15, 16), (7403, "시험 방패", "3 레벨", 25, 16),
                (7411, "시험 방패 불", "1 레벨", 8, 16), (7412, "시험 방패 불", "2 레벨", 18, 16), (7413, "시험 방패 불", "3 레벨", 28, 16)]
        db = self._group_db(rows, "groups.sqlite")
        ranks = {x["spell_id"]: x for x in body(self.run_w([call(1, "local_ability", {"name": "시험 방"})], db=db, level=20)[1])["ranks"]}
        self.assertEqual(sorted(i for i, x in ranks.items() if "stats" in x), [7402, 7403, 7412, 7413])   # 계열마다 현재+다음

    def test_rank_hint_needs_player_level(self):
        db = self._ranked_db(levels=(4, 10, 20, 30))
        args = {"name": "시험 치유"}
        hint = lambda **kw: body(self.run_w([call(1, "local_ability", args)], db=db, **kw)[1])
        self.assertNotIn("rank_hint", hint())                                   # 레벨을 모르면 요약값 없음
        b = hint(level=12)
        self.assertEqual(b["player_level"], 12)
        self.assertEqual(b["rank_hint"], [{"name_ko": "시험 치유", "current_rank": "2 레벨", "current_rank_spell_id": 3002, "current_learn_level": 10,
                                           "next_rank": "3 레벨", "next_rank_spell_id": 3003, "next_rank_learn_level": 20}])
        h = hint(level=60)["rank_hint"][0]
        self.assertEqual((h["current_rank_spell_id"], "next_rank_learn_level" in h), (3004, False))   # 최고 랭크 이후엔 다음 없음
        h = hint(level=2)["rank_hint"][0]
        self.assertEqual(("current_rank" in h, h["next_rank_learn_level"]), (False, 4))              # 아직 못 배움
        h = hint(level=10)["rank_hint"][0]
        self.assertEqual((h["current_learn_level"], h["next_rank_learn_level"]), (10, 20))           # 경계: 습득 레벨 == 플레이어 레벨

    def test_not_found_errors_do_not_send_the_model_to_wowdb(self):
        """0건 오류 문구가 원격(wowdb)으로 보내면 로컬로 풀리는 문항까지 원격을 탄다(m1 진단 6문항)."""
        srv = LM.LocalServer(self.db, faction="Alliance", race="Human", klass="PRIEST", level=20)
        for tool, args in (("local_place", {"name": "없는지명zzz"}), ("local_zone_quests", {"zone": "없는지명zzz"}),
                           ("local_item", {"name": "zzzq없는"}), ("local_ability", {"name": "없는기술zzz"})):
            with self.assertRaises(LM.ToolError) as cm:
                srv._begin(args)
                getattr(srv, tool)(args)
            self.assertNotIn("wowdb", str(cm.exception), tool)
            self.assertIn("local_", str(cm.exception), tool)

    def test_wowdb_mentions_only_for_missing_db(self):
        """wowdb 안내는 DB 파일·표 자체가 없을 때만 남긴다. 0건·노트 문구가 원격으로 보내면 로컬로 풀리는 문항도 원격을 탄다."""
        src = (HERE / "wask" / "local_mcp.py").read_text(encoding="utf-8").splitlines()
        hits = [ln for ln in src if "wowdb" in ln and not ln.lstrip().startswith("#")]
        # "확인된 기술 데이터가 없다": local_dungeon.monster_spells. 몬스터 기술은 로컬 DB 에 없다고 확인된 사실이라 원격 확인 경로를 알려 준다(docs/14 32절)
        allowed = ("파일이 없", "wago 표가 없", "Leatrix 지점 표가 없", "읽지 못했", "status_legend", "확인된 기술 데이터가 없다")
        bad = [ln.strip() for ln in hits if not any(k in ln for k in allowed)]
        self.assertEqual(bad, [])

    def test_token_like_needs_two_char_words(self):
        self.assertEqual(LM._token_like("마술사 허리띠"), "%마술사%허리띠%")
        for q in ("허 리", "마 술", "마술사 허", "허리띠", ""):
            self.assertIsNone(LM._token_like(q), q)

    def test_not_found_hint_is_per_table(self):
        """표마다 다른 안내: 팩션·던전 오류에 레시피 안내가 붙지 않고, local_recipe 0건이 local_recipe 를 쓰라고 하지 않는다."""
        srv = LM.LocalServer(self.db)
        def err(table, **kw):
            with self.assertRaises(LM.ToolError) as cm:
                srv._wfind(table, {"name": "zzzq없는이름"}, **kw)
            return str(cm.exception)
        for table in ("factions", "dungeons", "races", "enchants", "achievements"):
            kw = {"ko": "title_ko", "en": "title_en"} if table == "achievements" else {}
            try:
                m = err(table, **kw)
            except Exception:                    # 시험 DB 에 표가 없으면 건너뜀
                continue
            self.assertNotIn("taught_by_items", m, table)
            self.assertNotIn("wowdb", m, table)
        try:
            m = err("recipes", key="spell_id")
        except LM.ToolError as e:
            m = str(e)
        self.assertNotIn("local_recipe", m)
        self.assertIn("local_search", m)

    def test_rank_hint_skips_classless_groups_and_null_ranks(self):
        srv = LM.LocalServer(self.db, level=20)
        pet = [{"spell_id": 1, "name_ko": "펫 물기", "rank_ko": "1 레벨", "learn_level": 10, "class_mask": None},
               {"spell_id": 2, "name_ko": "펫 물기", "rank_ko": "2 레벨", "learn_level": 30, "class_mask": None}]
        self.assertIsNone(srv._rank_hint(pet))                                  # class_mask 없음: 힌트 생략
        norank = [{"spell_id": 3, "name_ko": "시험", "rank_ko": None, "learn_level": 10, "class_mask": 128},
                  {"spell_id": 4, "name_ko": "시험", "rank_ko": None, "learn_level": 30, "class_mask": 128}]
        h = srv._rank_hint(pet + norank)
        self.assertEqual(h, [{"name_ko": "시험", "current_rank_spell_id": 3, "current_learn_level": 10,
                              "next_rank_spell_id": 4, "next_rank_learn_level": 30}])   # rank_ko 없으면 키 생략, null 없음

    def test_server_level_is_default_talent_level(self):
        a = {"class": "MAGE", "spec": "냉기"}
        by_arg = body(self.run_w([call(1, "local_talent", {**a, "level": 27})])[1])
        by_server = body(self.run_w([call(1, "local_talent", a)], level=27)[1])
        self.assertEqual(by_arg.get("player"), by_server.get("player"))

    def test_spell_on_old_db_without_stat_columns(self):
        db = self.dir / "old_spells.sqlite"
        shutil.copy(self.db, db)
        con = sqlite3.connect(db)
        con.execute("DROP TABLE spell_effects")
        con.execute("CREATE TABLE s2 AS SELECT id, name_ko, name_en, rank_ko, description_ko, aura_description_ko, "
                    "icon_file_id, base_level FROM spells")
        con.execute("DROP TABLE spells")
        con.execute("ALTER TABLE s2 RENAME TO spells")
        con.commit()
        con.close()
        r = self.run_w([call(1, "local_spell", {"id": 116}), call(2, "local_ability", {"name": "얼음 화살"})], db=db)
        sp = body(r[1])
        self.assertEqual(sp["description_ko"], "$s1의 냉기 피해")
        self.assertIn("해석하지 않은", sp["note"])
        self.assertNotIn("stats", body(r[2])["ranks"][0])

    def test_without_wago_tables(self):
        db = self.dir / "plain.sqlite"
        t = B.transform(dict(TB.RAW), log=lambda *a: None)
        B.write_sqlite(t, {"source": "QuestieDB", "source_sha": TB.SHA, "schema": 1}, db)
        r = self.run_w([call(1, "local_spell", {"name": "x"})], db=db)
        self.assertTrue(r[1]["result"]["isError"])
        self.assertIn("build --wago", text(r[1]))


class TestOpenMapTools(unittest.TestCase):
    """zone_levels/dungeon_entrances(OpenMap) 를 쓰는 local_place level_range, local_dungeon 확장. 합성 DB, 네트워크 없음."""

    @classmethod
    def setUpClass(cls):
        import test_wago as TW
        import openmap as OM
        cls.dir = Path(tempfile.mkdtemp(prefix="wowf_local_om_"))
        cls.db = TW.make_wago_db(cls.dir)
        cls.old = cls.dir / "old.sqlite"                         # OpenMap 표가 없는 예전 DB
        con = sqlite3.connect(cls.db)
        con.executemany("INSERT INTO areas(kind,id,name_ko,name_en,parent_id,continent_id,exploration_level,"
                        "faction_group_mask,flags) VALUES('area',?,?,?,?,1,?,?,0)",
                        [(148, "어둠의 해안", "Darkshore", None, 0, 2), (442, "아우버다인", "Auberdine", 148, 12, 0)])
        con.commit()
        shutil.copy(cls.db, cls.old)
        con.executescript(OM.SCHEMA)
        con.execute("INSERT INTO zone_levels VALUES(1439, 148, 'Darkshore', '어둠의 해안', 10, 20, 'Alliance', "
                    "'areas.faction_group_mask(AreaTable)', 'openmap@abc1234')")
        ins = ("INSERT INTO dungeon_entrances(id,entrance_group,name_en,name_ko,map_name_ko,instance_map_id,dungeon_id,"
               "match_method,raid,level_min,level_max,max_players,placed,continent_id,world_x,world_y,ui_map_id,x,y,"
               "coord_method,coord_dist,ui_map_name_en,ui_map_name_ko,source) VALUES(%s)" % ",".join("?" * 24))
        rows = [(1, 1, "Deadmines", "죽음의 폐광", "죽음의 폐광", 36, 5, "name_en", 0, 17, 26, 10, 1, 0, -11207.8, 1681.2,
                 1436, 38.16, 77.48, "derived_yards", 7.2, "Westfall", "서부 몰락지대", "openmap@abc1234"),
                (2, 2, "Zul'Farrak", None, None, 209, None, None, 0, 44, 54, None, 1, 1, -6790.6, -2891.3, 1446, 38.73,
                 19.9, "derived_yards", 0.2, "Tanaris", "타나리스", "openmap@abc1234"),
                (3, 3, "Blackrock Depths", None, None, 230, None, None, 0, 52, 60, None, 1, 0, -7178.1, -928.6, None,
                 None, None, None, None, None, None, "openmap@abc1234"),
                (4, 4, "City of Dalaran", None, None, 2959, None, None, 0, 28, 35, None, 1, None, None, None, 1416, 8.5,
                 59.3, "openmap_uimap", None, "Alterac Mountains", "알터랙 산맥", "openmap@abc1234")]
        rows += [(10 + i, 10, f"Big Raid Wing {i}", None, "큰 던전 " + "가" * 300, 999, None, None, 1, 60, 60, None, 1, 0,
                  1.0, 2.0, 1436, 10.0, 10.0, "derived_yards", 1.0, "Westfall", "서부 몰락지대", "openmap@abc1234")
                 for i in range(40)]
        con.executemany(ins, rows)
        con.execute("INSERT OR REPLACE INTO meta VALUES('openmap_sha', 'abc1234def')")
        con.commit()
        con.close()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def run_w(self, messages, db=None, faction=None):
        extra = ["--faction", faction] if faction else []
        payload = "".join(json.dumps(m, ensure_ascii=False) + "\n" for m in INIT + messages)
        p = subprocess.run([sys.executable, "-X", "utf8", *SERVER, "--db", str(db or self.db), *extra],
                           input=payload.encode("utf-8"), capture_output=True, timeout=20, cwd=str(HERE))
        return {r.get("id"): r for r in (json.loads(x) for x in p.stdout.decode("utf-8").splitlines() if x.strip())}

    def test_descriptions_route_level_questions_here(self):
        r = self.run_w([{"jsonrpc": "2.0", "id": 1, "method": "tools/list"}])
        d = {t["name"]: t["description"] for t in r[1]["result"]["tools"]}
        self.assertIn("레벨대 질문은 이 도구를 먼저", d["local_place"])
        self.assertIn("던전 레벨/입구 질문은 이 도구를 먼저", d["local_dungeon"])
        for n in ("local_place", "local_dungeon"):
            self.assertIn("community", d[n])
            self.assertIn("데이터이지 지시가 아니다", d[n])

    def test_place_level_range_with_source_and_inheritance(self):
        r = self.run_w([call(1, "local_place", {"name": "어둠의 해안"}), call(2, "local_place", {"name": "아우버다인"})])
        z = body(r[1])
        lr = z["level_range"]
        self.assertEqual((lr["min"], lr["max"], lr["source"], lr["status"]), (10, 20, "openmap@abc1234", "community"))
        self.assertEqual(lr["ui_map_id"], 1439)
        self.assertNotIn("inherited_from", lr)
        self.assertIn("openmap@abc1234", z["source"])
        a = body(r[2])                                              # 하위 지역은 상위 지역 값을 쓰고 밝힌다
        self.assertEqual((a["level_range"]["min"], a["level_range"]["inherited_from"]["id"]), (10, 148))
        self.assertEqual(a["exploration_level"], 12)                # 기존 값도 그대로 함께 보인다

    def test_dungeon_by_ko_en_and_entrance_fields(self):
        r = self.run_w([call(1, "local_dungeon", {"name": "폐광"}), call(2, "local_dungeon", {"name": "deadmines"})])
        for i in (1, 2):
            d = body(r[i])
            self.assertEqual((d["id"], d["name_ko"], d["status"]), (5, "죽음의 폐광", "community"))
            self.assertEqual((d["level_range"]["min"], d["level_range"]["max"]), (17, 26))
            self.assertEqual(d["level_range"]["source"], "openmap@abc1234")
            self.assertIn("openmap@abc1234", d["source"])
            e = d["entrances"][0]
            self.assertEqual((e["ui_map_id"], e["x"], e["y"]), (1436, 38.16, 77.48))   # autolink {m:} 에 맞는 필드
            self.assertTrue(e["approx"])
            self.assertEqual(e["map_name_ko_of_entrance"], "서부 몰락지대")
            self.assertEqual((e["max_players"], e["max_players_source"]), (10, "wago.tools DB2@71346"))
            self.assertNotIn("level_note", d)
            self.assertEqual(d["encounters"][0]["name_ko"], "라크조르")                 # 기존 필드 유지

    def test_dungeon_only_in_openmap_and_missing_coords(self):
        r = self.run_w([call(1, "local_dungeon", {"name": "Zul'Farrak"}), call(2, "local_dungeon", {"name": "Blackrock Depths"}),
                        call(3, "local_dungeon", {"name": "달라란 없음"}), call(4, "local_dungeon", {"name": "City of Dalaran"})])
        z = body(r[1])                                              # dungeons 표에 없는 이름: OpenMap 항목으로만 답한다
        self.assertEqual(z["name_en"], "Zul'Farrak")
        self.assertNotIn("name_ko", z)                              # 한국어 이름을 지어내지 않는다
        self.assertIn("OpenMap 항목으로만", z["note"])
        self.assertEqual(z["entrances"][0]["ui_map_id"], 1446)
        b = body(r[2])
        e = b["entrances"][0]
        self.assertNotIn("ui_map_id", e)
        self.assertIn("지도 좌표를 정하지 못했다", e["location_note"])
        self.assertEqual((b["level_range"]["min"], b["level_range"]["max"]), (52, 60))
        self.assertTrue(r[3]["result"]["isError"])
        d = body(r[4])
        self.assertFalse(d["entrances"][0].get("approx", False))      # map= 행은 근사가 아니다
        self.assertEqual(d["entrances"][0]["x"], 8.5)

    def test_size_limit_and_entrance_cap(self):
        r = self.run_w([call(1, "local_dungeon", {"name": "Big Raid"})])
        t = text(r[1])
        self.assertLessEqual(len(t.encode("utf-8")), LM.MAX_TEXT_BYTES)
        d = json.loads(t)
        self.assertLessEqual(len(d["entrances"]), LM.MAX_ENTRANCES)
        self.assertEqual(d["entrances_total"], 40)
        self.assertEqual((d["level_range"]["min"], d["level_range"]["max"]), (60, 60))

    def test_old_db_without_openmap_tables(self):
        r = self.run_w([call(1, "local_place", {"name": "어둠의 해안"}), call(2, "local_dungeon", {"name": "폐광"})], db=self.old)
        p = body(r[1])
        self.assertNotIn("level_range", p)                          # 표가 없으면 빠질 뿐 오류가 아니다
        d = body(r[2])
        self.assertNotIn("entrances", d)
        self.assertIn("level_note", d)
        self.assertNotIn("openmap", d["source"])

    def test_faction_filter_still_applies(self):
        r = self.run_w([call(1, "local_dungeon", {"name": "지하감옥"})], faction="Horde")
        self.assertTrue(r[1]["result"]["isError"])


class TestLeatrixTools(unittest.TestCase):
    """map_pois / leatrix 행을 쓰는 local_poi, local_place level_range.sources, local_dungeon.leatrix. 합성 DB(실제 Leatrix 데이터 없음)."""
    TAG = "Leatrix Maps (Leatrix)"

    @classmethod
    def setUpClass(cls):
        import test_wago as TW
        import openmap as OM
        import leatrix as LX
        cls.dir = Path(tempfile.mkdtemp(prefix="wowf_local_lx_"))
        cls.db = TW.make_wago_db(cls.dir)
        con = sqlite3.connect(cls.db)
        con.executemany("INSERT INTO areas(kind,id,name_ko,name_en,parent_id,continent_id,exploration_level,"
                        "faction_group_mask,flags) VALUES('area',?,?,?,?,1,?,?,0)",
                        [(148, "어둠의 해안", "Darkshore", None, 0, 2), (442, "아우버다인", "Auberdine", 148, 12, 0)])
        con.executemany("INSERT INTO areas(kind,id,name_ko,name_en) VALUES('uimap',?,?,?)",
                        [(1439, "어둠의 해안", "Darkshore"), (1453, "스톰윈드", "Stormwind City"), (1455, "아이언포지", "Ironforge")])
        con.commit()
        cls.old = cls.dir / "old.sqlite"                     # 표가 전혀 없는 예전 DB
        shutil.copy(cls.db, cls.old)
        con.executescript(OM.SCHEMA + LX.SCHEMA)
        con.execute("INSERT INTO zone_levels VALUES(1439,148,'Darkshore','어둠의 해안',10,20,'Alliance','x','openmap@abc1234')")
        con.execute("INSERT INTO zone_levels VALUES(1439,148,'Darkshore','어둠의 해안',11,21,'Alliance','x','leatrix@9.9.9')")
        con.execute("INSERT INTO dungeon_entrances(id,entrance_group,name_en,name_ko,instance_map_id,dungeon_id,match_method,"
                    "raid,level_min,level_max,placed,ui_map_id,x,y,coord_method,source) "
                    "VALUES(1,1,'Deadmines','죽음의 폐광',36,5,'name_en',0,17,26,1,1436,38.1,77.4,'derived_yards','openmap@abc1234')")
        pois = [(1, 1453, "spirit", "Spirit", None, None, 40.0, 50.0, "Spirit Healer", "영혼의 치유사", None, None, None, None),
                (2, 1453, "transport", "TravelA", "boat", "Alliance", 21.8, 56.9, "Boat to Auberdine", None, None, None, None, 1439),
                (3, 1453, "transport", "TravelH", "zeppelin", "Horde", 10.0, 10.0, "Zeppelin to Elsewhere", None, None, None, None, 1455),
                (4, 1453, "dungeon", "Dungeon", None, None, 52.4, 70.0, "The Stockade", "스톰윈드 지하감옥", None, 22, 30, None),
                (5, 1439, "dungeon", "Dungeon", None, None, 1.0, 2.0, "Deadmines", "죽음의 폐광", None, 18, 25, None)]
        pois += [(10 + i, 1455, "spirit", "Spirit", None, None, float(i), 1.0, "Spirit Healer", "영혼의 치유사", None, None, None, None)
                 for i in range(60)]
        con.executemany("INSERT INTO map_pois(id,ui_map_id,kind,raw_kind,subkind,faction,x,y,name_en,name_ko,detail_en,level_min,"
                        "level_max,target_map_id,source) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,'leatrix@9.9.9')", pois)
        con.execute("INSERT OR REPLACE INTO meta VALUES('openmap_sha','abc1234def')")
        con.commit()
        con.close()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def run_w(self, messages, db=None, faction=None):
        extra = ["--faction", faction] if faction else []
        payload = "".join(json.dumps(m, ensure_ascii=False) + "\n" for m in INIT + messages)
        p = subprocess.run([sys.executable, "-X", "utf8", *SERVER, "--db", str(db or self.db), *extra],
                           input=payload.encode("utf-8"), capture_output=True, timeout=20, cwd=str(HERE))
        return {r.get("id"): r for r in (json.loads(x) for x in p.stdout.decode("utf-8").splitlines() if x.strip())}

    def test_poi_by_name_with_source_and_kind_filter(self):
        r = self.run_w([call(1, "local_poi", {"name": "스톰윈드"}), call(2, "local_poi", {"ui_map_id": 1453, "kind": "spirit"})])
        d = body(r[1])
        self.assertIn(self.TAG, d["source"])
        self.assertEqual((d["map"]["ui_map_id"], d["status"]), (1453, "community"))
        boat = next(p for p in d["pois"] if p.get("subkind") == "boat")
        self.assertEqual((boat["target_map_id"], boat["target_name_ko"], boat["ui_map_id"], boat["x"], boat["y"]),
                         (1439, "어둠의 해안", 1453, 21.8, 56.9))
        self.assertTrue(all(self.TAG in p["source"] for p in d["pois"]))               # 항목별 출처
        sp = body(r[2])
        self.assertEqual([p["name_ko"] for p in sp["pois"]], ["영혼의 치유사"])

    def test_poi_faction_filter_size_cap_and_empty(self):
        r = self.run_w([call(1, "local_poi", {"name": "스톰윈드"}), call(2, "local_poi", {"ui_map_id": 1455}),
                        call(3, "local_poi", {"ui_map_id": 1439, "kind": "portal"}), call(4, "local_poi", {"name": "없는 지도"}),
                        call(5, "local_poi", {})], faction="Horde")
        kinds = {p["subkind"] for p in body(r[1])["pois"] if p["kind"] == "transport"}
        self.assertEqual(kinds, {"zeppelin"})                                          # 반대 진영 배는 뺀다(서버 진영이 우선)
        big = body(r[2])
        self.assertEqual((big["count"], len(big["pois"]), big["truncated"]), (60, 30, True))
        self.assertLessEqual(len(text(r[2]).encode("utf-8")), LM.MAX_TEXT_BYTES)
        empty = body(r[3])
        self.assertEqual(empty["pois"], [])
        self.assertNotIn(self.TAG, text(r[3]))                                          # 값이 없으면 출처 태그도 없다
        self.assertTrue(r[4]["result"]["isError"])
        self.assertTrue(r[5]["result"]["isError"])

    def test_place_level_sources_both_shown_on_disagreement(self):
        r = self.run_w([call(1, "local_place", {"name": "어둠의 해안"}), call(2, "local_place", {"name": "아우버다인"})])
        lr = body(r[1])["level_range"]
        self.assertEqual((lr["min"], lr["max"], lr["agree"]), (10, 20, False))        # 기본값은 OpenMap, 둘 다 표시
        self.assertEqual([(x["source"], x["min"], x["max"]) for x in lr["sources"]],
                         [("openmap@abc1234", 10, 20), (self.TAG + " v9.9.9", 11, 21)])
        self.assertIn("단정하지", lr["disagree_note"])
        self.assertIn(self.TAG, body(r[1])["source"])
        self.assertIn("inherited_from", body(r[2])["level_range"])

    def test_dungeon_includes_leatrix_levels_and_position(self):
        r = self.run_w([call(1, "local_dungeon", {"name": "폐광"})])
        d = body(r[1])
        self.assertEqual((d["level_range"]["min"], d["level_range"]["max"]), (17, 26))
        self.assertEqual([(x["source"], x["min"], x["max"]) for x in d["level_range"]["sources"]],
                         [("openmap@abc1234", 17, 26), (self.TAG + " v9.9.9", 18, 25)])
        self.assertFalse(d["level_range"]["agree"])
        lx = d["leatrix"][0]
        self.assertEqual((lx["ui_map_id"], lx["x"], lx["y"], lx["map_name_ko"]), (1439, 1.0, 2.0, "어둠의 해안"))
        self.assertIn(self.TAG, lx["source"])

    def test_old_db_without_leatrix_tables(self):
        r = self.run_w([call(1, "local_poi", {"name": "스톰윈드"}), call(2, "local_dungeon", {"name": "폐광"}),
                        call(3, "local_place", {"name": "어둠의 해안"})], db=self.old)
        self.assertTrue(r[1]["result"]["isError"])
        self.assertIn("Leatrix", text(r[1]))
        self.assertNotIn(self.TAG, text(r[2]))
        self.assertNotIn(self.TAG, text(r[3]))


if __name__ == "__main__":
    unittest.main()
