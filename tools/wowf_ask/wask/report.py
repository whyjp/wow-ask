"""질의 ID 하나로 보는 디버깅 리포트 (JSON / 읽기 쉬운 텍스트).

    python -X utf8 -m wask.report <ID>            # 한 화면 요약(개발 체크아웃은 tools/wowf_ask 폴더에서)
    python -X utf8 -m wask.report <ID> --full     # 구간·호출·로그 전부
    python -X utf8 -m wask.report <ID> --json     # JSON

ID 는 게임 답변창 아래와 대시보드에 보이는 질의 ID `<스레드 코드>-<일련번호>`(예: `K7R4XQ-003`, 대소문자 무시,
docs/11 28절)다. 비용 기록과 로그도 같은 ID 를 쓴다. 먼저 실행 중인 서비스(`/api/query/<ID>/report`, 진행 중 질의 포함)를 묻고,
응답이 없으면 `data/ask/queries.jsonl`(끝난 질의 최근 200건)과 `data/ask/costs.jsonl`을 직접 읽는다.

개인 정보: 화이트리스트 필드만 담는다. 정확한 좌표, 캐릭터 이름, 맥락 문장, 게임 호출 결과, 근거 문장은 넣지 않는다.
질문 원문은 레코드에 있으면(서비스 메모리 또는 queries.jsonl) 리포트에 보이고, 어떤 로그에도 새로 쓰지 않는다.
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import wask.qhistory as qhistory  # noqa: E402
import wask.wask_paths as wask_paths  # noqa: E402

REPO = wask_paths.DEV_REPO
SHORT_LOG = 8
SHORT_CALLS = 6


def _utc(t) -> str | None:
    if not isinstance(t, (int, float)):
        return None
    return datetime.fromtimestamp(t, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%SZ")


def cost_rows(path: Path | str | None, qid: str | None, t0=None, t1=None) -> list[dict]:
    """costs.jsonl 에서 이 질의 ID 의 줄. 접수 시각 앞뒤로 범위를 좁혀 같은 ID 를 다시 쓴 다른 질의(28.4)를 거른다."""
    if not path or not qid:
        return []
    try:
        raw = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    lo = (t0 - 5) if isinstance(t0, (int, float)) else None
    hi = (t1 + 900) if isinstance(t1, (int, float)) else ((t0 + 3600) if lo is not None else None)
    out = []
    for ln in raw:
        try:
            r = json.loads(ln)
        except ValueError:
            continue
        if not isinstance(r, dict) or r.get("qid") != qid:
            continue
        t = r.get("t")
        if lo is not None and isinstance(t, (int, float)) and not (lo <= t <= hi):
            continue
        out.append({k: r.get(k) for k in ("t", "tier", "cached", "ok", "cost_usd", "ms", "err")})
    return out


def _problems(rec: dict) -> dict:
    calls = [c for c in rec.get("calls") or [] if isinstance(c, dict)]
    runs = [r for r in rec.get("tier_runs") or [] if isinstance(r, dict)]
    rpc = rec.get("rpc") if isinstance(rec.get("rpc"), list) else []
    denied = sum(1 for x in rpc if isinstance(x, dict) and (x.get("denied") or str(x.get("status") or "").startswith("den")))
    g = rec.get("grounding") or {}
    return {"err": rec.get("err") or None, "failed_calls": sum(1 for c in calls if c.get("ok") is False),
            "unfinished_calls": sum(1 for c in calls if c.get("t1") is None and not c.get("pf")),
            "failed_tier_runs": sum(1 for r in runs if r.get("ok") is False),
            "stall_events": len(rec.get("stall_events") or []), "rpc_denied": denied,
            "contradicted": g.get("n_contradicted") if isinstance(g, dict) else None,
            "demoted": bool(rec.get("demoted")), "salvaged": bool(rec.get("salvaged")),
            "link_conflict": len(rec.get("link_conflict") or [])}


def build_report(rec: dict, costs: list | None = None, log: list | None = None,
                 service: dict | None = None, port: int | None = None) -> dict:
    """레코드(서비스 원본 또는 영구 기록) → 리포트. 화이트리스트로만 만든다(좌표·이름·맥락 문장 없음)."""
    qid = rec.get("qid")
    calls = [{k: c.get(k) for k in ("name", "tier", "t0", "t1", "ok", "pf", "bytes") if c.get(k) is not None}
             for c in rec.get("calls") or [] if isinstance(c, dict)]
    q_text = rec.get("question") if isinstance(rec.get("question"), str) else None
    rep = {
        "id": qid,
        "restored": bool(rec.get("restored")),
        "status": rec.get("status"), "intent": rec.get("intent"), "conf": rec.get("conf"),
        "cached": bool(rec.get("cached")), "err": rec.get("err") or None,
        "t_recv_utc": _utc(rec.get("t_recv")), "t_done_utc": _utc(rec.get("t_done")), "ms": rec.get("ms"),
        "question": {"has_text": bool(rec.get("has_text")),
                     "chars": len(q_text) if q_text else None,
                     "text": q_text or None,   # 레코드에 있을 때만(질문 필드가 없는 옛 기록은 None)
                     "turn": rec.get("turn"), "history_turns": rec.get("history_turns")},
        "context": {"race": rec.get("race"), "faction": rec.get("faction"), "class": rec.get("class"),
                    "level": rec.get("level"), "zone": rec.get("zone") or None},
        "plan": rec.get("plan"), "marks": rec.get("marks") or {}, "timing": rec.get("timing"),
        "stages": rec.get("stages") or [], "tier_runs": rec.get("tier_runs") or [],
        "ttfa_ms": rec.get("ttfa_ms"), "ttff_ms": rec.get("ttff_ms"),
        "tools": rec.get("tools") or {}, "calls": calls,
        "progress_log": [{k: x.get(k) for k in ("ms", "stage", "label") if k in x}
                         for x in rec.get("progress_log") or [] if isinstance(x, dict)],
        "lines": list(rec.get("lines") or []), "headline": rec.get("headline") or None,
        "answers": [{k: a.get(k) for k in ("n", "tier", "ms", "conf", "cost_usd")} | {"nlines": len(a.get("lines") or [])}
                    for a in rec.get("answers") or [] if isinstance(a, dict)],
        "grounding": qhistory.grounding_summary(rec.get("grounding")),
        "cost": {"usd": rec.get("cost_usd"), "rows": list(costs or [])},
        "cache": {"hit": bool(rec.get("cached")), "key_hash": rec.get("key_hash"),
                  "stale_rejected_service_total": (service or {}).get("stale_rejected")},
        "problems": _problems(rec),
        "rpc_calls": len(rec["rpc"]) if isinstance(rec.get("rpc"), list) else rec.get("rpc_n"),
        "log": list(log if log is not None else rec.get("log") or []),
        "repro": repro(rec, port),
    }
    return rep


def repro(rec: dict, port: int | None = None) -> list[str]:
    qid = rec.get("qid") or "<ID>"
    out = [f"python -X utf8 -m wask.report {qid} --full   # tools/wowf_ask 폴더에서",
           f"curl -s http://127.0.0.1:{port or '<대시보드 포트>'}/api/query/{qid}/report?format=md"]
    if rec.get("intent") == "ask":
        out.append('python -X utf8 tools/wowf_ask/bench/trace_latency.py --text "<질문>" --tag repro   '
                   '# 같은 질문 재실행(구독 사용량 듦)')
    elif rec.get("intent"):
        out.append(f"python -X utf8 -m wask.claude_runner --intent {rec['intent']} --race <종족> "
                   f"--faction <진영> --class <직업> --level {rec.get('level') or '<레벨>'} --show-cmd   # tools/wowf_ask 폴더에서")
    out.append("python -X utf8 -m wask serve --no-claude --fake-delay 3   # 가짜 러너로 흐름 재현(tools/wowf_ask 폴더에서)")
    return out


def _sec(v) -> str:
    return f"{v:.1f}s" if isinstance(v, (int, float)) else "-"


def _ms(v) -> str:
    return f"{v / 1000:.1f}s" if isinstance(v, (int, float)) else "-"


def render_md(rep: dict, full: bool = False) -> str:
    """사람이 읽는 텍스트. 기본은 한 화면(약 40줄), full 이면 구간·호출·로그 전부."""
    L = []
    ctx = rep["context"]
    q = rep["question"]
    head = f"# 질의 {rep['id']}  ({rep['status']}, {rep['intent'] or '-'}"
    head += ", 캐시 적중" if rep["cached"] else ""
    head += ", 재시작 전 기록" if rep["restored"] else ""
    L.append(head + ")")
    L.append(f"- 접수 {rep['t_recv_utc'] or '-'} / 완료 {rep['t_done_utc'] or '-'} / 전체 {_ms(rep['ms'])}")
    who = ", ".join(str(x) for x in (ctx["race"], ctx["faction"], ctx["class"]) if x)
    L.append(f"- 맥락: {who or '-'}, 레벨 {ctx['level'] if ctx['level'] is not None else '-'}, 지역 {ctx['zone'] or '-'}")
    if q["text"]:
        L.append(f"- 질문({q['chars']}자): {q['text'][:120]}")
    else:
        L.append(f"- 질문: {'있음(원문 없는 기록)' if q['has_text'] else '없음(버튼 질의)'}"
                 f"{', 대화 ' + str(q['turn']) + '턴째' if q['turn'] else ''}")
    plan = rep["plan"] or {}
    if plan:
        L.append("- 분류(plan): " + ", ".join(f"{k}={v}" for k, v in list(plan.items())[:6]))
    pr = rep["problems"]
    flags = [f"{k}={v}" for k, v in pr.items() if v not in (None, 0, False)]
    L.append(f"- 결과: conf {rep['conf'] or '-'}, 오류 {rep['err'] or '없음'}"
             f"{'; 문제: ' + ', '.join(flags) if flags else ''}")
    cost = rep["cost"]
    L.append(f"- 비용: ${cost['usd'] if cost['usd'] is not None else '-'} (기록 {len(cost['rows'])}줄)"
             f", 캐시 키 {rep['cache']['key_hash'] or '-'}"
             + (f", 서비스 전체 stale_rejected {rep['cache']['stale_rejected_service_total']}"
                if rep['cache']['stale_rejected_service_total'] is not None else ""))
    g = rep["grounding"]
    if g:
        L.append(f"- 근거 검증: 비율 {g.get('ratio')}, 주장 {g.get('n_claims')} (지지 {g.get('n_supported')}, "
                 f"미지지 {g.get('n_unsupported')}, 모순 {g.get('n_contradicted')}), {g.get('ms')}ms")
    L.append("")
    L.append("## 구간")
    marks = rep["marks"]
    if marks:
        L.append("- marks: " + ", ".join(f"{k} {_sec(v)}" for k, v in marks.items()))
    for r in rep["tier_runs"]:
        L.append(f"- {r.get('tier')}: {_sec(r.get('t0'))} → {_sec(r.get('t1'))} ({_ms(r.get('ms'))}, ok={r.get('ok')})")
    if rep["timing"]:
        L.append("- timing: " + ", ".join(f"{k}={v}" for k, v in list(rep["timing"].items())[:8]))
    calls = rep["calls"]
    if calls:
        L.append(f"- 도구 호출 {len(calls)}건: " + ", ".join(f"{k} {v}" for k, v in rep["tools"].items()))
        for c in (calls if full else calls[:SHORT_CALLS]):
            L.append(f"  - {c.get('name')} [{c.get('tier')}] {_sec(c.get('t0'))}→{_sec(c.get('t1'))} ok={c.get('ok')}")
        if not full and len(calls) > SHORT_CALLS:
            L.append(f"  - … {len(calls) - SHORT_CALLS}건 더 (--full)")
    if full and rep["progress_log"]:
        L.append("- 진행 로그:")
        for x in rep["progress_log"]:
            L.append(f"  - {_ms(x.get('ms'))} {x.get('stage') or ''} {x.get('label') or ''}")
    L.append("")
    L.append(f"## 최종 줄 ({len(rep['lines'])}줄)")
    for ln in (rep["lines"] if full else rep["lines"][:4]):
        L.append(f"> {ln[:200]}")
    if not full and len(rep["lines"]) > 4:
        L.append(f"> … {len(rep['lines']) - 4}줄 더 (--full)")
    L.append("")
    log = rep["log"]
    L.append(f"## 서비스 로그 ({len(log)}줄)")
    for x in (log if full else log[-SHORT_LOG:]):
        L.append(f"- {_utc(x.get('t')) or ''} [{x.get('level')}] {x.get('msg')}")
    if full and rep["cost"]["rows"]:
        L.append("")
        L.append("## 비용 기록")
        for r in rep["cost"]["rows"]:
            L.append(f"- {_utc(r.get('t'))} tier={r.get('tier')} cached={r.get('cached')} ok={r.get('ok')} "
                     f"${r.get('cost_usd')} {r.get('ms')}ms err={r.get('err')}")
    L.append("")
    L.append("## 재현")
    for c in rep["repro"]:
        L.append(f"    {c}")
    return "\n".join(L) + "\n"


# ---------------------------------------------------------------- 오프라인 조회 (서비스가 꺼져 있을 때)
def offline_report(key: str, repo: Path = REPO) -> dict | None:
    paths = wask_paths.Paths.dev(repo)
    rf = qhistory.RecordFile(paths.queries)
    recs = rf.load()
    hit = qhistory.resolve(recs, key)
    if hit is None:
        return None
    rec = dict(hit, restored=True)
    costs = cost_rows(paths.costs, rec.get("qid"), rec.get("t_recv"), rec.get("t_done"))
    return build_report(rec, costs, None)


def fetch_report(key: str, port: int, timeout: float = 3.0):
    """실행 중인 서비스에 묻는다. (리포트|None, 서비스가 응답했는지)."""
    from urllib.parse import quote
    url = f"http://127.0.0.1:{port}/api/query/{quote(key, safe='')}/report"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8")), True
    except urllib.error.HTTPError as e:
        return None, e.code == 404
    except (OSError, ValueError):
        return None, False


def running_port(variant: str, repo: str | Path) -> int | None:
    """지금 떠 있는 서비스의 대시보드 포트(상태 파일 service.json). 서비스가 없거나 대시보드가 꺼져 있으면 None."""
    import wask.service_info as service_info
    paths = wask_paths.Paths.from_options(repo=repo, resource_dir=wask_paths.packaged_resource_dir(), variant=variant)
    info = service_info.read(paths)
    return (info or {}).get("port") or None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="질의 ID 디버깅 리포트")
    ap.add_argument("id", help="대시보드·게임에 보이는 질의 ID (예: K7R4XQ-003)")
    ap.add_argument("--full", action="store_true", help="구간·호출·로그 전부")
    ap.add_argument("--json", action="store_true", help="JSON 출력")
    ap.add_argument("--variant", choices=sorted(wask_paths.VARIANTS), default=None,
                    help="묻을 서비스의 변형(기본: 환경 변수 WASK_VARIANT, 없으면 설치 환경은 prod=WowAskService, 개발 체크아웃은 dev=WowAskService-dev)")
    ap.add_argument("--port", type=int, default=None, help="서비스 대시보드 포트(기본: 서비스 상태 파일 service.json 에서 읽는다. 포트는 실행마다 바뀐다)")
    ap.add_argument("--offline", action="store_true", help="서비스에 묻지 않고 data/ask 파일만 읽기")
    ap.add_argument("--repo", default=str(REPO))
    a = ap.parse_args(argv)
    if not qhistory.valid_id(a.id):
        print("질의 ID 형식이 아닙니다 (<대문자·숫자 6~7자>-<3자리 이상 번호>, 예: K7R4XQ-003)", file=sys.stderr)
        return 2
    layout = "installed" if wask_paths.packaged_resource_dir() is not None else "dev"
    try:
        variant = wask_paths.resolve_variant(a.variant, layout)
    except ValueError as ex:
        print(str(ex), file=sys.stderr)
        return 2
    port = a.port if a.port is not None else running_port(variant, a.repo)
    rep, live = (None, False) if a.offline or not port else fetch_report(a.id, port)
    src = "서비스" if rep else None
    if rep is None:
        rep = offline_report(a.id, Path(a.repo))
        src = "data/ask/queries.jsonl" if rep else None
    if rep is None:
        print(f"찾을 수 없음: {a.id} (서비스 {'응답함' if live else '응답 없음'}, 기록 파일에도 없음)", file=sys.stderr)
        return 1
    out = json.dumps(rep, ensure_ascii=False, indent=1) + "\n" if a.json else render_md(rep, a.full) + f"(출처: {src})\n"
    sys.stdout.buffer.write(out.encode("utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
