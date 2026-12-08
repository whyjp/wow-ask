"""창 단일 인스턴스(docs/36c 10절 "단일 인스턴스"). 이름 있는 뮤텍스(`ctypes`, kernel32)와 열린 창의 정보 파일(`app.json`).

`pywebview` 6.2.1 에는 단일 인스턴스 기능이 없다 `[인용 PK 4.2]`. 창을 여는 프로세스는 이름 있는 뮤텍스를 쥐고 끝날 때까지 놓지 않는다.
두 번째 실행은 뮤텍스를 얻지 못하면 `app.json` 에 적힌 창 프로세스의 창을 앞으로 가져오고 끝난다(서비스는 건드리지 않는다).
서비스 쪽 단일 실행은 별개다(`single_instance.py`, 쓰기 위치의 락 파일).

macOS 는 뮤텍스 대신 잠금 파일(`FileLock`, `fcntl.flock`)이고 창을 앞으로 가져오는 호출이 없다: 두 번째 실행은 창을 찾지 못한 것으로
끝난다(`app.run` 이 "이미 실행 중이거나 시작하는 중" 을 알린다). 어느 쪽을 쓸지는 `native_api` 한 곳이 호스트로 정한다.

뮤텍스 이름은 변형과 쓰기 위치로 정한다: 같은 쓰기 위치의 창은 하나이고, 정식과 dev(또는 `--data-dir` 가 다른 시험)는 서로 막지 않는다.
이 모듈은 `ctypes` 를 쓰므로 `wask serve` 경로가 import 하지 않는다(`cli` 가 `app` 명령 안에서만 불러온다).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import time
from pathlib import Path

import wask.proc_identity as proc_identity
from wask.host import WINDOWS, host_for

ERROR_ALREADY_EXISTS = 183
INFO_SCHEMA = 1


def mutex_name(paths) -> str:
    """`Local\\wask-app-<변형>-<쓰기 위치 해시 8자>`. `Local\\` 접두는 로그인 세션 안에서만 보이는 이름이다."""
    tag = hashlib.sha1(os.path.normcase(os.path.abspath(str(paths.write_root))).encode("utf-8", "replace")).hexdigest()[:8]
    return f"Local\\wask-app-{re.sub(r'[^A-Za-z0-9._-]', '_', paths.variant)}-{tag}"


class Win32:
    """창 단일 인스턴스에 쓰는 Windows 호출. `ctypes` 를 처음 쓸 때 불러온다. 시험은 같은 메서드를 가진 가짜를 준다."""

    def __init__(self):
        import ctypes
        from ctypes import wintypes
        self._ct, self._wt = ctypes, wintypes
        self.k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self.u32 = ctypes.WinDLL("user32", use_last_error=True)
        self.k32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
        self.k32.CreateMutexW.restype = wintypes.HANDLE
        self.k32.CloseHandle.argtypes = [wintypes.HANDLE]
        self.k32.CloseHandle.restype = wintypes.BOOL
        self.u32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        self.u32.IsWindowVisible.argtypes = [wintypes.HWND]
        self.u32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
        self.u32.GetWindow.restype = wintypes.HWND
        self.u32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        self.u32.IsIconic.argtypes = [wintypes.HWND]
        self.u32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        self.u32.SetForegroundWindow.argtypes = [wintypes.HWND]
        self.u32.BringWindowToTop.argtypes = [wintypes.HWND]

    def create_mutex(self, name: str) -> "tuple":
        """(핸들, 이미 있었는가). 만들지 못하면 (None, False)."""
        h = self.k32.CreateMutexW(None, False, name)
        if not h:
            return None, False
        return h, self._ct.get_last_error() == ERROR_ALREADY_EXISTS

    def close(self, handle) -> None:
        self.k32.CloseHandle(handle)

    def windows_of_pid(self, pid: int) -> list:
        """그 프로세스의 보이는 최상위 창(소유자 없음, 제목 있음) 핸들 목록."""
        ct, wt = self._ct, self._wt
        found: list = []

        @ct.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
        def cb(hwnd, _lparam):
            owner_pid = wt.DWORD()
            self.u32.GetWindowThreadProcessId(hwnd, ct.byref(owner_pid))
            if owner_pid.value == pid and self.u32.IsWindowVisible(hwnd) and not self.u32.GetWindow(hwnd, 4) \
                    and self.u32.GetWindowTextLengthW(hwnd) > 0:            # GW_OWNER = 4
                found.append(hwnd)
            return True

        self.u32.EnumWindows(cb, 0)
        return found

    def foreground(self, hwnd) -> bool:
        """창을 복원하고 앞으로 가져온다. 포그라운드 잠금으로 거절되면 Alt 키 입력을 한 번 흉내 내어 다시 시도한다(알려진 우회)."""
        self.u32.ShowWindow(hwnd, 9 if self.u32.IsIconic(hwnd) else 5)     # SW_RESTORE : SW_SHOW
        if self.u32.SetForegroundWindow(hwnd):
            return True
        self.u32.keybd_event(0x12, 0, 0, 0)                                # VK_MENU 누름
        self.u32.keybd_event(0x12, 0, 2, 0)                                # 뗌(KEYEVENTF_KEYUP)
        self.u32.BringWindowToTop(hwnd)
        return bool(self.u32.SetForegroundWindow(hwnd))


def _flock_nonblocking(fd: int) -> None:
    import fcntl
    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)


_HELD_NAMES: set = set()        # 이 프로세스가 `FileLock` 으로 쥔 이름(같은 프로세스의 두 번째 요청도 막는다)


class FileLock:
    """macOS 의 창 단일 인스턴스: `Win32` 와 같은 메서드. 뮤텍스 이름마다 사용자 임시 폴더(`tempfile.gettempdir()`, macOS 는 사용자별 `$TMPDIR`)의
    잠금 파일 하나에 배타 `flock` 을 기다리지 않고 건다. 잡은 파일 설명자는 `close` 까지 쥔다(프로세스가 끝나면 OS 가 놓는다).
    잠금 파일은 지우지 않는다(지우면 다른 프로세스가 같은 이름의 새 파일을 잠가 둘이 동시에 쥘 수 있다).
    `directory`·`flock`·`held` 는 시험이 주입하는 자리다(`flock(fd)` 는 다른 쪽이 쥐고 있으면 `BlockingIOError`)."""

    def __init__(self, directory=None, flock=None, held: "set | None" = None):
        self.directory = Path(directory) if directory is not None else Path(tempfile.gettempdir())
        self._flock = flock or _flock_nonblocking
        self._held = _HELD_NAMES if held is None else held
        self._owned: dict = {}                   # 잡은 fd → 이름

    def lock_path(self, name: str) -> Path:
        """뮤텍스 이름(`Local\\wask-app-…`)의 잠금 파일. 파일 이름에 쓸 수 없는 글자는 `_` 로 바꾼다."""
        return self.directory / f"{re.sub(r'[^A-Za-z0-9._-]', '_', name)}.lock"

    def create_mutex(self, name: str) -> "tuple":
        """(fd, 이미 쥔 쪽이 있는가). 이 프로세스가 이미 쥔 이름이거나 다른 프로세스가 잠갔으면 두 번째 값이 True 다(fd 는 `close` 로 닫는다).
        잠금 파일을 열지 못하거나 잠금이 다른 이유로 실패하면 OSError."""
        path = self.lock_path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
        if name in self._held:
            return fd, True
        try:
            self._flock(fd)
        except BlockingIOError:
            return fd, True
        except OSError:
            os.close(fd)
            raise
        self._held.add(name)
        self._owned[fd] = name
        return fd, False

    def close(self, fd) -> None:
        name = self._owned.pop(fd, None)
        if name is not None:
            self._held.discard(name)
        os.close(fd)

    def windows_of_pid(self, pid: int) -> list:
        """창을 찾는 호출이 없다(빈 목록): 두 번째 실행은 창을 앞으로 가져오지 못한다."""
        return []

    def foreground(self, hwnd) -> bool:
        return False


def native_api(host=None):
    """이 OS 의 창 단일 인스턴스 호출: Windows 는 이름 있는 뮤텍스(`Win32`), 그 밖은 잠금 파일(`FileLock`)."""
    return Win32() if (host or host_for()).id == WINDOWS else FileLock()


class AppLock:
    """창 뮤텍스. `acquire` 가 돌려준 객체를 `release` 하거나 프로세스가 끝나면 놓인다."""

    def __init__(self, handle, api):
        self._handle, self._api = handle, api

    @classmethod
    def acquire(cls, name: str, api=None) -> "AppLock | None":
        """뮤텍스를 얻는다. 다른 프로세스(또는 같은 프로세스의 앞선 호출)가 쥐고 있으면 None."""
        api = api or native_api()
        handle, existed = api.create_mutex(name)
        if handle is None:
            raise OSError("이름 있는 뮤텍스를 만들지 못했습니다")
        if existed:
            api.close(handle)                # 우리가 연 핸들만 닫는다(쥔 쪽의 뮤텍스는 그대로)
            return None
        return cls(handle, api)

    def release(self) -> None:
        if self._handle is not None:
            self._api.close(self._handle)
            self._handle = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.release()


# ---------------------------------------------------------------- 열린 창의 정보(app.json)
def write_info(path: Path, pid: int, backend: str, url: "str | None") -> None:
    """창을 연 프로세스를 적는다. 두 번째 실행이 이 pid 의 창을 앞으로 가져온다(`backend` 가 edge 면 Edge 프로세스의 pid)."""
    path = Path(path)
    body = {"schema": INFO_SCHEMA, "pid": pid, "backend": backend, "url": url, "started": time.time()}
    ident = proc_identity.identity(pid)         # 트레이의 `종료` 가 pid 재사용을 가려내는 데 쓴다(생성 시각, 전체 경로). 읽지 못하면 적지 않는다
    if ident:
        body.update(ident)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(body, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        os.replace(tmp, path)
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass


INFO_MAX_BYTES = 64 * 1024


def read_info(path: Path) -> "dict | None":
    try:
        p = Path(path)
        if p.stat().st_size > INFO_MAX_BYTES:
            return None
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError, OverflowError):      # 깊이 중첩된 JSON 은 RecursionError 다
        return None
    return d if isinstance(d, dict) and d.get("schema") == INFO_SCHEMA and isinstance(d.get("pid"), int) else None


def remove_info(path: Path) -> None:
    try:
        Path(path).unlink()
    except OSError:
        pass


def activate_existing(info_path: Path, api=None, *, wait_s: float = 3.0, sleep=time.sleep, clock=time.monotonic) -> bool:
    """기존 창을 앞으로 가져온다. 뮤텍스를 쥔 쪽이 아직 `app.json` 이나 창을 만들기 전일 수 있어 `wait_s` 까지 기다린다.
    앞으로 가져오는 호출이 성공했거나 창을 찾았으면 True."""
    api = api or native_api()
    deadline = clock() + wait_s
    while True:
        info = read_info(info_path)
        if info:
            wins = api.windows_of_pid(info["pid"])
            if wins:
                api.foreground(wins[0])
                return True
        if clock() >= deadline:
            return False
        sleep(0.2)
