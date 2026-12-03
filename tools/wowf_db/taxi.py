"""비행 경로(wago DB2 TaxiNodes, TaxiPath) → 로컬 DB 표 taxi_nodes, taxi_paths. 표준 라이브러리만 쓴다.

    python -X utf8 tools/wowf_db/taxi.py [--db data/db/local.sqlite] [--raw data/db/raw] [--update]

- 받기는 wago.py 와 같은 규칙(CSV 경로만, 순차, 간격, 캐시, SHA-256 잠금)을 쓰고, 잠금은 SOURCES.lock.json 과 따로
  TAXI.lock.json 에 둔다(빌드 본체와 분리해 다른 변경과 충돌하지 않게).
- 이미 만든 DB 에 두 표만 다시 쓴다(있으면 지우고 새로 만든다). 다른 표는 건드리지 않는다.
- 노드의 지역(area_id)은 노드 이름의 쉼표 뒤 지역 이름(예: "Sentinel Hill, Westfall")을 zone_levels.name_en 과 맞춘
  휴리스틱이다(match='name_suffix'). 맞는 지역이 하나가 아니면 비워 둔다. 진영은 MountCreatureID_0(호드 탈것)과
  MountCreatureID_1(얼라이언스 탈것)이 0이 아닌지로 본다(관찰: 스톰윈드 노드는 _1 만, 언더시티 노드는 _0 만 있다).
- 퀘스트 전용 경로("Quest Path ..."), 옛 노드("zzOLD"), 운송 표식("Transport, ...", "Generic, ...")과 탈것이 없는 노드는 뺀다.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import wago  # noqa: E402

REPO_ROOT = HERE.parent.parent
RAW_DIR = REPO_ROOT / "data" / "db" / "raw"
DB_PATH = REPO_ROOT / "data" / "db" / "local.sqlite"
LOCK_PATH = HERE / "TAXI.lock.json"
TABLES = [("TaxiNodes", ("enUS", "koKR")), ("TaxiPath", ("enUS",))]
SKIP_PREFIX = ("Quest Path", "zzOLD", "Transport,", "Generic,")
SCHEMA = """
DROP TABLE IF EXISTS taxi_nodes;
DROP TABLE IF EXISTS taxi_paths;
CREATE TABLE taxi_nodes(id INTEGER PRIMARY KEY, name_en TEXT, name_ko TEXT, continent_id INTEGER, x REAL, y REAL,
  horde INTEGER NOT NULL, alliance INTEGER NOT NULL, zone_hint TEXT, area_id INTEGER, ui_map_id INTEGER, match TEXT);
CREATE TABLE taxi_paths(id INTEGER PRIMARY KEY, from_node INTEGER NOT NULL, to_node INTEGER NOT NULL, cost INTEGER);
CREATE INDEX taxi_paths_from ON taxi_paths(from_node);
"""


def zone_hint(name: str) -> str:
    return name.rsplit(",", 1)[1].strip() if "," in name else name.strip()


def match_zone(hint: str, zones: list[tuple]) -> tuple | None:
    """zones: [(area_id, ui_map_id, name_en)]. 정확히 같은 이름 > 'The '+이름 > 이름으로 시작하는 지역. 후보가 하나일 때만."""
    h = hint.casefold()
    for rule in (lambda n: n == h, lambda n: n == "the " + h, lambda n: n.startswith(h + " ")):
        hit = {(a, u) for a, u, n in zones if n and rule(n.casefold())}
        if len(hit) == 1:
            return next(iter(hit))
        if len(hit) > 1:
            return None
    return None


def transform(nodes_en: list[dict], nodes_ko: list[dict], paths: list[dict], zones: list[tuple]) -> tuple[list, list, dict]:
    ko = {r["ID"]: r.get("Name_lang") for r in nodes_ko}
    out, unmatched, skipped = [], [], 0
    for r in nodes_en:
        name = (r.get("Name_lang") or "").strip()
        h, a = int(r["MountCreatureID_0"] or 0) != 0, int(r["MountCreatureID_1"] or 0) != 0
        if not name or name.startswith(SKIP_PREFIX) or not (h or a):
            skipped += 1
            continue
        hint = zone_hint(name)
        m = match_zone(hint, zones)
        if m is None:
            unmatched.append(name)
        out.append((int(r["ID"]), name, ko.get(r["ID"]) or None, int(r["ContinentID"]), float(r["Pos_0"]), float(r["Pos_1"]),
                    int(h), int(a), hint, m[0] if m else None, m[1] if m else None, "name_suffix" if m else None))
    keep = {n[0] for n in out}
    prow = [(int(p["ID"]), int(p["FromTaxiNode"]), int(p["ToTaxiNode"]), int(p["Cost"] or 0)) for p in paths
            if int(p["FromTaxiNode"]) in keep and int(p["ToTaxiNode"]) in keep]
    rep = {"nodes": len(out), "nodes_skipped": skipped, "nodes_zone_matched": sum(1 for n in out if n[9]),
           "nodes_unmatched": unmatched, "paths": len(prow)}
    return out, prow, rep


def apply(db_path: Path, raw_dir: Path, update: bool = False, fetch=None, lock_path: Path = LOCK_PATH, log=print) -> dict:
    lock = json.loads(lock_path.read_text(encoding="utf-8")) if lock_path.is_file() else {"build": wago.WAGO_BUILD}
    got = wago.fetch_tables(lock, raw_dir, update=update, fetch=fetch, log=log, tables=TABLES)
    lock_path.write_text(json.dumps(got["lock"], ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    build = got["lock"].get("build", wago.WAGO_BUILD)
    req = ["ID", "Name_lang", "ContinentID", "Pos_0", "Pos_1", "MountCreatureID_0", "MountCreatureID_1"]
    en = wago.read_csv(raw_dir, "TaxiNodes", "enUS", req, build)
    ko = wago.read_csv(raw_dir, "TaxiNodes", "koKR", ["ID", "Name_lang"], build)
    paths = wago.read_csv(raw_dir, "TaxiPath", "enUS", ["ID", "FromTaxiNode", "ToTaxiNode", "Cost"], build)
    con = sqlite3.connect(db_path)
    try:
        zones = [tuple(r) for r in con.execute("SELECT DISTINCT area_id, ui_map_id, name_en FROM zone_levels WHERE area_id IS NOT NULL")]
        nodes, prow, rep = transform(en, ko, paths, zones)
        con.executescript(SCHEMA)
        con.executemany("INSERT INTO taxi_nodes VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", nodes)
        con.executemany("INSERT INTO taxi_paths VALUES (?,?,?,?)", prow)
        rep.update(source=wago.WAGO_BASE.split("/{")[0] + f" TaxiNodes/TaxiPath@{build}", stats=got["stats"])
        con.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('taxi_report', ?)", (json.dumps(rep, ensure_ascii=False),))
        con.commit()
    finally:
        con.close()
    return rep


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="비행 경로 표(taxi_nodes, taxi_paths)를 로컬 DB 에 추가")
    ap.add_argument("--db", type=Path, default=DB_PATH)
    ap.add_argument("--raw", type=Path, default=RAW_DIR)
    ap.add_argument("--update", action="store_true", help="잠금을 무시하고 새로 받는다")
    a = ap.parse_args(argv)
    if not a.db.is_file():
        ap.error(f"DB 가 없다: {a.db}")
    rep = apply(a.db, a.raw, update=a.update)
    print(json.dumps({k: v for k, v in rep.items() if k != "nodes_unmatched"}, ensure_ascii=False),
          f"\n지역을 못 맞춘 노드 {len(rep['nodes_unmatched'])}개:", ", ".join(rep["nodes_unmatched"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
