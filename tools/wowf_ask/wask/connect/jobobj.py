"""Windows Job Object(docs/36e 4.1): 실행마다 job, KILL_ON_JOB_CLOSE, 취소는 TerminateJobObject, 실패 시 taskkill /T /F.

- `Job.create()` 가 job 하나를 만들고(`KILL_ON_JOB_CLOSE`), `assign(pid)` 가 프로세스를 넣는다. 자식이 만든 자식은 같은 job 에 속한다.
  `terminate()` 는 job 안의 모든 프로세스를 끝내고, `close()`(또는 GC)는 핸들을 닫아 남은 프로세스를 끝낸다.
- 중첩 job 은 Windows 8 이상에서 된다. 서비스 자신이 이미 job 안에 있어도 자식 job 에 넣을 수 있다. 넣지 못하면 `assign` 이 False 를 돌려주고
  호출자는 `taskkill /T /F` 로 내려간다(`kill_tree`).
- 한계: `subprocess.Popen` 이 돌려준 뒤에 job 에 넣으므로 그 사이(수 ms)에 자식이 만든 프로세스는 job 밖에 남을 수 있다. 시작 직후 곧바로
  자식을 만드는 프로그램이 아니면(claude 는 MCP 서버를 시작 뒤에 띄운다) 문제가 없다 [미검증: 실제 claude].
- Windows 가 아니면 `Job.create()` 가 None 이다(호출자는 job 없이 동작한다).
"""
from __future__ import annotations

import subprocess
import sys

IS_WINDOWS = sys.platform == "win32"
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
_JobObjectBasicAccountingInformation = 1
_JobObjectExtendedLimitInformation = 9
_PROCESS_TERMINATE = 0x0001
_PROCESS_SET_QUOTA = 0x0100
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_STILL_ACTIVE = 259
CREATE_NO_WINDOW = 0x08000000
CREATE_BREAKAWAY_FROM_JOB = 0x01000000

ctypes = None            # _load_win() 이 처음 쓸 때 채운다. import 만으로는 ctypes(네이티브 DLL 로드)를 불러오지 않는다
wintypes = None
_k32 = None
_EXTENDED_LIMIT = None
_BASIC_ACCOUNTING = None


def _load_win() -> None:
    """ctypes 와 kernel32 를 처음 쓸 때 불러온다(Windows). 서비스가 이 모듈을 import 하고 ChildSpawner 를 만들어도 네이티브 DLL 을
    로드하지 않는다(파이프로 돌리는 서비스는 쓰기 감사 훅이 ctypes.dlopen 을 위반으로 본다)."""
    global ctypes, wintypes, _k32, _EXTENDED_LIMIT, _BASIC_ACCOUNTING
    if _k32 is not None:
        return
    import ctypes as _ctypes
    from ctypes import wintypes as _wintypes
    ctypes, wintypes = _ctypes, _wintypes
    class _IO_COUNTERS(ctypes.Structure):
        _fields_ = [(n, ctypes.c_ulonglong) for n in ("ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
                                                      "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]

    class _BASIC_LIMIT(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong), ("PerJobUserTimeLimit", ctypes.c_longlong),
                    ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD)]

    class _EXTENDED_LIMIT_CLS(ctypes.Structure):
        _fields_ = [("BasicLimitInformation", _BASIC_LIMIT), ("IoInfo", _IO_COUNTERS), ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t)]

    class _BASIC_ACCOUNTING_CLS(ctypes.Structure):
        _fields_ = [("TotalUserTime", ctypes.c_longlong), ("TotalKernelTime", ctypes.c_longlong),
                    ("ThisPeriodTotalUserTime", ctypes.c_longlong), ("ThisPeriodTotalKernelTime", ctypes.c_longlong),
                    ("TotalPageFaultCount", wintypes.DWORD), ("TotalProcesses", wintypes.DWORD),
                    ("ActiveProcesses", wintypes.DWORD), ("TotalTerminatedProcesses", wintypes.DWORD)]

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateJobObjectW.restype = wintypes.HANDLE
    k.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    k.SetInformationJobObject.restype = wintypes.BOOL
    k.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    k.QueryInformationJobObject.restype = wintypes.BOOL
    k.QueryInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                                                ctypes.POINTER(wintypes.DWORD)]
    k.AssignProcessToJobObject.restype = wintypes.BOOL
    k.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    k.TerminateJobObject.restype = wintypes.BOOL
    k.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    k.OpenProcess.restype = wintypes.HANDLE
    k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k.GetExitCodeProcess.restype = wintypes.BOOL
    k.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    k.CloseHandle.restype = wintypes.BOOL
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    _k32 = k
    _EXTENDED_LIMIT = _EXTENDED_LIMIT_CLS
    _BASIC_ACCOUNTING = _BASIC_ACCOUNTING_CLS


def pid_alive(pid: int) -> bool:
    """프로세스가 아직 실행 중인가(Windows). 시험과 점검용. 열 수 없으면(이미 끝났거나 권한 없음) False."""
    if not IS_WINDOWS or not isinstance(pid, int) or pid <= 0:
        return False
    _load_win()
    h = _k32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return False
    try:
        code = wintypes.DWORD()
        return bool(_k32.GetExitCodeProcess(h, ctypes.byref(code))) and code.value == _STILL_ACTIVE
    finally:
        _k32.CloseHandle(h)


class Job:
    """Job Object 하나. `create()` 로만 만든다."""

    def __init__(self, handle):
        self._h = handle

    @classmethod
    def create(cls):
        if not IS_WINDOWS:
            return None
        _load_win()
        h = _k32.CreateJobObjectW(None, None)
        if not h:
            return None
        info = _EXTENDED_LIMIT()
        info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not _k32.SetInformationJobObject(h, _JobObjectExtendedLimitInformation, ctypes.byref(info), ctypes.sizeof(info)):
            _k32.CloseHandle(h)
            return None
        return cls(h)

    def assign(self, pid: int) -> bool:
        """pid 의 프로세스를 job 에 넣는다. 못 넣으면 False(이미 끝났거나 중첩 불가)."""
        if self._h is None or not isinstance(pid, int) or pid <= 0:
            return False
        ph = _k32.OpenProcess(_PROCESS_SET_QUOTA | _PROCESS_TERMINATE, False, pid)
        if not ph:
            return False
        try:
            return bool(_k32.AssignProcessToJobObject(self._h, ph))
        finally:
            _k32.CloseHandle(ph)

    def terminate(self) -> bool:
        """job 안의 모든 프로세스(손자 포함)를 끝낸다."""
        if self._h is None:
            return False
        return bool(_k32.TerminateJobObject(self._h, 1))

    def active_count(self):
        """job 안에서 실행 중인 프로세스 수. 알 수 없으면 None."""
        if self._h is None:
            return None
        info = _BASIC_ACCOUNTING()
        if not _k32.QueryInformationJobObject(self._h, _JobObjectBasicAccountingInformation, ctypes.byref(info),
                                              ctypes.sizeof(info), None):
            return None
        return int(info.ActiveProcesses)

    def close(self) -> None:
        """핸들을 닫는다. KILL_ON_JOB_CLOSE 이므로 job 안에 남은 프로세스가 끝난다."""
        h, self._h = self._h, None
        if h:
            _k32.CloseHandle(h)

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass


def taskkill_tree(pid) -> None:
    """job 을 쓸 수 없을 때의 대체: `taskkill /T /F`(claude_cli.kill_tree 와 같은 방식)."""
    if IS_WINDOWS and isinstance(pid, int) and pid > 0:
        try:
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, timeout=5,
                           creationflags=CREATE_NO_WINDOW)
        except Exception:
            pass


class JobPopen(subprocess.Popen):
    """`subprocess.Popen` 에 job 을 붙인다. 만든 뒤 프로세스를 job 에 넣고, `kill()`·`terminate()` 는 job 전체를 끝낸다.
    job 은 프로세스가 끝난 것을 확인한 뒤(`poll`·`wait`)에 닫는다: 결과 이벤트를 받고 먼저 돌아온 실행기가 아직 끝나지 않은 claude 를 job 닫힘으로
    죽이는 일이 없고, 끝난 뒤에 남은 손자 프로세스는 그때 정리된다. job 에 못 넣으면 `kill()` 이 `taskkill /T /F` 로 내려간다."""

    def __init__(self, *args, **kwargs):
        self._job = None
        super().__init__(*args, **kwargs)
        job = Job.create()
        if job is not None:
            if job.assign(self.pid):
                self._job = job
            else:
                job.close()

    @property
    def job(self):
        return self._job

    def _release_job(self) -> None:
        job, self._job = self._job, None
        if job is not None:
            job.close()

    def poll(self):
        rc = super().poll()
        if rc is not None:
            self._release_job()
        return rc

    def wait(self, timeout=None):
        rc = super().wait(timeout)
        self._release_job()
        return rc

    def kill(self) -> None:
        if self.poll() is not None:     # 이미 끝났다: pid 가 다른 프로세스로 재사용됐을 수 있어 건드리지 않는다
            return
        job = self._job
        if job is None or not job.terminate():
            taskkill_tree(getattr(self, "pid", None))
        try:
            super().kill()
        except Exception:
            pass

    terminate = kill
