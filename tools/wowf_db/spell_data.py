"""주문 수치 단계: wago.tools DB2 주문 테이블(포에버 1.60.1.71139) → spells 수치 열, spell_effects 표, 풀린 설명.

wago_transform.write 가 spells/talent_entries/items 를 만든 뒤에 돈다(build.apply_wago). 네트워크를 쓰지 않는다(캐시만).
- spells 에 열을 더한다: 재사용 대기시간, 전역 대기시간, 충전, 지속시간, 시전 시간, 사거리, 자원 비용(JSON), 발동 확률,
  최대 중첩, 최대 대상 수, 풀린 설명(description_resolved_ko, aura_description_resolved_ko)과 남은 변수(desc_unresolved).
- spell_effects: spells 에 있는 주문의 효과 행(DifficultyID 0). 기본값, 편차, 주기, 반경, 연쇄, 레벨당 증가.
- talent_entries.desc_resolved_ko, items.effect_resolved_ko: 같은 풀이를 특성 설명과 아이템 효과 문구에 적용.
- description_ko 등 원문 열은 그대로 둔다(본문 검색이 원문을 쓴다).
값 해석 규칙은 spell_desc.py 머리말과 docs/14-local-db.md. 기대 열이 없으면 wago.read_csv 가 실패한다.
"""
from __future__ import annotations

import json
import sqlite3
import time
from collections import Counter
from pathlib import Path

import spell_desc as SD
import wago as W

# 이 단계가 받는 wago 테이블(전부 enUS). wago.WAGO_TABLES 에도 들어 있다.
SPELL_TABLES = ("SpellDuration", "SpellRange", "SpellRadius", "SpellCastTimes", "SpellCooldowns", "SpellPower",
                "SpellAuraOptions", "SpellTargetRestrictions", "SpellCategories", "SpellCategory",
                "SpellDescriptionVariables", "SpellXDescriptionVariables", "SpellProcsPerMinute")
REQ = {
    "SpellDuration": ["ID", "Duration", "MaxDuration"],
    "SpellRange": ["ID", "RangeMin_0", "RangeMin_1", "RangeMax_0", "RangeMax_1"],
    "SpellRadius": ["ID", "Radius"],
    "SpellCastTimes": ["ID", "Base"],
    "SpellCooldowns": ["SpellID", "DifficultyID", "CategoryRecoveryTime", "RecoveryTime", "StartRecoveryTime"],
    "SpellPower": ["SpellID", "OrderIndex", "ManaCost", "ManaPerSecond", "PowerCostPct", "PowerType", "OptionalCost"],
    "SpellAuraOptions": ["SpellID", "DifficultyID", "CumulativeAura", "ProcCategoryRecovery", "ProcChance",
                         "ProcCharges", "SpellProcsPerMinuteID"],
    "SpellTargetRestrictions": ["SpellID", "DifficultyID", "MaxTargets", "MaxTargetLevel"],
    "SpellCategories": ["SpellID", "DifficultyID", "Category", "ChargeCategory"],
    "SpellCategory": ["ID", "MaxCharges", "ChargeRecoveryTime"],
    "SpellDescriptionVariables": ["ID", "Variables"],
    "SpellXDescriptionVariables": ["SpellID", "SpellDescriptionVariablesID"],
    "SpellProcsPerMinute": ["ID", "BaseProcRate"],
    # 이미 받는 테이블에서 이 단계가 더 쓰는 열
    "SpellEffect": ["SpellID", "EffectIndex", "Effect", "EffectAura", "EffectBasePointsF", "Variance",
                    "EffectRealPointsPerLevel", "EffectAuraPeriod", "EffectRadiusIndex_0", "EffectRadiusIndex_1",
                    "EffectChainTargets", "EffectMiscValue_0", "EffectAmplitude", "EffectChainAmplitude",
                    "EffectPointsPerResource", "EffectTriggerSpell", "EffectBonusCoefficient", "DifficultyID"],
    "SpellMisc": ["SpellID", "DifficultyID", "CastingTimeIndex", "DurationIndex", "RangeIndex"],
    "Spell": ["ID", "Description_lang", "AuraDescription_lang"],
    "SpellName": ["ID", "Name_lang"],
    "ItemEffect": ["ID", "SpellID", "TriggerType"],
    "ItemXItemEffect": ["ItemEffectID", "ItemID"],
}
ITEM_EFFECT_TRIGGERS = (0, 1, 2)     # wago_transform.ITEM_EFFECT_TRIGGERS 와 같아야 한다(사용, 착용, 확률 발동)
DESC_MAX = 160                       # wago_transform.DESC_MAX(특성 설명 길이)와 같다

# [관찰] PowerType 과 표시 배율: 분노 영웅의 일격 ManaCost 150 = 15 분노, 기력 사악한 일격 35 = 35 기력.
POWER = {0: ("mana", "마나", 1), 1: ("rage", "분노", 10), 2: ("focus", "집중", 1), 3: ("energy", "기력", 1),
         4: ("combo_points", "연계 점수", 1), 5: ("runes", "룬", 1), 6: ("runic_power", "룬 마력", 10)}

SPELL_COLUMNS = [("cooldown_ms", "INTEGER"), ("category_cooldown_ms", "INTEGER"), ("gcd_ms", "INTEGER"),
                 ("charges", "INTEGER"), ("charge_cooldown_ms", "INTEGER"), ("duration_ms", "INTEGER"),
                 ("cast_time_ms", "INTEGER"), ("range_min", "REAL"), ("range_max", "REAL"), ("costs", "TEXT"),
                 ("proc_chance", "INTEGER"), ("max_stacks", "INTEGER"), ("max_targets", "INTEGER"),
                 ("description_resolved_ko", "TEXT"), ("aura_description_resolved_ko", "TEXT"),
                 ("desc_unresolved", "TEXT"), ("aura_desc_unresolved", "TEXT")]
EFFECTS_SCHEMA = """
DROP TABLE IF EXISTS spell_effects;
CREATE TABLE spell_effects(spell_id INTEGER NOT NULL, idx INTEGER NOT NULL, effect INTEGER, aura INTEGER,
  base_points REAL, variance REAL, points_per_level REAL, period_ms INTEGER, radius REAL, chain_targets INTEGER,
  trigger_spell INTEGER, misc_value INTEGER, bonus_coefficient REAL, PRIMARY KEY(spell_id, idx));
"""

def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        try:
            x = float(v)
            return int(x) if x.is_integer() else None
        except (TypeError, ValueError):
            return None


def _flt(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _s(v):
    return v if isinstance(v, str) and v.strip() else None


def _diff0(rows):
    """DifficultyID 0(또는 없음) 행만, 주문당 첫 행."""
    out = {}
    for r in rows:
        if _int(r.get("DifficultyID")) in (0, None):
            out.setdefault(_int(r["SpellID"]), r)
    return out


def load(raw_dir: Path, build: str = W.WAGO_BUILD) -> dict:
    """CSV → 주문별 사실 값. 반환: facts(id→SpellFacts), stats(id→수치 dict), effects(id→[행]), names, item_spells."""
    def rd(t, loc="enUS"):
        return W.read_csv(raw_dir, t, loc, REQ[t], build)

    dur = {_int(r["ID"]): _int(r["Duration"]) for r in rd("SpellDuration")}
    rng = {_int(r["ID"]): r for r in rd("SpellRange")}
    rad = {_int(r["ID"]): _flt(r["Radius"]) for r in rd("SpellRadius")}
    cast = {_int(r["ID"]): _int(r["Base"]) for r in rd("SpellCastTimes")}
    cat = {_int(r["ID"]): r for r in rd("SpellCategory")}
    ppm = {_int(r["ID"]): _flt(r["BaseProcRate"]) for r in rd("SpellProcsPerMinute")}
    dvars = {}
    for r in rd("SpellDescriptionVariables"):
        defs = {}
        for line in (r["Variables"] or "").replace("\r", "").split("\n"):
            line = line.strip()
            if line.startswith("$") and "=" in line:
                k, v = line[1:].split("=", 1)
                defs[k.strip()] = v.strip()
        dvars[_int(r["ID"])] = defs
    spell_vars = {}
    for r in rd("SpellXDescriptionVariables"):
        spell_vars.setdefault(_int(r["SpellID"]), {}).update(dvars.get(_int(r["SpellDescriptionVariablesID"]), {}))
    misc = _diff0(rd("SpellMisc"))
    cds = _diff0(rd("SpellCooldowns"))
    auras = _diff0(rd("SpellAuraOptions"))
    targ = _diff0(rd("SpellTargetRestrictions"))
    cats = _diff0(rd("SpellCategories"))
    powers: dict[int, list] = {}
    for r in rd("SpellPower"):
        powers.setdefault(_int(r["SpellID"]), []).append(r)
    effects: dict[int, dict] = {}
    for r in rd("SpellEffect"):
        if _int(r["DifficultyID"]) in (0, None):
            effects.setdefault(_int(r["SpellID"]), {}).setdefault(_int(r["EffectIndex"]) or 0, r)
    sp = {_int(r["ID"]): r for r in rd("Spell", "koKR")}
    names = {_int(r["ID"]): _s(r["Name_lang"]) for r in rd("SpellName", "koKR")}

    facts, stats = {}, {}
    for sid in set(sp) | set(effects) | set(misc) | set(cds) | set(powers) | set(cats) | set(auras) | set(targ):
        m = misc.get(sid, {})
        d = dur.get(_int(m.get("DurationIndex"))) if _int(m.get("DurationIndex")) else None
        rr = rng.get(_int(m.get("RangeIndex"))) if _int(m.get("RangeIndex")) else None
        ao = auras.get(sid, {})
        tr = targ.get(sid, {})
        effs = {}
        for idx, e in effects.get(sid, {}).items():
            r0, r1 = _int(e["EffectRadiusIndex_0"]), _int(e["EffectRadiusIndex_1"])
            effs[idx] = SD.Effect(base=_flt(e["EffectBasePointsF"]) or 0.0, variance=_flt(e["Variance"]) or 0.0,
                                  per_level=_flt(e["EffectRealPointsPerLevel"]) or 0.0,
                                  period_ms=_int(e["EffectAuraPeriod"]) or 0,
                                  radius=(rad.get(r0) if r0 else None, rad.get(r1) if r1 else None),
                                  chain_targets=_int(e["EffectChainTargets"]) or 0, misc=_int(e["EffectMiscValue_0"]) or 0,
                                  amplitude=_flt(e["EffectAmplitude"]) or 0.0,
                                  chain_amplitude=_flt(e["EffectChainAmplitude"]) or 0.0,
                                  per_resource=_flt(e["EffectPointsPerResource"]) or 0.0,
                                  aura=_int(e["EffectAura"]) or 0)
        s = sp.get(sid, {})
        facts[sid] = SD.SpellFacts(
            effects=effs, duration_ms=d,
            range_max=(_flt(rr["RangeMax_0"]), _flt(rr["RangeMax_1"])) if rr else (None, None),
            proc_chance=_int(ao.get("ProcChance")) or None, proc_charges=_int(ao.get("ProcCharges")) or None,
            max_stacks=_int(ao.get("CumulativeAura")) or None,
            proc_cooldown_ms=_int(ao.get("ProcCategoryRecovery")) or None,
            rppm=ppm.get(_int(ao.get("SpellProcsPerMinuteID"))) if _int(ao.get("SpellProcsPerMinuteID")) else None,
            max_targets=_int(tr.get("MaxTargets")) or None, max_target_level=_int(tr.get("MaxTargetLevel")) or None,
            desc_vars=spell_vars.get(sid, {}), name=names.get(sid),
            desc=_s(s.get("Description_lang")), aura_desc=_s(s.get("AuraDescription_lang")))
        c = cds.get(sid, {})
        rec, catrec = _int(c.get("RecoveryTime")) or 0, _int(c.get("CategoryRecoveryTime")) or 0
        ch = cat.get(_int(cats.get(sid, {}).get("ChargeCategory"))) if _int(cats.get(sid, {}).get("ChargeCategory")) else None
        costs = []
        for p in sorted(powers.get(sid, []), key=lambda r: _int(r["OrderIndex"]) or 0):
            pt = _int(p["PowerType"])
            key, ko, scale = POWER.get(pt, (f"power{pt}", None, 1))
            entry = {"type": key}
            if ko:
                entry["type_ko"] = ko
            amt, pct, per_s, opt = _int(p["ManaCost"]), _flt(p["PowerCostPct"]), _int(p["ManaPerSecond"]), _int(p["OptionalCost"])
            if amt:
                entry["amount"] = amt / scale if amt % scale else amt // scale
            if pct:
                entry["pct_of_base"] = pct
            if per_s:
                entry["per_second"] = per_s / scale if per_s % scale else per_s // scale
            if opt:
                entry["optional"] = opt / scale if opt % scale else opt // scale
            if len(entry) > (2 if ko else 1):
                costs.append(entry)
        cast_ms = cast.get(_int(m.get("CastingTimeIndex"))) if _int(m.get("CastingTimeIndex")) else None
        stats[sid] = {"cooldown_ms": max(rec, catrec) or None, "category_cooldown_ms": catrec or None,
                      "gcd_ms": _int(c.get("StartRecoveryTime")) or None,
                      "charges": (_int(ch["MaxCharges"]) or None) if ch else None,
                      "charge_cooldown_ms": (_int(ch["ChargeRecoveryTime"]) or None) if ch else None,
                      "duration_ms": d if d else None, "cast_time_ms": cast_ms,
                      "range_min": _flt(rr["RangeMin_0"]) if rr else None,
                      "range_max": _flt(rr["RangeMax_0"]) if rr else None,
                      "costs": json.dumps(costs, ensure_ascii=False) if costs else None,
                      "proc_chance": facts[sid].proc_chance if (facts[sid].proc_chance or 0) <= 100 else None,  # 101 = 기본값(항상)
                      "max_stacks": facts[sid].max_stacks, "max_targets": facts[sid].max_targets}
    ie = {_int(r["ID"]): r for r in rd("ItemEffect")}
    item_spells: dict[int, list[int]] = {}
    for r in rd("ItemXItemEffect"):
        e = ie.get(_int(r["ItemEffectID"]))
        if e and _int(e["SpellID"]) and _int(e["TriggerType"]) in ITEM_EFFECT_TRIGGERS:
            item_spells.setdefault(_int(r["ItemID"]), []).append(_int(e["SpellID"]))
    return {"facts": facts, "stats": stats, "effects": effects, "item_spells": item_spells}


def _unres_json(kinds: list) -> str | None:
    if not kinds:
        return None
    return json.dumps(sorted(set(kinds)))


def apply(raw_dir: Path, db_path: Path, build: str = W.WAGO_BUILD, log=print) -> dict:
    """spells 등 이미 만들어진 표에 수치 열과 풀린 설명을 더한다. 반환: 풀림률과 남은 변수 종류 상위."""
    t0 = time.time()
    data = load(raw_dir, build)
    facts, stats = data["facts"], data["stats"]
    res = SD.Resolver(facts.get)
    cache: dict[int, SD.Result | None] = {}

    def desc(sid):
        if sid not in cache:
            f = facts.get(sid)
            cache[sid] = res.resolve(f.desc, sid) if f else None
        return cache[sid]

    con = sqlite3.connect(str(db_path))
    rep = {}
    try:
        have = {c[1] for c in con.execute("PRAGMA table_info(spells)")}
        if not have:
            return {"skipped": "spells 표 없음"}
        for col, typ in SPELL_COLUMNS:
            if col not in have:
                con.execute(f"ALTER TABLE spells ADD COLUMN {col} {typ}")
        ids = [r[0] for r in con.execute("SELECT id FROM spells")]
        kinds, aura_kinds = Counter(), Counter()
        n_desc = n_var = n_full = n_part_tokens = n_aura_var = n_aura_full = 0
        notes = Counter()
        upd = []
        for sid in ids:
            st = stats.get(sid, {})
            f = facts.get(sid)
            d = desc(sid)
            a = res.resolve(f.aura_desc, sid) if f else None
            if d is not None:
                n_desc += 1
                if "$" in f.desc:
                    n_var += 1
                    if d.ok:
                        n_full += 1
                kinds.update(set(d.unresolved))
                n_part_tokens += len(d.unresolved)
                notes.update(d.notes)
            if a is not None:
                aura_kinds.update(set(a.unresolved))
                if "$" in f.aura_desc:
                    n_aura_var += 1
                    n_aura_full += a.ok
            upd.append(tuple(st.get(c) for c, _ in SPELL_COLUMNS[:13])
                       + (d.text if d else None, a.text if a else None, _unres_json(d.unresolved if d else []),
                          _unres_json(a.unresolved if a else []), sid))
        sets = ", ".join(f"{c}=?" for c, _ in SPELL_COLUMNS)
        con.executemany(f"UPDATE spells SET {sets} WHERE id=?", upd)

        # 효과 표: spells 에 있는 주문만
        con.executescript(EFFECTS_SCHEMA)
        rows = []
        idset = set(ids)
        for sid, effs in data["effects"].items():
            if sid not in idset:
                continue
            for idx, e in effs.items():
                fe = facts[sid].effects.get(idx)
                r = fe.radius[0] if fe and fe.radius[0] is not None else (fe.radius[1] if fe else None)
                rows.append((sid, idx, _int(e["Effect"]), _int(e["EffectAura"]) or None, _flt(e["EffectBasePointsF"]),
                             _flt(e["Variance"]) or None, _flt(e["EffectRealPointsPerLevel"]) or None,
                             _int(e["EffectAuraPeriod"]) or None, r, _int(e["EffectChainTargets"]) or None,
                             _int(e["EffectTriggerSpell"]) or None, _int(e["EffectMiscValue_0"]) or None,
                             _flt(e["EffectBonusCoefficient"]) or None))
        con.executemany("INSERT INTO spell_effects VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)

        # 특성 설명: 풀고 나서 자른다
        tal = 0
        if {c[1] for c in con.execute("PRAGMA table_info(talent_entries)")}:
            if "desc_resolved_ko" not in {c[1] for c in con.execute("PRAGMA table_info(talent_entries)")}:
                con.execute("ALTER TABLE talent_entries ADD COLUMN desc_resolved_ko TEXT")
            tu = []
            for (sid,) in con.execute("SELECT DISTINCT spell_id FROM talent_entries WHERE spell_id IS NOT NULL").fetchall():
                d = desc(sid)
                if d is not None:
                    tu.append((d.text[:DESC_MAX], sid))
            con.executemany("UPDATE talent_entries SET desc_resolved_ko=? WHERE spell_id=?", tu)
            tal = len(tu)

        # 아이템 효과 문구: wago_transform.effect_text 와 같은 순서·중복 제거·3개 제한으로 풀린 설명을 잇는다
        icols = {c[1] for c in con.execute("PRAGMA table_info(items)")}
        it_total = it_var = it_full = it_skipped = 0
        if "effect_ko" in icols:
            if "effect_resolved_ko" not in icols:
                con.execute("ALTER TABLE items ADD COLUMN effect_resolved_ko TEXT")
            iu = []
            for iid, raw in con.execute("SELECT id, effect_ko FROM items WHERE effect_ko IS NOT NULL").fetchall():
                raws, outs = [], []
                for sid in data["item_spells"].get(iid, []):
                    f = facts.get(sid)
                    if not f or not f.desc or f.desc in raws:
                        continue
                    raws.append(f.desc)
                    outs.append(desc(sid).text)
                raws, outs = raws[:3], outs[:3]
                if " / ".join(raws) != raw:                 # 원문 조립이 다르면(다른 단계가 바꿈) 덮어쓰지 않는다
                    it_skipped += 1
                    continue
                text = " / ".join(outs)
                it_total += 1
                if "$" in raw:
                    it_var += 1
                    it_full += "$" not in text
                iu.append((text, iid))
            con.executemany("UPDATE items SET effect_resolved_ko=? WHERE id=?", iu)
        meta = {"spell_stats_source": f"wago.tools DB2@{build.rsplit('.', 1)[-1]}",
                "spell_desc_report": json.dumps({"descriptions": n_desc, "with_vars": n_var, "fully_resolved": n_full},
                                                ensure_ascii=False)}
        con.execute("CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT)")
        con.executemany("INSERT OR REPLACE INTO meta VALUES(?,?)", list(meta.items()))
        con.commit()
        rep = {"spells": len(ids), "descriptions": n_desc, "with_vars": n_var, "fully_resolved": n_full,
               "still_unresolved": n_var - n_full, "unresolved_kinds_top": kinds.most_common(15),
               "aura_unresolved_kinds_top": aura_kinds.most_common(8), "notes": dict(notes),
               "effects_rows": len(rows), "talent_entries_spells": tal,
               "items": {"effect_rows": it_total, "with_vars": it_var, "fully_resolved": it_full,
                         "skipped_assembly_mismatch": it_skipped},
               "aura": {"with_vars": n_aura_var, "fully_resolved": n_aura_full},
               "seconds": round(time.time() - t0, 1)}
    finally:
        con.close()
    log(f"  spell_data: 설명 {rep.get('with_vars')} 중 {rep.get('fully_resolved')} 완전 풀림")
    if rep.get("items", {}).get("skipped_assembly_mismatch"):
        log(f"  spell_data: 경고 아이템 효과 문구 {rep['items']['skipped_assembly_mismatch']}개는 원문 조립이 달라 풀지 않음"
            "(wago_transform 의 effect_text 규칙이 바뀌었는지 확인)")
    return rep

