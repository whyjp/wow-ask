"""C. 애드온 쪽 정적 분석(인게임 실측 불가). 표준 라이브러리만, 선택 의존성 lupa 가 있으면 Lua 적재 시간도 잰다.

    python -X utf8 tools/wowf_ask/bench/bench_addon.py

- data_addon: dev/WowfAskData 의 Data_*.lua 크기·줄 수·테이블 항목 수(LoD, 첫 LocalDB() 때 1회 적재)
- slots: 슬롯 Data.lua 크기(최종/진행/상한 24KB), 질의당 LoadAddOn 횟수(폴링 스케줄)
- log: 질의 1건이 General.log 에 남기는 바이트(Q 프레임 + pump 14×3900)
- savedvars: WowfAskDB 합성(스레드 10 × 턴 10, 계약 상한) 직렬화 크기(WoW SavedVariables 와 비슷한 Lua 테이블 문법)
- lupa: 있으면 Lua 5.1 로 Data_*.lua 를 실행해 적재 시간 측정, 없으면 skipped
읽기만 한다(dev/ 아래는 읽기 전용). 결과 파일만 --out 에 쓴다.
"""
from __future__ import annotations

import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _common as C  # noqa: E402

import service  # noqa: E402
from slots import render_data, fit_record, DATA_MAX_BYTES  # noqa: E402

DATA = C.REPO / "dev" / "WowfAskData"
ADDON = C.REPO / "dev" / "WowfAsk"


def lua_val(v, ind=0) -> str:
    pad = "\t" * (ind + 1)
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, str):
        return '"' + v.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'
    if isinstance(v, list):
        return "{\n" + "".join(f"{pad}{lua_val(x, ind + 1)}, -- [{i + 1}]\n" for i, x in enumerate(v)) + "\t" * ind + "}"
    if isinstance(v, dict):
        return "{\n" + "".join(f'{pad}["{k}"] = {lua_val(x, ind + 1)},\n' for k, x in v.items()) + "\t" * ind + "}"
    return "nil"


def b_data_addon() -> dict:
    files = {}
    total = 0
    for p in sorted(DATA.glob("Data*.lua")):
        b = p.read_bytes()
        total += len(b)
        files[p.name] = {"bytes": len(b), "lines": b.count(b"\n"), "entries": len(re.findall(rb"^\[\d+\]=", b, re.M))}
    toc = (DATA / "WowfAskData.toc").read_text(encoding="utf-8")
    return {"files": files, "total_bytes": total, "load_on_demand": "LoadOnDemand: 1" in toc,
            "entries_total": sum(f["entries"] for f in files.values()),
            "load_trigger": "Chat/Refs.lua A.LoadLocalDB(): 첫 LocalDB() 호출 때 1회(refs 렌더·이름 표시). 실패해도 기존 경로 [관찰]",
            "estimate": "[추정] Lua 5.1 파서·테이블 생성 기준 수십~200ms 한 번 프레임 정지, Lua 메모리 수 MB~10MB. 인게임 실측 [미검증]"}


def b_slots() -> dict:
    lines = [("가" * 60) + f" 줄 {i}" for i in range(16)]
    final = {"status": "ok", "qid": "ABCDEFGH-12", "intent": "ask", "cached": False, "t": 1796240000, "ms": 21000,
             "lines": lines[:8], "src": "로컬 DB", "conf": "high",
             "refs": [{"k": "g", "id": 1000 + i, "n": f"NPC {i}", "ko": f"엔피시 {i}", "map": 1429, "x": 42.5, "y": 65.1}
                      for i in range(16)]}
    big = dict(final, lines=[("나" * 230) for _ in range(16)])
    polls = [2]
    t = 2
    while t < 300:
        t += 4 if t < 60 else 8
        polls.append(min(t, 300))
    return {"final_typical_bytes": len(render_data(1, fit_record(1, final)).encode("utf-8")),
            "final_max_bytes": len(render_data(1, fit_record(1, big)).encode("utf-8")), "cap_bytes": DATA_MAX_BYTES,
            "poll_schedule_s": polls[:20], "polls_until_20s": sum(1 for x in polls if x <= 20),
            "polls_until_40s": sum(1 for x in polls if x <= 40), "slots_total": 256,
            "queries_per_session_at_40s": 256 // max(1, sum(1 for x in polls if x <= 40)),
            "expected_visibility_wait_s": {"before_60s": 2.0, "after_60s": 4.0,
                                           "basis": "응답이 폴링 간격 안 임의 시점에 써진다고 보면 평균 대기 = 간격/2 [추정]"}}


def b_log() -> dict:
    q = service.encode_frame("ABCDEFGH", 12, "Q", {"qid": "ABCDEFGH-12", "intent": "ask", "text": "가" * 60,
                                                   "race": "Human", "faction": "Alliance", "class": "MAGE",
                                                   "level": "25", "locale": "koKR", "slot": "1", "quests": "x" * 300})
    pump = 14 * (len("WFA|1|ABCDEFGH|13|PUMP|") + 3900)
    return {"q_frame_bytes": len(q.encode("utf-8")), "pump_bytes_per_frame": pump,
            "per_query_log_bytes": len(q.encode("utf-8")) + pump,
            "note": "pump(14줄×3900B)는 C_Log 버퍼(약 50KB)를 비우려는 장치 [관찰: Core/Core.lua A.PUMP_LINES/A.PUMP_LEN, 계약 2절]. "
                    "STATE 묶음마다 pump 1회 추가. 백엔드 tail 은 증가분만 읽어 로그 크기와 무관(bench_service.tail)"}


def b_savedvars() -> dict:
    # 답 줄 합 2,880B ≤ 3KB, 질문 200B, refs 8 (계약 24.2 상한 근처)
    turn = {"q": "가" * 66, "lines": ["나" * 160] * 6,
            "refs": [{"k": "g", "id": 1234, "n": "이름", "map": 1429, "x": 42.5, "y": 65.1}] * 8,
            "conf": "high", "src": "로컬 DB",
            "ts": 1796240000, "qid": "ABCDEFGH-12"}
    th = {"id": "ab12cd34", "title": "제목" * 6, "created": 1796240000, "updated": 1796240000, "unread": False,
          "turns": [turn] * 10}
    db = {"global": {"settings": {"collect": True, "rpc": True, "w": 520, "h": 600}},
          "threads": {f"{i:08x}": th for i in range(10)}, "order": [f"{i:08x}" for i in range(10)],
          "chars": {"00000000": {"state": {"zone": "x"}}}}
    s = "WowfAskDB = " + lua_val(db) + "\n"
    one = lua_val(th)
    return {"wowfaskdb_10x10_bytes": len(s.encode("utf-8")), "thread_bytes": len(one.encode("utf-8")),
            "contract_caps": {"turn_lines_bytes": 3072, "refs_per_turn": 8, "thread_bytes": 40 * 1024, "total_bytes": 400 * 1024},
            "note": "SavedVariables 는 로그아웃/리로드 때 쓰고 로그인 때 실행(파싱)한다. 이 크기는 계약 상한 근처의 합성 최악값 [추정]"}


def b_lupa() -> dict:
    try:
        import lupa.lua51 as L  # noqa: F401
    except ImportError:
        return {"skipped": "lupa 미설치(설치 금지). Lua 적재 시간은 [미검증]"}
    import lupa.lua51 as L
    out = {}
    for p in sorted(DATA.glob("Data_*.lua")):
        lua = L.LuaRuntime()
        src = p.read_text(encoding="utf-8")
        t0 = time.perf_counter()
        lua.execute(src)
        out[p.name] = round((time.perf_counter() - t0) * 1000, 1)
    return {"exec_ms": out}


def main(argv=None) -> int:
    ap = C.arg_parser("C. 애드온 정적 분석")
    a = ap.parse_args(argv)
    res = {"data_addon": b_data_addon(), "slots": b_slots(), "log": b_log(), "savedvars": b_savedvars(),
           "lupa": b_lupa(), "addon_lua_bytes": {p.relative_to(ADDON).as_posix(): p.stat().st_size for p in sorted(ADDON.rglob("*.lua")) if "tests" not in p.relative_to(ADDON).parts}}
    p = C.save("addon", {"results": res}, Path(a.out))
    print(f"[bench_addon] → {C.rel(p)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
