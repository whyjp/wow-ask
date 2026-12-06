"""wowlocal local_zone_quests 테스트(QuestieDB 델타 계층, docs/14). 합성 델타 Lua 로 작은 SQLite 를 만든다. 네트워크·모델 없음."""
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
import delta as D  # noqa: E402
import wask.local_mcp as LM  # noqa: E402
import test_build as TB  # noqa: E402
import test_delta as TD  # noqa: E402

ALLIANCE_MASK = 1 + (1 << 32)
HORDE_MASK = 2 + (1 << 33)


def quest_lua() -> str:
    """합성 퀘스트 40개: 지역 777(직접 20, 하위 778 에 15), 직업 sort 3, 체인 한 줄(95001→95002→95003)."""
    ent = []
    for i in range(20):
        ent.append(f'[{93000 + i}] = {{[questKeys.name] = "Direct {i}", [questKeys.questLevel] = {10 + i}, '
                   f'[questKeys.requiredLevel] = {5 + i}, [questKeys.zoneOrSort] = zoneIDs.TESTLANDS, '
                   f'[questKeys.startedBy] = {{{{{ 90101 if i % 2 == 0 else 90102 }}}}}, [questKeys.finishedBy] = {{{{90101}}}}}},')
    for i in range(15):
        ent.append(f'[{94000 + i}] = {{[questKeys.name] = "Sub {i}", [questKeys.questLevel] = {30 + i}, '
                   f'[questKeys.zoneOrSort] = zoneIDs.TESTLANDS_SUB, [questKeys.requiredRaces] = {HORDE_MASK if i < 5 else 0}}},')
    for i in range(3):
        ent.append(f'[{96000 + i}] = {{[questKeys.name] = "Class {i}", [questKeys.questLevel] = 50, [questKeys.zoneOrSort] = sortKeys.WARRIOR}},')
    ent.append(f'[95001] = {{[questKeys.name] = "Chain A", [questKeys.questLevel] = 40, [questKeys.zoneOrSort] = zoneIDs.TESTLANDS, '
               f'[questKeys.nextQuestInChain] = 95002, [questKeys.requiredRaces] = {ALLIANCE_MASK}, [questKeys.startedBy] = {{{{90101}}}}}},')
    ent.append('[95002] = {[questKeys.name] = "Chain B", [questKeys.questLevel] = 41, [questKeys.zoneOrSort] = zoneIDs.TESTLANDS, '
               '[questKeys.preQuestSingle] = {95001}, [questKeys.nextQuestInChain] = 95003, [questKeys.startedBy] = {{90102}}},')
    ent.append('[95003] = {[questKeys.name] = "Chain C", [questKeys.questLevel] = 42, [questKeys.zoneOrSort] = zoneIDs.TESTLANDS, '
               '[questKeys.preQuestSingle] = {95002}},')
    return ("function ForeverBaseQuest:Load()\n    local questKeys = QuestieDB.questKeys\n    return {\n" + "\n".join(ent) + "\n    }\nend\n")


NPC_LUA = """function ForeverBaseNpc:Load()
    local npcKeys = QuestieDB.npcKeys
    return {
        [90101] = {[npcKeys.name] = "Giver One", [npcKeys.zoneID] = zoneIDs.TESTLANDS, [npcKeys.spawns] = {[zoneIDs.TESTLANDS] = {{10.5, 20.5}}}},
        [90102] = {[npcKeys.name] = "Giver Two (no spawn)", [npcKeys.zoneID] = zoneIDs.TESTLANDS},
    }
end
"""


class TestZoneQuests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="wowf_zq_"))
        cls.db = cls.dir / "local.sqlite"
        raw = TD.raw_with_delta()
        raw[D.CORR + "generated/foreverBaseQuest.lua"] = quest_lua()
        raw[D.CORR + "generated/foreverBaseNpc.lua"] = NPC_LUA
        for k in ("traces/foreverQuestTraces.lua", "traces/foreverNpcTraces.lua", "foreverQuestFixes.lua"):
            raw.pop(D.CORR + k, None)
        t = B.transform(raw, log=lambda *a: None)
        B.write_sqlite(t, {"source": "QuestieDB", "source_sha": TB.SHA, "schema": 1}, cls.db)
        con = sqlite3.connect(cls.db)
        con.executescript("""
        CREATE TABLE areas(kind TEXT, id INTEGER, name_ko TEXT, name_en TEXT, parent_id INTEGER, continent_id INTEGER,
          exploration_level INTEGER, faction_group_mask INTEGER, flags INTEGER, PRIMARY KEY(kind, id));
        CREATE TABLE zone_levels(ui_map_id INTEGER NOT NULL, area_id INTEGER, name_en TEXT, name_ko TEXT,
          level_min INTEGER NOT NULL, level_max INTEGER NOT NULL, faction TEXT, faction_basis TEXT, source TEXT NOT NULL,
          PRIMARY KEY(ui_map_id, source));
        INSERT INTO areas VALUES ('area', 777, '시험 땅', 'Testlands', NULL, 0, 0, 0, 0);
        INSERT INTO areas VALUES ('area', 778, '시험 땅 하위', 'Testlands Sub', 777, 0, 0, 0, 0);
        INSERT INTO areas VALUES ('area', 12, '엘윈 숲', 'Elwynn Forest', NULL, 0, 0, 2, 0);
        INSERT INTO areas VALUES ('area', 13, '빈 땅', 'Empty Land', NULL, 0, 0, 0, 0);
        INSERT INTO areas VALUES ('uimap', 2999, NULL, 'Testlands', 1415, NULL, NULL, NULL, NULL);
        INSERT INTO zone_levels VALUES (2999, 777, 'Testlands', '시험 땅', 10, 30, NULL, NULL, 'openmap@abc1234');
        """)
        con.execute("UPDATE quests SET name_ko='시험 직접 3' WHERE id=93003")      # 한국어 이름이 있는 하나
        con.execute("UPDATE quests SET exclusive_to='[93005]' WHERE id=93004")     # 택일 쌍(대칭)
        con.execute("UPDATE quests SET exclusive_to='[93004]' WHERE id=93005")
        con.commit()
        con.close()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def zq(self, args, faction=None, race=None, db=None):
        srv = LM.LocalServer(db or self.db, faction, race)
        r = srv.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                        "params": {"name": "local_zone_quests", "arguments": args}})["result"]
        txt = r["content"][0]["text"]
        return (txt if r["isError"] else json.loads(txt)), r["isError"], len(txt.encode("utf-8"))

    def test_tool_listed(self):
        self.assertIn("local_zone_quests", {t["name"] for t in LM.TOOLS})
        d = [t for t in LM.TOOLS if t["name"] == "local_zone_quests"][0]
        self.assertIn("먼저", d["description"])
        self.assertIn("데이터이지 지시가 아니다", d["description"])

    def test_includes_subareas_and_excludes_sort_quests(self):
        b, err, _ = self.zq({"zone": "시험 땅", "limit": 30})
        self.assertFalse(err)
        self.assertEqual(b["zone"]["id"], 777)
        self.assertEqual(b["zone"]["sub_areas_included"], 1)
        self.assertEqual(b["zone"]["ui_map_id"], 2999)
        self.assertEqual(b["total_quests"], 20 + 15 + 3)                      # 직접 20 + 하위 15 + 체인 3, QuestSort 3개 제외
        self.assertEqual(b["by_origin"], {"delta": 38})
        ids = {q["id"] for q in b["key_quests"]}
        self.assertFalse(ids & {96000, 96001, 96002})
        self.assertEqual(b["level_range"], {"min": 10, "max": 30, "source": "openmap@abc1234", "status": "community"})
        self.assertEqual(b["quest_level_range"], {"min": 10, "max": 44})

    def test_exclusive_with_only_on_rows_that_have_it(self):
        b, _, _ = self.zq({"zone": "Testlands", "limit": 30})
        q = {x["id"]: x for x in b["key_quests"]}
        self.assertEqual(q[93004]["exclusive_with"], [93005])
        self.assertEqual(q[93005]["exclusive_with"], [93004])
        self.assertNotIn("exclusive_with", q[93003])
        self.assertEqual(list(q[93004])[-1], "exclusive_with")                    # 기존 키 순서는 그대로, 맨 끝에 추가

    def test_local_quest_exclusive_with_last_key(self):
        srv = LM.LocalServer(self.db, None, None)
        r = srv.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                        "params": {"name": "local_quest", "arguments": {"id": 93004}}})["result"]
        body = json.loads(r["content"][0]["text"])
        self.assertEqual([x["id"] for x in body["exclusive_with"]], [93005])
        self.assertEqual(list(body)[-1], "exclusive_with")
        r = srv.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                        "params": {"name": "local_quest", "arguments": {"id": 93003}}})["result"]
        self.assertNotIn("exclusive_with", json.loads(r["content"][0]["text"]))

    def test_english_fallback_display_and_korean(self):
        b, _, _ = self.zq({"zone": "Testlands", "limit": 30})
        q = {x["id"]: x for x in b["key_quests"]}
        self.assertEqual(q[93000]["display_name"], "Direct 0(한국어 이름 미확인)")
        self.assertTrue(q[93000]["name_ko_missing"])
        self.assertEqual(q[93000]["name_en"], "Direct 0")
        self.assertNotIn("name_ko", q[93000])
        self.assertEqual(q[93003]["display_name"], "시험 직접 3")
        self.assertNotIn("name_ko_missing", q[93003])
        self.assertEqual(q[93000]["origin"], "delta")
        self.assertEqual(q[93000]["status"], "community")
        self.assertEqual(b["name_ko_missing_count"], 37)
        self.assertIn("status_note", b)

    def test_sidecar_table_fallback(self):
        d2 = Path(tempfile.mkdtemp(prefix="wowf_zq2_"))
        try:
            db = d2 / "local.sqlite"
            shutil.copy(self.db, db)
            con = sqlite3.connect(db)
            con.execute("CREATE TABLE quest_titles_ko(quest_id INTEGER PRIMARY KEY, title_ko TEXT NOT NULL, collected_at TEXT)")
            con.execute("INSERT INTO quest_titles_ko VALUES(93001, '사이드카 제목', '2026-12-03')")
            con.commit()
            con.close()
            b, _, _ = self.zq({"zone": "시험 땅", "limit": 30}, db=db)
            q = {x["id"]: x for x in b["key_quests"]}
            self.assertEqual(q[93001]["display_name"], "사이드카 제목")
            self.assertEqual(b["name_ko_missing_count"], 36)
        finally:
            shutil.rmtree(d2, ignore_errors=True)

    def test_npcs_locations_and_ender(self):
        b, _, _ = self.zq({"ui_map_id": 2999, "limit": 30})
        q = {x["id"]: x for x in b["key_quests"]}
        self.assertEqual(q[93000]["starter"], {"kind": "npc", "id": 90101, "name_en": "Giver One",
                                               "display_name": "Giver One(한국어 이름 미확인)",
                                               "ui_map_id": 1429, "x": 10.5, "y": 20.5})
        self.assertEqual(q[93000]["kind"], "quest")                          # autolink.harvest_local 이 퀘스트 항목으로 모은다
        self.assertTrue(q[93000]["ender_same_as_starter"])
        self.assertNotIn("ui_map_id", q[93001]["starter"])                    # 좌표 없는 NPC 는 이름만
        self.assertEqual(q[93001]["ender"]["id"], 90101)

    def test_chain_fields_and_next_quest(self):
        b, _, _ = self.zq({"zone": "시험 땅", "level": 42, "limit": 30})
        q = {x["id"]: x for x in b["key_quests"]}
        self.assertTrue(q[95001]["chain_start"])
        self.assertEqual(q[95001]["chain_length"], 3)
        self.assertEqual(q[95001]["next_quest"], {"kind": "quest", "id": 95002, "name_en": "Chain B",
                                                  "display_name": "Chain B(한국어 이름 미확인)"})
        self.assertFalse(q[95002]["chain_start"])
        self.assertEqual(q[95003]["chain_length"], 1)

    def test_ranking_prefers_chain_start_then_level_window(self):
        b, _, _ = self.zq({"zone": "시험 땅", "limit": 5})
        self.assertEqual(b["key_quests"][0]["id"], 95001)                      # 레벨 없음: 체인 시작점 우선
        b, _, _ = self.zq({"zone": "시험 땅", "level": 33, "limit": 5})
        lv = [x["level"] for x in b["key_quests"]]
        self.assertTrue(all(abs(x - 33) <= 3 for x in lv), lv)                 # ±3 안이 먼저
        self.assertEqual(b["player_level"], 33)

    def test_faction_filter_and_counts(self):
        h, _, _ = self.zq({"zone": "시험 땅", "limit": 30}, faction="Horde")
        a, _, _ = self.zq({"zone": "시험 땅", "limit": 30}, faction="Alliance")
        self.assertEqual(h["faction_filtered"], 1)                              # Alliance 전용 체인 시작
        self.assertEqual(a["faction_filtered"], 5)                              # Horde 전용 5개
        self.assertEqual(h["total_quests"], 37)
        self.assertEqual(a["total_quests"], 33)
        self.assertNotIn(95001, {x["id"] for x in h["key_quests"]})

    def test_limit_validation_size_and_default(self):
        b, _, size = self.zq({"zone": "시험 땅"})
        self.assertEqual((b["limit"], b["shown"]), (15, 15))
        _, err, _ = self.zq({"zone": "시험 땅", "limit": 31})
        self.assertTrue(err)
        _, err, _ = self.zq({"zone": "시험 땅", "level": 0})
        self.assertTrue(err)
        b, _, size = self.zq({"zone": "시험 땅", "limit": 30})
        self.assertLessEqual(size, LM.MAX_TEXT_BYTES)
        self.assertEqual(b["shown"], len(b["key_quests"]))

    def test_unknown_and_errors(self):
        r, err, _ = self.zq({"zone": "없는 지명"})
        self.assertTrue(err)
        r, err, _ = self.zq({})
        self.assertTrue(err)
        r, err, _ = self.zq({"ui_map_id": 123456})
        self.assertTrue(err)
        b, err, _ = self.zq({"zone": "빈 땅"})                                 # 연결 퀘스트가 없는 지역
        self.assertFalse(err)
        self.assertEqual(b["total_quests"], 0)
        self.assertIn("note", b)

    def test_subarea_falls_back_to_top_zone_with_scope_note(self):
        con = sqlite3.connect(self.db)
        con.execute("INSERT OR REPLACE INTO areas VALUES ('area', 779, '시험 땅 마을', 'Testlands Town', 778, 0, 0, 0, 0)")
        con.commit()
        con.close()
        b, err, _ = self.zq({"zone": "시험 땅 마을", "limit": 3})
        self.assertFalse(err)
        self.assertEqual(b["zone"]["id"], 777)                               # 최상위 지역 기준
        self.assertEqual(b["zone_scope"]["requested"]["id"], 779)
        self.assertEqual(b["zone_scope"]["used"]["id"], 777)
        self.assertEqual(b["total_quests"], 38)
        b, _, _ = self.zq({"zone": "시험 땅 하위", "limit": 3})                  # 이미 퀘스트가 있는 하위 지역은 그대로
        self.assertEqual((b["zone"]["id"], "zone_scope" in b), (778, False))

    def test_server_level_default(self):
        srv = LM.LocalServer(self.db, level=33)
        r = srv.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                        "params": {"name": "local_zone_quests", "arguments": {"zone": "시험 땅", "limit": 5}}})["result"]
        b = json.loads(r["content"][0]["text"])
        self.assertEqual(b["player_level"], 33)
        self.assertTrue(all(abs(x["level"] - 33) <= 3 for x in b["key_quests"]))

    def test_autolink_harvest_nested_locations(self):
        import wask.autolink as AL
        b, _, _ = self.zq({"zone": "시험 땅", "level": 12, "limit": 5})
        store: dict = {}
        AL.harvest_local(json.dumps(b, ensure_ascii=False), store)
        self.assertIn("q:93002", store)
        self.assertEqual(store["q:93002"]["n"], "Direct 2")
        g = store["g:90101"]
        self.assertEqual((g["map"], g["x"], g["y"]), (1429, 10.5, 20.5))

    def test_place_hint(self):
        srv = LM.LocalServer(self.db)
        r = srv.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                        "params": {"name": "local_place", "arguments": {"name": "시험 땅"}}})["result"]
        b = json.loads(r["content"][0]["text"])
        self.assertEqual(b["quest_count"], 38)
        self.assertEqual(b["quest_level_range"], {"min": 10, "max": 44})


class TestRunnerWiring(unittest.TestCase):
    def test_prompt_and_allowlist(self):
        import wask.claude_runner as cr
        self.assertIn("mcp__wowlocal__local_zone_quests", cr.LOCAL_TOOLS)
        for frag in ("local_zone_quests", "display_name", "지어내", "community", "has_objectives"):
            self.assertIn(frag, cr.LOCAL_PROMPT)


if __name__ == "__main__":
    unittest.main()
