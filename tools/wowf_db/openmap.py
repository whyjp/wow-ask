"""OpenMap(MIT) 지역 레벨대와 던전 입구 → SQLite `zone_levels`, `dungeon_entrances`. 표준 라이브러리만 쓴다.

    python -X utf8 tools/wowf_db/build.py build --openmap     # 잠긴 sha 의 파일 4개만 받아 기존 SQLite 에 적용

- 원천: github.com/openmap-world/openmap 의 고정 커밋. `OpenMap/Data/Forever/Levels.lua`(지역 레벨대),
  `Places.lua`(던전 입구와 레벨), `DungeonBosses.lua`(보스가 던전 지도 그림의 어디에 있는지, 표 `dungeon_boss_places`),
  루트 `LICENSE`(MIT 전문 + 범위 문구).
- Lua 는 실행하지 않는다. `api_catalog` 의 리터럴 파서(`_Parser`)로 `ns.<이름> = { ... }` 테이블 하나씩만 읽는다.
- 이름은 지어내지 않는다: 한국어 이름은 areas/dungeons 와 이름·map_id 로 맞을 때만 채우고, 못 맞추면 NULL 로 두고 보고한다.
- 입구 좌표: `map = <uiMapID>` 행은 OpenMap 이 준 지도 좌표(0..1 → 0..100)를 그대로 쓴다. 대륙 야드 행은 wago
  `UiMapAssignment` 경계로 존 지도 좌표를 계산하되 `coord_method='derived_yards'` 로 구분해 둔다(포에버에서 바뀐 지역은
  어긋날 수 있다. 겹치는 존은 QuestieDB 입구 좌표와 가까운 쪽으로 고른다. docs/14 참고).
"""
from __future__ import annotations

import json
import re
import sqlite3
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ASK_DIR = HERE.parent / "wowf_ask"
if str(ASK_DIR) not in sys.path:
    sys.path.insert(0, str(ASK_DIR))

from wask.api_catalog import LuaParseError, _Parser  # noqa: E402  (재사용, 수정 금지)

OM_REPO = "openmap-world/openmap"
OM_LEVELS = "OpenMap/Data/Forever/Levels.lua"
OM_PLACES = "OpenMap/Data/Forever/Places.lua"
OM_BOSSES = "OpenMap/Data/Forever/DungeonBosses.lua"
OM_LICENSE = "LICENSE"
OM_FILES = [OM_LICENSE, OM_LEVELS, OM_PLACES, OM_BOSSES]
OM_PIN = "0c8c81273e454ae2a0079c9cdbe444fcf054d9c0"      # 처음 고정한 커밋(2026-11-29 HEAD)
OM_UPSTREAM = ("Levels.lua 머리말: Warcraft Wiki 'Zones by level (original)' 표를 손으로 옮김"
               "(warcraft.wiki.gg/wiki/Zones_by_level_(original)); 포에버 고유 지역은 각 지역 위키 문서의 infobox")

TABLES = ("zone_levels", "dungeon_entrances")
ZONE_TYPE = "3"            # UiMap.Type: 3 = Zone

# zone_levels 는 출처별 별도 행(openmap@, leatrix@)이라 PK 가 (ui_map_id, source): 덮어쓰지 않고 비교한다
SCHEMA = """
DROP TABLE IF EXISTS zone_levels;
DROP TABLE IF EXISTS dungeon_entrances;
CREATE TABLE zone_levels(ui_map_id INTEGER NOT NULL, area_id INTEGER, name_en TEXT, name_ko TEXT,
  level_min INTEGER NOT NULL, level_max INTEGER NOT NULL, faction TEXT, faction_basis TEXT, source TEXT NOT NULL,
  PRIMARY KEY(ui_map_id, source));
CREATE INDEX zone_levels_area ON zone_levels(area_id);
CREATE TABLE dungeon_entrances(id INTEGER PRIMARY KEY, entrance_group INTEGER, name_en TEXT NOT NULL, name_ko TEXT,
  map_name_ko TEXT, instance_map_id INTEGER, dungeon_id INTEGER, match_method TEXT, raid INTEGER,
  level_min INTEGER, level_max INTEGER, max_players INTEGER, placed INTEGER NOT NULL, continent_id INTEGER,
  world_x REAL, world_y REAL, ui_map_id INTEGER, x REAL, y REAL, coord_method TEXT, coord_dist REAL, ui_map_name_en TEXT,
  ui_map_name_ko TEXT, source TEXT NOT NULL);
CREATE INDEX dungeon_entrances_name ON dungeon_entrances(name_en);
CREATE INDEX dungeon_entrances_map ON dungeon_entrances(instance_map_id);
"""


# 보스 위치 표: 던전 지도 그림 위의 비율 좌표라 게임 지도(uiMapID)와 다르다. 별도 트랜잭션으로 교체한다(apply_boss_places)
BOSS_SCHEMA = """
DROP TABLE IF EXISTS dungeon_boss_places;
CREATE TABLE dungeon_boss_places(instance_map_id INTEGER NOT NULL, boss_en TEXT NOT NULL, boss_key TEXT NOT NULL,
  floor INTEGER NOT NULL, x REAL NOT NULL, y REAL NOT NULL, source TEXT NOT NULL, PRIMARY KEY(instance_map_id, boss_key));
"""


class OpenMapError(RuntimeError):
    pass


# ---------------------------------------------------------------- 파서 (리터럴만)

def _table(src: str, name: str):
    """`ns.<name> = { ... }` 의 테이블 하나를 리터럴로만 읽는다(앞뒤 문장 무시)."""
    m = re.search(r"\bns\.%s\s*=\s*\{" % re.escape(name), src)
    if not m:
        raise OpenMapError(f"ns.{name} 테이블이 없다")
    p = _Parser(src[m.end() - 1:])
    p.expect("op", "{")
    try:
        return p.table(1)
    except LuaParseError as ex:
        raise OpenMapError(f"ns.{name} 파싱 실패: {ex}") from None


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _int(v):
    return int(v) if _num(v) is not None and float(v).is_integer() else None


def parse_levels(src: str) -> tuple[dict[int, tuple[int, int]], list[str]]:
    """Levels.lua → ({uiMapID: (min, max)}, 건너뛴 항목 사유)."""
    tbl = _table(src, "MapLevels")
    out, bad = {}, []
    if not isinstance(tbl, dict):
        raise OpenMapError("ns.MapLevels 가 레코드가 아니다")
    for k, v in tbl.items():
        ui = int(k) if str(k).isdigit() else None
        lo, hi = (_int(v[0]), _int(v[1])) if isinstance(v, list) and len(v) == 2 else (None, None)
        if ui is None or lo is None or hi is None or not (1 <= lo <= hi <= 100):
            bad.append(f"{k}: {v!r}")
            continue
        out[ui] = (lo, hi)
    return out, bad


def _entry(e) -> dict | None:
    """{ mapID, name, raid, minLevel, maxLevel } → dict. 형식이 다르면 None."""
    if not isinstance(e, list) or len(e) < 5 or not isinstance(e[1], str):
        return None
    mid, lo, hi = _int(e[0]), _int(e[3]), _int(e[4])
    if mid is None or lo is None or hi is None or not isinstance(e[2], bool):
        return None
    return {"map_id": mid, "name_en": e[1], "raid": e[2], "level_min": lo, "level_max": hi}


def parse_places(src: str) -> tuple[list[dict], list[dict], list[str]]:
    """Places.lua 의 instances/unplaced 만 읽는다(수송·보스·항로는 읽지 않음).

    → (placed 그룹들, unplaced 항목들, 건너뛴 사유). placed 그룹:
       {group, continent|None, x, y, ui_map|None, entries:[entry...]}
       (`{ nil, x, y, {...}, map = ui }` 는 파서가 `{"$array": [None, x, y, [...]], "map": ui}` 로 준다)."""
    tbl = _table(src, "MapPlaces")
    if not isinstance(tbl, dict):
        raise OpenMapError("ns.MapPlaces 가 레코드가 아니다")
    groups, unplaced, bad = [], [], []
    for i, g in enumerate(tbl.get("instances") or []):
        ui = None
        if isinstance(g, dict):
            ui = _int(g.get("map"))
            g = g.get("$array")
        if not isinstance(g, list) or len(g) < 4 or _num(g[1]) is None or _num(g[2]) is None \
                or not isinstance(g[3], list):
            bad.append(f"instances[{i + 1}]: 형식 아님")
            continue
        cont = _int(g[0]) if g[0] is not None else None
        if (cont is None) == (ui is None):
            bad.append(f"instances[{i + 1}]: 대륙/지도 지정이 모호")
            continue
        entries = [x for x in (_entry(e) for e in g[3]) if x]
        if len(entries) != len(g[3]):
            bad.append(f"instances[{i + 1}]: 항목 일부 형식 아님")
        groups.append({"group": i + 1, "continent": cont, "x": float(g[1]), "y": float(g[2]), "ui_map": ui,
                       "entries": entries})
    for i, e in enumerate(tbl.get("unplaced") or []):
        x = _entry(e)
        (unplaced.append(x) if x else bad.append(f"unplaced[{i + 1}]: 형식 아님"))
    return groups, unplaced, bad


def parse_bosses(src: str) -> tuple[list[dict], list[str]]:
    """DungeonBosses.lua 의 `ns.MapDungeonBosses = { [인스턴스 mapID] = { ["보스"] = { 층, x, y } } }` → (행, 건너뛴 사유).
    x(가로), y(세로)는 그 층 그림 위 0..1 비율이다. 숫자가 아닌 키(`minimap:<id>` 등 다른 그림 기준)는 읽지 않는다."""
    tbl = _table(src, "MapDungeonBosses")
    if not isinstance(tbl, dict):
        raise OpenMapError("ns.MapDungeonBosses 가 레코드가 아니다")
    rows, bad = [], []
    for k, bosses in tbl.items():
        if not str(k).isdigit() or not isinstance(bosses, dict):
            bad.append(f"{k}: 숫자 mapID 가 아님")
            continue
        for name, v in bosses.items():
            fl = _int(v[0]) if isinstance(v, list) and len(v) == 3 else None
            x, y = (_num(v[1]), _num(v[2])) if fl is not None else (None, None)
            if not isinstance(name, str) or fl is None or fl < 1 or x is None or y is None or not (0 <= x <= 1 and 0 <= y <= 1):
                bad.append(f"{k}/{name}: {v!r}")
                continue
            rows.append({"instance_map_id": int(k), "boss_en": name, "boss_key": norm_name(name), "floor": fl,
                         "x": round(float(x), 4), "y": round(float(y), 4)})
    return rows, bad


# ---------------------------------------------------------------- 좌표 변환 (wago UiMapAssignment)

def zone_regions(assign_rows: list[dict], uimap_rows: list[dict]) -> list[dict]:
    """UiMapAssignment 행 → 존 지도(Type 3) 경계. Region_0/3 = 월드 X(남북) 최소/최대, Region_1/4 = 월드 Y(동서)."""
    ztype = {r["ID"] for r in uimap_rows if r.get("Type") == ZONE_TYPE}
    out = []
    for r in assign_rows:
        if r["UiMapID"] not in ztype:
            continue
        try:
            x0, x1 = sorted((float(r["Region_0"]), float(r["Region_3"])))
            y0, y1 = sorted((float(r["Region_1"]), float(r["Region_4"])))
            out.append({"ui": int(r["UiMapID"]), "map_id": int(r["MapID"]), "x0": x0, "x1": x1, "y0": y0, "y1": y1})
        except (KeyError, ValueError):
            continue
    return out


def candidates_ui(regions: list[dict], continent: int, wx: float, wy: float) -> list[tuple[int, float, float]]:
    """대륙 야드 (wx=남북 X, wy=동서 Y) → 점을 포함하는 존 지도마다 (uiMapID, x, y)(0..100, 소수 둘째 자리).

    x(왼→오) = (Ymax - wy)/(Ymax - Ymin), y(위→아래) = (Xmax - wx)/(Xmax - Xmin). 존 경계 사각형은 서로 겹쳐서
    한 점이 여러 존에 들어갈 수 있다(예: 통곡의 동굴은 듀로타/멀고어/불모의 땅 셋)."""
    out = []
    for r in regions:
        if r["map_id"] == continent and r["x0"] <= wx <= r["x1"] and r["y0"] <= wy <= r["y1"]:
            out.append((r["ui"], round(100 * (r["y1"] - wy) / (r["y1"] - r["y0"]), 2),
                        round(100 * (r["x1"] - wx) / (r["x1"] - r["x0"]), 2)))
    return out


REF_TOLERANCE = 10.0       # 후보 좌표와 QuestieDB 입구의 거리(지도 %p) 상한. 포에버에서 바뀐 지역은 이만큼 어긋나기도 한다


def pick_ui(cands: list, refs: list[tuple[int, float, float]], tol: float = REF_TOLERANCE):
    """후보가 하나면 그것(QuestieDB 입구가 같은 존에 있고 tol 보다 멀면 버림), 여럿이면 같은 존 지도에 있는 QuestieDB 입구(refs)에 가장 가까운(tol 이내) 후보.
    반환 (ui, x, y, dist|None) 또는 None(고르지 못함: 지도 좌표를 쓰지 않는다)."""
    def dist(c):
        d = [((c[1] - x) ** 2 + (c[2] - y) ** 2) ** 0.5 for ui, x, y in refs if ui == c[0]]
        return min(d) if d else None
    if len(cands) == 1:
        d = dist(cands[0])
        if d is not None and d > tol:
            return None
        return (*cands[0], round(d, 1) if d is not None else None)
    scored = sorted((d, c) for c in cands for d in [dist(c)] if d is not None and d <= tol)
    if not scored or (len(scored) > 1 and scored[0][0] == scored[1][0]):
        return None
    return (*scored[0][1], round(scored[0][0], 1))


_QDUNGEON_RE = re.compile(r'^\s*\[(\d+)\]\s*=\s*\{"')
_QLOC_RE = re.compile(r"\{\s*(\d+)\s*,\s*(\d+(?:\.\d+)?)\s*,\s*(\d+(?:\.\d+)?)\s*\}")


def parse_questie_entrances(src: str) -> list[tuple[int, float, float]]:
    """QuestieDB support/Forever/Zones/dungeons.lua 의 `[areaId] = {"이름", ..., {{zoneArea, x, y}, ...}}` 줄에서
    (zone areaID, x, y) 만 읽는다(줄 단위 정규식, Lua 실행 없음. `(isHorde and {..}) or {..}` 같은 식도 좌표 쌍만 본다).
    OpenMap 입구가 어느 존 지도에 속하는지 가르는 참고 값으로만 쓰고 저장하지 않는다."""
    out = []
    for line in src.splitlines():
        if not _QDUNGEON_RE.match(line):
            continue
        i = max(line.find(",{{"), line.find(",{("))      # 위치 목록(이름·대체 areaID 목록 뒤)
        tail = line[i:] if i >= 0 else ""
        for m in _QLOC_RE.finditer(tail):
            out.append((int(m.group(1)), float(m.group(2)), float(m.group(3))))
    return out


# ---------------------------------------------------------------- 이름 맞춤

def norm_name(s: str | None) -> str:
    """대소문자·구두점·`The `·`'s` 를 무시하는 영문 이름 비교 키."""
    s = (s or "").lower().replace("'s ", " ").replace("’s ", " ")
    s = re.sub(r"[^a-z0-9 ]+", "", s)
    s = re.sub(r"^the\s+", "", s.strip())
    return re.sub(r"\s+", " ", s).strip()


def match_dungeon(entry: dict, dungeons: list[dict]) -> tuple[dict | None, str | None]:
    """OpenMap 항목 → dungeons 행. 정확한 영문 이름 > 정규화 이름 > 유일한 map_id(여러 날개가 한 map_id 를 공유하면 쓰지 않음).
    반환의 방법이 'map_id' 면 이름이 아니라 인스턴스 수준 일치다."""
    nm = entry["name_en"].lower()
    for d in dungeons:
        if (d.get("name_en") or "").lower() == nm:
            return d, "name_en"
    nn = norm_name(entry["name_en"])
    hits = [d for d in dungeons if norm_name(d.get("name_en")) == nn]
    if len(hits) == 1:
        return hits[0], "name_norm"
    same = [d for d in dungeons if d.get("map_id") == entry["map_id"] and entry["map_id"]]
    if len(same) == 1:
        return same[0], "map_id"
    return None, None


# ---------------------------------------------------------------- 변환

def _faction_from_mask(m) -> str | None:
    return {2: "Alliance", 4: "Horde", 6: "contested"}.get((m or 0) & 6)


def build_rows(levels: dict, groups: list[dict], unplaced: list[dict], areas: list[dict], dungeons: list[dict],
               zone_map: dict, regions: list[dict], source: str, ref_points: list | None = None) -> dict:
    """모두 순수 함수. areas/dungeons 는 SQLite 행 dict. 반환: {zone_levels, dungeon_entrances, report}."""
    uimaps = {a["id"]: a for a in areas if a["kind"] == "uimap"}
    by_area = {a["id"]: a for a in areas if a["kind"] == "area"}
    refs = [(zone_map[a]["ui"], x, y) for a, x, y in (ref_points or []) if a in zone_map and zone_map[a]["how"] == "direct"]
    rep: dict = {"unmatched_zone_names": [], "unmatched_dungeon_ko": [], "area_ambiguous": [], "area_none": []}
    zl = []
    for ui, (lo, hi) in sorted(levels.items()):
        u = uimaps.get(ui)
        if u is None:
            rep["unmatched_zone_names"].append(ui)
        cands = sorted(a for a, v in zone_map.items() if v["ui"] == ui and v["how"] == "direct" and a in by_area)
        area_id = None
        if len(cands) == 1:
            area_id = cands[0]
        elif len(cands) > 1:
            top = [a for a in cands if not by_area[a].get("parent_id")]
            if len(top) == 1:
                area_id = top[0]
            else:
                rep["area_ambiguous"].append({"ui_map_id": ui, "areas": cands})
        else:
            rep["area_none"].append(ui)
        a = by_area.get(area_id) if area_id else None
        fac = _faction_from_mask(a.get("faction_group_mask")) if a else None
        zl.append({"ui_map_id": ui, "area_id": area_id, "name_en": u and u.get("name_en"), "name_ko": u and u.get("name_ko"),
                   "level_min": lo, "level_max": hi, "faction": fac,
                   "faction_basis": "areas.faction_group_mask(AreaTable)" if fac else None, "source": source})
    rep["zones"] = len(zl)
    rep["zone_ko"] = sum(1 for z in zl if z["name_ko"])
    de, nid = [], 0
    for kind, items in (("placed", groups), ("unplaced", [{"group": None, "entries": [e]} for e in unplaced])):
        for g in items:
            for e in g["entries"]:
                nid += 1
                d, how = match_dungeon(e, dungeons)
                exact = how in ("name_en", "name_norm")
                row = {"id": nid, "entrance_group": g["group"], "name_en": e["name_en"],
                       "name_ko": d.get("name_ko") if d and exact else None,
                       "map_name_ko": d.get("map_ko") if d else None,      # 인스턴스(Map) 한국어 이름, 날개 이름 아님
                       "instance_map_id": e["map_id"] or None, "dungeon_id": d["id"] if d else None, "match_method": how,
                       "raid": 1 if e["raid"] else 0, "level_min": e["level_min"], "level_max": e["level_max"],
                       "max_players": d.get("max_players") if d and d.get("max_players") else None,
                       "placed": 1 if kind == "placed" else 0, "coord_dist": None, "continent_id": None, "world_x": None, "world_y": None,
                       "ui_map_id": None, "x": None, "y": None, "coord_method": None, "ui_map_name_en": None,
                       "ui_map_name_ko": None, "source": source}
                if kind == "placed":
                    if g["ui_map"] is not None:
                        row.update(ui_map_id=g["ui_map"], x=round(g["x"] * 100, 2), y=round(g["y"] * 100, 2),
                                   coord_method="openmap_uimap")
                    else:
                        row.update(continent_id=g["continent"], world_x=g["x"], world_y=g["y"])
                        cands = candidates_ui(regions, g["continent"], g["x"], g["y"])
                        row["ui_candidates"] = len(cands)
                        got = pick_ui(cands, refs) if cands else None
                        if got:
                            row.update(ui_map_id=got[0], x=got[1], y=got[2], coord_method="derived_yards",
                                       coord_dist=got[3])
                    u = uimaps.get(row["ui_map_id"])
                    if u:
                        row.update(ui_map_name_en=u.get("name_en"), ui_map_name_ko=u.get("name_ko"))
                if not row["name_ko"]:
                    rep["unmatched_dungeon_ko"].append(e["name_en"])
                de.append(row)
    rep["entrances"] = len(de)
    rep["entrance_ko"] = sum(1 for r in de if r["name_ko"])
    rep["entrance_ko_or_instance"] = sum(1 for r in de if r["name_ko"] or r["map_name_ko"])
    rep["entrance_unplaced"] = sum(1 for r in de if not r["placed"])
    rep["coord_methods"] = {m: sum(1 for r in de if r["coord_method"] == m) for m in ("openmap_uimap", "derived_yards")}
    rep["coord_none_placed"] = [r["name_en"] for r in de if r["placed"] and r["ui_map_id"] is None]
    rep["level_compare"] = compare(zl, by_area, dungeons, de)
    return {"zone_levels": zl, "dungeon_entrances": de, "report": rep}


def compare(zl: list[dict], by_area: dict, dungeons: list[dict], de: list[dict]) -> dict:
    """OpenMap 레벨대와 기존 값을 나란히 놓는다(어느 쪽이 맞는지 판단하지 않는다).

    지역(zone) 행의 areas.exploration_level 은 대부분 0 이라, 그 지역 아래 하위 지역들의 값(양수)과 비교한다."""
    kids: dict = {}
    for a in by_area.values():
        if a.get("parent_id"):
            kids.setdefault(a["parent_id"], []).append(a["id"])

    def descendants(aid):
        out, todo = [], list(kids.get(aid, []))
        while todo and len(out) < 500:
            x = todo.pop()
            out.append(x)
            todo += kids.get(x, [])
        return out

    zmis, zcmp = [], 0
    for z in zl:
        if not z["area_id"]:
            continue
        lv = {}
        for aid in [z["area_id"]] + descendants(z["area_id"]):
            el = by_area[aid].get("exploration_level") if aid in by_area else None
            if isinstance(el, int) and el > 0:
                lv[aid] = el
        if not lv:
            continue
        zcmp += 1
        out = {a: v for a, v in lv.items() if not z["level_min"] <= v <= z["level_max"]}
        if out:
            zmis.append({"ui_map_id": z["ui_map_id"], "area_id": z["area_id"], "name_en": z["name_en"],
                         "openmap": [z["level_min"], z["level_max"]],
                         "areas.exploration_level": [min(lv.values()), max(lv.values())],
                         "outside": f"{len(out)}/{len(lv)}"})
    dmis, dcmp = [], 0
    by_id = {d["id"]: d for d in dungeons}
    for r in de:
        d = by_id.get(r["dungeon_id"]) if r["dungeon_id"] else None
        if not d or d.get("level_min") is None or (d.get("level_source") or "").startswith("openmap"):
            continue                                   # 이전 link_dungeon_levels 가 OpenMap 에서 옮긴 값은 비교 대상이 아니다
        dcmp += 1
        if (d["level_min"], d.get("level_max")) != (r["level_min"], r["level_max"]):
            dmis.append({"name_en": r["name_en"], "openmap": [r["level_min"], r["level_max"]],
                         "dungeons": [d["level_min"], d.get("level_max")]})
    return {"zones_compared": zcmp, "zones_mismatch": zmis, "dungeons_compared": dcmp, "dungeons_mismatch": dmis,
            "note": ("areas.exploration_level 은 AreaTable.ExplorationLevel(탐험 경험치 기준 레벨, 하위 지역별)이라 "
                     "지역 권장 레벨대와 같은 값이 아니다. 불일치 목록은 둘을 같이 보이기 위한 것이며 어느 쪽이 맞다는 뜻이 아니다."),
            "dungeons_note": None if dcmp else "dungeons.level_min 이 전부 NULL(원천에 없음)이라 비교할 값이 없다"}


# ---------------------------------------------------------------- SQLite 적용

COLS = {
    "zone_levels": ["ui_map_id", "area_id", "name_en", "name_ko", "level_min", "level_max", "faction", "faction_basis",
                    "source"],
    "dungeon_entrances": ["id", "entrance_group", "name_en", "name_ko", "map_name_ko", "instance_map_id", "dungeon_id",
                          "match_method", "raid", "level_min", "level_max", "max_players", "placed", "continent_id",
                          "world_x", "world_y", "ui_map_id", "x", "y", "coord_method", "coord_dist", "ui_map_name_en",
                          "ui_map_name_ko", "source"],
}


def _dicts(con: sqlite3.Connection, sql: str, params=()) -> list[dict]:
    cur = con.execute(sql, params)
    names = [c[0] for c in cur.description]
    return [dict(zip(names, r)) for r in cur.fetchall()]


def apply(db_path: Path, levels_src: str, places_src: str, zone_map: dict, regions: list[dict], sha: str,
          log=print, ref_points: list | None = None) -> dict:
    """두 표를 지우고 다시 채운다(한 트랜잭션). areas/dungeons 가 있어야 한다. 파싱 실패는 예외."""
    db_path = Path(db_path)
    if not db_path.is_file():
        return {"skipped": "local.sqlite 없음"}
    levels, bad_l = parse_levels(levels_src)
    groups, unplaced, bad_p = parse_places(places_src)
    source = f"openmap@{sha[:7]}"
    con = sqlite3.connect(str(db_path), timeout=30)
    try:
        have = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"areas", "dungeons"} <= have:
            return {"skipped": "areas/dungeons 표가 없다(먼저 build --wago)"}
        areas = _dicts(con, "SELECT * FROM areas")
        dungeons = _dicts(con, "SELECT * FROM dungeons")
        res = build_rows(levels, groups, unplaced, areas, dungeons, zone_map, regions, source, ref_points)
        rep = res["report"]
        rep["parse_skipped"] = bad_l + bad_p
        rep["regions"] = len(regions)
        rep["questie_reference_points"] = len(ref_points or [])
        rep["source"] = source
        rep["upstream"] = OM_UPSTREAM
        with con:
            con.executescript("BEGIN;" + SCHEMA)
            for tb in TABLES:
                cols = COLS[tb]
                con.executemany(f"INSERT INTO {tb}({','.join(cols)}) VALUES({','.join('?' * len(cols))})",
                                [[r[c] for c in cols] for r in res[tb]])
            rep["dungeon_levels"] = link_dungeon_levels(con, source)
            con.execute("CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT)")
            for k, v in (("openmap_sha", sha), ("openmap_applied", time.strftime("%Y-%m-%dT%H:%M:%S")),
                         ("openmap_report", json.dumps(rep, ensure_ascii=False))):
                con.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (k, v))
    finally:
        con.close()
    for k in ("unmatched_zone_names", "unmatched_dungeon_ko", "coord_none_placed", "area_none", "area_ambiguous",
              "parse_skipped"):
        if rep.get(k):
            log(f"  openmap {k}({len(rep[k])}): {rep[k]}")
    return {"zone_levels": len(res["zone_levels"]), "dungeon_entrances": len(res["dungeon_entrances"]),
            "report": rep}


def _zone_match(name: str | None, zones: dict[str, tuple]) -> tuple | None:
    """지역 찾기 행 이름 → zone_levels 행. 정규화 이름 일치, 없으면 단어 경계 접두 일치가 하나뿐일 때(Ashenvale Forest ↔ Ashenvale)."""
    n = norm_name(name)
    if not n:
        return None
    if n in zones:
        return zones[n]
    hits = [v for k, v in zones.items() if n.startswith(k + " ") or k.startswith(n + " ")]
    return hits[0] if len(hits) == 1 else None


def link_dungeon_levels(con: sqlite3.Connection, source: str) -> dict:
    """dungeons.level_min/max 를 이 단계의 표에서 채운다(빌드마다 다시 계산. OpenMap 값이므로 level_source='openmap@…:…').

    - 던전/레이드: dungeon_entrances 중 dungeon_id 가 그 행인 입구(날개별 행이 있으면 그 날개만). 없으면 같은 instance_map_id
      이면서 다른 던전 행에 묶이지 않은 입구. 여러 입구면 범위의 합집합.
    - 지역 찾기 행(instance_kind='zone'): 같은 이름의 zone_levels(OpenMap 행).
    - 전장(instance_kind='battleground')은 원천에 레벨대가 없어 NULL 로 둔다."""
    cols = {r[1] for r in con.execute("PRAGMA table_info(dungeons)")}
    if not {"level_min", "level_max"} <= cols:
        return {"skipped": "dungeons 에 level 열 없음"}
    has_src, has_kind = "level_source" in cols, "instance_kind" in cols
    con.execute("UPDATE dungeons SET level_min=NULL, level_max=NULL" + (", level_source=NULL" if has_src else ""))
    ents = _dicts(con, "SELECT dungeon_id, instance_map_id, level_min, level_max FROM dungeon_entrances "
                       "WHERE level_min IS NOT NULL")
    zones = {norm_name(z["name_en"]): (z["level_min"], z["level_max"])
             for z in _dicts(con, "SELECT name_en, level_min, level_max FROM zone_levels WHERE source=?", (source,))
             if z["name_en"]}
    rows = _dicts(con, "SELECT id, name_en, map_id" + (", instance_kind" if has_kind else "") + " FROM dungeons")
    out = {"rows": len(rows), "entrance": 0, "entrance_map": 0, "zone": 0, "none": []}
    for d in rows:
        g = [e for e in ents if e["dungeon_id"] == d["id"]]
        how = "entrance"
        if not g and d.get("map_id"):
            g = [e for e in ents if e["instance_map_id"] == d["map_id"] and e["dungeon_id"] is None]
            how = "entrance_map"
        if g:
            lo, hi = min(e["level_min"] for e in g), max(e["level_max"] for e in g)
        elif d.get("instance_kind") == "zone" and _zone_match(d["name_en"], zones):
            (lo, hi), how = _zone_match(d["name_en"], zones), "zone"
        else:
            out["none"].append(d["name_en"])
            continue
        out[how] += 1
        con.execute("UPDATE dungeons SET level_min=?, level_max=?" + (", level_source=?" if has_src else "") + " WHERE id=?",
                    [lo, hi] + ([f"{source}:{how}"] if has_src else []) + [d["id"]])
    out["filled"] = out["entrance"] + out["entrance_map"] + out["zone"]
    return out


def apply_boss_places(db_path: Path, bosses_src: str, sha: str, log=print) -> dict:
    """`dungeon_boss_places` 를 지우고 다시 채운다. 보스 이름은 dungeons.encounters(DungeonEncounter) 와 영문 이름으로 맞춰 보고만 한다
    (표에는 OpenMap 행을 그대로 두고, 도구가 조회 때 같은 정규화 이름으로 잇는다). 파싱 실패는 예외."""
    db_path = Path(db_path)
    if not db_path.is_file():
        return {"skipped": "local.sqlite 없음"}
    rows, bad = parse_bosses(bosses_src)
    source = f"openmap@{sha[:7]}"
    con = sqlite3.connect(str(db_path), timeout=30)
    try:
        enc: dict[int, set] = {}
        if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='dungeons'").fetchone():
            for mid, js in con.execute("SELECT map_id, encounters FROM dungeons WHERE encounters IS NOT NULL"):
                try:
                    enc.setdefault(mid, set()).update(norm_name(e.get("name_en")) for e in json.loads(js) if isinstance(e, dict))
                except ValueError:
                    continue
        with con:
            con.executescript("BEGIN;" + BOSS_SCHEMA)
            con.executemany("INSERT OR REPLACE INTO dungeon_boss_places VALUES(?,?,?,?,?,?,?)",
                            [(r["instance_map_id"], r["boss_en"], r["boss_key"], r["floor"], r["x"], r["y"], source) for r in rows])
            con.execute("CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT)")
            con.execute("INSERT OR REPLACE INTO meta VALUES('openmap_boss_places_sha', ?)", (sha,))
    finally:
        con.close()
    unmatched = sorted(f"{r['instance_map_id']}/{r['boss_en']}" for r in rows
                       if enc.get(r["instance_map_id"]) and r["boss_key"] not in enc[r["instance_map_id"]])
    rep = {"rows": len(rows), "maps": len({r["instance_map_id"] for r in rows}), "parse_skipped": bad,
           "not_in_encounters": unmatched, "source": source}
    if bad or unmatched:
        log(f"  openmap boss_places 건너뜀 {len(bad)}, DungeonEncounter 에 없는 보스 {len(unmatched)}: {unmatched}")
    return rep


def counts(con: sqlite3.Connection) -> dict:
    out = {}
    for tb in TABLES:
        has = con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (tb,)).fetchone()
        where = " WHERE source LIKE 'openmap@%'" if tb == "zone_levels" else ""      # leatrix 행은 따로 센다
        out[tb] = con.execute(f"SELECT COUNT(*) FROM {tb}{where}").fetchone()[0] if has else 0
    return out
