"""What's Training(MIT) 포에버(Camelot) 직업 교관 데이터 → SQLite `trainer_spells`, `quest_spells`. 표준 라이브러리만 쓴다.

    python -X utf8 tools/wowf_db/build.py build --training     # 잠긴 sha 의 파일 11개만 받아 기존 SQLite 에 적용

- 원천: github.com/fusionpit/WhatsTraining 의 고정 커밋. `Classes/Camelot/<직업>.lua`(교관 주문: 배우는 레벨, 비용(코퍼),
  선행 주문, 특성 요구), `Classes/Camelot/QuestSpells.lua`(퀘스트로 배우는 직업 주문), 루트 `LICENSE`(MIT).
- [관찰] Camelot 은 포에버다: TOC 가 `[AllowLoadGameType camelot]` 에서 ForeverCore, ClassTrainerPlusForever 를 선택 의존으로
  두고 Interface 16001 을 선언한다. 데이터에 포에버 주문 ID(예 1296017)와 스카이본 종족(95, 96)이 있다.
- Lua 는 실행하지 않는다. `class.spellsByLevel = {...}`, `local QuestSpells = {...}` 리터럴 표 하나씩만 `api_catalog._Parser` 로
  읽는다. 지역 변수 참조가 섞인 다른 표(overriddenGroups 등)는 읽지 않는다.
- 비용은 교관 기본 가격이다. 평판 할인은 반영하지 않는다 `[미검증]`.
"""
from __future__ import annotations

import json
import re
import sqlite3
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ASK_DIR = HERE.parent / "wowf_ask"
if str(ASK_DIR) not in sys.path:
    sys.path.insert(0, str(ASK_DIR))

from api_catalog import LuaParseError, _Parser  # noqa: E402  (재사용, 수정 금지)

WT_REPO = "fusionpit/WhatsTraining"
WT_PIN = "59763c2105428ccf99926919824c23d850bfbaa4"      # 처음 고정한 커밋(2026-11-26T14:56:35Z master)
CLASSES = ["Druid", "Hunter", "Mage", "Paladin", "Priest", "Rogue", "Shaman", "Warlock", "Warrior"]
WT_LICENSE = "LICENSE"
WT_QUEST = "Classes/Camelot/QuestSpells.lua"
WT_CLASS_FILES = [f"Classes/Camelot/{c}.lua" for c in CLASSES]
WT_FILES = [WT_LICENSE] + WT_CLASS_FILES + [WT_QUEST]
WT_LICENSE_SHORT = "MIT (Copyright (c) 2019, What's Training)"

SCHEMA = """
DROP TABLE IF EXISTS trainer_spells;
DROP TABLE IF EXISTS quest_spells;
CREATE TABLE trainer_spells(class_token TEXT NOT NULL, spell_id INTEGER NOT NULL, level INTEGER NOT NULL, cost INTEGER,
  required_ids TEXT, required_talent_id INTEGER, race TEXT, faction TEXT, name_ko TEXT, name_en TEXT, source TEXT NOT NULL,
  PRIMARY KEY(class_token, spell_id, level));
CREATE INDEX trainer_spells_spell ON trainer_spells(spell_id);
CREATE TABLE quest_spells(class_token TEXT NOT NULL, spell_id INTEGER NOT NULL, races TEXT, level INTEGER, areas TEXT,
  quests TEXT, name_ko TEXT, name_en TEXT, source TEXT NOT NULL);
CREATE INDEX quest_spells_spell ON quest_spells(spell_id);
"""


class TrainingError(RuntimeError):
    pass


def _table_after(src: str, pattern: str):
    m = re.search(pattern, src)
    if not m:
        raise TrainingError(f"표가 없다: {pattern}")
    p = _Parser(src[m.end() - 1:])
    p.expect("op", "{")
    try:
        return p.table(1)
    except LuaParseError as ex:
        raise TrainingError(f"파싱 실패({pattern}): {ex}") from None


def _arr(v) -> list:
    """파서 결과의 배열 부분: list 그대로, dict 면 `$array`."""
    if isinstance(v, list):
        return v
    if isinstance(v, dict):
        return list(v.get("$array") or [])
    return []


def _ints(v) -> list[int]:
    return [x for x in _arr(v) if isinstance(x, int) and not isinstance(x, bool)]


def _num(v):
    return v if isinstance(v, int) and not isinstance(v, bool) else None


def _scalar(v):
    if isinstance(v, (int, str)) and not isinstance(v, bool):
        return str(v)
    if isinstance(v, (list, dict)):
        return json.dumps(_arr(v) if _arr(v) else v, ensure_ascii=False, sort_keys=True)
    return None


def parse_class(src: str) -> tuple[str, list[dict]]:
    """직업 파일 → (직업 토큰, [{spell_id, level, cost, required_ids, required_talent_id, race, faction}])."""
    m = re.search(r'wt\.forClass\("([A-Z]+)"\)', src)
    if not m:
        raise TrainingError("wt.forClass 가 없다")
    tbl = _table_after(src, r"\bclass\.spellsByLevel\s*=\s*\{")
    out = []
    for lvl, entries in tbl.items() if isinstance(tbl, dict) else []:
        if not str(lvl).lstrip("-").isdigit():
            continue
        for e in _arr(entries):
            if not isinstance(e, dict) or _num(e.get("id")) is None:
                continue
            out.append({"spell_id": e["id"], "level": int(lvl), "cost": _num(e.get("cost")),
                        "required_ids": json.dumps(_ints(e.get("requiredIds"))) if e.get("requiredIds") else None,
                        "required_talent_id": _num(e.get("requiredTalentId")), "race": _scalar(e.get("race")),
                        "faction": _scalar(e.get("faction"))})
    if not out:
        raise TrainingError(f"{m.group(1)}: spellsByLevel 이 비었다")
    return m.group(1), out


def parse_quest_spells(src: str) -> list[dict]:
    tbl = _table_after(src, r"\blocal\s+QuestSpells\s*=\s*\{")
    out = []
    for cls, spells in (tbl.items() if isinstance(tbl, dict) else []):
        if not isinstance(spells, dict):
            continue
        for sid, variants in spells.items():
            if not str(sid).isdigit():
                continue
            for v in _arr(variants):
                if not isinstance(v, dict):
                    continue
                areas = _ints(v.get("areas")) or ([v["area"]] if _num(v.get("area")) is not None else [])
                out.append({"class_token": cls, "spell_id": int(sid), "races": json.dumps(_ints(v.get("races"))),
                            "level": _num(v.get("level")), "areas": json.dumps(areas),
                            "quests": json.dumps(_ints(v.get("quests")))})
    return out


def apply(db_path: Path, texts: dict[str, str], sha: str, log=print) -> dict:
    """두 표를 지우고 다시 채운다(한 트랜잭션). texts: 잠긴 경로 → 내용."""
    db_path = Path(db_path)
    if not db_path.is_file():
        return {"skipped": "local.sqlite 없음"}
    tag = f"whatstraining@{sha[:7]}"
    rows, per_class = [], {}
    for path in WT_CLASS_FILES:
        tok, rs = parse_class(texts[path])
        per_class[tok] = len(rs)
        rows += [dict(r, class_token=tok) for r in rs]
    qrows = parse_quest_spells(texts[WT_QUEST])
    con = sqlite3.connect(str(db_path), timeout=30)
    try:
        names = {}
        if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='spells'").fetchone():
            names = {r[0]: (r[1], r[2]) for r in con.execute("SELECT id, name_ko, name_en FROM spells")}
        seen, dup = set(), 0
        with con:
            con.executescript("BEGIN;" + SCHEMA)
            for r in rows:
                k = (r["class_token"], r["spell_id"], r["level"])
                if k in seen:
                    dup += 1
                    continue
                seen.add(k)
                nk, ne = names.get(r["spell_id"], (None, None))
                con.execute("INSERT INTO trainer_spells VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                            (r["class_token"], r["spell_id"], r["level"], r["cost"], r["required_ids"],
                             r["required_talent_id"], r["race"], r["faction"], nk, ne, tag))
            for r in qrows:
                nk, ne = names.get(r["spell_id"], (None, None))
                con.execute("INSERT INTO quest_spells VALUES(?,?,?,?,?,?,?,?,?)",
                            (r["class_token"], r["spell_id"], r["races"], r["level"], r["areas"], r["quests"], nk, ne, tag))
            rep = {"source": tag, "trainer_spells": len(seen), "duplicates_skipped": dup, "per_class": per_class,
                   "quest_spells": len(qrows),
                   "spell_in_db": sum(1 for k in seen if k[1] in names) if names else None,
                   "with_cost": sum(1 for r in rows if r["cost"] is not None)}
            con.execute("CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT)")
            for k, v in (("whatstraining_sha", sha), ("whatstraining_applied", time.strftime("%Y-%m-%dT%H:%M:%S")),
                         ("whatstraining_report", json.dumps(rep, ensure_ascii=False))):
                con.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (k, v))
    finally:
        con.close()
    log(f"  whatstraining: 교관 주문 {rep['trainer_spells']}행, 퀘스트 주문 {rep['quest_spells']}행")
    return rep
