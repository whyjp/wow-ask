"""큐레이션 체인: `wiki/**/*.md` 의 ```chain 블록 → SQLite `chains`, `chain_steps`. 표준 라이브러리만 쓴다.

    python -X utf8 tools/wowf_db/curated.py check            # 위키 페이지 형식·표/chain 일치 검사
    python -X utf8 tools/wowf_db/curated.py apply [--db ...]  # 검사 통과한 페이지만 SQLite 에 다시 쓴다

- 파싱과 검사는 `tools/wowf_ask/wask/wiki.py` 하나로 한다(사람이 읽는 표와 진행 계산이 같은 파일에서 나온다).
- 오류가 있는 페이지는 통째로 건너뛰고 보고한다(빌드는 멈추지 않는다).
- `build.py build` 는 SQLite 를 새로 만든 뒤 마지막 단계로 이것을 다시 적용한다.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
ASK_DIR = REPO_ROOT / "tools" / "wowf_ask"
if str(ASK_DIR) not in sys.path:
    sys.path.insert(0, str(ASK_DIR))

import wask.wiki as W  # noqa: E402
import forever_notes as FN  # noqa: E402

WIKI_DIR = REPO_ROOT / "wiki"
DB_PATH = REPO_ROOT / "data" / "db" / "local.sqlite"

SCHEMA = """
DROP TABLE IF EXISTS chain_steps;
DROP TABLE IF EXISTS chains;
CREATE TABLE chains(id TEXT PRIMARY KEY, name_ko TEXT, name_en TEXT, summary TEXT, sources_json TEXT, updated TEXT,
  pages_json TEXT);
CREATE TABLE chain_steps(chain_id TEXT NOT NULL, faction TEXT NOT NULL, ordinal INTEGER NOT NULL, quest_id INTEGER,
  name_ko TEXT, name_en TEXT, giver_kind TEXT, giver_id INTEGER, giver_name TEXT, zone TEXT, map_id INTEGER,
  x REAL, y REAL, objective TEXT, requires TEXT, rewards TEXT, notes TEXT, status TEXT, source_idx INTEGER,
  branches_json TEXT, segment TEXT, repeatable INTEGER, alt_locations_json TEXT, page TEXT,
  PRIMARY KEY(chain_id, faction, ordinal));
CREATE INDEX chain_steps_quest ON chain_steps(quest_id);
"""


# chains.sources_json 에 담는 출처 항목의 허용 키. 공개 글 작성자 닉네임(`author`)은 데이터 팩에 넣지 않는다.
# 개인이 쓴 공개 글의 제목·주소도 위키에서 중립 항목(`local:third-party-public-guide-*`)으로 적어 DB·팩에 들어가지 않는다(docs/14 44절, wiki/README.md).
SOURCE_KEYS = ("url", "title", "date", "accessed")


def public_sources(sources: list) -> list:
    """위키 frontmatter 의 sources 에서 허용 키만 남긴다(author 등은 위키에 있어도 DB·데이터 팩에 옮기지 않는다)."""
    return [{k: s[k] for k in SOURCE_KEYS if k in s} for s in sources if isinstance(s, dict)]

def collect(wiki_dir: Path = WIKI_DIR) -> tuple[dict, dict]:
    """→ ({chain_id: {meta..., factions: {faction: (page, block)}}}, {page_rel: [오류]})."""
    chains: dict = {}
    errors: dict = {}
    for p in W.load_pages(wiki_dir):
        if p.errors:
            errors[p.rel] = p.errors
            continue
        for c in p.chains:
            ch = chains.setdefault(c["chain"], {"id": c["chain"], "name_ko": c["name_ko"], "name_en": c.get("name_en"),
                                                "summary": c.get("summary"), "updated": p.meta.get("updated"),
                                                "sources": [], "pages": [], "factions": {}})
            if c["faction"] in ch["factions"]:
                errors[p.rel] = [f"chain {c['chain']} 의 {c['faction']} 블록이 다른 페이지에도 있음"]
                continue
            if not ch["summary"]:
                ch["summary"] = _summary(p)
            ch["factions"][c["faction"]] = (p, c)
            ch["pages"].append(p.rel)
            ch["updated"] = max(str(ch["updated"] or ""), str(p.meta.get("updated") or "")) or None
    return chains, errors


def _summary(p: W.Page) -> str | None:
    """`## 요약` 섹션 첫 문단(800자)."""
    for c in W.chunks_of(p):
        if c.heading.split(" > ")[-1].strip() == "요약":
            return c.text.strip().split("\n\n")[0][:800]
    return None


def step_rows(chain_id: str, faction: str, page: W.Page, block: dict) -> list[tuple]:
    rows = []
    for s in block["steps"]:
        g, loc = s.get("giver") or {}, s.get("location") or {}
        rows.append((chain_id, faction, s["ordinal"], s.get("quest_id"), s.get("name_ko"), s.get("name_en"),
                     g.get("kind"), g.get("id"), g.get("name"), loc.get("zone"), loc.get("map_id"), loc.get("x"),
                     loc.get("y"), s.get("objective"), s.get("requires"), s.get("rewards"), s.get("notes"),
                     s.get("status"), s.get("source_idx"),
                     json.dumps(s["branches"], ensure_ascii=False) if s.get("branches") else None,
                     s.get("segment"), 1 if s.get("repeatable") else 0,
                     json.dumps(s["alt_locations"], ensure_ascii=False) if s.get("alt_locations") else None,
                     page.rel))
    return rows


def apply(db_path: Path = DB_PATH, wiki_dir: Path = WIKI_DIR, log=print) -> dict:
    """chains/chain_steps(와 forever_notes)를 지우고 위키에서 다시 채운다(한 트랜잭션). DB 파일이 없으면 건너뜀."""
    db_path = Path(db_path)
    if not db_path.is_file():
        return {"skipped": "local.sqlite 없음"}
    chains, errors = collect(wiki_dir)
    notes, note_errors = FN.collect(wiki_dir)               # 포에버 차이 메모(forever 블록, docs/14 35절). 같은 트랜잭션에서 다시 만든다
    for rel, errs in {**note_errors, **errors}.items():
        log(f"  위키 페이지 건너뜀 {rel}: {'; '.join(errs[:3])}")
    con = sqlite3.connect(str(db_path), timeout=30)
    con.execute("PRAGMA secure_delete=ON")        # 지운 표의 쪽을 0으로 덮어 이전 출처 값이 DB 파일(와 데이터 팩)에 남지 않게 한다
    try:
        with con:
            con.executescript("BEGIN;" + SCHEMA)     # 표 교체와 삽입을 한 트랜잭션으로(실패하면 with 가 롤백)
            n_steps = 0
            for cid, ch in sorted(chains.items()):
                srcs = {}
                for fac, (page, _b) in ch["factions"].items():
                    srcs[fac] = public_sources(page.sources)
                con.execute("INSERT INTO chains VALUES(?,?,?,?,?,?,?)",
                            (cid, ch["name_ko"], ch["name_en"], ch["summary"],
                             json.dumps(srcs, ensure_ascii=False), ch["updated"],
                             json.dumps(ch["pages"], ensure_ascii=False)))
                for fac, (page, block) in sorted(ch["factions"].items()):
                    rows = step_rows(cid, fac, page, block)
                    con.executemany(f"INSERT INTO chain_steps VALUES({','.join('?' * 24)})", rows)
                    n_steps += len(rows)
            n_notes = FN.write(con, notes)
            con.execute("CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT)")
            con.execute("INSERT OR REPLACE INTO meta VALUES('curated_applied', ?)", (time.strftime("%Y-%m-%dT%H:%M:%S"),))
    finally:
        con.close()
    errors = {**note_errors, **errors}
    return {"chains": len(chains), "chain_steps": n_steps, "forever_notes": n_notes, "pages_skipped": len(errors),
            "errors": {k: v[:3] for k, v in errors.items()}}


def counts(con: sqlite3.Connection) -> dict:
    """{chains, chain_steps} (표가 없으면 0)."""
    out = {}
    for tb in ("chains", "chain_steps"):
        has = con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (tb,)).fetchone()
        out[tb] = con.execute(f"SELECT COUNT(*) FROM {tb}").fetchone()[0] if has else 0
    return out


def check(wiki_dir: Path = WIKI_DIR) -> tuple[bool, list[str]]:
    chains, errors = collect(wiki_dir)
    _rows, note_errors = FN.collect(wiki_dir)
    errors = {**note_errors, **errors}
    msgs = [f"오류 {rel}: {e}" for rel, errs in errors.items() for e in errs]
    for cid, ch in sorted(chains.items()):
        msgs.append(f"체인 {cid}: " + ", ".join(f"{f} {len(b['steps'])}단계" for f, (_p, b) in sorted(ch["factions"].items())))
    msgs += [m for m in FN.check(wiki_dir)[1] if m.startswith("포에버 메모")]
    return not errors, msgs


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="위키 chain 블록 → 로컬 DB chains/chain_steps")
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
