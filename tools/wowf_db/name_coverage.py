"""한국어 이름 채움률 측정. 이름 DB를 채우는 작업의 지표로 쓴다.

종류(퀘스트, NPC, 오브젝트, 아이템, 주문)별로 전체 수와 한글이 든 이름 수를 센다. quest_npc 는 퀘스트 시작·완료 NPC 만 센 값이다. 퀘스트·NPC·오브젝트는
출처(origin)별 미번역 수도 낸다. 읽기 전용이며 표준 라이브러리만 쓴다.

사용:  python -X utf8 tools/wowf_db/name_coverage.py [--json 경로] [--compare 이전.json]
"""
import argparse
import json
import re
import sqlite3
import sys
from collections import Counter
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
DB_PATH = REPO_ROOT / "data" / "db" / "local.sqlite"
HANGUL = re.compile("[가-힣]")

# 종류 -> (표, 이름 열, origin 열 유무)
KINDS = {
    "quest": ("quests", "name_ko", True),
    "npc": ("npcs", "name_ko", True),
    "object": ("objects", "name_ko", True),
    "item": ("items", "name_ko", False),
    "spell": ("spells", "name_ko", False),
}


def has_hangul(text) -> bool:
    return bool(text) and HANGUL.search(text) is not None


def quest_npc_entry(con) -> dict:
    """퀘스트 시작·완료 NPC(quests.starters/enders 의 npc)만 센 채움률. 빈 이름 id 는 missing_ids 에 모두 적는다."""
    ids = set()
    for row in con.execute("SELECT starters, enders FROM quests"):
        for v in row:
            if v:
                ids.update(json.loads(v).get("npc") or [])
    rows = con.execute("SELECT id, name_ko FROM npcs").fetchall()
    sel = [(i, n) for i, n in rows if i in ids]
    done = sum(1 for _, n in sel if has_hangul(n))
    return {"total": len(sel), "ko": done, "missing": len(sel) - done,
            "pct": round(done / len(sel) * 100, 1) if sel else 0.0,
            "missing_ids": sorted(i for i, n in sel if not has_hangul(n))}


def measure(db_path: Path = DB_PATH) -> dict:
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        out = {}
        for kind, (table, col, has_origin) in KINDS.items():
            cols = f"{col}, origin" if has_origin else col
            rows = con.execute(f"SELECT {cols} FROM {table}").fetchall()
            names = [r[0] for r in rows]
            total = len(names)
            done = sum(1 for n in names if has_hangul(n))
            entry = {"total": total, "ko": done, "missing": total - done,
                     "pct": round(done / total * 100, 1) if total else 0.0}
            if has_origin:
                entry["missing_by_origin"] = dict(
                    Counter(r[1] for r in rows if not has_hangul(r[0])).most_common())
            out[kind] = entry
        if {"starters", "enders"} <= {r[1] for r in con.execute("PRAGMA table_info(quests)")}:
            out["quest_npc"] = quest_npc_entry(con)
        return out
    finally:
        con.close()


def render(now: dict, before: dict | None = None) -> str:
    lines = [f"{'종류':<8}{'전체':>8}{'한국어':>8}{'미번역':>8}{'비율':>8}" + ("   변화" if before else "")]
    for kind, e in now.items():
        line = f"{kind:<8}{e['total']:>8,}{e['ko']:>8,}{e['missing']:>8,}{e['pct']:>7.1f}%"
        if before and kind in before:
            d = e["ko"] - before[kind]["ko"]
            line += f"   {d:+,}"
        lines.append(line)
        if e.get("missing_by_origin"):
            lines.append("         미번역 출처: " + ", ".join(f"{k} {v:,}" for k, v in e["missing_by_origin"].items()))
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="한국어 이름 채움률 측정")
    ap.add_argument("--db", type=Path, default=DB_PATH)
    ap.add_argument("--json", type=Path, help="결과를 이 경로에 저장")
    ap.add_argument("--compare", type=Path, help="이전 결과 JSON 과 비교")
    args = ap.parse_args(argv)
    if not args.db.is_file():
        print(f"DB 가 없다: {args.db}", file=sys.stderr)
        return 2
    now = measure(args.db)
    before = json.loads(args.compare.read_text(encoding="utf-8")) if args.compare else None
    print(render(now, before))
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(now, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
