"""agy 실행기(docs/36e 4.3, 36b 6.3). `agy -p --output-format stream-json` 을 띄워 원시 줄을 정규 이벤트로 바꾼다. 경로 서명 재료
(`routes.ROUTE_SIG_FILES["gemini.agy"]`: 이 파일의 바이트가 그 경로의 답 캐시 서명 경로 id 에 들어간다. 전역 epoch 가 아니다).

실행기 계약은 `wask.executors.base.Executor`. 이 패키지는 연결 계층·하네스를 import 하지 않는다(test_executor_boundary). runtime 은
`AgyCliExecutor.for_runtime(rt, *, route, model, proc_holder)` 로 만들고, 필요한 것(자식 환경·job 을 적용한 `popen`, 질의 결과를 경로 상태에
알리는 `outcome_sink`)은 `rt.auth(route.id)` 에서 덕 타이핑으로 받는다. 없으면 NotImplementedError(runtime 은 `unsupported_capability` 로 끝낸다).

규칙(모두 이 파일 안에서 끝난다):
- **도구 없는 단발 호출을 만들지 않는다**(`SINGLE_SHOT_TIERS`: salvage·verify·judge). 프로세스를 만들기 전에 거절한다(A-18, C14 권고).
  `agy` 는 도구 루프를 소유하는 실행(deep·fast)에만 쓴다.
- **작업 폴더는 실행마다 새 빈 폴더**다(`req.workdir` 를 쓰지 않는다: 그 폴더는 claude 가 쓰는 곳이라, 자동 승인 모드의 agy 가 거기에
  `.claude/settings.json` 이나 `.mcp.json` 을 쓰면 다음 `claude -p` 가 실행한다). 프로세스가 끝나면 지운다.
- **격리는 허용 목록으로 본다.** 도구 이벤트의 이름이 `req.tools`(서버 이름을 붙인 몇 가지 꼴 포함)에 없으면 허용 밖이다. 허용 밖이면 프로세스를 끊고
  결과를 버리고(`final` 을 내지 않는다) `isolation_violation` 으로 끝낸다. `-p` 는 승인할 수 없는 셸 요청을 soft-deny 한 뒤 종료 코드 0 으로 끝내므로
  **종료 코드로 성공을 판단하지 않는다**: `result` 이벤트의 `status` 와 내용으로 판단한다.
- 오류 분류는 `ErrorInfo.message` 에 분류 이름을 그대로 둔다(`auth_required`, `isolation_violation`, 스폰 거부 사유). `claude_runner` 가 그 문자열을
  결과의 `error` 로 내고 `connect.errors.classify` 가 분류로 바꾼다.

**[미검증] 아래는 문서에 적힌 이벤트·플래그를 기준으로 한 값이고 실제 `agy` 로 확인하지 않았다(유료 관문, GATE 가 None 인 동안 활성 경로로 고를 수 없다).**
`FLAG_*` 상수, `step_update` 이벤트의 모양(`step.id`, `step.status`, `step.tool`, `step.output`), 시스템 프롬프트를 요청 앞에 붙이는 방식,
`OK_STATUSES` 가 한 곳에 모여 있다. 관문에서 실제 값을 확인하면 이 표만 고친다.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from wask.executors.base import Capabilities, ErrorInfo, RunResult
from wask.executors.claude_cli import kill_tree, mcp_config_json

CLI = "agy"                                  # popen 의 argv[0]. 생성 래퍼가 찾은 실행 파일 경로로 바꾼다
PRINT_TIMEOUT_S = 180                        # `--print-timeout`(서비스의 기본 질의 한도와 같다) [설계 판단]
CHECK_PRINT_TIMEOUT_S = 30                   # 연결 확인 호출의 한도
CHECK_PROMPT = "OK 라고만 답해."              # 가장 짧은 모델 호출(연결 확인 한 번, C13) [설계 판단]
SINGLE_SHOT_TIERS = ("salvage", "verify", "judge")   # 도구 없는 단발 호출 등급: 이 경로에서는 만들지 않는다
KILL_GRACE_S = 3.0
STDERR_KEEP = 4096                           # 오류 문구 판정용으로 stderr 끝부분만 메모리에 둔다(어디에도 남기지 않는다)

# ---- [미검증] 플래그(문서에 이름이 확인된 것은 -p, --output-format, --json-schema, --print-timeout, --sandbox) ----
FLAG_SCHEMA = "--json-schema"
FLAG_SANDBOX = "--sandbox"
FLAG_MODEL = "--model"                       # [미검증] 모델 지정 플래그. 모델이 None(CLI 기본)이면 붙이지 않는다
FLAG_MCP = "--mcp-config"                    # [미검증] 호출마다 MCP 서버를 주는 방법
FLAG_SETTINGS = "--settings"                 # [미검증] permissions.deny 규칙을 주는 방법
PERMISSIONS = {"permissions": {"deny": ["command(*)"]}}      # 36b 6.3: 셸 명령 거부 규칙

# ---- [미검증] 결과·이벤트 해석 ----
OK_STATUSES = frozenset({"success", "succeeded", "completed", "ok", "done"})
AUTH_RE = re.compile(r"authentication required|auth_required|unauthenticated", re.I)   # 36b 8절: `authentication required`
USAGE_KEYS = ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
# 도구 이름 필드 없이 `type` 만으로 도구 단계임을 알 수 있는 값(셸·파일·브라우저·웹). 허용 목록에 없으면 허용 밖이다.
TOOL_STEP_TYPES = frozenset({"run_command", "command", "command_execution", "shell", "bash", "terminal", "file_edit", "file_write",
                             "file_change", "write_file", "edit_file", "read_file", "file_read", "list_dir", "browser",
                             "web_search", "web_fetch", "search_web", "read_url"})
DONE_STATUSES = frozenset({"completed", "complete", "done", "success", "succeeded", "failed", "error", "denied", "cancelled"})
FAIL_STATUSES = frozenset({"failed", "error", "denied", "cancelled"})

CAPS = Capabilities(owns_tool_loop=True, structured="schema", partial=False, tool_events=False, web="none",
                    hard_isolation=False, cost="tokens")        # 36a 6절 표(관문 전 예상값 [미검증])


# ---------------------------------------------------------------- 실행 인자
def compose_prompt(req) -> str:
    """시스템 프롬프트를 지정하는 방법을 확인하지 못했으므로 요청 앞에 붙인다 [미검증, 설계 판단]. 시스템 프롬프트 바이트는 바꾸지 않는다."""
    return f"[시스템 지침]\n{req.system}\n\n[요청]\n{req.prompt}" if req.system else req.prompt


def argv_for(req, *, mcp_path: str | None = None, settings_path: str | None = None, print_timeout: int = PRINT_TIMEOUT_S) -> list:
    """RunRequest → argv(순수 함수, 골든 시험 대상). 파일 경로는 `prepare` 가 만든 것을 받는다."""
    cmd = [CLI, "-p", compose_prompt(req), "--output-format", "stream-json"]
    if req.schema is not None:
        cmd += [FLAG_SCHEMA, json.dumps(req.schema, ensure_ascii=False)]
    cmd += ["--print-timeout", f"{int(print_timeout)}s", FLAG_SANDBOX]
    if settings_path:
        cmd += [FLAG_SETTINGS, settings_path]
    if mcp_path:
        cmd += [FLAG_MCP, mcp_path]
    if req.model:
        cmd += [FLAG_MODEL, str(req.model)]
    return cmd


def write_settings(run_dir: str | os.PathLike) -> str:
    p = Path(run_dir) / "settings.json"
    p.write_text(json.dumps(PERMISSIONS), encoding="utf-8")
    return str(p)


def prepare(req, run_dir: str | os.PathLike) -> list:
    """실행 폴더에 설정·MCP 설정 파일을 쓰고 argv 를 만든다."""
    mcp_path = None
    if req.mcp_servers:
        p = Path(run_dir) / "mcp.json"
        p.write_text(mcp_config_json(req.mcp_servers), encoding="utf-8")
        mcp_path = str(p)
    return argv_for(req, mcp_path=mcp_path, settings_path=write_settings(run_dir))


def check_argv(run_dir: str | os.PathLike) -> list:
    """연결 확인용 가장 짧은 호출(agy_auth 가 쓴다). 질의와 같은 안전 장치(빈 폴더, 거부 규칙, sandbox)를 쓴다."""
    return [CLI, "-p", CHECK_PROMPT, "--output-format", "json", "--print-timeout", f"{CHECK_PRINT_TIMEOUT_S}s", FLAG_SANDBOX,
            FLAG_SETTINGS, write_settings(run_dir)]


# ---------------------------------------------------------------- 결과 해석
def _auth_text(*parts) -> bool:
    return any(isinstance(p, str) and AUTH_RE.search(p) for p in parts)


def result_state(ev, stderr_tail: str = "") -> str:
    """결과(`result` 이벤트 또는 json 출력)의 판정: "ok" | "auth" | "error". 종료 코드는 보지 않는다.
    ok: 오류 필드가 없고 `status` 가 성공 값이며 내용(structured_output 또는 response)이 있다. 결과가 없으면(None) stderr 끝부분만 본다."""
    if not isinstance(ev, dict):
        return "auth" if _auth_text(stderr_tail) else "error"
    err, status = ev.get("error"), ev.get("status")
    if _auth_text(err if isinstance(err, str) else (json.dumps(err) if err else ""), status):
        return "auth"
    if err or not isinstance(status, str) or status.lower() not in OK_STATUSES:
        return "error"
    so, resp = ev.get("structured_output"), ev.get("response")
    return "ok" if (isinstance(so, dict) and so) or (isinstance(resp, str) and resp.strip()) else "error"


def parse_json_output(stdout) -> dict | None:
    """`--output-format json` 의 결과 하나(한 줄 또는 여러 줄 JSON). 마지막으로 읽히는 dict 를 돌려준다."""
    if not isinstance(stdout, str) or not stdout.strip():
        return None
    try:
        doc = json.loads(stdout)
        return doc if isinstance(doc, dict) else None
    except ValueError:
        pass
    for line in reversed(stdout.strip().splitlines()):
        try:
            doc = json.loads(line)
        except ValueError:
            continue
        if isinstance(doc, dict):
            return doc
    return None


def _int(v, default=0):
    """숫자(정수·실수)만 정수로 바꾼다. 불리언, 숫자가 아닌 값, NaN·무한대는 `default`(변환 오류를 내지 않는다)."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return default
    try:
        return int(v)
    except (ValueError, OverflowError):
        return default


def final_fields(ev: dict) -> dict:
    """`result` 이벤트 → 정규 `final`. 내용이 없으면 오류로 낸다(종료 코드 0 의 빈 결과를 성공으로 보지 않는다)."""
    status = ev.get("status")
    st = status.lower() if isinstance(status, str) else ""
    so, resp = ev.get("structured_output"), ev.get("response")
    is_error = result_state(ev) != "ok"
    subtype = st or "error"
    if is_error and not ev.get("error") and st in OK_STATUSES:
        subtype = "empty_result"
    dur = ev.get("duration_seconds")
    return {"type": "final", "is_error": is_error, "subtype": subtype, "data": so if isinstance(so, dict) else None,
            "text": resp if isinstance(resp, str) else None, "cost_usd": None,
            "ms": _int(dur * 1000, None) if isinstance(dur, (int, float)) and not isinstance(dur, bool) else None,
            "turns": _int(ev.get("num_turns"), None)}


def _usage(ev) -> dict:
    u = ev.get("usage") if isinstance(ev, dict) else None
    u = u if isinstance(u, dict) else {}
    return {k: _int(u.get(k)) for k in USAGE_KEYS}


# ---------------------------------------------------------------- 정규 이벤트
def allowed_names(tools) -> frozenset:
    """허용 도구 이름 집합. `mcp__<서버>__<도구>` 는 서버 이름을 붙인 몇 가지 꼴(`서버__도구`, `서버.도구`, `서버/도구`, `서버:도구`)도 허용한다 [미검증].
    맨 도구 이름(서버 없이)은 허용하지 않는다(내장 도구와 이름이 겹칠 수 있다)."""
    out = set()
    for t in tools or ():
        t = str(t)
        out.add(t)
        parts = t.split("__", 2)
        if t.startswith("mcp__") and len(parts) == 3 and parts[1] and parts[2]:
            srv, tool = parts[1], parts[2]
            out |= {f"{srv}__{tool}", f"{srv}.{tool}", f"{srv}/{tool}", f"{srv}:{tool}"}
    return frozenset(out)


def step_tool(step) -> str | None:
    """단계가 도구 호출이면 그 이름. 도구 이름 필드(`tool`, `tool_name`)가 있으면 그것, 없으면 `type`·`kind` 가 도구 단계 값일 때 그 값."""
    if not isinstance(step, dict):
        return None
    for k in ("tool", "tool_name"):
        v = step.get(k)
        if isinstance(v, dict):
            v = v.get("name")
        if isinstance(v, str) and v:
            return v
    for k in ("type", "kind"):
        v = step.get(k)
        if isinstance(v, str) and v.lower() in TOOL_STEP_TYPES:
            return v
    return None


class RawEventParser:
    """원시 줄(dict) 하나를 정규 이벤트 목록으로 바꾼다. 줄마다 이벤트가 하나 이상 나온다(없으면 heartbeat).
    허용 밖 도구 단계를 보면 `violation`(이름)에 기록하고 그 줄의 이벤트는 내지 않는다. `result` 는 실행기가 따로 다룬다."""

    def __init__(self, allow=frozenset()):
        self.allow = frozenset(allow)
        self.violation: str | None = None
        self.n_tools = 0
        self._started: dict = {}        # 단계 id → 도구 이름
        self._ended: set = set()
        self._nb = 0

    def feed(self, ev) -> list:
        if not isinstance(ev, dict):
            return [{"type": "heartbeat"}]
        t = ev.get("type")
        if t == "init":
            return [{"type": "session", "model": ev.get("model") if isinstance(ev.get("model"), str) else None, "n_tools": 0}]
        if t == "step_update":
            return self._step(ev.get("step") if isinstance(ev.get("step"), dict) else ev) or [{"type": "heartbeat"}]
        return [{"type": "heartbeat"}]

    def _step(self, step: dict) -> list:
        name = step_tool(step)
        if name is None:
            return []
        if name not in self.allow:
            self.violation = name[:64]
            return []
        sid = str(step.get("id") or step.get("step_id") or f"s{len(self._started) + 1}")
        status = str(step.get("status") or "").lower()
        out = []
        if sid not in self._started:
            self._started[sid] = name
            self._nb += 1
            self.n_tools += 1
            out.append({"type": "tool_start", "id": sid, "name": name, "input": step.get("input"), "batch": self._nb, "answer": False})
        if status in DONE_STATUSES and sid not in self._ended:
            self._ended.add(sid)
            body = step.get("output") if "output" in step else step.get("result")
            body = body if isinstance(body, str) else (json.dumps(body, ensure_ascii=False) if body is not None else None)
            out.append({"type": "tool_end", "id": sid, "name": name, "ok": status not in FAIL_STATUSES, "body": body,
                        "body_kind": "full" if body is not None else "none", "answer": False})
        return out


# ---------------------------------------------------------------- 실행기
def _extras(first_out_ms, init_ms, result_ms, usage: dict, turns: int, exit_code) -> dict:
    return {"timing": {"init_ms": init_ms, "result_ms": result_ms, "first_out_ms": first_out_ms, "msg_start_ms": [], "msgs": 0,
                       "mcp": [], "mcp_failed": 0, "boot_stalled": False, "usage": usage},
            "estimate": {"cost_usd": None, "turns": turns, "usage": usage},
            "exit_code": exit_code}


class AgyCliExecutor:
    """`agy -p --output-format stream-json` 실행기. 도구 루프는 CLI 가 돈다(owns_tool_loop). 하네스가 정하는 것은 RunRequest 와 emit, CancelToken 뿐이다.

    `popen` 은 필수다(자식 환경에서 인증 변수를 빼고 job 에 넣는 생성 래퍼. 기본값으로 `subprocess.Popen` 을 두지 않는다: 래퍼 없이 실행하지 않는다).
    `on_outcome(code)` 는 실행이 끝날 때 한 번 부른다(code: ok | auth_required | isolation_violation). 경로 상태를 질의 결과로 갱신하는 데 쓴다.
    `is_blocked()` 가 참이면 프로세스를 만들지 않고 `policy_blocked` 로 끝낸다(격리 위반 뒤의 차단)."""
    route_id = "gemini_agy"
    caps = CAPS

    def __init__(self, popen, *, clock=None, on_outcome=None, is_blocked=None, proc_holder: list | None = None,
                 kill_grace: float = KILL_GRACE_S):
        self.popen = popen
        self.is_blocked = is_blocked
        self.clock = clock or time.monotonic
        self.on_outcome = on_outcome
        self.proc_holder = proc_holder
        self.kill_grace = kill_grace

    @classmethod
    def for_runtime(cls, rt, *, route, model, proc_holder=None):
        auth = rt.auth(route.id)
        popen = getattr(auth, "popen", None)
        if not callable(popen):
            raise NotImplementedError("agy spawner unavailable")
        sink = getattr(auth, "outcome_sink", None)
        return cls(popen, on_outcome=sink(rt.status) if callable(sink) else None,
                   is_blocked=lambda: bool(getattr(auth, "blocked", None)), proc_holder=proc_holder)

    def _outcome(self, code: str) -> None:
        if self.on_outcome is not None:
            try:
                self.on_outcome(code)
            except Exception:
                pass

    def run(self, req, emit, cancel) -> RunResult:
        if req.tier in SINGLE_SHOT_TIERS:       # 프로세스를 만들기 전에 거절한다(도구 없는 단발 호출은 이 경로에서 쓰지 않는다)
            return RunResult("error", ErrorInfo("no_result", "single_shot_disabled"), _extras(None, None, None, _usage(None), 0, None))
        if self.is_blocked is not None and self.is_blocked():     # 격리 위반으로 차단된 경로: 서비스를 다시 시작할 때까지 실행하지 않는다
            return RunResult("error", ErrorInfo("no_result", "policy_blocked"), _extras(None, None, None, _usage(None), 0, None))
        run_dir = tempfile.mkdtemp(prefix="wask-agy-")
        try:
            return self._run(req, emit, cancel, run_dir)
        finally:
            shutil.rmtree(run_dir, ignore_errors=True)

    def _run(self, req, emit, cancel, run_dir: str) -> RunResult:
        clock = self.clock
        t0 = clock()
        argv = prepare(req, run_dir)
        try:
            proc = self.popen(argv, cwd=run_dir, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              text=True, encoding="utf-8", errors="replace")
        except FileNotFoundError as e:           # 생성 래퍼의 거부(SpawnRefused.code)나 실행 파일 없음
            code = getattr(e, "code", None)
            return RunResult("error", ErrorInfo("not_found", code if isinstance(code, str) and code else "cli_missing"))
        except OSError:
            return RunResult("error", ErrorInfo("no_result", "spawn_failed"), _extras(None, None, None, _usage(None), 0, None))
        if self.proc_holder is not None:
            self.proc_holder.append(proc)
        cancel.on_cancel(lambda _reason: _kill(proc))
        try:
            return self._drive(proc, req, emit, cancel, clock, t0)
        finally:                                 # 읽기 루프 중 예외(emit·변환 오류 등)가 나도 자식이 남지 않게 한다
            if proc.poll() is None:
                _kill(proc)
                _finish(proc, 0.0)
            try:
                proc.stdout.close()                  # stderr 는 읽는 스레드가 끝에 닫는다(읽는 중에 닫지 않는다)
            except Exception:
                pass

    def _drive(self, proc, req, emit, cancel, clock, t0) -> RunResult:
        tail: list = []
        err_th = threading.Thread(target=_drain_stderr, args=(proc, tail), daemon=True, name="wask-agy-stderr")
        err_th.start()
        parser = RawEventParser(allowed_names(req.tools))
        emit({"type": "mark", "name": "spawn"})
        first_out = init_ms = result_ms = None
        result = None
        for raw in proc.stdout:
            raw = raw.strip()
            if not raw:
                continue
            ms = int((clock() - t0) * 1000)
            if first_out is None:
                first_out = ms
                emit({"type": "mark", "name": "first_output"})
            try:
                ev = json.loads(raw)
            except ValueError:
                ev = None
            if not isinstance(ev, dict):
                emit({"type": "heartbeat"})      # 깨진 줄도 출력이 왔다는 사실(멈춤 판정 시계)은 남긴다
                continue
            if ev.get("type") == "result":
                result, result_ms = ev, ms
                if result_state(ev) == "ok":
                    emit(final_fields(ev))
                break
            if ev.get("type") == "init" and init_ms is None:
                init_ms = ms
            evs = parser.feed(ev)
            if parser.violation is not None:     # 허용 밖 도구: 이 줄의 이벤트와 결과를 버리고 프로세스를 끊는다
                break
            for cev in evs:
                emit(cev)
            if cancel.cancelled:
                break
        if parser.violation is not None or cancel.cancelled:
            _kill(proc)
        _finish(proc, self.kill_grace)
        err_th.join(1.0)
        stderr_tail = "".join(tail)
        code = proc.returncode
        for st in (proc.stdout, proc.stderr):
            try:
                st.close()
            except Exception:
                pass
        extras = _extras(first_out, init_ms, result_ms, _usage(result), _int(result.get("num_turns")) if result else parser.n_tools, code)
        if parser.violation is not None:
            self._outcome("isolation_violation")
            return RunResult("error", ErrorInfo("no_result", "isolation_violation"), extras)
        if cancel.cancelled:
            return RunResult("cancelled", None, extras)
        state = result_state(result, stderr_tail)
        if state == "auth":
            self._outcome("auth_required")
            return RunResult("error", ErrorInfo("no_result", "auth_required"), extras)
        if result is not None:
            if state == "ok":
                self._outcome("ok")
            else:
                emit(final_fields(result))       # 오류 결과도 하네스가 오류로 해석한다(부분 성공이 아니다)
            return RunResult("completed", None, extras)
        return RunResult("error", ErrorInfo("no_result", f"no result (exit {code})"), extras)


def _drain_stderr(proc, tail: list) -> None:
    """stderr 를 끝까지 읽어(파이프가 차서 자식이 멈추지 않게) 끝부분만 남긴다."""
    size = 0
    try:
        while True:
            chunk = proc.stderr.read(2048)
            if not chunk:
                break
            tail.append(chunk)
            size += len(chunk)
            while size > STDERR_KEEP and len(tail) > 1:
                size -= len(tail.pop(0))
    except Exception:
        pass
    finally:
        try:
            proc.stderr.close()
        except Exception:
            pass


def _kill(proc) -> None:
    try:
        proc.kill()
    except Exception:
        pass
    kill_tree(proc)


kill_process = _kill                          # 로그인 프로세스 정리가 같은 방식(자식 트리까지)으로 끊는다


def _finish(proc, grace: float) -> None:
    """프로세스가 끝나기를 grace 만큼 기다리고, 못 끝나면 자식까지 끊는다."""
    try:
        proc.wait(timeout=grace)
        return
    except subprocess.TimeoutExpired:
        pass
    except TypeError:
        proc.wait()
        return
    _kill(proc)
    try:
        proc.wait(timeout=5.0)
    except Exception:
        pass
