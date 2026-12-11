"""클라이언트 DB2 캐시·WDB 캐시와 개발용 애드온 수집분 → 사이드카 → 로컬 DB 의 빈 한글 이름 채움 (docs/39).

`client_wdb.py`(NPC 이름, 14절 41~43)와 같은 규칙을 아이템·주문·게임 오브젝트·퀘스트로 넓힌 단계다.
- 읽는 것은 게임 폴더의 캐시 파일(읽기 전용)과 개발용 애드온 `WowAskDevTools` 의 SavedVariables 다. 쓰는 곳은 사이드카
  `data/db/collected/cache_names_ko.json` 과 로컬 DB 뿐이다. 게임 폴더는 바꾸지 않는다.
- `harvest` 는 개발자 PC 에서 `build --cache-names` 로만 불린다. 전체 build 는 캐시를 읽지 않고 `apply` 로 사이드카만 적용한다.
- 원천(레코드 배치는 모두 `[관찰]`, 공개 문서 없음. 맞지 않는 레코드는 추측하지 않고 건너뛰어 건수만 센다):
  * `Cache/ADB/koKR/DBCache.bin`: DB2 핫픽스 캐시. 머리말 44바이트(`XFTH`, 판, 빌드, 해시 32) 뒤에 레코드가 이어지고, 레코드마다
    32바이트 머리말(`XFTH`, 지역 i32, push i32, 고유 id u32, 표 해시 u32, 레코드 id u32, 크기 u32, 상태 u8, 여분 3)과 데이터다.
    표 해시 `0x919be54e` = 아이템(설명이 있으면 설명, 이름 순으로 한글 문자열이 나온다), `0x46c66698` = 주문 이름.
    상태 1(유효)인 레코드만 쓴다. 상태 3 레코드는 비어 있다(서버가 데이터를 주지 않음, 의미는 모른다).
  * `Cache/WDB/koKR/gameobjectcache.wdb`: 머리말 24바이트 뒤 `(id u32, 크기 u32, 내용)`. 내용 앞 8바이트는 종류·모양 id 이고 그 뒤가 이름이다.
  * 애드온 SavedVariables(`WTF/Account/*/SavedVariables/WowAskDevTools.lua`)의 `WowAskDevToolsDB.warm.names.{items,spells,quests,objects}`.
- 이름 정책은 `client_wdb.py` 와 같다(한글 필수, 마크업·허용 밖 글자 거부, 자리표시 거부). 아이템·오브젝트·주문은 80자까지.
  주문 이름 중 개발용 내부 이름(`1.60.0 - 아이템 - …`)은 쓰지 않는다.
- 반영은 빈 칸만 채운다. 이미 한글 이름이 있으면(출처 무관) 덮어쓰지 않고, 다르면 disagree 로 센다.
  채운 행은 `value_fills`(정책 ko_fill_client_cache)에 기록하고, `items`·`objects` 는 `ko_source`(client-cache@빌드 / addon-api@날짜)도 적는다.
  `quests.ko_source` 는 목표 문장 표시라 쓰지 않는다. 다시 적용할 때는 앞서 채운 행을 먼저 되돌린다(빈 칸으로).
- 이 단계가 채운 한글 이름이 배포 데이터 팩에 들어가는 것은 14절 41.5의 결정(수집값은 수기 기록으로 포함)을 따른다.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import struct
import time
from pathlib import Path

import client_wdb as CW

DEFAULT_GAME_ROOT = CW.DEFAULT_GAME_ROOT
DBCACHE_REL = Path("Cache") / "ADB" / "koKR" / "DBCache.bin"
GOBJ_REL = Path("Cache") / "WDB" / "koKR" / "gameobjectcache.wdb"
SAVED_VARS_GLOB = "WTF/Account/*/SavedVariables/WowAskDevTools.lua"
SIDECAR_NAME = "collected/cache_names_ko.json"
SERVICE_SIDECAR_NAME = "warm_names_ko.json"        # 서비스의 개발 확장(wask_dev.warm_names, docs/11 52절)이 쓰는 파일. 캐시 사이드카와 같은 폴더, 여기서는 읽기만 한다
POLICY = "ko_fill_client_cache"
SRC_CACHE = "client-cache"
SRC_ADDON = "addon-api"
SOURCES = (SRC_CACHE, SRC_ADDON)
KINDS = ("items", "spells", "objects", "quests")
NAME_MAX = {"items": 80, "spells": 80, "objects": 80, "quests": 100}
TABLE_OF = {"items": "items", "spells": "spells", "objects": "objects", "quests": "quests"}
NAMES_KO_KIND = {"items": "item", "objects": "object", "quests": "quest"}      # 이름 사전 표(names_ko)의 kind. 주문은 없다
HAS_KO_SOURCE = ("items", "objects")                                           # quests.ko_source 는 목표 문장 표시라 쓰지 않는다
TH_ITEM, TH_SPELLNAME = 0x919BE54E, 0x46C66698                                  # DBCache 표 해시 [관찰: 한글 문자열이 DB 이름과 일치로 식별]
DB_HEADER, ENTRY_HEADER = 44, 32
GOBJ_HEADER, GOBJ_NAME_OFF = 24, 8
MAX_ID = 99_999_999
_DEV_SPELL = re.compile(r"^\d+\.\d+\.\d+\s*-")
_ID = re.compile(r"[0-9]{1,10}")
_DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
FILLS_SCHEMA = CW.FILLS_SCHEMA


class CacheError(ValueError):
    pass


def sidecar_path_for(db_path: Path) -> Path:
    return Path(db_path).parent / SIDECAR_NAME


def _game_root(game_root=None) -> Path:
    return Path(game_root or os.environ.get("WOWF_GAME_ROOT") or DEFAULT_GAME_ROOT)


def check_name(kind: str, raw) -> str | None:
    """이름 정책을 통과하면 정리한 이름, 아니면 None."""
    if not isinstance(raw, str):
        return None
    st, name = CW.clean_name(raw)
    if st not in ("ok", "mixed"):
        return None
    if name in CW.PLACEHOLDERS or CW.addon_name_check(name, NAME_MAX[kind])[0]:
        return None
    if not name or (kind == "spells" and _DEV_SPELL.match(name)):
        return None
    return name


# ---------------------------------------------------------------------------
# DBCache.bin
# ---------------------------------------------------------------------------
_HANGUL_SEG = re.compile(rb"[^\x00]+")


def _korean_segments(data: bytes) -> list[tuple[int, str]]:
    out = []
    for m in _HANGUL_SEG.finditer(data):
        try:
            t = m.group().decode("utf-8")
        except UnicodeDecodeError:
            continue
        if CW.HANGUL.search(t):
            out.append((m.start(), t))
    return out


def _item_name(data: bytes) -> str | None:
    """아이템 레코드의 이름. 설명이 있으면 설명(맨 앞)과 이름 순이라 마지막 한글 문자열이 이름이다.
    한글 문자열이 하나뿐이고 맨 앞(오프셋 0)이면 설명뿐(이름이 한글이 아님)이라 이름이 아니다."""
    segs = _korean_segments(data)
    if not segs:
        return None
    if len(segs) == 1:
        return segs[0][1] if segs[0][0] > 0 else None
    return segs[-1][1]


def _spell_name(data: bytes) -> str | None:
    segs = _korean_segments(data)
    return segs[0][1] if len(segs) == 1 else None


def parse_dbcache(data: bytes) -> dict:
    """반환: {"build", "entries", "truncated", "items": {id: 이름}, "spells": {id: 이름}, "rejected": {종류: 건수}}.
    머리말이 다르면 CacheError. 레코드 끝이 잘렸으면(쓰는 중) 읽은 데까지 쓰고 truncated=True."""
    if len(data) < DB_HEADER or data[:4] != b"XFTH":
        raise CacheError("DBCache 머리말이 아니다(XFTH)")
    version, build = struct.unpack_from("<II", data, 4)
    if version != 9:
        raise CacheError(f"DBCache 판이 다르다({version})")
    out = {"build": build, "entries": 0, "truncated": False, "items": {}, "spells": {}, "rejected": {"items": 0, "spells": 0}}
    pos = DB_HEADER
    while pos + ENTRY_HEADER <= len(data):
        magic, _, _, _, thash, rid, size, status = struct.unpack_from("<4siiIIIIB", data, pos)
        if magic != b"XFTH":
            out["truncated"] = True
            break
        body = data[pos + ENTRY_HEADER:pos + ENTRY_HEADER + size]
        if len(body) < size:
            out["truncated"] = True
            break
        pos += ENTRY_HEADER + size
        out["entries"] += 1
        if status != 1 or thash not in (TH_ITEM, TH_SPELLNAME) or not (0 < rid <= MAX_ID):
            continue
        kind, raw = ("items", _item_name(body)) if thash == TH_ITEM else ("spells", _spell_name(body))
        if raw is None:
            continue
        name = check_name(kind, raw)
        if name is None:
            out["rejected"][kind] += 1
            continue
        out[kind][rid] = name
    if pos < len(data) and not out["truncated"]:
        out["truncated"] = True
    return out


def parse_gameobject_cache(data: bytes) -> dict:
    """반환: {"build", "records", "invalid", "names": {id: 이름}}."""
    if len(data) < GOBJ_HEADER or data[:4] != b"BOGW":
        raise CacheError("gameobjectcache 머리말이 아니다(WGOB)")
    build = struct.unpack("<I", data[4:8])[0]
    if data[8:12][::-1].decode("ascii", "replace") != "koKR":
        raise CacheError("gameobjectcache 로케일이 koKR 가 아니다")
    names, cnt, i = {}, {"records": 0, "invalid": 0}, GOBJ_HEADER
    while i + 8 <= len(data):
        rid, ln = struct.unpack("<II", data[i:i + 8])
        if rid == 0 and ln == 0:
            break
        body = data[i + 8:i + 8 + ln]
        i += 8 + ln
        if len(body) < ln:
            cnt["invalid"] += 1
            break
        cnt["records"] += 1
        end = body.find(b"\0", GOBJ_NAME_OFF)
        if end <= GOBJ_NAME_OFF:
            continue
        try:
            raw = body[GOBJ_NAME_OFF:end].decode("utf-8")
        except UnicodeDecodeError:
            cnt["invalid"] += 1
            continue
        name = check_name("objects", raw)
        if name is None:
            cnt["invalid"] += 1
            continue
        names[rid] = name
    return {"build": build, **cnt, "names": names}


# ---------------------------------------------------------------------------
# 애드온 SavedVariables
# ---------------------------------------------------------------------------
_KEY_OPEN = re.compile(r'^\s*\[(?:"([^"]*)"|(\d+))\]\s*=\s*\{\s*$')
_ENTRY = re.compile(r'^\s*\[(\d+)\]\s*=\s*"((?:[^"\\]|\\.)*)",?\s*$')
_CLOSE = re.compile(r"^\s*\},?\s*$")
_ESC = re.compile(r'\\(["\\n])')


def _unescape(s: str) -> str | None:
    s = _ESC.sub(lambda m: {"n": "\n"}.get(m.group(1), m.group(1)), s)
    return None if "\\" in s else s


def parse_saved_vars(text: str) -> dict:
    """`WowAskDevToolsDB.warm.names.<종류>` 의 `[id] = "이름"` 줄을 읽는다. 반환: {종류: {id: 이름}}(정책 통과분만)."""
    out: dict[str, dict[int, str]] = {k: {} for k in KINDS}
    stack: list[str] = []
    for line in text.splitlines():
        m = _KEY_OPEN.match(line)
        if m:
            stack.append(m.group(1) if m.group(1) is not None else m.group(2))
            continue
        if _CLOSE.match(line):
            if stack:
                stack.pop()
            continue
        m = _ENTRY.match(line)
        if m and len(stack) >= 3 and stack[-3:-1] == ["warm", "names"] and stack[-1] in KINDS:
            kind = stack[-1]
            if not _ID.fullmatch(m.group(1)):
                continue
            raw = _unescape(m.group(2))
            name = check_name(kind, raw) if raw is not None else None
            i = int(m.group(1))
            if name and 0 < i <= MAX_ID:
                out[kind][i] = name
    return out


def read_saved_vars(game_root=None) -> dict:
    root = _game_root(game_root)
    merged: dict[str, dict[int, str]] = {k: {} for k in KINDS}
    for p in sorted(root.glob(SAVED_VARS_GLOB)):
        try:
            part = parse_saved_vars(p.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
        for k in KINDS:
            merged[k].update(part[k])
    return merged


# ---------------------------------------------------------------------------
# 사이드카
# ---------------------------------------------------------------------------
def read_service_names(path: Path) -> dict:
    """서비스 워머 사이드카(`{"items":{"<id>":{"name":…}}, "spells":…, "quests":…}`)에서 규칙을 통과한 이름만 {종류: {id: 이름}} 으로.
    파일이 없거나 깨졌으면 빈 값이다(읽기 전용이고 서비스가 쓰는 중일 수 있어 오류로 멈추지 않는다)."""
    out: dict = {k: {} for k in KINDS}
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return out
    if not isinstance(d, dict):
        return out
    for kind in KINDS:
        sec = d.get(kind)
        if not isinstance(sec, dict):
            continue
        for k, v in sec.items():
            raw = v.get("name") if isinstance(v, dict) else None
            name = check_name(kind, raw)
            if name and _ID.fullmatch(str(k)) and 0 < int(k) <= MAX_ID:
                out[kind][int(k)] = name
    return out


def read_sidecar(path: Path, strict: bool = True) -> dict:
    """`{"_meta": {...}, "items": {"<id>": {"name", "src", "build", "seen"}}, "spells": ..., "objects": ..., "quests": ...}`.
    정책에 맞지 않는 항목은 버린다. 파일이 JSON 이 아니면 strict 일 때 CacheError, 아니면 빈 사이드카에 error 를 단다."""
    p = Path(path)
    empty = {"_meta": {"source": SRC_CACHE}, **{k: {} for k in KINDS}}
    if not p.is_file():
        return empty
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(d, dict):
            raise ValueError("최상위가 객체가 아님")
    except (OSError, ValueError) as ex:
        if strict:
            raise CacheError(f"사이드카를 읽지 못함({p.name}): {str(ex)[:80]}") from None
        return dict(empty, error=str(ex)[:80])
    meta = d.get("_meta")
    out: dict = {"_meta": {**(meta if isinstance(meta, dict) else {}), "source": SRC_CACHE}}
    for kind in KINDS:
        sect, kept = d.get(kind), {}
        for k, v in (sect.items() if isinstance(sect, dict) else []):
            if not (isinstance(k, str) and _ID.fullmatch(k) and isinstance(v, dict)):
                continue
            name = check_name(kind, v.get("name"))
            if name is None or not (0 < int(k) <= MAX_ID):
                continue
            b, seen = v.get("build"), v.get("seen")
            kept[str(int(k))] = {"name": name, "src": v.get("src") if v.get("src") in SOURCES else SRC_CACHE,
                                 "build": b if isinstance(b, int) and not isinstance(b, bool) else None,
                                 "seen": seen if isinstance(seen, str) and _DAY.fullmatch(seen) else None}
        out[kind] = kept
    return out


def _write_sidecar(sidecar: Path, side: dict) -> None:
    for k in KINDS:
        side[k] = dict(sorted(side[k].items(), key=lambda kv: int(kv[0])))
    Path(sidecar).parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(str(sidecar) + f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(side, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, sidecar)


def _merge(side: dict, kind: str, names: dict, src: str, build, day: str) -> tuple[int, int]:
    added = changed = 0
    for rid, name in names.items():
        cur = side[kind].get(str(rid))
        if cur is None:
            added += 1
        elif cur["name"] != name:
            changed += 1
        elif cur.get("src") == src:
            continue
        side[kind][str(rid)] = {"name": name, "src": src, "build": build, "seen": day}
    return added, changed


def harvest(sidecar: Path, game_root=None, now=None, log=print) -> dict:
    """개발자 PC 전용(`build --cache-names`). 캐시, 애드온 SavedVariables, 서비스 워머 사이드카(`warm_names_ko.json`)의 이름을 사이드카에 누적한다.
    원천 파일이 없으면 그 원천은 건너뛴다. 캐시나 사이드카가 깨졌으면 CacheError 이고 사이드카를 쓰지 않는다.
    같은 id 에 캐시 값과 애드온 값이 모두 있으면 캐시 값을 쓴다(캐시가 서버가 준 원본이다)."""
    root = _game_root(game_root)
    side = read_sidecar(sidecar, strict=True)
    day = now or time.strftime("%Y-%m-%d")
    res: dict = {"sources": {}}
    build = None
    p = root / DBCACHE_REL
    if p.is_file():
        parsed = parse_dbcache(p.read_bytes())
        build = parsed["build"]
        res["sources"]["dbcache"] = {"entries": parsed["entries"], "truncated": parsed["truncated"], "items": len(parsed["items"]),
                                     "spells": len(parsed["spells"]), "rejected": parsed["rejected"]}
        for kind in ("items", "spells"):
            res["sources"]["dbcache"][kind + "_added_changed"] = _merge(side, kind, parsed[kind], SRC_CACHE, build, day)
    else:
        log(f"  client-cache: {p.name} 없음, 건너뜀")
    p = root / GOBJ_REL
    if p.is_file():
        g = parse_gameobject_cache(p.read_bytes())
        build = build or g["build"]
        res["sources"]["gameobject"] = {"records": g["records"], "invalid": g["invalid"], "objects": len(g["names"]),
                                        "objects_added_changed": _merge(side, "objects", g["names"], SRC_CACHE, g["build"], day)}
    else:
        log(f"  client-cache: {p.name} 없음, 건너뜀")
    sv = read_saved_vars(root)
    res["sources"]["saved_vars"] = {k: len(v) for k, v in sv.items()}
    for kind in KINDS:
        own = {i: n for i, n in sv[kind].items() if str(i) not in side[kind] or side[kind][str(i)].get("src") == SRC_ADDON}
        res["sources"]["saved_vars"][kind + "_added_changed"] = _merge(side, kind, own, SRC_ADDON, None, day)
    svc = read_service_names(Path(sidecar).parent / SERVICE_SIDECAR_NAME)
    res["sources"]["service_warm"] = {k: len(v) for k, v in svc.items()}
    for kind in KINDS:
        own = {i: n for i, n in svc[kind].items() if str(i) not in side[kind] or side[kind][str(i)].get("src") == SRC_ADDON}
        res["sources"]["service_warm"][kind + "_added_changed"] = _merge(side, kind, own, SRC_ADDON, None, day)
    side["_meta"].update({"build": build, "harvested_at": day})
    _write_sidecar(sidecar, side)
    res["sidecar"] = {k: len(side[k]) for k in KINDS}
    log("  client-cache: " + ", ".join(f"{k} {len(side[k])}" for k in KINDS) + f" (사이드카 누적, 원천 {list(res['sources'])})")
    return res


# ---------------------------------------------------------------------------
# DB 반영
# ---------------------------------------------------------------------------
def _tag(v: dict) -> str:
    return f"{SRC_CACHE}@{v.get('build')}" if v.get("src") == SRC_CACHE else f"{SRC_ADDON}@{v.get('seen')}"


def _own_sql() -> str:
    return f"(ko_source LIKE '{SRC_CACHE}@%' OR ko_source LIKE '{SRC_ADDON}@%')"


def _restore(con) -> int:
    """앞서 이 단계가 채운 칸(value_fills 의 이 정책 줄)을 빈 칸으로 되돌린다. 이 단계는 빈 칸만 채우므로 되돌리면 NULL 이다."""
    cols = {r[1] for r in con.execute("PRAGMA table_info(value_fills)")}
    vcol = "value" if "value" in cols else "final_value"          # 만든 코드에 따라 열 이름이 다르다(기존 DB 는 value)
    rows = con.execute(f"SELECT table_name, row_id, field, {vcol} FROM value_fills WHERE policy_id=?", (POLICY,)).fetchall()
    for table, rid, field, val in rows:
        sets = f"{field}=NULL" + (", ko_source=NULL" if field == "name_ko" and table in HAS_KO_SOURCE else "")
        cond = f"id=? AND {field}=?" + (f" AND {_own_sql()}" if field == "name_ko" and table in HAS_KO_SOURCE else "")
        con.execute(f"UPDATE {table} SET {sets} WHERE {cond}", (rid, val))
        if field == "name_ko" and table in NAMES_KO_KIND and _has_table(con, "names_ko"):
            con.execute("UPDATE names_ko SET name_ko=NULL WHERE kind=? AND id=? AND name_ko=?", (NAMES_KO_KIND[table], rid, val))
    con.execute("DELETE FROM value_fills WHERE policy_id=?", (POLICY,))
    return len(rows)


def _has_table(con, name: str) -> bool:
    return con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def _empty(v) -> bool:
    return v is None or v == ""


def reset(db_path: Path) -> int:
    """이 단계가 채운 칸을 되돌린다(전체 build 와 같은 순서가 되게 다른 단계가 부른다). 되돌린 칸 수."""
    if not Path(db_path).is_file():
        return 0
    con = sqlite3.connect(str(db_path), timeout=60)
    try:
        with con:
            if not _has_table(con, "value_fills"):
                return 0
            return _restore(con)
    finally:
        con.close()


def verify(db_path: Path, sidecar: Path | None = None) -> dict:
    """사이드카 → DB 반영 전 보고(읽기 전용). 종류별 pass(채움) / same / disagree(기존 값과 다름) / unknown_id."""
    sidecar = Path(sidecar) if sidecar else sidecar_path_for(db_path)
    side = read_sidecar(sidecar, strict=False)
    if "error" in side:
        return {"error": f"사이드카를 읽지 못함: {side['error']}"}
    if not Path(db_path).is_file():
        return {"error": f"DB 없음({Path(db_path).name})"}
    con = sqlite3.connect(f"file:{Path(db_path).resolve().as_posix()}?mode=ro", uri=True)
    try:
        rep = {}
        own = {(t, r) for t, r in con.execute("SELECT table_name, row_id FROM value_fills WHERE policy_id=?", (POLICY,))} \
            if _has_table(con, "value_fills") else set()
        for kind in KINDS:
            table = TABLE_OF[kind]
            cur = {r[0]: r[1] for r in con.execute(f"SELECT id, name_ko FROM {table}")}
            c = {"sidecar": len(side[kind]), "pass": 0, "same": 0, "disagree": 0, "unknown_id": 0}
            for k, v in side[kind].items():
                i = int(k)
                if i not in cur:
                    c["unknown_id"] += 1
                elif _empty(cur[i]) or (table, i) in own:
                    c["pass"] += 1
                elif cur[i] == v["name"]:
                    c["same"] += 1
                else:
                    c["disagree"] += 1
            rep[kind] = c
        return rep
    finally:
        con.close()


def apply(db_path: Path, sidecar: Path | None = None, log=print, strict: bool = False) -> dict:
    """사이드카 이름으로 빈 한글 이름 칸을 채운다. 캐시는 읽지 않는다(배포 경로에서도 불린다).
    앞서 이 단계가 채운 칸을 먼저 되돌리고 다시 판단한다. 이미 한글 이름이 있는 칸은 덮어쓰지 않는다(다르면 disagree).
    한 트랜잭션이라 실패하면 DB 는 이 단계 전 상태다. strict 면 사이드카가 깨졌을 때 CacheError."""
    sidecar = Path(sidecar) if sidecar else sidecar_path_for(db_path)
    if not sidecar.is_file():
        return {"skipped": f"사이드카 없음({sidecar.name})", "reset": reset(db_path)}
    side = read_sidecar(sidecar, strict=strict)
    if "error" in side:
        log(f"  client-cache: 사이드카를 읽지 못해 건너뜀: {side['error']}")
        return {"skipped": f"사이드카를 읽지 못함: {side['error']}", "reset": reset(db_path)}
    con = sqlite3.connect(str(db_path), timeout=60)
    rep: dict = {}
    try:
        with con:
            con.execute(FILLS_SCHEMA)
            for t in HAS_KO_SOURCE:
                if "ko_source" not in {r[1] for r in con.execute(f"PRAGMA table_info({t})")}:
                    con.execute(f"ALTER TABLE {t} ADD COLUMN ko_source TEXT")
            restored = _restore(con)
            r = con.execute("SELECT value FROM meta WHERE key='generated_at'").fetchone()
            bid = r[0] if r else None
            mirror = _has_table(con, "names_ko")
            for kind in KINDS:
                table = TABLE_OF[kind]
                cur = {r[0]: r[1] for r in con.execute(f"SELECT id, name_ko FROM {table}")}
                fill, unknown, disagree = [], 0, []
                for k in sorted(side[kind], key=int):
                    v, i = side[kind][k], int(k)
                    if i not in cur:
                        unknown += 1
                    elif _empty(cur[i]):
                        fill.append((i, v["name"], _tag(v)))
                    elif cur[i] != v["name"]:
                        disagree.append([i, cur[i], v["name"]])
                if table in HAS_KO_SOURCE:
                    con.executemany(f"UPDATE {table} SET name_ko=?, ko_source=? WHERE id=?", [(n, t, i) for i, n, t in fill])
                else:
                    con.executemany(f"UPDATE {table} SET name_ko=? WHERE id=?", [(n, i) for i, n, _ in fill])
                con.executemany("INSERT INTO value_fills VALUES(?,?,?,?,?,?,?)",
                                [(table, i, "name_ko", n, f"{t} koKR", POLICY, bid) for i, n, t in fill])
                if mirror and kind in NAMES_KO_KIND:
                    con.executemany("UPDATE names_ko SET name_ko=? WHERE kind=? AND id=?", [(n, NAMES_KO_KIND[kind], i) for i, n, _ in fill])
                rep[kind] = {"sidecar": len(side[kind]), "filled": len(fill), "unknown_id": unknown, "disagree": len(disagree),
                             "disagree_sample": disagree[:10]}
            con.execute("INSERT OR REPLACE INTO meta VALUES('client_cache_report', ?)", (json.dumps(rep, ensure_ascii=False),))
    finally:
        con.close()
    log("  client-cache: 채움 " + ", ".join(f"{k} {rep[k]['filled']}" for k in KINDS)
        + f" (되돌린 칸 {restored}), 기존 값과 다름 " + ", ".join(f"{k} {rep[k]['disagree']}" for k in KINDS))
    return {k: {a: b for a, b in v.items() if not a.endswith("_sample")} for k, v in rep.items()} | {"restored": restored}
