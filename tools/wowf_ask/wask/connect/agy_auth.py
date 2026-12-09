"""`gemini.agy` 인증 공급자(docs/36e 4.3, 36b 6.3). `agy` 에는 상태 명령과 로그아웃 하위 명령이 없다(`agy --help` 의 하위 명령은 acp, agent(s), changelog,
conversations, help, install, mcp, mic-serve, models, plugin(s), remote-control, update, usage 뿐이다 `[관찰 agy 1.5.26]`). 로그인은 `agy acp`(ACP)로 하고 보조는 `agy acp --login` 이다.

- **상태는 `unknown` 으로 시작하고 질의 결과로 바뀐다**(가): 질의가 성공하면 `logged_in`, `authentication required` 로 끝나면 `logged_out`.
  실행기가 실행 끝에 `outcome_sink(상태 캐시)` 가 돌려준 함수를 불러 알린다(`AgyCliExecutor.for_runtime`). 추가 호출은 없다.
- **`status()` 는 곧 `연결 확인`이다**(나): runtime 의 `check` 가 `status()` 를 부르는 유일한 길이다(`start_poll`·`logout` 의 재확인은 `NO_STATUS_COMMAND`
  로, 서비스 시작 때의 확인은 agy 제외로 건너뛴다). 그래서 `status()` 는 `--version`(모델 호출 아님)을 확인한 뒤 **가장 짧은 `agy -p` 를 한 번** 돌린다.
  동시에 여러 번 불려도 호출은 한 번이고 결과를 같이 쓴다. 보기(`GET /api/providers`)·로그인·로그아웃·폴링은 이 호출을 만들지 않는다.
  호출은 모델 호출 1회가 한도에서 차감되고 Google 로 요청이 간다(버튼에 그 사실을 적는다. C13).
- **로그인은 ACP 자동 로그인이다**(`Route.auth` 는 `cli_web`, `login()` 의 받기 방식 `acp`). 와스크는 `agy acp` 를 창 없는 자식(`CREATE_NO_WINDOW`,
  stdin·stdout 바이너리 파이프, stderr 는 버림, 잡 오브젝트 없이, 저장소 인자 없이)으로 띄우고 `acp_login.authenticate` 가 `initialize` → `authenticate(oauth-personal)`
  를 한 번 보낸다. agy 가 기본 브라우저를 직접 열고 로컬 콜백으로 끝을 받는다 `[관찰 agy 1.5.26, 격리 홈]`. 화면에는 주소·코드 칸이 없다(와스크는 주소·코드·토큰을 받지 않는다).
  흐름: awaiting_browser → succeeded | failed(`auth_failed`·`cancelled`(브라우저에서 취소로 보이는 오류)·`acp_unsupported`·`login_failed`) | cancelled | timeout(5분).
  성공 응답(또는 응답 없이 종료 코드 0) 뒤에는 stdin 을 닫아 agy 가 스스로 끝나게 하고(`ACP_EXIT_WAIT_S` 안에 안 끝나면 agy 프로세스 하나만 끝낸다. 트리는 건드리지 않는다:
  agy 가 연 브라우저가 자손일 수 있다) `_confirm_status` 로 확인한다. 와스크의 취소·시간 초과만 자식 트리를 끝낸다.
- **보조 로그인 `login("code")`**(화면의 `코드로 로그인`): 창 없는 `agy acp --login` 에 승인 코드를 붙여 넣는다(공용 흐름 `web_login.WebLoginAuth`, `receive` 는 `paste`).
  stdin 파이프로 실행하면 CLI 는 stdout 에 `Open this link in a browser to log in with Google:` 다음 줄에 Google 인증 주소(`redirect_uri` 는 원격 페이지
  antigravity.google/oauth-callback)를 내고 `Then paste the authorization code, or the full URL of the page you land on, and press Enter:` 로 stdin 을 기다린다 `[관찰 agy 1.5.26]`.
  화면이 주소를 링크로 보이고, 사용자가 받은 코드(또는 도착 주소)를 "승인 코드" 칸에 붙여 넣으면 `login_code()` 가 stdin 에 한 번 쓰고 닫는다. 코드 값은 어디에도 남기지 않는다.
  실패 사유(`_classify_line`): `invalid_grant` → `invalid_code`, 그 밖의 `token exchange failed` → `token_exchange_failed`,
  `login cancelled`(코드 없이 stdin 이 닫힘) → `cancelled`, 그 밖의 0 이 아닌 종료 → `login_failed` `[관찰 문구]`.
- 성공 판정(`_confirm_status`, 두 방식 공통): **`agy usage --json` 한 번**(모델 호출 아님, 로그인이 필요한 무료 읽기)이 종료 코드 0 이고 `status` 가 `SUCCESS` 면
  `logged_in` 이고 상태 캐시에 쓴다. 그 밖은 `failed`(`login_failed`)다. 연결 확인(`agy -p`)은 부르지 않는다. 격리 위반 차단 중에는 로그인이 차단을 풀지 않는다.
  토큰은 CLI 가 저장한다(Windows 자격 증명 관리자 `gemini:antigravity`, 와스크는 읽지 않는다). `authenticate` 성공 응답의 모양·소요 시간, 이미 로그인된 상태와
  브라우저 취소 때의 동작, 인자 없는 `agy` 와의 로그인 공유는 실제 로그인으로 확인하지 않았다 `[미검증]`. ACP `logout` 은 부르지 않는다.
- **로그아웃은 지원하지 않는다**(501 `not_implemented`): 로그아웃 하위 명령이 없고 대화형 `/logout` 뿐이다. 화면은 "agy 를 실행해 /logout 을 입력하세요" 로 안내한다.
- **격리 위반 뒤에는 서비스가 살아 있는 동안 차단한다**(`policy_blocked`, 사유 `isolation_violation`). 상태 캐시의 값은 TTL(300초)이 지나거나 `연결 확인`이
  덮으면 사라지므로, 이 객체의 `blocked` 가 따로 기억하고 실행기가 실행 전에 본다(`AgyCliExecutor` 의 `is_blocked`). 다른 결과로 풀리지 않는다.
- 이 경로의 실행 파일 찾기와 생성 래퍼는 이 모듈이 따로 만든다(`ctx.locate`·`ctx.spawn` 은 claude 용이라 `agy` 를 거부한다). 연결되지 않은 컨텍스트
  (`ctx.spawn is None`)에서는 서브프로세스를 만들지 않는다. 사용자 지정 경로는 설정 `cli_paths.agy`(문자열)다.
- 알려진 설치 위치 `%LOCALAPPDATA%\\agy\\bin` 은 환경의 `%LOCALAPPDATA%`(`wask_paths.local_appdata_dir`)에서 구한다. 환경에 없으면 알려진 위치가 없다 `[관찰 36b 5절 인용]`.
  버전 하한은 근거가 없어 1.0.0, 시험한 최고는 이 PC 의 1.5.26 이다 `[관찰]`.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import threading

import json
import re

import wask.wask_paths as wask_paths
from wask.connect import acp_login, child_env, cli_locate, errors, spawn, web_login
from wask.connect.cli_locate import CliLocator, CliSpec, Located
from wask.connect.errors import ConnectError
from wask.connect.jobobj import CREATE_NO_WINDOW
from wask.connect.status import RouteStatus
from wask.executors import agy_cli

AGY = CliSpec("agy", ("agy",), (1, 0, 0), (1, 5, 26))
ACP_ARGS = ("acp",)                     # 자동 로그인: ACP 서버(JSON-RPC stdio)에 authenticate(oauth-personal) 한 번
LOGIN_ARGS = ("acp", "--login")         # 보조 로그인(`코드로 로그인`): 주소 출력 뒤 stdin 으로 승인 코드를 받는다
LOGIN_MODE_CODE = "code"                # 로그인 요청 본문 `{"mode": "code"}` → 보조 로그인
LOGIN_MODES = (LOGIN_MODE_CODE,)
RECEIVE_ACP = "acp"                     # 로그인 응답의 받기 방식(agy 가 브라우저를 열고 끝을 받는다. 화면에 주소·코드 칸이 없다)
ACP_EXIT_WAIT_S = 5.0                   # stdin 을 닫은 뒤 agy 가 스스로 끝나기를 기다리는 한도(관찰: 0.02초에 0 으로 끝난다)
# ACP 결과 → 흐름의 실패 사유 코드(취소·시간 초과는 흐름 상태 cancelled·timeout)
ACP_FAIL = {acp_login.AUTH_FAILED: "auth_failed", acp_login.DENIED: "cancelled", acp_login.ACP_UNSUPPORTED: "acp_unsupported"}
USAGE_ARGS = ("usage", "--json")        # 로그인 확인용 무료 읽기(모델 호출 아님)
USAGE_TIMEOUT_S = 20.0
# 출력 줄 → 실패 사유 코드(먼저 맞는 것). 줄 원문은 두지 않는다
FAIL_MARKERS = ((re.compile(r"invalid_grant", re.I), "invalid_code"),
                (re.compile(r"token exchange failed", re.I), "token_exchange_failed"),
                (re.compile(r"login cancelled", re.I), "cancelled"))
CHECK_TIMEOUT_S = 45.0                  # 연결 확인 호출의 프로세스 한도(`--print-timeout` 30초보다 길다)
CHECK_WAIT_S = 60.0                     # 진행 중인 확인을 기다리는 쪽의 한도
OUTPUT_MAX = 64 * 1024
NOTE_UNSUPPORTED_INSTALL = cli_locate.UNSUPPORTED_INSTALL
NOTE_ABOVE_TESTED = "version_above_tested"
NOTE_CHECK_FAILED = "check_failed"
NOTE_CHECK_TIMEOUT = "check_timeout"
NOTE_VERSION_UNREADABLE = "version_unreadable"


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


def usage_ok(returncode, text) -> bool:
    """`agy usage --json` 결과가 로그인된 계정의 응답인가(종료 코드 0, JSON 의 `status` 가 `SUCCESS`). 나머지 값은 읽지 않는다."""
    if returncode != 0 or not isinstance(text, str):
        return False
    try:
        doc = json.loads(text[:OUTPUT_MAX])
    except ValueError:
        return False
    return isinstance(doc, dict) and doc.get("status") == "SUCCESS"


def _let_exit(proc, wait_s: float = None):
    """stdin 을 닫은 자식이 스스로 끝나기를 기다린다. 한도 안에 끝나지 않으면 그 프로세스 하나만 끝낸다(트리는 끝내지 않는다). 종료 코드(모르면 None)."""
    try:
        return proc.wait(timeout=ACP_EXIT_WAIT_S if wait_s is None else wait_s)
    except Exception:
        pass
    try:
        proc.kill()
        return proc.wait(timeout=5)
    except Exception:
        return None


class AgyAuth(web_login.WebLoginAuth):
    route_id = "gemini.agy"
    cli_name = AGY.name
    login_args = LOGIN_ARGS
    login_modes = LOGIN_MODES
    thread_tag = "agy"
    receive = web_login.RECEIVE_PASTE          # 보조 로그인(`mode="code"`)의 받기 방식. 기본 로그인은 RECEIVE_ACP
    auto_check = False                         # `status()` 는 모델 호출 1회라 서비스가 시작·주기로 부르지 않는다(A-21). 대신 `renew()` 가 무료 읽기로 연결을 이어 둔다

    def __init__(self, ctx, *, locator: CliLocator | None = None, spawner: "spawn.ChildSpawner | None" = None, cache=None):
        super().__init__(ctx)
        self.acp_init_timeout_s = acp_login.INIT_TIMEOUT_S
        self._cache = cache
        self._blocked: str | None = None
        self._flight: _Flight | None = None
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
    def locator(self):
        """agy 를 찾는 객체(연결되지 않은 컨텍스트면 None). 모델 목록 조회(`models`)가 같은 찾기·생성 규칙을 쓴다."""
        return self._loc

    @property
    def spawner(self):
        return self._sp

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
            return RouteStatus("logged_in", ins.version, checked_at=now, env_keys=env_keys, notes=notes)
        if verdict == "auth":
            return RouteStatus("logged_out", ins.version, checked_at=now, env_keys=env_keys, notes=notes)
        return RouteStatus("unknown", ins.version, checked_at=now, env_keys=env_keys, notes=(*notes, NOTE_CHECK_FAILED))

    # ---------- 로그인: 기본은 ACP 자동 로그인, 보조는 승인 코드 붙여 넣기(web_login.WebLoginAuth) ----------
    def login(self, mode: str | None = None) -> dict:
        """`mode` 없음: ACP `authenticate`(agy 가 브라우저를 열고 로컬 콜백으로 끝낸다). `mode="code"`: 창 없는 `agy acp --login` + 승인 코드 붙여 넣기."""
        if mode == LOGIN_MODE_CODE:
            return super().login()
        if mode is not None:
            raise ConnectError(422, "invalid")
        flow = self._spawn_flow(ACP_ARGS, "awaiting_browser", stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        try:
            threading.Thread(target=self._acp_run, args=(flow,), daemon=True, name="wask-agy-login-acp").start()
        except BaseException as e:
            web_login.end(flow.proc)
            flow.close_stdin()
            flow.finish(("failed", "login_failed"))
            if isinstance(e, Exception):
                raise ConnectError(500, "login_failed")
            raise
        return {"kind": "browser", "login_id": flow.id, "receive": RECEIVE_ACP, "expires_at": flow.expires_at, "url": None}

    def _acp_run(self, flow) -> None:
        """ACP 흐름 하나를 끝까지 본다. 취소·시간 초과는 자식 트리를 끝낸다. 그 밖(성공·실패·자식 종료)은 stdin 을 닫아 agy 가 스스로 끝나게 하고,
        `ACP_EXIT_WAIT_S` 안에 끝나지 않으면 agy 프로세스 하나만 끝낸다(트리는 건드리지 않는다: agy 가 연 브라우저를 닫지 않는다)."""
        proc = flow.proc
        ch = acp_login.Channel(proc.stdin, proc.stdout)
        try:
            ch.start("wask-agy-login-acp-read")
            got = acp_login.authenticate(ch, deadline=flow.deadline, stop=flow.cancelled, init_timeout=self.acp_init_timeout_s)
            if got in (acp_login.STOPPED, acp_login.TIMEOUT) or flow.cancelled.is_set():
                web_login.end(proc)
                ch.close()
                flow.finish(("cancelled", None) if flow.cancelled.is_set() or got == acp_login.STOPPED else ("timeout", None))
                return
            ch.close()
            rc = _let_exit(proc)
            if got == acp_login.OK or (got == acp_login.EXITED and rc == 0):
                outcome = self._after_exit(0)                    # `agy usage --json` 한 번으로 확인하고 상태 캐시에 쓴다
            elif got == acp_login.EXITED:
                outcome = ("failed", ACP_FAIL[acp_login.AUTH_FAILED])
            else:
                outcome = ("failed", ACP_FAIL.get(got, "login_failed"))
            flow.finish(("cancelled", None) if flow.cancelled.is_set() else outcome)
        except BaseException:
            web_login.end(proc)
            flow.finish(("failed", "login_failed"))
        finally:
            ch.close()
            reader = ch.reader
            if reader is not None:
                reader.join(2.0)
            if reader is None or not reader.is_alive():      # 읽는 중에 닫으면 막힐 수 있어 읽기가 끝난 뒤에만 닫는다
                try:
                    proc.stdout.close()
                except Exception:
                    pass

    def _login_parts(self) -> tuple:
        loc, sp = self._loc, self._sp
        if loc is None or sp is None:
            return None, None
        return loc, spawn.ChildSpawner(loc, environ=sp.environ, popen_cls=subprocess.Popen)    # 잡 오브젝트 없음(취소·시간 초과는 트리를 끝낸다)

    def _classify_line(self, line: str) -> str | None:
        for rx, code in FAIL_MARKERS:
            if rx.search(line or ""):
                return code
        return None

    def _confirm_status(self):
        """`agy usage --json` 한 번으로 로그인됨을 확인한다(연결 확인의 모델 호출을 하지 않는다). 차단 중이면 상태를 바꾸지 않는다(None: 실패)."""
        if self.blocked:
            return None
        loc, sp = self._loc, self._sp
        located = loc.find() if loc is not None else None
        if located is None or sp is None:
            return None
        pr = sp.probe(located, USAGE_ARGS, timeout=USAGE_TIMEOUT_S)
        prev = self.status_cache.get(self.route_id) if self.status_cache is not None else RouteStatus()
        state = "logged_in" if usage_ok(pr.returncode, pr.stdout) else "unknown"
        return RouteStatus(state, prev.version, None, self._now(), self._env_keys(), prev.notes)

    def renew(self) -> RouteStatus | None:
        """이미 연결 확인된 경로의 상태를 `agy usage --json` 한 번(모델 호출 아님)으로 다시 쓴다. 로그인됨으로 확인될 때만 값을 주고,
        실패하거나 차단 중이면 None(상태를 건드리지 않으므로 마지막 확인이 TTL 로 사라지게 둔다)."""
        st = self._confirm_status()
        return st if st is not None and st.state == "logged_in" else None

    def logout(self) -> dict:
        raise ConnectError(501, "not_implemented")             # 로그아웃 하위 명령이 없다(대화형 `/logout` 뿐)
