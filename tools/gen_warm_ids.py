"""개발용 애드온(WowAskDevTools) 워머가 요청할 id 목록 생성: 로컬 DB 에서 한글 이름이 빈 아이템·주문·퀘스트·게임 오브젝트 id 를
`dev/WowAskDevTools/WarmIds.lua` 로 쓴다(docs/39 4절).

DB 는 `tools/gen_name_index.py` 와 같이 하나다(`data/db/local.sqlite`, 없으면 데이터 팩을 임시 폴더에 풀어 쓴다). 생성 파일은 DB 에서 뽑는
빌드 산출물이라 git 이 추적하지 않는다(`.gitignore`). 이미 사이드카로 채워 DB 에 반영된 id 는 빈 칸이 아니므로 목록에서 빠진다
(수확 → `build --cache-names` → 이 스크립트 순서로 부르면 남은 것만 요청한다).

    python -X utf8 tools/gen_warm_ids.py            # 다시 만든다(내용이 같으면 파일을 건드리지 않는다)
    python -X utf8 tools/gen_warm_ids.py --check    # 파일이 DB 와 같은지만 본다(다르면 종료 코드 1)
    python -X utf8 tools/gen_warm_ids.py --counts   # 종류별 개수만 출력한다(파일을 쓰지 않는다)
    python -X utf8 tools/gen_warm_ids.py --trial 100  # 시험용: 종류마다 id 범위에 고르게 퍼진 N 개만 쓴다(게임 안 첫 시험)

표준 라이브러리만 쓴다. DB 는 읽기 전용으로 연다.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent / "wowf_ask"))
sys.path.insert(0, str(Path(__file__).resolve().parent / "wowf_ask_dev"))
import gen_name_index as GNI  # noqa: E402
from wask_dev.warm_names import rank, collect_ids  # noqa: E402,F401  (id 순서의 단일 원천: 서비스 워머와 같은 규칙, docs/11 52.4)

REPO = GNI.REPO
OUT = REPO / "dev" / "WowAskDevTools" / "WarmIds.lua"
# Lua 표 이름 -> DB 표. 순서가 파일 안 순서다
KINDS = (("items", "items"), ("spells", "spells"), ("quests", "quests"), ("objects", "objects"))


def collect(conn) -> dict:
    """한글 이름이 빈 id. 실제 이름 후보 → 내부형 → 영어 없음 순, 같은 묶음 안에서는 id 순이다(`wask_dev.warm_names.rank`, 서비스 워머와 같은 규칙).
    (오브젝트 `probe` 가 앞 10개로 읽는 방식을 가리므로 앞쪽이 실제 이름이어야 판정이 의미 있다.)"""
    by_table = collect_ids(conn, [table for _, table in KINDS])
    return {key: by_table[table] for key, table in KINDS}


def sample(ids: dict, n: int) -> dict:
    """종류마다 목록에서 고르게 퍼진 n 개(앞쪽 id 만 몰리지 않게). 목록 앞의 실제 이름 후보가 같은 비율로 들어간다."""
    out = {}
    for key, lst in ids.items():
        if n >= len(lst):
            out[key] = list(lst)
        else:
            out[key] = [lst[i * len(lst) // n] for i in range(n)]
    return out


def render(ids: dict, build: str) -> str:
    head = ("-- WowAskDevTools WarmIds: 생성 파일이라 직접 고치지 않는다(git 미추적). 다시 만들기: python -X utf8 tools/gen_warm_ids.py (docs/39).\n"
            "-- 로컬 DB 에서 한글 이름이 빈 아이템·주문·퀘스트·게임 오브젝트 id. 개발용 워머(Warm.lua)가 읽기 요청을 보낼 목록이다.\n")
    body = ["WowAskDevToolsWarmIds = {", f'  build = "{build}",']
    for key, _ in KINDS:
        lst = ids[key]
        body.append(f"  {key} = {{")
        for i in range(0, len(lst), 20):
            body.append("    " + ",".join(str(x) for x in lst[i:i + 20]) + ",")
        body.append("  },")
    body.append("}")
    return head + "\n".join(body) + "\n"


def ensure(out: Path = OUT, db: Path | None = None, check: bool = False, trial: int = 0) -> list[str]:
    """목록 파일을 DB 와 같게 만든다. 같으면 쓰지 않는다. 반환: 다르거나 새로 쓴 파일 이름 목록."""
    with GNI.open_db(db) as conn:
        ids = collect(conn)
        if trial > 0:
            ids = sample(ids, trial)
        r = conn.execute("SELECT value FROM meta WHERE key='generated_at'").fetchone()
    text = render(ids, r[0] if r else "unknown")
    data = text.encode("utf-8")
    out = Path(out)
    if out.exists() and out.read_bytes().replace(b"\r\n", b"\n") == data:
        return []
    if not check:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(data)
    return [out.name]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--counts", action="store_true")
    ap.add_argument("--trial", type=int, default=0, metavar="N", help="종류마다 N 개만(고르게 퍼진 id). 전체 목록은 옵션 없이 다시 만든다")
    a = ap.parse_args(argv)
    try:
        if a.counts:
            with GNI.open_db(None) as conn:
                print({k: len(v) for k, v in collect(conn).items()})
            return 0
        changed = ensure(check=a.check, trial=a.trial)
    except FileNotFoundError as e:
        print(str(e), file=sys.stderr)
        return 2
    if a.check:
        print("다름: " + ", ".join(changed) if changed else "OK 목록이 DB 와 같다")
        return 1 if changed else 0
    print("썼다: " + ", ".join(changed) if changed else "바뀐 것 없음")
    return 0


if __name__ == "__main__":
    sys.exit(main())
