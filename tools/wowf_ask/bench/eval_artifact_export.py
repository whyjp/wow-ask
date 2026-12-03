"""역량 질문 힐클라임 아티팩트(대시보드)가 읽는 요약 JSON 을 만든다. 표준 라이브러리만.

    python -X utf8 tools/wowf_ask/bench/eval_artifact_export.py                  # <평가 루트>/artifact_export.json
    python -X utf8 tools/wowf_ask/bench/eval_artifact_export.py --out <파일>      # 다른 곳에 쓰기

아티팩트를 열 수 있는 사람은 이 파일 전체를 읽을 수 있다. 그래서 필드를 하나씩 골라 담는다(허용 목록):
질문 문구, 범주·난이도·분할, 필요 도구, 검증 항목 설명, 합성 상태 요약(종족/진영/직업/레벨/지역 이름, 개수),
실행 메타(tag, 날짜, 커밋, 개선 내용 note, 평균, 비용, 시간), 문항 점수와 검증 항목 판정(통과/실패 id).
답 원문, 심사 인용·사유, 형식 위반 사유, 오류 원문, 세트의 note/basis, 상태의 note·퀘스트 id, 경로는 넣지 않는다.

채택 판정(이력 표의 '판정'): tag 끝의 -dev / -ho / -holdout 을 떼어 같은 이름끼리 한 개선으로 묶는다.
기준선(eval_score.pick_baseline)에서 출발해 직전 채택과 비교한다. 규칙은 eval_score.adopt_decision 하나를 같이 쓴다:
(A) dev acc +3 이상, holdout acc 유지, dev speed −3 보다 나빠지지 않음, 또는 (B) dev speed +5 이상, dev acc −1 이상,
holdout acc 와 speed 유지. holdout 을 아직 재지 않았으면 판정 대기. acc 가 없는 옛 이력은 총점(dev, holdout)으로 대신한다.
세트 해시·채점기 판·심사 모델이 기준선과 다르면 비교 불가, --ids/--category 실행은 부분 실행으로 판정하지 않는다.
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
import eval_report_html as H  # noqa: E402
import eval_score as SC  # noqa: E402

ADOPT_DEV_GAIN = 3.0
PARTS = ("C", "G", "F", "L", "K")
_GROUP_SUFFIX = re.compile(r"-(dev|ho|holdout)$")

COLUMNS = {
    "info": ["key", "generated_utc", "set_hash", "n_questions", "n_runs", "baseline", "latest", "status"],
    "questions": ["id", "category", "category_full", "difficulty", "split", "question", "needs", "source",
                  "expected_gap", "state", "n_checks"],
    "checks": ["key", "qid", "check_id", "type", "desc"],
    "runs": ["tag", "seq", "group", "utc", "commit", "dirty", "note", "scope", "full_run", "comparable", "n",
             "mean", "dev", "holdout", "answer_usd", "judge_usd", "wall_s", "decision", "decision_reason",
             "invalid", "n_infra", "acc", "dev_acc", "holdout_acc", "speed", "dev_speed", "holdout_speed",
             "remote_mean", "avoidable_remote", "avoidable_ratio", "local_only_ratio", "schema_rejects_mean",
             "cache_hit_mean"],
    "groups": ["key", "tag", "kind", "group", "mean"],
    "scores": ["key", "tag", "qid", "total", "sd", "n", *PARTS, "n_pass", "n_fail", "n_unclear", "failed_run",
               "pass_ids", "fail_ids", "unclear_ids", "infra_error", "acc", "speed", "remote_total", "remote_web",
               "remote_wowdb", "game_rpc", "local_only", "avoidable_remote", "schema_rejects", "turns", "cache_hit_ratio"],
    "check_results": ["key", "tag", "qid", "check_id", "verdict"],
}


def _r(v, nd=1):
    return None if v is None else round(float(v), nd)


def group_of(tag: str) -> str:
    return _GROUP_SUFFIX.sub("", tag or "")


def scope_of(r: dict) -> str:
    if r.get("ids"):
        return "ids"
    if r.get("category"):
        return "category"
    return r.get("split") if r.get("split") in ("dev", "holdout") else "all"


def comparable(r: dict, base: dict | None) -> bool:
    key = ("set_hash", "scorer", "judge_model")
    return base is None or tuple(r.get(k) for k in key) == tuple(base.get(k) for k in key)


def decide(history: list, base: dict | None) -> dict:
    """tag → (판정, 사유). 모듈 설명의 규칙."""
    out: dict = {}
    if base is None:
        return out
    groups: dict = {}
    for r in history:
        groups.setdefault(group_of(r["tag"]), []).append(r)

    def merged(rs: list, fallback: dict | None = None) -> dict:
        """묶음의 각 축 최신 값(없으면 fallback 의 값)."""
        ax = [SC.axes_of(r) for r in rs]
        out_ = {}
        for k in ("dev_acc", "holdout_acc", "dev_speed", "holdout_speed"):
            v = next((a[k] for a in reversed(ax) if a[k] is not None), None)
            out_[k] = v if v is not None or fallback is None else fallback.get(k)
        return out_
    base_group = group_of(base["tag"])
    ref = merged(groups.get(base_group, [base]))   # 기준선 묶음(예: base-01-dev 와 base-01-ho)을 합친 값
    for name, rs in groups.items():
        if name == base_group:
            for r in rs:
                out[r["tag"]] = ("기준선", "")
            continue
        partial = [r for r in rs if not SC.is_full_run(r) and scope_of(r) in ("ids", "category")]
        for r in partial:
            out[r["tag"]] = ("부분 실행", "문항 일부만 돌린 실행은 판정하지 않음")
        rs = [r for r in rs if r not in partial]
        if not rs:
            continue
        if not all(comparable(r, base) for r in rs):
            for r in rs:
                out[r["tag"]] = ("비교 불가", "세트·채점기·심사 모델이 기준선과 다름")
            continue
        cur = merged(rs)
        d = SC.adopt_decision(cur, ref)
        if d[0] == "채택":
            ref = merged(rs, ref)
        for r in rs:
            out[r["tag"]] = d
    return out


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
    for qid, q in (sd.get("questions") or {}).items():
        qid = str(qid)
        rs = [x for x in rows_by_q.get(qid, []) if not x.get("skipped")]
        parts = {p: _r(statistics.fmean(v), 3) if (v := [x["parts"][p] for x in rs
                                                          if isinstance(x.get("parts"), dict)
                                                          and x["parts"].get(p) is not None]) else None
                 for p in PARTS}
        first = next((x for x in rows_by_q.get(qid, []) if x.get("rep", 0) == 0), None) or (rs[0] if rs else {})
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
        scores.append({"key": f"{tag}|{qid}", "tag": tag, "qid": str(qid), "total": None, "sd": None, "n": 0,
                       **{p: None for p in PARTS}, "n_pass": 0, "n_fail": 0, "n_unclear": 0, "failed_run": True,
                       "pass_ids": "", "fail_ids": "", "unclear_ids": "", "infra_error": True,
                       **{k: None for k in ("acc", "speed", "remote_total", "remote_web", "remote_wowdb", "game_rpc",
                                            "local_only", "avoidable_remote", "schema_rejects", "turns", "cache_hit_ratio")}})
    return scores, verdicts


def build(st: dict, root: Path) -> dict:
    history = [r for r in SC.read_history(root) if isinstance(r.get("tag"), str)]
    base = SC.pick_baseline(history)
    decisions = decide(history, base)
    runs, groups, scores, verdicts = [], [], [], []
    for i, r in enumerate(history):
        tag = r["tag"]
        dec = decisions.get(tag, ("", ""))
        runs.append({"tag": tag, "seq": i + 1, "group": group_of(tag), "utc": r.get("utc"),
                     "commit": r.get("commit"), "dirty": bool(r.get("dirty")), "note": str(r.get("note") or "")[:200],
                     "scope": scope_of(r), "full_run": SC.is_full_run(r), "comparable": comparable(r, base),
                     "n": r.get("n"), "mean": _r(r.get("mean")), "dev": _r(r.get("dev")),
                     "holdout": _r(r.get("holdout")), "answer_usd": _r(r.get("answer_usd"), 4),
                     "judge_usd": _r(r.get("judge_usd"), 4),
                     "wall_s": None if r.get("wall_s") is None else int(round(float(r["wall_s"]))),
                     "decision": dec[0], "decision_reason": dec[1],
                     "invalid": bool(r.get("invalid")), "n_infra": int(r.get("n_infra") or 0),
                     **{k: _r(r.get(k), 3 if k.endswith("ratio") or k.endswith("_mean") else 1)
                        for k in ("acc", "dev_acc", "holdout_acc", "speed", "dev_speed", "holdout_speed", "remote_mean",
                                  "avoidable_ratio", "local_only_ratio", "schema_rejects_mean", "cache_hit_mean")},
                     "avoidable_remote": r.get("avoidable_remote")})
        for kind, field in (("category", "by_category"), ("difficulty", "by_difficulty")):
            for k, v in (r.get(field) or {}).items():
                groups.append({"key": f"{tag}|{kind}|{k}", "tag": tag, "kind": kind, "group": str(k), "mean": _r(v)})
        sp = root / tag / "scores.json"
        if sp.is_file():
            try:
                sd = json.loads(sp.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                sd = {}
            s, v = score_tables(tag, sd)
            scores += s
            verdicts += v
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
             "baseline": base["tag"] if base else None, "latest": runs[-1]["tag"] if runs else None,
             "status": "ok" if runs else "measuring"}]
    tables = {"info": info, "questions": questions, "checks": checks, "runs": runs, "groups": groups,
              "scores": scores, "check_results": verdicts}
    code = Path(__file__).read_text(encoding="utf-8")
    meta = [{"label": "eval_artifact_export.py", "value": code, "type": "code", "lang": "python"},
            {"label": "입력", "value": "평가 루트의 history.jsonl, <tag>/scores.json, 문항 세트 " + st["path"].name}]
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
    ap = argparse.ArgumentParser(description="힐클라임 아티팩트용 요약 JSON")
    ap.add_argument("--eval-root", default=None)
    ap.add_argument("--set", default=None, help="문항 세트(기본 eval_capability.json)")
    ap.add_argument("--out", default=None, help="출력 파일(기본 <평가 루트>/artifact_export.json)")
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
    obj = build(st, root)
    p = write(obj, Path(a.out) if a.out else root / "artifact_export.json", root)
    t = obj["tables"]
    print(f"내보냄: {p.name} (문항 {len(t['questions']['rows'])}, 실행 {len(t['runs']['rows'])}, "
          f"점수 행 {len(t['scores']['rows'])}, {p.stat().st_size // 1024}KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
