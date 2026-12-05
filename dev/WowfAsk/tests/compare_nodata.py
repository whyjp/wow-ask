"""데이터 애드온 제거 대조 시험: 같은 입력 refs 에 대해 '기준 파이프라인'(기준 커밋)과 '새 파이프라인'(이 브랜치)의 애드온 표시를 비교한다.

- 기준: 서비스 후처리(_apply_local, 슬롯 필터) -> 기준 애드온(--old-ref 의 dev/WowfAsk) + 실제 DB 행으로 만든 WowfAskData
- 새것: 서비스 후처리(_apply_local + _addon_fields) -> 지금 애드온, 데이터 애드온 없음
- 비교: 본문, 말풍선 메타 줄, 버튼마다 툴팁 줄·클릭 호출·안내, 택일 상태(324 가 로그에 있을 때 526), NAMES 내용
- 입력 refs 는 실제 로컬 DB(읽기 전용)의 id 이고, 모델/자동 링크가 내는 모양({k, id, n})이다.

    python -X utf8 dev/WowfAsk/tests/compare_nodata.py --db <local.sqlite> --work <임시 폴더> [--old-ref <커밋>] [--mutate lk|st|alt|coords|src]

--old-ref 기본값은 main 과 HEAD 의 merge-base(이 브랜치가 갈라진 지점)다. 대조는 koKR 만 본다(enUS 는 run_tests 의 localdb_en).

--mutate 는 새 파이프라인에서 해당 보강을 빼 대조가 실패하는지(시험이 그 필드를 실제로 보는지) 확인하는 변이 시험이다.
종료 코드: 기대한 차이(출처 줄) 밖의 차이가 없으면 0, 있으면 1.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tarfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(REPO, "tools", "wowf_ask"))
sys.path.insert(0, os.path.join(REPO, "tools", "wowf_db"))

import run_tests as R  # noqa: E402
from mock_wow import L, U  # noqa: E402
import localdb  # noqa: E402
import service as sv  # noqa: E402

# 표본: 실제 DB id (각 줄 = 확인하려는 경우)
SAMPLE = [
    ("g", 6),       # NPC 한국어 이름 + 좌표
    ("g", 89),      # NPC 한국어 이름, 좌표 없음
    ("g", 219),     # NPC 한국어 이름 없음, 좌표 있음
    ("g", 2870),    # names_ko 표(in_data=0)에도 있으나 엔티티 표에 한국어 이름이 있는 NPC
    ("g", 19199),   # names_ko 표에만 한국어 이름이 있는 NPC(엔티티 표에 없음, 78건 중 하나)
    ("q", 7),       # 퀘스트, 시작 NPC 197
    ("q", 526),     # 택일 324, 시작 NPC 1217
    ("q", 324),     # 택일 526, 시작이 오브젝트
    ("q", 994),     # exclusive_to 는 있으나 목표가 다른 택일(제외돼야 함)
    ("q", 960),     # names_ko 표(in_data=0)에도 있는 퀘스트
    ("q", 9119),    # names_ko 표에만 한국어 이름이 있는 퀘스트(1건)
    ("i", 2589),    # 아이템 한국어 이름
    ("i", 813),     # names_ko 표(in_data=0)에도 있는 아이템
    ("i", 2460),    # names_ko 표에만 이름이 있는 아이템
]
MAP_ONLY = {"k": "g", "id": 240, "map": 1436}   # wowdb 처럼 지도만 있고 x/y 없는 NPC ref
SOURCE_MARK = "자료: "
# 자료 줄만 달라도 되는 항목과 이유(키 → 이유). 새 쪽에만 자료 줄이 있는 차이(source_line_added) 말고는 실패다.
KNOWN_SOURCE_DIFF: dict[str, str] = {}


def export_old_addon(ref: str, dst: str) -> str:
    out = os.path.join(dst, "old_addon")
    shutil.rmtree(out, ignore_errors=True)
    raw = subprocess.run(["git", "-C", REPO, "archive", ref, "dev/WowfAsk"], check=True, capture_output=True).stdout
    with tarfile.open(fileobj=io.BytesIO(raw)) as t:
        t.extractall(out, filter="data")
    return os.path.join(out, "dev", "WowfAsk")


def english_names(db: str) -> dict:
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        out = {}
        for k, table, kind in (("g", "npcs", "npc"), ("q", "quests", "quest"), ("i", "items", "item")):
            for kk, i in SAMPLE:
                if kk != k:
                    continue
                r = con.execute(f"SELECT name_en FROM {table} WHERE id = ?", (i,)).fetchone()
                if not r:
                    r = con.execute("SELECT name_en FROM names_ko WHERE kind = ? AND id = ?", (kind, i)).fetchone()
                out[(k, i)] = (r[0] if r else None) or f"{k}{i}"
        return out
    finally:
        con.close()


def input_refs(db: str) -> list:
    en = english_names(db)
    refs = [{"k": k, "id": i, "n": en[(k, i)]} for k, i in SAMPLE]
    refs.append({**MAP_ONLY, "n": "Marshal Dughan"})
    return refs


def lua(v) -> str:
    if v is None:
        return "nil"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, str):
        return json.dumps(v, ensure_ascii=False)
    if isinstance(v, list):
        return "{" + ", ".join(f"[{j + 1}] = {lua(x)}" for j, x in enumerate(v) if x is not None) + "}"
    raise TypeError(type(v))


def old_data_addon(db: str, ids: dict) -> str:
    """기준 커밋의 데이터 표(build.addon_rows_db 와 같은 행)를 표본 id 만 담아 Lua 로."""
    import build as B  # 무거운 모듈이지만 시험 스크립트에서만 쓴다
    rows = B.addon_rows_db(db)
    sha = sqlite3.connect(f"file:{db}?mode=ro", uri=True).execute("SELECT value FROM meta WHERE key='source_sha'").fetchone()[0]
    parts = []
    for key in ("q", "n", "i"):
        want = ids.get(key, set())
        body = ", ".join(f"[{i}] = {lua(r)}" for i, r in rows[key] if i in want)
        parts.append(f"  {key} = {{ {body} }},")
    return ("WowfAskData = {\n"
            f"  meta = {{ source = 'QuestieDB', source_sha = '{sha}', schema = 1 }}, parts = {{}}, o = {{}}, s = {{}},\n"
            + "\n".join(parts) + "\n}\n")


def service_refs(db: str, refs: list, new: bool, mutate: str | None) -> list:
    s = sv.AskService.__new__(sv.AskService)
    s.local = localdb.LocalDb.open(db)
    s._recs = {"cmp": {"locale": "koKR"}}
    s._say = lambda *a, **k: None
    res = s._apply_local({"refs": [dict(r) for r in refs]}, True, {})
    out = [{a: b for a, b in r.items() if a not in ("ip", "hp", "src")} for r in res["refs"]]   # _finish 의 게임용 필터
    if new:
        out = s._addon_fields(out, "cmp")
        for r in out:     # 변이 시험: 한 가지 보강을 뺀다
            if mutate == "lk":
                r.pop("lk", None)
                if isinstance(r.get("st"), dict):
                    r["st"].pop("lk", None)
            elif mutate == "src":   # 출처 필드(ds, dx)만 뺀다: 자료 줄이 사라져야 한다
                for d in [r, r.get("st") or {}] + list(r.get("alt") or []):
                    d.pop("ds", None)
                    d.pop("dx", None)
            elif mutate in ("st", "alt"):
                r.pop(mutate, None)
            elif mutate == "coords" and r["k"] == "g" and not any(x["k"] == "g" and x["id"] == r["id"] and "x" in x for x in refs):
                for f in ("map", "x", "y"):
                    r.pop(f, None)
    s.local.con.close()
    return out


def collect(name: str, addon: str, refs: list, data_lua: str | None) -> dict:
    R.ADDON = addon
    line = " ".join("{%s:%d}" % (r["k"], r["id"]) for r in refs)
    be = R.Backend(default={"delay": 0.5, "lines": [line], "refs": refs})
    m = R.new_mock(name, be)
    if data_lua:
        d = os.path.join(m.slots_dir, "WowfAskData")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "Data.lua"), "w", encoding="utf-8", newline="\n") as f:
            f.write(data_lua)
    R.boot(m)
    m.slash("")
    R.ask_click(m, "hunt")
    R.wait_idle(m)
    m.advance(1)
    out = {"body": R.bot_body(m), "meta": R.text(R.last_bubble(m, ("bot",)).meta)}
    seen = set()
    for r in refs:
        key = f"{r['k']}{r['id']}"
        if key in seen:
            continue
        seen.add(key)
        c = R.chip_of(m, r["k"], r["id"])
        c._scripts.OnEnter(c)
        out[f"tip:{key}"] = [U(x) for x in m.mock.tt.values()]
        n0 = len(R.calls(m))
        c._scripts.OnClick(c)
        out[f"click:{key}"] = R.calls(m)[n0:] + ["notice:" + (R.ui(m, "notice") or "")]
    # 택일 상태: 324 를 로그에 넣고 526 버튼의 툴팁, 클릭, 아이콘
    m.lua.execute(L("MOCK.logged = { [324] = 4 } C_QuestLog.GetLogIndexForQuestID = function(id) return MOCK.logged[id] end "
                    "C_QuestLog.IsComplete = function(id) return false end C_QuestLog.GetQuestObjectives = function(id) return {} end"))
    R.A(m).OnChatRefsChanged()
    c = R.chip_of(m, "q", 526)
    c._scripts.OnEnter(c)
    out["alt:tip526"] = [U(x) for x in m.mock.tt.values()]
    out["alt:logid526"] = R.A(m).QuestLogId(526)
    out["alt:logid994"] = R.A(m).QuestLogId(994)
    out["alt:icon526"] = U(R.chip_of(m, "q", 526).waTex._texture)
    n0 = len(R.calls(m))
    c._scripts.OnClick(c)
    out["alt:click526"] = R.calls(m)[n0:]
    out["names"] = sorted(";".join(f["payload"] for f in R.names_frames(m)).split(";"))
    out["_errors"] = [x for x in m.errors] if hasattr(m, "errors") else []
    return out


def round_waypoint(v):
    """좌표 정밀도 차이(기준 데이터 표는 소수 둘째 자리, refs 는 첫째 자리)를 지운 값: 웨이포인트 인자를 소수 셋째 자리(지도 0.1%)로."""
    if isinstance(v, str):
        return re.sub(r"(SetUserWaypoint:\d+):([\d.]+):([\d.]+)",
                      lambda mm: f"{mm.group(1)}:{float(mm.group(2)):.2f}:{float(mm.group(3)):.2f}", v)
    if isinstance(v, list):
        return [round_waypoint(x) for x in v]
    return v


def strip_qid(v):
    return re.sub(r" · ID [0-9A-Z]{6}-\d{3}", "", v) if isinstance(v, str) else v


def has_source(v) -> bool:
    if isinstance(v, str):
        return SOURCE_MARK in v
    if isinstance(v, list):
        return any(isinstance(x, str) and SOURCE_MARK in x for x in v)
    return False


def source_labels(v) -> set:
    """자료 줄의 출처 표기 집합(`자료: a, b` -> {a, b})."""
    if isinstance(v, list):
        v = "\n".join(x for x in v if isinstance(x, str))
    out = set()
    for ln in (v if isinstance(v, str) else "").split("\n"):
        if SOURCE_MARK in ln:
            out |= {x.strip() for x in ln.split(SOURCE_MARK, 1)[1].split(",") if x.strip()}
    return out


def strip_source(v):
    """자료 줄(`자료: ...`)을 지운 값(KNOWN_SOURCE_DIFF 항목 판정용)."""
    if isinstance(v, str):
        return "\n".join(x for x in v.split("\n") if SOURCE_MARK not in x).split(" · " + SOURCE_MARK)[0]
    if isinstance(v, list):
        return [strip_source(x) for x in v if not (isinstance(x, str) and x.startswith("line:" + SOURCE_MARK))]
    return v


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--old-ref", default=None, help="기준 애드온 커밋(기본: git merge-base main HEAD)")
    ap.add_argument("--mutate", choices=("lk", "st", "alt", "coords", "src"))
    ap.add_argument("--json", help="결과 저장 경로")
    a = ap.parse_args()
    db = os.path.abspath(a.db).replace("\\", "/")
    os.makedirs(a.work, exist_ok=True)
    R.ARGS = argparse.Namespace(flush_bytes=49152, only=None, keep=None)
    R.ROOT = os.path.join(a.work, "mock")
    os.makedirs(R.ROOT, exist_ok=True)
    ref = a.old_ref or subprocess.run(["git", "-C", REPO, "merge-base", "main", "HEAD"], check=True, capture_output=True,
                                      text=True).stdout.strip()
    old_addon = export_old_addon(ref, a.work)
    refs = input_refs(db)
    old_refs = service_refs(db, refs, new=False, mutate=None)
    new_refs = service_refs(db, refs, new=True, mutate=a.mutate)
    ids = {"q": set(), "n": set(), "i": set()}
    for r in refs:
        ids[{"g": "n"}.get(r["k"], r["k"])].add(r["id"])
    ids["n"] |= {197, 1217, 823, 3692}   # 표본 퀘스트의 시작 NPC
    ids["q"] |= {324, 526, 995}
    new_addon = os.path.join(REPO, "dev", "WowfAsk")
    old = collect("cmp_old", old_addon, old_refs, old_data_addon(db, ids))
    new = collect("cmp_new", new_addon, new_refs, None)
    same, diff, expected, precision, added, widened = [], [], [], [], [], []
    for k in sorted(set(old) | set(new)):
        if k == "_errors":
            continue
        o, n = strip_qid(old.get(k)), strip_qid(new.get(k))     # 질의 ID 는 실행마다 다르다
        if o == n:
            same.append(k)
        elif strip_source(o) == strip_source(n) and not has_source(o) and has_source(n):
            added.append(k)            # 새 동작: 앞 단계가 로컬 DB 값으로 채운 이름·좌표에도 자료 줄(docs/11 19.4)
        elif strip_source(o) == strip_source(n) and has_source(o) and source_labels(o) <= source_labels(n):
            widened.append(k)          # 새 쪽 자료 줄이 기준의 출처를 모두 담고 DB 행 값으로 원천을 더 적는다(docs/11 19.4 표)
        elif strip_source(o) == strip_source(n) and k in KNOWN_SOURCE_DIFF:
            expected.append(k)
        elif round_waypoint(o) == round_waypoint(n):
            precision.append({"key": k, "old": o[0], "new": n[0]})
        else:
            diff.append({"key": k, "old": o, "new": n})
    sizes = {"old_refs_bytes": len(json.dumps(old_refs, ensure_ascii=False).encode()),
             "new_refs_bytes": len(json.dumps(new_refs, ensure_ascii=False).encode())}
    rep = {"old_ref": ref, "mutate": a.mutate, "same": len(same), "source_line_added": added, "source_line_widened": widened, "known_source_line_only": expected, "coord_precision_only": precision,
           "diff": diff, "sizes": sizes,
           "old_names": old["names"], "new_names": new["names"]}
    print(json.dumps({k: v for k, v in rep.items() if k != "diff"}, ensure_ascii=False, indent=1))
    for d in diff:
        print("DIFF", d["key"])
        print("  old:", d["old"])
        print("  new:", d["new"])
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump({**rep, "old_refs": old_refs, "new_refs": new_refs}, f, ensure_ascii=False, indent=1)
    sys.exit(1 if diff else 0)


if __name__ == "__main__":
    main()
