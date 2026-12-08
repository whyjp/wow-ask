"""실행기 계약(경계 1): 하네스가 실행기에 주는 요청과 받는 결과, 정규 이벤트의 모양.

하네스는 이 모듈의 `Executor` 와 정규 이벤트만 안다. CLI 인자, 원시 이벤트 형식, 프로세스 관리는 어댑터(claude_cli 등) 안에 있다.
이 패키지는 하네스 모듈(categories, grounding, prefetch, service 등)을 import 하지 않는다(test_executor_boundary 가 고정한다).

정규 이벤트(dict, `type` 키로 구분). 어댑터가 `emit(event)` 로 내보낸다. 원시 줄 하나는 정규 이벤트를 하나 이상 만든다.
    session       model, n_tools
    tool_start    id, name, input(원본), batch(같은 모델 메시지에서 함께 시작한 도구 묶음 번호, 답 전달 도구는 None), answer(bool)
    tool_end      id, name, ok, body(str 또는 None), body_kind("full" | "none"), answer(bool)
    text          text
    thinking
    partial       delta(구조화 답 JSON 조각)
    heartbeat     (내용 없음: 출력이 왔다는 사실만. 멈춤 판정 시계를 갱신한다)
    final         is_error, subtype, data, text, cost_usd, ms, turns
    schema_reject id, kind, input(거부된 시도의 입력)
    mark          name(spawn | first_output | compose_start)
`answer=True` 는 구조화 답을 전달하는 도구(StructuredOutput)다. 증거와 도구 수에는 세지 않지만 화면 이벤트에는 그대로 남는다.
"""
from __future__ import annotations

import re
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Protocol

# 웹 도구의 정규 이름과 wowweb(웹 문서 읽기 MCP 서버, wask/wowweb_mcp.py)의 이름. 어댑터가 제공자 쪽 이름(내장 검색 도구, wowweb 의 도구)을
# 이 이름으로 바꿔 내보내 하네스의 증거 수집·진행 표시·도구 집계가 Claude 경로와 같게 동작한다(docs/36a 6절 `web="client"`).
WEB_SEARCH = "WebSearch"
WEB_FETCH = "WebFetch"
WEB_MCP_NAME = "wowweb"
WEB_MCP_TOOL = "web_fetch"

EVENT_TYPES = ("session", "tool_start", "tool_end", "text", "thinking", "partial", "heartbeat", "final",
               "schema_reject", "mark")
CANCEL_ANSWERED = "accepted"       # 하네스가 답을 확정해 더 기다리지 않는다
CANCEL_STALLED = "stalled"         # 워치독이 멈춤을 판정했다
CANCEL_HARD_CAP = "hard_cap"       # 하드 상한을 넘었다
CANCEL_STALL_REASONS = (CANCEL_STALLED, CANCEL_HARD_CAP)

# 오류 상세(디버깅용 짧은 코드). 실패 결과의 `extras["timing"]["err_detail"]` 에만 싣는다(질의 기록·상세의 `timing` 으로 올라간다).
# 모양은 `<종류>:<이름>` 한 줄(`tool:` 허용 밖 도구 이름, `item:` 허용 밖 항목 형식). 인자·경로·질문·모델 출력은 담지 않는다.
ERR_DETAIL = "err_detail"
ERR_DETAIL_NAME_MAX = 64
_DETAIL_BAD = re.compile(r"[^A-Za-z0-9._:\-]")


def err_detail(kind: str, name) -> str | None:
    """`<종류>:<이름>` 오류 상세. 이름은 `ERR_DETAIL_NAME_MAX` 자까지, 영숫자와 `._-:` 외 문자는 `?` 로 바꾼다. 문자열이 아니거나 비면 None."""
    if not isinstance(name, str) or not name:
        return None
    return f"{kind}:{_DETAIL_BAD.sub('?', name[:ERR_DETAIL_NAME_MAX])}"


@dataclass(frozen=True)
class McpServer:
    """실행기에 붙일 MCP 서버. command 가 있으면 stdio, url 만 있으면 http."""
    name: str
    command: str = ""
    args: tuple = ()
    url: str = ""
    env: tuple = ()                # 자식 프로세스에 줄 환경 변수 (이름, 값) 쌍(stdio 만, 비어 있으면 설정에 넣지 않는다)


def web_mcp_from(rt) -> McpServer | None:
    """runtime 의 경로 계산(`rt.paths.mcp_command("wowweb_mcp")`, 덕 타이핑)으로 wowweb(웹 문서 읽기) 서버 설정을 만든다.
    없거나 실패하면 None: 그 어댑터는 `WebFetch` 를 제공하지 않는다."""
    mk = getattr(getattr(rt, "paths", None), "mcp_command", None)
    if not callable(mk):
        return None
    try:
        cfg = mk("wowweb_mcp")
        return McpServer(WEB_MCP_NAME, command=str(cfg["command"]), args=tuple(str(a) for a in cfg.get("args", ())),
                         env=tuple((str(k), str(v)) for k, v in (cfg.get("env") or {}).items()))
    except Exception:
        return None


@dataclass(frozen=True)
class RunRequest:
    system: str                    # 하네스가 조립한 시스템 프롬프트. 실행기는 바이트를 바꾸지 않는다
    prompt: str                    # [캐릭터]·[질문]·사전 조회 블록·스레드 블록
    tools: tuple = ()              # 허용 도구 이름(순서 유지): WebSearch, WebFetch, mcp__<서버>__<도구>
    mcp_servers: tuple = ()        # McpServer 목록(붙일 순서)
    schema: dict | None = None     # 구조화 답 스키마
    model: str | None = None
    tier: str = "deep"             # deep | fast | salvage | verify | judge
    max_turns: int | None = None
    budget_usd: float | None = None
    hard_cap_s: float | None = None
    tool_timeout_s: float | None = None
    workdir: Path | None = None


class CancelToken:
    """하네스(워치독, 서비스)가 끊고 실행기가 듣는다. 첫 사유만 남긴다."""

    def __init__(self):
        self._lock = threading.Lock()
        self._cbs: list = []
        self.reason: str | None = None

    @property
    def cancelled(self) -> bool:
        return self.reason is not None

    def cancel(self, reason: str) -> None:
        with self._lock:
            if self.reason is not None:
                return
            self.reason = reason
            cbs = list(self._cbs)
        for fn in cbs:
            try:
                fn(reason)
            except Exception:
                pass

    def on_cancel(self, fn: Callable[[str], None]) -> None:
        with self._lock:
            self._cbs.append(fn)
            reason = self.reason
        if reason is not None:
            try:
                fn(reason)
            except Exception:
                pass


@dataclass(frozen=True)
class ErrorInfo:
    kind: str                      # not_found | no_result
    message: str                   # 하네스 결과의 error 문자열 그대로(시험이 이 문구를 본다)


@dataclass
class RunResult:
    end: str                       # completed | cancelled | error
    error: ErrorInfo | None = None
    extras: dict = field(default_factory=dict)   # 어댑터 계측: timing(dict), estimate(dict). 하네스는 해석하지 않고 timing 에 싣는다


@dataclass(frozen=True)
class Capabilities:
    owns_tool_loop: bool           # True: CLI 가 도구 루프를 돈다
    structured: str                # "schema" | "text"
    partial: bool                  # 구조화 답의 증분이 온다
    tool_events: bool              # 도구 시작·결과가 호출마다 이벤트로 온다
    web: str                       # "client" | "none". client: 어댑터가 WebSearch·WebFetch 를 제공한다(요청의 도구 목록에 있을 때). none: 하네스가 웹 도구를 요청에서 뺀다
    hard_isolation: bool           # 셸·파일 도구가 모델에게 보이지 않는다
    cost: str                      # "usd" | "tokens" | "none"


class Executor(Protocol):
    route_id: str
    caps: Capabilities

    def run(self, req: RunRequest, emit: Callable[[dict], None], cancel: CancelToken) -> RunResult:
        """호출 스레드를 막는다. 정규 이벤트를 emit 으로 내보내고, 취소 요청(cancel)을 들으며, 끝나면 RunResult 를 돌려준다."""
        ...
