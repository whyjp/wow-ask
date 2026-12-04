"""와스크 개선 현황 아티팩트(대시보드)가 읽는 요약 JSON 을 만든다. 표준 라이브러리만.

    python -X utf8 tools/wowf_ask/bench/eval_artifact_export.py                  # <평가 루트>/artifact_export.json
    python -X utf8 tools/wowf_ask/bench/eval_artifact_export.py --out <파일>      # 다른 곳에 쓰기

점수 힐클라임은 중단했고, 페이지는 두 축(데이터 보강, 하네스 개선)을 보인다. 담는 표:
- 평가: info, questions, checks, runs(보일 실행만), scores, check_results, noise(잡음 추정),
  compare(최신 두 실행 비교), compare_prev(그 앞 두 실행 비교), recount(세트 v2·v3 라벨로 센 피할 수 있던 원격)
- 로컬 DB: db_meta, db_tables, db_sources, db_checks (data/db/local.sqlite 를 읽기 전용으로 열고, 교차 검증은
  build.check_validation 으로 지금 DB 에서 다시 계산한다. 못 돌리면 DB 의 마지막 빌드 보고서를 쓴다)
- 손으로 관리하는 서술: gaps, harness_evidence, harness_items, tools (eval_artifact_curated.json)

아티팩트를 열 수 있는 사람은 이 파일 전체를 읽을 수 있다. 그래서 필드를 하나씩 골라 담는다(허용 목록):
질문 문구, 범주·난이도·분할, 필요 도구, 검증 항목 설명, 합성 상태 요약(종족/진영/직업/레벨/지역 이름, 개수),
실행 메타(tag, 날짜, 커밋, 개선 내용 note, 평균, 비용, 시간), 문항 점수와 검증 항목 판정(통과/실패 id), results.json 에서는 멈춤 판정 문항 수만(문항·메시지 id 없음),
DB 표 이름과 행 수, 병합 출처의 이름·버전·라이선스·개수, 교차 검증 규칙 결과.
답 원문, 심사 인용·사유, 형식 위반 사유, 오류 원문, 세트의 note/basis, 상태의 note·퀘스트 id, 경로, 계정·캐릭터 정보는 넣지 않는다.

문항 표의 점수 열은 기준선(curated.question_base)과 최신(curated.question_latest) 두 실행을 쓴다.
채택 판정(runs.decision)은 점수 힐클라임 중단 뒤로 쓰지 않는다. 판정 규칙(eval_score.adopt_decision)은 그대로 두었다.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import statistics
import sys
from pathlib import Path

BENCH = Path(__file__).resolve().parent
if str(BENCH) not in sys.path:
    sys.path.insert(0, str(BENCH))

import eval_common as C  # noqa: E402
import eval_gap_compare as GC  # noqa: E402
import eval_report_html as H  # noqa: E402
import eval_score as SC  # noqa: E402

PARTS = ("C", "G", "F", "L", "K")

CURATED = BENCH / "eval_artifact_curated.json"
DB_NAME_KEYS = ("wago_acquired", "generated_at")

COLUMNS = {
    "info": ["key", "generated_utc", "set_hash", "n_questions", "n_runs", "question_base", "question_latest"],
    "questions": ["id", "category", "category_full", "difficulty", "split", "question", "needs", "source",
                  "expected_gap", "state", "n_checks"],
    "checks": ["key", "qid", "check_id", "type", "desc"],
    "runs": ["tag", "seq", "utc", "commit", "note", "set_label", "scorer", "n", "reps", "acc", "speed", "remote_mean",
             "local_only_pct", "remote_q", "avoidable_v3", "turns_mean", "cache_hit_mean", "cost_total",
             "cost_per_answer", "wall_s"],
    "scores": ["key", "tag", "qid", "total", "sd", "n", *PARTS, "n_pass", "n_fail", "n_unclear", "failed_run",
               "pass_ids", "fail_ids", "unclear_ids", "infra_error", "acc", "speed", "remote_total", "remote_web",
               "remote_wowdb", "game_rpc", "local_only", "avoidable_remote", "schema_rejects", "turns", "cache_hit_ratio"],
    "check_results": ["key", "tag", "qid", "check_id", "verdict"],
    "noise": ["key", "label", "value", "n", "unit"],
    "db_meta": ["key", "built_at", "wago_build", "size_mb", "n_tables", "total_rows", "n_sources", "n_rules",
                "n_pass", "n_warn", "n_fail"],
    "db_tables": ["table", "label", "rows"],
    "db_sources": ["key", "name", "ref", "license", "files", "provides", "added", "applied_at"],
    "db_checks": ["rule_id", "label", "severity", "klass", "compared", "disagree", "status"],
    "db_build": ["key", "item", "result", "ok"],
    "compare": ["key", "metric", "from_tag", "to_tag", "a", "b", "delta", "nd", "unit", "better", "tone", "note", "label"],
    "compare_prev": ["key", "metric", "from_tag", "to_tag", "a", "b", "delta", "nd", "unit", "better", "tone", "note", "label"],
    "recount": ["key", "tag", "n", "remote_q", "v2", "v3", "stored", "scorer"],
    "gaps": ["key", "area", "state", "evidence", "remaining", "doc", "label"],
    "harness_evidence": ["key", "item", "value", "unit", "note", "label"],
    "harness_items": ["key", "item", "aim", "metric", "risk", "state", "state_note", "label"],
    "tools": ["key", "name", "grp", "state", "what", "aim", "label"],
}


def _r(v, nd=1):
    return None if v is None else round(float(v), nd)


def _verdict(c: dict) -> str:
    v = c.get("verdict")
    if v in ("pass", "fail", "unclear", "error", "missing"):
        return v
    return "pass" if c.get("pass") else "fail"


def score_tables(tag: str, sd: dict) -> tuple[list, list]:
    scores, verdicts = [], []
    rows_by_q: dict = {}
    for row in sd.get("rows") or []:
        rows_by_q.setdefault(str(SC.rkey(row)), []).append(row)   # scores.json 의 questions 는 세트 접두 키(cap:CQ-001)
    for raw_qid, q in (sd.get("questions") or {}).items():
        raw_qid = str(raw_qid)
        qid = raw_qid.split(":")[-1]   # 'cap:CQ-001' → 'CQ-001' (문항 표의 id 와 맞춘다)
        rs = [x for x in rows_by_q.get(raw_qid, []) if not x.get("skipped")]
        parts = {p: _r(statistics.fmean(v), 3) if (v := [x["parts"][p] for x in rs
                                                          if isinstance(x.get("parts"), dict)
                                                          and x["parts"].get(p) is not None]) else None
                 for p in PARTS}
        first = next((x for x in rows_by_q.get(raw_qid, []) if x.get("rep", 0) == 0), None) or (rs[0] if rs else {})
        checks = [c for c in first.get("checks") or [] if isinstance(c, dict)]
        vs = [(str(c.get("id")), _verdict(c)) for c in checks]
        scores.append({"key": f"{tag}|{qid}", "tag": tag, "qid": qid, "total": _r(q.get("mean")), "sd": _r(q.get("sd")),
                       "n": q.get("n"), **parts,
                       "n_pass": sum(1 for _, v in vs if v == "pass"), "n_fail": sum(1 for _, v in vs if v == "fail"),
                       "n_unclear": sum(1 for _, v in vs if v == "unclear"),
                       "failed_run": bool(q.get("errors")),
                       "pass_ids": ",".join(i for i, v in vs if v == "pass"),
                       "fail_ids": ",".join(i for i, v in vs if v == "fail"),
                       "unclear_ids": ",".join(i for i, v in vs if v == "unclear"), "infra_error": False,
                       "acc": _r(q.get("acc")), "speed": _r(q.get("speed")),
                       **{k: _r(q.get(k), 2) for k in ("remote_total", "remote_web", "remote_wowdb", "game_rpc",
                                                       "schema_rejects", "turns", "cache_hit_ratio")},
                       "local_only": q.get("local_only"), "avoidable_remote": q.get("avoidable_remote")})
        for cid, v in vs:
            verdicts.append({"key": f"{tag}|{qid}|{cid}", "tag": tag, "qid": qid, "check_id": cid, "verdict": v})
    for qid in sd.get("infra") or []:   # 재시도 뒤에도 인프라 오류라 평균에서 뺀 문항(점수 없음)
        scores.append({"key": f"{tag}|{qid}", "tag": tag, "qid": str(qid).split(":")[-1], "total": None, "sd": None, "n": 0,
                       **{p: None for p in PARTS}, "n_pass": 0, "n_fail": 0, "n_unclear": 0, "failed_run": True,
                       "pass_ids": "", "fail_ids": "", "unclear_ids": "", "infra_error": True,
                       **{k: None for k in ("acc", "speed", "remote_total", "remote_web", "remote_wowdb", "game_rpc",
                                            "local_only", "avoidable_remote", "schema_rejects", "turns", "cache_hit_ratio")}})
    return scores, verdicts


def load_curated() -> dict:
    return json.loads(CURATED.read_text(encoding="utf-8"))


def set_label(r: dict, reps: int) -> str:
    """'156문항 · 343a' 꼴. 해시 앞 4자가 다르면 문항 세트가 다르므로 직접 비교하지 않는다."""
    n = r.get("n")
    h = str(r.get("set_hash") or "")[:4]
    return f"{n}문항{f'×{reps}회' if reps > 1 else ''} · {h}"


def noise_rows(root: Path, cur: dict) -> list:
    """같은 코드로 겨냥 문항을 반복한 실행(noise_tag)의 문항별 표준편차와, 같은 문항들의 단일 실행 acc 평균."""
    tag = cur["noise_tag"]
    try:
        sd = json.loads((root / tag / "scores.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    qs = sd.get("questions") or {}
    ids = {str(k).split(":")[-1] for k in qs}
    sds = [q["sd"] for q in qs.values() if q.get("sd") is not None]
    out = [{"key": "sd_total", "label": "문항별 총점 표준편차의 평균(같은 문항을 3회 반복)", "value": _r(statistics.fmean(sds)) if sds else None,
            "n": len(sds), "unit": "점"}]

    def subset_acc(t: str):
        try:
            d = json.loads((root / t / "scores.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None, 0
        v = [q["acc"] for k, q in (d.get("questions") or {}).items() if str(k).split(":")[-1] in ids and q.get("acc") is not None]
        return (_r(statistics.fmean(v)) if v else None), len(v)
    for t in [x for x in cur["shown_tags"] if x != tag and x.startswith(("base-02", "iter-02", "iter-03"))] + [tag]:
        v, n = subset_acc(t)
        out.append({"key": f"acc16_{t}", "label": f"겨냥 16문항 acc 평균: {t}" + (" (3회 평균)" if t == tag else " (단일 실행)"),
                    "value": v, "n": n, "unit": "점"})
    singles = [r["value"] for r in out if r["key"].startswith("acc16_") and r["key"] != f"acc16_{tag}" and r["value"] is not None]
    if len(singles) > 1:
        out.append({"key": "single_spread", "label": "단일 실행끼리 최대 차이", "value": _r(max(singles) - min(singles)),
                    "n": len(singles), "unit": "점"})
    return out


def fresh_rules(db_path: Path) -> list | None:
    """build.py check 와 같은 교차 검증을 지금 DB 에서 다시 계산한다(DB 를 쓰지 않음). 못 돌리면 None."""
    try:
        wowf_db = str(C.REPO / "tools" / "wowf_db")
        if wowf_db not in sys.path:
            sys.path.insert(0, wowf_db)
        import build as B  # noqa: E402
        _ok, _msgs, report = B.check_validation(db_path=db_path)
        return report or None
    except Exception:  # 검증기를 못 불러도 내보내기는 계속한다(DB 의 마지막 빌드 보고서로 대신)
        return None


_CHECK_LINE = re.compile(r"^(.+?) (일치.*)$")


def build_check_rows(db_path: Path) -> list:
    """`build.py check` 를 읽기 전용으로 돌려 점검 줄(원천별 일치 여부)을 표로 만든다. 교차 검증 줄은 db_checks 가 따로 담는다."""
    import subprocess
    try:
        p = subprocess.run([sys.executable, "-X", "utf8", str(C.REPO / "tools" / "wowf_db" / "build.py"), "check"],
                           capture_output=True, text=True, encoding="utf-8", timeout=300, cwd=str(C.REPO))
    except (OSError, subprocess.SubprocessError):
        return []
    rows = []
    for line in p.stdout.splitlines():
        line = line.strip()
        if not line or line.startswith("교차 검증"):
            continue
        m = _CHECK_LINE.match(line)
        item, result = (m.group(1), m.group(2)) if m else (line.split(" ")[0], line[len(line.split(" ")[0]):].strip())
        rows.append({"key": f"b{len(rows) + 1:02d}", "item": item, "result": result, "ok": "일치" in result or p.returncode == 0})
    rows.append({"key": f"b{len(rows) + 1:02d}", "item": "종료 코드", "result": f"{p.returncode}" + (" (통과)" if p.returncode == 0 else " (실패)"),
                 "ok": p.returncode == 0})
    return rows


def db_tables(db_path: Path, cur: dict) -> dict:
    """로컬 DB 규모와 병합 출처, 교차 검증 결과. 읽기 전용으로만 연다. 값 내용은 읽지 않고 행 수와 meta 의 보고서만 쓴다."""
    import sqlite3
    uri = "file:" + db_path.resolve().as_posix() + "?mode=ro"
    con = sqlite3.connect(uri, uri=True)
    try:
        names = [r[0] for r in con.execute("select name from sqlite_master where type='table' order by 1")]
        counts = [(n, con.execute(f'select count(*) from "{n}"').fetchone()[0]) for n in names]
        meta = dict(con.execute("select key, value from meta"))
    finally:
        con.close()
    counts.sort(key=lambda x: (-x[1], x[0]))
    labels = cur.get("db_table_labels") or {}
    tables = [{"table": n, "label": labels.get(n, ""), "rows": c} for n, c in counts]
    rep = json.loads(meta.get("validation_report") or "{}")
    fresh = fresh_rules(db_path)
    rep_rules = fresh if fresh else (rep.get("rules") or [])
    rules = [{"rule_id": r["rule_id"], "label": (cur.get("db_check_labels") or {}).get(r["rule_id"], r["rule_id"]),
              "severity": r.get("severity"), "klass": r.get("other_class"), "compared": r.get("compared"),
              "disagree": r.get("disagree"), "status": r.get("status")} for r in rep_rules]
    stat = [x["status"] for x in rules]

    def when(key: str, note: str) -> str:
        v = str(meta.get(key) or "").replace("T", " ")
        return v if v else note
    sources = []
    for s in cur["db_sources"]:
        applied = when(s["applied_key"], "")
        sources.append({"key": s["key"], "name": s["name"], "ref": s["ref"], "license": s["license"], "files": s["files"] or None,
                        "provides": s["provides"], "added": s["added"],
                        "applied_at": (f"{applied} ({s['applied_note']})" if applied and s["applied_note"] else applied)})
    wago_lock = json.loads((C.REPO / "tools" / "wowf_db" / "SOURCES.lock.json").read_text(encoding="utf-8")) if (C.REPO / "tools" / "wowf_db" / "SOURCES.lock.json").is_file() else {}
    wago_files = len((wago_lock.get("wago") or {}).get("files") or [])
    if wago_files:
        for s in sources:
            if s["key"] == "wago":
                s["files"] = wago_files
    built = str(meta.get("generated_at") or "").replace("T", " ")
    info = [{"key": "db", "built_at": built, "wago_build": meta.get("wago_build") or meta.get("build"),
             "size_mb": _r(db_path.stat().st_size / 1_000_000, 1), "n_tables": len(tables),
             "total_rows": sum(t["rows"] for t in tables), "n_sources": len(sources), "n_rules": len(rules),
             "n_pass": stat.count("pass"), "n_warn": stat.count("warn"), "n_fail": stat.count("fail")}]
    return {"db_meta": info, "db_tables": tables, "db_sources": sources, "db_checks": rules, "db_build": build_check_rows(db_path)}


def _gap_counts(sd_rows: list, gaps_new: dict, gaps_old: dict, reps: int) -> dict | None:
    """저장된 scores.json 행의 remote_total 로, 지금 세트(v3)와 이전 라벨(gap_prev, v2)로 피할 수 있던 원격을 다시 센다.
    문항 전체를 한 번씩 돌린 실행에만 센다(반복·일부 문항 실행은 None)."""
    if reps != 1 or not sd_rows or {r.get("id") for r in sd_rows} != set(gaps_new):
        return None
    a, b = GC.recount(sd_rows, gaps_old), GC.recount(sd_rows, gaps_new)
    return {"remote_q": b["remote"], "v2": a["avoidable"], "v3": b["avoidable"]}


def stalled_count(root: Path, tag: str) -> int | None:
    """results.json 에서 감시기가 멈춤으로 판정한 문항 수(개수만 읽는다)."""
    try:
        rows = json.loads((root / tag / "results.json").read_text(encoding="utf-8")).get("rows") or []
    except (OSError, ValueError):
        return None
    return sum(1 for r in rows if r.get("stalled"))


def pair_noise_rows(root: Path, ta: str, tb: str) -> list:
    """같은 세트 크기의 단일 실행 두 개를 문항별로 비교한 acc 차이의 흩어짐(개수와 표준편차만)."""
    if not (ta and tb):
        return []

    def acc(t):
        try:
            d = json.loads((root / t / "scores.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return {str(k).split(":")[-1]: q["acc"] for k, q in (d.get("questions") or {}).items() if q.get("acc") is not None}
    a, b = acc(ta), acc(tb)
    d = [b[i] - a[i] for i in sorted(set(a) & set(b))]
    if len(d) < 2:
        return []
    lab = f"{ta}→{tb} 문항별 acc 차이"
    return [{"key": "pair_sd", "label": f"{lab}의 표준편차(모집단 기준)", "value": _r(statistics.pstdev(d)), "n": len(d), "unit": "점"},
            {"key": "pair_down", "label": f"{lab}: 5점 이상 떨어진 문항", "value": sum(1 for x in d if x <= -5), "n": len(d), "unit": "문항"},
            {"key": "pair_up", "label": f"{lab}: 5점 이상 오른 문항", "value": sum(1 for x in d if x >= 5), "n": len(d), "unit": "문항"}]


def compare_rows(cur: dict, history: dict, counts: dict, cfg_key: str = "compare", root: Path | None = None) -> list:
    """curated 의 비교 설정(cfg_key) 두 실행을 같은 지표로 나란히 놓는다. 방향(better)과 의미 있는 변화인지(tone)는 여기서 정한다."""
    cfg = cur.get(cfg_key) or {}
    ta, tb = cfg.get("from"), cfg.get("to")
    ha, hb = history.get(ta), history.get(tb)
    if not (ha and hb):
        return []
    ca, cb = counts.get(ta) or {}, counts.get(tb) or {}
    notes = cfg.get("notes") or {}
    spec = [   # key, 이름, 값(a, b), 소수 자리, 단위, 낮을수록 좋음(lower)·높을수록 좋음(higher)·의미 없음(none)
        ("avoidable_v3", "피할 수 있던 원격(세트 v3 라벨)", (ca.get("v3"), cb.get("v3")), 0, "문항", "lower"),
        ("remote_q", "원격을 쓴 문항", (ca.get("remote_q"), cb.get("remote_q")), 0, "문항", "lower"),
        ("remote_mean", "원격 호출", (ha.get("remote_mean"), hb.get("remote_mean")), 2, "회 / 질문", "lower"),
        ("local_only", "로컬만으로 푼 문항", tuple(None if h.get("local_only_ratio") is None else h["local_only_ratio"] * 100
                                                 for h in (ha, hb)), 1, "%", "higher"),
        ("speed", "speed", (ha.get("speed"), hb.get("speed")), 1, "점", "higher"),
        ("turns_mean", "턴", (ha.get("turns_mean"), hb.get("turns_mean")), 2, "턴 / 질문", "lower"),
        ("acc", "acc", (ha.get("acc"), hb.get("acc")), 2, "점", "none"),
    ]
    if root is not None:
        sa, sb = stalled_count(root, ta), stalled_count(root, tb)
        if sa is not None and sb is not None:
            spec.insert(5, ("stalled", "감시기 멈춤 판정 문항", (sa, sb), 0, "문항", "lower"))
    for x in cfg.get("extra") or []:   # 저장값이 아닌 값(재채점 상한 등): 값과 근거는 curated 에 적는다
        spec.append((x["key"], x["metric"], (x["a"], x["b"]), x.get("nd", 2), x.get("unit", "점"), x.get("better", "none")))
    flat = set(cfg.get("flat_keys") or [])
    out = []
    for key, name, (a, b), nd, unit, better in spec:
        if a is None or b is None:
            continue
        d = round(b - a, nd)
        good = (d < 0) if better == "lower" else (d > 0)
        tone = "flat" if better == "none" or d == 0 or key in flat else ("good" if good else "bad")
        out.append({"key": key, "metric": name, "from_tag": ta, "to_tag": tb, "a": round(a, nd), "b": round(b, nd),
                    "delta": d, "nd": nd, "unit": unit, "better": better, "tone": tone,
                    "note": notes.get(key, ""), "label": cfg.get("labels", {}).get(key, "관찰")})
    return out


def build(st: dict, root: Path, db_path: Path | None = None) -> dict:
    cur = load_curated()
    shown = cur["shown_tags"]
    history = {r["tag"]: r for r in SC.read_history(root) if isinstance(r.get("tag"), str)}
    try:   # load_set 이 gap_prev 를 떨어뜨리므로 세트 파일에서 직접 읽는다
        raw_set = json.loads(Path(st["path"]).read_text(encoding="utf-8")).get("questions") or []
    except (OSError, ValueError, KeyError):
        raw_set = []
    gaps_new = {it["id"]: it.get("expected_gap") for it in st["questions"]}
    gaps_old = {it["id"]: it.get("gap_prev", it.get("expected_gap")) for it in raw_set} or dict(gaps_new)
    counts: dict = {}
    runs, scores, verdicts = [], [], []
    for i, tag in enumerate(shown):
        r = history.get(tag)
        if r is None:
            continue
        sp = root / tag / "scores.json"
        sd: dict = {}
        if sp.is_file():
            try:
                sd = json.loads(sp.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                sd = {}
        reps = max([int(x.get("rep", 0)) for x in sd.get("rows") or []] or [0]) + 1
        counts[tag] = _gap_counts(sd.get("rows") or [], gaps_new, gaps_old, reps)
        n = r.get("n") or 0
        usd = (r.get("answer_usd") or 0) + (r.get("judge_usd") or 0)
        runs.append({"tag": tag, "seq": i + 1, "utc": r.get("utc"), "commit": r.get("commit"),
                     "note": str(r.get("note") or "")[:200], "set_label": set_label(r, reps),
                     "scorer": None if r.get("scorer") is None else int(r["scorer"]), "n": n, "reps": reps,
                     "acc": _r(r.get("acc")), "speed": _r(r.get("speed")),
                     "remote_mean": _r(r.get("remote_mean"), 2),
                     "local_only_pct": None if r.get("local_only_ratio") is None else _r(r["local_only_ratio"] * 100, 1),
                     "remote_q": (counts.get(tag) or {}).get("remote_q"), "avoidable_v3": (counts.get(tag) or {}).get("v3"),
                     "turns_mean": _r(r.get("turns_mean"), 2),
                     "cache_hit_mean": _r(r.get("cache_hit_mean"), 3), "cost_total": _r(usd, 2),
                     "cost_per_answer": _r(usd / (n * reps), 4) if n else None,
                     "wall_s": None if r.get("wall_s") is None else int(round(float(r["wall_s"])))})
        if sd:
            s, v = score_tables(tag, sd)
            scores += s
            verdicts += v
    recount = []
    for tag in cur.get("recount_tags") or []:
        r = history.get(tag)
        try:
            rows = json.loads((root / tag / "scores.json").read_text(encoding="utf-8")).get("rows") or []
        except (OSError, ValueError):
            rows = []
        c = counts.get(tag) or _gap_counts(rows, gaps_new, gaps_old, 1)
        if r is None or c is None:
            continue
        recount.append({"key": tag, "tag": tag, "n": len(rows), "remote_q": c["remote_q"], "v2": c["v2"], "v3": c["v3"],
                        "stored": r.get("avoidable_remote"), "scorer": None if r.get("scorer") is None else int(r["scorer"])})
    questions, checks = [], []
    for it in st["questions"]:
        questions.append({"id": it["id"], "category": SC.cat_key(it["category"]), "category_full": it["category"],
                          "difficulty": it["difficulty"], "split": it["split"], "question": it["question"],
                          "needs": " · ".join(it["needs"]), "source": it.get("source"),
                          "expected_gap": it.get("expected_gap"), "state": H.state_summary(it),
                          "n_checks": len(it["checks"])})
        for c in it["checks"]:
            checks.append({"key": f"{it['id']}|{c['id']}", "qid": it["id"], "check_id": c["id"], "type": c["type"],
                           "desc": c["desc"]})
    info = [{"key": "export", "generated_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
             "set_hash": st["hash"], "n_questions": len(questions), "n_runs": len(runs),
             "question_base": cur["question_base"], "question_latest": cur["question_latest"]}]
    tables = {"info": info, "questions": questions, "checks": checks, "runs": runs, "scores": scores,
              "check_results": verdicts, "noise": noise_rows(root, cur) + pair_noise_rows(root, (cur.get("compare") or {}).get("from"),
                                                                 (cur.get("compare") or {}).get("to")),
              "compare": compare_rows(cur, history, counts, "compare", root),
              "compare_prev": compare_rows(cur, history, counts, "compare_prev", root), "recount": recount,
              **db_tables(db_path or C.default_db(), cur),
              "gaps": cur["gaps"], "harness_evidence": cur["harness_evidence"], "harness_items": cur["harness_items"],
              "tools": cur.get("tools") or []}
    code = Path(__file__).read_text(encoding="utf-8")
    meta = [{"label": "eval_artifact_export.py", "value": code, "type": "code", "lang": "python"},
            {"label": "입력", "value": "평가 루트의 history.jsonl, <tag>/scores.json, 문항 세트 " + st["path"].name
             + ", 로컬 DB(읽기 전용, 행 수와 meta 보고서), tools/wowf_ask/bench/eval_artifact_curated.json(" + cur["as_of"] + " 기준 서술 표)"}]
    return {"meta": meta, "tables": {k: {"columns": COLUMNS[k], "rows": v} for k, v in tables.items()}}


def write(obj: dict, out: Path, root: Path) -> Path:
    p = out.resolve()
    if p.is_relative_to(Path(root).resolve()):
        p = C.guard_eval_write(p, root)
    else:
        try:
            p.relative_to(C.GAME_ROOT.resolve())
            raise C.EvalWriteError(f"쓰기 금지 경로: {p.name}")
        except ValueError:
            pass
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False), encoding="utf-8")
    os.replace(tmp, p)
    return p


DATASETS = tuple(COLUMNS)
_BLOB_RE = re.compile(r"^/_blob/[0-9a-f]{32}$")


def dataset_patch(blob_url: str, now: str | None = None) -> dict:
    """업로드한 파일로 바꿀 때 datasets/<id> 일곱 개에 똑같이 넣는 update 본문."""
    blob_url = str(blob_url or "").strip()
    if re.fullmatch(r"[0-9a-f]{32}", blob_url):       # 자산 id 만 줘도 된다(Git Bash 는 /_blob/... 를 경로로 바꾼다)
        blob_url = "/_blob/" + blob_url
    if not _BLOB_RE.match(blob_url):
        raise ValueError("blob url 은 /_blob/<32자 hex> 형식")
    now = now or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"source": {"kind": "file", "url": blob_url, "name": "artifact_export.json", "format": "json"},
            "updated": {"at": now, "by": "eval_artifact_export.py"}}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="와스크 개선 현황 아티팩트용 요약 JSON")
    ap.add_argument("--eval-root", default=None)
    ap.add_argument("--set", default=None, help="문항 세트(기본 eval_capability.json)")
    ap.add_argument("--out", default=None, help="출력 파일(기본 <평가 루트>/artifact_export.json)")
    ap.add_argument("--db", default=None, help="로컬 DB 경로(기본 eval_common.default_db)")
    ap.add_argument("--patch", default=None, metavar="/_blob/<id>",
                    help="내보내기 대신, 업로드한 파일 url 로 datasets update 본문(artifact_dataset_patch.json)만 쓴다")
    a = ap.parse_args(argv)
    root = C.eval_root(a.eval_root)
    if a.patch:
        out = Path(a.out) if a.out else root / "artifact_dataset_patch.json"
        p = write(dataset_patch(a.patch), out, root)
        print(f"datasets 갱신 본문: {p.name} → {a.patch} (대상: {', '.join(DATASETS)})")
        return 0
    st = C.load_set(a.set)
    obj = build(st, root, Path(a.db) if a.db else None)
    p = write(obj, Path(a.out) if a.out else root / "artifact_export.json", root)
    t = obj["tables"]
    print(f"내보냄: {p.name} (문항 {len(t['questions']['rows'])}, 실행 {len(t['runs']['rows'])}, "
          f"점수 행 {len(t['scores']['rows'])}, DB 표 {len(t['db_tables']['rows'])}, {p.stat().st_size // 1024}KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
