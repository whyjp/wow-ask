"""WebView2 런타임 확인과 `msedge` 위치 찾기(docs/36c 10절 "WebView2", "폴백"). 표준 라이브러리만(`winreg` 는 함수 안에서 불러온다).

`pywebview` 는 WebView2 가 없으면 조용히 MSHTML(IE 엔진)로 내려가고 대시보드는 그 엔진에서 동작하지 않는다 `[인용 PK 4.2]`.
그래서 창을 만들기 **전에** 레지스트리로 확인하고, 없으면 `app` 이 폴백(`msedge --app`, 기본 브라우저)으로 간다.
확인 규칙은 `pywebview` 6.2.1 의 선택 규칙(`webview/platforms/winforms._is_chromium`)과 같다: .NET Framework 4.6.2 이상(Release 394802)이고
WebView2 런타임(안정, 베타, 개발, 카나리 채널 중 하나)의 버전(`pv`)이 86.0.622.0 이상이다. 두 규칙이 어긋나면
`pywebview` 가 MSHTML 로 내려갈 수 있어 맞춰 둔다.

레지스트리 읽기는 `reg(hive, 경로, 값 이름)` 함수 하나로 가둔다(시험은 사전으로 만든 가짜를 준다).
"""
from __future__ import annotations

import os
import shutil
from typing import Callable

HKLM, HKCU = "HKLM", "HKCU"

# 채널별 EdgeUpdate 클라이언트 GUID. 안정판(Evergreen 런타임)이 보통이다.
CLIENT_GUIDS = (
    "{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}",   # WebView2 Runtime
    "{2CD8A007-E189-409D-A2C8-9AF4EF3C72AA}",   # Beta
    "{0D50BFEC-CD6A-4F9A-964C-C7416E3ACB10}",   # Developer
    "{65C35B14-6C1D-4122-AC46-7148CC9D6497}",   # Canary
)
MIN_VERSION = (86, 0, 622, 0)
MIN_DOTNET_RELEASE = 394802                      # .NET Framework 4.6.2
DOTNET_KEY = r"SOFTWARE\Microsoft\NET Framework Setup\NDP\v4\Full"
INSTALL_URL = "https://developer.microsoft.com/microsoft-edge/webview2/"   # 설치 프로그램(Evergreen) 안내 페이지. 우리가 대신 설치하지 않는다

Reg = Callable[[str, str, "str | None"], "object | None"]


def read_registry(hive: str, key: str, name: "str | None" = None):
    """레지스트리 값 하나(없으면 None). `name` 이 None 이면 기본값. Windows 가 아니면 항상 None."""
    try:
        import winreg
    except ImportError:
        return None
    root = {HKLM: winreg.HKEY_LOCAL_MACHINE, HKCU: winreg.HKEY_CURRENT_USER}[hive]
    try:
        with winreg.OpenKey(root, key) as k:
            return winreg.QueryValueEx(k, name or "")[0]
    except OSError:
        return None


def parse_version(text) -> "tuple | None":
    """`158.0.4370.61` → (158, 0, 4370, 61). 숫자가 아닌 조각이 있으면 None."""
    try:
        return tuple(int(x) for x in str(text).strip().split("."))
    except ValueError:
        return None


def runtime_version(reg: Reg = read_registry) -> "str | None":
    """설치된 WebView2 런타임의 버전 문자열(`pv`). 없거나 `0.0.0.0` 이면 None. HKLM(WOW6432Node, 64비트 뷰)과 HKCU 를 차례로 본다."""
    for guid in CLIENT_GUIDS:
        for hive, key in ((HKLM, rf"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{guid}"),
                          (HKLM, rf"SOFTWARE\Microsoft\EdgeUpdate\Clients\{guid}"),
                          (HKCU, rf"Software\Microsoft\EdgeUpdate\Clients\{guid}")):
            pv = reg(hive, key, "pv")
            v = parse_version(pv) if pv else None
            if v and v >= MIN_VERSION:
                return str(pv)
    return None


def dotnet_ok(reg: Reg = read_registry) -> bool:
    rel = reg(HKLM, DOTNET_KEY, "Release")
    return isinstance(rel, int) and rel >= MIN_DOTNET_RELEASE


def unavailable_reason(reg: Reg = read_registry) -> "str | None":
    """pywebview 의 WebView2 창을 쓸 수 없는 이유(쓸 수 있으면 None)."""
    if not dotnet_ok(reg):
        return ".NET Framework 4.6.2 이상이 없습니다"
    if runtime_version(reg) is None:
        return f"WebView2 런타임이 없습니다(설치 안내: {INSTALL_URL})"
    return None


def find_msedge(reg: Reg = read_registry, which: Callable = shutil.which, exists: Callable = os.path.isfile,
                environ=None) -> "str | None":
    """`msedge.exe` 위치. `App Paths` 레지스트리(HKLM → HKCU) → PATH → 고정 설치 경로(`Program Files (x86)`, `Program Files`) 순.
    `msedge.exe` 는 PATH 에 없는 경우가 많다 `[관찰 P4-0]`."""
    for hive in (HKLM, HKCU):
        p = reg(hive, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe", None)
        if p and exists(str(p)):
            return str(p)
    w = which("msedge")
    if w:
        return w
    env = os.environ if environ is None else environ
    for var in ("ProgramFiles(x86)", "ProgramFiles"):
        base = env.get(var)
        if base:
            cand = os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe")
            if exists(cand):
                return cand
    return None
