"""계약 19.6: wago.tools DB2 CSV(포에버 1.60.1.71346) → SQLite 표. 네트워크를 쓰지 않는다(캐시만 읽음).

- 기대 열이 없으면 wago.read_csv 가 실패한다(값을 추측하지 않는다). 없는 값은 NULL.
- 걸러내기 규칙(OLD/TEST 이름, 비포에버 행)은 FILTER_RULES 와 docs/14-local-db.md 11절. 모두 `[미검증]`.
"""
from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path

import overrides as OV
import wago as W

SRC = f"wago.tools DB2@{W.WAGO_BUILD.rsplit('.', 1)[-1]}"   # "wago.tools DB2@71346"
BUILD_SHORT = W.WAGO_BUILD.rsplit(".", 1)[-1]

# 개발용/폐기 행: 영어 이름 기준(대소문자 구분). [미검증] 규칙.
OLD_TEST_RE = re.compile(r"\((?:OLD|TEST|NYI|DND|DNT|UNUSED|PH)\)|\[(?:DNT|DND|PH|UNUSED|NYI|TEST)\]"
                         r"|\bDeprecated\b|\bDEPRECATED\b|\bzzOLD|\bTEST\b|\bOLD\b|\bDND\b|\bDNT\b|^zz?[A-Z]")
FILTER_RULES = {
    "old_test_name": "영어 이름이 OLD/TEST/NYI/DND/DNT/UNUSED/Deprecated 표기이거나 zz 접두",
    "ability_no_spell_name": "SkillLineAbility 의 주문이 SpellName 에 없음",
    "item_negative_expansion": "ItemSparse.ExpansionID < 0 (클래식 잔존 추정)",
    "skill_line_test": "SkillLine 이름이 Test/DNT 표기(시험용 전문기술)",
}
# Forever 에서 플레이 가능한 종족: QuestieDB Forever raceKeys(고정 sha) 의 8종족 + Skyborne 95/96
FOREVER_PLAYABLE_RACES = {1, 2, 3, 4, 5, 6, 7, 8, 95, 96}
CLASS_LINE_CATEGORY = 7          # SkillLine.CategoryID: 직업 기술 계열
RACIAL_CATEGORY = 9              # 부가 기술/종족 특성(이름에 '종족 특성')
PROFESSION_LINES = {164, 165, 171, 197, 202, 333, 393, 182, 186, 185, 129, 356}
EFFECT_CREATE_ITEM, EFFECT_LEARN_SPELL, EFFECT_ENCHANT_ITEM = 24, 36, 53

# ItemSparse → items 추가 열(F1). (CSV 열, items 열). 0 은 "없음"이 아니라 값(판매가 0 = 팔 수 없음)이라 그대로 둔다.
ITEM_ATTRS = [("SellPrice", "sell_price"), ("BuyPrice", "buy_price"), ("Bonding", "bonding"),
              ("Stackable", "stackable"), ("MaxCount", "max_count"), ("InventoryType", "inventory_type"),
              ("ContainerSlots", "container_slots"), ("ItemDelay", "weapon_delay_ms"), ("DamageType", "damage_type"),
              ("ItemSet", "item_set_id"), ("MinFactionID", "min_faction_id"), ("MinReputation", "min_reputation"),
              ("RequiredPVPRank", "required_pvp_rank")]
ITEM_ATTR_COLS = [c for c, _ in ITEM_ATTRS]
# items 에 새로 붙는 열(정수). required_skill(_rank), allowable_class 는 ItemSparse 원 열을 그대로 옮긴다.
ITEM_NEW_COLS = [k for _, k in ITEM_ATTRS] + ["required_skill", "required_skill_rank", "allowable_class"]

# 테이블별 기대 열(없으면 실패)
REQ = {
    "SpellName": ["ID", "Name_lang"],
    "Spell": ["ID", "NameSubtext_lang", "Description_lang", "AuraDescription_lang"],
    "SpellMisc": ["SpellID", "SpellIconFileDataID", "ActiveIconFileDataID", "SchoolMask", "CastingTimeIndex",
                  "RangeIndex", "DifficultyID"],
    "SpellLevels": ["SpellID", "BaseLevel", "SpellLevel", "MaxLevel", "DifficultyID"],
    "SkillLine": ["ID", "DisplayName_lang", "CategoryID", "ParentSkillLineID", "SpellIconFileID"],
    "SkillLineAbility": ["ID", "SkillLine", "Spell", "MinSkillLineRank", "ClassMask", "SupercedesSpell",
                         "AcquireMethod", "TrivialSkillLineRankHigh", "TrivialSkillLineRankLow", "RaceMasks_0",
                         "RaceMasks_1"],
    "SkillRaceClassInfo": ["SkillID", "ClassMask", "RaceMasks_0", "RaceMasks_1", "MinLevel"],
    "Talent": ["ID", "TierID", "ColumnIndex", "TabID", "ClassID"] + [f"SpellRank_{i}" for i in range(9)]
              + [f"PrereqTalent_{i}" for i in range(3)] + [f"PrereqRank_{i}" for i in range(3)],
    "TalentTab": ["ID", "Name_lang", "ClassMask", "OrderIndex"],
    "ChrSpecialization": ["ID", "Name_lang", "ClassID"],
    "TraitNode": ["ID", "TraitTreeID", "PosX", "PosY", "Type"],
    "TraitDefinition": ["ID", "SpellID", "OverridesSpellID"],
    "TraitNodeEntry": ["ID", "TraitDefinitionID", "MaxRanks", "NodeEntryType"],
    "TraitNodeXTraitNodeEntry": ["TraitNodeID", "TraitNodeEntryID", "_Index"],
    "TraitEdge": ["ID", "LeftTraitNodeID", "RightTraitNodeID", "Type"],
    "TraitCond": ["ID", "CondType", "TraitTreeID", "TraitNodeGroupID", "SpentAmountRequired"],
    "TraitNodeGroupXTraitCond": ["TraitCondID", "TraitNodeGroupID"],
    "TraitNodeGroupXTraitNode": ["TraitNodeGroupID", "TraitNodeID"],
    "SkillLineXTraitTree": ["SkillLineID", "TraitTreeID"],
    "SpellReagents": ["SpellID"] + [f"Reagent_{i}" for i in range(8)] + [f"ReagentCount_{i}" for i in range(8)],
    "SpellEffect": ["SpellID", "Effect", "EffectItemType", "EffectBasePointsF", "EffectTriggerSpell",
                    "EffectMiscValue_0", "EffectIndex", "DifficultyID"],
    "ItemEffect": ["ID", "SpellID", "TriggerType"],
    "ItemXItemEffect": ["ItemEffectID", "ItemID"],
    "SpellItemEnchantment": ["ID", "Name_lang", "Effect_0", "Effect_1", "Effect_2", "EffectArg_0", "EffectArg_1",
                             "EffectArg_2", "EffectPointsMin_0", "EffectPointsMin_1", "EffectPointsMin_2",
                             "RequiredSkillID", "RequiredSkillRank", "MinLevel", "MaxLevel", "IconFileDataID"],
    "Achievement": ["ID", "Title_lang", "Description_lang", "Reward_lang", "Faction", "Category", "Points",
                    "IconFileID"],
    "Achievement_Category": ["ID", "Name_lang", "Parent"],
    "Faction": ["ID", "Name_lang", "Description_lang", "ReputationIndex", "ParentFactionID"],
    "FactionTemplate": ["ID", "Faction", "FactionGroup", "FriendGroup", "EnemyGroup"],
    "ChrRaces": ["ID", "ClientFileString", "Name_lang", "LoreDescription_lang", "FactionID", "PlayableRaceBit"],
    "ChrClasses": ["ID", "Name_lang", "Filename", "Description_lang", "IconFileDataID"],
    "LFGDungeons": ["ID", "Name_lang", "Description_lang", "TypeID", "Faction", "MapID", "ExpansionLevel",
                    "ContentTuningID"],
    "DungeonEncounter": ["ID", "Name_lang", "MapID", "OrderIndex"],
    "Map": ["ID", "MapName_lang", "InstanceType", "MaxPlayers", "AreaTableID"],
    "AreaTable": ["ID", "AreaName_lang", "ContinentID", "ParentAreaID", "ExplorationLevel", "FactionGroupMask", "Flags_0"],
    "UiMap": ["ID", "Name_lang", "ParentUiMapID", "Type"],
    "UiMapAssignment": ["UiMapID", "MapID", "Region_0", "Region_1", "Region_3", "Region_4"],   # openmap.py 가 캐시로 읽음
    "ItemSparse": ["ID", "Display_lang", "Description_lang", "OverallQualityID", "ItemLevel", "RequiredLevel",
                   "RequiredSkill", "RequiredSkillRank", "ExpansionID", "AllowableClass"] + ITEM_ATTR_COLS,
    "Item": ["ID", "IconFileDataID", "ClassID", "SubclassID", "InventoryType"],
    "ContentTuning": ["ID", "MinLevelSquish", "MaxLevelSquish"],
    "MapDifficulty": ["ID", "MapID", "DifficultyID", "ContentTuningID", "Message_lang"],
    "ItemExtendedCost": ["ID"],
    "TaxiNodes": ["ID", "Name_lang", "ContinentID", "Pos_0", "Pos_1", "MountCreatureID_0", "MountCreatureID_1"],
    "TaxiPath": ["ID", "FromTaxiNode", "ToTaxiNode", "Cost"],
    "Creature": ["ID", "Name_lang"],
    "GameObjects": ["ID", "Name_lang"],
    "ItemSet": ["ID", "Name_lang", "RequiredSkill", "RequiredSkillRank"] + [f"ItemID_{i}" for i in range(17)],
    "ItemSetSpell": ["ID", "SpellID", "Threshold", "ItemSetID"],                     # item_set_spells 표의 원천
}


_i, _f, _s = W.to_int, W.to_float, W.nonblank

ITEM_EFFECT_TRIGGERS = (0, 1, 2)     # [관찰] 0 사용, 1 착용, 2 확률 발동. 6(주문 배우기) 등은 효과 문구가 아니라 뺀다


def race_mask64(lo, hi) -> int:
    """RaceMasks_0/1(부호 있는 32비트 두 개) → 64비트 마스크. -1(모든 종족)과 0 은 0(제한 없음)으로."""
    a, b = _i(lo) or 0, _i(hi) or 0
    if a == -1 and b in (0, -1):
        return 0
    m = (a & 0xFFFFFFFF) | ((b & 0xFFFFFFFF) << 32)
    return m - (1 << 64) if m >= (1 << 63) else m       # SQLite INTEGER(부호 있는 64비트)에 맞춤. 비트 검사는 그대로 동작


def _nz(v):
    """0 이나 빈 값은 NULL(DB2 의 '없음')."""
    x = _i(v)
    return x if x else None


class Loader:
    def __init__(self, raw_dir: Path, build: str = W.WAGO_BUILD):
        self.raw_dir, self.build = Path(raw_dir), build
        self._cache: dict = {}

    def rows(self, table: str, locale: str = "enUS") -> list[dict]:
        key = (table, locale)
        if key not in self._cache:
            self._cache[key] = W.read_csv(self.raw_dir, table, locale, REQ[table], self.build)
        return self._cache[key]

    def by_id(self, table: str, locale: str = "enUS", key: str = "ID") -> dict[int, dict]:
        return {_i(r[key]): r for r in self.rows(table, locale) if _i(r[key]) is not None}

    def names(self, table: str, col: str) -> tuple[dict[int, str], dict[int, str]]:
        ko = {k: _s(r[col]) for k, r in self.by_id(table, "koKR").items()}
        en = {k: _s(r[col]) for k, r in self.by_id(table, "enUS").items()}
        return ko, en


def item_attrs(item_id: int, r: dict) -> dict:
    """ItemSparse 한 행 → items 추가 열(ITEM_NEW_COLS) + 품질·템렙·요구 레벨(빈 칸 보정용)."""
    d = {k: _i(r.get(c)) for c, k in ITEM_ATTRS}
    d["damage_type"] = d["damage_type"] if d["weapon_delay_ms"] else None     # 무기가 아니면 피해 유형은 의미 없음
    d["weapon_delay_ms"] = d["weapon_delay_ms"] or None
    d["item_set_id"] = d["item_set_id"] or None
    d["required_skill"] = _nz(r.get("RequiredSkill"))
    d["required_skill_rank"] = _nz(r.get("RequiredSkillRank"))
    d["min_faction_id"] = _nz(r.get("MinFactionID"))                          # 평판 요구(판매처 구매 조건 등)
    d["min_reputation"] = d["min_reputation"] if d["min_faction_id"] else None # 평판 단계 0(증오)~7(확고한 동맹)
    d["required_pvp_rank"] = _nz(r.get("RequiredPVPRank"))                    # 명예 계급 요구
    ac = _i(r.get("AllowableClass"))
    d["allowable_class"] = ac if ac and ac != -1 else None                      # -1/0 = 모든 직업
    d.update(id=item_id, quality=_i(r.get("OverallQualityID")), item_level=_i(r.get("ItemLevel")),
             required_level=_i(r.get("RequiredLevel")))
    return d


def _ko_or_null(ko: str | None, en: str | None) -> str | None:
    """koKR 내보내기가 영어를 그대로 준 경우(번역 없음)는 한국어 이름이 아니다 → NULL."""
    if ko is None or (en is not None and ko == en and not re.search(r"[가-힣]", ko)):
        return None
    return ko


PVP_ITEM_RANK_OFFSET = 4      # ItemSparse.RequiredPVPRank = 계급 + 4 [관찰: Grand Marshal's 장비 18, Private's 5, Sergeant's 7]
_PVP_EN = re.compile(r"^Reach the rank of (.+?) in the Player vs\. Player Honor System\.?$")
_PVP_KO = re.compile(r"명예 시스템에서 (.+?) 등급")
_PVP_TITLE = re.compile(r"^(?:Hidden: )?Rank (\d+)$")


def pvp_ranks(ach_en: dict, ach_ko: dict) -> list[dict]:
    """명예 계급 1~14 의 진영별 이름(영어·한국어). 원천은 클라이언트 업적 'Rank N'/'Hidden: Rank N' 의 설명 문장
    ('Reach the rank of 얼라이언스 or 호드 in ...'). 영어 이름이 하나면 두 진영이 같다.
    한국어 문장에 이름이 하나뿐이면(3·10·11계급) 어느 진영 이름인지 문장만으로는 알 수 없어 두 진영 모두 비워 두고(ko_single_name),
    pvp_rank_ko_from_items 가 계급 아이템 이름으로 확인되는 쪽만 채운다."""
    out: dict = {}
    for k, r in sorted(ach_en.items()):
        m, d = _PVP_TITLE.match(_s(r.get("Title_lang")) or ""), _PVP_EN.match(_s(r.get("Description_lang")) or "")
        if not m or not d:
            continue
        rank = int(m.group(1))
        if rank in out:
            continue
        en = [x.strip() for x in d.group(1).split(" or ")]
        mk = _PVP_KO.search(_s(ach_ko.get(k, {}).get("Description_lang")) or "")
        ko = [x.strip() for x in mk.group(1).split(" 또는 ")] if mk else []
        two = len(ko) >= 2
        out[rank] = {"rank": rank, "item_rank_value": rank + PVP_ITEM_RANK_OFFSET,
                     "alliance_en": en[0], "horde_en": en[-1],
                     "alliance_ko": ko[0] if two else None, "horde_ko": ko[-1] if two else None,
                     "alliance_ko_basis": "achievement" if two else None, "horde_ko_basis": "achievement" if two else None,
                     "ko_single_name": ko[0] if len(ko) == 1 else None, "achievement_id": k}
    return [out[r] for r in sorted(out)]


def pvp_rank_ko_from_items(con) -> dict:
    """한국어 업적 문장에 이름이 하나뿐인 계급: 그 계급이 있어야 사는 아이템(required_pvp_rank)의 한국어 이름 앞부분('<계급>의 …')으로
    진영별 이름을 정한다. 진영은 영어 이름이 진영별로 다르면 그 영어 접두('<영어 계급>'s …')로, 같으면 판매 NPC 진영(QuestieDB 판매 NPC 가
    모두 한 진영)으로 가른다. 근거가 없는 쪽은 비워 둔다. 반환: 채운 칸 수."""
    if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='items'").fetchone():
        return {}
    cols = {c[1] for c in con.execute("PRAGMA table_info(items)")}
    if not {"required_pvp_rank", "vendors"} <= cols:
        return {}
    side_of = {}
    if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='npcs'").fetchone():
        side_of = {r[0]: r[1] for r in con.execute("SELECT id, friendly_to FROM npcs")}
    filled = 0
    for rk in con.execute("SELECT rank, item_rank_value, alliance_en, horde_en FROM pvp_ranks WHERE ko_single_name IS NOT NULL").fetchall():
        rank, val, a_en, h_en = rk
        votes = {"alliance": {}, "horde": {}}
        for iid, en, ko, vend in con.execute("SELECT id, name_en, name_ko, vendors FROM items WHERE required_pvp_rank=? AND "
                                             "name_ko LIKE '%의 %' ORDER BY id", (val,)):
            pre = ko.split("의 ", 1)[0].strip()
            name = (en or "").replace("-", " ")          # 업적 'Lieutenant-Commander' 대 아이템 'Lieutenant Commander's'
            sides = []
            if a_en != h_en:
                sides = [s for s, e in (("alliance", a_en), ("horde", h_en)) if name.startswith(e.replace("-", " ") + "'s ")]
            elif name.startswith(a_en.replace("-", " ") + "'s "):
                f = {side_of.get(n) for n in json.loads(vend or "[]") if isinstance(n, int)}
                f -= {None, "AH"}                         # 양 진영 상인은 근거가 아니다
                if f == {"A"}:
                    sides = ["alliance"]
                elif f == {"H"}:
                    sides = ["horde"]
            for s_ in sides:
                votes[s_].setdefault(pre, []).append(iid)
        for s_ in ("alliance", "horde"):
            if len(votes[s_]) != 1:
                continue                                  # 근거가 없거나 갈리면 비워 둔다
            pre, ids = next(iter(votes[s_].items()))
            basis = f"items:{','.join(map(str, ids[:3]))}" + ("(판매 NPC 진영)" if a_en == h_en else "(영어 계급 접두)")
            con.execute(f"UPDATE pvp_ranks SET {s_}_ko=?, {s_}_ko_basis=? WHERE rank=?", (pre, basis, rank))
            filled += 1
    return {"filled_from_items": filled}


CLIENT_NAME_TABLES = (("npcs", "Creature"), ("objects", "GameObjects"))
KO_CLIENT_POLICY = "ko_fill_client_db2"
_HANGUL = re.compile("[가-힣]")


def client_names(L) -> dict:
    """클라이언트 DB2 의 이름(영어, 한국어). 캐시가 없으면(예전 잠금) 빈 dict."""
    out = {}
    for table, db2 in CLIENT_NAME_TABLES:
        try:
            en, ko = L.by_id(db2), L.by_id(db2, "koKR")
        except W.WagoError:
            continue
        out[table] = [(k, _s(r.get("Name_lang")), _s(ko.get(k, {}).get("Name_lang"))) for k, r in en.items()]
    return out


def _norm_en(v) -> str:
    return " ".join((v or "").split()).casefold()


def fill_client_names(con, names: dict, tag: str, build_id=None) -> dict:
    """빈 한국어 이름(또는 forever-db 로 채운 이름)을 같은 id 의 클라이언트 DB2 koKR 이름으로 채운다.
    영어 이름이 우리 name_en 과 같을 때만(포에버에서 바뀐 NPC 에 클래식 이름이 섞이지 않게). 다시 돌리면 이 단계가 채운 값을 비우고
    다시 판단한다. 기록: ko_source=<tag>, value_fills(policy ko_fill_client_db2)."""
    con.execute("CREATE TABLE IF NOT EXISTS value_fills(table_name TEXT NOT NULL, row_id INTEGER NOT NULL, field TEXT NOT NULL, "
                "value TEXT, source TEXT, policy_id TEXT, build_id TEXT)")
    con.execute("DELETE FROM value_fills WHERE policy_id=?", (KO_CLIENT_POLICY,))
    stats = {}
    for table, db2 in CLIENT_NAME_TABLES:
        if table not in names or not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
            continue
        cols = {c[1] for c in con.execute(f"PRAGMA table_info({table})")}
        if "ko_source" not in cols:
            con.execute(f"ALTER TABLE {table} ADD COLUMN ko_source TEXT")
        con.execute(f"UPDATE {table} SET name_ko=NULL, ko_source=NULL WHERE ko_source LIKE 'wago:%'")
        ours = {r[0]: (r[1], r[2], r[3]) for r in con.execute(f"SELECT id, name_en, name_ko, ko_source FROM {table}")}
        fill, en_diff, over = [], 0, 0
        for k, en, ko in names[table]:
            if k not in ours or not ko or not _HANGUL.search(ko):
                continue
            our_en, our_ko, src = ours[k]
            if our_ko is not None and not (src or "").startswith("foreverdb@"):
                continue                                  # 이미 있는 값(QuestieDB l10n 등)은 건드리지 않는다
            if _norm_en(en) != _norm_en(our_en):
                en_diff += 1                              # 영어가 다르면(포에버에서 바뀐 NPC 등) 쓰지 않는다
                continue
            over += our_ko is not None
            fill.append((k, ko.strip()))
        src_tag = f"{tag.split('@')[0]}:{db2}@{tag.split('@')[1]}" if "@" in tag else f"{tag}:{db2}"
        con.executemany(f"UPDATE {table} SET name_ko=?, ko_source=? WHERE id=?", [(v, src_tag, k) for k, v in fill])
        con.executemany("INSERT INTO value_fills VALUES(?,?,?,?,?,?,?)",
                        [(table, k, "name_ko", v, src_tag + " koKR", KO_CLIENT_POLICY, build_id) for k, v in fill])
        if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='names_ko'").fetchone():
            kind = {"npcs": "npc", "objects": "object"}[table]
            con.executemany("UPDATE names_ko SET name_ko=? WHERE kind=? AND id=?", [(v, kind, k) for k, v in fill])
        stats[table] = {"filled": len(fill), "replaced_foreverdb": over, "skipped_en_differs": en_diff}
    return stats


# ---------------------------------------------------------------- ItemSparse 핫픽스 채우기
# 핫픽스 내보내기(`ItemSparse.enUS.hotfix.csv`, `&useHotfixes=1`)는 기본 내보내기의 모든 행에 기본 내보내기에 없는 핫픽스 전용 아이템을 더한 표다.
# 핫픽스 전용 아이템은 기본 단계(items_attrs)가 건드리지 않으므로 빈 칸이다. 빈 칸(NULL 이나 빈 문자열)만 채우고 값이 있는 칸은 덮어쓰지 않는다.
# 열 대응은 기본 단계와 같다(item_attrs). 0 도 값이다(판매가 0 = 팔 수 없음). 한국어 이름(name_ko, ko_source)은 건드리지 않는다.
ITEM_HOTFIX_POLICY = "item_fill_wago_hotfix"
HOTFIX_LOCALE = f"enUS.{W.HOTFIX_VARIANT}"
ITEM_HOTFIX_FIELDS = ITEM_NEW_COLS + ["quality", "item_level", "required_level", "name_en"]
FILLS_SCHEMA = ("CREATE TABLE IF NOT EXISTS value_fills(table_name TEXT NOT NULL, row_id INTEGER NOT NULL, field TEXT NOT NULL, "
                "value TEXT, source TEXT, policy_id TEXT, build_id TEXT)")


def item_hotfix(L) -> list[dict]:
    """ItemSparse 핫픽스 내보내기의 모든 행 → item_attrs + name_en. 캐시 파일이 없으면(핫픽스가 없던 잠금) 빈 목록, 열이 없으면 실패."""
    if not W.cache_path(L.raw_dir, "ItemSparse", HOTFIX_LOCALE, L.build).is_file():
        return []
    out = []
    for r in L.rows("ItemSparse", HOTFIX_LOCALE):
        k = _i(r["ID"])
        if k is not None:
            d = item_attrs(k, r)
            d["name_en"] = _s(r.get("Display_lang"))
            out.append(d)
    return out


def _empty(v) -> bool:
    return v is None or v == ""


def _revert_item_hotfix(con) -> int:
    """앞서 이 단계가 채운 칸(value_fills 의 이 정책 줄) 중 지금도 그 값인 칸을 비운다. 다른 단계가 그 뒤에 바꾼 칸은 건드리지 않는다.
    출처 문자열(sources)의 핫픽스 표시는 되돌리지 않는다(채우기가 같은 표시를 다시 붙이지 않으므로 순서가 유지된다)."""
    n = 0
    for iid, field, val in con.execute("SELECT row_id, field, value FROM value_fills WHERE policy_id=? AND table_name='items'",
                                       (ITEM_HOTFIX_POLICY,)).fetchall():
        if field in ITEM_HOTFIX_FIELDS:
            n += con.execute(f"UPDATE items SET {field}=NULL WHERE id=? AND CAST({field} AS TEXT)=?", (iid, val)).rowcount
    con.execute("DELETE FROM value_fills WHERE policy_id=?", (ITEM_HOTFIX_POLICY,))
    return n


def fill_item_hotfix(con, rows: list[dict], build_short: str, sha16: str = "") -> dict:
    """items 의 빈 칸을 핫픽스 행 값으로 채운다. rows: item_hotfix() 결과.
    - 채운 칸마다 value_fills(policy_id=item_fill_wago_hotfix, build_id=빌드 번호)에 남기고, 그 아이템의 sources 에 `wago:ItemSparse+hotfix@<빌드>` 를 붙인다.
    - 값이 있는 칸은 덮어쓰지 않는다. 다른 값이면 differs 로만 센다(예: 기본 내보내기와 요구 레벨이 다른 105건).
    - items 에 없는 id 는 새 행을 만들지 않고 ignored 로 센다. name_en 이 개발용 이름(OLD/TEST 규칙)이면 채우지 않는다.
    - 다시 돌리면 앞서 채운 칸을 비우고 다시 채우므로 결과가 같다(순서: 기본 ItemSparse 단계 다음, items 에서 파생하는 단계 앞)."""
    con.execute(FILLS_SCHEMA)
    reverted = _revert_item_hotfix(con)
    cols = {c[1] for c in con.execute("PRAGMA table_info(items)")}
    fields = [f for f in ITEM_HOTFIX_FIELDS if f in cols]
    cur = {r[0]: dict(zip(fields, r[1:])) for r in con.execute(f"SELECT id, {', '.join(fields)} FROM items")}
    st = {"hotfix_rows": len(rows), "ignored_not_in_items": 0, "skipped_old_test_name": 0, "reverted": reverted,
          "filled": {f: 0 for f in fields}, "differs": {f: 0 for f in fields}}
    fills, done = [], set()
    for r in rows:
        have = cur.get(r["id"])
        if have is None:
            st["ignored_not_in_items"] += 1
            continue
        for f in fields:
            v = r.get(f)
            if _empty(v) or (r["id"], f) in done:
                continue
            if not _empty(have[f]):
                st["differs"][f] += have[f] != v
            elif f == "name_en" and OLD_TEST_RE.search(v):
                st["skipped_old_test_name"] += 1
            else:
                fills.append((r["id"], f, v))
                done.add((r["id"], f))
    tag = f"wago:ItemSparse+hotfix@{build_short}"
    for iid, f, v in fills:
        con.execute(f"UPDATE items SET {f}=? WHERE id=?", (v, iid))
        st["filled"][f] += 1
    con.executemany("INSERT INTO value_fills VALUES('items',?,?,?,?,?,?)",
                    [(iid, f, str(v), f"{tag} enUS", ITEM_HOTFIX_POLICY, build_short) for iid, f, v in fills])
    for iid in sorted({i for i, _, _ in fills}):
        s = con.execute("SELECT source, license FROM sources WHERE entity_kind='item' AND entity_id=?", (iid,)).fetchone()
        if s is None:
            con.execute("INSERT INTO sources VALUES('item',?,?,?,?)", (iid, tag, sha16, W.WAGO_LICENSE))
        elif tag not in (s[0] or ""):
            lic = s[1] or ""
            con.execute("UPDATE sources SET source=?, license=? WHERE entity_kind='item' AND entity_id=?",
                        (f"{s[0]} + {tag}" if s[0] else tag, lic if W.WAGO_LICENSE in lic else f"{lic} | {W.WAGO_LICENSE}" if lic else W.WAGO_LICENSE, iid))
    st["items_touched"] = len({i for i, _, _ in fills})
    return st


def item_sets(L) -> tuple[list, list]:
    """ItemSet(구성품 ID 최대 17개, 한/영 이름) + ItemSetSpell(필요 개수 Threshold → 효과 주문). 캐시가 없으면(예전 잠금) 빈 목록."""
    try:
        en, ko, sp = L.by_id("ItemSet"), L.by_id("ItemSet", "koKR"), L.by_id("ItemSetSpell")
    except W.WagoError:
        return [], []
    sets = []
    for k, r in sorted(en.items()):
        items = [i for i in (_i(r.get(f"ItemID_{n}")) for n in range(17)) if i]
        sets.append({"id": k, "name_ko": _ko_or_null(_s(ko.get(k, {}).get("Name_lang")), _s(r.get("Name_lang"))),
                     "name_en": _s(r.get("Name_lang")), "items": json.dumps(items), "required_skill": _nz(r.get("RequiredSkill")),
                     "required_skill_rank": _nz(r.get("RequiredSkillRank"))})
    spells = [{"set_id": _i(r["ItemSetID"]), "spell_id": _i(r["SpellID"]), "threshold": _i(r["Threshold"])}
              for _, r in sorted(sp.items()) if _i(r.get("ItemSetID")) and _i(r.get("SpellID"))]
    return sets, spells


def transform(raw_dir: Path, build: str = W.WAGO_BUILD) -> dict:
    L = Loader(raw_dir, build)
    rep = {"filtered": {k: 0 for k in FILTER_RULES}, "rows": {}, "ko": {}}
    out: dict[str, list[dict]] = {}

    def old(en):
        return bool(en and OLD_TEST_RE.search(en))

    # ---- 주문
    sn_ko, sn_en = L.names("SpellName", "Name_lang")
    sp = L.by_id("Spell", "koKR")
    misc = {}
    for r in L.rows("SpellMisc"):
        if _i(r["DifficultyID"]) in (0, None):
            misc.setdefault(_i(r["SpellID"]), r)
    lv = {}
    for r in L.rows("SpellLevels"):
        if _i(r["DifficultyID"]) in (0, None):
            lv.setdefault(_i(r["SpellID"]), r)
    spells, dropped_spells = [], set()
    for sid, en in sn_en.items():
        if old(en):
            rep["filtered"]["old_test_name"] += 1
            dropped_spells.add(sid)
            continue
        s, m, l_ = sp.get(sid, {}), misc.get(sid, {}), lv.get(sid, {})
        spells.append({"id": sid, "name_ko": _ko_or_null(sn_ko.get(sid), en), "name_en": en,
                       "rank_ko": _s(s.get("NameSubtext_lang")), "description_ko": _s(s.get("Description_lang")),
                       "aura_description_ko": _s(s.get("AuraDescription_lang")),
                       "icon_file_id": _nz(m.get("SpellIconFileDataID")),
                       "active_icon_file_id": _nz(m.get("ActiveIconFileDataID")),
                       "school_mask": _i(m.get("SchoolMask")), "cast_time_index": _i(m.get("CastingTimeIndex")),
                       "range_index": _i(m.get("RangeIndex")), "base_level": _i(l_.get("BaseLevel")),
                       "spell_level": _i(l_.get("SpellLevel")), "max_level": _i(l_.get("MaxLevel"))})
    out["spells"] = spells
    spell_ok = {s["id"]: s for s in spells}

    # ---- 기술 계열과 직업/종족 마스크
    sl_ko, sl_en = L.names("SkillLine", "DisplayName_lang")
    sl = L.by_id("SkillLine")
    srci: dict[int, dict] = {}
    for r in L.rows("SkillRaceClassInfo"):
        k = _i(r["SkillID"])
        d = srci.setdefault(k, {"class_mask": 0, "race_mask": 0, "min_level": None})
        d["class_mask"] |= _i(r["ClassMask"]) or 0
        d["race_mask"] |= race_mask64(r["RaceMasks_0"], r["RaceMasks_1"])
        ml = _i(r["MinLevel"])
        if ml:
            d["min_level"] = ml if d["min_level"] is None else min(d["min_level"], ml)
    skill_lines, test_lines = [], set()
    for k, r in sl.items():
        en = sl_en.get(k)
        if en and re.search(r"\bTest\b|\[DNT\]|\(DND\)|\bDND\b", en):
            rep["filtered"]["skill_line_test"] += 1
            test_lines.add(k)
            continue
        info = srci.get(k, {})
        skill_lines.append({"id": k, "name_ko": _ko_or_null(sl_ko.get(k), en), "name_en": en,
                            "category": _i(r["CategoryID"]), "parent_id": _nz(r["ParentSkillLineID"]),
                            "icon_file_id": _nz(r["SpellIconFileID"]), "class_mask": info.get("class_mask") or None,
                            "race_mask": info.get("race_mask") or None, "min_level": info.get("min_level")})
    out["skill_lines"] = skill_lines
    line = {s["id"]: s for s in skill_lines}

    # ---- 직업/종족 기술(abilities)과 제작법(recipes)
    talent_spells = {_i(r[f"SpellRank_{i}"]) for r in L.rows("Talent") for i in range(9) if _i(r[f"SpellRank_{i}"])}
    abilities, recipe_sla = [], []
    for r in L.rows("SkillLineAbility"):
        sid, lk = _i(r["Spell"]), _i(r["SkillLine"])
        if lk in test_lines:
            continue
        if sid in dropped_spells:
            rep["filtered"]["old_test_name"] += 1
            continue
        if sid not in spell_ok:
            rep["filtered"]["ability_no_spell_name"] += 1
            continue
        li = line.get(lk, {})
        if lk in PROFESSION_LINES or li.get("category") == 11:
            recipe_sla.append(r)
            continue
        if li.get("category") not in (CLASS_LINE_CATEGORY, RACIAL_CATEGORY):
            continue                                                # 무기 숙련, 언어, 탈것 등은 제외
        s = spell_ok[sid]
        cm = _i(r["ClassMask"]) or 0
        rm = race_mask64(r["RaceMasks_0"], r["RaceMasks_1"])
        abilities.append({"id": _i(r["ID"]), "spell_id": sid, "name_ko": s["name_ko"], "name_en": s["name_en"],
                          "rank_ko": s["rank_ko"], "learn_level": s["base_level"], "skill_line": lk,
                          "skill_line_ko": li.get("name_ko"), "skill_line_en": li.get("name_en"),
                          "category": li.get("category"),
                          "class_mask": cm or li.get("class_mask") or None,
                          "race_mask": rm or li.get("race_mask") or None,
                          "acquire_method": _i(r["AcquireMethod"]), "supersedes_spell": _nz(r["SupercedesSpell"]),
                          "icon_file_id": s["icon_file_id"], "is_talent": 1 if sid in talent_spells else 0})
    out["abilities"] = abilities

    # ---- 제작법
    eff_by_spell: dict[int, list[dict]] = {}
    for r in L.rows("SpellEffect"):
        if _i(r["DifficultyID"]) in (0, None):
            eff_by_spell.setdefault(_i(r["SpellID"]), []).append(r)
    reag = {}
    for r in L.rows("SpellReagents"):
        pairs = [[_i(r[f"Reagent_{i}"]), _i(r[f"ReagentCount_{i}"])] for i in range(8) if _i(r[f"Reagent_{i}"])]
        reag[_i(r["SpellID"])] = pairs
    ie = L.by_id("ItemEffect")
    learned_by: dict[int, list[int]] = {}           # 레시피 주문 → 그것을 가르치는 아이템(도안)
    item_teach: dict[int, list[int]] = {}
    for r in L.rows("ItemXItemEffect"):
        e = ie.get(_i(r["ItemEffectID"]))
        if e and _i(e["SpellID"]):
            item_teach.setdefault(_i(e["SpellID"]), []).append(_i(r["ItemID"]))
    for learn_spell, items in item_teach.items():
        for ef in eff_by_spell.get(learn_spell, []):
            if _i(ef["Effect"]) == EFFECT_LEARN_SPELL and _i(ef["EffectTriggerSpell"]):
                learned_by.setdefault(_i(ef["EffectTriggerSpell"]), []).extend(items)
        learned_by.setdefault(learn_spell, []).extend(items)        # 아이템이 직접 그 주문을 쓰는 경우
    isp_en = L.by_id("ItemSparse", "enUS")
    recipes = []
    for r in recipe_sla:
        sid, lk = _i(r["Spell"]), _i(r["SkillLine"])
        s, li = spell_ok[sid], line.get(lk, {})
        prod = next((ef for ef in eff_by_spell.get(sid, []) if _i(ef["Effect"]) == EFFECT_CREATE_ITEM
                     and _i(ef["EffectItemType"])), None)
        teach = sorted(set(learned_by.get(sid, [])))
        req_rank = sorted({_i(isp_en[i]["RequiredSkillRank"]) for i in teach if i in isp_en
                           and _i(isp_en[i]["RequiredSkillRank"])})
        recipes.append({"spell_id": sid, "name_ko": s["name_ko"], "name_en": s["name_en"], "skill_line": lk,
                        "profession_ko": li.get("name_ko"), "profession_en": li.get("name_en"),
                        "min_skill_line_rank": _i(r["MinSkillLineRank"]),     # 습득 요구치가 아님(주의)
                        "trivial_low": _i(r["TrivialSkillLineRankLow"]), "trivial_high": _i(r["TrivialSkillLineRankHigh"]),
                        "acquire_method": _i(r["AcquireMethod"]),
                        "product_item_id": _i(prod["EffectItemType"]) if prod else None,
                        "product_count": _f(prod["EffectBasePointsF"]) if prod else None,
                        "reagents": json.dumps(reag.get(sid, [])), "taught_by_items": json.dumps(teach),
                        "learn_skill_rank": req_rank[0] if req_rank else None})
    out["recipes"] = recipes

    # ---- 특성(Talent/TalentTab 과 Trait 계열 원본)
    tt_ko, tt_en = L.names("TalentTab", "Name_lang")
    tabs = []
    for k, r in L.by_id("TalentTab").items():
        tabs.append({"id": k, "name_ko": _ko_or_null(tt_ko.get(k), tt_en.get(k)), "name_en": tt_en.get(k),
                     "class_mask": _i(r["ClassMask"]), "order_index": _i(r["OrderIndex"])})
    out["talent_tabs"] = tabs
    tabm = {t["id"]: t for t in tabs}
    talents = []
    for r in L.rows("Talent"):
        ranks = [_i(r[f"SpellRank_{i}"]) for i in range(9) if _i(r[f"SpellRank_{i}"])]
        pre = [[_i(r[f"PrereqTalent_{i}"]), _i(r[f"PrereqRank_{i}"])] for i in range(3) if _i(r[f"PrereqTalent_{i}"])]
        first = spell_ok.get(ranks[0]) if ranks else None
        tab = tabm.get(_i(r["TabID"]), {})
        talents.append({"id": _i(r["ID"]), "tab_id": _i(r["TabID"]), "tab_ko": tab.get("name_ko"),
                        "tab_en": tab.get("name_en"), "class_mask": tab.get("class_mask"),
                        "tier": _i(r["TierID"]), "column_index": _i(r["ColumnIndex"]),
                        "ranks": json.dumps(ranks), "max_rank": len(ranks), "prereqs": json.dumps(pre),
                        "name_ko": first and first["name_ko"], "name_en": first and first["name_en"],
                        "icon_file_id": first and first["icon_file_id"]})
    out["talents"] = talents
    raw_traits = []
    for t in ("TraitNode", "TraitDefinition"):
        for r in L.rows(t):
            raw_traits.append({"source_table": t, "id": _i(r["ID"]), "raw": json.dumps(r, ensure_ascii=False)})
    for r in L.rows("ChrSpecialization", "koKR"):
        raw_traits.append({"source_table": "ChrSpecialization", "id": _i(r["ID"]),
                           "raw": json.dumps(r, ensure_ascii=False)})
    out["traits_raw"] = raw_traits
    td_spells = {_i(r["SpellID"]) for r in L.rows("TraitDefinition")}
    tal_spells = {_i(x) for x in (s for t in talents for s in json.loads(t["ranks"])[:1])}
    rep["talent_evidence"] = {
        "talent_rows": len(talents), "talent_tabs": len(tabs),
        "trait_trees": len({_i(r["TraitTreeID"]) for r in L.rows("TraitNode")}),
        "trait_nodes": len(L.rows("TraitNode")), "trait_definitions": len(L.rows("TraitDefinition")),
        "talent_rank1_in_traitdef": len(tal_spells & td_spells),
        "chr_specializations": len(L.rows("ChrSpecialization", "koKR"))}

    out.update(_trait_tables(L, sn_ko, sn_en, sp, spell_ok, old, rep))

    # ---- 마법부여
    en_ko, en_en = L.names("SpellItemEnchantment", "Name_lang")
    ench_src: dict[int, list[int]] = {}
    for sid, effs in eff_by_spell.items():
        for ef in effs:
            if _i(ef["Effect"]) == EFFECT_ENCHANT_ITEM and _i(ef["EffectMiscValue_0"]) and sid in spell_ok:
                ench_src.setdefault(_i(ef["EffectMiscValue_0"]), []).append(sid)
    enchants = []
    for k, r in L.by_id("SpellItemEnchantment").items():
        en = en_en.get(k)
        if old(en):
            rep["filtered"]["old_test_name"] += 1
            continue
        effs = [[_i(r[f"Effect_{i}"]), _i(r[f"EffectArg_{i}"]), _i(r[f"EffectPointsMin_{i}"])]
                for i in range(3) if _i(r[f"Effect_{i}"])]
        enchants.append({"id": k, "name_ko": _ko_or_null(en_ko.get(k), en), "name_en": en, "effects": json.dumps(effs),
                         "required_skill_id": _nz(r["RequiredSkillID"]), "required_skill_rank": _nz(r["RequiredSkillRank"]),
                         "min_level": _nz(r["MinLevel"]), "max_level": _nz(r["MaxLevel"]),
                         "icon_file_id": _nz(r["IconFileDataID"]), "source_spells": json.dumps(sorted(set(ench_src.get(k, []))))})
    out["enchants"] = enchants

    # ---- 업적
    ac_ko, ac_en = L.names("Achievement_Category", "Name_lang")
    cats = L.by_id("Achievement_Category")
    a_ko = L.by_id("Achievement", "koKR")
    ach = []
    for k, r in L.by_id("Achievement").items():
        en = _s(r["Title_lang"])
        if old(en):
            rep["filtered"]["old_test_name"] += 1
            continue
        ko, c = a_ko.get(k, {}), _i(r["Category"])
        fac = _i(r["Faction"])
        ach.append({"id": k, "title_ko": _ko_or_null(_s(ko.get("Title_lang")), en), "title_en": en,
                    "description_ko": _s(ko.get("Description_lang")), "reward_ko": _s(ko.get("Reward_lang")),
                    "faction": {0: "Horde", 1: "Alliance"}.get(fac, "both"), "category_id": c,
                    "category_ko": ac_ko.get(c), "category_en": ac_en.get(c),
                    "parent_category_id": _nz(cats.get(c, {}).get("Parent")) if c in cats else None,
                    "points": _i(r["Points"]), "icon_file_id": _nz(r["IconFileID"])})
    out["achievements"] = ach
    out["pvp_ranks"] = pvp_ranks(L.by_id("Achievement"), a_ko)
    out["client_names"] = client_names(L)
    out["item_sets"], out["item_set_spells"] = item_sets(L)

    # ---- 평판(진영)
    f_ko = L.by_id("Faction", "koKR")
    fac_en = L.by_id("Faction")

    def side(fid, depth=0):
        if fid in (469,):
            return "Alliance"
        if fid in (67,):
            return "Horde"
        p = _nz(fac_en.get(fid, {}).get("ParentFactionID"))
        return side(p, depth + 1) if p and depth < 8 else None

    factions = []
    for k, r in fac_en.items():
        en = _s(r["Name_lang"])
        if old(en):
            rep["filtered"]["old_test_name"] += 1
            continue
        ko = f_ko.get(k, {})
        p = _nz(r["ParentFactionID"])
        factions.append({"id": k, "name_ko": _ko_or_null(_s(ko.get("Name_lang")), en), "name_en": en,
                         "description_ko": _s(ko.get("Description_lang")),
                         "reputation_index": _i(r["ReputationIndex"]), "parent_id": p,
                         "parent_ko": _s(f_ko.get(p, {}).get("Name_lang")) if p else None,
                         "side": side(k)})
    out["factions"] = factions
    ftpl = L.by_id("FactionTemplate")
    out["faction_templates"] = [{"id": k, "faction_id": _i(r["Faction"]), "faction_group": _i(r["FactionGroup"]),
                                 "friend_group": _i(r["FriendGroup"]), "enemy_group": _i(r["EnemyGroup"])}
                                for k, r in ftpl.items()]

    # ---- 종족/직업
    rc_ko = L.by_id("ChrRaces", "koKR")
    races = []
    for k, r in L.by_id("ChrRaces").items():
        bit = _i(r["PlayableRaceBit"])
        grp = _i(ftpl.get(_i(r["FactionID"]), {}).get("FactionGroup")) or 0
        races.append({"id": k, "token": _s(r["ClientFileString"]), "name_ko": _s(rc_ko.get(k, {}).get("Name_lang")),
                      "name_en": _s(r["Name_lang"]), "playable_bit": bit if bit is not None and bit >= 0 else None,
                      "race_mask": (1 << bit) if bit is not None and bit >= 0 else None,
                      "faction": "Alliance" if grp & 2 else ("Horde" if grp & 4 else None),
                      "faction_template_id": _i(r["FactionID"]), "forever_playable": 1 if k in FOREVER_PLAYABLE_RACES else 0,
                      "lore_ko": _s(rc_ko.get(k, {}).get("LoreDescription_lang"))})
    out["races"] = races
    cl_ko = L.by_id("ChrClasses", "koKR")
    out["classes"] = [{"id": k, "token": _s(r["Filename"]), "name_ko": _s(cl_ko.get(k, {}).get("Name_lang")),
                       "name_en": _s(r["Name_lang"]), "class_mask": 1 << (k - 1),
                       "description_ko": _s(cl_ko.get(k, {}).get("Description_lang")),
                       "icon_file_id": _nz(r["IconFileDataID"])} for k, r in L.by_id("ChrClasses").items()]

    # ---- 던전
    m_ko, m_en = L.names("Map", "MapName_lang")
    maps = L.by_id("Map")
    de_ko = L.by_id("DungeonEncounter", "koKR")
    enc: dict[int, list[dict]] = {}
    for k, r in L.by_id("DungeonEncounter").items():
        enc.setdefault(_i(r["MapID"]), []).append({"id": k, "name_ko": _s(de_ko.get(k, {}).get("Name_lang")),
                                                   "name_en": _s(r["Name_lang"]), "order": _i(r["OrderIndex"])})
    link = dungeon_map_links(L.rows("LFGDungeons"), maps, m_en, L.rows("MapDifficulty"), L.rows("ContentTuning"))
    lf_ko = L.by_id("LFGDungeons", "koKR")
    dungeons = []
    for k, r in L.by_id("LFGDungeons").items():
        en = _s(r["Name_lang"])
        lk = link.get(k, {})
        mid = lk.get("map_id")
        m = maps.get(mid, {})
        dungeons.append({"id": k, "name_ko": _s(lf_ko.get(k, {}).get("Name_lang")), "name_en": en,
                         "description_ko": _s(lf_ko.get(k, {}).get("Description_lang")), "type_id": _i(r["TypeID"]),
                         "faction": {0: "Horde", 1: "Alliance"}.get(_i(r["Faction"]), "both"),
                         "map_id": mid, "map_ko": m_ko.get(mid), "map_en": m_en.get(mid),
                         "map_area_id": _nz(m.get("AreaTableID")),
                         "instance_type": _i(m.get("InstanceType")), "max_players": _i(m.get("MaxPlayers")),
                         "level_min": None, "level_max": None,
                         "encounters": json.dumps(sorted(enc.get(mid, []), key=lambda e: e["order"] or 0),
                                                  ensure_ascii=False),
                         "instance_kind": dungeon_kind(_i(r["TypeID"]), _i(m.get("InstanceType"))),
                         "map_match": lk.get("how"), "content_tuning_level": lk.get("tuning_level"),
                         "entry_level": lk.get("entry_level"), "level_source": None})
    out["dungeons"] = dungeons
    rep["dungeon_links"] = {"rows": len(dungeons), "map_id": sum(1 for d in dungeons if d["map_id"]),
                            "by_method": {m: sum(1 for d in dungeons if d["map_match"] == m)
                                          for m in sorted({d["map_match"] for d in dungeons if d["map_match"]})},
                            "kinds": {kd: sum(1 for d in dungeons if d["instance_kind"] == kd)
                                      for kd in sorted({d["instance_kind"] for d in dungeons})},
                            "content_tuning_level": sum(1 for d in dungeons if d["content_tuning_level"]),
                            "no_map_instances": [d["name_en"] for d in dungeons
                                                 if not d["map_id"] and d["instance_kind"] in ("dungeon", "raid", "battleground")]}

    # ---- 지역
    ar_ko, ar_en = L.names("AreaTable", "AreaName_lang")
    areas = [{"kind": "area", "id": k, "name_ko": _ko_or_null(ar_ko.get(k), ar_en.get(k)), "name_en": ar_en.get(k),
              "parent_id": _nz(r["ParentAreaID"]), "continent_id": _i(r["ContinentID"]),
              "exploration_level": _i(r["ExplorationLevel"]), "faction_group_mask": _i(r["FactionGroupMask"]),
              "flags": _i(r["Flags_0"])} for k, r in L.by_id("AreaTable").items()]
    um_ko, um_en = L.names("UiMap", "Name_lang")
    areas += [{"kind": "uimap", "id": k, "name_ko": _ko_or_null(um_ko.get(k), um_en.get(k)), "name_en": um_en.get(k),
               "parent_id": _nz(r["ParentUiMapID"]), "continent_id": None, "exploration_level": None,
               "faction_group_mask": None, "flags": None}
              for k, r in L.by_id("UiMap").items()]
    out["areas"] = areas

    # ---- 아이템 확장(QuestieDB items 와 병합할 값)
    it = L.by_id("Item")
    is_ko = L.by_id("ItemSparse", "koKR")
    # 아이템 효과 문구: ItemEffect.TriggerType 0(사용) 1(착용) 2(확률 발동)의 주문 설명. 배경 설명(Description_lang)과 별개다.
    item_effect_spells: dict[int, list[int]] = {}
    for r in L.rows("ItemXItemEffect"):
        e = ie.get(_i(r["ItemEffectID"]))
        if e and _i(e["SpellID"]) and _i(e["TriggerType"]) in ITEM_EFFECT_TRIGGERS:
            item_effect_spells.setdefault(_i(r["ItemID"]), []).append(_i(e["SpellID"]))

    def effect_text(item_id):
        texts = []
        for sid in item_effect_spells.get(item_id, []):
            t = _s(sp.get(sid, {}).get("Description_lang"))
            if t and t not in texts:
                texts.append(t)
        return " / ".join(texts[:3]) or None

    items = []
    for k, r in isp_en.items():
        en = _s(r["Display_lang"])
        if old(en):
            rep["filtered"]["old_test_name"] += 1
            continue
        if (_i(r["ExpansionID"]) or 0) < 0:
            rep["filtered"]["item_negative_expansion"] += 1
            continue
        items.append({"id": k, "name_ko": _ko_or_null(_s(is_ko.get(k, {}).get("Display_lang")), en), "name_en": en,
                      "quality": _i(r["OverallQualityID"]), "icon_file_id": _nz(it.get(k, {}).get("IconFileDataID")),
                      "item_level": _i(r["ItemLevel"]), "required_level": _i(r["RequiredLevel"]),
                      "description_ko": _s(is_ko.get(k, {}).get("Description_lang")), "effect_ko": effect_text(k)})
    # ItemSparse 에 없고 Item 에만 있는 ID: 아이콘과 착용 부위만(이름·품질은 NULL, 추측하지 않음)
    icon_only = [{"id": k, "icon_file_id": _nz(r["IconFileDataID"]), "inventory_type": _i(r["InventoryType"])}
                 for k, r in it.items() if k not in isp_en]
    out["items_wago"] = items
    out["items_icon_only"] = icon_only
    # F1: ItemSparse 의 모든 행(걸러낸 행 포함)의 속성. 새 행은 만들지 않고 이미 있는 items 행만 채운다(write).
    out["items_attrs"] = [item_attrs(k, r) for k, r in isp_en.items()]
    out["items_hotfix"] = item_hotfix(L)          # ItemSparse 핫픽스 내보내기의 모든 행(없으면 빈 목록). 빈 칸 채우기 전용(fill_item_hotfix)
    # 분류: Item 표(클라이언트)의 ClassID/SubclassID. 모든 Item 행(새 행은 만들지 않음, write 에서 클라이언트 값 우선)
    out["items_class"] = [{"id": k, "class_id": _i(r["ClassID"]), "subclass_id": _i(r["SubclassID"])} for k, r in it.items()]
    for k, v in out.items():
        rep["rows"][k] = len(v)
    for k, col in (("spells", "name_ko"), ("abilities", "name_ko"), ("recipes", "name_ko"), ("talents", "name_ko"),
                   ("enchants", "name_ko"), ("achievements", "title_ko"), ("factions", "name_ko"),
                   ("races", "name_ko"), ("classes", "name_ko"), ("dungeons", "name_ko"), ("areas", "name_ko"),
                   ("items_wago", "name_ko"), ("talent_nodes", "name_ko"), ("talent_entries", "name_ko")):
        rep["ko"][k] = [sum(1 for r in out[k] if r.get(col)), len(out[k])]
    return {"tables": out, "report": rep}


# ---------------------------------------------------------------- 던전 행 ↔ 인스턴스 지도
INSTANCE_MAP_TYPES = (1, 2, 3, 4)        # Map.InstanceType: 1 던전, 2 레이드, 3 전장, 4 투기장
LFG_KIND = {4: "zone", 5: "battleground"}  # [관찰] LFGDungeons.TypeID 4 = 지역 찾기 행(엘윈 숲 등), 5 = 전장
ENTRY_LEVEL_RE = re.compile(r"\blevel (\d+)\b")


def dungeon_kind(type_id, instance_type) -> str:
    if type_id in LFG_KIND:
        return LFG_KIND[type_id]
    return "raid" if instance_type == 2 else "dungeon"


def _dnorm(s: str | None) -> str:
    """던전 이름 비교 키: 소문자, `'s`·구두점·앞 `the` 제거, 단어 끝 복수 s 제거(Stockades ↔ Stockade)."""
    s = re.sub(r"['’]s\b", "", (s or "").lower())
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    words = [w[:-1] if len(w) > 3 and w.endswith("s") else w for w in s.split()]
    if words and words[0] == "the":
        words = words[1:]
    return " ".join(words)


def dungeon_map_links(lfg_rows: list[dict], maps: dict, m_en: dict, md_rows: list[dict], ct_rows: list[dict]) -> dict:
    """LFGDungeons 행 → {map_id, how, tuning_level, entry_level}. [관찰] 이 빌드의 LFGDungeons.MapID 는 모두 0 이다.

    순서: MapID(0 이 아니면) > 인스턴스 지도 영문 이름 정확 일치 > ContentTuningID 를 공유하는 MapDifficulty 의 지도가
    하나뿐 > 정규화 이름 일치 > 단어 경계 접두 일치(유일할 때만). 지역 찾기 행(TypeID 4)은 인스턴스가 아니라 잇지 않는다.
    tuning_level: ContentTuning.MinLevelSquish(0 이면 NULL). 던전의 조율 레벨이지 권장 레벨대가 아니다.
    entry_level: 그 지도 MapDifficulty.Message_lang(enUS)의 "at least level N"(클라이언트 입장 안내 문구) 최솟값."""
    inst = {k: m_en[k] for k, r in maps.items() if _i(r.get("InstanceType")) in INSTANCE_MAP_TYPES and m_en.get(k)}
    by_en: dict[str, list[int]] = {}
    by_norm: dict[str, list[int]] = {}
    for k, v in inst.items():
        by_en.setdefault(v, []).append(k)
        by_norm.setdefault(_dnorm(v), []).append(k)
    ct_maps: dict[int, set] = {}
    map_ct: dict[int, int] = {}
    entry: dict[int, int] = {}
    for r in md_rows:
        ct, mid = _i(r["ContentTuningID"]), _i(r["MapID"])
        if not mid:
            continue
        if ct:
            ct_maps.setdefault(ct, set()).add(mid)
            map_ct.setdefault(mid, ct)
        m = ENTRY_LEVEL_RE.search(r.get("Message_lang") or "")
        if m:
            entry[mid] = min(entry.get(mid, 10 ** 6), int(m.group(1)))
    ct_lvl = {_i(r["ID"]): _i(r["MinLevelSquish"]) for r in ct_rows if _i(r["ID"]) and (_i(r["MinLevelSquish"]) or 0) > 0}
    out = {}
    for r in lfg_rows:
        k, en, ct, tid = _i(r["ID"]), _s(r["Name_lang"]), _i(r.get("ContentTuningID")), _i(r["TypeID"])
        mid, how = _nz(r["MapID"]), None
        if mid:
            how = "lfg_map_id"
        elif tid not in LFG_KIND or tid == 5:
            hits = by_en.get(en or "", [])
            if len(hits) == 1:
                mid, how = hits[0], "name_en"
            elif ct and len(ct_maps.get(ct, ())) == 1 and next(iter(ct_maps[ct])) in inst:
                mid, how = next(iter(ct_maps[ct])), "content_tuning"
            else:
                n = _dnorm(en)
                hits = by_norm.get(n, []) if n else []
                if len(hits) == 1:
                    mid, how = hits[0], "name_norm"
                elif n:
                    pre = [m for m, v in inst.items() if _dnorm(v).startswith(n + " ") or n.startswith(_dnorm(v) + " ")]
                    if len(pre) == 1:
                        mid, how = pre[0], "name_prefix"
        lvl = ct_lvl.get(ct) or (ct_lvl.get(map_ct.get(mid)) if mid else None)
        out[k] = {"map_id": mid, "how": how, "tuning_level": lvl, "entry_level": entry.get(mid) if mid else None}
    return out


# ---------------------------------------------------------------- 특성 트리(Trait 계열) 평탄화
TRAIT_Y0, TRAIT_STEP = 2130, 600     # [관찰] 클래스 트리의 첫 행 PosY 와 행 간격(좌표계 단위)
TRAIT_BAND_GAP = 1500                # PosX 가 이만큼 벌어지면 다른 전문화 구역(1020/5020/9080 대역)
DESC_MAX = 160


def _norm_pos(v, hi):
    """[관찰] 일부 노드는 좌표에 0 이 하나 더 붙어 있다(102800, 39300, 21300). hi 보다 크면 10으로 나눈다."""
    v = _i(v)
    return v // 10 if v is not None and v > hi else v


def _trait_tables(L, sn_ko, sn_en, spell_ko_rows, spell_ok, old, rep) -> dict:
    """TraitNode/Entry/Edge/Cond → talent_trees, talent_nodes, talent_entries, talent_edges.

    - 트리→직업: SkillLineXTraitTree 의 트리를 primary 로 표시(9개). 직업 마스크는 노드 주문이 Talent(클래식 표)에서 속한 TalentTab 의 다수결.
    - 전문화: 트리 안 PosX 구역(간격 > TRAIT_BAND_GAP)마다 그 구역에서 TalentTab 에 속한 주문이 가장 많은 탭. 못 정하면 NULL.
    - 행: (PosY - 2130) / 600 반올림(0 이상). 열: 구역 최소 PosX 로부터 600 단위.
    - 필요 포인트: 노드가 속한 그룹을 잠그는 TraitCond.SpentAmountRequired 의 최댓값(없으면 0).
    - 이름·설명은 TraitDefinition.SpellID → SpellName/Spell(koKR). 이름이 없으면 NULL(지어내지 않는다)."""
    td = L.by_id("TraitDefinition")
    entry = L.by_id("TraitNodeEntry")
    node_entries: dict[int, list[tuple[int, int]]] = {}
    for r in L.rows("TraitNodeXTraitNodeEntry"):
        node_entries.setdefault(_i(r["TraitNodeID"]), []).append((_i(r["_Index"]) or 0, _i(r["TraitNodeEntryID"])))
    spell_tab = {}
    tabs = L.by_id("TalentTab")
    for r in L.rows("Talent"):
        for k in range(9):
            sid = _i(r[f"SpellRank_{k}"])
            if sid:
                spell_tab.setdefault(sid, _i(r["TabID"]))
    tab_en = {k: _s(v["Name_lang"]) for k, v in tabs.items()}
    tab_ko = {k: _ko_or_null(_s(v["Name_lang"]), tab_en.get(k)) for k, v in L.by_id("TalentTab", "koKR").items()}
    tab_mask = {k: _i(v["ClassMask"]) for k, v in tabs.items()}
    spell_desc = {_i(r["ID"]): _s(r["Description_lang"]) for r in spell_ko_rows.values()} if isinstance(spell_ko_rows, dict) else {}

    def sname(sid):
        en = sn_en.get(sid)
        if sid is None or en is None or old(en):
            return None, None
        return _ko_or_null(sn_ko.get(sid), en), en

    # 노드 필요 포인트
    gate_group = {}
    for r in L.rows("TraitNodeGroupXTraitCond"):
        gate_group.setdefault(_i(r["TraitCondID"]), []).append(_i(r["TraitNodeGroupID"]))
    group_nodes: dict[int, list[int]] = {}
    for r in L.rows("TraitNodeGroupXTraitNode"):
        group_nodes.setdefault(_i(r["TraitNodeGroupID"]), []).append(_i(r["TraitNodeID"]))
    need: dict[int, int] = {}
    for c in L.rows("TraitCond"):
        n = _i(c["SpentAmountRequired"])
        if not n:
            continue
        for g in gate_group.get(_i(c["ID"]), []):
            for nid in group_nodes.get(g, []):
                need[nid] = max(need.get(nid, 0), n)

    nodes_by_tree: dict[int, list[dict]] = {}
    for r in L.rows("TraitNode"):
        nodes_by_tree.setdefault(_i(r["TraitTreeID"]), []).append(r)
    primary = {_i(r["TraitTreeID"]): _i(r["SkillLineID"]) for r in L.rows("SkillLineXTraitTree")}
    cls_ko, cls_en = L.names("ChrClasses", "Name_lang")
    cls_tok = {k: _s(r["Filename"]) for k, r in L.by_id("ChrClasses").items()}
    mask_cls = {1 << (k - 1): k for k in cls_en}

    trees, nodes, entries, edges = [], [], [], []
    node_tree: dict[int, int] = {}
    for tid in sorted(nodes_by_tree):
        raw = nodes_by_tree[tid]
        info = []
        for r in raw:
            nid = _i(r["ID"])
            ents = [e for _, e in sorted(node_entries.get(nid, []))]
            spells = [_i(td.get(_i(entry.get(e, {}).get("TraitDefinitionID")), {}).get("SpellID")) for e in ents]
            info.append({"id": nid, "x": _norm_pos(r["PosX"], 20000), "y": _norm_pos(r["PosY"], 12000),
                         "ntype": _i(r["Type"]), "ents": ents, "spells": spells})
        for n in info:
            n["tab_hint"] = next((spell_tab[s] for s in n["spells"] if s in spell_tab), None)
        # 직업: 노드 주문이 속한 TalentTab 의 직업 마스크 다수결
        votes: dict[int, int] = {}
        for n in info:
            if n["tab_hint"] in tab_mask:
                votes[tab_mask[n["tab_hint"]]] = votes.get(tab_mask[n["tab_hint"]], 0) + 1
        cmask = max(votes, key=votes.get) if votes else None
        # 전문화 구역(PosX 클러스터)
        xs = sorted({n["x"] for n in info if n["x"] is not None})
        bands, cur = [], []
        for x in xs:
            if cur and x - cur[-1] > TRAIT_BAND_GAP:
                bands.append(cur)
                cur = []
            cur.append(x)
        if cur:
            bands.append(cur)
        band_of = {x: i for i, b in enumerate(bands) for x in b}
        band_tab: dict[int, int | None] = {}
        for i in range(len(bands)):
            v: dict[int, int] = {}
            for n in info:
                if n["x"] is not None and band_of[n["x"]] == i and n["tab_hint"] is not None \
                        and (cmask is None or tab_mask.get(n["tab_hint"]) == cmask):
                    v[n["tab_hint"]] = v.get(n["tab_hint"], 0) + 1
            band_tab[i] = max(v, key=v.get) if v else None
        used_tabs = [t for t in band_tab.values() if t is not None]
        if len(used_tabs) != len(set(used_tabs)):                 # 한 탭이 두 구역을 차지하면 못 믿는다
            band_tab = {i: None for i in band_tab}
        counts: dict = {}
        for n in info:
            b = band_of.get(n["x"]) if n["x"] is not None else None
            n["band"] = b
            n["tab"] = band_tab.get(b) if b is not None else None
            n["row"] = max(0, round((n["y"] - TRAIT_Y0) / TRAIT_STEP)) if n["y"] is not None else None
            n["col"] = (max(0, round((n["x"] - bands[b][0]) / TRAIT_STEP)) if b is not None else None)
            counts[n["tab"]] = counts.get(n["tab"], 0) + 1
        for tab, cnt in sorted(counts.items(), key=lambda kv: (kv[0] is None, kv[0] or 0)):
            cid = mask_cls.get(cmask) if cmask else None
            trees.append({"tree_id": tid, "tab_id": tab, "class_mask": cmask,
                          "class_token": cls_tok.get(cid), "class_ko": _ko_or_null(cls_ko.get(cid), cls_en.get(cid)),
                          "class_en": cls_en.get(cid), "spec_ko": tab_ko.get(tab), "spec_en": tab_en.get(tab),
                          "is_primary": 1 if tid in primary else 0, "node_count": cnt,
                          "skill_line_id": primary.get(tid)})
        for n in info:
            node_tree[n["id"]] = tid
            names = []
            for idx, (e, sid) in enumerate(zip(n["ents"], n["spells"])):
                er = entry.get(e, {})
                ko, en = sname(sid)
                sp_row = spell_ok.get(sid) or {}
                desc = spell_desc.get(sid)
                entries.append({"entry_id": e, "node_id": n["id"], "idx": idx, "spell_id": sid or None,
                                "name_ko": ko, "name_en": en,
                                "desc_ko": desc[:DESC_MAX] if desc else None,
                                "max_rank": _i(er.get("MaxRanks")), "entry_type": _i(er.get("NodeEntryType")),
                                "icon_file_id": sp_row.get("icon_file_id")})
                names.append((ko, en))
            ranks = [e["max_rank"] for e in entries[len(entries) - len(n["ents"]):] if e["max_rank"]]
            mr = max(ranks) if ranks else None
            ntype = "choice" if (n["ntype"] == 1 or len(n["ents"]) > 1) else ("rank" if (mr or 1) > 1 else "single")
            first = names[0] if names else (None, None)
            nodes.append({"node_id": n["id"], "tree_id": tid, "tab_id": n["tab"], "pos_x": n["x"], "pos_y": n["y"],
                          "row": n["row"], "col": n["col"], "node_type": ntype, "max_rank": mr,
                          "entry_count": len(n["ents"]), "required_points": need.get(n["id"], 0),
                          "name_ko": first[0], "name_en": first[1]})
    seen = set()
    for r in L.rows("TraitEdge"):
        a, b = _i(r["LeftTraitNodeID"]), _i(r["RightTraitNodeID"])
        if a in node_tree and b in node_tree and (a, b) not in seen and a != b:
            seen.add((a, b))
            edges.append({"tree_id": node_tree[a], "from_node": a, "to_node": b, "edge_type": _i(r["Type"])})
    rep["trait_flat"] = {"trees": len(trees), "nodes": len(nodes), "entries": len(entries), "edges": len(edges),
                         "primary_trees": sorted(primary)}
    return {"talent_trees": trees, "talent_nodes": nodes, "talent_entries": entries, "talent_edges": edges}


# ---------------------------------------------------------------- SQLite 쓰기

WAGO_SCHEMA = """
DROP TABLE IF EXISTS spells; DROP TABLE IF EXISTS skill_lines; DROP TABLE IF EXISTS abilities;
DROP TABLE IF EXISTS recipes; DROP TABLE IF EXISTS talent_tabs; DROP TABLE IF EXISTS talents;
DROP TABLE IF EXISTS traits_raw; DROP TABLE IF EXISTS talent_trees; DROP TABLE IF EXISTS talent_nodes;
DROP TABLE IF EXISTS talent_entries; DROP TABLE IF EXISTS talent_edges; DROP TABLE IF EXISTS enchants; DROP TABLE IF EXISTS achievements;
DROP TABLE IF EXISTS pvp_ranks; DROP TABLE IF EXISTS item_sets; DROP TABLE IF EXISTS item_set_spells;
DROP TABLE IF EXISTS factions; DROP TABLE IF EXISTS faction_templates; DROP TABLE IF EXISTS races;
DROP TABLE IF EXISTS classes; DROP TABLE IF EXISTS dungeons; DROP TABLE IF EXISTS areas;
CREATE TABLE spells(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, rank_ko TEXT, description_ko TEXT,
  aura_description_ko TEXT, icon_file_id INTEGER, active_icon_file_id INTEGER, school_mask INTEGER,
  cast_time_index INTEGER, range_index INTEGER, base_level INTEGER, spell_level INTEGER, max_level INTEGER);
CREATE TABLE skill_lines(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, category INTEGER, parent_id INTEGER,
  icon_file_id INTEGER, class_mask INTEGER, race_mask INTEGER, min_level INTEGER);
CREATE TABLE abilities(id INTEGER PRIMARY KEY, spell_id INTEGER, name_ko TEXT, name_en TEXT, rank_ko TEXT,
  learn_level INTEGER, skill_line INTEGER, skill_line_ko TEXT, skill_line_en TEXT, category INTEGER,
  class_mask INTEGER, race_mask INTEGER, acquire_method INTEGER, supersedes_spell INTEGER, icon_file_id INTEGER,
  is_talent INTEGER);
CREATE TABLE recipes(spell_id INTEGER, name_ko TEXT, name_en TEXT, skill_line INTEGER, profession_ko TEXT,
  profession_en TEXT, min_skill_line_rank INTEGER, trivial_low INTEGER, trivial_high INTEGER, acquire_method INTEGER,
  product_item_id INTEGER, product_count REAL, reagents TEXT, taught_by_items TEXT, learn_skill_rank INTEGER);
CREATE TABLE talent_tabs(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, class_mask INTEGER, order_index INTEGER);
CREATE TABLE talents(id INTEGER PRIMARY KEY, tab_id INTEGER, tab_ko TEXT, tab_en TEXT, class_mask INTEGER,
  tier INTEGER, column_index INTEGER, ranks TEXT, max_rank INTEGER, prereqs TEXT, name_ko TEXT, name_en TEXT,
  icon_file_id INTEGER);
CREATE TABLE traits_raw(source_table TEXT, id INTEGER, raw TEXT);
CREATE TABLE talent_trees(tree_id INTEGER, tab_id INTEGER, class_mask INTEGER, class_token TEXT, class_ko TEXT,
  class_en TEXT, spec_ko TEXT, spec_en TEXT, is_primary INTEGER, node_count INTEGER, skill_line_id INTEGER);
CREATE TABLE talent_nodes(node_id INTEGER PRIMARY KEY, tree_id INTEGER, tab_id INTEGER, pos_x INTEGER, pos_y INTEGER,
  row INTEGER, col INTEGER, node_type TEXT, max_rank INTEGER, entry_count INTEGER, required_points INTEGER,
  name_ko TEXT, name_en TEXT);
CREATE TABLE talent_entries(entry_id INTEGER, node_id INTEGER, idx INTEGER, spell_id INTEGER, name_ko TEXT,
  name_en TEXT, desc_ko TEXT, max_rank INTEGER, entry_type INTEGER, icon_file_id INTEGER, PRIMARY KEY(node_id, idx));
CREATE TABLE talent_edges(tree_id INTEGER, from_node INTEGER, to_node INTEGER, edge_type INTEGER,
  PRIMARY KEY(from_node, to_node));
CREATE INDEX talent_nodes_tree ON talent_nodes(tree_id); CREATE INDEX talent_trees_class ON talent_trees(class_mask);
CREATE TABLE enchants(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, effects TEXT, required_skill_id INTEGER,
  required_skill_rank INTEGER, min_level INTEGER, max_level INTEGER, icon_file_id INTEGER, source_spells TEXT);
CREATE TABLE item_sets(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, items TEXT, required_skill INTEGER,
  required_skill_rank INTEGER);
CREATE TABLE item_set_spells(set_id INTEGER NOT NULL, spell_id INTEGER NOT NULL, threshold INTEGER);
CREATE INDEX item_set_spells_set ON item_set_spells(set_id);
CREATE TABLE pvp_ranks(rank INTEGER PRIMARY KEY, item_rank_value INTEGER, alliance_en TEXT, horde_en TEXT, alliance_ko TEXT,
  horde_ko TEXT, alliance_ko_basis TEXT, horde_ko_basis TEXT, ko_single_name TEXT, achievement_id INTEGER);
CREATE TABLE achievements(id INTEGER PRIMARY KEY, title_ko TEXT, title_en TEXT, description_ko TEXT, reward_ko TEXT,
  faction TEXT, category_id INTEGER, category_ko TEXT, category_en TEXT, parent_category_id INTEGER, points INTEGER,
  icon_file_id INTEGER);
CREATE TABLE factions(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, description_ko TEXT,
  reputation_index INTEGER, parent_id INTEGER, parent_ko TEXT, side TEXT);
CREATE TABLE faction_templates(id INTEGER PRIMARY KEY, faction_id INTEGER, faction_group INTEGER,
  friend_group INTEGER, enemy_group INTEGER);
CREATE TABLE races(id INTEGER PRIMARY KEY, token TEXT, name_ko TEXT, name_en TEXT, playable_bit INTEGER,
  race_mask INTEGER, faction TEXT, faction_template_id INTEGER, forever_playable INTEGER, lore_ko TEXT);
CREATE TABLE classes(id INTEGER PRIMARY KEY, token TEXT, name_ko TEXT, name_en TEXT, class_mask INTEGER,
  description_ko TEXT, icon_file_id INTEGER);
CREATE TABLE dungeons(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, description_ko TEXT, type_id INTEGER,
  faction TEXT, map_id INTEGER, map_ko TEXT, map_en TEXT, instance_type INTEGER, max_players INTEGER,
  level_min INTEGER, level_max INTEGER, encounters TEXT, map_area_id INTEGER, instance_kind TEXT, map_match TEXT,
  content_tuning_level INTEGER, entry_level INTEGER, level_source TEXT);
CREATE TABLE areas(kind TEXT, id INTEGER, name_ko TEXT, name_en TEXT, parent_id INTEGER, continent_id INTEGER,
  exploration_level INTEGER, faction_group_mask INTEGER, flags INTEGER, PRIMARY KEY(kind, id));
CREATE INDEX spells_ko ON spells(name_ko); CREATE INDEX spells_en ON spells(name_en COLLATE NOCASE);
CREATE INDEX abilities_name ON abilities(name_ko); CREATE INDEX abilities_spell ON abilities(spell_id);
CREATE INDEX recipes_spell ON recipes(spell_id); CREATE INDEX recipes_line ON recipes(skill_line);
"""
TABLE_SOURCE = {"spells": "SpellName", "skill_lines": "SkillLine", "abilities": "SkillLineAbility",
                "recipes": "SkillLineAbility", "talent_tabs": "TalentTab", "talents": "Talent",
                "enchants": "SpellItemEnchantment", "achievements": "Achievement", "factions": "Faction",
                "races": "ChrRaces", "classes": "ChrClasses", "dungeons": "LFGDungeons"}
ENTITY_KIND = {"spells": "spell", "abilities": "ability", "talents": "talent", "enchants": "enchant",
               "achievements": "achievement", "factions": "faction", "races": "race", "classes": "class",
               "dungeons": "dungeon"}


def write(db_path: Path, res: dict, lock_wago: dict) -> dict:
    """기존 local.sqlite 에 wago 표를 (다시) 만들고 items 를 병합한다. QuestieDB 값은 보존(NULL 만 채움).
    예외: 템렙·요구 레벨은 클라이언트(ItemSparse) 값이 우선이고 덮어쓴 원본은 value_overrides 에 남긴다(override_policy.json)."""
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(db_path))
    sha = {(f["table"], f["locale"]): f["sha256"] for f in lock_wago.get("files", [])}
    stats = {}
    try:
        con.executescript(WAGO_SCHEMA)
        con.execute("CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT)")
        con.execute("CREATE TABLE IF NOT EXISTS sources(entity_kind TEXT NOT NULL, entity_id INTEGER NOT NULL, "
                    "source TEXT, sha TEXT, license TEXT, PRIMARY KEY(entity_kind, entity_id))")
        con.execute("CREATE TABLE IF NOT EXISTS items(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, quality INTEGER,"
                    " icon_file_id INTEGER, item_level INTEGER, required_level INTEGER, class_id INTEGER,"
                    " subclass_id INTEGER, start_quest INTEGER, npc_drops TEXT, object_drops TEXT, item_drops TEXT,"
                    " vendors TEXT, quest_rewards TEXT, teaches_spell INTEGER)")
        con.execute("DELETE FROM sources WHERE source LIKE 'wago:%' AND entity_kind != 'item'")
        t = res["tables"]
        for name in ("spells", "skill_lines", "abilities", "recipes", "talent_tabs", "talents", "traits_raw",
                     "talent_trees", "talent_nodes", "talent_entries", "talent_edges", "enchants", "achievements",
                     "pvp_ranks", "item_sets", "item_set_spells", "factions", "faction_templates", "races", "classes", "dungeons", "areas"):
            rows = t.get(name) or []          # 예전 변환 결과(표가 없던 때)도 받는다
            if not rows:
                continue
            cols = list(rows[0].keys())
            con.executemany(f"INSERT INTO {name}({','.join(cols)}) VALUES({','.join('?' * len(cols))})",
                            [tuple(r[c] for c in cols) for r in rows])
            kind = ENTITY_KIND.get(name)
            if kind:
                tb = TABLE_SOURCE[name]
                h = (sha.get((tb, "koKR")) or sha.get((tb, "enUS")) or "")[:16]
                con.executemany("INSERT OR REPLACE INTO sources VALUES(?,?,?,?,?)",
                                [(kind, r["id"], f"wago:{tb}@{BUILD_SHORT}", h, W.WAGO_LICENSE) for r in rows])
        # items 병합: 있으면 NULL 칸만 채우고 출처를 덧붙임, 없으면 새 행
        have_cols = {c[1] for c in con.execute("PRAGMA table_info(items)")}
        for col in ("description_ko", "effect_ko"):                            # 아이템 배경 설명, 효과 문구(검색용)
            if col not in have_cols:
                con.execute(f"ALTER TABLE items ADD COLUMN {col} TEXT")
        for col in ITEM_NEW_COLS:                                              # F1: ItemSparse 속성(판매가, 귀속 등)
            if col not in have_cols:
                con.execute(f"ALTER TABLE items ADD COLUMN {col} INTEGER")
        have = {r[0] for r in con.execute("SELECT id FROM items")}
        h = (sha.get(("ItemSparse", "koKR")) or "")[:16]
        upd = ins = icon_upd = 0
        for r in t["items_wago"]:
            if r["id"] in have:
                con.execute("UPDATE items SET quality=coalesce(quality,?), icon_file_id=coalesce(icon_file_id,?), "
                            "item_level=coalesce(item_level,?), required_level=coalesce(required_level,?), "
                            "name_ko=coalesce(name_ko,?), description_ko=?, effect_ko=? WHERE id=?",
                            (r["quality"], r["icon_file_id"], r["item_level"], r["required_level"], r["name_ko"],
                             r["description_ko"], r["effect_ko"], r["id"]))
                cur = con.execute("SELECT source FROM sources WHERE entity_kind='item' AND entity_id=?", (r["id"],)).fetchone()
                tag = f"wago:ItemSparse@{BUILD_SHORT}"
                if cur is None:
                    con.execute("INSERT INTO sources VALUES('item',?,?,?,?)", (r["id"], tag, h, W.WAGO_LICENSE))
                elif tag not in (cur[0] or ""):
                    con.execute("UPDATE sources SET source=?, license=license || ' | ' || ? WHERE entity_kind='item' "
                                "AND entity_id=?", (f"{cur[0]} + {tag}", W.WAGO_LICENSE, r["id"]))
                upd += 1
            else:
                con.execute("INSERT INTO items(id, name_ko, name_en, quality, icon_file_id, item_level, required_level, "
                            "description_ko, effect_ko) VALUES(?,?,?,?,?,?,?,?,?)",
                            (r["id"], r["name_ko"], r["name_en"], r["quality"], r["icon_file_id"], r["item_level"],
                             r["required_level"], r["description_ko"], r["effect_ko"]))
                con.execute("INSERT OR REPLACE INTO sources VALUES('item',?,?,?,?)",
                            (r["id"], f"wago:ItemSparse@{BUILD_SHORT}", h, W.WAGO_LICENSE))
                ins += 1
        if any(c[1] == "origin" for c in con.execute("PRAGMA table_info(items)")):   # QuestieDB 에 없고 wago 로 들어온 행
            con.execute("UPDATE items SET origin='wago', layers='wago' WHERE origin IS NULL")
        for r in t["items_icon_only"]:
            if r["icon_file_id"]:
                c = con.execute("UPDATE items SET icon_file_id=coalesce(icon_file_id,?) WHERE id=?",
                                (r["icon_file_id"], r["id"]))
                icon_upd += c.rowcount
        # F1: ItemSparse 속성. 걸러낸 행(OLD/음수 확장)도 QuestieDB 에 이미 있으면 그 행의 빈 품질·속성을 채운다(새 행은 안 만듦).
        quality_before = con.execute("SELECT COUNT(*) FROM items WHERE quality IS NULL").fetchone()[0]
        sets = ", ".join(f"{c}=?" for c in ITEM_NEW_COLS)
        attr_upd = 0
        wago_ids = {r["id"] for r in t["items_wago"]}
        tag_isp = f"wago:ItemSparse@{BUILD_SHORT}"
        # 템렙·요구 레벨: 클라이언트 값 우선(사용자 결정 2026-12-03, override_policy.json). 다른 원본은 감사 표에 먼저 남긴다
        level_audit = OV.record_client_wins(con, t.get("items_attrs", []), f"wago:ItemSparse@{BUILD_SHORT}",
                                            "QuestieDB(base+delta 계층)")
        for r in t.get("items_attrs", []):
            c = con.execute(f"UPDATE items SET {sets}, quality=coalesce(quality,?), item_level=coalesce(?,item_level), "
                            "required_level=coalesce(?,required_level) WHERE id=?",
                            [r[c] for c in ITEM_NEW_COLS] + [r["quality"], r["item_level"], r["required_level"], r["id"]])
            attr_upd += c.rowcount
            if c.rowcount and r["id"] not in wago_ids:                       # 걸러낸 행으로 채운 경우도 출처를 남긴다
                con.execute("UPDATE sources SET source=source || ' + ' || ? WHERE entity_kind='item' AND entity_id=? "
                            "AND instr(source, ?) = 0", (tag_isp, r["id"], tag_isp))
        inv_upd = 0
        for r in t["items_icon_only"]:                                        # ItemSparse 에 없는 아이템: Item.InventoryType
            if r.get("inventory_type") is not None:
                inv_upd += con.execute("UPDATE items SET inventory_type=coalesce(inventory_type,?) WHERE id=?",
                                       (r["inventory_type"], r["id"])).rowcount
        quality_after = con.execute("SELECT COUNT(*) FROM items WHERE quality IS NULL").fetchone()[0]
        # 분류(class_id/subclass_id): 클라이언트 Item 표 우선(override_policy item_class_client_wins). 다른 원본은 감사 표에
        class_null = con.execute("SELECT COUNT(*) FROM items WHERE class_id IS NULL").fetchone()[0]
        class_audit = OV.record_client_wins(con, t.get("items_class", []), f"wago:Item@{BUILD_SHORT}",
                                            "QuestieDB(base+delta 계층)", fields=OV.ITEM_CLASS_POLICIES, suspect=False)
        con.executemany("UPDATE items SET class_id=coalesce(?,class_id), subclass_id=coalesce(?,subclass_id) WHERE id=?",
                        [(r["class_id"], r["subclass_id"], r["id"]) for r in t.get("items_class", [])])
        class_null_after = con.execute("SELECT COUNT(*) FROM items WHERE class_id IS NULL").fetchone()[0]
        # ItemSparse 핫픽스: 기본 ItemSparse 단계 다음, items 에서 파생하는 단계(names_ko 색인, 명예 계급 이름) 앞. 빈 칸만 채운다
        hotfix_fill = fill_item_hotfix(con, t.get("items_hotfix", []), BUILD_SHORT,
                                       (sha.get(("ItemSparse", HOTFIX_LOCALE)) or "")[:16])
        # 검색 색인(names_ko)에 새 아이템 이름 추가
        con.execute("CREATE TABLE IF NOT EXISTS names_ko(kind TEXT NOT NULL, id INTEGER NOT NULL, name_ko TEXT, "
                    "name_en TEXT, in_data INTEGER, PRIMARY KEY(kind, id))")
        con.execute("INSERT OR IGNORE INTO names_ko SELECT 'item', id, name_ko, name_en, 1 FROM items")
        con.execute("UPDATE names_ko SET name_ko=(SELECT name_ko FROM items WHERE items.id=names_ko.id) "
                    "WHERE kind='item' AND name_ko IS NULL")
        meta = {"wago_build": lock_wago.get("build"), "wago_product": lock_wago.get("product"),
                "wago_acquired": lock_wago.get("acquired"), "wago_source": SRC,
                "wago_report": json.dumps(res["report"], ensure_ascii=False)}
        con.executemany("INSERT OR REPLACE INTO meta VALUES(?,?)", list(meta.items()))
        pvp_fill = pvp_rank_ko_from_items(con)
        bid = (con.execute("SELECT value FROM meta WHERE key='generated_at'").fetchone() or [None])[0]
        client_fill = fill_client_names(con, t.get("client_names") or {}, f"wago@{BUILD_SHORT}", bid)
        con.commit()
        stats = {"pvp_rank_ko": pvp_fill, "client_name_ko": client_fill, "items_updated": upd, "items_inserted": ins, "items_icon_only_filled": icon_upd,
                 "items_attrs_updated": attr_upd, "items_inventory_type_from_item": inv_upd,
                 "quality_null_before_attrs": quality_before, "quality_null_after_attrs": quality_after,
                 "level_overrides": level_audit, "class_overrides": class_audit, "item_hotfix": hotfix_fill,
                 "class_null_before": class_null, "class_null_after": class_null_after}
    finally:
        con.close()
    return stats
