"""클라이언트 캐시(WDB) koKR 크리처 이름 학습 → 사이드카 → npcs.name_ko 채움 (docs/14 41절, 정책 ko_fill_client_wdb).

사용자 결정(2026-12-05): 게임 클라이언트 캐시를 읽는 방식은 개발 과정에서 학습 방식으로 쓰고, 배포 후에는 유지하지 않는다.
- `harvest` 는 개발자 PC 에서 `build --npc-names` 로만 불린다. 캐시 `<게임>/Cache/WDB/koKR/creaturecache.wdb` 를 읽기만 한다.
- 전체 `build`(배포 경로)는 캐시를 읽지 않고 `apply` 로 사이드카 `data/db/collected/npc_names_ko.json` 만 적용한다.
- 캐시는 게임이 받은 NPC 만 담고 패치·정리 때 비워지며, 형식에 문서가 없어 패치로 깨질 수 있다. 그래서 사이드카에 누적한다.
- 레코드 배치 `[관찰]`(문서 근거 없음): 머리말 24바이트(`WMOB`, 빌드, 로케일 `RKok`, 레코드 크기, 판, 0) 뒤
  `(id u32, 길이 u32, 내용)` 이 이어지고, 내용 오프셋 4(0부터)가 이름 길이(NUL 포함), 오프셋 15부터 이름이다.
  이 규칙이 맞지 않는 레코드는 추측하지 않고 건너뛰어 건수만 센다.
- 이름 정책(clean_name): NFC 정규화 → 공백 구분자(Zs: NBSP, U+3000 포함)를 일반 공백으로 접음 → 앞뒤 공백 제거 → 길이 검사.
  C*(Cc, Cf, Cs, Co, Cn)와 Zl/Zp(U+2028/2029)가 있으면 버린다. 한글이 하나도 없으면 버린다(번역이 없는 영어 원문은
  name_ko 를 NULL 로 두는 기존 규칙, 11.2절). 한글이 아닌 글자(라틴, 전각 라틴, 키릴 등)가 섞인 이름은 클라이언트가
  보여 주는 값 그대로 쓰고 `mixed` 로 센다.
- 같은 사이드카에 애드온이 게임 툴팁으로 읽은 이름도 모은다(docs/14 43절, 출처 `addon-tooltip`, 항목의 `src`).
  와스크 서비스가 NAMES 프레임의 `g<id>` 를 `merge_addon` 으로 넣는다. 이 경로는 캐시를 읽지 않아 배포 후에도 쓴다.
  채운 행은 ko_source='addon-tooltip@<받은 날짜>' 이고, 되돌리기·우선순위·이전 값 기록은 캐시 학습분과 같다.
"""
import json
import os
import re
import sqlite3
import struct
import time
import unicodedata
from pathlib import Path

DEFAULT_GAME_ROOT = r"C:\World of Warcraft\_forever_"
CACHE_REL = Path("Cache") / "WDB" / "koKR" / "creaturecache.wdb"
SIDECAR_NAME = "collected/npc_names_ko.json"
POLICY = "ko_fill_client_wdb"
SOURCE = "client-wdb"
ADDON_SOURCE = "addon-tooltip"                                # 애드온 툴팁 수집(43절). 항목의 src 로 구분한다
SOURCES = (SOURCE, ADDON_SOURCE)
OURS_SQL = "(ko_source LIKE 'client-wdb@%' OR ko_source LIKE 'addon-tooltip@%')"   # 이 단계가 채운 행
PLACEHOLDERS = frozenset({"알 수 없음", "알수없음"})            # 게임이 이름 대신 보여 주는 자리표시(UNKNOWNOBJECT). 이름으로 쓰지 않는다
ADDON_NAME_MAX = 40                                           # 수집 NAMES(nc) 이름 상한. DB 의 한국어 NPC 이름 최대 39자(43절). 애드온 NAME_CHARS 와 같다
LEARN_NAME_MAX = 29                                           # 학습 NAMES·이름 사전 값은 30자에서 잘려 오므로 29자 이하만 받는다(13.4절)
ADDON_ID_MAX = 99_999_999                                     # 애드온 ID_HI 와 같다. npcs.id 최대 6,110,000 [관찰 2026-12-05]
ALT_KEEP = 5                                                  # 같은 id 에 앞서 받은 다른 이름을 이만큼 남긴다(verify 의 충돌 보고)
_TAG = re.compile(r"</?[A-Za-z][^<>]*>")
_ASCII_OK = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 .,'\"-()[]:/!?&<>")
_CP_OK = ((0xA0, 0xA0), (0xB7, 0xB7), (0xC0, 0xD6), (0xD8, 0xF6), (0xF8, 0x24F), (0x1100, 0x11FF), (0x2013, 0x2014),
          (0x2018, 0x2019), (0x201C, 0x201D), (0x2160, 0x217F), (0x30FB, 0x30FB), (0x3130, 0x318F), (0xA960, 0xA97F),
          (0xAC00, 0xD7A3), (0xD7B0, 0xD7FF))   # 애드온 NpcNames.lua 의 CP_OK 와 같은 목록
_DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
HEADER = 24
NAME_OFF = 15
MAX_NAME = 100
HANGUL = re.compile("[가-힣]")
_HANGUL_BLOCKS = ((0x1100, 0x11FF), (0x3130, 0x318F), (0xA960, 0xA97F), (0xAC00, 0xD7A3), (0xD7B0, 0xD7FF))
_ID = re.compile(r"[0-9]+")
MAX_ID_DIGITS = 10                                           # NPC id 는 32비트 정수. 더 긴 숫자 키는 int() 변환 한계(4,300자리)·SQLite 정수 범위 밖이라 버린다
FILLS_SCHEMA = ("CREATE TABLE IF NOT EXISTS value_fills(table_name TEXT NOT NULL, row_id INTEGER NOT NULL, field TEXT NOT NULL, "
                "final_value TEXT, source TEXT, policy_id TEXT NOT NULL, build_id TEXT)")
PREV_SCHEMA = "CREATE TABLE IF NOT EXISTS client_wdb_prev(npc_id INTEGER PRIMARY KEY, name_ko TEXT, ko_source TEXT)"


class WdbError(ValueError):
    pass


def cache_path(game_root=None) -> Path:
    """인자 > 환경변수 WOWF_GAME_ROOT > 기본 경로."""
    root = game_root or os.environ.get("WOWF_GAME_ROOT") or DEFAULT_GAME_ROOT
    return Path(root) / CACHE_REL


def sidecar_path_for(db_path: Path) -> Path:
    return Path(db_path).parent / SIDECAR_NAME


def _is_hangul(ch: str) -> bool:
    o = ord(ch)
    return any(a <= o <= b for a, b in _HANGUL_BLOCKS)


def clean_name(name) -> tuple[str, str | None]:
    """(상태, 정규화한 이름). 상태: 'ok' | 'mixed'(한글 + 한글 아닌 글자) | 'no_hangul' | 'bad'(C*·Zl·Zp, 빈 값, 너무 김)."""
    if not isinstance(name, str):
        return "bad", None
    t = unicodedata.normalize("NFC", name)
    out = []
    for ch in t:
        cat = unicodedata.category(ch)
        if cat.startswith("C") or cat in ("Zl", "Zp"):
            return "bad", None
        out.append(" " if cat == "Zs" else ch)
    t = "".join(out).strip()
    if not t or len(t) > MAX_NAME:
        return "bad", None
    if not HANGUL.search(t):
        return "no_hangul", None
    mixed = any(unicodedata.category(ch).startswith("L") and not _is_hangul(ch) for ch in t)
    return ("mixed" if mixed else "ok"), t


def addon_name_check(name, max_len: int = ADDON_NAME_MAX) -> tuple[str | None, str | None]:
    """애드온 툴팁 이름의 품질 검사(43절). (거부 사유 또는 None, 정규화한 이름).
    사유: bad(C*·빈 값), placeholder, markup(| 또는 태그 모양), symbol(허용 목록 밖 글자: 이모지·기호 등), no_hangul, long.
    허용 글자: ASCII 영문·숫자·공백·. , ' " - ( ) [ ] : / ! ? & < >, 한글 블록, 라틴 확장(×÷ 제외), 중점(U+00B7, U+30FB),
    로마 숫자(U+2160~217F), 따옴표·대시(U+2013~2014, 2018~2019, 201C~201D). 애드온 cleanNpcName 과 같은 규칙이다."""
    st, t = clean_name(name)
    if st == "bad":
        return "bad", None
    t = t if t is not None else unicodedata.normalize("NFC", name).strip()
    if t in PLACEHOLDERS:
        return "placeholder", None
    if "|" in t or _TAG.search(t):
        return "markup", None
    for ch in t:
        o = ord(ch)
        if o < 0x80:
            if ch not in _ASCII_OK:
                return "symbol", None
        elif not any(a <= o <= b for a, b in _CP_OK):
            return "symbol", None
    if st == "no_hangul":
        return "no_hangul", None
    if len(t) > max_len:
        return "long", None
    return None, t


def addon_id_ok(k) -> str | None:
    """사이드카 키 규칙(ASCII 숫자, 1..ADDON_ID_MAX). 통과하면 정규화한 키 문자열."""
    key = str(k) if isinstance(k, (str, int)) and not isinstance(k, bool) else ""
    if not (_ID.fullmatch(key) and len(key) <= MAX_ID_DIGITS and 0 < int(key) <= ADDON_ID_MAX):
        return None
    return str(int(key))


def name_status(name) -> str:
    return clean_name(name)[0]


def parse_creature_cache(data: bytes) -> dict:
    """반환: {"build", "locale", "records", "invalid", "no_hangul", "mixed", "names": {id: 이름}}. 머리말이 다르면 WdbError."""
    if len(data) < HEADER or data[:4] != b"BOMW":
        raise WdbError("creaturecache 머리말이 아니다(WMOB)")
    build = struct.unpack("<I", data[4:8])[0]
    locale = data[8:12][::-1].decode("ascii", "replace")
    if locale != "koKR":
        raise WdbError(f"로케일이 koKR 가 아니다({locale})")
    names, cnt, i = {}, {"records": 0, "invalid": 0, "no_hangul": 0, "mixed": 0}, HEADER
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
        n = body[4] if len(body) > 4 else 0
        raw = body[NAME_OFF:NAME_OFF + n]
        if n < 2 or len(raw) != n or raw[-1] != 0 or 0 in raw[:-1]:
            cnt["invalid"] += 1
            continue
        try:
            st, name = clean_name(raw[:-1].decode("utf-8"))
        except UnicodeDecodeError:
            cnt["invalid"] += 1
            continue
        if st in ("bad", "no_hangul"):
            cnt["invalid" if st == "bad" else "no_hangul"] += 1
            continue
        cnt["mixed"] += st == "mixed"
        names[rid] = name
    return {"build": build, "locale": locale, **cnt, "names": names}


def read_sidecar(path: Path, strict: bool = True) -> dict:
    """`{"_meta": {...}, "names": {"<npcID>": {"name", "build", "seen"}}}`. 이름 정책에 맞지 않는 항목은 버린다.
    파일이 JSON 이 아니면 strict 일 때 WdbError, 아니면 빈 사이드카."""
    p = Path(path)
    if not p.is_file():
        return {"_meta": {"source": SOURCE}, "names": {}}
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(d, dict):
            raise ValueError("최상위가 객체가 아님")
        names = d.get("names", {})
        if not isinstance(names, dict):
            raise ValueError("names 가 객체가 아님")
    except (OSError, ValueError) as ex:
        if strict:
            raise WdbError(f"사이드카를 읽지 못함({p.name}): {str(ex)[:80]}") from None
        return {"_meta": {"source": SOURCE}, "names": {}, "error": str(ex)[:80]}
    out, dup, long_keys = {}, 0, 0
    for k, v in names.items():
        if not (isinstance(k, str) and _ID.fullmatch(k) and isinstance(v, dict)):   # ASCII 숫자만(전각·위 첨자 숫자 거부)
            continue
        if len(k) > MAX_ID_DIGITS:                              # int("9"*5000) 은 ValueError 라 변환 전에 거른다
            long_keys += 1
            continue
        st, name = clean_name(v.get("name"))
        if st not in ("ok", "mixed"):
            continue
        key = str(int(k))                                       # "0221471" → "221471"
        if key in out:
            dup += 1                                            # 같은 id 는 처음 것만
            continue
        if name in PLACEHOLDERS:
            continue
        b = v.get("build")
        out[key] = {"name": name, "build": b if isinstance(b, int) and not isinstance(b, bool) else None,
                    "seen": v.get("seen") if isinstance(v.get("seen"), str) else None}
        if v.get("src") == ADDON_SOURCE:                        # 캐시 학습분은 src 를 두지 않는다(예전 파일과 같은 모양)
            out[key]["src"] = ADDON_SOURCE
        alt = v.get("alt")
        if isinstance(alt, list):
            alt = [a for a in alt if isinstance(a, str) and a != name][:ALT_KEEP]
            if alt:
                out[key]["alt"] = alt
    meta = d.get("_meta") if isinstance(d.get("_meta"), dict) else {}
    return {"_meta": dict(meta, source=SOURCE), "names": out, "duplicate_ids": dup, "long_keys": long_keys}


def harvest(sidecar: Path, game_root=None, now=None, log=print) -> dict:
    """개발자 PC 전용(`build --npc-names`). 캐시의 이름을 사이드카에 누적한다(새 id 추가, 이름이 바뀌면 최신으로).
    캐시가 없으면 사이드카를 그대로 둔다. 캐시나 사이드카가 깨졌으면 WdbError 이고 사이드카를 쓰지 않는다."""
    src = cache_path(game_root)
    if not src.is_file():
        log(f"  client-wdb: 캐시 없음({src.name}), 사이드카 유지")
        return {"skipped": "캐시 없음"}
    parsed = parse_creature_cache(src.read_bytes())
    side = read_sidecar(sidecar, strict=True)
    day = now or time.strftime("%Y-%m-%d")
    added = changed = 0
    for rid, name in parsed["names"].items():
        cur = side["names"].get(str(rid))
        if cur is None:
            added += 1
        elif cur["name"] != name:
            changed += 1
        elif cur.get("build") == parsed["build"]:
            continue
        side["names"][str(rid)] = {"name": name, "build": parsed["build"], "seen": day}
    side["_meta"].update({"build": parsed["build"], "harvested_at": day, "locale": parsed["locale"]})
    _write_sidecar(sidecar, side)
    res = {"cache_build": parsed["build"], "records": parsed["records"], "invalid": parsed["invalid"],
           "no_hangul": parsed["no_hangul"], "mixed": parsed["mixed"], "cache_names": len(parsed["names"]),
           "added": added, "changed": changed, "sidecar_names": len(side["names"])}
    log(f"  client-wdb: 캐시 {parsed['records']}건(규칙 불일치 {parsed['invalid']}, 한글 없음 {parsed['no_hangul']}), "
        f"사이드카 새 {added}, 바뀜 {changed}, 누적 {len(side['names'])}")
    return res


def _write_sidecar(sidecar: Path, side: dict) -> None:
    side.pop("duplicate_ids", None)
    side.pop("long_keys", None)
    side["names"] = dict(sorted(side["names"].items(), key=lambda kv: int(kv[0])))
    Path(sidecar).parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(str(sidecar) + f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(side, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, sidecar)


def merge_addon(sidecar: Path, names: dict, day: str | None = None, max_len: int = ADDON_NAME_MAX, add_only: bool = False) -> dict:
    """애드온이 게임 툴팁으로 읽은 NPC 이름(서비스가 NAMES 의 g<id> 로 받음)을 사이드카에 누적한다(43절).
    names: {id(int 또는 숫자 문자열): 이름}. 키는 addon_id_ok(ASCII 숫자, 1..99,999,999), 이름은 addon_name_check(max_len) 를 통과해야 한다.
    같은 이름이면 그대로 두고, 다른 이름(캐시 학습분 포함)이면 최신 값으로 바꾸고 changed 로 센다. 앞의 이름은 항목의 alt 에 남긴다.
    add_only 면 사이드카에 없는 id 만 더한다(이름 사전 옮기기: 더 최근의 툴팁 값을 옛 값으로 되돌리지 않게).
    사이드카가 깨졌으면 WdbError 이고 쓰지 않는다."""
    side = read_sidecar(sidecar, strict=True)
    day = day if isinstance(day, str) and _DAY.fullmatch(day) else time.strftime("%Y-%m-%d")
    added = changed = same = rejected = kept = 0
    reasons: dict[str, int] = {}
    for k, v in (names or {}).items():
        key = addon_id_ok(k)
        why, name = ("id", None) if key is None else addon_name_check(v, max_len)
        if why:
            rejected += 1
            reasons[why] = reasons.get(why, 0) + 1
            continue
        cur = side["names"].get(key)
        if cur is not None and add_only:
            kept += 1
            continue
        if cur is not None and cur["name"] == name:
            same += 1
            continue
        ent = {"name": name, "build": None, "seen": day, "src": ADDON_SOURCE}
        if cur is None:
            added += 1
        else:
            changed += 1
            alt = [cur["name"]] + [a for a in cur.get("alt", []) if a not in (cur["name"], name)]
            ent["alt"] = alt[:ALT_KEEP]
        side["names"][key] = ent
    if added or changed:
        side["_meta"]["addon_merged_at"] = day
        _write_sidecar(sidecar, side)
    return {"added": added, "changed": changed, "same": same, "rejected": rejected, "kept": kept,
            "reject_reasons": dict(sorted(reasons.items())), "sidecar_names": len(side["names"])}


def _restore(con) -> None:
    """이전 실행이 채운 행(ko_source client-wdb@…, addon-tooltip@…)을 채우기 전 값으로 되돌린다(client_wdb_prev, 없으면 NULL)."""
    con.execute("UPDATE npcs SET name_ko=(SELECT p.name_ko FROM client_wdb_prev p WHERE p.npc_id=npcs.id), "
                "ko_source=(SELECT p.ko_source FROM client_wdb_prev p WHERE p.npc_id=npcs.id) "
                f"WHERE {OURS_SQL}")
    if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='names_ko'").fetchone():
        con.execute("UPDATE names_ko SET name_ko=(SELECT n.name_ko FROM npcs n WHERE n.id=names_ko.id) "
                    "WHERE kind='npc' AND id IN (SELECT npc_id FROM client_wdb_prev)")
    con.execute("DELETE FROM client_wdb_prev")
    con.execute("DELETE FROM value_fills WHERE policy_id=?", (POLICY,))


def reset(db_path: Path) -> int:
    """이 단계가 채운 행을 채우기 전 값으로 되돌린다. build --wago, --foreverdb 가 자기 채움 전에 불러
    전체 build 와 같은 순서(wago → forever-db → 사이드카)가 되게 한다. 되돌린 행 수를 준다."""
    if not Path(db_path).is_file():
        return 0
    con = sqlite3.connect(str(db_path), timeout=60)
    try:
        with con:
            cols = {r[1] for r in con.execute("PRAGMA table_info(npcs)")}
            if "ko_source" not in cols:
                return 0
            n = con.execute(f"SELECT COUNT(*) FROM npcs WHERE {OURS_SQL}").fetchone()[0]
            con.execute(FILLS_SCHEMA)
            con.execute(PREV_SCHEMA)
            _restore(con)
            return n
    finally:
        con.close()


def _fillable(src) -> bool:
    """apply 가 채우거나 바꿀 수 있는 행의 출처: 빈 칸(src 없음과 값 없음은 호출한 쪽이 본다), forever-db, 이 단계의 채움."""
    s_ = src or ""
    return s_.startswith("foreverdb@") or s_.startswith(SOURCE + "@") or s_.startswith(ADDON_SOURCE + "@")


def verify(db_path: Path, sidecar: Path | None = None) -> dict:
    """사이드카 → DB 반영 전 검증 보고(읽기 전용, docs/14 43.6). DB 와 사이드카를 바꾸지 않는다.
    항목마다: (1) id 가 npcs 에 있는지, (2) 이름(캐시 학습분 포함)이 43.1절 규칙(마크업·기호·길이)을 통과하는지,
    (3) l10n·wago 값과 다르면 disagree(반영하지 않음), (4) 같은 id 를 다른 이름으로 받은 적이 있으면(alt) conflict.
    결과: pass(채우거나 바꿀 항목), same(이미 같은 값), disagree, conflict, rejected(사유별) 건수와 id 순 목록."""
    sidecar = Path(sidecar) if sidecar else sidecar_path_for(db_path)
    side = read_sidecar(sidecar, strict=False)
    if "error" in side:
        return {"error": f"사이드카를 읽지 못함: {side['error']}"}
    if not Path(db_path).is_file():
        return {"error": f"DB 없음({Path(db_path).name})"}
    con = sqlite3.connect(f"file:{Path(db_path).resolve().as_posix()}?mode=ro", uri=True)
    try:
        src_col = "ko_source" if "ko_source" in {r[1] for r in con.execute("PRAGMA table_info(npcs)")} else "NULL"
        cur_rows = {r[0]: (r[1], r[2]) for r in con.execute(f"SELECT id, name_ko, {src_col} FROM npcs")}
        prev = {}
        if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='client_wdb_prev'").fetchone():
            prev = {r[0]: (r[1], r[2]) for r in con.execute("SELECT npc_id, name_ko, ko_source FROM client_wdb_prev")}
    finally:
        con.close()
    passed, same, disagree, conflict, rejects = [], [], [], [], []
    reasons: dict[str, int] = {}
    for k in sorted(side["names"], key=int):
        v, i = side["names"][k], int(k)
        why = None
        if i not in cur_rows:
            why = "unknown_id"
        else:
            why = addon_name_check(v["name"], ADDON_NAME_MAX)[0]   # 캐시 학습분도 같은 품질 기준
        if why:
            reasons[why] = reasons.get(why, 0) + 1
            rejects.append([i, why])
            continue
        if v.get("alt"):
            conflict.append([i, v["name"], list(v["alt"])])
        cur, src = cur_rows[i]
        if src is not None and (src.startswith(SOURCE + "@") or src.startswith(ADDON_SOURCE + "@")):
            cur, src = prev.get(i, (None, None))               # 이 단계가 채운 행은 채우기 전 값으로 판단한다(apply 와 같다)
        if cur == v["name"]:
            same.append(i)
        elif cur is None or _fillable(src):
            passed.append(i)
        else:
            disagree.append([i, cur, v["name"], src])
    return {"sidecar_names": len(side["names"]), "pass": len(passed), "same": len(same), "disagree": len(disagree),
            "conflict": len(conflict), "rejected": sum(reasons.values()), "reject_reasons": dict(sorted(reasons.items())),
            "disagree_list": disagree, "conflict_list": conflict, "reject_list": rejects}


def apply(db_path: Path, sidecar: Path | None = None, log=print, strict: bool = False) -> dict:
    """사이드카 이름으로 npcs.name_ko 를 채운다. 캐시는 읽지 않는다(배포 경로에서도 불린다).
    먼저 이전 실행이 채운 행을 채우기 전 값으로 되돌린 뒤 다시 판단한다(사이드카에서 지운 id 는 원래 값으로 돌아간다).
    대상: 비었거나 forever-db 로 채운 행. QuestieDB l10n·클라이언트 DB2(wago) 값은 덮어쓰지 않고, 다르면 disagree 로 센다.
    채우기 전 값은 client_wdb_prev 와 value_fills.source 에 남긴다. strict 면 사이드카가 깨졌을 때 WdbError."""
    sidecar = Path(sidecar) if sidecar else sidecar_path_for(db_path)
    if not sidecar.is_file():
        return {"skipped": f"사이드카 없음({sidecar.name})", "reset": reset(db_path)}   # 이전 채움을 남기지 않는다
    side = read_sidecar(sidecar, strict=strict)
    if "error" in side:
        log(f"  client-wdb: 사이드카를 읽지 못해 건너뜀: {side['error']}")
        return {"skipped": f"사이드카를 읽지 못함: {side['error']}", "reset": reset(db_path)}
    names = side["names"]
    con = sqlite3.connect(str(db_path), timeout=60)
    try:
        with con:
            if "ko_source" not in {r[1] for r in con.execute("PRAGMA table_info(npcs)")}:
                con.execute("ALTER TABLE npcs ADD COLUMN ko_source TEXT")
            con.execute(FILLS_SCHEMA)
            con.execute(PREV_SCHEMA)
            _restore(con)
            ours = {r[0]: (r[1], r[2]) for r in con.execute("SELECT id, name_ko, ko_source FROM npcs")}
            r = con.execute("SELECT value FROM meta WHERE key='generated_at'").fetchone()
            bid = r[0] if r else None
            fill, unknown, disagree, replaced, rejected = [], 0, [], [], 0
            for k in sorted(names, key=int):
                v, i = names[k], int(k)
                if i not in ours:
                    unknown += 1
                    continue
                if addon_name_check(v["name"], ADDON_NAME_MAX)[0]:
                    rejected += 1                                   # 출처와 관계없이 이름 규칙(43.1)을 통과해야 반영한다(손으로 고친 사이드카 대비)
                    continue
                cur, src = ours[i]
                if cur is None or (src or "").startswith("foreverdb@"):
                    tag = f"{ADDON_SOURCE}@{v.get('seen')}" if v.get("src") == ADDON_SOURCE else f"{SOURCE}@{v.get('build')}"
                    fill.append((i, v["name"], tag, cur, src))
                    if cur is not None and cur != v["name"]:
                        replaced.append([i, cur, v["name"], src])
                elif cur != v["name"]:
                    disagree.append([i, cur, v["name"], src])
            con.executemany("INSERT INTO client_wdb_prev VALUES(?,?,?)", [(i, cur, src) for i, _, _, cur, src in fill])
            con.executemany("UPDATE npcs SET name_ko=?, ko_source=? WHERE id=?", [(n, t, i) for i, n, t, _, _ in fill])
            con.executemany("INSERT INTO value_fills VALUES(?,?,?,?,?,?,?)",
                            [("npcs", i, "name_ko", n, t + (" koKR addon tooltip" if t.startswith(ADDON_SOURCE) else " koKR creaturecache")
                              + (f" (이전 {src}: {cur})" if cur else ""), POLICY, bid) for i, n, t, cur, src in fill])
            if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='names_ko'").fetchone():
                con.executemany("UPDATE names_ko SET name_ko=? WHERE kind='npc' AND id=?", [(n, i) for i, n, _, _, _ in fill])
            new = sum(1 for f in fill if f[3] is None)
            by_src = {s_: sum(1 for f in fill if f[2].startswith(s_ + "@")) for s_ in SOURCES}
            rep = {"sidecar_names": len(names), "filled": len(fill), "new": new, "replaced_foreverdb": len(replaced),
                   "filled_by_source": by_src,
                   "unknown_npc_ids": unknown, "disagree": len(disagree), "rejected": rejected,
                   "replaced_sample": replaced[:20], "disagree_sample": disagree[:20]}
            con.execute("INSERT OR REPLACE INTO meta VALUES('client_wdb_report', ?)", (json.dumps(rep, ensure_ascii=False),))
    finally:
        con.close()
    log(f"  client-wdb: npcs.name_ko 채움 {len(fill)}(새로 {new}, forever-db 값 바꿈 {len(replaced)}; "
        f"캐시 {by_src[SOURCE]}, 애드온 툴팁 {by_src[ADDON_SOURCE]}), DB 에 없는 id {unknown}, 기존 값과 다름(충돌) {len(disagree)}")
    return {k: v for k, v in rep.items() if not k.endswith("_sample")}
