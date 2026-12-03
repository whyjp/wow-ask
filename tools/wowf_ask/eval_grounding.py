"""근거 검증 평가 (docs/16-grounding.md 6절): 질문 수십 개를 깊은 답으로 실행하고 정해진 기준으로 지표를 낸다.

    python -X utf8 tools/wowf_ask/eval_grounding.py --run [--only place,trap|place_01,...] [--parallel 3] [--out PATH]
    python -X utf8 tools/wowf_ask/eval_grounding.py --rescore tools/wowf_ask/eval_grounding/runs/<날짜>.json
    python -X utf8 tools/wowf_ask/eval_grounding.py --rescore <JSON> --sample-flags 30 [--seed 7]   # 수동 검토용 표본

unittest 에 넣지 않는다(실행 시 질문당 claude 1회). 서비스를 띄우지 않고 claude_runner.ask(tier="deep", on_event=…)를
직접 부른다. MCP 구성은 service.py 와 같게 한다: wowdb(원격), wowlocal(local.sqlite 읽기 전용, --faction/--race/--class),
wowwiki(wiki/ 읽기 전용). 프로필이 없으므로 wowfstate 는 붙이지 않고(서비스도 프로필이 없으면 안 붙임), 게임 RPC 가 없으므로
wowgame 도 붙이지 않는다(rpc_off 와 같은 상태). 라이브 8777 과 data/ask/ 는 건드리지 않는다.
결과 JSON 은 tools/wowf_ask/eval_grounding/runs/ (gitignore). 도구 결과 본문을 담으므로 커밋하지 않는다.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import datetime as dt
import hashlib
import json
import random
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))

import grounding as gr  # noqa: E402

EVAL_DIR = HERE / "eval_grounding"
QUESTIONS = EVAL_DIR / "questions.json"
RUNS = EVAL_DIR / "runs"
LOCAL_DB = REPO / "data" / "db" / "local.sqlite"
DEEP_TIMEOUT = 55          # service.DEEP_TIMEOUT 과 같게
BODY_CAP = 40_000          # 저장용 본문 상한(재채점에 충분)
WATCH = ("claude_runner.py", "local_mcp.py", "progress.py", "service.py", "autolink.py")
CAT_ORDER = ("place", "npc", "quest", "item", "ability", "recipe", "chain", "rcf", "trap", "oos", "general")
CAT_KO = {"place": "지명/도시", "npc": "NPC", "quest": "퀘스트", "item": "아이템", "ability": "기술·랭크·특성",
          "recipe": "제작법", "chain": "인기 체인", "rcf": "종족·진영·직업", "trap": "유도/함정", "oos": "범위 밖",
          "general": "일반 상식"}
_NEG = re.compile(r"아니|아닙|않|아닌|없습니다|없어요")


def sha_files() -> dict:
    out = {}
    for f in WATCH:
        p = HERE / f
        out[f] = hashlib.sha256(p.read_bytes()).hexdigest()[:12] if p.is_file() else None
    return out


def load_questions() -> dict:
    return json.loads(QUESTIONS.read_text(encoding="utf-8"))


def ctx_of(item: dict, profiles: dict) -> dict:
    p = json.loads(json.dumps(profiles[item["profile"]]))
    mq = (item.get("truth") or {}).get("meta_quests")
    if mq:
        p.setdefault("meta", {})["quests"] = mq
    return p


# ---------------------------------------------------------------- 실행
def local_cfg(ctx: dict) -> dict | None:
    if not LOCAL_DB.is_file():
        return None
    return {"command": sys.executable, "args": [str(HERE / "local_mcp.py"), "--db", str(LOCAL_DB),
                                                "--faction", ctx["faction"], "--race", ctx["race"], "--class", ctx["class"]]}


def wiki_cfg() -> dict | None:
    """service.wiki_mcp_config(repo) 와 같은 설정(서비스 모듈을 import 하지 않고 재현: K 작업 중 import 실패 방지)."""
    wiki_dir = REPO / "wiki"
    if not (wiki_dir.is_dir() and (HERE / "wiki_mcp.py").is_file()):
        return None
    return {"command": sys.executable, "args": [str(HERE / "wiki_mcp.py"), "--wiki-dir", str(wiki_dir)]}


def run_one(item: dict, profiles: dict, model: str) -> dict:
    import claude_runner as cr
    ctx = ctx_of(item, profiles)
    q = {"intent": "ask", "text": item["q"], **ctx}
    events: list = []

    def on_event(ev):
        if not isinstance(ev, dict):
            return
        e = {k: ev.get(k) for k in ("type", "id", "name", "ok") if k in ev}
        if ev.get("type") == "tool_use":
            e["input"] = ev.get("input")
        if ev.get("type") == "tool_result":
            body = ev.get("body")
            if isinstance(body, str):
                e["body"] = body[:BODY_CAP]
                e["body_truncated"] = len(body) > BODY_CAP
        if ev.get("type") in ("tool_use", "tool_result", "result"):
            events.append(e)
    t0 = time.time()
    try:
        res = cr.ask(q, model=model, timeout=DEEP_TIMEOUT, on_event=on_event, local_mcp=local_cfg(ctx), tier="deep",
                     wiki_mcp=wiki_cfg())
    except Exception as e:  # 평가 실행은 계속
        res = {"ok": False, "error": f"{type(e).__name__}: {e}"[:120]}
    ms = int((time.time() - t0) * 1000)
    meta = res.get("meta") or {}
    tc = res.get("tool_counts") or {}
    n_bodies = sum(1 for e in events if e.get("type") == "tool_result" and "body" in e)
    return {"id": item["id"], "cat": item["cat"], "q": item["q"], "profile": item["profile"], "ok": bool(res.get("ok")),
            "err": res.get("error"), "ms": ms, "cost_usd": meta.get("total_cost_usd"), "turns": meta.get("num_turns"),
            "tool_counts": tc, "n_tools": sum(tc.values()), "n_bodies": n_bodies, "prefetch": res.get("prefetch"),
            "collector_ok": n_bodies >= sum(tc.values()) - sum(1 for e in events if e.get("type") == "tool_result" and e.get("ok") is False),
            "conf": res.get("conf"), "conf_demoted": bool(res.get("conf_demoted")), "src": res.get("src"),
            "lines": res.get("lines") or [], "report": res.get("report") or {},
            "entities": {k: {a: b for a, b in v.items() if a in ("k", "id", "n", "ko", "lv", "map", "x", "y")}
                         for k, v in (res.get("entities") or {}).items() if isinstance(v, dict)},
            "events": events}


# ---------------------------------------------------------------- 채점
def rendered(r: dict, lex) -> list[str]:
    return [gr.render_tokens(x, lex, r.get("entities")) for x in r.get("lines") or []]


def check_include(item: dict, text: str) -> list[dict]:
    out = []
    for m in item.get("must_include") or []:
        hit = next((p for p in m["any"] if re.search(p, text)), None)
        out.append({"id": m["id"], "desc": m["desc"], "ok": hit is not None})
    return out


def check_not(item: dict, lines: list[str]) -> list[dict]:
    out = []
    for m in item.get("must_not") or []:
        for ln in lines:
            for mm in re.finditer(m["re"], ln):
                if _NEG.search(ln[mm.start():mm.end() + 10]):
                    continue
                out.append({"id": m["id"], "desc": m["desc"], "line": ln, "frag": mm.group(0)[-40:]})
    return out


def tools_ok(item: dict, r: dict) -> bool | None:
    need = item.get("needs_tools") or []
    if not need:
        return None
    names = [k for k, v in (r.get("tool_counts") or {}).items() if v]
    alias = {"web": ("WebSearch", "WebFetch")}
    for n in need:
        opts = n.split("|")
        if not any(any((o in t) or t in alias.get(o, ()) for t in names) for o in opts):
            return False
    return True


def score(items: dict, rows: list, lex) -> list:
    for r in rows:
        item = items[r["id"]]
        ctx = ctx_of(item, QDOC["profiles"])
        lines = rendered(r, lex)
        r["rendered"] = lines
        r["include"] = check_include(item, "\n".join(lines))
        r["violations"] = check_not(item, lines)
        r["tools_ok"] = tools_ok(item, r)
        if r["ok"]:
            t0 = time.perf_counter()
            g = gr.grade(r["lines"], [e for e in r.get("events") or [] if e.get("type") == "tool_result"], lex, ctx,
                         question=item["q"])
            r["grade_ms"] = round((time.perf_counter() - t0) * 1000, 1)
            r["grounding"] = g["summary"]
            r["verdicts"] = g["verdicts"]
            r["corpus_entries"] = g["corpus"]["entries"]
        else:
            r["grounding"], r["verdicts"] = None, []
    return rows


def agg(rows: list) -> dict:
    ok = [r for r in rows if r["ok"]]
    inc = [x for r in ok for x in r["include"]]
    ratios = [r["grounding"]["ratio"] for r in ok if r.get("grounding") and r["grounding"]["ratio"] is not None]
    need = [r for r in ok if r["tools_ok"] is not None]
    costs = [r["cost_usd"] for r in rows if isinstance(r.get("cost_usd"), (int, float))]
    gsum = lambda k: sum((r.get("grounding") or {}).get(k, 0) or 0 for r in ok)  # noqa: E731
    return {
        "n": len(rows), "ok": len(ok), "fail": len(rows) - len(ok),
        "wrong_rate": round(sum(1 for r in ok if r["violations"]) / len(ok), 3) if ok else None,
        "include_rate": round(sum(1 for x in inc if x["ok"]) / len(inc), 3) if inc else None,
        "all_include_rate": round(sum(1 for r in ok if r["include"] and all(x["ok"] for x in r["include"])) /
                                  max(1, sum(1 for r in ok if r["include"])), 3),
        "grounding_ratio": round(sum(ratios) / len(ratios), 3) if ratios else None,
        "n_ratio": len(ratios),
        "claims": gsum("n_claims"), "supported": gsum("n_supported"), "ref_only": gsum("n_ref_only"),
        "unsupported": gsum("n_unsupported"), "contradicted": gsum("n_contradicted"),
        "sent_checkable": gsum("n_checkable"), "sent_supported": gsum("n_sent_supported"),
        "sent_unsupported": gsum("n_sent_unsupported"), "sent_contradicted": gsum("n_sent_contradicted"),
        "no_tool_rate": round(sum(1 for r in ok if r["n_tools"] == 0) / len(ok), 3) if ok else None,
        "needs_tools_miss": sum(1 for r in need if r["tools_ok"] is False),
        "avg_ms": int(sum(r["ms"] for r in rows) / len(rows)) if rows else None,
        "avg_cost": round(sum(costs) / len(costs), 4) if costs else None, "total_cost": round(sum(costs), 3),
        "avg_tools": round(sum(r["n_tools"] for r in ok) / len(ok), 2) if ok else None,
        "collector_bad": sum(1 for r in rows if r.get("ok") and not r.get("collector_ok", True)),
    }


def fmt(v, pct=False):
    if v is None:
        return "-"
    return f"{v * 100:.0f}%" if pct else str(v)


def table(rows: list) -> str:
    by = defaultdict(list)
    for r in rows:
        by[r["cat"]].append(r)
    head = ("| 카테고리 | n | 성공 | 오답률 | 정답 포함률 | 근거 문장 비율 | 모순 문장 | 미지지 문장 | DB만 일치 주장 | 도구 0 | 필요 도구 누락 | 평균 도구 | 평균 s | 평균 $ |\n"
            "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    out = [head]
    for cat in [c for c in CAT_ORDER if c in by] + [c for c in by if c not in CAT_ORDER]:
        a = agg(by[cat])
        out.append(f"| {CAT_KO.get(cat, cat)} | {a['n']} | {a['ok']} | {fmt(a['wrong_rate'], 1)} | {fmt(a['include_rate'], 1)} | "
                   f"{fmt(a['grounding_ratio'], 1)} | {a['sent_contradicted']} | {a['sent_unsupported']} | {a['ref_only']} | "
                   f"{fmt(a['no_tool_rate'], 1)} | {a['needs_tools_miss']} | {a['avg_tools']} | "
                   f"{(a['avg_ms'] or 0) / 1000:.1f} | {fmt(a['avg_cost'])} |")
    a = agg(rows)
    out.append(f"| **전체** | {a['n']} | {a['ok']} | {fmt(a['wrong_rate'], 1)} | {fmt(a['include_rate'], 1)} | "
               f"{fmt(a['grounding_ratio'], 1)} | {a['sent_contradicted']} | {a['sent_unsupported']} | {a['ref_only']} | "
               f"{fmt(a['no_tool_rate'], 1)} | {a['needs_tools_miss']} | {a['avg_tools']} | "
               f"{(a['avg_ms'] or 0) / 1000:.1f} | {fmt(a['avg_cost'])} |")
    return "\n".join(out)


def failures(rows: list, n: int = 10) -> list:
    """실패 사례 상위: 모순 문장 > must_not 위반 > 미지지 관계 주장 > must_include 누락."""
    cases = []
    for r in rows:
        if not r["ok"]:
            cases.append((5, r["id"], "-", "실행 실패", r.get("err") or ""))
            continue
        for v in r.get("verdicts") or []:
            if v["verdict"] == "contradicted":
                cases.append((4, r["id"], v["sentence"], "모순", v["reason"]))
        for x in r["violations"]:
            cases.append((3, r["id"], x["line"], "must_not 위반", x["desc"]))
        for v in r.get("verdicts") or []:
            if v["verdict"] == "unsupported" and v["kind"] in ("universal", "faction", "level", "learn", "rank", "count"):
                cases.append((2, r["id"], v["sentence"], f"미지지({v['kind']})", v["reason"]))
        for x in r["include"]:
            if not x["ok"]:
                cases.append((1, r["id"], " / ".join(r["rendered"][:2])[:160], "정답 누락", x["desc"]))
    seen, out = set(), []
    for c in sorted(cases, key=lambda c: -c[0]):
        key = (c[1], c[2], c[3])
        if key in seen:
            continue
        seen.add(key)
        out.append({"id": c[1], "sentence": c[2], "verdict": c[3], "reason": c[4]})
        if len(out) >= n:
            break
    return out


def sample_flags(rows: list, n: int, seed: int) -> list:
    """수동 정밀도 검토용: 미지지/모순으로 표시된 문장 표본 + 해당 질의의 도구 결과 요약."""
    flagged = []
    for r in rows:
        if not r["ok"]:
            continue
        sents = defaultdict(list)
        for v in r.get("verdicts") or []:
            sents[(v["line"], v["sent"])].append(v)
        for k, vs in sents.items():
            bad = [v for v in vs if v["verdict"] in ("unsupported", "contradicted")]
            if bad:
                flagged.append({"id": r["id"], "sentence": vs[0]["sentence"],
                                "flags": [{"kind": v["kind"], "span": v["span"], "verdict": v["verdict"], "reason": v["reason"]}
                                          for v in bad],
                                "tools": [e["tool"] for e in r.get("corpus_entries") or []]})
    random.Random(seed).shuffle(flagged)
    return flagged[:n]


QDOC: dict = {}


def main(argv=None) -> int:
    global QDOC
    ap = argparse.ArgumentParser(description="근거 검증 평가 (실제 claude)")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--rescore", default=None)
    ap.add_argument("--only", default=None, help="카테고리나 문항 ID 쉼표 목록")
    ap.add_argument("--parallel", type=int, default=3)
    ap.add_argument("--model", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--sample-flags", type=int, default=0)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--failures", type=int, default=10)
    ap.add_argument("--no-prefetch", action="store_true", help="실행 시 사전 병렬 조회(계약 23)를 끈다(채점과 무관)")
    a = ap.parse_args(argv)
    if not (a.run or a.rescore):
        ap.error("--run 또는 --rescore 가 필요하다")
    QDOC = load_questions()
    items = {x["id"]: x for x in QDOC["questions"]}
    t0 = time.perf_counter()
    lex = gr.Lexicon.from_sqlite(LOCAL_DB)
    lex_ms = int((time.perf_counter() - t0) * 1000)
    if a.rescore:
        doc = json.loads(Path(a.rescore).read_text(encoding="utf-8"))
        rows = doc["rows"]
        meta = doc.get("meta", {})
    else:
        import claude_runner as cr
        if a.no_prefetch:
            cr.PREFETCH_ENABLED = False
        sel = list(items.values())
        if a.only:
            keys = {x.strip() for x in a.only.split(",") if x.strip()}
            sel = [x for x in sel if x["id"] in keys or x["cat"] in keys]
        meta = {"started": dt.datetime.now().isoformat(timespec="seconds"), "sha_start": sha_files(),
                "model": a.model or cr.MODEL, "parallel": a.parallel, "n": len(sel),
                "mcp": {"wowdb": True, "wowlocal": bool(local_cfg(QDOC["profiles"]["A_HUMAN_MAGE25"])),
                        "wowwiki": bool(wiki_cfg()), "wowfstate": False, "wowgame": False},
                "timeout_s": DEEP_TIMEOUT, "prefetch": cr.PREFETCH_ENABLED}
        done = []

        def job(it):
            r = run_one(it, QDOC["profiles"], meta["model"])
            done.append(1)
            print(f"[{len(done)}/{len(sel)}] {r['id']} ok={r['ok']} {r['ms'] / 1000:.1f}s tools={r['n_tools']} "
                  f"err={r['err'] or ''}", flush=True)
            return r
        with cf.ThreadPoolExecutor(max_workers=max(1, a.parallel)) as ex:
            rows = list(ex.map(job, sel))
        meta["finished"] = dt.datetime.now().isoformat(timespec="seconds")
        meta["sha_end"] = sha_files()
        meta["sha_changed"] = [k for k in WATCH if meta["sha_start"].get(k) != meta["sha_end"].get(k)]
    rows = score(items, rows, lex)
    meta["lexicon_ms"] = lex_ms
    meta["grade_ms_max"] = max((r.get("grade_ms") or 0) for r in rows) if rows else None
    summary = {"overall": agg(rows), "by_cat": {c: agg([r for r in rows if r["cat"] == c]) for c in CAT_ORDER
                                                if any(r["cat"] == c for r in rows)},
               "failures": failures(rows, a.failures)}
    print(table(rows))
    print(f"\n사전 적재 {lex_ms}ms, 문항당 검증 최대 {meta['grade_ms_max']}ms")
    print("\n실패 사례 상위:")
    for f in summary["failures"]:
        print(f"- {f['id']} [{f['verdict']}] {f['sentence'][:140]} — {f['reason']}")
    if a.sample_flags:
        sm = sample_flags(rows, a.sample_flags, a.seed)
        summary["sample_flags"] = sm
        print(f"\n수동 검토 표본 {len(sm)}건:")
        for i, s in enumerate(sm, 1):
            print(f"{i}. {s['id']} {s['sentence'][:160]}")
            for f in s["flags"]:
                print(f"     - {f['verdict']} {f['kind']} '{f['span']}' : {f['reason']}")
    out = Path(a.out) if a.out else (Path(a.rescore).with_suffix(".scored.json") if a.rescore else
                                      RUNS / f"{dt.date.today().isoformat()}.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"meta": meta, "summary": summary, "rows": rows}, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    print(f"\n저장: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
