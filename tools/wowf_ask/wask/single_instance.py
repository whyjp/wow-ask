"""단일 실행 락(docs/36c 14.6). 표준 라이브러리만. 다른 우리 모듈을 import 하지 않는다.

같은 쓰기 위치(`Paths.lock`)를 쓰는 서비스는 하나만 뜬다. 정식(`WowAskService`)과 dev(`WowAskService-dev`)는 쓰기 위치가 달라
락 파일이 다르므로 서로 막지 않는다. 같은 변형을 두 번 띄우거나, 같은 저장소에서 변형만 바꿔 띄우는 것(같은 `data/ask` 를 쓴다)은 막는다.

방식: 락 파일을 열어 둔 채 OS 의 파일 잠금(Windows `msvcrt.locking`, 그 밖 `fcntl.flock`)을 프로세스가 끝날 때까지 쥔다. 잠금은 프로세스가
죽으면 OS 가 풀어 주므로 낡은 락 파일을 따로 회수하거나 pid 가 살아 있는지 묻지 않는다(Windows 의 `os.kill(pid, 0)` 은 프로세스를 끝내므로 쓰지 않는다).
파일에는 안내용 정보(pid, 이름, 변형, 시작 시각)만 적는다. Windows 는 잠긴 구간을 다른 프로세스가 읽을 수 없어 첫 바이트(잠금 구간)와 정보 구간을 나눈다.
락 파일은 지우지 않는다(지우는 순간의 경쟁을 피한다). 정상 종료하면 정보를 비운다.

**확인(`held_by`)은 서비스 시작을 막지 않는다.** Windows 는 잠금 구간(첫 바이트)을 읽어 보는 것만으로 다른 핸들의 잠금을 알 수 있어(잠긴 구간의 읽기는
PermissionError) 잠금을 잡지 않고 판정한다. 그 밖의 OS 는 이런 비잡금 질의가 없어 공유 잠금을 잠깐 시도하므로, 그 사이에 시작한 서비스의 `acquire` 가
거짓으로 충돌할 수 있다. 그래서 `acquire` 는 충돌하면 `RETRY_DELAY_S`(50ms) 간격으로 `ACQUIRE_RETRIES`(기본 3회, Windows 는 0)만큼 다시 시도한다. 진짜 이중 시작은
최대 150ms 늦게 AlreadyRunning(종료 코드 3)이 된다.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

LOCK_BYTES = 1          # 잠그는 구간(파일 첫 바이트)
INFO_BYTES = 512        # 안내 정보 구간(고정 길이, 공백으로 채운다)
ACQUIRE_RETRIES = 0 if os.name == "nt" else 3     # 충돌 때 다시 시도하는 횟수(읽는 쪽이 공유 잠금을 잠깐 잡는 OS 의 거짓 충돌 흡수)
RETRY_DELAY_S = 0.05


class AlreadyRunning(RuntimeError):
    """같은 락을 다른 프로세스가 쥐고 있다. info 는 그 프로세스가 적은 안내 정보(못 읽으면 빈 dict). 메시지의 이름은 쥔 쪽의 이름이다
    (같은 저장소의 정식이 쥐고 있는데 dev 로 띄우면 "정식 서비스가 실행 중"이라고 말해야 한다)."""

    def __init__(self, path: Path, name: str, info: dict):
        self.path, self.info = Path(path), dict(info)
        self.holder = info.get("name") or name
        pid = info.get("pid")
        super().__init__(f"{self.holder} 가 이미 실행 중입니다{f'(pid {pid})' if pid else ''}. 같은 쓰기 위치를 쓰는 서비스는 하나만 실행할 수 있습니다 "
                         f"(잠금 파일 {self.path})")


class LockUnavailable(OSError):
    """락 파일을 열거나 잠글 수 없다(읽기 전용 위치, 권한 없음 등). 다른 서비스가 쥔 것(AlreadyRunning)과 다르다."""

    def __init__(self, path: Path, cause: OSError):
        self.path, self.cause = Path(path), cause
        super().__init__(f"락 파일을 열 수 없습니다({self.path}): {cause}")


def read_info(path: str | os.PathLike) -> dict:
    """락 파일의 안내 정보. 없거나 비었거나 읽지 못하면 빈 dict. 잠금과 무관하게 읽는다(읽기 전용)."""
    try:
        with open(path, "rb") as f:
            f.seek(LOCK_BYTES)
            raw = f.read(INFO_BYTES).strip()
        d = json.loads(raw.decode("utf-8")) if raw else {}
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def held_by(path: str | os.PathLike) -> dict | None:
    """다른 프로세스가 이 락을 쥐고 있으면 그 프로세스가 적은 안내 정보(못 읽으면 빈 dict), 아니면 None(없거나 비어 있거나 열 수 없는 경우 포함).
    락 파일을 만들지 않는다(O_CREAT 없음). wask doctor 와 시작 때 설치 환경 서비스 확인용이다. Windows 는 잠금을 잡지 않고 잠금 구간을 읽어 판정하므로
    이 확인이 시작하는 서비스의 acquire 를 막지 않는다. 이 프로세스가 쥔 락도 다른 파일 핸들로는 잠겨 있는 것으로 보인다."""
    try:
        fd = os.open(str(path), os.O_RDONLY | getattr(os, "O_BINARY", 0))     # 읽기 전용으로 연다(쓰기 계열 호출이 아니다. 잠금은 읽기 핸들로도 걸린다)
    except OSError:
        return None
    try:
        if not _is_locked(fd):
            return None
    finally:
        os.close(fd)
    return read_info(path)


def _is_locked(fd: int) -> bool:
    """읽기 전용 핸들로 다른 핸들의 잠금이 있는지."""
    if os.name == "nt":
        try:
            os.lseek(fd, 0, os.SEEK_SET)
            os.read(fd, LOCK_BYTES)          # 잠긴 구간을 읽으면 PermissionError(잠금 위반). 파일 끝 뒤의 잠금도 같다
            return False
        except PermissionError:
            return True
        except OSError:
            return False
    import fcntl
    try:
        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except OSError:
        return True
    _unlock(fd)
    return False


def pid_alive(pid) -> bool:
    """pid 의 프로세스가 지금 살아 있는가(진단용: wask doctor). 프로세스를 건드리지 않는다.
    Windows 는 OpenProcess + GetExitCodeProcess, 그 밖은 신호 0. 접근이 거부된 프로세스는 살아 있는 것으로 본다."""
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        k32.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
        k32.CloseHandle.argtypes = (wintypes.HANDLE,)
        h = k32.OpenProcess(0x1000, False, pid)           # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return ctypes.get_last_error() == 5           # ERROR_ACCESS_DENIED: 있지만 접근 불가. 87(잘못된 pid)이면 없다
        try:
            code = wintypes.DWORD()
            return bool(k32.GetExitCodeProcess(h, ctypes.byref(code))) and code.value == 259    # STILL_ACTIVE
        finally:
            k32.CloseHandle(h)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _try_lock(fd: int) -> bool:
    try:
        if os.name == "nt":
            import msvcrt
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_NBLCK, LOCK_BYTES)
        else:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def _unlock(fd: int) -> None:
    try:
        if os.name == "nt":
            import msvcrt
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, LOCK_BYTES)
        else:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_UN)
    except OSError:
        pass


class InstanceLock:
    """`with InstanceLock(path, "WowAskService-dev", "dev"):` 또는 acquire()/release(). 이미 쥔 프로세스가 있으면 AlreadyRunning."""

    def __init__(self, path: str | os.PathLike, name: str, variant: str):
        self.path, self.name, self.variant = Path(path), name, variant
        self._fd: int | None = None
        self.started: float | None = None      # 락 정보의 시작 시각(상태 파일 service.json 과 짝이다)

    def acquire(self) -> "InstanceLock":
        if self._fd is not None:
            return self
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(str(self.path), os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0), 0o644)
        except OSError as ex:
            raise LockUnavailable(self.path, ex) from ex
        for attempt in range(ACQUIRE_RETRIES + 1):
            if _try_lock(fd):
                break
            if attempt < ACQUIRE_RETRIES:
                time.sleep(RETRY_DELAY_S)
        else:
            os.close(fd)
            raise AlreadyRunning(self.path, self.name, read_info(self.path))
        self._fd = fd
        self.started = round(time.time(), 3)
        previous = read_info(self.path)
        last = previous.get("started", previous.get("released"))
        # 시작 시각은 service.json/control.json 의 실행 식별자이기도 하다.
        if isinstance(last, (int, float)) and self.started <= last < float("inf"):
            self.started = round(last + 0.001, 3)
        try:
            self._write({"pid": os.getpid(), "name": self.name, "variant": self.variant, "started": self.started})
        except OSError as ex:
            self.release()
            raise LockUnavailable(self.path, ex) from ex
        return self

    def _write(self, info: dict) -> None:
        body = json.dumps(info, ensure_ascii=False).encode("utf-8")[:INFO_BYTES].ljust(INFO_BYTES)
        os.lseek(self._fd, LOCK_BYTES, os.SEEK_SET)
        os.write(self._fd, body)
        os.lseek(self._fd, 0, os.SEEK_SET)
        os.write(self._fd, b"L")                    # 잠금 구간: 내용은 쓰지 않아도 되지만 파일이 정보 구간 앞에서 끝나지 않게 한다

    def release(self) -> None:
        fd, self._fd = self._fd, None
        if fd is None:
            return
        try:
            self._fdwrite_free(fd)
        finally:
            _unlock(fd)
            os.close(fd)

    def _fdwrite_free(self, fd: int) -> None:
        try:
            os.lseek(fd, LOCK_BYTES, os.SEEK_SET)
            os.write(fd, json.dumps({"pid": None, "name": self.name, "variant": self.variant, "started": self.started,
                                     "released": round(time.time(), 3)}).encode("utf-8")
                     .ljust(INFO_BYTES))
        except OSError:
            pass

    def __enter__(self) -> "InstanceLock":
        return self.acquire()

    def __exit__(self, *exc) -> None:
        self.release()
