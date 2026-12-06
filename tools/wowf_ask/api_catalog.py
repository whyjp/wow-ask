"""계약 18.6: WoW 게임 API 카탈로그 (빌드 / 허용 판정 / 검색 / 갓존슨 대조).

    python -X utf8 tools/wowf_ask/api_catalog.py build [--ref forever] [--out data/ask/api]
    python -X utf8 tools/wowf_ask/api_catalog.py coverage --godjohnson <AddOns 폴더>
    python -X utf8 tools/wowf_ask/api_catalog.py search <질의> [--ns C_Map]

표준 라이브러리만 쓴다. 다운로드는 외부 CLI `gh`를 subprocess로 호출한다.
받은 문서 파일은 신뢰할 수 없는 데이터다. Lua로 실행하지 않고 아래의 자체 파서(리터럴 전용)로 읽는다.
허용 규칙(`is_allowed`)은 애드온(Lua) 구현의 기준이다. 규칙을 바꾸면 API_RULES.md와 애드온을 함께 고친다.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import math
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import wask.wask_paths as wask_paths

HERE = Path(__file__).resolve().parent
REPO_ROOT = wask_paths.DEV_REPO
DEFAULT_OUT = wask_paths.Paths.dev().api_dir
DEFAULT_CATALOG = DEFAULT_OUT / "catalog.json"
SOURCE_REPO = "Gethe/wow-ui-source"
DOC_DIR = "Interface/AddOns/Blizzard_APIDocumentationGenerated/"
CATALOG_VERSION = 1

# ---------------------------------------------------------------- 허용 규칙 (18.2)

FORMAT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)?$")
# 18.2-1. 함수 이름(점 뒤 부분)에 적용
NAME_PREFIX_RE = re.compile(r"^(Get|Is|Has|Can|Does|Find|Num|Count|Lookup|Unit|RequestLoad)")
# 18.2-3. 전체 이름(full)과 함수 이름 양쪽에 적용
BLOCK_PREFIXES = (
    "UnitName", "UnitFullName", "GetUnitName", "UnitGUID", "GetRealmName", "GetNormalizedRealmName",
    "GetGuild", "GuildRoster", "C_GuildInfo", "C_FriendList", "C_BattleNet", "BNGet", "GetFriendInfo",
    "GetInbox", "GetSendMail", "C_Mail", "C_ChatInfo", "GetChat", "ChatFrame", "GetAuction",
    "C_AuctionHouse", "GetTrade", "C_Club", "C_Calendar", "GetPlayerInfoByGUID", "GetAccount",
    "C_Social", "C_AccountInfo", "GetNumFriends", "C_Contacts", "C_LFGList.GetSearchResultInfo",
    "GetBattlefield", "GetPlayerFacing",
    # 18.2-3 확장: 다른 플레이어 정보 노출을 막는다. C_EncounterJournal은 넣지 않는다.
    "C_PvP", "C_RecentAllies", "C_Commentator", "C_PartyInfo", "C_LFGInfo", "C_ClubFinder", "C_SocialQueue",
    "C_Reporting", "C_TTSSettings", "C_VoiceChat", "C_WowTokenPublic", "C_StoreSecure",
    # 18.2-3 확장(식별 계통): 파티·공격대원·다른 플레이어 이름, 매크로 본문, 채널 이름, 툴팁(제작자 이름)을 돌려줄 수 있는 것.
    "GetRaidRoster", "GetMasterLoot", "GetSummonConfirm", "GetPetition", "GetWho", "GetIgnore",
    "C_LootHistory.GetPlayerInfo", "GetMacro", "GetChannel", "C_TooltipInfo",
    # 식별 계통 2차: 그룹 찾기 검색 결과·내 공고 설명, 쐐기 기록 파티원, 투기장 팀, 사용자가 붙인 이름(장비 세트, 편집 모드 배치), GM 문의
    "C_LFGList.GetSearchResult", "C_LFGList.GetActiveEntryInfo", "C_MythicPlus.GetWeeklyBestForMap",
    "C_MythicPlus.GetSeasonBestForMap", "GetArenaTeam", "GetEquipmentSetInfo", "C_EditMode.GetLayouts", "GetGMTicket",
)
# R5b: 값을 돌려주는 조회(Get/Find/Lookup) 함수 이름에 식별 낱말이 있으면 카탈로그 유무와 무관하게 거부한다.
# 카탈로그에 없는 전역 함수(GetAutoCompleteResults, GetInspectGuildInfo, C_LFGList.GetApplicantMemberInfo ...)를 막는 구조 규칙이다.
# Is/Has/Can(불리언)은 이름을 돌려주지 않으므로 대상이 아니다. Member/Player/Name 은 일반 조회와 겹쳐 넣지 않는다(필드 규칙 R10b 가 맡는다).
IDENT_NAME_WORDS = ("Guild", "Realm", "Leader", "Roster", "Applicant", "Owner", "Author", "Sender", "Petition",
                    "Neighborhood", "AutoComplete", "Inspect")
IDENT_NAME_RE = re.compile(r"^(Get|Find|Lookup).*(" + "|".join(IDENT_NAME_WORDS) + ")")
# R5b 예외: 부분 문자열 일치가 식별과 무관한 이름을 잘못 거르는 경우만 전체 이름(full)이 정확히 같을 때 면제한다.
# 낱말 경계 일치로 바꾸지 않는 이유: Leader+Board 처럼 낱말이 그대로 들어 있어 경계로는 못 구분하고, 경계 일치는
# 풀리는 범위가 넓어 확인 못 한 이름(GetGuilds, GetOwnership ...)까지 통과시킨다. 아래 이름만 푼다(나머지는 보수적으로 거부).
#  - GetQuestLogLeaderBoard, GetNumQuestLeaderBoards: 퀘스트 목표 진행(LeaderBoard = 목표 줄) 조회, 사람과 무관
#  - GetInspectSpecialization, C_SpecializationInfo.GetInspectSpecialization: 전문화 번호(숫자)만 돌려준다
# 면제는 R5b 에만 적용한다. R4 차단 접두, 인자 규칙(다른 유닛 거부), R10b 는 그대로 걸린다. Lua 쪽 목록과 같아야 한다.
IDENT_NAME_EXCEPT = ("GetQuestLogLeaderBoard", "GetNumQuestLeaderBoards", "GetInspectSpecialization",
                     "C_SpecializationInfo.GetInspectSpecialization")
# R10b: 카탈로그 반환 구조(구조체 재귀)에 식별 필드가 있는 함수. 빌드가 flags.identityFields 로 표시하고,
# gen_rpc_deny.py 가 같은 판정으로 api_deny_ident.json(백엔드)과 Query/RpcDeny.lua 의 RPC_DENY_IDENT(애드온)를 만든다.
IDENT_FIELD_WORDS = ("guild", "realm", "leader", "owner", "member", "comment", "author", "sender", "player", "target")
STRING_TYPES = frozenset({"string", "cstring", "stringView"})
# 필드 규칙의 예외(오탐). 식별 정보가 아닌 이름을 돌려준다.
IDENT_FIELD_EXCEPT = {
    "C_PlayerInfo.GetPlayerCharacterData": "characterData.name 은 종족 이름",
    "C_Garrison.GetTalentInfo": "playerConditionReason 은 조건 안내문",
    "C_Garrison.GetTalentTreeInfo": "playerConditionReason 은 조건 안내문",
    "C_Soulbinds.GetNode": "playerConditionReason 은 조건 안내문",
    "C_Soulbinds.GetSoulbindData": "playerConditionReason 은 조건 안내문",
    "C_Soulbinds.GetTree": "playerConditionReason 은 조건 안내문",
    "C_CovenantPreview.GetCovenantInfoForPlayerChoiceResponseID": "성약·영혼결속·특성 이름",
    "C_Map.GetMapGroupMembersInfo": "info.name 은 지도 층 이름",
    "C_ArtifactUI.GetArtifactXPRewardTargetInfo": "name 은 유물 이름",
}


def _load_ident_deny() -> frozenset:
    try:
        data = json.loads((HERE / "api_deny_ident.json").read_text(encoding="utf-8"))
        return frozenset(n for n in data if isinstance(n, str))
    except (OSError, ValueError):
        return frozenset()


IDENT_DENY = _load_ident_deny()
# CVar 읽기(GetCVar, GetCVarBool, GetCVarDefault, GetCVarInfo ...)는 허용 목록의 이름만 통과한다(소문자 비교).
# accountName, realmName, lastCharacterIndex, portal 같은 식별 CVar 는 목록에 없으므로 거부된다.
CVAR_ALLOW = frozenset(n.lower() for n in (
    "uiScale", "useUiScale", "nameplateShowAll", "nameplateShowEnemies", "nameplateShowFriends",
    "raidFramesDisplayClassColor", "softTargetEnemy", "softTargetFriend", "softTargetInteract", "targetFrameBuffs",
    "autoLootDefault", "autoQuestWatch", "autoQuestProgress", "showQuestTrackingTooltips", "instantQuestText",
    "cameraDistanceMaxZoomFactor", "Sound_EnableAllSound", "Sound_EnableMusic", "textLocale", "audioLocale",
    "showTargetOfTarget", "UnitNameOwn", "UnitNameNPC", "rotateMinimap", "lootUnderMouse"))
BLOCK_RE = re.compile(r"^(" + "|".join(re.escape(p) for p in BLOCK_PREFIXES) + r")")
# 임의 코드 실행 경로. 형식·이름 규칙으로도 대부분 걸리지만 명시적으로 막는다(R2).
FORBIDDEN_PARTS = frozenset({"_G", "loadstring", "load", "RunScript", "getfenv", "setfenv", "rawget",
                             "rawset", "getmetatable", "setmetatable", "pcall", "xpcall", "securecall",
                             "hooksecurefunc", "dofile", "require"})
ALLOWED_ENVIRONMENTS = frozenset({"All", "Client"})
SELF_UNITS = frozenset({"player", "pet"})
MAX_STR = 80
MAX_ARRAY = 20
# 다른 유닛 토큰(R9c). 문자열 전체가 유닛 토큰일 때만 거부한다(CVar 이름 "nameplateShowAll" 등은 통과).
# 판정: 소문자로 바꾼 뒤 끝의 "target"을 반복해서 떼고, 남은 것이 아래 단독 토큰이거나 (숫자 필수 토큰 + 숫자)이면
# 다른 유닛. "target"을 하나라도 뗐다면 player/pet 이라도 다른 유닛(playertarget). Lua로 같은 절차를 옮긴다.
UNIT_WORDS = frozenset({"focus", "mouseover", "npc", "vehicle", "softenemy", "softfriend", "softinteract",
                        "questnpc", "anyenemy", "anyfriend", "anyinteract", "spectated"})
UNIT_INDEXED = ("partypet", "party", "raidpet", "raid", "arenapet", "arena", "boss", "nameplate", "spectateda",
                "spectatedb")
GUID_RE = re.compile(r"^(Player|Creature|Pet|GameObject|Vehicle|Vignette|Item|BattlePet|Cast|Corpse|"
                     r"Instance|Follower|Scenario)-[0-9]")
# R9b: 카탈로그 인자 형식이나 이름이 유닛을 뜻하는 자리
UNIT_ARG_TYPES = frozenset({"UnitToken", "UnitTokenRestrictedForAddOns", "UnitTokenPvPRestrictedForAddOns",
                            "UnitTokenNamePlate", "UnitTokenVariant", "uiUnit", "WOWGUID"})
UNIT_ARG_NAMES = frozenset({"unit", "unittoken", "unitname", "unitstring", "unittokenstring", "unitguid", "guid"})


def _norm_args(args):
    if args is None:
        return []
    if isinstance(args, tuple):
        args = list(args)
    return args


def _looks_other_unit(s: str) -> bool:
    if GUID_RE.match(s):
        return True
    low = s.lower()
    stripped = False
    while low.endswith("target"):
        low = low[:-6]
        stripped = True
    if low == "":  # target, targettarget
        return stripped
    if low in SELF_UNITS:
        return stripped  # playertarget, pettarget
    if low in UNIT_WORDS:
        return True
    for p in UNIT_INDEXED:
        if low.startswith(p) and low[len(p):].isdigit() and len(low) - len(p) <= 2:
            return True
    return False


def check_args(name: str, entry: dict | None, args) -> tuple[bool, str]:
    """18.2-4 인자 규칙 + 다른 유닛 거부. 통과하면 (True, "ok")."""
    args = _norm_args(args)
    if not isinstance(args, list):
        return False, "arg_type:args_not_list"
    for i, a in enumerate(args):
        if a is None or isinstance(a, bool):
            continue
        if isinstance(a, (int, float)):
            if isinstance(a, float) and not math.isfinite(a):
                return False, f"arg_type:{i + 1}"
            continue
        if isinstance(a, str):
            if len(a) > MAX_STR:
                return False, f"arg_string_len:{i + 1}"
            continue
        if isinstance(a, list):
            if len(a) > MAX_ARRAY:
                return False, f"arg_array_len:{i + 1}"
            for v in a:
                if isinstance(v, bool) or not isinstance(v, (int, float)) or \
                        (isinstance(v, float) and not math.isfinite(v)):
                    return False, f"arg_table:{i + 1}"
            continue
        if isinstance(a, dict):
            return False, f"arg_table:{i + 1}"
        return False, f"arg_type:{i + 1}"
    # 다른 유닛 인자 거부
    if name.startswith("Unit"):
        if not args or not isinstance(args[0], str) or args[0].lower() not in SELF_UNITS:
            return False, "other_unit:1"
    if entry:
        for i, spec in enumerate(entry.get("args") or []):
            is_unit = spec.get("type") in UNIT_ARG_TYPES or str(spec.get("name", "")).lower() in UNIT_ARG_NAMES
            if is_unit and i < len(args) and args[i] is not None:
                v = args[i]
                if not isinstance(v, str) or v.lower() not in SELF_UNITS:
                    return False, f"other_unit:{i + 1}"
    for i, a in enumerate(args):
        if isinstance(a, str) and _looks_other_unit(a):
            return False, f"other_unit:{i + 1}"
    return True, "ok"


def is_allowed(full_name, entry: dict | None = None, args=None) -> tuple[bool, str]:
    """순수 함수. 18.2 허용 규칙 기준 구현(애드온 Lua 구현과 같은 순서·같은 결과).

    entry: 카탈로그 항목(없으면 None, 카탈로그 밖 함수는 이름·인자 규칙만 적용하고 "ok:uncataloged").
    args: None이면 인자 검사 생략(카탈로그 빌드 시). 리스트면 인자 규칙까지 검사.
    반환 reason은 "코드" 또는 "코드:세부". 코드 목록은 API_RULES.md.
    """
    if not isinstance(full_name, str) or not FORMAT_RE.match(full_name):
        return False, "format"
    parts = full_name.split(".")
    if any(p in FORBIDDEN_PARTS for p in parts):
        return False, "forbidden_path"
    name = parts[-1]
    if not NAME_PREFIX_RE.match(name):
        return False, "name_pattern"
    m = BLOCK_RE.match(full_name) or BLOCK_RE.match(name)
    if m:
        return False, "blocked:" + m.group(1)
    if name.startswith("Unit") and "Name" in name:
        return False, "unit_name"
    if full_name not in IDENT_NAME_EXCEPT and IDENT_NAME_RE.match(name):
        return False, "ident_name"
    if name.startswith("GetCVar") and args is not None:
        a1 = args[0] if isinstance(args, list) and args else None
        if not isinstance(a1, str) or a1.lower() not in CVAR_ALLOW:
            return False, "cvar_not_allowed"
    if full_name in IDENT_DENY or (entry and (entry.get("flags") or {}).get("identityFields")):
        return False, "identity_field"
    if entry:
        flags = entry.get("flags") or {}
        if flags.get("restricted"):
            return False, "restricted"
        env = flags.get("environment") or "All"
        if env not in ALLOWED_ENVIRONMENTS:
            return False, "environment:" + str(env)
        if flags.get("guidOrPlayer"):  # R10 (백엔드 전용, 애드온은 deny_extra.json 목록으로 대신)
            return False, "guid_or_player"
    if args is not None:
        ok, why = check_args(name, entry, args)
        if not ok:
            return False, why
    return True, ("ok" if entry else "ok:uncataloged")


# ---------------------------------------------------------------- TTL 분류

TTL_SECONDS = {"static": 86400, "character": 300, "volatile": 0}
# static은 명시 목록만(틀린 static은 하루 묵은 답, 틀린 character는 라운드 하나 손해라 보수적으로 둔다).
# 캐릭터 상태가 섞이는 것(GetCurrencyInfo 보유량, GetAchievementInfo 완료 여부 등)은 넣지 않는다.
STATIC_NAMES = frozenset({"GetMapInfo", "GetSpellInfo", "GetItemInfo", "GetAtlasInfo", "GetItemInfoInstant",
                          "GetSpellName", "GetSpellTexture", "GetItemIconByID", "GetItemNameByID", "GetMapGroupID",
                          "GetMapChildrenInfo", "GetMapGroupMembersInfo", "GetAreaInfo", "GetMapArtID",
                          "GetMapLevels", "GetMapRectOnMap", "GetWorldPosFromMapPos", "GetMapPosFromWorldPos",
                          "GetTitleForQuestID", "GetItemSubClassInfo", "GetItemClassInfo", "GetClassInfo",
                          "GetRaceInfo", "GetCreatureFamilyInfo", "GetCreatureTypeInfo", "GetItemQualityColor",
                          "GetSpellLink", "GetItemLinkByGUID", "GetAtlasExists"})
STATIC_FULL_EXCLUDE = frozenset({"C_Item.GetItemLinkByGUID"})
VOLATILE_RE = re.compile(r"(Position|Time|Cooldown|Aura|Buff|Debuff|Combat|Health|Power|Casting|Cast|"
                         r"Threat|Speed|Facing|Latency|Framerate|Coords|BestMap|Zone|Moving|Mounted|"
                         r"Resting|Swimming|Flying|Falling|Charges|Range|Visible|InInstance)")
CHARACTER_NS = frozenset({"C_QuestLog", "C_Container", "C_CurrencyInfo", "C_Reputation", "C_MountJournal",
                          "C_PetJournal", "C_TradeSkillUI", "C_Professions", "C_ClassTalents", "C_Traits",
                          "C_SpecializationInfo", "C_PlayerInfo", "C_EquipmentSet", "C_Bank", "C_ToyBox",
                          "C_TransmogCollection", "C_AchievementInfo", "C_QuestInfoSystem", "C_Item"})


def ttl_class(ns: str, name: str, entry: dict | None = None) -> str:
    """이름 휴리스틱. 위치·시간·전투·버프·재사용 대기(volatile)가 정적 목록보다 우선한다."""
    full = f"{ns}.{name}" if ns else name
    if VOLATILE_RE.search(name):
        return "volatile"
    if name in STATIC_NAMES and full not in STATIC_FULL_EXCLUDE:
        return "static"
    if name.startswith("Unit") or name.startswith("GetQuestLog") or ns in CHARACTER_NS:
        return "character"
    return "character"


# ---------------------------------------------------------------- Lua 리터럴 파서 (실행하지 않음)

class LuaParseError(ValueError):
    pass


_TOKEN_RE = re.compile(r"""
    (?P<ws>\s+)
  | (?P<lcomment>--\[(?P<leq>=*)\[)
  | (?P<comment>--[^\n]*)
  | (?P<lstr>\[(?P<seq>=*)\[)
  | (?P<str>"(?:[^"\\\n]|\\[\s\S])*"|'(?:[^'\\\n]|\\[\s\S])*')
  | (?P<num>0[xX][0-9A-Fa-f]+|(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)
  | (?P<name>[A-Za-z_][A-Za-z0-9_]*)
  | (?P<op>[{}\[\]=,;.\-+*/%^:()])
""", re.VERBOSE)
_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "\\": "\\", '"': '"', "'": "'", "a": "\a", "b": "\b",
            "f": "\f", "v": "\v", "\n": "\n"}


def _unescape(body: str) -> str:
    out, i = [], 0
    while i < len(body):
        c = body[i]
        if c == "\\" and i + 1 < len(body):
            n = body[i + 1]
            if n.isdigit():
                j = i + 1
                while j < len(body) and j < i + 4 and body[j].isdigit():
                    j += 1
                out.append(chr(int(body[i + 1:j]) % 256))
                i = j
                continue
            out.append(_ESCAPES.get(n, n))
            i += 2
            continue
        out.append(c)
        i += 1
    return "".join(out)


def tokenize(src: str):
    pos, n = 0, len(src)
    while pos < n:
        m = _TOKEN_RE.match(src, pos)
        if not m:
            raise LuaParseError(f"bad char {src[pos]!r} at {pos}")
        kind = m.lastgroup
        if kind == "leq" or kind == "seq":
            kind = "lcomment" if m.group("lcomment") else "lstr"
        if kind == "lcomment" or kind == "lstr":
            eq = m.group("leq") if kind == "lcomment" else m.group("seq")
            close = "]" + eq + "]"
            end = src.find(close, m.end())
            if end < 0:
                raise LuaParseError("unterminated long bracket")
            if kind == "lstr":
                body = src[m.end():end]
                if body.startswith("\n"):
                    body = body[1:]
                yield ("str", body, pos)
            pos = end + len(close)
            continue
        text = m.group(0)
        pos = m.end()
        if kind in ("ws", "comment"):
            continue
        if kind == "str":
            yield ("str", _unescape(text[1:-1]), m.start())
        elif kind == "num":
            yield ("num", int(text, 16) if text[:2] in ("0x", "0X") else
                   (int(text) if re.fullmatch(r"\d+", text) else float(text)), m.start())
        elif kind == "name":
            yield ("name", text, m.start())
        else:
            yield ("op", text, m.start())
    yield ("eof", None, n)


class _Parser:
    def __init__(self, src: str):
        self.toks = list(tokenize(src))
        self.i = 0

    def peek(self, k=0):
        return self.toks[min(self.i + k, len(self.toks) - 1)]

    def next(self):
        t = self.toks[self.i]
        self.i = min(self.i + 1, len(self.toks) - 1)
        return t

    def expect(self, kind, val=None):
        t = self.next()
        if t[0] != kind or (val is not None and t[1] != val):
            raise LuaParseError(f"expected {val or kind} at {t[2]}, got {t[1]!r}")
        return t

    def value(self, depth=0):
        """값 하나. 상수 산술식(`Enum.A + Enum.B`, `X * Y`)은 계산하지 않고 {"$expr": 원문 근사}로 남긴다."""
        v = self.atom(depth)
        parts = None
        while self.peek()[0] == "op" and self.peek()[1] in ("+", "-", "*", "/", "%", "^"):
            op = self.next()[1]
            rhs = self.atom(depth)
            if parts is None:
                parts = [self._show(v)]
            parts += [op, self._show(rhs)]
        return {"$expr": " ".join(parts)} if parts else v

    @staticmethod
    def _show(v):
        if isinstance(v, dict):
            return v.get("$ref") or v.get("$expr") or "{}"
        return json.dumps(v)

    def atom(self, depth=0):
        if depth > 32:
            raise LuaParseError("nesting too deep")
        t = self.next()
        k, v = t[0], t[1]
        if k == "str" or k == "num":
            return v
        if k == "op" and v == "-":
            n = self.expect("num")
            return -n[1]
        if k == "op" and v == "{":
            return self.table(depth + 1)
        if k == "name":
            if v == "true":
                return True
            if v == "false":
                return False
            if v == "nil":
                return None
            # 이름 참조(Enum.X, Constants.Y): 값을 해석하지 않고 문자열로 남긴다
            ref = v
            while self.peek()[0] == "op" and self.peek()[1] == "." and self.peek(1)[0] == "name":
                self.next()
                ref += "." + self.next()[1]
            if self.peek()[0] == "op" and self.peek()[1] in ("(", ":"):
                raise LuaParseError(f"call expression not allowed at {t[2]}")
            return {"$ref": ref}
        raise LuaParseError(f"unexpected {v!r} at {t[2]}")

    def table(self, depth):
        arr, rec = [], {}
        while True:
            t = self.peek()
            if t[0] == "op" and t[1] == "}":
                self.next()
                break
            if t[0] == "name" and self.peek(1)[0] == "op" and self.peek(1)[1] == "=":
                self.next()
                self.next()
                rec[t[1]] = self.value(depth)
            elif t[0] == "op" and t[1] == "[":
                self.next()
                key = self.value(depth)
                self.expect("op", "]")
                self.expect("op", "=")
                rec[str(key)] = self.value(depth)
            else:
                arr.append(self.value(depth))
            t = self.peek()
            if t[0] == "op" and t[1] in (",", ";"):
                self.next()
            elif not (t[0] == "op" and t[1] == "}"):
                raise LuaParseError(f"expected , or }} at {t[2]}")
        if rec and arr:
            rec["$array"] = arr
            return rec
        return rec if rec else arr


def parse_doc(src: str) -> dict:
    """문서 파일 하나에서 `local X = { ... }` 첫 테이블만 파싱(뒤의 문장은 무시)."""
    p = _Parser(src)
    while True:
        t = p.next()
        if t[0] == "eof":
            raise LuaParseError("no table")
        if t[0] == "name" and t[1] == "local" and p.peek()[0] == "name" and p.peek(1)[:2] == ("op", "="):
            p.next()
            p.next()
            p.expect("op", "{")
            tbl = p.table(1)
            if not isinstance(tbl, dict):
                raise LuaParseError("top-level table is not a record")
            return tbl


# ---------------------------------------------------------------- 카탈로그 항목 생성

FLAG_KEYS = {  # 이름을 바꿔 싣는 문서 키. 나머지 키(Requires*, SecretWhen* 등)는 첫 글자만 소문자로 그대로 싣는다
    "HasRestrictions": "restricted", "SecretArguments": "secretArgs", "SecretReturns": "secretReturns",
    "MayReturnNothing": "mayReturnNothing", "IsProtectedFunction": "protected",
}
NON_FLAG_KEYS = frozenset({"Name", "Type", "Arguments", "Returns", "Documentation", "Namespace", "Environment"})


def _fields(lst) -> list[dict]:
    out = []
    for f in lst if isinstance(lst, list) else []:
        if not isinstance(f, dict):
            continue
        d = {"name": str(f.get("Name", "")), "type": str(f.get("Type", "")), "nilable": bool(f.get("Nilable", False))}
        if f.get("InnerType"):
            d["inner"] = str(f["InnerType"])
        if "Default" in f and not isinstance(f["Default"], (dict, list)):
            d["default"] = f["Default"]
        out.append(d)
    return out


def _first_doc(doc) -> str:
    if isinstance(doc, list):
        doc = " ".join(str(x) for x in doc if isinstance(x, str))
    if not isinstance(doc, str) or not doc.strip():
        return ""
    s = doc.strip()
    m = re.search(r"(?<=[.!?])\s", s)
    if m:
        s = s[:m.start()]
    return s[:200]


def entries_from_doc(doc: dict) -> tuple[list[dict], list[str], dict]:
    sys_ns = doc.get("Namespace") if isinstance(doc.get("Namespace"), str) else ""
    sys_env = doc.get("Environment") if isinstance(doc.get("Environment"), str) else "All"
    entries = []
    # ScriptObject 문서(위젯 메서드 frame:GetWidth 등)는 전역 함수가 아니므로 함수 목록에서 뺀다
    fns = [] if doc.get("Type") == "ScriptObject" else (doc.get("Functions") or [])
    for fn in fns:
        if not isinstance(fn, dict) or not isinstance(fn.get("Name"), str):
            continue
        name = fn["Name"]
        ns = fn["Namespace"] if isinstance(fn.get("Namespace"), str) else sys_ns  # 함수별 Namespace가 우선
        full = f"{ns}.{name}" if ns else name
        flags = {"restricted": bool(fn.get("HasRestrictions", False)),
                 "environment": fn["Environment"] if isinstance(fn.get("Environment"), str) else sys_env}
        for k, v in fn.items():
            if k in NON_FLAG_KEYS or k == "HasRestrictions":
                continue
            fk = FLAG_KEYS.get(k) or (k[:1].lower() + k[1:])
            flags[fk] = v if isinstance(v, (str, bool, int, float)) else json.dumps(v, ensure_ascii=False)
        e = {"ns": ns, "name": name, "full": full, "args": _fields(fn.get("Arguments")),
             "returns": _fields(fn.get("Returns")), "flags": flags, "doc": _first_doc(fn.get("Documentation"))}
        ok, why = is_allowed(full, e)
        e["allowed"], e["reason"] = ok, why
        e["ttl_class"] = ttl_class(ns, name, e)
        entries.append(e)
    events = [ev["LiteralName"] if isinstance(ev.get("LiteralName"), str) else ev.get("Name")
              for ev in doc.get("Events") or [] if isinstance(ev, dict) and ev.get("Name")]
    tables = {}
    for t in doc.get("Tables") or []:
        if isinstance(t, dict) and isinstance(t.get("Name"), str):
            tables[t["Name"]] = {"type": str(t.get("Type", "")), "fields": _fields(t.get("Fields"))}
    return entries, [str(e) for e in events], tables


R10_ARG_TYPES = frozenset({"WOWGUID", "PlayerLocation"})
R10_ARG_NAMES = ("unitname", "playername", "charactername", "fullname", "guid", "playerlocation")
R10_RET_TYPES = frozenset({"WOWGUID"})


def guid_or_player(e: dict, tables: dict) -> bool:
    """R10: 반환(구조체 필드까지 재귀) 어디에든 WOWGUID가 있거나, 인자가 이름/GUID/PlayerLocation이면 True."""
    for a in e.get("args", []):
        if a.get("type") in R10_ARG_TYPES or a.get("inner") in R10_ARG_TYPES:
            return True
        low = str(a.get("name", "")).lower()
        if any(k in low for k in R10_ARG_NAMES):
            return True
    seen: set[str] = set()

    def has_guid(fields, depth):
        for f in fields:
            t = f.get("inner") or f.get("type")
            if f.get("type") in R10_RET_TYPES or t in R10_RET_TYPES:
                return True
            st = tables.get(t)
            if st and st.get("type") == "Structure" and t not in seen and depth < 6:
                seen.add(t)
                if has_guid(st.get("fields", []), depth + 1):
                    return True
        return False
    return has_guid(e.get("returns", []), 0)


def _is_string_field(f: dict) -> bool:
    t = f.get("inner") or f.get("type")
    return f.get("type") in STRING_TYPES or t in STRING_TYPES or str(t).startswith("kstring")


def identity_fields(e: dict, tables: dict) -> list[str]:
    """R10b: 반환 구조(구조체 재귀)에서 식별 필드 경로(소문자)를 모은다.
    문자열 필드 이름에 식별 낱말이 있거나, 이름에 realm 이 있거나(형식 무관, realmID 포함),
    문자열 필드 name/fullName 의 상위 필드 또는 함수 이름에 식별 낱말이 있으면 해당한다."""
    fn_ident = any(w in str(e.get("name", "")).lower() for w in IDENT_FIELD_WORDS)
    hits: list[str] = []

    def walk(fields, anc, seen, depth):
        for f in fields:
            low = str(f.get("name", "")).lower()
            s = _is_string_field(f)
            if (s and any(w in low for w in IDENT_FIELD_WORDS)) or "realm" in low or (
                    s and low in ("name", "fullname") and (fn_ident or any(any(w in a for w in IDENT_FIELD_WORDS) for a in anc))):
                hits.append(".".join(anc + [low]))
            t = f.get("inner") or f.get("type")
            st = tables.get(t)
            if st and st.get("type") == "Structure" and t not in seen and depth < 6:
                walk(st.get("fields", []), anc + [low], seen | {t}, depth + 1)
    walk(e.get("returns", []), [], frozenset(), 0)
    return hits


def deny_ident(cat: dict) -> list[str]:
    """R10b 목록: 이름 규칙(R1~R5b)과 CVar 규칙은 통과하지만 반환 필드가 식별 계통인 함수(예외 제외). 정렬."""
    tables = cat.get("tables") or {}
    out = []
    for e in cat.get("functions", []):
        full = e.get("full")
        if not isinstance(full, str) or full in IDENT_FIELD_EXCEPT:
            continue
        ok, why = _name_rules(full)
        if ok and identity_fields(e, tables):
            out.append(full)
    return sorted(set(out))


def _name_rules(full: str) -> tuple[bool, str]:
    """카탈로그·인자·생성 목록 없이 이름 규칙(R1~R5b)만 본 판정."""
    global IDENT_DENY
    saved, IDENT_DENY = IDENT_DENY, frozenset()
    try:
        return is_allowed(full, None, None)
    finally:
        IDENT_DENY = saved


def deny_extra(cat: dict) -> list[str]:
    """애드온용 R10 목록: R1~R7은 통과하고 R10에만 걸린 함수의 full 이름(정렬)."""
    return sorted(e["full"] for e in cat.get("functions", []) if e.get("reason") == "guid_or_player")


def build_catalog_from_sources(sources: dict[str, str], meta: dict | None = None) -> tuple[dict, dict]:
    """{파일명: 소스} → (catalog dict, 보고서). 파일 하나의 파싱 실패는 건너뛴다."""
    funcs, events, tables, failed, dup = {}, [], {}, {}, []
    for fname in sorted(sources):
        try:
            doc = parse_doc(sources[fname])
            ents, evs, tbs = entries_from_doc(doc)
        except (LuaParseError, RecursionError) as ex:
            failed[fname] = str(ex)[:200]
            continue
        for e in ents:
            if e["full"] in funcs:
                dup.append(e["full"])
                continue
            funcs[e["full"]] = e
        events.extend(evs)
        for k, v in tbs.items():
            tables.setdefault(k, v)
    for e in funcs.values():  # R10은 다른 문서의 구조체까지 봐야 하므로 전체 수집 뒤에 판정
        if guid_or_player(e, tables):
            e["flags"]["guidOrPlayer"] = True
        if e["full"] not in IDENT_FIELD_EXCEPT and identity_fields(e, tables):
            e["flags"]["identityFields"] = True
        e["allowed"], e["reason"] = is_allowed(e["full"], e)
    cat = dict(meta or {})
    cat.update({"version": CATALOG_VERSION, "functions": sorted(funcs.values(), key=lambda e: e["full"]),
                "events": sorted(set(events)), "tables": tables})
    report = {"files": len(sources), "parsed": len(sources) - len(failed), "failed": failed,
              "functions": len(funcs), "allowed": sum(1 for e in funcs.values() if e["allowed"]),
              "guid_or_player": len(deny_extra(cat)), "duplicate_count": len(dup), "duplicates": dup[:30], "events": len(cat["events"])}
    return cat, report


# ---------------------------------------------------------------- 다운로드 (gh CLI)

SAFE_BASENAME_RE = re.compile(r"^[A-Za-z0-9_.\-]+\.lua$")


def git_blob_sha(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def _gh_json(path: str):
    r = subprocess.run(["gh", "api", path], capture_output=True, timeout=120)
    if r.returncode != 0:
        raise RuntimeError(f"gh api {path} failed: {r.stderr.decode('utf-8', 'replace')[:300]}")
    return json.loads(r.stdout.decode("utf-8"))


def _fetch_file(sha_ref: str, path: str, blob_sha: str) -> bytes:
    d = _gh_json(f"repos/{SOURCE_REPO}/contents/{path}?ref={sha_ref}")
    content = d.get("content") if isinstance(d, dict) else None
    if not content:  # 1MB 초과 등: blob API로 대체
        d = _gh_json(f"repos/{SOURCE_REPO}/git/blobs/{blob_sha}")
        content = d.get("content", "")
    return base64.b64decode(content)


def build(ref: str = "forever", out: Path = DEFAULT_OUT, workers: int = 6, log=print) -> dict:
    t0 = time.time()
    out = Path(out)
    raw = out / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    commit = _gh_json(f"repos/{SOURCE_REPO}/commits/{ref}")["sha"]
    tree = _gh_json(f"repos/{SOURCE_REPO}/git/trees/{commit}?recursive=1")
    if tree.get("truncated"):
        log("경고: tree 응답이 잘렸다(truncated)")
    items = [t for t in tree["tree"] if t.get("type") == "blob" and t["path"].startswith(DOC_DIR)
             and t["path"].endswith(".lua")]
    todo, sources, skipped = [], {}, 0
    for t in items:
        base = t["path"][len(DOC_DIR):]
        if "/" in base or not SAFE_BASENAME_RE.match(base):
            skipped += 1
            continue
        p = raw / base
        if p.is_file() and git_blob_sha(p.read_bytes()) == t["sha"]:
            continue
        todo.append((t, p))
    done, errors = [0], []

    def work(job):
        t, p = job
        try:
            data = _fetch_file(commit, t["path"], t["sha"])
            if git_blob_sha(data) != t["sha"]:
                raise RuntimeError("sha mismatch")
            tmp = p.with_name(p.name + ".tmp")
            tmp.write_bytes(data)
            tmp.replace(p)
        except Exception as ex:  # noqa: BLE001 - 파일 단위 실패는 보고만
            errors.append(f"{t['path']}: {ex}")
        done[0] += 1
        sys.stderr.write(f"\r다운로드 {done[0]}/{len(todo)}")
        sys.stderr.flush()

    if todo:
        with ThreadPoolExecutor(max_workers=workers) as ex:
            list(ex.map(work, todo))
        sys.stderr.write("\n")
    for t in items:
        p = raw / t["path"][len(DOC_DIR):]
        if p.is_file():
            sources[p.name] = p.read_bytes().decode("utf-8", "replace")
    meta = {"repo": SOURCE_REPO, "ref": ref, "sha": commit, "generated": time.strftime("%Y-%m-%dT%H:%M:%S")}
    cat, report = build_catalog_from_sources(sources, meta)
    tmp = out / "deny_extra.json.tmp"
    tmp.write_text(json.dumps(deny_extra(cat), indent=0), encoding="utf-8")
    tmp.replace(out / "deny_extra.json")
    (out / "SOURCE.txt").write_text(f"{SOURCE_REPO}@{ref} {commit}\n", encoding="utf-8")
    tmp = out / "catalog.json.tmp"
    tmp.write_text(json.dumps(cat, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(out / "catalog.json")
    report.update({"commit": commit, "downloaded": len(todo) - len(errors), "download_errors": errors,
                   "skipped_names": skipped, "seconds": round(time.time() - t0, 1)})
    return report


# ---------------------------------------------------------------- 카탈로그 읽기 / 검색

_cat_cache: dict[str, tuple[float, dict]] = {}


def load_catalog(path=DEFAULT_CATALOG) -> dict:
    p = Path(path)
    key = str(p.resolve())
    mt = p.stat().st_mtime
    hit = _cat_cache.get(key)
    if hit and hit[0] == mt:
        return hit[1]
    cat = json.loads(p.read_text(encoding="utf-8"))
    cat["_index"] = {e["full"]: e for e in cat.get("functions", [])}
    _cat_cache[key] = (mt, cat)
    return cat


def _as_catalog(catalog) -> dict:
    if catalog is None:
        return load_catalog(DEFAULT_CATALOG)
    if isinstance(catalog, (str, Path)):
        return load_catalog(catalog)
    if "_index" not in catalog:
        catalog["_index"] = {e["full"]: e for e in catalog.get("functions", [])}
    return catalog


def lookup(full: str, catalog=None) -> dict | None:
    return _as_catalog(catalog)["_index"].get(full)


def signature(e: dict) -> str:
    args = ", ".join(a["name"] + ("?" if a.get("nilable") else "") for a in e.get("args", []))
    s = f"{e['full']}({args})"
    rets = ", ".join(r["name"] for r in e.get("returns", []))
    return s + (f" → {rets}" if rets else "")


def _words(s: str) -> list[str]:
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", s)
    return [w for w in re.split(r"[^A-Za-z0-9가-힣]+", s.lower()) if w]


# 검색 동의어(계약 21): 질의 낱말이 이름에 없을 때만 대체 낱말로 낮은 점수를 준다. 허용 판정과는 무관하다.
SEARCH_SYNONYMS = {
    "location": ("waypoint", "poi"), "locations": ("waypoint", "poi"), "where": ("waypoint", "poi"),
    "coordinates": ("waypoint", "poi"), "coordinate": ("waypoint", "poi"), "coords": ("waypoint", "poi"),
    "pin": ("waypoint", "poi"), "pins": ("waypoint", "poi"), "destination": ("waypoint",),
    "objective": ("objectives",), "goal": ("objectives",),
    "퀘스트": ("quest",), "위치": ("waypoint", "poi"), "좌표": ("waypoint", "poi"), "목표": ("objectives", "waypoint"),
    "지도": ("map",),
}


def search(query: str, ns: str | None = None, limit: int = 20, catalog=None) -> list[dict]:
    """허용되는 함수만 이름·설명 키워드 점수로 검색. 항목: {full, sig, doc, ttl_class, score}."""
    cat = _as_catalog(catalog)
    limit = max(1, min(int(limit or 20), 20))
    q = query.strip().lower() if isinstance(query, str) else ""
    toks = set(_words(query or "")) | ({q} if q and " " not in q else set())
    res = []
    for e in cat.get("functions", []):
        if not e.get("allowed"):
            continue
        if ns and e["ns"].lower() != ns.lower():
            continue
        name_l, full_l = e["name"].lower(), e["full"].lower()
        full_w = set(_words(e["full"].replace("C_", "")))
        doc_l = (e.get("doc") or "").lower()
        fields_l = " ".join(f["name"].lower() for f in e.get("args", []) + e.get("returns", []))
        score = 0
        if q and (q == name_l or q == full_l):
            score += 20
        hit_all = bool(toks)
        for t in toks:
            if t in full_w:
                score += 6
            elif t in name_l:
                score += 4
            elif t in full_l:
                score += 3
            elif any(s in full_w for s in SEARCH_SYNONYMS.get(t, ())):
                score += 5  # 동의어 일치는 정확 일치(6)보다 낮게
            elif any(s in name_l for s in SEARCH_SYNONYMS.get(t, ())):
                score += 3
            else:
                hit_all = False
            if t in doc_l:
                score += 2
            if t in fields_l:
                score += 1
        if hit_all and len(toks) > 1:
            score += 5
        if not toks and ns:
            score = 1
        if score > 0:
            res.append((score, e))
    res.sort(key=lambda x: (-x[0], len(x[1]["full"]), x[1]["full"]))
    return [{"full": e["full"], "sig": signature(e), "doc": e.get("doc", ""), "ttl_class": e["ttl_class"],
             "score": s} for s, e in res[:limit]]


# ---------------------------------------------------------------- 갓존슨 대조 (읽기 전용)

NS_CALL_RE = re.compile(r"\b(C_[A-Za-z]+\.[A-Z][A-Za-z]+)")  # 함수 이름은 대문자 시작(파일명 C_left.tga 제외)
GLOBAL_CALL_RE = re.compile(r"(?<![.:\w])((?:Get|Is|Has|Unit)[A-Z][A-Za-z]+)\(")
DEF_RE = re.compile(r"(?:function\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(|(?<![.:\w])([A-Za-z_][A-Za-z0-9_]*)\s*=\s*function\b)")


def coverage(addons_dir, catalog=None) -> dict:
    root = Path(addons_dir) / "GodJohnsonGoldBorder"
    if not root.is_dir():
        raise FileNotFoundError(str(root))
    cat = _as_catalog(catalog)
    calls: dict[str, int] = {}
    defined: set[str] = set()
    files = sorted(root.rglob("*.lua"))
    for f in files:
        text = f.read_text(encoding="utf-8", errors="replace")
        text = re.sub(r"--[^\n]*", "", text)  # 주석 제거(문자열 안의 --는 드묾, 대략치)
        for m in DEF_RE.finditer(text):
            defined.add(m.group(1) or m.group(2))
        for m in NS_CALL_RE.finditer(text):
            calls[m.group(1)] = calls.get(m.group(1), 0) + 1
        for m in GLOBAL_CALL_RE.finditer(text):
            calls[m.group(1)] = calls.get(m.group(1), 0) + 1
    for d in defined:
        calls.pop(d, None)
    in_cat, allowed, reasons, missing, missing_allowed = [], [], {}, [], 0
    for full in calls:
        e = cat["_index"].get(full)
        ok, why = is_allowed(full, e)
        if e:
            in_cat.append(full)
        else:
            missing.append(full)
            if ok:
                missing_allowed += 1
        if ok:
            allowed.append(full)
        else:
            code = why.split(":")[0] if not why.startswith("blocked") else why
            reasons[code] = reasons.get(code, 0) + 1
    by_count = lambda xs: sorted(xs, key=lambda k: (-calls[k], k))  # noqa: E731
    return {"files": len(files), "unique": len(calls), "in_catalog": len(in_cat),
            "allowed": len(allowed), "allowed_in_catalog": len([a for a in allowed if a in cat["_index"]]),
            "missing": len(missing), "missing_allowed": missing_allowed,
            "deny_reasons": dict(sorted(reasons.items(), key=lambda kv: -kv[1])),
            "top_allowed": [(k, calls[k]) for k in by_count(allowed)[:20]],
            "top_denied": [(k, calls[k], is_allowed(k, cat["_index"].get(k))[1])
                           for k in by_count([c for c in calls if c not in allowed])[:20]],
            "top_missing": [(k, calls[k]) for k in by_count(missing)[:20]]}


# ---------------------------------------------------------------- CLI

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="WoW API 카탈로그 (계약 18.6)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--ref", default="forever")
    b.add_argument("--out", default=str(DEFAULT_OUT))
    c = sub.add_parser("coverage")
    c.add_argument("--godjohnson", required=True, help="AddOns 폴더")
    c.add_argument("--catalog", default=str(DEFAULT_CATALOG))
    c.add_argument("--json", action="store_true")
    s = sub.add_parser("search")
    s.add_argument("query")
    s.add_argument("--ns")
    s.add_argument("--limit", type=int, default=20)
    s.add_argument("--catalog", default=str(DEFAULT_CATALOG))
    a = ap.parse_args(argv)
    if a.cmd == "build":
        rep = build(a.ref, Path(a.out))
        failed = rep.pop("failed")
        print(json.dumps(rep, ensure_ascii=False, indent=1))
        for k, v in list(failed.items())[:20]:
            print(f"파싱 실패 {k}: {v}")
        return 0
    if a.cmd == "coverage":
        rep = coverage(a.godjohnson, a.catalog)
        if a.json:
            print(json.dumps(rep, ensure_ascii=False, indent=1))
            return 0
        print(f"파일 {rep['files']}개, 고유 API {rep['unique']}개")
        print(f"카탈로그에 있음 {rep['in_catalog']}, 허용 {rep['allowed']} (카탈로그 안 {rep['allowed_in_catalog']}), "
              f"카탈로그에 없음 {rep['missing']} (그중 이름 규칙상 허용 {rep['missing_allowed']})")
        print("거부 이유별:", ", ".join(f"{k}={v}" for k, v in rep["deny_reasons"].items()))
        for title, key in (("허용 상위", "top_allowed"), ("거부 상위", "top_denied"), ("카탈로그에 없음 상위", "top_missing")):
            print(f"-- {title}")
            for row in rep[key]:
                print("  " + "  ".join(str(x) for x in row))
        return 0
    for r in search(a.query, a.ns, a.limit, a.catalog):
        print(f"{r['score']:3d}  {r['sig']}  [{r['ttl_class']}]  {r['doc']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
