"""역량 질문 러너: 문항을 실제 깊은 답 파이프라인(`claude_runner.ask(tier="deep")` + MCP)에 돌려 결과를 남긴다.

    python -X utf8 tools/wowf_ask/bench/eval_run.py --tag base-01 --split dev --jobs 2 --budget-usd 1.0 --note "기준선"
    python -X utf8 tools/wowf_ask/bench/eval_run.py --dry-run                 # 비용·시간 추정만(claude 0회)

- 서비스를 거치지 않고 러너를 직접 부른다(eval_grounding.py 와 같은 방식). 그래서 service.py 의 salvage, 근거 기반 conf 강등,
  autolink 는 점수에 들어가지 않는다.
- 상태는 eval_state 가 문항·반복마다 만드는 임시 프로필로 넣는다. 캐시는 쓰지 않는다(러너 직접 호출이라 캐시 계층이 없다).
- 결과: <평가 루트>/<tag>/results.json (도구 결과 본문 포함, 커밋하지 않는다). 채점은 eval_score.py.
- 경로와 로컬 DB(경로×로컬DB 행렬, eval_matrix.py): `--route claude.cli|codex.cli|gemini.agy`(기본 claude.cli),
  `--local-db on|off`(기본 on). 기본 조합(claude.cli, on)은 이전과 같은 호출(`claude_runner.ask`, 실행기 주입 없음)이다.
  다른 경로는 서비스와 같은 실행기(`ConnectRuntime.build_executor`)를 `claude_runner.ask(executor=…)` 에 주입하고 모델을 주지 않으면
  제공자 기본 모델로 돈다. off 는 서비스가 데이터 팩 없이 뜰 때처럼 wowlocal 을 붙이지 않는다(`local_mcp=None`: 로컬 도구·로컬 안내 문구·
  사전 조회가 빠진다). 상태 자리표시 채우기와 근거 검증 어휘는 두 상태 모두 같은 DB 로 한다(짝 비교).
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import datetime as dt
import json
import re
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path

BENCH = Path(__file__).resolve().parent
ASK = BENCH.parent
for _p in (str(ASK), str(BENCH)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import eval_common as C  # noqa: E402
import eval_state as S  # noqa: E402

BODY_CAP = 12_000            # 결과에 남기는 도구 본문 상한(gate 검사와 근거 재채점에 충분)
JOBS_MAX = 3
DEFAULT_COST_USD = 0.03      # 이력이 없을 때 추정용(문항당 답 비용)
DEFAULT_MS = 45_000
DEFAULT_JUDGE_USD = 0.02


def service_hard_cap() -> int:
    """service.py 의 HARD_CAP(깊은 답 하드 상한). 서비스를 import 하지 않고 소스에서 읽는다."""
    try:
        m = re.search(r"^HARD_CAP\s*=\s*(\d+)", (ASK / "wask" / "service.py").read_text(encoding="utf-8"), re.M)
        return int(m.group(1)) if m else 180
    except OSError:
        return 180


class StreamTap:
    """stream-json 원문에서 최종 result 의 usage(캐시 토큰)와 구조화 출력(StructuredOutput) 거부 횟수를 줍는 진단용 도구.
    popen 을 감싸 쓴다. 평가 실행(default_ask)은 쓰지 않고 러너 결과(timing.usage, timing.schema_rejects)를 읽는다."""

    def __init__(self):
        self.usage = None
        self.schema_rejects = 0
        self._so_ids: set = set()

    def feed(self, line: str) -> None:
        if '"result"' not in line and "StructuredOutput" not in line and '"tool_result"' not in line:
            return
        try:
            ev = json.loads(line)
        except ValueError:
            return
        t = ev.get("type")
        if t == "result" and isinstance(ev.get("usage"), dict):
            self.usage = {k: ev["usage"].get(k) for k in ("input_tokens", "cache_creation_input_tokens",
                                                          "cache_read_input_tokens", "output_tokens")}
        elif t in ("assistant", "user"):
            for c in (ev.get("message") or {}).get("content") or []:
                if not isinstance(c, dict):
                    continue
                if c.get("type") == "tool_use" and c.get("name") == "StructuredOutput":
                    self._so_ids.add(c.get("id"))
                elif c.get("type") == "tool_result" and c.get("tool_use_id") in self._so_ids and c.get("is_error"):
                    self.schema_rejects += 1

    def popen(self, real=subprocess.Popen):
        tap = self

        class _Proc:
            def __init__(self, *a, **kw):
                self._p = real(*a, **kw)

                def lines():
                    for ln in self._p.stdout:
                        tap.feed(ln)
                        yield ln
                self.stdout = lines()

            def __getattr__(self, name):
                return getattr(self._p, name)
        return _Proc


USAGE_KEYS = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")


def default_ask(q, *, on_event, local_mcp, wiki_mcp, state_mcp, model, timeout):
    """깊은 답 파이프라인을 한 번 돈다. 토큰 사용량과 스키마 거부 수는 러너 결과(timing)에서 읽는다(원시 형식을 보지 않는다)."""
    import wask.claude_runner as cr
    r = cr.ask(q, model=model, timeout=timeout, on_event=on_event, local_mcp=local_mcp, wiki_mcp=wiki_mcp,
               state_mcp=state_mcp, tier="deep")
    if isinstance(r, dict):
        t = r.get("timing") if isinstance(r.get("timing"), dict) else {}
        if isinstance(t.get("usage"), dict):
            r.setdefault("usage", {k: t["usage"].get(k) for k in USAGE_KEYS})
        if isinstance(t.get("schema_rejects"), int):
            r.setdefault("schema_rejects", t["schema_rejects"])
    return r


ROUTE_CLAUDE = "claude.cli"
ROUTES = (ROUTE_CLAUDE, "codex.cli", "gemini.agy")
LOCAL_STATES = ("on", "off")
LOCAL_SERVER = "wowlocal"
_LOCAL_REF = re.compile(r"\blocal_[a-z_]+")


def _with_usage(r):
    if isinstance(r, dict):
        t = r.get("timing") if isinstance(r.get("timing"), dict) else {}
        if isinstance(t.get("usage"), dict):
            r.setdefault("usage", {k: t["usage"].get(k) for k in USAGE_KEYS})
        if isinstance(t.get("schema_rejects"), int):
            r.setdefault("schema_rejects", t["schema_rejects"])
    return r


def load_agy_adapter(path) -> str:
    """agy 실행기 모듈(`wask.executors.agy_cli`)만 다른 체크아웃의 파일로 바꿔 쓴다(다른 브랜치의 어댑터 수정을 병합 전에 재는 용도).
    패키지 전체를 바꾸지 않는다: 연결 계층·하네스는 이 체크아웃 것 그대로다. 파일의 sha256 앞 12자를 돌려준다."""
    import hashlib
    import importlib.util
    p = Path(path)
    spec = importlib.util.spec_from_file_location("wask.executors.agy_cli", p)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["wask.executors.agy_cli"] = mod
    spec.loader.exec_module(mod)
    import wask.executors as _ex
    _ex.agy_cli = mod
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12]


def _unblock(ex) -> None:
    """평가에서는 한 문항의 격리 위반이 다음 문항을 막지 않게 한다(서비스는 위반 뒤 경로를 막는다). 위반 자체는 그 문항의 error 로 남는다."""
    for name in ("is_blocked", "blocked", "on_outcome", "on_violation"):
        if hasattr(ex, name):
            setattr(ex, name, None)


class ExecutorAsk:
    """claude.cli 가 아닌 경로의 ask_fn: 서비스의 `ConnectRuntime._executor_ask` 와 같이 실행기를 만들어 `claude_runner.ask(executor=…)` 로 부른다.
    런타임은 한 번 만들어 둔다(쓰기는 data_dir 로 준 임시 폴더로만 간다). rt_factory·runner 는 시험 주입용."""

    def __init__(self, route_id: str, *, rt_factory=None, runner=None):
        self.route_id = route_id
        self._rt_factory = rt_factory or self._default_rt
        self._runner = runner
        self._rt = None
        self._lock = threading.Lock()

    @staticmethod
    def _default_rt():
        import tempfile
        import wask.service as sv
        import wask.wask_paths as wp
        from wask.connect.runtime import ConnectRuntime
        p = wp.Paths.dev(C.main_repo(), tempfile.mkdtemp(prefix="wowf_eval_rt_"))
        return ConnectRuntime(None, p, cache_route=sv.cache_route, src_dir=p.code_dir)

    def runtime(self):
        with self._lock:
            if self._rt is None:
                self._rt = self._rt_factory()
            return self._rt

    def __call__(self, q, *, on_event, local_mcp, wiki_mcp, state_mcp, model, timeout):
        from wask.connect import routes
        cr = self._runner
        if cr is None:
            import wask.claude_runner as cr
        ex = self.runtime().build_executor(routes.get(self.route_id), model)
        if ex is None:
            return {"ok": False, "error": "unsupported_capability"}
        _unblock(ex)
        return _with_usage(cr.ask(q, model=model, timeout=timeout, on_event=on_event, local_mcp=local_mcp, wiki_mcp=wiki_mcp,
                                  state_mcp=state_mcp, tier="deep", executor=ex))


def local_check(local_cfg: dict | None, wiki_cfg: dict | None, runner=None) -> dict:
    """로컬 DB on/off 가 실제 요청에서 다른지: 같은 질문 자리로 깊은 답 요청을 두 번 만들어(로컬 MCP 있음/없음) 허용 도구, 붙는 서버,
    시스템 프롬프트를 비교한다. `differs` 가 거짓이면 off 측정이 on 과 같은 조건이라 의미가 없다."""
    cr = runner
    if cr is None:
        import wask.claude_runner as cr
    on = cr.build_request("x", local_mcp=local_cfg or {"command": "x", "args": []}, wiki_mcp=wiki_cfg, tier="deep")
    off = cr.build_request("x", local_mcp=None, wiki_mcp=wiki_cfg, tier="deep")
    t_on, t_off = set(on.tools), set(off.tools)
    s_on, s_off = [m.name for m in on.mcp_servers], [m.name for m in off.mcp_servers]
    out = {"tools_only_on": sorted(t_on - t_off), "tools_only_off": sorted(t_off - t_on),
           "servers_on": s_on, "servers_off": s_off, "system_chars_on": len(on.system), "system_chars_off": len(off.system),
           "system_same": on.system == off.system,
           "off_system_local_refs": sorted(set(_LOCAL_REF.findall(off.system)))}
    out["differs"] = bool(out["tools_only_on"]) and LOCAL_SERVER in s_on and LOCAL_SERVER not in s_off and not out["system_same"]
    return out


def is_local_call(name: str) -> bool:
    n = str(name or "")
    return n.startswith("prefetch.") or n.startswith(f"mcp__{LOCAL_SERVER}__")


def _ev_brief(e: dict) -> dict:
    out = {"name": str(e.get("name") or ""), "ok": bool(e.get("ok")), "ms": e.get("ms")}
    if e.get("input") is not None:
        out["input"] = str(e.get("input"))[:240]
    body = e.get("body")
    if isinstance(body, str):
        out["body"] = body[:BODY_CAP]
        if len(body) > BODY_CAP:
            out["body_truncated"] = True
    return out


RETRY_INFRA = 2
RETRY_SLEEP_S = 7.0
_RETRY_LOCK = threading.Lock()   # 인프라 오류 재시도는 한 번에 하나씩(같이 멈추기 쉬운 부하에서 직렬로)


def run_question(item: dict, rep: int, *, ask_fn, db: Path, wiki_dir: Path | None, model: str, timeout: int,
                 res: S.Resolver | None = None, lex=None, retry_infra: int = RETRY_INFRA,
                 retry_sleep: float = RETRY_SLEEP_S, budget: "Budget | None" = None, log=None, local: bool = True) -> dict:
    """문항 하나 × 반복 하나. 인프라 오류(eval_common.is_infra_error)면 쉬었다가 직렬로 다시 돌린다.
    결과의 cost_usd 는 모든 시도의 합, infra_retries 는 재시도 횟수, 끝까지 인프라 오류면 infra_error=True."""
    kw = dict(ask_fn=ask_fn, db=db, wiki_dir=wiki_dir, model=model, timeout=timeout, res=res, lex=lex)
    if not local:
        kw["local"] = False
    if budget is not None:
        budget.note_call()
    row = _attempt(item, rep, **kw)
    costs = [row.get("cost_usd")]
    unknown = bool(row.get("cost_unknown"))
    tries = 0
    while C.is_infra_error(row) and tries < max(0, retry_infra):
        if budget is not None and not budget.allow():
            break
        tries += 1
        if log:
            log(f"  인프라 오류 재시도 {item['id']}#{rep} ({tries}/{retry_infra}, {retry_sleep:.0f}초 뒤, 직렬)")
        with _RETRY_LOCK:
            time.sleep(max(0.0, retry_sleep))
            if budget is not None:
                budget.note_call()
            row = _attempt(item, rep, **kw)
        costs.append(row.get("cost_usd"))
        unknown = unknown or bool(row.get("cost_unknown"))
    paid = [c for c in costs if c is not None]
    row["cost_usd"] = round(sum(paid), 6) if paid else None
    row["cost_unknown"] = unknown     # 비용을 모르는 시도가 있었다: cost_usd 는 아는 시도만의 합(하한)
    row["infra_retries"] = tries
    row["infra_error"] = C.is_infra_error(row)
    return row


def _attempt(item: dict, rep: int, *, ask_fn, db: Path, wiki_dir: Path | None, model: str, timeout: int,
             res: S.Resolver | None = None, lex=None, local: bool = True) -> dict:
    """한 번 실행. 예외는 행의 error 로 남기고 계속한다. local=False 면 wowlocal 을 붙이지 않는다(데이터 팩 없는 서비스와 같은 요청)."""
    row = {"key": item.get("key") or item["id"], "id": item["id"], "rep": rep, "split": item["split"], "category": item["category"],
           "difficulty": item["difficulty"]}
    try:
        built = S.build(item, rep=rep, db=db, wiki_dir=wiki_dir, res=res)
    except S.StateError as e:
        row.update(ok=False, skipped=True, error=f"state:{e}")
        return row
    except Exception as e:  # DB 없음 등
        row.update(ok=False, skipped=True, error=f"state:{type(e).__name__}: {e}"[:200])
        return row
    row["state"] = built.resolved
    row["state_verify"] = built.verify
    row["mcp"] = {"wowfstate": built.state_mcp is not None, "wowlocal": bool(local), "wowwiki": built.wiki_mcp is not None}
    marks, uses = [], []
    t0 = time.monotonic()

    def on_event(ev):
        if not isinstance(ev, dict):
            return
        if ev.get("type") == "mark":
            marks.append({"name": ev.get("name"), "ms": int((time.monotonic() - t0) * 1000)})
        elif ev.get("type") == "tool_use":
            uses.append(str(ev.get("name") or ""))
    try:
        r = ask_fn(built.q, on_event=on_event, local_mcp=built.local_mcp if local else None, wiki_mcp=built.wiki_mcp,
                   state_mcp=built.state_mcp, model=model, timeout=timeout)
    except Exception as e:
        r = {"ok": False, "error": f"{type(e).__name__}: {e}"[:200]}
    finally:
        built.cleanup()
    ms = int((time.monotonic() - t0) * 1000)
    meta = r.get("meta") or {}
    tevs = [_ev_brief(e) for e in r.get("tool_events") or [] if isinstance(e, dict)]
    calls = [e["name"] for e in tevs]
    for name, n in (r.get("tool_counts") or {}).items():   # 결과 없이 끝난 호출(멈춤 등)도 이름은 남긴다
        have = sum(1 for c in calls if c == name)
        calls += [name] * max(0, int(n) - have)
    rep_ = r.get("report") or {}
    row.update(ok=bool(r.get("ok")), error=r.get("error"), lines=list(r.get("lines") or []), conf=r.get("conf"),
               conf_demoted=bool(r.get("conf_demoted")), src=r.get("src"),
               sources=[{"title": s.get("title"), "url": s.get("url")} for s in r.get("sources") or [] if isinstance(s, dict)],
               caveats=list(rep_.get("caveats") or []) if isinstance(rep_, dict) else [],
               report=rep_ if isinstance(rep_, dict) else {},
               calls=calls, tool_counts=r.get("tool_counts") or {}, tool_uses=uses, marks=marks,
               timing=r.get("timing"), ms=ms, cost_usd=meta.get("total_cost_usd"), turns=meta.get("num_turns"),
               cost_unknown=bool(meta.get("cost_unknown")), cost_estimated=bool(meta.get("cost_estimated")),
               local_only=r.get("local_only"), plan=r.get("plan"), stalled=r.get("stalled"),
               usage=r.get("usage") or (r.get("meta") or {}).get("usage"),
               schema_rejects=r.get("schema_rejects") if isinstance(r.get("schema_rejects"), int) else None,
               prefetch=r.get("prefetch"),
               entities={k: {a: b for a, b in v.items() if a in ("k", "id", "n", "ko", "lv", "map", "x", "y")}
                         for k, v in (r.get("entities") or {}).items() if isinstance(v, dict)},
               tool_events=tevs)
    # 근거 검증과 gate 검사는 자르기 전의 전체 도구 본문으로 한다(긴 결과의 뒷부분 근거를 놓치지 않게)
    full = [e for e in r.get("tool_events") or [] if isinstance(e, dict)]
    row["grounding"] = grade_row(row, built.q, lex, full) if (row["ok"] and lex is not None) else None
    import eval_score
    row["blocked_quests"] = {str(k): v for k, v in eval_score.blocked_quests(full).items()}
    if not local:      # off 점검: 로컬 도구·사전 조회가 하나라도 나오면 off 가 아니다
        row["local_leak"] = sorted({c for c in calls if is_local_call(c)} | ({"prefetch"} if r.get("prefetch") else set()))
    return row


def grade_row(row: dict, q: dict, lex, events: list | None = None) -> dict | None:
    import wask.grounding as gr
    evs = events if events is not None else row.get("tool_events") or []
    try:
        g = gr.grade(row.get("lines") or [], [dict(e, type="tool_result") for e in evs],
                     lex, {k: q.get(k) for k in ("race", "faction", "class", "level", "meta")}, question=q.get("text"))
    except Exception as e:
        return {"error": f"{type(e).__name__}"}
    s = g["summary"]
    return {k: s.get(k) for k in ("ratio", "claim_ratio", "n_claims", "n_supported", "n_unsupported", "n_contradicted",
                                  "n_checkable", "n_sent_supported", "n_sent_unsupported", "n_sent_contradicted")}


class Budget:
    """답 비용 상한(cap, USD)과 답 호출 수 상한(max_calls, 재시도 포함). 비용을 USD 로 내지 않는 경로(codex, agy)는 호출 수로 막는다."""

    def __init__(self, cap: float | None, max_calls: int | None = None):
        self.cap, self.spent, self.lock, self.stopped = cap, 0.0, threading.Lock(), False
        self.max_calls, self.calls = max_calls, 0

    def allow(self) -> bool:
        with self.lock:
            if self.cap is not None and self.spent >= self.cap:
                self.stopped = True
            if self.max_calls is not None and self.calls >= self.max_calls:
                self.stopped = True
            return not self.stopped

    def note_call(self) -> None:
        with self.lock:
            self.calls += 1

    def add(self, usd) -> None:
        with self.lock:
            self.spent += float(usd or 0)


def run_all(items: list, *, repeat: int, jobs: int, ask_fn, db: Path, wiki_dir: Path | None, model: str,
            timeout: int, budget: Budget, lex=None, log=print, retry_infra: int = RETRY_INFRA,
            retry_sleep: float = RETRY_SLEEP_S, local: bool = True) -> list:
    res = S.Resolver(db)
    work = [(it, k) for k in range(repeat) for it in items]
    rows, done = [], [0]
    lock = threading.Lock()

    def job(pair):
        it, k = pair
        if not budget.allow():
            return {"key": it.get("key") or it["id"], "id": it["id"], "rep": k, "split": it["split"], "category": it["category"],
                    "difficulty": it["difficulty"], "ok": False, "skipped": True, "error": "budget"}
        r = run_question(it, k, ask_fn=ask_fn, db=db, wiki_dir=wiki_dir, model=model, timeout=timeout, res=res, lex=lex,
                         retry_infra=retry_infra, retry_sleep=retry_sleep, budget=budget, log=log, local=local)
        budget.add(r.get("cost_usd"))
        with lock:
            done[0] += 1
            log(f"[{done[0]}/{len(work)}] {r['id']}#{k} ok={r.get('ok')} {(r.get('ms') or 0) / 1000:.1f}s "
                f"${r.get('cost_usd') or 0:.4f} 누적 ${budget.spent:.4f} {r.get('error') or ''}"
                + (f" 재시도 {r['infra_retries']}" if r.get("infra_retries") else "")
                + (" [인프라 오류: 채점 제외]" if r.get("infra_error") else ""))
        return r
    with cf.ThreadPoolExecutor(max_workers=max(1, min(JOBS_MAX, jobs))) as ex:
        rows = list(ex.map(job, work))
    return rows


LOAD_WARN_CLAUDE = 6
LOAD_WARN_CPU = 85


def load_probe(run=subprocess.run) -> dict:
    """실행 전 부하: 떠 있는 claude 프로세스 수와 CPU 사용률(Windows: tasklist, PowerShell). 실패하면 None."""
    out: dict = {"claude_procs": None, "cpu_pct": None}
    try:
        cp = run(["tasklist", "/FI", "IMAGENAME eq claude.exe", "/FO", "CSV", "/NH"], capture_output=True, text=True,
                 timeout=15)
        out["claude_procs"] = sum(1 for ln in (cp.stdout or "").splitlines() if ln.lower().startswith('"claude.exe"'))
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        cp = run(["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_Processor | Measure-Object "
                  "-Property LoadPercentage -Average).Average"], capture_output=True, text=True, timeout=20)
        v = (cp.stdout or "").strip()
        out["cpu_pct"] = round(float(v)) if v else None
    except (OSError, subprocess.SubprocessError, ValueError):
        pass
    n, cpu = out["claude_procs"], out["cpu_pct"]
    out["warn"] = bool((n is not None and n >= LOAD_WARN_CLAUDE) or (cpu is not None and cpu >= LOAD_WARN_CPU))
    return out


def load_line(ld: dict) -> str:
    s = f"부하: claude 프로세스 {ld.get('claude_procs', '?')}개, CPU {ld.get('cpu_pct', '?')}%"
    if ld.get("warn"):
        s += (f" — 경고: 부하가 높다(claude {LOAD_WARN_CLAUDE}개 이상 또는 CPU {LOAD_WARN_CPU}% 이상). "
              "CLI 기동이 늦어 인프라 오류(모델 단계 멈춤)가 늘 수 있다. 실행은 계속한다")
    return s


def history_medians(root: Path) -> dict:
    """지난 실행 결과(results.json)의 문항당 비용·시간 중앙값. 추정용."""
    costs, mss, judge = [], [], []
    for p in sorted(root.glob("*/scores.json"))[-10:]:
        try:
            judge += [float(r.get("judge_cost_ref") or r["judge_cost_usd"]) for r in json.loads(p.read_text(encoding="utf-8")).get("rows") or []
                      if r.get("judge_cost_ref") or r.get("judge_cost_usd")]
        except (OSError, ValueError):
            continue
    for p in sorted(root.glob("*/results.json"))[-10:]:
        try:
            doc = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for r in doc.get("rows") or []:
            if r.get("ok") and r.get("cost_usd") is not None:
                costs.append(float(r["cost_usd"]))
                mss.append(int(r.get("ms") or 0))
    return {"n": len(costs), "cost": statistics.median(costs) if costs else None, "ms": statistics.median(mss) if mss else None,
            "judge": statistics.median(judge) if judge else None}


def estimate(n_runs: int, jobs: int, med: dict) -> dict:
    judge_usd = med.get("judge") if med.get("judge") is not None else DEFAULT_JUDGE_USD
    cost = med.get("cost") if med.get("cost") is not None else DEFAULT_COST_USD
    ms = med.get("ms") if med.get("ms") is not None else DEFAULT_MS
    waves = -(-n_runs // max(1, min(JOBS_MAX, jobs)))
    return {"runs": n_runs, "answer_usd": round(n_runs * cost, 3), "judge_usd": round(n_runs * judge_usd, 3),
            "total_usd": round(n_runs * (cost + judge_usd), 3), "wall_min": round(waves * ms / 60000, 1),
            "per_q_usd": cost, "per_q_s": round(ms / 1000, 1), "basis": f"이력 {med['n']}건 중앙값" if med.get("n") else "기본값"}


def _dev_paths():
    import wask.wask_paths as wp
    return wp.Paths.dev(C.main_repo())


def main(argv=None, ask_fn=None) -> int:
    ap = argparse.ArgumentParser(description="역량 질문 평가 러너(실제 claude -p)")
    ap.add_argument("--set", default=None, help="문항 세트 JSON(기본 bench/eval_capability.json, 없으면 샘플)")
    ap.add_argument("--ids", default=None, help="문항 id 쉼표 목록")
    ap.add_argument("--category", default=None, help="범주 쉼표 목록(other:* 는 'other' 로도 고른다)")
    ap.add_argument("--split", choices=("dev", "holdout", "all"), default="all")
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--budget-usd", type=float, default=None, help="답 비용 누적 상한. 넘으면 남은 문항을 건너뛴다")
    ap.add_argument("--tag", default=None, help="실행 이름(기본 UTC 시각)")
    ap.add_argument("--note", default="", help="이번 변경 한 줄(이력에 남는다)")
    ap.add_argument("--jobs", type=int, default=2, help=f"병렬도(상한 {JOBS_MAX})")
    ap.add_argument("--model", default=None, help="답 모델(기본 claude_runner.MODEL)")
    ap.add_argument("--timeout", type=int, default=None, help="하드 상한 초(기본 service.HARD_CAP)")
    ap.add_argument("--db", default=None, help="local.sqlite(읽기 전용, 기본 본 저장소 data/db)")
    ap.add_argument("--wiki-dir", default=None, help="위키 폴더(기본 <repo>/wiki)")
    ap.add_argument("--eval-root", default=None, help="결과 루트(기본 WOWF_EVAL_ROOT 또는 본 저장소 data/ask/eval)")
    ap.add_argument("--force", action="store_true", help="같은 tag 결과를 덮어쓴다")
    ap.add_argument("--dry-run", action="store_true", help="claude 를 부르지 않고 상태 준비와 비용·시간만 추정")
    ap.add_argument("--no-prefetch", action="store_true", help="사전 병렬 조회 끔(비교 실험용)")
    ap.add_argument("--score", action="store_true", help="끝나면 eval_score 로 채점하고 이력에 넣는다")
    ap.add_argument("--retry-infra", type=int, default=RETRY_INFRA,
                    help=f"인프라 오류(첫 출력 전 모델 단계 멈춤) 재시도 횟수(기본 {RETRY_INFRA}, 직렬로 {RETRY_SLEEP_S:.0f}초 쉬고)")
    ap.add_argument("--no-load-probe", action="store_true", help="실행 전 부하 확인을 건너뛴다")
    ap.add_argument("--route", choices=ROUTES, default=ROUTE_CLAUDE,
                    help="답 경로(기본 claude.cli). 다른 경로는 --model 을 주지 않으면 제공자 기본 모델")
    ap.add_argument("--local-db", choices=LOCAL_STATES, default="on",
                    help="로컬 DB 도구(wowlocal) on|off. off 는 데이터 팩 없는 서비스와 같은 요청(로컬 도구·안내·사전 조회 없음)")
    ap.add_argument("--max-calls", type=int, default=None, help="답 호출 수 상한(인프라 재시도 포함). 넘으면 남은 문항을 budget 으로 건너뛴다")
    ap.add_argument("--agy-adapter", default=None,
                    help="gemini.agy 실행기 파일(wask/executors/agy_cli.py)을 다른 체크아웃 것으로 바꿔 쓴다(병합 전 수정 측정)")
    a = ap.parse_args(argv)
    local = a.local_db == "on"
    default_cfg = a.route == ROUTE_CLAUDE and local
    agy_sha = load_agy_adapter(a.agy_adapter) if (a.agy_adapter and a.route == "gemini.agy") else None
    root = C.eval_root(a.eval_root)
    st = C.load_set(a.set)
    items = C.select(st["questions"], a.ids, a.category, a.split)
    if not items:
        print("고른 문항이 없다")
        return 2
    db = Path(a.db) if a.db else C.default_db()
    wiki_dir = Path(a.wiki_dir) if a.wiki_dir else C.REPO / "wiki"
    if not db.is_file():
        print(f"로컬 DB 없음: {db} (--db 로 지정). wowlocal 없이 돌리면 기준선이 의미 없어 중단한다")
        return 2
    if not wiki_dir.is_dir():
        print(f"위키 폴더 없음: {wiki_dir} (--wiki-dir). 중단한다")
        return 2
    repeat = max(1, a.repeat)
    if a.dry_run:
        res = S.Resolver(db)
        skips = []
        for it in items:
            try:
                S.resolve_state(it, res)
            except S.StateError as e:
                skips.append((it["id"], str(e)))
        est = estimate((len(items) - len(skips)) * repeat, a.jobs, history_medians(root))
        print(f"문항 {len(items)}개 × 반복 {repeat} (dev {sum(i['split'] == 'dev' for i in items)}, "
              f"holdout {sum(i['split'] == 'holdout' for i in items)}), 상태 준비 실패 {len(skips)}개 {skips}")
        print(f"[추정] 답 ${est['answer_usd']} + 심사 ${est['judge_usd']} = ${est['total_usd']}, "
              f"벽시계 약 {est['wall_min']}분 (jobs={min(JOBS_MAX, a.jobs)}, 문항당 ${est['per_q_usd']:.4f}, "
              f"{est['per_q_s']}초, 근거 {est['basis']})")
        return 0
    tag = C.valid_tag(a.tag or dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d-%H%M%S"))
    out = root / tag / "results.json"
    C.guard_eval_write(out, root)
    if out.exists() and not a.force:
        print(f"이미 있는 tag: {tag} (--force 로 덮어쓰기)")
        return 2
    import wask.claude_runner as cr
    import wask.grounding as gr
    if a.no_prefetch:
        cr.PREFETCH_ENABLED = False
    model = a.model or (cr.MODEL if a.route == ROUTE_CLAUDE else None)
    timeout = a.timeout or service_hard_cap()
    lex = gr.Lexicon.from_sqlite(db)
    budget = Budget(a.budget_usd, a.max_calls)
    if ask_fn is None and a.route != ROUTE_CLAUDE:
        ask_fn = ExecutorAsk(a.route)
    lcheck = None
    if not default_cfg:
        import wask.service as sv
        lcheck = local_check(sv.local_mcp_config(_dev_paths(), db), sv.wiki_mcp_config(_dev_paths()))
        print(f"로컬 DB 점검: on 에만 있는 도구 {len(lcheck['tools_only_on'])}개, 서버 on={lcheck['servers_on']} off={lcheck['servers_off']}, "
              f"시스템 프롬프트 {lcheck['system_chars_on']}→{lcheck['system_chars_off']}자, 차이 {'있음' if lcheck['differs'] else '없음'}")
        if not lcheck["differs"]:
            print("로컬 DB on/off 요청이 같다. 측정을 중단한다")
            return 2
    load = {} if a.no_load_probe else load_probe()
    if load:
        print(load_line(load))
    meta = {"tag": tag, "note": a.note, "started_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "git": C.git_info(), "set": {"name": st["path"].name, "prefix": st["prefix"], "hash": st["hash"], "n_total": len(st["questions"])},
            "filter": {"ids": a.ids, "category": a.category, "split": a.split}, "repeat": repeat,
            "model": model, "jobs": min(JOBS_MAX, max(1, a.jobs)), "timeout_s": timeout, "prefetch": cr.PREFETCH_ENABLED,
            "local_first": cr.LOCAL_FIRST, "budget_usd": a.budget_usd, "path": "claude_runner.ask(tier=deep) 직접",
            "retry_infra": a.retry_infra, "load": load}
    if not default_cfg or a.max_calls is not None:      # 기본 조합(claude.cli, on)의 결과 메타는 이전과 같다
        meta.update(route=a.route, local_db=a.local_db, max_calls=a.max_calls, local_check=lcheck,
                    agy_adapter=({"path": str(a.agy_adapter), "sha256_12": agy_sha} if agy_sha else None))
        if a.route != ROUTE_CLAUDE:
            meta["path"] = f"claude_runner.ask(tier=deep, executor={a.route}) 직접"
    t0 = time.monotonic()
    rows = run_all(items, repeat=repeat, jobs=a.jobs, ask_fn=ask_fn or default_ask, db=db, wiki_dir=wiki_dir,
                   model=model, timeout=timeout, budget=budget, lex=lex, retry_infra=a.retry_infra, local=local)
    meta.update(finished_utc=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                wall_s=round(time.monotonic() - t0, 1), spent_usd=round(budget.spent, 4),
                stopped=("budget" if budget.stopped else None),
                n_ok=sum(1 for r in rows if r.get("ok")), n_err=sum(1 for r in rows if not r.get("ok") and not r.get("skipped")),
                n_skipped=sum(1 for r in rows if r.get("skipped")),
                n_infra=sum(1 for r in rows if r.get("infra_error")),
                infra_retries=sum(int(r.get("infra_retries") or 0) for r in rows))
    if not default_cfg or a.max_calls is not None:
        meta["answer_calls"] = budget.calls
        if not local:
            meta["local_leak_rows"] = sum(1 for r in rows if r.get("local_leak"))
    items_doc = {it["key"]: {k: it[k] for k in ("key", "id", "category", "difficulty", "question", "needs", "checks", "split",
                                               "expected_gap", "source", "profile_name")} for it in items}
    C.write_json(out, {"meta": meta, "items": items_doc, "rows": rows}, root)
    print(f"결과: {out} (성공 {meta['n_ok']}, 오류 {meta['n_err']}(인프라 {meta['n_infra']}, 재시도 {meta['infra_retries']}회), "
          f"건너뜀 {meta['n_skipped']}, ${meta['spent_usd']}, "
          f"{meta['wall_s']}초)")
    if a.score:
        import eval_score
        return eval_score.main(["--tag", tag, "--eval-root", str(root)])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
