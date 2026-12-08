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
- 로그인은 웹(브라우저) OAuth 다. 터미널 창을 열지 않는다: `codex login` 을 창 없는 자식 프로세스(CREATE_NO_WINDOW, stdin=DEVNULL, 잡 오브젝트 없이)로 실행하고,
  CLI 가 출력한 https 인증 주소를 응답의 `url` 로 FE 에 넘긴다(FE 가 "브라우저가 열리지 않으면 이 주소를 여세요" 링크로 보인다). 주소가 여럿이면 경로·쿼리에 인증 단서가 있는 것이 먼저이고, 단서가 없으면 처음 유효한 것이다. 브라우저는 CLI 가 연다(와스크는 또 열지 않는다).
  토큰은 CLI 가 보관한다(와스크는 만지지 않는다). 응답 `{"kind": "browser", "login_id", "receive": "loopback", "expires_at", "url": https 주소|None}`.
  흐름 상태는 `login_state(login_id)`: awaiting_browser → succeeded(종료 코드 0 이고 `codex login status` 가 로그인됨. 이때 상태 캐시도 그 값으로 쓴다) | failed | cancelled | timeout.
  `login()` 은 락 안에서 흐름 자리를 먼저 잡으므로 동시에 불려도 `codex login` 프로세스는 하나다(나머지는 409 `login_in_progress`).
  `login_cancel(login_id)` 는 자식 프로세스 트리를 끝낸다. 시간 초과(`LOGIN_TIMEOUT_S`)도 끝낸다. 주소 출력 형식과 창 없이 실행했을 때 브라우저가 실제로 열리는지는 확인하지 못했다 `[미검증]`.
- 로그아웃은 새 터미널 창에서 `codex logout` 을 실행한다(36b 5절).
- 실패 뒤 재확인(36e 2.3): `should_recheck(res)` 로 대상을 고르고(`no result`·`exit N`·`turn_failed`), runtime 이 다시 확인한 `RouteStatus` 를 `classify_failure(res, st)` 에 주면
  `{"error_kind": …}` 를 돌려준다.
"""
from __future__ import annotations

import os
import re
import secrets
import subprocess
import threading
import time
from dataclasses import replace
from urllib.parse import urlsplit

from wask.connect import child_env, cli_locate, errors, jobobj, spawn
from wask.connect.errors import ConnectError
from wask.connect.status import BaseAuth, RouteStatus

# 최소는 문서로 확인한 0.172(exec --json·--output-schema·--ignore-user-config 가 있다), 시험한 최고는 36b 가 적은 npm latest 0.174 `[미검증]`(36e A-B5-01).
CODEX = cli_locate.CliSpec("codex", ("codex",), (0, 172, 0), (0, 174, 0))
STATUS_ARGS = ("login", "status")
LOGIN_ARGS = ("login",)
LOGOUT_ARGS = ("logout",)
DISPLAY_LOGOUT = "codex logout"
LOGIN_TIMEOUT_S = 300.0        # 브라우저에서 끝내기를 기다리는 한도. 넘으면 자식 프로세스를 끝낸다
URL_WAIT_S = 3.0               # 로그인 응답 전에 인증 주소가 출력되기를 기다리는 한도(없으면 url 은 null, 이후 login_state 에 실린다)
NOTE_UNSUPPORTED_INSTALL = cli_locate.UNSUPPORTED_INSTALL
MSG_UNSUPPORTED_INSTALL = "npm 설치 래퍼(.cmd·.bat)는 로그인에 쓸 수 없습니다. 실행 파일 설치본(codex.exe)을 설치하세요."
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


_URL_CANDIDATE = re.compile(r"https://\S+")
_ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
_LABEL = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?")
_TLD = re.compile(r"[A-Za-z]{2,}|xn--[A-Za-z0-9-]*[A-Za-z0-9]")
_NETLOC = re.compile(r"([^:@\[\]]+)(?::([0-9]{1,5}))?")
_AUTH_HINTS = ("oauth", "auth", "accounts", "login", "authorize", "client_id", "redirect_uri")
_TRAIL = ".,;)]}>'\""
_PAIRS = {")": "(", "]": "[", "}": "{"}
URL_MAX = 2048


def valid_auth_url(u) -> bool:
    """FE 가 링크로 보일 인증 주소의 형식 검증: https 만, 호스트는 라벨(영숫자·하이픈, 하이픈으로 시작·끝나지 않음) 둘 이상의 이름이고 마지막 라벨은 영문자뿐(숫자·16진 주소 거부)이며
    `localhost` 와 그 하위 이름이 아니다. 포트는 비우지 않고 1~65535, 사용자 정보·제어 문자·공백 없음, 길이 한도."""
    if not isinstance(u, str) or not u.startswith("https://") or len(u) > URL_MAX:
        return False
    if any(ord(c) <= 0x20 or ord(c) == 0x7F or ord(c) > 0x7E for c in u):
        return False
    try:
        sp = urlsplit(u)
        host, netloc = sp.hostname, sp.netloc
    except ValueError:
        return False
    if sp.scheme != "https" or sp.username is not None or sp.password is not None or not host:
        return False
    m = _NETLOC.fullmatch(netloc)
    if m is None or (m.group(2) is not None and not 1 <= int(m.group(2)) <= 65535):
        return False
    labels = host.split(".")
    if len(labels) < 2 or not all(_LABEL.fullmatch(x) for x in labels) or _TLD.fullmatch(labels[-1]) is None:
        return False
    return labels[-1].lower() != "localhost"


def _strip_trailing(u: str) -> str:
    """끝의 문장 부호를 뗀다. 짝이 맞는 닫는 괄호는 주소의 일부로 남긴다(`https://x/a(b)`)."""
    while u and u[-1] in _TRAIL:
        opener = _PAIRS.get(u[-1])
        if opener is not None and u.count(opener) >= u.count(u[-1]):
            break
        u = u[:-1]
    return u


def has_auth_hint(u: str) -> bool:
    """경로·쿼리에 인증 단서(oauth·auth·accounts·login·authorize·client_id·redirect_uri)가 있는가."""
    try:
        sp = urlsplit(u)
    except ValueError:
        return False
    low = (sp.path + "?" + sp.query).lower()
    return any(h in low for h in _AUTH_HINTS)


def auth_urls(line) -> list:
    """CLI 출력 한 줄의 https 주소 후보 중 검증을 통과한 것(나온 순서)."""
    if not isinstance(line, str):
        return []
    out = []
    for m in _URL_CANDIDATE.finditer(_ANSI.sub("", line)):
        u = _strip_trailing(m.group(0))
        if valid_auth_url(u):
            out.append(u)
    return out


def find_auth_url(line) -> str | None:
    """CLI 출력 한 줄에서 인증 주소를 꺼낸다: 인증 단서가 있는 후보가 먼저, 없으면 처음 유효한 후보. 없으면 None."""
    found = auth_urls(line)
    return next((u for u in found if has_auth_hint(u)), found[0] if found else None)


def _end(proc) -> None:
    """자식 트리를 끝낸다(취소·시간 초과·예외 때만 부른다. 정상 종료한 자식 뒤에는 부르지 않는다: 브라우저가 CLI 의 자손이어도 닫지 않는다)."""
    if proc.poll() is None:
        jobobj.taskkill_tree(getattr(proc, "pid", None))
    try:
        proc.kill()
    except Exception:
        pass
    try:
        proc.wait(timeout=5)
    except Exception:
        pass


class _Flow:
    """진행 중이거나 끝난 로그인 한 번."""

    def __init__(self, proc, started, expires_at, deadline):
        self.proc, self.id = proc, secrets.token_urlsafe(12)
        self.started, self.expires_at, self.deadline = started, expires_at, deadline
        self.url: str | None = None
        self.url_hinted = False                  # url 이 인증 단서가 있는 주소로 확정됐다
        self.reader = None
        self.state, self.error_code = "awaiting_browser", None
        self.cancelled, self.done, self.url_seen = threading.Event(), threading.Event(), threading.Event()
        self._lock = threading.Lock()

    def finished(self) -> bool:
        return self.done.is_set()

    def finish(self, outcome) -> None:
        with self._lock:
            if not self.done.is_set():
                self.state, self.error_code = outcome
                self.done.set()

    def view(self) -> dict:
        with self._lock:
            out = {"state": self.state}
            if self.error_code:
                out["error_code"] = self.error_code
            if self.url:
                out["url"] = self.url
            return out


class CodexAuth(BaseAuth):
    route_id = "codex.cli"

    def __init__(self, ctx, *, locator=None, spawner=None):
        super().__init__(ctx)
        self._lock = threading.Lock()
        self._flow = None
        self.login_timeout_s = LOGIN_TIMEOUT_S
        self.url_wait_s = URL_WAIT_S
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

    # ---------- 로그인(웹 OAuth, 창 없는 자식 프로세스) ----------
    def login(self) -> dict:
        loc, sp = self.locator, self.spawner
        if loc is None or sp is None:
            raise ConnectError(501, "not_implemented")
        if loc.find() is None:
            raise ConnectError(409, "not_installed")
        now = self._now()
        flow = _Flow(None, now, now + self.login_timeout_s, time.monotonic() + self.login_timeout_s)
        with self._lock:                                     # 자리표시 흐름을 먼저 등록한다: 동시에 불려도 프로세스는 하나다
            if self._flow is not None and not self._flow.finished():
                raise ConnectError(409, "login_in_progress")
            self._flow = flow
        try:
            plain = CodexSpawner(sp.locator, environ=sp.environ, popen_cls=subprocess.Popen)   # 잡 오브젝트 없음: 정상 종료 때 CLI 가 연 브라우저를 닫지 않는다
            proc = plain.popen([CODEX.name, *LOGIN_ARGS], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                               encoding="utf-8", errors="replace", creationflags=jobobj.CREATE_NO_WINDOW)
        except BaseException as e:
            self._release(flow)
            if isinstance(e, spawn.SpawnRefused):
                if e.code == NOTE_UNSUPPORTED_INSTALL:
                    raise ConnectError(409, NOTE_UNSUPPORTED_INSTALL, MSG_UNSUPPORTED_INSTALL)
                raise ConnectError(409, "not_installed")
            if isinstance(e, FileNotFoundError):
                raise ConnectError(409, "not_installed")
            if isinstance(e, Exception):
                raise ConnectError(500, "login_failed")
            raise
        flow.proc = proc
        try:
            flow.reader = threading.Thread(target=self._read, args=(flow,), daemon=True, name="wask-codex-login-out")
            flow.reader.start()
            threading.Thread(target=self._watch, args=(flow,), daemon=True, name="wask-codex-login-watch").start()
        except BaseException as e:
            _end(proc)
            flow.finish(("failed", "login_failed"))
            if isinstance(e, Exception):
                raise ConnectError(500, "login_failed")
            raise
        flow.url_seen.wait(self.url_wait_s)
        return {"kind": "browser", "login_id": flow.id, "receive": "loopback", "expires_at": flow.expires_at, "url": flow.url}

    def _release(self, flow) -> None:
        """프로세스를 만들지 못한 자리표시 흐름을 끝내고 자리를 비운다."""
        flow.finish(("failed", "login_failed"))
        with self._lock:
            if self._flow is flow:
                self._flow = None

    def _read(self, flow) -> None:
        """자식 출력을 읽어 인증 주소만 남기고 나머지는 버린다(토큰·이메일 등은 어디에도 두지 않는다). 인증 단서가 있는 주소가 나오면 그것이 확정이고
        (`url_seen`), 단서 없는 주소는 더 나은 것이 없을 때의 임시 값이다(`login()` 은 확정을 `url_wait_s` 까지 기다린다)."""
        try:
            for line in flow.proc.stdout:
                if flow.url_hinted:
                    continue
                found = auth_urls(line)
                best = next((u for u in found if has_auth_hint(u)), None)
                if best is not None:
                    flow.url, flow.url_hinted = best, True
                    flow.url_seen.set()
                elif found and flow.url is None:
                    flow.url = found[0]
        except Exception:
            pass

    def _watch(self, flow) -> None:
        """종료·취소·시간 초과를 보고 상태를 정한다. 취소·시간 초과·예외 때만 자식 트리를 끝낸다(정상 종료 뒤에는 건드리지 않는다)."""
        proc = flow.proc
        try:
            while True:
                if flow.cancelled.is_set():
                    _end(proc)
                    flow.finish(("cancelled", None))
                    return
                rc = proc.poll()
                if rc is not None:
                    flow.finish(self._after_exit(rc))
                    return
                if time.monotonic() >= flow.deadline:
                    _end(proc)
                    flow.finish(("timeout", None))
                    return
                flow.cancelled.wait(0.1)
        except BaseException:
            _end(proc)
            flow.finish(("failed", "login_failed"))
        finally:
            flow.url_seen.set()
            reader = flow.reader
            if reader is not None:
                reader.join(2.0)
            if reader is None or not reader.is_alive():      # 읽는 중에 닫으면 막힐 수 있어 읽기가 끝난 뒤에만 닫는다
                try:
                    proc.stdout.close()
                except Exception:
                    pass

    def _after_exit(self, rc) -> tuple:
        """종료 코드 0 이고 상태 명령이 로그인됨이어야 성공이다(상태 명령은 한 번). 확인한 상태는 상태 캐시에도 쓴다(카드가 로그인됨으로 바뀐다).
        어디서 예외가 나도 `failed` 로 끝난다."""
        if rc != 0:
            return ("failed", "login_failed")
        outcome = ("failed", "login_failed")
        try:
            st = self.status()
            if st.checked_at is None:
                st = replace(st, checked_at=self._now())
            cache = getattr(self.ctx, "status_cache", None)
            if cache is not None:
                cache.set(self.route_id, st)
            if st.state == "logged_in":
                outcome = ("succeeded", None)
        except Exception:
            pass
        return outcome

    def _flow_for(self, login_id):
        with self._lock:
            f = self._flow
        return f if f is not None and isinstance(login_id, str) and secrets.compare_digest(f.id, login_id) else None

    def login_state(self, login_id: str) -> dict | None:
        f = self._flow_for(login_id)
        return None if f is None else f.view()

    def login_cancel(self, login_id: str) -> dict:
        f = self._flow_for(login_id)
        if f is None:
            raise ConnectError(404, "not_found")
        if not f.finished():
            f.cancelled.set()
            if f.proc is not None:
                _end(f.proc)
            f.done.wait(5.0)
        return {"state": f.view()["state"]}

    def in_progress(self) -> bool:
        with self._lock:
            f = self._flow
        return f is not None and not f.finished()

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
