"""트레이 프로세스의 동작(`waskw`·`wask app` 의 기본 동작, docs/36c 11절). Windows 와 macOS(메뉴 막대 아이콘, `wask.host` 가 자식 프로세스 인자와
폴더 열기를 정한다).

프로세스 셋: (1) **트레이 프로세스**(이 모듈): 메인 스레드에서 트레이 아이콘의 메시지 루프를 돌리고, 서비스가 없으면 시작하고(P4b 의 분리 서비스 시작을
그대로 쓴다), 메뉴 동작과 상태 줄을 맡는다. (2) **서비스 프로세스**: `wask serve`(창 없는 분리 프로세스, 서비스 코드는 트레이를 모른다). (3) **창 프로세스**: 필요할 때
트레이가 띄우는 `wask app --window-only`(P4b 의 `app.run`)이고 닫아도 트레이와 서비스는 산다. 창은 하나만 열린다(창 뮤텍스가 막는다).

흐름(`run`): 트레이 뮤텍스를 얻고(이미 있으면 트레이를 또 띄우지 않고 창만 연다) → 서비스 확인·시작 → 트레이 아이콘(메인 스레드) → 아이콘이 보이면 첫 실행 안내와
창 열기 → `종료` 가 오면 **창 → 서비스 → 트레이** 순으로 정리하고 끝낸다(`Controller.shutdown`). `pystray` 가 없으면(`TrayUnavailable`) 트레이 없이 창만 연다.

바깥 동작(뮤텍스, 서비스 시작, 창 함수, 로그 파일)은 `Deps` 로 받는다: 이 모듈은 창·단일 인스턴스 모듈(`wask.app*`, `file_log`)을 직접 부르지 않고,
조립은 명령 진입점(`cli`)이 한다. 시험이 같은 자리에 가짜를 준다. 서비스 실행 경로와 답 경로가 import 하지 않는다(`wask serve` 는 이 모듈을 모른다).
"""
from __future__ import annotations

import json
import os
import subprocess
import threading
import time
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import wask.service_control as service_control
import wask.proc_identity as proc_identity
import wask.service_info as service_info
import wask.tray as tray
import wask.wask_paths as wask_paths
from wask.host import Host, host_for

TITLES = {wask_paths.PROD: "와스크", wask_paths.DEV: "와스크 (dev)"}
STATUS_EVERY_S = 3.0             # 상태 줄을 새로 읽는 간격
STATE_TIMEOUT_S = 2.0
STATE_MAX_BYTES = 1024 * 1024    # /api/state 응답을 이보다 많이 읽지 않는다
NOTICE_MAX_BYTES = 64 * 1024
WINDOW_CLOSE_WAIT_S = 6.0        # 창 프로세스가 닫기 요청에 끝나기를 기다리는 시간. 넘으면 종료시킨다
SERVICE_STOP_WAIT_S = 15.0       # 서비스가 제어 파일의 종료 요청에 끝나기를 기다리는 시간. 넘으면 강제로 끝낸다
FORCE_WAIT_S = 3.0
POLL_S = 0.2
CREATE_NO_WINDOW = 0x08000000
NOTICE_FILE = "tray.json"
NOTICE_SCHEMA = 1
PROVIDERS_PATH = "/?view=providers"

# 창 프로세스를 띄우는 한 줄 프로그램: 창 없는 시작 파일(`waskw`)과 같은 진입(`main_gui`)이라 실패가 메시지 상자로 보인다
WINDOW_CODE = "import sys; import wask.cli as c; sys.exit(c.main_gui(sys.argv[1:]))"

FIRST_RUN_TITLE = "와스크가 트레이에서 실행 중입니다"
FIRST_RUN_TEXT = ("아이콘이 보이지 않으면 작업 표시줄 오른쪽의 숨겨진 아이콘(^) 안에 있습니다. 항상 보이게 하려면 "
                  "설정 > 개인 설정 > 작업 표시줄 > 기타 시스템 트레이 아이콘에서 켜세요.")
UPDATE_TEXT = "이 판에는 새 버전 확인이 없습니다. 트레이를 종료한 뒤 uv tool upgrade wow-ask 를 실행하세요."


class ServiceUnavailable(Exception):
    """서비스를 찾거나 시작하지 못했다(메시지는 사용자에게 보인다)."""


def title_for(variant: str) -> str:
    return TITLES.get(variant, TITLES[wask_paths.PROD])


def tray_mutex_name(window_mutex_name: str) -> str:
    """창 뮤텍스 이름(`Local\\wask-app-<변형>-<해시>`)에서 트레이 뮤텍스 이름을 만든다(같은 변형·쓰기 위치는 트레이도 하나)."""
    return window_mutex_name.replace("wask-app-", "wask-tray-", 1)


# ---------------------------------------------------------------- 바깥 동작의 기본 구현
def fetch_state(url: str, *, timeout: float = STATE_TIMEOUT_S) -> "dict | None":
    """서비스의 `/api/state`. 못 읽으면 None."""
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            d = json.loads(r.read(STATE_MAX_BYTES).decode("utf-8"))
    except (OSError, ValueError, RecursionError, OverflowError):      # 깊이 중첩된 JSON 은 RecursionError 다
        return None
    return d if isinstance(d, dict) else None


def _hidden_run(args: list, *, run=subprocess.run, host=None):
    return run(args, capture_output=True, stdin=subprocess.DEVNULL, **(host or host_for()).popen_kwargs(CREATE_NO_WINDOW))


# 아래 셋은 Windows 의 `taskkill` 이다. 다른 OS 에서는 명령이 없어(OSError) 아무것도 보내지 않는다: 우리가 띄운 창 프로세스는
# `close_windows` 가 기다린 뒤 `terminate` 로 닫고, 정체를 확인하지 못한 프로세스(`proc_identity` 는 Windows 만 읽는다)는 건드리지 않는다.
def close_politely(pid: int, *, run=subprocess.run, host=None) -> None:
    """프로세스의 창에 닫기 요청을 보낸다(`taskkill /PID`, 강제 아님). 창이 닫히면서 창 크기·위치가 저장된다."""
    try:
        _hidden_run(["taskkill", "/PID", str(pid)], run=run, host=host)
    except OSError:
        pass


def kill_tree(pid: int, *, run=subprocess.run, host=None) -> None:
    """프로세스와 그 자식을 강제로 끝낸다(`taskkill /F /T`). 정체를 확인한 와스크 서비스가 종료 요청에 응하지 않을 때만 쓴다
    (서비스의 자식인 `claude`·MCP 프로세스도 함께 끝내야 한다)."""
    try:
        _hidden_run(["taskkill", "/PID", str(pid), "/F", "/T"], run=run, host=host)
    except OSError:
        pass


def kill_process(pid: int, *, run=subprocess.run, host=None) -> None:
    """프로세스 하나만 강제로 끝낸다(`taskkill /F`, 자식 트리는 건드리지 않는다). 정체를 확인한 창 프로세스가 닫기 요청에 응하지 않을 때만 쓴다."""
    try:
        _hidden_run(["taskkill", "/PID", str(pid), "/F"], run=run, host=host)
    except OSError:
        pass


def open_folder(path: Path) -> None:
    """OS 의 파일 관리자로 연다(Windows 탐색기, macOS Finder). 열지 못하면 OSError."""
    host_for().open_folder(path)


@dataclass
class Deps:
    """바꿔 끼울 수 있는 바깥 동작. 앞의 다섯은 조립하는 쪽(`cli`)이 반드시 준다(창·단일 인스턴스·로그 모듈에 닿는다)."""
    acquire: Callable                  # () -> 잠금(release() 가 있다) | None(이미 트레이가 있다)
    ensure_service: Callable           # (wait_s) -> service.json 내용. 못 하면 ServiceUnavailable
    run_window: Callable               # () -> 종료 코드: 이 프로세스에서 창을 연다(두 번째 실행과 트레이 없는 폴백)
    open_log: Callable                 # (경로) -> 열린 로그 파일(창 프로세스의 출력)
    read_app_info: Callable            # (경로) -> 열린 창 정보 dict | None
    say: Callable = lambda msg: None
    notify_error: Callable = lambda title, text: None
    make_tray: Callable = tray.Tray
    spawn: Callable = subprocess.Popen
    read_service: Callable = service_info.read
    fetch_state: Callable = fetch_state
    send_control: Callable = service_control.send
    open_folder: Callable = open_folder
    close_politely: Callable = close_politely
    kill_tree: Callable = kill_tree
    kill_process: Callable = kill_process
    identity: Callable = proc_identity.identity     # (pid) -> {"created", "exe"} | None: 정체를 확인한 프로세스만 닫거나 끝낸다
    environ: "dict | None" = None
    sleep: Callable = time.sleep
    clock: Callable = time.monotonic
    host: Host = field(default_factory=host_for)    # 창 프로세스의 생성 인자(`Host.popen_kwargs`)를 정하는 OS


# ---------------------------------------------------------------- 상태 줄
def status_text(status: dict) -> str:
    """`서비스 실행 중 · 게임 연결됨 · 질문 처리 멈춤 · 모델 선택 필요` 모양의 한 줄. 마지막 칸은 서비스가 모델 경로 준비 안 됨을 알릴 때만 붙는다(docs/36e 5.4)."""
    if not status.get("running"):
        return "서비스 중지됨"
    parts = ["서비스 실행 중"]
    if status.get("connected") is not None:
        parts.append("게임 연결됨" if status["connected"] else "게임 연결 안 됨")
    if status.get("paused"):
        parts.append("질문 처리 멈춤")
    if status.get("model_ready") is False:
        parts.append("모델 선택 필요")
    return " · ".join(parts)


def compute_status(info: "dict | None", state: "dict | None") -> dict:
    """서비스 상태 파일과 `/api/state` 로 상태 줄의 재료를 만든다. 서비스가 없으면 running=False."""
    if not info:
        return {"running": False, "connected": None, "paused": False, "model_ready": None}
    game = (state or {}).get("game")
    connected = bool(game.get("connected")) if isinstance(game, dict) and "connected" in game else None
    connect = (state or {}).get("connect")
    ready = connect.get("ready") if isinstance(connect, dict) and isinstance(connect.get("ready"), bool) else None      # connect 가 없는 옛 서비스는 모른다(None)
    return {"running": True, "connected": connected, "paused": bool((state or {}).get("paused")), "model_ready": ready}


# ---------------------------------------------------------------- 컨트롤러
class Controller:
    """트레이의 메뉴 동작과 종료 순서. 트레이 라이브러리와 무관하게(`tray.Tray` 의 얇은 면만 쓴다) 시험할 수 있다."""

    def __init__(self, paths, deps: Deps, *, forward=(), serve_args=(), backend: str = "auto", wait_s: float = 60.0, open_window: bool = True):
        self.paths, self.d = paths, deps
        self.forward, self.serve_args, self.backend, self.wait_s = list(forward), list(serve_args), backend, wait_s
        self.open_initial = open_window
        self.title = title_for(paths.variant)
        self.tray: "tray.Tray | None" = None
        self.status = {"running": False, "connected": None, "paused": False, "model_ready": None}
        self.stopping = threading.Event()
        self.done = threading.Event()
        self._children: list = []
        self._lock = threading.Lock()
        self._poller: "threading.Thread | None" = None

    # ---- 메뉴
    def items(self) -> "list[tray.Item]":
        pause_text = lambda: "다시 시작" if self.status.get("paused") else "질문 처리 멈춤"      # noqa: E731
        return [
            tray.Item("열기", self.open_window, default=True),
            tray.Item(lambda: status_text(self.status), None, enabled=False),
            tray.SEPARATOR,
            tray.Item("모델 선택…", self.open_providers),
            tray.Item(pause_text, self.toggle_pause),
            tray.SEPARATOR,
            tray.Item("로그 폴더 열기", self.open_logs),
            tray.Item("업데이트 확인", self.check_update),
            tray.SEPARATOR,
            tray.Item("종료", self.request_exit),
        ]

    # ---- 창 프로세스
    def window_command(self, view: "str | None" = None) -> list:
        """`wask app --window-only …` 를 `main_gui` 로 띄우는 명령. 서비스가 죽어 있으면 창 프로세스가 같은 옵션으로 다시 띄운다."""
        cmd = [wask_paths.mcp_python(), "-X", "utf8", "-c", WINDOW_CODE, "--window-only", *self.forward, "--backend", self.backend,
               "--wait", f"{self.wait_s:g}"]
        if view:
            cmd += ["--open-path", view]
        if self.serve_args:
            cmd += ["--", *self.serve_args]
        return cmd

    def spawn_window(self, view: "str | None" = None):
        """창 프로세스를 띄운다(이미 창이 있으면 그 프로세스가 앞으로 가져오고 끝난다). 실패하면 None 과 메시지 상자."""
        env = wask_paths.child_env(os.environ if self.d.environ is None else self.d.environ)     # SSLKEYLOGFILE 는 뺀다(wask_paths.UNSAFE_ENV)
        env.update(wask_paths.mcp_env())
        env["PYTHONUTF8"] = "1"
        self.paths.shell_dir.mkdir(parents=True, exist_ok=True)
        try:
            fh = self.d.open_log(self.paths.window_log)         # 창 프로세스의 표준 출력·오류. 그 프로세스가 끝날 때까지 이 핸들로 쓴다
        except OSError as ex:
            self.d.say(f"창 프로세스의 로그를 열지 못했습니다: {type(ex).__name__}: {ex}")            # 상세(경로 포함)는 로그에만
            self.d.notify_error(self.title, "창 프로세스의 로그를 열지 못했습니다. 로그 폴더의 권한을 확인하세요.")
            return None
        try:
            proc = self.d.spawn(self.window_command(view), stdin=subprocess.DEVNULL, stdout=fh, stderr=subprocess.STDOUT,
                                cwd=str(self.paths.shell_dir), env=env, close_fds=True, **self.d.host.popen_kwargs(CREATE_NO_WINDOW))
        except OSError as ex:
            self.d.say(f"창을 열지 못했습니다: {type(ex).__name__}: {ex}")
            self.d.notify_error(self.title, "창을 열지 못했습니다. 자세한 내용은 로그 폴더의 tray.log 에 있습니다.")
            return None
        finally:
            fh.close()
        with self._lock:
            self._children = [c for c in self._children if c.poll() is None] + [proc]
        self.d.say(f"창 프로세스를 띄웠습니다(pid {proc.pid})")
        return proc

    def open_window(self):
        self.spawn_window()

    def open_providers(self):
        self.spawn_window(PROVIDERS_PATH)

    # ---- 나머지 메뉴 동작
    def toggle_pause(self):
        info = self.d.read_service(self.paths)
        if not info:
            self._balloon("서비스가 실행 중이 아닙니다. 창을 열면 서비스가 다시 시작됩니다.")
            return
        cmd = "resume" if self.status.get("paused") else "pause"
        self.d.send_control(self.paths, cmd, info["started"])
        self.status = {**self.status, "paused": cmd == "pause"}     # 서비스의 응답은 상태 줄이 다음 갱신에서 확인한다
        self.d.say(f"제어: {cmd}")
        self._refresh_menu()

    def open_logs(self):
        self.paths.log_dir.mkdir(parents=True, exist_ok=True)
        try:
            self.d.open_folder(self.paths.log_dir)
        except OSError as ex:
            self.d.say(f"로그 폴더를 열지 못했습니다: {type(ex).__name__}: {ex}")
            self._balloon("로그 폴더를 열지 못했습니다.")

    def check_update(self):
        self._balloon(UPDATE_TEXT)

    def request_exit(self):
        """`종료`: 정리는 별도 스레드에서 한다(메뉴 콜백이 메시지 루프를 막지 않게)."""
        if self.stopping.is_set():
            return
        self.stopping.set()
        threading.Thread(target=self.shutdown, name="wask-tray-shutdown", daemon=True).start()

    # ---- 상태
    def refresh_status(self) -> None:
        info = self.d.read_service(self.paths)
        state = self.d.fetch_state(info["url"] + "api/state") if info and info.get("url") else None
        new = compute_status(info, state)
        if new != self.status:
            self.status = new
            self._refresh_menu()

    def _refresh_menu(self) -> None:
        if self.tray is not None:
            self.tray.set_title(f"{self.title} · {status_text(self.status)}")
            self.tray.refresh()

    def _balloon(self, text: str) -> bool:
        return bool(self.tray is not None and self.tray.notify(text, self.title))

    def _poll_loop(self) -> None:
        while not self.stopping.wait(STATUS_EVERY_S):
            try:
                self.refresh_status()
            except Exception as ex:   # noqa: BLE001  (상태 갱신 실패가 트레이를 죽이지 않는다)
                self.d.say(f"상태 갱신 실패: {type(ex).__name__}: {ex}")

    # ---- 첫 실행 안내
    def first_run_notice(self) -> bool:
        """처음 한 번만 풍선 알림을 보인다(`tray.json` 에 기록). 이미 보였으면 False. 알림을 못 보였으면 기록하지 않아 다음에 다시 시도한다."""
        path = self.paths.shell_dir / NOTICE_FILE
        try:
            if path.stat().st_size > NOTICE_MAX_BYTES:
                raise ValueError("너무 크다")
            seen = json.loads(path.read_text(encoding="utf-8")).get("first_run_notice")
        except (OSError, ValueError, AttributeError, RecursionError, OverflowError):
            seen = None
        if seen:
            return False
        if self.tray is None or not self.tray.notify(FIRST_RUN_TEXT, FIRST_RUN_TITLE):
            return False
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({"schema": NOTICE_SCHEMA, "first_run_notice": time.time()}) + "\n", encoding="utf-8")
        except OSError as ex:
            self.d.say(f"첫 실행 안내 기록을 쓰지 못했습니다(다음 실행에서 안내가 다시 나옵니다): {type(ex).__name__}: {ex}")
        return True

    def on_ready(self, _tray=None) -> None:
        """아이콘이 보인 뒤(라이브러리의 설정 스레드): 상태 갱신 스레드, 첫 실행 안내, 첫 창."""
        try:
            self.first_run_notice()
        except Exception as ex:   # noqa: BLE001  (안내 실패가 트레이를 죽이지 않는다)
            self.d.say(f"첫 실행 안내 실패: {type(ex).__name__}: {ex}")
        self._poller = threading.Thread(target=self._poll_loop, name="wask-tray-status", daemon=True)
        self._poller.start()
        if self.open_initial:
            self.open_window()

    # ---- 종료: 창 → 서비스 → 트레이
    def shutdown(self) -> None:
        try:
            self.d.say("종료: 창을 닫습니다")
            self.close_windows()
            self.d.say("종료: 서비스를 끕니다")
            self.stop_service()
        finally:
            self.d.say("종료: 트레이를 지웁니다")
            self.stopping.set()
            if self.tray is not None:
                self.tray.stop()
            self.done.set()

    def close_windows(self) -> None:
        """창 프로세스를 닫는다. 우리가 띄운 것(`Popen` 핸들을 쥐고 있어 pid 가 재사용될 수 없다)은 닫기 요청 → `terminate` → `kill`.
        다른 곳(두 번째 실행)이 연 창은 `app.json` 의 pid 가 **기록한 생성 시각과 실행 파일 전체 경로가 지금 그 pid 의 것과 정확히 같을 때만**
        닫기 요청을 보내고, 응하지 않으면 그 한 프로세스만(`/T` 없이) 끝낸다. 하나라도 다르거나 기록이 없거나 읽지 못하면 아무것도 보내지 않고
        낡은 기록으로 보고 `app.json` 을 지운다(pid 를 다른 프로그램이 재사용했을 수 있다)."""
        with self._lock:
            kids = [c for c in self._children if c.poll() is None]
        mine = {c.pid for c in kids}
        info = self.d.read_app_info(self.paths.app_info_file)
        other = None
        if info and info.get("backend") in ("webview", "edge"):
            pid = info.get("pid")
            if isinstance(pid, int) and not isinstance(pid, bool) and pid not in mine:
                if proc_identity.same(info, self.d.identity(pid)):
                    other = pid
                else:
                    self.d.say(f"창 정보의 프로세스(pid {pid})가 기록한 생성 시각·실행 파일과 달라 건드리지 않고 기록을 지웁니다")
                    self._forget_app_info()
        for pid in sorted(mine | ({other} if other else set())):
            self.d.close_politely(pid)
        deadline = self.d.clock() + WINDOW_CLOSE_WAIT_S
        while self.d.clock() < deadline and (any(c.poll() is None for c in kids) or (other and self._other_alive(info, other))):
            self.d.sleep(POLL_S)
        for c in kids:
            if c.poll() is None:
                self.d.say(f"창 프로세스가 닫기 요청에 끝나지 않아 종료시킵니다(pid {c.pid})")
                c.terminate()
                try:
                    c.wait(timeout=FORCE_WAIT_S)
                except subprocess.TimeoutExpired:
                    c.kill()
        if other and self._other_alive(info, other):               # 끝내기 직전에 한 번 더 확인한다
            self.d.say(f"창 프로세스가 닫기 요청에 끝나지 않아 종료시킵니다(pid {other})")
            self.d.kill_process(other)

    def _other_alive(self, info: dict, pid: int) -> bool:
        """기록한 정체의 프로세스가 지금도 그 pid 로 살아 있는가(다른 프로그램이 재사용했으면 False)."""
        return proc_identity.same(info, self.d.identity(pid))

    def _forget_app_info(self) -> None:
        try:
            Path(self.paths.app_info_file).unlink()
        except OSError:
            pass

    def stop_service(self) -> bool:
        """제어 파일로 종료를 요청하고 락이 풀릴 때까지 기다린다. 응하지 않으면 강제로 끝낸다. 서비스가 없었거나 끝났으면 True."""
        info = self.d.read_service(self.paths)
        if not info:
            return True
        spid = info.get("pid")
        ident = self.d.identity(spid) if isinstance(spid, int) and not isinstance(spid, bool) else None
        try:
            self.d.send_control(self.paths, "stop", info["started"])
        except OSError as ex:
            self.d.say(f"종료 요청을 쓰지 못했습니다({ex})")
        else:
            if self._wait_service_gone(SERVICE_STOP_WAIT_S):
                return True
        pid = info.get("pid")
        if not (isinstance(pid, int) and not isinstance(pid, bool)):
            return False
        # 강제로 끝내기 전에, 처음 읽었을 때의 서비스(생성 시각·실행 파일)가 지금도 그 pid 인지 확인한다(서비스가 이미 끝나 pid 가 재사용됐다면 건드리지 않는다)
        if ident is None or self.d.identity(pid) != ident:
            self.d.say(f"서비스 프로세스(pid {pid})의 정체를 확인하지 못해 강제로 끝내지 않습니다")
            return self._wait_service_gone(FORCE_WAIT_S)
        self.d.say(f"서비스가 종료 요청에 응하지 않아 강제로 끝냅니다(pid {pid})")
        self.d.kill_tree(pid)
        return self._wait_service_gone(FORCE_WAIT_S)

    def _wait_service_gone(self, seconds: float) -> bool:
        deadline = self.d.clock() + seconds
        while True:
            if self.d.read_service(self.paths) is None:
                return True
            if self.d.clock() >= deadline:
                return False
            self.d.sleep(POLL_S)


# ---------------------------------------------------------------- 진입
def run(paths, *, forward=(), serve_args=(), backend: str = "auto", wait_s: float = 60.0, open_window: bool = True,
        notify: "Callable | None" = None, deps: Deps) -> int:
    """트레이 프로세스 본체. 종료 코드: 0 정상(`종료` 로 끝남, 트레이가 이미 있어 창만 연 경우, 트레이 없이 창을 연 경우), 1 서비스를 못 띄움.
    `notify(제목, 내용)` 은 사용자에게 보여야 하는 실패를 알리는 곳이다."""
    d = deps
    title = title_for(paths.variant)
    notify = notify or (lambda t, x: d.say(f"{t}: {x}"))
    lock = d.acquire()
    if lock is None:
        d.say(f"트레이가 이미 실행 중이라 창만 엽니다 (이 프로세스 pid {os.getpid()})")
        return d.run_window()
    try:
        try:
            d.ensure_service(wait_s)
        except ServiceUnavailable as ex:
            notify(title, str(ex))
            return 1
        ctl = Controller(paths, d, forward=forward, serve_args=serve_args, backend=backend, wait_s=wait_s, open_window=open_window)
        ctl.refresh_status()
        ctl.tray = d.make_tray(paths.service_name, f"{title} · {status_text(ctl.status)}", _icon_path(paths), ctl.items())
        try:
            ctl.tray.run(ctl.on_ready)
        except tray.TrayUnavailable as ex:
            d.say(f"트레이를 쓸 수 없어 창만 엽니다: {ex}")
            ctl.stopping.set()
            ctl.tray = None
            lock.release()
            lock = None
            return d.run_window()
        if ctl.stopping.is_set():                  # `종료` 로 끝났다: 정리 스레드가 마무리하기를 잠깐 기다린다
            ctl.done.wait(timeout=2.0)
        ctl.stopping.set()                         # 상태 갱신 스레드를 멈춘다
        return 0
    finally:
        if lock is not None:
            lock.release()


def _icon_path(paths) -> "Path | None":
    """트레이 아이콘: 읽기 자원의 대시보드 폴더의 `wask.ico`(wheel 에 실린다), 없으면 설치 때 복사된 것. 둘 다 없으면 None(대체 그림)."""
    for p in (Path(paths.dashboard_dir) / "wask.ico", paths.icon_file):
        if p.is_file():
            return p
    return None
