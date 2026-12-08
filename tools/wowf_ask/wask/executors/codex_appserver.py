"""Codex app-server 실행기(docs/36a 4.3, 36b 6.2): `codex app-server --listen stdio://` 의 JSON-RPC 를 직접 말하는 `codex.cli` 경로의 기본 전송. 경로 서명 재료(ROUTE_SIG_FILES).

하네스 모듈과 연결 계층을 import 하지 않는다(실행기 경계, test_executor_boundary). 공통 규칙(끄기 키 `QUIET_KEYS`, 형태 꼬리 문장 `shape_note`, 웹 도구 대응 `web_note`,
엄격 스키마 `to_strict`·`strip_nulls`·`conforms`, 오류 분류 `classify_message`)은 `codex_cli` 에서 가져와 두 전송이 같은 값을 쓴다.
전송 선택은 runtime 이 한다(`routes.codex_transport()`: 기본 `appserver`, 환경 변수 `WASK_CODEX_TRANSPORT=exec` 로 exec 전송).
시작하지 못하거나 거절하면(프로세스를 못 띄움, `initialize`·`thread/start`·`turn/start` 거절, turn 이 시작되기 전에 프로세스가 끝남) 그 질의는 `fallback`
(exec 실행기)으로 돈다. 질의가 이미 시작된 뒤의 실패는 도구를 두 번 돌리지 않도록 폴백하지 않는다. 폴백한 결과의 `timing` 에는 `transport: "exec"` 와
`fallback: {from, reason}` 이 실려 요청 기록에 남는다.

프로세스(`AppServer`): `codex -c <고정 키>… app-server --listen stdio://` 하나를 spawner(자식 환경·Job Object) 단위로 띄워 질의 사이에 다시 쓴다.
죽어 있으면 다음 질의가 새로 띄우고, 진행 중인 질의가 없는 채로 `IDLE_S` 가 지나면 끝낸다. 읽기 스레드 하나가 응답(id)·알림·서버 요청(`threadId`)을
질의별 수신함으로 나눈다. 고정 키는 프로세스 인자 `-c` 로 준다: `QUIET_KEYS`·`features.shell_tool`=false, `approval_policy="never"`,
`thread_unload_delay_secs`(구독을 끊은 thread 를 곧 내려 MCP 자식을 거둔다 [관찰 0.172]).
app-server 에는 `--ignore-user-config` 가 없어 사용자 `config.toml` 이 읽힌다 [관찰 0.172]. 그래서 모델과 추론 깊이를 늘 thread·turn 인자로 준다
(요청에 없으면 `model/list` 의 기본 모델과 그 기본 깊이, 곧 exec 경로가 사용자 설정 없이 쓰는 값).

질의(`run`): 질의마다 새 thread(`ephemeral`, 읽기 전용 샌드박스, 승인 없음, 작업 폴더 = 요청의 빈 폴더)를 열고 turn 하나를 돈다.
- `baseInstructions` = 시스템 프롬프트 + `web_note` + `shape_note`(exec 경로의 `model_instructions_file` 과 같은 바이트, codex 기본 지침을 통째로 대체).
- thread `config`: `web_search`, MCP 서버 표(`mcp_servers.<이름>`: 허용 도구만 `enabled_tools`, 그 도구는 자동 승인). 동적 도구 모드에서는 MCP 표 대신
  `dynamicTools`(도구 호스트의 정의)를 주고 `item/tool/call` 을 도구 호스트로 디스패치한다(실험, 기본 꺼짐: `WASK_CODEX_DYNAMIC_TOOLS=1`).
- turn: 입력 텍스트 = 프롬프트, `outputSchema`(엄격 스키마, 그 turn 에만), `effort`.
- 정리: 끝나면 `thread/unsubscribe`. 위반이면 프로세스를 끝낸다(공유 프로세스라도 격리를 우선한다. 경로는 차단된다).

이벤트 대응(app-server 0.172, docs/36a 4.3 표):
- `thread/started` → session, `item/started`·`item/completed` 의 `mcpToolCall`·`dynamicToolCall` → tool_start/tool_end(이름 `mcp__<서버>__<도구>`),
  `webSearch` → WebSearch/WebFetch(끝난 항목에서), `reasoning` → thinking, `agentMessage` 시작(phase `final_answer`, 구조화 답) → mark compose_start,
  그 항목의 `item/agentMessage/delta` → partial(답 JSON 조각), `turn/completed` → final(사용량은 `thread/tokenUsage/updated` 의 total), 그 밖 알림 → heartbeat.
- `account/rateLimits/updated` → `on_rate_limits(params)`(사용량 소스 갱신 훅, runtime 이 usage 규칙으로 창을 만든다).
- `mcpServer/startupStatus/updated` 의 `failed` → timing `mcp`(이름·상태)·`mcp_failed`·`tool_lost`(도구 소실 사유 코드 `mcp_startup_failed`).
- 오류: `turn/completed` 의 `failed` 와 `error` 알림(`willRetry` false)의 `codexErrorInfo` 로 분류한다. 한도(`usageLimitExceeded` 등)는 `limit_view` 로
  `{reason, resets_at, scope, source}` 를 만들어 timing `limit` 에 싣고 오류는 `rate_limited`.
- 격리: 허용 항목 형식(`ALLOWED_ITEMS`, 요청에 따라 `webSearch`·`dynamicToolCall`) 밖의 항목, 허용 목록 밖 도구, 명령·파일 승인 요청은 위반이다.
  위반이면 `final` 을 내지 않고 결과를 버리고 `isolation_violation` 으로 끝낸 뒤 공급자를 차단한다(항목 형식 이름만 남긴다).
- 서버 요청은 모두 응답한다(응답하지 않으면 turn 이 멈춘다): 명령·파일 승인 거부, 권한 요청 빈 허용, MCP elicitation 은 허용 서버만 수락,
  사용자 입력 요청은 빈 답, 그 밖은 JSON-RPC 오류.
- 취소: `turn/interrupt`. proc_holder 에는 공유 프로세스가 아니라 이 질의만 끊는 손잡이(`kill()` = 취소)를 넣는다.
"""
from __future__ import annotations

import atexit
import json
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time

from wask.executors.base import (CANCEL_STALL_REASONS, ERR_DETAIL, WEB_FETCH, WEB_MCP_TOOL, WEB_SEARCH, Capabilities, ErrorInfo, McpServer,
                                 RunResult, err_detail, web_mcp_from)
from wask.executors.claude_cli import kill_tree
from wask.executors.codex_cli import (E_ADAPTER_SCHEMA, E_AUTH_REQUIRED, E_CLI_MISSING, E_ISOLATION_VIOLATION, E_RATE_LIMITED, E_SCHEMA_UNSUPPORTED,
                                      E_TRANSIENT_NETWORK, E_UNSUPPORTED, MCP_APPROVAL, MCP_STARTUP_S, QUIET_KEYS, SPAWN_REFUSALS, TOOL_TIMEOUT_S,
                                      SchemaUnsupported, _NAME_OK, _web_body, allowed_tools_by_server, classify_message, conforms, shape_note,
                                      strip_nulls, to_strict, web_fetch_server, web_note)

DYNAMIC_ENV = "WASK_CODEX_DYNAMIC_TOOLS"     # "1" 이면 동적 도구(실험). 기본은 MCP 주입
IDLE_S = 300.0                      # 진행 중인 질의 없이 이만큼 지나면 프로세스를 끝낸다
RPC_TIMEOUT_S = 30.0                # initialize·thread/start·turn/start 응답 한도
INTERRUPT_WAIT_S = 5.0              # turn/interrupt 뒤 turn/completed 를 기다리는 한도
POLL_S = 0.25
UNLOAD_DELAY_S = 1                  # thread_unload_delay_secs: 구독을 끊은 thread 를 내리기까지(MCP 자식 회수)
ORPHAN_KEEP = 200                   # 아직 구독하지 않은 thread 의 알림을 잠시 쌓는 개수 상한
DYNAMIC_MAX_CALLS = 24              # 동적 도구 모드의 질의당 도구 호출 상한(req.max_turns 가 있으면 그 값)
LIMIT_SOURCE = "codex.appserver"
OPT_OUT = ("turn/moderationMetadata", "remoteControl/status/changed")    # 쓰지 않는 알림(계정·기기 식별 값이 들어 있다)
_CREATE_NO_WINDOW = 0x08000000

# 허용 항목 형식(app-server ThreadItem). 여기 없는 형식은 모두 격리 위반이다(commandExecution·fileChange·collabAgentToolCall·subAgentActivity·
# imageView·hookPrompt·리뷰 항목과 앞으로 생길 형식 포함). webSearch 는 요청에 WebSearch 가 있을 때, dynamicToolCall 은 동적 도구 모드일 때만 허용한다.
ALLOWED_ITEMS = frozenset({"usermessage", "agentmessage", "reasoning", "mcptoolcall", "plan", "contextcompaction"})
_DENY_REQUESTS = {"item/commandExecution/requestApproval": {"decision": "decline"},
                  "item/fileChange/requestApproval": {"decision": "decline"}}
_LIMIT_INFO = {"usageLimitExceeded": "quota_exhausted", "sessionBudgetExceeded": "quota_exhausted", "apiKeySpendLimitExceeded": "quota_exhausted",
               "projectSpendLimitExceeded": "quota_exhausted", "organizationSpendLimitExceeded": "quota_exhausted",
               "rateLimitExceeded": "rate_limited", "serverOverloaded": "overloaded"}
_NET_INFO = ("httpConnectionFailed", "responseStreamConnectionFailed", "responseStreamDisconnected", "responseTooManyFailedAttempts",
             "internalServerError")


def dynamic_name(canon: str) -> str:
    """정규 이름 `mcp__<서버>__<도구>` → 동적 도구 이름 `<서버>__<도구>`(app-server 는 `mcp__` 로 시작하는 동적 도구 이름을 거부한다 [관찰 0.172])."""
    return canon[5:] if canon.startswith("mcp__") else canon


def canon_name(tool, namespace=None) -> str:
    """동적 도구 호출의 (namespace, tool) → 정규 이름."""
    name = f"{namespace}__{tool}" if isinstance(namespace, str) and namespace else str(tool or "")
    return f"mcp__{name}" if name else ""


def dynamic_enabled(environ=None) -> bool:
    return (os.environ if environ is None else environ).get(DYNAMIC_ENV, "") == "1"


def process_argv() -> list:
    """app-server 프로세스 인자(질의와 무관한 고정 키). `codex` 는 spawner 가 찾은 실행 파일로 바뀐다."""
    cmd = ["codex", "-c", "features.shell_tool=false", "-c", 'approval_policy="never"', "-c", f"thread_unload_delay_secs={UNLOAD_DELAY_S}"]
    for key in QUIET_KEYS:
        cmd += ["-c", f"{key}=false"]
    return cmd + ["app-server", "--listen", "stdio://"]


def mcp_tables(req, web_mcp=None) -> dict:
    """thread `config` 의 MCP 서버 표(`mcp_servers.<이름>` → 표). 규칙은 exec 경로의 `mcp_overrides` 와 같다: 허용 도구가 있는 서버만, `enabled_tools` 로
    허용 도구만 열고 자동 승인, wowweb 은 `WebFetch` 가 요청에 있을 때 `web_fetch` 하나만. 서버 이름이 안전하지 않으면 ValueError."""
    allowed = allowed_tools_by_server(req)
    servers = list(req.mcp_servers)
    wf = web_fetch_server(req, web_mcp)
    if wf is not None:
        servers.append(wf)
        allowed[wf.name] = [WEB_MCP_TOOL]
    t = req.tool_timeout_s if isinstance(req.tool_timeout_s, (int, float)) and req.tool_timeout_s > 0 else TOOL_TIMEOUT_S
    out = {}
    for s in servers:
        if s.name not in allowed:
            continue
        if not _NAME_OK.match(s.name):
            raise ValueError("server name")
        if s.url and not s.command:
            table = {"url": s.url}
        else:
            table = {"command": str(s.command), "args": [str(a) for a in s.args]}
            if s.env:
                table["env"] = {str(k): str(v) for k, v in s.env}
        table.update(enabled_tools=list(allowed[s.name]), startup_timeout_sec=MCP_STARTUP_S, tool_timeout_sec=t, default_tools_approval_mode=MCP_APPROVAL)
        out[f"mcp_servers.{s.name}"] = table
    return out


def thread_config(req, web_mcp=None, dynamic: bool = False) -> dict:
    cfg = {"web_search": "live" if WEB_SEARCH in req.tools else "disabled"}
    if not dynamic:
        cfg.update(mcp_tables(req, web_mcp))
    return cfg


def instructions(req, web_mcp=None) -> str:
    """`baseInstructions`: 시스템 프롬프트 바이트 그대로 + 웹 도구 대응 + 형태 꼬리 문장(exec 경로의 지침 파일과 같은 내용)."""
    return (req.system or "") + web_note(req, web_mcp) + shape_note(req)


# ---------------------------------------------------------------- 사용량·한도
def _int(v) -> int:
    return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else 0


def normalize_usage(tu) -> dict | None:
    """`thread/tokenUsage/updated` 의 tokenUsage → Claude 쪽 키 이름. 질의마다 새 thread 라 total 이 이 질의의 합이다."""
    t = tu.get("total") if isinstance(tu, dict) else None
    if not isinstance(t, dict):
        return None
    return {"input_tokens": _int(t.get("inputTokens")), "output_tokens": _int(t.get("outputTokens")),
            "cache_creation_input_tokens": _int(t.get("cacheWriteInputTokens")), "cache_read_input_tokens": _int(t.get("cachedInputTokens")),
            "reasoning_tokens": _int(t.get("reasoningOutputTokens"))}


def info_code(info) -> str | None:
    """codexErrorInfo(문자열 또는 `{이름: {...}}`) → 이름."""
    if isinstance(info, str):
        return info
    if isinstance(info, dict) and len(info) == 1:
        k = next(iter(info))
        return k if isinstance(k, str) else None
    return None


def limit_view(info, snapshot=None, now: float | None = None) -> dict | None:
    """한도 오류 → 공통 한도 구조(`reason`·`resets_at`·`scope`·`source`, feat/limithit 의 `executors/limits.Limit.view()` 와 같은 키).
    리셋 시각은 마지막 `account/rateLimits/updated` 의 창 가운데 가장 많이 찬 창의 `resetsAt`(지나간 값은 버린다). 한도가 아니면 None."""
    reason = _LIMIT_INFO.get(info_code(info) or "")
    if reason is None:
        return None
    resets, scope = None, None
    rl = snapshot.get("rateLimits") if isinstance(snapshot, dict) else None
    if isinstance(rl, dict):
        wins = [w for w in (rl.get("primary"), rl.get("secondary")) if isinstance(w, dict)]
        wins.sort(key=lambda w: _int(w.get("usedPercent")), reverse=True)
        now = time.time() if now is None else now
        for w in wins:
            ra = w.get("resetsAt")
            if isinstance(ra, (int, float)) and not isinstance(ra, bool) and now - 60 < ra < now + 40 * 86400:
                resets = int(ra)
                break
        lid = rl.get("limitId")
        if reason == "quota_exhausted":
            scope = "personal" if lid in (None, "codex") else "model_group"
    return {"reason": reason, "resets_at": resets, "scope": scope, "source": LIMIT_SOURCE}


def classify_error(err) -> str:
    """TurnError(`{message, codexErrorInfo}`) → 질의 오류 분류 코드. codexErrorInfo 를 먼저 보고, 없거나 모르면 문구 분류(문구는 남기지 않는다)."""
    err = err if isinstance(err, dict) else {}
    code = info_code(err.get("codexErrorInfo"))
    msg = err.get("message") if isinstance(err.get("message"), str) else ""
    if "invalid_json_schema" in msg.lower() or "invalid schema for response_format" in msg.lower():
        return E_ADAPTER_SCHEMA
    if code in _LIMIT_INFO:
        return E_RATE_LIMITED
    if code == "unauthorized":
        return E_AUTH_REQUIRED
    if code in _NET_INFO:
        return E_TRANSIENT_NETWORK
    if code == "contextWindowExceeded":
        return "context_window_exceeded"
    return classify_message(msg)


# ---------------------------------------------------------------- JSON-RPC 연결(공유 프로세스)
class RpcError(Exception):
    def __init__(self, code, message=""):
        super().__init__(f"rpc error {code}")
        self.code = code
        self.rpc_message = str(message or "")[:200]


class ServerGone(Exception):
    """app-server 프로세스가 끝났거나 연결이 닫혔다."""


class AppServer:
    """app-server 프로세스 하나와 그 위의 JSON-RPC. 응답은 id 로, 알림·서버 요청은 `threadId` 로 수신함에 나눈다(없으면 전역 처리)."""

    def __init__(self, popen, *, on_global=None, idle_s: float = IDLE_S, clock=time.monotonic, tmp_root=None):
        self.popen = popen
        self.tmp_root = tmp_root
        self.home = None
        self.on_global = on_global          # threadId 없는 알림(rateLimits 등)을 받는 함수
        self.idle_s = idle_s
        self.clock = clock
        self.proc = None
        self.lock = threading.Lock()
        self.wlock = threading.Lock()
        self.next_id = 1
        self.pending: dict = {}             # id → [Event, 응답]
        self.subs: dict = {}                # threadId → queue
        self.orphans: dict = {}             # 아직 구독하지 않은 threadId → 알림 목록
        self.active = 0
        self.last_used = clock()
        self.dead = True
        self.default_model = None
        self.default_effort: dict = {}      # 모델 id → 기본 깊이
        self.bad_lines = 0
        self.stderr_len = 0
        self.started_ms = None
        self.last_rates = None              # 마지막 account/rateLimits/updated(한도 오류의 리셋 시각을 읽는다)

    # ---- 시작·종료
    def start(self) -> None:
        """프로세스를 띄우고 initialize·initialized·model/list 를 마친다. 실패는 예외(FileNotFoundError·OSError·ServerGone·RpcError)."""
        kw = {"creationflags": _CREATE_NO_WINDOW} if sys.platform == "win32" else {}
        t0 = self.clock()
        self.home = tempfile.mkdtemp(prefix="wask-appsrv-", dir=self.tmp_root)     # 프로세스 작업 폴더(빈 폴더. 프로젝트 설정을 읽지 않게)
        self.proc = self.popen(process_argv(), cwd=self.home, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **kw)
        self.dead = False
        self.pending, self.subs, self.orphans = {}, {}, {}
        threading.Thread(target=self._read, args=(self.proc,), daemon=True, name="wask-appsrv-rd").start()
        threading.Thread(target=self._drain_err, args=(self.proc,), daemon=True, name="wask-appsrv-err").start()
        try:
            self.request("initialize", {"clientInfo": {"name": "wask", "title": None, "version": "0"},
                                        "capabilities": {"experimentalApi": True, "optOutNotificationMethods": list(OPT_OUT)}})
            self.notify("initialized")
            try:
                models = self.request("model/list", {})
            except RpcError:
                models = None
            for m in (models or {}).get("data") or []:
                if not isinstance(m, dict) or not isinstance(m.get("id"), str):
                    continue
                if isinstance(m.get("defaultReasoningEffort"), str):
                    self.default_effort[m["id"]] = m["defaultReasoningEffort"]
                if m.get("isDefault") and self.default_model is None:
                    self.default_model = m["id"]
        except BaseException:
            self.close()
            raise
        self.started_ms = int((self.clock() - t0) * 1000)
        self.last_used = self.clock()

    def alive(self) -> bool:
        p = self.proc
        if self.dead or p is None:
            return False
        try:
            return p.poll() is None
        except Exception:
            return False

    def close(self) -> None:
        self.dead = True
        p, self.proc = self.proc, None
        if p is not None:
            try:
                p.stdin.close()
            except Exception:
                pass
            try:
                p.kill()            # runtime 이 주는 프로세스는 JobPopen: job 전체(MCP 자식 포함)를 끝낸다
            except Exception:
                pass
            kill_tree(p)
        if self.home:
            shutil.rmtree(self.home, ignore_errors=True)
            self.home = None
        self._fail_all()

    def _fail_all(self) -> None:
        for slot in list(self.pending.values()):
            slot[1] = ServerGone()
            slot[0].set()
        for q in list(self.subs.values()):
            q.put(None)

    # ---- 읽기
    def _drain_err(self, proc) -> None:
        try:
            while True:
                chunk = proc.stderr.read(4096)
                if not chunk:
                    break
                self.stderr_len += len(chunk)       # 내용은 남기지 않는다(경로·계정 문구가 섞일 수 있다)
        except Exception:
            pass
        _close_quietly(proc.stderr)

    def _read(self, proc) -> None:
        try:
            for raw in proc.stdout:
                try:
                    msg = json.loads(raw.decode("utf-8", "replace") if isinstance(raw, bytes) else raw)
                except ValueError:
                    self.bad_lines += 1             # 잘린 줄·JSON 이 아닌 줄은 건너뛴다
                    continue
                if isinstance(msg, dict):
                    self._dispatch(msg)
        except Exception:
            pass
        _close_quietly(proc.stdout)                  # 읽기가 끝난 뒤에만 닫는다(읽는 중에 닫으면 막힐 수 있다)
        if self.proc is proc:
            self.dead = True
            self._fail_all()

    def _dispatch(self, msg: dict) -> None:
        method = msg.get("method")
        if method is None and "id" in msg:              # 응답
            slot = self.pending.pop(msg.get("id"), None)
            if slot is not None:
                err = msg.get("error")
                slot[1] = RpcError(err.get("code") if isinstance(err, dict) else None, err.get("message") if isinstance(err, dict) else "") \
                    if err is not None else msg.get("result")
                slot[0].set()
            return
        if not isinstance(method, str):
            return
        params = msg.get("params") if isinstance(msg.get("params"), dict) else {}
        tid = params.get("threadId")
        if tid is None and isinstance(params.get("thread"), dict):
            tid = params["thread"].get("id")
        if not isinstance(tid, str):
            if "id" in msg:                              # threadId 없는 서버 요청: 응답해야 멈추지 않는다
                self.respond_error(msg["id"], -32601, "unsupported")
            else:
                if method == "account/rateLimits/updated":
                    self.last_rates = params
                if self.on_global is not None:
                    try:
                        self.on_global(method, params)
                    except Exception:
                        pass
            return
        q = self.subs.get(tid)
        if q is not None:
            q.put(msg)
            return
        if "id" in msg:                                  # 구독자가 없는 thread 의 서버 요청은 거부한다
            self.respond_error(msg["id"], -32601, "no subscriber")
            return
        box = self.orphans.setdefault(tid, [])
        if len(box) < ORPHAN_KEEP:
            box.append(msg)
        if len(self.orphans) > 16:                       # 오래된 고아 thread 는 버린다
            self.orphans.pop(next(iter(self.orphans)), None)

    # ---- 쓰기
    def _write(self, obj: dict) -> None:
        p = self.proc
        if p is None or self.dead:
            raise ServerGone()
        data = (json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8")
        try:
            with self.wlock:
                w = getattr(p.stdin, "buffer", p.stdin)
                w.write(data)
                w.flush()
        except (OSError, ValueError) as e:
            self.dead = True
            raise ServerGone() from e

    def request(self, method: str, params, timeout: float = RPC_TIMEOUT_S):
        with self.lock:
            rid = self.next_id
            self.next_id += 1
            slot = [threading.Event(), None]
            self.pending[rid] = slot
        self._write({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
        if not slot[0].wait(timeout):
            self.pending.pop(rid, None)
            raise ServerGone()
        if isinstance(slot[1], BaseException):
            raise slot[1]
        return slot[1]

    def notify(self, method: str, params=None) -> None:
        msg = {"method": method}
        if params is not None:
            msg["params"] = params
        self._write(msg)

    def respond(self, rid, result) -> None:
        try:
            self._write({"jsonrpc": "2.0", "id": rid, "result": result})
        except ServerGone:
            pass

    def respond_error(self, rid, code: int, message: str) -> None:
        try:
            self._write({"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}})
        except ServerGone:
            pass

    # ---- 구독
    def subscribe(self, tid: str) -> queue.Queue:
        q: queue.Queue = queue.Queue()
        for msg in self.orphans.pop(tid, []):
            q.put(msg)
        self.subs[tid] = q
        return q

    def unsubscribe(self, tid: str) -> None:
        self.subs.pop(tid, None)
        self.orphans.pop(tid, None)
        try:
            self.notify_request("thread/unsubscribe", {"threadId": tid})
        except ServerGone:
            pass

    def notify_request(self, method: str, params) -> None:
        """응답을 기다리지 않는 요청(정리용). 응답은 버린다."""
        with self.lock:
            rid = self.next_id
            self.next_id += 1
        self._write({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})

    def idle_expired(self) -> bool:
        return self.active == 0 and self.clock() - self.last_used > self.idle_s


def _close_quietly(stream) -> None:
    try:
        stream.close()
    except Exception:
        pass


# 공유 프로세스 모음: spawner(프로세스를 띄우는 주체) 하나에 프로세스 하나. 시험은 `shutdown_all()` 로 비운다.
_POOL: dict = {}
_POOL_LOCK = threading.Lock()
_REAPER: list = []


def _owner(popen):
    return getattr(popen, "__self__", popen)


def acquire(popen, *, on_global=None, idle_s: float = IDLE_S) -> AppServer:
    """살아 있는 공유 프로세스를 돌려준다(없거나 죽었으면 새로 띄운다). 돌려받은 쪽은 끝나면 `release` 를 부른다."""
    owner = _owner(popen)
    with _POOL_LOCK:
        ent = _POOL.get(id(owner))
        srv = ent[1] if ent is not None and ent[0] is owner else None
        if srv is not None and not srv.alive():
            srv.close()
            srv = None
        if srv is None:
            srv = AppServer(popen, on_global=on_global, idle_s=idle_s)
            srv.start()
            _POOL[id(owner)] = (owner, srv)
            _ensure_reaper()
        else:
            srv.popen = popen
            if on_global is not None:
                srv.on_global = on_global
        srv.active += 1
        srv.last_used = srv.clock()
        return srv


def release(srv: AppServer) -> None:
    with _POOL_LOCK:
        srv.active = max(0, srv.active - 1)
        srv.last_used = srv.clock()


def _reap_idle() -> None:
    with _POOL_LOCK:
        for key, (owner, srv) in list(_POOL.items()):
            if not srv.alive() or srv.idle_expired():
                srv.close()
                _POOL.pop(key, None)


def _ensure_reaper() -> None:
    if _REAPER and _REAPER[0].is_alive():
        return

    def loop():
        while True:
            time.sleep(5.0)
            try:
                _reap_idle()
            except Exception:
                pass
            with _POOL_LOCK:
                if not _POOL:
                    return
    th = threading.Thread(target=loop, daemon=True, name="wask-appsrv-idle")
    _REAPER[:] = [th]
    th.start()


def shutdown_all() -> None:
    """모든 공유 프로세스를 끝낸다(서비스 종료·시험 정리)."""
    with _POOL_LOCK:
        items = list(_POOL.values())
        _POOL.clear()
    for _owner_obj, srv in items:
        srv.close()


atexit.register(shutdown_all)


# ---------------------------------------------------------------- 알림 → 정규 이벤트
class EventParser:
    """thread 수신함의 메시지(알림) 하나를 정규 이벤트 목록으로. 서버 요청은 실행기가 따로 처리한다.
    위반(`violation`)이면 그 메시지에서 이벤트를 내지 않는다. 금지 항목의 내용 필드는 읽지 않는다."""

    def __init__(self, allowed_tools, model=None, n_tools: int = 0, aliases=None, *, schema: bool = False, dynamic: bool = False):
        self.allowed = frozenset(allowed_tools)
        self.aliases = dict(aliases or {})
        self.model, self.n_tools = model, n_tools
        self.schema, self.dynamic = schema, dynamic
        self.started: set = set()
        self.batches = 0
        self._new_batch = True
        self.answer_item = None             # 지금 쓰는 최종 답 항목 id(그 항목의 조각만 partial 로 낸다)
        self.last_message: str | None = None
        self.usage: dict | None = None
        self.completed = False
        self.failed: str | None = None
        self.error: dict | None = None      # 마지막 오류(TurnError)
        self.violation: str | None = None
        self.init_seen = False
        self.mcp: dict = {}                 # MCP 서버 이름 → 상태
        self.compose_marks = 0

    def feed(self, msg) -> list:
        m = msg.get("method") if isinstance(msg, dict) else None
        p = msg.get("params") if isinstance(msg, dict) and isinstance(msg.get("params"), dict) else {}
        if m == "thread/started":
            self.init_seen = True
            return [{"type": "session", "model": self.model, "n_tools": self.n_tools}]
        if m == "turn/started":
            self._new_batch = True
            return [{"type": "heartbeat"}]
        if m in ("item/started", "item/completed"):
            return self._item(m, p.get("item"))
        if m == "item/agentMessage/delta":
            if self.schema and self.answer_item is not None and p.get("itemId") == self.answer_item and isinstance(p.get("delta"), str):
                return [{"type": "partial", "delta": p["delta"]}]
            return [{"type": "heartbeat"}]
        if m in ("item/reasoning/summaryTextDelta", "item/reasoning/textDelta"):
            return [{"type": "thinking"}]
        if m == "thread/tokenUsage/updated":
            u = normalize_usage(p.get("tokenUsage"))
            if u is not None:
                self.usage = u
            return [{"type": "heartbeat"}]
        if m == "mcpServer/startupStatus/updated":
            name, st = p.get("name"), p.get("status")
            if isinstance(name, str) and _NAME_OK.match(name) and isinstance(st, str):
                if not (self.mcp.get(name) == "failed" and st == "starting"):
                    self.mcp[name] = st
            return [{"type": "heartbeat"}]
        if m == "error":
            if not p.get("willRetry") and isinstance(p.get("error"), dict):
                self.error = p["error"]
            return [{"type": "heartbeat"}]
        if m == "turn/completed":
            turn = p.get("turn") if isinstance(p.get("turn"), dict) else {}
            st = turn.get("status")
            if st == "completed":
                self.completed = True
            elif st == "interrupted":
                self.failed = "interrupted"
            else:
                err = turn.get("error") if isinstance(turn.get("error"), dict) else self.error
                self.error = err if isinstance(err, dict) else self.error
                self.failed = classify_error(self.error)
            return []
        return [{"type": "heartbeat"}]

    def _batch(self) -> int:
        if self._new_batch:
            self.batches += 1
            self._new_batch = False
        return self.batches

    def _item(self, phase: str, item) -> list:
        it = item if isinstance(item, dict) else {}
        kind = it.get("type")
        kind = kind.strip().lower() if isinstance(kind, str) else None
        done = phase == "item/completed"
        if kind == "websearch" and WEB_SEARCH in self.allowed:
            return self._web(done, it)
        if kind == "dynamictoolcall" and self.dynamic:
            return self._tool(done, it, canon_name(it.get("tool"), it.get("namespace")), it.get("success") is True and it.get("status") == "completed",
                              _content_text(it.get("contentItems")))
        if kind not in ALLOWED_ITEMS:
            self.violation = it.get("type") if isinstance(it.get("type"), str) and _NAME_OK.match(it["type"]) else "unknown_item"
            return []
        if kind == "mcptoolcall":
            server, tool = it.get("server"), it.get("tool")
            name = f"mcp__{server}__{tool}" if isinstance(server, str) and isinstance(tool, str) else ""
            ok = it.get("status") == "completed" and not it.get("error")
            return self._tool(done, it, name, ok, _mcp_body(it))
        if kind == "agentmessage":
            self._new_batch = True
            final = it.get("phase") in (None, "final_answer")
            if not done:
                if final and self.schema:
                    self.answer_item = it.get("id")
                    self.compose_marks += 1
                    return [{"type": "mark", "name": "compose_start"}]
                return [{"type": "heartbeat"}]
            if isinstance(it.get("text"), str) and final:
                self.last_message = it["text"]
            return [{"type": "heartbeat"}]
        if kind == "reasoning":
            self._new_batch = True
            return [{"type": "thinking"}]
        return [{"type": "heartbeat"}]       # userMessage, plan, contextCompaction

    def _tool(self, done: bool, it: dict, name: str, ok: bool, body: str) -> list:
        name = self.aliases.get(name, name)
        if name not in self.allowed:
            self.violation = "tool_outside_allowlist"
            return []
        tid = str(it.get("id") or name)
        out = []
        if tid not in self.started:
            self.started.add(tid)
            out.append({"type": "tool_start", "id": tid, "name": name, "input": it.get("arguments"), "batch": self._batch(), "answer": False})
        if done:
            out.append({"type": "tool_end", "id": tid, "name": name, "ok": bool(ok), "body": body, "body_kind": "full", "answer": False})
        return out

    def _web(self, done: bool, it: dict) -> list:
        if not done:
            return [{"type": "heartbeat"}]
        action = it.get("action") if isinstance(it.get("action"), dict) else {}
        fetch = action.get("type") in ("openPage", "findInPage") and WEB_FETCH in self.allowed
        name = WEB_FETCH if fetch else WEB_SEARCH
        if fetch:
            inp = {"url": action.get("url") if isinstance(action.get("url"), str) else it.get("query")}
        else:
            qs = action.get("queries")
            q = it.get("query") if isinstance(it.get("query"), str) and it.get("query") else (qs[0] if isinstance(qs, list) and qs else "")
            inp = {"query": q}
        tid = str(it.get("id") or f"web{self.batches + 1}")
        if tid in self.started:
            return [{"type": "heartbeat"}]
        self.started.add(tid)
        body = _web_body(it)
        return [{"type": "tool_start", "id": tid, "name": name, "input": inp, "batch": self._batch(), "answer": False},
                {"type": "tool_end", "id": tid, "name": name, "ok": True, "body": body, "body_kind": "full" if body else "none", "answer": False}]

    def mcp_view(self) -> list:
        return [{"name": n[:24], "status": "connected" if s == "ready" else s} for n, s in list(self.mcp.items())[:8]]

    def lost(self) -> list:
        return [n for n, s in self.mcp.items() if s == "failed"]


def _content_text(items) -> str:
    return "".join(str(c.get("text", "")) for c in items if isinstance(c, dict) and c.get("type") in ("inputText", "text")) \
        if isinstance(items, list) else ""


def _mcp_body(it: dict) -> str:
    err = it.get("error")
    if isinstance(err, dict) and err.get("message"):
        return str(err["message"])
    res = it.get("result")
    if isinstance(res, dict):
        text = _content_text(res.get("content"))
        if text:
            return text
        if res.get("structuredContent") is not None:
            try:
                return json.dumps(res["structuredContent"], ensure_ascii=False)
            except (TypeError, ValueError):
                return ""
    return ""


def final_event(parser: EventParser, schema, ms: int) -> dict:
    base = {"type": "final", "cost_usd": None, "ms": ms, "turns": parser.batches + 1}
    if parser.failed is not None:
        return {**base, "is_error": True, "subtype": parser.failed, "data": None, "text": None}
    text = parser.last_message
    if schema is not None:
        try:
            data = json.loads(text) if isinstance(text, str) else None
        except ValueError:
            data = None
        data = strip_nulls(data, schema)
        if not isinstance(data, dict) or not conforms(data, schema):
            return {**base, "is_error": True, "subtype": "bad_output", "data": None, "text": None}
        return {**base, "is_error": False, "subtype": "success", "data": data, "text": None}
    return {**base, "is_error": False, "subtype": "success", "data": None, "text": text or ""}


class _QueryHandle:
    """proc_holder 에 넣는 손잡이: `kill()` 은 공유 프로세스가 아니라 이 질의를 끊는다(turn/interrupt)."""

    def __init__(self, cancel):
        self.cancel = cancel

    def kill(self):
        self.cancel.cancel("killed")

    def poll(self):
        return None


# ---------------------------------------------------------------- 실행기
class CodexAppServerExecutor:
    """`codex app-server` 의 thread·turn 으로 질의 하나를 돈다. 도구 루프는 app-server 가 돈다(MCP 주입) 또는 우리가 도구를 실행한다(동적 도구, 실험)."""
    route_id = "codex_cli"
    caps = Capabilities(owns_tool_loop=True, structured="schema", partial=True, tool_events=True, web="client",
                        hard_isolation=False, cost="tokens")

    def __init__(self, popen=subprocess.Popen, *, clock=None, model: str | None = None, proc_holder: list | None = None, take_refusal=None,
                 blocked=None, on_violation=None, web_mcp: McpServer | None = None, effort: str | None = None, dynamic: bool | None = None,
                 tool_host_factory=None, on_rate_limits=None, idle_s: float = IDLE_S, interrupt_wait: float = INTERRUPT_WAIT_S, fallback=None):
        self.popen = popen
        self.fallback = fallback        # 인자 없이 부르면 exec 실행기를 돌려주는 함수(없으면 폴백하지 않는다)
        self.clock = clock or time.monotonic
        self.model = model
        self.proc_holder = proc_holder
        self.take_refusal = take_refusal
        self.blocked = blocked
        self.on_violation = on_violation
        self.web_mcp = web_mcp
        self.effort = effort
        self.dynamic = dynamic_enabled() if dynamic is None else bool(dynamic)
        self.tool_host_factory = tool_host_factory
        self.on_rate_limits = on_rate_limits
        self.idle_s = idle_s
        self.interrupt_wait = interrupt_wait

    @classmethod
    def for_runtime(cls, rt, *, route, model, proc_holder=None, effort=None):
        try:
            auth = rt.auth(route.id)
        except Exception:
            auth = None
        sp, loc = getattr(auth, "spawner", None), getattr(auth, "locator", None)
        if auth is None or sp is None or loc is None or not callable(getattr(auth, "block", None)):
            raise NotImplementedError("codex spawner unavailable")

        def on_violation(reason):
            auth.block(reason)
            try:
                rt.status.set(route.id, auth.blocked_status())
            except Exception:
                pass
        sink = getattr(rt, "codex_rate_limit_sink", None)

        def fallback():
            from wask.executors.codex_cli import CodexCliExecutor
            return CodexCliExecutor.for_runtime(rt, route=route, model=model, proc_holder=proc_holder, effort=effort)
        return cls(popen=sp.popen, model=model, proc_holder=proc_holder, take_refusal=getattr(sp, "take_refusal", None),
                   blocked=lambda: auth.blocked, on_violation=on_violation, web_mcp=web_mcp_from(rt), effort=effort,
                   tool_host_factory=getattr(rt, "tool_host_factory", None), on_rate_limits=sink() if callable(sink) else None,
                   fallback=fallback)

    # ---- 결과 조립
    @staticmethod
    def _extras(*, init_ms=None, result_ms=None, first_out_ms=None, usage=None, turns=0, parser=None, stderr_len=0, boot_stalled=False,
                killed=False, server_ms=None, limit=None) -> dict:
        timing = {"init_ms": init_ms, "result_ms": result_ms, "first_out_ms": first_out_ms, "msg_start_ms": [], "msgs": turns,
                  "mcp": parser.mcp_view() if parser is not None else [], "mcp_failed": len(parser.lost()) if parser is not None else 0,
                  "boot_stalled": bool(boot_stalled), "stderr_len": stderr_len, "exit": {"code": None, "killed": bool(killed)},
                  "transport": "appserver", "server_ms": server_ms}
        if parser is not None and parser.lost():
            timing["tool_lost"] = {"code": "mcp_startup_failed", "servers": parser.lost()[:8]}
        if usage is not None:
            timing["usage"] = usage
        if limit is not None:
            timing["limit"] = limit
        return {"timing": timing, "estimate": {"cost_usd": None, "turns": turns, "usage": usage or {}}, "exit_code": None}

    def _error(self, kind: str, message: str, detail: str | None = None, **kw) -> RunResult:
        res = RunResult("error", ErrorInfo(kind, message), self._extras(**kw))
        if detail:
            res.extras["timing"][ERR_DETAIL] = detail
        return res

    def _unavailable(self, message: str, **kw) -> RunResult:
        """app-server 를 쓸 수 없어 질의가 시작되지 못했다(폴백 대상). 표시는 `timing.unavailable`(폴백하지 않는 실행기는 그대로 오류로 낸다)."""
        res = self._error("no_result", message, **kw)
        res.extras["timing"]["unavailable"] = True
        return res

    def _fall_back(self, req, emit, cancel, failed: RunResult) -> RunResult:
        """exec 실행기로 같은 질의를 돈다. 실행기를 만들지 못하면 원래 오류를 낸다."""
        try:
            ex = self.fallback()
        except Exception:
            return failed
        if ex is None:
            return failed
        reason = failed.error.message if failed.error is not None else ""
        res = ex.run(req, emit, cancel)
        timing = res.extras.setdefault("timing", {})
        timing["transport"] = "exec"
        timing["fallback"] = {"from": "appserver", "reason": reason}
        return res

    def _on_global(self, method: str, params: dict) -> None:
        if method != "account/rateLimits/updated":
            return
        if self.on_rate_limits is not None:
            try:
                self.on_rate_limits(params)
            except Exception:
                pass

    # ---- 실행
    def run(self, req, emit, cancel) -> RunResult:
        if self.blocked is not None and self.blocked():
            return self._error("no_result", E_ISOLATION_VIOLATION)
        try:
            cfg = thread_config(req, self.web_mcp, self.dynamic)
            schema = to_strict(req.schema) if req.schema is not None else None
            base = instructions(req, self.web_mcp)
        except SchemaUnsupported:
            return self._error("no_result", E_SCHEMA_UNSUPPORTED)
        except (ValueError, OSError):
            return self._error("no_result", E_UNSUPPORTED)
        host = None
        if self.dynamic:
            if self.tool_host_factory is None:
                return self._error("no_result", E_UNSUPPORTED)
            try:
                host = self.tool_host_factory(self._dynamic_servers(req))
            except Exception:
                return self._error("no_result", E_UNSUPPORTED)
        try:
            res = self._run(req, emit, cancel, cfg, schema, base, host)
        finally:
            if host is not None:
                try:
                    host.close()
                except Exception:
                    pass
        if self.fallback is not None and res.end == "error" and res.extras.get("timing", {}).get("unavailable") and not cancel.cancelled:
            return self._fall_back(req, emit, cancel, res)
        return res

    def _dynamic_servers(self, req) -> tuple:
        wf = web_fetch_server(req, self.web_mcp)
        return tuple(req.mcp_servers) + ((wf,) if wf is not None else ())

    def _dynamic_specs(self, req, host) -> list:
        try:
            defs = list(host.list_tools(self._dynamic_servers(req)))
        except Exception:
            defs = []
        wf = web_fetch_server(req, self.web_mcp)
        want = set(req.tools) | ({f"mcp__{wf.name}__{WEB_MCP_TOOL}"} if wf is not None and WEB_FETCH in req.tools else set())
        return [{"type": "function", "name": dynamic_name(d.name), "description": d.description, "inputSchema": d.input_schema} for d in defs if d.name in want]

    def _spawn_error(self, e: BaseException) -> RunResult:
        code = None
        if callable(self.take_refusal):
            try:
                code = self.take_refusal()
            except Exception:
                code = None
        code = code or getattr(e, "code", None)
        if isinstance(e, FileNotFoundError) or code in SPAWN_REFUSALS:
            return self._error("not_found", code if code in SPAWN_REFUSALS else E_CLI_MISSING)
        return self._unavailable("no result (app-server start failed)")

    def _run(self, req, emit, cancel, cfg, schema, base, host) -> RunResult:
        if req.workdir is None:             # 작업 폴더는 하네스가 준다. 없으면 빈 임시 폴더
            tmp = tempfile.mkdtemp(prefix="wask-codex-")
            try:
                return self._run_in(req, emit, cancel, cfg, schema, base, host, tmp)
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
        return self._run_in(req, emit, cancel, cfg, schema, base, host, str(req.workdir))

    def _run_in(self, req, emit, cancel, cfg, schema, base, host, workdir: str) -> RunResult:
        clock = self.clock
        t0 = clock()
        emit({"type": "mark", "name": "spawn"})
        try:
            srv = acquire(self.popen, on_global=self._on_global, idle_s=self.idle_s)
        except (OSError, ServerGone, RpcError) as e:
            return self._spawn_error(e)
        handle = _QueryHandle(cancel)
        if self.proc_holder is not None:
            self.proc_holder.append(handle)
        tools = [t for t in req.tools if isinstance(t, str)]
        fetch = web_fetch_server(req, self.web_mcp)
        allowed = {t for t in tools if t.startswith("mcp__") or t in (WEB_SEARCH, WEB_FETCH)}
        model = req.model or self.model or srv.default_model
        effort = self.effort or srv.default_effort.get(model or "")
        parser = EventParser(allowed, model=model, n_tools=len(tools), aliases={f"mcp__{fetch.name}__{WEB_MCP_TOOL}": WEB_FETCH} if fetch else None,
                             schema=req.schema is not None, dynamic=host is not None)
        tid = turn_id = None
        first_ms = init_ms = result_ms = None
        final = None
        killed = False
        dyn_calls = 0
        dyn_cap = req.max_turns if isinstance(req.max_turns, int) and req.max_turns > 0 else DYNAMIC_MAX_CALLS
        common = {}
        try:
            params = {"ephemeral": True, "cwd": workdir, "sandbox": "read-only",
                      "approvalPolicy": "never", "baseInstructions": base, "config": cfg, "serviceName": "wask"}
            if model:
                params["model"] = model
            if host is not None:
                params["dynamicTools"] = self._dynamic_specs(req, host)
            try:
                res = srv.request("thread/start", params)
                tid = (res or {}).get("thread", {}).get("id") if isinstance(res, dict) else None
                if not isinstance(tid, str):
                    raise ServerGone()
                inbox = srv.subscribe(tid)
                tparams = {"threadId": tid, "input": [{"type": "text", "text": req.prompt}]}
                if schema is not None:
                    tparams["outputSchema"] = schema
                if effort:
                    tparams["effort"] = effort
                tres = srv.request("turn/start", tparams)
                turn_id = ((tres or {}).get("turn") or {}).get("id") if isinstance(tres, dict) else None
            except RpcError as e:
                kind = classify_message(e.rpc_message)
                if kind == "turn_failed":           # 분류할 수 없는 거절(실험 API 거절·버전 불일치 등): 질의는 시작되지 않았다
                    return self._unavailable("no result (app-server rejected)", parser=parser)
                return self._error("no_result", kind, parser=parser)
            except ServerGone:
                return self._unavailable("no result (app-server exited)", parser=parser)

            interrupted_at = None

            def interrupt(_reason=None):
                if turn_id:
                    try:
                        srv.notify_request("turn/interrupt", {"threadId": tid, "turnId": turn_id})
                    except ServerGone:
                        pass
            cancel.on_cancel(interrupt)
            while True:
                try:
                    msg = inbox.get(timeout=POLL_S)
                except queue.Empty:
                    msg = False
                if cancel.cancelled and interrupted_at is None:
                    interrupted_at = clock()
                if interrupted_at is not None and clock() - interrupted_at > self.interrupt_wait:
                    break
                if msg is False:
                    continue
                if msg is None:                     # 프로세스가 끝났다
                    break
                if first_ms is None:
                    first_ms = int((clock() - t0) * 1000)
                    emit({"type": "mark", "name": "first_output"})
                if "id" in msg and isinstance(msg.get("method"), str):     # 서버 요청
                    ok, n = self._server_request(srv, msg, parser, host, dyn_calls, dyn_cap)
                    dyn_calls += n
                    if not ok:
                        break
                    continue
                evs = parser.feed(msg)
                if parser.violation:
                    break
                if parser.init_seen and init_ms is None:
                    init_ms = int((clock() - t0) * 1000)
                if interrupted_at is None:
                    for cev in evs:
                        emit(cev)
                if parser.completed or parser.failed is not None:
                    if interrupted_at is None and not cancel.cancelled:
                        result_ms = int((clock() - t0) * 1000)
                        final = final_event(parser, req.schema, result_ms)
                        emit(final)
                    break
            violated = parser.violation
            killed = bool(violated)
            limit = limit_view((parser.error or {}).get("codexErrorInfo"), srv.last_rates) if parser.failed == E_RATE_LIMITED else None
            common = dict(init_ms=init_ms, result_ms=result_ms, first_out_ms=first_ms, usage=parser.usage, parser=parser,
                          turns=parser.batches + 1 if final is not None else 0, stderr_len=srv.stderr_len, killed=killed,
                          boot_stalled=bool(cancel.reason in CANCEL_STALL_REASONS and init_ms is None), server_ms=srv.started_ms, limit=limit)
            if violated:
                srv.close()                         # 공유 프로세스라도 격리를 우선한다(경로는 곧 차단된다)
                if self.on_violation is not None:
                    try:
                        self.on_violation(E_ISOLATION_VIOLATION)
                    except Exception:
                        pass
                return self._error("no_result", E_ISOLATION_VIOLATION, err_detail("item", violated), **common)
            if final is not None:           # 실패한 turn 도 final(is_error, 분류)로 끝난다(exec 경로와 같다). 한도는 timing 의 limit 에 실린다
                return RunResult("completed", None, self._extras(**common))
            if cancel.cancelled:
                return RunResult("cancelled", None, self._extras(**common))
            if parser.failed is not None:
                return self._error("no_result", parser.failed, **common)
            return self._error("no_result", "no result (app-server exited)", **common)
        finally:
            if tid is not None:
                try:
                    srv.unsubscribe(tid)
                except Exception:
                    pass
            release(srv)

    def _server_request(self, srv: AppServer, msg: dict, parser: EventParser, host, used: int, cap: int) -> tuple:
        """서버 요청에 응답한다. (계속할지, 쓴 동적 도구 호출 수). 명령·파일 승인 요청은 거부하고 위반으로 본다."""
        rid, m = msg.get("id"), msg.get("method")
        p = msg.get("params") if isinstance(msg.get("params"), dict) else {}
        if m in _DENY_REQUESTS:
            srv.respond(rid, _DENY_REQUESTS[m])
            parser.violation = "commandExecution" if "command" in m else "fileChange"
            return False, 0
        if m == "item/tool/call":
            name = canon_name(p.get("tool"), p.get("namespace"))
            canon = parser.aliases.get(name, name)
            if host is None or canon not in parser.allowed:
                srv.respond(rid, {"contentItems": [{"type": "inputText", "text": "허용되지 않은 도구입니다."}], "success": False})
                parser.violation = "tool_outside_allowlist"
                return False, 0
            if used >= cap:
                srv.respond(rid, {"contentItems": [{"type": "inputText", "text": "도구 호출 한도에 닿았다. 지금까지의 결과로 답한다."}], "success": False})
                return True, 1
            try:
                ok, body = host.call(name, p.get("arguments"), TOOL_TIMEOUT_S)
            except Exception:
                ok, body = False, "도구 호출 실패"
            srv.respond(rid, {"contentItems": [{"type": "inputText", "text": str(body or "")}], "success": bool(ok)})
            return True, 1
        if m == "mcpServer/elicitation/request":
            name = p.get("serverName")
            ours = isinstance(name, str) and any(t.startswith(f"mcp__{name}__") for t in parser.allowed | set(parser.aliases))
            srv.respond(rid, {"action": "accept", "content": {}, "_meta": None} if ours else {"action": "decline", "content": None, "_meta": None})
            return True, 0
        if m == "item/permissions/requestApproval":
            srv.respond(rid, {"permissions": {}, "scope": "turn"})
            return True, 0
        if m == "item/tool/requestUserInput":
            srv.respond(rid, {"answers": {}})
            return True, 0
        srv.respond_error(rid, -32601, "unsupported")
        return True, 0
