"""터미널 열기(docs/36e 4.1): wt.exe 가 있으면 새 창, 없으면 cmd.exe /c start. 명령은 매니페스트 상수뿐. 열 수 없으면 ConnectError(501, "terminal_unavailable", command=…).

- `open_terminal(argv, display=…)`: argv 는 `찾은 실행 파일 + 상수 인자`(예: `("C:\\...\\codex.exe", "logout")`, 대화형을 여는 `agy` 는 인자 없이 `("C:\\...\\agy.exe",)`)다. 사용자 입력이 들어가지 않는다.
  실행 파일 경로는 locator 가 낸 값(사용자 설정일 수 있다)이므로 cmd·wt 의 특수 문자(`& | < > ^ % ! " ; ,` 등)가 있으면 열지 않는다.
- 창은 `cmd /k` 로 남겨 로그인 결과를 볼 수 있게 한다(A-32). 자식 환경에서는 인증 변수를 뺀다(child_env).
  Job Object 밖에서 띄운다(`CREATE_BREAKAWAY_FROM_JOB`). 서비스를 가둔 job 이 breakaway 를 허용하지 않아 실패하면 그 플래그 없이 한 번 더 시도한다.
- `wt.exe` 는 실행 중인 Windows Terminal 이 있으면 새 탭을 그 프로세스에서 연다. 그 탭의 환경이 우리가 준 환경인지는 확인하지 못했다 `[미검증]`.
  `cmd /c start` 는 새 콘솔 창을 연다. 실제 창이 열리는 동작은 시험하지 않았다(시험은 열기 함수를 가짜로 바꾼다) `[미검증]`.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from typing import Sequence

from wask.connect import child_env, cli_locate
from wask.connect.errors import ConnectError
from wask.connect.jobobj import CREATE_BREAKAWAY_FROM_JOB, CREATE_NO_WINDOW


def _safe_path_char(ch: str) -> bool:
    return ch.isalnum() or ch in " _.-:\\/()"


def safe_exe_path(path: str) -> bool:
    """cmd·wt 가 특수 문자로 해석하지 않을 경로인가(한글 등 문자·숫자와 공백, `_ . - : \\ / ( )` 만)."""
    return isinstance(path, str) and 0 < len(path) <= 260 and all(_safe_path_char(c) for c in path) and "\n" not in path


def _safe_arg(arg: str) -> bool:
    return isinstance(arg, str) and 0 < len(arg) <= 32 and all(c.isalnum() or c in "-_" for c in arg)


def _quoted(argv: Sequence[str]) -> str:
    exe, *args = argv
    return " ".join([f'"{exe}"', *args])


def inner_cmdline(argv: Sequence[str], keep: bool = True) -> str:
    """`cmd.exe /d /k ""<exe>" arg…"` 형태의 한 줄(CreateProcess 에 문자열로 그대로 준다). keep=False 는 `/c`(시험이 창 없이 같은 인용을 확인한다).
    바깥 따옴표 한 쌍은 cmd 가 벗기고 안쪽 `"<exe>" arg…` 가 실행된다(공백 있는 경로 대응)."""
    return f'cmd.exe /d /{"k" if keep else "c"} "{_quoted(argv)}"'


def build_launch(argv: Sequence[str], *, wt: str | None) -> list | str:
    """창을 여는 프로세스의 명령. wt 가 있고 경로에 공백이 없으면 인자 목록, 아니면 `cmd /c start` 문자열."""
    exe, *args = argv
    if wt and " " not in exe:
        return [wt, "cmd.exe", "/d", "/k", exe, *args]
    return f'cmd.exe /d /c start "" {inner_cmdline(argv)}'


def open_terminal(argv: Sequence[str], display: str | None = None, *, environ=None, which=shutil.which,
                  popen=subprocess.Popen) -> str:
    """새 터미널 창에서 argv 를 실행한다. 돌려주는 값은 화면에 보일 명령(display, 없으면 실행 파일 이름 + 인자)이다.
    열 수 없으면 ConnectError(501, "terminal_unavailable", command=display)."""
    argv = tuple(argv)
    shown = display or " ".join([os.path.basename(argv[0]) if argv else "", *argv[1:]]).strip()
    if os.name != "nt" or not argv or not safe_exe_path(argv[0]) or not all(_safe_arg(a) for a in argv[1:]):
        raise ConnectError(501, "terminal_unavailable", command=shown)
    env = child_env.build(os.environ if environ is None else environ, cli=cli_locate.vendor_of(argv[0])).env    # claude 면 고정 값(자동 갱신 끔)
    wt = which("wt.exe") or which("wt")
    cmd = build_launch(argv, wt=wt)
    base = CREATE_NO_WINDOW if isinstance(cmd, str) else 0
    for flags in (base | CREATE_BREAKAWAY_FROM_JOB, base):
        try:
            popen(cmd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                  creationflags=flags, close_fds=True)
            return shown
        except OSError:
            continue
    raise ConnectError(501, "terminal_unavailable", command=shown)
