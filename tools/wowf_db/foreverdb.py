"""forever-db(ForeverDB) 병합 DB 릴리스 → SQLite 보강 표와 포에버 전용 행. 표준 라이브러리만 쓴다. docs/27.

    python -X utf8 tools/wowf_db/build.py build --foreverdb            # 잠긴 sha256 의 릴리스 파일로 적용(없으면 받기)
    python -X utf8 tools/wowf_db/build.py build --foreverdb --update   # 지금 `latest` 릴리스로 다시 고정

- 원천: github.com/foreverfraddons/forever-db 의 `latest` 릴리스 `forever.json.gz`(병합 결과 전체). 태그가 움직이므로 버전 문자열,
  릴리스 대상 커밋, 파일 sha256, 크기를 잠금(`SOURCES.lock.json` 의 `foreverdb`)에 남기고, 캐시가 sha256 과 다르면 실패한다.
- 라이선스: 병합 데이터 전체 GPL-3.0(원천별 고지는 `ForeverDB/LICENSE-*.txt`, 같은 커밋으로 고정해 받음). 사용자 결정(2026-12-03):
  우리 배포도 GPL-3.0 으로 소스·데이터를 연다.
- 원 출처를 다시 병합하지 않는다. 우리 DB 의 값은 덮어쓰지 않는다(빈 행·빈 표만 더함). 겹치는 값은 validate.py 가 비교한다.
- 가져오는 것: 드롭 확률(`fdb_drop_rates`), 처치당 골드(`fdb_npc_gold`), 판매처와 관측 가격(`fdb_vendor_items`), 이동망
  (`fdb_travel`: 비행 지점·경로, 배/비행선 부두·노선, 포털, 순간이동), 비행 조련사(`fdb_taxi`), 포에버 전용 행(우리 DB 에 없는
  npc/object/item/quest). 주간 소요 시간(qwk)은 가져오지 않는다(사용자 결정).
"""
from __future__ import annotations

import gzip
import hashlib
import json
import re
import sqlite3
import subprocess
import time
from pathlib import Path

FDB_REPO = "foreverfraddons/forever-db"
FDB_TAG = "latest"
FDB_ASSET = "forever.json.gz"
FDB_LICENSE_FILES = ["ForeverDB/LICENSE-DATA.txt", "ForeverDB/LICENSE-AllTheThings.txt", "ForeverDB/LICENSE-pfQuest.txt",
                     "ForeverDB/LICENSE-DropTables.txt"]
DROP_CAP = 40                 # 아이템마다 확률이 있는 출처 상위 N(ForeverDB 애드온과 같은 기준) + 우리 npc_drops 에 있는 쌍
HANGUL = re.compile("[가-힣]")
DROP_KIND = {"drop": "npc", "odrop": "object", "idrop": "item", "skin": "skin"}

SCHEMA = """
DROP TABLE IF EXISTS fdb_drop_rates; DROP TABLE IF EXISTS fdb_npc_gold; DROP TABLE IF EXISTS fdb_vendor_items;
DROP TABLE IF EXISTS fdb_travel; DROP TABLE IF EXISTS fdb_taxi;
CREATE TABLE fdb_drop_rates(item_id INTEGER NOT NULL, source_kind TEXT NOT NULL, sources TEXT NOT NULL,
  kept INTEGER NOT NULL, total_with_rate INTEGER NOT NULL, PRIMARY KEY(item_id, source_kind)) WITHOUT ROWID;
CREATE TABLE fdb_npc_gold(npc_id INTEGER PRIMARY KEY, avg_copper INTEGER, min_copper INTEGER, max_copper INTEGER, kills INTEGER);
CREATE TABLE fdb_vendor_items(item_id INTEGER NOT NULL, npc_id INTEGER NOT NULL, price INTEGER, stack INTEGER,
  requirements TEXT, in_local INTEGER, PRIMARY KEY(item_id, npc_id));
CREATE INDEX fdb_vendor_npc ON fdb_vendor_items(npc_id);
CREATE TABLE fdb_travel(kind TEXT NOT NULL, id TEXT NOT NULL, name TEXT, data TEXT NOT NULL, PRIMARY KEY(kind, id));
CREATE TABLE fdb_taxi(id INTEGER PRIMARY KEY, name_en TEXT, name_ko TEXT, continent_id INTEGER, x REAL, y REAL, z REAL,
  flags INTEGER, mount_horde INTEGER, mount_alliance INTEGER);
"""
TRAVEL_KINDS = ("TaxiNodes", "TaxiPaths", "Docks", "Routes", "Portals", "Teleports")


class ForeverDbError(RuntimeError):
    pass


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def cache_path(raw_dir: Path, version: str) -> Path:
    return Path(raw_dir) / "foreverfraddons_forever-db" / version / FDB_ASSET


def release_info(run=subprocess.run) -> dict:
    """`latest` 릴리스의 버전(본문 'ForeverDB <버전>'), 대상 커밋, 자산 sha256/크기. gh 를 쓴다."""
    r = run(["gh", "release", "view", FDB_TAG, "-R", FDB_REPO, "--json", "body,targetCommitish,assets,publishedAt"],
            capture_output=True, timeout=120)
    if r.returncode != 0:
        raise ForeverDbError(f"gh release view 실패: {r.stderr.decode('utf-8', 'replace')[:200]}")
    j = json.loads(r.stdout.decode("utf-8"))
    m = re.search(r"ForeverDB\s+(\d{4}\.\d{2}\.\d{2}\.\d+)", j.get("body") or "")
    a = next((x for x in j.get("assets", []) if x.get("name") == FDB_ASSET), None)
    if not m or not a:
        raise ForeverDbError("릴리스 본문에 버전이 없거나 forever.json.gz 자산이 없다")
    h = re.search(r"Hash\s+([0-9a-f]{8,})", j.get("body") or "")
    tags = run(["gh", "api", f"repos/{FDB_REPO}/tags?per_page=5"], capture_output=True, timeout=120)
    commit = None
    if tags.returncode == 0:
        commit = next((t["commit"]["sha"] for t in json.loads(tags.stdout.decode("utf-8")) if t["name"] == "v" + m.group(1)), None)
    return {"repo": FDB_REPO, "release": FDB_TAG, "version": m.group(1), "commit": commit,
            "asset": FDB_ASSET, "sha256": (a.get("digest") or "").replace("sha256:", "") or None, "size": a.get("size"),
            "data_hash": h.group(1) if h else None, "published": j.get("publishedAt")}


def fetch(pin: dict, raw_dir: Path, run=subprocess.run, log=print) -> Path:
    """캐시가 잠금 sha256 과 같으면 그대로. 없으면 `latest` 에서 받아 sha256 을 대조한다(다르면 실패: 릴리스가 바뀜)."""
    p = cache_path(raw_dir, pin["version"])
    if p.is_file():
        if sha256_file(p) != pin["sha256"]:
            raise ForeverDbError(f"캐시 {p} 의 sha256 이 잠금과 다르다")
        return p
    p.parent.mkdir(parents=True, exist_ok=True)
    log(f"  forever-db 받기 {pin['version']} ({pin.get('size') or '?'} B)")
    r = run(["gh", "release", "download", FDB_TAG, "-R", FDB_REPO, "-p", FDB_ASSET, "-D", str(p.parent), "--clobber"],
            capture_output=True, timeout=900)
    if r.returncode != 0 or not p.is_file():
        raise ForeverDbError(f"gh release download 실패: {r.stderr.decode('utf-8', 'replace')[:200]}")
    if sha256_file(p) != pin["sha256"]:
        bad = p.with_name(p.name + ".mismatch")
        p.replace(bad)
        raise ForeverDbError("받은 파일 sha256 이 잠금과 다르다(latest 릴리스가 바뀜). build --foreverdb --update 로만 다시 고정")
    return p


def load(p: Path) -> dict:
    with gzip.open(p, "rt", encoding="utf-8") as f:
        return json.load(f)


def _ko(v):
    return v if isinstance(v, str) and HANGUL.search(v) else None


def _int(v):
    return v if isinstance(v, int) and not isinstance(v, bool) else None


def build_rows(d: dict, local: dict) -> dict:
    """순수 함수. local: {npc_drops:{(item,npc)}, vendors:{(item,npc)}, ids:{npc:set,obj:set,item:set,quest:set}}."""
    out: dict = {"drop": [], "gold": [], "vend": [], "travel": [], "taxi": [], "new": {}}
    ours_pairs = local["npc_drops"]
    out["drop_pairs"] = out["drop_local_pairs"] = 0
    for key, kind in DROP_KIND.items():
        for iid, pairs in (d.get(key) or {}).items():
            iid = int(iid)
            nz = sorted((p for p in pairs if p[1] > 0), key=lambda p: (-p[1], p[0]))
            if not nz:
                continue
            keep = {p[0] for p in nz[:DROP_CAP]}
            if kind == "npc":
                keep |= {p[0] for p in nz if (iid, p[0]) in ours_pairs}
            kept = [[src, ch] for src, ch in nz if src in keep]       # [출처 id, 1만 번당 확률] 확률 내림차순
            out["drop"].append((iid, kind, json.dumps(kept, separators=(",", ":")), len(kept), len(nz)))
            out["drop_pairs"] += len(kept)
            if kind == "npc":
                out["drop_local_pairs"] += sum(1 for src, _ in kept if (iid, src) in ours_pairs)
    for nid, g in (d.get("gold") or {}).items():
        out["gold"].append((int(nid), *[_int(x) for x in (list(g) + [None] * 4)[:4]]))
    vend: dict = {}
    for iid, npcs in (d.get("vend") or {}).items():
        for n in npcs:
            vend[(int(iid), n)] = [None, None, None]
    for n, by in (d.get("vp") or {}).items():                     # [관찰] vp[판매 NPC][아이템] = [가격(코퍼), 수량, ...]
        for iid, v in by.items():
            vend.setdefault((int(iid), int(n)), [None, None, None])[:2] = [_int(v[0]), _int(v[1])]
    for n, by in (d.get("vendx") or {}).items():
        for iid, v in by.items():
            e = vend.setdefault((int(iid), int(n)), [None, None, None])
            e[0] = _int(v.get("p")) if e[0] is None else e[0]
            e[1] = _int(v.get("s")) if e[1] is None else e[1]
            e[2] = json.dumps(v.get("r"), ensure_ascii=False) if v.get("r") else None
    out["vend"] = [(i, n, p, s, r, 1 if (i, n) in local["vendors"] else None) for (i, n), (p, s, r) in sorted(vend.items())]
    spf = d.get("spf") or {}
    for kind in TRAVEL_KINDS:
        for k, v in (spf.get(kind) or {}).items():
            out["travel"].append((kind, str(k), v.get("name") if isinstance(v, dict) else None, json.dumps(v, ensure_ascii=False)))
    ko = (d.get("loc") or {}).get("koKR") or {}
    for tid, t in (d.get("taxi") or {}).items():
        t = list(t) + [None] * 8
        out["taxi"].append((int(tid), t[0], _ko((ko.get("taxi") or {}).get(str(tid))), _int(t[1]), t[2], t[3], t[4],
                            _int(t[5]), _int(t[6]), _int(t[7])))
    # 포에버 전용(우리 DB 에 없는 행)
    for kind in ("npc", "obj", "item", "quest"):
        rows = []
        for k, v in (d.get(kind) or {}).items():
            if int(k) in local["ids"][kind]:
                continue
            rows.append((int(k), v, _ko((ko.get(kind) or {}).get(k)),
                         _ko((ko.get("npcsub") or {}).get(k)) if kind == "npc" else None))
        out["new"][kind] = rows
    spm = d.get("spm") or {}
    out["spots"] = {k: v for k, v in spm.items() if k[:1] in ("c", "o")}
    return out


def apply(db_path: Path, d: dict, pin: dict, log=print) -> dict:
    db_path = Path(db_path)
    if not db_path.is_file():
        return {"skipped": "local.sqlite 없음"}
    tag = f"foreverdb@{pin['version']}"
    con = sqlite3.connect(str(db_path), timeout=60)
    try:
        has = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"npcs", "objects", "items", "quests"} <= has:
            return {"skipped": "QuestieDB 표가 없다"}
        npc_drops, vendors = set(), set()
        for iid, nd, vd in con.execute("SELECT id, npc_drops, vendors FROM items"):
            for n in json.loads(nd or "[]"):
                npc_drops.add((iid, n))
            for n in json.loads(vd or "[]"):
                vendors.add((iid, n))
        mine = "WHERE origin IS NOT 'foreverdb'"                 # 이전 적용이 넣은 행은 '우리 행'이 아니다(다시 넣는다)
        ids = {"npc": {r[0] for r in con.execute(f"SELECT id FROM npcs {mine}")},
               "obj": {r[0] for r in con.execute(f"SELECT id FROM objects {mine}")},
               "item": {r[0] for r in con.execute(f"SELECT id FROM items {mine}")},
               "quest": {r[0] for r in con.execute(f"SELECT id FROM quests {mine}")}}
        rows = build_rows(d, {"npc_drops": npc_drops, "vendors": vendors, "ids": ids})
        lic = "GPL-3.0 (forever-db merged data; see licenses/ForeverDB-LICENSE-DATA.txt)"
        with con:
            con.executescript("BEGIN;" + SCHEMA)
            con.executemany("INSERT INTO fdb_drop_rates VALUES(?,?,?,?,?)", rows["drop"])
            con.executemany("INSERT INTO fdb_npc_gold VALUES(?,?,?,?,?)", rows["gold"])
            con.executemany("INSERT INTO fdb_vendor_items VALUES(?,?,?,?,?,?)", rows["vend"])
            con.executemany("INSERT INTO fdb_travel VALUES(?,?,?,?)", rows["travel"])
            con.executemany("INSERT INTO fdb_taxi VALUES(?,?,?,?,?,?,?,?,?,?)", rows["taxi"])
            # 이전 적용이 넣은 포에버 전용 행을 지우고 다시 넣는다(우리 원천 행은 건드리지 않음)
            for tb, kind in (("npcs", "npc"), ("objects", "object"), ("items", "item"), ("quests", "quest")):
                if "names_ko" in has:
                    con.execute(f"DELETE FROM names_ko WHERE kind=? AND id IN (SELECT id FROM {tb} WHERE origin='foreverdb')",
                                (kind,))
                con.execute(f"DELETE FROM {tb} WHERE origin='foreverdb'")
                con.execute("DELETE FROM locations WHERE kind=? AND origin='foreverdb'", (kind,))
                con.execute("DELETE FROM sources WHERE entity_kind=? AND source=?", (kind, tag)) if "sources" in has else None
            new_n = []
            for i, v, nk, sk in rows["new"]["npc"]:
                v = list(v) + [None] * 5
                new_n.append((i, nk, v[0], sk, v[1], _int(v[2]), _int(v[3]), _int(v[4])))
            con.executemany("INSERT INTO npcs(id, name_ko, name_en, subname_ko, subname_en, level_min, level_max, rank, origin,"
                            " layers) VALUES(?,?,?,?,?,?,?,?,'foreverdb','foreverdb')", new_n)
            con.executemany("INSERT INTO objects(id, name_ko, name_en, origin, layers) VALUES(?,?,?,'foreverdb','foreverdb')",
                            [(i, nk, (list(v) + [None])[0]) for i, v, nk, _ in rows["new"]["obj"]])
            new_i = []
            for i, v, nk, _ in rows["new"]["item"]:
                v = list(v) + [None] * 14
                new_i.append((i, nk, v[0], _int(v[1]), _int(v[2]), _int(v[3]), _int(v[4]), _int(v[5]), _int(v[6]), _int(v[7])))
            con.executemany("INSERT INTO items(id, name_ko, name_en, quality, required_level, item_level, class_id, subclass_id,"
                            " inventory_type, icon_file_id, origin, layers) VALUES(?,?,?,?,?,?,?,?,?,?,'foreverdb','foreverdb')",
                            new_i)
            con.executemany("INSERT INTO quests(id, name_ko, name_en, level, min_level, origin, layers) "
                            "VALUES(?,?,?,?,?,'foreverdb','foreverdb')",
                            [(i, nk, (list(v) + [None] * 3)[0], _int((list(v) + [None] * 3)[1]), _int((list(v) + [None] * 3)[2]))
                             for i, v, nk, _ in rows["new"]["quest"]])
            # 포에버 전용 npc/object 의 지도 지점(spm: uiMap, 0~1000 → 0~100)
            locs = []
            newset = {"c": {r[0] for r in rows["new"]["npc"]}, "o": {r[0] for r in rows["new"]["obj"]}}
            for key, by in rows["spots"].items():
                eid = int(key[1:])
                if eid not in newset[key[0]]:
                    continue
                for ui, flat in by.items():
                    for k in range(0, len(flat) - 1, 2):
                        locs.append(("npc" if key[0] == "c" else "object", eid, "spawn", None, int(ui),
                                     round(flat[k] / 10, 2), round(flat[k + 1] / 10, 2), None, "ok", "foreverdb"))
            con.executemany("INSERT INTO locations(kind, id, role, area_id, ui_map_id, x, y, zone_name_ko, status, origin) "
                            "VALUES(?,?,?,?,?,?,?,?,?,?)", locs)
            if "names_ko" in has:
                for tb, kind in (("npcs", "npc"), ("objects", "object"), ("items", "item"), ("quests", "quest")):
                    con.execute(f"INSERT OR IGNORE INTO names_ko SELECT '{kind}', id, name_ko, name_en, 1 FROM {tb} "
                                "WHERE origin='foreverdb'")
            if "sources" in has:
                for tb, kind in (("npcs", "npc"), ("objects", "object"), ("items", "item"), ("quests", "quest")):
                    con.execute(f"INSERT OR REPLACE INTO sources SELECT '{kind}', id, ?, ?, ? FROM {tb} WHERE origin='foreverdb'",
                                (tag, (pin.get("sha256") or "")[:16], lic))
            rep = {"source": tag, "drop_rate_rows": len(rows["drop"]), "drop_rate_pairs": rows["drop_pairs"],
                   "drop_rates_local_pairs": rows["drop_local_pairs"],
                   "npc_gold": len(rows["gold"]), "vendor_items": len(rows["vend"]),
                   "vendor_items_priced": sum(1 for r in rows["vend"] if r[2] is not None),
                   "vendor_items_new_pairs": sum(1 for r in rows["vend"] if not r[5]),
                   "travel": {k: sum(1 for r in rows["travel"] if r[0] == k) for k in TRAVEL_KINDS}, "taxi": len(rows["taxi"]),
                   "new_rows": {k: len(v) for k, v in rows["new"].items()},
                   "new_rows_ko": {k: sum(1 for r in v if r[2]) for k, v in rows["new"].items()},
                   "new_locations": len(locs)}
            con.execute("CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT)")
            for k, v in (("foreverdb_version", pin["version"]), ("foreverdb_sha256", pin["sha256"]),
                         ("foreverdb_applied", time.strftime("%Y-%m-%dT%H:%M:%S")),
                         ("foreverdb_report", json.dumps(rep, ensure_ascii=False))):
                con.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (k, v))
    finally:
        con.close()
    log(f"  forever-db: 드롭 확률 {rep['drop_rate_pairs']}쌍, 판매 {rep['vendor_items']}, 이동망 {sum(rep['travel'].values())}, "
        f"포에버 전용 {rep['new_rows']}")
    return rep
