"""wowsims/forever(MIT) 아이템 능력치·무기 피해 → SQLite `items` 열(F2b). 표준 라이브러리만 쓴다.

    python -X utf8 tools/wowf_db/build.py build --wowsims     # 잠긴 sha 의 파일 4개만 받아 기존 SQLite 에 적용

- 원천: github.com/wowsims/forever 의 고정 커밋. `assets/database/db.json`(장비 아이템), `assets/database/leftover_db.json`
  (그 밖의 장비), `proto/common.proto`(능력치 번호 → 이름, `enum Stat`), 루트 `LICENSE`(MIT).
- [관찰] wowsims 는 포에버 클라이언트(`tools/database/generator-settings.json` 의 Product `wowf`)의 DB2 에서 db.json 을 만든다.
  어느 클라이언트 빌드인지는 저장소에 남지 않는다 `[미검증]`. 그래서 wago ItemSparse@71139 와 겹치는 아이템의 품질·템렙·요구
  레벨이 같은지 세어 보고한다(report.agree, build.apply_wowsims 가 ItemSparse 캐시를 넘길 때).
- 쓰는 값: 기본 수치(`scalingOptions["0"]`)의 능력치(stats), 무기 최소·최대 피해와 초당 피해, 무기 속도, 그리고 비어 있는 품질
  보정. `sources`, `phase`, `procRate` 같은 wowsims 자체 판단·다른 원천(AtlasLoot, Questie, wowhead) 값은 쓰지 않는다.
- 무작위 접미사(randomSuffixOptions)가 있는 아이템은 접미사 능력치가 빠진 기본 수치다 → random_suffix=1 로 표시한다.
- 새 행은 만들지 않는다. 이미 있는 items 행만 채운다(품질 등은 coalesce: wago 값이 먼저).
"""
from __future__ import annotations

import json
import re
import sqlite3
import time
from pathlib import Path

WS_REPO = "wowsims/forever"
WS_LICENSE = "LICENSE"
WS_PROTO = "proto/common.proto"
WS_DB = "assets/database/db.json"
WS_LEFTOVER = "assets/database/leftover_db.json"
WS_FILES = [WS_LICENSE, WS_PROTO, WS_DB, WS_LEFTOVER]
WS_PIN = "6d9f826e21a1a0f5b0a93c79e26f63917aa77cf9"      # 처음 고정한 커밋(2026-12-03T08:41:14Z master)
WS_LICENSE_SHORT = "MIT (Copyright (c) 2022 wowsims team)"

# items 에 붙는 열
COLS = {"stats": "TEXT", "weapon_min_damage": "REAL", "weapon_max_damage": "REAL", "weapon_dps": "REAL",
        "weapon_speed": "REAL", "random_suffix": "INTEGER", "item_set_name": "TEXT", "stats_source": "TEXT"}


class WowsimsError(RuntimeError):
    pass


def parse_stat_enum(proto_src: str) -> dict[int, str]:
    """`enum Stat { StatStrength = 0; ... }` → {0: "Strength", ...}. 블록이 없거나 비면 실패(번호를 추측하지 않는다)."""
    m = re.search(r"\benum\s+Stat\s*\{(.*?)\n\}", proto_src, re.S)
    if not m:
        raise WowsimsError("common.proto 에 enum Stat 이 없다")
    out = {int(n): name for name, n in re.findall(r"^\s*Stat(\w+)\s*=\s*(\d+)\s*;", m.group(1), re.M)}
    if not out:
        raise WowsimsError("enum Stat 이 비었다")
    return out


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def item_rows(db_obj: dict, leftover_obj: dict | None, stat_names: dict[int, str], tag: str) -> dict[int, dict]:
    """db.json(우선) + leftover_db.json 의 items → {id: 행}. 능력치 키는 enum 이름(Strength, Agility, ...)."""
    out: dict[int, dict] = {}
    for part, obj in (("db", db_obj), ("leftover", leftover_obj or {})):
        for x in obj.get("items") or []:
            iid = x.get("id")
            if not isinstance(iid, int) or iid in out:
                continue
            so = (x.get("scalingOptions") or {}).get("0") or {}
            stats = {}
            for k, v in (so.get("stats") or {}).items():
                name = stat_names.get(int(k)) if str(k).isdigit() else None
                if name is None:
                    raise WowsimsError(f"아이템 {iid}: 알 수 없는 능력치 번호 {k}")
                if _num(v):
                    stats[name] = v
            out[iid] = {"id": iid, "quality": _num(x.get("quality")), "item_level": _num(so.get("ilvl")),
                        "required_level": _num(x.get("reqLvl")),
                        "stats": json.dumps(stats, ensure_ascii=False, sort_keys=True) if stats else None,
                        "weapon_min_damage": _num(so.get("weaponDamageMin")),
                        "weapon_max_damage": _num(so.get("weaponDamageMax")),
                        "weapon_dps": round(so["unroundedDps"], 2) if _num(so.get("unroundedDps")) else None,
                        "weapon_speed": _num(x.get("weaponSpeed")),
                        "random_suffix": 1 if x.get("randomSuffixOptions") else None,
                        "item_set_name": x.get("setName") if isinstance(x.get("setName"), str) else None,
                        "stats_source": f"{tag}:{part}"}
    return out


def compare_reference(rows: dict[int, dict], reference: dict[int, tuple] | None) -> dict:
    """wowsims 값과 클라이언트 표(wago ItemSparse: id → (품질, 템렙, 요구 레벨))를 겹치는 아이템끼리 비교한다.
    로컬 items 의 템렙·요구 레벨은 QuestieDB 값이 먼저라 비교 기준으로 쓰지 않는다."""
    out = {"compared": 0, "quality": 0, "item_level": 0, "required_level": 0, "differ": []}
    for iid, r in rows.items():
        ref = (reference or {}).get(iid)
        if ref is None:
            continue
        out["compared"] += 1
        for k, mine in zip(("quality", "item_level", "required_level"), ref):
            theirs = r[k] if r[k] is not None else (0 if k != "quality" else None)
            if mine == theirs:
                out[k] += 1
            elif len(out["differ"]) < 10:
                out["differ"].append({"id": iid, "field": k, "itemsparse": mine, "wowsims": theirs})
    return out


def apply(db_path: Path, db_src: str, leftover_src: str | None, proto_src: str, sha: str, log=print,
          reference: dict[int, tuple] | None = None) -> dict:
    """items 에 열을 붙이고(없으면) 채운다. 매번 wowsims 열을 비운 뒤 다시 채운다(한 트랜잭션).
    reference: wago ItemSparse 의 id → (품질, 템렙, 요구 레벨). 있으면 report.agree 에 일치 건수를 남긴다."""
    db_path = Path(db_path)
    if not db_path.is_file():
        return {"skipped": "local.sqlite 없음"}
    tag = f"wowsims@{sha[:7]}"
    stat_names = parse_stat_enum(proto_src)
    rows = item_rows(json.loads(db_src), json.loads(leftover_src) if leftover_src else None, stat_names, tag)
    con = sqlite3.connect(str(db_path), timeout=30)
    try:
        if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='items'").fetchone():
            return {"skipped": "items 표 없음"}
        have_cols = {c[1] for c in con.execute("PRAGMA table_info(items)")}
        with con:
            for c, ty in COLS.items():
                if c not in have_cols:
                    con.execute(f"ALTER TABLE items ADD COLUMN {c} {ty}")
            con.execute("UPDATE items SET " + ", ".join(f"{c}=NULL" for c in COLS))
            cur = {r[0]: r[1:] for r in con.execute("SELECT id, quality, item_level, required_level FROM items")}
            q_before = sum(1 for v in cur.values() if v[0] is None)
            joined = with_stats = with_weapon = q_filled = 0
            for iid, r in rows.items():
                if iid not in cur:
                    continue
                joined += 1
                q = cur[iid][0]
                if q is None and r["quality"] is not None:
                    q_filled += 1
                with_stats += 1 if r["stats"] else 0
                with_weapon += 1 if r["weapon_max_damage"] else 0
                con.execute("UPDATE items SET " + ", ".join(f"{c}=?" for c in COLS) +
                            ", quality=coalesce(quality,?), item_level=coalesce(item_level,?), "
                            "required_level=coalesce(required_level,?) WHERE id=?",
                            [r[c] for c in COLS] + [r["quality"], r["item_level"], r["required_level"], iid])
                s = con.execute("SELECT source FROM sources WHERE entity_kind='item' AND entity_id=?", (iid,)).fetchone()
                if s is None:
                    con.execute("INSERT INTO sources VALUES('item',?,?,?,?)", (iid, tag, sha[:16], WS_LICENSE_SHORT))
                elif tag not in (s[0] or ""):
                    con.execute("UPDATE sources SET source=?, license=coalesce(license,'') || ' | ' || ? "
                                "WHERE entity_kind='item' AND entity_id=?", (f"{s[0]} + {tag}", WS_LICENSE_SHORT, iid))
            q_after = con.execute("SELECT COUNT(*) FROM items WHERE quality IS NULL").fetchone()[0]
            rep = {"source": tag, "wowsims_items": len(rows), "joined": joined, "not_in_local": len(rows) - joined,
                   "with_stats": with_stats, "with_weapon_damage": with_weapon,
                   "random_suffix": sum(1 for i, r in rows.items() if i in cur and r["random_suffix"]),
                   "quality_null_before": q_before, "quality_filled": q_filled, "quality_null_after": q_after,
                   "agree": compare_reference(rows, reference), "stat_enum": len(stat_names)}
            con.execute("CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT)")
            for k, v in (("wowsims_sha", sha), ("wowsims_applied", time.strftime("%Y-%m-%dT%H:%M:%S")),
                         ("wowsims_report", json.dumps(rep, ensure_ascii=False))):
                con.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (k, v))
    finally:
        con.close()
    log(f"  wowsims: {joined}/{len(rows)} 아이템 연결, 능력치 {with_stats}, 품질 보정 {q_filled}")
    return rep
