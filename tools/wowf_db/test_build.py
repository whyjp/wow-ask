"""tools/wowf_db/build.py 단위 테스트. 네트워크 없이 작은 표본 Lua 로 파서/변환/색인/애드온 출력을 확인한다.

    python -X utf8 -m unittest discover -s tools/wowf_db -p "test_*.py"
"""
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

import build as B  # noqa: E402
from api_catalog import _Parser, git_blob_sha  # noqa: E402

QUEST_DB = """-- AUTO GENERATED FILE! DO NOT EDIT!
local QuestieDB = QuestieLoader:ImportModule("QuestieDB");
QuestieDB.questKeys = {
    ['name'] = 1, -- string
    ['startedBy'] = 2, -- table
        --['creatureStart'] = 1, -- table {creature(int),...}
    ['finishedBy'] = 3, -- table
    ['requiredLevel'] = 4, -- int
    ['questLevel'] = 5, -- int
    ['requiredRaces'] = 6,
    ['requiredClasses'] = 7,
    ['objectivesText'] = 8,
    ['triggerEnd'] = 9,
    ['objectives'] = 10,
    ['sourceItemId'] = 11,
    ['preQuestGroup'] = 12,
    ['preQuestSingle'] = 13,
    ['childQuests'] = 14,
    ['inGroupWith'] = 15,
    ['exclusiveTo'] = 16,
    ['zoneOrSort'] = 17,
    ['requiredSkill'] = 18,
    ['requiredMinRep'] = 19,
    ['requiredMaxRep'] = 20,
    ['requiredSourceItems'] = 21,
    ['nextQuestInChain'] = 22,
}
QuestieDB.questData = [[return {
[7] = {"Kobold Camp Cleanup",{{197}},{{197}},1,2,4294967373,nil,{"Kill 10 Kobold Vermin."},nil,nil,nil,nil,{783},nil,nil,nil,9},
[8] = {'A Rogue\\'s Deal',{nil,{31}},{nil,{32}},1,5,nil,nil,nil,{"Find it",{[12]={{50.5,60.25}}}},nil,nil,{5},nil,nil,nil,{7,999,8},12,nil,nil,nil,nil,9},
[9] = {"Bad",{{Foo.Bar}}},
this line is broken
}]]
"""
NPC_DB = """QuestieDB.npcKeys = {
    ['name'] = 1, ['minLevelHealth'] = 2, ['maxLevelHealth'] = 3, ['minLevel'] = 4, ['maxLevel'] = 5,
    ['rank'] = 6, ['spawns'] = 7, ['waypoints'] = 8, ['zoneID'] = 9, ['questStarts'] = 10, ['questEnds'] = 11,
    ['factionID'] = 12, ['friendlyToFaction'] = 13, ['subName'] = 14, ['npcFlags'] = 15,
}
QuestieDB.npcData = [[return {
[197] = {"Marshal McBride",1,1,10,10,0,{[9]={{48.92,41.61}},[12]={{1,2}}},nil,12,{7},{7},12,"A","Quest Giver",2},
[240] = {"Marshal Dughan",1,1,25,25,0,{[12]={{42.11,65.93}}},nil,12,nil,nil,12,"A",nil,3},
[300] = {"Dungeon Boss",1,1,30,30,1,{[209]={{-1,-1}}},nil,209},
[301] = {"Lost Thing",1,1,5,5,0,{[99999]={{10,10}}},nil,99999},
}]]
"""
ITEM_DB = """QuestieDB.itemKeys = {
    ['name'] = 1, ['npcDrops'] = 2, ['objectDrops'] = 3, ['itemDrops'] = 4, ['startQuest'] = 5,
    ['questRewards'] = 6, ['flags'] = 7, ['foodType'] = 8, ['itemLevel'] = 9, ['requiredLevel'] = 10,
    ['ammoType'] = 11, ['class'] = 12, ['subClass'] = 13, ['vendors'] = 14, ['relatedQuests'] = 15,
}
QuestieDB.itemData = [[return {
[2589] = {"Linen Cloth",{197,240},nil,nil,nil,nil,nil,nil,5,0,0,7,0},
[3825] = {"Elixir of Fortitude",nil,nil,nil,nil,{7,8},nil,nil,35,25,0,0,0,{240}},
}]]
"""
OBJECT_DB = """QuestieDB.objectKeys = {
    ['name'] = 1, ['questStarts'] = 2, ['questEnds'] = 3, ['spawns'] = 4, ['zoneID'] = 5, ['factionID'] = 6,
}
QuestieDB.objectData = [[return {
[31] = {"Old Lion Statue",{8},nil,{[12]={{79.4,46.83}}},12},
[32] = {"Sunken Chest",nil,{8},{[1]={{36.43,54.66}}},1},
}]]
"""


def _meta(keys: list[str]) -> str:
    body = "\n".join(f"    -- comment {{with braces}}\n    ['{k}'] = {i}," for i, k in enumerate(keys, 1))
    return f"local _, LibQuestieDB = ...\nlocal meta = {{\n  keys = {{\n{body}\n  }},\n}}\nreturn meta\n"


QUEST_KEYS = re.findall(r"^    \['(\w+)'\]", QUEST_DB, re.M)
META = {
    "quest": _meta(QUEST_KEYS + ["requiredMaxLevel"]),
    "npc": _meta(["name", "minLevelHealth", "maxLevelHealth", "minLevel", "maxLevel", "rank", "spawns", "waypoints",
                  "zoneID", "questStarts", "questEnds", "factionID", "friendlyToFaction", "subName", "npcFlags"]),
    "item": _meta(["name", "npcDrops", "objectDrops", "itemDrops", "startQuest", "questRewards", "flags", "foodType",
                   "itemLevel", "requiredLevel", "ammoType", "class", "subClass", "vendors", "relatedQuests",
                   "teachesSpell"]),
    "object": _meta(["name", "questStarts", "questEnds", "spawns", "zoneID", "factionID", "waypoints"]),
}
L10N = {
    "quest": 'if GetLocale() ~= "koKR" then return end\nl10n.questLookup["koKR"] = loadstring([[return {\n'
             '[7] = {"코볼트 소탕", {"코볼트 졸개 10마리를 처치해야 합니다."}},\n[555] = {"데이터 없는 퀘스트", nil},\n}]])\n',
    "npc": 'l10n.npcNameLookup["koKR"] = loadstring([[return {\n[197] = {"치안대장 맥브라이드","퀘스트 제공자"},\n'
           '[240] = {"치안대장 더그한",nil},\n}]])\n',
    "item": 'l10n.itemLookup["koKR"] = loadstring([[return {\n[2589] = "리넨 옷감",\n[3825] = "잘못된 이름",\n}]])\n',
    "object": 'l10n.objectLookup["koKR"] = loadstring([[return {\n[31] = "오래된 사자상",\n}]])\n',
}
OVERRIDES = """local l10n = QuestieLoader:ImportModule("l10n")
local itemOverrides = {
    deDE = { [3825] = "Elixier" },
    koKR = { [3825] = "하급 인내의 비약" },
}
l10n.itemLookupOverrides = itemOverrides[GetLocale()]
"""
ZONES = """local ZoneDB = QuestieLoader:ImportModule("ZoneDB")
ZoneDB.private.areaIdToUiMapIdOverride = [[return {
    [0] = 0, -- Existing fail-safe
    [2257] = 0, -- Deeprun Tram: retain existing display suppression
    [10073] = 1414, -- Synthetic AreaID: Kalimdor continent map
    [209] = 310, -- Referenced dungeon area
}]]
ZoneDB.private.areaIdToUiMapId = [[return {
    [1] = 1426, -- Dun Morogh
    [9] = 1429, -- Northshire Valley -> Elwynn Forest
    [12] = 1429, -- Elwynn Forest
    [77] = 9999, -- Not native
}]]
"""
CONVERSION = {"geometry": {"transforms": [{"ui_map_id": 1426}, {"ui_map_id": 1429}],
                           "added_maps": [{"ui_map_id": 2482}], "unsupported": [{"ui_map_id": 1414}],
                           "target_build": "1.60.1.69893"},
              "files": {"data/Forever/foreverNpcDB.lua": {"output_sha256": "0" * 64}}}

RAW = {
    "LICENSE.md": "# Licensing\n\nQuestieDB's initial data, schema and corrections were imported from Questie.\n"
                  "Because QuestieDB and the Questie content ... \"all rights reserved\".\n",
    "gpl-3.0.md": "GNU GENERAL PUBLIC LICENSE Version 3\n",
    "PROVENANCE.md": "**[`454b9d072965ee8f1a881429260fcf1fac8d60f7`](https://x)**\n",
    "data/Forever/foreverQuestDB.lua": QUEST_DB, "data/Forever/foreverNpcDB.lua": NPC_DB,
    "data/Forever/foreverItemDB.lua": ITEM_DB, "data/Forever/foreverObjectDB.lua": OBJECT_DB,
    "data/Forever/conversion.json": json.dumps(CONVERSION),
    "l10n/Forever/lookupQuests/koKR.lua": L10N["quest"], "l10n/Forever/lookupNpcs/koKR.lua": L10N["npc"],
    "l10n/Forever/lookupItems/koKR.lua": L10N["item"], "l10n/Forever/lookupObjects/koKR.lua": L10N["object"],
    "l10n/Forever/lookupOverrides.lua": OVERRIDES,
    "src/meta/questMeta.lua": META["quest"], "src/meta/npcMeta.lua": META["npc"],
    "src/meta/itemMeta.lua": META["item"], "src/meta/objectMeta.lua": META["object"],
    "support/Forever/Zones/areaIdToUiMapId.lua": ZONES,
}
QUESTIE_LICENSE = "# Licensing (Questie)\n"
SHA = "a" * 40
QSHA = "b" * 40


def make_lock() -> dict:
    def files(d):
        return [{"path": p, "blob_sha": git_blob_sha(t.encode("utf-8")), "size": len(t.encode("utf-8"))}
                for p, t in d.items()]
    return {"schema": 1, "sources": [
        {"repo": B.QDB_REPO, "ref": "HEAD", "sha": SHA, "commit_date": "2026-12-01T00:00:00Z", "role": "data",
         "acquired": "2026-12-02", "files": files(RAW)},
        {"repo": B.QUESTIE_REPO, "ref": "HEAD", "sha": QSHA, "commit_date": "2026-12-01T00:00:00Z",
         "role": "license-reference", "acquired": "2026-12-02", "files": files({"LICENSE.md": QUESTIE_LICENSE})}],
        "wago": B.WAGO_DEFAULT}


def fake_fetch(calls):
    def fetch(repo, sha, path):
        calls.append((repo, sha, path))
        return (QUESTIE_LICENSE if repo == B.QUESTIE_REPO else RAW[path]).encode("utf-8")
    return fetch


def parse_addon_file(text: str) -> tuple[str, dict]:
    """생성된 Data_*.lua 를 같은 리터럴 파서로 다시 읽는다(실행하지 않음)."""
    m = re.search(r"^local _, T = \.\.\.\nT\.(\w+) = ", text, re.M)
    assert m, "형식이 다르다"
    p = _Parser(text[m.end():])
    v = p.value()
    assert p.peek()[0] == "eof"
    return m.group(1), v


class TestParsers(unittest.TestCase):
    def test_parse_entries_literals_and_failures(self):
        body = B._long_string(QUEST_DB, "questData")
        rows, failed = B.parse_entries(body)
        self.assertEqual(sorted(rows), [7, 8])
        self.assertEqual(rows[8][0], "A Rogue's Deal")
        self.assertIsNone(rows[8][1][0])                  # nil 구멍 유지
        self.assertEqual(len(failed), 2)                  # 이름 참조 1, 형식 아님 1

    def test_parse_value_rejects_calls_and_refs(self):
        for bad in ('{GetLocale()}', '{Foo.Bar}', '{1} os.exit()', '{1+2}'):
            with self.assertRaises(Exception):
                B.parse_value(bad)
        self.assertEqual(B.parse_value('{1,nil,"x"},'), [1, None, "x"])

    def test_key_enum_ignores_commented_subkeys(self):
        keys = B.key_enum(QUEST_DB, r"QuestieDB\.questKeys")
        self.assertNotIn("creatureStart", keys)
        self.assertEqual(keys["zoneOrSort"], 17)
        self.assertEqual(B.fields_for("quest", QUEST_DB, META["quest"])["name"], 1)

    def test_fields_mismatch_raises(self):
        bad = META["npc"].replace("['rank'] = 6", "['rank'] = 7")
        with self.assertRaises(B.BuildError):
            B.fields_for("npc", NPC_DB, bad)

    def test_overrides_koKR_only(self):
        self.assertEqual(B.parse_overrides(OVERRIDES), {3825: "하급 인내의 비약"})

    def test_long_strings_names(self):
        self.assertIn('l10n.questLookup["koKR"]', B.long_strings(L10N["quest"]))

    def test_zone_resolver(self):
        zr = B.ZoneResolver(B.parse_zone_map(ZONES), B.native_maps(CONVERSION))
        self.assertEqual(zr.resolve(12), (1429, "ok"))
        self.assertEqual(zr.resolve(9), (1429, "ancestor"))
        self.assertEqual(zr.resolve(2257), (None, "suppressed"))
        self.assertEqual(zr.resolve(209), (None, "legacy"))
        self.assertEqual(zr.resolve(10073), (1414, "ok"))
        self.assertEqual(zr.resolve(77), (None, "non_native"))
        self.assertEqual(zr.resolve(123456), (None, "unmapped"))
        self.assertEqual(zr.resolve(-366), (None, "unmapped"))   # 음수 = QuestSort, 지도 아님

    def test_lua_str_escapes(self):
        s = 'a"b\\c\nd\x01'
        self.assertEqual(B.parse_value(B.lua_str(s)), s)


class TestTransform(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.t = B.transform(dict(RAW), log=lambda *a: None)

    def row(self, kind, eid):
        return next(r for r in self.t["rows"][kind] if r["id"] == eid)

    def test_counts_and_failures(self):
        rep = self.t["report"]
        self.assertEqual(rep["rows"], {"quest": 2, "npc": 4, "item": 2, "object": 2})
        self.assertEqual(rep["parse_failures"]["quest"]["data_count"], 2)
        self.assertEqual(rep["lookup_only_ko"]["quest"], 1)
        self.assertEqual(rep["conversion_sha256_check"]["data/Forever/foreverNpcDB.lua"], "differs")

    def test_korean_names_no_english_fallback(self):
        self.assertEqual(self.row("quest", 7)["name_ko"], "코볼트 소탕")
        self.assertIsNone(self.row("quest", 8)["name_ko"])           # 영어로 대체하지 않음
        self.assertEqual(self.row("quest", 8)["name_en"], "A Rogue's Deal")
        self.assertEqual(self.row("npc", 197)["subname_ko"], "퀘스트 제공자")
        self.assertEqual(self.row("item", 3825)["name_ko"], "하급 인내의 비약")   # override 우선
        self.assertIsNone(self.row("object", 32)["name_ko"])

    def test_quest_fields(self):
        q7 = self.row("quest", 7)
        self.assertEqual((q7["starter_kind"], q7["starter_id"], q7["ender_kind"], q7["ender_id"]), ("npc", 197, "npc", 197))
        self.assertEqual((q7["level"], q7["min_level"], q7["zone_id"], q7["ui_map_id"]), (2, 1, 9, 1429))
        self.assertEqual(json.loads(q7["reward_items"]), [3825])      # 아이템 questRewards 역색인
        q8 = self.row("quest", 8)
        self.assertEqual((q8["starter_kind"], q8["starter_id"], q8["ender_kind"]), ("object", 31, "object"))
        self.assertEqual(q8["next_quest"], 9)
        self.assertIsNone(q8["max_level"])

    def test_exclusive_to_symmetric_and_filtered(self):
        # 8 의 exclusiveTo {7, 999(없는 퀘스트), 8(자기 자신)} -> 8 은 [7], 한쪽에만 적힌 7 도 대칭으로 [8]
        self.assertEqual(json.loads(self.row("quest", 8)["exclusive_to"]), [7])
        self.assertEqual(json.loads(self.row("quest", 7)["exclusive_to"]), [8])

    def test_lua_val_list_and_addon_exclusive_field(self):
        self.assertEqual(B.lua_val([324, 526]), "{324,526}")
        self.assertEqual(B.lua_row(["이름", None, None, None, None, None, None, [526]]), '{"이름",nil,nil,nil,nil,nil,nil,{526}}')
        self.assertEqual(B.ADDON_FIELDS["q"][-1], "alt_quests")

    def test_same_goal_exclusive_specific_goal_or_name_ender_goal(self):
        con = sqlite3.connect(":memory:")
        con.execute("CREATE TABLE quests(id INTEGER, name_ko TEXT, name_en TEXT, objectives_ko TEXT, objectives_en TEXT, "
                    "ender_kind TEXT, ender_id INTEGER, exclusive_to TEXT)")
        long_en = '["Gather 5 Lightforge Ingots, then return to Glorin."]'
        rows = [
            (324, "사라진 주괴", "The Lost Ingots", '["주괴를 모으세요."]', long_en, "npc", 1217, "[526]"),       # 영문 목표 문장 일치, 이름은 다름
            (526, "라이트포지 주괴", "Lightforge Ingots", '["주괴를 모으세요!"]', long_en.lower(), "npc", 1217, "[324]"),
            (994, "무력 탈출", "Escape Force", '["가나다"]', '["Protect Volcor until the road."]', "npc", 1, "[995]"),      # 목표 다름
            (995, "은밀한 탈출", "Escape Stealth", '["라마바"]', '["Escape the Wailing Caverns."]', "npc", 1, "[994]"),
            (1000, "새 땅", "New Land", '["찾아가 대화하세요, 장로의 봉우리."]', '["a"]', "npc", 7, "[1004]"),            # 이름·완료 NPC·한국어 목표 일치
            (1004, "새 땅", "New Land B", '["찾아가 대화하세요 장로의 봉우리"]', '["b"]', "npc", 7, "[1000, 777]"),
            (98731, "살쾡이의 축복", "Cat A", '["긴 한국어 목표 문장 하나입니다."]', '["Speak to Dendrite."]', "npc", 11802, "[98739, 98738]"),  # 짧은 일반 문구
            (98739, "살쾡이의 축복", "Cat B", '["다른 문장입니다."]', '["Speak to Dendrite."]', "npc", 11802, "[98731, 98738]"),
            (98738, "표범의 축복", "Cat C", '["또 다른 문장입니다."]', '["Speak to Dendrite."]', "npc", 11802, "[98731, 98739]"),
            (1516, "대지의 부름", "Call A", '["가"]', '["Go A"]', "npc", 10, "[1519]"),                                        # 이름만 같은 변형
            (1519, "대지의 부름", "Call B", '["나"]', '["Go B"]', "npc", 11, "[1516]"),
            (1, "무관", "None", None, None, None, None, "[]")]
        con.executemany("INSERT INTO quests VALUES(?,?,?,?,?,?,?,?)", rows)
        self.assertEqual(B.same_goal_exclusive(con), {324: [526], 526: [324], 1000: [1004], 1004: [1000]})

    def test_locations(self):
        locs = [l for l in self.t["locations"] if l[0] == "npc"]
        by = {(l[1], l[3]): l for l in locs}
        self.assertEqual(by[(197, 9)][4:7], (1429, 48.92, 41.61))
        self.assertEqual(by[(197, 9)][8], "ancestor")
        self.assertEqual(by[(300, 209)][4:9], (None, None, None, None, "instance"))
        self.assertEqual(by[(301, 99999)][4], None)
        self.assertEqual(by[(301, 99999)][8], "unmapped")
        self.assertIn(("quest", 8, "trigger", 12, 1429, 50.5, 60.25, None, "ok"), self.t["locations"])
        self.assertTrue(all(l[7] is None for l in self.t["locations"]))   # zone_name_ko 원천 없음

    def test_best_points_prefers_ok(self):
        pts = B.best_points(self.t["locations"])
        self.assertEqual(pts[("npc", 197)], (1429, 1.0, 2.0))        # ok(12) 가 ancestor(9) 보다 우선
        self.assertNotIn(("npc", 300), pts)


class TestOutputs(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="wowf_db_"))
        self.lock = self.dir / "SOURCES.lock.json"
        B.write_json(self.lock, make_lock())
        self.raw, self.db, self.dev = self.dir / "raw", self.dir / "local.sqlite", self.dir / "dev"
        self.calls = []

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def build(self, **kw):
        return B.cmd_build(False, kw.get("only"), self.raw, self.db, self.dev, self.lock,
                           log=lambda *a: None, fetch=fake_fetch(self.calls))

    def test_full_build_offline(self):
        out = self.build()
        self.assertEqual(out["fetch"]["downloaded"], len(RAW) + 1)
        self.assertTrue(all(sha in (SHA, QSHA) for _, sha, _ in self.calls))    # 고정 sha 만 요청
        self.build()
        self.assertEqual(len(self.calls), len(RAW) + 1)                         # 두 번째는 캐시

        con = sqlite3.connect(self.db)
        meta = dict(con.execute("SELECT key, value FROM meta"))
        self.assertEqual(meta["source_sha"], SHA)
        for k in ("build", "generated_at", "data_target_build"):
            self.assertIn(k, meta)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM quests").fetchone()[0], 2)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM names_ko WHERE in_data=0").fetchone()[0], 1)
        src = con.execute("SELECT source, sha, license FROM sources WHERE entity_kind='npc' AND entity_id=240").fetchone()
        self.assertEqual(src[1], SHA)
        self.assertNotIn("GPL-3.0 only", src[2])
        idx = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='index'")}
        self.assertTrue({"names_ko_ko", "names_ko_en", "locations_kid"} <= idx)
        con.close()

        d = self.dev / "WowfAskData"
        toc = (d / "WowfAskData.toc").read_text(encoding="utf-8")
        self.assertIn("## LoadOnDemand: 1", toc)
        self.assertIn("## Interface: 16001", toc)
        self.assertNotIn("Dependencies", toc)
        self.assertTrue(toc.rstrip().endswith("Data.lua"))
        for f in ("GPL-3.0.md", "QuestieDB-LICENSE.md", "Questie-LICENSE.md", "PROVENANCE-summary.txt",
                  "CHANGES.txt", "THIRD_PARTY.txt"):
            self.assertTrue((d / "Licenses" / f).is_file(), f)
        self.assertIn("2026-12-02", (d / "Licenses" / "CHANGES.txt").read_text(encoding="utf-8"))
        third = (d / "Licenses" / "THIRD_PARTY.txt").read_text(encoding="utf-8")
        self.assertIn("all rights reserved", third)
        self.assertIn(SHA, third)

        parsed = {}
        for f in sorted(d.glob("Data_*.lua")):
            text = f.read_text(encoding="utf-8")
            self.assertNotRegex(text, r"\b(_G|C_\w+|loadstring|function|setfenv|getfenv|require)\b")
            self.assertIn(SHA, text)                                       # 파일마다 출처 머리말
            if f.name == "Data_meta.lua":
                continue
            key, tbl = parse_addon_file(text)
            self.assertFalse(B._has_nonliteral(tbl))
            parsed[key] = tbl
        self.assertEqual(parsed["q1"]["7"], ["코볼트 소탕", 2, 1, 1, 197, 1, 197])
        self.assertEqual(parsed["q1"]["8"], [None, 5, 1, 2, 31, 2, 32])
        self.assertEqual(parsed["q1"]["555"], ["데이터 없는 퀘스트"])      # 한국어 표에만 있는 ID: 이름만
        self.assertEqual(parsed["n1"]["240"], ["치안대장 더그한", 25, 25, 1429, 42.11, 65.93])
        self.assertNotIn("300", parsed["n1"])                             # 이름도 좌표도 없는 NPC 제외
        self.assertEqual(parsed["i1"], {"2589": ["리넨 옷감"], "3825": ["하급 인내의 비약"]})
        self.assertEqual(parsed["o1"]["32"], [None, 1426, 36.43, 54.66])

        ok, msgs = B.cmd_check(self.raw, self.db, self.dev, self.lock)
        self.assertTrue(ok, msgs)
        st = B.cmd_stats(self.db, self.dev)
        self.assertEqual(st["npcs"], 4)

    def test_blob_mismatch_raises(self):
        lock = make_lock()
        lock["sources"][0]["files"][0]["blob_sha"] = "0" * 40
        B.write_json(self.lock, lock)
        with self.assertRaises(B.BuildError):
            self.build()

    def test_check_detects_sha_change(self):
        self.build()
        lock = make_lock()
        lock["sources"][0]["sha"] = "c" * 40
        B.write_json(self.lock, lock)
        ok, msgs = B.cmd_check(self.raw, self.db, self.dev, self.lock)
        self.assertFalse(ok)

    def test_missing_lock_message(self):
        self.lock.unlink()
        with self.assertRaises(B.BuildError):
            self.build()

    def test_split_by_constants_and_addon_size(self):
        self.build(only="sqlite")                                 # --only addon 은 기존 SQLite 에서 만든다
        old = (B.MAX_CONSTANTS_PER_FILE, B.MAX_ADDON_BYTES)
        try:
            B.MAX_CONSTANTS_PER_FILE, B.MAX_ADDON_BYTES = 8, 900
            self.build(only="addon")
            dirs = sorted(p.name for p in self.dev.iterdir())
            self.assertGreater(len(dirs), 1)
            for name in dirs:
                toc = (self.dev / name / f"{name}.toc").read_text(encoding="utf-8")
                self.assertIn("## LoadOnDemand: 1", toc)
                self.assertNotIn("Dependencies", toc)
                self.assertTrue((self.dev / name / "Data.lua").is_file())
            self.assertGreater(len(list(self.dev.glob("*/Data_n*.lua"))), 1)
        finally:
            B.MAX_CONSTANTS_PER_FILE, B.MAX_ADDON_BYTES = old
        self.build(only="addon")                                  # 다시 합쳐지면 남은 분할 데이터가 없어야
        self.assertEqual(list(self.dev.glob("WowfAskData2/Data_*.lua")), [])
        self.assertFalse((self.dev / "WowfAskData2" / "WowfAskData2.toc").exists())


class TestCommittedThirdParty(unittest.TestCase):
    """커밋된 데이터 고지(dev/WowfAskData/Licenses)가 잠금 파일의 원천을 모두 적고 고지 사본을 함께 두는지(데이터 없이 검사)."""

    LIC = HERE.parent.parent / "dev" / "WowfAskData" / "Licenses"

    def setUp(self):
        self.lock = json.loads((HERE / "SOURCES.lock.json").read_text(encoding="utf-8"))
        self.third = (self.LIC / "THIRD_PARTY.txt").read_text(encoding="utf-8")

    def test_lists_every_locked_source(self):
        for s in self.lock["sources"]:
            self.assertIn(s["repo"], self.third, s["repo"])
        if self.lock.get("foreverdb"):
            self.assertIn(self.lock["foreverdb"]["version"], self.third)
        self.assertIn(B.other_sources_section(self.lock), self.third)   # 생성기 문구와 같다(재생성 누락 검사)
        self.assertNotIn("다른 원천은 쓰지 않는다", self.third)
        self.assertIn("소유권이나 독점 권리를 주장하지 않는다", self.third)

    def test_leatrix_and_client_names_are_listed(self):
        if B.LEATRIX_NOTICE.is_file():
            self.assertIn("Leatrix Maps", self.third)
            self.assertIn("All Rights Reserved", self.third)
        self.assertIn("게임 클라이언트에서 얻은 한국어 이름", self.third)

    def test_notice_copies_are_bundled_byte_for_byte(self):
        copies = B.other_license_copies(self.lock)
        self.assertTrue(copies)
        for name, src in copies.items():
            self.assertEqual((self.LIC / name).read_text(encoding="utf-8"), src.read_text(encoding="utf-8"), name)
            self.assertIn(name, self.third, name)

    # 고지 파일 이름 꼴: <원천>-LICENSE*, <원천>-MIT, <원천>-NOTICE, Blizzard-WagoDB2, GPL-3.0.md. 상류 파일 이름(LICENSE.md, LICENSE-GPL.txt)은 해당 없음
    NAME_RX = re.compile(r"(?<![\w./-])(?:[A-Za-z][\w.]*-(?:LICENSE[\w-]*|MIT|NOTICE|WagoDB2)\.(?:txt|md)|GPL-3\.0\.md)(?![\w])")

    def test_every_named_notice_file_is_bundled(self):
        named = set(self.NAME_RX.findall(self.third))
        self.assertTrue(named)
        missing = sorted(n for n in named if not (self.LIC / n).is_file())
        self.assertEqual(missing, [], "THIRD_PARTY.txt 가 가리키는데 Licenses/ 에 없는 고지 파일")

    def test_folder_matches_manifest_line(self):
        line = next((ln for ln in self.third.splitlines() if ln.startswith("이 폴더(Licenses/)의 고지 파일: ")), None)
        self.assertIsNotNone(line, "THIRD_PARTY.txt 에 동봉 목록 줄이 없다")
        listed = set(line.split(": ", 1)[1].split(", "))
        actual = {p.name for p in self.LIC.iterdir() if p.is_file()}
        self.assertEqual(sorted(actual - listed), [], "Licenses/ 에 THIRD_PARTY.txt 가 언급하지 않는 파일")
        self.assertEqual(sorted(listed - actual), [], "동봉 목록에 있는데 Licenses/ 에 없는 파일")
        self.assertEqual(listed - {"THIRD_PARTY.txt"}, listed & actual - {"THIRD_PARTY.txt"})


if __name__ == "__main__":
    unittest.main()
