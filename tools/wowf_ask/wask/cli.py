"""`wask` 명령의 진입점(`pyproject.toml` 의 `[project.scripts]`, `python -m wask`). docs/36c 7절.

    wask --version
    wask doctor   [--resource-dir R] [--data-dir D] [--variant V] [--game-root G] [--port P] [--json]   읽기 전용 점검
    wask install  [--resource-dir R] [--data-dir D] [--variant V] [--game-root G] [--yes] [--dry-run] [--no-shortcuts] [--no-start]   데이터 해제, 슬롯 만들기, 게임 AddOns 연결 257개, 바로가기, 서비스 한 번 시작
    wask uninstall [--resource-dir R] [--data-dir D] [--variant V] [--game-root G] [--yes] [--dry-run] 이 도구가 만든 AddOns 연결과 바로가기만 제거
    wask serve    [서비스 옵션 …]                                                         서비스 실행(옵션은 `wask serve --help`)
    wask app      [--resource-dir R] [--data-dir D] [--variant V] [--backend B] [--no-window] [-- 서비스 옵션 …]   서비스를 확인·시작하고 대시보드를 창으로 연다(`waskw` 와 같다)

서비스는 변형이 둘이다(docs/36c 14.6): 정식 `WowAskService`(애드온 WowAsk)와 dev `WowAskService-dev`(애드온 WowAsk-dev). 설치 환경 배치의 기본은 정식,
개발 체크아웃 배치의 기본은 dev 이고 `--variant prod|dev` 또는 환경 변수 WASK_VARIANT 로 고른다. 둘은 슬롯·쓰기 위치·락이 달라 함께 뜰 수 있다(대시보드 포트는 변형과 무관하게 18000 부터 비어 있는 첫 포트다).

배치: wheel 로 설치한 환경은 읽기 자원(`wask/resources`)이 있어 설치 환경 배치이고, 개발 체크아웃(`tools/wowf_ask` 를 모듈 경로에 두고
`python -X utf8 -m wask …`)은 개발 배치다(wask_paths). `serve` 는 설치 환경에서 데이터를 먼저 풀고 `--resource-dir` 를 붙여 서비스를 부른다.
`install` 은 설치 환경의 정식 변형에서 게임 AddOns 에 연결(Windows junction, 그 밖은 심볼릭 링크) 257개(`WowAsk` 1개, 슬롯 256개)를 만들고 `uninstall` 이 그 연결만 지운다(`wask.addon_link`).
창 시작 파일(`waskw.exe`, macOS `waskw`)이 있으면 바탕화면과 시작 메뉴(macOS 는 바탕화면의 `와스크.command`)에 바로가기 `와스크`도 만들고(물어본다. `--no-shortcuts` 로 건너뜀)
`uninstall` 이 기록에 있는 것만 지운다(`wask.shortcuts`, 36c 8절).
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import sys
from pathlib import Path

from wask import __version__
import wask.wask_paths as wask_paths

COMMANDS = ("doctor", "install", "uninstall", "serve", "app")
OK, WARN, FAIL = "ok", "warn", "fail"
MARK = {OK: "[ok]", WARN: "[--]", FAIL: "[!!]"}


def _utf8_stdio() -> None:
    """표준 출력·오류를 UTF-8(못 쓰는 글자는 바꿔 쓰기)로 둔다. `wask.exe` 는 `-X utf8` 없이 뜨므로 파이프·파일로 보낼 때
    시스템 코드 페이지(cp949)로 쓰다 한국어 밖 글자에서 멈추는 것을 막는다. 콘솔에 쓸 때는 원래 UTF-8 이다."""
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="wask", description="와스크(Wask, Wow Ask): WoW Forever 인게임 질문 도우미. 서비스 이름은 WowAskService(정식), WowAskService-dev(dev)")
    p.add_argument("--version", action="version", version=f"wask {__version__}")
    sub = p.add_subparsers(dest="cmd", metavar="{doctor,install,uninstall,serve,app}")
    d = sub.add_parser("doctor", help="읽기 전용 점검(버전, 데이터, 스키마, 슬롯, 애드온 연결, 포트, Claude CLI)")
    _layout_options(d)
    d.add_argument("--game-root", default=None, help="게임 클라이언트 루트(기본: 환경 변수 WOWF_GAME_ROOT, 그다음 기본 경로)")
    d.add_argument("--port", type=int, default=None,
                   help="이 포트가 비어 있는지 점검한다(기본: 떠 있는 서비스의 포트를 service.json 에서 읽는다. 포트는 18000 부터 비어 있는 첫 포트(18000번대가 모두 점유되면 19000번대)라 실행마다 바뀐다)")
    d.add_argument("--json", action="store_true", help="결과를 JSON 으로")
    install_help = ("데이터를 사용자 데이터 폴더에 풀고 슬롯 256개를 만든 뒤 게임 AddOns 에 연결 257개를 만든다(다른 것이 있으면 덮어쓰지 않고 멈춘다. "
                    "링크가 아닌 WowAsk 폴더에 WowAsk.toc 가 있으면 CurseForge 로 설치된 것으로 보고 그대로 두고 슬롯만 연결한다). "
                    "창 시작 파일(waskw.exe, macOS 는 waskw)이 있으면 바탕화면과 시작 메뉴(macOS 는 바탕화면의 와스크.command)에 바로가기 `와스크` 도 만들고 "
                    "아이콘을 사용자 데이터 폴더에 복사한다(묻는다. 같은 이름의 남의 바로가기는 덮어쓰지 않는다)")
    i = sub.add_parser("install", help=install_help, description=install_help)
    _layout_options(i)
    _game_options(i)
    i.add_argument("--dry-run", action="store_true", help="할 일만 보이고 게임 폴더, 데이터 폴더, 바탕화면, 시작 메뉴에 아무것도 쓰지 않는다")
    i.add_argument("--no-shortcuts", action="store_true", help="바탕화면과 시작 메뉴 바로가기를 만들지 않는다(묻지도 않는다)")
    i.add_argument("--no-start", action="store_true", help="설치를 마친 뒤 서비스를 자동으로 시작하지 않는다(기본은 정식 변형에서 한 번 시작하고 이미 떠 있으면 건너뛴다)")
    uninstall_help = ("`wask install` 이 만든 게임 AddOns 의 연결과 바탕화면·시작 메뉴 바로가기와 아이콘만 제거한다"
                      "(연결 기록에 있는 것만. 실제 폴더, 남의 연결과 바로가기, 데이터와 슬롯은 지우지 않는다)")
    u = sub.add_parser("uninstall", help=uninstall_help, description=uninstall_help)
    _layout_options(u)
    _game_options(u, uninstall=True)
    u.add_argument("--dry-run", action="store_true", help="할 일만 보이고 아무것도 지우지 않는다(바로가기도 지우지 않는다)")
    sub.add_parser("serve", add_help=False, help="서비스(WowAskService, dev 변형은 WowAskService-dev) 실행(옵션은 `wask serve --help`)")
    ap = sub.add_parser("app", help="서비스가 떠 있는지 확인하고(없으면 창 없는 프로세스로 시작) 대시보드를 앱 창으로 연다. 창은 하나만 열린다. `waskw` 는 콘솔 창 없는 같은 동작")
    _layout_options(ap)
    ap.add_argument("--backend", choices=("auto", "webview", "edge", "browser"), default="auto",
                    help="창 방식(기본 auto: pywebview 창 → msedge --app 창 → 기본 브라우저 탭 순으로 되는 첫 번째)")
    ap.add_argument("--no-window", action="store_true", help="창을 열지 않고 서비스만 확인·시작해 대시보드 주소를 출력한다(진단용)")
    ap.add_argument("--wait", type=_finite_seconds, default=None, metavar="초", help="서비스가 준비될 때까지 기다리는 시간(0 보다 큰 유한한 초, 기본 60)")
    ap.add_argument("--window-only", action="store_true",
                    help="트레이 없이 이 프로세스에서 창만 연다(트레이가 띄우는 창 프로세스. 기본 동작은 트레이 아이콘과 서비스를 시작하고 창을 별도 프로세스로 연다)")
    ap.add_argument("--open-path", default="", metavar="경로", help="창이 열 대시보드 경로(예: /?view=providers). 이미 열린 창이 있으면 앞으로만 가져온다")
    ap.add_argument("service_args", nargs=argparse.REMAINDER, metavar="-- 서비스 옵션",
                    help="`--` 뒤의 인자는 시작할 `wask serve` 에 그대로 전달한다(이미 떠 있는 서비스에는 영향이 없다)")
    return p


def _finite_seconds(text: str) -> float:
    """`--wait` 값: 유한한 양수 초만(nan 은 영원히 기다리고 음수·0 은 바로 시간 초과가 된다)."""
    import math
    try:
        v = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"초 단위 숫자가 아닙니다: {text}") from None
    if not math.isfinite(v) or v <= 0:
        raise argparse.ArgumentTypeError(f"0 보다 큰 유한한 초를 주세요: {text}")
    return v


def _layout_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("--resource-dir", default=None, help="읽기 자원 폴더(기본: 설치 환경이면 wask/resources, 개발 체크아웃이면 없음)")
    p.add_argument("--data-dir", default=None, help="쓰기 데이터 폴더(기본: 설치 환경은 %%LOCALAPPDATA%%\\wask, dev 변형은 %%LOCALAPPDATA%%\\wask-dev)")
    p.add_argument("--variant", choices=sorted(wask_paths.VARIANTS), default=None,
                   help="서비스 변형(기본: 환경 변수 WASK_VARIANT, 없으면 설치 환경은 prod, 개발 체크아웃은 dev)")


def _game_options(p: argparse.ArgumentParser, uninstall: bool = False) -> None:
    if uninstall:
        p.add_argument("--game-root", default=None, help="게임 클라이언트 루트(기본: 연결 기록에 적힌 AddOns 폴더. 환경 변수 WOWF_GAME_ROOT 와 기본 경로는 보지 않는다)")
    else:
        p.add_argument("--game-root", default=None, help="게임 클라이언트 루트(기본: 연결 기록의 값, 환경 변수 WOWF_GAME_ROOT, 그다음 기본 경로)")
    p.add_argument("--yes", "-y", action="store_true", help="확인 질문에 예로 답한다")


def main(argv: list | None = None, *, gui: bool = False) -> int:
    """`gui=True` 는 `waskw`(콘솔 창 없음)의 호출이다: `app` 명령의 실패를 메시지 상자로도 알린다."""
    wask_paths.scrub_process_env()                   # SSLKEYLOGFILE 가 있으면 OpenSSL 이 첫 HTTPS 연결에서 죽는다. 서비스·MCP·claude 자식이 물려받지 않게 먼저 지운다(36c 10절)
    _utf8_stdio()
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] == "serve":                  # 서비스 옵션은 서비스의 파서가 받는다(여기서 해석하지 않는다)
        return cmd_serve(args[1:])
    parser = build_parser()
    a = parser.parse_args(args)
    if a.cmd == "doctor":
        return cmd_doctor(a)
    if a.cmd == "install":
        return cmd_install(a)
    if a.cmd == "uninstall":
        return cmd_uninstall(a)
    if a.cmd == "app":
        return cmd_app(a, gui=gui)
    parser.print_help()
    return 0


def main_gui(argv: list | None = None) -> int:
    """`waskw`(`[project.gui-scripts]`): 콘솔 창이 없는 `wask app`. 표준 입출력이 없는 프로세스라 진입 직후 역할별 로그 파일로 대체하고
    (`file_log.ensure_stdio`, `--window-only` 는 window.log, 그 밖은 tray.log), 실패는 메시지 상자와 로그로 알린다. 인자는 `wask app` 과 같다."""
    import wask.file_log as file_log
    wask_paths.scrub_process_env()                   # `main` 도 지우지만 로그 준비 전에 먼저 지운다
    args = list(sys.argv[1:] if argv is None else argv)
    log = _gui_log_path(args)
    file_log.ensure_stdio(log)
    file_log.install_thread_excepthook()
    try:
        return main(["app", *args], gui=True)
    except SystemExit:
        raise
    except BaseException:                            # noqa: BLE001  (창 없는 프로세스의 예외는 아무에게도 안 보인다)
        import traceback
        import wask.app as app
        text = file_log.scrub(traceback.format_exc())            # 경로의 사용자 이름과 비밀 모양 값은 로그에 남기지 않는다
        sys.stderr.write(text)
        app.show_error("와스크", f"예기치 않은 오류로 끝났습니다. 로그: {file_log.current_log_path() or log}")      # 둘째 트레이가 window.log 로 옮겼으면 그 파일
        return 1


def _gui_log_path(args: list) -> Path:
    """`waskw` 의 로그 파일: `--window-only`(창 프로세스)는 `<앱 폴더>/logs/window.log`, 그 밖(트레이와 `--no-window`)은 `tray.log`(docs/36c 10.3).
    배치 옵션을 먼저 읽고(해석하지 못하면 기본 배치) 파서 오류가 표준 오류(없음)로 가지 않게 한다."""
    probe = argparse.ArgumentParser(add_help=False, exit_on_error=False)
    for flag in ("--resource-dir", "--data-dir", "--variant"):
        probe.add_argument(flag, default=None)
    probe.add_argument("--window-only", action="store_true")
    name = "tray.log"
    try:
        o, _ = probe.parse_known_args(args)
        name = "window.log" if o.window_only else "tray.log"
        paths = _paths(o.resource_dir, o.data_dir, o.variant)
        return paths.window_log if o.window_only else paths.tray_log
    except (argparse.ArgumentError, ValueError, OSError):
        return wask_paths.user_data_root() / "logs" / name


# ---------------------------------------------------------------- 배치
def _resource_dir(explicit=None, environ=None) -> Path | None:
    """읽기 자원 폴더: 명시한 값 → 환경 변수 WASK_RESOURCE_DIR → wheel 의 wask/resources. 없으면 None(개발 체크아웃)."""
    env = os.environ if environ is None else environ
    v = explicit or env.get(wask_paths.ENV_RESOURCE_DIR)
    if v:
        return Path(v)
    return wask_paths.packaged_resource_dir()


def _paths(resource_dir, data_dir, variant=None) -> "wask_paths.Paths":
    """배치와 변형: 변형은 명시한 값 → WASK_VARIANT → 설치 환경은 정식, 개발 체크아웃은 dev. 잘못된 값은 ValueError."""
    res = _resource_dir(resource_dir)
    data = data_dir or os.environ.get(wask_paths.ENV_DATA_DIR) or None
    v = wask_paths.resolve_variant(variant, "installed" if res is not None else "dev")
    return wask_paths.Paths.installed(res, data, variant=v) if res is not None else wask_paths.Paths.dev(None, data, variant=v)


# ---------------------------------------------------------------- serve
def cmd_serve(rest: list, prog: str = "wask serve") -> int:
    """서비스(wask.service.main)를 부른다. 먼저 서비스 파서로 인자를 검사한다(잘못된 인자면 아무것도 풀지 않고 같은 오류로 끝난다).
    설치 환경이면 `--resource-dir` 를 붙이고 데이터를 먼저 푼다. 풀지 못하거나 스키마가 맞지 않으면 안내를 보이고
    `--no-local` 로 시작한다(36c 4절). 삭제만 하는 실행(`--forget*`)은 풀지 않는다."""
    import wask.service as service
    rest = list(rest)
    sys.argv[0] = prog                               # 서비스 파서의 prog(도움말과 오류 문구). 다른 실행기가 같은 진입을 부를 때 자기 이름을 준다
    a = service.build_parser().parse_args(rest)      # -h 는 도움말을 찍고, 잘못된 인자는 오류로 여기서 끝난다
    explicit_res = a.resource_dir
    explicit_repo = a.repo != str(service.REPO)
    res = _resource_dir(explicit_res)
    try:
        variant = wask_paths.resolve_variant(a.variant, "installed" if res is not None else "dev")
    except ValueError as ex:
        print(f"[wask] 오류: {ex}")
        return 2
    if res is not None and explicit_res is None and not os.environ.get(wask_paths.ENV_RESOURCE_DIR) and not explicit_repo:
        rest = ["--resource-dir", str(res), *rest]
    if not a.no_local and not a.forget and not a.forget_thread:
        import wask.datapack as datapack
        data = a.data_dir or os.environ.get(wask_paths.ENV_DATA_DIR) or None
        problem = None
        if res is not None:
            try:
                u = datapack.ensure_db(res, Path(data) if data else wask_paths.user_data_root(variant=variant))
                if u.action == "unpacked":
                    print(f"[wask] 데이터 {u.version} 를 풀었습니다: {u.path}")
                problem = datapack.schema_problem(u.path)
            except datapack.DataPackError as ex:
                problem = f"{ex}. 로컬 DB 기능을 끄고 시작합니다. `wask doctor` 를 실행해 고칠 방법을 보세요"
        else:
            problem = datapack.schema_problem(wask_paths.Paths.dev(a.repo, data).db_path)
        if problem:
            print(f"[wask] {problem}")
            rest.append("--no-local")
    return service.main(rest)


# ---------------------------------------------------------------- app
def _service_forward(a, game_root=None) -> list:
    """시작할 서비스(`wask serve`)에 넘기는 배치 옵션(`--game-root`(주면), 명시한 `--resource-dir`·`--data-dir`·`--variant`).
    서비스는 작업 폴더가 사용자 데이터 폴더인 분리 프로세스라 상대 경로를 그대로 주면 엉뚱한 폴더가 된다(`--data-dir user` → `user\\user`).
    그래서 경로 값은 이 프로세스의 작업 폴더 기준 절대 경로로 바꿔서 넘긴다(`os.path.abspath`: 정규화 포함, 심볼릭 링크는 풀지 않는다)."""
    out = ["--game-root", os.path.abspath(game_root)] if game_root is not None else []
    for flag, val in (("--resource-dir", a.resource_dir), ("--data-dir", a.data_dir)):
        if val:
            out += [flag, os.path.abspath(str(val))]
    if a.variant:
        out += ["--variant", str(a.variant)]
    return out


def cmd_app(a, *, gui: bool = False) -> int:
    """서비스를 확인·시작하고 대시보드를 창으로 연다(`wask.app.run`). 표준 입출력이 없는 실행(`waskw`)이면 실패를 메시지 상자로도 알린다."""
    import wask.app as app
    try:
        paths = _paths(a.resource_dir, a.data_dir, a.variant)
    except ValueError as ex:
        print(f"[wask] 오류: {ex}")
        return 2
    forward = _service_forward(a)                    # 시작할 서비스에도 같은 배치 옵션을 준다(명시한 것만)
    rest = list(a.service_args)
    if rest[:1] == ["--"]:
        rest = rest[1:]
    # macOS 바로가기는 게임 인자를 쓰지 않는다. 새 서비스를 시작할 때만 설치 때 확인한 경로를 기본값으로 넘긴다.
    if (sys.platform == "darwin" and paths.mode == "installed" and paths.variant == wask_paths.PROD
            and not os.environ.get(wask_paths.ENV_GAME_ROOT, "").strip()
            and not any(s == "--game-root" or s.startswith("--game-root=") for s in rest)):
        import wask.addon_link as addon_link

        try:
            marker = addon_link.load_marker(addon_link.marker_path(paths))
            if marker and (root := addon_link.marker_game_root(marker)) and Path(root).is_absolute() and Path(marker["addons"]).is_dir():
                rest[:0] = ["--game-root", root]
        except (addon_link.LinkError, OSError, UnicodeError):
            pass
    wait_s = a.wait if a.wait is not None else app.SERVICE_WAIT_S
    notify = app.show_error if gui else _notify_console
    if not (a.window_only or a.no_window):
        return _cmd_tray(a, paths, forward, rest, wait_s, notify)
    return app.run(paths, backend=a.backend, wait_s=wait_s, forward=forward, serve_args=rest, no_window=a.no_window, notify=notify,
                   open_path=a.open_path)


def _cmd_tray(a, paths, forward, rest, wait_s, notify) -> int:
    """기본 동작: 트레이 아이콘과 서비스를 시작하고 창은 별도 프로세스로 연다(`wask.tray_app`, docs/36c 11절). 창·뮤텍스·로그 모듈은 여기서 조립해 넘긴다."""
    import wask.app as app
    import wask.app_lock as app_lock
    import wask.file_log as file_log
    import wask.tray_app as tray_app

    def ensure_service(wait):
        try:
            return app.ensure_service(paths, forward, rest, wait_s=wait)
        except app.ServiceError as ex:
            raise tray_app.ServiceUnavailable(str(ex)) from ex

    def run_window():
        """이 프로세스가 창 일을 맡는다(둘째 트레이, 트레이를 쓸 수 없는 폴백). 창 일의 줄은 window.log 로 옮긴다(창 없는 실행에서만. docs/36c 10.3)."""
        file_log.redirect_stdio(paths.window_log)
        return app.run(paths, backend=a.backend, wait_s=wait_s, forward=forward, serve_args=rest, notify=notify)

    deps = tray_app.Deps(
        acquire=lambda: app_lock.AppLock.acquire(tray_app.tray_mutex_name(app_lock.mutex_name(paths))),
        ensure_service=ensure_service,
        run_window=run_window,
        open_log=file_log.open_log, read_app_info=app_lock.read_info, say=file_log.say, notify_error=notify)
    return tray_app.run(paths, forward=forward, serve_args=rest, backend=a.backend, wait_s=wait_s, notify=notify, deps=deps)


def _notify_console(title: str, text: str) -> None:
    print(f"[wask] {title}: {text}")


# ---------------------------------------------------------------- install, uninstall
def _confirm(question: str, yes: bool) -> bool:
    """`[y/N]` 질문. `--yes` 는 건너뛴다. 입력이 없으면(파이프, 닫힌 입력) 아니오다."""
    if yes:
        return True
    try:
        ans = input(f"[wask] {question} [y/N] ")
    except EOFError:
        print("\n[wask] 입력이 없어 중단합니다(`--yes` 로 확인을 건너뛸 수 있습니다)")
        return False
    return ans.strip().lower() in ("y", "yes", "예")


def _confirm_yes(question: str, yes: bool) -> bool:
    """`[Y/n]` 질문(기본 예). `--yes` 는 묻지 않고 예다. 빈 답은 예, y·yes·예 도 예이고 그 밖의 답과 입력 없음(파이프, 닫힌 입력)은 아니오다."""
    if yes:
        return True
    try:
        ans = input(f"[wask] {question} [Y/n] ")
    except EOFError:
        print("\n[wask] 입력이 없어 건너뜁니다(`--yes` 로 묻지 않고 만들 수 있습니다)")
        return False
    return ans.strip().lower() in ("", "y", "yes", "예")


def _game_stopped(addon_link, dry_run: bool) -> bool:
    """Wow.exe 가 꺼져 있는가. 켜져 있거나 확인하지 못하면 알리고 False(--dry-run 은 알리기만 하고 True)."""
    try:
        running = addon_link.game_running()
    except OSError as ex:
        print(f"[wask] Wow.exe 가 실행 중인지 확인하지 못했습니다({ex}). 게임이 꺼져 있는지 확인한 뒤 다시 실행하세요")
        return dry_run
    if running:
        print("[wask] Wow.exe 가 실행 중입니다. " + ("--dry-run 이라 계속합니다. 실제 실행은 게임을 끈 뒤에 하세요" if dry_run else "게임을 끈 뒤 다시 실행하세요"))
        return dry_run
    return True


def _load_marker(addon_link, paths):
    """(연결 기록 또는 None, 문제 문구 또는 None). 기록을 읽지 못해도 예외를 올리지 않는다."""
    try:
        return addon_link.load_marker(addon_link.marker_path(paths)), None
    except addon_link.LinkError as ex:
        return None, str(ex)


_SC_STATE = {"new": "새로 만듦", "same": "이미 같은 대상", "stale": "대상이 옮겨져 다시 만듦", "conflict": "건드리지 않음"}


def _shortcut_plan(a, paths, marker):
    """바로가기 계획을 세우고 문구를 보인다(읽기만 한다. Windows 는 위치를 얻으려고 PowerShell 을 읽기로 부른다). (계획 항목, 창 시작 파일 경로), 만들지 않으면 (None, None)."""
    if getattr(a, "no_shortcuts", False):
        print("[wask] 바로가기: --no-shortcuts 라 만들지 않습니다")
        return None, None
    from wask.host import host_for
    if not host_for().gui_supported():
        print("[wask] 바로가기: Windows 와 macOS 에서만 만듭니다")
        return None, None
    import wask.addon_link as addon_link
    import wask.shortcuts as shortcuts
    exe = shortcuts.window_exe()
    if exe is None:
        print(f"[wask] 바로가기: 창 시작 파일({shortcuts.launcher().exe_name})이 없어 바로가기를 만들지 않습니다(이 판에는 앱 창이 없습니다)")
        return None, None
    if not shortcuts.icon_source(paths).is_file():
        print(f"[wask] 바로가기: 패키지에 아이콘({shortcuts.icon_source(paths)})이 없어 만들지 않습니다")
        return None, None
    try:
        items = shortcuts.plan_install(shortcuts.folders(), exe, addon_link.marker_shortcuts(marker))
    except shortcuts.ShortcutError as ex:
        print(f"[wask] 바로가기: 바탕화면·시작 메뉴를 확인하지 못해 만들지 않습니다({ex})")
        return None, None
    for it in items:
        print(f"[wask] 바로가기 {shortcuts.KIND_LABEL[it.kind]}: {it.path} ({_SC_STATE[it.state]}" + (f": {it.detail}" if it.state == "conflict" else "") + ")")
    if any(it.state in ("new", "stale") for it in items):
        print(f"[wask] 바로가기: 대상 {exe}, 아이콘 {shortcuts.icon_dest(paths)}(패키지의 아이콘을 복사합니다)")
    return items, exe


def _install_paths(a) -> "wask_paths.Paths | None":
    """`wask install` 이 로그를 남길 배치. 설치 환경에서 실제로 쓰는 실행에만 있다: 개발 체크아웃, `--dry-run`(아무것도 쓰지 않는다는 약속), 잘못된 배치 옵션은 None."""
    if getattr(a, "dry_run", False) or _resource_dir(a.resource_dir) is None:
        return None
    try:
        return _paths(a.resource_dir, a.data_dir, a.variant)
    except ValueError:
        return None


def cmd_install(a) -> int:
    """`wask install`. 콘솔 출력은 `install.log` 에도 남긴다(docs/36c 10.3). 데이터 폴더가 생기기 전에 멈추는 실행(게임 실행 중, 겹침, 취소)은 아무것도 쓰지 않는 약속을
    지키려고 파일을 만들지 않는다: 줄은 데이터 폴더가 생기는 순간 한꺼번에 기록한다."""
    paths = _install_paths(a)
    if paths is None:
        return _cmd_install(a)
    import wask.file_log as file_log
    with file_log.tee_stdio(paths.install_log, "wask install", when=paths.write_root.exists) as note:
        rc = _cmd_install(a)
        note(f"--- wask install 끝(종료 코드 {rc}) ---")
    return rc


def _cmd_install(a) -> int:
    res = _resource_dir(a.resource_dir)
    if res is None:
        try:
            dev = _paths(None, a.data_dir, a.variant)
        except ValueError as ex:
            print(f"[wask] 오류: {ex}")
            return 2
        print("[wask] 개발 체크아웃에는 풀 데이터 팩이 없습니다(로컬 DB 는 data/db/local.sqlite). "
              f"{dev.service_name} 의 슬롯은 `python -X utf8 -m wask.slots init --variant {dev.variant} --root {dev.slots_root}` 으로 만듭니다")
        return 2
    import wask.addon_link as addon_link
    import wask.datapack as datapack
    import wask.slots as slots
    try:
        paths = _paths(res, a.data_dir, a.variant)
    except ValueError as ex:
        print(f"[wask] 오류: {ex}")
        return 2
    dry, yes = bool(a.dry_run), bool(getattr(a, "yes", False))
    print(f"[wask] 서비스: {paths.service_name}(변형 {paths.variant})")
    print(f"[wask] 읽기 자원: {res}")
    print(f"[wask] 데이터 폴더: {paths.write_root}")
    link_todo, marker, addons, items = 0, None, None, []
    sc_items, sc_exe = None, None
    if paths.variant == wask_paths.PROD:
        if not paths.addon_dir.is_dir():
            print(f"[wask] 오류: 애드온 자원 폴더를 찾지 못했습니다({paths.addon_dir}). 패키지를 다시 설치하세요")
            return 1
        # 1~2. 게임이 꺼져 있는지, AddOns 폴더(연결 기록의 값 -> 환경 변수 -> 기본 경로. 드라이브 검색·레지스트리는 쓰지 않는다)
        if not _game_stopped(addon_link, dry):
            return 2
        marker, bad = _load_marker(addon_link, paths)
        if bad:
            print(f"[wask] 경고: {bad}. 이 기록 없이 새로 만듭니다")
        try:
            addons = addon_link.find_addons(getattr(a, "game_root", None), addon_link.marker_game_root(marker))
        except addon_link.LinkError as ex:
            print(f"[wask] 오류: {ex}")
            return 2
        if marker is not None and marker["links"] and not addon_link.same_path(addons, marker["addons"]) and Path(marker["addons"]).is_dir():
            print(f"[wask] 기록된 AddOns 폴더({marker['addons']})와 다른 폴더({addons})입니다. 이전 연결이 기록에서 빠져 남지 않도록 "
                  "먼저 `wask uninstall` 로 이전 연결을 지운 뒤 다시 실행하세요(게임 폴더를 잘못 줬다면 `--game-root` 를 확인하세요)")
            return 1
        items = addon_link.plan_install(addon_link.expected_entries(addons, paths), marker)
        conflicts = [it for it in items if it.state == "conflict"]
        if conflicts:
            print(f"[wask] AddOns 폴더에 겹치는 것이 있어 아무것도 만들지 않고 멈춥니다(덮어쓰지 않습니다): {addons}")
            for it in conflicts[:5]:
                print(f"[wask]   {it.entry.name}: {it.detail}")
            if len(conflicts) > 5:
                print(f"[wask]   그 밖에 {len(conflicts) - 5}개")
            print("[wask] 겹치는 폴더·연결을 직접 정리한 뒤 다시 실행하세요")
            return 1
        link_todo = sum(1 for it in items if it.state in ("new", "stale"))
        n = {s: sum(1 for it in items if it.state == s) for s in ("new", "same", "stale", "external")}
        print(f"[wask] AddOns 폴더: {addons}")
        print(f"[wask] 연결 {len(items)}개 중 새로 {n['new']}, 이미 같은 대상 {n['same']}, 다시 연결 {n['stale']}"
              + (", WowAsk 는 링크가 아닌 폴더(CurseForge 등)라 그대로 둠" if n["external"] else ""))
        sc_items, sc_exe = _shortcut_plan(a, paths, marker)
    else:
        print(f"[wask] {paths.service_name} 의 애드온({paths.addon_dir.name})은 이 명령이 연결하지 않습니다: 개발 체크아웃의 `tools/addon_deploy.py --variant dev` 가 놓습니다")
    print(f"[wask] 할 일: 로컬 DB 를 {paths.db_path.parent} 에 풀기, 슬롯 {slots.N_SLOTS}개를 {paths.slots_root} 에 만들기"
          + (f", {addons} 에 연결 {link_todo}개 만들기(파일은 복사하지 않습니다)" if addons is not None else ""))
    if dry:
        print("[wask] --dry-run: 아무것도 쓰지 않았습니다")
        return 0
    if addons is not None and not _confirm(f"`{addons}` 에 연결 {link_todo}개를 만듭니다. 파일은 복사하지 않습니다. 계속할까요?", yes):
        print("[wask] 취소했습니다")
        return 1
    sc_todo = sum(1 for it in (sc_items or []) if it.state in ("new", "stale"))
    do_sc = bool(sc_items) and any(it.state == "same" for it in sc_items)       # 이미 같은 것은 묻지 않고 기록에만 넣는다
    if sc_todo:
        where = "바탕화면과 시작 메뉴" if any(it.kind == "programs" for it in sc_items) else "바탕화면"
        do_sc = _confirm_yes(f"{where}에 바로가기 {sc_todo}개를 만들고 아이콘을 사용자 데이터 폴더에 복사합니다. 만들까요?", yes)
        if not do_sc:
            print("[wask] 바로가기는 만들지 않습니다")
    try:
        u = datapack.ensure_db(res, paths.write_root)
    except datapack.DataPackError as ex:
        print(f"[wask] 데이터를 풀지 못했습니다: {ex}")
        return 1
    print(f"[wask] 로컬 DB: {'풀었습니다' if u.action == 'unpacked' else '이미 있습니다'} ({u.version})"
          + (f", 이전 버전 정리 {', '.join(u.removed)}" if u.removed else ""))
    problem = datapack.schema_problem(u.path)
    if problem:
        print(f"[wask] {problem}")
        return 1
    n = slots.SlotStore(paths.slots_root, variant=paths.variant).init()
    print(f"[wask] 슬롯: {n}개 파일 변경 ({paths.slots_root})")
    if addons is None:
        print(f"[wask] 다음 할 일: `wask doctor` 로 상태를 보고 `wask serve` 로 {paths.service_name} 를 시작합니다")
        return 0
    made: list = []
    failure = interrupted = None
    try:
        addon_link.apply_install(items, on_made=lambda e: made.append(e.name))
    except (OSError, addon_link.LinkError) as ex:
        failure = ex
    except KeyboardInterrupt as ex:            # Ctrl+C 에서도 그때까지 만든 연결은 기록한다
        interrupted = ex
    recorded = True
    mpath = addon_link.marker_path(paths)
    links_now = addon_link.merged_links(items, marker, made)
    prior_sc = addon_link.marker_shortcuts(marker)
    try:                                       # 만든 만큼은 실패해도 기록한다(`wask uninstall` 이 지울 수 있게). 이전 바로가기 기록은 그대로 싣는다
        addon_link.save_marker(mpath, addons, links_now, paths.variant, __version__, prior_sc)
    except OSError as ex:
        recorded = False
        print(f"[wask] 오류: 연결 기록을 쓰지 못했습니다({ex}). 만든 연결 {len(made)}개는 `wask uninstall` 이 지우지 못합니다")
        failure = failure or ex
    if interrupted is not None:
        if recorded:
            print(f"[wask] 중단했습니다(만든 연결 {len(made)}개는 기록했습니다). 다시 `wask install` 을 실행하면 이어서 만들고, `wask uninstall` 로 지울 수 있습니다")
        else:
            print(f"[wask] 중단했습니다(만든 연결 {len(made)}개는 기록하지 못했습니다). 다시 `wask install` 을 실행하면 이어서 만들고 만든 것도 기록합니다")
        return 130
    if failure is not None:
        print(f"[wask] 연결을 만들다 멈췄습니다(만든 것 {len(made)}개): {failure}")
        return 1
    print(f"[wask] 연결: 새로 {len(made)}개 ({addons})")
    sc_rc = 0
    if do_sc:
        sc_rc = _apply_shortcuts(paths, sc_items, sc_exe, addons, links_now, prior_sc)
        if sc_rc == 130:
            return 130
    state = "skipped"
    if not getattr(a, "no_start", False):
        forward = _service_forward(a, wask_paths.game_root_of_addons(addons))           # 서비스가 읽을 게임 폴더는 연결한 AddOns 의 게임 폴더다
        try:
            state = start_service_after_install(paths, forward)
        except KeyboardInterrupt:
            print("[wask] 서비스 시작 확인을 중단했습니다(연결은 끝났습니다). 서비스는 시작하는 중일 수 있습니다")
            return 130
    else:
        print("[wask] 서비스: --no-start 라 시작하지 않습니다")
    if state in ("started", "running"):
        start_hint = "`waskw`(또는 `wask app`)로 창을 엽니다"
    elif state == "pending":                    # 서비스가 아직 뜨는 중이다: `wask serve` 는 이미 뜨는 서비스와 겹쳐 종료 코드 3 이다
        kinds = _made_shortcut_kinds(sc_items, do_sc, sc_rc)                 # 아이콘은 실제로 있을 때만 안내한다
        later = "서비스가 늦게 뜰 수 있으니 잠시 뒤 "
        start_hint = (later + "바탕화면의 와스크 아이콘(또는 `waskw`)을 실행합니다" if "desktop" in kinds
                      else later + "시작 메뉴의 와스크(또는 `waskw`)를 실행합니다" if "programs" in kinds
                      else later + "`waskw` 를 실행합니다")
    else:
        start_hint = f"`wask serve` 로 {paths.service_name} 를 시작하거나 `waskw`(또는 `wask app`)로 창을 엽니다"
    print(f"[wask] 다음 할 일: 게임에서 애드온 목록의 와스크(WowAsk)가 켜져 있는지 보고, `wask doctor` 로 상태를 본 뒤 {start_hint}. "
          "제거는 `wask uninstall`")
    return sc_rc


INSTALL_START_WAIT_S = 30.0          # 설치 뒤 서비스가 준비될 때까지 기다리는 시간(데이터는 설치가 이미 풀었다)


def start_service_after_install(paths, forward=(), serve_args=(), *, ensure=None, read=None, wait_s: float = INSTALL_START_WAIT_S) -> str:
    """`wask install` 이 끝난 뒤 서비스를 한 번 시작한다(36c 7절). `started`(시작함), `running`(이미 떠 있어 건너뜀), `pending`(제한 시간 안에 준비되지 않음: 아직 뜨는 중일 수 있다), `failed`(시작하지 못함)를 돌려준다.
    시작은 앱 셸과 같은 코드(`wask.app.ensure_service` → `spawn_service`: 창 없는 분리 프로세스)를 재사용한다. 실패는 설치 결과를 바꾸지 않는다:
    사실 문장과 `service.log` 경로(와 그 마지막 줄)만 알리고 예외를 올리지 않는다(Ctrl+C 는 올린다)."""
    import wask.app as app
    import wask.service_info as service_info
    ensure = ensure or app.ensure_service
    read = read or service_info.read
    try:
        running = read(paths)
    except Exception:                                                        # noqa: BLE001  (상태 파일이 깨졌어도 설치는 끝났다)
        running = None
    if running:
        print(f"[wask] 서비스: 이미 실행 중이라 시작하지 않습니다({running.get('service') or paths.service_name}, pid {running.get('pid')})")
        return "running"
    try:
        info = ensure(paths, forward, serve_args, wait_s=wait_s, say=lambda _m: None,
                      spawn=lambda p, f, s: app.spawn_service(p, f, s, starter=app.STARTER_INSTALL))      # service.log 의 시작 표시줄에 설치가 띄웠다고 남긴다
        url = app.dashboard_url(info)
    except app.ServiceTimeout as ex:                                         # 서비스는 죽지 않고 아직 뜨는 중일 수 있다(느린 PC, 첫 실행)
        print("[wask] 서비스: 설치는 끝났지만 서비스가 아직 준비되지 않았습니다(시작하는 중일 수 있습니다).")
        for ln in str(ex).splitlines():
            print(f"[wask]   {ln}")
        return "pending"
    except Exception as ex:                                                  # noqa: BLE001  (ServiceError 와 시작 중 OSError 모두 설치를 되돌리지 않는다)
        text = str(ex) if isinstance(ex, app.ServiceError) else f"서비스를 시작하지 못했습니다({type(ex).__name__}: {ex}). 로그: {paths.service_log}"
        print("[wask] 서비스: 설치는 끝났지만 서비스를 시작하지 못했습니다.")
        for ln in text.splitlines():
            print(f"[wask]   {ln}")
        return "failed"
    print(f"[wask] 서비스: {paths.service_name} 를 시작했습니다(대시보드 {url}). 로그: {paths.service_log}")
    return "started"


def _made_shortcut_kinds(items, do_sc, sc_rc) -> set:
    """이번 설치 뒤에 실제로 있는 바로가기의 종류(`desktop`, `programs`). 만들었거나 이미 같은 것으로 있는 항목만, 바로가기 단계가 성공했을 때만 센다
    (`--no-shortcuts`, 질문에 아니오, 실패, 창 시작 파일 없음이면 비어 있다)."""
    if not do_sc or sc_rc != 0:
        return set()
    return {it.kind for it in (items or []) if it.state in ("new", "stale", "same")}


def _apply_shortcuts(paths, items, exe, addons, links, prior) -> int:
    """바로가기를 만들고 기록한다. 종료 코드(0 정상, 1 실패, 130 Ctrl+C)를 돌려준다. 실패하거나 중단돼도 그때까지 만든 것은 기록돼 있다(`wask.shortcuts.apply_install`)."""
    import wask.addon_link as addon_link
    import wask.shortcuts as shortcuts
    mpath = addon_link.marker_path(paths)
    try:
        rec = shortcuts.apply_install(items, exe, shortcuts.icon_source(paths), shortcuts.icon_dest(paths), paths.write_root, prior,
                                      save=lambda r: addon_link.save_marker(mpath, addons, links, paths.variant, __version__, r))
    except (shortcuts.ShortcutError, OSError) as ex:
        print(f"[wask] 바로가기를 만들다 멈췄습니다: {ex}. 연결은 끝났습니다. 다시 `wask install` 로 이어서 만들 수 있습니다")
        return 1
    except KeyboardInterrupt:
        print("[wask] 바로가기를 만들다 중단했습니다(만든 것은 기록했습니다). 다시 `wask install` 로 이어서 만들 수 있습니다")
        return 130
    n = len(shortcuts.record_files(rec))
    print(f"[wask] 바로가기: {n}개가 있습니다(아이콘 {shortcuts.icon_dest(paths)}). 제거는 `wask uninstall`")
    return 0


def _shortcut_removal_plan(marker, paths):
    """(바로가기 제거 항목, 아이콘 계획(상태, 설명))을 세우고 문구를 보인다(읽기만 한다). 기록에 바로가기가 없으면 둘 다 비어 있다."""
    import wask.addon_link as addon_link
    sc = addon_link.marker_shortcuts(marker)
    if not sc:
        return [], ("absent", "")
    import wask.shortcuts as shortcuts
    items = shortcuts.plan_uninstall(sc)
    icon = shortcuts.plan_icon(sc, paths)
    n = {s: sum(1 for it in items if it.state == s) for s in ("remove", "absent", "skip")}
    print(f"[wask] 할 일: 기록한 바로가기 {len(items)}개 중 지움 {n['remove']}, 이미 없음 {n['absent']}, 건드리지 않음 {n['skip']}; 아이콘 {sc.get('icon')}: "
          + {"remove": "지움(남은 바로가기가 없을 때)", "absent": "이미 없음", "skip": "건드리지 않음"}[icon[0]])
    for it in items:
        if it.state == "skip":
            print(f"[wask]   {it.path.name}: {it.detail}")
    if icon[0] == "skip":
        print(f"[wask]   아이콘: {icon[1]}")
    return items, icon


def _remove_shortcuts(marker, paths, items, icon):
    """바로가기와 아이콘을 지운다. (남길 바로가기 기록, 지운 바로가기 수 또는 None, 실패 목록 [(경로, 오류)]). 기록에 바로가기가 없으면 (None, None, None)."""
    import wask.addon_link as addon_link
    sc = addon_link.marker_shortcuts(marker)
    if not sc:
        return None, None, []
    import wask.shortcuts as shortcuts
    removed, fail = shortcuts.apply_uninstall(items)                  # (지운 수, [(경로, 오류)]): 하나가 실패해도 나머지를 계속 지운다
    left = shortcuts.remaining(sc, shortcuts.done_paths(items))
    if left is None and icon[0] == "remove":                            # 남은 바로가기가 없을 때만 아이콘을 지운다
        try:
            shortcuts.remove_icon(sc, paths)
        except OSError as ex:
            fail.append((sc["icon"], ex))
    return left, removed, fail


def cmd_uninstall(a) -> int:
    """연결 기록에 있는 AddOns 연결과 바로가기·아이콘만 지운다. 사용자 데이터 폴더의 데이터·슬롯은 지우지 않는다."""
    res = _resource_dir(a.resource_dir)
    if res is None:
        print("[wask] 개발 체크아웃의 연결은 `tools/wowf_ask/uninstall.ps1`(또는 `tools/addon_deploy.py --remove`)이 지웁니다")
        return 2
    import wask.addon_link as addon_link
    try:
        paths = _paths(res, a.data_dir, a.variant)
    except ValueError as ex:
        print(f"[wask] 오류: {ex}")
        return 2
    dry, yes = bool(a.dry_run), bool(getattr(a, "yes", False))
    mpath = addon_link.marker_path(paths)
    try:
        marker = addon_link.load_marker(mpath)
    except addon_link.LinkError as ex:
        print(f"[wask] 오류: {ex}. 아무것도 지우지 않았습니다. 기록 파일({mpath})을 확인하세요")
        return 1
    if marker is None:
        print(f"[wask] 연결 기록이 없습니다({mpath}). `wask install` 이 만든 연결이 없어 지울 것이 없습니다")
        return 0
    if not _game_stopped(addon_link, dry):
        return 2
    explicit = getattr(a, "game_root", None)
    addons = addon_link.addons_dir(explicit) if explicit else Path(marker["addons"])
    if not addon_link.is_addons_path(addons):
        print(f"[wask] 오류: 경로 끝이 Interface\\AddOns 가 아닙니다: {addons}")
        return 2
    links_missing = not addons.is_dir()
    if links_missing and (explicit or not addon_link.marker_shortcuts(marker)):      # 잘못 준 --game-root 로 연결 기록이 빠지지 않게, 지울 바로가기도 없으면 기존대로 멈춘다
        print(f"[wask] 오류: AddOns 폴더가 없습니다: {addons}. `--game-root <게임 폴더>` 로 알려 주세요")
        return 2
    items = [] if links_missing else addon_link.plan_uninstall(marker, addons, paths)
    rm = [it for it in items if it.state == "remove"]
    skipped = [it for it in items if it.state == "skip"]
    absent = [it for it in items if it.state == "absent"]
    forget = [it for it in items if it.state == "forget"]
    print(f"[wask] 서비스: {paths.service_name}(변형 {paths.variant}), AddOns 폴더: {addons}")
    if links_missing:
        print(f"[wask] AddOns 폴더가 없어 연결 {len(marker['links'])}개는 지울 것이 없습니다(기록에 그대로 둡니다. 게임 폴더를 옮겼다면 `--game-root <게임 폴더>` 로 다시 실행하세요). "
              "바로가기와 아이콘은 계속 처리합니다")
    else:
        print(f"[wask] 할 일: 기록한 연결 {len(items)}개 중 지움 {len(rm)}, 이미 없음 {len(absent)}, 건드리지 않음 {len(skipped)}"
              + (f", 기록에서만 뺌 {len(forget)}(링크가 아닌 WowAsk 폴더)" if forget else "") +
              f"(데이터 폴더 {paths.write_root} 의 데이터·슬롯은 지우지 않습니다)")
    for it in skipped[:5]:
        print(f"[wask]   {it.name}: {it.detail}")
    if len(skipped) > 5:
        print(f"[wask]   그 밖에 {len(skipped) - 5}개")
    sc_items, sc_icon = _shortcut_removal_plan(marker, paths)
    sc_rm = [it for it in sc_items if it.state == "remove"]
    if dry:
        print("[wask] --dry-run: 아무것도 지우지 않았습니다")
        return 0
    if rm or sc_rm or sc_icon[0] == "remove":
        q = (f"`{addons}` 의 연결 {len(rm)}개를 지웁니다(원본 폴더는 그대로)" if not sc_rm and not links_missing else
             f"바로가기 {len(sc_rm)}개를 지웁니다(연결은 지우지 않습니다)" if links_missing else
             f"`{addons}` 의 연결 {len(rm)}개와 바로가기 {len(sc_rm)}개를 지웁니다(원본 폴더와 데이터는 그대로)")
        if not _confirm(q + ". 계속할까요?", yes):
            print("[wask] 취소했습니다")
            return 1
    failure = None
    try:
        removed = addon_link.apply_uninstall(items)
    except OSError as ex:
        removed, failure = 0, ex
    left = addon_link.remaining_links(marker, addon_link.done_names(items))
    left_sc, sc_removed, sc_fail = _remove_shortcuts(marker, paths, sc_items, sc_icon)
    try:
        addon_link.save_marker(mpath, Path(marker["addons"]), left, marker.get("variant", paths.variant), __version__, left_sc)
    except OSError as ex:
        print(f"[wask] 경고: 연결 기록을 갱신하지 못했습니다({ex})")
    if failure is not None:
        print(f"[wask] 연결을 지우다 멈췄습니다: {failure}")
        return 1
    if not links_missing:
        print(f"[wask] 연결 {removed}개를 지웠습니다" + (f"(건드리지 않은 것 {len(skipped)}개는 기록에 남겼습니다)" if skipped else ""))
    if sc_removed is not None:
        kept = len(left_sc["files"]) if left_sc else 0
        failed = len(sc_fail)
        print(f"[wask] 바로가기 {sc_removed}개를 지웠습니다" + (f"(기록에 남긴 것 {kept}개: 지우지 못한 것 {failed}개, 건드리지 않은 것 {kept - failed}개)" if kept else ""))
    if sc_fail:
        for p, ex in sc_fail[:5]:
            print(f"[wask]   지우지 못함: {p}: {ex}")
        print("[wask] 바로가기를 지우지 못한 것이 있습니다(읽기 전용 속성은 풀지 않습니다. 직접 지우거나 속성을 푼 뒤 다시 실행하세요)")
        return 1
    print("[wask] 프로그램까지 지우려면 `uv tool uninstall wow-ask` 를 실행하세요(이 명령을 먼저 실행해야 끊긴 연결이 남지 않습니다)")
    return 0


# ---------------------------------------------------------------- doctor
def _check(out: list, name: str, state: str, detail: str, fix: str | None = None) -> None:
    out.append({"name": name, "state": state, "detail": detail, **({"fix": fix} if fix else {})})


def _addon_link_checks(out: list, addons: Path, paths, installed: bool, marker, marker_problem) -> None:
    """정식 변형의 애드온 연결 점검(읽기만): `WowAsk` 1개와 슬롯 256개. 끊긴 연결, 다른 곳을 가리키는 것, 일부만 있는 경우를 가르고,
    설치 환경이면 연결 기록과 맞는지도 본다."""
    import wask.addon_link as al
    items = al.inspect_links(al.expected_entries(addons, paths))
    total = len(items)
    # 개발 체크아웃의 `wask install` 은 안내만 하고 끝나므로(종료 코드 2) 체크아웃의 정식 변형 연결은 install.ps1 로 만든다
    inst = "`wask install`" if installed else "`powershell -ExecutionPolicy Bypass -File tools" + chr(92) + "wowf_ask" + chr(92) + "install.ps1 -Variant prod`"
    uninst = "`wask uninstall`" if installed else "`tools" + chr(92) + "wowf_ask" + chr(92) + "uninstall.ps1`"
    by = {s: [(e, d) for e, st, d in items if st == s] for s in ("ok", "missing", "broken", "wrong", "external")}
    ok, ext = len(by["ok"]), len(by["external"])
    head = f"연결 {ok}/{total}" + (", WowAsk 는 링크가 아닌 폴더(CurseForge 등 다른 방법으로 설치됨)" if ext else "")
    parts = [head]
    if by["broken"]:
        parts.append(f"끊긴 연결 {len(by['broken'])}개(예: {by['broken'][0][1]})")
    if by["wrong"]:
        parts.append(f"다른 곳을 가리키거나 연결이 아닌 것 {len(by['wrong'])}개(예: {by['wrong'][0][1]})")
    if by["missing"] and ok + ext:
        parts.append(f"없음 {len(by['missing'])}개(예: {by['missing'][0][0].name})")
    if by["broken"]:
        state, fix = FAIL, f"게임을 끄고 {inst}(원본이 옮겨진 우리 연결은 다시 연결합니다). 연결을 걷어내려면 {uninst}"
    elif ok + ext == total:
        state, fix = OK, None
    elif ok + ext == 0 and not by["wrong"]:
        state, fix = WARN, inst.strip("`")
        parts = [f"연결 없음({addons})"]
    else:
        state, fix = WARN, f"게임을 끄고 {inst}(다른 것이 있으면 덮어쓰지 않고 멈추니 겹치는 폴더를 먼저 정리하세요)"
    detail = ", ".join(parts) if state != OK else head.replace("연결 ", "연결됨 ", 1) + f" → {paths.addon_dir} 와 {paths.slots_root}"
    _check(out, "애드온 연결", state, detail, fix)
    if not installed:
        return
    if marker_problem:
        _check(out, "연결 기록", WARN, marker_problem, f"기록 파일({al.marker_path(paths)})을 지우고 wask install")
        return
    live_ok = {e.name for e, _ in by["ok"]}
    if marker is None:
        if live_ok:
            _check(out, "연결 기록", WARN, f"기록이 없습니다: 연결 {len(live_ok)}개를 wask uninstall 이 지우지 못합니다", "wask install(같은 대상의 연결을 기록에 넣습니다)")
        return
    rec = al.marker_links(marker)
    bad = sorted(n for n, t in rec.items() if not (n in live_ok and al.expected_name(n) and al.same_path(t, al.expected_target(n, paths))))
    unrec = sorted(live_ok - set(rec))
    if not bad and not unrec:
        _check(out, "연결 기록", OK, f"기록 {len(rec)}개가 연결과 맞습니다")
    else:
        why = []
        if bad:
            why.append(f"기록에는 있으나 연결이 없거나 다른 것 {len(bad)}개(예: {bad[0]})")
        if unrec:
            why.append(f"연결은 있으나 기록에 없는 것 {len(unrec)}개(예: {unrec[0]})")
        _check(out, "연결 기록", WARN, "기록과 연결이 맞지 않습니다: " + ", ".join(why), "wask install(기록을 현재 연결에 맞춥니다)")


def doctor_checks(a) -> list:
    import wask.datapack as datapack
    import wask.slots as slots
    import wask.single_instance as single_instance
    out: list = []
    res = _resource_dir(a.resource_dir)
    try:
        paths = _paths(res, a.data_dir, getattr(a, "variant", None))
    except ValueError as ex:
        _check(out, "변형", FAIL, str(ex), "--variant prod 또는 dev, 환경 변수 WASK_VARIANT 도 같은 값만 받습니다")
        return out
    _check(out, "프로그램", OK, f"wask {__version__}, Python {sys.version.split()[0]}, {'설치 환경' if res is not None else '개발 체크아웃'} "
           f"({wask_paths.HERE})")
    import wask.service_info as service_info
    held = single_instance.held_by(paths.lock)         # 락 잠금을 시도해 판단한다(pid 로 묻지 않는다). 락 정보는 쥔 서비스가 적은 것이다
    live = service_info.read(paths) if held is not None else None
    if held is None:
        state = "실행 중 아님"
    else:
        who = f"{held.get('name') or '이름 모름'}, 변형 {held.get('variant') or '모름'}"
        state = f"실행 중({who}{', pid ' + str(held['pid']) if held.get('pid') else ''})"
        if held.get("variant") and held["variant"] != paths.variant:
            state += f" - 이 점검의 변형({paths.variant})과 다릅니다. 같은 저장소의 변형은 같은 쓰기 위치와 락을 씁니다"
    _check(out, "서비스", OK,
           f"{paths.service_name}(변형 {paths.variant}, 프레임 {paths.marker}, 쓰기 위치 {paths.write_root}), {state}")
    if res is not None:
        try:
            man = datapack.load_manifest(res)
        except datapack.DataPackError as ex:
            man = None
            _check(out, "데이터 팩", FAIL, str(ex), "프로그램을 다시 설치하세요: uv tool install --force wow-ask")
        if man is not None:
            pack = datapack.data_dir(res) / man["pack"]["file"]
            ok = pack.is_file() and pack.stat().st_size == man["pack"]["bytes"] and datapack.sha256_file(pack) == man["pack"]["sha256"]
            _check(out, "데이터 팩", OK if ok else FAIL,
                   f"스키마 {man['schema']['meta_schema']}, 데이터 버전 {wask_paths.resource_data_version(res)}"
                   + ("" if ok else ", 압축본이 매니페스트와 다릅니다"),
                   None if ok else "프로그램을 다시 설치하세요: uv tool install --force wow-ask")
            if man["schema"]["meta_schema"] not in datapack.DB_SCHEMAS:
                _check(out, "스키마", FAIL, datapack.schema_message(man["schema"]["meta_schema"]),
                       "프로그램과 데이터를 같은 버전으로 다시 설치하세요: uv tool install --force wow-ask")
            probs = datapack.verify_db(paths.db_path, man)
            if not paths.db_path.is_file():
                _check(out, "로컬 DB", WARN, f"아직 풀지 않음({paths.db_path})", "wask install")
            else:
                _check(out, "로컬 DB", FAIL if probs else OK, "; ".join(probs) if probs else f"풀림({paths.db_path})",
                       f"풀린 폴더({paths.db_path.parent})를 지우고 wask install" if probs else None)
    else:
        if not paths.db_path.is_file():
            _check(out, "로컬 DB", WARN, f"없음({paths.db_path})", "python -X utf8 tools/wowf_db/build.py (docs/14)")
        else:
            prob = datapack.schema_problem(paths.db_path)
            _check(out, "로컬 DB", FAIL if prob else OK, prob or f"스키마 {datapack.db_schema(paths.db_path)}({paths.db_path})",
                   "DB 를 다시 만드세요: python -X utf8 tools/wowf_db/build.py (docs/14)" if prob else None)
    n = sum(1 for k in range(1, slots.N_SLOTS + 1) if (paths.slots_root / slots.slot_name(k, paths.variant) / "Data.lua").is_file())
    _check(out, "슬롯", OK if n == slots.N_SLOTS else WARN, f"{n}/{slots.N_SLOTS} ({paths.slots_root})",
           None if n == slots.N_SLOTS else ("wask install" if res is not None else
                                            f"python -X utf8 -m wask.slots init --variant {paths.variant} --root {paths.slots_root}"))
    st, detail = datapack.api_catalog_status(paths.catalog)
    fix_api = ("프로그램을 다시 설치하세요: uv tool install --force wow-ask" if res is not None else
               "python -X utf8 -m wask.api_catalog build(tools/wowf_ask 에서, gh 필요) 또는 datapack/api/catalog.json 을 data/ask/api 로 복사")
    _check(out, "게임 API 사전", {"ok": OK, "missing": WARN, "mismatch": FAIL}[st], detail, None if st == "ok" else fix_api)
    import wask.addon_link as addon_link
    marker, marker_problem = None, None
    if res is not None and paths.variant == wask_paths.PROD:
        marker, marker_problem = _load_marker(addon_link, paths)
        saved = addon_link.marker_game_root(marker)
    else:
        saved = None
    game = Path(wask_paths.resolve_game_root(a.game_root, saved))
    addons = addon_link.addons_dir(game)
    if not addons.is_dir():
        _check(out, "애드온 연결", WARN, f"AddOns 폴더 없음({addons})", "wask doctor --game-root <게임 폴더>")
    else:
        if paths.variant == wask_paths.DEV:      # dev 애드온 WowAsk-dev 는 tools/addon_deploy.py 가 폴더와 TOC 를 만든다(하위 폴더 연결)
            folder = addons / "WowAsk-dev"
            if (folder / "WowAsk-dev.toc").is_file():
                _check(out, "애드온 연결", OK, f"배포됨({folder})")
            else:
                _check(out, "애드온 연결", WARN, f"WowAsk-dev 없음({folder})",
                       'powershell -File tools/wowf_ask/install.ps1 (또는 python -X utf8 tools/addon_deploy.py --variant dev --addons "<AddOns 폴더>")')
        else:
            _addon_link_checks(out, addons, paths, res is not None, marker, marker_problem)
    if res is not None and paths.variant == wask_paths.PROD and not marker_problem:
        import wask.shortcuts as shortcuts
        st, detail = shortcuts.inspect(addon_link.marker_shortcuts(marker), paths)
        _check(out, "바로가기", OK if st == "ok" else WARN, detail, None if st == "ok" else "wask install(바로가기를 다시 만듭니다. 남의 바로가기는 덮어쓰지 않습니다)")
    port = getattr(a, "port", None)
    if port is not None:       # 명시한 포트가 비어 있는지
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                _check(out, "대시보드 포트", WARN, f"{port} 사용 중({paths.service_name} 가 이미 떠 있거나 다른 프로그램)")
        except OSError:
            _check(out, "대시보드 포트", OK, f"{port} 비어 있음")
    elif live is not None:
        _check(out, "대시보드 포트", OK, f"{live.get('url') or '대시보드 꺼짐'} ({paths.service_name} 의 FE 전용 포트. 실행마다 바뀌는 것이 정상이다)")
    else:
        _check(out, "대시보드 포트", OK, "서비스가 떠 있지 않음. 시작하면 18000 부터(18000번대가 모두 점유되면 19000번대) 비어 있는 첫 포트를 쓰고, 주소는 시작 로그와 이 점검에 나온다")
    exe = shutil.which("claude")
    _check(out, "Claude CLI", OK if exe else WARN, exe or "PATH 에 없음", None if exe else "Claude Code CLI 를 설치하고 로그인하세요")
    return out


def cmd_doctor(a) -> int:
    out = doctor_checks(a)
    if a.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
    else:
        for c in out:
            print(f"{MARK[c['state']]} {c['name']}: {c['detail']}" + (f"\n     고치기: {c['fix']}" if c.get("fix") else ""))
        print("(이 출력에는 사용자 폴더 경로가 들어 있을 수 있습니다. 다른 곳에 붙여 넣기 전에 확인하세요)")
    return 1 if any(c["state"] == FAIL for c in out) else 0
