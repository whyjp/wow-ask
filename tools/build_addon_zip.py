"""CurseForge 에 올릴 정식 애드온 zip(`WowAsk-<버전>.zip`)을 만든다(docs/37 2절).

    python -X utf8 tools/build_addon_zip.py [--out-dir dist]     # zip 경로를 출력한다
    python -X utf8 tools/build_addon_zip.py --meta               # {"version", "interface", "game_version", "project_id"} JSON

- 원본은 `dev/WowAsk/` 하나. `tests/`, `README.md`, `__pycache__`, `*.py`, `*.pyc` 는 넣지 않는다.
- 저장소 루트의 GPL-3.0 전문(`LICENSE`)을 `WowAsk/LICENSE.txt` 로 넣는다(docs/36d).
- 넣는 파일은 git 이 추적하는 파일이고(`git ls-files`), 확장자는 허용 목록(ALLOWED_SUFFIXES)만이며 링크(심볼릭 링크, junction)는 거부한다.
  추적하지 않는 파일(예: `Media/Thumbs.db`)이나 허용하지 않는 확장자가 원본 폴더에 있으면 실패한다(조용히 빼지 않는다).
- 같은 입력이면 같은 바이트: 항목은 경로순, 시각은 고정, 권한은 0644.
- TOC 의 `## Interface` 를 CurseForge 게임 버전 id 로 바꾸는 표(GAME_VERSIONS)에 없으면 실패한다.
- 표준 라이브러리만 쓴다.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gen_name_index as GNI  # noqa: E402

ADDON = REPO / "dev" / "WowAsk"
NAME = "WowAsk"
LICENSE = REPO / "LICENSE"
EXCLUDE_DIRS = {"tests", "__pycache__"}
EXCLUDE_FILES = {"README.md"}
EXCLUDE_SUFFIXES = {".py", ".pyc"}
ALLOWED_SUFFIXES = {".lua", ".toc", ".tga", ".blp", ".ttf", ".txt", ".xml"}   # 애드온에 실릴 수 있는 형식
FIXED_TIME = (2020, 1, 1, 0, 0, 0)
# TOC ## Interface -> CurseForge 게임 버전 id (GET https://wow.curseforge.com/api/game/versions, WoW Forever 1.60.1)
GAME_VERSIONS = {"16001": 17053}


class BuildError(RuntimeError):
    pass


def toc_fields(toc_text: str) -> dict:
    out = {}
    for line in toc_text.splitlines():
        m = re.match(r"^##\s*([^:]+?)\s*:\s*(.*?)\s*$", line)
        if m:
            out[m.group(1)] = m.group(2)
    return out


def toc_files(toc_text: str) -> list[str]:
    return [ln.strip().replace("\\", "/") for ln in toc_text.splitlines() if ln.strip() and not ln.startswith("#")]


def meta(addon: Path = ADDON) -> dict:
    f = toc_fields((addon / f"{NAME}.toc").read_text(encoding="utf-8"))
    iface = f.get("Interface", "")
    if iface not in GAME_VERSIONS:
        raise BuildError(f"TOC Interface {iface!r} 에 대응하는 CurseForge 게임 버전 id 가 없습니다(GAME_VERSIONS)")
    pid = f.get("X-Curse-Project-ID", "")
    if not pid.isdigit():
        raise BuildError(f"TOC 의 X-Curse-Project-ID 가 숫자가 아닙니다: {pid!r}")
    ver = f.get("Version", "")
    if not re.fullmatch(r"\d+\.\d+\.\d+", ver):
        raise BuildError(f"TOC 의 Version 이 x.y.z 형식이 아닙니다: {ver!r}")
    return {"version": ver, "interface": iface, "game_version": GAME_VERSIONS[iface], "project_id": int(pid)}


def tracked_files(addon: Path = ADDON) -> set[str]:
    """addon 아래에서 git 이 추적하는 파일(addon 기준 상대 경로)."""
    out = subprocess.run(["git", "-C", str(addon), "ls-files", "-z", "--", "."], capture_output=True, check=False)
    if out.returncode != 0:
        raise BuildError("git ls-files 를 실행하지 못했습니다(저장소 체크아웃에서 실행한다)")
    return {x.replace("\\", "/") for x in out.stdout.decode("utf-8").split("\0") if x}


def _is_link(p: Path) -> bool:
    try:
        st = os.lstat(p)
    except OSError:
        return False
    return p.is_symlink() or bool(getattr(st, "st_file_attributes", 0) & 0x400)   # 0x400: Windows 재분석 지점(junction)


def is_generated(rel: str) -> bool:
    """빌드 산출물(git 이 추적하지 않는다): 입력줄 이름표 `Data/Names_<종류>.lua`(tools/gen_name_index.py)."""
    return bool(re.fullmatch(r"Data/Names_[qgsa]\.lua", rel))


def ensure_generated(addon: Path = ADDON) -> None:
    """이름표를 로컬 DB(없으면 데이터 팩)에서 만든다. 원본 폴더가 아닌 사본(시험)이면 원본 폴더의 이름표를 복사한다."""
    if Path(addon).resolve() == ADDON.resolve():
        GNI.ensure(ADDON / "Data")
        return
    GNI.ensure(ADDON / "Data")
    dst = Path(addon) / "Data"
    dst.mkdir(parents=True, exist_ok=True)
    for f in (ADDON / "Data").glob("Names_*.lua"):
        shutil.copyfile(f, dst / f.name)


def included(addon: Path = ADDON, tracked: set[str] | None = None) -> list[tuple[str, Path]]:
    """(zip 안 경로, 원본) 목록. 경로순. 제외 규칙 밖의 파일은 추적 파일(또는 빌드 산출물 이름표)이고 허용 확장자이며 링크가 아니어야 한다."""
    tracked = tracked_files(addon) if tracked is None else tracked
    out, bad = [], []
    for dp, dns, fns in os.walk(addon, followlinks=False):
        d = Path(dp)
        rel_d = d.relative_to(addon)
        for dn in list(dns):
            if dn in EXCLUDE_DIRS:
                dns.remove(dn)
            elif _is_link(d / dn):
                bad.append(f"링크: {(rel_d / dn).as_posix()}")
                dns.remove(dn)
        for fn in fns:
            p = d / fn
            rel = (rel_d / fn).as_posix()
            if rel in EXCLUDE_FILES or p.suffix.lower() in EXCLUDE_SUFFIXES:
                continue
            if _is_link(p):
                bad.append(f"링크: {rel}")
            elif p.suffix.lower() not in ALLOWED_SUFFIXES:
                bad.append(f"허용하지 않는 형식: {rel}")
            elif rel not in tracked and not is_generated(rel):
                bad.append(f"추적하지 않는 파일: {rel}")
            else:
                out.append((f"{NAME}/{rel}", p))
    if bad:
        raise BuildError("zip 에 넣을 수 없는 파일: " + ", ".join(sorted(bad)))
    out.append((f"{NAME}/LICENSE.txt", LICENSE))
    return sorted(out)


def build(out_dir: Path, addon: Path = ADDON, tracked: set[str] | None = None) -> Path:
    m = meta(addon)
    toc = (addon / f"{NAME}.toc").read_text(encoding="utf-8")
    ensure_generated(addon)
    entries = included(addon, tracked)
    names = {n for n, _ in entries}
    missing = [f for f in toc_files(toc) if f"{NAME}/{f}" not in names]
    if missing:
        raise BuildError(f"TOC 가 적재하는 파일이 zip 에 없습니다: {missing}")
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{NAME}-{m['version']}.zip"
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for name, src in entries:
            info = zipfile.ZipInfo(name, date_time=FIXED_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            info.create_system = 3      # 만든 OS 표기를 고정한다(같은 바이트)
            z.writestr(info, src.read_bytes())
    return path


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="CurseForge 용 WowAsk zip")
    ap.add_argument("--out-dir", default=str(REPO / "dist"))
    ap.add_argument("--meta", action="store_true", help="TOC 메타데이터만 JSON 으로 출력")
    a = ap.parse_args(argv)
    try:
        if a.meta:
            print(json.dumps(meta()))
            return 0
        print(build(Path(a.out_dir)))
    except BuildError as e:
        print(f"[zip] {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
