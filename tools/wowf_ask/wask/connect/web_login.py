"""CLI 웹 로그인 공용 흐름(docs/36e 4.2·4.3). `codex.cli`·`claude.cli`·`gemini.agy` 의 로그인이 같은 모양이라 한 곳에 둔다.

로그인은 앱 안의 웹(브라우저) 방식이다. 터미널 창을 열지 않는다: 벤더 로그인 명령(`login_args`)을 창 없는 자식 프로세스
(`CREATE_NO_WINDOW`, stdout·stderr 합침, 잡 오브젝트 없이)로 실행한다. CLI 가 출력한 https 인증 주소만 `auth_url.py`(공통 검증기)로 골라
응답의 `url` 로 FE 에 넘긴다. 토큰은 CLI 가 보관한다(와스크는 만지지 않는다). 출력은 읽은 뒤 버린다(주소 하나와 실패 사유 코드만 남는다).

받기 방식(`receive`, 하위 클래스가 정한다):
- `loopback`(codex·claude): stdin 은 `DEVNULL`. 브라우저는 CLI 가 열고 CLI 의 로컬 콜백이 끝을 받는다. 흐름은 awaiting_browser 로 시작한다.
- `paste`(agy 의 보조 로그인 `코드로 로그인`): stdin 은 파이프. CLI 는 주소를 출력한 뒤 승인 코드(또는 도착한 페이지의 전체 주소)를 stdin 에서 기다린다. 사용자가 화면의
  "승인 코드" 칸에 붙여 넣으면 `login_code()` 가 정리한 값에 줄바꿈을 붙여 한 번 쓰고 stdin 을 닫는다. 흐름은 awaiting_code 로 시작한다.
  코드 값은 흐름 객체·로그·기록·예외 문구 어디에도 두지 않는다.

- 응답 `{"kind": "browser", "login_id", "receive", "expires_at", "url": https 주소|None}`.
- 흐름 상태 `login_state(login_id)`: awaiting_browser | awaiting_code → exchanging(paste 만, 코드를 넘긴 뒤) →
  succeeded(종료 코드 0 이고 `_confirm_status()` 가 `LOGIN_OK_STATES` 안. 이때 상태 캐시도 그 값으로 쓴다) | failed(`error_code`) | cancelled | timeout(`login_timeout_s`).
  실패 사유는 하위 클래스의 `_classify_line()` 이 출력 줄에서 고른 코드가 있으면 그것이고, 없으면 `login_failed` 다.
- `login()` 은 락 안에서 흐름 자리를 먼저 잡으므로 동시에 불려도 로그인 프로세스는 하나다(나머지는 409 `login_in_progress`).
- `login_cancel(login_id)` 와 시간 초과는 자식 프로세스 트리를 끝낸 뒤 stdin 을 닫는다. 정상 종료한 자식 뒤에는 정리하지 않는다(브라우저가 CLI 의 자손이어도 닫지 않는다).
- loopback 경로에서 창 없이 실행했을 때 브라우저가 실제로 열리는지와 주소 출력 형식은 확인하지 못했다 `[미검증]`.

받기 방식이 다른 로그인(agy 의 ACP 자동 로그인)은 하위 클래스가 `_spawn_flow()`(흐름 자리·생성·오류 변환)와 `Flow`·`login_state`·`login_cancel` 을 함께 쓴다.

하위 클래스가 채우는 것: `route_id`, `cli_name`(argv[0], 생성 래퍼가 찾은 실행 파일로 바꾼다), `login_args`, `thread_tag`, `receive`, `LOGIN_OK_STATES`,
`status()`, `_login_parts()`(찾기·창 없는 생성 래퍼). 필요하면 `_classify_line()`(실패 사유), `_confirm_status()`(성공 확인, 기본은 `status()`).
"""
from __future__ import annotations

import secrets
import subprocess
import unicodedata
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
CODE_MAX = 1024                # 붙여 넣는 승인 코드(또는 도착 주소)의 상한(API 본문 상한과 같다)
RECEIVE_LOOPBACK, RECEIVE_PASTE = "loopback", "paste"


def clean_code(code) -> str | None:
    """붙여 넣은 승인 코드를 정리한다. 공백·제어 문자를 모두 지우고(중간의 줄바꿈이 두 번째 입력 줄이 되지 않게) 남은 것이
    인쇄 가능한 ASCII 이고 1~`CODE_MAX` 자일 때만 돌려준다. 도착 페이지의 전체 주소도 그대로 통과한다. 맞지 않으면 None(값은 어디에도 남기지 않는다)."""
    if not isinstance(code, str):
        return None
    out = "".join(ch for ch in code if not ch.isspace() and unicodedata.category(ch)[0] != "C")
    if not out or len(out) > CODE_MAX or not all(0x21 <= ord(ch) <= 0x7E for ch in out):
        return None
    return out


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

    def __init__(self, proc, started, expires_at, deadline, state="awaiting_browser"):
        self.proc, self.id = proc, secrets.token_urlsafe(12)
        self.started, self.expires_at, self.deadline = started, expires_at, deadline
        self.url: str | None = None
        self.url_hinted = False                  # url 이 인증 단서가 있는 주소로 확정됐다
        self.reason: str | None = None           # 출력에서 고른 실패 사유 코드(원문은 두지 않는다)
        self.reader = None
        self.state, self.error_code = state, None
        self.cancelled, self.done, self.url_seen = threading.Event(), threading.Event(), threading.Event()
        self._lock = threading.Lock()

    def finished(self) -> bool:
        return self.done.is_set()

    def finish(self, outcome) -> None:
        with self._lock:
            if not self.done.is_set():
                self.state, self.error_code = outcome
                self.done.set()

    def close_stdin(self) -> None:
        stdin = getattr(self.proc, "stdin", None)
        if stdin is not None:
            try:
                stdin.close()
            except Exception:
                pass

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
    receive = RECEIVE_LOOPBACK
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

    def _classify_line(self, line: str) -> str | None:
        """출력 한 줄에서 실패 사유 코드를 고른다(없으면 None). 줄 원문은 어디에도 두지 않는다."""
        return None

    def _confirm_status(self):
        """종료 코드 0 뒤에 로그인됨을 확인하는 상태(`RouteStatus`). 기본은 공급자의 `status()` 한 번."""
        return self.status()

    def _now(self) -> float:
        c = self.ctx.clock
        return float(c()) if callable(c) else float(c)

    # ---------- 로그인(웹 OAuth, 창 없는 자식 프로세스) ----------
    def login(self) -> dict:
        paste = self.receive == RECEIVE_PASTE
        flow = self._spawn_flow(self.login_args, "awaiting_code" if paste else "awaiting_browser",
                                stdin=subprocess.PIPE if paste else subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, encoding="utf-8", errors="replace")
        proc = flow.proc
        try:
            flow.reader = threading.Thread(target=self._read, args=(flow,), daemon=True, name=f"wask-{self.thread_tag}-login-out")
            flow.reader.start()
            threading.Thread(target=self._watch, args=(flow,), daemon=True, name=f"wask-{self.thread_tag}-login-watch").start()
        except BaseException as e:
            end(proc)
            flow.close_stdin()
            flow.finish(("failed", "login_failed"))
            if isinstance(e, Exception):
                raise ConnectError(500, "login_failed")
            raise
        flow.url_seen.wait(self.url_wait_s)
        return {"kind": "browser", "login_id": flow.id, "receive": self.receive, "expires_at": flow.expires_at, "url": flow.url}

    def _spawn_flow(self, args, state: str, **popen_kw) -> Flow:
        """로그인 흐름 자리를 잡고 `<cli> args…` 를 창 없는 자식으로 띄운다(받기 방식이 다른 하위 클래스의 로그인도 같은 규칙을 쓴다).
        찾지 못함·래퍼 설치·생성 실패는 ConnectError 로 바꾸고 자리를 비운다. 동시에 불려도 프로세스는 하나다(나머지는 409 `login_in_progress`)."""
        loc, plain = self._login_parts()
        if loc is None or plain is None:
            raise ConnectError(501, "not_implemented")
        if loc.find() is None:
            raise ConnectError(409, "not_installed")
        now = self._now()
        flow = Flow(None, now, now + self.login_timeout_s, time.monotonic() + self.login_timeout_s, state=state)
        with self._lock:                                     # 자리표시 흐름을 먼저 등록한다: 동시에 불려도 프로세스는 하나다
            if self._flow is not None and not self._flow.finished():
                raise ConnectError(409, "login_in_progress")
            self._flow = flow
        try:
            flow.proc = plain.popen([self.cli_name, *args], creationflags=WINDOWLESS, **popen_kw)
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
        return flow

    def _release(self, flow) -> None:
        """프로세스를 만들지 못한 자리표시 흐름을 끝내고 자리를 비운다."""
        flow.finish(("failed", "login_failed"))
        with self._lock:
            if self._flow is flow:
                self._flow = None

    def _read(self, flow) -> None:
        """자식 출력을 읽어 인증 주소와 실패 사유 코드만 남기고 나머지는 버린다(토큰·이메일 등은 어디에도 두지 않는다). 인증 단서가 있는 주소가 나오면 그것이 확정이고
        (`url_seen`), 단서 없는 주소는 더 나은 것이 없을 때의 임시 값이다(`login()` 은 확정을 `url_wait_s` 까지 기다린다).
        실패 사유는 주소가 나온 뒤의 줄에서도 본다(코드 교환 실패 문구는 주소 뒤에 나온다)."""
        try:
            for line in flow.proc.stdout:
                try:
                    reason = self._classify_line(line)
                except Exception:
                    reason = None
                if reason:
                    flow.reason = reason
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
                    end(proc)                                # 트리를 먼저 끝낸다(stdin 을 먼저 닫으면 CLI 가 EOF 로 먼저 끝나 손자가 트리에서 빠진다)
                    flow.close_stdin()
                    flow.finish(("cancelled", None))
                    return
                rc = proc.poll()
                if rc is not None:
                    reader = flow.reader                     # 마지막 줄(실패 문구)까지 읽은 뒤 판정한다
                    if reader is not None:
                        reader.join(2.0)
                    outcome = self._after_exit(rc)
                    if outcome[0] == "failed" and outcome[1] == "login_failed" and flow.reason:
                        outcome = ("failed", flow.reason)
                    flow.finish(outcome)
                    return
                if time.monotonic() >= flow.deadline:
                    end(proc)
                    flow.close_stdin()
                    flow.finish(("timeout", None))
                    return
                flow.cancelled.wait(0.1)
        except BaseException:
            end(proc)
            flow.finish(("failed", "login_failed"))
        finally:
            flow.close_stdin()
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
            st = self._confirm_status()
            if st is None:
                return outcome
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

    def login_code(self, login_id: str, code: str) -> dict:
        """paste 흐름에 승인 코드를 한 번 넘긴다: 정리한 값과 줄바꿈을 stdin 에 쓰고 닫는다. 값은 이 함수 밖으로 나가지 않는다
        (흐름 객체에 두지 않고, 예외 문구에도 넣지 않는다). 줄바꿈은 `"\n"`(텍스트 모드라 Windows 에서 `\r\n` 으로 나간다. 콘솔 Enter 와 같다 `[미검증]`)."""
        if self.receive != RECEIVE_PASTE:
            raise ConnectError(501, "not_implemented")
        f = self._flow_for(login_id)
        if f is None:
            raise ConnectError(404, "not_found")
        clean = clean_code(code)
        if clean is None:
            raise ConnectError(422, "bad_code")
        with f._lock:
            if f.done.is_set() or f.state != "awaiting_code" or f.proc is None:
                raise ConnectError(409, "bad_state")
            f.state = "exchanging"
        try:
            f.proc.stdin.write(clean + "\n")
            f.proc.stdin.flush()
        except Exception:                      # 자식이 이미 끝났다(파이프 닫힘): 판정은 감시 스레드가 종료 코드로 한다
            pass
        finally:
            clean = None
            f.close_stdin()
        return {"state": "exchanging"}

    def login_cancel(self, login_id: str) -> dict:
        f = self._flow_for(login_id)
        if f is None:
            raise ConnectError(404, "not_found")
        if not f.finished():
            f.cancelled.set()
            if f.proc is not None:
                end(f.proc)
            f.close_stdin()
            f.done.wait(5.0)
        return {"state": f.view()["state"]}

    def in_progress(self) -> bool:
        with self._lock:
            f = self._flow
        return f is not None and not f.finished()
