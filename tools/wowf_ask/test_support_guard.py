"""시험 안전장치: 시험 중에 실제 벤더 CLI(claude, codex, agy, gemini)가 실행되지 않게 한다.

`subprocess.Popen`(JobPopen 같은 하위 클래스 포함), `os.system`, `os.startfile` 을 감싸서 실행 파일 이름이 벤더 CLI 이면
`VendorCliBlocked` 를 던진다(BaseException 이라 `except Exception` 으로 삼켜지지 않는다). 시도는 `VIOLATIONS` 에도 남아
test_zz_vendor_cli_attempts 가 전체 실행 끝에 확인한다. 가짜 CLI 는 `sys.executable` + 가짜 스크립트 경로로만 실행한다(이름이 벤더가 아니다).
시험 모듈이 `import test_support_guard as testguard; testguard.install()` 로 켠다(파일 이름이 test_ 로 시작하는 것은 코드 폴더 최상위에 시험이 아닌 파일을 두지 않는 규칙 때문이다). 전체 실행에서는 test_00_vendor_cli_guard 가 가장 먼저 불러 켠다.
"""
from __future__ import annotations
import os as _os_agy
_os_agy.environ.setdefault("WASK_ENABLE_AGY", "1")   # agy 경로는 기본 꺼짐(routes.OPT_IN). 시험은 켠 상태에서 돈다

import os
import re
import subprocess

VENDOR_NAMES = frozenset({"claude", "codex", "agy", "gemini"})
LAUNCHERS = frozenset({"cmd", "wt", "powershell", "pwsh", "start", "bash", "sh", "env", "wsl"})   # 다른 프로그램을 인자로 실행하는 것들
INTERPRETERS = frozenset({"node", "nodejs", "npx", "bun", "deno"})       # 스크립트 경로로 CLI 를 실행하는 런타임
_EXTS = (".exe", ".cmd", ".bat", ".com", ".ps1")

VIOLATIONS: list = []


class VendorCliBlocked(BaseException):
    """시험이 실제 벤더 CLI 를 실행하려 했다."""


def _stem(token: str) -> str:
    base = re.split(r"[\\/]", token.strip().strip('"').strip("'"))[-1].lower()
    for ext in _EXTS:
        if base.endswith(ext):
            base = base[: -len(ext)]
            break
    return re.sub(r"~\d+$", "", base)        # 8.3 짧은 이름(claude~1)


def _tokens(args) -> list:
    if isinstance(args, (str, bytes, os.PathLike)):
        text = os.fsdecode(args)
        return [t.strip('"') for t in re.findall(r'"[^"]*"|\S+', text)]
    try:
        return [os.fsdecode(a) for a in args]
    except TypeError:
        return []


def is_vendor_cli(args) -> str | None:
    """실행 명령(목록 또는 한 줄)이 벤더 CLI 를 실행하면 그 이름, 아니면 None. 첫 토큰의 파일 이름이 기준이고,
    첫 토큰이 cmd·wt 같은 실행 도우미이면 뒤쪽 토큰도 본다(인자 안의 낱말이 아니라 파일 이름이 벤더일 때만 걸린다)."""
    toks = _tokens(args)
    if not toks:
        return None
    first = _stem(toks[0])
    if first in VENDOR_NAMES:
        return first
    if first in LAUNCHERS:
        for t in toks[1:]:
            if _stem(t) in VENDOR_NAMES:
                return _stem(t)
            for piece in re.findall(r'"[^"]*"|\S+', t):          # powershell -c "claude -p x" 처럼 한 토큰 안의 명령
                if _stem(piece.strip('"')) in VENDOR_NAMES:
                    return _stem(piece.strip('"'))
    elif first in INTERPRETERS:
        for t in toks[1:]:
            for seg in re.split(r"[\\/]", t.strip('"')):
                low = re.sub(r"~\d+$", "", seg.lower())
                for name in VENDOR_NAMES:
                    if low.startswith(name):
                        return name
    return None


def _refuse(hit: str, how: str):
    VIOLATIONS.append((how, hit))
    raise VendorCliBlocked(f"시험이 실제 벤더 CLI({hit})를 {how} 로 실행하려 했다. 가짜 CLI(testdata/fake_cli, sys.executable + 스크립트)만 쓴다")


_installed = False


def install() -> None:
    """한 번만 감싼다(여러 시험 모듈이 불러도 같다)."""
    global _installed
    if _installed:
        return
    _installed = True
    orig_init = subprocess.Popen.__init__

    def guarded_init(self, *a, **k):
        args = a[0] if a else k.get("args")
        hit = is_vendor_cli(args)
        if not hit and k.get("executable"):           # executable= 은 args[0] 과 달리 실제로 실행되는 파일을 정한다
            hit = is_vendor_cli([os.fsdecode(k["executable"])])
        if hit:
            _refuse(hit, "Popen")
        return orig_init(self, *a, **k)

    subprocess.Popen.__init__ = guarded_init
    orig_system = os.system

    def guarded_system(command):
        hit = is_vendor_cli(command)
        if hit:
            _refuse(hit, "os.system")
        return orig_system(command)

    os.system = guarded_system
    if hasattr(os, "startfile"):
        orig_start = os.startfile

        def guarded_startfile(path, *a, **k):
            hit = is_vendor_cli(str(path))
            if hit:
                _refuse(hit, "os.startfile")
            return orig_start(path, *a, **k)

        os.startfile = guarded_startfile
