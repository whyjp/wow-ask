"""깊은 답 프롬프트 크기와 캐시 친화 구조 보고. claude 를 부르지 않는다. 표준 라이브러리만.

    python -X utf8 tools/wowf_ask/bench/eval_prompt_size.py            # docs/results/eval/prompt-size.md
    python -X utf8 tools/wowf_ask/bench/eval_prompt_size.py --stdout

문항 세트의 범주별로 시스템 프롬프트를 '안정 접두'(모든 질문에 같은 부분)와 '가변 부분'(저장 상태 안내, 범주 하네스)으로 나눠
글자 수와 대략 토큰 수를 잰다. 사용자 프롬프트([캐릭터], 저장 정보 목차, 질문)도 잰다. 사전 조회 블록은 실행 때만 생겨 빼고 잰다.
보고에는 범주 이름과 숫자만 싣는다(질문 원문 없음).
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
from pathlib import Path

BENCH = Path(__file__).resolve().parent
ASK = BENCH.parent
for _p in (str(ASK), str(BENCH)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import eval_common as C  # noqa: E402

_HANGUL = re.compile(r"[가-힣]")


def approx_tokens(text: str) -> int:
    """대략 토큰 수 [추정]: 한글 1.2자당 1, 그 밖 3.5자당 1. 실제 값은 실행 결과의 usage 로 확인한다."""
    h = len(_HANGUL.findall(text))
    return round(h / 1.2 + (len(text) - h) / 3.5)


def size(text: str) -> dict:
    return {"chars": len(text), "tokens": approx_tokens(text)}


def stable_prefix(cr) -> str:
    """평가·서비스 기본 구성(wowdb, wowlocal, wowwiki)에서 저장 상태와 하네스가 없을 때의 시스템 프롬프트."""
    full = cr.deep_system_prompt(local_mcp=True, wiki_mcp=True, wowdb=True)
    assert full.endswith(cr.TONE_PROMPT), "시스템 프롬프트 끝이 어투 문장이 아니다"
    return full[:-len(cr.TONE_PROMPT)]       # 어투 문장은 하네스 뒤 맨 끝(docs/11 37절)이라 접두에 들어가지 않는다


def measure(st: dict) -> dict:
    import wask.categories as K
    import wask.claude_runner as cr
    import eval_state as S
    pre = stable_prefix(cr)
    parts = [(n, getattr(cr, n)) for n in ("SYSTEM_PROMPT", "DEEP_POLICY_PROMPT", "EVIDENCE_PROMPT", "MEMORY_PROMPT",
                                            "PREFETCH_PROMPT", "WIKI_PROMPT", "LOCAL_PROMPT", "TONE_PROMPT")]
    by_cat: dict = {}
    order_ok = True
    for it in st["questions"]:
        try:
            ctx, cats, _ = S.resolve_state(it, None)
        except S.StateError:          # 자리표시는 DB 없이 못 채운다: 크기에는 영향이 작아 빈 상태로 잰다
            ctx, cats = dict(it["profile"]), {}
        q = cr.validate_query({"intent": "ask", "text": it["question"], **{k: ctx[k] for k in ("race", "faction", "class",
                                                                                                 "level")},
                               "locale": ctx.get("locale", "koKR"), "meta": ctx.get("meta") or {},
                               "state_index": [f"{c} N건" for c in cats]})
        harness = K.harness_for(q)
        sysp = cr.deep_system_prompt(local_mcp=True, wiki_mcp=True, wowdb=True, state_mcp=bool(cats), harness=harness)
        order_ok &= sysp.startswith(pre) and sysp.endswith(harness + cr.TONE_PROMPT)   # 하네스 뒤 맨 끝이 어투 문장(docs/11 37절)
        var = sysp[len(pre):] if sysp.startswith(pre) else sysp
        cat = str(it["category"]).split(":")[0]
        d = by_cat.setdefault(cat, {"n": 0, "system": [], "variable": [], "harness": [], "state": 0, "user": []})
        d["n"] += 1
        d["system"].append(len(sysp))
        d["variable"].append(len(var))
        d["harness"].append(len(harness))
        d["state"] += bool(cats)
        d["user"].append(len(cr.build_prompt(q)))
    schema = json.dumps(cr.SCHEMA, ensure_ascii=False)
    return {"prefix": size(pre), "parts": [(n, size(t)) for n, t in parts],
            "optional": [(n, size(getattr(cr, n, ""))) for n in ("STATE_PROMPT", "GAME_PROMPT", "LOCAL_ONLY_PROMPT",
                                                                  "WOWDB_DOWN_PROMPT")],
            "harness": {k: size(v) for k, v in K.HARNESS.items()}, "schema": size(schema),
            "by_cat": {k: {"n": v["n"], "system_mean": round(statistics.fmean(v["system"])),
                           "variable_mean": round(statistics.fmean(v["variable"])),
                           "harness_mean": round(statistics.fmean(v["harness"])), "with_state": v["state"],
                           "user_mean": round(statistics.fmean(v["user"]))} for k, v in sorted(by_cat.items())},
            "order_ok": order_ok, "n": len(st["questions"]), "set": st["path"].name, "set_hash": st["hash"]}


def render(m: dict) -> str:
    t = lambda d: f"{d['chars']:,}자 / 약 {d['tokens']:,}토큰"  # noqa: E731
    out = ["# 깊은 답 프롬프트 크기와 캐시 구조", "",
           f"`tools/wowf_ask/bench/eval_prompt_size.py`가 만든다(claude 호출 없음). 세트 {m['set']}({m['set_hash']}), {m['n']}문항. "
           "토큰 수는 글자 수에서 어림한 값이다[추정](한글 1.2자, 그 밖 3.5자당 1토큰). 실제 값은 러너 결과의 `usage`로 본다.", "",
           "## 순서", "",
           "시스템 프롬프트 = **안정 접두**(공통 규칙, 정책, 근거, 대화 맥락, 사전 조회, 위키, 로컬 DB 안내) → 가변: 저장 상태 안내(프로필이 있을 때) "
           "→ (게임 RPC 안내, 원격 끔/wowdb 장애 안내) → 범주 하네스 → **어투 문장(맨 끝)**. 사용자 프롬프트 = [캐릭터] → [저장된 플레이어 정보] → 대화 맥락 → "
           "[질문] → [사전 조회 결과].", "",
           f"- 안정 접두: {t(m['prefix'])}",
           f"- 구조화 출력 스키마(--json-schema): {t(m['schema'])}",
           f"- 모든 문항에서 접두가 같고 하네스 뒤 맨 끝이 어투 문장인가: {'예' if m['order_ok'] else '아니오'} [관찰]", "",
           "| 안정 접두 조각 | 크기 |", "|---|---|"]
    out += [f"| {n} | {t(s)} |" for n, s in m["parts"]]
    out += ["", "| 가변 조각 | 크기 | 붙는 조건 |", "|---|---|---|"]
    cond = {"STATE_PROMPT": "저장 상태(프로필)가 있을 때", "GAME_PROMPT": "게임 RPC 가 붙을 때(평가에서는 없음)",
            "LOCAL_ONLY_PROMPT": "로컬 우선 모드에서 원격을 뺄 때", "WOWDB_DOWN_PROMPT": "wowdb 서킷 브레이커가 열렸을 때"}
    out += [f"| {n} | {t(s)} | {cond[n]} |" for n, s in m["optional"]]
    out += [f"| 하네스 {k} | {t(s)} | 질문이 그 범주로 분류될 때(여러 범주면 이어 붙임) |" for k, s in m["harness"].items()]
    out += ["", "## 범주별(문항 평균, 글자 수)", "",
            "| 범주 | 문항 | 시스템 전체 | 가변 부분 | 하네스 | 저장 상태 있는 문항 | 사용자 프롬프트(사전 조회 제외) |",
            "|---|---|---|---|---|---|---|"]
    out += [f"| {k} | {v['n']} | {v['system_mean']:,} | {v['variable_mean']:,} | {v['harness_mean']:,} | {v['with_state']} | "
            f"{v['user_mean']:,} |" for k, v in m["by_cat"].items()]
    out += ["", "## 캐시 관점", "",
            "- 시스템 프롬프트 접두는 모든 문항에서 같고 하네스가 뒤에 붙어, 시스템 프롬프트 수준에서는 캐시 친화 구조다 [관찰, test_prompt_budget].",
            "- 다만 저장 상태가 있는 문항은 wowfstate MCP 도구가 더 붙어 도구 정의 목록이 달라진다. API 요청에서 도구 정의는 시스템 프롬프트보다 "
            "앞에 오므로, 상태 유무가 다른 질문끼리는 접두 캐시를 나눠 쓰지 못한다 [추정]. 시험에 expectedFailure 로 기록했다(수정은 별도 개선).",
            "- 실제 캐시 적중률은 평가 실행이 러너 결과의 `timing.usage`, `timing.schema_rejects` 를 읽어 남긴 결과의 `cache_hit_ratio`로 본다.", ""]
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="깊은 답 프롬프트 크기 보고")
    ap.add_argument("--set", default=None)
    ap.add_argument("--out", default=str(C.DOCS_EVAL / "prompt-size.md"))
    ap.add_argument("--stdout", action="store_true")
    a = ap.parse_args(argv)
    md = render(measure(C.load_set(a.set)))
    if a.stdout:
        print(md)
        return 0
    p = Path(a.out).resolve()
    p.relative_to(C.DOCS_EVAL.resolve())          # docs/results/eval 밖에는 쓰지 않는다
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(md, encoding="utf-8")
    print(f"프롬프트 크기 보고: {p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
