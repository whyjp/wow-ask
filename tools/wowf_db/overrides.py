"""값 덮어쓰기 정책(override_policy.json)과 감사 표 `value_overrides`. 표준 라이브러리만 쓴다.

- 원칙(사용자 결정 2026-12-03): 포에버 클라이언트 값이 있으면 우선한다. 원본과 다른 값으로 덮어쓰면 그 원본을 감사 표에 남긴다.
- 감사 표 행은 빌드가 다시 만든다(규칙별로 지우고 다시 넣음). build_id 는 그 빌드의 meta.generated_at.
- check(): 규칙별 (a) 감사 행 수 (b) 최종 값이 우선순위를 따르는지 재계산 (c) 원본과 다른데 감사 행이 없는 경우 0건.
  (c)는 QuestieDB 원본을 다시 변환해 얻은 값(build.transform)으로 따진다(DB 안의 값과 독립).
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

HERE = Path(__file__).resolve().parent
POLICY_PATH = HERE / "override_policy.json"
RULE_KEYS = ("id", "table", "field", "sources_in_priority_order", "rule", "reason", "decided_by", "date", "impl", "audit")
RULES = ("client_wins", "fill_only", "override_file_then_fill", "layer_order", "source_selection", "side_by_side")
SUSPECT = "suspect_client_value"
ITEM_LEVEL_POLICIES = {"item_level": "item_level_client_wins", "required_level": "item_required_level_client_wins"}
ITEM_CLASS_POLICIES = {"class_id": "item_class_client_wins", "subclass_id": "item_class_client_wins"}
# 클라이언트 값 우선(client_wins) 아이템 필드 전체: check() 가 같은 방식으로 따진다
ITEM_CLIENT_FIELDS = {**ITEM_LEVEL_POLICIES, **ITEM_CLASS_POLICIES}
# delta_overrides(layer) → 정책 id
LAYER_POLICY = {"client": "quest_name_ko_client_title", "l10n_override": "item_name_ko_l10n_override",
                "legacy": "questie_delta_layers", "delta": "questie_delta_layers", "traces": "questie_delta_layers", "fixes": "questie_delta_layers"}
KIND_TABLE = {"quest": "quests", "npc": "npcs", "object": "objects", "item": "items"}

SCHEMA = ("CREATE TABLE IF NOT EXISTS value_overrides(table_name TEXT NOT NULL, row_id INTEGER NOT NULL, field TEXT NOT NULL, "
          "source_value TEXT, source TEXT, final_value TEXT, winner_source TEXT, policy_id TEXT NOT NULL, build_id TEXT, "
          "note TEXT)")
INDEX = "CREATE INDEX IF NOT EXISTS value_overrides_row ON value_overrides(table_name, row_id)"


class PolicyError(ValueError):
    pass


def load_policy(path: Path = POLICY_PATH) -> dict:
    """정책 JSON 을 읽고 형식을 검사한다. 틀리면 PolicyError."""
    try:
        p = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as ex:
        raise PolicyError(f"정책 파일을 읽지 못함: {ex}") from None
    rules = p.get("rules")
    if not isinstance(rules, list) or not rules:
        raise PolicyError("rules 가 비었다")
    seen = set()
    for r in rules:
        miss = [k for k in RULE_KEYS if k not in r]
        if miss:
            raise PolicyError(f"{r.get('id')}: 키 없음 {miss}")
        if r["id"] in seen:
            raise PolicyError(f"id 중복 {r['id']}")
        seen.add(r["id"])
        if r["rule"] not in RULES:
            raise PolicyError(f"{r['id']}: 모르는 rule {r['rule']}")
        if not isinstance(r["sources_in_priority_order"], list) or len(r["sources_in_priority_order"]) < 2:
            raise PolicyError(f"{r['id']}: sources_in_priority_order 는 2개 이상")
        if not isinstance(r["impl"], list) or not r["impl"]:
            raise PolicyError(f"{r['id']}: impl 이 비었다")
        if r["audit"] is False and not r.get("audit_reason"):
            raise PolicyError(f"{r['id']}: audit=false 면 audit_reason 이 필요하다")
    cc_keys = ("id", "check", "table", "field", "stored", "other", "other_class", "tolerance", "severity", "impl", "reason")
    for c in p.get("cross_checks", []):
        miss = [k for k in cc_keys if k not in c]
        if miss:
            raise PolicyError(f"cross_check {c.get('id')}: 키 없음 {miss}")
        if c["severity"] not in ("fail", "warn") or c["other_class"] not in ("first_party", "derived", "community"):
            raise PolicyError(f"cross_check {c['id']}: severity/other_class 값이 틀림")
        if c["id"] in seen:
            raise PolicyError(f"id 중복 {c['id']}")
        seen.add(c["id"])
    need = set(ITEM_CLIENT_FIELDS.values()) | set(LAYER_POLICY.values())
    if need - seen:
        raise PolicyError(f"코드가 쓰는 정책 id 가 없다: {sorted(need - seen)}")
    return p


def ensure_table(con: sqlite3.Connection) -> None:
    con.execute(SCHEMA)
    con.execute(INDEX)


def build_id(con: sqlite3.Connection) -> str:
    try:
        r = con.execute("SELECT value FROM meta WHERE key='generated_at'").fetchone()
    except sqlite3.OperationalError:
        r = None
    return r[0] if r and r[0] else "unknown"


def suspect_note(client, original) -> str | None:
    """클라이언트 값이 자리표시자처럼 보이는 경우(0/1 대 원본 5 이상). 값은 그래도 클라이언트를 쓴다."""
    if isinstance(client, int) and isinstance(original, int) and client <= 1 and original >= 5:
        return SUSPECT
    return None


def record_client_wins(con: sqlite3.Connection, attrs: list[dict], source: str, original_source: str,
                       fields: dict[str, str] = ITEM_LEVEL_POLICIES, suspect: bool = True) -> dict:
    """items 의 클라이언트 값 우선 필드(fields: 열 → 정책 id)를 덮어쓰기 전에, 원본과 다른 값을 감사 표에 남긴다.
    attrs: [{id, <열>...}](클라이언트 값). 반환: 정책별 건수와 의심 건수. 갱신 자체는 하지 않는다."""
    ensure_table(con)
    bid = build_id(con)
    pols = sorted(set(fields.values()))
    con.execute("DELETE FROM value_overrides WHERE policy_id IN (%s)" % ",".join("?" * len(pols)), pols)
    cols = list(fields)
    cur = {r[0]: r[1:] for r in con.execute(f"SELECT id, {', '.join(cols)} FROM items")}
    out = {p: 0 for p in pols}
    out["suspect"] = 0
    rows = []
    for a in attrs:
        have = cur.get(a["id"])
        if have is None:
            continue
        for i, field in enumerate(cols):
            orig, client = have[i], a.get(field)
            if client is None or orig is None or orig == client:
                continue
            note = suspect_note(client, orig) if suspect else None
            rows.append(("items", a["id"], field, str(orig), original_source, str(client), source,
                         fields[field], bid, note))
            out[fields[field]] += 1
            out["suspect"] += 1 if note else 0
    con.executemany("INSERT INTO value_overrides VALUES(?,?,?,?,?,?,?,?,?,?)", rows)
    return out


def sync_layer_overrides(con: sqlite3.Connection) -> dict:
    """delta_overrides(QuestieDB 계층, 클라이언트 제목, l10n 정정)를 감사 표로 옮긴다. 다시 실행해도 같은 결과."""
    if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='delta_overrides'").fetchone():
        return {"skipped": "delta_overrides 없음"}
    ensure_table(con)
    bid = build_id(con)
    pols = sorted(set(LAYER_POLICY.values()))
    con.execute("DELETE FROM value_overrides WHERE policy_id IN (%s)" % ",".join("?" * len(pols)), pols)
    rows, out = [], {p: 0 for p in pols}
    for kind, eid, field, layer, old, new in con.execute(
            "SELECT kind, id, field, layer, old_value, new_value FROM delta_overrides"):
        pol = LAYER_POLICY.get(layer)
        if pol is None:
            continue
        src = {"client": "QuestieDB l10n koKR", "l10n_override": "QuestieDB lookupItems koKR"}.get(layer, "QuestieDB 앞 계층")
        win = {"client": "클라이언트 API 제목(quest_titles_ko)", "l10n_override": "QuestieDB lookupOverrides koKR"}.get(
            layer, f"QuestieDB {layer} 계층")
        rows.append((KIND_TABLE.get(kind, kind), eid, field, old, src, new, win, pol, bid, None))
        out[pol] += 1
    con.executemany("INSERT INTO value_overrides VALUES(?,?,?,?,?,?,?,?,?,?)", rows)
    return out


def apply_sync(db_path: Path) -> dict:
    db_path = Path(db_path)
    if not db_path.is_file():
        return {"skipped": "DB 없음"}
    con = sqlite3.connect(str(db_path))
    try:
        with con:
            return sync_layer_overrides(con)
    finally:
        con.close()


# ---------------------------------------------------------------- 검사

def check(con: sqlite3.Connection, policy: dict, client_items: dict[int, tuple] | None,
          questie_items: dict[int, tuple] | None, questie_quest_ko: dict[int, str] | None) -> tuple[bool, list[str], dict]:
    """client_items: id → {열: 클라이언트 값}(ItemSparse 템렙·요구 레벨, Item 분류). questie_items: 원본 변환 id → {열: 값}.
    questie_quest_ko: 원본 변환 퀘스트 id → l10n 한국어 이름. None 이면 그 검사를 건너뛰고 메시지로 알린다."""
    msgs, det, ok = [], {}, True
    if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='value_overrides'").fetchone():
        return True, ["감사 표 없음(wago 단계 전 DB): override 검사 건너뜀"], det
    counts = dict(con.execute("SELECT policy_id, COUNT(*) FROM value_overrides GROUP BY policy_id"))
    known = {r["id"] for r in policy["rules"]}
    stray = sorted(set(counts) - known)
    if stray:
        ok = False
        msgs.append(f"정책에 없는 policy_id 감사 행: {stray}")
    for r in policy["rules"]:
        if r["audit"]:
            det[r["id"]] = {"audit_rows": counts.get(r["id"], 0)}
    # 아이템 클라이언트 값 우선 필드(템렙, 요구 레벨, 분류)
    fields = list(ITEM_CLIENT_FIELDS)
    have_cols = {r[1] for r in con.execute("PRAGMA table_info(items)")}
    fields = [f for f in fields if f in have_cols]
    cur = {r[0]: dict(zip(fields, r[1:])) for r in con.execute(f"SELECT id, {', '.join(fields)} FROM items")}
    pols = sorted({ITEM_CLIENT_FIELDS[f] for f in fields})
    aud = {(r[0], r[1]): (r[2], r[3]) for r in con.execute(
        "SELECT row_id, field, source_value, final_value FROM value_overrides WHERE table_name='items' AND policy_id IN "
        "(%s)" % ",".join("?" * len(pols)), pols)}
    if client_items is None:
        msgs.append("클라이언트 표 캐시 없음: 아이템 재계산 검사 건너뜀")
    else:
        wrong = []
        for iid, row in cur.items():
            c = client_items.get(iid) or {}
            for f in fields:
                if c.get(f) is not None and row[f] != c[f]:
                    wrong.append((iid, f, row[f], c[f]))
        stale = [(k, v) for k, v in aud.items() if k[0] in cur and k[1] in cur[k[0]] and str(cur[k[0]][k[1]]) != v[1]]
        det["item_client_fields"] = {"fields": fields, "final_not_client": len(wrong), "audit_final_mismatch": len(stale)}
        if wrong or stale:
            ok = False
            msgs.append(f"아이템: 클라이언트 값과 다른 최종 값 {len(wrong)}건 {wrong[:3]}, 감사 표와 다른 최종 값 {len(stale)}건")
        if questie_items is None:
            msgs.append("QuestieDB 원본 변환 없음: 감사 누락(c) 검사 건너뜀")
        else:
            missing = []
            for iid, q in questie_items.items():
                c = client_items.get(iid)
                if c is None or iid not in cur:
                    continue
                for f in fields:
                    if q.get(f) is not None and c.get(f) is not None and q[f] != c[f] and (iid, f) not in aud:
                        missing.append((iid, f, q[f], c[f]))
            det["item_client_fields"]["unaudited"] = len(missing)
            if missing:
                ok = False
                msgs.append(f"아이템: 원본과 다른데 감사 행이 없는 것 {len(missing)}건 {missing[:3]}")
    # 퀘스트 제목(클라이언트 값 우선)
    if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='quest_titles_ko'").fetchone():
        bad = con.execute("SELECT COUNT(*) FROM quest_titles_ko t JOIN quests q ON q.id=t.quest_id "
                          "WHERE q.name_ko IS NOT t.title_ko").fetchone()[0]
        taud = {r[0] for r in con.execute("SELECT row_id FROM value_overrides WHERE policy_id='quest_name_ko_client_title'")}
        det["quest_titles"] = {"final_not_client": bad}
        if bad:
            ok = False
            msgs.append(f"퀘스트 제목: 클라이언트 제목과 다른 최종 값 {bad}건")
        if questie_quest_ko is not None:
            miss = [qid for qid, t in con.execute("SELECT quest_id, title_ko FROM quest_titles_ko")
                    if questie_quest_ko.get(qid) and questie_quest_ko[qid] != t and qid not in taud]
            det["quest_titles"]["unaudited"] = len(miss)
            if miss:
                ok = False
                msgs.append(f"퀘스트 제목: 원본과 다른데 감사 행이 없는 것 {len(miss)}건 {miss[:5]}")
    # QuestieDB 계층과 l10n 정정: delta_overrides 와 감사 표 건수가 같아야 한다
    if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='delta_overrides'").fetchone():
        exp = {}
        for (layer, n) in con.execute("SELECT layer, COUNT(*) FROM delta_overrides GROUP BY layer"):
            if layer in LAYER_POLICY:
                exp[LAYER_POLICY[layer]] = exp.get(LAYER_POLICY[layer], 0) + n
        for pol, n in exp.items():
            if counts.get(pol, 0) != n:
                ok = False
                msgs.append(f"{pol}: delta_overrides {n}건 대 감사 표 {counts.get(pol, 0)}건")
    sus = con.execute("SELECT COUNT(*) FROM value_overrides WHERE note=?", (SUSPECT,)).fetchone()[0]
    det["suspect_client_value"] = sus
    msgs.insert(0, "override " + ("일치" if ok else "불일치") + ": " +
                ", ".join(f"{k} {v['audit_rows']}" for k, v in det.items() if isinstance(v, dict) and "audit_rows" in v)
                + f", 의심 {sus}")
    return ok, msgs, det
