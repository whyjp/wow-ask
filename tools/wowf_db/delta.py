"""QuestieDB 포에버 델타 계층(Base + Traces + Fixes)을 읽어 기본 DB 행에 적용한다. Lua 는 실행하지 않는다.

적용 순서(QuestieDB docs/forever-delta-base.md, forever.md "Correction authoring"):
  raw base(data/Forever) -> legacy 클래식 보정(퀘스트 파일 하나만) -> generated delta-base(1302)
  -> traces(1402) -> quest relation traces(1403) -> authored forever*Fixes(1411).
  `LoadDynamic`(진영별 동적 보정)은 적용하지 않는다.
legacy 는 `Forever/legacy/classicQuestFixes.lua` 만 적용한다. 선택적 브레드크럼(`breadcrumbs`, `breadcrumbForQuestId`)과 그 퀘스트의
`preQuestSingle` 정정이 여기에 있어서다. 나머지 legacy 5개(NPC, 오브젝트, 아이템, 평판, itemStart)와 `LoadFactionFixes` 같은
함수 값은 읽지 않는다. legacy 의 빈 `objectivesText` 는 삭제로 읽지 않고 기본 DB 값을 유지한다(`LEGACY_KEEP_ON_EMPTY`). 기본 DB 에 없는 퀘스트 ID 의 legacy 항목은 새 행을 만들지 않고 건너뛴다(기본 행이 없는 퀘스트를 만들지 않는다).

의미(docs/adr/0016): 일반 필드는 스칼라 교체 또는 표 통째 교체이고 `{}` 는 삭제다. `<필드>_add` / `<필드>_remove` 는
목록/묶음/지역별 좌표 표에 값을 더하거나 뺀다. 이 모듈은 QuestieDB 필드 이름 그대로 레코드(dict)를 다루고,
build.transform 이 읽는 필드(USED)만 해석한다. 나머지 필드(objectives 등)는 무시하고 건수만 센다.

심볼(`zoneIDs.RIVERGLADES`, `raceIDs.A + raceIDs.B`, `sortKeys.CAMPING`, `npcRanks.ELITE`)은 QuestieDB src/corrections/enum
의 리터럴 표를 읽어 풀고, 못 풀면 그 필드만 비우고 목록으로 보고한다.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ASK_DIR = HERE.parent / "wowf_ask"
if str(ASK_DIR) not in sys.path:
    sys.path.insert(0, str(ASK_DIR))

from wask.api_catalog import LuaParseError, _Parser, _TOKEN_RE, _unescape  # noqa: E402  (재사용, 수정 금지)

CORR = "src/corrections/Forever/"
# 적용 순서대로. 값: 종류 -> 파일 목록(앞에서부터 적용)
LAYERS: list[tuple[str, dict[str, list[str]]]] = [
    ("legacy", {"quest": [CORR + "legacy/classicQuestFixes.lua"]}),
    ("delta", {"quest": [CORR + "generated/foreverBaseQuest.lua"], "npc": [CORR + "generated/foreverBaseNpc.lua"],
               "object": [CORR + "generated/foreverBaseObject.lua"], "item": [CORR + "generated/foreverBaseItem.lua"]}),
    ("traces", {"quest": [CORR + "traces/foreverQuestTraces.lua", CORR + "traces/foreverQuestRelationTraces.lua"],
                "npc": [CORR + "traces/foreverNpcTraces.lua"], "object": [CORR + "traces/foreverObjectTraces.lua"],
                "item": [CORR + "traces/foreverItemTraces.lua"]}),
    ("fixes", {"quest": [CORR + "foreverQuestFixes.lua"], "npc": [CORR + "foreverNPCFixes.lua"],
               "object": [CORR + "foreverObjectFixes.lua"], "item": [CORR + "foreverItemFixes.lua"]}),
]
ENUM_FILES = ["src/corrections/enum/zones.lua", "src/corrections/enum/quests.lua",
              "src/corrections/enum/npcs.lua", "src/corrections/enum/items.lua", "src/corrections/enum/expansions.lua"]
# 진영별 동적 트레이스(LoadDynamic): 정적 트레이스가 시작/종료 주체를 비워 둔 퀘스트의 양 진영 값을 합집합으로 더한다(apply_layers)
DYNAMIC_QUEST_TRACES = (CORR + "traces/foreverQuestDynamicTraces.lua", ("questFixesHorde", "questFixesAlliance"))
# legacy 계층에서 빈 값(`{}`)이 삭제로 읽히면 안 되는 필드. 클래식 영문 목표문을 지우는 항목이 있으나 포에버 기본 DB 의 목표문을 유지한다.
LEGACY_KEEP_ON_EMPTY = ("objectivesText",)
DELTA_FILES = [p for _n, per in LAYERS for ps in per.values() for p in ps] + [DYNAMIC_QUEST_TRACES[0]]
# 보정 파일 안의 함수 이름 접두(키 표 이름): `questKeys.name` 의 questKeys
KEY_TABLE = {"quest": "questKeys", "npc": "npcKeys", "object": "objectKeys", "item": "itemKeys"}

# build.transform 이 읽는 필드(QuestieDB 키 이름)
USED = {
    "quest": ("name", "startedBy", "finishedBy", "requiredLevel", "questLevel", "requiredRaces", "requiredClasses",
              "objectivesText", "triggerEnd", "sourceItemId", "preQuestGroup", "preQuestSingle", "nextQuestInChain",
              "zoneOrSort", "requiredMaxLevel", "specialFlags", "exclusiveTo", "objectives",
              "breadcrumbForQuestId", "breadcrumbs"),
    "npc": ("name", "subName", "minLevel", "maxLevel", "zoneID", "spawns", "rank", "friendlyToFaction", "npcFlags",
            "questStarts", "questEnds", "factionID", "waypoints"),
    "object": ("name", "zoneID", "spawns", "questStarts", "questEnds", "waypoints"),
    "item": ("name", "itemLevel", "requiredLevel", "class", "subClass", "startQuest", "npcDrops", "objectDrops",
             "itemDrops", "vendors", "questRewards", "teachesSpell"),
}
# 표 필드의 모양: list(ID 목록), groups(종류별 ID 목록 묶음), zonemap({zone: [[x,y],...]}), record(원자 값)
SHAPE = {
    "startedBy": "groups", "finishedBy": "groups", "preQuestGroup": "list", "preQuestSingle": "list", "exclusiveTo": "list", "breadcrumbs": "list",
    "triggerEnd": "record", "objectivesText": "record", "objectives": "record",
    "questStarts": "list", "questEnds": "list", "spawns": "zonemap",
    "npcDrops": "list", "objectDrops": "list", "itemDrops": "list", "vendors": "list", "questRewards": "list",
}


class DeltaError(RuntimeError):
    pass


# ---------------------------------------------------------------- 토큰/파서 (api_catalog 재사용 + 심볼 키 보존)

def _tokens(src: str):
    """api_catalog.tokenize 와 같되, 모르는 글자(`~`, `#`, `<` 등)는 연산자 토큰으로 넘겨 함수 본문 코드도 통과시킨다."""
    pos, n = 0, len(src)
    while pos < n:
        m = _TOKEN_RE.match(src, pos)
        if not m:
            yield ("op", src[pos], pos)
            pos += 1
            continue
        kind = m.lastgroup
        if kind in ("leq", "seq"):
            kind = "lcomment" if m.group("lcomment") else "lstr"
        if kind in ("lcomment", "lstr"):
            eq = m.group("leq") if kind == "lcomment" else m.group("seq")
            close = "]" + eq + "]"
            end = src.find(close, m.end())
            if end < 0:
                raise LuaParseError("unterminated long bracket")
            if kind == "lstr":
                body = src[m.end():end]
                yield ("str", body[1:] if body.startswith("\n") else body, pos)
            pos = end + len(close)
            continue
        text, start, pos = m.group(0), m.start(), m.end()
        if kind in ("ws", "comment"):
            continue
        if kind == "str":
            yield ("str", _unescape(text[1:-1]), start)
        elif kind == "num":
            yield ("num", int(text, 16) if text[:2] in ("0x", "0X") else
                   (int(text) if re.fullmatch(r"\d+", text) else float(text)), start)
        elif kind == "name":
            yield ("name", text, start)
        else:
            yield ("op", text, start)
    yield ("eof", None, n)


def _key_text(k) -> str:
    if isinstance(k, dict):
        return "@" + str(k.get("$ref") or k.get("$expr") or "")
    return str(k)


class _DeltaParser(_Parser):
    """_Parser 와 같되 표의 `[zoneIDs.NAME] = ...` 키를 `@zoneIDs.NAME` 문자열로 남긴다(원본은 dict 를 str() 해 버림)."""

    def __init__(self, toks: list):
        self.toks = toks
        self.i = 0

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
                rec[_key_text(key)] = self.value(depth)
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

    def skip_value(self) -> None:
        """현재 값(실패한 것)을 최상위 `,`/`}` 앞까지 건너뛴다."""
        depth = 0
        while True:
            t = self.peek()
            if t[0] == "eof":
                return
            if t[0] == "op":
                if t[1] in "{[(":
                    depth += 1
                elif t[1] in ")]":
                    depth -= 1
                elif t[1] == "}":
                    if depth == 0:
                        return
                    depth -= 1
                elif t[1] in (",", ";") and depth == 0:
                    return
            self.next()


_FIELD_RE = re.compile(r"^(?P<f>[A-Za-z_]\w*?)(?:_(?P<op>add|remove))?$")


def parse_layer(src: str, func: str = "Load", table: str | None = None) -> tuple[dict[int, list[tuple[str, str | None, object]]], dict]:
    """보정 파일 하나의 `function X:<func>() ... return { [id] = { [키표.필드] = 값, ... }, ... }` 를 읽는다.

    반환: ({id: [(필드, 연산(None|add|remove), 원시값), ...]}, 보고). 값은 `{"$ref"}`/`{"$expr"}`/`@키` 가 남은 원시 형태.
    필드 단위로 실패를 건너뛴다(`l10n("...")` 호출 같은 것). 키 표 이름은 무엇이든 마지막 `.필드`만 본다."""
    rep = {"entries": 0, "fields": 0, "failed_fields": 0, "failed_examples": [], "bad_entries": 0}
    if table:       # `local <table> = { [id] = {...}, ... }` (LoadDynamic 안의 지역 변수 표)
        m = re.search(r"\blocal\s+" + re.escape(table) + r"\s*=\s*\{", src)
        if not m:
            rep["error"] = f"{table} 표 없음"
            return {}, rep
        p = _DeltaParser(list(_tokens(src[m.start():])))
        for _ in range(4):          # local NAME = {
            p.next()
    else:
        m = re.search(r"\bfunction\s+\w+\s*[:.]\s*" + re.escape(func) + r"\s*\(", src)
        if not m:
            rep["error"] = f"{func} 함수 없음"
            return {}, rep
        p = _DeltaParser(list(_tokens(src[m.start():])))
        while True:                 # 첫 `return {` 까지
            t = p.peek()
            if t[0] == "eof":
                rep["error"] = "return { 없음"
                return {}, rep
            if t[0] == "name" and t[1] == "return" and p.peek(1)[:2] == ("op", "{"):
                p.next()
                p.next()
                break
            p.next()
    out: dict[int, list] = {}
    while True:
        t = p.peek()
        if t[0] == "eof" or (t[0] == "op" and t[1] == "}"):
            break
        if t[0] == "op" and t[1] in (",", ";"):
            p.next()
            continue
        # [id] = {
        if not (t[0] == "op" and t[1] == "[" and p.peek(1)[0] == "num" and p.peek(2)[:2] == ("op", "]")
                and p.peek(3)[:2] == ("op", "=") and p.peek(4)[:2] == ("op", "{")):
            rep["bad_entries"] += 1
            p.skip_value()
            if p.peek()[:2] == ("op", "}"):
                break
            continue
        eid = int(p.peek(1)[1])
        for _ in range(5):
            p.next()
        fields: list = []
        while True:
            t = p.peek()
            if t[0] == "eof":
                break
            if t[0] == "op" and t[1] == "}":
                p.next()
                break
            if t[0] == "op" and t[1] in (",", ";"):
                p.next()
                continue
            if not (t[0] == "op" and t[1] == "["):
                p.skip_value()
                rep["failed_fields"] += 1
                continue
            p.next()
            name_toks = []
            while not (p.peek()[0] == "op" and p.peek()[1] == "]") and p.peek()[0] != "eof":
                name_toks.append(p.next()[1])
            p.next()                                              # ]
            p.expect("op", "=")
            fm = _FIELD_RE.match(str(name_toks[-1])) if name_toks else None
            i0 = p.i
            try:
                v = p.value()
                nt = p.peek()
                if not (nt[0] == "op" and nt[1] in (",", ";", "}")):
                    raise LuaParseError(f"값 뒤 토큰 {nt[1]!r}")
                if fm:
                    fields.append((fm.group("f"), fm.group("op"), v))
                    rep["fields"] += 1
            except (LuaParseError, RecursionError, IndexError) as ex:
                p.i = i0
                p.skip_value()
                rep["failed_fields"] += 1
                if len(rep["failed_examples"]) < 5:
                    rep["failed_examples"].append(f"{eid}.{'.'.join(str(x) for x in name_toks if x != '.')}: {str(ex)[:60]}")
        out.setdefault(eid, []).extend(fields)
        rep["entries"] += 1
    return out, rep


# ---------------------------------------------------------------- 심볼 해석표

def _strip_comments(s: str) -> str:
    return re.sub(r"--[^\n]*", "", s)


def _block(src: str, header: str, start: int = 0) -> str:
    """`header = {` 뒤의 중괄호 블록 본문(주석 제거 후)."""
    m = re.compile(header + r"\s*=\s*\{").search(src, start)
    if not m:
        raise DeltaError(f"블록 없음: {header}")
    depth, i = 1, m.end()
    while i < len(src) and depth:
        depth += {"{": 1, "}": -1}.get(src[i], 0)
        i += 1
    return src[m.end():i - 1]


def _eval(expr: str, env: dict):
    total = 0
    for term in expr.split("+"):
        term = term.strip()
        m = re.fullmatch(r"raceMaskById\[(\d+)\]", term)
        if m:
            total += env["raceMaskById"][int(m.group(1))]
        elif re.fullmatch(r"-?\d+", term):
            total += int(term)
        elif term in env:
            total += env[term]
        else:
            raise DeltaError(f"해석 못 하는 항: {term}")
    return total


def _pairs(block: str, env: dict) -> dict[str, int]:
    out = {}
    for k, v in re.findall(r"([A-Za-z_]\w*)\s*=\s*([^,\n]+)", block):
        try:
            out[k] = _eval(v, env)
        except DeltaError:
            continue
    return out


def build_symbols(raw: dict) -> dict[str, dict[str, int]]:
    """enum 파일 4개(리터럴 표)에서 심볼표를 만든다. 못 읽은 표는 빈 dict(그 심볼은 해석 실패로 보고)."""
    sym: dict[str, dict[str, int]] = {}
    z = _strip_comments(raw.get("src/corrections/enum/zones.lua", ""))
    q = _strip_comments(raw.get("src/corrections/enum/quests.lua", ""))
    n = _strip_comments(raw.get("src/corrections/enum/npcs.lua", ""))
    e = _strip_comments(raw.get("src/corrections/enum/expansions.lua", ""))
    it = _strip_comments(raw.get("src/corrections/enum/items.lua", ""))
    for name, src, hdr in (("zoneIDs", z, r"constants\.zoneIDs"), ("sortKeys", q, r"constants\.sortKeys"),
                           ("npcRanks", n, r"constants\.npcRanks"), ("questFlags", q, r"constants\.questFlags"),
                           ("specialFlags", q, r"constants\.specialFlags"), ("itemClasses", it, r"constants\.itemClasses")):
        try:
            sym[name] = _pairs(_block(src, hdr), {})
        except DeltaError:
            sym[name] = {}
    try:
        env: dict = {"raceMaskById": {int(a): int(b) for a, b in re.findall(r"\[(\d+)\]\s*=\s*(\d+)",
                                                                           _block(e, r"constants\.raceMaskById"))}}
        for nm, ex in re.findall(r"^local\s+(\w+)\s*=\s*([^\n]+)$", e, re.M):
            try:
                env[nm] = _eval(ex, env)
            except DeltaError:
                pass
        by = _block(e, r"constants\.byExpansion")
        fi = by.index("Forever")
        fb = _block(by, r"Forever", fi - 1 if fi else 0)
        classic = _block(by, r"Classic")
        sym["raceIDs"] = _pairs(_block(fb, "raceKeys"), env)
        sym["npcFlags"] = _pairs(_block(fb, "npcFlags"), env)
        try:
            sym["classIDs"] = _pairs(_block(fb, "classKeys"), env)
        except DeltaError:
            sym["classIDs"] = _pairs(_block(classic, "classKeys"), env)     # Forever 는 클래식 classKeys 로 대체(forever.md)
    except (DeltaError, ValueError, KeyError):
        for k in ("raceIDs", "npcFlags", "classIDs"):
            sym.setdefault(k, {})
    return sym


class Unresolved(Exception):
    pass


def resolve(v, sym: dict, miss: dict, lenient: bool = False):
    """원시 값 안의 `$ref`/`$expr`/`@키` 를 숫자로. 못 풀면 miss[심볼]+=1 하고 Unresolved.
    lenient=True 면 못 푸는 `$ref`(아이콘 종류 `Questie.ICON_TYPE_*` 같은 심볼)만 None(nil)으로 두고 나머지 숫자는 살린다
    (objectives 필드 전용: 아이콘 심볼 하나 때문에 목표 NPC 전체를 잃지 않게)."""
    if isinstance(v, dict):
        if "$ref" in v:
            a, _, b = v["$ref"].partition(".")
            tbl = sym.get(a)
            if tbl is not None and b in tbl:
                return tbl[b]
            miss[v["$ref"]] = miss.get(v["$ref"], 0) + 1
            if lenient:
                return None
            raise Unresolved(v["$ref"])
        if "$expr" in v:
            parts = v["$expr"].split(" ")
            total, op = 0, "+"
            for i, tok in enumerate(parts):
                if i % 2:
                    op = tok
                    continue
                val = int(tok) if re.fullmatch(r"-?\d+", tok) else resolve({"$ref": tok}, sym, miss)
                total = total + val if op == "+" else total - val if op == "-" else total * val
            return total
        out = {}
        for k, x in v.items():
            if k == "$array":
                out[k] = [resolve(i, sym, miss, lenient) for i in x]
                continue
            if isinstance(k, str) and k.startswith("@"):
                k = str(resolve({"$ref": k[1:]}, sym, miss))
            out[k] = resolve(x, sym, miss, lenient)
        return out
    if isinstance(v, list):
        return [resolve(x, sym, miss, lenient) for x in v]
    return v


# ---------------------------------------------------------------- 적용

def _is_empty(v) -> bool:
    return v is None or v == [] or v == {}


def _groups(v) -> list:
    """묶음 값(`{nil,{1}}` 또는 `{[2]={1}}`)을 위치 목록으로."""
    if isinstance(v, dict):
        arr = {}
        for k, x in v.items():
            if str(k).isdigit():
                arr[int(k)] = x
        n = max(arr) if arr else 0
        return [arr.get(i + 1) for i in range(n)]
    return list(v) if isinstance(v, list) else []


def _ids(v) -> list:
    return list(v) if isinstance(v, list) else []


def _add_list(cur, add):
    cur = _ids(cur)
    for x in _ids(add):
        if x not in cur:
            cur.append(x)
    return cur


def _remove_list(cur, rem):
    r = _ids(rem)
    return [x for x in _ids(cur) if x not in r]


def _apply_op(shape: str, cur, op: str, val):
    if shape == "list":
        return _add_list(cur, val) if op == "add" else _remove_list(cur, val)
    if shape == "groups":
        cg = _groups(cur)
        og = _groups(val)
        for i, g in enumerate(og):
            if not g:
                continue
            while len(cg) <= i:
                cg.append(None)
            cg[i] = _add_list(cg[i], g) if op == "add" else (_remove_list(cg[i], g) or None)
        while cg and not cg[-1]:
            cg.pop()
        return cg
    if shape == "zonemap":
        cm = {str(k): list(x) for k, x in (cur or {}).items() if k != "$array" and isinstance(x, list)} \
            if isinstance(cur, dict) else {}
        for z, pts in (val or {}).items() if isinstance(val, dict) else []:
            if z == "$array" or not isinstance(pts, list):
                continue
            z = str(z)
            have = cm.setdefault(z, [])
            if op == "add":
                have.extend(p for p in pts if p not in have)
            else:
                cm[z] = [p for p in have if p not in pts]
                if not cm[z]:
                    del cm[z]
        return cm
    if shape == "record":
        if op == "add":
            return cur if (cur is not None and cur != val) else val       # 이미 다른 값이 있으면 그대로(ADR 16: 거부)
        return None if cur == val else cur
    return cur


def _at(row, idx: int):
    """build.at 과 같은 규칙(1부터, 뒤쪽 nil 생략, nil 구멍이 있는 dict 행)."""
    if isinstance(row, list) and 1 <= idx <= len(row):
        return row[idx - 1]
    if isinstance(row, dict):
        if str(idx) in row:
            return row[str(idx)]
        arr = row.get("$array") or []
        return arr[idx - 1] if 1 <= idx <= len(arr) else None
    return None


def _row_to_rec(row, idx: dict[str, int], names) -> dict:
    return {n: _at(row, idx[n]) for n in names if n in idx and _at(row, idx[n]) is not None}


def _rec_to_row(rec: dict, idx: dict[str, int]) -> list:
    n = max(idx.values())
    row = [None] * n
    for k, v in rec.items():
        if k in idx and v is not None:
            row[idx[k] - 1] = v
    return row


def _short(v) -> str:
    s = json.dumps(v, ensure_ascii=False, separators=(",", ":"))
    return s if len(s) <= 300 else s[:297] + "..."


def apply_layers(raw: dict, data: dict, fields: dict, log=print) -> dict:
    """data[kind] = {id: 행} 을 제자리 수정한다. 델타 파일이 raw 에 하나도 없으면 아무것도 안 하고 빈 결과."""
    present = [p for p in DELTA_FILES if p in raw]
    result = {"origin": {}, "layers": {}, "overrides": [], "report": {"applied": bool(present)}}
    if not present:
        return result
    sym = build_symbols(raw)
    rep = result["report"]
    rep["symbols"] = {k: len(v) for k, v in sym.items()}
    miss: dict[str, int] = {}
    ignored: dict[str, int] = {}
    unsupported: dict[str, int] = {}
    recs: dict[tuple[str, int], dict] = {}                 # 건드린 행의 dict 사본
    origin, layers = result["origin"], result["layers"]
    rep["layers"] = {}
    for layer, per in LAYERS:
        lrep = rep["layers"][layer] = {}
        for kind in ("quest", "npc", "object", "item"):
            kp = {"files": 0, "entries": 0, "fields": 0, "failed_fields": 0, "failed_examples": [], "bad_entries": 0,
                  "new": 0, "touched_existing": 0, "applied": 0, "overrides": 0}
            idx = fields[kind]
            used = USED[kind]
            srcs = [(path, None) for path in per.get(kind, [])]
            if layer == "traces" and kind == "quest":
                srcs += [(DYNAMIC_QUEST_TRACES[0], t) for t in DYNAMIC_QUEST_TRACES[1]]
            for path, dyn in srcs:
                if path not in raw:
                    continue
                entries, pr = parse_layer(raw[path], table=dyn)
                if dyn:      # 동적 트레이스: 시작/종료 주체만, 교체가 아니라 합집합(_add)으로
                    entries = {eid: [(f, "add", v) for f, _o, v in fl if f in ("startedBy", "finishedBy")]
                               for eid, fl in entries.items()}
                    entries = {eid: fl for eid, fl in entries.items() if fl}
                    kp["dynamic_union_entries"] = kp.get("dynamic_union_entries", 0) + len(entries)
                kp["files"] += 1
                for k in ("entries", "fields", "failed_fields", "bad_entries"):
                    kp[k] += pr[k]
                kp["failed_examples"] += pr["failed_examples"][: 3]
                if pr.get("error"):
                    kp.setdefault("errors", []).append(f"{path}: {pr['error']}")
                for eid, flist in entries.items():
                    key = (kind, eid)
                    if layer == "legacy" and key not in recs and eid not in data[kind]:
                        kp["skipped_missing"] = kp.get("skipped_missing", 0) + 1       # 기본 행이 없는 ID 는 새로 만들지 않는다
                        continue
                    if key not in recs:
                        if eid in data[kind]:
                            recs[key] = _row_to_rec(data[kind][eid], idx, used)
                            origin.setdefault(key, "base")
                            layers.setdefault(key, ["base"])
                            kp["touched_existing"] += 1
                        else:
                            recs[key] = {}
                            origin[key] = layer
                            layers[key] = []
                            kp["new"] += 1
                    rec = recs[key]
                    if layer not in layers[key]:
                        layers[key].append(layer)
                    for fname, op, raw_v in flist:
                        if fname not in used:
                            ignored[fname] = ignored.get(fname, 0) + 1
                            continue
                        try:
                            val = resolve(raw_v, sym, miss, lenient=(fname == "objectives"))
                        except Unresolved:
                            continue
                        if op:
                            shape = SHAPE.get(fname)
                            if not shape:
                                unsupported[f"{fname}_{op}"] = unsupported.get(f"{fname}_{op}", 0) + 1
                                continue
                            rec[fname] = _apply_op(shape, rec.get(fname), op, val)
                            if _is_empty(rec[fname]):
                                rec.pop(fname, None)
                        else:
                            if layer == "legacy" and fname in LEGACY_KEEP_ON_EMPTY and _is_empty(val):
                                kp["kept_on_empty"] = kp.get("kept_on_empty", 0) + 1
                                continue
                            old = rec.get(fname)
                            if _is_empty(val):
                                rec.pop(fname, None)
                            else:
                                rec[fname] = val
                            if old is not None and not _is_empty(old) and old != val:
                                result["overrides"].append((kind, eid, fname, layer, _short(old), _short(val)))
                                kp["overrides"] += 1
                        kp["applied"] += 1
            lrep[kind] = kp
    for (kind, eid), rec in recs.items():
        data[kind][eid] = _rec_to_row(rec, fields[kind])
    rep["unresolved_symbols"] = dict(sorted(miss.items(), key=lambda kv: (-kv[1], kv[0])))
    rep["ignored_fields"] = dict(sorted(ignored.items(), key=lambda kv: -kv[1])[:20])
    rep["unsupported_ops"] = unsupported
    rep["touched"] = len(recs)
    return result


# ---------------------------------------------------------------- 한국어 퀘스트 제목 사이드카

TITLES_NAME = "collected/quest_titles_ko.json"
_CTRL = re.compile(r"[\x00-\x1f\x7f]")


def titles_path_for(db_path: Path) -> Path:
    """DB 옆 `collected/quest_titles_ko.json` (실제 DB 면 data/db/collected/quest_titles_ko.json)."""
    return Path(db_path).parent / TITLES_NAME


def read_titles(path: Path) -> tuple[dict[int, str], dict]:
    """사이드카 `{"_meta":{"build","collected_at"},"titles":{"<questID>":"제목"}}`. 잘못된 항목은 건너뛰고 건수만 센다."""
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    meta = d.get("_meta") if isinstance(d.get("_meta"), dict) else {}
    out, bad = {}, 0
    for k, v in (d.get("titles") or {}).items():
        if (isinstance(k, str) and k.isdigit() and isinstance(v, str) and v.strip() and len(v) <= 200
                and not _CTRL.search(v)):
            out[int(k)] = v.strip()
        else:
            bad += 1
    return out, {"build": meta.get("build"), "collected_at": meta.get("collected_at"), "invalid": bad}


def apply_titles(db_path: Path, path: Path | None = None, log=print) -> dict:
    """사이드카를 `quest_titles_ko(quest_id, title_ko, collected_at)` 로 병합하고 quests/names_ko 의 name_ko 에 반영한다.
    우선순위(사용자 결정 2026-12-03): **클라이언트 API 에서 받은 제목 > 기존 l10n koKR**. 충돌하면 사이드카 값으로 바꾸고
    덮어쓴 기존 이름은 `delta_overrides(kind='quest', field='name_ko', layer='client', old_value, new_value)` 에 남긴다
    (업스트림 정정 제안용). 파일이 없으면 건너뛴다. 다시 실행해도 같은 결과(기존 이름의 기록은 유지된다)."""
    import sqlite3
    path = Path(path) if path else titles_path_for(db_path)
    if not path.is_file():
        return {"skipped": f"사이드카 없음({path.name})"}
    try:
        titles, info = read_titles(path)
    except (OSError, ValueError) as ex:
        return {"skipped": f"사이드카를 읽지 못함: {str(ex)[:80]}"}
    con = sqlite3.connect(str(db_path))
    try:
        con.execute("CREATE TABLE IF NOT EXISTS quest_titles_ko(quest_id INTEGER PRIMARY KEY, title_ko TEXT NOT NULL, "
                    "collected_at TEXT)")
        con.execute("CREATE TABLE IF NOT EXISTS delta_overrides(kind TEXT NOT NULL, id INTEGER NOT NULL, field TEXT, "
                    "layer TEXT, old_value TEXT, new_value TEXT)")
        old = dict(con.execute("SELECT quest_id, title_ko FROM quest_titles_ko"))
        # 이전 실행이 남긴 '원래 이름' 기록(다시 실행해도 원래 이름을 잃지 않는다)
        orig_prev = {r[0]: r[1] for r in con.execute(
            "SELECT id, old_value FROM delta_overrides WHERE kind='quest' AND field='name_ko' AND layer='client'")}
        con.execute("DELETE FROM delta_overrides WHERE kind='quest' AND field='name_ko' AND layer='client'")
        con.execute("DELETE FROM quest_titles_ko")
        known = {r[0] for r in con.execute("SELECT id FROM quests")}
        filled = replaced = unknown = 0
        for qid, t in titles.items():
            con.execute("INSERT INTO quest_titles_ko VALUES(?,?,?)", (qid, t, info.get("collected_at")))
            if qid not in known:
                unknown += 1
                continue
            cur = con.execute("SELECT name_ko FROM quests WHERE id=?", (qid,)).fetchone()[0]
            if qid in orig_prev:
                orig = orig_prev[qid]
            elif cur and cur != old.get(qid):          # 이전 사이드카 값이 아니면 l10n 이 준 원래 이름
                orig = cur
            else:
                orig = None
            if orig and orig != t:
                replaced += 1
                con.execute("INSERT INTO delta_overrides VALUES('quest', ?, 'name_ko', 'client', ?, ?)", (qid, orig, t))
            elif not orig and cur != t:
                filled += 1
            con.execute("UPDATE quests SET name_ko=? WHERE id=?", (t, qid))
            con.execute("UPDATE names_ko SET name_ko=? WHERE kind='quest' AND id=?", (t, qid))
        for k, v in (("titles_ko_applied", __import__("time").strftime("%Y-%m-%dT%H:%M:%S")),
                     ("titles_ko_build", info.get("build") or ""), ("titles_ko_count", str(len(titles)))):
            con.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (k, v))
        con.commit()
    finally:
        con.close()
    res = {"titles": len(titles), "filled_name_ko": filled, "replaced_name_ko": replaced, "unknown_quest_ids": unknown, **info}
    log(f"  quest_titles_ko: {len(titles)}건, name_ko 채움 {filled}, 기존 이름 대체 {replaced}, DB에 없는 ID {unknown}")
    return res
