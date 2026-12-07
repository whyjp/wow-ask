"""`claude.cli` 인증 공급자(docs/36e 4.2, 36b 6.1). `claude auth status` 의 종료 코드와 authMethod·loginExpiresAt 만 읽는다.
로그인 `claude auth login`, 로그아웃 `claude auth logout`(K-05: 이름은 지시자의 조사 결과이고 이 PC 에서 실행해 확인하지 않았다 `[미검증]`).

- 상태: 찾기(`CliLocator`) → `--version` → `auth status`. 같은 자식 환경(인증 변수 없음)에서 돌고, 출력은 읽은 뒤 버린다
  (이메일·조직·`configDirectory`·원문 모두 어디에도 남기지 않는다).
- 판정(`parse_status`): 종료 코드 0 과 `authMethod` `claude.ai` 만 구독 로그인이다. `none`(종료 코드 1)은 `logged_out`.
  `api_key`·`api_key_helper`·`oauth_token`·`third_party` 는 `policy_blocked`(구독 경로가 아니다). 그 밖의 값, 파싱 실패, 시간 초과는 `unknown`(막지 않는다).
  `loginExpiresAt` 이 지났으면 `expired`, 3일 안이면 `expiring`. 형식(ISO 8601 문자열, 초·밀리초 숫자)은 확인하지 못해 모두 받는다 `[미검증]`.
- 찾은 설치가 `.cmd`·`.bat`·확장자 없는 래퍼이면 상태·로그인은 그대로 되지만 질의는 spawn 이 거부한다. 상태의 `notes` 에 `cli_unsupported_install` 을 담는다.
- 로그인·로그아웃은 새 터미널 창에서 벤더 명령을 실행하고 우리 프로세스는 그 창에 연결하지 않는다(36b 5절). 창이 닫혔는지는 알 수 없으므로
  `in_progress()` 는 터미널을 연 뒤 `LOGIN_WINDOW_S` 동안, 또는 상태 확인이 로그인됨을 보기 전까지만 참이다(영구히 막지 않는다).
- 실패 뒤 재확인(36e 2.3): `should_recheck(res)` 로 대상을 고르고(`no result`·`exit N`), runtime 이 상태 캐시로 다시 확인한 `RouteStatus` 를
  `classify_failure(res, st)` 에 주면 `{"error_kind": …}` 또는 `{"hint": …}` 를 돌려준다(runtime 이 결과에 합친다).
"""
from __future__ import annotations

import json
import re
import threading
from datetime import datetime, timezone

from wask.connect import child_env, cli_locate, errors
from wask.connect.errors import ConnectError
from wask.connect.status import BaseAuth, RouteStatus

STATUS_ARGS = ("auth", "status")
LOGIN_ARGS = ("auth", "login")
LOGOUT_ARGS = ("auth", "logout")
DISPLAY_LOGIN = "claude auth login"
DISPLAY_LOGOUT = "claude auth logout"
EXPIRING_S = 3 * 86400                  # 만료 3일 전부터 expiring(36e 2.2)
LOGIN_WINDOW_S = 60.0                   # 터미널을 연 뒤 login.in_progress 로 보는 시간
SUBSCRIPTION = "claude.ai"
BLOCKED_METHODS = frozenset({"api_key", "api_key_helper", "oauth_token", "third_party"})
_METHOD_OK = re.compile(r"^[A-Za-z0-9_.-]{1,32}$")
NOTE_UNSUPPORTED_INSTALL = cli_locate.UNSUPPORTED_INSTALL     # status.notes: 찾은 설치(.cmd·.bat·확장자 없음)는 질의 경로가 쓸 수 없다(상태·로그인은 된다)
HINT_BARE = "bare_default_suspected"    # 36b 6.1: CLI 기본 동작 변경 의심(--bare 가 -p 의 기본값이 되면 구독 로그인을 못 읽는다)
_FAIL_TEXT = re.compile(r"^(no result|exit \d+)")


def parse_expiry(v) -> int | None:
    """`loginExpiresAt` → epoch 초. 숫자(초 또는 밀리초), 숫자 문자열, ISO 8601 문자열을 받는다. 못 읽으면 None."""
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, str):
        s = v.strip()
        if re.fullmatch(r"\d{9,16}(\.\d+)?", s):
            v = float(s)
        else:
            try:
                d = datetime.fromisoformat(s.replace("Z", "+00:00"))
            except ValueError:
                return None
            if d.tzinfo is None:
                d = d.replace(tzinfo=timezone.utc)
            return int(d.timestamp())
    if isinstance(v, (int, float)):
        x = float(v)
        if x != x or x <= 0 or x > 1e17:
            return None
        return int(x / 1000) if x > 1e11 else int(x)
    return None


def parse_status(returncode, stdout, now: float) -> tuple:
    """(state, expires_at). 출력에서 읽는 것은 `authMethod` 와 `loginExpiresAt` 뿐이다."""
    try:
        doc = json.loads(stdout) if isinstance(stdout, str) and stdout.strip() else None
    except ValueError:
        doc = None
    if not isinstance(doc, dict) or returncode not in (0, 1):
        return "unknown", None
    method = doc.get("authMethod")
    if not isinstance(method, str) or not _METHOD_OK.match(method):
        method = None
    exp = parse_expiry(doc.get("loginExpiresAt"))
    if returncode == 1:
        return ("logged_out", None) if method in (None, "none") else ("unknown", None)
    if method == "none":
        return "logged_out", None
    if method in BLOCKED_METHODS:
        return "policy_blocked", None
    if method != SUBSCRIPTION:
        return "unknown", None
    if exp is not None:
        if exp <= now:
            return "expired", exp
        if exp - now <= EXPIRING_S:
            return "expiring", exp
    return "logged_in", exp


class ClaudeCliAuth(BaseAuth):
    route_id = "claude.cli"

    def __init__(self, ctx):
        super().__init__(ctx)
        self._lock = threading.Lock()
        self._login_at: float | None = None

    def _now(self) -> float:
        c = self.ctx.clock
        return float(c()) if callable(c) else float(c)

    def _env_keys(self) -> tuple:
        return child_env.denied_names(self.ctx.environ)

    # ---------- 상태 ----------
    def status(self) -> RouteStatus:
        now = self._now()
        loc, sp = self.ctx.locate, self.ctx.spawn
        if loc is None or sp is None:           # 연결되지 않은 컨텍스트(시험)는 서브프로세스를 만들지 않는다
            return RouteStatus("unknown", checked_at=now)
        env_keys = self._env_keys()
        ins = loc.inspect(sp.probe)
        if ins.state == "not_installed":
            return RouteStatus("not_installed", checked_at=now, env_keys=env_keys)
        if ins.state != "ok":                   # version_unsupported, unknown(--version 을 읽지 못함)
            return RouteStatus(ins.state, ins.version, checked_at=now, env_keys=env_keys)
        pr = sp.probe(ins.located, STATUS_ARGS)
        state, exp = parse_status(pr.returncode, pr.stdout, now)
        if state == "logged_in":
            with self._lock:
                self._login_at = None
        notes = (("version_above_tested",) if ins.above_tested else ()) + ((NOTE_UNSUPPORTED_INSTALL,) if ins.unsupported_install else ())
        return _status(state, ins.version, exp, now, env_keys, notes=notes)

    # ---------- 로그인·로그아웃(터미널) ----------
    def _terminal(self, args: tuple, display: str) -> dict:
        loc, term = self.ctx.locate, self.ctx.terminal
        if loc is None:
            raise ConnectError(501, "not_implemented")
        located = loc.find()
        if located is None:
            raise ConnectError(409, "not_installed")
        if term is None:
            raise ConnectError(501, "terminal_unavailable", command=display)
        term((*located.argv, *args), display=display)       # 열 수 없으면 ConnectError(501, terminal_unavailable{command})
        return {"kind": "terminal", "command": display}

    def login(self) -> dict:
        out = self._terminal(LOGIN_ARGS, DISPLAY_LOGIN)
        with self._lock:
            self._login_at = self._now()
        return out

    def logout(self) -> dict:
        out = self._terminal(LOGOUT_ARGS, DISPLAY_LOGOUT)
        with self._lock:
            self._login_at = None
        return out

    def in_progress(self) -> bool:
        with self._lock:
            t = self._login_at
        if t is None:
            return False
        if self._now() - t >= LOGIN_WINDOW_S:
            with self._lock:
                self._login_at = None
            return False
        return True

    # ---------- 실패 뒤 재확인 ----------
    @staticmethod
    def should_recheck(res) -> bool:
        """질의 결과가 `no result`·`exit N` 으로 끝났고 아직 분류가 없으면 상태 명령을 다시 돌려 볼 가치가 있다."""
        if not isinstance(res, dict) or res.get("ok") or res.get("error_kind"):
            return False
        return bool(_FAIL_TEXT.match(str(res.get("error") or "")))

    @staticmethod
    def classify_failure(res, st: RouteStatus) -> dict:
        """다시 확인한 상태로 실패를 가른다. 로그아웃·만료 → auth_required(서킷·salvage 건너뜀), 정책 차단 → policy_blocked,
        로그인됨 → 분류 없음(알 수 없는 실행 오류)이고 `hint` 만 남긴다(CLI 기본 동작 변경 의심, 36b 6.1)."""
        state = getattr(st, "state", None)
        if state in ("logged_out", "expired"):
            return {"error_kind": errors.AUTH_REQUIRED}
        if state == "policy_blocked":
            return {"error_kind": errors.POLICY_BLOCKED}
        if state in ("logged_in", "expiring"):
            return {"hint": HINT_BARE}
        return {}


def _status(state, version, exp, now, env_keys, notes=()) -> RouteStatus:
    """RouteStatus 생성. `notes` 필드는 B1 이 더했을 때만 채운다(없으면 생략)."""
    kw = dict(checked_at=now, env_keys=env_keys)
    if "notes" in getattr(RouteStatus, "__dataclass_fields__", {}):
        kw["notes"] = tuple(notes)
    return RouteStatus(state, version, exp, **kw)
