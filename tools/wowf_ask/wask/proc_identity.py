"""프로세스의 정체(docs/36c 11.4 `종료`). pid 만으로는 같은 숫자를 다른 프로그램이 재사용했는지 알 수 없어서, 생성 시각과 실행 파일 전체 경로를 함께 묶는다.

`identity(pid)` 는 살아 있는 프로세스의 `{"created": <FILETIME 정수>, "exe": <소문자 전체 경로>}` 를 돌려주고, 없거나 읽지 못하면 None 이다.
창 프로세스는 자기 정체를 `app.json` 에 적고(`app_lock.write_info`), 트레이의 `종료` 는 지금 그 pid 의 정체가 기록과 정확히 같을 때만
닫기 요청이나 강제 종료를 보낸다. `ctypes` 는 함수 안에서만 불러온다(서비스 실행 경로가 이 모듈을 import 하지 않는다).
"""
from __future__ import annotations

import sys

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
STILL_ACTIVE = 259
_PATH_MAX = 32768


def identity(pid: int) -> "dict | None":
    """pid 의 정체. Windows 가 아니거나, 프로세스가 없거나 이미 끝났거나, 읽을 권한이 없으면 None."""
    if sys.platform != "win32" or not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return None
    try:
        import ctypes
        from ctypes import wintypes as wt
    except ImportError:
        return None
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.restype = wt.HANDLE
    k32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
    k32.CloseHandle.argtypes = [wt.HANDLE]
    k32.GetProcessTimes.argtypes = [wt.HANDLE, ctypes.POINTER(wt.FILETIME), ctypes.POINTER(wt.FILETIME),
                                    ctypes.POINTER(wt.FILETIME), ctypes.POINTER(wt.FILETIME)]
    k32.GetExitCodeProcess.argtypes = [wt.HANDLE, ctypes.POINTER(wt.DWORD)]
    k32.QueryFullProcessImageNameW.argtypes = [wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)]
    handle = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return None
    try:
        code = wt.DWORD()
        if not k32.GetExitCodeProcess(handle, ctypes.byref(code)) or code.value != STILL_ACTIVE:
            return None                                   # 끝났지만 핸들이 남은 프로세스
        created, a, b, c = wt.FILETIME(), wt.FILETIME(), wt.FILETIME(), wt.FILETIME()
        if not k32.GetProcessTimes(handle, ctypes.byref(created), ctypes.byref(a), ctypes.byref(b), ctypes.byref(c)):
            return None
        buf = ctypes.create_unicode_buffer(_PATH_MAX)
        size = wt.DWORD(_PATH_MAX)
        if not k32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)) or not buf.value:
            return None
        return {"created": (created.dwHighDateTime << 32) | created.dwLowDateTime, "exe": buf.value.lower()}
    finally:
        k32.CloseHandle(handle)


def same(recorded: object, current: "dict | None") -> bool:
    """기록(`app.json` 의 `created`·`exe`)과 지금의 정체가 정확히 같은가. 하나라도 없거나 다르면 False."""
    if not isinstance(recorded, dict) or not isinstance(current, dict):
        return False
    c, e = recorded.get("created"), recorded.get("exe")
    return (isinstance(c, int) and not isinstance(c, bool) and c > 0 and isinstance(e, str) and bool(e)
            and c == current.get("created") and e == current.get("exe"))
