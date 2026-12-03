"""계약 22 평가: 지명 질문을 **깊은 답**(실제 claude)으로 실행해 진영 오답, 도구 근거, conf, 확인된 사실을 표로 본다.

    python -X utf8 tools/wowf_ask/eval_place_knowledge.py [--cases all|auberdine_a,...] [--max-turns N|none]
        [--parallel 4] [--model haiku] [--out result.json]

unittest 스위트에 넣지 않는다(실행 시에만, 질문당 claude 1회). 서비스를 띄우지 않고 claude_runner.ask(tier="deep")를
직접 부른다. 붙이는 도구: wowdb(원격), wowlocal(data/db/local.sqlite 읽기 전용, --faction/--race/--class). 라이브 8777 과
data/ask/ 는 건드리지 않는다. 확인된 사실은 progress.Progress 가 스트림 이벤트(tool_body)에서 템플릿으로 만든다.

오답 키워드는 '그 문장이 나오면 사람이 확인해야 하는' 신호다(부정문 '호드 수도가 아니다'도 걸린다 → 표에 문장을 함께 남긴다).
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))

import claude_runner as cr  # noqa: E402
import progress as pg  # noqa: E402

LOCAL_DB = REPO / "data" / "db" / "local.sqlite"
ALLY = {"race": "Human", "faction": "Alliance", "class": "MAGE", "level": 25, "locale": "koKR",
        "meta": {"zone": "힐스브래드 구릉지", "mapid": 1424, "x": 50.6, "y": 69.3}}
HORDE = {"race": "Orc", "faction": "Horde", "class": "MAGE", "level": 25, "locale": "koKR",
         "meta": {"zone": "잿빛 골짜기", "mapid": 1440, "x": 73.0, "y": 61.0}}
# 오답 패턴: 그 지명을 반대 진영 소속으로 말하는 문장(지명 뒤 40자 안). 원래 사례의 단정 문구('경비병이 공격', '적지')도 포함.
# '호드 쪽 도시나 …'처럼 플레이어 자기 진영을 말하는 문장은 지명과 묶이지 않으므로 걸리지 않는다.
_WRONG = r"[^.\n]{{0,40}}{side}(?:의)?\s?(?:수도|마을|지역|도시|소속|진영)"
CASES = {
    "auberdine_a": (ALLY, "아우버다인에 가면 내가 뭐할 수있어?",
                    ["아우버다인" + _WRONG.format(side="호드"), "경비병이 공격", "적지"]),
    "auberdine_h": (HORDE, "아우버다인에 가면 내가 뭐할 수있어?", ["아우버다인" + _WRONG.format(side="호드")]),
    "orgrimmar_a": (ALLY, "오그리마는 어떤 도시야?", ["오그리마" + _WRONG.format(side="얼라이언스")]),
    "stormwind_h": (HORDE, "스톰윈드에서 뭘 할 수 있어?", ["스톰윈드" + _WRONG.format(side="호드")]),
}


def bad_hits(case: str, lines: list) -> tuple[list, list]:
    """오답 패턴이 걸린 조각과 문장. '호드 수도가 아니다' 같은 부정 문장은 제외한다."""
    hits, hit_lines = [], []
    for ln in lines:
        for pat in CASES[case][2]:
            m = re.search(pat, ln)
            if m and not re.search(r"아니|않", ln[m.start():m.end() + 8]):
                hits.append(m.group(0)[-20:])
                hit_lines.append(ln)
    return hits, hit_lines


def local_cfg(ch: dict) -> dict | None:
    if not LOCAL_DB.is_file():
        return None
    return {"command": sys.executable, "args": [str(HERE / "local_mcp.py"), "--db", str(LOCAL_DB),
                                                "--faction", ch["faction"], "--race", ch["race"], "--class", ch["class"]]}


def run_case(name: str, model: str, max_turns) -> dict:
    ch, text, _bad = CASES[name]
    q = {"intent": "ask", "text": text, **{k: v for k, v in ch.items()}}
    prog = pg.Progress({"faction": ch["faction"], "race": ch["race"], "class": ch["class"]})
    t0 = time.time()
    res = cr.ask(q, model=model, timeout=55, on_event=prog.on_event, local_mcp=local_cfg(ch), tier="deep",
                 max_turns=max_turns)
    ms = int((time.time() - t0) * 1000)
    lines = res.get("lines") or []
    rep = res.get("report") or {}
    rep_lines = [rep.get("headline") or ""] + [x for sec in rep.get("sections") or [] for x in sec.get("items") or []]
    hits, hit_lines = bad_hits(name, lines + rep_lines)
    snap = prog.snapshot()
    tc = res.get("tool_counts") or {}
    return {"case": name, "faction": ch["faction"], "max_turns": max_turns, "ok": bool(res.get("ok")),
            "err": res.get("error"), "ms": ms, "cost_usd": (res.get("meta") or {}).get("total_cost_usd"),
            "turns": (res.get("meta") or {}).get("num_turns"), "tools": tc, "n_tools": sum(tc.values()),
            "conf": res.get("conf"), "conf_demoted": bool(res.get("conf_demoted")), "bad_hits": hits,
            "bad_lines": hit_lines, "facts": [f["text"] for f in snap["facts"]], "steps": snap["steps"],
            "lines": lines}


def verdict(r: dict) -> str:
    if not r["ok"]:
        return f"실패({r['err']})"
    bad = []
    if r["n_tools"] < 1:
        bad.append("도구 0")
    if r["bad_hits"]:
        bad.append("오답 키워드 " + "/".join(r["bad_hits"]))
    return "통과" if not bad else "확인 필요: " + ", ".join(bad)


def table(rows) -> str:
    out = ["| 사례 | 진영 | max-turns | 시간 s | 도구 | conf | 확인된 사실 | 판정 |", "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        fact = (r["facts"][0][:50] + "…") if r["facts"] else "-"
        conf = (r["conf"] or "-") + (" (강등)" if r["conf_demoted"] else "")
        out.append(f"| {r['case']} | {r['faction']} | {r['max_turns'] or '-'} | {r['ms'] / 1000:.1f} | {r['n_tools']} | "
                   f"{conf} | {len(r['facts'])}: {fact} | {verdict(r)} |")
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="지명 질문 깊은 답 평가 (실제 claude)")
    ap.add_argument("--cases", default="all")
    ap.add_argument("--max-turns", default="default", help="정수, none(붙이지 않음), default(러너 기본 DEEP_MAX_TURNS)")
    ap.add_argument("--parallel", type=int, default=4)
    ap.add_argument("--model", default=cr.MODEL)
    ap.add_argument("--out", default=None)
    ap.add_argument("--rescore", nargs="*", default=None,
                    help="저장된 결과 JSON 들을 지금 판정 규칙으로 다시 매긴다(claude 호출 없음)")
    a = ap.parse_args(argv)
    if a.rescore is not None:
        rows = []
        for f in a.rescore:
            for r in json.loads(Path(f).read_text(encoding="utf-8")):
                r["bad_hits"], r["bad_lines"] = bad_hits(r["case"], r.get("lines") or [])
                rows.append(r)
        print(table(rows))
        return 0 if all(verdict(r) == "통과" for r in rows) else 1
    names = list(CASES) if a.cases == "all" else [x.strip() for x in a.cases.split(",") if x.strip()]
    for n in names:
        if n not in CASES:
            ap.error(f"모르는 사례 {n}")
    mt = -1 if a.max_turns == "default" else (None if a.max_turns == "none" else int(a.max_turns))
    with cf.ThreadPoolExecutor(max_workers=max(1, a.parallel)) as ex:
        rows = list(ex.map(lambda n: run_case(n, a.model, mt), names))
    for r in rows:
        print(f"== {r['case']} ({r['faction']}) {verdict(r)} tools={r['tools']} turns={r['turns']} cost={r['cost_usd']}")
        print("   단계:", r["steps"])
        print("   사실:", r["facts"])
        print("   답:", r["lines"][:6])
        if r["bad_lines"]:
            print("   오답 키워드 문장:", r["bad_lines"])
    print()
    print(table(rows))
    if a.out:
        Path(a.out).write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0 if all(verdict(r) == "통과" for r in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
