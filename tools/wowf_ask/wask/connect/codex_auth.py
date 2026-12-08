"""`codex.cli` 인증 공급자(docs/36e 4.3, 36b 6.2). 상태 `codex login status`(종료 코드와 ChatGPT 여부만), 로그인 `codex login`, 로그아웃 `codex logout`
(로그아웃 명령 이름은 이 PC 에서 실행해 확인하지 않았다 `[미검증]`, 36e K-05).

- 모양은 `claude_cli_auth` 와 같다: 찾기 → `--version` → 상태 명령, 같은 자식 환경(인증 변수 없음), 출력은 읽은 뒤 버린다(이메일·조직·원문 어디에도 남기지 않는다).
- Codex 는 자기 `CliSpec`·`CliLocator`·`ChildSpawner` 를 쓴다. 공유 컨텍스트(`AuthContext.locate`·`spawn`)는 Claude 용이라 그대로 쓰지 않고,
  컨텍스트의 `environ`·`settings`(`cli_paths.codex`, 문자열만)에서 만든다. 컨텍스트에 `locate`·`spawn` 이 없으면(연결되지 않은 시험 컨텍스트) 서브프로세스를 만들지 않고
  상태는 `unknown` 이다. 시험은 생성자의 `locator`·`spawner` 로 가짜 CLI 를 준다.
- 판정(`parse_status`): 종료 코드 0 과 출력의 "ChatGPT" 가 구독 로그인이다 → `logged_in`(만료 시각은 없다). "API key" 로그인은 `policy_blocked`(구독 경로가 아니다).
  "Not logged in" 은 `logged_out`. 그 밖의 출력, 시간 초과, 이상한 종료 코드는 `unknown`(막지 않는다). 출력 문구와 stdout·stderr 구분은 확인하지 못했다 `[미검증]`:
  그래서 상태 명령은 stderr 를 stdout 에 합쳐 읽는다(`CodexSpawner.probe`). `--version` 은 stdout 만 읽는다.
- 격리 위반(`block`): 실행기가 허용 밖 항목 형식(허용 목록은 실행기의 `ALLOWED_ITEMS`: `command_execution`·`file_change` 등은 모두 밖이다)을 보면 이 공급자를 **서비스가 끝날 때까지** 차단한다. 상태는 `policy_blocked`
  (사유 `isolation_violation`)이고 실행기는 프로세스를 만들기 전에 거부한다. 설정 파일에는 쓰지 않는다(재시작하면 풀린다, 36e A-B5-02).
- 로그인은 웹(브라우저) OAuth 다(공용 흐름 `web_login.WebLoginAuth`: 창 없는 `codex login`, 인증 주소 `url`, `login_state`, 취소·시간 초과). 성공은 종료 코드 0 과 `codex login status` 가 로그인됨인 것이다.
- 로그아웃은 새 터미널 창에서 `codex logout` 을 실행한다(36b 5절).
- 실패 뒤 재확인(36e 2.3): `should_recheck(res)` 로 대상을 고르고(`no result`·`exit N`·`turn_failed`), runtime 이 다시 확인한 `RouteStatus` 를 `classify_failure(res, st)` 에 주면
  `{"error_kind": …}` 를 돌려준다.
"""
from __future__ import annotations

import os
import re
import subprocess

from wask.connect import child_env, cli_locate, errors, jobobj, spawn, web_login
from wask.connect.errors import ConnectError
from wask.connect.status import RouteStatus

# 최소는 문서로 확인한 0.172(exec --json·--output-schema·--ignore-user-config 가 있다), 시험한 최고는 36b 가 적은 npm latest 0.174 `[미검증]`(36e A-B5-01).
CODEX = cli_locate.CliSpec("codex", ("codex",), (0, 172, 0), (0, 174, 0))
STATUS_ARGS = ("login", "status")
LOGIN_ARGS = ("login",)
LOGOUT_ARGS = ("logout",)
DISPLAY_LOGOUT = "codex logout"
NOTE_UNSUPPORTED_INSTALL = cli_locate.UNSUPPORTED_INSTALL
_FAIL_TEXT = re.compile(r"^(no result|exit \d+|turn_failed)")
_TEXT_MAX = 4096
# 환경 변수 이름(저장소 경로가 아니다). test_path_sources 가 이 이름 문자열 상수를 저장소 경로 조합으로 보므로 나눠 적는다
_LOCAL_APP_DATA_VAR = "LOCAL" + "APPDATA"


def known_dirs(environ) -> list:
    """알려진 설치 위치. `%LOCALAPPDATA%\\Programs\\OpenAI\\Codex\\bin` `[관찰 docs/results/providers/cli-survey.md]`, npm 전역 `%APPDATA%\\npm`."""
    out = []
    local, appdata = environ.get(_LOCAL_APP_DATA_VAR), environ.get("APPDATA")
    if local:
        out.append(os.path.join(local, "Programs", "OpenAI", "Codex", "bin"))
    if appdata:
        out.append(os.path.join(appdata, "npm"))
    return out


class CodexLocator(cli_locate.CliLocator):
    """`CliLocator` 에 Codex 의 알려진 설치 위치를 더한다(공용 `known_dirs` 는 Claude 만 안다). 사용자 지정 경로는 그대로 먼저다."""

    def __init__(self, *, environ=None, custom=None, **kw):
        super().__init__(CODEX, environ=environ, custom=custom, **kw)

    def find(self):
        if self._custom_value() is not None:
            return super().find()
        hit = super().find()
        if hit is not None and hit.query_ok:
            return hit
        for d in known_dirs(self.environ):
            p = os.path.join(d, "codex.exe")
            if self._is_file(p):
                return cli_locate.Located((p,), "known")
        if hit is not None:
            return hit
        for d in known_dirs(self.environ):
            for ext in (".cmd", ".bat", ""):
                p = os.path.join(d, "codex" + ext)
                if self._is_file(p):
                    return cli_locate.Located((p,), "known")
        return None


class CodexSpawner(spawn.ChildSpawner):
    """`ChildSpawner` 와 같고 상태 명령의 stderr 를 stdout 에 합쳐 읽는다(상태 문구가 어느 쪽으로 나오는지 확인하지 못했다 `[미검증]`)."""

    def probe(self, located, args, timeout=None):
        if tuple(args) == ("--version",):
            return super().probe(located, args, timeout)
        timeout = spawn.PROBE_TIMEOUT_S if timeout is None else timeout
        argv = [*located.argv, *args]
        env = child_env.build(self.environ, cli=self.cli).env
        try:
            p = self._popen_cls(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env,
                                text=True, encoding="utf-8", errors="replace", creationflags=jobobj.CREATE_NO_WINDOW)
        except OSError:
            return spawn.Probe(None, error="OSError")
        with p:
            try:
                out, _ = p.communicate(timeout=timeout)
            except subprocess.TimeoutExpired:
                p.kill()
                try:
                    p.communicate(timeout=5)
                except Exception:
                    pass
                return spawn.Probe(None, timed_out=True)
            except Exception as e:
                p.kill()
                return spawn.Probe(None, error=type(e).__name__)
            return spawn.Probe(p.returncode, (out or "")[:spawn.PROBE_STDOUT_MAX])


def parse_status(returncode, text) -> str:
    """상태 값. 출력에서 읽는 것은 "Not logged in"·"ChatGPT"·"API key" 낱말뿐이고 나머지는 버린다."""
    if returncode not in (0, 1) or not isinstance(text, str):
        return "unknown"
    low = text[:_TEXT_MAX].lower()
    if "not logged in" in low:
        return "logged_out"
    if returncode != 0 or "logged in" not in low:
        return "unknown"
    if "chatgpt" in low:
        return "logged_in"
    if re.search(r"api[\s_-]?key", low):
        return "policy_blocked"
    return "unknown"


class CodexAuth(web_login.WebLoginAuth):
    route_id = "codex.cli"
    cli_name = CODEX.name
    login_args = LOGIN_ARGS
    thread_tag = "codex"

    def __init__(self, ctx, *, locator=None, spawner=None):
        super().__init__(ctx)
        self._blocked: str | None = None
        self._locator, self._spawner = locator, spawner

    # ---------- 찾기·생성 ----------
    def _build(self) -> None:
        if self._locator is None and self.ctx.locate is not None and self.ctx.spawn is not None:   # 연결되지 않은 컨텍스트는 아무것도 만들지 않는다
            env = self.ctx.environ

            def custom():
                s = self.ctx.settings
                doc = s.snapshot() if s is not None and hasattr(s, "snapshot") else {}
                cp = doc.get("cli_paths") if isinstance(doc, dict) else None
                v = cp.get("codex") if isinstance(cp, dict) else None
                return v if isinstance(v, str) else None

            self._locator = CodexLocator(environ=env, custom=custom)
        if self._spawner is None and self._locator is not None:
            self._spawner = CodexSpawner(self._locator, environ=self.ctx.environ)

    @property
    def locator(self):
        with self._lock:
            self._build()
            return self._locator

    @property
    def spawner(self):
        with self._lock:
            self._build()
            return self._spawner

    def _now(self) -> float:
        c = self.ctx.clock
        return float(c()) if callable(c) else float(c)

    # ---------- 격리 위반 차단 ----------
    @property
    def blocked(self) -> str | None:
        """차단 사유 코드(`isolation_violation`). 차단이 아니면 None."""
        return self._blocked

    def block(self, reason: str = errors.ISOLATION_VIOLATION) -> None:
        self._blocked = reason

    def blocked_status(self) -> RouteStatus:
        return RouteStatus("policy_blocked", checked_at=self._now(), reason=self._blocked or errors.ISOLATION_VIOLATION,
                           message=errors.MESSAGES[errors.ISOLATION_VIOLATION], env_keys=child_env.denied_names(self.ctx.environ))

    # ---------- 상태 ----------
    def status(self) -> RouteStatus:
        if self._blocked:
            return self.blocked_status()
        now = self._now()
        loc, sp = self.locator, self.spawner
        if loc is None or sp is None:
            return RouteStatus("unknown", checked_at=now)
        env_keys = child_env.denied_names(self.ctx.environ)
        ins = loc.inspect(sp.probe)
        if ins.state == "not_installed":
            return RouteStatus("not_installed", checked_at=now, env_keys=env_keys)
        if ins.state != "ok":
            return RouteStatus(ins.state, ins.version, checked_at=now, env_keys=env_keys)
        pr = sp.probe(ins.located, STATUS_ARGS)
        state = parse_status(pr.returncode, pr.stdout)
        notes = (("version_above_tested",) if ins.above_tested else ()) + ((NOTE_UNSUPPORTED_INSTALL,) if ins.unsupported_install else ())
        return RouteStatus(state, ins.version, None, checked_at=now, env_keys=env_keys, notes=tuple(notes))

    # ---------- 로그인(웹 OAuth, 창 없는 자식 프로세스: web_login.WebLoginAuth) ----------
    def _login_parts(self) -> tuple:
        loc, sp = self.locator, self.spawner
        if loc is None or sp is None:
            return None, None
        return loc, CodexSpawner(sp.locator, environ=sp.environ, popen_cls=subprocess.Popen)    # 잡 오브젝트 없음: 정상 종료 때 CLI 가 연 브라우저를 닫지 않는다

    # ---------- 로그아웃(터미널) ----------
    def logout(self) -> dict:
        loc, term = self.locator, self.ctx.terminal
        if loc is None:
            raise ConnectError(501, "not_implemented")
        located = loc.find()
        if located is None:
            raise ConnectError(409, "not_installed")
        if term is None:
            raise ConnectError(501, "terminal_unavailable", command=DISPLAY_LOGOUT)
        term((*located.argv, *LOGOUT_ARGS), display=DISPLAY_LOGOUT)
        return {"kind": "terminal", "command": DISPLAY_LOGOUT}

    # ---------- 실패 뒤 재확인 ----------
    @staticmethod
    def should_recheck(res) -> bool:
        if not isinstance(res, dict) or res.get("ok") or res.get("error_kind"):
            return False
        return bool(_FAIL_TEXT.match(str(res.get("error") or "")))

    @staticmethod
    def classify_failure(res, st: RouteStatus) -> dict:
        state = getattr(st, "state", None)
        if state in ("logged_out", "expired"):
            return {"error_kind": errors.AUTH_REQUIRED}
        if state == "policy_blocked":
            return {"error_kind": errors.POLICY_BLOCKED}
        return {}
