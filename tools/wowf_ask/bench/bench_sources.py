"""D. 외부 호출(wowdb·웹) 사용 빈도와 대체 가능성 집계. 읽기 전용, 네트워크 없음, claude 호출 없음.

    python -X utf8 tools/wowf_ask/bench/bench_sources.py

입력(읽기만): 평가 실행 기록 tools/wowf_ask/eval_grounding/runs/*-baseline.json(도구 이름·호출 수·ms 만 사용),
docs/results/ontology/competency_questions.csv(coverage, data_sources, expected_tool_chain), data/ask/costs.jsonl(ms, cached,
ok, err), data/ask/cache.json·entities_cache.json(항목 수만). 질문 원문·답·캐릭터 정보는 결과에 싣지 않는다.
"""
from __future__ import annotations

import collections
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _common as C  # noqa: E402


def src_of(tool: str) -> str:
    if tool.endswith("__wowf_io_lookup"):          # wowlocal 안이지만 외부 사이트 조회(community 등급): 로컬 증거가 아니다
        return "wowf.io"
    if tool.startswith("mcp__wowlocal__"):
        return "local"
    if tool.startswith("mcp__wowwiki__"):
        return "wiki"
    if tool.startswith("mcp__wowdb__"):
        return "wowdb"
    if tool in ("WebSearch", "WebFetch"):
        return "web"
    if tool.startswith("mcp__wowfstate__"):
        return "state"
    if tool.startswith("mcp__wowgame__"):
        return "game"
    return "other"


def b_eval() -> dict:
    runs = sorted((C.ASK / "eval_grounding" / "runs").glob("*-baseline.json"))
    if not runs:
        return {"skipped": "평가 기록 없음"}
    d = json.loads(runs[-1].read_text(encoding="utf-8"))
    rows = d.get("rows") or []
    by_src = collections.Counter()
    by_tool = collections.Counter()
    q_with = collections.Counter()
    ms_with = collections.defaultdict(list)
    cat_wowdb = collections.Counter()
    cat_n = collections.Counter()
    for r in rows:
        srcs = set()
        for t, c in (r.get("tool_counts") or {}).items():
            by_tool[t] += c
            by_src[src_of(t)] += c
            srcs.add(src_of(t))
        for s in srcs:
            q_with[s] += 1
        cat_n[r.get("cat")] += 1
        if "wowdb" in srcs:
            cat_wowdb[r.get("cat")] += 1
        key = "wowdb_or_web" if srcs & {"wowdb", "web"} else ("local_only" if srcs else "no_tools")
        if isinstance(r.get("ms"), (int, float)):
            ms_with[key].append(r["ms"])
    total = sum(by_src.values())
    meta = d.get("meta") or {}
    return {"run": C.rel(runs[-1]), "n_questions": len(rows), "model": meta.get("model"), "parallel": meta.get("parallel"),
            "mcp": meta.get("mcp"), "tool_calls_total": total,
            "calls_by_source": dict(by_src), "share_by_source": {k: round(v / total, 3) for k, v in by_src.items()},
            "calls_by_tool": dict(by_tool.most_common()),
            "questions_using_source": dict(q_with),
            "question_share_using_source": {k: round(v / len(rows), 3) for k, v in q_with.items()},
            "wowdb_by_category": {k: f"{cat_wowdb[k]}/{cat_n[k]}" for k in cat_n},
            "e2e_ms_by_path": {k: C.stats(v) for k, v in ms_with.items()},
            "avg_tools_per_q": (d.get("summary") or {}).get("overall", {}).get("avg_tools"),
            "lexicon_ms": meta.get("lexicon_ms"),
            "note": "평가 실행은 병렬 3, 프로필 상태·게임 API 끔, 사전 조회 도입 이전 기준선. ms 는 LLM 포함 e2e(경로별 차이 참고용)"}


def b_cq() -> dict:
    p = C.REPO / "docs" / "results" / "ontology" / "competency_questions.csv"
    rows = list(csv.DictReader(p.open(encoding="utf-8-sig")))
    cov = collections.Counter(r.get("coverage") for r in rows)
    gap = collections.Counter((r.get("gap_reason") or "").split(":")[0] or "-" for r in rows if r.get("coverage") != "sufficient")
    ds_web = sum(1 for r in rows if "web" in (r.get("data_sources") or "").lower())
    ds_wowdb = sum(1 for r in rows if "wowdb" in (r.get("data_sources") or "").lower())
    chain_wowdb = sum(1 for r in rows if "wowdb" in (r.get("expected_tool_chain") or "").lower())
    chain_web = sum(1 for r in rows if "web" in (r.get("expected_tool_chain") or "").lower())
    db_only = sum(1 for r in rows if (r.get("data_sources") or "") and all(
        s.strip().split(":")[0] in ("db", "ctx", "wiki", "state") for s in (r.get("data_sources") or "").split(";") if s.strip()))
    by_cov_src = collections.Counter((r.get("coverage"), "wowdb" in (r.get("data_sources") or "").lower() or
                                      "web" in (r.get("data_sources") or "").lower()) for r in rows)
    return {"n": len(rows), "coverage": dict(cov), "non_sufficient_gap_reason_prefix": dict(gap),
            "data_sources_mention_wowdb": ds_wowdb, "data_sources_mention_web": ds_web,
            "expected_chain_mentions_wowdb": chain_wowdb, "expected_chain_mentions_web": chain_web,
            "data_sources_local_only(db/ctx/wiki/state)": db_only,
            "coverage_x_needs_remote": {f"{k[0]}|remote={k[1]}": v for k, v in by_cov_src.items()}}


def b_history() -> dict:
    out = {}
    p = C.REPO / "data" / "ask" / "costs.jsonl"
    if p.is_file():
        rows = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]
        unc = [r["ms"] for r in rows if not r.get("cached") and r.get("ok") and isinstance(r.get("ms"), (int, float))]
        out["costs"] = {"n": len(rows), "cached": sum(1 for r in rows if r.get("cached")),
                        "ok": sum(1 for r in rows if r.get("ok")),
                        "err": dict(collections.Counter(r.get("err") for r in rows if r.get("err"))),
                        "tier": dict(collections.Counter(str(r.get("tier")) for r in rows)),
                        "uncached_ok_ms": C.stats(unc), "cached_ms": C.stats([r["ms"] for r in rows if r.get("cached")])}
    for name in ("cache.json", "entities_cache.json", "names_ko.json"):
        f = C.REPO / "data" / "ask" / name
        if f.is_file():
            try:
                out[name] = {"entries": len(json.loads(f.read_text(encoding="utf-8"))), "bytes": f.stat().st_size}
            except ValueError:
                out[name] = {"error": "parse"}
    out["note"] = "질의 이력에는 도구별 지연이 없다(costs.jsonl 은 질의 단위 ms 만). 도구별 지연은 이전 실측(wowdb 2~5s)을 인용"
    return out


def main(argv=None) -> int:
    ap = C.arg_parser("D. 외부 호출 사용 빈도·대체 가능성")
    a = ap.parse_args(argv)
    res = {"eval": b_eval(), "cq": b_cq(), "history": b_history()}
    p = C.save("sources", {"results": res}, Path(a.out))
    print(f"[bench_sources] → {C.rel(p)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
