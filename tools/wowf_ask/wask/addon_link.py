"""게임 AddOns 폴더의 애드온 연결(Windows junction)과 그 기록(docs/36c 6절, 7절). `wask install`, `wask uninstall`, `wask doctor` 가 쓴다. 표준 라이브러리만.

정식 변형(prod)의 연결은 257개다: `WowAsk` → 설치 환경의 패키지 애드온 폴더(`Paths.addon_dir`), `WowAskSlot001`~`256` → `<쓰기 루트>/slots/WowAskSlotNNN`.
이 모듈은 계산과 파일 동작만 하고 출력하지 않는다(문구는 cli.py). 서비스 실행 경로(`wask serve`, 감사 훅이 걸리는 경로)는 이 모듈을 가져오지 않는다.

규칙 `[설계 판단]`:
- 만들 때는 덮어쓰지 않는다. 이미 다른 대상의 링크나 폴더·파일이 있으면 계획 단계에서 충돌로 잡히고 아무것도 만들지 않는다.
  예외: `WowAsk` 가 링크가 아닌 폴더이고 `WowAsk.toc` 가 있으면 CurseForge 등 다른 방법으로 설치된 애드온이라 그대로 두고(`external`) 슬롯만 연결한다.
- 만든 연결은 연결 기록(`<쓰기 루트>/addon-links.json`)에 이름과 대상으로 적는다. 제거는 이 기록에 있는 이름만, 그리고 지금 연결의 대상이 기록과 같고
  이 설치의 애드온 폴더·슬롯 폴더(경계가 맞는 정확한 경로)일 때만 링크 자체만 지운다. 기록에 없는 이름, 연결이 아닌 폴더, 남의 대상은 건드리지 않는다.
- 연결 기록은 파일 하나이고 임시 파일에 쓴 뒤 교체한다. 바로가기(`wask.shortcuts`)의 기록은 같은 파일의 `shortcuts` 항목이다(없어도 읽힌다).
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

import wask.slots as slots

MARKER_FILE = "addon-links.json"           # 연결 기록의 파일 이름(쓰기 루트 바로 아래)
MARKER_SCHEMA = 1
TASKLIST_TIMEOUT = 15                      # 초
ADDON_NAME = "WowAsk"                      # 정식 애드온 폴더 이름(docs/36c 14.2)
_SLOT_RE = re.compile(r"WowAskSlot([0-9]{3})")      # 아스키 숫자만(\d 는 전각·아랍인도 숫자도 받는다)
_REPARSE = 0x400                           # FILE_ATTRIBUTE_REPARSE_POINT(Windows junction·심볼릭 링크)


class LinkError(RuntimeError):
    """사용자에게 그대로 보일 수 있는 오류(경로 오류, 기록 손상 등)."""


# ---------------------------------------------------------------- 링크 기본 동작
def is_link(p) -> bool:
    """심볼릭 링크나 Windows junction 인가(lstat 속성으로 본다. os.path.isjunction 은 3.12+ 라 쓰지 않는다)."""
    try:
        st = os.lstat(p)
    except OSError:
        return False
    return Path(p).is_symlink() or bool(getattr(st, "st_file_attributes", 0) & _REPARSE)


def link_target(p) -> Path | None:
    try:
        return Path(os.readlink(p).removeprefix("\\\\?\\"))      # 긴 경로 접두 \\?\ 는 떼고 돌려준다(출력과 비교 모두 접두 없이)
    except OSError:
        return None


def _norm(x) -> str:
    return os.path.normcase(os.path.abspath(str(x)).removeprefix("\\\\?\\"))      # 긴 경로 접두 \\?\ 는 무시한다


def same_path(a, b) -> bool:
    return _norm(a) == _norm(b)


def make_link(link, target) -> None:
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(target), str(link))       # 관리자 권한이 필요 없는 디렉터리 junction
    else:
        os.symlink(target, link, target_is_directory=True)


def remove_link(p) -> None:
    """링크 자체만 지운다(대상은 그대로). 호출하는 쪽이 `is_link(p)` 를 먼저 확인한다."""
    if os.name == "nt":
        os.rmdir(p)
    else:
        os.unlink(p)


# ---------------------------------------------------------------- 게임 실행 확인, AddOns 폴더
def game_running(run=None) -> bool:
    """Wow.exe 가 실행 중이면 True(Windows). tasklist 는 콘솔 코드 페이지(한국어 Windows 는 cp949)로 출력하므로 바이트로 받아 줄 머리의
    이미지 이름(ASCII)만 찾는다. 해석하지 못하는 글자는 보지 않는다. 확인하지 못하면 OSError 를 올린다: tasklist 없음, 종료 코드가 0 이 아님, 시간 초과(15초),
    출력이 비어 있음(결과가 없어도 tasklist 는 안내 줄을 내므로 빈 출력은 정상이 아니다). 호출하는 쪽은 이를 "확인하지 못함"으로 멈춘다.
    `run` 은 시험이 프로세스 확인을 대신 주입하는 자리다(`subprocess.run` 과 같은 모양)."""
    if os.name != "nt":
        return False
    if run is None:
        import subprocess
        run = subprocess.run
    import subprocess
    try:
        r = run(["tasklist", "/FI", "IMAGENAME eq Wow.exe", "/NH"], capture_output=True, timeout=TASKLIST_TIMEOUT)
    except subprocess.TimeoutExpired as ex:
        raise OSError(f"tasklist 가 {TASKLIST_TIMEOUT}초 안에 끝나지 않았습니다") from ex
    if getattr(r, "returncode", 0) != 0:
        raise OSError(f"tasklist 종료 코드 {r.returncode}")
    if not (r.stdout or b"").strip():
        raise OSError("tasklist 출력이 비어 있습니다")
    return re.search(rb"(?im)^wow\.exe\s", r.stdout or b"") is not None


def is_addons_path(p) -> bool:
    """경로 끝이 `Interface\\AddOns` 인가(대소문자 무시)."""
    parts = [x.lower() for x in Path(p).parts]
    return len(parts) >= 2 and parts[-2:] == ["interface", "addons"]


def addons_dir(root) -> Path:
    """게임 루트의 `Interface\\AddOns`(계산만 한다). 루트로 `Interface\\AddOns` 폴더 자체를 줘도 받는다."""
    root = Path(root)
    return root if is_addons_path(root) else root / "Interface" / "AddOns"


def find_addons(game_root=None, saved=None, environ=None) -> Path:
    """AddOns 폴더: 게임 루트(`--game-root` → 저장된 값 → 환경 변수 → 기본 경로, wask_paths.resolve_game_root)의 `Interface\\AddOns`.
    폴더가 없으면 LinkError. 드라이브를 뒤지거나 레지스트리를 읽지 않는다."""
    from wask import wask_paths
    addons = addons_dir(wask_paths.resolve_game_root(game_root, saved, environ))
    if not addons.is_dir():
        raise LinkError(f"AddOns 폴더를 찾지 못했습니다: {addons}. 게임 폴더를 `--game-root <게임 폴더>`(또는 환경 변수 {wask_paths.ENV_GAME_ROOT})로 알려 주세요"
                        f"(기본 경로: {wask_paths.DEFAULT_GAME_ROOT})")
    return addons


# ---------------------------------------------------------------- 연결 목록
@dataclass(frozen=True)
class Entry:
    name: str
    link: Path          # AddOns 안의 이름
    target: Path        # 원본(패키지 애드온 폴더 또는 슬롯 폴더)


def expected_name(name: str) -> bool:
    """이 도구가 만드는 이름인가: `WowAsk` 또는 `WowAskSlot001`~`256`(정식 변형)."""
    if name == ADDON_NAME:
        return True
    m = _SLOT_RE.fullmatch(name)
    return bool(m) and 1 <= int(m.group(1)) <= slots.N_SLOTS


def expected_target(name: str, paths) -> Path:
    """이름이 가리켜야 하는 원본: `WowAsk` 는 패키지 애드온 폴더, 슬롯은 `<슬롯 루트>/<이름>`. 이름이 이 도구의 것이 아니면 ValueError."""
    if not expected_name(name):
        raise ValueError(name)
    return paths.addon_dir if name == ADDON_NAME else paths.slots_root / name


def expected_entries(addons: Path, paths) -> list:
    """정식 변형의 연결 257개(`WowAsk` 하나, 슬롯 256개)."""
    names = [ADDON_NAME] + [slots.slot_name(k, "prod") for k in range(1, slots.N_SLOTS + 1)]
    return [Entry(n, addons / n, expected_target(n, paths)) for n in names]


# ---------------------------------------------------------------- 연결 기록
def marker_path(paths) -> Path:
    return paths.write_root / MARKER_FILE


def _valid_marker(m) -> dict:
    if not isinstance(m, dict) or m.get("schema") != MARKER_SCHEMA or not isinstance(m.get("links"), list) \
            or not isinstance(m.get("addons"), str) or not m["addons"]:
        raise LinkError("연결 기록의 형식이 맞지 않습니다")
    seen = set()
    for x in m["links"]:
        if not isinstance(x, dict) or not isinstance(x.get("name"), str) or not isinstance(x.get("target"), str) or not x["target"] \
                or x["name"] in seen:
            raise LinkError("연결 기록의 항목이 맞지 않습니다")
        seen.add(x["name"])
    sc = m.get("shortcuts")          # 바로가기 기록(docs/36c 8절): 없는 이전 판의 기록도 읽는다
    if sc is not None:
        ok = isinstance(sc, dict) and isinstance(sc.get("icon"), str) and isinstance(sc.get("files"), list) and all(
            isinstance(x, dict) and all(isinstance(x.get(k), str) and x[k] for k in ("kind", "path", "folder", "target")) for x in sc["files"])
        if not ok:
            raise LinkError("연결 기록의 바로가기 항목이 맞지 않습니다")
    return m


def load_marker(path: Path) -> dict | None:
    """연결 기록(없으면 None). 읽지 못하거나 형식이 맞지 않으면 LinkError."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except OSError as ex:
        raise LinkError(f"연결 기록을 읽지 못했습니다({path}): {ex}") from ex
    try:
        return _valid_marker(json.loads(text))
    except ValueError as ex:
        raise LinkError(f"연결 기록이 손상되었습니다({path}): {ex}") from ex


def marker_links(marker: dict | None) -> dict:
    """기록의 이름 → 대상(문자열)."""
    return {x["name"]: x["target"] for x in marker["links"]} if marker else {}


def marker_game_root(marker: dict | None) -> str | None:
    """설치 때 확인한 게임 폴더(설정 파일이 생기기 전의 `저장된 값`). 기록의 AddOns 경로에서 `Interface\\AddOns` 를 뗀 것."""
    if not marker or not is_addons_path(marker["addons"]):
        return None
    return str(Path(*Path(marker["addons"]).parts[:-2]))     # `Interface\AddOns` 두 구간을 뗀다(경로 조합 검사가 .parent 연쇄를 막는다)


def marker_shortcuts(marker: dict | None) -> dict | None:
    """기록의 바로가기 항목(`wask.shortcuts` 가 만들고 읽는다). 없으면 None."""
    return marker.get("shortcuts") if marker else None


def save_marker(path: Path, addons: Path, links: dict, variant: str, version: str, shortcuts: dict | None = None) -> None:
    """연결 기록을 임시 파일에 쓴 뒤 교체한다. 연결과 바로가기가 모두 비면 기록을 지운다."""
    path = Path(path)
    if not links and not shortcuts:
        try:
            path.unlink()
        except FileNotFoundError:
            pass
        return
    body = {"schema": MARKER_SCHEMA, "tool": "wask", "version": version, "variant": variant, "addons": str(addons),
            "links": [{"name": n, "target": str(links[n])} for n in sorted(links)]}
    if shortcuts:
        body["shortcuts"] = shortcuts
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(body, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    os.replace(tmp, path)


# ---------------------------------------------------------------- 설치 계획
@dataclass(frozen=True)
class PlanItem:
    entry: Entry
    state: str          # new | same | stale | external | conflict
    detail: str = ""


def plan_install(entries, marker: dict | None) -> list:
    """각 연결의 현재 상태(읽기만 한다). new: 없음. same: 이미 같은 대상. stale: 기록에 있는 우리 연결인데 원본이 옮겨져 다시 연결해야 함.
    external: 링크가 아닌 `WowAsk` 폴더(CurseForge 등). conflict: 다른 것이 있어 덮어쓰지 않는다."""
    rec = marker_links(marker)
    out = []
    for e in entries:
        if not os.path.lexists(e.link):
            out.append(PlanItem(e, "new"))
        elif is_link(e.link):
            t = link_target(e.link)
            if t is not None and same_path(t, e.target):
                out.append(PlanItem(e, "same"))
            elif t is not None and e.name in rec and same_path(t, rec[e.name]):
                out.append(PlanItem(e, "stale", f"{e.link} -> {t}"))
            else:
                out.append(PlanItem(e, "conflict", f"이미 다른 링크가 있습니다: {e.link} -> {t}"))
        elif e.name == ADDON_NAME and e.link.is_dir() and (e.link / f"{ADDON_NAME}.toc").is_file():
            out.append(PlanItem(e, "external", f"링크가 아닌 폴더({e.link})"))
        else:
            out.append(PlanItem(e, "conflict", f"이미 다른 것이 있습니다(연결이 아닌 폴더·파일): {e.link}"))
    return out


def apply_install(items, on_made=None) -> int:
    """계획대로 연결을 만든다. new 는 만들고 stale 은 링크만 지운 뒤 다시 만든다. 만든 항목마다 on_made(entry) 를 부른다. 만든 개수."""
    made = 0
    for it in items:
        if it.state == "new":
            make_link(it.entry.link, it.entry.target)
        elif it.state == "stale":
            if not is_link(it.entry.link):          # 계획 뒤에 바뀌었다면 건드리지 않는다
                raise LinkError(f"계획 뒤에 바뀌어 다시 연결하지 않았습니다: {it.entry.link}")
            remove_link(it.entry.link)
            make_link(it.entry.link, it.entry.target)
        else:
            continue
        made += 1
        if on_made is not None:
            on_made(it.entry)
    return made


def merged_links(plan_items, marker: dict | None, made=()) -> dict:
    """설치 뒤의 기록: 기존 기록에 이번에 만든 연결(`made` 의 이름)과 이미 같은 대상으로 있던(same) 연결을 더한 것.
    같은 대상으로 이미 있던 연결은 이 도구가 만들 연결과 똑같은 것이라 기록에 넣는다(그래야 `wask uninstall` 이 지운다)."""
    links = marker_links(marker)
    made = set(made)
    for it in plan_items:
        if it.state == "external":          # 기록에 있던 `WowAsk` 가 이제 CurseForge 등의 실제 폴더이면 기록에서만 뺀다(폴더는 건드리지 않는다)
            links.pop(it.entry.name, None)
        elif it.state == "same" or (it.state in ("new", "stale") and it.entry.name in made):
            links[it.entry.name] = str(it.entry.target)
    return links


# ---------------------------------------------------------------- 제거 계획
@dataclass(frozen=True)
class RemoveItem:
    name: str
    link: Path
    state: str          # remove | absent | skip | forget(기록에서만 뺀다)
    detail: str = ""


def plan_uninstall(marker: dict, addons: Path, paths) -> list:
    """기록에 있는 연결만 본다. remove: 지운다. absent: 이미 없다(기록에서 뺀다). skip: 건드리지 않는다(이유를 단다).
    지우는 조건: 이 도구의 이름이고, 지금 AddOns 의 그 이름이 링크이며, 지금 대상이 기록과 같고, 그 대상이 이 설치의 애드온·슬롯 폴더(정확한 경로)다."""
    out = []
    for x in marker["links"]:
        name, rec = x["name"], x["target"]
        if not expected_name(name):          # 기록이 손으로 바뀌어도 이름으로 경로를 만들지 않는다(구분자·상위 폴더)
            out.append(RemoveItem(name, addons, "skip", "이 도구가 만드는 이름이 아니라 건드리지 않습니다"))
            continue
        link = addons / name
        if not os.path.lexists(link):
            out.append(RemoveItem(name, link, "absent"))
        elif not is_link(link):
            if name == ADDON_NAME and link.is_dir() and (link / f"{ADDON_NAME}.toc").is_file():
                out.append(RemoveItem(name, link, "forget", "링크가 아닌 폴더(CurseForge 등)라 건드리지 않고 기록에서만 뺍니다"))
            else:
                out.append(RemoveItem(name, link, "skip", "연결이 아닌 폴더·파일이라 건드리지 않습니다"))
        else:
            t = link_target(link)
            if t is None or not same_path(t, rec):
                out.append(RemoveItem(name, link, "skip", f"기록한 대상과 달라(남의 연결) 건드리지 않습니다: {link} -> {t}"))
            elif not same_path(rec, expected_target(name, paths)):
                out.append(RemoveItem(name, link, "skip", f"대상이 이 설치의 애드온·슬롯 폴더가 아니라 건드리지 않습니다: {link} -> {t}"))
            else:
                out.append(RemoveItem(name, link, "remove"))
    return out


def apply_uninstall(items) -> int:
    """remove 항목의 링크 자체만 지운다(대상은 그대로). 지운 개수. 지우기 직전에 링크인지 다시 확인한다."""
    n = 0
    for it in items:
        if it.state == "remove" and is_link(it.link):
            remove_link(it.link)
            n += 1
    return n


def done_names(items) -> set:
    """제거를 마친 이름: 이미 없던 것, 그리고 지금 AddOns 에서 사라진 것(지운 것)."""
    return {it.name for it in items if it.state in ("absent", "forget") or (it.state == "remove" and not os.path.lexists(it.link))}


def remaining_links(marker: dict, done: set) -> dict:
    """제거 뒤에 기록에 남길 연결: 마친 것은 빼고, 건너뛰었거나 지우지 못한 것은 남긴다."""
    return {n: t for n, t in marker_links(marker).items() if n not in done}


# ---------------------------------------------------------------- 점검(wask doctor, 읽기만)
def inspect_links(entries) -> list:
    """(Entry, state, detail): ok(원본을 가리키는 연결) | missing | broken(끊긴 연결) | wrong(다른 곳을 가리키거나 연결이 아님) | external(링크가 아닌 `WowAsk` 폴더)."""
    out = []
    for e in entries:
        if not os.path.lexists(e.link):
            out.append((e, "missing", ""))
        elif is_link(e.link):
            t = link_target(e.link)
            if not e.link.exists():
                out.append((e, "broken", f"{e.link} -> {t}"))
            elif t is not None and same_path(t, e.target):
                out.append((e, "ok", ""))
            else:
                out.append((e, "wrong", f"{e.link} -> {t}"))
        elif e.name == ADDON_NAME and e.link.is_dir() and (e.link / f"{ADDON_NAME}.toc").is_file():
            out.append((e, "external", f"링크가 아닌 폴더({e.link})"))
        else:
            out.append((e, "wrong", f"연결이 아닌 것({e.link})"))
    return out
