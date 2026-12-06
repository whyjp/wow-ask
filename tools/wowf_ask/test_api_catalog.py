"""계약 18.2/18.6: API 카탈로그 파서·허용 규칙·검색·대조 테스트 (네트워크 없음)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import wask.api_catalog as ac  # noqa: E402

TESTDATA = HERE / "testdata"


def sample_sources():
    return {p.name: p.read_text(encoding="utf-8") for p in sorted(TESTDATA.glob("api_sample*.lua"))}


def sample_catalog():
    cat, rep = ac.build_catalog_from_sources(sample_sources(), {"repo": "test", "ref": "t", "sha": "0"})
    return cat, rep


class ParserTest(unittest.TestCase):
    def test_parse_shape(self):
        doc = ac.parse_doc((TESTDATA / "api_sample.lua").read_text(encoding="utf-8"))
        self.assertEqual(doc["Namespace"], "C_QuestLog")
        self.assertEqual(doc["Environment"], "All")
        names = [f["Name"] for f in doc["Functions"]]
        self.assertEqual(names[:3], ["AbandonQuest", "AddQuestWatch", "GetInfo"])
        self.assertEqual(doc["Functions"][1]["Arguments"][0], {"Name": "questID", "Type": "number", "Nilable": False})
        self.assertIs(doc["Functions"][4]["HasRestrictions"], True)

    def test_enum_ref_negative_hex_expr(self):
        doc = ac.parse_doc((TESTDATA / "api_sample.lua").read_text(encoding="utf-8"))
        fields = doc["Tables"][0]["Fields"]
        self.assertEqual(fields[2]["Default"], -1)
        self.assertEqual(fields[3]["Default"], {"$ref": "Enum.QuestFrequency.Default"})
        self.assertEqual(doc["Tables"][1]["MaxValue"], 2)
        d = ac.parse_doc('local X = { A = Enum.F.X + Enum.F.Y, B = Constants.C.N * 2, C = "a\\\nb" }')
        self.assertEqual(d["A"], {"$expr": "Enum.F.X + Enum.F.Y"})
        self.assertEqual(d["B"], {"$expr": "Constants.C.N * 2"})
        self.assertEqual(d["C"], "a\nb")

    def test_strings_with_braces_and_dashes(self):
        doc = ac.parse_doc((TESTDATA / "api_sample_unit.lua").read_text(encoding="utf-8"))
        self.assertIn("{ braces }", doc["Functions"][0]["Documentation"][0])
        self.assertIn("-- dashes", doc["Functions"][0]["Documentation"][0])
        self.assertIn('"quotes"', doc["Functions"][0]["Documentation"][0])
        doc = ac.parse_doc((TESTDATA / "api_sample_map.lua").read_text(encoding="utf-8"))
        self.assertEqual(doc["Functions"][1]["Documentation"], ["Map info -- not a comment, {not a table}."])

    def test_comments_ignored(self):
        doc = ac.parse_doc((TESTDATA / "api_sample.lua").read_text(encoding="utf-8"))
        ison = doc["Functions"][5]
        self.assertEqual(ison["Name"], "IsOnQuest")
        self.assertEqual(set(ison), {"Name", "Type", "Arguments", "Returns"})

    def test_untrusted_code_rejected_not_executed(self):
        for src in ('local X = { A = os.execute("x") }', 'local X = { A = f() }', "os.exit()",
                    'local X = { A = obj:method() }', 'local X = { A = "unterminated }'):
            with self.assertRaises(ac.LuaParseError):
                ac.parse_doc(src)

    def test_scriptobject_skipped_and_fn_namespace(self):
        src = ('local W = { Name="W", Type="ScriptObject", Environment="All", Functions = { { Name="GetWidth", Type="Function" } } }')
        ents, _, _ = ac.entries_from_doc(ac.parse_doc(src))
        self.assertEqual(ents, [])
        src = ('local S = { Name="S", Type="System", Environment="All", Functions = {'
               ' { Name="GetFoo", Type="Function", Namespace="C_Foo", RequiresFriendList=true } } }')
        ents, _, _ = ac.entries_from_doc(ac.parse_doc(src))
        self.assertEqual(ents[0]["full"], "C_Foo.GetFoo")
        self.assertIs(ents[0]["flags"]["requiresFriendList"], True)

    def test_catalog_entries(self):
        cat, rep = sample_catalog()
        self.assertEqual(rep["parsed"], 3)
        self.assertEqual(rep["failed"], {})
        ix = {e["full"]: e for e in cat["functions"]}
        e = ix["C_QuestLog.GetInfo"]
        self.assertEqual(e["args"], [{"name": "questLogIndex", "type": "luaIndex", "nilable": False}])
        self.assertEqual(e["returns"][0]["type"], "QuestInfo")
        self.assertTrue(e["flags"]["mayReturnNothing"])
        self.assertEqual(e["doc"], "Returns info for the quest at the given log index.")
        self.assertTrue(e["allowed"])
        self.assertEqual(ac.signature(e), "C_QuestLog.GetInfo(questLogIndex) → info")
        self.assertEqual(ix["C_QuestLog.AddQuestWatch"]["flags"]["secretArgs"], "AllowedWhenUntainted")
        s = ix["C_QuestLog.GetSecretThing"]
        self.assertEqual((s["allowed"], s["reason"]), (False, "restricted"))
        self.assertTrue(s["flags"]["secretReturns"])
        self.assertEqual(ix["C_QuestLog.AbandonQuest"]["reason"], "name_pattern")
        self.assertEqual(ix["UnitName"]["reason"], "blocked:UnitName")
        self.assertEqual(ix["GetServerTimeGlueOnly"]["reason"], "environment:Glue")
        self.assertEqual(ix["C_Map.GetMapInfo"]["flags"]["environment"], "Client")
        self.assertTrue(ix["C_Map.GetMapInfo"]["allowed"])
        self.assertEqual(ix["UnitClass"]["ns"], "")
        self.assertIn("QUEST_LOG_UPDATE", cat["events"])
        self.assertIn("NEW_WMO_CHUNK", cat["events"])
        self.assertEqual(cat["tables"]["UiMapDetails"]["type"], "Structure")

    def test_ttl_class(self):
        cat, _ = sample_catalog()
        ix = {e["full"]: e for e in cat["functions"]}
        self.assertEqual(ix["C_Map.GetMapInfo"]["ttl_class"], "static")
        self.assertEqual(ix["GetItemInfo"]["ttl_class"], "static")
        self.assertEqual(ix["UnitClass"]["ttl_class"], "character")
        self.assertEqual(ix["C_QuestLog.GetInfo"]["ttl_class"], "character")
        self.assertEqual(ix["C_Map.GetPlayerMapPosition"]["ttl_class"], "volatile")
        for ns, n in (("", "UnitPosition"), ("", "GetPlayerFacing"), ("C_Spell", "GetSpellCooldown"),
                      ("", "GetServerTime"), ("", "UnitAffectingCombat"), ("C_UnitAuras", "GetPlayerAuraBySpellID")):
            self.assertEqual(ac.ttl_class(ns, n), "volatile", n)
        self.assertEqual(ix["C_Map.GetBestMapForUnit"]["ttl_class"], "volatile")
        self.assertEqual(ac.ttl_class("", "GetTime"), "volatile")
        self.assertEqual(ac.ttl_class("C_UnitAuras", "GetAuraDataByIndex"), "volatile")
        self.assertEqual(ac.ttl_class("C_Spell", "GetSpellInfo"), "static")
        self.assertEqual(ac.ttl_class("C_Texture", "GetAtlasInfo"), "static")
        # 캐릭터 상태가 섞인 Info 함수는 static이 아니다
        self.assertEqual(ac.ttl_class("C_CurrencyInfo", "GetCurrencyInfo"), "character")
        self.assertEqual(ac.ttl_class("", "GetAchievementInfo"), "character")
        self.assertEqual(ac.ttl_class("C_Foo", "GetWidgetInfo"), "character")

    def test_git_blob_sha(self):
        self.assertEqual(ac.git_blob_sha(b"hello\n"), "ce013625030ba8dba906f756967f9e9ca394464a")


RESTRICTED = {"flags": {"restricted": True, "environment": "All"}, "args": []}
GLUE = {"flags": {"restricted": False, "environment": "Glue"}, "args": []}
SECURE = {"flags": {"restricted": False, "environment": "SecureOnly"}, "args": []}
CLIENT = {"flags": {"restricted": False, "environment": "Client"}, "args": []}
UNITARG = {"flags": {"environment": "All"}, "args": [{"name": "uiMapID", "type": "number", "nilable": False},
                                                       {"name": "unitToken", "type": "UnitToken", "nilable": False}]}
NAMEDUNIT = {"flags": {"environment": "All"}, "args": [{"name": "unit", "type": "string", "nilable": False}]}

# (api, entry, args, 기대 허용, 기대 reason 접두)
CASES = [
    # 허용
    ("C_Map.GetMapInfo", None, [1415], True, "ok:uncataloged"),
    ("C_Map.GetMapInfo", CLIENT, [1415], True, "ok"),
    ("UnitClass", None, ["player"], True, "ok"),
    ("UnitLevel", None, ["pet"], True, "ok"),
    ("UnitRace", None, ["PLAYER"], True, "ok"),
    ("UnitHealthMax", None, ["player"], True, "ok"),
    ("GetTime", None, [], True, "ok"),
    ("GetTime", None, None, True, "ok"),
    ("IsInInstance", None, [], True, "ok"),
    ("HasFullControl", None, [], True, "ok"),
    ("CanInspect", None, ["player"], True, "ok"),
    ("C_Item.DoesItemExistByID", None, [6948], True, "ok"),
    ("FindSpellBookSlotBySpellID", None, [1, False], True, "ok"),
    ("C_QuestLog.GetNumQuestLogEntries", None, [], True, "ok"),
    ("C_CurrencyInfo.GetCurrencyInfo", None, [1220], True, "ok"),
    ("C_Item.RequestLoadItemDataByID", None, [6948], True, "ok"),
    ("C_Map.GetPlayerMapPosition", UNITARG, [1415, "player"], True, "ok"),
    ("C_Spell.GetSpellInfo", None, ["Fireball"], True, "ok"),
    ("C_Foo.GetBar", None, [None, 1.5, True], True, "ok"),
    ("C_Foo.GetBar", None, [[1, 2, 3]], True, "ok"),
    # R5b 예외(전체 이름 정확 일치): 퀘스트 목표 조회와 전문화 번호는 통과, 비슷한 이름은 계속 거부
    ("GetQuestLogLeaderBoard", None, [1], True, "ok"),
    ("GetQuestLogLeaderBoard", None, [1, 2], True, "ok"),
    ("GetNumQuestLeaderBoards", None, [3], True, "ok"),
    ("GetInspectSpecialization", None, ["player"], True, "ok"),
    ("C_SpecializationInfo.GetInspectSpecialization", None, ["player"], True, "ok"),
    ("GetQuestLogLeaderBoards", None, [1], False, "ident_name"),
    ("GetNumQuestLeaderBoardsX", None, [1], False, "ident_name"),
    ("C_Foo.GetQuestLogLeaderBoard", None, [1], False, "ident_name"),
    ("GetInspectSpecializationX", None, ["player"], False, "ident_name"),
    ("GetInspectItemLevel", None, ["player"], False, "ident_name"),
    ("GetPartyLeaderIndex", None, [], False, "ident_name"),
    ("GetGuildRosterInfo", None, [1], False, "blocked:GetGuild"),
    ("GetInspectSpecialization", None, ["party1"], False, "other_unit:1"),
    ("GetInspectSpecialization", None, ["target"], False, "other_unit:1"),
    # 형식·경로
    ("", None, None, False, "format"),
    ("C_Map..GetMapInfo", None, None, False, "format"),
    ("a.b.c", None, None, False, "format"),
    ("C_Map.GetMapInfo()", None, None, False, "format"),
    ("C_Map:GetMapInfo", None, None, False, "format"),
    ("1GetX", None, None, False, "format"),
    ("Get X", None, None, False, "format"),
    ("_G.GetMoney", None, None, False, "forbidden_path"),
    ("_G", None, None, False, "forbidden_path"),
    ("_G._G.GetMoney", None, None, False, "format"),
    ("loadstring", None, None, False, "forbidden_path"),
    ("RunScript", None, None, False, "forbidden_path"),
    ("string.GetX", None, None, True, "ok"),
    (None, None, None, False, "format"),
    (123, None, None, False, "format"),
    # 이름 패턴
    ("SetCVar", None, None, False, "name_pattern"),
    ("C_Timer.After", None, None, False, "name_pattern"),
    ("CastSpellByName", None, None, False, "name_pattern"),
    ("SendChatMessage", None, None, False, "name_pattern"),
    ("RequestRaidInfo", None, None, False, "name_pattern"),
    ("C_QuestLog.AbandonQuest", None, None, False, "name_pattern"),
    # 카탈로그 필터
    ("C_Foo.GetSecret", RESTRICTED, None, False, "restricted"),
    ("C_Foo.GetGlue", GLUE, None, False, "environment:Glue"),
    ("C_Foo.GetSecure", SECURE, None, False, "environment:SecureOnly"),
    # Unit+Name
    ("UnitPVPName", None, ["player"], False, "unit_name"),
    ("UnitShouldDisplayName", None, ["player"], False, "unit_name"),
    # 다른 유닛
    ("UnitClass", None, ["target"], False, "other_unit:1"),
    ("UnitLevel", None, ["party1"], False, "other_unit:1"),
    ("UnitRace", None, ["raid12"], False, "other_unit:1"),
    ("UnitHealth", None, ["mouseover"], False, "other_unit:1"),
    ("UnitClass", None, ["focus"], False, "other_unit:1"),
    ("UnitClass", None, ["Player-1234-ABCDEF01"], False, "other_unit:1"),
    ("UnitClass", None, ["playertarget"], False, "other_unit:1"),
    ("UnitClass", None, [], False, "other_unit:1"),
    ("UnitClass", None, [1], False, "other_unit:1"),
    ("C_Map.GetBestMapForUnit", None, ["target"], False, "other_unit:1"),
    ("C_Map.GetPlayerMapPosition", UNITARG, [1415, "party2"], False, "other_unit:2"),
    ("C_Map.GetPlayerMapPosition", UNITARG, [1415, "nameplate3"], False, "other_unit:2"),
    ("C_Map.GetPlayerMapPosition", UNITARG, [1415, "Creature-0-1-2-3-4-5"], False, "other_unit:2"),
    ("C_NamePlate.GetNamePlateForUnit", None, ["arena1"], False, "other_unit:1"),
    ("C_Foo.GetBoss", None, ["boss1"], False, "other_unit:1"),
    ("C_Foo.GetX", None, ["pettarget"], False, "other_unit:1"),
    ("C_Foo.GetX", None, ["targettarget"], False, "other_unit:1"),
    ("C_Foo.GetX", None, ["raidpet3"], False, "other_unit:1"),
    ("C_Foo.GetX", None, ["Party1Target"], False, "other_unit:1"),
    ("C_Foo.GetX", None, [1, "softenemy"], False, "other_unit:2"),
    ("C_Foo.GetX", NAMEDUNIT, ["Player"], True, "ok"),
    ("C_Foo.GetX", NAMEDUNIT, ["Dalaran"], False, "other_unit:1"),
    # 유닛 접두로 시작하지만 유닛 토큰이 아닌 문자열은 통과
    ("C_CVar.GetCVar", None, ["nameplateShowAll"], True, "ok"),
    ("C_CVar.GetCVar", None, ["raidFramesDisplayClassColor"], True, "ok"),
    ("C_CVar.GetCVar", None, ["softTargetEnemy"], True, "ok"),
    ("C_CVar.GetCVar", None, ["targetFrameBuffs"], True, "ok"),
    ("C_Spell.GetSpellInfo", None, ["Focus Magic"], True, "ok"),
    # CVar 허용 목록(식별 CVar 거부)
    ("GetCVar", None, ["uiScale"], True, "ok"),
    ("GetCVarBool", None, ["AUTOLOOTDEFAULT"], True, "ok"),
    ("GetCVar", None, ["accountName"], False, "cvar_not_allowed"),
    ("C_CVar.GetCVar", None, ["realmName"], False, "cvar_not_allowed"),
    ("GetCVar", None, ["lastCharacterIndex"], False, "cvar_not_allowed"),
    ("C_CVar.GetCVarDefault", None, ["portal"], False, "cvar_not_allowed"),
    ("GetCVar", None, [], False, "cvar_not_allowed"),
    ("GetCVar", None, [1], False, "cvar_not_allowed"),
    ("C_TooltipInfo.GetItemByID", None, [6948], False, "blocked:C_TooltipInfo"),
    ("C_LootHistory.GetPlayerInfo", None, [1, 1], False, "blocked:C_LootHistory.GetPlayerInfo"),
    ("C_Spell.GetSpellInfo", None, ["Party Time"], True, "ok"),
    ("C_Item.GetItemInfo", None, ["Cast-Iron Pan"], True, "ok"),
    ("C_Item.GetItemInfo", None, ["boss"], True, "ok"),
    # 인자
    ("C_Foo.GetBar", None, ["x" * 81], False, "arg_string_len:1"),
    ("C_Foo.GetBar", None, ["x" * 80], True, "ok"),
    ("C_Foo.GetBar", None, [{"a": 1}], False, "arg_table:1"),
    ("C_Foo.GetBar", None, [1, [1, "a"]], False, "arg_table:2"),
    ("C_Foo.GetBar", None, [[[1]]], False, "arg_table:1"),
    ("C_Foo.GetBar", None, [list(range(21))], False, "arg_array_len:1"),
    ("C_Foo.GetBar", None, [list(range(20))], True, "ok"),
    ("C_Foo.GetBar", None, [float("nan")], False, "arg_type:1"),
    ("C_Foo.GetBar", None, "player", False, "arg_type:args_not_list"),
]
BLOCK_EXAMPLES = {
    "UnitName": "UnitName", "UnitFullName": "UnitFullName", "GetUnitName": "GetUnitName", "UnitGUID": "UnitGUID",
    "GetRealmName": "GetRealmName", "GetNormalizedRealmName": "GetNormalizedRealmName", "GetGuild": "GetGuildInfo",
    "GuildRoster": "GuildRoster", "C_GuildInfo": "C_GuildInfo.GetGuildRankOrder", "C_FriendList": "C_FriendList.GetNumFriends",
    "C_BattleNet": "C_BattleNet.GetAccountInfoByID", "BNGet": "BNGetInfo", "GetFriendInfo": "GetFriendInfo",
    "GetInbox": "GetInboxHeaderInfo", "GetSendMail": "GetSendMailItem", "C_Mail": "C_Mail.HasInboxMoney",
    "C_ChatInfo": "C_ChatInfo.GetChannelInfoFromIdentifier", "GetChat": "GetChatWindowInfo",
    "ChatFrame": "ChatFrame_GetX", "GetAuction": "GetAuctionItemInfo", "C_AuctionHouse": "C_AuctionHouse.GetBrowseResults",
    "GetTrade": "GetTradePlayerItemInfo", "C_Club": "C_Club.GetClubInfo", "C_Calendar": "C_Calendar.GetNumDayEvents",
    "GetPlayerInfoByGUID": "GetPlayerInfoByGUID", "GetAccount": "GetAccountExpansionLevel", "C_Social": "C_Social.GetLastItem",
    "C_AccountInfo": "C_AccountInfo.IsGUIDBattleNetAccountType", "GetNumFriends": "GetNumFriends",
    "C_Contacts": "C_Contacts.GetX", "C_LFGList.GetSearchResultInfo": "C_LFGList.GetSearchResultInfo",
    "GetBattlefield": "GetBattlefieldScore", "GetPlayerFacing": "GetPlayerFacing",
    # 확장분
    "C_PvP": "C_PvP.GetScoreInfo", "C_RecentAllies": "C_RecentAllies.GetRecentAllies",
    "C_Commentator": "C_Commentator.GetAllPlayerOverrideNames", "C_PartyInfo": "C_PartyInfo.GetInviteReferralInfo",
    "C_LFGInfo": "C_LFGInfo.GetAllEntriesForCategory", "C_ClubFinder": "C_ClubFinder.GetRecruitingClubInfoFromFinderGUID",
    "C_SocialQueue": "C_SocialQueue.GetAllGroups", "C_Reporting": "C_Reporting.GetMajorCategoriesForReportType",
    "C_TTSSettings": "C_TTSSettings.GetVoiceOptionName", "C_VoiceChat": "C_VoiceChat.GetActiveChannelID",
    "C_WowTokenPublic": "C_WowTokenPublic.GetCurrentMarketPrice", "C_StoreSecure": "C_StoreSecure.GetProducts",
    # 확장분(식별 계통)
    "GetRaidRoster": "GetRaidRosterInfo", "GetMasterLoot": "GetMasterLootCandidate",
    "GetSummonConfirm": "GetSummonConfirmSummoner", "GetPetition": "GetPetitionNameInfo", "GetWho": "GetWhoInfo",
    "GetIgnore": "GetIgnoreName", "C_LootHistory.GetPlayerInfo": "C_LootHistory.GetPlayerInfo",
    "GetMacro": "GetMacroBody", "GetChannel": "GetChannelName", "C_TooltipInfo": "C_TooltipInfo.GetItemByID",
    # 식별 계통 2차
    "C_LFGList.GetSearchResult": "C_LFGList.GetSearchResultPlayerInfo", "C_LFGList.GetActiveEntryInfo": "C_LFGList.GetActiveEntryInfo",
    "C_MythicPlus.GetWeeklyBestForMap": "C_MythicPlus.GetWeeklyBestForMap",
    "C_MythicPlus.GetSeasonBestForMap": "C_MythicPlus.GetSeasonBestForMap", "GetArenaTeam": "GetArenaTeamRosterInfo",
    "GetEquipmentSetInfo": "GetEquipmentSetInfo", "C_EditMode.GetLayouts": "C_EditMode.GetLayouts", "GetGMTicket": "GetGMTicket",
}
# 재검수 재현 목록(High 5, Medium 10, Low 3 + 네임스페이스 변형 1): 카탈로그 유무와 무관하게 거부
IDENT_REPRO = [
    ("C_AutoComplete.GetAutoCompleteResults", ["a", 10, 0, False, 0, 0]), ("GetAutoCompleteResults", ["a", 0, 0, 10]),
    ("C_PaperDollInfo.GetInspectGuildInfo", ["player"]), ("GetInspectGuildInfo", ["player"]),
    ("C_AutoComplete.GetAutoCompleteRealms", []),
    ("C_LFGList.GetSearchResultLeaderInfo", [1]), ("C_LFGList.GetSearchResultPlayerInfo", [1, 1]),
    ("C_LFGList.GetApplicantMemberInfo", [1, 1]), ("C_LFGList.GetActiveEntryInfo", []),
    ("C_MythicPlus.GetWeeklyBestForMap", [375]), ("C_MythicPlus.GetSeasonBestForMap", [375]),
    ("C_HousingNeighborhood.GetNeighborhoodMapData", []), ("GetRealmID", []), ("GetNativeRealmID", []),
    ("GetArenaTeamRosterInfo", [1, 1]),
    ("GetEquipmentSetInfo", [1]), ("C_EquipmentSet.GetEquipmentSetInfo", [1]), ("C_EditMode.GetLayouts", []), ("GetGMTicket", []),
]


class AllowedTest(unittest.TestCase):
    def test_table(self):
        self.assertGreaterEqual(len(CASES) + len(BLOCK_EXAMPLES), 40)
        for api, entry, args, ok, why in CASES:
            with self.subTest(api=api, args=args):
                got_ok, got_why = ac.is_allowed(api, entry, args)
                self.assertEqual(got_ok, ok, got_why)
                if why in ("ok",):
                    self.assertTrue(got_why.startswith("ok"), got_why)
                else:
                    self.assertEqual(got_why, why)

    def test_every_block_pattern(self):
        self.assertEqual(set(BLOCK_EXAMPLES), set(ac.BLOCK_PREFIXES))
        for pat, api in BLOCK_EXAMPLES.items():
            with self.subTest(pat=pat):
                ok, why = ac.is_allowed(api, None, ["player"] if api.startswith("Unit") else [])
                self.assertFalse(ok)
                # C_ClubFinder ⊂ C_Club, C_SocialQueue ⊂ C_Social 처럼 더 짧은 원문 접두가 먼저 걸릴 수 있다
                ok_block = why.startswith("blocked:") and pat.startswith(why[len("blocked:"):])
                self.assertTrue(ok_block or why == "name_pattern", why)
                if ac.NAME_PREFIX_RE.match(api.split(".")[-1]):
                    self.assertTrue(ok_block, why)

    def test_block_applies_to_function_part(self):
        self.assertEqual(ac.is_allowed("C_Foo.GetGuildX")[1], "blocked:GetGuild")
        self.assertEqual(ac.is_allowed("C_LFGList.GetSearchResultInfo")[1], "blocked:C_LFGList.GetSearchResultInfo")
        # 내 공고 설명(comment)이 섞이는 GetActiveEntryInfo 는 식별 계통 2차로 차단, 활동 정보는 허용
        self.assertEqual(ac.is_allowed("C_LFGList.GetActiveEntryInfo")[1], "blocked:C_LFGList.GetActiveEntryInfo")
        self.assertTrue(ac.is_allowed("C_LFGList.GetActivityInfoTable")[0])
        self.assertTrue(ac.is_allowed("C_EncounterJournal.GetEncounterInfo")[0])  # 확장에서 제외
        self.assertEqual(ac.is_allowed("C_ClubFinder.GetX")[1], "blocked:C_Club")  # 원문 C_Club 접두가 먼저

    def test_r10_guid_or_player(self):
        src = ('local S = { Name="S", Type="System", Namespace="C_T", Environment="All", Functions = {'
               ' { Name="GetDirect", Type="Function", Returns = { { Name="g", Type="WOWGUID", Nilable=false } } },'
               ' { Name="GetNested", Type="Function", Returns = { { Name="info", Type="OuterInfo", Nilable=false } } },'
               ' { Name="GetList", Type="Function", Returns = { { Name="l", Type="table", InnerType="WOWGUID", Nilable=false } } },'
               ' { Name="GetByLoc", Type="Function", Arguments = { { Name="loc", Type="PlayerLocation", Nilable=false } } },'
               ' { Name="GetByName", Type="Function", Arguments = { { Name="unitName", Type="cstring", Nilable=false } } },'
               ' { Name="GetSafe", Type="Function", Returns = { { Name="info", Type="SafeInfo", Nilable=false } } },'
               ' { Name="SetThing", Type="Function", Returns = { { Name="g", Type="WOWGUID", Nilable=false } } },'
               '}, Tables = {'
               ' { Name="OuterInfo", Type="Structure", Fields = { { Name="inner", Type="InnerInfo", Nilable=false } } },'
               ' { Name="InnerInfo", Type="Structure", Fields = { { Name="owner", Type="WOWGUID", Nilable=false } } },'
               ' { Name="SafeInfo", Type="Structure", Fields = { { Name="n", Type="number", Nilable=false } } },'
               '} }')
        cat, rep = ac.build_catalog_from_sources({"s.lua": src})
        ix = {e["full"]: e for e in cat["functions"]}
        for n in ("GetDirect", "GetNested", "GetList", "GetByLoc", "GetByName"):
            self.assertEqual((ix["C_T." + n]["allowed"], ix["C_T." + n]["reason"]), (False, "guid_or_player"), n)
        self.assertTrue(ix["C_T.GetSafe"]["allowed"])
        self.assertEqual(ix["C_T.SetThing"]["reason"], "name_pattern")  # 앞 규칙이 먼저
        self.assertEqual(ac.deny_extra(cat), ["C_T.GetByLoc", "C_T.GetByName", "C_T.GetDirect", "C_T.GetList",
                                              "C_T.GetNested"])
        self.assertEqual(rep["guid_or_player"], 5)
        e = {"flags": {"environment": "All", "guidOrPlayer": True}, "args": []}
        self.assertEqual(ac.is_allowed("C_T.GetDirect", e, []), (False, "guid_or_player"))

    def test_ident_repro_denied_with_and_without_catalog(self):
        entry = {"flags": {"environment": "All"}, "args": []}
        for api, args in IDENT_REPRO:
            for e in (None, entry):
                with self.subTest(api=api, catalog=e is not None):
                    ok, why = ac.is_allowed(api, e, args)
                    self.assertFalse(ok, why)
                    self.assertTrue(why.startswith(("blocked:", "ident_name", "identity_field")), why)

    def test_ident_name_rule_only_lookups(self):
        self.assertEqual(ac.is_allowed("GetRealmID", None, []), (False, "ident_name"))
        self.assertEqual(ac.is_allowed("C_Foo.FindGuildThing", None, []), (False, "ident_name"))
        self.assertTrue(ac.is_allowed("IsInGuild", None, [])[0])            # 불리언 조회는 대상 아님
        self.assertTrue(ac.is_allowed("C_Map.GetMapInfo", None, [1429])[0])
        self.assertTrue(ac.is_allowed("C_Map.GetPlayerMapPosition", None, [1429, "player"])[0])

    def test_r10b_identity_fields(self):
        src = ('local S = { Name="S", Type="System", Namespace="C_T", Environment="All", Functions = {'
               ' { Name="GetBest", Type="Function", Returns = { { Name="members", Type="table", InnerType="Member", Nilable=false } } },'
               ' { Name="GetPlot", Type="Function", Returns = { { Name="p", Type="Plot", Nilable=false } } },'
               ' { Name="GetEntry", Type="Function", Returns = { { Name="d", Type="Entry", Nilable=false } } },'
               ' { Name="GetId", Type="Function", Returns = { { Name="homeRealmID", Type="number", Nilable=false } } },'
               ' { Name="GetSpell", Type="Function", Returns = { { Name="name", Type="cstring", Nilable=false } } },'
               ' { Name="GetLevel", Type="Function", Returns = { { Name="playerLevel", Type="number", Nilable=false } } },'
               '}, Tables = {'
               ' { Name="Member", Type="Structure", Fields = { { Name="name", Type="string", Nilable=false } } },'
               ' { Name="Plot", Type="Structure", Fields = { { Name="ownerName", Type="cstring", Nilable=false } } },'
               ' { Name="Entry", Type="Structure", Fields = { { Name="comment", Type="kstringLfgListApplicant", Nilable=false } } },'
               '} }')
        cat, _ = ac.build_catalog_from_sources({"s.lua": src})
        ix = {e["full"]: e for e in cat["functions"]}
        for n in ("GetBest", "GetPlot", "GetEntry", "GetId"):
            self.assertEqual((ix["C_T." + n]["allowed"], ix["C_T." + n]["reason"]), (False, "identity_field"), n)
        self.assertTrue(ix["C_T.GetSpell"]["allowed"])   # 일반 이름(주문 이름 등)은 통과
        self.assertTrue(ix["C_T.GetLevel"]["allowed"])   # 숫자 playerLevel 은 식별 아님
        self.assertEqual(ac.deny_ident(cat), ["C_T.GetBest", "C_T.GetEntry", "C_T.GetId", "C_T.GetPlot"])
        # 예외(오탐)는 근거와 함께 목록에 있고 생성 목록에서 빠진다
        self.assertTrue(all(isinstance(v, str) and v for v in ac.IDENT_FIELD_EXCEPT.values()))
        self.assertIn("C_PlayerInfo.GetPlayerCharacterData", ac.IDENT_FIELD_EXCEPT)

    def test_ident_deny_file_loaded(self):
        data = json.loads((Path(ac.__file__).parent / "api_deny_ident.json").read_text(encoding="utf-8"))
        self.assertEqual(set(data), set(ac.IDENT_DENY))
        for n in data:
            self.assertEqual(ac.is_allowed(n, None, None)[1], "identity_field", n)

    def test_pure(self):
        args = [1, [1, 2]]
        e = {"flags": {"environment": "All"}, "args": []}
        before = json.dumps([args, e])
        ac.is_allowed("C_Foo.GetBar", e, args)
        self.assertEqual(json.dumps([args, e]), before)


class SearchTest(unittest.TestCase):
    def test_search(self):
        cat, _ = sample_catalog()
        res = ac.search("quest log info", catalog=cat)
        self.assertEqual(res[0]["full"], "C_QuestLog.GetInfo")
        self.assertEqual(res[0]["sig"], "C_QuestLog.GetInfo(questLogIndex) → info")
        fulls = {r["full"] for r in ac.search("quest", catalog=cat, limit=20)}
        self.assertNotIn("C_QuestLog.GetSecretThing", fulls)  # restricted
        self.assertNotIn("C_QuestLog.AbandonQuest", fulls)
        self.assertEqual({r["full"] for r in ac.search("map", ns="C_Map", catalog=cat)},
                         {"C_Map.GetMapInfo", "C_Map.GetBestMapForUnit", "C_Map.GetPlayerMapPosition"})
        self.assertEqual(ac.search("map info", catalog=cat)[0]["full"], "C_Map.GetMapInfo")
        self.assertLessEqual(len(ac.search("get", catalog=cat, limit=999)), 20)
        self.assertEqual(ac.search("zzzz", catalog=cat), [])

    def test_search_from_file(self):
        cat, _ = sample_catalog()
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "catalog.json"
            p.write_text(json.dumps(cat), encoding="utf-8")
            self.assertEqual(ac.search("class", catalog=p)[0]["full"], "UnitClass")


class CoverageTest(unittest.TestCase):
    def test_coverage_readonly(self):
        cat, _ = sample_catalog()
        with tempfile.TemporaryDirectory() as d:
            gj = Path(d) / "GodJohnsonGoldBorder"
            (gj / "sub").mkdir(parents=True)
            (gj / "a.lua").write_text(
                "local m = C_Map.GetMapInfo(1)\nlocal c = UnitClass('player')\nlocal n = UnitName('player')\n"
                "C_Timer.After(1, f)\nlocal w = frame:GetWidth()\nlocal t = GetMyHelper()\n"
                "function GetMyHelper() end\nlocal tex = 'C_left.tga'\n-- C_Map.GetCommented()\n",
                encoding="utf-8")
            (gj / "sub" / "b.lua").write_text("if IsInRaid() then C_QuestLog.GetInfo(1) end\n", encoding="utf-8")
            before = sorted((p.name, p.stat().st_mtime_ns) for p in gj.rglob("*"))
            rep = ac.coverage(d, cat)
            after = sorted((p.name, p.stat().st_mtime_ns) for p in gj.rglob("*"))
        self.assertEqual(before, after)
        self.assertEqual(rep["files"], 2)
        # C_Map.GetMapInfo, UnitClass, UnitName, C_Timer.After, IsInRaid, C_QuestLog.GetInfo
        self.assertEqual(rep["unique"], 6)
        self.assertEqual(rep["in_catalog"], 4)
        self.assertEqual(rep["missing"], 2)  # C_Timer.After, IsInRaid
        self.assertEqual(rep["missing_allowed"], 1)  # IsInRaid
        self.assertEqual(rep["deny_reasons"], {"blocked:UnitName": 1, "name_pattern": 1})
        self.assertEqual(rep["allowed"], 4)


if __name__ == "__main__":
    unittest.main()
