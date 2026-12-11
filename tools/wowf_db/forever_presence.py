"""포에버 존재 근거 열(registry, ko, flag) 계산 (docs/39 11절). 표를 만들지 않고 DB 도 쓰지 않는다. 표준 라이브러리만.

한 칸에 "있음/없음" 결론을 저장하지 않고 증거를 열로 나눈다. 결론은 질의 쪽이 이 열에서 만든다.
- `registry`: 클라이언트 등록부·데이터에서 본 상태.
    data       데이터가 있다(아이템 `ItemSparse`, 퀘스트 `QuestV2` 의 id, 주문 `SpellName`). 퀘스트의 `QuestV2` 는 id 만 있고 이름 열이 없다.
    hotfix_en  `Item` 에 등록되어 있고 영어 핫픽스 레코드만 있다(아이템).
    stub       `Item` 행만 있고 데이터는 어디에도 없다(아이템). 존재 여부를 정할 수 없다.
    none       등록부에 id 가 없다(아이템). 클래식 출신 행의 "없음" 근거가 되지만 `delta` 행에서는 그렇지 않다(docs/39 11.2).
    unchecked  등록부가 없거나 모른다(NPC, 오브젝트, 퀘스트 중 `QuestV2` 에 없는 것).
- `ko`: 한국어 클라이언트의 문자열.
    has        DB 에 한글 이름이 있다.
    en_only    클라이언트 DB2 에 이름이 있으나 한국어 열이 영어다(아이템·주문 중 registry=data, 한글 이름 없음).
               퀘스트는 `QuestV2` 에 이름 열이 없어 이 값을 쓰지 않고 not_asked 로 둔다.
    no_record  영어 핫픽스만 있고 한국어 레코드를 보지 못했다(registry=hotfix_en).
    not_asked  위 어느 것도 아니다(알 수 없음). 서버가 답하지 않은 것과 같지 않다: 이 값은 등록부 분류일 뿐 서버 응답이 아니다.
- `evidence`: 이 판정에 쓴 원천 목록(`wago:<표>@<빌드>`). 등록부가 없는 종류는 빈 목록이다.
- `flag`: 존재와 별개의 성격 표시. internal(시험용·내부 이름), placeholder(`[UNUSED]`, `<NYI>` 같은 자리 표시),
  unreleased(`S0n` 시즌 표기. 클라이언트에는 있으나 열리지 않았을 수 있다 `[미검증]`).

원천 파일이 없으면: `Item`·`ItemSparse` 가 없는 아이템은 unchecked, `QuestV2` 가 없는 퀘스트는 unchecked 다.
`ItemSparse.enUS.hotfix.csv` 가 없으면 hotfix_en 을 가를 수 없어 그 아이템은 stub 으로 나온다(`missing_sources` 에 적힌다).
`Item`·`ItemSparse` CSV 가 비어 있으면 모든 id 가 none 이 되므로 PresenceError 로 멈춘다.

원천(읽기 전용 CSV): wago.tools `/db2/<표>/csv`(robots.txt 와 llms.txt 가 허용하는 경로)를 내려받아 둔 파일이다.
`<raw>/Item.enUS.csv`, `ItemSparse.enUS.csv`, `ItemSparse.enUS.hotfix.csv`(`useHotfixes=1`), `QuestV2.enUS.csv`.
이 모듈은 어떤 서버에도 접속하지 않는다.

    python -X utf8 tools/wowf_db/build.py forever-presence [--raw DIR]
"""
from __future__ import annotations

import csv
import json
import re
import sqlite3
from collections import Counter
from pathlib import Path

REGISTRY = ("data", "hotfix_en", "stub", "none", "unchecked")
KO = ("has", "en_only", "no_record", "not_asked")
FLAGS = ("internal", "placeholder", "unreleased")
KINDS = ("item", "quest", "spell", "npc", "object")
TABLE_OF = {"item": "items", "quest": "quests", "spell": "spells", "npc": "npcs", "object": "objects"}

FILES = {"item": "Item.enUS.csv", "sparse": "ItemSparse.enUS.csv", "hotfix": "ItemSparse.enUS.hotfix.csv",
         "quest": "QuestV2.enUS.csv"}

# 이름 패턴(이름 문자열만 보는 휴리스틱이며 판정이 아니다). 자리 표시가 먼저고 나머지 시험용·내부 표기는 internal 이다.
# 실제 이름에 흔한 낱말(old, monster, qa, temp, delete, dummy)은 낱말 단독으로는 보지 않는다: 머리 표기나 괄호 표기일 때만 본다.
_MARKS = r"test|dnt|dnd|unused|nyi|ph|pt|ptr|temp|old|delete|deleted|deprecated|qa"
_PLACEHOLDER = re.compile(r"^\s*(\[(UNUSED|PH)\]|<(UNUSED|NYI)>)", re.I)
_INTERNAL_MARKED = re.compile(rf"[(\[<]\s*(?:{_MARKS})\s*[)\]>]", re.I)            # "(PT)", "[DNT]", "(test)"
_INTERNAL_LEAD = re.compile(r"^\s*[\[<]|^\d+\.\d+\.\d+\s*-|^monster\s*-|(?-i:^QA[A-Z])", re.I)  # "[X]", "1.60.0 -", "Monster - ", "QAEnchant"
_INTERNAL_WORD = re.compile(r"\b(test|dnt|dnd|unused|nyi|deprecated|placeholder|delete)\b", re.I)        # 아이템·주문·오브젝트만
_WORD_KINDS = ("item", "spell", "object")
_UNRELEASED = re.compile(r"^\s*S0\d\b")


class PresenceError(ValueError):
    pass


def load_ids(path: Path, id_col: str = "ID") -> set[int]:
    """CSV 의 id 열을 정수 집합으로 읽는다. 파일이 없으면 PresenceError."""
    p = Path(path)
    if not p.is_file():
        raise PresenceError(f"원천 CSV 가 없다: {p.name}")
    out: set[int] = set()
    with p.open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            v = (row.get(id_col) or "").strip()
            if v.lstrip("-").isdigit():
                out.add(int(v))
    return out


class Registry:
    """등록부 집합 묶음. 파일이 없는 종류는 None 이고 그 종류는 unchecked 가 된다."""

    def __init__(self, item=None, sparse=None, hotfix=None, quest=None, build: str = ""):
        self.item, self.sparse, self.hotfix, self.quest = item, sparse, hotfix, quest
        self.build = build

    @classmethod
    def from_dir(cls, raw: Path) -> "Registry":
        raw = Path(raw)

        def opt(key):
            p = raw / FILES[key]
            return load_ids(p) if p.is_file() else None
        reg = cls(item=opt("item"), sparse=opt("sparse"), hotfix=opt("hotfix"), quest=opt("quest"), build=raw.name)
        for key, ids in (("item", reg.item), ("sparse", reg.sparse)):
            if ids is not None and not ids:                  # 빈 CSV 는 모든 id 를 none 으로 만든다
                raise PresenceError(f"원천 CSV 에 id 가 없다: {FILES[key]}")
        return reg

    def of(self, kind: str, rid: int) -> str:
        if kind == "item":
            if self.item is None or self.sparse is None:
                return "unchecked"
            if rid not in self.item:
                return "none"
            if rid in self.sparse:
                return "data"
            if self.hotfix is not None and rid in self.hotfix:
                return "hotfix_en"
            return "stub"
        if kind == "quest":
            return "data" if self.quest is not None and rid in self.quest else "unchecked"
        if kind == "spell":
            return "data"                  # 주문 행은 클라이언트 SpellName 에서 만들어진다(docs/39 11.4)
        return "unchecked"                 # npc, object: 클라이언트에 등록부가 없다


def evidence_of(kind: str, registry: str, build: str = "") -> list[str]:
    """판정에 쓴 원천 태그. 등록부가 없는(unchecked) 종류와 파일이 없던 경우는 빈 목록."""
    if registry == "unchecked":
        return []
    at = f"@{build}" if build else ""
    if kind == "item":
        tags = [f"wago:Item{at}", f"wago:ItemSparse{at}"]
        if registry == "hotfix_en":
            tags.append(f"wago:ItemSparse+hotfix(enUS){at}")
        return tags
    if kind == "quest":
        return [f"wago:QuestV2{at}"]
    if kind == "spell":
        return ["wago:SpellName"]
    return []


def flags_of(name_en: str | None, kind: str = "item") -> list[str]:
    n = (name_en or "").strip()
    if not n:
        return []
    out = []
    if _PLACEHOLDER.search(n):
        out.append("placeholder")
    elif _INTERNAL_LEAD.search(n) or _INTERNAL_MARKED.search(n) or (kind in _WORD_KINDS and _INTERNAL_WORD.search(n)):
        out.append("internal")
    if _UNRELEASED.search(n):
        out.append("unreleased")
    return out


def ko_of(name_ko: str | None, registry: str, kind: str = "item") -> str:
    if (name_ko or "").strip():
        return "has"
    if registry == "data" and kind != "quest":      # QuestV2 에는 이름 열이 없어 영어뿐인지 알 수 없다
        return "en_only"
    if registry == "hotfix_en":
        return "no_record"
    return "not_asked"


def compute(db_path: Path, reg: Registry) -> list[dict]:
    """DB 를 읽기 전용으로 열어 종류별 (id, origin, registry, ko, flags) 행을 만든다. 한글 이름이 빈 행만이 아니라 전부 계산한다."""
    p = Path(db_path)
    if not p.is_file():
        raise PresenceError(f"DB 파일이 없다: {p}")
    # as_uri 가 '#', '%', 공백, 한글을 이스케이프한다. as_posix 로 만들면 '#' 뒤가 잘려 읽기 전용이 풀린다.
    con = sqlite3.connect(p.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        rows: list[dict] = []
        seen = 0
        for kind in KINDS:
            table = TABLE_OF[kind]
            try:
                cols = {r[1] for r in con.execute(f"PRAGMA table_info({table})")}
            except sqlite3.DatabaseError as e:
                raise PresenceError(f"SQLite DB 가 아니다: {p} ({e})") from e
            if not cols:
                continue
            seen += 1
            org = "origin" if "origin" in cols else "NULL"
            for rid, ko, en, o in con.execute(f"SELECT id, name_ko, name_en, {org} FROM {table}"):
                r = reg.of(kind, rid)
                rows.append({"kind": kind, "id": rid, "origin": o, "registry": r, "ko": ko_of(ko, r, kind),
                             "flags": flags_of(en, kind), "evidence": evidence_of(kind, r, reg.build)})
        if not seen:
            raise PresenceError(f"읽을 표가 하나도 없다({', '.join(TABLE_OF.values())}): {p}")
        return rows
    finally:
        con.close()


def summarize(rows: list[dict]) -> dict:
    """한글 이름이 빈 행(ko != has)만 종류×registry×origin·flag 로 센다. by_ko 는 모든 행의 종류×ko 다. 행별 evidence 는 compute() 에만 있다."""
    empty = [r for r in rows if r["ko"] != "has"]
    by = Counter((r["kind"], r["registry"]) for r in empty)
    by_origin = Counter((r["kind"], r["registry"], r["origin"] or "-") for r in empty)
    fl = Counter((r["kind"], f) for r in empty for f in r["flags"])
    ko = Counter((r["kind"], r["ko"]) for r in rows)
    return {
        "rows": len(rows),
        "empty": len(empty),
        "by_registry": {f"{k}/{g}": n for (k, g), n in sorted(by.items())},
        "by_registry_origin": {f"{k}/{g}/{o}": n for (k, g, o), n in sorted(by_origin.items())},
        "flags": {f"{k}/{f}": n for (k, f), n in sorted(fl.items())},
        "by_ko": {f"{k}/{g}": n for (k, g), n in sorted(ko.items())},
    }


def run(db_path: Path, raw_dir: Path) -> dict:
    reg = Registry.from_dir(raw_dir)
    missing = [FILES[k] for k, v in (("item", reg.item), ("sparse", reg.sparse), ("hotfix", reg.hotfix), ("quest", reg.quest)) if v is None]
    rows = compute(db_path, reg)
    out = summarize(rows)
    out["missing_sources"] = missing
    return out


if __name__ == "__main__":      # pragma: no cover
    import sys
    here = Path(__file__).resolve().parent
    raw = Path(sys.argv[1]) if len(sys.argv) > 1 else here.parent.parent / "data" / "db" / "raw" / "wago" / "1.60.1.71346"
    print(json.dumps(run(here.parent.parent / "data" / "db" / "local.sqlite", raw), ensure_ascii=False, indent=1))
