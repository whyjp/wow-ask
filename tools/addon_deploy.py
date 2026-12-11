"""애드온 로컬 배포: 저장소 소스 `dev/WowAsk` 를 정식(`WowAsk`) 또는 dev(`WowAsk-dev`) 이름으로 AddOns 폴더에 놓는다(docs/36c 14절).

    python -X utf8 tools/addon_deploy.py --variant dev --addons <AddOns 폴더> [--mode link|copy] [--slots-root <폴더>] [--no-slots]
    python -X utf8 tools/addon_deploy.py --variant dev --addons <AddOns 폴더> --remove

- dev: `<AddOns>/WowAsk-dev/` 를 만들고 `WowAsk-dev.toc` 를 새로 쓴다(제목·저장 변수·아이콘 경로를 dev 값으로, CurseForge Project ID 줄은 뺀다).
  하위 폴더(`Core`, `UI` 등, `tests` 제외)는 link 방식이면 소스로 연결하고(Windows junction, 그 밖은 심볼릭 링크), copy 방식이면 복사한다.
  Lua 파일은 소스 그대로다. 이름은 애드온이 폴더 이름(`...`)에서 정한다.
- 정식: link 방식이면 `<AddOns>/WowAsk` 를 소스 폴더로 연결하고, copy 방식이면 `tests`·`README.md` 를 뺀 사본을 만든다.
- 슬롯: `--slots-root`(기본 `dev/WowAskSlots` 또는 `dev/WowAskDevSlots`)에 변형의 슬롯 256개를 만들고(`wask.slots`) AddOns 에 연결·복사한다.
- 이미 같은 이름이 다른 대상(다른 링크, 이 스크립트가 만들지 않은 폴더)으로 있으면 덮어쓰지 않고 멈춘다. 게임이 실행 중이면 멈춘다.
- 표준 라이브러리만 쓴다.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SRC = REPO / "dev" / "WowAsk"
MARK = ".wowask-deploy.json"           # 이 스크립트가 만든 폴더의 표시(어느 변형, 어느 소스)
SKIP = {"tests", "README.md", "__pycache__"}

VARIANTS = {
    "prod": {"folder": "WowAsk", "global": "WowAsk", "title_suffix": "", "slots_dir": "WowAskSlots"},
    "dev": {"folder": "WowAsk-dev", "global": "WowAskDev", "title_suffix": " (dev)", "slots_dir": "WowAskDevSlots"},
}


class DeployError(RuntimeError):
    pass


def names(variant: str) -> dict:
    """변형의 이름 표(docs/36c 14.2). 애드온 Core.lua 의 규칙과 같다(test_addon_deploy 가 대조한다)."""
    v = VARIANTS[variant]
    g = v["global"]
    return {"folder": v["folder"], "toc": v["folder"] + ".toc", "global": g, "sv": g + "DB",
            "slot_prefix": g + "Slot", "slot_data": g + "SlotData", "slots_dir": v["slots_dir"]}


def make_toc(src_text: str, variant: str) -> str:
    """소스 TOC 를 변형의 TOC 로 바꾼다. 정식은 그대로. dev 는 제목에 꼬리, 저장 변수 이름, 아이콘 폴더, Project ID 줄 제거."""
    if variant == "prod":
        return src_text
    n = names(variant)
    out = []
    for line in src_text.splitlines(keepends=True):
        body = line.rstrip("\r\n")
        eol = line[len(body):]
        if body.startswith("## X-Curse-"):
            continue
        if body.startswith("## Title:") or body.startswith("## Title-"):
            body += VARIANTS[variant]["title_suffix"]
        elif body.startswith("## SavedVariables:"):
            body = "## SavedVariables: " + n["sv"]
        elif body.startswith("## IconTexture:"):
            body = body.replace("\\AddOns\\WowAsk\\", "\\AddOns\\" + n["folder"] + "\\")
        out.append(body + eol)
    return "".join(out)


# ---------------------------------------------------------------- 링크
_REPARSE = 0x400   # FILE_ATTRIBUTE_REPARSE_POINT(Windows junction·심볼릭 링크)


def is_link(p: Path) -> bool:
    """심볼릭 링크나 Windows junction 인가. os.path.isjunction(3.12+) 없이 lstat 속성으로 본다(requires-python >=3.11)."""
    try:
        st = os.lstat(p)
    except OSError:
        return False
    return p.is_symlink() or bool(getattr(st, "st_file_attributes", 0) & _REPARSE)


def _norm(x) -> str:
    return os.path.normcase(os.path.abspath(str(x)).removeprefix("\\\\?\\"))   # 긴 경로 접두 \\?\ 무시


def under(p: Path, root: Path) -> bool:
    """p 가 root 이거나 그 아래인가(대소문자·긴 경로 접두 무시)."""
    a, b = _norm(p), _norm(root)
    return a == b or a.startswith(b.rstrip(os.sep) + os.sep)


def link_target(p: Path) -> Path | None:
    try:
        return Path(os.readlink(p))
    except OSError:
        return None


def same_path(a: Path, b: Path) -> bool:
    return _norm(a) == _norm(b)


def make_link(link: Path, target: Path) -> None:
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(target), str(link))   # 관리자 권한이 필요 없는 디렉터리 junction
    else:
        os.symlink(target, link, target_is_directory=True)


def remove_link(p: Path) -> None:
    """링크만 지운다(대상은 그대로)."""
    if os.name == "nt":
        os.rmdir(p)
    else:
        os.unlink(p)


# ---------------------------------------------------------------- 안전 확인
def game_running() -> bool:
    """Wow.exe 가 실행 중이면 True(Windows). 대상 폴더와 무관하게 본다."""
    if os.name != "nt":
        return False
    # tasklist 는 콘솔 코드 페이지(한국어 Windows 는 cp949)로 출력한다. 파이썬이 UTF-8 모드(-X utf8)면 text=True 가 그 출력을 읽다 실패하므로
    # 바이트로 받아 이미지 이름(ASCII)만 찾는다
    r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq Wow.exe", "/NH"], capture_output=True)
    return b"Wow.exe" in (r.stdout or b"")


def _owned(dst: Path, variant: str, src: Path) -> bool:
    """이 스크립트가 같은 변형·같은 소스로 만든 폴더인가."""
    try:
        m = json.loads((dst / MARK).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return m.get("variant") == variant and same_path(Path(m.get("source", "")), src)


def _check_free(dst: Path, variant: str, src: Path, link_to: Path | None) -> str:
    """'new'(없음) | 'same'(이미 같은 것) | 'ours'(이 스크립트가 만든 같은 변형, 다시 만든다). 남의 것이면 DeployError."""
    if not os.path.lexists(dst):
        return "new"
    if is_link(dst):
        t = link_target(dst)
        if link_to is not None and t is not None and same_path(t, link_to):
            return "same"
        raise DeployError(f"이미 다른 링크가 있습니다. 덮어쓰지 않습니다: {dst} -> {t}")
    if dst.is_dir() and _owned(dst, variant, src):
        return "ours"
    raise DeployError(f"이미 다른 것이 있습니다. 덮어쓰지 않습니다: {dst}")


def _clear_owned(dst: Path) -> None:
    """이 스크립트가 만든 폴더를 지운다. 안의 링크는 링크만 지운다(소스는 그대로)."""
    for child in list(dst.iterdir()):
        if is_link(child):
            remove_link(child)
        elif child.is_dir():
            shutil.rmtree(child)
        else:
            child.unlink()
    dst.rmdir()


def _write_mark(dst: Path, variant: str, src: Path, mode: str) -> None:
    (dst / MARK).write_text(json.dumps({"variant": variant, "source": str(src), "mode": mode}, ensure_ascii=False) + "\n",
                            encoding="utf-8")


# ---------------------------------------------------------------- 배포
def deploy_addon(addons: Path, variant: str, mode: str = "link", src: Path = SRC) -> Path:
    if src == SRC:   # 입력줄 이름표(Data/Names_*.lua)는 로컬 DB 에서 뽑는 빌드 산출물이다: 배포 전에 DB 와 같게 만든다
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import gen_name_index
        gen_name_index.ensure(SRC / "Data")
    n = names(variant)
    dst = addons / n["folder"]
    src_toc = (src / "WowAsk.toc").read_text(encoding="utf-8")
    if variant == "prod" and mode == "link":     # TOC 가 같으므로 폴더 하나를 통째로 연결한다(install.ps1 과 같은 방식)
        state = _check_free(dst, variant, src, src)
        if state == "same":
            return dst
        if state == "ours":                       # 이 스크립트가 복사로 놓은 것 -> 지우고 연결
            _clear_owned(dst)
        make_link(dst, src)
        return dst
    state = _check_free(dst, variant, src, src)
    if state == "same":                           # 이 스크립트가 통째로 연결한 정식 폴더 -> 링크만 지우고 다시 만든다
        remove_link(dst)
    elif state == "ours":
        _clear_owned(dst)
    dst.mkdir()
    for child in sorted(src.iterdir()):
        if child.name in SKIP or child.name == "WowAsk.toc":
            continue
        if child.is_dir():
            if mode == "link":
                make_link(dst / child.name, child)
            else:
                shutil.copytree(child, dst / child.name, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        else:
            shutil.copy2(child, dst / child.name)
    with open(dst / n["toc"], "w", encoding="utf-8", newline="") as f:
        f.write(make_toc(src_toc, variant))
    _write_mark(dst, variant, src, mode)
    return dst


def deploy_slots(addons: Path, variant: str, slots_root: Path, mode: str = "link") -> int:
    """변형의 슬롯 256개를 slots_root 에 만들고(멱등) AddOns 에 연결(또는 복사)한다. 새로 놓은 개수."""
    sys.path.insert(0, str(REPO / "tools" / "wowf_ask"))
    import wask.slots as slots
    store = slots.SlotStore(slots_root, variant=variant)
    store.init()
    made = 0
    for k in range(1, store.n + 1):
        src = store.dir(k)
        dst = addons / src.name
        state = _check_free(dst, variant, src, src)   # 남의 것이면 DeployError
        if mode == "link":
            if state == "same":
                continue
            if state == "ours":                    # 복사로 놓은 것 -> 지우고 연결
                _clear_owned(dst)
            make_link(dst, src)
        else:
            if state == "same":
                remove_link(dst)
            elif state == "ours":
                _clear_owned(dst)
            shutil.copytree(src, dst)
            _write_mark(dst, variant, src, mode)
        made += 1
    return made


def default_slots_root(variant: str) -> Path:
    return REPO / "dev" / names(variant)["slots_dir"]


def remove(addons: Path, variant: str, src: Path = SRC, slots_root: Path | None = None) -> int:
    """이 스크립트가 놓은 변형의 애드온과 슬롯만 지운다. 링크는 대상이 소스(src)나 슬롯 원본 폴더(slots_root) 아래일 때만
    링크만 지우고(uninstall.ps1 과 같은 기준), 남의 링크·폴더는 건너뛴다."""
    n = names(variant)
    roots = [src, slots_root or default_slots_root(variant)]
    count = 0
    targets = [addons / n["folder"]] + [addons / f"{n['slot_prefix']}{k:03d}" for k in range(1, 257)]
    for p in targets:
        if not os.path.lexists(p):
            continue
        if is_link(p):
            t = link_target(p)
            if t is None or not any(under(t, r) for r in roots):
                print(f"[deploy] 소스·슬롯 폴더 밖을 가리켜 건너뜀: {p} -> {t}")
                continue
            remove_link(p)
            count += 1
        elif p.is_dir() and (p / MARK).exists():
            _clear_owned(p)
            count += 1
        else:
            print(f"[deploy] 이 스크립트가 만들지 않아 건너뜀: {p}")
    return count


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="WowAsk 애드온 로컬 배포(정식·dev, docs/36c 14절)")
    ap.add_argument("--variant", choices=sorted(VARIANTS), required=True)
    ap.add_argument("--addons", required=True, help="대상 AddOns 폴더")
    ap.add_argument("--mode", choices=["link", "copy"], default="link")
    ap.add_argument("--slots-root", default=None, help="슬롯 원본 폴더(기본 dev/WowAskSlots 또는 dev/WowAskDevSlots)")
    ap.add_argument("--no-slots", action="store_true", help="슬롯은 만들지도 놓지도 않는다")
    ap.add_argument("--remove", action="store_true", help="이 스크립트가 놓은 것만 지운다")
    a = ap.parse_args(argv)
    addons = Path(a.addons)
    if not addons.is_dir():
        print(f"[deploy] AddOns 폴더가 없습니다: {addons}", file=sys.stderr)
        return 2
    if addons.name.lower() != "addons":
        print(f"[deploy] --addons 는 이름이 AddOns 인 폴더여야 합니다: {addons}", file=sys.stderr)
        return 2
    if game_running():
        print("[deploy] Wow.exe 가 실행 중입니다. 게임을 끈 뒤 실행하세요.", file=sys.stderr)
        return 2
    try:
        if a.remove:
            root = Path(a.slots_root) if a.slots_root else None
            print(f"[deploy] 제거: {remove(addons, a.variant, slots_root=root)}개")
            return 0
        dst = deploy_addon(addons, a.variant, a.mode)
        print(f"[deploy] {a.variant}: {dst} ({a.mode})")
        if not a.no_slots:
            root = Path(a.slots_root) if a.slots_root else default_slots_root(a.variant)
            print(f"[deploy] 슬롯: 새로 {deploy_slots(addons, a.variant, root, a.mode)}개 ({root})")
    except DeployError as e:
        print(f"[deploy] {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
