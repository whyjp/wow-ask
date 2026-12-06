"""`wask` 명령의 진입점(`pyproject.toml` 의 `[project.scripts]`, `python -m wask`). docs/36c 7절.

    wask --version
    wask doctor   [--resource-dir R] [--data-dir D] [--variant V] [--game-root G] [--port P] [--json]   읽기 전용 점검
    wask install  [--resource-dir R] [--data-dir D] [--variant V] [--dry-run]                          데이터 해제와 슬롯 만들기
    wask serve    [서비스 옵션 …]                                                         서비스 실행(옵션은 `wask serve --help`)

서비스는 변형이 둘이다(docs/36c 14.6): 정식 `WowAskService`(애드온 WowAsk)와 dev `WowAskService-dev`(애드온 WowAsk-dev). 설치 환경 배치의 기본은 정식,
개발 체크아웃 배치의 기본은 dev 이고 `--variant prod|dev` 또는 환경 변수 WASK_VARIANT 로 고른다. 둘은 슬롯·쓰기 위치·락이 달라 함께 뜰 수 있다(대시보드 포트는 변형과 무관하게 18000 부터 비어 있는 첫 포트다).

배치: wheel 로 설치한 환경은 읽기 자원(`wask/resources`)이 있어 설치 환경 배치이고, 개발 체크아웃(`tools/wowf_ask` 를 모듈 경로에 두고
`python -X utf8 -m wask …`)은 개발 배치다(wask_paths). `serve` 는 설치 환경에서 데이터를 먼저 풀고 `--resource-dir` 를 붙여 서비스를 부른다.
게임 폴더에 연결(junction)을 만들거나 바로가기를 만드는 단계는 이 명령에 아직 없다(36c 7절의 나머지는 P4).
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

COMMANDS = ("doctor", "install", "serve")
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
    sub = p.add_subparsers(dest="cmd", metavar="{doctor,install,serve}")
    d = sub.add_parser("doctor", help="읽기 전용 점검(버전, 데이터, 스키마, 슬롯, 애드온 연결, 포트, Claude CLI)")
    _layout_options(d)
    d.add_argument("--game-root", default=None, help="게임 클라이언트 루트(기본: 환경 변수 WOWF_GAME_ROOT, 그다음 기본 경로)")
    d.add_argument("--port", type=int, default=None,
                   help="이 포트가 비어 있는지 점검한다(기본: 떠 있는 서비스의 포트를 service.json 에서 읽는다. 포트는 18000 부터 비어 있는 첫 포트(18000번대가 모두 점유되면 19000번대)라 실행마다 바뀐다)")
    d.add_argument("--json", action="store_true", help="결과를 JSON 으로")
    i = sub.add_parser("install", help="데이터를 사용자 데이터 폴더에 풀고 슬롯 256개를 만든다")
    _layout_options(i)
    i.add_argument("--dry-run", action="store_true", help="할 일만 보이고 아무것도 쓰지 않는다")
    sub.add_parser("serve", add_help=False, help="서비스(WowAskService, dev 변형은 WowAskService-dev) 실행(옵션은 `wask serve --help`)")
    return p


def _layout_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("--resource-dir", default=None, help="읽기 자원 폴더(기본: 설치 환경이면 wask/resources, 개발 체크아웃이면 없음)")
    p.add_argument("--data-dir", default=None, help="쓰기 데이터 폴더(기본: 설치 환경은 %%LOCALAPPDATA%%\\wask, dev 변형은 %%LOCALAPPDATA%%\\wask-dev)")
    p.add_argument("--variant", choices=sorted(wask_paths.VARIANTS), default=None,
                   help="서비스 변형(기본: 환경 변수 WASK_VARIANT, 없으면 설치 환경은 prod, 개발 체크아웃은 dev)")


def main(argv: list | None = None) -> int:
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
    parser.print_help()
    return 0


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
def cmd_serve(rest: list) -> int:
    """서비스(wask.service.main)를 부른다. 먼저 서비스 파서로 인자를 검사한다(잘못된 인자면 아무것도 풀지 않고 같은 오류로 끝난다).
    설치 환경이면 `--resource-dir` 를 붙이고 데이터를 먼저 푼다. 풀지 못하거나 스키마가 맞지 않으면 안내를 보이고
    `--no-local` 로 시작한다(36c 4절). 삭제만 하는 실행(`--forget*`)은 풀지 않는다."""
    import wask.service as service
    rest = list(rest)
    sys.argv[0] = "wask serve"                       # 서비스 파서의 prog(도움말과 오류 문구)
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


# ---------------------------------------------------------------- install
def cmd_install(a) -> int:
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
    import wask.datapack as datapack
    import wask.slots as slots
    try:
        paths = _paths(res, a.data_dir, a.variant)
    except ValueError as ex:
        print(f"[wask] 오류: {ex}")
        return 2
    print(f"[wask] 서비스: {paths.service_name}(변형 {paths.variant})")
    print(f"[wask] 읽기 자원: {res}")
    print(f"[wask] 데이터 폴더: {paths.write_root}")
    print(f"[wask] 할 일: 로컬 DB 를 {paths.db_path.parent} 에 풀기, 슬롯 {slots.N_SLOTS}개를 {paths.slots_root} 에 만들기")
    if a.dry_run:
        print("[wask] --dry-run: 아무것도 쓰지 않았습니다")
        return 0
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
    print("[wask] 다음 할 일: 게임 AddOns 폴더의 애드온 연결과 바로가기 만들기는 이 명령에 아직 없습니다. "
          f"`wask doctor` 로 상태를 보고 `wask serve` 로 {paths.service_name} 를 시작합니다")
    return 0


# ---------------------------------------------------------------- doctor
def _check(out: list, name: str, state: str, detail: str, fix: str | None = None) -> None:
    out.append({"name": name, "state": state, "detail": detail, **({"fix": fix} if fix else {})})


def _addon_link_state(link: Path, want: Path) -> tuple:
    """AddOns 의 WowAsk 연결 상태(읽기만 한다)."""
    if not os.path.lexists(link):
        return WARN, f"연결 없음({link})"
    is_link = link.is_symlink() or bool(getattr(link, "is_junction", lambda: False)())
    if not link.exists():
        return FAIL, f"끊긴 연결({link})"
    real = os.path.normcase(os.path.realpath(link))
    if real == os.path.normcase(os.path.realpath(want)):
        return OK, f"연결됨 → {want}"
    return WARN, f"{'다른 곳을 가리키는 연결' if is_link else '연결이 아닌 폴더'}({link} → {real})"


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
    game = Path(wask_paths.resolve_game_root(a.game_root))
    addons = game / "Interface" / "AddOns"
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
            st, detail = _addon_link_state(addons / paths.addon_dir.name, paths.addon_dir)
            _check(out, "애드온 연결", st, detail, None if st == OK else "애드온 연결은 아직 wask install 에 없습니다(docs/36c 7절)")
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
        _check(out, "대시보드 포트", OK, f"서비스가 떠 있지 않음. 시작하면 18000 부터(18000번대가 모두 점유되면 19000번대) 비어 있는 첫 포트를 쓰고, 주소는 시작 로그와 이 점검에 나온다")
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
