"""앱 셸: 서비스를 확인·시작하고 대시보드를 창으로 연다(`waskw`, `wask app`, docs/36c 10절). Windows 와 macOS(`wask.host` 가 정한다).

순서(`run`):
 1. 창 단일 인스턴스: 이름 있는 뮤텍스(`app_lock`, macOS 는 잠금 파일). 이미 있으면 기존 창을 앞으로 가져오고 끝낸다(서비스는 건드리지 않는다).
 2. 서비스 확인: `service.json`(`service_info.read`)으로 떠 있는 서비스를 찾는다. 없으면 `wask serve` 를 **창 없는 분리 프로세스**로 띄우고
    `service.json` 이 나타날 때까지 제한 시간 안에서 기다린다. 서비스의 단일 락이 둘째 서비스를 막는다. 이 모듈은 서비스 코드를 바꾸지 않는다.
 3. 창: pywebview → 창 모드 브라우저(`--app`, Windows 는 msedge, macOS 는 Chrome 계열) → 기본 브라우저 탭 순으로 첫 번째로 되는 것
    (`--backend` 로 하나만 고를 수 있다. 창 모드 브라우저의 이름은 `edge` 그대로다).
 4. 창이 닫히면 프로세스가 끝난다. **서비스는 창이 닫혀도 계속 산다**(36c 11.1 나: 서비스의 수명은 창과 다르다).

이 모듈과 `app_window`, `app_lock` 은 `ctypes`·`subprocess` 를 쓰므로 `wask serve` 경로가 import 하지 않는다(`cli` 가 `app` 명령 안에서만 불러온다).
`pywebview` 는 `app_window` 가 지연 import 한다.
"""
from __future__ import annotations

import os
import re
import subprocess
import time
import webbrowser
from dataclasses import dataclass, field
from typing import Callable

import wask.app_lock as app_lock
import wask.app_window as app_window
import wask.file_log as file_log
import wask.service_info as service_info
import wask.single_instance as single_instance
import wask.wask_paths as wask_paths
import wask.webview2 as webview2
from wask.host import host_for

TITLES = {wask_paths.PROD: "와스크", wask_paths.DEV: "와스크 (dev)"}
SERVICE_WAIT_S = 60.0            # 서비스가 준비될 때까지 기다리는 시간(첫 실행의 데이터 해제를 고려한다)
POLL_S = 0.25
EDGE_EARLY_EXIT_S = 3.0          # msedge 가 이 시간 안에 오류로 끝나면 실패로 본다
# [미검증] 같은 --user-data-dir 의 Edge 가 이미 살아 있으면 새 msedge 는 기존 프로세스에 일을 넘기고 종료 코드 0 으로 바로 끝난다.
# 그러면 아래 `_show` 는 창이 닫혔다고 보고 뮤텍스를 놓는데 창은 열려 있어, 다음 실행이 창을 하나 더 열 수 있다(Edge 폴백 경로에서만, 데이터 손실 없음).
# 실제 Edge 로 확인하지 않았다.
CHAINS = {"auto": ("webview", "edge", "browser"), "webview": ("webview",), "edge": ("edge",), "browser": ("browser",)}

CREATE_NO_WINDOW = 0x08000000
CREATE_NEW_PROCESS_GROUP = 0x00000200
CREATE_BREAKAWAY_FROM_JOB = 0x01000000

EXIT_OK, EXIT_FAIL, EXIT_USAGE = 0, 1, 2


ERROR_ACCESS_DENIED = 5          # CREATE_BREAKAWAY_FROM_JOB 을 job 이 허용하지 않을 때 CreateProcess 의 오류
SERVICE_LOG_MARK = "이 서비스를 시작합니다"      # `spawn_service` 가 service.log 에 남기는 시작 표시 `--- <시작한 명령> 이 서비스를 시작합니다 ---` 의 공통 부분(그 뒤의 줄만 이번 실행의 것이다)
STARTER_APP, STARTER_INSTALL = "wask app", "wask install"     # 표시줄에 적히는 시작한 명령(서비스를 누가 띄웠는지 로그에서 구분한다)
_URL_RE = re.compile(r"http://127\.0\.0\.1:([1-9][0-9]{0,4})/")


class ServiceError(Exception):
    """서비스를 찾거나 시작하지 못했다(메시지는 사용자에게 보인다)."""


class ServiceTimeout(ServiceError):
    """서비스가 제한 시간 안에 준비되지 않았다. 죽은 것이 아니라 아직 뜨는 중일 수 있다(호출자가 "다시 시작하라"고 안내하지 않게 구분한다)."""


def dashboard_url(info) -> str:
    """`service.json` 의 대시보드 주소. `http://127.0.0.1:<포트>/` 만 허용한다(그 파일의 값이 msedge 인자와 브라우저 주소로 가기 전에 거른다)."""
    url = info.get("url") if isinstance(info, dict) else None
    m = _URL_RE.fullmatch(url) if isinstance(url, str) else None
    if not m or int(m.group(1)) > 65535:
        shown = repr(url)[:80]
        raise ServiceError(f"service.json 의 대시보드 주소가 올바르지 않아 열지 않습니다(http://127.0.0.1:<포트>/ 만 엽니다): {shown}")
    return url


def title_for(variant: str) -> str:
    return TITLES.get(variant, TITLES[wask_paths.PROD])


# ---------------------------------------------------------------- 서비스
def service_command(forward=(), serve_args=()) -> list:
    """분리해서 띄울 서비스 명령. `-X utf8` 로 파일로 가는 출력을 UTF-8 로 둔다. 인터프리터는 콘솔 서브시스템(`python.exe`)이다:
    창 없는 시작 파일의 `pythonw.exe` 라면 옆의 `python.exe` 를 쓴다(`wask_paths.mcp_python`)."""
    return [wask_paths.mcp_python(), "-X", "utf8", "-m", "wask", "serve", *forward, *serve_args]


def spawn_service(paths, forward=(), serve_args=(), *, popen=subprocess.Popen, environ=None, starter: str = STARTER_APP, host=None):
    """`wask serve` 를 창 없는 분리 프로세스로 띄운다(Popen 을 돌려준다). 아래 생성 플래그는 Windows 의 것이고, 다른 OS 에서는
    `Host.popen_kwargs` 가 옮긴다(macOS: 플래그 없이 새 세션. 다시 시도할 플래그도 없다).
    - `CREATE_NO_WINDOW`: 숨은 콘솔을 쥐므로 서비스가 띄우는 콘솔 자식(벤더 CLI, MCP)이 새 콘솔 창을 만들지 않고 숨은 콘솔을 물려받는다.
      `DETACHED_PROCESS` 는 콘솔이 없어서 그 자식마다 콘솔 창이 새로 뜨므로 쓰지 않는다 `[설계 판단]`.
    - `CREATE_NEW_PROCESS_GROUP`: 이 프로세스의 Ctrl+C 가 서비스에 가지 않는다. `CREATE_BREAKAWAY_FROM_JOB`: 부모가 job 에 묶여 있어도
      부모가 끝날 때 같이 죽지 않게 한다(job 이 허용하지 않아 접근 거부(오류 5)가 나면 플래그 없이 다시 시도한다. 그 밖의 오류와 재시도의 실패는 `ServiceError`).
    - `starter`: service.log 의 시작 표시줄에 적는 시작한 명령(기본 `wask app`, 설치가 띄우면 `wask install`). `host` 는 시험이 OS 를 고르는 자리다.
    - 표준 입출력은 명시한다: `stdin` 은 비움, `stdout`·`stderr` 는 `<로그 폴더>/service.log`(추가 전용으로 연 핸들, 여러 실행이 동시에 열어도 줄이 덮이지 않는다). 작업 폴더는 앱 폴더(사용자 데이터 폴더)다."""
    log = paths.service_log
    cwd = paths.shell_dir
    cwd.mkdir(parents=True, exist_ok=True)
    fh = file_log.open_log(log)
    try:
        fh.write(file_log.stamp(f"--- {starter} {SERVICE_LOG_MARK} ---") + "\n")
        fh.flush()
        env = wask_paths.child_env(os.environ if environ is None else environ)     # SSLKEYLOGFILE 는 뺀다(OpenSSL 이 키 로그를 열다 죽는다, wask_paths.UNSAFE_ENV)
        env.update(wask_paths.mcp_env())
        env["PYTHONUTF8"] = "1"
        env["PYTHONUNBUFFERED"] = "1"                 # 로그 파일에 줄이 바로 쓰이게 한다
        cmd = service_command(forward, serve_args)
        h = host or host_for()
        base = CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP
        first, retry = h.popen_kwargs(base | CREATE_BREAKAWAY_FROM_JOB), h.popen_kwargs(base)
        kw = dict(stdin=subprocess.DEVNULL, stdout=fh, stderr=subprocess.STDOUT, cwd=str(cwd), env=env, close_fds=True)
        try:
            try:
                return popen(cmd, **first, **kw)
            except OSError as ex:
                if first == retry or ERROR_ACCESS_DENIED not in (getattr(ex, "winerror", None), ex.errno):
                    raise                                 # 파일 없음 같은 오류는 플래그와 무관하다: 다시 시도하지 않는다
                return popen(cmd, **retry, **kw)          # job 이 breakaway 를 막았다
        except OSError as ex:
            raise ServiceError(f"서비스를 시작하지 못했습니다({type(ex).__name__}: {ex}). 로그: {log}") from ex
    finally:
        fh.close()


def service_log_tail(paths, n: int = 2) -> str:
    """`service.log` 에서 이번 시작 뒤의 마지막 의미 있는 줄 최대 `n` 개(줄바꿈으로 이은 문자열, 없으면 빈 문자열). 오류 상자와 호출한 프로세스의 로그(`tray.log`·`window.log`)에 같이 보여
    사용자가 원인을 바로 알게 한다. 예외 추적 전체는 넣지 않는다(`file_log.meaningful_tail`)."""
    lines = file_log.meaningful_tail(paths.service_log, n, after=SERVICE_LOG_MARK)
    return "\n".join(lines)


def with_log_tail(msg: str, paths) -> str:
    """`msg` 뒤에 service.log 의 마지막 줄을 붙인다(`서비스 로그의 마지막 줄:` 아래에 한 줄씩). 보일 줄이 없으면 `msg` 그대로."""
    tail = service_log_tail(paths)
    return f"{msg}\n서비스 로그의 마지막 줄:\n{tail}" if tail else msg


def wait_for_service(paths, proc=None, *, timeout: float = SERVICE_WAIT_S, read=service_info.read,
                     sleep=time.sleep, clock=time.monotonic) -> dict:
    """`service.json` 이 유효하고 대시보드 주소가 있을 때까지 기다린다. 시작한 서비스가 먼저 끝나면(종료 코드 3 = 같은 서비스가 이미 뜨는 중은 제외) 바로 실패다."""
    deadline = clock() + timeout
    while True:
        d = read(paths)
        if d:
            if d.get("url"):
                return d
            raise ServiceError("서비스가 대시보드 없이 실행 중입니다(--no-dashboard). 창을 열 수 없습니다")
        rc = proc.poll() if proc is not None else None
        if rc is not None and rc != 3:
            raise ServiceError(with_log_tail(f"서비스가 시작하지 못하고 끝났습니다(종료 코드 {rc}). 로그: {paths.service_log}", paths))
        if clock() >= deadline:
            raise ServiceTimeout(with_log_tail(f"서비스가 {timeout:g}초 안에 준비되지 않았습니다. 시작 중일 수 있으니 잠시 뒤 다시 실행하거나 로그를 보세요: {paths.service_log}", paths))
        sleep(POLL_S)


def ensure_service(paths, forward=(), serve_args=(), *, wait_s: float = SERVICE_WAIT_S, read=service_info.read,
                   held_by=single_instance.held_by, spawn=spawn_service, sleep=time.sleep, clock=time.monotonic, say=file_log.say) -> dict:
    """떠 있는 서비스의 상태(`service.json` 내용). 없으면 분리 프로세스로 띄우고 기다린다.
    락은 쥔 서비스가 있는데 `service.json` 이 아직 없으면(시작 중) 새로 띄우지 않고 기다리기만 한다."""
    d = read(paths)
    if d:
        if d.get("url"):
            say(f"실행 중인 서비스를 씁니다: {d.get('service')} pid {d.get('pid')}")
            return d
        raise ServiceError("서비스가 대시보드 없이 실행 중입니다(--no-dashboard). 창을 열 수 없습니다")
    proc = None
    if held_by(paths.lock) is None:
        say("서비스가 없어 시작합니다")
        proc = spawn(paths, forward, serve_args)
    else:
        say("서비스가 시작 중입니다. 기다립니다")
    return wait_for_service(paths, proc, timeout=wait_s, read=read, sleep=sleep, clock=clock)


# ---------------------------------------------------------------- 창(폴백 순서: webview → edge → browser)
def open_edge(url: str, paths, *, reg=webview2.read_registry, popen=subprocess.Popen, find=None, host=None):
    """창 모드 브라우저: `<실행 파일> --app=<주소> --user-data-dir=<전용 폴더> --no-first-run`(Windows msedge 는 `--no-default-browser-check` 도).
    전용 프로필이라 사용자의 브라우저와 섞이지 않는다. 실행 파일은 호스트가 찾는다(Windows 는 레지스트리의 msedge, macOS 는 Chrome·Edge·Chromium 앱 묶음).
    `find(reg)` 를 주면(시험) 그 값을 쓴다. 찾지 못하거나 실행하지 못하면 `Unavailable`. 창을 연 브라우저 프로세스(Popen)를 돌려준다."""
    h = host or host_for()
    exe = find(reg) if find is not None else h.find_app_browser(lambda: webview2.find_msedge(reg))
    if not exe:
        raise app_window.Unavailable("창 모드 브라우저를 찾지 못했습니다(Windows 는 msedge, macOS 는 Chrome·Edge·Chromium)")
    paths.edge_profile_dir.mkdir(parents=True, exist_ok=True)
    try:
        return popen(h.app_browser_argv(exe, url, paths.edge_profile_dir), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError as ex:
        raise app_window.Unavailable(f"창 모드 브라우저({exe})를 실행하지 못했습니다({ex})") from ex


def open_browser(url: str, *, opener=webbrowser.open) -> None:
    """기본 브라우저의 새 탭. 마지막 폴백이라 창 단일 인스턴스와 창 닫힘 추적이 없다."""
    if not opener(url):
        raise app_window.Unavailable("기본 브라우저를 열지 못했습니다")


@dataclass
class Deps:
    """바꿔 끼울 수 있는 바깥 동작(시험이 가짜를 준다). 기본값은 실제 동작이다."""
    acquire: Callable = app_lock.AppLock.acquire
    activate: Callable = app_lock.activate_existing
    ensure_service: Callable = ensure_service
    open_webview: Callable = app_window.open_window
    open_edge: Callable = open_edge
    open_browser: Callable = open_browser
    say: Callable = file_log.say
    pid: int = field(default_factory=os.getpid)


def _show(url: str, paths, backend: str, title: str, deps: Deps) -> bool:
    """폴백 사슬에서 첫 번째로 되는 방식으로 창을 연다. 창이 닫히면 True(그 방식을 쓴 것), 모두 안 되면 False."""
    info = paths.app_info_file
    for name in CHAINS[backend]:
        try:
            if name == "webview":
                app_lock.write_info(info, deps.pid, "webview", url)
                deps.open_webview(url, title=title, state_file=paths.window_file, storage_path=paths.webview_dir,
                                  icon=paths.icon_file if paths.icon_file.is_file() else None)
            elif name == "edge":
                proc = deps.open_edge(url, paths)
                app_lock.write_info(info, proc.pid, "edge", url)
                try:
                    rc = proc.wait(timeout=EDGE_EARLY_EXIT_S)
                except subprocess.TimeoutExpired:
                    rc = proc.wait()                          # 창이 열려 있는 동안 기다린다(뮤텍스를 쥔 채)
                else:
                    if rc != 0:
                        raise app_window.Unavailable(f"창 모드 브라우저가 종료 코드 {rc} 로 바로 끝났습니다")
            else:
                deps.open_browser(url)
                app_lock.write_info(info, deps.pid, "browser", url)
            deps.say(f"창을 닫았습니다({name})" if name != "browser" else "기본 브라우저로 열었습니다")
            return True
        except app_window.ShownError as ex:           # 창이 이미 떴다: 폴백하면 같은 대시보드 창이 하나 더 열린다
            deps.say(str(ex))
            return True
        except app_window.Unavailable as ex:
            deps.say(f"{name} 방식을 쓸 수 없습니다: {ex}")
    return False


def run(paths, *, backend: str = "auto", wait_s: float = SERVICE_WAIT_S, forward=(), serve_args=(), no_window: bool = False,
        notify: "Callable | None" = None, deps: "Deps | None" = None, open_path: str = "", host=None) -> int:
    """앱 셸 본체. 종료 코드: 0 정상(창을 닫음, 이미 열린 창을 앞으로 가져옴, `--no-window` 로 서비스만 확인), 1 서비스를 못 띄움 또는 창을 못 엶,
    2 이 OS 에서 쓸 수 없음(Windows·macOS 가 아님. 시험이 `deps` 를 주면 묻지 않는다).
    `notify(제목, 내용)` 은 사용자에게 보여야 하는 실패를 알리는 곳이다(콘솔 실행은 출력, 창 없는 실행은 메시지 상자). `host` 는 시험이 OS 를 고르는 자리다."""
    d = deps or Deps()
    notify = notify or (lambda title, text: d.say(f"{title}: {text}"))
    if deps is None and not (host or host_for()).gui_supported():
        notify("와스크", "앱 창은 Windows 와 macOS 에서만 지원합니다")
        return EXIT_USAGE
    if backend not in CHAINS:
        notify("와스크", f"알 수 없는 --backend 값: {backend}")
        return EXIT_USAGE
    title = title_for(paths.variant)

    if no_window:                                  # 서비스만 확인한다(진단용). 뮤텍스를 쥐지 않는다
        try:
            print(dashboard_url(d.ensure_service(paths, forward, serve_args, wait_s=wait_s)))
        except ServiceError as ex:
            notify(title, str(ex))
            return EXIT_FAIL
        return EXIT_OK

    lock = d.acquire(app_lock.mutex_name(paths))
    if lock is None:
        d.say(f"이미 열린 창이 있어 앞으로 가져옵니다 (이 프로세스 pid {d.pid})")
        if not d.activate(paths.app_info_file):
            d.say(f"기존 창을 찾지 못했습니다(시작 중이거나 창이 없는 상태일 수 있습니다) (이 프로세스 pid {d.pid})")
            notify(title, f"이미 실행 중이거나 시작하는 중입니다. 잠시 뒤에도 창이 보이지 않으면 로그를 확인하세요: {paths.window_log}")
        return EXIT_OK
    try:
        app_lock.remove_info(paths.app_info_file)    # 이전 실행이 남긴 낡은 정보(pid 재사용)를 먼저 지운다
        try:
            url = dashboard_url(d.ensure_service(paths, forward, serve_args, wait_s=wait_s))
        except ServiceError as ex:
            notify(title, str(ex))
            return EXIT_FAIL
        url = url + open_path.lstrip("/")                # 트레이의 `모델 선택…` 이 `/?view=providers` 로 연다(이미 열린 창은 앞으로만 가져온다)
        d.say(f"대시보드: {url}")
        if not _show(url, paths, backend, title, d):
            notify(title, "창을 열지 못했습니다. 주소를 브라우저에 직접 붙여 넣으세요: " + url)
            return EXIT_FAIL
        return EXIT_OK
    finally:
        app_lock.remove_info(paths.app_info_file)
        lock.release()


NO_DIALOG_ENV = "WASK_NO_DIALOG"     # 비어 있지 않으면 메시지 상자를 띄우지 않고 로그에만 남긴다(자동 시험과 CI 용)


def _message_box(title: str, text: str) -> None:
    host_for().error_box(title, text)


def show_error(title: str, text: str) -> None:
    """창 없는 실행(`waskw`)의 실패를 사용자에게 보인다(Windows 메시지 상자. macOS 는 상자 없이 로그에만). 로그에도 남긴다. 상자를 못 띄워도 조용히 넘어간다.
    `WASK_NO_DIALOG` 가 있으면 상자 없이 로그에만 남긴다."""
    file_log.say(f"{title}: {text}")
    if os.environ.get(NO_DIALOG_ENV):
        return
    try:
        _message_box(title, text)
    except (ImportError, AttributeError, OSError):
        pass
