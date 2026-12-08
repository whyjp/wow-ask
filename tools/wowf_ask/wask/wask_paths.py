"""경로 계층(docs/36c 5절, 공개 베타 P2). 런타임이 쓰는 경로는 전부 이 모듈에서 계산한다.

표준 라이브러리와 `wask.host`(역시 표준 라이브러리만)만 쓴다. 그 밖의 우리 모듈을 import 하지 않는다(어느 모듈에서든 가장 먼저 불러도 순환이 없다).

두 가지 배치(layout)를 같은 필드 이름으로 낸다.
- `Paths.dev(repo)`: 개발 체크아웃(`<repo>/data/ask/…`). 변형 기본은 dev(슬롯 `<repo>/dev/WowAskDevSlots`)이고 정식 변형의 슬롯은 `<repo>/dev/WowAskSlots` 다.
- `Paths.installed(resource_dir)`: 설치 환경. 읽기는 패키지 폴더(`resource_dir`), 쓰기는 사용자 데이터 폴더
  (Windows `%LOCALAPPDATA%\\wask\\`, macOS `~/Library/Application Support/wask/`). 쓰기 폴더는 `data_dir` 로 바꿀 수 있다(시험, 이동식 설치).
  패키지 안의 위치와 DB 를 풀어 놓는 일은 P3(36c 4절)이고, 여기서는 위치 규칙만 정한다 `[설계 판단]`.

변형(variant, docs/36c 14.6): 정식(`prod`, 서비스 `WowAskService`)과 dev(`dev`, `WowAskService-dev`)는 같은 PC 에서 동시에 떠도 서로 겹치지 않는다.
변형이 정하는 것은 프레임 표지, 대시보드 기본 포트, 슬롯 폴더, 사용자 데이터 폴더(설치 환경), 단일 실행 락의 위치, 빈 작업 폴더(sandbox)다.
기본 변형은 설치 환경 배치가 정식, 개발 체크아웃 배치가 dev 다(`resolve_variant`).

읽기 필드는 코드와 같이 오는 것(css, 대시보드, 위키, 애드온, 게임 API 사전, 로컬 DB)이고 서비스는 쓰지 않는다.
쓰기 필드는 캐시, 비용, 프로필, 로그, 슬롯, 샌드박스처럼 실행 중에 바뀌는 것이다.

OS 에 묶인 뿌리(사용자 데이터 폴더, 빈 작업 폴더)는 `wask.host` 가 정하고 이 모듈은 그 아래 이름만 붙인다.
사용자 데이터 폴더는 Windows 와 macOS 만 있다(그 밖의 OS 는 `NotImplementedError`). 개발 배치는 `user_data_root()` 를 부르지 않는다.
"""
from __future__ import annotations

import dataclasses
import importlib.util
import json
import os
import site
import sys
import sysconfig
from dataclasses import dataclass
from pathlib import Path

from wask.host import host_for

HERE = Path(__file__).resolve().parent            # 이 패키지 폴더(wask/)
CODE_DIR = HERE.parent                             # 코드 폴더(wask 의 부모). 개발 체크아웃은 tools/wowf_ask(dashboard/ 정적 파일, 시험, 개발·평가 도구), wheel 설치 환경은 site-packages
DEV_REPO = CODE_DIR.parent.parent                  # 개발 체크아웃의 저장소 루트(이 파일 기준)

PROFILE_ENV_VARS = ("LOCALAPPDATA", "APPDATA", "USERPROFILE", "HOMEPATH")     # 값에 사용자 이름이 든 환경 변수(로그에 경로를 적기 전에 이름으로 바꾼다, file_log.redact_home)
LEGACY_SANDBOX_DIR = "wowf_ask"                    # 개발 체크아웃 정식 변형의 샌드박스 폴더 이름(%LOCALAPPDATA% 아래)

DEFAULT_GAME_ROOT = r"C:\World of Warcraft\_forever_"
ENV_GAME_ROOT = "WOWF_GAME_ROOT"                   # wowf_db·bench 가 이미 쓰는 이름. 하나로 맞춘다(36c 5.3)
ENV_DATA_DIR = "WASK_DATA_DIR"                     # 쓰기 데이터 폴더 덮어쓰기
ENV_RESOURCE_DIR = "WASK_RESOURCE_DIR"             # 설치 환경 배치의 읽기 자원 폴더(없으면 개발 배치)
ENV_VARIANT = "WASK_VARIANT"                       # 변형(prod|dev) 덮어쓰기. 옵션 --variant 가 먼저다

# ---------------------------------------------------------------- 자식 프로세스에 주지 않는 환경 변수(docs/36c 10절)
# SSLKEYLOGFILE: 이 변수가 있으면 uv 가 관리하는 Python(OpenSSL 3.5.5, Windows)이 첫 HTTPS 연결에서 키 로그 파일을 열다가
# `OPENSSL_Uplink(...): no OPENSSL_Applink` 를 내고 프로세스가 종료 코드 1 로 죽는다. 와스크는 키 로그가 필요 없어 진입점에서 지운다.
UNSAFE_ENV = ("SSLKEYLOGFILE",)
# TLS 디버깅에 일부러 쓰는 사용자를 위한 끄는 스위치: 이 변수가 켜져 있으면(`0`·`false`·`no`·`off`·빈 값이 아니면) 위 변수를 지우지 않는다(그러면 위 오류가 날 수 있다).
# 지울지 말지의 판단은 `keep_unsafe_env` 한 곳이고 진입점(`cli.main`, `cli.main_gui`), 서비스(`app.spawn_service`), 트레이의 창 프로세스(`tray_app`)가 모두
# `scrub_process_env`·`child_env` 를 거쳐 같은 판단을 쓴다.
ENV_KEEP_SSLKEYLOGFILE = "WASK_KEEP_SSLKEYLOGFILE"
KEEP_OFF_VALUES = ("", "0", "false", "no", "off")           # 이 값이면 켜지 않은 것으로 본다(소문자로 비교)


def keep_unsafe_env(env=None) -> bool:
    """`ENV_KEEP_SSLKEYLOGFILE` 가 `env`(기본 `os.environ`)에 켜는 값으로 있으면 True. 이름은 대소문자를 가리지 않는다.
    끄는 값(= 지우기를 유지): 없음, 비어 있음·공백뿐, `0`, `false`, `no`, `off`(대소문자 무시). 그 밖의 값(예: `1`, `yes`)은 켠다."""
    env = os.environ if env is None else env
    want = ENV_KEEP_SSLKEYLOGFILE.upper()
    return any(str(k).upper() == want and str(v).strip().lower() not in KEEP_OFF_VALUES for k, v in env.items())


def scrub_process_env(env=None) -> list:
    """`UNSAFE_ENV` 를 환경에서 지우고 지운 이름 목록을 돌려준다(없으면 빈 목록). 기본은 이 프로세스의 `os.environ` 이라
    이후에 뜨는 모든 자식(서비스, MCP, claude)이 물려받지 않는다. 윈도우 환경 변수는 대소문자를 가리지 않으므로 이름도 그렇게 비교한다.
    `WASK_KEEP_SSLKEYLOGFILE` 가 켜져 있으면 아무것도 지우지 않는다(`keep_unsafe_env`)."""
    env = os.environ if env is None else env
    if keep_unsafe_env(env):
        return []
    bad = {n.upper() for n in UNSAFE_ENV}
    gone = [k for k in list(env) if str(k).upper() in bad]
    for k in gone:
        env.pop(k, None)
    return gone


def child_env(env=None) -> dict:
    """자식 프로세스에 줄 환경의 사본(`UNSAFE_ENV` 를 뺀 것, 단 `WASK_KEEP_SSLKEYLOGFILE` 가 켜져 있으면 그대로). 기본은 `os.environ`."""
    out = dict(os.environ if env is None else env)
    scrub_process_env(out)
    return out


# ---------------------------------------------------------------- 변형(docs/36c 14.2, 14.6)
PROD, DEV = "prod", "dev"
# 변형이 정하는 값의 표. 애드온 쪽 값(`wask.slots.VARIANTS`, 애드온 Core.lua)과 키가 같아야 하고 test_service_variant 가 대조한다.
#   service: 프로세스·콘솔 제목·로그에 보이는 이름. marker: 애드온이 General.log 에 쓰는 프레임 표지(서비스는 자기 표지만 읽는다).
#   app_dir: 설치 환경의 사용자 데이터 폴더 이름(%LOCALAPPDATA% 아래). 대시보드 포트는 변형별 번호가 없다(`wask.ports`: 18000 부터 비어 있는 첫 포트).
VARIANTS = {
    PROD: {"service": "WowAskService", "marker": "WFA|1|", "app_dir": "wask"},
    DEV: {"service": "WowAskService-dev", "marker": "WFD|1|", "app_dir": "wask-dev"},
}

DEFAULT_DATA_VERSION = "current"                   # 매니페스트가 없는 읽기 자원(시험의 패키지 사본)일 때 db\<버전>\ 폴더 이름

RESOURCES_DIR = HERE / "resources"                 # wheel 안 읽기 자원의 뿌리(pyproject 의 sources 가 css·대시보드·애드온·위키·데이터 팩을 여기로 옮긴다). 개발 체크아웃에는 없다
MANIFEST_REL = Path("data") / "manifest.json"      # 읽기 자원 안 데이터 팩 매니페스트(36c 4절)
DATA_VERSION_LEN = 12                              # 데이터 버전 = 풀린 DB 의 sha256 앞 12자(내용 주소, 36c 3.3.7)


# ---------------------------------------------------------------- 게임 폴더(36c 5.3)
def game_root_of_addons(addons) -> Path:
    """AddOns 폴더(`<게임 폴더>/Interface/AddOns`)에서 게임 폴더(설치가 서비스에 `--game-root` 로 넘기는 값)."""
    return Path(addons).parent.parent


def resolve_game_root(explicit: str | os.PathLike | None = None, saved: str | os.PathLike | None = None,
                      environ=None) -> str:
    """게임 클라이언트 루트. 명시한 값 → 설정에 저장된 값(설치 때 확인한 것, 설정 파일은 P4) → 환경 변수 WOWF_GAME_ROOT → 기본 경로.
    비어 있는 값은 건너뛴다. 게임 폴더는 읽기 전용이다."""
    env = os.environ if environ is None else environ
    for v in (explicit, saved, env.get(ENV_GAME_ROOT)):
        if v is not None and str(v).strip():
            return str(v)
    return DEFAULT_GAME_ROOT


# ---------------------------------------------------------------- 변형(docs/36c 14.6)
def check_variant(variant: str) -> str:
    if variant not in VARIANTS:
        raise ValueError(f"알 수 없는 변형: {variant!r} (prod 또는 dev)")
    return variant


def variant_source(explicit: str | None = None, layout: str = "dev", environ=None) -> tuple:
    """(서비스 변형, 출처). 명시한 값(--variant) → 환경 변수 WASK_VARIANT → 배치의 기본(설치 환경 `installed` 는 정식, 개발 체크아웃 `dev` 는 dev).
    출처는 "option" | "env" | "default". 비어 있는 값은 건너뛴다. 알 수 없는 값은 ValueError."""
    env = os.environ if environ is None else environ
    for v, src in ((explicit, "option"), (env.get(ENV_VARIANT), "env")):
        if v is not None and str(v).strip():
            return check_variant(str(v).strip().lower()), src
    return (PROD if layout == "installed" else DEV), "default"


def resolve_variant(explicit: str | None = None, layout: str = "dev", environ=None) -> str:
    """서비스 변형(`variant_source` 의 앞 값)."""
    return variant_source(explicit, layout, environ)[0]


def service_name(variant: str = PROD) -> str:
    """프로세스·콘솔 제목·로그에 보이는 서비스 이름(`WowAskService`, `WowAskService-dev`)."""
    return VARIANTS[check_variant(variant)]["service"]


def marker(variant: str = PROD) -> str:
    """이 변형이 읽는 프레임 표지(`WFA|1|`, `WFD|1|`). 상대 변형의 표지는 읽지 않는다."""
    return VARIANTS[check_variant(variant)]["marker"]


# ---------------------------------------------------------------- OS 경계
def user_data_root(platform: str | None = None, environ=None, variant: str = PROD) -> Path:
    """사용자 데이터 폴더(설치 환경의 쓰기 루트): `wask.host` 가 정한 뿌리 아래 변형의 앱 폴더(`wask`, dev 변형은 `wask-dev`).
    Windows `%LOCALAPPDATA%\\wask`(없으면 `~/AppData/Local/<폴더>`), macOS `$HOME/Library/Application Support/wask`.
    그 밖의 OS 는 NotImplementedError. `platform` 은 sys.platform 값(None 이면 이 프로세스의 OS)."""
    return host_for(platform).user_data_base(environ) / VARIANTS[check_variant(variant)]["app_dir"]


def local_appdata_dir(platform: str | None = None, environ=None) -> Path | None:
    """`%LOCALAPPDATA%` 의 값(Windows). 주어진 환경에 없거나 비어 있으면 None 이다(`user_data_root` 와 달리 홈 폴더로 대신하지 않는다).
    다른 프로그램의 설치 위치를 찾을 때 쓴다: 환경을 주입한 호출이 이 PC 의 실제 폴더를 보지 않게 한다. Windows 가 아니면 `NotImplementedError`."""
    plat = sys.platform if platform is None else platform
    env = os.environ if environ is None else environ
    if plat != "win32":
        raise NotImplementedError(f"%LOCALAPPDATA% 는 이 OS({plat})에 없습니다(Windows 만 구현)")
    base = env.get("LOCALAPPDATA")
    return Path(base) if base else None


CLAUDE_RUNTIME_DIR = ("wask-runtime", "claude")   # 첫 실행 때 받은 공식 claude 의 폴더(정식·dev 변형이 한 벌을 같이 쓴다, docs/36g 5.3)
ENV_CLAUDE_RUNTIME_DIR = "WASK_CLAUDE_RUNTIME_DIR"  # 받은 claude 폴더 덮어쓰기(사용자가 다른 드라이브로 옮길 때)


def claude_runtime_root(environ=None, platform: str | None = None) -> Path | None:
    """받은 공식 claude 를 두는 폴더: `WASK_CLAUDE_RUNTIME_DIR` 가 있으면 그 값, 없으면 `%LOCALAPPDATA%\\wask-runtime\\claude`.
    주입한 환경에 둘 다 없으면 None(받은 claude 를 찾지 않는다). Windows 가 아니면 None(다른 OS 는 아직 받기를 지원하지 않는다). 계산만 한다."""
    env = os.environ if environ is None else environ
    over = env.get(ENV_CLAUDE_RUNTIME_DIR)
    if over:
        return Path(over)
    try:
        base = local_appdata_dir(platform, env)
    except NotImplementedError:
        return None
    return base.joinpath(*CLAUDE_RUNTIME_DIR) if base else None


def checkout_sandbox_dir(write_root: str | os.PathLike, variant: str = DEV, environ=None, platform: str | None = None) -> Path:
    """개발 체크아웃이 쓰는 빈 작업 폴더: dev 변형은 `<뿌리>\\wask-dev\\sandbox-<쓰기 루트 해시 8자>`, 정식 변형은
    `<뿌리>\\wowf_ask\\sandbox-<해시>`. 뿌리는 `Host.sandbox_base`(Windows `%LOCALAPPDATA%`, 없으면 TEMP, 그것도 없으면 '.'. macOS `$TMPDIR`, 없으면 `/tmp`).
    저장소 안에 두지 않는다: claude CLI 는 작업 폴더의 상위 폴더에서도 CLAUDE.md 와 .claude 를 읽으므로 저장소 아래 폴더는 비어 있지 않다.
    쓰기 루트(저장소 또는 --data-dir)마다 폴더가 달라 체크아웃(워크트리) 둘이 같은 폴더를 쓰지 않는다. 계산만 하고 만들지 않는다."""
    import hashlib
    tag = hashlib.sha1(os.path.normcase(os.path.abspath(str(write_root))).encode("utf-8", "replace")).hexdigest()[:8]
    top = LEGACY_SANDBOX_DIR if check_variant(variant) == PROD else VARIANTS[variant]["app_dir"]
    return host_for(platform).sandbox_base(environ) / top / f"sandbox-{tag}"


def legacy_sandbox_dir(environ=None, platform: str | None = None) -> Path:
    """서비스를 시작하지 않은 프로세스(평가·하네스)의 빈 작업 폴더(`active()` 의 기본): `<뿌리>\\wowf_ask\\sandbox`.
    뿌리는 `checkout_sandbox_dir` 와 같다(`Host.sandbox_base`). 계산만 하고 만들지 않는다."""
    return host_for(platform).sandbox_base(environ) / LEGACY_SANDBOX_DIR / "sandbox"


def mcp_python() -> str:
    """MCP 자식을 띄울 인터프리터. 기본은 `sys.executable` 그대로. GUI 서브시스템 인터프리터(`pythonw.exe`)이고
    옆에 `python.exe` 가 있으면 그것을 쓴다(stdio MCP 서버는 콘솔 서브시스템이어야 한다, 36c 5.1 `[미검증]`)."""
    exe = sys.executable
    p = Path(exe)
    if p.name.lower() == "pythonw.exe":
        sib = p.with_name("python.exe")
        if sib.is_file():
            return str(sib)
    return exe


MCP_SERVERS = ("state_mcp", "local_mcp", "game_mcp", "wiki_mcp", "wowdb_proxy_mcp", "wowweb_mcp")   # MCP 자식 모듈(패키지 `wask` 안)


def mcp_module(name: str) -> str:
    """MCP 자식의 모듈 이름: `wask.<name>`. 자식은 `python -m <모듈>` 로 실행한다."""
    return f"wask.{name}"


def mcp_available(name: str) -> bool:
    """이 환경에 MCP 자식 모듈이 있는가(서버 파일이 있는지 보던 확인). 모듈을 실행하지 않고 찾기만 한다."""
    try:
        return importlib.util.find_spec(mcp_module(name)) is not None
    except (ImportError, ValueError):
        return False


def mcp_source(name: str) -> str:
    """MCP 자식 모듈의 소스 원문(서버가 어떤 인자와 도구를 아는지 문자열로 확인할 때). 못 읽으면 빈 문자열이다.
    개발 체크아웃과 wheel 설치 환경에서 같은 방식으로 읽는다(`CODE_DIR/<name>.py` 파일에 기대지 않는다)."""
    try:
        spec = importlib.util.find_spec(mcp_module(name))
        text = spec.loader.get_source(mcp_module(name)) if spec is not None and spec.loader is not None else None
    except (ImportError, ValueError, OSError):
        return ""
    return text or ""


def _is_site_dir(path: Path) -> bool:
    """path 가 이 인터프리터의 site-packages(설치한 패키지가 놓이는 폴더)인가."""
    cands = {sysconfig.get_paths().get(k) for k in ("purelib", "platlib")}
    try:
        cands.add(site.getusersitepackages())
    except Exception:   # noqa: BLE001
        pass
    norm = lambda x: os.path.normcase(os.path.realpath(str(x)))     # noqa: E731
    return norm(path) in {norm(c) for c in cands if c}


def mcp_env() -> dict:
    """MCP 자식에 줄 환경 변수. 코드 폴더가 site-packages 이면(wheel 설치 환경) 자식도 `wask` 를 찾으므로 비어 있다.
    개발 체크아웃(코드 폴더가 저장소의 `tools/wowf_ask`)에서는 자식의 모듈 경로에 코드 폴더를 더한다(`PYTHONPATH`)."""
    return {} if _is_site_dir(CODE_DIR) else {"PYTHONPATH": str(CODE_DIR)}


def mcp_command(name: str, *args) -> dict:
    """MCP 자식 실행 설정 `{"command", "args"[, "env"]}` 를 만드는 한 곳(36c 5.1). 자식은 `python -m wask.<name>` 로 뜬다."""
    cfg = {"command": mcp_python(), "args": ["-m", mcp_module(name), *[str(a) for a in args]]}
    env = mcp_env()
    if env:
        cfg["env"] = env
    return cfg


def wowf_db_dir() -> Path:
    """`tools/wowf_db/` 의 파일을 경로로 읽는 곳(localdb 의 quest_alts, 개발 전용 npc_names 의 client_wdb). wheel 에는 `quest_alts.py`
    하나만 `wask/resources/wowf_db/` 로 실린다(36c 3.3.7). 그 폴더가 있으면 그것, 없으면(개발 체크아웃) 저장소의 `tools/wowf_db/`."""
    packaged = RESOURCES_DIR / "wowf_db"
    return packaged if packaged.is_dir() else CODE_DIR.parent / "wowf_db"


def packaged_resource_dir() -> Path | None:
    """wheel 로 설치된 환경의 읽기 자원 폴더(`wask/resources`). 데이터 팩 매니페스트가 있어야 설치 환경으로 본다. 개발 체크아웃은 None."""
    return RESOURCES_DIR if (RESOURCES_DIR / MANIFEST_REL).is_file() else None


def resource_data_version(resource_dir: str | os.PathLike) -> str:
    """읽기 자원의 데이터 버전: 매니페스트의 풀린 DB sha256 앞 12자. 매니페스트가 없거나 읽지 못하면 `current`.
    같은 데이터는 같은 폴더 이름이 되어 다시 풀지 않고, 다른 데이터는 다른 폴더라 이전 버전과 섞이지 않는다."""
    try:
        man = json.loads((Path(resource_dir) / MANIFEST_REL).read_text(encoding="utf-8"))
        sha = man["db"]["sha256"]
    except (OSError, ValueError, KeyError, TypeError):
        return DEFAULT_DATA_VERSION
    if isinstance(sha, str) and len(sha) >= DATA_VERSION_LEN and all(c in "0123456789abcdef" for c in sha[:DATA_VERSION_LEN]):
        return sha[:DATA_VERSION_LEN]
    return DEFAULT_DATA_VERSION


# ---------------------------------------------------------------- Paths
@dataclass(frozen=True)
class Paths:
    """모든 경로의 단일 원천. 필드는 읽기(코드와 같이 오는 것)와 쓰기(실행 중 바뀌는 것)로 나뉜다. 만들기만 하고 폴더를 만들지 않는다."""
    mode: str                          # "dev" | "installed"
    variant: str                       # "prod" | "dev": 서비스 변형(표지, 포트, 슬롯, 락, sandbox 가 달라진다)
    base_dir: Path                     # 상대 경로 옵션(--cache 등)의 기준: 개발은 저장소 루트, 설치 환경은 쓰기 루트
    # ---- 읽기 자원
    code_dir: Path                     # 모듈 폴더
    dashboard_dir: Path                # 대시보드 정적 파일
    css_dir: Path                      # 와스크 CSS(docs/35)
    wiki_dir: Path                     # LLM 위키
    addon_dir: Path                    # WowAsk 애드온 소스(junction 대상, P4)
    api_dir: Path                      # 게임 API 사전 폴더
    catalog: Path                      # 게임 API 사전. 설치 환경은 <resource>/data/api/catalog.json, 개발 배치는 api_dir/catalog.json(없으면 저장소의 datapack/api/catalog.json)
    db_path: Path                      # local.sqlite(서비스는 mode=ro 로만 연다)
    # ---- 쓰기 데이터
    write_root: Path                   # 쓰기 데이터의 루트(개발은 저장소 루트, 설치 환경은 사용자 데이터 폴더)
    ask_dir: Path
    cache: Path
    costs: Path
    persona: Path
    settings: Path                     # 설정 저장소 settings.json(wask.settings_store)
    audit: Path                        # 쓰기 API 감사 로그 audit.jsonl(wask.audit_log)
    rpc_dir: Path
    rpc_cache: Path
    profiles_dir: Path
    threads_dir: Path
    entities_cache: Path
    names_ko: Path
    history: Path
    queries: Path
    icons_dir: Path
    slots_root: Path
    sandbox_dir: Path
    wowf_io_cache: Path
    collect_dir: Path | None           # 수집(개발 전용). 설치 환경에서는 None = 쓰지 않는다(36c 5.2, P2 결정)
    collected_dir: Path | None         # 수집 사이드카 폴더(data/db/collected)
    lock: Path                         # 단일 실행 락(같은 쓰기 위치를 쓰는 서비스는 하나만 뜬다, wask.single_instance)

    # ---- 파생
    @property
    def service_name(self) -> str:
        return service_name(self.variant)

    @property
    def marker(self) -> str:
        return marker(self.variant)

    @property
    def info_file(self) -> Path:
        """서비스 상태 파일(`wask.service_info`): 락 파일 옆의 service.json. FE 가 실행마다 바뀌는 대시보드 포트를 여기서 읽는다."""
        return self.lock.with_name("service.json")

    # ---- 앱 셸(창, 파일 로그, docs/36c 10절)이 쓰는 위치. 설치 환경은 쓰기 루트 바로 아래(`%LOCALAPPDATA%\wask\logs` 등),
    # 개발 체크아웃은 저장소 루트를 어지럽히지 않도록 `ask_dir`(`data/ask`) 아래다.
    @property
    def shell_dir(self) -> Path:
        return self.write_root if self.mode == "installed" else self.ask_dir

    @property
    def log_dir(self) -> Path:
        return self.shell_dir / "logs"

    # 로그는 프로세스의 역할마다 한 파일이다(docs/36c 10.3). 파일 이름은 여기 한 곳에서만 정한다.
    @property
    def tray_log(self) -> Path:
        """트레이 프로세스(`waskw`·`wask app` 의 기본 동작)."""
        return self.log_dir / "tray.log"

    @property
    def window_log(self) -> Path:
        """창 프로세스(`--window-only`, 트레이가 띄운다)."""
        return self.log_dir / "window.log"

    @property
    def install_log(self) -> Path:
        """`wask install` 의 출력."""
        return self.log_dir / "install.log"

    @property
    def service_log(self) -> Path:
        """서비스(`wask serve` 분리 프로세스)의 출력."""
        return self.log_dir / "service.log"

    @property
    def webview_dir(self) -> Path:
        """pywebview 의 `storage_path`(`localStorage`, 쿠키). 포트가 같아야 값이 이어진다."""
        return self.shell_dir / "webview"

    @property
    def edge_profile_dir(self) -> Path:
        """`msedge --app` 폴백의 전용 사용자 프로필."""
        return self.shell_dir / "edge-profile"

    @property
    def window_file(self) -> Path:
        """창 크기·위치(`window.json`)."""
        return self.shell_dir / "window.json"

    @property
    def app_info_file(self) -> Path:
        """지금 열려 있는 창 프로세스의 정보(`app.json`): 두 번째 실행이 기존 창을 앞으로 가져오는 데 쓴다."""
        return self.shell_dir / "app.json"

    @property
    def icon_file(self) -> Path:
        """창 아이콘(`.ico`). 설치 때 복사된 것이 있을 때만 쓴다."""
        return self.shell_dir / "wask.ico"

    @property
    def collect_enabled(self) -> bool:
        return self.collect_dir is not None

    def resolve(self, p: str | os.PathLike | None, default: Path | None = None) -> Path | None:
        """옵션으로 받은 경로: 없으면 default, 상대 경로는 base_dir 기준."""
        if not p:
            return default
        pp = Path(p)
        return pp if pp.is_absolute() else self.base_dir / pp

    def mcp_command(self, name: str, *args) -> dict:
        return mcp_command(name, *args)

    def wowf_io_args(self) -> list:
        """local_mcp 자식에 줄 `--wowf-io-cache` 인자. 자식의 기본 위치(개발 체크아웃)와 같으면 비워서 개발 배치의 argv 를 바꾸지 않는다."""
        return [] if self.wowf_io_cache == _default_wowf_io() else ["--wowf-io-cache", str(self.wowf_io_cache)]

    def writable_roots(self) -> list:
        """서비스가 쓸 수 있는 폴더 목록(시험과 점검용)."""
        roots = [self.write_root, self.sandbox_dir, self.slots_root, self.wowf_io_cache, self.ask_dir]
        roots += [p for p in (self.collect_dir, self.collected_dir) if p is not None]
        return roots

    # ---- 만들기
    @staticmethod
    def dev(repo: str | os.PathLike | None = None, data_dir: str | os.PathLike | None = None, variant: str = DEV) -> "Paths":
        """개발 체크아웃 배치(기본). repo 기본값은 이 파일이 있는 저장소. data_dir 을 주면 쓰기만 그 폴더로 옮긴다
        (읽기는 그대로, 수집은 끈다). variant 는 슬롯 폴더(정식 `dev/WowAskSlots`, dev `dev/WowAskDevSlots`)와 빈 작업 폴더를 정한다.
        정식 변형의 나머지 위치는 `<repo>/data/ask/…` 다."""
        check_variant(variant)
        code_root = DEV_REPO                       # css, 애드온처럼 코드와 같이 오는 것은 이 파일 기준(--repo 와 무관, 지금과 같다)
        r = Path(repo) if repo is not None else DEV_REPO
        api = r / "data" / "ask" / "api"
        db = r / "data" / "db" / "local.sqlite"
        built = api / "catalog.json"               # 개발 체크아웃에서 api_catalog build 로 만든 사전(갱신용). 없으면 저장소에 추적하는 사전(wheel 과 같은 것)
        catalog = built if built.is_file() else code_root / "datapack" / "api" / "catalog.json"
        read = dict(code_dir=CODE_DIR, dashboard_dir=CODE_DIR / "dashboard", css_dir=code_root / "css", wiki_dir=r / "wiki",
                    addon_dir=code_root / "dev" / "WowAsk", api_dir=api, catalog=catalog, db_path=db)
        if data_dir is not None:
            w = _user_write_layout(Path(data_dir))
            if variant == DEV:                           # 쓰기 폴더마다 다른 작업 폴더(저장소 밖). 정식은 쓰기 폴더 아래 sandbox 그대로
                w["sandbox_dir"] = checkout_sandbox_dir(Path(data_dir), variant)
            return Paths(mode="dev", variant=variant, base_dir=Path(data_dir), **read, **w)
        ask = r / "data" / "ask"
        write = dict(
            write_root=r, ask_dir=ask, cache=ask / "cache.json", costs=ask / "costs.jsonl", persona=ask / "persona.json", settings=ask / "settings.json", audit=ask / "audit.jsonl",
            rpc_dir=ask / "rpc", rpc_cache=ask / "rpc_cache.json", profiles_dir=ask / "profiles", threads_dir=ask / "threads",
            entities_cache=ask / "entities_cache.json", names_ko=ask / "names_ko.json", history=ask / "history.jsonl",
            queries=ask / "queries.jsonl", icons_dir=ask / "icons",
            slots_root=r / "dev" / ("WowAskDevSlots" if variant == DEV else "WowAskSlots"),
            sandbox_dir=checkout_sandbox_dir(r, variant),
            wowf_io_cache=r / "data" / "cache" / "wowf_io",
            collect_dir=ask / "collect", collected_dir=r / "data" / "db" / "collected", lock=ask / "service.lock")
        return Paths(mode="dev", variant=variant, base_dir=r, **read, **write)

    @staticmethod
    def installed(resource_dir: str | os.PathLike, data_dir: str | os.PathLike | None = None,
                  data_version: str | None = None, variant: str = PROD) -> "Paths":
        """설치 환경 배치. 읽기: resource_dir 아래 `css/`, `dashboard/`, `addon/WowAsk/`, `data/wiki/`, `data/api/`. 쓰기: data_dir(기본은 OS 의 사용자 데이터 폴더).
        로컬 DB 는 패키지 밖 `<쓰기 루트>/db/<data_version>/local.sqlite` 에 풀어 둔 것을 읽는다(36c 4절, 풀기는 wask.datapack).
        data_version 을 주지 않으면 resource_dir 의 매니페스트에서 정한다(`resource_data_version()`). wheel 의 resource_dir 은 `wask/resources` 다(36c 3.3.7)."""
        check_variant(variant)
        res = Path(resource_dir)
        root = Path(data_dir) if data_dir is not None else user_data_root(variant=variant)
        ver = data_version if data_version is not None else resource_data_version(res)
        api = res / "data" / "api"
        read = dict(code_dir=CODE_DIR, dashboard_dir=res / "dashboard", css_dir=res / "css", wiki_dir=res / "data" / "wiki",
                    addon_dir=res / "addon" / "WowAsk", api_dir=api, catalog=api / "catalog.json",
                    db_path=root / "db" / ver / "local.sqlite")
        return Paths(mode="installed", variant=variant, base_dir=root, **read, **_user_write_layout(root))

    @staticmethod
    def from_options(repo=None, resource_dir=None, data_dir=None, environ=None, variant=None) -> "Paths":
        """서비스 옵션과 환경 변수에서: resource_dir(옵션 또는 WASK_RESOURCE_DIR)가 있으면 설치 환경, 없으면 개발 체크아웃.
        data_dir 은 옵션 또는 WASK_DATA_DIR. variant 는 옵션 또는 WASK_VARIANT, 없으면 설치 환경은 정식, 개발 체크아웃은 dev(`resolve_variant`)."""
        env = os.environ if environ is None else environ
        res = resource_dir or env.get(ENV_RESOURCE_DIR) or None
        data = data_dir or env.get(ENV_DATA_DIR) or None
        v = resolve_variant(variant, "installed" if res else "dev", env)
        if res:
            return Paths.installed(res, data, variant=v)
        return Paths.dev(repo, data, variant=v)


def _user_write_layout(root: Path) -> dict:
    ask = root / "ask"
    return dict(
        write_root=root, ask_dir=ask, cache=ask / "cache.json", costs=ask / "costs.jsonl", persona=ask / "persona.json", settings=ask / "settings.json", audit=ask / "audit.jsonl",
        rpc_dir=ask / "rpc", rpc_cache=ask / "rpc_cache.json", profiles_dir=ask / "profiles", threads_dir=ask / "threads",
        entities_cache=ask / "entities_cache.json", names_ko=ask / "names_ko.json", history=ask / "history.jsonl",
        queries=ask / "queries.jsonl", icons_dir=ask / "icons", slots_root=root / "slots", sandbox_dir=root / "sandbox",
        wowf_io_cache=root / "cache" / "wowf_io", collect_dir=None, collected_dir=None, lock=root / "service.lock")


def _default_wowf_io() -> Path:
    """local_mcp 자식이 인자 없이 쓰는 위치(개발 체크아웃의 data/cache/wowf_io)."""
    return DEV_REPO / "data" / "cache" / "wowf_io"


# ---------------------------------------------------------------- 프로세스의 현재 배치
_active: Paths | None = None


def active() -> Paths:
    """이 프로세스의 현재 배치. 서비스가 시작할 때 `activate` 로 정한다. 정하지 않았으면(평가·하네스) 개발 체크아웃 정식 배치다
    (슬롯 `dev/WowAskSlots`, 빈 작업 폴더 `%LOCALAPPDATA%\\wowf_ask\\sandbox`). 경로를 인자로 받을 수 없는 곳(실행기의 작업 폴더 등)만 쓴다."""
    if _active is not None:
        return _active
    return dataclasses.replace(Paths.dev(variant=PROD), sandbox_dir=legacy_sandbox_dir())


def activate(paths: Paths | None) -> None:
    global _active
    _active = paths
