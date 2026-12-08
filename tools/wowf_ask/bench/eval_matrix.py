"""경로×로컬DB 행렬: 같은 문항을 답 경로(claude.cli·codex.cli·gemini.agy)와 로컬 DB 도구(wowlocal) on/off 마다 돌려 acc·speed 를 나란히 본다.

    python -X utf8 tools/wowf_ask/bench/eval_matrix.py run --name rb1 --wave 1 --eval-root D:/work-github/tmp/routebench/eval \
        --max-calls-total 48 [--agy-adapter D:/worktrees/wow-f/agyread/tools/wowf_ask/wask/executors/agy_cli.py]
    python -X utf8 tools/wowf_ask/bench/eval_matrix.py report --name rb1 --eval-root D:/work-github/tmp/routebench/eval

- 칸(cell) = 경로:모델:로컬. 기본 8칸: claude.cli 의 haiku(기본 단계)와 opus(상한 후보), codex.cli·gemini.agy 제공자 기본 모델, 각각 on/off.
- 칸마다 `eval_run.py`(--route, --local-db, --max-calls) 와 `eval_score.py --no-history`(공유 이력을 건드리지 않는다)를 자식 프로세스로 부른다.
  같은 (경로, 모델) 의 on/off 는 차례로, 서로 다른 (경로, 모델) 은 동시에 돈다. tag 는 `<name>-w<wave>-<칸>`.
- 문항은 `eval_route_matrix.json` 의 wave 순서로 고른다(--wave N: wave 1..N 중 N 번째 것만 돈다. 앞 wave 결과는 report 가 합친다).
- report: 칸별 acc(유효 행 평균)·speed·시간 중앙값·도구 호출 수·비용(USD 또는 토큰)·원인 분포, claude 최대 점수(claude 칸 중 on 의 최고 acc),
  칸별 격차, 문항별 표. 격리 위반·인증·실행 거부처럼 답 품질이 아닌 실패는 acc 0 으로 섞지 않고 `excluded` 로 따로 센다.
  off 칸은 로컬 도구를 요구하는 규칙 항목(needs_tools, 설명에 local_* 가 있는 tool_call)을 뺀 `acc_nonlocal` 도 낸다.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import re
import statistics
import subprocess
import sys
from pathlib import Path

BENCH = Path(__file__).resolve().parent
ASK = BENCH.parent
for _p in (str(ASK), str(BENCH)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import eval_common as C  # noqa: E402

SET = BENCH / "eval_route_matrix.json"
DEFAULT_CELLS = ("claude.cli:haiku:on", "claude.cli:haiku:off", "claude.cli:opus:on", "claude.cli:opus:off",
                 "codex.cli:default:on", "codex.cli:default:off", "gemini.agy:default:on", "gemini.agy:default:off")
# 답 품질이 아니라 경로·환경 때문에 답이 없는 실패(acc 평균에서 빼고 따로 센다)
EXCLUDED_ERRORS = ("isolation_violation", "policy_blocked", "auth_required", "unsupported_capability", "cli_missing",
                   "spawn_failed", "rate_limited", "single_shot_disabled", "budget")
LOCAL_TOOL = re.compile(r"\blocal_[a-z_]+")


# ---------------------------------------------------------------- 칸
def parse_cell(s: str) -> dict:
    route, model, local = s.split(":")
    if local not in ("on", "off"):
        raise ValueError(f"칸 형식: 경로:모델:on|off ({s})")
    return {"route": route, "model": None if model in ("", "default") else model, "local": local, "name": s}


def cell_slug(cell: dict) -> str:
    short = {"claude.cli": "claude", "codex.cli": "codex", "gemini.agy": "agy"}.get(cell["route"], cell["route"].replace(".", "_"))
    return f"{short}-{cell['model'] or 'default'}-{cell['local']}"


def wave_ids(set_path: Path, wave: int) -> list[str]:
    doc = json.loads(Path(set_path).read_text(encoding="utf-8"))
    return [q["id"] for q in doc["questions"] if int(q.get("wave") or 1) == wave]


def run_argv(cell: dict, *, name: str, wave: int, ids: list, root: Path, set_path: Path, max_calls: int | None, jobs: int,
             agy_adapter: str | None, timeout: int | None) -> list[str]:
    a = [sys.executable, "-X", "utf8", str(BENCH / "eval_run.py"), "--set", str(set_path), "--ids", ",".join(ids),
         "--tag", f"{name}-w{wave}-{cell_slug(cell)}", "--eval-root", str(root), "--route", cell["route"],
         "--local-db", cell["local"], "--jobs", str(jobs), "--retry-infra", "1", "--no-load-probe",
         "--note", f"경로×로컬DB 행렬 {cell['name']}"]
    if cell["model"]:
        a += ["--model", cell["model"]]
    if max_calls is not None:
        a += ["--max-calls", str(max_calls)]
    if agy_adapter and cell["route"] == "gemini.agy":
        a += ["--agy-adapter", agy_adapter]
    if timeout:
        a += ["--timeout", str(timeout)]
    return a


def score_argv(tag: str, root: Path) -> list[str]:
    return [sys.executable, "-X", "utf8", str(BENCH / "eval_score.py"), "--tag", tag, "--eval-root", str(root), "--no-history"]


def run_cells(cells: list, *, name: str, wave: int, root: Path, set_path: Path, max_calls_total: int | None, jobs: int,
              agy_adapter: str | None, timeout: int | None, run=subprocess.run, log=print) -> list:
    ids = wave_ids(set_path, wave)
    per = None
    if max_calls_total is not None:
        per = max(len(ids), max_calls_total // max(1, len(cells)))
        if per * len(cells) > max_calls_total:
            per = len(ids)
    groups: dict = {}
    for c in cells:
        groups.setdefault((c["route"], c["model"]), []).append(c)
    out = []

    def go(group):
        done = []
        for c in group:
            tag = f"{name}-w{wave}-{cell_slug(c)}"
            log(f"[칸 시작] {c['name']} ({len(ids)}문항, 호출 상한 {per})")
            r1 = run(run_argv(c, name=name, wave=wave, ids=ids, root=root, set_path=set_path, max_calls=per, jobs=jobs,
                              agy_adapter=agy_adapter, timeout=timeout), cwd=str(C.REPO))
            r2 = run(score_argv(tag, root), cwd=str(C.REPO)) if getattr(r1, "returncode", 1) == 0 else None
            log(f"[칸 끝] {c['name']} run={getattr(r1, 'returncode', None)} score={getattr(r2, 'returncode', None)}")
            done.append({"cell": c["name"], "tag": tag, "run_rc": getattr(r1, "returncode", None),
                         "score_rc": getattr(r2, "returncode", None)})
        return done
    with cf.ThreadPoolExecutor(max_workers=max(1, len(groups))) as ex:
        for d in ex.map(go, list(groups.values())):
            out += d
    return out


# ---------------------------------------------------------------- 집계
def cause_of(row: dict) -> str:
    """행 하나의 결과 원인: ok | ok+schema_reject | timeout | stalled | infra | excluded:<코드> | error:<코드>."""
    if row.get("ok"):
        return "ok+schema_reject" if (row.get("schema_rejects") or 0) > 0 else "ok"
    if row.get("infra_error"):
        return "infra"
    err = str(row.get("error") or "")
    for e in EXCLUDED_ERRORS:
        if err == e or err.startswith(e):
            return f"excluded:{e}"
    if err == "error" and not row.get("calls") and not row.get("lines"):
        # 제공자 결과가 오류 상태로 바로 끝났다(도구·답 없음). [관찰] agy 의 개인 할당량 소진이 이렇게 온다(어댑터가 사유 문구를 넘기지 않는다)
        return "excluded:provider_error"
    if err in ("timeout", "stalled"):
        ph = (row.get("stalled") or {}).get("phase")
        return f"{err}" + (f":{ph}" if ph else "")
    det = ((row.get("timing") or {}).get("err_detail")) if isinstance(row.get("timing"), dict) else None
    return "error:" + (err[:40] or "unknown") + (f"({det})" if det else "")


def short_tool(name: str) -> str:
    n = str(name)
    pre = "pf." if n.startswith("prefetch.") else ""
    n = n[len("prefetch."):] if pre else n
    return pre + n.split("__")[-1]


def tool_summary(calls: list) -> str:
    cnt: dict = {}
    for c in calls or []:
        k = short_tool(c)
        cnt[k] = cnt.get(k, 0) + 1
    return ", ".join(f"{k}×{v}" if v > 1 else k for k, v in cnt.items())


def tokens_of(row: dict) -> int | None:
    u = row.get("usage") if isinstance(row.get("usage"), dict) else None
    if not u:
        return None
    vals = [u.get(k) for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")]
    vals = [int(v) for v in vals if isinstance(v, (int, float))]
    return sum(vals) if vals else None


def acc_nonlocal(score: dict, item: dict) -> float | None:
    """로컬 도구를 요구하는 규칙 항목(needs_tools, 설명에 local_* 가 있는 tool_call)을 뺀 acc. off 칸에서 구조적으로 못 얻는 점수를 덜어 본다."""
    if score.get("skipped") or score.get("acc") is None:
        return None
    if score.get("error"):
        return 0.0
    import eval_score as SC
    local_ids = {c["id"] for c in item.get("checks") or [] if c.get("type") == "tool_call" and LOCAL_TOOL.search(c.get("desc") or "")}
    keep = [c["score"] for c in score.get("checks") or [] if c.get("score") is not None
            and c.get("id") != "needs_tools" and c.get("id") not in local_ids]
    c_rate = statistics.fmean(keep) if keep else 1.0
    parts = score.get("parts") or {}
    g, f = parts.get("G"), parts.get("F") or 0.0
    num = SC.W_CHECKS * c_rate + SC.W_FORMAT * f + (SC.W_GROUND * g if g is not None else 0)
    return round(100 * num / (SC.W_CHECKS + SC.W_FORMAT + (SC.W_GROUND if g is not None else 0)), 2)


def _mean(xs):
    xs = [x for x in xs if x is not None]
    return round(statistics.fmean(xs), 2) if xs else None


def _median(xs):
    xs = [x for x in xs if x is not None]
    return round(statistics.median(xs)) if xs else None


def collect(root: Path, name: str, cells: list, waves=None) -> dict:
    """칸마다 `<name>-w*-<칸>` 실행들의 results.json·scores.json 을 문항별로 합친다(같은 문항이 둘이면 나중 wave)."""
    out = {}
    for c in cells:
        slug = cell_slug(c)
        rows: dict = {}
        dirs = sorted(root.glob(f"{name}-w*-{slug}"))
        if waves:
            dirs = [d for d in dirs if any(d.name == f"{name}-w{w}-{slug}" for w in waves)]
        for d in dirs:
            rp, sp = d / "results.json", d / "scores.json"
            if not rp.is_file():
                continue
            res = json.loads(rp.read_text(encoding="utf-8"))
            sc = {s["id"]: s for s in (json.loads(sp.read_text(encoding="utf-8")).get("rows") or [])} if sp.is_file() else {}
            for r in res.get("rows") or []:
                rows[r["id"]] = {"row": r, "score": sc.get(r["id"]) or {}, "item": res.get("items", {}).get(r.get("key")) or {},
                                 "tag": d.name, "meta": res.get("meta") or {}}
        out[c["name"]] = rows
    return out


def summarize(cell: dict, rows: dict, set_items: dict) -> dict:
    valid, excluded, causes = [], [], {}
    for qid, x in rows.items():
        r, s = x["row"], x["score"]
        cz = cause_of(r)
        causes[cz] = causes.get(cz, 0) + 1
        if cz.startswith("excluded:") or cz == "infra" or s.get("skipped"):
            excluded.append(qid)
            continue
        valid.append(qid)
    acc = [rows[q]["score"].get("acc") for q in valid]
    calls = [len(rows[q]["row"].get("calls") or []) for q in valid]
    usd = [rows[q]["row"].get("cost_usd") for q in rows]
    toks = [tokens_of(rows[q]["row"]) for q in rows]
    leak = sum(1 for q in rows if rows[q]["row"].get("local_leak"))
    metas = [x["meta"] for x in rows.values()]
    return {"cell": cell["name"], "n": len(rows), "n_valid": len(valid), "n_excluded": len(excluded), "excluded": sorted(excluded),
            "acc": _mean(acc), "acc_nonlocal": _mean([acc_nonlocal(rows[q]["score"], set_items.get(q) or rows[q]["item"]) for q in valid]),
            "speed": _mean([rows[q]["score"].get("speed") for q in valid]),
            "ms_median": _median([rows[q]["row"].get("ms") for q in valid]),
            "tool_calls_mean": _mean(calls), "remote_mean": _mean([rows[q]["score"].get("remote_total") for q in valid]),
            "cost_usd": round(sum(u for u in usd if u is not None), 4) if any(u is not None for u in usd) else None,
            "tokens": sum(t for t in toks if t is not None) if any(t is not None for t in toks) else None,
            "answer_calls": sum(int(m.get("answer_calls") or 0) for m in {id(m): m for m in metas}.values()) or None,
            "causes": causes, "local_leak_rows": leak}


def build_report(root: Path, name: str, cells: list, set_path: Path = SET, waves=None) -> dict:
    set_items = {q["id"]: q for q in json.loads(Path(set_path).read_text(encoding="utf-8"))["questions"]}
    data = collect(root, name, cells, waves)
    summ = [summarize(c, data[c["name"]], set_items) for c in cells]
    claude_on = [s for s, c in zip(summ, cells) if c["route"] == "claude.cli" and c["local"] == "on" and s["acc"] is not None]
    cmax = max(claude_on, key=lambda s: s["acc"]) if claude_on else None
    for s in summ:
        s["gap_to_claude_max"] = round(cmax["acc"] - s["acc"], 2) if (cmax and s["acc"] is not None) else None
    qids = [q for q in set_items if any(q in data[c["name"]] for c in cells)]
    per_q = []
    for q in qids:
        line = {"id": q, "question": set_items[q]["question"], "cells": {}}
        for c in cells:
            x = data[c["name"]].get(q)
            if not x:
                continue
            r, s = x["row"], x["score"]
            fails = [f"{k['id']}" for k in s.get("checks") or [] if k.get("score") is not None and k["score"] < 1]
            line["cells"][c["name"]] = {"acc": s.get("acc"), "speed": s.get("speed"), "ms": r.get("ms"), "cause": cause_of(r),
                                        "calls": len(r.get("calls") or []), "tools": tool_summary(r.get("calls")),
                                        "failed_checks": fails, "F": (s.get("parts") or {}).get("F"),
                                        "G": (s.get("parts") or {}).get("G"), "schema_rejects": r.get("schema_rejects"),
                                        "local_leak": r.get("local_leak")}
        on_claude = [line["cells"][c["name"]]["acc"] for c in cells if c["route"] == "claude.cli" and c["local"] == "on"
                     and c["name"] in line["cells"] and line["cells"][c["name"]]["acc"] is not None
                     and not line["cells"][c["name"]]["cause"].startswith("excluded")]
        line["claude_max"] = max(on_claude) if on_claude else None
        per_q.append(line)
    return {"name": name, "waves": list(waves) if waves else None, "cells": summ, "claude_max": ({"cell": cmax["cell"], "acc": cmax["acc"]} if cmax else None),
            "questions": per_q}


def _f(v, nd=1):
    return "-" if v is None else (f"{v:.{nd}f}" if isinstance(v, float) else str(v))


def report_md(rep: dict) -> str:
    out = [f"# 경로×로컬DB 행렬 `{rep['name']}`" + (f" (wave {rep['waves']})" if rep.get("waves") else ""), "",
           f"claude 최대 점수(claude 칸 중 로컬 DB on 의 최고 acc): {rep['claude_max']}", "",
           "| 칸 | n(유효/제외) | acc | acc_nonlocal | 격차 | speed | 시간 중앙값 ms | 도구 호출 평균 | 원격 평균 | 비용 USD | 토큰 | 답 호출 | 원인 | 로컬 누출 |",
           "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for s in rep["cells"]:
        causes = ", ".join(f"{k} {v}" for k, v in sorted(s["causes"].items()))
        out.append(f"| {s['cell']} | {s['n_valid']}/{s['n_excluded']} | {_f(s['acc'])} | {_f(s['acc_nonlocal'])} | "
                   f"{_f(s['gap_to_claude_max'])} | {_f(s['speed'])} | {_f(s['ms_median'])} | {_f(s['tool_calls_mean'])} | "
                   f"{_f(s['remote_mean'])} | {_f(s['cost_usd'], 4)} | {_f(s['tokens'])} | {_f(s['answer_calls'])} | {causes} | "
                   f"{s['local_leak_rows']} |")
    out += ["", "## 문항별", ""]
    for q in rep["questions"]:
        out.append(f"### {q['id']} {q['question']} (claude 최대 {_f(q['claude_max'])})")
        out.append("| 칸 | acc | ms | 원인 | 호출 | 실패 항목 | F | G | 도구 |")
        out.append("|---|---|---|---|---|---|---|---|---|")
        for cn, v in q["cells"].items():
            out.append(f"| {cn} | {_f(v['acc'])} | {_f(v['ms'])} | {v['cause']} | {v['calls']} | {', '.join(v['failed_checks'])} | "
                       f"{_f(v['F'], 2)} | {_f(v['G'], 2)} | {v['tools']} |")
        out.append("")
    return "\n".join(out) + "\n"


def main(argv=None, run=subprocess.run) -> int:
    ap = argparse.ArgumentParser(description="경로×로컬DB 행렬 실행·집계")
    ap.add_argument("cmd", choices=("run", "report"))
    ap.add_argument("--name", required=True, help="행렬 이름(tag 앞부분)")
    ap.add_argument("--eval-root", required=True, help="결과 루트(공유 이력을 쓰지 않도록 임시 폴더 권장)")
    ap.add_argument("--set", default=str(SET))
    ap.add_argument("--cells", default=",".join(DEFAULT_CELLS), help="쉼표 목록, 칸은 경로:모델|default:on|off")
    ap.add_argument("--wave", type=int, default=1)
    ap.add_argument("--max-calls-total", type=int, default=None, help="이번 run 의 답 호출 총 상한(칸마다 균등 분배, 재시도 포함)")
    ap.add_argument("--jobs", type=int, default=1, help="칸 안의 병렬도")
    ap.add_argument("--agy-adapter", default=None)
    ap.add_argument("--timeout", type=int, default=None)
    ap.add_argument("--waves", default=None, help="report: 합칠 wave 쉼표 목록(기본 전부). 출력 파일 이름에 -w<목록> 이 붙는다")
    a = ap.parse_args(argv)
    root = Path(a.eval_root).resolve()
    cells = [parse_cell(x) for x in a.cells.split(",") if x.strip()]
    if a.cmd == "run":
        root.mkdir(parents=True, exist_ok=True)
        done = run_cells(cells, name=a.name, wave=a.wave, root=root, set_path=Path(a.set), max_calls_total=a.max_calls_total,
                         jobs=a.jobs, agy_adapter=a.agy_adapter, timeout=a.timeout, run=run)
        print(json.dumps(done, ensure_ascii=False))
        return 0 if all(d["run_rc"] == 0 for d in done) else 1
    waves = [int(x) for x in a.waves.split(",")] if a.waves else None
    rep = build_report(root, a.name, cells, Path(a.set), waves)
    stem = f"{a.name}-matrix" + (f"-w{''.join(map(str, waves))}" if waves else "")
    (root / f"{stem}.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    (root / f"{stem}.md").write_text(report_md(rep), encoding="utf-8")
    print(f"보고: {root / (stem + '.md')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
