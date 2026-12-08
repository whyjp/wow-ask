"""CLI 웹 로그인 공용 흐름(docs/36e 4.2·4.3). `codex.cli`·`claude.cli` 의 로그인이 같은 모양이라 한 곳에 둔다.

로그인은 앱 안의 웹(브라우저) 방식이다. 터미널 창을 열지 않는다: 벤더 로그인 명령(`LOGIN_ARGS`)을 창 없는 자식 프로세스
(`CREATE_NO_WINDOW`, `stdin=DEVNULL`, stdout·stderr 합침, 잡 오브젝트 없이)로 실행하고, 브라우저는 CLI 가 연다(와스크는 또 열지 않는다).
CLI 가 출력한 https 인증 주소만 `auth_url.py`(공통 검증기)로 골라 응답의 `url` 로 FE 에 넘긴다(FE 가 "브라우저가 열리지 않으면 이 주소를 여세요" 링크로 보인다).
토큰은 CLI 가 보관한다(와스크는 만지지 않는다). 출력은 읽은 뒤 버린다(주소 하나만 남는다).

- 응답 `{"kind": "browser", "login_id", "receive": "loopback", "expires_at", "url": https 주소|None}`.
- 흐름 상태 `login_state(login_id)`: awaiting_browser → succeeded(종료 코드 0 이고 공급자의 `status()` 가 `LOGIN_OK_STATES` 안. 이때 상태 캐시도 그 값으로 쓴다)
  | failed | cancelled | timeout(`login_timeout_s`).
- `login()` 은 락 안에서 흐름 자리를 먼저 잡으므로 동시에 불려도 로그인 프로세스는 하나다(나머지는 409 `login_in_progress`).
- `login_cancel(login_id)` 와 시간 초과는 자식 프로세스 트리를 끝낸다. 정상 종료한 자식 뒤에는 정리하지 않는다(브라우저가 CLI 의 자손이어도 닫지 않는다).
- 창 없이 실행했을 때 브라우저가 실제로 열리는지, 주소 출력 형식, 승인 코드를 붙여 넣는 단계가 있는지는 확인하지 못했다 `[미검증]`.
  붙여 넣는 단계가 있으면 stdin 이 없으므로 시간 초과로 끝난다.

하위 클래스가 채우는 것: `route_id`, `cli_name`(argv[0], 생성 래퍼가 찾은 실행 파일로 바꾼다), `login_args`, `thread_tag`, `LOGIN_OK_STATES`,
`status()`, `_login_parts()`(찾기·창 없는 생성 래퍼).
"""
from __future__ import annotations

import secrets
import subprocess
import threading
import time
from dataclasses import replace

from wask.connect import auth_url, cli_locate, jobobj, spawn
from wask.connect.errors import ConnectError
from wask.connect.status import BaseAuth

LOGIN_TIMEOUT_S = 300.0        # 브라우저에서 끝내기를 기다리는 한도. 넘으면 자식 프로세스를 끝낸다
URL_WAIT_S = 3.0               # 로그인 응답 전에 인증 주소가 출력되기를 기다리는 한도(없으면 url 은 null, 이후 login_state 에 실린다)
NOTE_UNSUPPORTED_INSTALL = cli_locate.UNSUPPORTED_INSTALL
WINDOWLESS = jobobj.CREATE_NO_WINDOW


def unsupported_install_message(cli_name: str) -> str:
    return f"npm 설치 래퍼(.cmd·.bat)는 로그인에 쓸 수 없습니다. 실행 파일 설치본({cli_name}.exe)을 설치하세요."


def end(proc) -> None:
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


class Flow:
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


class WebLoginAuth(BaseAuth):
    cli_name = ""
    login_args: tuple = ()
    thread_tag = ""
    LOGIN_OK_STATES = ("logged_in",)

    def __init__(self, ctx):
        super().__init__(ctx)
        self._lock = threading.Lock()
        self._flow = None
        self.login_timeout_s = LOGIN_TIMEOUT_S
        self.url_wait_s = URL_WAIT_S

    # ---------- 하위 클래스가 채운다 ----------
    def _login_parts(self) -> tuple:
        """(locator, 창 없는 생성 래퍼). 연결되지 않은 컨텍스트면 (None, None). 래퍼는 잡 오브젝트 없이(`popen_cls=subprocess.Popen`) 만든다:
        정상 종료 때 CLI 가 연 브라우저를 닫지 않기 위해서다."""
        return None, None

    def _now(self) -> float:
        c = self.ctx.clock
        return float(c()) if callable(c) else float(c)

    # ---------- 로그인(웹 OAuth, 창 없는 자식 프로세스) ----------
    def login(self) -> dict:
        loc, plain = self._login_parts()
        if loc is None or plain is None:
            raise ConnectError(501, "not_implemented")
        if loc.find() is None:
            raise ConnectError(409, "not_installed")
        now = self._now()
        flow = Flow(None, now, now + self.login_timeout_s, time.monotonic() + self.login_timeout_s)
        with self._lock:                                     # 자리표시 흐름을 먼저 등록한다: 동시에 불려도 프로세스는 하나다
            if self._flow is not None and not self._flow.finished():
                raise ConnectError(409, "login_in_progress")
            self._flow = flow
        try:
            proc = plain.popen([self.cli_name, *self.login_args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               text=True, encoding="utf-8", errors="replace", creationflags=WINDOWLESS)
        except BaseException as e:
            self._release(flow)
            if isinstance(e, spawn.SpawnRefused):
                if e.code == NOTE_UNSUPPORTED_INSTALL:
                    raise ConnectError(409, NOTE_UNSUPPORTED_INSTALL, unsupported_install_message(self.cli_name))
                raise ConnectError(409, "not_installed")
            if isinstance(e, FileNotFoundError):
                raise ConnectError(409, "not_installed")
            if isinstance(e, Exception):
                raise ConnectError(500, "login_failed")
            raise
        flow.proc = proc
        try:
            flow.reader = threading.Thread(target=self._read, args=(flow,), daemon=True, name=f"wask-{self.thread_tag}-login-out")
            flow.reader.start()
            threading.Thread(target=self._watch, args=(flow,), daemon=True, name=f"wask-{self.thread_tag}-login-watch").start()
        except BaseException as e:
            end(proc)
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
                found = auth_url.find_auth_urls(line)
                best = next((u for u in found if auth_url.has_auth_hint(u)), None)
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
                    end(proc)
                    flow.finish(("cancelled", None))
                    return
                rc = proc.poll()
                if rc is not None:
                    flow.finish(self._after_exit(rc))
                    return
                if time.monotonic() >= flow.deadline:
                    end(proc)
                    flow.finish(("timeout", None))
                    return
                flow.cancelled.wait(0.1)
        except BaseException:
            end(proc)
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
            if st.state in self.LOGIN_OK_STATES:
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
                end(f.proc)
            f.done.wait(5.0)
        return {"state": f.view()["state"]}

    def in_progress(self) -> bool:
        with self._lock:
            f = self._flow
        return f is not None and not f.finished()
