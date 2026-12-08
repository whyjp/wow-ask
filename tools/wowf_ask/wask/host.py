"""실행 중인 OS(호스트)에 묶인 동작(docs/36c 6.1). 이 모듈이 맡는 동작은 OS 로 갈라지는 판단을 여기 한 곳에서만 한다.

호스트는 셋이다: `windows`(`sys.platform == "win32"`), `darwin`(macOS), `other`(그 밖. 앱 창과 사용자 데이터 폴더가 없다).
호출하는 쪽은 `host_for()` 로 이 프로세스의 호스트를 얻어 묻는다. 시험은 `host_for("darwin")` 처럼 OS 를 골라 그 호스트의 동작을 본다.

맡는 동작: 사용자 데이터 폴더와 빈 작업 폴더의 뿌리, 앱 창을 지원하는가, WebView2 가 필요한가, 창 모드 브라우저 찾기와 명령,
오류 메시지 상자, 창 없는 자식 프로세스의 생성 인자, 게임 실행 확인, 폴더 열기.

표준 라이브러리만 쓰고 다른 우리 모듈을 import 하지 않는다(`wask_paths` 가 가장 먼저 불러도 순환이 없다).
`ctypes`·`subprocess` 는 함수 안에서만 불러온다(서비스 실행 경로가 이 모듈을 import 해도 네이티브 호출을 하지 않는다).
"""
from __future__ import annotations

import os
import posixpath
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

WINDOWS, DARWIN, OTHER = "windows", "darwin", "other"
_BY_PLATFORM = {"win32": WINDOWS, "darwin": DARWIN}

GAME_PROBE_TIMEOUT = 15                    # 초. 게임 실행 확인(tasklist, ps)의 제한 시간
# macOS 에서 게임으로 보는 프로세스의 실행 파일 이름(경로의 마지막 구간과 정확히 같아야 한다).
# [미검증] WoW Forever 의 macOS 클라이언트를 확인하지 못했다: `Wow` 는 짐작, `World of Warcraft` 는 블리자드 macOS 앱 묶음의 실행 파일 이름,
# `Wow.exe` 는 Windows 클라이언트를 Wine 계열로 돌릴 때의 이름이다.
MAC_GAME_PROCESSES = frozenset({"Wow", "Wow.exe", "World of Warcraft"})
# macOS 의 창 모드(`--app`) 브라우저 후보: Chromium 계열 앱 묶음 안의 실행 파일. 이 순서로, 각각 `/Applications` 다음 `~/Applications` 를 본다.
MAC_APP_BROWSERS = (
    "Google Chrome.app/Contents/MacOS/Google Chrome",
    "Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "Chromium.app/Contents/MacOS/Chromium",
)
CREATE_NEW_PROCESS_GROUP = 0x00000200      # Windows 프로세스 생성 플래그. 다른 OS 에서는 새 세션으로 옮긴다(`Host.popen_kwargs`)
_MB_ICONERROR = 0x10


@dataclass(frozen=True)
class Host:
    id: str                                # "windows" | "darwin" | "other"
    platform: str                          # 이 호스트에 해당하는 sys.platform 값

    # ---------------------------------------------------------------- 경로
    def user_data_base(self, environ=None) -> Path:
        """사용자 데이터 폴더들이 놓이는 뿌리(앱 폴더 이름은 `wask_paths.user_data_root` 가 붙인다).
        Windows: `%LOCALAPPDATA%`(없으면 `~/AppData/Local`). macOS: `$HOME/Library/Application Support`(HOME 이 없으면 `Path.home()` 기준).
        그 밖의 OS 는 정하지 않았다(NotImplementedError)."""
        env = os.environ if environ is None else environ
        if self.id == WINDOWS:
            base = env.get("LOCALAPPDATA")
            return Path(base) if base else Path.home() / "AppData" / "Local"
        if self.id == DARWIN:
            home = env.get("HOME")
            return (Path(home) if home else Path.home()) / "Library" / "Application Support"
        raise NotImplementedError(f"사용자 데이터 폴더가 이 OS({self.platform})에는 아직 없습니다(Windows 와 macOS 만 구현)")

    def sandbox_base(self, environ=None) -> Path:
        """빈 작업 폴더(claude CLI 의 작업 폴더)들이 놓이는 뿌리. 저장소 밖이어야 한다(claude 는 상위 폴더의 CLAUDE.md 도 읽는다).
        macOS: `$TMPDIR`(사용자별 임시 폴더), 없으면 `/tmp`. 그 밖: `%LOCALAPPDATA%`, 없으면 `%TEMP%`, 그것도 없으면 `.`."""
        env = os.environ if environ is None else environ
        if self.id == DARWIN:
            return Path(env.get("TMPDIR") or "/tmp")
        return Path(env.get("LOCALAPPDATA") or env.get("TEMP") or ".")

    # ---------------------------------------------------------------- 앱 창
    def gui_supported(self) -> bool:
        """앱 셸(창, 트레이)을 지원하는 OS 인가."""
        return self.id in (WINDOWS, DARWIN)

    def needs_webview2(self) -> bool:
        """pywebview 창이 WebView2 런타임을 쓰는가(Windows). macOS 의 pywebview 는 시스템의 WKWebView 를 써서 확인할 것이 없다."""
        return self.id == WINDOWS

    def find_app_browser(self, msedge: Callable[[], "str | None"], *, exists: Callable = os.path.isfile, home=None) -> "str | None":
        """창 모드 브라우저의 실행 파일(없으면 None). Windows 는 `msedge()`(호출한 쪽이 레지스트리로 찾는 함수를 준다, `webview2.find_msedge`),
        macOS 는 `find_mac_browser`, 그 밖은 None."""
        if self.id == WINDOWS:
            return msedge()
        if self.id == DARWIN:
            return find_mac_browser(exists=exists, home=home)
        return None

    def app_browser_argv(self, exe, url: str, profile) -> list:
        """창 모드 브라우저 명령(인자 배열, 셸을 거치지 않는다). 전용 프로필이라 사용자의 브라우저와 섞이지 않는다.
        Windows(msedge)는 기본 브라우저 확인도 끈다."""
        argv = [str(exe), f"--app={url}", f"--user-data-dir={profile}", "--no-first-run"]
        return argv + ["--no-default-browser-check"] if self.id == WINDOWS else argv

    def error_box(self, title: str, text: str) -> None:
        """오류 메시지 상자(창 없는 실행의 실패 알림). Windows 는 `MessageBoxW`. 다른 OS 는 상자 없이 돌아간다(알림은 로그에만 남는다)."""
        if self.id != WINDOWS:
            return
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, title, _MB_ICONERROR)

    # ---------------------------------------------------------------- 프로세스
    def popen_kwargs(self, creationflags: int = 0) -> dict:
        """창 없는 자식 프로세스의 `Popen` 인자. Windows 는 `creationflags` 그대로다. 다른 OS 의 `Popen` 은 `creationflags` 를 받지 않으므로(ValueError)
        넣지 않고, 새 프로세스 그룹(`CREATE_NEW_PROCESS_GROUP`)은 새 세션(`start_new_session`)으로 옮긴다: 이 프로세스의 Ctrl+C·터미널 종료가 자식에게 가지 않는다."""
        if self.id == WINDOWS:
            return {"creationflags": creationflags}
        return {"start_new_session": True} if creationflags & CREATE_NEW_PROCESS_GROUP else {}

    def game_running(self, run=None) -> bool:
        """게임 클라이언트가 실행 중이면 True. Windows 는 `tasklist`, macOS 는 `ps`. 그 밖의 OS 는 확인할 클라이언트가 없어 False.
        확인하지 못하면 OSError 를 올린다: 명령 없음, 종료 코드가 0 이 아님, 시간 초과(`GAME_PROBE_TIMEOUT`), 출력이 비어 있음.
        호출하는 쪽은 이를 "확인하지 못함"으로 멈춘다. `run` 은 시험이 프로세스 확인을 대신 주입하는 자리다(`subprocess.run` 과 같은 모양)."""
        if self.id == WINDOWS:
            return windows_game_in(_probe(["tasklist", "/FI", "IMAGENAME eq Wow.exe", "/NH"], run))
        if self.id == DARWIN:
            return mac_game_in(_probe(["ps", "-ax", "-o", "comm="], run))
        return False

    def open_folder(self, path, run=None) -> None:
        """폴더를 OS 의 파일 관리자로 연다. Windows 는 탐색기(`os.startfile`), macOS 는 Finder(`open`). 열지 못하면 OSError."""
        if self.id == WINDOWS:
            os.startfile(str(path))      # noqa: S606  (Windows 탐색기)
            return
        if self.id == DARWIN:
            import subprocess
            r = (run or subprocess.run)(["open", str(path)], capture_output=True)
            if r.returncode != 0:
                raise OSError(f"open 종료 코드 {r.returncode}")
            return
        raise OSError(f"이 OS({self.platform})에서는 폴더를 열 수 없습니다")


def host_for(platform: "str | None" = None) -> Host:
    """`platform`(sys.platform 값)의 호스트. None 이면 이 프로세스가 도는 OS. 시험은 "darwin" 이나 "win32" 를 준다."""
    plat = sys.platform if platform is None else platform
    return Host(_BY_PLATFORM.get(plat, OTHER), plat)


# ---------------------------------------------------------------- 창 모드 브라우저(macOS)
def find_mac_browser(*, exists: Callable = os.path.isfile, home=None) -> "str | None":
    """macOS 의 Chromium 계열 브라우저 실행 파일(`MAC_APP_BROWSERS` 순서, 각각 `/Applications` 다음 `<home>/Applications`). 없으면 None.
    `exists`·`home` 은 시험이 주입하는 자리다(기본은 실제 파일 확인과 `Path.home()`)."""
    roots = ("/Applications", posixpath.join(str(home if home is not None else Path.home()), "Applications"))
    for rel in MAC_APP_BROWSERS:
        for root in roots:
            cand = posixpath.join(root, rel)
            if exists(cand):
                return cand
    return None


# ---------------------------------------------------------------- 게임 실행 확인
def _probe(argv: list, run=None) -> bytes:
    """프로세스 목록 명령을 실행하고 표준 출력(바이트)을 돌려준다. 확인하지 못하면 OSError(명령 없음, 종료 코드, 시간 초과, 빈 출력)."""
    import subprocess
    run = run or subprocess.run
    try:
        r = run(argv, capture_output=True, timeout=GAME_PROBE_TIMEOUT)
    except subprocess.TimeoutExpired as ex:
        raise OSError(f"{argv[0]} 가 {GAME_PROBE_TIMEOUT}초 안에 끝나지 않았습니다") from ex
    if getattr(r, "returncode", 0) != 0:
        raise OSError(f"{argv[0]} 종료 코드 {r.returncode}")
    if not (r.stdout or b"").strip():
        raise OSError(f"{argv[0]} 출력이 비어 있습니다")
    return r.stdout


def windows_game_in(tasklist_stdout: bytes) -> bool:
    """`tasklist /NH` 출력에 `Wow.exe` 줄이 있는가. 출력은 콘솔 코드 페이지(한국어 Windows 는 cp949)라 바이트로 보고
    줄 머리의 이미지 이름(ASCII)만 찾는다. 해석하지 못하는 글자는 보지 않는다(결과가 없어도 tasklist 는 안내 줄을 낸다)."""
    return re.search(rb"(?im)^wow\.exe\s", tasklist_stdout or b"") is not None


def mac_game_in(ps_stdout: bytes) -> bool:
    """`ps -ax -o comm=` 출력(한 줄에 실행 파일 하나, 경로일 수 있고 공백이 들어 있을 수 있다)에서 마지막 경로 구간이
    `MAC_GAME_PROCESSES` 의 이름과 정확히 같은 줄이 있는가."""
    for line in (ps_stdout or b"").decode("utf-8", "replace").splitlines():
        if line.strip().rsplit("/", 1)[-1] in MAC_GAME_PROCESSES:
            return True
    return False
