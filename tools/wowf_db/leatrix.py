"""Leatrix Maps 최소 추출(저작자 표기와 함께 repo 에 포함) + 선택 어댑터 → SQLite `zone_levels`(source=leatrix@버전), `map_pois`.

    python -X utf8 tools/wowf_db/build.py build --leatrix --update   # 설치본을 읽어 vendor/leatrix/leatrix_extract.json 을 다시 씀
    python -X utf8 tools/wowf_db/build.py build --leatrix            # repo 의 추출 파일을 DB 에 넣음
    python -X utf8 tools/wowf_db/build.py build --no-leatrix         # Leatrix 행 없이(나머지는 그대로)

- 사용자 결정(2026-12-03): 추출 데이터를 저작자 표기와 함께 repo 에 포함한다. Leatrix Maps 는 All Rights Reserved(CurseForge 표기)이고
  **저작자 허락은 미확인**이다(docs/results/leatrix-permission-request.md). 공개 전환 전에 허락을 확인하거나 파일을 뺄 수 있게
  데이터는 `tools/wowf_db/vendor/leatrix/` 한 폴더에만 두고, 이 모듈 밖 코드는 그 파일을 직접 읽지 않는다(DB 의 leatrix 행만 쓴다).
- 설치본 파싱(`--update` 일 때만): 읽기 전용, Lua 는 실행하지 않고 정규식과 작은 분할기로만 값(레벨, 좌표, 영문 이름 키)을 읽는다.
  그림, 번역 사전(Locale.lua), 발견 타일, 코드와 주석은 읽거나 복사하지 않는다. 갓존슨 파일 안의 Leatrix 표는 읽지 않는다.
- 기본 빌드는 repo 파일을 바꾸지 않는다. 추출 파일이 없으면 Leatrix 행 없이 정상 동작한다.
- 결과를 쓰는 도구는 모든 Leatrix 파생 값에 `Leatrix Maps (Leatrix)` 출처를 달고, 서비스는 그 값이 답에 쓰이면 하단 출처에 표시한다.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import time
from pathlib import Path

import openmap as OM

TAG = "Leatrix Maps (Leatrix)"
DEFAULT_GAME_ROOT = r"C:\World of Warcraft\_forever_"
ADDON_DIR = "Leatrix_Maps"
TOC = "Leatrix_Maps.toc"
LEVELS_FILE = "Leatrix_Maps.lua"
ICONS_FILE = "Leatrix_Maps_Icons.lua"
HERE = Path(__file__).resolve().parent
EXTRACT_DIR = HERE / "vendor" / "leatrix"
EXTRACT_PATH = EXTRACT_DIR / "leatrix_extract.json"
KEEP_KINDS = ("dungeon", "raid", "dungeon_complex", "spirit", "portal", "transport")   # 추출하는 POI 종류(최소)
ATTRIBUTION_REQUIRED = ("source", "author", "url", "extracted_version", "extracted_date", "license", "permission", "method")

KIND = {"Dungeon": "dungeon", "Raid": "raid", "Dunraid": "dungeon_complex", "Spirit": "spirit", "Arrow": "crossing"}
FACTION = {"A": "Alliance", "H": "Horde", "N": "Neutral"}

SCHEMA = """
DROP TABLE IF EXISTS map_pois;
CREATE TABLE map_pois(id INTEGER PRIMARY KEY, ui_map_id INTEGER NOT NULL, kind TEXT NOT NULL, raw_kind TEXT NOT NULL,
  subkind TEXT, faction TEXT, x REAL NOT NULL, y REAL NOT NULL, name_en TEXT, name_ko TEXT, detail_en TEXT,
  level_min INTEGER, level_max INTEGER, target_map_id INTEGER, source TEXT NOT NULL);
CREATE INDEX map_pois_map ON map_pois(ui_map_id, kind);
CREATE INDEX map_pois_name ON map_pois(name_en);
"""


# ---------------------------------------------------------------- 설치본 찾기 (읽기 전용)

def find_install(game_root: str | Path | None = None) -> Path | None:
    """인자 > 환경변수 WOWF_GAME_ROOT > 기본 경로 순으로 `Interface/AddOns/Leatrix_Maps` 를 찾는다. 없으면 None."""
    roots = (game_root,) if game_root else (os.environ.get("WOWF_GAME_ROOT"), DEFAULT_GAME_ROOT)   # 명시한 경로는 대체하지 않는다
    for root in roots:
        if not root:
            continue
        d = Path(root) / "Interface" / "AddOns" / ADDON_DIR
        if (d / TOC).is_file() and (d / ICONS_FILE).is_file() and (d / LEVELS_FILE).is_file():
            return d
    return None


def read_text(p: Path) -> str:
    return Path(p).read_bytes().decode("utf-8", "replace")


def toc_version(toc: str) -> str | None:
    m = re.search(r"^##\s*Version:\s*(\S+)", toc, re.M)
    return m.group(1) if m else None


# ---------------------------------------------------------------- 지역 레벨대

_ZL_RE = re.compile(r"\[(\d+)\]\s*=\s*\{([^{}]*)\}")


def parse_zone_levels(src: str) -> tuple[dict[int, tuple[int, int]], list[str]]:
    """`SetupZoneLevels` 안의 `[uiMapID] = {minLevel = N, maxLevel = M, ...}` 표만. 레벨이 없는 지도(도시)는 건너뛰고 목록으로."""
    i = src.find("function SetupZoneLevels")
    if i < 0:
        return {}, ["SetupZoneLevels 없음"]
    j = src.find("AreaLabelOnUpdate", i)
    body = src[i: j if j > i else i + 20000]
    out, skipped = {}, []
    for line in body.splitlines():
        s = line.strip()
        if s.startswith("--") and not s.startswith("--[["):
            continue
        for m in _ZL_RE.finditer(line):
            lo = re.search(r"minLevel\s*=\s*(\d+)", m.group(2))
            hi = re.search(r"maxLevel\s*=\s*(\d+)", m.group(2))
            if lo and hi and 1 <= int(lo.group(1)) <= int(hi.group(1)) <= 100:
                out[int(m.group(1))] = (int(lo.group(1)), int(hi.group(1)))
            else:
                skipped.append(m.group(1))
    return out, skipped


# ---------------------------------------------------------------- POI

_STR = r'"((?:[^"\\]|\\.)*)"'
_TERM_RE = re.compile(r'L\[' + _STR + r'\]|' + _STR)


def eval_name(expr: str) -> str | None:
    """`L["A"] .. ", " .. L["B"]` / `nil` → 'A, B' / None. 문자열과 `..` 만 허용한다(그 밖은 None + 실패 표시)."""
    e = expr.strip()
    if e == "nil":
        return None
    terms = list(_TERM_RE.finditer(e))
    rest = _TERM_RE.sub("", e)
    if not terms or re.sub(r"[\s.]", "", rest):
        raise ValueError(expr[:40])
    return "".join((m.group(1) if m.group(1) is not None else m.group(2)).replace('\\"', '"').replace("\\'", "'")
                   for m in terms)


def _entries(line: str):
    """한 줄의 최상위 `{...}` 조각들(문자열 안의 중괄호는 무시)."""
    depth, start, in_str, esc = 0, None, False, False
    for i, ch in enumerate(line):
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0 and start is not None:
                yield line[start + 1:i]
                start = None


def _fields(body: str) -> list[str]:
    out, cur, depth, in_str, esc = [], [], 0, False, False
    for ch in body:
        if in_str:
            cur.append(ch)
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch in "[{(":
            depth += 1
        elif ch in "]})":
            depth -= 1
        if ch == "," and depth == 0:
            out.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
    out.append("".join(cur).strip())
    return out


def _int(s: str):
    return int(s) if re.fullmatch(r"\d+", s or "") else None


def parse_pois(src: str) -> tuple[list[dict], list[str]]:
    """Icons 파일의 `Leatrix_Maps["Icons"] = { [uiMapID] = { {"종류", x, y, 이름, 부제, tex, 최소, 최대, ..., 대상지도}, ... } }`."""
    mm = re.search(r'\["Icons"\]\s*=\s*\{', src)
    i = mm.start() if mm else -1
    if i < 0:
        return [], ["Icons 표 없음"]
    out, bad, cur = [], [], None
    for ln, line in enumerate(src[i:].splitlines(), 1):
        s = line.strip()
        m = re.match(r"(?:--\[\[[^\]]*\]\])?\s*\[(\d+)\]\s*=\s*\{\s*$", s)
        if m:
            cur = int(m.group(1))
            continue
        if cur is None or not s.startswith("{"):
            continue                                   # 주석 줄과 닫는 줄
        for seg in _entries(s):
            f = _fields(seg)
            km = re.fullmatch(r'"(\w+)"', f[0]) if f else None
            try:
                if not km or len(f) < 4:
                    raise ValueError("형식")
                raw = km.group(1)
                x, y = float(f[1]), float(f[2])
                name = eval_name(f[3])
                detail = eval_name(f[4]) if len(f) > 4 else None
            except ValueError as ex:
                bad.append(f"{cur}#{ln}: {str(ex)[:40]}")
                continue
            base, fac = (raw[:-1], FACTION[raw[-1]]) if raw[-1:] in FACTION and raw[:-1] in ("Flight", "Travel", "Portal") \
                else (raw, None)
            kind = {"Flight": "flight", "Travel": "transport", "Portal": "portal"}.get(base) or KIND.get(base) or base.lower()
            lv = (_int(f[6]) if len(f) > 7 else None, _int(f[7]) if len(f) > 7 else None) if kind in (
                "dungeon", "raid", "dungeon_complex") else (None, None)
            target = _int(f[12]) if len(f) > 12 else None
            sub = None
            if kind == "transport" and name:
                tm = re.match(r"(Boat|Zeppelin|Airship|Tram)\b", name)
                sub = tm.group(1).lower() if tm else None
            out.append({"ui_map_id": cur, "kind": kind, "raw_kind": raw, "subkind": sub, "faction": fac, "x": x, "y": y,
                        "name_en": name, "detail_en": detail, "level_min": lv[0], "level_max": lv[1],
                        "target_map_id": target})
    return out, bad


# ---------------------------------------------------------------- 변환과 비교

def ko_lookup(areas: list[dict], dungeons: list[dict], entrances: list[dict], npcs: list[tuple]) -> dict[str, str]:
    """영문 이름 → 한국어 이름. 한 영문 이름에 한국어가 둘 이상이면 쓰지 않는다."""
    seen: dict[str, set] = {}
    for rows in ([(a.get("name_en"), a.get("name_ko")) for a in areas],
                 [(d.get("name_en"), d.get("name_ko")) for d in dungeons],
                 [(e.get("name_en"), e.get("name_ko")) for e in entrances], npcs):
        for en, ko in rows:
            if en and ko:
                seen.setdefault(en.lower(), set()).add(ko)
    return {k: next(iter(v)) for k, v in seen.items() if len(v) == 1}


def build(levels: dict, pois: list[dict], om_zones: dict[int, dict], areas: list[dict], ko: dict[str, str],
          version: str) -> dict:
    source = f"leatrix@{version}"
    uim = {a["id"]: a for a in areas if a["kind"] == "uimap"}
    zl = []
    for ui, (lo, hi) in sorted(levels.items()):
        base = om_zones.get(ui) or {}
        u = uim.get(ui) or {}
        zl.append({"ui_map_id": ui, "area_id": base.get("area_id"), "name_en": u.get("name_en") or base.get("name_en"),
                   "name_ko": u.get("name_ko") or base.get("name_ko"), "level_min": lo, "level_max": hi,
                   "faction": base.get("faction"), "faction_basis": base.get("faction_basis"), "source": source})
    rows = []
    for i, p in enumerate(pois, 1):
        r = dict(p, id=i, source=source)
        r["name_ko"] = ko.get((p["name_en"] or "").lower()) if p["name_en"] else None
        rows.append(r)
    return {"zone_levels": zl, "map_pois": rows}


def compare(lz: list[dict], om_zones: dict[int, dict], by_area: dict, rows: list[dict], entrances: list[dict]) -> dict:
    """Leatrix 대 OpenMap 대 areas.exploration_level. 어느 쪽이 맞는지 단정하지 않는다."""
    both, diff = 0, []
    for z in lz:
        o = om_zones.get(z["ui_map_id"])
        if not o:
            continue
        both += 1
        if (o["level_min"], o["level_max"]) != (z["level_min"], z["level_max"]):
            diff.append({"ui_map_id": z["ui_map_id"], "name_en": z["name_en"], "name_ko": z["name_ko"],
                         "openmap": [o["level_min"], o["level_max"]], "leatrix": [z["level_min"], z["level_max"]]})
    only_l = [z["ui_map_id"] for z in lz if z["ui_map_id"] not in om_zones]
    only_o = sorted(set(om_zones) - {z["ui_map_id"] for z in lz})
    expl = OM.compare(lz, by_area, [], [])
    en = {OM.norm_name(e["name_en"]): e for e in entrances}
    dd = []
    for r in rows:
        if r["kind"] not in ("dungeon", "raid") or not r["name_en"]:
            continue
        e = en.get(OM.norm_name(r["name_en"]))
        if e and (e["level_min"], e["level_max"]) != (r["level_min"], r["level_max"]):
            dd.append({"name_en": r["name_en"], "openmap": [e["level_min"], e["level_max"]],
                       "leatrix": [r["level_min"], r["level_max"]]})
    dn = sum(1 for r in rows if r["kind"] in ("dungeon", "raid") and r["name_en"] and OM.norm_name(r["name_en"]) in en)
    return {"zones_both": both, "zones_equal": both - len(diff), "zone_match_rate": round((both - len(diff)) / both, 3) if both else None,
            "zones_diff": diff, "zones_only_leatrix": only_l, "zones_only_openmap": only_o,
            "leatrix_vs_exploration": {"zones_compared": expl["zones_compared"], "zones_mismatch": expl["zones_mismatch"]},
            "dungeons_compared": dn, "dungeons_level_diff": dd}


# ---------------------------------------------------------------- SQLite 적용

def _dicts(con: sqlite3.Connection, sql: str) -> list[dict]:
    cur = con.execute(sql)
    names = [c[0] for c in cur.description]
    return [dict(zip(names, r)) for r in cur.fetchall()]


def attribution(version: str) -> dict:
    return {"source": "Leatrix Maps", "author": "Leatrix", "url": "https://www.curseforge.com/wow/addons/leatrix-maps",
            "extracted_version": version, "extracted_date": time.strftime("%Y-%m-%d"),
            "license": "All Rights Reserved (CurseForge 표기)", "permission": "저작자 허락: 미확인",
            "method": ("사용자가 설치한 Leatrix Maps 에서 지역 레벨(minLevel/maxLevel)과 던전/레이드/영혼의 치유사/포털/이동 수단 POI 의 "
                       "값(지도 번호, 좌표, 레벨, 영문 이름 키)만 기계적으로 읽었다. 원본 Lua 코드, 주석, 번역 사전, 그림, 발견 타일은 포함하지 않는다."),
            "note": "공개 전환 전에 저작자 허락을 확인한다(docs/release-audit.md). 제거: 이 폴더(vendor/leatrix)를 지우고 DB 를 다시 만든다."}


def extract_from_install(d: Path) -> dict:
    """설치본(읽기 전용) → 추출 dict. 최소 항목만."""
    version = toc_version(read_text(d / TOC)) or "unknown"
    levels, _skipped = parse_zone_levels(read_text(d / LEVELS_FILE))
    pois, _bad = parse_pois(read_text(d / ICONS_FILE))
    keep = [{"ui_map_id": p["ui_map_id"], "kind": p["kind"], "raw_kind": p["raw_kind"], "subkind": p["subkind"],
             "faction": p["faction"], "x": p["x"], "y": p["y"], "name_en": p["name_en"], "level_min": p["level_min"],
             "level_max": p["level_max"], "target_map_id": p["target_map_id"]} for p in pois if p["kind"] in KEEP_KINDS]
    return {"_attribution": attribution(version), "schema": 1,
            "zone_levels": {str(k): [lo, hi] for k, (lo, hi) in sorted(levels.items())}, "pois": keep}


def write_extract(data: dict, path: Path = EXTRACT_PATH) -> None:
    """`_attribution` 을 맨 앞에 두고 항목당 한 줄로 쓴다(검토와 diff 가 쉽게)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["{", '"_attribution": ' + json.dumps(data["_attribution"], ensure_ascii=False) + ",",
             f'"schema": {data["schema"]},',
             '"zone_levels": ' + json.dumps(data["zone_levels"], ensure_ascii=False) + ",", '"pois": [']
    lines += [json.dumps(p, ensure_ascii=False) + ("," if i < len(data["pois"]) - 1 else "")
              for i, p in enumerate(data["pois"])]
    lines += ["]", "}"]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def load_extract(path: Path = EXTRACT_PATH) -> dict | None:
    """추출 파일을 읽는다. 없거나 `_attribution` 필수 필드가 없으면 None(출처 표기 없는 데이터는 쓰지 않는다)."""
    p = Path(path)
    if not p.is_file():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    at = data.get("_attribution") if isinstance(data, dict) else None
    if not isinstance(at, dict) or any(not at.get(k) for k in ATTRIBUTION_REQUIRED):
        return None
    return data


def _drop(con: sqlite3.Connection) -> None:
    con.execute("DROP TABLE IF EXISTS map_pois")
    if con.execute("SELECT 1 FROM sqlite_master WHERE name='zone_levels'").fetchone():
        con.execute("DELETE FROM zone_levels WHERE source LIKE 'leatrix@%'")
    if con.execute("SELECT 1 FROM sqlite_master WHERE name='meta'").fetchone():
        con.execute("DELETE FROM meta WHERE key LIKE 'leatrix_%'")


def apply(db_path: Path, extract_path: Path = EXTRACT_PATH, enabled: bool = True, log=print) -> dict:
    """추출 파일 → DB. 파일이 없거나 enabled=False 면 Leatrix 행(zone_levels leatrix@, map_pois, meta leatrix_*)을 모두 지운다.
    반환에는 Leatrix 값이 아니라 건수와 비교 요약만 있다(`_report` 는 보고용)."""
    db_path = Path(db_path)
    if not db_path.is_file():
        return {"skipped": "local.sqlite 없음"}
    data = load_extract(extract_path) if enabled else None
    con = sqlite3.connect(str(db_path), timeout=30)
    try:
        have = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if data is None:
            with con:
                _drop(con)
            return {"skipped": "Leatrix 끔" if not enabled else "추출 파일 없음 또는 출처 표기 누락(Leatrix 행 없음)"}
        if not {"areas", "zone_levels"} <= have:
            return {"skipped": "areas/zone_levels 표가 없다(먼저 build --openmap)"}
        version = data["_attribution"]["extracted_version"]
        levels = {int(k): tuple(v) for k, v in (data.get("zone_levels") or {}).items()}
        pois = [dict(p, detail_en=None) for p in data.get("pois") or []]
        areas = _dicts(con, "SELECT * FROM areas")
        om = {z["ui_map_id"]: z for z in _dicts(con, "SELECT * FROM zone_levels WHERE source LIKE 'openmap@%'")}
        dungeons = _dicts(con, "SELECT * FROM dungeons") if "dungeons" in have else []
        ents = _dicts(con, "SELECT * FROM dungeon_entrances") if "dungeon_entrances" in have else []
        npcs = [(r[0], r[1]) for r in con.execute("SELECT name_en, name_ko FROM npcs WHERE name_en='Spirit Healer'")] \
            if "npcs" in have else []
        res = build(levels, pois, om, areas, ko_lookup(areas, dungeons, ents, npcs), version)
        by_area = {a["id"]: a for a in areas if a["kind"] == "area"}
        rep = compare(res["zone_levels"], om, by_area, res["map_pois"], ents)
        by_kind: dict = {}
        for r in res["map_pois"]:
            by_kind[r["kind"]] = by_kind.get(r["kind"], 0) + 1
        ko_n = sum(1 for r in res["map_pois"] if r["name_ko"])
        summary = {"version": version, "zone_levels": len(res["zone_levels"]), "map_pois": len(res["map_pois"]),
                   "pois_by_kind": by_kind, "pois_ko": ko_n,
                   "compare": {k: v for k, v in rep.items() if not isinstance(v, (list, dict))}}
        with con:
            _drop(con)
            con.executescript("BEGIN;" + SCHEMA)
            con.executemany("INSERT INTO zone_levels(ui_map_id,area_id,name_en,name_ko,level_min,level_max,faction,"
                            "faction_basis,source) VALUES(?,?,?,?,?,?,?,?,?)",
                            [[z[c] for c in ("ui_map_id", "area_id", "name_en", "name_ko", "level_min", "level_max",
                                             "faction", "faction_basis", "source")] for z in res["zone_levels"]])
            cols = ["id", "ui_map_id", "kind", "raw_kind", "subkind", "faction", "x", "y", "name_en", "name_ko",
                    "detail_en", "level_min", "level_max", "target_map_id", "source"]
            con.executemany(f"INSERT INTO map_pois({','.join(cols)}) VALUES({','.join('?' * len(cols))})",
                            [[r[c] for c in cols] for r in res["map_pois"]])
            con.execute("CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT)")
            for k, v in (("leatrix_version", version), ("leatrix_applied", time.strftime("%Y-%m-%dT%H:%M:%S")),
                         ("leatrix_summary", json.dumps(summary, ensure_ascii=False))):
                con.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (k, v))
    finally:
        con.close()
    return dict(summary, _report=rep)


def update_extract(game_root=None, path: Path = EXTRACT_PATH, log=print) -> dict:
    """명시 명령(`build --leatrix --update`)에서만: 설치본을 읽어 repo 추출 파일을 다시 쓴다. 설치본이 없으면 아무것도 안 한다."""
    d = find_install(game_root)
    if d is None:
        return {"skipped": "Leatrix Maps 설치본 없음(추출 파일을 바꾸지 않음)"}
    data = extract_from_install(d)
    write_extract(data, path)
    n = {}
    for p in data["pois"]:
        n[p["kind"]] = n.get(p["kind"], 0) + 1
    return {"written": str(path), "bytes": Path(path).stat().st_size, "version": data["_attribution"]["extracted_version"],
            "zone_levels": len(data["zone_levels"]), "pois": len(data["pois"]), "pois_by_kind": n}
