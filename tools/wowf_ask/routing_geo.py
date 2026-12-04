"""거리와 이동 경로 계산(정적 데이터만, 순수 함수 위주). docs/29. 표준 라이브러리만 쓴다.

- 지도 좌표(0..100) ↔ 월드 야드: ui_map_bounds(클라이언트 UiMapAssignment). X = x1 - y%/100*(x1-x0), Y = y1 - x%/100*(y1-y0).
- 거리는 같은 대륙 안 직선 거리다(지형·산·물은 모른다).
- 경로: 출발·도착, 비행 지점(진영, 프로필에 아는 비행 지점이 있으면 그것만), 배·비행선 정박지와 포털 양 끝을 노드로 둔
  그래프에서 다익스트라(합계 시간 최소). 대륙을 넘는 간선은 travel_links(노선, 포털)뿐이다. 근거가 없으면 unknown.
- 속도는 아래 SPEEDS 상수 한 곳에만 둔다. 클래식 규칙 값이며 포에버에서 확인하지 않았다([미검증]).
"""
from __future__ import annotations

import heapq
import json
import math
import sqlite3

# 속도(야드/초). 클래식 규칙 값. 포에버 확인 전([미검증]). 바꾸려면 여기만 고친다.
SPEEDS = {"walk": 7.0, "mount60": 11.2, "mount100": 14.0}
FLIGHT_SPEED_EST = 30.0          # 비행 시간이 없는 구간의 근사(야드/초) [추정]
GROUND_K = 4                     # 지상 간선: 각 노드에서 가까운 이웃 수
SPEED_NOTE = "속도 상수 걷기 7.0·탈것 60% 11.2·100% 14.0 야드/초(클래식 규칙, 포에버 [미검증])"
LINE_NOTE = "거리는 직선(지형·고도 무시, 실제 길보다 짧다)"
MODES = ("walk", "flight", "boat", "portal", "teleport")
DEFAULT_MODES = ("walk", "flight", "boat", "portal")


def _has(con: sqlite3.Connection, table: str) -> bool:
    return bool(con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone())


def load_bounds(con: sqlite3.Connection) -> dict[int, tuple]:
    if not _has(con, "ui_map_bounds"):
        return {}
    return {r[0]: r[1:] for r in con.execute("SELECT ui_map_id, continent_id, x0, x1, y0, y1 FROM ui_map_bounds")}


def to_world(b: tuple, x: float, y: float) -> tuple[int, float, float]:
    cont, x0, x1, y0, y1 = b
    return cont, x1 - (y / 100.0) * (x1 - x0), y1 - (x / 100.0) * (y1 - y0)


def to_map(b: tuple, wx: float, wy: float) -> tuple[float, float]:
    _, x0, x1, y0, y1 = b
    return round(100 * (y1 - wy) / (y1 - y0), 2), round(100 * (x1 - wx) / (x1 - x0), 2)


def yards(a: tuple, b: tuple) -> float | None:
    """a, b = (대륙, wx, wy). 대륙이 다르면 None."""
    if a[0] != b[0]:
        return None
    return math.hypot(a[1] - b[1], a[2] - b[2])


def estimate(yd: float) -> dict:
    return {f"{k}_minutes": round(yd / v / 60, 1) for k, v in (("walk", SPEEDS["walk"]), ("mount60", SPEEDS["mount60"]),
                                                              ("mount100", SPEEDS["mount100"]))}


# ---------------------------------------------------------------- 그래프
def _faction_ok(fac, me) -> bool:
    return not (me in ("Alliance", "Horde") and fac in ("Alliance", "Horde") and fac != me)


def build_graph(con: sqlite3.Connection, faction: str | None, modes: tuple, known_taxi: set | None = None) -> dict:
    """노드 {id: {kind, name, w: (대륙, x, y)}}, 간선 {id: [(id2, 초, 구간 정보)]}. 출발·도착은 route() 가 붙인다."""
    nodes: dict = {}
    edges: dict = {}

    def add(a, b, sec, info):
        edges.setdefault(a, []).append((b, sec, info))

    if "flight" in modes and _has(con, "taxi_nodes"):
        col = {"Alliance": "alliance", "Horde": "horde"}.get(faction or "")
        for nid, en, ko, cont, x, y, a, h in con.execute(
                "SELECT id, name_en, name_ko, continent_id, x, y, alliance, horde FROM taxi_nodes"):
            ok = (a or h) if col is None else (a if col == "alliance" else h)
            if not ok or (known_taxi is not None and nid not in known_taxi):
                continue
            nodes[f"t{nid}"] = {"kind": "flight_master", "name": ko or en, "w": (cont, x, y)}
        cols = {r[1] for r in con.execute("PRAGMA table_info(taxi_paths)")}
        sec = "seconds" if "seconds" in cols else "NULL"
        # 구간은 방향마다 시간이 다르다(예: 스톰윈드→아이언포지 259초, 반대 210초). 실제 행을 먼저 모두 넣고, 반대 방향 행이 없는 쌍만 같은 시간으로 채운다.
        real = []
        for f, t, s in con.execute(f"SELECT from_node, to_node, {sec} FROM taxi_paths"):
            a, b = f"t{f}", f"t{t}"
            if a in nodes and b in nodes:
                partial = s is None
                if partial:
                    s = (yards(nodes[a]["w"], nodes[b]["w"]) or 0) / FLIGHT_SPEED_EST
                add(a, b, s, {"mode": "flight", "partial": partial})
                real.append((a, b, s, partial))
        for a, b, s, partial in real:
            if not any(e[0] == a for e in edges.get(b, [])):
                add(b, a, s, {"mode": "flight", "partial": partial})
    if _has(con, "travel_links"):
        cols = {r[1] for r in con.execute("PRAGMA table_info(travel_links)")}
        if "from_x" in cols:
            an = {r[0]: r[1] or r[2] for r in con.execute("SELECT id, name_ko, name_en FROM areas WHERE kind='area'")}                 if _has(con, "areas") else {}
            for lid, kind, name, fac, fc, tc, sec, wait, fx, fy, tx, ty, fa, ta in con.execute(
                    "SELECT id, kind, name, faction, from_continent, to_continent, seconds, wait_period, from_x, from_y, to_x, to_y, "
                    "from_area, to_area FROM travel_links"):
                mode = "portal" if kind in ("portal", "passage") else "boat"
                if mode not in modes or not _faction_ok(fac, faction) or None in (fx, fy, tx, ty):
                    continue
                a, b = f"l{lid}a", f"l{lid}b"
                place = {"boat": "배 타는 곳", "zeppelin": "비행선 타는 곳"}.get(kind, name or "포털")
                nodes[a] = {"kind": "dock" if mode == "boat" else "portal", "name": f"{an.get(fa, fa)} {place}", "w": (fc, fx, fy)}
                nodes[b] = {"kind": "dock" if mode == "boat" else "portal", "name": f"{an.get(ta, ta)} {place}", "w": (tc, tx, ty)}
                wait_s = (wait or 0) / 2
                add(a, b, (sec or 0) + wait_s, {"mode": kind, "route": name, "ride_seconds": sec,
                                                "wait_expected_seconds": round(wait_s) if wait else None})
    return {"nodes": nodes, "edges": edges}


def _yd(a, b) -> float:
    d = yards(a, b)
    return float("inf") if d is None else d


def _ground_edges(nodes: dict, extra: list, speed: float) -> dict:
    """같은 대륙 안 노드마다 가까운 GROUND_K 개(출발·도착은 모든 노드)로 지상 간선."""
    out: dict = {}
    ids = list(nodes)
    by_cont: dict = {}
    for i in ids:
        by_cont.setdefault(nodes[i]["w"][0], []).append(i)
    for i in ids:
        same = [j for j in by_cont.get(nodes[i]["w"][0], []) if j != i]
        k = len(same) if i in extra else GROUND_K
        near = sorted(same, key=lambda j: _yd(nodes[i]["w"], nodes[j]["w"]))[:k]
        for j in near + [e for e in extra if e != i and e in same and e not in near]:
            d = yards(nodes[i]["w"], nodes[j]["w"])
            if d is None:                          # 같은 대륙만 모으므로 없어야 하지만 좌표 결측 방어
                continue
            out.setdefault(i, []).append((j, d / speed, {"mode": "ground", "yards": round(d)}))
            out.setdefault(j, []).append((i, d / speed, {"mode": "ground", "yards": round(d)}))
    return out


def route(graph: dict, start: tuple, goal: tuple, speed_key: str = "walk", teleports: list | None = None,
          names: tuple = ("출발", "도착")) -> dict:
    """start, goal = (대륙, wx, wy). 반환: {legs, total_seconds, partial} 또는 {unknown}."""
    nodes = dict(graph["nodes"])
    nodes["S"] = {"kind": "start", "name": names[0], "w": start}
    nodes["T"] = {"kind": "goal", "name": names[1], "w": goal}
    speed = SPEEDS[speed_key]
    edges: dict = {k: list(v) for k, v in graph["edges"].items()}
    for k, v in _ground_edges(nodes, ["S", "T"], speed).items():
        edges.setdefault(k, []).extend(v)
    for t in teleports or []:                      # 출발 어디서나 → 도착 좌표(시전 시간)
        if t.get("to_continent") is None or t.get("to_x") is None or t.get("to_y") is None:
            continue
        nid = f"tp{t['spell_id']}"
        nodes[nid] = {"kind": "teleport", "name": t["name"], "w": (t["to_continent"], t["to_x"], t["to_y"])}
        edges.setdefault("S", []).append((nid, (t.get("cast_ms") or 10000) / 1000, {"mode": "teleport", "spell_id": t["spell_id"]}))
        if nodes[nid]["w"][0] == goal[0]:
            d = yards(nodes[nid]["w"], goal)
            if d is None:
                continue
            edges.setdefault(nid, []).append(("T", d / speed, {"mode": "ground", "yards": round(d)}))
    dist, prev, heap = {"S": 0.0}, {}, [(0.0, "S")]
    while heap:
        d, u = heapq.heappop(heap)
        if u == "T":
            break
        if d > dist.get(u, math.inf):
            continue
        for v, w, info in edges.get(u, []):
            nd = d + w
            if nd < dist.get(v, math.inf):
                dist[v], prev[v] = nd, (u, w, info)
                heapq.heappush(heap, (nd, v))
    if "T" not in dist:
        return {"unknown": "no_cross_continent_link" if start[0] != goal[0] else "no_path"}
    legs, cur = [], "T"
    while cur != "S":
        u, w, info = prev[cur]
        legs.append({"from": nodes[u]["name"], "to": nodes[cur]["name"], "seconds": round(w), **info})
        cur = u
    legs.reverse()
    merged: list = []
    for lg in legs:                                # 연속 비행 구간은 하나로 합친다
        if merged and lg["mode"] == "flight" and merged[-1]["mode"] == "flight":
            m = merged[-1]
            m["to"], m["seconds"], m["hops"] = lg["to"], m["seconds"] + lg["seconds"], m.get("hops", 1) + 1
            m["partial"] = m.get("partial") or lg.get("partial")
        else:
            merged.append(dict(lg, hops=1) if lg["mode"] == "flight" else lg)
    for m in merged:
        if m["mode"] == "ground":
            m["mode"] = "walk" if speed_key == "walk" else "mount"
        if not m.get("partial"):
            m.pop("partial", None)
    return {"legs": merged, "total_seconds": round(dist["T"]), "total_minutes": round(dist["T"] / 60, 1),
            "partial": any(m.get("partial") for m in merged)}


def zone_flight_nodes(con: sqlite3.Connection, ui_map_id: int, faction: str | None, center_w: tuple) -> list[dict]:
    """그 지역 지도(ui_map_id)에 있는 비행 지점(진영이 쓸 수 있고 비행 간선이 하나라도 있는 것), 지역 중심에 가까운 순. 옛 DB 나 해당 없음이면 빈 목록(간선 없는 지점은 갈 수 없어 후보가 아니다).
    지역 이름만 준 도착(place)은 지도 중심이 아니라 이 지점으로 도착하는 것으로 본다(중심은 길 없는 한복판일 수 있다)."""
    if not _has(con, "taxi_nodes") or not _has(con, "taxi_paths") or "ui_map_id" not in {r[1] for r in con.execute("PRAGMA table_info(taxi_nodes)")}:
        return []
    col = {"Alliance": "alliance", "Horde": "horde"}.get(faction or "")
    out = []
    for nid, en, ko, cont, x, y, a, h in con.execute(
            "SELECT id, name_en, name_ko, continent_id, x, y, alliance, horde FROM taxi_nodes WHERE ui_map_id=? AND "
            "(id IN (SELECT from_node FROM taxi_paths) OR id IN (SELECT to_node FROM taxi_paths))", (ui_map_id,)):
        if not ((a or h) if col is None else (a if col == "alliance" else h)) or x is None or y is None:
            continue
        out.append({"id": f"t{nid}", "name": ko or en, "w": (cont, x, y)})
    out.sort(key=lambda n: _yd(n["w"], center_w))
    return out


# ---------------------------------------------------------------- 지점 해석
def json_ids(v) -> dict:
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            return {}
    return v if isinstance(v, dict) else {}
