"""세트 판이 다른 두 expected_gap 표기로 같은 채점 결과(scores.json)의 avoidable_remote 를 다시 센다(모델·claude 호출 없음).

    python -X utf8 tools/wowf_ask/bench/eval_gap_compare.py --old-set OLD.json --new-set NEW.json TAG... [--out docs/results/eval/avoidable-recount.md]

채점기(eval_speed.process_metrics)는 건드리지 않는다: avoidable 은 `remote_total > 0 and expected_gap in AVOIDABLE_GAPS` 이고
remote_total 은 scores.json 행에 이미 있으므로 gap 라벨만 바꿔 다시 센다.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import eval_common as C  # noqa: E402
import eval_speed as SP  # noqa: E402


def gaps_of(set_path: Path) -> dict:
    doc = json.loads(Path(set_path).read_text(encoding="utf-8"))
    return {q["id"]: q.get("expected_gap") for q in doc["questions"]}


def recount(rows: list, gaps: dict) -> dict:
    """{n, remote(원격 1회 이상 행 수), avoidable(행 수), avoidable_q(문항 id 집합)}"""
    rem = [r for r in rows if (r.get("remote_total") or 0) > 0]
    av = [r for r in rem if gaps.get(r["id"]) in SP.AVOIDABLE_GAPS]
    return {"n": len(rows), "remote": len(rem), "avoidable": len(av), "avoidable_q": sorted({r["id"] for r in av})}


def table(tags: list, loader, old: dict, new: dict, old_name: str, new_name: str) -> str:
    lines = [f"| 실행 | 문항 | 원격 쓴 문항 | avoidable({old_name}) | avoidable({new_name}) | 저장된 값 |", "|---|---|---|---|---|---|"]
    for t in tags:
        rows, stored = loader(t)
        a, b = recount(rows, old), recount(rows, new)
        lines.append(f"| {t} | {a['n']} | {a['remote']} | {a['avoidable']} | {b['avoidable']} | {stored} |")
    return "\n".join(lines)


def load_scores(tag: str, root: Path | None = None):
    root = root or (C.REPO / "data" / "ask" / "eval")
    s = json.loads((root / tag / "scores.json").read_text(encoding="utf-8"))
    return s["rows"], (s.get("agg") or {}).get("avoidable_remote")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--old-set", type=Path, required=True)
    ap.add_argument("--new-set", type=Path, required=True)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--root", type=Path, default=None, help="평가 결과 폴더(기본 data/ask/eval, 워크트리에 없으면 메인 저장소 것을 지정)")
    ap.add_argument("tags", nargs="+")
    a = ap.parse_args(argv)
    old, new = gaps_of(a.old_set), gaps_of(a.new_set)
    t = table(a.tags, lambda tag: load_scores(tag, a.root), old, new, "세트 v2", "세트 v3")
    print(t)
    if a.out:
        a.out.write_text(t + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
