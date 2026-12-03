"""취합 교차 검증: 출처가 둘 이상 겹치는 값을 비교해 `value_conflicts` 와 `meta.validation_report` 에 남긴다. docs/26 5절.

- 규칙은 override_policy.json 의 `cross_checks`. 저장값은 바꾸지 않는다(바꾼 것은 value_overrides, overrides.py).
- 상태: skipped(비교 출처 없음) / pass / warn(불일치, derived·community) / fail.
  fail: severity=fail 인 규칙의 불일치, 출처 파싱 행 수 < min_source_rows, 비교 건수가 직전 리포트보다 20% 넘게 감소.
- 라이선스 D 출처(갓존슨 작성)는 other_value 를 저장하지 않는다(store_other=false).
"""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

import godjohnson as GJ
import overrides as OV
import wago as W
import wowsims as WS

SCHEMA = ("CREATE TABLE IF NOT EXISTS value_conflicts(table_name TEXT NOT NULL, row_id INTEGER NOT NULL, field TEXT NOT NULL, "
          "stored_value TEXT, stored_source TEXT, other_value TEXT, other_source TEXT, rule_id TEXT NOT NULL, tolerance TEXT, "
          "delta REAL, severity TEXT, build_id TEXT)")
DROP_LIMIT = 0.2                      # 직전 리포트 대비 비교 건수 감소 허용치
STAT_MOD = {3: "Agility", 4: "Strength", 5: "Intellect", 6: "Spirit", 7: "Stamina"}   # ItemSparse.StatModifier_bonusStat
PRIMARY = set(STAT_MOD.values())


def _i(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


class Ctx:
    """검사 입력. 없는 출처는 None(그 규칙은 skipped)."""

    def __init__(self, con, isp=None, item=None, wowsims=None, gj_addons=None):
        self.con, self.isp, self.item, self.wowsims, self.gj = con, isp, item, wowsims, gj_addons


def load_ctx(con, raw_dir: Path, lock: dict, raw_path, game_root=None, use_godjohnson: bool = True) -> Ctx:
    """raw 캐시에서 비교 출처를 읽는다(없으면 None). raw_path: build.raw_path."""
    wbuild = (lock.get("wago") or {}).get("build", W.WAGO_BUILD)
    isp = item = ws = None
    try:
        isp = {_i(r["ID"]): r for r in W.read_csv(raw_dir, "ItemSparse", "enUS", ["ID", "InventoryType"] +
                                                    [f"StatModifier_bonusStat_{i}" for i in range(10)], wbuild)}
    except W.WagoError:
        pass
    try:
        item = {_i(r["ID"]): r for r in W.read_csv(raw_dir, "Item", "enUS", ["ID", "InventoryType"], wbuild)}
    except W.WagoError:
        pass
    src = next((s for s in lock.get("sources", []) if s.get("repo") == WS.WS_REPO), None)
    if src:
        try:
            txt = {f["path"]: raw_path(src["repo"], src["sha"], f["path"], raw_dir).read_bytes().decode("utf-8")
                   for f in src["files"] if f["path"] in (WS.WS_DB, WS.WS_LEFTOVER, WS.WS_PROTO)}
            ws = WS.item_rows(json.loads(txt[WS.WS_DB]), json.loads(txt[WS.WS_LEFTOVER]) if WS.WS_LEFTOVER in txt else None,
                              WS.parse_stat_enum(txt[WS.WS_PROTO]), f"wowsims@{src['sha'][:7]}")
        except (OSError, KeyError, ValueError, WS.WowsimsError):
            ws = None
    return Ctx(con, isp, item, ws, GJ.find_addons(game_root) if use_godjohnson else None)


# ---------------------------------------------------------------- 규칙별 비교. 반환: (결과 dict, 충돌 행 목록)

def _items(con, cols):
    have = {r[1] for r in con.execute("PRAGMA table_info(items)")}
    cols = [c for c in cols if c in have]
    return {r[0]: dict(zip(cols, r[1:])) for r in con.execute(f"SELECT id, {', '.join(cols)} FROM items")} if cols else {}


def chk_inventory_type(ctx, rule):
    if ctx.isp is None or ctx.item is None:
        return None, []
    rows, n = [], 0
    for iid, r in ctx.isp.items():
        o = ctx.item.get(iid)
        if o is None:
            continue
        n += 1
        a, b = _i(r["InventoryType"]), _i(o["InventoryType"])
        if a != b:
            rows.append(("items", iid, "inventory_type", a, "wago:ItemSparse", b, "wago:Item", None))
    return {"compared": n, "source_rows": len(ctx.item)}, rows


def chk_wowsims_fields(ctx, rule):
    if ctx.wowsims is None:
        return None, []
    fields = rule["fields"]
    cur = _items(ctx.con, fields)
    rows, n = [], 0
    for iid, w in ctx.wowsims.items():
        s = cur.get(iid)
        if s is None:
            continue
        for f in fields:
            mine, theirs = s.get(f), w.get(f)
            if f == "required_level":
                theirs = theirs or 0
            if mine is None or theirs is None:
                continue
            n += 1
            if mine != theirs:
                rows.append(("items", iid, f, mine, "items(정책 우선순위 결과)", theirs, w["stats_source"], None))
    return {"compared": n, "source_rows": len(ctx.wowsims)}, rows


def chk_stat_types(ctx, rule):
    if ctx.wowsims is None or ctx.isp is None:
        return None, []
    rows, n = [], 0
    for iid, w in ctx.wowsims.items():
        r = ctx.isp.get(iid)
        if r is None or w.get("random_suffix") or not w.get("stats"):
            continue
        a = sorted({STAT_MOD[_i(r[f"StatModifier_bonusStat_{i}"])] for i in range(10)
                    if _i(r[f"StatModifier_bonusStat_{i}"]) in STAT_MOD})
        b = sorted(k for k in json.loads(w["stats"]) if k in PRIMARY)
        n += 1
        if a != b:
            rows.append(("items", iid, "stats(주 능력치 종류)", ",".join(b), w["stats_source"], ",".join(a),
                         "wago:ItemSparse StatModifier_bonusStat", None))
    return {"compared": n, "source_rows": len(ctx.wowsims)}, rows


def chk_gj_item_catalog(ctx, rule):
    if ctx.gj is None:
        return None, []
    got = GJ.item_catalog(ctx.gj)
    if got is None:
        return None, []
    cat, info = got
    fields = list(GJ.ITEM_KEYS.values())
    cur = _items(ctx.con, fields)
    rows, n = [], 0
    src = f"godjohnson:{info['file']}@{GJ.version(ctx.gj)}"
    for iid, g in cat.items():
        s = cur.get(iid)
        if s is None:
            continue
        for f, v in g.items():
            if s.get(f) is None:
                continue
            n += 1
            if s[f] != v:
                rows.append(("items", iid, f, s[f], "items(정책 우선순위 결과)", v, src, None))
    return {"compared": n, "source_rows": info["rows"], "source": {k: info[k] for k in ("file", "sha256", "license_class")}}, rows


def chk_gj_cooking(ctx, rule):
    if ctx.gj is None:
        return None, []
    got = GJ.cooking_trainers(ctx.gj)
    if got is None:
        return None, []
    pts, info = got
    tol = rule["tolerance"]["abs"]
    locs: dict = {}
    for i, u, x, y in ctx.con.execute("SELECT id, ui_map_id, x, y FROM locations WHERE kind='npc' AND x IS NOT NULL"):
        locs.setdefault((i, u), []).append((x, y))
    rows, n = [], 0
    src = f"godjohnson:{info['file']}@{GJ.version(ctx.gj)}"
    for nid, ui, x, y in pts:
        n += 1
        cand = locs.get((nid, ui), [])
        d = min((max(abs(a - x), abs(b - y)) for a, b in cand), default=None)
        if d is None or d > tol:
            # 라이선스 D: 갓존슨 좌표(other_value)와 거리 값은 저장하지 않는다. 행 id 와 결과만 남긴다
            rows.append(("npcs", nid, "location(ui_map_id, x, y)", None, "QuestieDB locations", None, src, None))
    return {"compared": n, "source_rows": info["rows"], "source": {k: info[k] for k in ("file", "sha256", "license_class")}}, rows


def chk_trainer_level(ctx, rule):
    """What's Training 교관 레벨 대 클라이언트 SpellLevels.BaseLevel(spells.base_level, 0 은 값 없음)."""
    con = ctx.con
    if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='trainer_spells'").fetchone():
        return None, []
    rows, n = [], 0
    src = (con.execute("SELECT source FROM trainer_spells LIMIT 1").fetchone() or ["whatstraining"])[0]
    for cls, sid, lvl, base in con.execute("SELECT t.class_token, t.spell_id, t.level, s.base_level FROM trainer_spells t "
                                           "JOIN spells s ON s.id=t.spell_id WHERE s.base_level > 0"):
        n += 1
        if lvl != base:
            rows.append(("spells", sid, "base_level", base, "wago:SpellLevels", lvl, f"{src}:{cls}", None))
    total = con.execute("SELECT COUNT(*) FROM trainer_spells").fetchone()[0]
    return {"compared": n, "source_rows": total}, rows


CHECKS = {"inventory_type_itemsparse_vs_item": chk_inventory_type, "wowsims_fields": chk_wowsims_fields,
          "stat_types_wowsims_vs_itemsparse": chk_stat_types, "godjohnson_item_catalog": chk_gj_item_catalog,
          "godjohnson_cooking_trainers": chk_gj_cooking, "trainer_level_vs_spell_level": chk_trainer_level}


def run(ctx: Ctx, policy: dict, prev: dict | None = None) -> tuple[list[dict], list[tuple]]:
    """규칙을 모두 돌린다. prev: 직전 meta.validation_report(비교 건수 감소 검사). 반환: (리포트 목록, 충돌 행)."""
    prev_n = {r["rule_id"]: r.get("compared", 0) for r in (prev or {}).get("rules", [])}
    report, all_rows = [], []
    for rule in policy.get("cross_checks", []):
        fn = CHECKS[rule["check"]]
        res, rows = fn(ctx, rule)
        rep = {"rule_id": rule["id"], "severity": rule["severity"], "other_class": rule["other_class"]}
        if res is None:
            rep["status"] = "skipped"
            report.append(rep)
            continue
        rep.update(res)
        rep["disagree"] = len(rows)
        rep["agree"] = rep["compared"] - len(rows)
        why = []
        if rule["severity"] == "fail" and rows:
            why.append("1차 원천끼리 불일치")
        if rep.get("source_rows", 0) < rule.get("min_source_rows", 0):
            why.append(f"출처 파싱 행 {rep.get('source_rows')} < {rule['min_source_rows']}")
        p = prev_n.get(rule["id"])
        if p and p >= 100 and rep["compared"] < p * (1 - DROP_LIMIT):
            why.append(f"비교 건수 감소 {p} → {rep['compared']}")
        rep["status"] = "fail" if why else ("warn" if rows else "pass")
        if why:
            rep["fail_reasons"] = why
        store_other = rule.get("store_other", True)
        rep["examples"] = [{"id": r[1], "field": r[2], "stored": r[3], **({"other": r[5]} if store_other else {})}
                           for r in rows[:10]]
        for t, rid, f, sv, ss, ov, os_, delta in rows:
            all_rows.append((t, rid, f, None if sv is None else str(sv), ss, (None if ov is None else str(ov)) if store_other
                             else None, os_, rule["id"], json.dumps(rule["tolerance"]), delta, rule["severity"]))
        report.append(rep)
    return report, all_rows


def ok_of(report: list[dict]) -> bool:
    return not any(r["status"] == "fail" for r in report)


def write(db_path: Path, ctx_factory, policy: dict, log=print) -> dict:
    """빌드 단계: value_conflicts 를 다시 만들고 meta.validation_report 를 쓴다. ctx_factory(con) -> Ctx."""
    db_path = Path(db_path)
    if not db_path.is_file():
        return {"skipped": "DB 없음"}
    t0 = time.time()
    con = sqlite3.connect(str(db_path))
    try:
        prev = None
        r = con.execute("SELECT value FROM meta WHERE key='validation_report'").fetchone() \
            if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='meta'").fetchone() else None
        if r:
            try:
                prev = json.loads(r[0])
            except ValueError:
                prev = None
        report, rows = run(ctx_factory(con), policy, prev)
        bid = OV.build_id(con)
        with con:
            con.execute("DROP TABLE IF EXISTS value_conflicts")
            con.execute(SCHEMA)
            con.executemany("INSERT INTO value_conflicts VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", [x + (bid,) for x in rows])
            con.execute("CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT)")
            out = {"build_id": bid, "ok": ok_of(report), "rules": report}
            con.execute("INSERT OR REPLACE INTO meta VALUES('validation_report', ?)", (json.dumps(out, ensure_ascii=False),))
    finally:
        con.close()
    for r in report:
        if r["status"] in ("warn", "fail"):
            log(f"  validate {r['rule_id']}: {r['status']} 비교 {r.get('compared')} 불일치 {r.get('disagree')}")
    return {"ok": out["ok"], "rules": {r["rule_id"]: r["status"] for r in report}, "conflict_rows": len(rows),
            "seconds": round(time.time() - t0, 1)}


def check(con, ctx: Ctx, policy: dict) -> tuple[bool, list[str], list[dict]]:
    """check 단계: 다시 계산해 실패 규칙이 없는지, 저장된 리포트와 건수가 크게 다르지 않은지 본다(DB 를 쓰지 않음)."""
    stored = None
    try:
        r = con.execute("SELECT value FROM meta WHERE key='validation_report'").fetchone()
        stored = json.loads(r[0]) if r else None
    except (sqlite3.OperationalError, ValueError):
        stored = None
    report, _rows = run(ctx, policy, stored)
    ok = ok_of(report)
    msgs = ["교차 검증 " + ("통과" if ok else "실패") + ": " +
            ", ".join(f"{r['rule_id']} {r['status']}" + (f"({r.get('disagree')}/{r.get('compared')})" if "compared" in r else "")
                      for r in report)]
    for r in report:
        if r["status"] == "fail":
            msgs.append(f"  {r['rule_id']}: {'; '.join(r.get('fail_reasons', []))}")
    if stored is None and any(r["status"] != "skipped" for r in report):
        msgs.append("  meta.validation_report 없음(빌드에서 검증 단계를 거치지 않은 DB)")
    return ok, msgs, report
