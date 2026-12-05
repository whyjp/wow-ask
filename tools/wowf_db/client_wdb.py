"""클라이언트 캐시(WDB) koKR 크리처 이름 → 사이드카 → npcs.name_ko 빈 칸 채움 (docs/14 40절, 정책 ko_fill_client_wdb).

- 읽기 전용: `<게임>/Cache/WDB/koKR/creaturecache.wdb` 를 읽기만 한다. 게임 폴더에 쓰지 않는다.
- 캐시는 게임이 실제로 받은 NPC 만 쌓이고 패치·정리 때 비워지므로, 읽은 이름을 사이드카
  `data/db/collected/npc_names_ko.json`(gitignore, 사용자 PC 로컬 전용)에 누적한다. 빌드는 사이드카만 읽는다.
- 값은 사용자 PC 밖으로 내보내지 않는다(docs/25 6절). 채운 행은 ko_source='client-wdb@<캐시 빌드>' 로 구분한다.
- 레코드 배치는 추정이다 `[추정]`: 머리말 24바이트(`WMOB`, 빌드, 로케일 `RKok`, 레코드 크기, 판, 0) 뒤
  `(id u32, 길이 u32, 내용)` 이 이어지고, 내용의 4번째 바이트가 이름 길이(NUL 포함), 15번째 바이트부터 이름이다.
  이 규칙이 맞지 않는 레코드는 추측하지 않고 건너뛰어 건수만 센다.
"""
import json
import os
import re
import sqlite3
import struct
import time
from pathlib import Path

DEFAULT_GAME_ROOT = r"C:\World of Warcraft\_forever_"
CACHE_REL = Path("Cache") / "WDB" / "koKR" / "creaturecache.wdb"
SIDECAR_NAME = "collected/npc_names_ko.json"
POLICY = "ko_fill_client_wdb"
SOURCE = "client-wdb"
HEADER = 24
NAME_OFF = 15
HANGUL = re.compile("[가-힣]")
_CTRL = re.compile(r"[\x00-\x1f\x7f]")
FILLS_SCHEMA = ("CREATE TABLE IF NOT EXISTS value_fills(table_name TEXT NOT NULL, row_id INTEGER NOT NULL, field TEXT NOT NULL, "
                "final_value TEXT, source TEXT, policy_id TEXT NOT NULL, build_id TEXT)")


class WdbError(ValueError):
    pass


def cache_path(game_root=None) -> Path:
    """인자 > 환경변수 WOWF_GAME_ROOT > 기본 경로."""
    root = game_root or os.environ.get("WOWF_GAME_ROOT") or DEFAULT_GAME_ROOT
    return Path(root) / CACHE_REL


def sidecar_path_for(db_path: Path) -> Path:
    return Path(db_path).parent / SIDECAR_NAME


def parse_creature_cache(data: bytes) -> dict:
    """반환: {"build", "locale", "records", "invalid", "names": {id: 이름}}. 머리말이 다르면 WdbError."""
    if len(data) < HEADER or data[:4] != b"BOMW":
        raise WdbError("creaturecache 머리말이 아니다(WMOB)")
    build = struct.unpack("<I", data[4:8])[0]
    locale = data[8:12][::-1].decode("ascii", "replace")
    if locale != "koKR":
        raise WdbError(f"로케일이 koKR 가 아니다({locale})")
    names, records, invalid, i = {}, 0, 0, HEADER
    while i + 8 <= len(data):
        rid, ln = struct.unpack("<II", data[i:i + 8])
        if rid == 0 and ln == 0:
            break
        body = data[i + 8:i + 8 + ln]
        i += 8 + ln
        if len(body) < ln:
            invalid += 1
            break
        records += 1
        n = body[4] if len(body) > 4 else 0
        raw = body[NAME_OFF:NAME_OFF + n]
        if n < 2 or len(raw) != n or raw[-1] != 0 or 0 in raw[:-1]:
            invalid += 1
            continue
        try:
            name = raw[:-1].decode("utf-8").strip()
        except UnicodeDecodeError:
            invalid += 1
            continue
        if not HANGUL.search(name) or _CTRL.search(name) or len(name) > 100:
            invalid += 1
            continue
        names[rid] = name
    return {"build": build, "locale": locale, "records": records, "invalid": invalid, "names": names}


def read_sidecar(path: Path) -> dict:
    """`{"_meta": {...}, "names": {"<npcID>": {"name", "build", "seen"}}}`. 잘못된 항목은 버린다."""
    p = Path(path)
    if not p.is_file():
        return {"_meta": {"source": SOURCE}, "names": {}}
    d = json.loads(p.read_text(encoding="utf-8"))
    out = {}
    for k, v in (d.get("names") or {}).items():
        if (isinstance(k, str) and k.isdigit() and isinstance(v, dict) and isinstance(v.get("name"), str)
                and HANGUL.search(v["name"]) and not _CTRL.search(v["name"])):
            out[k] = {"name": v["name"].strip(), "build": v.get("build"), "seen": v.get("seen")}
    meta = d.get("_meta") if isinstance(d.get("_meta"), dict) else {}
    return {"_meta": dict(meta, source=SOURCE), "names": out}


def harvest(sidecar: Path, game_root=None, now=None, log=print) -> dict:
    """캐시의 이름을 사이드카에 누적한다(새 id 추가, 이름이 바뀌면 최신으로). 캐시가 없으면 사이드카를 그대로 둔다."""
    src = cache_path(game_root)
    if not src.is_file():
        log(f"  client-wdb: 캐시 없음({src.name}), 사이드카 유지")
        return {"skipped": "캐시 없음"}
    parsed = parse_creature_cache(src.read_bytes())
    day = now or time.strftime("%Y-%m-%d")
    side = read_sidecar(sidecar)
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
    side["names"] = dict(sorted(side["names"].items(), key=lambda kv: int(kv[0])))
    Path(sidecar).parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(str(sidecar) + ".tmp")
    tmp.write_text(json.dumps(side, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, sidecar)
    res = {"cache_build": parsed["build"], "records": parsed["records"], "invalid": parsed["invalid"],
           "cache_names": len(parsed["names"]), "added": added, "changed": changed, "sidecar_names": len(side["names"])}
    log(f"  client-wdb: 캐시 {parsed['records']}건(규칙 불일치 {parsed['invalid']}), 사이드카 새 {added}, 바뀜 {changed}, "
        f"누적 {len(side['names'])}")
    return res


def apply(db_path: Path, sidecar: Path | None = None, log=print) -> dict:
    """사이드카 이름으로 npcs.name_ko 를 채운다. 대상: 비었거나 forever-db 로 채웠거나 이 단계가 채운 행.
    QuestieDB l10n·클라이언트 DB2(wago) 값은 덮어쓰지 않고, 다르면 meta.client_wdb_report 의 disagree 로만 센다."""
    sidecar = Path(sidecar) if sidecar else sidecar_path_for(db_path)
    if not sidecar.is_file():
        return {"skipped": f"사이드카 없음({sidecar.name})"}
    try:
        names = read_sidecar(sidecar)["names"]
    except (OSError, ValueError) as ex:
        return {"skipped": f"사이드카를 읽지 못함: {str(ex)[:80]}"}
    con = sqlite3.connect(str(db_path), timeout=60)
    try:
        with con:
            if "ko_source" not in {r[1] for r in con.execute("PRAGMA table_info(npcs)")}:
                con.execute("ALTER TABLE npcs ADD COLUMN ko_source TEXT")
            con.execute(FILLS_SCHEMA)
            con.execute("DELETE FROM value_fills WHERE policy_id=?", (POLICY,))
            ours = {r[0]: (r[1], r[2]) for r in con.execute("SELECT id, name_ko, ko_source FROM npcs")}
            r = con.execute("SELECT value FROM meta WHERE key='generated_at'").fetchone()
            bid = r[0] if r else None
            fill, promoted, unknown, disagree = [], 0, 0, []
            for k, v in names.items():
                i = int(k)
                if i not in ours:
                    unknown += 1
                    continue
                cur, src = ours[i]
                src = src or ""
                if cur is None or src.startswith("foreverdb@") or src.startswith(SOURCE + "@"):
                    promoted += cur is not None and src.startswith("foreverdb@") and cur != v["name"]
                    fill.append((i, v["name"], f"{SOURCE}@{v.get('build')}"))
                elif cur != v["name"]:
                    disagree.append([i, cur, v["name"]])
            con.executemany("UPDATE npcs SET name_ko=?, ko_source=? WHERE id=?", [(n, t, i) for i, n, t in fill])
            con.executemany("INSERT INTO value_fills VALUES(?,?,?,?,?,?,?)",
                            [("npcs", i, "name_ko", n, t + " koKR creaturecache", POLICY, bid) for i, n, t in fill])
            if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='names_ko'").fetchone():
                con.executemany("UPDATE names_ko SET name_ko=? WHERE kind='npc' AND id=?", [(n, i) for i, n, _ in fill])
            new = sum(1 for i, _, _ in fill if ours[i][0] is None)
            rep = {"sidecar_names": len(names), "filled": len(fill), "new": new, "promoted_foreverdb_changed": promoted,
                   "unknown_npc_ids": unknown, "disagree": len(disagree), "disagree_sample": disagree[:20]}
            con.execute("INSERT OR REPLACE INTO meta VALUES('client_wdb_report', ?)", (json.dumps(rep, ensure_ascii=False),))
    finally:
        con.close()
    log(f"  client-wdb: npcs.name_ko 채움 {len(fill)}(새로 {new}), DB 에 없는 id {unknown}, 기존 값과 다름 {len(disagree)}")
    return {k: v for k, v in rep.items() if k != "disagree_sample"}
