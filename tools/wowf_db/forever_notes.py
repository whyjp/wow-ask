"""포에버 차이 메모: `wiki/**/*.md` 의 ```forever 블록 → SQLite `forever_notes`. 표준 라이브러리만 쓴다.

    python -X utf8 tools/wowf_db/forever_notes.py check            # 위키 페이지 형식 검사와 항목 목록
    python -X utf8 tools/wowf_db/forever_notes.py apply [--db ...]  # 검사 통과한 페이지만 SQLite 에 다시 쓴다

- 파싱과 검사는 `tools/wowf_ask/wask/wiki.py`(`validate_forever`)가 한다. 오류가 있는 페이지는 통째로 건너뛴다(chain 블록과 같다).
- 표는 `curated.apply` 의 같은 트랜잭션에서 다시 만든다(`build --curated`, 일반 `build` 마지막 단계에 포함).
- 항목 하나가 대상 여러 개(퀘스트 id, NPC id)를 가지면 대상마다 행이 하나 생긴다.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
ASK_DIR = REPO_ROOT / "tools" / "wowf_ask"
if str(ASK_DIR) not in sys.path:
    sys.path.insert(0, str(ASK_DIR))

import wask.wiki as W  # noqa: E402

WIKI_DIR = REPO_ROOT / "wiki"
DB_PATH = REPO_ROOT / "data" / "db" / "local.sqlite"

SCHEMA = """
DROP TABLE IF EXISTS forever_notes;
CREATE TABLE forever_notes(note_id TEXT NOT NULL, kind TEXT NOT NULL, id INTEGER NOT NULL, ord INTEGER NOT NULL,
  note TEXT NOT NULL, status TEXT NOT NULL, source TEXT, page TEXT NOT NULL, PRIMARY KEY(note_id, kind, id));
CREATE INDEX forever_notes_ref ON forever_notes(kind, id);
"""


def collect(wiki_dir: Path = WIKI_DIR) -> tuple[list[tuple], dict]:
    """→ ([행 튜플(note_id, kind, id, ord, note, status, source, page)], {page_rel: [오류]}).

    오류가 있는 페이지의 항목은 모두 뺀다. 다른 페이지가 이미 쓴 note_id 를 다시 쓰면 그 페이지를 거부한다."""
    rows: list[tuple] = []
    errors: dict = {}
    owner: dict = {}
    for p in W.load_pages(wiki_dir):
        if p.errors:
            errors[p.rel] = p.errors
            continue
        if not p.forever:
            continue
        dup = [it["id"] for it in p.forever if owner.get(it["id"], p.rel) != p.rel]
        if dup:
            errors[p.rel] = [f"forever id {', '.join(sorted(dup))} 가 다른 페이지에도 있음"]
            continue
        srcs = p.sources
        for it in p.forever:
            owner[it["id"]] = p.rel
            source = "; ".join(f"{srcs[i].get('title')} ({srcs[i].get('accessed')})" for i in it["source_idx"])
            for ref in it["refs"]:
                rows.append((it["id"], ref["kind"], ref["id"], len(rows), it["text"], it["status"], source, p.rel))
    return rows, errors


def write(con: sqlite3.Connection, rows: list[tuple]) -> int:
    """표를 만들고 채운다. 호출하는 쪽의 트랜잭션 안에서 쓴다(스키마는 executescript 가 아니라 문장 단위로 실행)."""
    for stmt in [x.strip() for x in SCHEMA.split(";") if x.strip()]:
        con.execute(stmt)
    con.executemany("INSERT INTO forever_notes VALUES(?,?,?,?,?,?,?,?)", rows)
    return len(rows)


def count(con: sqlite3.Connection) -> int:
    has = con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='forever_notes'").fetchone()
    return con.execute("SELECT COUNT(*) FROM forever_notes").fetchone()[0] if has else 0


def check(wiki_dir: Path = WIKI_DIR) -> tuple[bool, list[str]]:
    rows, errors = collect(wiki_dir)
    msgs = [f"오류 {rel}: {e}" for rel, errs in errors.items() for e in errs]
    for nid in dict.fromkeys(r[0] for r in rows):
        mine = [r for r in rows if r[0] == nid]
        msgs.append(f"포에버 메모 {nid}: {mine[0][5]}, 대상 " + ", ".join(f"{r[1]} {r[2]}" for r in mine) + f", 페이지 {mine[0][7]}")
    return not errors, msgs


def apply(db_path: Path = DB_PATH, wiki_dir: Path = WIKI_DIR) -> dict:
    """forever_notes 만 다시 쓴다(단독 실행용). DB 파일이 없으면 건너뜀."""
    db_path = Path(db_path)
    if not db_path.is_file():
        return {"skipped": "local.sqlite 없음"}
    rows, errors = collect(wiki_dir)
    con = sqlite3.connect(str(db_path), timeout=30)
    try:
        with con:
            con.execute("BEGIN")
            n = write(con, rows)
    finally:
        con.close()
    return {"forever_notes": n, "pages_skipped": len(errors), "errors": {k: v[:3] for k, v in errors.items()}}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="위키 forever 블록 → 로컬 DB forever_notes")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check")
    a = sub.add_parser("apply")
    a.add_argument("--db", default=str(DB_PATH))
    for s in sub.choices.values():
        s.add_argument("--wiki", default=str(WIKI_DIR))
    args = ap.parse_args(argv)
    if args.cmd == "check":
        ok, msgs = check(Path(args.wiki))
        print("\n".join(msgs))
        return 0 if ok else 1
    res = apply(Path(args.db), Path(args.wiki))
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return 0 if not res.get("pages_skipped") else 1


if __name__ == "__main__":
    sys.exit(main())
