"""순찰(로밍) NPC 경로: 원본 waypoints 필드를 정리하고 로밍 여부와 요약을 계산한다. 순수 함수(파일·DB 접근 없음).

원본 모양(QuestieDB npcKeys.waypoints / objectKeys.waypoints): {[zone]={ {{x,y},{x,y},...}, {{x,y},...} }}
= 지역마다 경로 여러 개, 경로는 좌표(지도 퍼센트 0~100) 목록. 정적 spawns 는 경로 위 한 점일 뿐이라 순찰 NPC 의 위치를 대표하지 못한다.

정책(측정 근거는 docs/14-local-db.md 29절):
- 연속 중복점(같은 좌표 반복)은 하나로 줄인다. 경로 순서·모양은 유지한다(KISS: 단순화 알고리즘 없음).
- 경로 하나의 점은 MAX_PATH_POINTS 를 넘으면 균등 간격으로 솎는다(처음과 끝 유지). 저장 크기 상한이다.
- 로밍 판정(야드 기준): 정리 뒤 점 >= ROAM_MIN_POINTS 이고 경로 bbox 대각선이 ROAM_MIN_YARDS 야드 이상.
  지도 %는 지도마다 크기가 달라(도시 1%는 수 야드, 야외는 수십 야드) 지도 경계(ui_map_bounds)로 야드로 환산한다.
  경계는 이동망 단계가 만들므로 build 의 transform 은 후보(지도 % ROAM_CANDIDATE_PCT 이상)만 roaming 에 넣고,
  apply_yards 가 야드를 채워 임계 미만을 지운다. 지도 경계가 없는 지도는 옛 기준(ROAM_FALLBACK_PCT)을 쓴다.
"""
from __future__ import annotations

import json
import math

MAX_PATH_POINTS = 100       # 경로 하나의 저장 점 상한
ROAM_MIN_POINTS = 3         # 로밍 판정: 중복 제거 뒤 최소 점 수
ROAM_CANDIDATE_PCT = 0.1    # transform 후보: 경로 bbox 대각선(지도 %) 하한(야드 판정 전 거름). 0.1% = 가장 큰 지도(약 3만 야드)에서도 30야드 이하라 임계 근처 NPC 를 잃지 않는다
ROAM_FALLBACK_PCT = 2.0     # 지도 경계가 없는 지도의 로밍 기준(지도 %)
ROAM_MIN_YARDS = 30.0       # 로밍 판정: 경로 bbox 대각선(야드) 하한. 근거 docs/14 29.2절
CLOSE_MIN_YD = 25.0         # 패턴: 처음·끝 점이 이 거리(야드)와 길이의 CLOSE_FRAC 중 큰 값 이하면 닫힌 경로
CLOSE_FRAC = 0.08
RETRACE_MIN_YD = 8.0        # 패턴: 되돌아오는 구간이 나가는 구간과 겹친다고 볼 거리(야드) = max(이 값, 길이 * RETRACE_FRAC)
RETRACE_FRAC = 0.01
RETRACE_SHARE = 0.6         # 패턴: 되돌아오는 구간 점의 이 비율 이상이 나가는 구간 근처면 왕복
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
    """transform 후보 판정(지도 %). 최종 판정은 apply_yards 의 야드 기준."""
    return any(len(p) >= ROAM_MIN_POINTS and extent(p) >= ROAM_CANDIDATE_PCT for p in paths)


def yard_extent(pts, h: float, w: float) -> float:
    """경로 bbox 대각선(야드). h = 지도 x% 가 가로지르는 월드 길이(|y1-y0|), w = y% 쪽(|x1-x0|)(routing_geo.to_world)."""
    x0, x1, y0, y1 = bbox(pts)
    return math.hypot((x1 - x0) * h / 100, (y1 - y0) * w / 100)


def yard_length(pts, h: float, w: float) -> float:
    return sum(math.hypot((a[0] - b[0]) * h / 100, (a[1] - b[1]) * w / 100) for a, b in zip(pts, pts[1:]))


def is_roaming_yards(pts, h: float, w: float) -> bool:
    return len(pts) >= ROAM_MIN_POINTS and yard_extent(pts, h, w) >= ROAM_MIN_YARDS


def _en(pts, h: float, w: float):
    """지도 % 점 → (동쪽 야드, 북쪽 야드). x% 는 동쪽(월드 Y 구간 h), y% 는 남쪽(월드 X 구간 w)."""
    return [(x * h / 100, -y * w / 100) for x, y in pts]


def bearing_ko(de: float, dn: float) -> str:
    names = ("북", "북동", "동", "남동", "남", "남서", "서", "북서")
    return names[int(((math.degrees(math.atan2(de, dn)) % 360) + 22.5) // 45) % 8]


def _seg_dist(p, a, b) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    L2 = dx * dx + dy * dy
    t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L2))
    return math.hypot(p[0] - (a[0] + t * dx), p[1] - (a[1] + t * dy))


def _poly_dist(p, poly) -> float:
    if len(poly) == 1:
        return math.dist(p, poly[0])
    return min(_seg_dist(p, a, b) for a, b in zip(poly, poly[1:]))


def analyze(pts, h: float, w: float, rep: list | None = None) -> dict:
    """경로 패턴과 설명용 요약(야드 기준). path_kind: loop 순환 | out_and_back 왕복 | one_way 편도 | wander 제자리 맴돌이.
    알고리즘(KISS): 시작점에서 가장 먼 점(far)까지를 나가는 구간, 나머지를 되돌아오는 구간으로 본다.
    되돌아오는 구간 점의 RETRACE_SHARE 이상이 나가는 구간에서 max(8야드, 길이 1%) 이내면 왕복, 아니면 처음·끝이 가까우면(닫힘) 순환, 아니면 편도.
    경로 대각선이 ROAM_MIN_YARDS 미만이면 wander. 걷는 속도 자료가 없어 소요 시간은 내지 않는다."""
    P = _en(pts, h, w)
    L = sum(math.dist(a, b) for a, b in zip(P, P[1:]))
    d0 = [math.dist(P[0], q) for q in P]
    k = max(range(len(P)), key=d0.__getitem__)
    gap = math.dist(P[0], P[-1])
    closed = len(P) >= ROAM_MIN_POINTS and gap <= max(CLOSE_MIN_YD, CLOSE_FRAC * L)
    out, back = P[: k + 1], P[k + 1:]
    tol = max(RETRACE_MIN_YD, RETRACE_FRAC * L)
    share = (sum(1 for q in back if _poly_dist(q, out) <= tol) / len(back)) if back else 0.0
    diag = yard_extent(pts, h, w)
    if diag < ROAM_MIN_YARDS:
        kind = "wander"
    elif share >= RETRACE_SHARE and len(back) >= 2:
        kind = "out_and_back"
    elif closed:
        kind = "loop"
    else:
        kind = "one_way"
    rp = _en(rep if rep else pts, h, w)
    legs = [[bearing_ko(b[0] - a[0], b[1] - a[1]), round(math.dist(a, b))] for a, b in zip(rp, rp[1:]) if math.dist(a, b) >= 1]
    if kind == "out_and_back" and d0[k] >= 1:                    # 왕복: 가는 길과 같은 길로 돌아오므로 두 구간으로 요약
        o = bearing_ko(P[k][0] - P[0][0], P[k][1] - P[0][1])
        legs = [[o, round(d0[k])], [bearing_ko(P[0][0] - P[k][0], P[0][1] - P[k][1]), round(d0[k])]]
    if kind == "loop" and len(rp) > 1 and math.dist(rp[-1], rp[0]) >= 1:
        legs.append([bearing_ko(rp[0][0] - rp[-1][0], rp[0][1] - rp[-1][1]), round(math.dist(rp[-1], rp[0]))])
    return {"path_kind": kind, "start": pts[0], "far": pts[k], "far_yd": round(d0[k], 1),
            "far_bearing": bearing_ko(P[k][0] - P[0][0], P[k][1] - P[0][1]) if d0[k] >= 1 else None,
            "length_yd": round(L, 1), "diag_yd": round(diag, 1), "retrace_share": round(share, 2), "legs": legs}


def apply_yards(db_path) -> dict:
    """roaming 후보에 야드(diag_yd, length_yd)를 채우고 임계 미만을 지운다. 여러 번 실행해도 같은 결과(지운 행은 후보에서 이미 빠짐).
    지도 경계가 없는 지도는 지도 % 옛 기준(ROAM_FALLBACK_PCT)으로 거른다."""
    import sqlite3
    con = sqlite3.connect(str(db_path))
    try:
        have = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "roaming" not in have or "waypoints" not in have:
            return {"skipped": "roaming 표 없음"}
        bounds = {r[0]: (abs(r[1]), abs(r[2])) for r in con.execute(
            "SELECT ui_map_id, y1 - y0, x1 - x0 FROM ui_map_bounds")} if "ui_map_bounds" in have else {}
        if not bounds:
            return {"skipped": "ui_map_bounds 없음(후보 그대로 둔다)"}
        kept = dropped = nob = 0
        for kind, eid, ui, path in con.execute("SELECT kind, id, ui_map_id, path FROM roaming").fetchall():
            pts = con.execute("SELECT x, y FROM waypoints WHERE kind=? AND id=? AND path=? AND ui_map_id IS ? ORDER BY seq",
                              (kind, eid, path, ui)).fetchall()
            if ui in bounds:
                h, w = bounds[ui]
                ok = is_roaming_yards(pts, h, w)
                rp = json.loads(con.execute("SELECT rep FROM roaming WHERE kind=? AND id=? AND path=? AND ui_map_id IS ?",
                                            (kind, eid, path, ui)).fetchone()[0] or "[]")
                a = analyze(pts, h, w, [tuple(q) for q in rp])
                con.execute("UPDATE roaming SET diag_yd=?, length_yd=?, path_kind=?, start_x=?, start_y=?, far_x=?, far_y=?, far_yd=?, "
                            "far_bearing=?, legs=?, retrace_share=? WHERE kind=? AND id=? AND path=? AND ui_map_id IS ?",
                            (a["diag_yd"], a["length_yd"], a["path_kind"], a["start"][0], a["start"][1], a["far"][0], a["far"][1],
                             a["far_yd"], a["far_bearing"], json.dumps(a["legs"], ensure_ascii=False, separators=(",", ":")),
                             a["retrace_share"], kind, eid, path, ui))
            else:
                nob += 1
                ok = len(pts) >= ROAM_MIN_POINTS and extent(pts) >= ROAM_FALLBACK_PCT
            if ok:
                kept += 1
            else:
                dropped += 1
                con.execute("DELETE FROM roaming WHERE kind=? AND id=? AND path=? AND ui_map_id IS ?", (kind, eid, path, ui))
        con.commit()
    finally:
        con.close()
    return {"kept": kept, "dropped": dropped, "no_bounds": nob, "min_yards": ROAM_MIN_YARDS}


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
