"""tools/wowf_db/delta.py 단위 테스트. 합성 Lua 로 구조만 흉내 낸다(실제 QuestieDB 델타 발췌를 복사하지 않는다). 네트워크 없음.

    python -X utf8 -m unittest discover -s tools/wowf_db -p "test_*.py"
"""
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
import delta as D  # noqa: E402
import test_build as TB  # noqa: E402

ENUM = {
    "src/corrections/enum/zones.lua": """local _, LibQuestieDB = ...
local constants = LibQuestieDB.Enum
constants.zoneIDs = {
  -- 합성
  ELWYNN_FOREST = 12,
  TESTLANDS = 777, -- 새 지역
  TESTLANDS_SUB = 778,
}
""",
    "src/corrections/enum/quests.lua": """constants.questFlags = { NONE = 0, SHARABLE = 8 }
constants.specialFlags = { NONE = 0, REPEATABLE = 1 }
constants.sortKeys = {
  WARRIOR = -81,
  CAMPING = -666,
}
""",
    "src/corrections/enum/npcs.lua": """constants.npcRanks = {
  NORMAL = 0,
  ELITE = 1,
}
""",
    "src/corrections/enum/items.lua": """constants.itemClasses = {
  QUEST = 12,
}
""",
    "src/corrections/enum/expansions.lua": """constants.raceMaskById = {
  [1] = 1, -- HUMAN
  [4] = 8, -- NIGHT_ELF
  [95] = 4294967296, -- SKYBORNE_ALLIANCE
}
local raceMaskById = constants.raceMaskById
local classicAlliance = raceMaskById[1] + raceMaskById[4]
constants.byExpansion = {
  Classic = {
    classKeys = { NONE = 0, WARRIOR = 1, MAGE = 128 },
    npcFlags = { NONE = 0, QUEST_GIVER = 2 },
    raceKeys = { NONE = 0, HUMAN = raceMaskById[1] },
  },
  Forever = {
    npcFlags = { NONE = 0, QUEST_GIVER = 2, BARBER = 33554432 },
    raceKeys = {
      NONE = 0,
      HUMAN = raceMaskById[1],
      NIGHT_ELF = raceMaskById[4],
      SKYBORNE_ALLIANCE = raceMaskById[95],
      ALL_ALLIANCE = classicAlliance + raceMaskById[95],
    },
  },
}
""",
}

BASE_QUEST = """local ForeverBaseQuest = QuestieLoader:CreateModule("ForeverBaseQuest")
function ForeverBaseQuest:Load()
    local questKeys = QuestieDB.questKeys
    local raceIDs = QuestieDB.raceKeys
    local zoneIDs = ZoneDB.zoneIDs
    return {
        [7] = { -- Kobold Camp Cleanup : https://example.invalid/synthetic
            [questKeys.questLevel] = 3,
            [questKeys.requiredLevel] = 2,
        },
        [90001] = { -- Synthetic Quest One
            [questKeys.name] = "Synthetic Quest One",
            [questKeys.requiredLevel] = 10,
            [questKeys.questLevel] = 12,
            [questKeys.zoneOrSort] = zoneIDs.TESTLANDS,
            [questKeys.requiredRaces] = raceIDs.NIGHT_ELF + raceIDs.SKYBORNE_ALLIANCE,
            [questKeys.startedBy] = {{90101}},
            [questKeys.finishedBy] = {{90101}},
            [questKeys.objectivesText] = {"Do the synthetic thing."},
            [questKeys.nextQuestInChain] = 90002,
            [questKeys.extraObjectives] = {{nil, 1, l10n("Not parsed"), 0}},
        },
        [90002] = { -- Synthetic Quest Two
            [questKeys.name] = "Synthetic Quest Two",
            [questKeys.requiredLevel] = 11,
            [questKeys.questLevel] = 13,
            [questKeys.zoneOrSort] = zoneIDs.TESTLANDS_SUB,
            [questKeys.preQuestSingle] = {90001},
            [questKeys.startedBy] = {{90101}},
            [questKeys.finishedBy] = {{90101}},
        },
        [90003] = { -- Synthetic Class Quest
            [questKeys.name] = "Synthetic Class Quest",
            [questKeys.questLevel] = 20,
            [questKeys.zoneOrSort] = sortKeys.CAMPING,
        },
        [90004] = { -- Unknown symbols
            [questKeys.name] = "Synthetic Unknown",
            [questKeys.questLevel] = 15,
            [questKeys.zoneOrSort] = zoneIDs.NO_SUCH_ZONE,
        },
    }
end
"""
BASE_NPC = """function ForeverBaseNpc:Load()
    local npcKeys = QuestieDB.npcKeys
    local zoneIDs = ZoneDB.zoneIDs
    local npcRanks = QuestieDB.npcRanks
    return {
        [90101] = { -- Synthetic Giver
            [npcKeys.name] = "Synthetic Giver",
            [npcKeys.minLevel] = 12,
            [npcKeys.maxLevel] = 12,
            [npcKeys.rank] = npcRanks.ELITE,
            [npcKeys.zoneID] = zoneIDs.TESTLANDS,
            [npcKeys.spawns] = {[zoneIDs.TESTLANDS] = {{10.5, 20.5}}},
            [npcKeys.questStarts] = {90001, 90002},
            [npcKeys.questEnds] = {90001, 90002},
        },
        [197] = { -- existing
            [npcKeys.questStarts_add] = {90001},
        },
    }
end
"""
BASE_OBJECT = """function ForeverBaseObject:Load()
    local objectKeys = QuestieDB.objectKeys
    return {
        [90201] = { [objectKeys.name] = "Synthetic Chest", [objectKeys.questEnds] = {90002} },
    }
end
"""
BASE_ITEM = """function ForeverBaseItem:Load()
    local itemKeys = QuestieDB.itemKeys
    return {
        [90301] = { [itemKeys.name] = "Synthetic Trinket", [itemKeys.class] = itemClasses.QUEST, [itemKeys.questRewards] = {90001} },
    }
end
"""
TRACES_QUEST = """function ForeverQuestTraces:Load()
    local questKeys = QuestieDB.questKeys
    return {
        [90001] = {
            [questKeys.questLevel] = 14,
            [questKeys.startedBy_add] = {{90101, 90102}},
        },
        [90005] = {
            [questKeys.name] = "Synthetic Traces Only",
            [questKeys.questLevel] = 21,
        },
    }
end
"""
TRACES_NPC = """function ForeverNpcTraces:Load()
    local npcKeys = QuestieDB.npcKeys
    return {
        [197] = {
            [npcKeys.spawns_add] = {[zoneIDs.ELWYNN_FOREST] = {{1.5, 2.5}}},
        },
    }
end
"""
DYNAMIC_TRACES = """function ForeverQuestDynamicTraces:LoadDynamic()
    local questKeys = QuestieDB.questKeys

    local questFixesHorde = {
        [90002] = { -- 진영별 시작 주체
            [questKeys.startedBy] = {{90102}},
            [questKeys.finishedBy] = {{90102}},
            [questKeys.questLevel] = 77,
        },
    }
    local questFixesAlliance = {
        [90002] = {
            [questKeys.startedBy] = {{90103}},
        },
        [90006] = {
            [questKeys.reputationReward] = {{1, 2}},
        },
    }
    if UnitFactionGroup("player") == "Horde" then return questFixesHorde end
    return questFixesAlliance
end
"""
FIXES_QUEST = """local QuestieCorrections = QuestieLoader:ImportModule("QuestieCorrections")
QuestieCorrections.itemObjectiveFirst[90001] = true

function ForeverQuestFixes:Load()
    local questKeys = QuestieDB.questKeys
    return {
        [90001] = {
            [questKeys.name] = "Synthetic Quest One (fixed)",
            [questKeys.questLevel] = 15,
            [questKeys.startedBy_remove] = {{90102}},
        },
        [7] = {
            [questKeys.preQuestSingle] = {},
            [questKeys.nextQuestInChain] = 0,
        },
        [90001] = {
            [questKeys.requiredLevel] = 11,
        },
    }
end

function ForeverQuestFixes:LoadDynamic()
    local questKeys = QuestieDB.questKeys
    return {
        [90001] = { [questKeys.questLevel] = 99 },
    }
end
"""
DELTA = {
    D.CORR + "generated/foreverBaseQuest.lua": BASE_QUEST,
    D.CORR + "generated/foreverBaseNpc.lua": BASE_NPC,
    D.CORR + "generated/foreverBaseObject.lua": BASE_OBJECT,
    D.CORR + "generated/foreverBaseItem.lua": BASE_ITEM,
    D.CORR + "traces/foreverQuestTraces.lua": TRACES_QUEST,
    D.CORR + "traces/foreverNpcTraces.lua": TRACES_NPC,
    D.CORR + "foreverQuestFixes.lua": FIXES_QUEST,
    D.CORR + "traces/foreverQuestDynamicTraces.lua": DYNAMIC_TRACES,
}


def raw_with_delta() -> dict:
    raw = dict(TB.RAW)
    raw["support/Forever/Zones/areaIdToUiMapId.lua"] = TB.ZONES.replace(
        "[12] = 1429, -- Elwynn Forest", "[12] = 1429, -- Elwynn Forest\n    [777] = 1429, -- Testlands\n    [778] = 1429, -- Sub -> Testlands")
    raw.update(ENUM)
    raw.update(DELTA)
    return raw


class TestParse(unittest.TestCase):
    def test_entries_symbols_and_failed_fields(self):
        ent, rep = D.parse_layer(BASE_QUEST)
        self.assertEqual(rep["entries"], 5)
        self.assertEqual(rep["failed_fields"], 1)                    # l10n("...") 호출 필드만 건너뜀
        self.assertIn("90001.questKeys.extraObjectives", rep["failed_examples"][0])
        f = {n: v for n, _op, v in ent[90001]}
        self.assertEqual(f["zoneOrSort"], {"$ref": "zoneIDs.TESTLANDS"})
        self.assertIn("$expr", f["requiredRaces"])
        self.assertEqual(f["startedBy"], [[90101]])

    def test_ops_keys_and_dynamic_ignored(self):
        ent, rep = D.parse_layer(TRACES_NPC)
        (name, op, val), = ent[197]
        self.assertEqual((name, op), ("spawns", "add"))
        self.assertEqual(val, {"@zoneIDs.ELWYNN_FOREST": [[1.5, 2.5]]})
        ent, _ = D.parse_layer(FIXES_QUEST)                           # LoadDynamic 의 [90001] 은 읽지 않는다
        self.assertEqual([v for n, _o, v in ent[90001] if n == "questLevel"], [15])
        self.assertEqual(D.parse_layer("nothing here")[1]["error"], "Load 함수 없음")

    def test_symbols(self):
        sym = D.build_symbols(ENUM)
        self.assertEqual(sym["zoneIDs"]["TESTLANDS"], 777)
        self.assertEqual(sym["sortKeys"]["CAMPING"], -666)
        self.assertEqual(sym["npcRanks"]["ELITE"], 1)
        self.assertEqual(sym["itemClasses"]["QUEST"], 12)
        self.assertEqual(sym["raceIDs"]["ALL_ALLIANCE"], 1 + 8 + (1 << 32))
        self.assertEqual(sym["npcFlags"]["BARBER"], 33554432)
        self.assertEqual(sym["classIDs"]["MAGE"], 128)                # Forever 에 없어 Classic 으로 대체

    def test_resolve_and_miss(self):
        sym = D.build_symbols(ENUM)
        miss: dict = {}
        self.assertEqual(D.resolve({"$expr": "raceIDs.HUMAN + raceIDs.NIGHT_ELF"}, sym, miss), 9)
        self.assertEqual(D.resolve({"@zoneIDs.TESTLANDS": [[1, 2]]}, sym, miss), {"777": [[1, 2]]})
        with self.assertRaises(D.Unresolved):
            D.resolve({"$ref": "zoneIDs.NOPE"}, sym, miss)
        self.assertEqual(miss, {"zoneIDs.NOPE": 1})


class TestApply(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.t = B.transform(raw_with_delta(), log=lambda *a: None)
        cls.q = {r["id"]: r for r in cls.t["rows"]["quest"]}
        cls.n = {r["id"]: r for r in cls.t["rows"]["npc"]}

    def test_without_delta_files_nothing_changes(self):
        t = B.transform(dict(TB.RAW), log=lambda *a: None)
        self.assertFalse(t["report"]["delta"]["applied"])
        self.assertTrue(all(r["origin"] == "base" and r["layers"] == "base" for r in t["rows"]["quest"]))
        self.assertEqual(len(t["rows"]["quest"]), 2)

    def test_new_rows_origin_and_layers(self):
        self.assertEqual((self.q[90001]["origin"], self.q[90001]["layers"]), ("delta", "delta,traces,fixes"))
        self.assertEqual((self.q[90005]["origin"], self.q[90005]["layers"]), ("traces", "traces"))
        self.assertEqual(self.q[7]["origin"], "base")
        self.assertEqual(self.q[7]["layers"], "base,delta,fixes")
        self.assertEqual(self.q[8]["layers"], "base")

    def test_precedence_base_delta_traces_fixes(self):
        r = self.q[90001]
        self.assertEqual(r["name_en"], "Synthetic Quest One (fixed)")      # fixes > delta
        self.assertEqual(r["level"], 15)                                    # delta 12 -> traces 14 -> fixes 15 (Dynamic 99 무시)
        self.assertEqual(r["min_level"], 11)                                # 같은 ID 의 둘째 항목도 이어서 적용
        self.assertEqual(self.q[7]["level"], 3)                             # delta 가 기본 값을 덮음
        self.assertEqual(self.q[7]["min_level"], 2)

    def test_symbols_resolved_and_masks(self):
        r = self.q[90001]
        self.assertEqual(r["zone_id"], 777)
        self.assertEqual(r["ui_map_id"], 1429)
        self.assertEqual(r["race_mask"], 8 + (1 << 32))
        self.assertEqual(self.q[90003]["zone_id"], -666)
        self.assertIsNone(self.q[90003]["ui_map_id"])                        # QuestSort 는 지도 없음
        self.assertIsNone(self.q[90004]["zone_id"])                          # 해석 실패 심볼: 그 필드만 NULL
        self.assertEqual(self.q[90004]["level"], 15)
        miss = self.t["report"]["delta"]["unresolved_symbols"]
        self.assertEqual(miss, {"zoneIDs.NO_SUCH_ZONE": 1})

    def test_add_remove_and_delete(self):
        self.assertEqual(json.loads(self.q[90001]["starters"])["npc"], [90101])   # traces add 90102, fixes remove 90102
        self.assertEqual(json.loads(self.q[7]["pre_quest_single"]), [])            # `{}` = 삭제
        self.assertEqual(self.q[7]["next_quest"], 0)
        npc = self.n[197]
        self.assertIn(90001, json.loads(npc["quest_starts"]))
        self.assertEqual(npc["layers"], "base,delta,traces")

    def test_dynamic_traces_union_of_both_factions(self):
        st = json.loads(self.q[90002]["starters"])["npc"]
        self.assertEqual(sorted(st), [90101, 90102, 90103])                  # 정적 [90101] + 양 진영 합집합
        self.assertEqual(json.loads(self.q[90002]["enders"])["npc"], [90101, 90102])
        self.assertEqual(self.q[90002]["level"], 13)                          # 동적 트레이스의 다른 필드(레벨 77)는 안 읽는다
        self.assertNotIn(90006, self.q)                                       # 시작/종료 주체가 없으면 행을 만들지 않는다
        self.assertEqual(self.t["report"]["delta"]["layers"]["traces"]["quest"]["dynamic_union_entries"], 2)

    def test_new_npc_object_item_and_locations(self):
        n = self.n[90101]
        self.assertEqual((n["name_en"], n["name_ko"], n["rank"], n["zone_id"], n["ui_map_id"]),
                         ("Synthetic Giver", None, 1, 777, 1429))
        locs = [x for x in self.t["locations"] if x[0] == "npc" and x[1] == 90101]
        self.assertEqual([(x[4], x[5], x[6], x[8]) for x in locs], [(1429, 10.5, 20.5, "ok")])
        added = [x for x in self.t["locations"] if x[0] == "npc" and x[1] == 197 and x[3] == 12]
        self.assertTrue(any((x[5], x[6]) == (1.5, 2.5) for x in added))      # spawns_add 가 기존 NPC 에 좌표를 더함
        o = {r["id"]: r for r in self.t["rows"]["object"]}[90201]
        self.assertEqual(o["origin"], "delta")
        it = {r["id"]: r for r in self.t["rows"]["item"]}[90301]
        self.assertEqual((it["class_id"], it["origin"]), (12, "delta"))
        self.assertEqual(json.loads(self.q[90001]["reward_items"]), [90301])  # 아이템 questRewards 역색인

    def test_overrides_logged_with_old_values(self):
        ov = {(k, i, f, l): (o, n) for k, i, f, l, o, n in self.t["overrides"]}
        self.assertEqual(ov[("quest", 7, "questLevel", "delta")][1], "3")
        self.assertEqual(ov[("quest", 90001, "questLevel", "traces")], ("12", "14"))
        self.assertEqual(ov[("quest", 90001, "questLevel", "fixes")], ("14", "15"))
        self.assertEqual(self.t["report"]["new_by_origin"]["quest"],
                         {"base": 2, "delta": 4, "traces": 1, "fixes": 0})

    def test_sqlite_columns_sources_and_overrides_table(self):
        d = Path(tempfile.mkdtemp(prefix="wowf_delta_"))
        try:
            db = d / "local.sqlite"
            B.write_sqlite(self.t, {"source": "QuestieDB", "source_sha": TB.SHA, "schema": 1}, db)
            con = sqlite3.connect(db)
            self.assertEqual(con.execute("SELECT origin, layers FROM quests WHERE id=90001").fetchone(),
                             ("delta", "delta,traces,fixes"))
            self.assertEqual(con.execute("SELECT COUNT(*) FROM delta_overrides WHERE kind='quest' AND id=90001").fetchone()[0], 4)
            src = con.execute("SELECT source FROM sources WHERE entity_kind='quest' AND entity_id=90001").fetchone()[0]
            self.assertIn("delta layers", src)
            self.assertEqual(con.execute("SELECT DISTINCT origin FROM locations WHERE kind='npc' AND id=90101").fetchall(),
                             [("delta",)])
            self.assertEqual(con.execute("SELECT DISTINCT origin FROM locations WHERE kind='npc' AND id=240").fetchall(),
                             [("base",)])
            self.assertIn("foreverQuestDB", con.execute("SELECT source FROM sources WHERE entity_kind='quest' "
                                                        "AND entity_id=8").fetchone()[0])
            con.close()
        finally:
            shutil.rmtree(d, ignore_errors=True)


LEGACY_QUEST = """function QuestieQuestFixes:Load()
    local questKeys = QuestieDB.questKeys
    return {
        [7] = { -- 148 에 해당: 선행을 비우고 브레드크럼을 건다
            [questKeys.preQuestSingle] = {},
            [questKeys.breadcrumbs] = {8}, -- #1173
            [questKeys.questLevel] = 4,
            [questKeys.objectivesText] = {}, -- 클래식 영문 목표문 삭제(349 같은 항목): 기본 DB 값을 유지한다
        },
        [8] = { -- 165 에 해당
            [questKeys.breadcrumbForQuestId] = 7,
            [questKeys.nextQuestInChain] = 7,
            [questKeys.objectivesText] = {"Find it, legacy text."},
        },
        [99999] = { -- 기본 DB 에 없는 ID: 행을 만들지 않는다
            [questKeys.name] = "Not In Base",
            [questKeys.breadcrumbForQuestId] = 7,
        },
    }
end
"""
TRACES_BREADCRUMB = """function ForeverQuestTraces:Load()
    local questKeys = QuestieDB.questKeys
    return {
        [7] = { [questKeys.breadcrumbs_add] = {90001} },
        [8] = { [questKeys.breadcrumbForQuestId] = 90001 },
    }
end
"""


def raw_with_legacy(breadcrumb_keys: bool = True, traces: bool = False) -> dict:
    """합성 퀘스트 7(=148), 8(=165)에 브레드크럼 보정을 건 입력. 기본 데이터 파일의 키 목록에 두 키를 더한다."""
    raw = raw_with_delta()
    raw[D.CORR + "legacy/classicQuestFixes.lua"] = LEGACY_QUEST
    if traces:
        raw[D.CORR + "traces/foreverQuestTraces.lua"] = TRACES_BREADCRUMB
    if breadcrumb_keys:
        src = raw["data/Forever/foreverQuestDB.lua"]
        raw["data/Forever/foreverQuestDB.lua"] = src.replace(
            "    ['nextQuestInChain'] = 22,\n", "    ['nextQuestInChain'] = 22,\n    ['breadcrumbForQuestId'] = 23,\n    ['breadcrumbs'] = 24,\n")
        raw["src/meta/questMeta.lua"] = TB._meta(TB.QUEST_KEYS + ["breadcrumbForQuestId", "breadcrumbs", "requiredMaxLevel"])
    return raw


class TestLegacyBreadcrumbs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        quiet = lambda *a: None  # noqa: E731
        cls.t = B.transform(raw_with_legacy(), log=quiet)
        cls.q = {r["id"]: r for r in cls.t["rows"]["quest"]}
        cls.plain = {r["id"]: r for r in B.transform(raw_with_delta(), log=quiet)["rows"]["quest"]}
        cls.chained = {r["id"]: r for r in B.transform(raw_with_legacy(traces=True), log=quiet)["rows"]["quest"]}

    def test_breadcrumb_columns_filled_and_prerequisite_cleared(self):
        q7, q8 = self.q[7], self.q[8]
        self.assertEqual(q7["breadcrumbs"], "[8]")
        self.assertIsNone(q7["breadcrumb_for"])
        self.assertEqual(q7["pre_quest_single"], "[]")                # 기본 DB 는 {783}: 보정의 `{}` 가 비운다
        self.assertEqual(self.plain[7]["pre_quest_single"], "[]")     # delta/fixes 가 이미 비우는 퀘스트라 이 쪽에서도 같다
        self.assertEqual(q8["breadcrumb_for"], 7)
        self.assertIsNone(q8["breadcrumbs"])

    def test_prerequisite_is_cleared_by_legacy_alone(self):
        raw = raw_with_legacy()
        for p in (D.CORR + "foreverQuestFixes.lua", D.CORR + "generated/foreverBaseQuest.lua"):
            raw[p] = "function X:Load()\n  return {\n  }\nend\n"
        q = {r["id"]: r for r in B.transform(raw, log=lambda *a: None)["rows"]["quest"]}
        self.assertEqual(q[7]["pre_quest_single"], "[]")
        self.assertEqual(q[7]["breadcrumbs"], "[8]")
        self.assertEqual(q[7]["layers"], "base,legacy")

    def test_quests_without_breadcrumb_values_are_null(self):
        self.assertTrue(all(r["breadcrumb_for"] is None and r["breadcrumbs"] is None
                            for qid, r in self.q.items() if qid not in (7, 8)))
        self.assertTrue(all("breadcrumb_for" in r and "breadcrumbs" in r for r in self.q.values()))

    def test_columns_are_null_when_data_has_no_breadcrumb_keys(self):
        t = B.transform(raw_with_legacy(breadcrumb_keys=False), log=lambda *a: None)
        self.assertTrue(all(r["breadcrumb_for"] is None and r["breadcrumbs"] is None for r in t["rows"]["quest"]))
        t = B.transform(dict(TB.RAW), log=lambda *a: None)             # 보정 파일이 하나도 없는 입력
        self.assertTrue(all(r["breadcrumb_for"] is None and r["breadcrumbs"] is None for r in t["rows"]["quest"]))

    def test_legacy_runs_first_and_later_layers_win(self):
        self.assertEqual(self.q[7]["level"], 3)                        # legacy 4 -> delta 3
        self.assertEqual(self.q[7]["layers"], "base,legacy,delta,fixes")
        self.assertEqual(self.q[7]["origin"], "base")                  # legacy 는 기존 행만 고친다. 출처 구분(base)은 그대로
        self.assertEqual(self.chained[7]["breadcrumbs"], "[8, 90001]")  # traces 의 add 가 legacy 값 뒤에 붙는다
        self.assertEqual(self.chained[8]["breadcrumb_for"], 90001)     # traces 의 교체가 legacy 값을 이긴다
        ov = {(k, i, f, l): (o, n) for k, i, f, l, o, n in self.t["overrides"]}
        self.assertEqual(ov[("quest", 7, "questLevel", "legacy")], ("2", "4"))
        self.assertEqual(ov[("quest", 7, "questLevel", "delta")], ("4", "3"))
        self.assertIn(("quest", 7, "preQuestSingle", "legacy"), ov)

    def test_empty_objectives_text_keeps_base_value_but_other_empties_still_delete(self):
        self.assertEqual(json.loads(self.q[7]["objectives_en"]), ["Kill 10 Kobold Vermin."])   # `{}` 는 삭제로 읽지 않는다
        self.assertEqual(self.q[7]["pre_quest_single"], "[]")                                    # 다른 필드의 `{}` 는 그대로 삭제
        self.assertEqual(json.loads(self.q[8]["objectives_en"]), ["Find it, legacy text."])      # 비어 있지 않은 값은 적용
        self.assertEqual(self.t["report"]["delta"]["layers"]["legacy"]["quest"]["kept_on_empty"], 1)
        ov = {(k, i, f, l) for k, i, f, l, o, n in self.t["overrides"]}
        self.assertNotIn(("quest", 7, "objectivesText", "legacy"), ov)

    def test_ids_missing_from_base_are_skipped_not_created(self):
        self.assertNotIn(99999, self.q)
        self.assertEqual(len(self.q), len(self.plain))
        self.assertEqual(self.t["report"]["delta"]["layers"]["legacy"]["quest"]["skipped_missing"], 1)
        self.assertEqual(self.t["report"]["new_by_origin"]["quest"], {"base": 2, "delta": 4, "traces": 1, "fixes": 0})

    def test_columns_reach_sqlite_and_layer_is_audited(self):
        import overrides as OV
        self.assertEqual(OV.LAYER_POLICY["legacy"], "questie_delta_layers")
        d = Path(tempfile.mkdtemp(prefix="wowf_legacy_"))
        try:
            db = d / "local.sqlite"
            B.write_sqlite(self.t, {"source": "QuestieDB", "source_sha": TB.SHA, "schema": 1}, db)
            con = sqlite3.connect(db)
            self.assertEqual(con.execute("SELECT breadcrumb_for, breadcrumbs, pre_quest_single FROM quests WHERE id=7").fetchone(),
                             (None, "[8]", "[]"))
            self.assertEqual(con.execute("SELECT breadcrumb_for, breadcrumbs FROM quests WHERE id=8").fetchone(), (7, None))
            self.assertEqual(con.execute("SELECT typeof(breadcrumb_for), typeof(breadcrumbs) FROM quests WHERE id=90001").fetchone(),
                             ("null", "null"))
            con.close()
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_legacy_quest_file_is_pinned_before_the_generated_layer(self):
        path = D.CORR + "legacy/classicQuestFixes.lua"
        self.assertEqual([p for p in D.DELTA_FILES if "legacy" in p], [path])         # 퀘스트 파일 하나만
        self.assertLess(D.DELTA_FILES.index(path), D.DELTA_FILES.index(D.CORR + "generated/foreverBaseQuest.lua"))
        self.assertIn(path, B.QDB_FILES)
        lock = json.loads(Path(B.LOCK_PATH).read_text(encoding="utf-8"))
        pinned = {f["path"]: f for f in lock["sources"][0]["files"]}
        self.assertRegex(pinned[path]["blob_sha"], r"^[0-9a-f]{40}$")
        self.assertEqual([f["path"] for f in lock["sources"][0]["files"]], B.QDB_FILES)    # 잠금과 빌더 목록이 같은 순서


class TestTitles(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="wowf_titles_"))
        self.db = self.d / "local.sqlite"
        t = B.transform(raw_with_delta(), log=lambda *a: None)
        B.write_sqlite(t, {"source": "QuestieDB", "source_sha": TB.SHA, "schema": 1}, self.db)
        (self.d / "collected").mkdir()
        self.side = self.d / "collected" / "quest_titles_ko.json"

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def write(self, titles, build="1.60.1.71139"):
        self.side.write_text(json.dumps({"_meta": {"build": build, "collected_at": "2026-12-03T10:00:00"},
                                         "titles": titles}, ensure_ascii=False), encoding="utf-8")

    def name(self, qid):
        con = sqlite3.connect(self.db)
        try:
            return con.execute("SELECT name_ko FROM quests WHERE id=?", (qid,)).fetchone()[0]
        finally:
            con.close()

    def test_skip_when_missing(self):
        self.assertIn("skipped", D.apply_titles(self.db, log=lambda *a: None))

    def test_client_title_wins_and_original_is_recorded_and_idempotent(self):
        self.write({"90001": "합성 퀘스트 하나", "7": "클라이언트가 이긴다", "999999": "없는 ID", "abc": "x", "90002": ""})
        r = D.apply_titles(self.db, log=lambda *a: None)
        self.assertEqual((r["titles"], r["filled_name_ko"], r["replaced_name_ko"], r["unknown_quest_ids"], r["invalid"]),
                         (3, 1, 1, 1, 2))
        self.assertEqual(self.name(90001), "합성 퀘스트 하나")
        self.assertEqual(self.name(7), "클라이언트가 이긴다")                  # 클라이언트 API 제목 우선(사용자 결정)
        self.assertIsNone(self.name(90002))
        con = sqlite3.connect(self.db)
        self.assertEqual(con.execute("SELECT title_ko, collected_at FROM quest_titles_ko WHERE quest_id=90001").fetchone(),
                         ("합성 퀘스트 하나", "2026-12-03T10:00:00"))
        self.assertEqual(con.execute("SELECT name_ko FROM names_ko WHERE kind='quest' AND id=90001").fetchone()[0],
                         "합성 퀘스트 하나")
        self.assertEqual(con.execute("SELECT name_ko FROM names_ko WHERE kind='quest' AND id=7").fetchone()[0],
                         "클라이언트가 이긴다")
        ov = con.execute("SELECT id, old_value, new_value FROM delta_overrides WHERE kind='quest' AND field='name_ko' "
                         "AND layer='client'").fetchall()
        self.assertEqual(ov, [(7, "코볼트 소탕", "클라이언트가 이긴다")])        # 덮어쓴 원래 이름 기록(새로 채운 90001 은 없음)
        con.close()
        self.write({"90001": "바뀐 제목", "7": "다시 바뀐 제목"})                # 사이드카가 갱신되면 새 값, 원래 이름 기록은 유지
        D.apply_titles(self.db, log=lambda *a: None)
        self.assertEqual((self.name(90001), self.name(7)), ("바뀐 제목", "다시 바뀐 제목"))
        D.apply_titles(self.db, log=lambda *a: None)
        con = sqlite3.connect(self.db)
        self.assertEqual(con.execute("SELECT old_value, new_value FROM delta_overrides WHERE kind='quest' AND id=7 "
                                     "AND layer='client'").fetchall(), [("코볼트 소탕", "다시 바뀐 제목")])
        self.assertEqual(con.execute("SELECT count(*) FROM delta_overrides WHERE layer='client' AND id=90001").fetchone()[0], 0)
        con.close()

    def test_same_title_is_not_a_replacement(self):
        self.write({"7": "코볼트 소탕"})                                       # 기존 l10n 과 같으면 기록하지 않는다
        r = D.apply_titles(self.db, log=lambda *a: None)
        self.assertEqual((r["filled_name_ko"], r["replaced_name_ko"]), (0, 0))

    def test_bad_json_is_skipped(self):
        self.side.write_text("{not json", encoding="utf-8")
        self.assertIn("skipped", D.apply_titles(self.db, log=lambda *a: None))


if __name__ == "__main__":
    unittest.main()
