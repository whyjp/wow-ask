"""`claude.cli` 인증 공급자(docs/36e 4.2, 36b 6.1). `claude auth status` 의 종료 코드와 authMethod·loginExpiresAt 만 읽는다.
로그인 `claude auth login`, 로그아웃 `claude auth logout`(두 하위 명령은 `claude auth --help` 에 있다 `[관찰]`. 실행해 확인하지는 않았다 `[미검증]`, K-05).

- 상태: 찾기(`CliLocator`) → `--version` → `auth status`. 같은 자식 환경(인증 변수 없음)에서 돌고, 출력은 읽은 뒤 버린다
  (이메일·조직·`configDirectory`·원문 모두 어디에도 남기지 않는다).
- 판정(`parse_status`): 종료 코드 0 과 `authMethod` `claude.ai` 만 구독 로그인이다. `none`(종료 코드 1)은 `logged_out`.
  `api_key`·`api_key_helper`·`oauth_token`·`third_party` 는 `policy_blocked`(구독 경로가 아니다). 그 밖의 값, 파싱 실패, 시간 초과는 `unknown`(막지 않는다).
  `loginExpiresAt` 이 지났으면 `expired`, 3일 안이면 `expiring`. 형식(ISO 8601 문자열, 초·밀리초 숫자)은 확인하지 못해 모두 받는다 `[미검증]`.
- 찾은 설치가 `.cmd`·`.bat`·확장자 없는 래퍼이면 상태·로그아웃은 그대로 되지만 질의와 로그인은 spawn 이 거부한다(로그인은 409 `cli_unsupported_install`).
  상태의 `notes` 에 `cli_unsupported_install` 을 담는다.
- 로그인은 웹(브라우저) OAuth 다. 터미널 창을 열지 않는다(공용 흐름 `web_login.WebLoginAuth`): `claude auth login --claudeai` 를 창 없는 자식 프로세스로 실행하고
  CLI 가 브라우저를 연다. CLI 가 출력한 https 인증 주소를 응답의 `url` 로 FE 에 넘긴다. 성공은 종료 코드 0 과 `claude auth status` 가 로그인됨인 것이다.
  `--claudeai` 는 구독 로그인을 고르는 값이라 방식 선택 질문이 stdin 없이 멈추지 않는다(`claude auth login --help` 에 있다 `[관찰 2.1.x]`).
  창 없이 실행했을 때 브라우저가 열리는지, 주소 출력 형식, 코드를 붙여 넣는 단계가 있는지는 확인하지 못했다 `[미검증]`(붙여 넣는 단계가 있으면 시간 초과로 끝난다).
- 로그아웃은 `claude auth logout` 을 창 없이 직접 실행한다(짧은 비대화형 명령. 종료 코드 0 이면 성공 `{"kind": "cli"}`, 아니면 502 `logout_failed`).
  runtime 이 끝난 뒤 캐시를 비우고 상태를 다시 확인한다. 로그인이 진행 중이면 409 `login_in_progress`.
- 실패 뒤 재확인(36e 2.3): `should_recheck(res)` 로 대상을 고르고(`no result`·`exit N`), runtime 이 상태 캐시로 다시 확인한 `RouteStatus` 를
  `classify_failure(res, st)` 에 주면 `{"error_kind": …}` 또는 `{"hint": …}` 를 돌려준다(runtime 이 결과에 합친다).
"""
from __future__ import annotations

import json
import re
import subprocess
from datetime import datetime, timezone

from wask.connect import child_env, cli_locate, errors, spawn, web_login
from wask.connect.errors import ConnectError
from wask.connect.status import RouteStatus

STATUS_ARGS = ("auth", "status")
LOGIN_ARGS = ("auth", "login", "--claudeai")
LOGOUT_ARGS = ("auth", "logout")
EXPIRING_S = 3 * 86400                  # 만료 3일 전부터 expiring(36e 2.2)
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


class ClaudeCliAuth(web_login.WebLoginAuth):
    route_id = "claude.cli"
    cli_name = cli_locate.CLAUDE.name
    login_args = LOGIN_ARGS
    thread_tag = "claude"
    LOGIN_OK_STATES = ("logged_in", "expiring")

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
        notes = (("version_above_tested",) if ins.above_tested else ()) + ((NOTE_UNSUPPORTED_INSTALL,) if ins.unsupported_install else ())
        return _status(state, ins.version, exp, now, env_keys, notes=notes)

    # ---------- 로그인(웹 OAuth, 창 없는 자식 프로세스: web_login.WebLoginAuth) ----------
    def _login_parts(self) -> tuple:
        loc, sp = self.ctx.locate, self.ctx.spawn
        if loc is None or sp is None:
            return None, None
        return loc, spawn.ChildSpawner(loc, environ=getattr(sp, "environ", None), popen_cls=subprocess.Popen)   # 잡 오브젝트 없음: 정상 종료 때 CLI 가 연 브라우저를 닫지 않는다

    # ---------- 로그아웃(창 없는 짧은 명령) ----------
    def logout(self) -> dict:
        loc, sp = self.ctx.locate, self.ctx.spawn
        if loc is None or sp is None:
            raise ConnectError(501, "not_implemented")
        located = loc.find()
        if located is None:
            raise ConnectError(409, "not_installed")
        if self.in_progress():
            raise ConnectError(409, "login_in_progress")
        pr = sp.probe(located, LOGOUT_ARGS)
        if pr.returncode != 0:
            raise ConnectError(502, "logout_failed")
        return {"kind": "cli"}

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
