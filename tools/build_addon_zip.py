"""CurseForge 에 올릴 정식 애드온 zip(`WowAsk-<버전>.zip`)을 만든다(docs/37 2절).

    python -X utf8 tools/build_addon_zip.py [--out-dir dist]     # zip 경로를 출력한다
    python -X utf8 tools/build_addon_zip.py --meta               # {"version", "interface", "game_version", "project_id"} JSON

- 원본은 `dev/WowAsk/` 하나. `tests/`, `README.md`, `__pycache__`, `*.py`, `*.pyc` 는 넣지 않는다.
- 저장소 루트의 GPL-3.0 전문(`LICENSE`)을 `WowAsk/LICENSE.txt` 로 넣는다(docs/36d).
- 같은 입력이면 같은 바이트: 항목은 경로순, 시각은 고정, 권한은 0644.
- TOC 의 `## Interface` 를 CurseForge 게임 버전 id 로 바꾸는 표(GAME_VERSIONS)에 없으면 실패한다.
- 표준 라이브러리만 쓴다.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
ADDON = REPO / "dev" / "WowAsk"
NAME = "WowAsk"
LICENSE = REPO / "LICENSE"
EXCLUDE_DIRS = {"tests", "__pycache__"}
EXCLUDE_FILES = {"README.md"}
EXCLUDE_SUFFIXES = {".py", ".pyc"}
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


def included(addon: Path = ADDON) -> list[tuple[str, Path]]:
    """(zip 안 경로, 원본) 목록. 경로순."""
    out = []
    for p in addon.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(addon)
        if any(part in EXCLUDE_DIRS for part in rel.parts[:-1]) or rel.parts[0] in EXCLUDE_DIRS:
            continue
        if rel.as_posix() in EXCLUDE_FILES or p.suffix.lower() in EXCLUDE_SUFFIXES:
            continue
        out.append((f"{NAME}/{rel.as_posix()}", p))
    out.append((f"{NAME}/LICENSE.txt", LICENSE))
    return sorted(out)


def build(out_dir: Path, addon: Path = ADDON) -> Path:
    m = meta(addon)
    toc = (addon / f"{NAME}.toc").read_text(encoding="utf-8")
    entries = included(addon)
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
