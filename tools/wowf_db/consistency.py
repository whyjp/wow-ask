"""출처 간 위치·정체성 어긋남 측정(읽기 전용, DB 를 바꾸지 않는다). docs/14 29.4절의 표를 다시 만든다.

    python -X utf8 tools/wowf_db/consistency.py [--db data/db/local.sqlite] [--fdb forever.json.gz]

- NPC 위치: 우리 locations(role=spawn, QuestieDB 고정 sha + 포에버 보정 계층)와 forever-db `spz`(지도별 점, 1/10 %)를 지도별로
  비교한다. 한쪽 점이 모두 다른 쪽 점 TOL(지도 %) 안이면 한쪽이 다른 쪽의 부분집합이라 어긋남이 아니다.
  둘 다 설명이 안 될 때만 disjoint 이고, 그중 forever-db 점이 우리 순찰 경로(waypoints) 위면 순찰 NPC 의 다른 지점이라 따로 센다.
- 판매처: forever-db `nyi`(아직 구현되지 않은 항목 목록 [추정]: 키 이름 뜻만 알 수 있고 README 정의는 로컬에 없다)와 우리 판매 쌍 대조.
"""
from __future__ import annotations

import argparse
import collections
import gzip
import json
import math
import sqlite3
from pathlib import Path

TOL = 2.0
ROOT = Path(__file__).resolve().parents[2]


def fdb_points(entry) -> dict[int, list[tuple[float, float]]]:
    """spz 값 {ui_map: [x10, y10, x10, y10, ...]} → {ui_map: [(x%, y%)]}. 짝이 안 맞는 끝 값은 버린다."""
    out = {}
    for ui, a in (entry or {}).items():
        out[int(ui)] = [(a[k] / 10, a[k + 1] / 10) for k in range(0, len(a) - 1, 2)]
    return out


def _near(p, qs) -> float:
    return min((math.dist(p, q) for q in qs), default=math.inf)


def classify_location(ours: dict, theirs: dict, waypoints: dict | None = None, tol: float = TOL) -> str:
    """지도별 점 집합 둘 비교. agree | ours_subset | theirs_subset | on_our_path | partial_path | disjoint | map_disjoint."""
    common = set(ours) & set(theirs)
    if not common:
        return "map_disjoint"
    a = max(_near(p, theirs[ui]) for ui in common for p in ours[ui])
    b = max(_near(q, ours[ui]) for ui in common for q in theirs[ui])
    if a <= tol and b <= tol:
        return "agree"
    if a <= tol:
        return "ours_subset"
    if b <= tol:
        return "theirs_subset"
    wp = waypoints or {}
    on = [_near(q, wp[ui]) <= 0.6 for ui in common if ui in wp for q in theirs[ui]]
    if on and all(on):
        return "on_our_path"
    if any(on):
        return "partial_path"
    return "disjoint"


def measure(db: Path, fdb: Path) -> dict:
    d = json.load(gzip.open(fdb))
    con = sqlite3.connect(f"file:{Path(db).resolve().as_posix()}?mode=ro", uri=True)
    try:
        ours: dict = collections.defaultdict(lambda: collections.defaultdict(list))
        for i, ui, x, y in con.execute("SELECT id, ui_map_id, x, y FROM locations WHERE kind='npc' AND role='spawn' "
                                       "AND x IS NOT NULL AND ui_map_id IS NOT NULL"):
            ours[i][ui].append((x, y))
        wp: dict = collections.defaultdict(lambda: collections.defaultdict(list))
        for i, ui, x, y in con.execute("SELECT id, ui_map_id, x, y FROM waypoints WHERE kind='npc'") \
                if con.execute("SELECT 1 FROM sqlite_master WHERE name='waypoints'").fetchone() else []:
            wp[i][ui].append((x, y))
        qn: set[int] = set()
        for s, e in con.execute("SELECT starters, enders FROM quests"):
            for v in (s, e):
                if v:
                    qn |= set(json.loads(v).get("npc") or [])
        cnt, ids = collections.Counter(), collections.defaultdict(list)
        for nid, o in ours.items():
            f = fdb_points(d["spz"].get(f"c{nid}"))
            if not any(f.values()):
                cnt["fdb_none"] += 1
                continue
            k = classify_location(o, {u: p for u, p in f.items() if p}, wp.get(nid))
            cnt[k] += 1
            if k in ("disjoint", "partial_path", "on_our_path", "map_disjoint"):
                ids[k].append((nid, nid in qn))
        nyi = {int(k[1:]) for k in d.get("nyi", {}) if k[:1] == "i"}
        rows = con.execute("SELECT row_id FROM value_conflicts WHERE rule_id='foreverdb_vendor_pairs'").fetchall() \
            if con.execute("SELECT 1 FROM sqlite_master WHERE name='value_conflicts'").fetchone() else []
        pairs = len(rows)
        in_nyi = sum(1 for (r,) in rows if r in nyi)
    finally:
        con.close()
    return {"npc_location_vs_fdb": dict(cnt), "npc_location_outliers": {k: v for k, v in ids.items()},
            "vendor_pair_conflicts": {"total": pairs, "item_in_fdb_nyi": in_nyi, "nyi_items": len(nyi)}}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default=str(ROOT / "data" / "db" / "local.sqlite"))
    ap.add_argument("--fdb", help="forever.json.gz 경로(생략하면 data/db/raw 아래 가장 최근 것)")
    a = ap.parse_args(argv)
    fdb = Path(a.fdb) if a.fdb else max((ROOT / "data" / "db" / "raw" / "foreverfraddons_forever-db").glob("*/forever.json.gz"))
    print(json.dumps(measure(Path(a.db), fdb), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
