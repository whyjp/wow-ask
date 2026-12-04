"""순찰(로밍) NPC 경로: 원본 waypoints 필드를 정리하고 로밍 여부와 요약을 계산한다. 순수 함수(파일·DB 접근 없음).

원본 모양(QuestieDB npcKeys.waypoints / objectKeys.waypoints): {[zone]={ {{x,y},{x,y},...}, {{x,y},...} }}
= 지역마다 경로 여러 개, 경로는 좌표(지도 퍼센트 0~100) 목록. 정적 spawns 는 경로 위 한 점일 뿐이라 순찰 NPC 의 위치를 대표하지 못한다.

정책(측정 근거는 docs/14-local-db.md 29절):
- 연속 중복점(같은 좌표 반복)은 하나로 줄인다. 경로 순서·모양은 유지한다(KISS: 단순화 알고리즘 없음).
- 경로 하나의 점은 MAX_PATH_POINTS 를 넘으면 균등 간격으로 솎는다(처음과 끝 유지). 저장 크기 상한이다.
- 로밍 판정: 정리 뒤 점 >= ROAM_MIN_POINTS 이고 경로 범위(bbox 대각선) >= ROAM_MIN_EXTENT 지도%.
  그보다 짧은 경로는 제자리 서성임(수 야드)이라 정적 좌표로 충분하다.
"""
from __future__ import annotations

import json
import math

MAX_PATH_POINTS = 100       # 경로 하나의 저장 점 상한
ROAM_MIN_POINTS = 3         # 로밍 판정: 중복 제거 뒤 최소 점 수
ROAM_MIN_EXTENT = 2.0       # 로밍 판정: 경로 bbox 대각선(지도 %) 하한
REP_POINTS = 4              # 도구 응답에 싣는 대표 점 수
CLOSED_GAP = 1.5            # 처음과 끝 점 사이 거리(지도 %)가 이 이하면 순환 경로


def parse_paths(v) -> list[tuple[int, list[list[tuple[float, float]]]]]:
    """raw 필드 값 → [(zone, [경로(좌표 목록), ...]), ...]. 좌표가 아닌 항목·빈 경로는 버린다."""
    out = []
    if not isinstance(v, dict):
        return out
    for k, paths in v.items():
        if k == "$array" or not str(k).lstrip("-").isdigit() or not isinstance(paths, list):
            continue
        good = []
        for p in paths:
            pts = [(float(c[0]), float(c[1])) for c in (p if isinstance(p, list) else [])
                   if isinstance(c, list) and len(c) >= 2 and all(isinstance(z, (int, float)) and not isinstance(z, bool)
                                                                   for z in c[:2])
                   and not (c[0] == -1 and c[1] == -1)]
            if pts:
                good.append(pts)
        if good:
            out.append((int(k), good))
    return out


def clean(path: list[tuple[float, float]], limit: int = MAX_PATH_POINTS) -> list[tuple[float, float]]:
    """소수 둘째 자리로 맞추고 연속 중복을 제거한 뒤 limit 초과면 균등하게 솎는다(처음·끝 유지)."""
    pts: list[tuple[float, float]] = []
    for x, y in path:
        p = (round(x, 2), round(y, 2))
        if not pts or pts[-1] != p:
            pts.append(p)
    if len(pts) > limit > 1:
        n = len(pts)
        idx = sorted({round(i * (n - 1) / (limit - 1)) for i in range(limit)})
        pts = [pts[i] for i in idx]
    return pts


def length(pts) -> float:
    return sum(math.dist(a, b) for a, b in zip(pts, pts[1:]))


def bbox(pts) -> tuple[float, float, float, float]:
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), max(xs), min(ys), max(ys)


def extent(pts) -> float:
    x0, x1, y0, y1 = bbox(pts)
    return math.hypot(x1 - x0, y1 - y0)


def is_roaming(paths: list[list[tuple[float, float]]]) -> bool:
    return any(len(p) >= ROAM_MIN_POINTS and extent(p) >= ROAM_MIN_EXTENT for p in paths)


def representative(pts, n: int = REP_POINTS) -> list[tuple[float, float]]:
    """경로를 따라 누적 길이 기준 균등 간격 n 점(첫 점 포함). 점이 n 이하면 전부."""
    if len(pts) <= n:
        return list(pts)
    total = length(pts)
    if total <= 0:
        return [pts[0]]
    targets = [total * i / n for i in range(n)]
    out, acc, j = [], 0.0, 0
    for t in targets:
        while j < len(pts) - 2 and acc + math.dist(pts[j], pts[j + 1]) < t:
            acc += math.dist(pts[j], pts[j + 1])
            j += 1
        out.append(pts[j] if t - acc < math.dist(pts[j], pts[j + 1]) / 2 else pts[j + 1])
    return list(dict.fromkeys(out))


def summarize(pts) -> dict:
    """경로 하나(정리된 점 목록)의 요약."""
    x0, x1, y0, y1 = bbox(pts)
    return {"points": len(pts), "x_min": x0, "x_max": x1, "y_min": y0, "y_max": y1,
            "length": round(length(pts), 1), "closed": len(pts) >= ROAM_MIN_POINTS and math.dist(pts[0], pts[-1]) <= CLOSED_GAP}


def dist_to_path(pts, x: float, y: float) -> float:
    """점 (x, y) 에서 경로(선분 이음)까지의 최단 거리(지도 %)."""
    if len(pts) == 1:
        return math.dist(pts[0], (x, y))
    best = math.inf
    for (ax, ay), (bx, by) in zip(pts, pts[1:]):
        dx, dy = bx - ax, by - ay
        L2 = dx * dx + dy * dy
        t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / L2))
        best = min(best, math.hypot(x - (ax + t * dx), y - (ay + t * dy)))
    return best


def check_observation(paths: list[list[tuple[float, float]]], x: float, y: float, tol: float = 0.5) -> dict:
    """관찰 좌표(지도 %)가 어느 경로 위(거리 tol 이하)인지. 가장 가까운 경로와 거리를 돌려준다."""
    best = None
    for i, p in enumerate(paths):
        d = dist_to_path(p, x, y)
        if best is None or d < best[1]:
            best = (i, d)
    if best is None:
        return {"on_path": False, "reason": "경로 없음"}
    return {"on_path": best[1] <= tol, "path": best[0], "distance": round(best[1], 3), "tolerance": tol}


def _main(argv=None) -> int:
    """관찰한 NPC 위치가 적재된 순찰 경로 위인지 판정한다(로컬 DB 읽기 전용).
        python -X utf8 tools/wowf_db/roaming.py check 1721 73.4 62.3 [--tol 0.5] [--map 1453]
    경로 위면 종료 코드 0, 아니면 1(정적 좌표와도 비교해 출력). 관찰 좌표가 경로에서 멀면 '좌표 오류' 후보이므로 웹 확인 목록으로 보낸다."""
    import argparse
    import sqlite3
    from pathlib import Path
    ap = argparse.ArgumentParser(description=_main.__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["check"])
    ap.add_argument("id", type=int)
    ap.add_argument("x", type=float)
    ap.add_argument("y", type=float)
    ap.add_argument("--kind", default="npc", choices=["npc", "object"])
    ap.add_argument("--tol", type=float, default=0.5, help="허용 거리(지도 %%), 기본 0.5")
    ap.add_argument("--map", type=int, help="ui_map_id(생략하면 NPC 의 모든 지도)")
    ap.add_argument("--db", default=str(Path(__file__).resolve().parents[2] / "data" / "db" / "local.sqlite"))
    a = ap.parse_args(argv)
    con = sqlite3.connect(f"file:{Path(a.db).resolve().as_posix()}?mode=ro", uri=True)
    try:
        sql = "SELECT ui_map_id, path, x, y FROM waypoints WHERE kind=? AND id=?" + (" AND ui_map_id=?" if a.map else "")
        rows = con.execute(sql + " ORDER BY ui_map_id, path, seq", (a.kind, a.id) + ((a.map,) if a.map else ())).fetchall()
        spawn = con.execute("SELECT ui_map_id, x, y FROM locations WHERE kind=? AND id=? AND role='spawn' AND x IS NOT NULL",
                            (a.kind, a.id)).fetchall()
    finally:
        con.close()
    paths: dict[tuple, list] = {}
    for ui, p, x, y in rows:
        paths.setdefault((ui, p), []).append((x, y))
    keys = list(paths)
    res = check_observation([paths[k] for k in keys], a.x, a.y, a.tol)
    out = {"id": a.id, "observed": [a.x, a.y], "paths": len(keys), **res}
    if res.get("path") is not None:
        out["map"], out["path_index"] = keys[res["path"]]
    out["static_spawn_dist"] = sorted(round(math.dist((x, y), (a.x, a.y)), 2) for _u, x, y in spawn)[:3]
    print(json.dumps(out, ensure_ascii=False))
    return 0 if res.get("on_path") else 1


if __name__ == "__main__":
    import sys
    sys.exit(_main())
