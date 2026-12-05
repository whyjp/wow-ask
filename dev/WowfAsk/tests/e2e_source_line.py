"""종단 시험: 서비스의 실제 refs 생성 경로(_finalize: 이름 해석, _apply_local, 자동 링크 → _addon_fields → 게임용 필터)로
만든 refs 를 애드온 모의에 그대로 먹여 `자료:` 줄이 나오는지 본다. 실제 로컬 DB(읽기 전용)가 있어야 한다.

    python -X utf8 dev/WowfAsk/tests/e2e_source_line.py --db <local.sqlite> --work <임시 폴더> [--mutate svc|addon]

경우:
- kobold: 모델이 쓴 이름 토큰(퀘스트 7, NPC 197). 앞 단계가 로컬 DB 로 ko·좌표를 채운다 → 말풍선 메타와 NPC·퀘스트 툴팁에 `자료:`.
- tyrande: NPC 7999 이름 토큰 → NPC 툴팁에 `자료:`.
- other: 게임이 준 이름(NAMES 사전)과 wowdb 좌표만 있는 NPC 197 → `자료:` 줄 없음.
--mutate svc 는 서비스 출처 필드(ds, dx)를 빼고, --mutate addon 은 애드온 A.NoteSource 를 무효로 만든다. 둘 다 실패해야 한다.
종료 코드: 모든 검사 통과 0, 아니면 1.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(REPO, "tools", "wowf_ask"))

import run_tests as R  # noqa: E402
from mock_wow import L, U  # noqa: E402
import localdb  # noqa: E402
import service as sv  # noqa: E402
import wowdb as wd  # noqa: E402
from test_service import BASE_Q, Env  # noqa: E402

CASES = {
    "kobold": {"lines": ["{q:Kobold Camp Cleanup} 는 {g:Marshal McBride} 에게서 받는다"], "entities": {}},
    "tyrande": {"lines": ["{g:Tyrande Whisperwind} 를 찾아간다"], "entities": {}},
    "other": {"lines": ["{g:197} 위치"], "entities": {"g:197": {"k": "g", "id": 197, "n": "Marshal McBride", "map": 1429,
                                                               "x": 50.0, "y": 40.0}}},
}
OTHER_NAME = "게임에서 배운 다른 이름"


def service_refs(db: str, case: str, mutate: str | None) -> list:
    e = Env()
    try:
        L_ = localdb.LocalDb.open(db)
        e.svc.local = L_
        e.svc.local_summary = L_.summary()
        e.svc.names = sv.NamesKo(None)
        e.svc.resolver = wd.Resolver(None, wd.EntityCache(None), local=L_)   # 실제 이름 해석기(로컬 DB 먼저, remote=False)
        if case == "other":
            e.svc.names.update({"g:197": OTHER_NAME})
        q = {**BASE_Q, "intent": "ask", "text": "x", "locale": "koKR", "meta": {}}
        res = e.svc._finalize({"ok": True, "conf": "mid", **json.loads(json.dumps(CASES[case]))}, q, None, remote=False)
        e.svc._recs["e2e"] = {"locale": "koKR"}
        refs = e.svc._addon_fields([{a: b for a, b in r.items() if a not in ("ip", "hp", "src")} for r in res["refs"]], "e2e")
        if mutate == "svc":
            for r in refs:
                for d in [r, r.get("st") or {}] + list(r.get("alt") or []):
                    d.pop("ds", None)
                    d.pop("dx", None)
        L_.con.close()
        return refs, res["lines"]
    finally:
        e.close()


def render(name: str, refs: list, lines: list, mutate: str | None) -> dict:
    be = R.Backend(default={"delay": 0.5, "lines": lines, "refs": refs})
    m = R.new_mock(name, be)
    R.boot(m)
    if mutate == "addon":
        m.lua.execute(L("WowfAsk.NoteSource = function() end"))
    m.slash("")
    R.ask_click(m, "hunt")
    R.wait_idle(m)
    m.advance(1)
    out = {"meta": R.text(R.last_bubble(m, ("bot",)).meta)}
    for r in refs:
        c = R.chip_of(m, r["k"], r["id"])
        c._scripts.OnEnter(c)
        out[f"tip:{r['k']}{r['id']}"] = [U(x) for x in m.mock.tt.values()]
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--mutate", choices=("svc", "addon"))
    a = ap.parse_args()
    db = os.path.abspath(a.db).replace("\\", "/")
    R.ARGS = argparse.Namespace(flush_bytes=49152, only=None, keep=None)
    R.ROOT = os.path.join(a.work, "e2e_mock")
    os.makedirs(R.ROOT, exist_ok=True)
    checks = []

    def check(label, ok, detail=""):
        checks.append((label, bool(ok)))
        print(("[ok  ] " if ok else "[FAIL] ") + label + ("" if ok else "  -- " + str(detail)[:300]))

    src = "자료: " + localdb.LocalDb.open(db).base_source()
    refs, lines = service_refs(db, "kobold", a.mutate)
    by = {f"{r['k']}{r['id']}": r for r in refs}
    check("kobold: 서비스 refs 에 퀘스트 7 과 NPC 197 이 있다", "q7" in by and "g197" in by, list(by))
    out = render("e2e_kobold", refs, lines, a.mutate)
    check("kobold: 말풍선 메타 아래 자료 줄", src in out["meta"], out["meta"])
    check("kobold: 치안대장 맥브라이드 툴팁에 자료 줄", any(src in x for x in out.get("tip:g197", [])), out.get("tip:g197"))
    check("kobold: 코볼트 소탕 툴팁에 자료 줄(시작 NPC 위치 포함)", any(src in x for x in out.get("tip:q7", [])), out.get("tip:q7"))

    refs, lines = service_refs(db, "tyrande", a.mutate)
    out = render("e2e_tyrande", refs, lines, a.mutate)
    check("tyrande: NPC 7999 툴팁에 자료 줄", any(src in x for x in out.get("tip:g7999", [])), out.get("tip:g7999"))

    refs, lines = service_refs(db, "other", a.mutate)
    out = render("e2e_other", refs, lines, a.mutate)
    g = next((r for r in refs if r["k"] == "g" and r["id"] == 197), {})
    check("other: 게임 이름과 wowdb 좌표에는 출처 필드가 없다", not ({"ds", "dx"} & set(g)), g)
    check("other: 자료 줄 없음(메타, 툴팁)", "자료:" not in out["meta"] and not any("자료:" in x for x in out.get("tip:g197", [])),
          (out["meta"], out.get("tip:g197")))

    fails = [l for l, ok in checks if not ok]
    print(f"PASS {len(checks) - len(fails)}/{len(checks)}")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
