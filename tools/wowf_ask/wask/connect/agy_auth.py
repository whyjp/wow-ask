"""`gemini.agy` 인증 공급자(docs/36e 4.3, 36b 6.3). `agy` 에는 상태 명령이 없다(K-06 은 설치 뒤 `agy --help` 로 확인 `[미검증]`).

- **상태는 `unknown` 으로 시작하고 질의 결과로 바뀐다**(가): 질의가 성공하면 `logged_in`, `authentication required` 로 끝나면 `logged_out`.
  실행기가 실행 끝에 `outcome_sink(상태 캐시)` 가 돌려준 함수를 불러 알린다(`AgyCliExecutor.for_runtime`). 추가 호출은 없다.
- **`status()` 는 곧 `연결 확인`이다**(나): runtime 의 `check` 가 `status()` 를 부르는 유일한 길이다(`start_poll`·`logout` 의 재확인은 `NO_STATUS_COMMAND`
  로, 서비스 시작 때의 확인은 agy 제외로 건너뛴다). 그래서 `status()` 는 `--version`(모델 호출 아님)을 확인한 뒤 **가장 짧은 `agy -p` 를 한 번** 돌린다.
  동시에 여러 번 불려도 호출은 한 번이고 결과를 같이 쓴다. 보기(`GET /api/providers`)·로그인·로그아웃·폴링은 이 호출을 만들지 않는다.
  호출은 모델 호출 1회가 한도에서 차감되고 Google 로 요청이 간다(버튼에 그 사실을 적는다. C13).
- **로그인은 웹(브라우저) OAuth 이고 터미널 창을 열지 않는다.** 와스크는 `agy` 의 로그인 명령(`LOGIN_ARGS`, `[미검증]`)을 창 없는 자식 프로세스(`CREATE_NO_WINDOW`,
  `stdin=DEVNULL`)로 실행하고 CLI 가 직접 브라우저 OAuth 를 한다. 이 자식은 job 에 넣지 않는다: 정상 종료 때 job 이 닫히면 CLI 가 연 브라우저(자손)가
  함께 끝나기 때문이다. 자손 트리는 취소·제한 시간·예외·서비스 종료(`atexit`) 때만 `taskkill /T` 로 끝낸다. 토큰은 CLI 가 보관하고 와스크는 읽지도 쓰지도 않는다.
  CLI 가 출력한 인증 주소는 형식을 검증한 것(`auth_url`: https, 도메인 이름, 사용자 정보 없음, 제어 문자·공백 없음)만 로그인 응답과 `login_state` 의 `url` 로 낸다.
  후보가 여럿이면 인증 단서(`oauth`·`auth`·`accounts`·`login` 등이 경로·쿼리에 있음)가 있는 첫 후보를, 없으면 첫 유효 후보를 낸다.
  종료 판정은 프로세스 종료(`proc.wait`)를 기준으로 하고 출력 읽기는 종료 뒤 잠깐만 기다린다(자손이 출력 파이프를 붙들어도 상태가 멈추지 않는다).
  FE 가 "브라우저가 열리지 않으면 이 주소를 여세요" 링크로 보이고, 와스크가 브라우저를 또 열지는 않는다. 응답은 `{"kind": "browser", "login_id", "receive": "loopback",
  "expires_at", "url"}` 이고(`url` 은 검증된 https 주소, 없으면 null. `command` 는 없다) 상태는 `login_state` 로 읽는다(`awaiting_browser` → `exchanging` → `succeeded` | `failed` | `cancelled` | `timeout`).
  로그인 프로세스가 성공 종료(종료 코드 0)하면 연결 확인(모델 호출 1회)을 한 번 돌려 상태를 확정하고 상태 캐시에 쓴다(사용자 동작 뒤에만 부른다).
  취소는 자식 트리를 끝내고(성공 확인 중·끝난 로그인은 건드리지 않는다), 제한 시간(`LOGIN_TIMEOUT_S`)이 지나면 끝낸 뒤 `timeout` 으로 둔다. 로그아웃 명령 이름은 확인하지 못해(K-05 `[미검증]`) 지원하지 않는다
  (`ConnectError(501, not_implemented)`).
- **격리 위반 뒤에는 서비스가 살아 있는 동안 차단한다**(`policy_blocked`, 사유 `isolation_violation`). 상태 캐시의 값은 TTL(300초)이 지나거나 `연결 확인`이
  덮으면 사라지므로, 이 객체의 `blocked` 가 따로 기억하고 실행기가 실행 전에 본다(`AgyCliExecutor` 의 `is_blocked`). 다른 결과로 풀리지 않는다.
- 이 경로의 실행 파일 찾기와 생성 래퍼는 이 모듈이 따로 만든다(`ctx.locate`·`ctx.spawn` 은 claude 용이라 `agy` 를 거부한다). 연결되지 않은 컨텍스트
  (`ctx.spawn is None`)에서는 서브프로세스를 만들지 않는다. 사용자 지정 경로는 설정 `cli_paths.agy`(문자열)다.
- 알려진 설치 위치 `%LOCALAPPDATA%\\agy\\bin` 은 환경의 `%LOCALAPPDATA%`(`wask_paths.local_appdata_dir`)에서 구한다. 환경에 없으면 알려진 위치가 없다 `[관찰 36b 5절 인용]`.
  버전 하한은 근거가 없어 1.0.0, 시험한 최고는 문서에 적힌 1.5.25 이다 `[미검증]`.
"""
from __future__ import annotations

import atexit
import ipaddress
import os
import re
import secrets
import shutil
import subprocess
import tempfile
import threading
import time
import weakref
from urllib.parse import urlsplit

import wask.wask_paths as wask_paths
from wask.connect import child_env, cli_locate, errors, jobobj, spawn
from wask.connect.cli_locate import CliLocator, CliSpec, Located
from wask.connect.errors import ConnectError
from wask.connect.jobobj import CREATE_NO_WINDOW
from wask.connect.status import BaseAuth, RouteStatus
from wask.executors import agy_cli

AGY = CliSpec("agy", ("agy",), (1, 0, 0), (1, 5, 25))
DISPLAY_LOGIN = "agy"
LOGIN_ARGS = ("auth", "login")          # 로그인 명령의 인자 [미검증]: 실제 agy 의 로그인 명령 이름은 확인하지 못했다(claude 의 `auth login` 에 맞춘 가정)
LOGIN_TIMEOUT_S = 300.0                 # 로그인 프로세스를 기다리는 한도(지나면 끝내고 timeout)
LOGIN_URL_WAIT_S = 5.0                  # login() 이 인증 주소가 나오기를 기다리는 한도(없어도 응답한다. 주소는 login_state 로도 나온다)
ERR_LOGIN_FAILED = "login_failed"       # 로그인 프로세스가 0 이 아닌 코드로 끝났다
URL_MAX = 2048
DRAIN_WAIT_S = 2.0                      # 프로세스가 끝난 뒤 남은 출력을 읽도록 기다리는 한도(자손이 출력 파이프를 붙들면 이 시간만 기다린다)
WATCH_TICK_S = 0.2
CHECK_TIMEOUT_S = 45.0                  # 연결 확인 호출의 프로세스 한도(`--print-timeout` 30초보다 길다)
CHECK_WAIT_S = 60.0                     # 진행 중인 확인을 기다리는 쪽의 한도
OUTPUT_MAX = 64 * 1024
NOTE_UNSUPPORTED_INSTALL = cli_locate.UNSUPPORTED_INSTALL
NOTE_ABOVE_TESTED = "version_above_tested"
NOTE_CHECK_FAILED = "check_failed"
NOTE_CHECK_TIMEOUT = "check_timeout"
NOTE_VERSION_UNREADABLE = "version_unreadable"


_ANSI_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")
_URL_RE = re.compile(r"https?://[^\s\"'<>`]+", re.I)
_HOST_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$")
_TLD_RE = re.compile(r"^(?:[a-z]{2,63}|xn--[a-z0-9-]{1,59})$")        # 마지막 라벨은 글자뿐(숫자·16진·8진 표기의 IP 를 막는다)
_AUTH_HINTS = ("oauth", "auth", "accounts", "login", "signin", "sign-in", "authorize", "client_id", "redirect_uri", "response_type")


def auth_url(text) -> str | None:
    """CLI 가 출력한 인증 주소 후보를 검증한다. 통과하면 스킴을 소문자로 고친 주소, 아니면 None. 조건: 길이 상한 이내, 보이는 ASCII 만(공백·제어 문자·비ASCII·역슬래시 없음),
    https, 사용자 정보(`user:pw@`) 없음, 포트는 없거나 `443`(빈 포트 없음), 호스트는 마지막 라벨이 글자뿐인 점 있는 도메인 이름(IP 주소 표기·`localhost`·`*.localhost` 가 아님)."""
    if not isinstance(text, str) or not (12 <= len(text) <= URL_MAX):
        return None
    if any(not (0x21 <= ord(c) <= 0x7e) or c == "\\" for c in text):
        return None
    try:
        u = urlsplit(text)
        host, port = u.hostname, u.port
    except ValueError:
        return None
    if u.scheme != "https" or not host or "@" in u.netloc or port not in (None, 443):
        return None
    _, colon, port_text = u.netloc.rpartition(":")
    if colon and port_text != "443":
        return None
    host = host.lower()
    if not _HOST_RE.match(host) or not _TLD_RE.match(host.rsplit(".", 1)[1]) or host == "localhost" or host.endswith(".localhost"):
        return None
    try:
        ipaddress.ip_address(host)
        return None
    except ValueError:
        pass
    return "https" + text[5:]


def _hinted(url: str) -> bool:
    """경로·쿼리에 인증 단서가 있다(문서·도움말 주소와 구별한다)."""
    u = urlsplit(url)
    rest = (u.path + "?" + u.query).lower()
    return any(h in rest for h in _AUTH_HINTS)


def find_auth_urls(line) -> list:
    """출력 한 줄에서 검증을 통과하는 모든 주소(나온 순서, 색 코드·끝 문장부호는 뗀다)."""
    if not isinstance(line, str):
        return []
    found = (auth_url(m.group(0).rstrip(".,;:!?)]}")) for m in _URL_RE.finditer(_ANSI_RE.sub("", line)))
    return [u for u in found if u is not None]


def pick_auth_url(urls) -> str | None:
    """후보 가운데 인증 단서가 있는 첫 주소, 없으면 첫 주소."""
    for u in urls:
        if _hinted(u):
            return u
    return urls[0] if urls else None


def find_auth_url(line) -> str | None:
    """출력 한 줄의 최선의 인증 주소(`pick_auth_url`)."""
    return pick_auth_url(find_auth_urls(line))


def known_dirs(environ) -> list:
    """알려진 설치 위치(36b 5절). Windows 가 아니거나 주어진 환경에 `%LOCALAPPDATA%` 가 없으면 없다(이 PC 의 홈 폴더로 대신하지 않는다)."""
    try:
        base = wask_paths.local_appdata_dir(environ=environ)
    except NotImplementedError:
        return []
    return [str(base / "agy" / "bin")] if base is not None else []


class AgyLocator(CliLocator):
    """`CliLocator` 에 agy 의 알려진 설치 위치를 더한다. 순서: 사용자 지정(지정했으면 그것만) → PATH 의 `.exe` → 알려진 위치의 `.exe` → 래퍼."""

    def find(self) -> Located | None:
        if self._custom_value() is not None:
            return super().find()
        hit = super().find()
        if hit is not None and hit.query_ok:
            return hit
        dirs = known_dirs(self.environ)
        for d in dirs:                                           # 알려진 위치의 .exe 가 PATH 의 래퍼보다 먼저다
            p = os.path.join(d, "agy.exe")
            if self._is_file(p):
                return Located((p,), "known")
        if hit is None:                                          # .exe 가 어디에도 없을 때만 래퍼(상태 표시용, 질의·로그인은 거부된다)
            for d in dirs:
                for ext in (".cmd", ".bat", ""):
                    p = os.path.join(d, "agy" + ext)
                    if self._is_file(p):
                        return Located((p,), "known")
        return hit


def _custom(settings):
    def get():
        doc = settings.snapshot() if settings is not None else {}
        cp = doc.get("cli_paths") if isinstance(doc, dict) else None
        v = cp.get("agy") if isinstance(cp, dict) else None
        return v if isinstance(v, str) else None       # 설정 파일의 경로는 문자열만(인자 목록은 시험이 생성자로만 준다)
    return get


class _Flight:
    """진행 중인 연결 확인 하나. 같은 때에 들어온 호출은 이 결과를 같이 쓴다."""

    def __init__(self):
        self.event = threading.Event()
        self.result: RouteStatus | None = None


class _Login:
    """진행 중이거나 끝난 로그인 하나(가장 최근 것만 둔다). 상태 전이는 `AgyAuth._lock` 아래에서만 바꾼다."""

    def __init__(self, login_id: str, proc, run_dir: str, expires_at: float, deadline: float):
        self.id, self.proc, self.run_dir, self.expires_at, self.deadline = login_id, proc, run_dir, expires_at, deadline
        self.state = "awaiting_browser"
        self.error_code: str | None = None
        self.url: str | None = None
        self.url_hinted = False               # `url` 에 인증 단서가 있다(없는 주소는 단서 있는 주소가 나오면 바뀐다)
        self.reader: threading.Thread | None = None
        self.ready = threading.Event()        # 인증 주소가 잡혔거나 프로세스가 끝났다
        self.exited = threading.Event()       # 프로세스가 끝났다(감시 스레드가 멈춘다)

    def is_open(self) -> bool:
        return self.state in ("awaiting_browser", "exchanging")

    def snapshot(self) -> dict:
        out = {"state": self.state}
        if self.error_code:
            out["error_code"] = self.error_code
        if self.url:
            out["url"] = self.url
        return out


_LIVE_LOGINS: "weakref.WeakSet[_Login]" = weakref.WeakSet()       # 서비스가 끝날 때 끝내야 할 로그인 자식(job 이 없어서 직접 정리한다)


def _end_live_logins() -> None:
    for lg in list(_LIVE_LOGINS):
        try:
            if lg.is_open():
                AgyAuth._end_tree(lg.proc)
        except Exception:
            pass


atexit.register(_end_live_logins)


class AgyAuth(BaseAuth):
    route_id = "gemini.agy"

    def __init__(self, ctx, *, locator: CliLocator | None = None, spawner: "spawn.ChildSpawner | None" = None, cache=None, login_spawner=None):
        super().__init__(ctx)
        self._lock = threading.Lock()
        self._login: _Login | None = None
        self._cache = cache
        self._blocked: str | None = None
        self._flight: _Flight | None = None
        self._plain_sp = login_spawner            # 로그인 자식용(job 없음). 없으면 `spawner` 에서 만든다
        if locator is None and spawner is not None:
            locator = spawner.locator
        if locator is None and getattr(ctx, "spawn", None) is not None:      # 연결된 컨텍스트만
            locator = AgyLocator(AGY, environ=ctx.environ, custom=_custom(ctx.settings))
        if spawner is None and locator is not None:
            spawner = spawn.ChildSpawner(locator, environ=ctx.environ)
        self._loc, self._sp = locator, spawner

    # ---------- 공통 ----------
    def _now(self) -> float:
        c = self.ctx.clock
        return float(c()) if callable(c) else float(c)

    @property
    def popen(self):
        """실행기가 쓸 생성 래퍼(자식 환경에서 인증 변수를 빼고 job 에 넣는다). 연결되지 않았으면 None."""
        return self._sp.popen if self._sp is not None else None

    @property
    def status_cache(self):
        """로그인 뒤 확정한 상태를 쓰는 상태 캐시(생성자 값, 없으면 컨텍스트의 `status_cache`). 없으면 None."""
        return self._cache if self._cache is not None else getattr(self.ctx, "status_cache", None)

    @property
    def blocked(self) -> str | None:
        """격리 위반으로 차단된 사유(없으면 None). 서비스를 다시 시작해야 풀린다."""
        with self._lock:
            return self._blocked

    def _env_keys(self) -> tuple:
        return child_env.denied_names(self.ctx.environ)

    def _blocked_status(self, version=None, now=None) -> RouteStatus:
        return RouteStatus("policy_blocked", version, None, None, self._env_keys(), reason=errors.ISOLATION_VIOLATION,
                           message=errors.MESSAGES[errors.ISOLATION_VIOLATION])

    # ---------- 질의 결과로 상태 갱신(가) ----------
    def outcome_sink(self, cache):
        """실행기가 실행 끝에 부르는 함수(code: ok | auth_required | isolation_violation). 상태 캐시 `cache`(StatusCache)를 직접 갱신한다."""
        def sink(code: str) -> None:
            now = self._now()
            prev = cache.get(self.route_id)
            if code == errors.ISOLATION_VIOLATION:
                with self._lock:
                    self._blocked = errors.ISOLATION_VIOLATION
                cache.set(self.route_id, self._blocked_status(prev.version))
                return
            if self.blocked:                     # 차단 중에는 다른 결과로 풀리지 않는다
                return
            if code == "ok":
                cache.set(self.route_id, RouteStatus("logged_in", prev.version, None, now, self._env_keys(), prev.notes))
            elif code == errors.AUTH_REQUIRED:
                cache.set(self.route_id, RouteStatus("logged_out", prev.version, None, now, self._env_keys(), prev.notes))
        return sink

    # ---------- 연결 확인(나) ----------
    def status(self) -> RouteStatus:
        """연결 확인: 버전 확인 뒤 가장 짧은 `agy -p` 한 번. 동시 호출은 한 번의 결과를 같이 쓴다."""
        with self._lock:
            if self._blocked:
                return self._blocked_status()
            flight = self._flight
            leader = flight is None
            if leader:
                flight = self._flight = _Flight()
        if not leader:
            flight.event.wait(CHECK_WAIT_S)
            return flight.result or RouteStatus("unknown", checked_at=self._now())
        try:
            st = self._connection_check()
        except Exception:
            st = RouteStatus("unknown", checked_at=self._now(), notes=(NOTE_CHECK_FAILED,))
        finally:
            with self._lock:
                self._flight = None
        flight.result = st
        flight.event.set()
        return st

    def _connection_check(self) -> RouteStatus:
        now = self._now()
        sp, loc = self._sp, self._loc
        if sp is None or loc is None:           # 연결되지 않은 컨텍스트(시험)는 서브프로세스를 만들지 않는다
            return RouteStatus("unknown", checked_at=now)
        env_keys = self._env_keys()
        ins = loc.inspect(sp.probe)
        if ins.state == "not_installed":
            return RouteStatus("not_installed", checked_at=now, env_keys=env_keys)
        if ins.state == "version_unsupported":
            return RouteStatus("version_unsupported", ins.version, checked_at=now, env_keys=env_keys)
        if ins.state != "ok":                   # `--version` 을 읽지 못했다: 모델 호출 없이 끝낸다
            return RouteStatus("unknown", ins.version, checked_at=now, env_keys=env_keys, notes=(NOTE_VERSION_UNREADABLE,))
        notes = (NOTE_ABOVE_TESTED,) if ins.above_tested else ()
        if ins.unsupported_install:             # .cmd·.bat 래퍼는 질의 경로가 실행하지 않는다(상태만 안내)
            return RouteStatus("unknown", ins.version, checked_at=now, env_keys=env_keys, notes=(*notes, NOTE_UNSUPPORTED_INSTALL))
        run_dir = tempfile.mkdtemp(prefix="wask-agy-")
        try:
            cp = sp.run(agy_cli.check_argv(run_dir), cwd=run_dir, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                        encoding="utf-8", errors="replace", timeout=CHECK_TIMEOUT_S, creationflags=CREATE_NO_WINDOW)
        except subprocess.TimeoutExpired:
            return RouteStatus("unknown", ins.version, checked_at=now, env_keys=env_keys, notes=(*notes, NOTE_CHECK_TIMEOUT))
        except OSError:
            refusal = sp.take_refusal()
            if refusal == errors.CLI_MISSING:
                return RouteStatus("not_installed", checked_at=now, env_keys=env_keys)
            extra = (NOTE_UNSUPPORTED_INSTALL,) if refusal == errors.CLI_UNSUPPORTED_INSTALL else (NOTE_CHECK_FAILED,)
            return RouteStatus("unknown", ins.version, checked_at=now, env_keys=env_keys, notes=(*notes, *extra))
        finally:
            shutil.rmtree(run_dir, ignore_errors=True)
        doc = agy_cli.parse_json_output((cp.stdout or "")[:OUTPUT_MAX])
        verdict = agy_cli.result_state(doc, (cp.stderr or "")[-agy_cli.STDERR_KEEP:])     # 종료 코드로 판단하지 않는다
        if verdict == "ok":
            with self._lock:
                self._login_at = None
            return RouteStatus("logged_in", ins.version, checked_at=now, env_keys=env_keys, notes=notes)
        if verdict == "auth":
            return RouteStatus("logged_out", ins.version, checked_at=now, env_keys=env_keys, notes=notes)
        return RouteStatus("unknown", ins.version, checked_at=now, env_keys=env_keys, notes=(*notes, NOTE_CHECK_FAILED))

    # ---------- 로그인(웹 OAuth, 창 없는 자식 프로세스) ----------
    def _login_spawner(self):
        """로그인 자식을 만드는 생성 래퍼: 환경 정리는 같고 job 이 없다(정상 종료 때 CLI 가 연 브라우저를 닫지 않는다)."""
        sp = self._sp
        if self._plain_sp is None and sp is not None:
            self._plain_sp = spawn.ChildSpawner(sp.locator, environ=getattr(sp, "environ", None), popen_cls=subprocess.Popen)
        return self._plain_sp

    def login(self) -> dict:
        """`agy` 의 로그인 명령을 창 없는 자식으로 실행한다(CLI 가 브라우저 OAuth 를 한다). 인증 주소가 나오면(최대 `LOGIN_URL_WAIT_S`) 응답의 `url` 로 낸다."""
        loc, sp = self._loc, self._sp
        if loc is None or sp is None:
            raise ConnectError(501, "not_implemented")
        if loc.find() is None:
            raise ConnectError(409, "not_installed")
        with self._lock:
            if self._login is not None and self._login.is_open():
                raise ConnectError(409, "login_in_progress")
            run_dir = tempfile.mkdtemp(prefix="wask-agy-login-")
            try:
                proc = self._login_spawner().popen([AGY.name, *LOGIN_ARGS], cwd=run_dir, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                                   stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", creationflags=CREATE_NO_WINDOW)
            except FileNotFoundError as e:                       # 생성 래퍼의 거부(SpawnRefused.code)나 실행 파일 없음
                shutil.rmtree(run_dir, ignore_errors=True)
                code = getattr(e, "code", None)
                if code == errors.CLI_UNSUPPORTED_INSTALL:
                    raise ConnectError(409, code, errors.MESSAGES[code])
                raise ConnectError(409, "not_installed")
            except OSError:
                shutil.rmtree(run_dir, ignore_errors=True)
                raise ConnectError(502, "login_start_failed", "로그인 명령을 실행하지 못했습니다.")
            lg = _Login(secrets.token_urlsafe(12), proc, run_dir, self._now() + LOGIN_TIMEOUT_S, time.monotonic() + LOGIN_TIMEOUT_S)
            self._login = lg
            _LIVE_LOGINS.add(lg)
        try:
            lg.reader = threading.Thread(target=self._read_login, args=(lg,), daemon=True, name="wask-agy-login")
            lg.reader.start()
            threading.Thread(target=self._watch_login, args=(lg,), daemon=True, name="wask-agy-login-watch").start()
        except BaseException:
            self._end_tree(proc)
            raise
        lg.ready.wait(LOGIN_URL_WAIT_S)
        return {"kind": "browser", "login_id": lg.id, "receive": "loopback", "expires_at": int(lg.expires_at), "url": lg.snapshot().get("url")}

    @staticmethod
    def _end_tree(proc) -> None:
        """자식 트리를 끝낸다(취소·제한 시간·예외 때만 부른다. 정상 종료한 자식 뒤에는 부르지 않는다: 브라우저가 CLI 의 자손이어도 닫지 않는다)."""
        try:
            if proc.poll() is None:
                jobobj.taskkill_tree(getattr(proc, "pid", None))
        except Exception:
            pass
        try:
            proc.kill()
        except Exception:
            pass
        try:
            proc.wait(timeout=5.0)
        except Exception:
            pass

    def _read_login(self, lg: "_Login") -> None:
        """로그인 프로세스의 출력을 끝까지 읽고(파이프가 차지 않게) 인증 주소를 잡는다. 종료 판정은 하지 않는다(감시 스레드가 프로세스 종료로 정한다)."""
        try:
            for raw in lg.proc.stdout:
                best = find_auth_url(raw)
                if best is None:
                    continue
                hinted = _hinted(best)
                with self._lock:
                    if lg.url is None or (hinted and not lg.url_hinted):       # 단서 있는 첫 주소가 이긴다. 나중 주소는 덮지 못한다
                        lg.url, lg.url_hinted = best, hinted
                if hinted:
                    lg.ready.set()
        except Exception:
            pass
        finally:
            try:
                lg.proc.stdout.close()
            except Exception:
                pass

    def _watch_login(self, lg: "_Login") -> None:
        """프로세스 종료·제한 시간을 보고 결과를 정한다. 종료는 `proc.wait` 기준이다(출력 파이프가 열려 있어도 상관없다)."""
        proc = lg.proc
        try:
            while True:
                try:
                    rc = proc.wait(timeout=WATCH_TICK_S)
                    break
                except subprocess.TimeoutExpired:
                    pass
                if time.monotonic() >= lg.deadline:
                    with self._lock:
                        if lg.state == "awaiting_browser":
                            lg.state, lg.error_code = "timeout", errors.LOGIN_TIMEOUT
                    self._end_tree(proc)
                    rc = proc.poll()
                    break
            self._finish_login(lg, rc)
        except BaseException:
            self._end_tree(proc)
            with self._lock:
                if lg.is_open():
                    lg.state, lg.error_code = "failed", ERR_LOGIN_FAILED
            self._cleanup_login(lg)
            self._release_logging_in()

    def _cleanup_login(self, lg: "_Login") -> None:
        lg.exited.set()
        lg.ready.set()
        reader = lg.reader
        if reader is not None and reader is not threading.current_thread():
            reader.join(DRAIN_WAIT_S)                      # 끝난 뒤 남은 출력(주소)을 잠깐 비운다. 자손이 파이프를 붙들면 그냥 둔다(읽기 스레드는 daemon)
        shutil.rmtree(lg.run_dir, ignore_errors=True)

    def _finish_login(self, lg: "_Login", rc) -> None:
        self._cleanup_login(lg)
        with self._lock:
            if lg.state == "awaiting_browser":
                if rc == 0:
                    lg.state = "exchanging"
                else:
                    lg.state, lg.error_code = "failed", ERR_LOGIN_FAILED
            verify = lg.state == "exchanging"
        try:
            if verify:
                self._verify_login(lg)
        finally:
            self._release_logging_in()

    def _verify_login(self, lg: "_Login") -> None:
        """로그인 프로세스가 성공 종료한 뒤의 연결 확인 한 번(모델 호출 1회). 결과를 상태 캐시에 쓰고 로그인 결과를 정한다.
        어디서 예외가 나도 `exchanging` 에 남지 않는다(기록하지 못했으면 `failed`)."""
        state, code = "failed", ERR_LOGIN_FAILED
        try:
            try:
                st = self.status()
            except Exception:
                st = RouteStatus("unknown", checked_at=self._now(), notes=(NOTE_CHECK_FAILED,))
            cache = self.status_cache
            if cache is not None:
                cache.set(self.route_id, st)
            if st.state in ("logged_in", "unknown"):          # unknown: 확인이 끝나지 않았다(카드가 `확인 안 됨`으로 남고 사용자가 `연결 확인`을 누른다)
                state, code = "succeeded", None
            else:
                code = errors.AUTH_REQUIRED if st.state == "logged_out" else st.state
        finally:
            with self._lock:
                lg.state, lg.error_code = state, code

    def _release_logging_in(self) -> None:
        """상태 캐시가 `logging_in` 에 남아 있으면 풀어 `unknown` 으로 둔다(로그인 프로세스가 끝났다)."""
        cache = self.status_cache
        if cache is None:
            return
        try:
            cur = cache.get(self.route_id)
            if cur.state == "logging_in":
                cache.set(self.route_id, RouteStatus("unknown", cur.version, None, self._now(), self._env_keys(), cur.notes))
        except Exception:
            pass

    def login_state(self, login_id: str) -> dict | None:
        with self._lock:
            lg = self._login
            return lg.snapshot() if lg is not None and lg.id == login_id else None

    def login_cancel(self, login_id: str) -> dict:
        with self._lock:
            lg = self._login
            if lg is None or lg.id != login_id:
                raise ConnectError(404, "not_found")
            cancel = lg.state == "awaiting_browser"
            if cancel:
                lg.state, lg.error_code = "cancelled", errors.LOGIN_CANCELLED
            state = lg.state
        if cancel:
            self._end_tree(lg.proc)
        return {"state": state}

    def logout(self) -> dict:
        raise ConnectError(501, "not_implemented")             # 벤더 로그아웃 명령 이름 미확인(K-05 [미검증])

    def in_progress(self) -> bool:
        with self._lock:
            lg = self._login
            return lg is not None and lg.is_open()
