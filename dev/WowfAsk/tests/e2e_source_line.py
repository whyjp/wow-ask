"""종단 시험: 서비스의 실제 슬롯 기록 경로로 만든 레코드를 애드온 모의에 넣어 `자료:` 줄을 본다. 실제 로컬 DB(읽기 전용)가 필요하다.

경로: Q 프레임 → 서비스 큐 → 러너(가짜 ask_fn)가 wowlocal 도구 결과 이벤트(실제 local_mcp 의 local_npc/local_quest 본문)를 내고
on_lines 로 답 줄을 먼저 보낸다 → 서비스 _on_lines(토큰 확정, 자동 링크, 근거 검증, 슬롯 refs) → 슬롯 Data.lua.
최종 결과의 줄이 같으면 _finish 는 슬롯을 다시 쓰지 않으므로 게임이 보는 것은 이 먼저 쓴 레코드다.
그 Data.lua 를 lupa 로 읽어 refs·lines 를 그대로 애드온 모의에 넣고 말풍선 메타와 버튼 툴팁을 본다.

    python -X utf8 dev/WowfAsk/tests/e2e_source_line.py --db <local.sqlite> --work <임시 폴더> [--mutate svc|addon|finish]

경우:
- kobold: 퀘스트 7 과 NPC 197 토큰, 도구 결과로 확인 → 메타와 두 툴팁에 `자료:`.
- tyrande: NPC 7999 토큰 → 툴팁에 `자료:`.
- other: 게임이 준 이름(NAMES 사전)과 wowdb 좌표만 있는 NPC 197 → `자료:` 줄 없음.
--mutate svc: 서비스 출처 필드(ds, dx)를 뺀다. --mutate addon: 애드온 A.NoteSource 무효.
--mutate finish: 먼저 쓰기 경로를 쓰지 않는다(on_lines 없음, _finish 경로). 이 변이는 통과해야 한다(두 경로가 같은 refs).
종료 코드: 모든 검사 통과 0, 아니면 1.
"""
from __future__ import annotations

import argparse
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(REPO, "tools", "wowf_ask"))

import lupa.lua51 as lua51  # noqa: E402
import run_tests as R  # noqa: E402
from mock_wow import L, U  # noqa: E402
import wask.claude_runner as claude_runner  # noqa: E402
import wask.localdb as localdb  # noqa: E402
import wask.local_mcp as local_mcp  # noqa: E402
import wask.service as sv  # noqa: E402
import wask.wowdb as wd  # noqa: E402
from test_service import BASE_Q, QC, Env, read_slot  # noqa: E402

CASES = {
    "kobold": {"lines": ["{q:7} 는 {g:197} 에게서 받는다"], "tools": [("local_quest", 7), ("local_npc", 197)]},
    "tyrande": {"lines": ["{g:7999} 를 찾아간다"], "tools": [("local_npc", 7999)]},
    "other": {"lines": ["{g:197} 위치"], "tools": []},
}
OTHER_NAME = "게임에서 배운 다른 이름"
OTHER_ENT = {"k": "g", "id": 197, "n": "Marshal McBride", "map": 1429, "x": 50.0, "y": 40.0}


def lua_to_py(v):
    if lua51.lua_type(v) == "table":
        keys = list(v.keys())
        if keys and all(isinstance(k, int) for k in keys):
            return [lua_to_py(v[i]) for i in range(1, len(keys) + 1)]
        return {str(k): lua_to_py(v[k]) for k in keys}
    return v


def slot_record(txt: str) -> dict:
    lua = lua51.LuaRuntime(unpack_returned_tuples=True)
    lua.execute(txt)
    data = lua.globals().WowfAskSlotData
    return lua_to_py(data[next(iter(data.keys()))])


def service_record(db: str, case: str, mutate: str | None) -> dict:
    e = Env()
    try:
        L_ = localdb.LocalDb.open(db)
        srv = local_mcp.LocalServer(db)
        e.svc.local = L_
        e.svc.local_summary = L_.summary()
        e.svc.names = sv.NamesKo(None)
        e.svc.resolver = wd.Resolver(None, wd.EntityCache(None), local=L_)
        e.svc._pass_events = True
        if case == "other":
            e.svc.names.update({"g:197": OTHER_NAME})
        lines = list(CASES[case]["lines"])
        bodies = [(f"mcp__wowlocal__{fn}", getattr(srv, fn)({"id": i})) for fn, i in CASES[case]["tools"]]
        use_lines = mutate != "finish"

        def ask_fn(q, on_event=None, on_lines=None, **_kw):
            for n, (name, body) in enumerate(bodies):
                on_event({"type": "tool_use", "id": f"t{n}", "name": name, "input": "x"})
                on_event({"type": "tool_result", "id": f"t{n}", "name": name, "ok": True, "body": body})
            if on_lines is not None and use_lines:
                on_lines(list(lines), "high", "로컬 DB")
            ents = {"g:197": dict(OTHER_ENT)} if case == "other" else {}
            for name, body in bodies:          # 실제 러너처럼 최종 결과에도 도구 결과 엔티티를 싣는다(같은 규칙)
                claude_runner.harvest_result(name, body, ents)
            return {"ok": True, "lines": list(lines), "conf": "high", "src": "로컬 DB", "timing": {}, "entities": ents}
        e.svc.ask_fn = ask_fn
        e.frame("Q", **{**BASE_Q, "intent": "ask", "locale": "koKR"}, text="질문", qid=f"{QC}-001", slot="1")
        e.settle()
        time.sleep(0.05)
        rec = slot_record(read_slot(e.store.root, 1))
        L_.con.close()
        if mutate == "svc":
            for r in rec.get("refs") or []:
                for d in [r, r.get("st") or {}] + list(r.get("alt") or []):
                    d.pop("ds", None)
                    d.pop("dx", None)
        return rec
    finally:
        e.close()


def render(name: str, rec: dict, mutate: str | None) -> dict:
    refs = rec.get("refs") or []
    be = R.Backend(default={"delay": 0.5, "lines": rec.get("lines") or [], "refs": refs})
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
        if c is None:
            continue
        c._scripts.OnEnter(c)
        out[f"tip:{r['k']}{r['id']}"] = [U(x) for x in m.mock.tt.values()]
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--mutate", choices=("svc", "addon", "finish"))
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
    rec = service_record(db, "kobold", a.mutate)
    by = {f"{r['k']}{r['id']}": r for r in rec.get("refs") or []}
    check("kobold: 슬롯 레코드(게임이 읽는 최종 ok)에 퀘스트 7 과 NPC 197", rec.get("status") == "ok" and "q7" in by and "g197" in by,
          (rec.get("status"), list(by)))
    out = render("e2e_kobold", rec, a.mutate)
    check("kobold: 말풍선 메타 아래 자료 줄", src in out["meta"], out["meta"])
    check("kobold: 치안대장 맥브라이드 툴팁에 자료 줄", any(src in x for x in out.get("tip:g197", [])), out.get("tip:g197"))
    check("kobold: 코볼트 소탕 툴팁에 자료 줄", any(src in x for x in out.get("tip:q7", [])), out.get("tip:q7"))

    rec = service_record(db, "tyrande", a.mutate)
    out = render("e2e_tyrande", rec, a.mutate)
    check("tyrande: NPC 7999 툴팁에 자료 줄", any(src in x for x in out.get("tip:g7999", [])), out.get("tip:g7999"))

    rec = service_record(db, "other", a.mutate)
    out = render("e2e_other", rec, a.mutate)
    g = next((r for r in rec.get("refs") or [] if r["k"] == "g" and r["id"] == 197), {})
    check("other: 게임 이름과 wowdb 좌표에는 출처 필드가 없다", g and not ({"ds", "dx"} & set(g)), g)
    check("other: 자료 줄 없음(메타, 툴팁)", "자료:" not in out["meta"] and not any("자료:" in x for x in out.get("tip:g197", [])),
          (out["meta"], out.get("tip:g197")))

    fails = [l for l, ok in checks if not ok]
    print(f"PASS {len(checks) - len(fails)}/{len(checks)}")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
