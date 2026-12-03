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


# ---------------------------------------------------------------- 한국어 보강(포에버 델타 전용 id 만)
CLASSIC_SRC_BITS = 16 | 32 | 64      # [관찰] src 비트: 1 clientloc, 2 client, 4 questie, 8 att, 16 vmangos, 32 cmangos, 64 pfquest
KO_POLICY = "ko_fill_foreverdb_delta_only"
FILLS_SCHEMA = ("CREATE TABLE IF NOT EXISTS value_fills(table_name TEXT NOT NULL, row_id INTEGER NOT NULL, field TEXT NOT NULL, "
                "final_value TEXT, source TEXT, policy_id TEXT NOT NULL, build_id TEXT)")


def ko_candidates(d: dict, empty_npc: set, empty_obj_quest: set) -> tuple[list, list]:
    """채울 후보. 조건(사용자 결정 2026-12-03): 우리 값이 비어 있고, 그 id 가 pfQuest·VMaNGOS·cMaNGOS 에 없는(포에버 델타 전용) id.
    그래서 클래식 번역이 섞일 수 없다. 반환: ([(npc_id, 이름)], [(quest_id, 목표 문장)])."""
    src = d.get("src") or {}
    ko = (d.get("loc") or {}).get("koKR") or {}
    npcs, quests = [], []
    for i in sorted(empty_npc):
        bits = (src.get("npc") or {}).get(str(i))
        v = (ko.get("npc") or {}).get(str(i))
        if bits is not None and not bits & CLASSIC_SRC_BITS and isinstance(v, str) and HANGUL.search(v):
            npcs.append((i, v.strip()))
    for i in sorted(empty_obj_quest):
        bits = (src.get("quest") or {}).get(str(i))
        t = (ko.get("qtext") or {}).get(str(i)) or {}
        o = t.get("o") if isinstance(t, dict) else None
        if bits is not None and not bits & CLASSIC_SRC_BITS and isinstance(o, str) and HANGUL.search(o):
            quests.append((i, o.strip()))
    return npcs, quests


NAME_FILL = (("objects", "obj", "object"), ("items", "item", "item"))   # (표, forever-db 키, names_ko 종류): 이름만(2026-12-04 추가)


def name_candidates(d: dict, key: str, empty: set) -> list:
    """오브젝트·아이템 이름: ko_candidates 와 같은 규칙(우리 값 비어 있음 + 클래식 원천에 없는 id + 한글)."""
    src = ((d.get("src") or {}).get(key)) or {}
    ko = (((d.get("loc") or {}).get("koKR") or {}).get(key)) or {}
    out = []
    for i in sorted(empty):
        bits, v = src.get(str(i)), ko.get(str(i))
        if bits is not None and not bits & CLASSIC_SRC_BITS and isinstance(v, str) and HANGUL.search(v):
            out.append((i, v.strip()))
    return out


def fill_korean(db_path: Path, d: dict, pin: dict, build_id: str | None = None) -> dict:
    """npcs.name_ko, quests.objectives_ko 의 빈 칸을 forever-db koKR 로 채운다(덮어쓰지 않음). 채운 행은 ko_source='foreverdb@…'
    와 value_fills 에 남긴다. 더 강한 출처(클라이언트 캐시 WDB, 클라이언트 API)가 생기면 ko_source='foreverdb@…' 행만 덮어쓸 수 있다."""
    tag = f"foreverdb@{pin['version']}"
    con = sqlite3.connect(str(db_path), timeout=60)
    try:
        tables = ("npcs", "quests") + tuple(t for t, _, _ in NAME_FILL)
        has_cols = {t: {r[1] for r in con.execute(f"PRAGMA table_info({t})")} for t in tables}
        with con:
            for t in tables:
                if "ko_source" not in has_cols[t]:
                    con.execute(f"ALTER TABLE {t} ADD COLUMN ko_source TEXT")
            con.execute(FILLS_SCHEMA)
            # 이전 실행이 채운 값은 비우고 다시 판단한다(원천이 바뀌면 따라간다)
            con.execute("UPDATE npcs SET name_ko=NULL, ko_source=NULL WHERE ko_source LIKE 'foreverdb@%'")
            con.execute("UPDATE quests SET objectives_ko=NULL, ko_source=NULL WHERE ko_source LIKE 'foreverdb@%'")
            for t, _, _ in NAME_FILL:
                con.execute(f"UPDATE {t} SET name_ko=NULL, ko_source=NULL WHERE ko_source LIKE 'foreverdb@%' "
                            "AND origin IS NOT 'foreverdb'")
            con.execute("DELETE FROM value_fills WHERE policy_id=?", (KO_POLICY,))
            empty_npc = {r[0] for r in con.execute("SELECT id FROM npcs WHERE name_ko IS NULL AND origin IS NOT 'foreverdb'")}
            empty_q = {r[0] for r in con.execute("SELECT id FROM quests WHERE objectives_ko IS NULL AND origin IS NOT 'foreverdb'")}
            npcs, quests = ko_candidates(d, empty_npc, empty_q)
            bid = build_id
            if bid is None:
                r = con.execute("SELECT value FROM meta WHERE key='generated_at'").fetchone()
                bid = r[0] if r else None
            con.executemany("UPDATE npcs SET name_ko=?, ko_source=? WHERE id=?", [(v, tag, i) for i, v in npcs])
            con.executemany("UPDATE quests SET objectives_ko=?, ko_source=? WHERE id=?",
                            [(json.dumps([v], ensure_ascii=False), tag, i) for i, v in quests])
            con.executemany("INSERT INTO value_fills VALUES(?,?,?,?,?,?,?)",
                            [("npcs", i, "name_ko", v, tag + " koKR", KO_POLICY, bid) for i, v in npcs] +
                            [("quests", i, "objectives_ko", v, tag + " koKR qtext.o", KO_POLICY, bid) for i, v in quests])
            names = {}
            for t, key, kind in NAME_FILL:
                empty = {r[0] for r in con.execute(f"SELECT id FROM {t} WHERE name_ko IS NULL AND origin IS NOT 'foreverdb'")}
                names[t] = (kind, name_candidates(d, key, empty))
                con.executemany(f"UPDATE {t} SET name_ko=?, ko_source=? WHERE id=?", [(v, tag, i) for i, v in names[t][1]])
                con.executemany("INSERT INTO value_fills VALUES(?,?,?,?,?,?,?)",
                                [(t, i, "name_ko", v, tag + " koKR", KO_POLICY, bid) for i, v in names[t][1]])
            if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='names_ko'").fetchone():
                con.executemany("UPDATE names_ko SET name_ko=? WHERE kind='npc' AND id=? AND name_ko IS NULL",
                                [(v, i) for i, v in npcs])
                for t, (kind, rows) in names.items():
                    con.executemany("UPDATE names_ko SET name_ko=? WHERE kind=? AND id=? AND name_ko IS NULL",
                                    [(v, kind, i) for i, v in rows])
    finally:
        con.close()
    return {"npc_name_ko": len(npcs), "quest_objectives_ko": len(quests), "empty_npc": len(empty_npc),
            "empty_quest_objectives": len(empty_q), **{f"{t}_name_ko": len(v[1]) for t, v in names.items()}}
