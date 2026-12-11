"""계약 19.6 wago 단계 테스트. 네트워크 없이 소형 CSV 표본으로 받기(주입)/잠금/열 검증/변환/병합/애드온을 확인한다.

    python -X utf8 -m unittest discover -s tools/wowf_db -p "test_*.py"
"""
import csv
import io
import json
import re
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import build as B  # noqa: E402
import test_build as TB  # noqa: E402
import wago as W  # noqa: E402
import wago_transform as WT  # noqa: E402
import spell_data as SPD  # noqa: E402

# 표본: (테이블, 로케일) → 행 목록. 열은 WT.REQ 의 기대 열(+ 필요 시 추가 열).
SAMPLE = {
    ("SpellName", "enUS"): [{"ID": 116, "Name_lang": "Frostbolt"}, {"ID": 205, "Name_lang": "Frostbolt"},
                            {"ID": 3275, "Name_lang": "Linen Bandage"}, {"ID": 7928, "Name_lang": "Silk Bandage"},
                            {"ID": 999, "Name_lang": "Heal Self (TEST)"}, {"ID": 11070, "Name_lang": "Improved Frostbolt"},
                            {"ID": 20580, "Name_lang": "Shadowmeld"}, {"ID": 2605, "Name_lang": "Sharpen Blade"},
                            {"ID": 3330, "Name_lang": "Learn Silk Bandage"}, {"ID": 100, "Name_lang": "Charge"}],
    ("SpellName", "koKR"): [{"ID": 116, "Name_lang": "얼음 화살"}, {"ID": 205, "Name_lang": "얼음 화살"},
                            {"ID": 3275, "Name_lang": "리넨 붕대"}, {"ID": 7928, "Name_lang": "Silk Bandage"},
                            {"ID": 999, "Name_lang": "Heal Self (TEST)"}, {"ID": 11070, "Name_lang": "얼음 화살 연마"},
                            {"ID": 20580, "Name_lang": "그림자 숨기"}, {"ID": 2605, "Name_lang": "무기 연마"},
                            {"ID": 3330, "Name_lang": "비단 붕대 배우기"}, {"ID": 100, "Name_lang": "돌진"}],
    ("Spell", "koKR"): [{"ID": 116, "NameSubtext_lang": "1 레벨", "Description_lang": "$s1의 냉기 피해",
                         "AuraDescription_lang": "이동 속도 $w1% 감소"},
                        {"ID": 205, "NameSubtext_lang": "2 레벨", "Description_lang": "$s1의 냉기 피해", "AuraDescription_lang": ""},
                        {"ID": 3330, "NameSubtext_lang": "", "Description_lang": "붕대 $3275s1개를 만듭니다.", "AuraDescription_lang": ""}],
    ("SpellMisc", "enUS"): [{"SpellID": 116, "SpellIconFileDataID": 135846, "ActiveIconFileDataID": 0, "SchoolMask": 16,
                             "CastingTimeIndex": 16, "RangeIndex": 4, "DifficultyID": 0, "DurationIndex": 28}],
    ("SpellLevels", "enUS"): [{"SpellID": 116, "BaseLevel": 4, "SpellLevel": 4, "MaxLevel": 8, "DifficultyID": 0},
                              {"SpellID": 205, "BaseLevel": 8, "SpellLevel": 8, "MaxLevel": 13, "DifficultyID": 0},
                              {"SpellID": 100, "BaseLevel": 4, "SpellLevel": 4, "MaxLevel": 0, "DifficultyID": 0}],
    ("SkillLine", "enUS"): [{"ID": 6, "DisplayName_lang": "Frost", "CategoryID": 7, "ParentSkillLineID": 0, "SpellIconFileID": 0},
                            {"ID": 26, "DisplayName_lang": "Arms", "CategoryID": 7, "ParentSkillLineID": 0, "SpellIconFileID": 0},
                            {"ID": 126, "DisplayName_lang": "Night Elf Racial", "CategoryID": 9, "ParentSkillLineID": 0, "SpellIconFileID": 0},
                            {"ID": 129, "DisplayName_lang": "First Aid", "CategoryID": 9, "ParentSkillLineID": 0, "SpellIconFileID": 0},
                            {"ID": 2933, "DisplayName_lang": "Test Profession [DNT]", "CategoryID": 11, "ParentSkillLineID": 0, "SpellIconFileID": 0}],
    ("SkillLine", "koKR"): [{"ID": 6, "DisplayName_lang": "냉기", "CategoryID": 7, "ParentSkillLineID": 0, "SpellIconFileID": 0},
                            {"ID": 26, "DisplayName_lang": "무기", "CategoryID": 7, "ParentSkillLineID": 0, "SpellIconFileID": 0},
                            {"ID": 126, "DisplayName_lang": "나이트 엘프 종족 특성", "CategoryID": 9, "ParentSkillLineID": 0, "SpellIconFileID": 0},
                            {"ID": 129, "DisplayName_lang": "응급치료", "CategoryID": 9, "ParentSkillLineID": 0, "SpellIconFileID": 0},
                            {"ID": 2933, "DisplayName_lang": "Test Profession [DNT]", "CategoryID": 11, "ParentSkillLineID": 0, "SpellIconFileID": 0}],
    ("SkillLineAbility", "enUS"): [
        {"ID": 1, "SkillLine": 6, "Spell": 116, "MinSkillLineRank": 1, "ClassMask": 128, "SupercedesSpell": 0, "AcquireMethod": 0,
         "TrivialSkillLineRankHigh": 0, "TrivialSkillLineRankLow": 0, "RaceMasks_0": -1, "RaceMasks_1": 0,
         "CharacterPoints_0": 0, "CharacterPoints_1": 0},      # 71346 머리말 이름(71139 는 Field_5_5_4_67090_014_0/1)
        {"ID": 2, "SkillLine": 6, "Spell": 205, "MinSkillLineRank": 1, "ClassMask": 128, "SupercedesSpell": 116, "AcquireMethod": 0,
         "TrivialSkillLineRankHigh": 0, "TrivialSkillLineRankLow": 0, "RaceMasks_0": -1, "RaceMasks_1": 0},
        {"ID": 3, "SkillLine": 26, "Spell": 100, "MinSkillLineRank": 1, "ClassMask": 1, "SupercedesSpell": 0, "AcquireMethod": 0,
         "TrivialSkillLineRankHigh": 0, "TrivialSkillLineRankLow": 0, "RaceMasks_0": 0, "RaceMasks_1": 0},
        {"ID": 4, "SkillLine": 126, "Spell": 20580, "MinSkillLineRank": 1, "ClassMask": 0, "SupercedesSpell": 0, "AcquireMethod": 2,
         "TrivialSkillLineRankHigh": 0, "TrivialSkillLineRankLow": 0, "RaceMasks_0": 8, "RaceMasks_1": 0},
        {"ID": 5, "SkillLine": 129, "Spell": 3275, "MinSkillLineRank": 1, "ClassMask": 0, "SupercedesSpell": 0, "AcquireMethod": 1,
         "TrivialSkillLineRankHigh": 60, "TrivialSkillLineRankLow": 30, "RaceMasks_0": 0, "RaceMasks_1": 0},
        {"ID": 6, "SkillLine": 129, "Spell": 7928, "MinSkillLineRank": 1, "ClassMask": 0, "SupercedesSpell": 0, "AcquireMethod": 0,
         "TrivialSkillLineRankHigh": 150, "TrivialSkillLineRankLow": 115, "RaceMasks_0": 0, "RaceMasks_1": 0},
        {"ID": 7, "SkillLine": 6, "Spell": 999, "MinSkillLineRank": 1, "ClassMask": 128, "SupercedesSpell": 0, "AcquireMethod": 0,
         "TrivialSkillLineRankHigh": 0, "TrivialSkillLineRankLow": 0, "RaceMasks_0": 0, "RaceMasks_1": 0},
        {"ID": 8, "SkillLine": 6, "Spell": 55555, "MinSkillLineRank": 1, "ClassMask": 128, "SupercedesSpell": 0, "AcquireMethod": 0,
         "TrivialSkillLineRankHigh": 0, "TrivialSkillLineRankLow": 0, "RaceMasks_0": 0, "RaceMasks_1": 0}],
    ("Talent", "enUS"): [dict({"ID": 37, "TierID": 0, "ColumnIndex": 1, "TabID": 61, "ClassID": 0},
                              **{f"SpellRank_{i}": (11070 if i == 0 else 0) for i in range(9)},
                              **{f"PrereqTalent_{i}": 0 for i in range(3)}, **{f"PrereqRank_{i}": 0 for i in range(3)})],
    ("TalentTab", "enUS"): [{"ID": 61, "Name_lang": "Frost", "ClassMask": 128, "OrderIndex": 2},
                            {"ID": 161, "Name_lang": "Arms", "ClassMask": 1, "OrderIndex": 0}],
    ("TalentTab", "koKR"): [{"ID": 61, "Name_lang": "냉기", "ClassMask": 128, "OrderIndex": 2},
                            {"ID": 161, "Name_lang": "무기", "ClassMask": 1, "OrderIndex": 0}],
    ("SpellReagents", "enUS"): [dict({"SpellID": 3275}, **{f"Reagent_{i}": (2589 if i == 0 else 0) for i in range(8)},
                                     **{f"ReagentCount_{i}": (1 if i == 0 else 0) for i in range(8)})],
    ("SpellEffect", "enUS"): [
        {"SpellID": 3275, "Effect": 24, "EffectItemType": 1251, "EffectBasePointsF": 1, "EffectTriggerSpell": 0,
         "EffectMiscValue_0": 0, "EffectIndex": 0, "DifficultyID": 0},
        {"SpellID": 3330, "Effect": 36, "EffectItemType": 0, "EffectBasePointsF": 0, "EffectTriggerSpell": 7928,
         "EffectMiscValue_0": 0, "EffectIndex": 0, "DifficultyID": 0},
        {"SpellID": 2605, "Effect": 53, "EffectItemType": 0, "EffectBasePointsF": 0, "EffectTriggerSpell": 0,
         "EffectMiscValue_0": 1, "EffectIndex": 0, "DifficultyID": 0},
        # 주문 수치(spell_data): 얼음 화살 감속 -40, 피해 19 ± 10.5%
        {"SpellID": 116, "Effect": 6, "EffectAura": 33, "EffectBasePointsF": -40, "EffectIndex": 0, "DifficultyID": 0},
        {"SpellID": 116, "Effect": 2, "EffectBasePointsF": 19, "Variance": 0.10526315868, "EffectIndex": 1,
         "DifficultyID": 0, "EffectRealPointsPerLevel": 0.2},
        {"SpellID": 116, "Effect": 2, "EffectBasePointsF": 999, "EffectIndex": 1, "DifficultyID": 1},   # 다른 난이도 행은 무시
        {"SpellID": 70004, "Effect": 6, "EffectBasePointsF": 7, "EffectIndex": 0, "DifficultyID": 0}],
    ("ItemEffect", "enUS"): [{"ID": 50, "SpellID": 3330, "TriggerType": 0}],
    ("ItemXItemEffect", "enUS"): [{"ItemEffectID": 50, "ItemID": 6454}],
    ("SpellItemEnchantment", "enUS"): [dict({"ID": 1, "Name_lang": "Rockbiter 3", "RequiredSkillID": 0, "RequiredSkillRank": 0,
                                             "MinLevel": 0, "MaxLevel": 0, "IconFileDataID": 0},
                                            **{f"Effect_{i}": (3 if i == 0 else 0) for i in range(3)},
                                            **{f"EffectArg_{i}": 0 for i in range(3)},
                                            **{f"EffectPointsMin_{i}": 0 for i in range(3)})],
    ("SpellItemEnchantment", "koKR"): [dict({"ID": 1, "Name_lang": "대지의 무기 3", "RequiredSkillID": 0, "RequiredSkillRank": 0,
                                             "MinLevel": 0, "MaxLevel": 0, "IconFileDataID": 0},
                                            **{f"Effect_{i}": (3 if i == 0 else 0) for i in range(3)},
                                            **{f"EffectArg_{i}": 0 for i in range(3)},
                                            **{f"EffectPointsMin_{i}": 0 for i in range(3)})],
    ("Achievement", "enUS"): [
        {"ID": 49, "Title_lang": "Alterac Valley victories", "Description_lang": "", "Reward_lang": "", "Faction": -1,
         "Category": 153, "Points": 0, "IconFileID": 1},
        {"ID": 701, "Title_lang": "For the Alliance", "Description_lang": "", "Reward_lang": "", "Faction": 1,
         "Category": 153, "Points": 10, "IconFileID": 1},
        {"ID": 700, "Title_lang": "For the Horde", "Description_lang": "", "Reward_lang": "", "Faction": 0,
         "Category": 153, "Points": 10, "IconFileID": 1}],
    ("Achievement", "koKR"): [
        {"ID": 49, "Title_lang": "알터랙 계곡 승리", "Description_lang": "승리", "Reward_lang": "", "Faction": -1,
         "Category": 153, "Points": 0, "IconFileID": 1},
        {"ID": 701, "Title_lang": "얼라이언스를 위하여", "Description_lang": "", "Reward_lang": "", "Faction": 1,
         "Category": 153, "Points": 10, "IconFileID": 1},
        {"ID": 700, "Title_lang": "호드를 위하여", "Description_lang": "", "Reward_lang": "", "Faction": 0,
         "Category": 153, "Points": 10, "IconFileID": 1}],
    ("Achievement_Category", "enUS"): [{"ID": 153, "Name_lang": "Battlegrounds", "Parent": 21}],
    ("Achievement_Category", "koKR"): [{"ID": 153, "Name_lang": "전장", "Parent": 21}],
    ("Faction", "enUS"): [
        {"ID": 469, "Name_lang": "Alliance", "Description_lang": "", "ReputationIndex": -1, "ParentFactionID": 0},
        {"ID": 67, "Name_lang": "Horde", "Description_lang": "", "ReputationIndex": -1, "ParentFactionID": 0},
        {"ID": 72, "Name_lang": "Stormwind", "Description_lang": "", "ReputationIndex": 1, "ParentFactionID": 469},
        {"ID": 76, "Name_lang": "Orgrimmar", "Description_lang": "", "ReputationIndex": 14, "ParentFactionID": 67}],
    ("Faction", "koKR"): [
        {"ID": 469, "Name_lang": "얼라이언스", "Description_lang": "", "ReputationIndex": -1, "ParentFactionID": 0},
        {"ID": 67, "Name_lang": "호드", "Description_lang": "", "ReputationIndex": -1, "ParentFactionID": 0},
        {"ID": 72, "Name_lang": "스톰윈드", "Description_lang": "인간의 도시", "ReputationIndex": 1, "ParentFactionID": 469},
        {"ID": 76, "Name_lang": "오그리마", "Description_lang": "호드의 수도", "ReputationIndex": 14, "ParentFactionID": 67}],
    ("FactionTemplate", "enUS"): [{"ID": 1, "Faction": 1, "FactionGroup": 3, "FriendGroup": 2, "EnemyGroup": 12},
                                  {"ID": 2, "Faction": 2, "FactionGroup": 5, "FriendGroup": 4, "EnemyGroup": 10},
                                  {"ID": 4, "Faction": 4, "FactionGroup": 3, "FriendGroup": 2, "EnemyGroup": 12},
                                  {"ID": 3629, "Faction": 9, "FactionGroup": 3, "FriendGroup": 2, "EnemyGroup": 12},
                                  {"ID": 3628, "Faction": 9, "FactionGroup": 5, "FriendGroup": 4, "EnemyGroup": 10}],
    ("ChrRaces", "enUS"): [
        {"ID": 1, "ClientFileString": "Human", "Name_lang": "Human", "LoreDescription_lang": "", "FactionID": 1, "PlayableRaceBit": 0},
        {"ID": 2, "ClientFileString": "Orc", "Name_lang": "Orc", "LoreDescription_lang": "", "FactionID": 2, "PlayableRaceBit": 1},
        {"ID": 4, "ClientFileString": "NightElf", "Name_lang": "Night Elf", "LoreDescription_lang": "", "FactionID": 4, "PlayableRaceBit": 3},
        {"ID": 10, "ClientFileString": "BloodElf", "Name_lang": "Blood Elf", "LoreDescription_lang": "", "FactionID": 2, "PlayableRaceBit": 9},
        {"ID": 95, "ClientFileString": "Skyborne", "Name_lang": "High Order Skyborne", "LoreDescription_lang": "", "FactionID": 3629, "PlayableRaceBit": 32},
        {"ID": 96, "ClientFileString": "Skyborne", "Name_lang": "Windshaper Skyborne", "LoreDescription_lang": "", "FactionID": 3628, "PlayableRaceBit": 33}],
    ("ChrRaces", "koKR"): [
        {"ID": 1, "ClientFileString": "Human", "Name_lang": "인간", "LoreDescription_lang": "인간 설명", "FactionID": 1, "PlayableRaceBit": 0},
        {"ID": 2, "ClientFileString": "Orc", "Name_lang": "오크", "LoreDescription_lang": "", "FactionID": 2, "PlayableRaceBit": 1},
        {"ID": 4, "ClientFileString": "NightElf", "Name_lang": "나이트 엘프", "LoreDescription_lang": "", "FactionID": 4, "PlayableRaceBit": 3},
        {"ID": 10, "ClientFileString": "BloodElf", "Name_lang": "블러드 엘프", "LoreDescription_lang": "", "FactionID": 2, "PlayableRaceBit": 9},
        {"ID": 95, "ClientFileString": "Skyborne", "Name_lang": "고등 마법원 스카이본", "LoreDescription_lang": "", "FactionID": 3629, "PlayableRaceBit": 32},
        {"ID": 96, "ClientFileString": "Skyborne", "Name_lang": "바람결 스카이본", "LoreDescription_lang": "", "FactionID": 3628, "PlayableRaceBit": 33}],
    ("ChrClasses", "enUS"): [{"ID": 1, "Name_lang": "Warrior", "Filename": "WARRIOR", "Description_lang": "", "IconFileDataID": 1},
                             {"ID": 8, "Name_lang": "Mage", "Filename": "MAGE", "Description_lang": "", "IconFileDataID": 1}],
    ("ChrClasses", "koKR"): [{"ID": 1, "Name_lang": "전사", "Filename": "WARRIOR", "Description_lang": "", "IconFileDataID": 1},
                             {"ID": 8, "Name_lang": "마법사", "Filename": "MAGE", "Description_lang": "", "IconFileDataID": 1}],
    ("LFGDungeons", "enUS"): [{"ID": 5, "Name_lang": "Deadmines", "Description_lang": "", "TypeID": 0, "Faction": -1, "MapID": 0, "ExpansionLevel": 0},
                              {"ID": 11, "Name_lang": "The Stockade", "Description_lang": "", "TypeID": 0, "Faction": 1, "MapID": 0, "ExpansionLevel": 0}],
    ("LFGDungeons", "koKR"): [{"ID": 5, "Name_lang": "죽음의 폐광", "Description_lang": "", "TypeID": 0, "Faction": -1, "MapID": 0, "ExpansionLevel": 0},
                              {"ID": 11, "Name_lang": "스톰윈드 지하감옥", "Description_lang": "", "TypeID": 0, "Faction": 1, "MapID": 0, "ExpansionLevel": 0}],
    ("DungeonEncounter", "enUS"): [{"ID": 2741, "Name_lang": "Rhahk'Zor", "MapID": 36, "OrderIndex": 0}],
    ("DungeonEncounter", "koKR"): [{"ID": 2741, "Name_lang": "라크조르", "MapID": 36, "OrderIndex": 0}],
    ("Map", "enUS"): [{"ID": 36, "MapName_lang": "Deadmines", "InstanceType": 1, "MaxPlayers": 10, "AreaTableID": 1581}],
    ("Map", "koKR"): [{"ID": 36, "MapName_lang": "죽음의 폐광", "InstanceType": 1, "MaxPlayers": 10, "AreaTableID": 1581}],
    ("AreaTable", "enUS"): [{"ID": 12, "AreaName_lang": "Elwynn Forest", "ContinentID": 0, "ParentAreaID": 0, "ExplorationLevel": 1}],
    ("AreaTable", "koKR"): [{"ID": 12, "AreaName_lang": "엘윈 숲", "ContinentID": 0, "ParentAreaID": 0, "ExplorationLevel": 1}],
    ("UiMap", "enUS"): [{"ID": 1429, "Name_lang": "Elwynn Forest", "ParentUiMapID": 1415, "Type": 3}],
    ("UiMap", "koKR"): [{"ID": 1429, "Name_lang": "엘윈 숲", "ParentUiMapID": 1415, "Type": 3}],
    ("ItemSparse", "enUS"): [
        {"ID": 2589, "Display_lang": "Linen Cloth", "Description_lang": "", "OverallQualityID": 1, "ItemLevel": 5,
         "RequiredLevel": 0, "RequiredSkill": 0, "RequiredSkillRank": 0, "ExpansionID": 0, "AllowableClass": -1},
        {"ID": 1251, "Display_lang": "Linen Bandage", "Description_lang": "", "OverallQualityID": 1, "ItemLevel": 5,
         "RequiredLevel": 0, "RequiredSkill": 129, "RequiredSkillRank": 1, "ExpansionID": 0, "AllowableClass": -1},
        {"ID": 6454, "Display_lang": "Manual: Silk Bandage", "Description_lang": "", "OverallQualityID": 1, "ItemLevel": 20,
         "RequiredLevel": 0, "RequiredSkill": 129, "RequiredSkillRank": 80, "ExpansionID": 0, "AllowableClass": -1},
        {"ID": 7777, "Display_lang": "Deprecated Old Belt", "Description_lang": "", "OverallQualityID": 0, "ItemLevel": 1,
         "RequiredLevel": 0, "RequiredSkill": 0, "RequiredSkillRank": 0, "ExpansionID": 0, "AllowableClass": -1},
        {"ID": 8888, "Display_lang": "Odd Thing", "Description_lang": "", "OverallQualityID": 2, "ItemLevel": 1,
         "RequiredLevel": 0, "RequiredSkill": 0, "RequiredSkillRank": 0, "ExpansionID": -3, "AllowableClass": -1}],
    ("ItemSparse", "koKR"): [
        {"ID": 2589, "Display_lang": "리넨 옷감(wago)", "Description_lang": "", "OverallQualityID": 1, "ItemLevel": 5,
         "RequiredLevel": 0, "RequiredSkill": 0, "RequiredSkillRank": 0, "ExpansionID": 0, "AllowableClass": -1},
        {"ID": 1251, "Display_lang": "리넨 붕대", "Description_lang": "", "OverallQualityID": 1, "ItemLevel": 5,
         "RequiredLevel": 0, "RequiredSkill": 129, "RequiredSkillRank": 1, "ExpansionID": 0, "AllowableClass": -1},
        {"ID": 6454, "Display_lang": "Manual: Silk Bandage", "Description_lang": "", "OverallQualityID": 1, "ItemLevel": 20,
         "RequiredLevel": 0, "RequiredSkill": 129, "RequiredSkillRank": 80, "ExpansionID": 0, "AllowableClass": -1}],
    # 핫픽스 내보내기: 기본 내보내기의 행(2589)에 핫픽스 전용 행이 더해진다. 3825 는 QuestieDB 표본에만 있는 아이템(핫픽스 전용),
    # 99999 는 items 에 없는 핫픽스 전용 행(무시된다).
    ("ItemSparse", "enUS.hotfix"): [
        {"ID": 2589, "Display_lang": "Linen Cloth", "Description_lang": "", "OverallQualityID": 1, "ItemLevel": 5,
         "RequiredLevel": 0, "RequiredSkill": 0, "RequiredSkillRank": 0, "ExpansionID": 0, "AllowableClass": -1},
        {"ID": 3825, "Display_lang": "Elixir of Fortitude", "Description_lang": "", "OverallQualityID": 1, "ItemLevel": 99,
         "RequiredLevel": 77, "RequiredSkill": 0, "RequiredSkillRank": 0, "ExpansionID": 0, "AllowableClass": -1,
         "SellPrice": 11, "BuyPrice": 55, "Bonding": 1, "Stackable": 5, "MaxCount": 0, "InventoryType": 0},
        {"ID": 99999, "Display_lang": "Ghost Item", "Description_lang": "", "OverallQualityID": 2, "ItemLevel": 9,
         "RequiredLevel": 1, "RequiredSkill": 0, "RequiredSkillRank": 0, "ExpansionID": 0, "AllowableClass": -1}],
    ("Item", "enUS"): [{"ID": 2589, "IconFileDataID": 132889, "ClassID": 7, "SubclassID": 5},
                       {"ID": 1251, "IconFileDataID": 133688, "ClassID": 0, "SubclassID": 7},
                       {"ID": 3825, "IconFileDataID": 134800, "ClassID": 0, "SubclassID": 2}],
}


SAMPLE.update({
    ("SpellDuration", "enUS"): [{"ID": 28, "Duration": 5000, "MaxDuration": 5000}],
    ("SpellRange", "enUS"): [{"ID": 4, "RangeMin_0": 0, "RangeMin_1": 0, "RangeMax_0": 30, "RangeMax_1": 30}],
    ("SpellRadius", "enUS"): [{"ID": 13, "Radius": 10}],
    ("SpellCastTimes", "enUS"): [{"ID": 16, "Base": 1500}],
    ("SpellCooldowns", "enUS"): [{"SpellID": 116, "DifficultyID": 0, "CategoryRecoveryTime": 0, "RecoveryTime": 0,
                                  "StartRecoveryTime": 1500},
                                 {"SpellID": 100, "DifficultyID": 0, "CategoryRecoveryTime": 15000, "RecoveryTime": 0,
                                  "StartRecoveryTime": 0}],
    ("SpellPower", "enUS"): [{"SpellID": 116, "OrderIndex": 0, "ManaCost": 25, "ManaPerSecond": 0, "PowerCostPct": 0,
                              "PowerType": 0, "OptionalCost": 0},
                             {"SpellID": 100, "OrderIndex": 0, "ManaCost": 150, "ManaPerSecond": 0, "PowerCostPct": 0,
                              "PowerType": 1, "OptionalCost": 0}],
    ("SpellAuraOptions", "enUS"): [{"SpellID": 116, "DifficultyID": 0, "CumulativeAura": 0, "ProcCategoryRecovery": 0,
                                    "ProcChance": 101, "ProcCharges": 0, "SpellProcsPerMinuteID": 0}],
    ("SpellCategories", "enUS"): [{"SpellID": 100, "DifficultyID": 0, "Category": 44, "ChargeCategory": 9}],
    ("SpellCategory", "enUS"): [{"ID": 9, "MaxCharges": 2, "ChargeRecoveryTime": 20000}],
})


# ---- 특성 트리 합성 표본(Trait 계열). 직업/전문화/좌표/선행/잠금 규칙을 작게 재현한다. 실제 프로필 값은 없다.
# 마법사 트리 1112: 냉기(x 9080~), 화염(x 5020~) 구역. 전사 트리 1117: 무기(탭 161). 1187 은 직업 없는 트리.
TRAIT_SPELLS = {70001: ("Frost Warding", "냉기의 수호"), 70003: ("Ice Shards", "얼음 파편"), 70004: ("Ice Lance", "얼음창"),
                70005: ("Fingers of Frost", "서리의 손가락"), 70006: ("Arctic Reach", "혹한의 손길"),
                70011: ("Incineration", "소각"), 70012: ("Improved Fireball", "화염구 연마"),
                70021: ("Deflection", "회피"), 70022: ("Improved Rend", "분쇄 연마"),
                70023: ("Mortal Strike Rank A", "필살의 일격 A"), 70024: ("Mortal Strike Rank B", None),
                70031: ("Unnamed Rune", None)}
# (node, tree, x, y, node_type, [(spell, max_ranks)])
TRAIT_NODES = [
    (6001, 1112, 9080, 2130, 0, [(70001, 2)]), (6002, 1112, 9680, 2130, 0, [(11070, 5)]),
    (6003, 1112, 9080, 2730, 0, [(70003, 5)]), (6004, 1112, 9080, 3330, 0, [(70004, 1)]),
    (6005, 1112, 9080, 3930, 0, [(70005, 2)]), (6006, 1112, 5020, 2130, 0, [(70011, 3)]),
    (6007, 1112, 5620, 2130, 0, [(70012, 2)]), (6008, 1112, 96800, 27300, 0, [(70006, 3)]),   # 좌표에 0 이 하나 더 붙은 노드
    (6009, 1112, 5020, 2730, 0, []),                                                           # 항목 없는 노드
    (6100, 1187, 5100, 1750, 0, [(70031, 1)]),
    (6201, 1117, 1020, 2130, 0, [(70021, 2)]), (6202, 1117, 1620, 2730, 0, [(70022, 3)]),
    (6203, 1117, 2220, 2130, 1, [(70023, 1), (70024, 1)])]
TRAIT_CONDS = [(1, 1112, 5, [6001, 6002], [6003, 6008]), (2, 1112, 10, [6001, 6002, 6003, 6008], [6004]),
               (3, 1112, 15, [6001, 6002, 6003, 6008, 6004], [6005]), (4, 1112, 5, [6006, 6007], [6009]),
               (5, 1117, 5, [6201, 6203], [6202])]


def _trait_sample():
    sp_en = [{"ID": k, "Name_lang": v[0]} for k, v in TRAIT_SPELLS.items()]
    sp_ko = [{"ID": k, "Name_lang": v[1] or v[0]} for k, v in TRAIT_SPELLS.items()]
    defs, entries, nxe, nodes = [], [], [], []
    for nid, tree, x, y, ntype, ents in TRAIT_NODES:
        nodes.append({"ID": nid, "TraitTreeID": tree, "PosX": x, "PosY": y, "Type": ntype})
        for i, (sid, mx) in enumerate(ents):
            e = nid * 10 + i
            defs.append({"ID": e, "SpellID": sid, "OverridesSpellID": 0})
            entries.append({"ID": e, "TraitDefinitionID": e, "MaxRanks": mx, "NodeEntryType": 2 if ntype == 1 else 1})
            nxe.append({"TraitNodeID": nid, "TraitNodeEntryID": e, "_Index": i})
    conds, gc, gn = [], [], []
    for cid, tree, n, spend, gated in TRAIT_CONDS:
        conds.append({"ID": cid, "CondType": 0, "TraitTreeID": tree, "TraitNodeGroupID": 100 + cid, "SpentAmountRequired": n})
        gc.append({"TraitCondID": cid, "TraitNodeGroupID": 200 + cid})
        gn += [{"TraitNodeGroupID": 100 + cid, "TraitNodeID": x} for x in spend]
        gn += [{"TraitNodeGroupID": 200 + cid, "TraitNodeID": x} for x in gated]
    talent_rows = [dict({"ID": tid, "TierID": 0, "ColumnIndex": 0, "TabID": tab, "ClassID": 0},
                        **{f"SpellRank_{i}": (sid if i == 0 else 0) for i in range(9)},
                        **{f"PrereqTalent_{i}": 0 for i in range(3)}, **{f"PrereqRank_{i}": 0 for i in range(3)})
                   for tid, tab, sid in ((38, 61, 70001), (39, 61, 70003), (40, 41, 70011), (41, 161, 70021))]
    return {("SpellName", "enUS"): sp_en, ("SpellName", "koKR"): sp_ko,
            ("Spell", "koKR"): [{"ID": 70004, "NameSubtext_lang": "", "Description_lang": "얼음창 설명 $s1", "AuraDescription_lang": ""}],
            ("Talent", "enUS"): talent_rows,
            ("TalentTab", "enUS"): [{"ID": 41, "Name_lang": "Fire", "ClassMask": 128, "OrderIndex": 0}],
            ("TalentTab", "koKR"): [{"ID": 41, "Name_lang": "화염", "ClassMask": 128, "OrderIndex": 0}],
            ("TraitNode", "enUS"): nodes, ("TraitDefinition", "enUS"): defs, ("TraitNodeEntry", "enUS"): entries,
            ("TraitNodeXTraitNodeEntry", "enUS"): nxe,
            ("TraitEdge", "enUS"): [{"ID": 1, "LeftTraitNodeID": 6004, "RightTraitNodeID": 6005, "Type": 2},
                                    {"ID": 2, "LeftTraitNodeID": 6001, "RightTraitNodeID": 9999999, "Type": 2}],
            ("TraitCond", "enUS"): conds, ("TraitNodeGroupXTraitCond", "enUS"): gc,
            ("TraitNodeGroupXTraitNode", "enUS"): gn,
            ("SkillLineXTraitTree", "enUS"): [{"SkillLineID": 237, "TraitTreeID": 1112}, {"SkillLineID": 26, "TraitTreeID": 1117}]}


for _k, _v in _trait_sample().items():
    SAMPLE.setdefault(_k, [])
    SAMPLE[_k] = SAMPLE[_k] + _v


def csv_bytes(table: str, locale: str) -> bytes:
    cols = list(dict.fromkeys(list(WT.REQ.get(table, [])) + list(SPD.REQ.get(table, []))))
    rows = SAMPLE.get((table, locale), [])
    for r in rows:
        for k in r:
            if k not in cols:
                cols.append(k)
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=cols, lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({c: r.get(c, 0) for c in cols})
    return buf.getvalue().encode("utf-8")


def fake_wago(calls):
    def fetch(url):
        calls.append(url)
        m = re.match(r"https://wago\.tools/db2/(\w+)/csv\?build=([\d.]+)(?:&locale=(\w+))?(&useHotfixes=1)?$", url)
        assert m, url
        return csv_bytes(m.group(1), (m.group(3) or "enUS") + (".hotfix" if m.group(4) else ""))
    return fetch


def make_wago_db(tmp: Path) -> Path:
    """QuestieDB 표본 + wago 표본으로 완성된 SQLite 를 만든다(test_local_mcp 에서도 씀)."""
    lock = tmp / "SOURCES.lock.json"
    B.write_json(lock, TB.make_lock())
    raw, db, lic = tmp / "raw", tmp / "local.sqlite", tmp / "licenses"
    B.cmd_build(False, "sqlite", raw, db, lic, lock, log=lambda *a: None, fetch=TB.fake_fetch([]))
    B.cmd_build(False, None, raw, db, lic, lock, log=lambda *a: None, fetch=TB.fake_fetch([]), wago=True,
                wago_fetch=fake_wago([]))
    return db


class TestFetch(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="wowf_wago_"))

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_url_csv_only(self):
        self.assertEqual(W.url_for("SpellName", "koKR"),
                         "https://wago.tools/db2/SpellName/csv?build=1.60.1.71346&locale=koKR")
        self.assertEqual(W.url_for("Item", "enUS"), "https://wago.tools/db2/Item/csv?build=1.60.1.71346")
        self.assertEqual(W.USER_AGENT, "wowf-db/1.0 (open-source data build)")
        self.assertNotIn("personal use", W.USER_AGENT)
        self.assertGreaterEqual(W.MIN_INTERVAL, 1.2)

    def test_once_per_table_locale_and_cache(self):
        calls = []
        res = W.fetch_tables({"build": W.WAGO_BUILD}, self.dir, fetch=fake_wago(calls), log=lambda *a: None)
        n = sum(len(l) for _, l in W.WAGO_TABLES)
        self.assertEqual(len(calls), n)
        self.assertEqual(len(set(calls)), n)                      # 테이블·로케일당 1회
        self.assertTrue(all("/csv?" in u for u in calls))
        self.assertEqual(len(res["lock"]["files"]), n)
        calls2 = []
        res2 = W.fetch_tables(res["lock"], self.dir, fetch=fake_wago(calls2), log=lambda *a: None)
        self.assertEqual(calls2, [])                               # 캐시 재사용
        self.assertEqual(res2["stats"]["cached"], n)

    def test_lock_keeps_recorded_user_agent_when_nothing_is_requested(self):
        """이미 보낸 요청의 UA 기록은 캐시만 읽는 재실행으로 바뀌지 않는다. 새로 받으면 지금 값, 섞이면 둘 다."""
        old = "wowf-db/1.0 (personal use)"
        res = W.fetch_tables({"build": W.WAGO_BUILD, "user_agent": old}, self.dir, fetch=fake_wago([]), log=lambda *a: None)
        self.assertEqual(res["lock"]["user_agent"], f"{old}; {W.USER_AGENT}")      # 처음 받음: 이전 기록이 있던 잠금에서 새 값으로 받은 것
        lock = dict(res["lock"], user_agent=old)                                   # 기록이 이미 있는 잠금, 캐시는 모두 있음
        res2 = W.fetch_tables(lock, self.dir, fetch=fake_wago([]), log=lambda *a: None)
        self.assertEqual(res2["stats"]["requested"], 0)
        self.assertEqual(res2["lock"]["user_agent"], old)                          # 바뀌지 않는다
        self.assertEqual(W.recorded_user_agent(None, 3, False), W.USER_AGENT)
        self.assertEqual(W.recorded_user_agent(old, 3, True), W.USER_AGENT)        # update 는 전부 다시 받는다
        self.assertEqual(W.recorded_user_agent(W.USER_AGENT, 3, False), W.USER_AGENT)
        both = f"{old}; {W.USER_AGENT}"
        self.assertEqual(W.recorded_user_agent(both, 3, False), both)               # 이미 둘 다 적혀 있으면 세 번째를 붙이지 않는다
        self.assertEqual(W.recorded_user_agent(both, 0, False), both)
        self.assertEqual(W.recorded_user_agent(both, 3, True), W.USER_AGENT)

    def test_sha_mismatch_fails(self):
        res = W.fetch_tables({"build": W.WAGO_BUILD}, self.dir, fetch=fake_wago([]), log=lambda *a: None)
        lock = res["lock"]
        lock["files"][0]["sha256"] = "0" * 64
        with self.assertRaises(W.WagoError):
            W.fetch_tables(lock, self.dir, fetch=fake_wago([]), log=lambda *a: None)
        W.cache_path(self.dir, lock["files"][0]["table"], lock["files"][0]["locale"]).unlink()
        with self.assertRaises(W.WagoError):                        # 다시 받아도 잠금과 다르면 실패
            W.fetch_tables(lock, self.dir, fetch=fake_wago([]), log=lambda *a: None)

    def test_fetcher_interval_and_headers(self):
        slept, now = [], [100.0]

        class Resp:
            headers = {"Content-Type": "text/csv; charset=UTF-8"}

            def read(self):
                return b"ID\n1\n"

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        seen = []

        def fake_open(req, timeout):
            seen.append(req.get_header("User-agent"))
            return Resp()

        f = W.Fetcher(sleep=lambda s: slept.append(s), clock=lambda: now[0])
        with mock.patch("urllib.request.urlopen", fake_open):
            f("https://wago.tools/db2/A/csv?build=1")
            now[0] += 0.2
            f("https://wago.tools/db2/B/csv?build=1")
        self.assertEqual(seen, [W.USER_AGENT, W.USER_AGENT])
        self.assertEqual(len(slept), 1)
        self.assertAlmostEqual(slept[0], W.MIN_INTERVAL - 0.2, places=5)

    def test_non_csv_rejected(self):
        class Resp:
            headers = {"Content-Type": "application/json"}

            def read(self):
                return b'{"errors":"Table not found."}'

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        with mock.patch("urllib.request.urlopen", lambda req, timeout: Resp()):
            with self.assertRaises(W.WagoError):
                W.Fetcher(sleep=lambda s: None)("https://wago.tools/db2/X/csv?build=1")


class TestTransformWago(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="wowf_wago_t_"))
        W.fetch_tables({"build": W.WAGO_BUILD}, cls.dir, fetch=fake_wago([]), log=lambda *a: None)
        cls.res = WT.transform(cls.dir)
        cls.t = cls.res["tables"]

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def by(self, table, key="id"):
        return {r[key]: r for r in self.t[table]}

    def test_filters(self):
        f = self.res["report"]["filtered"]
        self.assertNotIn(999, self.by("spells"))                    # (TEST)
        self.assertEqual(f["ability_no_spell_name"], 1)             # 55555
        self.assertEqual(f["item_negative_expansion"], 1)           # 8888
        self.assertEqual(f["skill_line_test"], 1)
        self.assertNotIn(7777, self.by("items_wago"))               # Deprecated
        self.assertGreaterEqual(f["old_test_name"], 3)

    def test_spells_and_abilities(self):
        s = self.by("spells")[116]
        self.assertEqual((s["name_ko"], s["rank_ko"], s["icon_file_id"], s["base_level"]), ("얼음 화살", "1 레벨", 135846, 4))
        self.assertEqual(s["description_ko"], "$s1의 냉기 피해")         # 변수 미해석 원문
        self.assertIsNone(self.by("spells")[7928]["name_ko"])       # koKR 가 영어 그대로 → NULL
        ab = {a["spell_id"]: a for a in self.t["abilities"]}
        self.assertEqual((ab[205]["class_mask"], ab[205]["race_mask"], ab[205]["learn_level"]), (128, None, 8))
        self.assertEqual(ab[20580]["race_mask"], 8)
        self.assertNotIn(3275, ab)                                    # 제작법은 recipes 로

    def test_talent_trees_flattened(self):
        """Trait 계열 평탄화: 직업/전문화(PosX 구역), 행/열, 필요 포인트, 선행, 한국어 이름 폴백, 좌표 이상값."""
        t = self.t
        nodes = self.by("talent_nodes", "node_id")
        self.assertEqual((len(nodes), len(t["talent_entries"]), len(t["talent_edges"])), (13, 13, 1))
        trees = {(r["tree_id"], r["tab_id"]): r for r in t["talent_trees"]}
        self.assertEqual({k for k in trees}, {(1112, 41), (1112, 61), (1117, 161), (1187, None)})
        self.assertEqual((trees[(1112, 61)]["class_token"], trees[(1112, 61)]["class_ko"], trees[(1112, 61)]["spec_ko"],
                          trees[(1112, 61)]["is_primary"]), ("MAGE", "마법사", "냉기", 1))
        self.assertEqual((trees[(1187, None)]["class_mask"], trees[(1187, None)]["is_primary"]), (None, 0))
        # 전문화: Talent 표에 없는 주문(얼음창)도 PosX 구역으로 냉기, 화염구 연마는 화염
        self.assertEqual((nodes[6004]["tab_id"], nodes[6005]["tab_id"], nodes[6007]["tab_id"], nodes[6202]["tab_id"]),
                         (61, 61, 41, 161))
        self.assertEqual((nodes[6004]["row"], nodes[6004]["col"], nodes[6002]["row"], nodes[6002]["col"]), (2, 0, 0, 1))
        self.assertEqual((nodes[6008]["pos_x"], nodes[6008]["pos_y"], nodes[6008]["row"], nodes[6008]["col"]),
                         (9680, 2730, 1, 1))                                  # 96800/27300 → 9680/2730
        self.assertEqual([nodes[i]["required_points"] for i in (6001, 6003, 6004, 6005, 6009)], [0, 5, 10, 15, 5])
        self.assertEqual((nodes[6004]["name_ko"], nodes[6004]["max_rank"], nodes[6004]["node_type"]), ("얼음창", 1, "single"))
        self.assertEqual((nodes[6001]["node_type"], nodes[6002]["name_ko"], nodes[6002]["max_rank"]), ("rank", "얼음 화살 연마", 5))
        self.assertEqual((nodes[6203]["node_type"], nodes[6203]["entry_count"]), ("choice", 2))
        self.assertIsNone(nodes[6009]["name_ko"])                              # 항목 없는 노드: 이름을 지어내지 않는다
        ent = {(e["node_id"], e["idx"]): e for e in t["talent_entries"]}
        self.assertIsNone(ent[(6203, 1)]["name_ko"])                           # 한국어 번역 없음 → NULL, 영어는 유지
        self.assertEqual(ent[(6203, 1)]["name_en"], "Mortal Strike Rank B")
        self.assertEqual(ent[(6004, 0)]["desc_ko"], "얼음창 설명 $s1")
        e = t["talent_edges"][0]
        self.assertEqual((e["from_node"], e["to_node"], e["edge_type"], e["tree_id"]), (6004, 6005, 2, 1112))  # 없는 노드 간선은 버림
        self.assertEqual(self.res["report"]["trait_flat"]["primary_trees"], [1112, 1117])

    def test_recipes(self):
        rc = {r["spell_id"]: r for r in self.t["recipes"]}
        self.assertEqual(rc[3275]["product_item_id"], 1251)
        self.assertEqual(json.loads(rc[3275]["reagents"]), [[2589, 1]])
        self.assertEqual(json.loads(rc[7928]["taught_by_items"]), [6454])
        self.assertEqual(rc[7928]["learn_skill_rank"], 80)           # 도안의 RequiredSkillRank
        self.assertEqual(rc[7928]["min_skill_line_rank"], 1)

    def test_other_tables(self):
        self.assertEqual(self.by("talents")[37]["name_ko"], "얼음 화살 연마")
        self.assertEqual(self.by("enchants")[1]["source_spells"], "[2605]")
        self.assertEqual(self.by("achievements")[701]["faction"], "Alliance")
        self.assertEqual(self.by("factions")[72]["side"], "Alliance")
        self.assertEqual(self.by("factions")[76]["side"], "Horde")
        rc = self.by("races")
        self.assertEqual((rc[95]["race_mask"], rc[95]["faction"], rc[95]["forever_playable"]), (1 << 32, "Alliance", 1))
        self.assertEqual((rc[96]["race_mask"], rc[96]["faction"]), (1 << 33, "Horde"))
        self.assertEqual(rc[10]["forever_playable"], 0)
        self.assertEqual(self.by("classes")[8]["class_mask"], 128)
        d = self.by("dungeons")[5]
        self.assertEqual((d["map_id"], d["map_ko"]), (36, "죽음의 폐광"))   # MapID 0 → 영어 이름으로 Map 연결
        self.assertIsNone(d["level_min"])
        self.assertEqual(json.loads(d["encounters"])[0]["name_ko"], "라크조르")

    def test_race_mask64(self):
        self.assertEqual(WT.race_mask64("-1", "0"), 0)
        self.assertEqual(WT.race_mask64("8", "0"), 8)
        self.assertEqual(WT.race_mask64("0", "1"), 1 << 32)
        self.assertLess(WT.race_mask64("0", "-1"), 0)                # 2^63 이상은 부호 있는 64비트로

    def test_missing_column_fails(self):
        p = W.cache_path(self.dir, "Talent", "enUS")
        old = p.read_bytes()
        try:
            p.write_bytes(old.replace(b"TabID", b"TabXX", 1))
            with self.assertRaises(W.WagoError):
                WT.transform(self.dir)
        finally:
            p.write_bytes(old)


class TestMergeAndNotices(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="wowf_wago_m_"))
        cls.db = make_wago_db(cls.dir)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def test_items_merge_preserves_questie(self):
        con = sqlite3.connect(self.db)
        r = con.execute("SELECT name_ko, quality, icon_file_id, item_level FROM items WHERE id=2589").fetchone()
        self.assertEqual(r, ("리넨 옷감", 1, 132889, 5))              # QuestieDB 한국어 이름 보존, 빈 칸만 채움
        self.assertEqual(con.execute("SELECT name_ko, quality FROM items WHERE id=1251").fetchone(), ("리넨 붕대", 1))
        self.assertEqual(con.execute("SELECT icon_file_id FROM items WHERE id=3825").fetchone()[0], 134800)
        src = con.execute("SELECT source, license FROM sources WHERE entity_kind='item' AND entity_id=2589").fetchone()
        self.assertIn("wago:ItemSparse@71346", src[0])
        self.assertIn("QuestieDB", src[0])
        meta = dict(con.execute("SELECT key, value FROM meta"))
        self.assertEqual(meta["wago_build"], "1.60.1.71346")
        self.assertIn("source_sha", meta)
        con.close()

    def test_notices(self):
        d = self.dir / "licenses"
        lic = (d / "Blizzard-WagoDB2.txt").read_text(encoding="utf-8")
        self.assertIn("Blizzard Entertainment 게임 데이터. wago.tools DB2 공개 내보내기(빌드 1.60.1.71346", lic)
        self.assertIn("오픈소스 라이선스를 주장하지 않으며 권리는 각 권리자에게 있다.", lic)
        self.assertIn("공개 DB2 CSV 내보내기에서 받아", lic)
        self.assertIn("데이터 팩(datapack/local.sqlite.xz)에 포함해 배포한다", lic)
        self.assertIn("재배포를 허락했는지는\n확인하지 못했다", lic)                       # 허락을 받았다고 쓰지 않는다
        self.assertIn("권리자가 요청하면 해당 내용을 뺀 새 버전을 낸다", lic)
        self.assertNotIn("개인 사용", lic)
        third = (d / "THIRD_PARTY.txt").read_text(encoding="utf-8")
        self.assertIn("wago.tools DB2 공개 CSV", third)
        self.assertIn("재배포를 허락했는지는 확인하지 못했다(미검증)", third)
        self.assertNotIn("개인 사용", third)
        self.assertIn("wago.tools DB2", (d / "CHANGES.txt").read_text(encoding="utf-8"))

    def test_questie_rebuild_reapplies_wago_offline(self):
        lock = self.dir / "SOURCES.lock.json"
        calls = []
        out = B.cmd_build(False, "sqlite", self.dir / "raw", self.db, self.dir / "licenses", lock, log=lambda *a: None,
                          fetch=TB.fake_fetch([]), wago_fetch=fake_wago(calls))
        self.assertEqual(calls, [])
        self.assertEqual(out["wago"]["fetch"]["requested"], 0)
        self.assertGreater(out["item_hotfix"]["reverted"], 0)                    # forever-db 단계 뒤 핫픽스 채우기를 다시 한다(같은 결과)
        self.assertEqual(out["item_hotfix"]["ignored_not_in_items"], 1)           # 99999
        con = sqlite3.connect(self.db)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM spells").fetchone()[0], 21)
        con.close()


# ---------------------------------------------------------------- 71346 머리말과 ItemSparse 핫픽스
SLA_COLS = ["AbilityVerb_lang", "AbilityAllVerb_lang", "ID", "SkillLine", "Spell", "MinSkillLineRank", "ClassMask",
            "SupercedesSpell", "AcquireMethod", "TrivialSkillLineRankHigh", "TrivialSkillLineRankLow", "Flags", "NumSkillUps",
            "UniqueBit", "TradeSkillCategoryID", "SkillupSkillLineID", "{pts0}", "{pts1}", "RaceMasks_0", "RaceMasks_1"]


class TestBuildHeaders(unittest.TestCase):
    """SkillLineAbility 의 열 16·17 은 71139 에서 Field_5_5_4_67090_014_0/1, 71346 에서 CharacterPoints_0/1 이다.
    변환은 두 열을 읽지 않으므로(REQ 에 없다) 별칭 표 없이 두 머리말이 모두 통과해야 한다."""

    def _sla(self, pts0, pts1):
        head = ",".join(c.format(pts0=pts0, pts1=pts1) for c in SLA_COLS)
        return (head + "\n,,1,6,116,1,128,0,0,0,0,0,1,0,0,0,0,0,-1,0\n").encode("utf-8")

    def test_skilllineability_renamed_columns_accepted(self):
        d = Path(tempfile.mkdtemp(prefix="wowf_wago_h_"))
        try:
            for names in (("CharacterPoints_0", "CharacterPoints_1"), ("Field_5_5_4_67090_014_0", "Field_5_5_4_67090_014_1")):
                p = W.cache_path(d, "SkillLineAbility", "enUS")
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(self._sla(*names))
                rows = W.read_csv(d, "SkillLineAbility", "enUS", WT.REQ["SkillLineAbility"])
                self.assertEqual((len(rows), rows[0]["Spell"], rows[0]["RaceMasks_0"]), (1, "116", "-1"), names)
            self.assertFalse([c for c in WT.REQ["SkillLineAbility"] if "Field_5_5_4" in c or "CharacterPoints" in c])
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_sample_uses_new_header_names(self):
        head = csv_bytes("SkillLineAbility", "enUS").split(b"\n", 1)[0].decode("utf-8")
        self.assertIn("CharacterPoints_0", head)             # 표본(→ 모든 변환 시험)이 71346 머리말을 쓴다
        self.assertNotIn("Field_5_5_4", head)


class TestHotfixFetch(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="wowf_wago_hf_"))

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_url_and_cache_name(self):
        self.assertEqual(W.url_for("ItemSparse", "enUS.hotfix"),
                         "https://wago.tools/db2/ItemSparse/csv?build=1.60.1.71346&useHotfixes=1")
        self.assertEqual(W.url_for("ItemSparse", "koKR.hotfix"),
                         "https://wago.tools/db2/ItemSparse/csv?build=1.60.1.71346&locale=koKR&useHotfixes=1")
        self.assertEqual(W.url_for("ItemSparse", "enUS"), "https://wago.tools/db2/ItemSparse/csv?build=1.60.1.71346")
        self.assertEqual(W.split_locale("enUS.hotfix"), ("enUS", "hotfix"))
        self.assertEqual(W.split_locale("koKR"), ("koKR", None))
        with self.assertRaises(W.WagoError):
            W.url_for("ItemSparse", "enUS.other")
        self.assertEqual(W.cache_path(self.dir, "ItemSparse", "enUS.hotfix").name, "ItemSparse.enUS.hotfix.csv")
        self.assertEqual(dict(W.WAGO_TABLES)["ItemSparse"], ("koKR", "enUS", "enUS.hotfix"))

    def test_hotfix_requested_once_and_locked(self):
        calls = []
        res = W.fetch_tables({"build": W.WAGO_BUILD}, self.dir, fetch=fake_wago(calls), log=lambda *a: None)
        hot = [u for u in calls if "useHotfixes" in u]
        self.assertEqual(hot, ["https://wago.tools/db2/ItemSparse/csv?build=1.60.1.71346&useHotfixes=1"])
        ent = {(f["table"], f["locale"]): f for f in res["lock"]["files"]}
        self.assertEqual(ent[("ItemSparse", "enUS.hotfix")]["url"], hot[0])
        self.assertNotEqual(ent[("ItemSparse", "enUS.hotfix")]["sha256"], ent[("ItemSparse", "enUS")]["sha256"])
        calls2 = []
        W.fetch_tables(res["lock"], self.dir, fetch=fake_wago(calls2), log=lambda *a: None)
        self.assertEqual(calls2, [])                                         # 캐시 재사용: 핫픽스 파일도 다시 받지 않는다

    def test_hotfix_lock_hash_mismatch_fails_loudly(self):
        res = W.fetch_tables({"build": W.WAGO_BUILD}, self.dir, fetch=fake_wago([]), log=lambda *a: None)
        lock = res["lock"]
        for f in lock["files"]:
            if f["locale"] == "enUS.hotfix":
                f["sha256"] = "0" * 64
        with self.assertRaises(W.WagoError) as cm:                          # 캐시가 있을 때
            W.fetch_tables(lock, self.dir, fetch=fake_wago([]), log=lambda *a: None)
        self.assertIn("ItemSparse.enUS.hotfix.csv", str(cm.exception))
        W.cache_path(self.dir, "ItemSparse", "enUS.hotfix").unlink()
        with self.assertRaises(W.WagoError):                                # 다시 받은 파일이 잠금과 다를 때
            W.fetch_tables(lock, self.dir, fetch=fake_wago([]), log=lambda *a: None)

    def test_offline_build_needs_hotfix_cache(self):
        """잠금에 핫픽스 파일이 있는데 캐시가 없으면 오프라인 wago 단계는 요청하지 않고 건너뛴다(기본 파일로 착각하지 않는다)."""
        res = W.fetch_tables({"build": W.WAGO_BUILD}, self.dir, fetch=fake_wago([]), log=lambda *a: None)
        W.cache_path(self.dir, "ItemSparse", "enUS.hotfix").unlink()
        out = B.apply_wago({"wago": res["lock"]}, self.dir, self.dir / "x.sqlite", network=False, log=lambda *a: None)
        self.assertIn("skipped", out)
        self.assertFalse((self.dir / "x.sqlite").exists())


def hot_row(i, name=None, **kw):
    """ItemSparse CSV 행 하나 → item_hotfix 가 만드는 dict(item_attrs + name_en). 열 대응은 변환 코드 그대로 쓴다."""
    r = {"ID": i, "Display_lang": name if name is not None else f"Hot {i}", "OverallQualityID": 3, "ItemLevel": 40,
         "RequiredLevel": 30, "RequiredSkill": 0, "RequiredSkillRank": 0, "ExpansionID": 0, "AllowableClass": -1,
         "SellPrice": 7, "BuyPrice": 35, "Bonding": 1, "Stackable": 1, "MaxCount": 0, "InventoryType": 5,
         "ContainerSlots": 0, "ItemDelay": 0, "DamageType": 0, "ItemSet": 0, "MinFactionID": 0, "MinReputation": 0,
         "RequiredPVPRank": 0}
    r.update(kw)
    d = WT.item_attrs(i, r)
    d["name_en"] = r["Display_lang"]
    return d


def items_db(rows):
    """rows: [{id, name_ko, name_en, quality, ...}] → items(+sources) 만 있는 메모리 DB."""
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE items(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, quality INTEGER, item_level INTEGER, "
                "required_level INTEGER, ko_source TEXT, " + ", ".join(f"{c} INTEGER" for c in WT.ITEM_NEW_COLS) + ")")
    con.execute("CREATE TABLE sources(entity_kind TEXT NOT NULL, entity_id INTEGER NOT NULL, source TEXT, sha TEXT, license TEXT, "
                "PRIMARY KEY(entity_kind, entity_id))")
    for r in rows:
        con.execute(f"INSERT INTO items({', '.join(r)}) VALUES({', '.join('?' * len(r))})", list(r.values()))
    return con


def dump(con):
    return (con.execute("SELECT * FROM items ORDER BY id").fetchall(),
            sorted(con.execute("SELECT * FROM value_fills").fetchall()),
            con.execute("SELECT * FROM sources ORDER BY entity_id").fetchall())


class TestItemHotfixFill(unittest.TestCase):
    POL = "item_fill_wago_hotfix"

    def db(self, rows):
        con = items_db(rows)
        self.addCleanup(con.close)
        return con

    def fill(self, con, rows, sha=""):
        return WT.fill_item_hotfix(con, rows, "71346", sha)

    def test_fills_only_empty_cells(self):
        con = self.db([
            {"id": 1, "name_ko": "한글", "ko_source": "x@1"},                                   # 전부 빈 칸(name_ko 는 따로)
            {"id": 2, "name_en": "Keep", "quality": 5, "item_level": 12, "sell_price": 123, "bonding": 9},   # 값이 있는 칸
            {"id": 3, "name_en": ""}])                                                          # 빈 문자열도 빈 칸
        st = self.fill(con, [hot_row(1), hot_row(2), hot_row(3)])
        c = lambda i, f: con.execute(f"SELECT {f} FROM items WHERE id=?", (i,)).fetchone()[0]    # noqa: E731
        self.assertEqual([c(1, f) for f in ("name_en", "quality", "item_level", "required_level", "sell_price", "buy_price",
                                            "bonding", "inventory_type")], ["Hot 1", 3, 40, 30, 7, 35, 1, 5])
        self.assertEqual((c(2, "name_en"), c(2, "quality"), c(2, "item_level"), c(2, "sell_price"), c(2, "bonding")),
                         ("Keep", 5, 12, 123, 9))                                               # 덮어쓰지 않는다
        self.assertEqual((c(2, "required_level"), c(2, "buy_price")), (30, 35))                  # 같은 행의 빈 칸은 채운다
        self.assertEqual(c(3, "name_en"), "Hot 3")
        self.assertIsNone(c(3, "name_ko"))                                                       # 빈 한국어 이름도 영어로 채우지 않는다
        self.assertEqual(st["differs"]["quality"], 1)                                            # 다른 값은 세기만 한다
        self.assertEqual(st["differs"]["sell_price"], 1)
        self.assertEqual((c(1, "name_ko"), c(1, "ko_source")), ("한글", "x@1"))                  # 한국어 칸은 건드리지 않는다

    def test_zero_is_a_value_like_the_base_step(self):
        con = self.db([{"id": 1}])
        self.fill(con, [hot_row(1, SellPrice=0, BuyPrice=0, Bonding=0, RequiredLevel=0, ItemSet=0, RequiredPVPRank=0)])
        r = con.execute("SELECT sell_price, buy_price, bonding, required_level, item_set_id, required_pvp_rank FROM items").fetchone()
        self.assertEqual(r, (0, 0, 0, 0, None, None))      # 0 은 값(item_attrs 규칙), 0 이 '없음'인 열은 NULL 그대로

    def test_value_fills_rows_and_sources_tag(self):
        con = self.db([{"id": 1, "name_en": "N"}, {"id": 2}, {"id": 3}])
        con.execute("INSERT INTO sources VALUES('item', 1, 'QuestieDB@x', 'abc', 'GPL')")
        con.execute("INSERT INTO sources VALUES('item', 3, 'QuestieDB@x + wago:ItemSparse@71346', 'abc', 'GPL | " + W.WAGO_LICENSE + "')")
        st = self.fill(con, [hot_row(1), hot_row(3, name="N3")], sha="f" * 16)
        rows = con.execute("SELECT table_name, row_id, field, value, source, policy_id, build_id FROM value_fills").fetchall()
        self.assertEqual(len(rows), sum(st["filled"].values()))
        self.assertEqual({r[5] for r in rows}, {self.POL})
        self.assertEqual({r[6] for r in rows}, {"71346"})
        self.assertEqual({r[4] for r in rows}, {"wago:ItemSparse+hotfix@71346 enUS"})
        self.assertEqual({r[0] for r in rows}, {"items"})
        for _, rid, f, v, *_ in rows:                                                          # 기록한 값이 칸의 값이다
            self.assertEqual(str(con.execute(f"SELECT {f} FROM items WHERE id=?", (rid,)).fetchone()[0]), v)
        self.assertNotIn("name_en", {r[2] for r in rows if r[1] == 1})                          # 있던 값은 기록하지 않는다
        self.assertEqual(st["items_touched"], 2)
        s1 = con.execute("SELECT source, license FROM sources WHERE entity_id=1").fetchone()
        self.assertEqual(s1[0], "QuestieDB@x + wago:ItemSparse+hotfix@71346")
        self.assertEqual(s1[1].count(W.WAGO_LICENSE), 1)
        s3 = con.execute("SELECT source, license FROM sources WHERE entity_id=3").fetchone()
        self.assertEqual(s3[0], "QuestieDB@x + wago:ItemSparse@71346 + wago:ItemSparse+hotfix@71346")
        self.assertEqual(s3[1].count(W.WAGO_LICENSE), 1)                                        # 이미 있는 고지를 되풀이하지 않는다
        self.assertEqual(con.execute("SELECT 1 FROM sources WHERE entity_id=2").fetchone(), None)   # 채운 칸이 없으면 sources 도 그대로

    def test_idempotent(self):
        con = self.db([{"id": 1}, {"id": 2, "quality": 5}, {"id": 3, "name_en": ""}])
        con.execute("INSERT INTO sources VALUES('item', 1, 'QuestieDB@x', 'abc', 'GPL')")
        rows = [hot_row(1), hot_row(2), hot_row(3)]
        st1 = self.fill(con, rows)
        first = dump(con)
        self.assertGreater(len(first[1]), 0)
        for _ in range(2):
            st = self.fill(con, rows)
            self.assertEqual(dump(con), first)                       # 칸, value_fills, sources 모두 같다
            self.assertEqual(st["filled"], st1["filled"])
        self.assertEqual(st1["reverted"], 0)
        self.assertEqual(st["reverted"], sum(st1["filled"].values()))

    def test_ids_not_in_items_are_ignored(self):
        con = self.db([{"id": 1}])
        st = self.fill(con, [hot_row(1), hot_row(404), hot_row(405)])
        self.assertEqual(st["ignored_not_in_items"], 2)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM items").fetchone()[0], 1)           # 새 행을 만들지 않는다
        self.assertEqual({r[0] for r in con.execute("SELECT row_id FROM value_fills")}, {1})
        self.assertEqual(con.execute("SELECT COUNT(*) FROM sources WHERE entity_id>1").fetchone()[0], 0)

    def test_rerun_follows_new_hotfix_value_but_keeps_foreign_edits(self):
        con = self.db([{"id": 1}, {"id": 2}])
        self.fill(con, [hot_row(1, SellPrice=7), hot_row(2, SellPrice=7)])
        con.execute("UPDATE items SET sell_price=99 WHERE id=2")                                # 이 단계 뒤에 다른 단계가 바꾼 칸
        self.fill(con, [hot_row(1, SellPrice=8), hot_row(2, SellPrice=8)])
        self.assertEqual(con.execute("SELECT sell_price FROM items ORDER BY id").fetchall(), [(8,), (99,)])
        self.assertEqual(con.execute("SELECT value FROM value_fills WHERE field='sell_price' ORDER BY row_id").fetchall(), [("8",)])

    def test_dev_names_do_not_fill_name_en(self):
        con = self.db([{"id": 1}, {"id": 2}])
        st = self.fill(con, [hot_row(1, name="Character Bank Tab Bag (DNT)"), hot_row(2, name="Plain Bag")])
        self.assertEqual(con.execute("SELECT name_en FROM items ORDER BY id").fetchall(), [(None,), ("Plain Bag",)])
        self.assertEqual(st["skipped_old_test_name"], 1)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM value_fills WHERE row_id=1 AND field='name_en'").fetchone()[0], 0)

    def test_policy_declared(self):
        import overrides as OV
        ids = {r["id"] for r in OV.load_policy()["rules"]}
        self.assertIn(WT.ITEM_HOTFIX_POLICY, ids)
        self.assertEqual(WT.ITEM_HOTFIX_POLICY, self.POL)


class TestItemHotfixPipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="wowf_wago_hp_"))
        cls.db = make_wago_db(cls.dir)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def test_transform_reads_hotfix_rows(self):
        raw = self.dir / "raw"
        rows = {r["id"]: r for r in WT.transform(raw)["tables"]["items_hotfix"]}
        self.assertEqual(sorted(rows), [2589, 3825, 99999])
        self.assertEqual(rows[3825], dict(WT.item_attrs(3825, {
            **{c: 0 for c in WT.ITEM_ATTR_COLS}, "OverallQualityID": 1, "ItemLevel": 99, "RequiredLevel": 77, "RequiredSkill": 0,
            "RequiredSkillRank": 0, "AllowableClass": -1, "SellPrice": 11, "BuyPrice": 55, "Bonding": 1, "Stackable": 5}),
            name_en="Elixir of Fortitude"))
        W.cache_path(raw, "ItemSparse", "enUS.hotfix").rename(self.dir / "hf.bak")             # 핫픽스가 없던 잠금: 빈 목록
        try:
            self.assertEqual(WT.transform(raw)["tables"]["items_hotfix"], [])
        finally:
            (self.dir / "hf.bak").rename(W.cache_path(raw, "ItemSparse", "enUS.hotfix"))

    def test_write_fills_hotfix_only_item(self):
        con = sqlite3.connect(self.db)
        r = con.execute("SELECT sell_price, buy_price, bonding, stackable, quality, item_level, required_level, name_ko "
                        "FROM items WHERE id=3825").fetchone()
        self.assertEqual(r[:4], (11, 55, 1, 5))                    # 핫픽스 전용 아이템의 빈 칸
        self.assertEqual(r[4], 1)                                  # 품질은 핫픽스가 채움(QuestieDB 에는 없음)
        self.assertEqual(r[5:7], (35, 25))                         # QuestieDB 값(템렙 35, 요구 레벨 25)은 핫픽스(99, 77)로 덮이지 않는다
        self.assertEqual(r[7], "하급 인내의 비약")                  # 한국어 이름은 그대로
        fills = {f: v for f, v in con.execute("SELECT field, value FROM value_fills WHERE policy_id='item_fill_wago_hotfix' "
                                              "AND row_id=3825")}
        self.assertEqual(fills["sell_price"], "11")
        self.assertNotIn("item_level", fills)
        self.assertIn("wago:ItemSparse+hotfix@71346", con.execute("SELECT source FROM sources WHERE entity_kind='item' AND "
                                                                  "entity_id=3825").fetchone()[0])
        self.assertEqual(con.execute("SELECT COUNT(*) FROM items WHERE id=99999").fetchone()[0], 0)   # 없는 id 는 만들지 않는다
        con.close()

    def test_second_build_pass_is_the_same(self):
        """build.apply_item_hotfix(forever-db 단계 뒤에 다시 한다)는 wago 단계가 한 채우기를 바꾸지 않는다."""
        lock = B.load_lock(self.dir / "SOURCES.lock.json")
        con = sqlite3.connect(self.db)
        before = sorted(con.execute("SELECT * FROM value_fills WHERE policy_id='item_fill_wago_hotfix'").fetchall())
        items_before = con.execute("SELECT * FROM items ORDER BY id").fetchall()
        con.close()
        out = B.apply_item_hotfix(lock, self.dir / "raw", self.db, log=lambda *a: None)
        self.assertEqual(out["reverted"], len(before))
        con = sqlite3.connect(self.db)
        self.assertEqual(sorted(con.execute("SELECT * FROM value_fills WHERE policy_id='item_fill_wago_hotfix'").fetchall()), before)
        self.assertEqual(con.execute("SELECT * FROM items ORDER BY id").fetchall(), items_before)
        con.close()
        W.cache_path(self.dir / "raw", "ItemSparse", "enUS.hotfix").rename(self.dir / "hf.bak")
        try:
            self.assertIn("skipped", B.apply_item_hotfix(lock, self.dir / "raw", self.db, log=lambda *a: None))
        finally:
            (self.dir / "hf.bak").rename(W.cache_path(self.dir / "raw", "ItemSparse", "enUS.hotfix"))


if __name__ == "__main__":
    unittest.main()
