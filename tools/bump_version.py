"""제품 버전(서비스·대시보드·애드온·휠)을 한 번에 올리거나 일치를 검사한다.

규칙: 하나라도 오르면 모두 같이 오른다(서비스, 대시보드, 애드온 두 개, 휠은 같은 숫자 하나다).
단일 원천은 `tools/wowf_ask/wask/__init__.py` 의 `__version__` 이다. 서비스의 `VERSION`(대시보드 하단 줄의 버전, `/api/state` 의 version)은
거기서 가져오고, 휠 메타데이터는 `pyproject.toml` 의 dynamic version 이 그 파일을 읽는다. 게임이 읽는 파일에는 값을 적어야 하므로
이 도구가 같은 값으로 올린다(애드온 TOC 두 개, `Core/Core.lua` 의 `A.VERSION`, README 상태 배지). 파생물은 다시 만든다
(`Core/BuildInfo.lua` 는 TOC 해시를 담는다, 랜딩 `site/` 는 TOC 에서 버전을 읽는다).

    python -X utf8 tools/bump_version.py            # 지금 값 표
    python -X utf8 tools/bump_version.py 0.0.5      # 바꿀 내용을 diff 로 보인 뒤 쓰고 파생물을 다시 만든다
    python -X utf8 tools/bump_version.py 0.0.5 --dry-run   # diff 만 보이고 쓰지 않는다
    python -X utf8 tools/bump_version.py --check    # 모든 곳이 같은 값이고 파생물이 최신인지만 본다(다르면 종료 코드 1)

새 값은 `X.Y.Z` 이고 지금 값보다 커야 한다(`--force` 로 풀 수 있다). 프로토콜·MCP 서버·데이터 팩 버전은 제품 버전이 아니라 건드리지 않는다.
"""
from __future__ import annotations

import argparse
import difflib
import re
import sys
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(HERE))

NUM = r"\d+\.\d+\.\d+"
SOURCE_LABEL = "wask.__version__"


@dataclass(frozen=True)
class Target:
    label: str
    path: Path
    pattern: str      # 버전 숫자를 첫 그룹으로 잡는다(한 파일에서 정확히 한 번 나와야 한다)


TARGETS = (
    Target(SOURCE_LABEL, REPO / "tools" / "wowf_ask" / "wask" / "__init__.py", rf'^__version__ = "({NUM})"[ \t]*$'),
    Target("애드온 TOC", REPO / "dev" / "WowAsk" / "WowAsk.toc", r"^## Version: (\S+)[ \t]*$"),
    Target("애드온 A.VERSION", REPO / "dev" / "WowAsk" / "Core" / "Core.lua", r'^A\.VERSION = "([^"]+)"'),
    Target("개발 도구 TOC", REPO / "dev" / "WowAskDevTools" / "WowAskDevTools.toc", r"^## Version: (\S+)[ \t]*$"),
    Target("README 상태", REPO / "README.md", rf"\(v({NUM})\)`"),
    Target("README.en 상태", REPO / "README.en.md", rf"\(v({NUM})\)`"),
)

# 이 두 곳은 값을 적지 않고 원천을 따라가야 한다(검사가 모양을 본다)
FOLLOW = (
    ("서비스 VERSION", REPO / "tools" / "wowf_ask" / "wask" / "service.py", r"^VERSION = __version__\b", r"^from wask import __version__\b"),
    ("휠 메타데이터", REPO / "pyproject.toml", r'^dynamic = \["version"\]', r'^path = "tools/wowf_ask/wask/__init__\.py"'),
)


def _read(path: Path) -> str:
    return path.read_bytes().decode("utf-8")


def _find(t: Target):
    """(현재 값, 그룹 위치) 또는 (None, None)."""
    ms = list(re.finditer(t.pattern, _read(t.path), re.M))
    if len(ms) != 1:
        return None, None
    return ms[0].group(1), ms[0].span(1)


def current() -> str:
    v, _ = _find(TARGETS[0])
    if v is None:
        raise SystemExit(f"오류: {TARGETS[0].path} 에서 __version__ 을 찾지 못했다")
    return v


def key(v: str) -> tuple:
    return tuple(int(x) for x in v.split("."))


def plan(new: str) -> dict:
    """{경로: (이전 글, 새 글)}. 값이 이미 같은 파일은 넣지 않는다. 패턴이 한 번만 나오지 않으면 오류."""
    out = {}
    for t in TARGETS:
        v, span = _find(t)
        if v is None:
            raise SystemExit(f"오류: {t.label}: {t.path.relative_to(REPO)} 에서 버전 자리를 정확히 한 곳 찾지 못했다")
        if v != new:
            old = _read(t.path)
            out[t.path] = (old, old[:span[0]] + new + old[span[1]:])
    return out


def check() -> list:
    problems = []
    want = current()
    for t in TARGETS[1:]:
        v, _ = _find(t)
        if v is None:
            problems.append(f"{t.label}: 버전 자리를 찾지 못했다({t.path.relative_to(REPO)})")
        elif v != want:
            problems.append(f"{t.label}: {v} (원천 {SOURCE_LABEL} 은 {want})")
    for label, path, *pats in FOLLOW:
        text = _read(path)
        for p in pats:
            if not re.search(p, text, re.M):
                problems.append(f"{label}: {path.relative_to(REPO)} 가 원천을 따르지 않는다(`{p}` 가 없다)")
    import gen_build_info
    import build_site
    import contextlib
    import io
    for name, fn, hint in (("BuildInfo.lua", lambda: gen_build_info.main(["--check"]), "tools/gen_build_info.py"),
                           ("site/", lambda: build_site.main(["--check"]), "tools/build_site.py")):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            rc = fn()
        if rc != 0:
            problems.append(f"{name}: 최신이 아니다(python -X utf8 {hint} 로 다시 만든다)")
    return problems


def show_diff(changes: dict) -> None:
    for path, (old, new) in changes.items():
        rel = path.relative_to(REPO).as_posix()
        sys.stdout.writelines(difflib.unified_diff(old.splitlines(keepends=True), new.splitlines(keepends=True), f"a/{rel}", f"b/{rel}", n=0))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("version", nargs="?", help="새 버전 X.Y.Z")
    ap.add_argument("--check", action="store_true", help="일치와 파생물 최신 여부만 본다")
    ap.add_argument("--dry-run", action="store_true", help="diff 만 보이고 쓰지 않는다")
    ap.add_argument("--force", action="store_true", help="지금 값보다 크지 않은 값도 받는다")
    a = ap.parse_args(argv)

    if a.check:
        if a.version:
            ap.error("--check 에는 버전을 주지 않는다")
        problems = check()
        for p in problems:
            print(f"어긋남: {p}", file=sys.stderr)
        if problems:
            return 1
        print(f"OK 모든 곳이 {current()} 이고 파생물(BuildInfo.lua, site/)이 최신이다")
        return 0

    if not a.version:
        for t in TARGETS:
            v, _ = _find(t)
            print(f"{t.label:<18} {v if v is not None else '(찾지 못함)':<10} {t.path.relative_to(REPO).as_posix()}")
        for label, path, *_ in FOLLOW:
            print(f"{label:<18} {'(원천을 따름)':<10} {path.relative_to(REPO).as_posix()}")
        return 0

    if not re.fullmatch(NUM, a.version):
        ap.error(f"버전은 X.Y.Z 모양이어야 한다: {a.version!r}")
    cur = current()
    if key(a.version) <= key(cur) and not a.force:
        ap.error(f"새 버전 {a.version} 은 지금 값 {cur} 보다 커야 한다(--force 로 풀 수 있다)")
    changes = plan(a.version)
    if not changes:
        print(f"이미 모두 {a.version} 이다")
    show_diff(changes)
    if a.dry_run:
        print(f"(--dry-run) {len(changes)}개 파일을 {cur} -> {a.version} 로 바꿀 것이다. 파생물(BuildInfo.lua, site/)은 쓰기 때 다시 만든다")
        return 0
    for path, (_, new) in changes.items():
        path.write_bytes(new.encode("utf-8"))
    import gen_build_info
    import build_site
    rc = gen_build_info.main([])
    rc = build_site.main([]) or rc
    problems = check()
    for p in problems:
        print(f"어긋남: {p}", file=sys.stderr)
    return 1 if (problems or rc) else 0


if __name__ == "__main__":
    sys.exit(main())
