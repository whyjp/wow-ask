"""애드온 빌드 리비전 생성: dev/WowAsk 의 TOC 와 TOC 가 적재하는 파일(Core/BuildInfo.lua 자신 제외)의 내용 해시 앞 7자를
`dev/WowAsk/Core/BuildInfo.lua` 의 `A.BUILD` 로 쓴다. 게임 안에서 지금 로드된 애드온 코드가 어느 빌드인지 설정 > 정보 탭과
HELLO 프레임(`bld`)으로 확인한다. git sha 는 커밋하는 파일 안에 넣을 수 없으므로 내용 해시를 쓴다.

    python -X utf8 tools/gen_build_info.py           # 다시 만든다
    python -X utf8 tools/gen_build_info.py --check   # 최신인지만 본다(다르면 종료 코드 1)

해시: 파일마다 `<TOC 안 경로>\\n<줄 끝을 LF 로 맞춘 내용>\\n` 을 TOC 순서대로 이어 SHA-256. 애드온 코드를 바꾸면 이 도구를 다시 돌린다.
"""
from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
ADDON = REPO / "dev" / "WowAsk"
OUT_REL = "Core\\BuildInfo.lua"


def toc_files(root: Path) -> list[str]:
    toc = (root / "WowAsk.toc").read_text(encoding="utf-8")
    return [ln.strip() for ln in toc.splitlines() if ln.strip() and not ln.startswith("#")]


def build_id(root: Path = ADDON) -> str:
    h = hashlib.sha256()
    # 이름표(Data\\Names_*.lua)는 로컬 DB 에서 뽑는 빌드 산출물(git 미추적)이라 해시에 넣지 않는다: DB 가 바뀌어도 코드 빌드 번호는 그대로다
    for rel in ["WowAsk.toc"] + [f for f in toc_files(root) if f != OUT_REL and not f.startswith("Data\\")]:
        data = (root / Path(*rel.split("\\"))).read_bytes().replace(b"\r\n", b"\n")
        h.update(rel.encode("utf-8") + b"\n" + data + b"\n")
    return h.hexdigest()[:7]


def render(bid: str) -> str:
    return ("-- WowAsk Core/BuildInfo: 생성 파일이라 직접 고치지 않는다. 다시 만들기: python -X utf8 tools/gen_build_info.py (검사: --check).\n"
            "-- A.BUILD = TOC 와 TOC 가 적재하는 파일(이 파일 제외)의 내용 해시 앞 7자. 설정 > 정보 탭과 HELLO 의 bld 필드에 쓴다.\n"
            "local _, A = ...\n"
            f'A.BUILD = "{bid}"\n')


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--root", default=str(ADDON), help="애드온 폴더(시험용)")
    a = ap.parse_args(argv)
    root = Path(a.root)
    out = root / Path(*OUT_REL.split("\\"))
    want = render(build_id(root))
    if OUT_REL not in toc_files(root):
        print(f"오류: TOC 에 {OUT_REL} 가 없다", file=sys.stderr)
        return 1
    have = out.read_text(encoding="utf-8") if out.is_file() else ""
    if a.check:
        if have.replace("\r\n", "\n") != want:
            print(f"오래됨: {out} (python -X utf8 tools/gen_build_info.py 로 다시 만든다)", file=sys.stderr)
            return 1
        print(f"OK BuildInfo.lua 최신 (빌드 {build_id(root)})")
        return 0
    out.write_text(want, encoding="utf-8", newline="\n")
    print(f"wrote {out} (빌드 {build_id(root)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
