"""이동망 표: 비행 지점·경로(클라이언트 wago TaxiNodes/TaxiPath) + 비행 시간·배/비행선·포털(forever-db 이동망). docs/14 23절.

빌드 단계(build.py apply_travel, forever-db 단계 다음). 표준 라이브러리만 쓴다.

- 비행 그래프는 1차 원천(클라이언트 표)으로 만든다: `TaxiNodes`(이름 한/영, 대륙, 월드 좌표, 진영별 탈것), `TaxiPath`(이웃, 비용).
- forever-db(GPL-3.0, Shortest Path Forever 유래)는 클라이언트 표에 없는 것만 보탠다: 경로별 비행 시간(`TaxiPaths.seconds`),
  배·비행선 노선(`Routes` 의 정박 순서와 시각, `Docks` 좌표), 포털·통로(`Portals`). 직업 순간이동 주문(`Teleports`)은 쓰지 않는다.
- 지점이 어느 지역에 있는지는 forever-db `agrid`(클라이언트 지형 파일의 33야드 칸마다 지역 ID)로 월드 좌표에서 찾는다(match='terrain').
  forever-db 가 없으면 노드 이름의 쉼표 뒤 지역 이름 휴리스틱(match="name_suffix")으로 대신한다.
- 대륙을 넘는 연결은 노선·포털의 양 끝이 모두 지역으로 확인된 것만 남긴다(travel_links). 근거 없는 연결은 만들지 않는다.
"""
from __future__ import annotations

import json
import sqlite3

SKIP_PREFIX = ("Quest Path", "zzOLD", "Transport,", "Generic,")
SCHEMA = """
DROP TABLE IF EXISTS taxi_nodes;
DROP TABLE IF EXISTS taxi_paths;
DROP TABLE IF EXISTS travel_links;
DROP TABLE IF EXISTS ui_map_bounds;
DROP TABLE IF EXISTS travel_teleports;
CREATE TABLE ui_map_bounds(ui_map_id INTEGER PRIMARY KEY, continent_id INTEGER NOT NULL, x0 REAL NOT NULL, x1 REAL NOT NULL,
  y0 REAL NOT NULL, y1 REAL NOT NULL, map_type INTEGER);
CREATE TABLE travel_teleports(id INTEGER PRIMARY KEY, spell_id INTEGER, to_continent INTEGER, to_x REAL, to_y REAL,
  to_area INTEGER, cast_ms INTEGER, reagent_item INTEGER, source TEXT NOT NULL);
CREATE TABLE taxi_nodes(id INTEGER PRIMARY KEY, name_en TEXT, name_ko TEXT, continent_id INTEGER, x REAL, y REAL,
  horde INTEGER NOT NULL, alliance INTEGER NOT NULL, zone_hint TEXT, area_id INTEGER, ui_map_id INTEGER, match TEXT);
CREATE TABLE taxi_paths(id INTEGER PRIMARY KEY, from_node INTEGER NOT NULL, to_node INTEGER NOT NULL, cost INTEGER,
  seconds INTEGER);
CREATE INDEX taxi_paths_from ON taxi_paths(from_node);
CREATE TABLE travel_links(id INTEGER PRIMARY KEY, kind TEXT NOT NULL, name TEXT, faction TEXT, from_area INTEGER NOT NULL,
  to_area INTEGER NOT NULL, from_continent INTEGER, to_continent INTEGER, seconds INTEGER, wait_period INTEGER,
  from_x REAL, from_y REAL, to_x REAL, to_y REAL, source TEXT NOT NULL);
CREATE INDEX travel_links_from ON travel_links(from_area);
"""


def _i(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        try:
            f = float(v)
            return int(f) if f.is_integer() else None
        except (TypeError, ValueError):
            return None


def zone_hint(name: str) -> str:
    return name.rsplit(",", 1)[1].strip() if "," in name else name.strip()


def match_zone(hint: str, zones: list[tuple]) -> tuple | None:
    """zones: [(area_id, ui_map_id, name_en)]. 정확히 같은 이름 > 'The '+이름 > 이름으로 시작하는 지역. 후보가 하나일 때만."""
    h = hint.casefold()
    for rule in (lambda n: n == h, lambda n: n == "the " + h, lambda n: n.startswith(h + " ")):
        hit = {(a, u) for a, u, n in zones if n and rule(n.casefold())}
        if len(hit) == 1:
            return next(iter(hit))
        if len(hit) > 1:
            return None
    return None


def zone_at(agrid: dict | None, continent, wx, wy) -> int | None:
    """forever-db agrid: {대륙: {o, c, z: {행: "지역*개수,..."}}}. 월드 X = o - (행 + 0.5) * c, Y = o - (열 + 0.5) * c."""
    g = (agrid or {}).get(str(continent))
    if not g or wx is None or wy is None:
        return None
    o, c = g["o"], g["c"]
    row, col = int((o - wx) / c), int((o - wy) / c)
    r = (g.get("z") or {}).get(str(row))
    if not r:
        return None
    pos = 0
    for seg in r.split(","):
        z, _, n = seg.partition("*")
        n = int(n or 1)
        if pos <= col < pos + n:
            z = _i(z)
            return z or None
        pos += n
    return None


def build(nodes_en: list[dict], nodes_ko: list[dict], paths: list[dict], zones: list[tuple], fdb: dict | None,
          parent: dict[int, int] | None = None) -> dict:
    """순수 함수. zones: zone_levels 의 (area_id, ui_map_id, name_en). parent: areas 하위 → 상위(지형 칸의 하위 지역을 지역으로 올림)."""
    agrid = (fdb or {}).get("agrid")
    spf = (fdb or {}).get("spf") or {}
    zone_ui = {a: u for a, u, _ in zones}
    parent = parent or {}

    def up(aid):
        guard = 0
        while aid is not None and aid not in zone_ui and parent.get(aid) and guard < 8:
            aid, guard = parent[aid], guard + 1
        return aid

    ko = {str(r["ID"]): r.get("Name_lang") for r in nodes_ko}
    nodes, unmatched, skipped = [], [], 0
    for r in nodes_en:
        name = (r.get("Name_lang") or "").strip()
        h, a = (_i(r.get("MountCreatureID_0")) or 0) != 0, (_i(r.get("MountCreatureID_1")) or 0) != 0
        if not name or name.startswith(SKIP_PREFIX) or not (h or a):
            skipped += 1
            continue
        cont, x, y = _i(r["ContinentID"]), float(r["Pos_0"]), float(r["Pos_1"])
        hint = zone_hint(name)
        aid = up(zone_at(agrid, cont, x, y)) if agrid else None
        how = "terrain" if aid else None
        if aid is None:
            m = match_zone(hint, zones)
            aid, how = (m[0], "name_suffix") if m else (None, None)
        if aid is None:
            unmatched.append(name)
        nodes.append((_i(r["ID"]), name, ko.get(str(r["ID"])) or None, cont, x, y, int(h), int(a), hint, aid,
                      zone_ui.get(aid), how))
    keep = {n[0] for n in nodes}
    secs = {}
    for v in (spf.get("TaxiPaths") or {}).values():
        if isinstance(v, dict) and _i(v.get("from")) and _i(v.get("seconds")):
            secs[(_i(v["from"]), _i(v.get("to")))] = _i(v["seconds"])
    prow = [(_i(p["ID"]), _i(p["FromTaxiNode"]), _i(p["ToTaxiNode"]), _i(p.get("Cost")) or 0,
             secs.get((_i(p["FromTaxiNode"]), _i(p["ToTaxiNode"]))))
            for p in paths if _i(p["FromTaxiNode"]) in keep and _i(p["ToTaxiNode"]) in keep]
    links, dropped = [], []
    docks = spf.get("Docks") or {}

    def area_of(pt):
        if not isinstance(pt, dict):
            return None, None
        return up(zone_at(agrid, pt.get("map"), pt.get("x"), pt.get("y"))), pt.get("map")

    for rid, rt in (spf.get("Routes") or {}).items():
        stops = [s for _, s in sorted((rt.get("stops") or {}).items(), key=lambda kv: _i(kv[0]) or 0)]
        if len(stops) < 2:
            continue
        for i, s in enumerate(stops):
            t = stops[(i + 1) % len(stops)]             # 마지막 정박지 → 첫 정박지(두 곳이면 양방향)
            fa, fc = area_of(docks.get(str(s.get("dock"))))
            ta, tc = area_of(docks.get(str(t.get("dock"))))
            dur = None
            if _i(t.get("arrive")) is not None and _i(s.get("depart")) is not None:
                dur = (_i(t["arrive"]) - _i(s["depart"])) % (_i(rt.get("period")) or 1) // 1000
            if fa and ta and fa != ta:
                ds, dt = docks.get(str(s.get("dock"))), docks.get(str(t.get("dock")))
                links.append((rt.get("kind") or "boat", f"route {rid}", rt.get("faction"), fa, ta, fc, tc, dur,
                              (_i(rt.get("period")) or 0) // 1000 or None, ds.get("x"), ds.get("y"), dt.get("x"), dt.get("y")))
            else:
                dropped.append(f"route {rid} stop {i}")
    for pid, p in (spf.get("Portals") or {}).items():
        fa, fc = area_of(p.get("from"))
        ta, tc = area_of(p.get("to"))
        if fa and ta and fa != ta:
            links.append((p.get("kind") or "portal", p.get("name"), p.get("faction"), fa, ta, fc, tc, _i(p.get("seconds")), None,
                          p["from"].get("x"), p["from"].get("y"), p["to"].get("x"), p["to"].get("y")))
        else:
            dropped.append(f"portal {pid}")
    rep = {"nodes": len(nodes), "nodes_skipped": skipped,
           "nodes_zone": {"terrain": sum(1 for n in nodes if n[11] == "terrain"),
                          "name_suffix": sum(1 for n in nodes if n[11] == "name_suffix"), "none": len(unmatched)},
           "nodes_unmatched": unmatched, "paths": len(prow), "paths_with_seconds": sum(1 for p in prow if p[4]),
           "links": len(links), "links_cross_continent": sum(1 for x in links if x[5] != x[6]),
           "links_dropped": dropped, "fdb": bool(fdb)}
    tele = []
    for tid, t in (spf.get("Teleports") or {}).items():
        to = t.get("to") if isinstance(t, dict) else None
        if not isinstance(to, dict) or t.get("bind"):
            continue                                 # 귀환석·귀속 장소 순간이동은 플레이어 상태라 뺀다
        reag = t.get("reagents") or {}
        tele.append((_i(tid), _i(t.get("spell")), _i(to.get("map")), to.get("x"), to.get("y"),
                     up(zone_at(agrid, to.get("map"), to.get("x"), to.get("y"))), _i(t.get("cast")),
                     _i(next(iter(reag), None)) if reag else None))
    rep["teleports"] = len(tele)
    return {"nodes": nodes, "paths": prow, "links": links, "teleports": tele, "report": rep}


def bounds(assign_rows: list[dict], uimap_rows: list[dict]) -> list[tuple]:
    """UiMapAssignment → 지도 경계(월드 야드). Region_0/3 = 월드 X(남북) 최소/최대, Region_1/4 = 월드 Y(동서).
    대륙(Type 2)과 존·도시(Type 3)만, 지도마다 가장 넓은 할당 하나. 지도 % → 월드: X = x1 - y%/100*(x1-x0), Y = y1 - x%/100*(y1-y0)."""
    typ = {_i(r["ID"]): _i(r.get("Type")) for r in uimap_rows}
    best: dict[int, tuple] = {}
    for r in assign_rows:
        ui = _i(r["UiMapID"])
        if typ.get(ui) not in (2, 3):
            continue
        try:
            x0, x1 = sorted((float(r["Region_0"]), float(r["Region_3"])))
            y0, y1 = sorted((float(r["Region_1"]), float(r["Region_4"])))
        except (KeyError, TypeError, ValueError):
            continue
        if x1 - x0 <= 0 or y1 - y0 <= 0:
            continue
        row = (ui, _i(r["MapID"]), x0, x1, y0, y1, typ.get(ui))
        if ui not in best or (x1 - x0) * (y1 - y0) > (best[ui][3] - best[ui][2]) * (best[ui][5] - best[ui][4]):
            best[ui] = row
    return sorted(best.values())


def write(db_path, res: dict, source: str) -> dict:
    con = sqlite3.connect(str(db_path))
    try:
        with con:
            con.executescript("BEGIN;" + SCHEMA)
            con.executemany("INSERT INTO taxi_nodes VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", res["nodes"])
            con.executemany("INSERT INTO taxi_paths VALUES (?,?,?,?,?)", res["paths"])
            con.executemany("INSERT INTO travel_links(kind, name, faction, from_area, to_area, from_continent, to_continent, "
                            "seconds, wait_period, from_x, from_y, to_x, to_y, source) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                            [tuple(x) + (None,) * (13 - len(x)) + (source,) for x in res["links"]])
            con.executemany("INSERT INTO ui_map_bounds VALUES (?,?,?,?,?,?,?)", res.get("bounds") or [])
            con.executemany("INSERT INTO travel_teleports VALUES (?,?,?,?,?,?,?,?,?)",
                            [tuple(x) + (source,) for x in res.get("teleports") or []])
            rep = dict(res["report"], source=source)
            con.execute("CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT)")
            con.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('travel_report', ?)", (json.dumps(rep, ensure_ascii=False),))
    finally:
        con.close()
    return rep
