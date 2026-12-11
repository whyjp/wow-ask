"""애드온 입력줄 이름 추천용 이름표 생성: 로컬 DB 의 한글 이름을 `dev/WowAsk/Data/Names_<종류>.lua` 로 쓴다(계약 51절).

DB 는 하나다(서비스가 쓰는 `data/db/local.sqlite`, 없으면 저장소의 `datapack/local.sqlite.xz` 를 임시 폴더에 풀어 쓴다). 게임 안 Lua 는 SQLite 를 읽을 수 없어
같은 DB 에서 Lua 표를 뽑아 둘 뿐이고, 이 표는 별도로 유지하는 DB 가 아니라 빌드 산출물이다: git 이 추적하지 않고(`.gitignore`), 손으로 고치지 않으며,
zip 빌드(`tools/build_addon_zip.py`), dev 배포(`tools/addon_deploy.py`), 애드온 시험(`dev/WowAsk/tests/run_tests.py`)이 필요할 때 이 모듈의 `ensure()` 로 만든다.

    python -X utf8 tools/gen_name_index.py            # 다시 만든다(내용이 같으면 파일을 건드리지 않는다)
    python -X utf8 tools/gen_name_index.py --check    # 파일이 DB 와 같은지만 본다(다르면 종료 코드 1)

- 종류: q 퀘스트(`quests`), g NPC(`npcs`), s 기술·버프(`abilities` 의 기술 + 오라 설명이 있는 `spells`), a 지역(`areas` + `dungeons`, 던전 id 는 100000 을 더한다).
- 파일 하나가 정렬된 긴 문자열 하나다: `\n이름\t<가장 작은 id>\n` 줄을 UTF-8 바이트순으로 모은다. 맨 앞 `\n` 하나가 있어 `"\n" .. 접두` 로 줄 시작을 찾는다.
  이름이 같은 행은 한 줄(가장 작은 id)이다. 한글 이름이 없는 행, 두 글자 미만, 숫자만인 이름, `|`·탭·줄바꿈·`]==]` 가 든 이름은 뺀다.
- 표준 라이브러리만 쓴다. DB 는 읽기 전용으로 연다.
"""
from __future__ import annotations

import argparse
import lzma
import re
import shutil
import sqlite3
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DB = REPO / "data" / "db" / "local.sqlite"
DATAPACK = REPO / "datapack" / "local.sqlite.xz"
OUT = REPO / "dev" / "WowAsk" / "Data"

SQL = {
    "q": "select id, name_ko from quests where coalesce(name_ko,'') <> ''",
    "g": "select id, name_ko from npcs where coalesce(name_ko,'') <> ''",
    "s": ("select id, name_ko from spells where coalesce(name_ko,'') <> '' and "
          "(coalesce(aura_description_ko,'') <> '' or id in (select spell_id from abilities))"),
    "a": ("select id, name_ko from areas where coalesce(name_ko,'') <> '' "
          "union all select id + 100000, name_ko from dungeons where coalesce(name_ko,'') <> ''"),
}
LABEL = {"q": "퀘스트", "g": "NPC", "s": "기술·버프", "a": "지역"}
HEADER = ("-- WowAsk Data/Names_{k}: 입력줄 이름 추천 색인({label}). 생성 파일이라 직접 고치지 않는다. "
          "다시 만들기: python -X utf8 tools/gen_name_index.py (검사: --check).\n"
          "-- 줄 = 이름<탭>가장 작은 id. 이름은 UTF-8 바이트순. 원천: 로컬 DB(QuestieDB, wago DB2, forever-db, 수집값). 출처와 조건은 설정 > 라이선스 탭.\n")


def usable(name: str) -> bool:
    if len(name) < 2 or name.isdigit():
        return False
    return not re.search(r"[|\t\r\n\x00-\x1f]|\]==\]", name)


def build(kind: str, conn: sqlite3.Connection) -> tuple[str, int]:
    best: dict[str, int] = {}
    for rid, name in conn.execute(SQL[kind]):
        name = (name or "").strip()
        if not usable(name):
            continue
        if name not in best or rid < best[name]:
            best[name] = rid
    lines = "".join(f"{n}\t{best[n]}\n" for n in sorted(best, key=lambda s: s.encode("utf-8")))
    body = HEADER.format(k=kind, label=LABEL[kind]) + "local _, A = ...\nA.NAMEIDX = A.NAMEIDX or {}\nA.NAMEIDX." + kind + " = [==[\n\n" + lines + "]==]\n"
    return body, len(best)


@contextmanager
def open_db(db: Path | None = None):
    """읽기 전용 DB 연결. `db` 가 없으면 로컬 DB, 그것도 없으면 데이터 팩(xz)을 임시 폴더에 풀어 연다. 쓸 DB 가 없으면 FileNotFoundError."""
    tmp = None
    path = Path(db) if db else DB
    if not path.exists():
        if db or not DATAPACK.exists():
            raise FileNotFoundError(f"이름표를 만들 DB 가 없습니다: {path} (데이터 팩 {DATAPACK} 도 없음)")
        tmp = Path(tempfile.mkdtemp(prefix="wask-names-"))
        path = tmp / "local.sqlite"
        with lzma.open(DATAPACK, "rb") as src, open(path, "wb") as dst:
            shutil.copyfileobj(src, dst)
    conn = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    try:
        yield conn
    finally:
        conn.close()
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)


def ensure(out: Path = OUT, db: Path | None = None, check: bool = False) -> list[str]:
    """이름표 파일을 DB 와 같게 만든다. 내용이 같으면 쓰지 않는다. 반환: 다르거나 새로 쓴 파일 이름 목록(check 이면 쓰지 않고 다른 것만)."""
    out = Path(out)
    todo = []
    with open_db(db) as conn:
        for kind in ("q", "g", "s", "a"):
            text, _ = build(kind, conn)
            data = text.encode("utf-8")
            path = out / f"Names_{kind}.lua"
            if path.exists() and path.read_bytes() == data:
                continue
            todo.append(path.name)
            if not check:
                out.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
    return todo


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args(argv)
    try:
        changed = ensure(check=args.check)
    except FileNotFoundError as e:
        print(str(e), file=sys.stderr)
        return 2
    if args.check:
        print("다름: " + ", ".join(changed) if changed else "OK 이름표가 DB 와 같다")
        return 1 if changed else 0
    print("썼다: " + ", ".join(changed) if changed else "바뀐 것 없음")
    return 0


if __name__ == "__main__":
    sys.exit(main())
