"""공식 claude 확보(docs/36g 5.3): 사용자가 Claude Code 를 따로 설치하지 않았을 때, 사용자가 동의하면 Anthropic 의 공식 배포 채널에서
네이티브 실행 파일을 직접 받아 검증한 뒤 와스크 전용 폴더에 둔다. 와스크는 바이너리를 재배포하지 않는다(사용자 PC 가 Anthropic 호스트에서 받는다).

- 신뢰의 뿌리는 이 파일의 상수 표 `RELEASES`(버전·플랫폼·sha256·크기)다. 실행 중에 `latest`·manifest 를 받지 않는다. 표의 값은 Anthropic 의
  `claude-code-releases/<버전>/manifest.json` 의 `platforms.<플랫폼>.checksum`·`size` 와 같은 값만 넣는다(와스크 릴리스마다 갱신).
- 주소는 `BASE_URL/<버전>/<플랫폼>/claude.exe` 하나다. 리다이렉트는 같은 scheme·host·port 일 때만 따라간다(`redirect_refused`).
- 받기: `<뿌리>/<sha256>.part` 에 이어 쓰기(Range 재개), 크기 상한 즉시 확인, 취소(Event), 시작 전 디스크 여유(크기 × 1.2) 확인.
- 검증: 크기와 sha256 이 표와 같아야 한다(필수). Authenticode 서명(서명자 `Anthropic, PBC`)은 선택 플래그(`verify_signature`)다.
- 설치: `<뿌리>/<sha256>/<uuid>/claude.exe` 에 옮긴 뒤 `<뿌리>/CURRENT`(내용 `<sha256>/<uuid>`)를 원자적으로 바꾼다. 중간에 실패하면 CURRENT 는
  그대로다. 이전 폴더 정리는 최선 노력(실행 중인 exe 는 잠겨 지우지 못해도 실패로 보지 않는다).
- `claude install` 은 실행하지 않는다(PATH·`~/.local/bin`·`~/.claude` 를 바꾸지 않는다). 표준 라이브러리만 쓴다.
"""
from __future__ import annotations

import errno
import hashlib
import os
import platform as _platform
import re
import shutil
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass
from pathlib import Path

BASE_URL = "https://downloads.claude.ai/claude-code-releases"
EXE_NAME = "claude.exe"
CURRENT_FILE = "CURRENT"
SIGNER = "Anthropic, PBC"
DISK_FACTOR = 1.2
CHUNK = 256 * 1024
READ_TIMEOUT_S = 30.0
USER_AGENT = "wask-claude-fetch/1"
MOVE_RETRIES = 10            # 막 쓴 exe 를 백신이 잠깐 잡고 있으면 옮기기가 PermissionError 를 낸다
MOVE_RETRY_S = 0.5


@dataclass(frozen=True)
class Release:
    version: str
    platform: str
    sha256: str
    size: int


# 2.1.337 win32-x64: downloads.claude.ai/claude-code-releases/2.1.337/manifest.json 의 값(Agent SDK 0.2.190 동봉본과 바이트 동일, 서명자 Anthropic, PBC).
# 다른 플랫폼은 manifest 로 확인한 값만 넣는다(없으면 "지원 안 함").
RELEASES = (
    Release("2.1.337", "win32-x64", "22c67de30d21ccd540329b9c81d045f023338be79ebfbce700be8656bae44a9a", 381_035_680),
)

# 사유 코드 → 화면 한 줄(합쇼체). API 오류 본문과 진행 상태의 `message` 에 쓴다
REASONS = {
    "offline": "Anthropic 배포 서버에 연결하지 못했습니다. 인터넷 연결을 확인한 뒤 다시 받기를 누르세요(받은 부분은 이어 받습니다).",
    "http_error": "배포 서버가 파일을 주지 않았습니다. 잠시 뒤 다시 시도하세요.",
    "redirect_refused": "배포 서버가 허용하지 않은 주소로 옮기라고 응답해 받기를 멈췄습니다.",
    "size_mismatch": "받은 파일의 크기가 공식 값과 달라 버렸습니다.",
    "hash_mismatch": "받은 파일의 해시가 공식 값과 달라 버렸습니다.",
    "signature_invalid": "받은 파일의 디지털 서명을 확인하지 못해 버렸습니다.",
    "disk_full": "디스크 공간이 부족합니다. 공간을 비운 뒤 다시 받기를 누르세요.",
    "cancelled": "받기를 취소했습니다.",
    "unsupported_platform": "이 운영체제에서는 공식 Claude Code 받기를 지원하지 않습니다. 직접 설치하세요.",
    "install_failed": "받은 파일을 설치 폴더에 두지 못했습니다.",
    "no_root": "받은 파일을 둘 폴더를 정하지 못했습니다.",
}

_SHA = re.compile(r"^[0-9a-f]{64}$")
_CURRENT_RE = re.compile(r"^([0-9a-f]{64})/([0-9a-f]{32})$")


class FetchError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code
        self.message = REASONS.get(code, "받기에 실패했습니다.")


# ---------------------------------------------------------------- 표
def platform_key(sys_platform: str | None = None, machine: str | None = None) -> str | None:
    """이 PC 의 배포 플랫폼 이름(`win32-x64`). 표에 없는 조합은 None."""
    plat = sys.platform if sys_platform is None else sys_platform
    mach = (_platform.machine() if machine is None else machine).lower()
    if plat == "win32" and mach in ("amd64", "x86_64"):
        return "win32-x64"
    return None


def release_for(plat: str | None) -> Release | None:
    """플랫폼의 표 값(버전이 여럿이면 마지막 줄). 없으면 None."""
    hits = [r for r in RELEASES if r.platform == plat]
    return hits[-1] if hits else None


def release_by_sha(sha: str) -> Release | None:
    return next((r for r in RELEASES if r.sha256 == sha), None)


def url_for(rel: Release, base_url: str = BASE_URL) -> str:
    return f"{base_url.rstrip('/')}/{rel.version}/{rel.platform}/{EXE_NAME}"


# ---------------------------------------------------------------- 받은 것 찾기
def current_exe(root) -> Path | None:
    """`<뿌리>/CURRENT` 가 가리키는 claude.exe. 내용 모양·표에 있는 sha·뿌리 안 경로·크기가 맞을 때만(해시는 설치 때 확인했다)."""
    hit = _current(root)
    return hit[0] if hit else None


def _current(root) -> tuple | None:
    """(exe 경로, 표의 줄) 또는 None."""
    if root is None:
        return None
    root = Path(root)
    try:
        raw = (root / CURRENT_FILE).read_bytes()[:256].decode("ascii").strip()
    except (OSError, UnicodeDecodeError):
        return None
    m = _CURRENT_RE.match(raw)
    rel = release_by_sha(m.group(1)) if m else None
    if rel is None:
        return None
    exe = root / m.group(1) / m.group(2) / EXE_NAME
    try:
        if os.path.commonpath([os.path.realpath(exe), os.path.realpath(root)]) != os.path.realpath(root):
            return None
        if not exe.is_file() or exe.stat().st_size != rel.size:
            return None
    except (OSError, ValueError):
        return None
    return exe, rel


def locate_current(environ=None) -> str | None:
    """CliLocator 가 부른다: 환경으로 정한 뿌리(`wask_paths.claude_runtime_root`)의 받은 claude.exe 경로."""
    from wask import wask_paths
    p = current_exe(wask_paths.claude_runtime_root(environ))
    return str(p) if p is not None else None


def current_release(root) -> Release | None:
    hit = _current(root)
    return hit[1] if hit else None


# ---------------------------------------------------------------- 서명(Windows)
def authenticode_signer(path) -> tuple:
    """(서명 유효, 서명자 표시 이름). Windows 의 WinVerifyTrust(폐기 확인 없음, 캐시만: 네트워크를 쓰지 않는다)와 CryptQueryObject 로 본다.
    Windows 가 아니거나 API 를 부를 수 없으면 (False, None)."""
    if os.name != "nt":
        return False, None
    try:
        return _authenticode(str(path))
    except Exception:
        return False, None


def _authenticode(path: str) -> tuple:
    import ctypes
    from ctypes import wintypes as wt

    class GUID(ctypes.Structure):
        _fields_ = [("Data1", wt.DWORD), ("Data2", wt.WORD), ("Data3", wt.WORD), ("Data4", ctypes.c_ubyte * 8)]

    class FILE_INFO(ctypes.Structure):
        _fields_ = [("cbStruct", wt.DWORD), ("pcwszFilePath", wt.LPCWSTR), ("hFile", wt.HANDLE), ("pgKnownSubject", ctypes.POINTER(GUID))]

    class TRUST_DATA(ctypes.Structure):
        _fields_ = [("cbStruct", wt.DWORD), ("pPolicyCallbackData", ctypes.c_void_p), ("pSIPClientData", ctypes.c_void_p),
                    ("dwUIChoice", wt.DWORD), ("fdwRevocationChecks", wt.DWORD), ("dwUnionChoice", wt.DWORD),
                    ("pFile", ctypes.POINTER(FILE_INFO)), ("dwStateAction", wt.DWORD), ("hWVTStateData", wt.HANDLE),
                    ("pwszURLReference", wt.LPCWSTR), ("dwProvFlags", wt.DWORD), ("dwUIContext", wt.DWORD),
                    ("pSignatureSettings", ctypes.c_void_p)]

    action = GUID(0x00AAC56B, 0xCD44, 0x11D0, (ctypes.c_ubyte * 8)(0x8C, 0xC2, 0x00, 0xC0, 0x4F, 0xC2, 0x95, 0xEE))
    fi = FILE_INFO(ctypes.sizeof(FILE_INFO), path, None, None)
    td = TRUST_DATA()
    td.cbStruct = ctypes.sizeof(TRUST_DATA)
    td.dwUIChoice = 2                    # WTD_UI_NONE
    td.fdwRevocationChecks = 0           # WTD_REVOKE_NONE
    td.dwUnionChoice = 1                 # WTD_CHOICE_FILE
    td.pFile = ctypes.pointer(fi)
    td.dwStateAction = 1                 # WTD_STATEACTION_VERIFY
    td.dwProvFlags = 0x1000 | 0x10       # WTD_CACHE_ONLY_URL_RETRIEVAL | WTD_REVOCATION_CHECK_NONE
    wintrust = ctypes.WinDLL("wintrust")
    wintrust.WinVerifyTrust.argtypes = [wt.HWND, ctypes.POINTER(GUID), ctypes.c_void_p]
    wintrust.WinVerifyTrust.restype = wt.LONG
    rc = wintrust.WinVerifyTrust(None, ctypes.byref(action), ctypes.byref(td))
    td.dwStateAction = 2                 # WTD_STATEACTION_CLOSE
    wintrust.WinVerifyTrust(None, ctypes.byref(action), ctypes.byref(td))
    if rc != 0:
        return False, None
    return True, _signer_name(path)


def _signer_name(path: str) -> str | None:
    import ctypes
    from ctypes import wintypes as wt
    crypt = ctypes.WinDLL("crypt32")
    enc = 0x00000001 | 0x00010000        # X509_ASN_ENCODING | PKCS_7_ASN_ENCODING
    store, msg = wt.HANDLE(), wt.HANDLE()
    crypt.CryptQueryObject.argtypes = [wt.DWORD, ctypes.c_void_p, wt.DWORD, wt.DWORD, wt.DWORD, ctypes.c_void_p, ctypes.c_void_p,
                                       ctypes.c_void_p, ctypes.POINTER(wt.HANDLE), ctypes.POINTER(wt.HANDLE), ctypes.c_void_p]
    ok = crypt.CryptQueryObject(1, ctypes.c_wchar_p(path), 1 << 10, 1 << 1, 0, None, None, None,     # FILE, PKCS7_SIGNED_EMBED, BINARY
                                ctypes.byref(store), ctypes.byref(msg), None)
    if not ok:
        return None
    ctx = None
    try:
        n = wt.DWORD(0)
        crypt.CryptMsgGetParam.argtypes = [wt.HANDLE, wt.DWORD, wt.DWORD, ctypes.c_void_p, ctypes.POINTER(wt.DWORD)]
        if not crypt.CryptMsgGetParam(msg, 7, 0, None, ctypes.byref(n)):                 # CMSG_SIGNER_CERT_INFO_PARAM
            return None
        buf = ctypes.create_string_buffer(n.value)
        if not crypt.CryptMsgGetParam(msg, 7, 0, buf, ctypes.byref(n)):
            return None
        crypt.CertFindCertificateInStore.argtypes = [wt.HANDLE, wt.DWORD, wt.DWORD, wt.DWORD, ctypes.c_void_p, ctypes.c_void_p]
        crypt.CertFindCertificateInStore.restype = ctypes.c_void_p
        ctx = crypt.CertFindCertificateInStore(store, enc, 0, 0x000B0000, buf, None)       # CERT_FIND_SUBJECT_CERT
        if not ctx:
            return None
        crypt.CertGetNameStringW.argtypes = [ctypes.c_void_p, wt.DWORD, wt.DWORD, ctypes.c_void_p, wt.LPWSTR, wt.DWORD]
        out = ctypes.create_unicode_buffer(256)
        crypt.CertGetNameStringW(ctx, 4, 0, None, out, 256)                                # CERT_NAME_SIMPLE_DISPLAY_TYPE
        return out.value or None
    finally:
        if ctx:
            crypt.CertFreeCertificateContext.argtypes = [ctypes.c_void_p]
            crypt.CertFreeCertificateContext(ctx)
        crypt.CertCloseStore.argtypes = [wt.HANDLE, wt.DWORD]
        crypt.CryptMsgClose.argtypes = [wt.HANDLE]
        crypt.CertCloseStore(store, 0)
        crypt.CryptMsgClose(msg)


def signature_ok(path, signer: str = SIGNER, check=authenticode_signer) -> bool:
    valid, name = check(path)
    return bool(valid) and name == signer


# ---------------------------------------------------------------- 받기
class _SameOriginRedirect(urllib.request.HTTPRedirectHandler):
    def __init__(self, base_url: str):
        b = urllib.parse.urlsplit(base_url)
        self.origin = (b.scheme, b.hostname, b.port)

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        u = urllib.parse.urlsplit(urllib.parse.urljoin(req.full_url, newurl))
        if (u.scheme, u.hostname, u.port) != self.origin:
            raise FetchError("redirect_refused")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _sha256_file(path: Path, cancel=None) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            if cancel is not None and cancel.is_set():
                raise FetchError("cancelled")
            b = f.read(1 << 20)
            if not b:
                return h.hexdigest()
            h.update(b)


def _retry(fn, retries: int = MOVE_RETRIES, wait: float = MOVE_RETRY_S, sleep=time.sleep):
    for i in range(retries):
        try:
            return fn()
        except PermissionError:
            if i == retries - 1:
                raise
            sleep(wait)


def _unlink(p: Path) -> None:
    try:
        p.unlink()
    except OSError:
        pass


class Fetcher:
    """한 번 받기(표의 한 줄). `run(cancel, progress)` 이 설치한 exe 경로를 돌려주거나 FetchError 를 낸다."""

    def __init__(self, root, release: Release, *, base_url: str = BASE_URL, timeout: float = READ_TIMEOUT_S, chunk: int = CHUNK,
                 disk_usage=shutil.disk_usage, verify_signature: bool = False, signature_check=signature_ok, opener=None,
                 sleep=time.sleep):
        self.root = Path(root)
        self.rel = release
        self.base_url = base_url
        self.timeout = timeout
        self.chunk = chunk
        self.disk_usage = disk_usage
        self.verify_signature = verify_signature
        self.signature_check = signature_check
        self.opener = opener or urllib.request.build_opener(_SameOriginRedirect(base_url))
        self.sleep = sleep

    @property
    def part(self) -> Path:
        return self.root / f"{self.rel.sha256}.part"

    def run(self, cancel: threading.Event | None = None, progress=None) -> Path:
        cancel = cancel or threading.Event()
        progress = progress or (lambda got, total: None)
        try:
            self.root.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            raise FetchError("disk_full" if e.errno == errno.ENOSPC else "install_failed")
        have = self.part.stat().st_size if self.part.exists() else 0
        if have > self.rel.size:
            _unlink(self.part)
            have = 0
        if self.disk_usage(self.root).free < self.rel.size * DISK_FACTOR - have:
            raise FetchError("disk_full")
        for _ in range(2):                 # 416(이어 받을 수 없음)이면 처음부터 한 번 더
            try:
                self._download(have, cancel, progress)
                break
            except _Restart:
                _unlink(self.part)
                have = 0
        else:
            raise FetchError("http_error")
        try:
            got = self.part.stat().st_size
        except OSError:
            raise FetchError("install_failed")
        if got != self.rel.size:
            _unlink(self.part)
            raise FetchError("size_mismatch")
        if _sha256_file(self.part, cancel) != self.rel.sha256:
            _unlink(self.part)
            raise FetchError("hash_mismatch")
        if self.verify_signature and not self.signature_check(self.part):
            _unlink(self.part)
            raise FetchError("signature_invalid")
        return self._install()

    def _download(self, have: int, cancel, progress) -> None:
        req = urllib.request.Request(url_for(self.rel, self.base_url), headers={"User-Agent": USER_AGENT, "Accept-Encoding": "identity"})
        if have:
            req.add_header("Range", f"bytes={have}-")
        try:
            resp = self.opener.open(req, timeout=self.timeout)
        except FetchError:
            raise
        except urllib.error.HTTPError as e:
            if e.code == 416 and have:
                raise _Restart()
            raise FetchError("http_error")
        except (urllib.error.URLError, OSError):
            raise FetchError("cancelled" if cancel.is_set() else "offline")
        with resp:
            status = resp.status
            if status == 206 and have:
                m = re.match(r"^bytes (\d+)-", resp.headers.get("Content-Range") or "")
                if not m or int(m.group(1)) != have:
                    raise _Restart()
                mode = "ab"
            elif status == 200:
                have, mode = 0, "wb"
            else:
                raise FetchError("http_error")
            got = have
            clen = resp.headers.get("Content-Length")
            want = have + int(clen) if clen and clen.isdigit() else None    # 서버가 알린 끝. 그보다 일찍 끊기면 연결 문제(이어 받기)
            progress(got, self.rel.size)
            try:
                with open(self.part, mode) as f:
                    while True:
                        if cancel.is_set():
                            raise FetchError("cancelled")
                        try:
                            b = resp.read1(self.chunk)
                        except Exception as e:      # 시간 초과·연결 끊김·IncompleteRead(OSError 가 아니다). 받은 부분은 남겨 이어 받는다
                            raise FetchError("cancelled" if cancel.is_set() else "offline") from e
                        if not b:
                            if want is not None and got < want:
                                raise FetchError("cancelled" if cancel.is_set() else "offline")
                            break
                        got += len(b)
                        if got > self.rel.size:
                            raise FetchError("size_mismatch")
                        f.write(b)
                        progress(got, self.rel.size)
            except FetchError as e:
                if e.code in ("cancelled", "size_mismatch"):
                    _unlink(self.part)
                raise
            except OSError as e:
                raise FetchError("disk_full" if e.errno == errno.ENOSPC else "install_failed")

    def _install(self) -> Path:
        """검증한 `.part` 를 `<sha>/<uuid>/claude.exe` 로 옮기고 CURRENT 를 바꾼다. CURRENT 를 바꾸기 전 실패는 CURRENT 를 건드리지 않는다."""
        uid = uuid.uuid4().hex
        dest = self.root / self.rel.sha256 / uid
        exe = dest / EXE_NAME
        try:
            dest.mkdir(parents=True, exist_ok=False)
            _retry(lambda: os.replace(self.part, exe), sleep=self.sleep)
            tmp = self.root / f"{CURRENT_FILE}.{uid}.tmp"
            tmp.write_bytes(f"{self.rel.sha256}/{uid}".encode("ascii"))
            try:
                _retry(lambda: os.replace(tmp, self.root / CURRENT_FILE), sleep=self.sleep)
            except OSError:
                _unlink(tmp)
                raise
        except OSError as e:
            shutil.rmtree(dest, ignore_errors=True)
            raise FetchError("disk_full" if e.errno == errno.ENOSPC else "install_failed")
        cleanup(self.root, keep=(self.rel.sha256, uid))
        return exe


class _Restart(Exception):
    pass


def cleanup(root, keep: tuple) -> None:
    """CURRENT 가 가리키지 않는 이전 설치 폴더와 다른 판의 `.part` 를 지운다(최선 노력: 잠긴 파일은 남긴다)."""
    root = Path(root)
    try:
        entries = list(root.iterdir())
    except OSError:
        return
    for p in entries:
        name = p.name
        if p.is_dir() and _SHA.match(name):
            if name != keep[0]:
                shutil.rmtree(p, ignore_errors=True)
                continue
            for sub in list(p.iterdir()):
                if sub.name != keep[1]:
                    shutil.rmtree(sub, ignore_errors=True)
        elif name.endswith(".part") and name != f"{keep[0]}.part":
            _unlink(p)
        elif name.startswith(f"{CURRENT_FILE}.") and name.endswith(".tmp"):
            _unlink(p)


# ---------------------------------------------------------------- 작업 관리(API 가 쓴다)
@dataclass
class Job:
    id: str
    version: str
    total: int
    state: str = "running"          # running | verifying | done | failed | cancelled
    received: int = 0
    reason: str | None = None
    cancel: threading.Event = None
    thread: threading.Thread = None

    def view(self) -> dict:
        out = {"id": self.id, "state": self.state, "version": self.version, "received": self.received, "total": self.total}
        if self.reason:
            out["reason"] = self.reason
            out["message"] = REASONS.get(self.reason, "받기에 실패했습니다.")
        return out


class FetchManager:
    """받기 작업 하나씩. `info()`·`start(version)`·`get(id)`·`cancel(id)`. `on_done()` 은 설치를 마친 뒤 한 번 부른다(상태 다시 확인)."""

    def __init__(self, root_fn, *, plat: str | None = None, fetcher_factory=None, on_done=None, installed_fn=None):
        self.root_fn = root_fn                          # () -> Path | None (환경으로 정하는 뿌리)
        self.plat = platform_key() if plat is None else plat
        self.fetcher_factory = fetcher_factory or (lambda root, rel: Fetcher(root, rel))
        self.on_done = on_done
        self.installed_fn = installed_fn                # () -> bool: 사용자 설치본이든 받은 것이든 질의에 쓸 claude.exe 가 이미 있는가
        self.lock = threading.Lock()
        self.job: Job | None = None

    def release(self) -> Release | None:
        return release_for(self.plat)

    def info(self) -> dict:
        rel = self.release()
        root = self.root_fn()
        cur = current_release(root)
        with self.lock:
            job = self.job.view() if self.job is not None else None
        return {"supported": rel is not None and root is not None,
                "version": rel.version if rel else None, "platform": self.plat, "size": rel.size if rel else None,
                "fetched": cur.version if cur else None, "job": job}

    def start(self, version: str) -> dict:
        rel, root = self.release(), self.root_fn()
        if rel is None or root is None:
            raise FetchError("unsupported_platform" if rel is None else "no_root")
        if version != rel.version:
            raise ValueError("version_mismatch")
        with self.lock:
            if self.job is not None and self.job.state in ("running", "verifying"):
                raise RuntimeError("install_in_progress")
            if self.installed_fn is not None and self.installed_fn():
                raise LookupError("already_installed")
            job = Job(uuid.uuid4().hex[:16], rel.version, rel.size, cancel=threading.Event())
            self.job = job
        fetcher = self.fetcher_factory(root, rel)

        def progress(got, total):
            job.received = got
            if got >= total:
                job.state = "verifying" if job.state == "running" else job.state

        def run():
            try:
                fetcher.run(job.cancel, progress)
            except FetchError as e:
                job.state, job.reason = ("cancelled" if e.code == "cancelled" else "failed"), e.code
                return
            except Exception:
                job.state, job.reason = "failed", "install_failed"
                return
            if self.on_done is not None:       # 상태를 다시 확인한 뒤에 done 으로 바꾼다(화면이 done 을 보고 다시 읽을 때 행이 이미 바뀌어 있게)
                try:
                    self.on_done()
                except Exception:
                    pass
            job.state = "done"

        job.thread = threading.Thread(target=run, name="claude-fetch", daemon=True)
        job.thread.start()
        return job.view()

    def get(self, job_id: str) -> dict | None:
        with self.lock:
            return self.job.view() if self.job is not None and self.job.id == job_id else None

    def cancel(self, job_id: str) -> dict | None:
        with self.lock:
            job = self.job if self.job is not None and self.job.id == job_id else None
        if job is None:
            return None
        if job.state in ("running", "verifying"):
            job.cancel.set()
        return job.view()
