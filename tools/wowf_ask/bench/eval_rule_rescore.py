"""세트 판이 다른 두 채점 표(needs, 도구 호출 체크)로 이미 채점된 결과의 규칙 항목만 다시 맞춰 acc 변화를 낸다(claude 호출 없음).

    python -X utf8 tools/wowf_ask/bench/eval_rule_rescore.py --old-set OLD.json --new-set NEW.json --root <평가 폴더> TAG... [--out 표.md]

심사가 필요한 부분은 다시 부르지 않는다. 새 세트에서 규칙이 실패에서 통과로 바뀐 tool_call 체크는 '설명의 나머지를 심사가 통과시킨다'고
가정한 상한으로 센다(하한은 바뀌기 전 점수). 새 채점기가 설명에서 필수 도구를 더는 읽지 않아 규칙이 사라진 체크도 같은 상한으로 센다. needs_tools 는 규칙만이라 새 세트로 다시 계산한 값이 그대로 쓰인다.
채점기(eval_score)는 건드리지 않고 그 함수(check_needs, check_tool_desc, called)와 가중치를 그대로 쓴다.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import eval_score as S  # noqa: E402


def items_of(path: Path) -> dict:
    return {q["id"]: q for q in json.loads(Path(path).read_text(encoding="utf-8"))["questions"]}


def acc_of(c_rate: float, parts: dict) -> float:
    g, f = parts.get("G"), parts.get("F") or 0.0
    num = S.W_CHECKS * c_rate + S.W_FORMAT * f + (S.W_GROUND * g if g is not None else 0)
    return 100 * num / (S.W_CHECKS + S.W_FORMAT + (S.W_GROUND if g is not None else 0))


def rescore_row(srow: dict, calls: list, old_item: dict, new_item: dict) -> dict:
    """{acc_before, acc_lower, acc_upper, flips:[체크 id]}. 스킵·실패 행은 바꾸지 않는다.
    하한: needs_tools 만 새로 계산(규칙만이라 정확), 규칙이 풀린 tool_call 은 심사가 실패시킨다고 본다. 상한: 그 tool_call 을 심사가 통과시킨다고 본다."""
    if srow.get("skipped") or not srow.get("checks") or srow.get("acc") is None:
        return {"acc_before": srow.get("acc"), "acc_lower": srow.get("acc"), "acc_upper": srow.get("acc"), "flips": []}
    lower, upper, flips = [], [], []
    new_checks = {c["id"]: c for c in new_item.get("checks") or []}
    for c in srow["checks"]:
        sc = lo = c.get("score")
        if c["id"] == "needs_tools":
            r = S.check_needs(new_item.get("needs") or [], calls)
            if r is not None and r["score"] != sc:
                flips.append("needs_tools")
                sc = lo = r["score"]
        elif c.get("by") == "rule" and c["id"] in new_checks and c.get("type") == "tool_call" and not c.get("pass"):
            r = S.check_tool_desc(new_checks[c["id"]], calls)
            if r is None or r["pass"]:                  # None: 새 규칙이 설명에서 필수 도구를 읽지 않게 돼 규칙이 없어짐(채점기 판 3)
                flips.append(c["id"])
                sc = 1.0                                   # 상한: 나머지 설명을 심사가 통과시킨다고 본다
        lower.append(lo)
        upper.append(sc)
    if not flips:
        return {"acc_before": srow["acc"], "acc_lower": srow["acc"], "acc_upper": srow["acc"], "flips": []}

    def acc(scores):
        vals = [x for x in scores if x is not None]
        return round(acc_of(statistics.fmean(vals) if vals else 1.0, srow.get("parts") or {}), 2)
    return {"acc_before": srow["acc"], "acc_lower": acc(lower), "acc_upper": acc(upper), "flips": flips}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--old-set", type=Path, required=True)
    ap.add_argument("--new-set", type=Path, required=True)
    ap.add_argument("--root", type=Path, required=True)
    ap.add_argument("--out", type=Path)
    ap.add_argument("tags", nargs="+")
    a = ap.parse_args(argv)
    old, new = items_of(a.old_set), items_of(a.new_set)
    lines = ["| 실행 | 평균 acc(전) | 평균 acc(하한) | 평균 acc(상한) | 바뀐 문항 | 문항별(전 → 하한 → 상한) |", "|---|---|---|---|---|---|"]
    for tag in a.tags:
        res = {r["id"]: r for r in json.loads((a.root / tag / "results.json").read_text(encoding="utf-8"))["rows"]}
        sc = json.loads((a.root / tag / "scores.json").read_text(encoding="utf-8"))["rows"]
        before, lows, after, det = [], [], [], []
        for r in sc:
            if r.get("skipped") or r.get("acc") is None:
                continue
            out = rescore_row(r, res[r["id"]].get("calls") or [], old[r["id"]], new[r["id"]])
            before.append(out["acc_before"])
            lows.append(out["acc_lower"])
            after.append(out["acc_upper"])
            if out["flips"]:
                det.append(f"{r['id'][3:]}({out['acc_before']}→{out['acc_lower']}→{out['acc_upper']}: {', '.join(out['flips'])})")
        lines.append(f"| {tag} | {statistics.fmean(before):.2f} | {statistics.fmean(lows):.2f} | {statistics.fmean(after):.2f} | {len(det)} | {'; '.join(det) or '-'} |")
    t = "\n".join(lines)
    print(t)
    if a.out:
        a.out.write_text(t + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
