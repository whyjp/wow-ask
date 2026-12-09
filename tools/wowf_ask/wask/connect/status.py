"""경로 상태(docs/36e 2.2)와 인증 공급자 계약, 상태 캐시.

인증 공급자(`BaseAuth` 를 이은 클래스, Route 의 `auth_impl`)는 경로 하나의 로그인 상태 확인·로그인 시작·로그아웃을 맡는다.
B2(claude.cli), B3a(claude.oauth), B5(codex.cli), B6(gemini.agy)가 자기 모듈에서 메서드를 덮어쓴다. 덮어쓰지 않은 메서드는
"아직 준비되지 않음"(`not_implemented`)으로 거부하고, 상태는 `unknown` 이다(질의를 막지 않는다).

상태 캐시: CLI 경로의 로그인 상태는 파일에 저장하지 않는다(36b 4절). 메모리에만 두고 TTL 300초, 확인은 Route 당 10초에 1회.
`GET /api/providers` 는 캐시만 읽고 서브프로세스를 띄우지 않는다. 캐시가 알 수 없음으로 방치되지 않게 서비스가 도는 동안
`ConnectRuntime.start_status_keeper` 가 TTL 보다 짧은 간격으로 상태를 다시 확인한다(docs/36e 2.2절).
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field, replace

from wask.connect.errors import ConnectError

STATES = ("not_installed", "version_unsupported", "logged_out", "logging_in", "logged_in", "expiring", "expired",
          "unknown", "policy_blocked", "unavailable", "rate_limited")
# unavailable: 이 빌드에서 쓸 수 없음(사유는 reason, 예 adapter_missing). rate_limited: 마지막 질의가 사용 한도에 걸렸다
# (질의 결과로만 생기고 Gate 는 막지 않는다. reason 은 한도 사유 코드, message 는 "한도 도달 · <리셋>", resets_at 은 리셋 시각.
# resets_at 이 있으면 그 시각까지 TTL 로 사라지지 않고, 지나면 unknown 이다. 리셋을 모르면 TTL 이 지나거나 다음 확인에서 바뀐다)
TTL_S = 300.0
CHECK_MIN_INTERVAL_S = 10.0


@dataclass(frozen=True)
class RouteStatus:
    state: str = "unknown"
    version: str | None = None          # CLI 버전 문자열(표시용, 숫자와 점만)
    expires_at: int | None = None       # 로그인 만료 시각(epoch 초)
    checked_at: float | None = None     # 확인한 시각(epoch 초). None 이면 확인한 적 없음
    env_keys: tuple = ()                # 환경에 있어 실행 때 빼는 인증 변수의 **이름**(값 없음)
    notes: tuple = ()                   # 경고 코드(예: version_above_tested). 실행은 막지 않는다
    reason: str | None = None           # state 의 사유 코드(예: unavailable 의 adapter_missing)
    message: str | None = None          # 사유의 사용자 문구(한국어 한 줄)
    resets_at: int | None = None        # rate_limited 의 리셋 시각(epoch 초, 모르면 None)

    def view(self) -> dict:
        return {"state": self.state, "reason": self.reason, "message": self.message, "version": self.version,
                "expires_at": self.expires_at, "checked_at": self.checked_at, "env_keys": list(self.env_keys),
                "notes": list(self.notes), "resets_at": self.resets_at}


@dataclass
class AuthContext:
    """인증 공급자가 받는 의존. runtime 이 만든다. 필드는 묶음이 필요한 것을 더해도 된다(기본값 필수)."""
    paths: object = None                 # wask_paths.Paths(쓰기 위치: vault 는 paths.write_root / "vault")
    settings: object = None              # SettingsStore(읽기만. 쓰기는 API 가 한다)
    clock: object = time.time
    environ: dict = field(default_factory=dict)
    locate: object = None                # B2: CliLocator
    spawn: object = None                 # B2: popen·runner 래퍼
    terminal: object = None              # B2: 터미널 열기 함수
    open_browser: object = None          # B3a: webbrowser.open 대체(시험은 가짜)
    status_cache: object = None          # 상태 캐시(StatusCache). runtime 이 채운다. 로그인 프로세스가 끝난 뒤 확정한 상태를 쓰는 공급자가 쓴다


class BaseAuth:
    """인증 공급자 계약. 메서드 반환 모양은 API 응답에 그대로 쓰인다(docs/36e 6.1).

    - status() -> RouteStatus. 서브프로세스를 띄울 수 있다(상태 캐시만 부른다).
    - login() -> {"kind": "terminal", "command": str} 또는 {"kind": "browser", "login_id", "receive": "loopback"|"paste"|"acp", "expires_at"}.
      보조 방식이 있는 공급자는 `login_modes` 를 밝히고 `login(mode=...)` 를 받는다(gemini.agy 의 "code").
      거부는 ConnectError(409 login_in_progress, 409 not_installed, 501 terminal_unavailable{command} 등).
    - login_state(login_id) -> {"state", "error_code"?} 또는 None(없는 흐름). 상태: awaiting_browser, awaiting_code, exchanging,
      succeeded, failed, cancelled, timeout.
    - login_code(login_id, code) -> {"state": "exchanging"}. login_cancel(login_id) -> {"state": "cancelled"}.
    - logout() -> oauth {"revoked": bool|None, "deleted": bool}, CLI {"kind": "terminal", "command": str}.
    - list_models(timeout) -> str | None. API 로 모델 목록을 받는 Route(`model_tiers.Rule.fetch == "api"`, claude.oauth)만 채운다: 저장된 자격 증명으로
      Models API(`GET /v1/models`)를 불러 응답 본문(JSON 문자열)을 돌려주고, 못 받으면 None. 토큰·요청 헤더를 로그·예외 문구·반환값에 넣지 않는다
      (모델 id·표시명·출시 시각만 `model_cache.json` 에 저장된다). 기본은 None(조회하지 않는다).
    """
    route_id: str = ""
    auto_check: bool = True       # 서비스가 주기·시작 때 `status()` 를 불러도 되는가. 모델 호출이 드는 공급자(gemini.agy)는 False 로 두고 `renew()` 를 쓴다

    def __init__(self, ctx: AuthContext):
        self.ctx = ctx

    def status(self) -> RouteStatus:
        return RouteStatus("unknown", checked_at=self.ctx.clock() if callable(self.ctx.clock) else None)

    def renew(self) -> RouteStatus | None:
        """`auto_check` 가 False 인 공급자의 비용 없는 갱신(모델 호출 없음). 이미 연결 확인된 경로의 상태를 TTL 이 지나기 전에 다시 쓴다.
        갱신할 수 없으면 None(상태를 건드리지 않는다). 기본은 None."""
        return None

    def login(self) -> dict:
        raise ConnectError(501, "not_implemented")

    def login_state(self, login_id: str) -> dict | None:
        return None

    def login_code(self, login_id: str, code: str) -> dict:
        raise ConnectError(501, "not_implemented")

    def login_cancel(self, login_id: str) -> dict:
        raise ConnectError(501, "not_implemented")

    def logout(self) -> dict:
        raise ConnectError(501, "not_implemented")

    def in_progress(self) -> bool:
        """로그인 흐름이 진행 중인가(카드의 login.in_progress)."""
        return False

    def list_models(self, timeout: float) -> str | None:
        return None


class StatusCache:
    """Route 별 마지막 상태. get 은 읽기만 하고, check 는 공급자를 부른다(Route 당 CHECK_MIN_INTERVAL_S 에 1회)."""

    def __init__(self, clock=time.time, ttl: float = TTL_S, min_interval: float = CHECK_MIN_INTERVAL_S, sticky=None):
        self.clock, self.ttl, self.min_interval = clock, ttl, min_interval
        self.sticky = sticky              # route_id -> bool: 연결 확인된 상태가 TTL 로 만료되지 않는 경로(서비스가 스스로 확인하지 않는 agy)
        self.lock = threading.Lock()
        self._st: dict = {}
        self._last_check: dict = {}

    def get(self, route_id: str) -> RouteStatus:
        """캐시 값. TTL 이 지났으면 unknown(확인 시각은 남긴다)."""
        with self.lock:
            st = self._st.get(route_id)
        if st is None:
            return RouteStatus()
        now = self.clock()
        if st.state == "rate_limited" and st.resets_at is not None:      # 리셋 시각까지 한도 상태를 유지하고, 지나면 다시 확인 전(unknown)
            return st if now < st.resets_at else replace(st, state="unknown", reason=None, message=None, resets_at=None)
        if st.checked_at is not None and now - st.checked_at > self.ttl and st.state != "logging_in":
            if st.state in ("logged_in", "expiring") and self._sticky(route_id):
                return st
            return replace(st, state="unknown")
        return st

    def _sticky(self, route_id: str) -> bool:
        try:
            return bool(self.sticky and self.sticky(route_id))
        except Exception:
            return False

    def peek(self, route_id: str) -> RouteStatus | None:
        """TTL·리셋 변환 없이 마지막으로 쓴 값(없으면 None). 주기 확인이 "원래 연결돼 있던 경로인가" 를 볼 때 쓴다."""
        with self.lock:
            return self._st.get(route_id)

    def set(self, route_id: str, st: RouteStatus) -> None:
        with self.lock:
            self._st[route_id] = st

    def invalidate(self, route_id: str) -> None:
        """그 Route 의 캐시와 최소 간격 기록을 지운다(로그아웃 뒤 등). 다음 get 은 unknown, 다음 check 는 바로 공급자를 부른다."""
        with self.lock:
            self._st.pop(route_id, None)
            self._last_check.pop(route_id, None)

    def check(self, route_id: str, auth: BaseAuth, force: bool = False) -> RouteStatus:
        """공급자의 status() 를 부른다. 최소 간격 안이면 캐시 값을 돌려준다(force 는 간격을 무시한다)."""
        now = self.clock()
        with self.lock:
            last = self._last_check.get(route_id)
            if not force and last is not None and now - last < self.min_interval:
                st = self._st.get(route_id)
                if st is not None:
                    return st
            self._last_check[route_id] = now
        try:
            st = auth.status()
        except ConnectError:
            raise
        except Exception:
            st = RouteStatus("unknown", checked_at=now)
        if st.checked_at is None:
            st = replace(st, checked_at=now)
        self.set(route_id, st)
        return st
