"""Route 매니페스트(docs/36e 2.1). 코드 상수이고 설정은 고르기(selection)와 끄기만 한다.

- 표시 순서는 사용자 지시 순서다(claude local, gemini, codex. 36e A-06). ChatGPT 로그인(SIWC, 36g)은 그 뒤다.
- `listed=False` 인 Route(`claude.oauth`)는 목록·화면·API 응답에 나오지 않는다. 선택·로그인·추론은 `ADAPTERS` 로 거부되고 서명 재료는 그대로다.
- `cache_id` 는 답 캐시 서명 `경로|모델|…` 의 경로 자리다. `claude.cli` 는 실행기의 `route_id`(`claude_cli`)를 그대로 쓴다
  (바꾸면 모든 답 캐시가 무효, A-02). 새 경로는 runtime 이 `ROUTE_SIG_FILES` 바이트 해시 8자를 `.` 뒤에 붙인다(A-03).
- `auth_impl`·`executor_impl` 은 `모듈:이름` 문자열이다. runtime 이 지연 import 한다. 각 묶음은 자기 모듈만 채운다.
- `ADAPTERS`: 이 빌드에 인증 어댑터가 없는 Route 를 막는 유일한 코드 스위치다. 경로를 고를 수 있는지는 어댑터 유무, 차단 스위치,
  연동 상태(`LINKED_STATES`)로 정한다(36e 2.4).
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass

ROUTE_ID_RE = re.compile(r"^[a-z]+\.[a-z]+$")


@dataclass(frozen=True)
class Route:
    id: str                 # "claude.cli"
    provider: str           # "anthropic" | "openai" | "google". 고지와 "한 질의 한 회사" 의 단위
    label: str              # 카드 제목
    auth: str               # "cli_web"(CLI 가 브라우저 OAuth 를 수행, 창 없는 자식. 받기 방식 loopback·paste 는 공급자가 정한다) | "oauth_pkce"
    auth_impl: str          # 인증 공급자 "wask.connect.claude_cli_auth:ClaudeCliAuth"
    executor_impl: str      # 실행기 "wask.executors.claude_cli:ClaudeCliExecutor"
    cache_id: str           # 답 캐시 경로 id. 새 경로는 runtime 이 해시 8자를 붙인다
    policy: str             # "default" | "experimental"
    selectable: bool        # 매니페스트 기준 활성 선택 가능 여부(False 면 선택 시점 거부 `not_eligible`)
    settings_provider: str  # settings.default_provider 값: "claude" | "codex" | "gemini"
    notice: str | None      # 선택 전에 확인을 받을 고지 종류: "risk" | "transfer" | None
    hard_isolation: bool    # 준 도구만 모델에게 보이는가(카드 안내용)
    listed: bool = True     # False 면 설정 화면·경로 목록·API 응답(providers, readiness, usage)에 나오지 않는다. Gate·서명 재료는 그대로다


ROUTES: tuple = (
    Route(id="claude.oauth", provider="anthropic", label="Claude · 구독 로그인(OAuth)", auth="oauth_pkce",
          auth_impl="wask.connect.claude_oauth_auth:ClaudeOAuthAuth", executor_impl="wask.executors.loop:LoopExecutor",
          cache_id="claude_oauth", policy="experimental", selectable=True, settings_provider="claude", notice="risk",
          hard_isolation=True, listed=False),
    Route(id="claude.cli", provider="anthropic", label="Claude · 로컬 CLI", auth="cli_web",
          auth_impl="wask.connect.claude_cli_auth:ClaudeCliAuth", executor_impl="wask.executors.claude_cli:ClaudeCliExecutor",
          cache_id="claude_cli", policy="default", selectable=True, settings_provider="claude", notice=None,
          hard_isolation=True),
    Route(id="gemini.agy", provider="google", label="Gemini · Antigravity", auth="cli_web",
          auth_impl="wask.connect.agy_auth:AgyAuth", executor_impl="wask.executors.agy_cli:AgyCliExecutor",
          cache_id="gemini_agy", policy="default", selectable=True, settings_provider="gemini", notice="transfer",
          hard_isolation=False),
    Route(id="codex.cli", provider="openai", label="OpenAI · Codex", auth="cli_web",
          auth_impl="wask.connect.codex_auth:CodexAuth", executor_impl="wask.executors.codex_cli:CodexCliExecutor",
          cache_id="codex_cli", policy="default", selectable=True, settings_provider="codex", notice="transfer",
          hard_isolation=False),
    # SIWC(Sign in with ChatGPT) 직접 호출(36g D1). 실호출 확인(36g W7)의 사용자 승인 전에는 ADAPTERS 가 False 다
    Route(id="openai.siwc", provider="openai", label="OpenAI · ChatGPT 로그인(SIWC)", auth="oauth_pkce",
          auth_impl="wask.connect.siwc_auth:SiwcAuth", executor_impl="wask.executors.openai_responses:SiwcLoopExecutor",
          cache_id="openai_siwc", policy="experimental", selectable=True, settings_provider="codex", notice="transfer",
          hard_isolation=True),
)
BY_ID: dict = {r.id: r for r in ROUTES}


# 기본으로 꺼 두고 환경 변수가 "1" 일 때만 켜는 Route(Route id → 환경 변수). 꺼져 있으면 어댑터가 없는 것과 같다(목록·선택·로그인·추론·사용량·상태 확인이 모두 막힌다).
# gemini.agy: `agy` 실행 때 콘솔 창이 잠깐 떠 게임 포커스를 빼앗는 현상이 있어 원인을 찾을 때까지 끈다(0.1.1). 개선 시험은 WASK_ENABLE_AGY=1 로 서비스를 띄워 한다.
OPT_IN: dict = {"gemini.agy": "WASK_ENABLE_AGY"}


def opted_out(route_id: str) -> bool:
    """기본 꺼짐 Route 인데 켜는 환경 변수가 없는가."""
    var = OPT_IN.get(route_id)
    return var is not None and os.environ.get(var) != "1"


def listed_routes() -> tuple:
    """사용자에게 보이는 Route(`listed`, 기본 꺼짐 Route 는 켠 경우만). 화면·API 의 경로 목록은 `ROUTES` 가 아니라 이것을 돈다."""
    return tuple(r for r in ROUTES if r.listed and not opted_out(r.id))


DEFAULT_ROUTE = "claude.cli"        # 선택이 없을 때 질의 경로(현행 동작, A-04)

# 답 캐시 서명의 경로 자리에 붙는 해시의 재료(전역 EPOCH_FILES 가 아니다. 어댑터가 바뀌면 그 경로의 답만 무효, A-03).
# claude.cli 는 없다(실행기 파일이 EPOCH_FILES 에 있고 cache_id 가 현행 그대로).
ROUTE_SIG_FILES: dict = {
    "claude.oauth": ("wask/executors/loop.py", "wask/executors/anthropic_messages.py", "wask/tool_host.py",
                     "wask/connect/oauth/adapters.py"),
    "codex.cli": ("wask/executors/codex_cli.py", "wask/executors/codex_appserver.py", "wask/wowweb_mcp.py"),
    "gemini.agy": ("wask/executors/agy_cli.py", "wask/wowweb_mcp.py"),
    "openai.siwc": ("wask/executors/loop.py", "wask/executors/openai_responses.py", "wask/tool_host.py",
                    "wask/connect/oauth/adapters.py", "wask/wowweb_mcp.py"),
}

# codex.cli 의 전송(docs/36a 4.3): appserver(`codex app-server` JSON-RPC, 기본) | exec(`codex exec --json`, 환경 변수 WASK_CODEX_TRANSPORT=exec).
# 전송은 같은 Route 의 실행 방식이라 새 Route 를 만들지 않는다. 답 캐시 서명의 경로 자리에는 기본이 아닌 전송 이름이 섞인다(`sig_variant`).
# app-server 를 시작하지 못하거나 거절하면 그 질의는 exec 로 돈다(실행기의 `fallback`, 36a 4.3).
CODEX_TRANSPORT_ENV = "WASK_CODEX_TRANSPORT"
CODEX_TRANSPORTS = ("appserver", "exec")
DEFAULT_CODEX_TRANSPORT = "appserver"
CODEX_APPSERVER_IMPL = "wask.executors.codex_appserver:CodexAppServerExecutor"


def codex_transport(environ=None) -> str:
    """codex.cli 의 전송. 환경 변수 값이 목록에 없으면 기본 appserver."""
    v = (os.environ if environ is None else environ).get(CODEX_TRANSPORT_ENV, "").strip().lower()
    return v if v in CODEX_TRANSPORTS else DEFAULT_CODEX_TRANSPORT


def executor_impl(route: Route, environ=None) -> str:
    """Route 의 실행기 `모듈:이름`. codex.cli 는 전송에 따라 고른다."""
    if route.id == "codex.cli" and codex_transport(environ) == "appserver":
        return CODEX_APPSERVER_IMPL
    return route.executor_impl


def sig_variant(route_id: str, environ=None) -> str:
    """답 캐시 서명 해시에 섞는 실행 방식 이름(기본 전송이면 빈 문자열: 서명 모양은 그대로)."""
    if route_id == "codex.cli" and codex_transport(environ) != DEFAULT_CODEX_TRANSPORT:
        return codex_transport(environ)
    return ""

# 이 빌드에 들어 있는 인증 어댑터(Route id → 있음 여부). False 인 Route 는 상태 `unavailable`(사유 `adapter_missing`)이고
# 선택·로그인·추론 세 시점 모두 Gate 가 거부한다. 어댑터가 붙으면 이 값 하나만 True 로 바꾼다.
ADAPTERS: dict = {
    "claude.oauth": False,      # (나) 어댑터는 사용자 판단 전까지 만들지 않는다(B3a 보류)
    "openai.siwc": True,        # 36g W7 실호출 확인(2026-12-09)을 마쳐 켠다. 되돌리려면 False(선택·로그인·추론이 adapter_missing 으로 막힌다)
}

# 연동이 끝난 상태(로그인 정보가 있고 지금 쓸 수 있다). 이 상태의 Route 만 카드의 `selectable` 이 참이다.
# 화면의 `LINKED_STATES`(dashboard/providers.js)와 같은 집합이다(만료됨 `expired` 는 다시 로그인해야 하므로 뺀다).
LINKED_STATES = frozenset({"logged_in", "expiring", "rate_limited"})

# 배지 코드(화면 문구는 FE 가 정한다): experimental 실험, recommended 권장, active 사용 중
BADGE_EXPERIMENTAL = "experimental"
BADGE_RECOMMENDED = "recommended"
BADGE_ACTIVE = "active"
RECOMMENDED = ("claude.cli",)       # A-07


def get(route_id) -> Route | None:
    return BY_ID.get(route_id) if isinstance(route_id, str) else None


def adapter_missing(route_id: str) -> bool:
    """이 빌드에 그 Route 의 인증 어댑터가 없는가."""
    return ADAPTERS.get(route_id) is False or opted_out(route_id)


def selectable(route: Route) -> bool:
    """매니페스트가 활성 경로 선택을 허용하는가. 어댑터·차단 스위치·고지는 Gate 가, 연동 상태는 `linked` 가 따로 본다."""
    return route.selectable


def linked(state) -> bool:
    """연동이 끝난 상태인가(`LINKED_STATES`)."""
    return state in LINKED_STATES


def badges(route: Route, active: bool) -> list:
    out = []
    if route.policy == "experimental":
        out.append(BADGE_EXPERIMENTAL)
    if route.id in RECOMMENDED:
        out.append(BADGE_RECOMMENDED)
    if active:
        out.append(BADGE_ACTIVE)
    return out


def login_kind(route: Route) -> str:
    return "browser" if route.auth in ("oauth_pkce", "cli_web") else "terminal"
