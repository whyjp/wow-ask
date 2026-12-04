"""퀘스트 보상 경험치 → SQLite `quest_xp` 표. 표준 라이브러리만 쓴다.

    python -X utf8 tools/wowf_db/build.py build --questxp     # 잠긴 sha 의 파일만(대개 캐시)으로 기존 SQLite 에 적용

- 원천: QuestieDB 고정 커밋의 `support/Forever/QuestXP/xpDB-classic.lua`(클래식 기준 값)와 `xpDB-traces.lua`(플레이어 관찰 집계).
  애드온 TOC(`QuestieDB_Forever.toc`)가 classic 다음에 traces 를 읽어 같은 퀘스트 ID 를 덮어쓰므로 같은 순서로 합친다
  (겹침 2,497건 중 57건이 값이 달랐다 `[관찰]` 2026-12-04, 고정 sha e185058).
- 각 행은 `{퀘스트 레벨, 경험치}` 다. 경험치는 '퀘스트 레벨 이상이거나 5레벨 이하 차이'일 때의 기본 값이고,
  캐릭터 레벨에 따른 감쇠는 도구가 계산한다(`zone_xp.scaled_xp`). 이 표의 레벨은 감쇠 기준이라 `quests.level` 과 9건 다르다 `[관찰]`.
- 레벨이나 경험치가 0 이하인 행(이벤트용 -1)은 넣지 않고 세어 보고만 한다.
- `quest_xp` 에 없는 퀘스트는 경험치 값이 없는 것이다(0 이라는 뜻이 아니다). 6,361건 중 4,745건(74.6%)에 값이 있다 `[관찰]`.
"""
from __future__ import annotations

import json
import re
import sqlite3
import time
from pathlib import Path

CLASSIC_FILE = "support/Forever/QuestXP/xpDB-classic.lua"
TRACES_FILE = "support/Forever/QuestXP/xpDB-traces.lua"
QX_FILES = [CLASSIC_FILE, TRACES_FILE]

_ROW = re.compile(r"^\s*(?:QuestXP\.db)?\[(\d+)\]\s*=\s*\{\s*(-?\d+)\s*,\s*(-?\d+)\s*\}", re.M)

DDL = ("CREATE TABLE quest_xp(quest_id INTEGER PRIMARY KEY, level INTEGER NOT NULL, xp INTEGER NOT NULL, source TEXT NOT NULL)")


def parse_rows(text: str) -> dict[int, tuple[int, int]]:
    """Lua 텍스트의 `[id] = {레벨, 경험치}` 와 `QuestXP.db[id] = {레벨, 경험치}` 줄 → {id: (level, xp)}. 같은 id 는 뒤가 이긴다."""
    return {int(a): (int(b), int(c)) for a, b, c in _ROW.findall(text or "")}


def merge(classic: dict, traces: dict) -> tuple[dict[int, tuple[int, int, str]], dict]:
    """classic 위에 traces 를 덮어쓴다. 0 이하 행은 뺀다. 반환: ({id: (level, xp, source)}, 보고)."""
    out: dict[int, tuple[int, int, str]] = {}
    skipped = 0
    for src, rows in (("classic", classic), ("traces", traces)):
        for qid, (lv, xp) in rows.items():
            if lv <= 0 or xp <= 0:
                skipped += 1
                if src == "traces":          # 뒤 파일이 덮어쓰므로 앞 값도 쓰지 않는다(경험치 0 으로 읽힌다)
                    out.pop(qid, None)
                continue
            out[qid] = (lv, xp, src)
    overlap = set(classic) & set(traces)
    report = {"classic_rows": len(classic), "traces_rows": len(traces), "overlap": len(overlap),
              "overlap_differs": sum(1 for q in overlap if classic[q] != traces[q]),
              "traces_only": len(set(traces) - set(classic)), "non_positive_skipped": skipped, "rows": len(out)}
    return out, report


def apply_rows(con: sqlite3.Connection, rows: dict[int, tuple[int, int, str]], report: dict, sha: str | None = None) -> dict:
    """quest_xp 표를 새로 만든다(다시 실행해도 같은 결과). quests 표가 있으면 연결 현황을 보고에 더한다."""
    con.execute("DROP TABLE IF EXISTS quest_xp")
    con.execute(DDL)
    con.executemany("INSERT INTO quest_xp VALUES(?,?,?,?)", [(q, lv, xp, s) for q, (lv, xp, s) in sorted(rows.items())])
    if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='quests'").fetchone():
        total = con.execute("SELECT COUNT(*) FROM quests").fetchone()[0]
        linked = con.execute("SELECT COUNT(*) FROM quests q JOIN quest_xp x ON x.quest_id = q.id").fetchone()[0]
        report = dict(report, quests_total=total, quests_with_xp=linked, xp_ids_not_in_quests=len(rows) - linked)
    con.execute("CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT)")
    for k, v in (("questxp_sha", sha or ""), ("questxp_applied", time.strftime("%Y-%m-%dT%H:%M:%S")),
                 ("questxp_report", json.dumps(report, ensure_ascii=False))):
        con.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (k, v))
    con.commit()
    return report


def apply(db_path: Path, classic_text: str, traces_text: str, sha: str | None = None) -> dict:
    rows, report = merge(parse_rows(classic_text), parse_rows(traces_text))
    con = sqlite3.connect(str(db_path))
    try:
        return apply_rows(con, rows, report, sha)
    finally:
        con.close()
