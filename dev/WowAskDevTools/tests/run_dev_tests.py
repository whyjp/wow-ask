"""개발 전용 애드온 WowAskDevTools 오프라인 시험 (로컬 디버그, 배포하지 않음. docs/14 43.7).
배포 애드온 시험 하네스(dev/WowAsk/tests)를 그대로 쓰고, 두 애드온을 같은 mock 세계에 로드한다.
python -X utf8 dev/WowAskDevTools/tests/run_dev_tests.py [--only npc_names] [--only dev_off] [--only warm_confirm|warm_run|warm_safety|warm_probe|warm_svc_batch|warm_svc_frames|warm_svc_gate|warm_svc_isolation|warm_roundtrip]
"""
from __future__ import annotations

import io
import json
import os
import re
import shutil
import sys
import time
from pathlib import Path
from unittest import mock as umock

HERE = os.path.dirname(os.path.abspath(__file__))
DEV_ADDON = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(os.path.dirname(DEV_ADDON), "WowAsk", "tests"))

import run_tests as R  # noqa: E402
from run_tests import (A, Backend, L, U, check, common, frames, new_mock, qs_frames, wait_idle)  # noqa: E402,F401


def sv_source(m):
    """배포 애드온의 SavedVariables 와 개발 애드온의 WowAskDevToolsDB 를 함께 직렬화한다."""
    out = R.sv_source(m)
    if m.g.WowAskDevToolsDB is not None:
        db = m.g.WowAskDB
        m.g.WowAskDB = m.g.WowAskDevToolsDB      # 같은 직렬화를 쓰려고 잠시 바꿔 끼운다
        try:
            out += R.sv_source(m).replace("WowAskDB = ", "WowAskDevToolsDB = ", 1)
        finally:
            m.g.WowAskDB = db
    return out


def sc_dev_toc():
    print("[dev_toc] 개발 애드온 TOC: WowAsk-dev·WowAsk 뒤에 로드(선택 의존), 자체 SavedVariables, 배포하지 않음 표시")
    with open(os.path.join(DEV_ADDON, "WowAskDevTools.toc"), encoding="utf-8") as f:
        dtoc = f.read()
    check("dev_toc: OptionalDeps WowAsk-dev, WowAsk, SavedVariables WowAskDevToolsDB, 로컬 디버그 표시",
          "## OptionalDeps: WowAsk-dev, WowAsk\n" in dtoc and "## Dependencies" not in dtoc and "## SavedVariables: WowAskDevToolsDB" in dtoc and "local debug" in dtoc)


def sc_dev_off():
    print("[dev_off] 개발 애드온을 로드했지만 켜지 않음: CP 는 배포 애드온만일 때와 같다")
    be3 = Backend(default={"delay": 3.0})
    be3.collect = lambda fl: {"status": "idle", "again": 0}
    m3 = new_mock("dev_off", be3, collect_poll=True, extra_addons=[DEV_ADDON])
    m3.boot()
    m3.advance(16)
    cps3 = frames(m3, "CP")
    check("dev_off: 개발 애드온 로드 + 꺼짐 -> CP 필드 정확히 cpid, slot, cv=1",
          cps3 and all(re.fullmatch(r"cpid=[^;]+;slot=\d+;cv=1", f["payload"]) for f in cps3), str([f["payload"] for f in cps3]))
    m3.slash("npc")
    check("dev_off: npc 명령은 개발 애드온이 받음([dev] 줄)", any("[dev]" in c for c in m3.chat[-2:]), str(m3.chat[-2:]))
    m3.slash("status")
    check("dev_off: 다른 명령은 와스크 그대로", "[dev]" not in m3.chat[-1], str(m3.chat[-1:]))
    common("dev_off", m3)
    # 제목 수집을 끈 배포 설정 + 개발 애드온 꺼짐 -> CP 없음(배포 애드온만일 때와 같다)
    be4 = Backend(default={"delay": 3.0})
    be4.collect = lambda fl: {"status": "idle", "again": 0}
    m4 = new_mock("dev_off_collect_off", be4, collect_poll=True, extra_addons=[DEV_ADDON])
    m4.boot("WowAskDB = { state = { collect = false } }")
    m4.advance(16)
    check("dev_off: 제목 수집 꺼짐 + 개발 애드온 꺼짐 -> CP 없음", not frames(m4, "CP"), str(be4.cp))
    common("dev_off_collect_off", m4)


# ---------------------------------------------------------------------------- NPC 한국어 이름 수집 (계약 43절, 개발 전용 애드온 dev/WowAskDevTools)


def D(m):
    return m.g.WowAskDevTools


NPCN_LUA = r"""
local names = { [501] = "가로수 경비병", [502] = "늦게 오는 상인", [503] = "아주 긴 이름을 가진 엔피씨 하나 둘 셋 넷 다섯 여섯 일곱 여덟 아홉 열 열하나",
                [504] = "알 수 없음", [505] = "English Only", [507] = "세미콜론;이퀄=파이프|이름", [508] = "두 번째 묶음 이름" }
for i = 0, 19 do names[600 + i] = "대량 엔피씨 " .. i end
for id, n in pairs(MOCK.npcKo) do if names[id] == nil then names[id] = n end end
-- 툴팁이 id 로 이름을 읽을 때마다 센다(MOCK.npcCalls). MOCK.npcDelay[id] = k 면 처음 k 번은 빈 이름(서버 조회 대기 흉내)
MOCK.npcCalls, MOCK.npcDelay = {}, { [502] = 1 }        -- 502: 첫 조회는 빈 이름, 두 번째에 도착
MOCK.npcKo = setmetatable({}, { __index = function(_, id)
  if type(id) ~= "number" then return nil end
  MOCK.npcCalls[id] = (MOCK.npcCalls[id] or 0) + 1
  local d = MOCK.npcDelay[id]
  if d and MOCK.npcCalls[id] <= d then return nil end
  return names[id]
end })
NPCN_TICKS = { max = 0, n = 0 }
local origStep = WowAskDevTools.NpcNamesStep
WowAskDevTools.NpcNamesStep = function()
  local before = #(MOCK.scanLinks or {})
  origStep()
  local d = #(MOCK.scanLinks or {}) - before
  NPCN_TICKS.n = NPCN_TICKS.n + 1
  if d > NPCN_TICKS.max then NPCN_TICKS.max = d end
end
NPCN_G0 = {}
for k in pairs(_G) do NPCN_G0[k] = true end
"""


def npcn_mock(name, ids_batches):
    """CP 에 nn=1 이 있으면 ids 묶음을 차례로 준다. 없으면 idle. 묶음이 다 떨어지면 idle nnd=1."""
    state = {"i": 0}

    def reply(fl):
        if fl.get("nn") != "1":
            return {"status": "idle", "again": 0}
        if state["i"] >= len(ids_batches):
            return {"status": "idle", "again": 0, "nnd": 1}
        ids = ids_batches[state["i"]]
        state["i"] += 1
        more = 1 if state["i"] < len(ids_batches) else 0
        left = sum(len(b) for b in ids_batches[state["i"]:])
        return {"status": "collect", "cid": f"nn00000{state['i']}", "kind": "npc_names", "ids": ids, "more": more, "left": left}
    be = Backend(default={"delay": 3.0})
    be.collect = reply
    m = new_mock(name, be, collect_poll=True, extra_addons=[DEV_ADDON])
    m.boot()
    m.lua.execute(L(NPCN_LUA))
    return m, be


def npc_links(m):
    return [U(x) for x in m.to_py(m.mock.scanLinks).values()] if m.mock.scanLinks else []


def npc_names_sent(m, cid=None):
    out = {}
    for f in frames(m, "NAMES"):
        fl = f["fields"]
        if "nc" in fl and (cid is None or fl["nc"] == cid):
            out.update({int(k[1:]): v for k, v in fl.items() if k.startswith("g")})
    return out


def sc_npc_names():
    print("[npc_names] NPC 이름 수집: 승인 없이는 동작 안 함, 묶음 처리, 재시도, 틱당 상한, 중지·재개, 전투·질문 중 정지")
    batch1 = [501, 502, 503, 504, 505, 506, 507]
    batch2 = [501, 508]                     # 501 은 이미 보낸 id: 서비스가 다시 주면 다시 조회한다(건너뛰지 않음)
    m, be = npcn_mock("npc_names", [batch1, batch2])
    # ---- 승인 전: 자동 CP 에 nn 없음, npc 레코드를 받아도 거부(off), 툴팁 조회 없음
    m.advance(16)
    cps = be.cp
    check("npc_names: 승인 전 자동 CP 에 nn 없음", cps and all("nn" not in c for c in cps), str(cps))
    A(m).CollectStart(m.lua.table_from({"status": "collect", "cid": "nnoff001", "kind": "npc_names",
                                         "ids": m.lua.table_from([501])}))
    m.advance(1)
    d = [q for q in qs_frames(m, "done") if q.get("cid") == "nnoff001"]
    check("npc_names: 승인 전 npc 레코드는 done why=off, 툴팁 조회 없음", d and d[0].get("why") == "off" and not npc_links(m), str(d))
    m.slash("npc yes")
    check("npc_names: start 없이 yes 는 켜지 않음", not D(m).NpcNamesEnabled())
    m.slash("npc start")
    check("npc_names: start 는 안내만(아직 꺼짐), 안내에 'NPC 이름 말고는' 문구",
          not D(m).NpcNamesEnabled() and any("NPC 이름 말고는" in c for c in m.chat), str(m.chat[-2:]))
    m.advance(61)
    m.slash("npc yes")
    check("npc_names: 60초 지난 yes 는 무효", not D(m).NpcNamesEnabled())
    # ---- 승인: start → yes
    m.slash("npc start")
    n_cp = len(be.cp)
    m.slash("npc yes")
    check("npc_names: yes 뒤 켜짐(저장), 바로 CP nn=1", D(m).NpcNamesEnabled() and m.to_py(m.g.WowAskDevToolsDB).get("npcNames") is True
          and len(be.cp) == n_cp + 1 and be.cp[-1].get("nn") == "1", str(be.cp[-1:]))
    m.run_until(lambda mm: any(q.get("cid") == "nn000001" for q in qs_frames(mm, "done")), 120)
    d1 = [q for q in qs_frames(m, "done") if q.get("cid") == "nn000001"][0]
    sent = npc_names_sent(m, "nn000001")
    check("npc_names: 이름 501, 지연 502 를 보냄", sent.get(501) == "가로수 경비병" and sent.get(502) == "늦게 오는 상인", str(sent))
    check("npc_names: 긴 이름(503)·자리표시(504)·영어(505)·없음(506)·기호와 | 가 든 이름(507)은 보내지 않음",
          not ({503, 504, 505, 506, 507} & set(sent)), str(sent))
    calls = m.to_py(m.mock.npcCalls)
    check("npc_names: 지연 502 는 2회, 없는 506·자리표시 504·영어 505 는 3회, 긴 503·마크업 507 은 1회 조회",
          calls.get(502) == 2 and calls.get(506) == 3 and calls.get(504) == 3 and calls.get(505) == 3 and calls.get(503) == 1
          and calls.get(507) == 1, str(calls))
    check("npc_names: done why=done, names=2, fail=5, skip=0", (d1.get("why"), d1.get("names"), d1.get("fail"), d1.get("skip")) == ("done", "2", "5", "0"), str(d1))
    nf = [f for f in frames(m, "NAMES") if f["fields"].get("nc") == "nn000001"]
    check("npc_names: NAMES 프레임 수 = done fr, 프레임당 이름 8개 이하, nc 가 첫 필드",
          len(nf) == int(d1.get("fr", -1)) and all(len(f["fields"]) <= 9 for f in nf) and all(f["payload"].startswith("nc=") for f in nf), str(len(nf)))
    check("npc_names: 툴팁 링크 형식 unit:Creature-0-0-0-0-<id>-0", all(re.fullmatch(r"unit:Creature-0-0-0-0-\d+-0", x) for x in npc_links(m)))
    check("npc_names: 틱당 조회 2회 이하(기본 rate)", 0 < m.to_py(m.g.NPCN_TICKS)["max"] <= 2, str(m.to_py(m.g.NPCN_TICKS)))
    st = [q for q in qs_frames(m, "start") if q.get("cid") == "nn000001"]
    check("npc_names: QS start ids=7", st and st[0].get("ids") == "7", str(st))
    # ---- more=1 이라 3초 뒤 다음 묶음: 서비스가 다시 준 501 도 조회해 보낸다(skip 없음. 서비스는 받은 id 를 다시 주지 않는다)
    c501 = calls.get(501)
    m.run_until(lambda mm: any(q.get("cid") == "nn000002" for q in qs_frames(mm, "done")), 60)
    d2 = [q for q in qs_frames(m, "done") if q.get("cid") == "nn000002"][0]
    check("npc_names: 두 번째 묶음 자동 이어받기, 다시 준 501 도 조회(skip=0), 501·508 보냄",
          d2.get("skip") == "0" and d2.get("names") == "2" and m.to_py(m.mock.npcCalls).get(501) == c501 + 1
          and npc_names_sent(m, "nn000002") == {501: "가로수 경비병", 508: "두 번째 묶음 이름"}, str(d2))
    check("npc_names: 마지막 묶음(more=0) 뒤에는 CP 를 더 보내지 않음", be.cp[-1].get("nn") == "1" and len([c for c in be.cp if c.get("nn") == "1"]) == 2)
    # ---- 수집 프레임 뒤에는 pump 를 쌓인 바이트로만(프레임마다 아님)
    fr = frames(m)
    after = [fr[i + 1]["kind"] for i, f in enumerate(fr[:-1]) if f["kind"] == "NAMES" and "nc" in f["fields"]]
    check("npc_names: NAMES(nc) 바로 뒤에 pump 없음(12000바이트 전에는 묶음 끝·일시 중지 때만)", after and "PUMP" not in after, str(after))
    newg = sorted(k for k in m.to_py(m.lua.eval("function() local o={} for k in pairs(_G) do if not NPCN_G0[k] then o[#o+1]=k end end return o end")()).values())
    check("npc_names: 새 전역은 스캔 툴팁 두 개뿐", set(map(U, newg)) <= {"WowAskNpcScanTip", "WowAskNpcScanTipTextLeft1", "WowAskSlotData"}, str(newg))
    common("npc_names", m)
    # ---- 백엔드에 남은 대상이 없으면(nnd=1) 끔
    A(m).CollectPoll("npc")
    m.advance(6)
    check("npc_names: idle nnd=1 응답이면 수집 꺼짐", not D(m).NpcNamesEnabled() and any("마쳤습니다" in c for c in m.chat), str(m.chat[-2:]))

    # ---- 중지·재개, 전투·질문 중 정지, 리로드
    big = list(range(600, 620))
    m2, be2 = npcn_mock("npc_names_pause", [big, [610, 611]])
    m2.advance(10)                          # 월드 진입 뒤 8초 대기(loading)가 지난 뒤
    m2.slash("npc rate 1")
    m2.slash("npc start")
    m2.slash("npc yes")
    m2.run_until(lambda mm: D(mm).NpcNamesBusy(), 30)
    m2.advance(1.0)
    check("npc_names: rate 1 이면 틱당 1회", m2.to_py(m2.g.NPCN_TICKS)["max"] == 1, str(m2.to_py(m2.g.NPCN_TICKS)))
    m2.mock.combat = True
    m2.advance(0.5)
    c0 = len(npc_links(m2))
    m2.advance(5)
    check("npc_names: 전투 중 조회 없음, pause why=combat", len(npc_links(m2)) == c0
          and [q.get("why") for q in qs_frames(m2, "pause")] == ["combat"], str(qs_frames(m2, "pause")))
    m2.mock.combat = False
    m2.advance(1)
    check("npc_names: 전투 끝나면 resume 후 조회 재개", len(qs_frames(m2, "resume")) == 1 and len(npc_links(m2)) > c0)
    A(m2).Ask("ask", L("수집 중 질문"))
    m2.advance(0.6)
    c1 = len(npc_links(m2))
    m2.advance(2)
    check("npc_names: 질문 중 조회 없음, pause why=query", len(npc_links(m2)) == c1 and "query" in [q.get("why") for q in qs_frames(m2, "pause")])
    wait_idle(m2, 90)
    m2.slash("npc stop")
    c2 = len(npc_links(m2))
    m2.advance(5)
    d = qs_frames(m2, "done")
    check("npc_names: stop 이면 done why=off, 꺼짐, 그 뒤 조회 없음", d and d[-1].get("why") == "off" and not D(m2).NpcNamesEnabled()
          and len(npc_links(m2)) == c2, str(d[-1:]))
    sent_before = set(npc_names_sent(m2))
    check("npc_names: 중지 전까지 받은 이름은 보냄(멈춘 묶음의 일부)", sent_before and sent_before < set(big), str(sorted(sent_before)))
    # 재개: start → yes 로 다시 켜면 백엔드가 남은 id 를 준다(여기서는 두 번째 묶음)
    m2.slash("npc start")
    m2.slash("npc yes")
    m2.run_until(lambda mm: any(q.get("cid") == "nn000002" for q in qs_frames(mm, "done")), 60)
    check("npc_names: 다시 켜면 다음 묶음을 받아 이어감",
          any(q.get("cid") == "nn000002" and q.get("why") == "done" for q in qs_frames(m2, "done")))
    common("npc_names_pause", m2)
    # 리로드: 켜 둔 설정은 저장되고, 새 세션의 자동 CP 에 nn=1 이 실린다
    m3, be3 = npcn_mock("npc_names_reload", [[612]])
    m3.slash("npc start")
    m3.slash("npc yes")
    m3.run_until(lambda mm: any(q.get("why") == "done" for q in qs_frames(mm, "done")), 60)
    m3.slash("npc start")
    sv = sv_source(m3)
    m4 = new_mock("npc_names_reload", be3, keep_work=True, slots=False, collect_poll=True, extra_addons=[DEV_ADDON])
    be3.collect = lambda fl: {"status": "idle", "again": 0}
    m4.boot(sv)
    m4.advance(16)
    check("npc_names: /reload 뒤에도 켜짐 유지, 자동 CP 에 nn=1", D(m4).NpcNamesEnabled() and be3.cp and be3.cp[-1].get("nn") == "1", str(be3.cp[-1:]))
    check("npc_names: /reload 뒤 진행 중 묶음 없음(백엔드가 남은 id 를 다시 준다)", not D(m4).NpcNamesBusy())
    common("npc_names_reload", m4)

    # ---- 검증: 형식이 틀린 묶음은 거부(bad), 조회 없음. 501개는 거부, 500개는 시작
    m5, be5 = npcn_mock("npc_names_bad", [])
    m5.slash("npc start")
    m5.slash("npc yes")
    m5.advance(5)
    for tag, ids in (("비어 있음", []), ("0", [0]), ("소수", [1.5]), ("501개", list(range(1, 502))), ("범위 밖", [100000000])):
        c = len(npc_links(m5))
        A(m5).CollectStart(m5.lua.table_from({"status": "collect", "cid": "nnbad001", "kind": "npc_names", "ids": m5.lua.table_from(ids)}))
        m5.advance(1)
        d = qs_frames(m5, "done")
        check(f"npc_names: 거부({tag}) done why=bad, 조회 없음", d and d[-1].get("why") == "bad" and len(npc_links(m5)) == c, str(d[-1:]))
    A(m5).CollectStart(m5.lua.table_from({"status": "collect", "cid": "nnok0001", "kind": "npc_names", "ids": m5.lua.table_from(list(range(1, 501)))}))
    check("npc_names: 500개는 시작", D(m5).NpcNamesBusy())
    m5.slash("npc stop")
    # 툴팁을 만들 수 없으면 묶음만 끝냄(why=api), 오류 없음
    m5.lua.execute(L("WowAskDevTools.npcn.tip = nil; local cf = CreateFrame; CreateFrame = function(t, ...) if t == 'GameTooltip' then return nil end return cf(t, ...) end"))
    m5.slash("npc start")
    m5.slash("npc yes")
    A(m5).CollectStart(m5.lua.table_from({"status": "collect", "cid": "nnapi001", "kind": "npc_names", "ids": m5.lua.table_from([501])}))
    m5.advance(2)
    d = qs_frames(m5, "done")
    check("npc_names: 툴팁 없음 -> done why=api", d and d[-1].get("cid") == "nnapi001" and d[-1].get("why") == "api", str(d[-1:]))
    m5.lua.execute(L('MOCK.locale = "enUS"; WowAskDevToolsDB.npcNames = true'))   # 켜져 있어도 거부
    A(m5).CollectStart(m5.lua.table_from({"status": "collect", "cid": "nnloc001", "kind": "npc_names", "ids": m5.lua.table_from([501])}))
    m5.advance(2)
    d = qs_frames(m5, "done")
    check("npc_names: 한국어 클라이언트가 아니면 done why=locale", d and d[-1].get("cid") == "nnloc001" and d[-1].get("why") == "locale", str(d[-1:]))
    common("npc_names_bad", m5)

    # ---- 서비스가 늦게 켜져 CP 가 멈춘 세션(cpDead)에서도 yes 는 다시 묻는다
    m7, be7 = npcn_mock("npc_names_cpdead", [[612]])
    be7.collect = None                       # 서비스 없음: CP 무응답
    m7.advance(30)
    check("npc_names: 서비스 무응답이면 cpDead", A(m7).collect.cpDead is True and len(be7.cp) >= 1, str(be7.cp))
    n7 = len(be7.cp)
    be7.collect = lambda fl: {"status": "collect", "cid": "nndead01", "kind": "npc_names", "ids": [612], "more": 0, "left": 0} if fl.get("nn") == "1" else None
    m7.slash("npc start")
    m7.slash("npc yes")
    m7.run_until(lambda mm: any(q.get("cid") == "nndead01" for q in qs_frames(mm, "done")), 30)
    check("npc_names: cpDead 뒤 yes 가 CP(nn=1)를 다시 보내고 묶음을 받음", len(be7.cp) == n7 + 1 and be7.cp[-1].get("nn") == "1"
          and npc_names_sent(m7, "nndead01") == {612: "대량 엔피씨 12"}, str(be7.cp[-1:]))
    common("npc_names_cpdead", m7)

    # ---- probe: 보내지 않고 채팅창에 시도별 결과
    m6, be6 = npcn_mock("npc_names_probe", [])
    m6.advance(10)                          # 월드 진입 뒤 8초(loading)가 지난 뒤
    n0 = len(frames(m6, "NAMES"))
    m6.slash("npc probe 502 506")
    m6.advance(10)
    check("npc_names: probe 는 NAMES 를 보내지 않음", len(frames(m6, "NAMES")) == n0)
    check("npc_names: probe 결과 줄(502 는 2차부터 이름, 506 은 empty)",
          any("502: empty / '늦게 오는 상인'" in c for c in m6.chat) and any("506: empty / empty / empty / empty" in c for c in m6.chat)
          and any("1/2 개 이름 읽음" in c for c in m6.chat), str(m6.chat[-4:]))
    # probe 도 틱당 상한(기본 2)과 전투·로딩·질문 중 정지를 따르고, 총 조회 수는 id 수 x 4 다
    ids10 = " ".join(str(600 + i) for i in range(10))
    l0 = len(npc_links(m6))
    m6.slash("npc probe " + ids10)
    check("npc_names: probe 중에는 CP 를 보내지 않음(NpcNamesBusy)", D(m6).NpcNamesBusy() and A(m6).CollectPoll("timer") is False)
    mx, prev = 0, len(npc_links(m6))
    for _ in range(12):
        m6.advance(0.1)
        cur = len(npc_links(m6))
        mx, prev = max(mx, cur - prev), cur
    check("npc_names: probe 는 틱당 2회 이하", 0 < mx <= 2, str(mx))
    m6.mock.combat = True
    m6.advance(0.3)
    c0 = len(npc_links(m6))
    m6.advance(5)
    check("npc_names: 전투 중 probe 조회 없음", len(npc_links(m6)) == c0 and D(m6).npcn.probe is not None)
    m6.mock.combat = False
    m6.run_until(lambda mm: D(mm).npcn.probe is None, 60)
    check("npc_names: probe 총 조회 수 = id 10 x 4", len(npc_links(m6)) - l0 == 40, str(len(npc_links(m6)) - l0))
    check("npc_names: probe 끝 줄(10/10)", any("10/10 개 이름 읽음" in c for c in m6.chat), str(m6.chat[-2:]))
    A(m6).Ask("ask", L("probe 중 질문"))
    m6.advance(0.6)
    m6.slash("npc probe 600")
    m6.advance(0.6)
    c1 = len(npc_links(m6))
    m6.advance(2)
    check("npc_names: 질문 중 probe 조회 없음", len(npc_links(m6)) == c1 and D(m6).npcn.probe is not None)
    wait_idle(m6, 90)
    m6.run_until(lambda mm: D(mm).npcn.probe is None, 60)
    check("npc_names: 질문이 끝나면 probe 가 이어서 끝남", D(m6).npcn.probe is None)
    common("npc_names_probe", m6)
    # 수집 묶음이 도는 동안 probe 는 거부된다
    m8, be8 = npcn_mock("npc_names_probe_busy", [list(range(600, 620))])
    m8.advance(10)
    m8.slash("npc start")
    m8.slash("npc yes")
    m8.run_until(lambda mm: D(mm).NpcNamesBusy(), 30)
    m8.slash("npc probe 501")
    check("npc_names: 수집 중 probe 거부", D(m8).npcn.probe is None and any("확인하지 않습니다" in c for c in m8.chat[-2:]), str(m8.chat[-2:]))
    m8.slash("npc stop")
    common("npc_names_probe_busy", m8)

    # ---- 이름 규칙(애드온 cleanNpcName): 마크업·기호 거부, 합법 기호 허용, 40자 상한
    m9, _ = npcn_mock("npc_names_clean", [])
    clean = m9.lua.eval("function(s) local a, b = WowAskDevTools.NpcNameClean(s) return a, b end")
    for n, want in (("|cffff0000색깔|r", "markup"), ("<b>굵게</b>", "markup"), ("이모지😀", "symbol"), ("별★표", "symbol"),
                    ("세미콜론;이름", "symbol"), ("English", "nohangul"), ("가" * 41, "long")):
        r = clean(L(n))
        check(f"npc_names: 이름 거부 {want}", r[0] is None and r[1] == want, str(r))
    for n in ("\"꽃미남\" 던컨", "기계타조 (Red/Blue)", "Henria Derth <늑대\u00a0조련사>", "Ⅳ 경비병", "중·점 이름", "SI:7 요원",
              "[NOT USED] 죽음의발톱 새끼용", "O'Neil 경비병", "가" * 40):
        r = clean(L(n))
        check(f"npc_names: 이름 허용 {n[:12]}", r[0] is not None and U(r[0]) == n.replace("\u00a0", "\u00a0"), str(r))
    common("npc_names_clean", m9)

    # ---- 변이 방지: 저장된 npcRate=100 이어도 틱당 상한(4) 안. 기본값(2)으로 돌아간다
    m10, be10 = npcn_mock("npc_names_rate_sv", [list(range(600, 620))])
    m10.advance(10)
    m10.lua.execute(L("WowAskDevToolsDB.npcRate = 100"))
    m10.slash("npc start")
    m10.slash("npc yes")
    m10.run_until(lambda mm: any(q.get("why") == "done" for q in qs_frames(mm, "done")), 120)
    t10 = m10.to_py(m10.g.NPCN_TICKS)
    check("npc_names: 설정 npcRate=100 이어도 틱당 조회 2회 이하(범위 밖 값은 기본값)", 0 < t10["max"] <= 2, str(t10))
    common("npc_names_rate_sv", m10)

    # ---- 변이 방지: 수집 루틴 안의 오류는 pcall 로 묶음만 끝낸다(why=error), 상태는 idle
    m11, be11 = npcn_mock("npc_names_error", [list(range(600, 620))])
    m11.advance(10)
    m11.slash("npc start")
    m11.slash("npc yes")
    m11.run_until(lambda mm: D(mm).NpcNamesBusy(), 30)
    m11.lua.execute(L("NPCN_GATE0 = WowAskDevTools.Gate; WowAskDevTools.Gate = function() error('gate boom') end"))
    m11.advance(1)
    d = qs_frames(m11, "done")
    check("npc_names: 루틴 오류면 done why=error, 수집 상태 idle", d and d[-1].get("why") == "error" and not D(m11).NpcNamesBusy(), str(d[-1:]))
    errs = [U(e) for e in A(m11).errors.values()]
    check("npc_names: 루틴 오류는 A.ReportError 로 기록(게임 오류로 번지지 않음)", any("gate boom" in e for e in errs) and not m11.lua_errors, str(errs))
    m11.lua.execute(L("WowAskDevTools.Gate = NPCN_GATE0; for k in pairs(WowAsk.errors) do WowAsk.errors[k] = nil end"))
    m11.slash("npc stop")
    common("npc_names_error", m11)

    # ---- NPC 이름 수집만 켬(제목 수집 꺼짐): CP 에 nn=1, qc=0, 이름 전송
    m12, be12 = npcn_mock("npc_names_only", [[600, 601]])
    A(m12).CollectSetEnabled(False)
    m12.advance(10)
    m12.slash("npc start")
    m12.slash("npc yes")
    m12.run_until(lambda mm: any(q.get("why") == "done" for q in qs_frames(mm, "done")), 60)
    check("npc_names: 제목 수집 꺼짐 + NPC 켬이면 CP 에 nn=1, qc=0", be12.cp and be12.cp[-1].get("nn") == "1" and be12.cp[-1].get("qc") == "0",
          str(be12.cp[-1:]))
    check("npc_names: 제목 수집 꺼짐에서도 이름 전송", npc_names_sent(m12) == {600: "대량 엔피씨 0", 601: "대량 엔피씨 1"}, str(npc_names_sent(m12)))
    check("npc_names: 이 경우 QT(제목) 프레임 없음", not frames(m12, "QT"))
    # CP 를 보낸 뒤 CollectEnabled 를 원래 함수로 되돌린다(감싼 CollectPoll 안에서만 참)
    check("npc_names: CP 뒤 A.CollectEnabled() 는 다시 거짓", A(m12).CollectEnabled() is False)
    A(m12).CollectStart(m12.lua.table_from({"status": "collect", "cid": "qtoff001", "kind": "quest_titles",
                                           "maps": m12.lua.table_from([1429])}))
    m12.advance(1)
    d = [q for q in qs_frames(m12, "done") if q.get("cid") == "qtoff001"]
    check("npc_names: 제목 수집 꺼짐이면 quest_titles 레코드는 why=off 로 거부, 조회 없음",
          d and d[0].get("why") == "off" and not frames(m12, "QT"), str(d))
    common("npc_names_only", m12)


# ---------------------------------------------------------------------------- 캐시 워머 (docs/39 4절, dev/WowAskDevTools/Warm.lua)


WARM_LUA = r"""
WARM = { reqs = { items = {}, spells = {}, quests = {} }, times = {}, cnt = { items = {}, spells = {}, quests = {} },
         fail = { items = {}, spells = {}, quests = {} }, silent = { items = {}, spells = {}, quests = {} },
         loaded = { items = {}, spells = {}, quests = {} }, names = { items = {}, spells = {}, quests = {} },
         delay = 0.1, inline = false }
-- 요청 함수: 호출을 기록하고, delay 초 뒤(inline 이면 호출 안에서 바로) 결과 이벤트를 쏜다.
-- silent[kind][id] = n 이면 처음 n 번의 요청에는 이벤트가 오지 않는다. fail 이면 success=false
local function mkReq(kind, ev)
  return function(id)
    local r = WARM.reqs[kind]; r[#r + 1] = id
    WARM.times[#WARM.times + 1] = { kind, id, GetTime() }
    local n = (WARM.cnt[kind][id] or 0) + 1
    WARM.cnt[kind][id] = n
    if (WARM.silent[kind][id] or 0) >= n then return end
    local function fire()
      if WARM.fail[kind][id] then MOCK.Fire(ev, id, false)
      else WARM.loaded[kind][id] = true; MOCK.Fire(ev, id, true) end
    end
    if WARM.inline then fire() else C_Timer.After(WARM.delay, fire) end
  end
end
C_Item.RequestLoadItemDataByID = mkReq("items", "ITEM_DATA_LOAD_RESULT")
C_Spell.RequestLoadSpellData = mkReq("spells", "SPELL_DATA_LOAD_RESULT")
C_QuestLog.RequestLoadQuestByID = mkReq("quests", "QUEST_DATA_LOAD_RESULT")
local function rd(kind) return function(id) if WARM.loaded[kind][id] then return WARM.names[kind][id] end return nil end end
C_Item.GetItemNameByID = rd("items")
C_Spell.GetSpellName = rd("spells")
C_QuestLog.GetTitleForQuestID = rd("quests")
WARM_MAXOUT = 0
local origStep = WowAskDevTools.WarmStep
WowAskDevTools.WarmStep = function()
  origStep()
  local c = WowAskDevTools.warm.cur
  if c and c.nout > WARM_MAXOUT then WARM_MAXOUT = c.nout end
end
"""


def lstr(s):
    out = []
    for ch in s:
        o = ord(ch)
        if ch in '\\"':
            out.append("\\" + ch)
        elif o < 32 or o == 127:
            out.append("\\%03d" % o)
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


def set_ids(m, ids):
    """ids=None 이면 목록 전역을 없앤다(WarmIds.lua 가 없는 상태). 시험은 항상 목록을 스스로 정한다(생성 파일이 있어도 덮어쓴다)."""
    if ids is None:
        m.lua.execute("WowAskDevToolsWarmIds = nil")
        return
    parts = ['build="test"'] + [f"{k}={{" + ",".join(str(int(x)) for x in v) + "}" for k, v in ids.items()]
    m.lua.execute("WowAskDevToolsWarmIds = {" + ",".join(parts) + "}")


def set_names(m, names):
    src = "".join(f"WARM.names.{kind}[{int(i)}] = {lstr(n)}\n" for kind, d in names.items() for i, n in d.items())
    if src:
        m.lua.execute(L(src))


def warm_mock(name, ids=None, names=None, settle=True, **kw):
    be = Backend(default={"delay": 3.0})
    m = new_mock(name, be, extra_addons=[DEV_ADDON], **kw)
    m.boot()
    m.lua.execute(L(WARM_LUA))
    set_ids(m, ids)
    set_names(m, names or {})
    if settle:
        m.advance(10)                    # 월드 진입 뒤 8초(loading)가 지난 뒤
    return m


def wreqs(m, kind):
    t = m.to_py(m.g.WARM.reqs[kind])
    return [int(t[k]) for k in sorted(t)]


def wtimes(m, kind, id_):
    t = m.to_py(m.g.WARM.times)
    return [v[3] for k, v in sorted(t.items()) if v[1] == kind and int(v[2]) == id_]


def by_time(m):
    """요청 호출 시각별 호출 수(한 틱의 호출은 같은 시각)."""
    out = {}
    for v in m.to_py(m.g.WARM.times).values():
        out[v[3]] = out.get(v[3], 0) + 1
    return out


def wire(m):
    """서비스로 나간 프레임 중 워머가 만들 수 있는 종류(STATE 는 와스크의 주기 보고, PUMP 는 전송 보조라 뺀다)."""
    return [f["kind"] for f in frames(m) if f["kind"] not in ("STATE", "PUMP")]


def wsv(m):
    return m.to_py(m.g.WowAskDevToolsDB)


def wdone(m, kind):
    return {int(k): int(v) for k, v in (wsv(m).get("warm", {}).get("done", {}).get(kind) or {}).items()}


def wnames(m, kind):
    return {int(k): v for k, v in (wsv(m).get("warm", {}).get("names", {}).get(kind) or {}).items()}


def wsay(m, text, since=0):
    return any(text in c for c in m.chat[since:])


def wcount(m, text, since=0):
    return sum(1 for c in m.chat[since:] if text in c)


def wrun(m, kinds="all", sec=300):
    m.slash("warm " + kinds)
    m.slash("warm yes")
    return m.run_until(lambda mm: not D(mm).WarmBusy(), sec)


def has_event(m, ev):
    """워머의 이벤트 프레임이 그 이벤트를 받고 있는지(와스크 본체도 같은 이벤트를 따로 등록하므로 워머 프레임만 본다)."""
    return m.lua.eval("function(e) local f = WowAskDevTools.warm.frame return f ~= nil and f._events[e] == true end")(ev)


def sc_warm_confirm():
    print("[warm_confirm] 캐시 워머: 승인(yes) 전에는 동작 안 함, 60초 만료, 목록 없음·미지원·영어 클라이언트·NPC 수집 중 거부, 도움말·rate·status")
    m = warm_mock("warm_confirm", ids={"items": [1001, 1002, 1003], "spells": [2001, 2002], "quests": []},
                  names={"items": {1001: "가죽 장화"}})
    n_frames = wire(m)
    m.slash("warm yes")
    check("warm_confirm: start 없이 yes 는 시작하지 않음(안내)", not D(m).WarmBusy() and wsay(m, "먼저 /wask warm"), str(m.chat[-2:]))
    m.slash("warm items")
    check("warm_confirm: 계획만 보임: 개수·속도·예상 시간·yes 안내·고지", wsay(m, "items 3개") and wsay(m, "초당 8회") and wsay(m, "예상 약")
          and wsay(m, "60초 안에 /wask warm yes") and wsay(m, "이름 말고는 읽거나 저장하지 않는다"), str(m.chat[-4:]))
    m.advance(5)
    check("warm_confirm: yes 전에는 요청도 저장도 없음", not wreqs(m, "items") and "warm" not in wsv(m) and not D(m).WarmBusy(), str(wsv(m)))
    m.slash("warm status")
    m.slash("warm")
    check("warm_confirm: status 와 인자 없음은 읽기만(저장 변수에 warm 표를 만들지 않음)", "warm" not in wsv(m) and wsay(m, "items: 전체 3 · 요청 0"), str(m.chat[-3:]))
    m.advance(61)
    m.slash("warm yes")
    check("warm_confirm: 60초 지난 yes 는 무효", not D(m).WarmBusy() and not wreqs(m, "items") and wsay(m, "먼저 /wask warm"))
    m.slash("warm items")
    m.slash("warm yes")
    check("warm_confirm: 계획 뒤 yes 로 시작(저장 변수에 warm 표가 생김)", D(m).WarmBusy() and "warm" in wsv(m) and wsay(m, "warm 시작: items 3개"))
    n_say = wcount(m, "먼저 /wask warm")
    m.slash("warm yes")
    m.slash("warm items")
    check("warm_confirm: yes 는 한 번만 쓰임, 실행 중 새 계획은 거부", wcount(m, "먼저 /wask warm") == n_say + 1 and wsay(m, "이미 실행 중입니다"))
    m.run_until(lambda mm: not D(mm).WarmBusy(), 60)
    check("warm_confirm: 끝난 뒤 멈춤, 요청은 id 마다 한 번", wreqs(m, "items") == [1001, 1002, 1003] and not D(m).WarmBusy(), str(wreqs(m, "items")))
    check("warm_confirm: 워머는 와스크 서비스로 아무 프레임도 보내지 않음(NAMES·CP·QS·Q 없음)", wire(m) == n_frames and not frames(m, "NAMES") and not frames(m, "CP") and not frames(m, "QS"),
          f"{n_frames} -> {wire(m)}")
    # 종류별 안내
    m.slash("warm quests")
    check("warm_confirm: 빈 목록은 시작할 것 없음(승인 대기 없음)", wsay(m, "건너뜀 quests: 남은 id 없음") and wsay(m, "시작할 것이 없습니다"))
    n_say = wcount(m, "먼저 /wask warm")
    m.slash("warm yes")
    check("warm_confirm: 시작할 것이 없으면 yes 도 무효", wcount(m, "먼저 /wask warm") == n_say + 1 and wreqs(m, "quests") == [])
    m.slash("warm objects")
    check("warm_confirm: 오브젝트는 읽는 방법을 못 찾았으면 안내(probe)", wsay(m, "건너뜀 objects: 읽는 방법을 아직 못 찾음") and not D(m).WarmBusy())
    c = len(m.chat)
    m.slash("warm all")
    check("warm_confirm: all 은 응답한 items 를 건너뛰고 spells 만 계획", wsay(m, "건너뜀 items: 남은 id 없음", c) and wsay(m, "spells 2개", c) and not wsay(m, "items 3개", c), str(m.chat[c:]))
    m.slash("warm stop")                     # 승인 대기만 취소
    m.slash("warm yes")
    check("warm_confirm: stop 은 승인 대기를 취소", not D(m).WarmBusy())
    # 목록에 없는 종류, 목록 전역 없음
    set_ids(m, {"items": [1]})
    m.slash("warm spells")
    check("warm_confirm: 목록에 없는 종류 안내", wsay(m, "건너뜀 spells: 목록에 이 종류가 없음"))
    set_ids(m, None)
    n_err = len(m.lua_errors)
    for cmd in ("warm items", "warm all", "warm yes", "warm probe objects", "warm status"):
        m.slash(cmd)
    check("warm_confirm: WarmIds 없음 -> 오류 없이 안내 문구(tools/gen_warm_ids.py), 시작 안 됨",
          wsay(m, "tools/gen_warm_ids.py") and wsay(m, "WarmIds.lua") and not D(m).WarmBusy() and len(m.lua_errors) == n_err, str(m.chat[-4:]))
    check("warm_confirm: WarmIds 없음에서도 status 동작(목록 없음)", wsay(m, "목록 없음"), str(m.chat[-3:]))
    common("warm_confirm", m)

    # ---- 명령 도움말·rate·영어 클라이언트·NPC 수집 중
    m2 = warm_mock("warm_help", ids={"items": [1, 2]})
    m2.slash("warm foo")
    check("warm_help: 알 수 없는 인자는 한국어 사용법", wsay(m2, "사용법: /wask warm items|spells|quests|objects|all") and wsay(m2, "probe objects"), str(m2.chat[-2:]))
    m2.slash("warm rate 3")
    check("warm_help: rate 3 저장(warmRate), 초당 12회 안내", wsv(m2).get("warmRate") == 3 and wsay(m2, "초당 최대 12회"))
    for bad in ("0", "5", "1.5", "abc", ""):
        m2.slash("warm rate " + bad)
    check("warm_help: rate 범위 밖은 거부하고 값 유지", wsv(m2).get("warmRate") == 3 and wcount(m2, "rate 는 1~4") == 5, str(m2.chat[-2:]))
    m2.lua.execute("WowAskDevToolsDB.warmRate = 100")
    m2.slash("warm status")
    check("warm_help: 저장값이 범위 밖이면 기본 2(틱당)", wsay(m2, "속도 틱당 2회"), str(m2.chat[-3:]))
    m2.slash("warm stop")
    check("warm_help: 멈춰 있을 때 stop 은 안내만", wsay(m2, "warm 은 멈춰 있습니다"))
    m2.lua.execute('MOCK.locale = "enUS"')
    m2.slash("warm items")
    m2.slash("warm yes")
    check("warm_help: 한국어 클라이언트가 아니면 시작하지 않음", not D(m2).WarmBusy() and wsay(m2, "한국어 클라이언트에서만") and not wreqs(m2, "items"))
    m2.lua.execute('MOCK.locale = "koKR"')
    m2.lua.execute('WowAskDevTools.npcn.state = "running"')
    m2.slash("warm items")
    m2.slash("warm yes")
    check("warm_help: NPC 이름 수집 중에는 시작 거부", not D(m2).WarmBusy() and wsay(m2, "NPC 이름 수집이 도는 중에는"), str(m2.chat[-2:]))
    m2.lua.execute('WowAskDevTools.npcn.state = "idle"')
    common("warm_help", m2)


def sc_warm_run():
    print("[warm_run] 캐시 워머: 종류별 요청 함수·id, 이벤트와 읽기로 이름 저장, 이름 규칙, 실패·재시도·시간 초과, 이어 받기, 진행 줄")
    long_ok = "나" * 100
    names_items = {1001: "가죽 장화", 1002: "알 수 없음", 1003: "Unknown", 1004: "English Only", 1005: "파이프|이름", 1006: "가" * 101,
                   1007: "제어\n문자", 1009: long_ok, 1010: "알 수 없는 대상", 1011: " 공백 이름 ", 1012: "UNKNOWN", 1013: "???"}
    ids = {"items": [1001, 1002, 1003, 1004, 1005, 1006, 1007, 1008, 1009, 1010, 1011, 1012, 1013],
           "spells": [2001, 2002, 2003], "quests": [3001, 3002, 3003], "objects": [4001]}
    m = warm_mock("warm_run", ids=ids, names={"items": names_items, "spells": {2001: "화염구", 2003: "Unknown"},
                                              "quests": {3001: "숲의 그림자", 3002: "늦게 오는 퀘스트", 3003: "안 오는 퀘스트"}})
    m.lua.execute(L('UNKNOWNOBJECT = "알 수 없는 대상"'))
    m.lua.execute("WARM.fail.spells[2002] = true; WARM.silent.quests[3002] = 1; WARM.silent.quests[3003] = 99")
    n_frames = wire(m)
    c0 = len(m.chat)
    m.slash("warm all")
    check("warm_run: all 계획에서 읽는 방법 없는 objects 는 건너뜀", wsay(m, "건너뜀 objects: 읽는 방법을 아직 못 찾음", c0)
          and wsay(m, "items 13개 · spells 3개 · quests 3개", c0), str(m.chat[c0:]))
    m.slash("warm yes")
    check("warm_run: 실행 중 이벤트 등록(아이템 두 이벤트·주문·퀘스트·로그아웃)", has_event(m, "ITEM_DATA_LOAD_RESULT") and has_event(m, "GET_ITEM_INFO_RECEIVED")
          and has_event(m, "SPELL_DATA_LOAD_RESULT") and has_event(m, "QUEST_DATA_LOAD_RESULT") and has_event(m, "PLAYER_LOGOUT"))
    check("warm_run: 실행 상태와 단계 시작 줄", D(m).warm.state == "running" and wsay(m, "warm items 시작: 13개", c0))
    m.run_until(lambda mm: not D(mm).WarmBusy(), 300)
    check("warm_run: 끝나면 이벤트 등록 해제", not has_event(m, "ITEM_DATA_LOAD_RESULT") and not has_event(m, "GET_ITEM_INFO_RECEIVED")
          and not has_event(m, "SPELL_DATA_LOAD_RESULT") and not has_event(m, "QUEST_DATA_LOAD_RESULT") and not has_event(m, "PLAYER_LOGOUT"))
    check("warm_run: 아이템은 C_Item.RequestLoadItemDataByID 로 id 마다 한 번, 목록 순서", wreqs(m, "items") == ids["items"], str(wreqs(m, "items")))
    check("warm_run: 주문은 C_Spell.RequestLoadSpellData 로 id 마다 한 번(실패 이벤트는 다시 요청하지 않음)", wreqs(m, "spells") == [2001, 2002, 2003], str(wreqs(m, "spells")))
    q = wreqs(m, "quests")
    check("warm_run: 퀘스트는 C_QuestLog.RequestLoadQuestByID, 이벤트가 안 온 3002·3003 만 한 번 더(총 5회)", sorted(q) == [3001, 3002, 3002, 3003, 3003], str(q))
    t2, t3 = wtimes(m, "quests", 3002), wtimes(m, "quests", 3003)
    check("warm_run: 다시 요청은 5초 뒤(5~5.6초)", len(t2) == 2 and 5.0 <= t2[1] - t2[0] <= 5.6 and len(t3) == 2 and 5.0 <= t3[1] - t3[0] <= 5.6, str((t2, t3)))
    check("warm_run: 아이템 이름 저장: 정상·100자·공백 다듬기만", wnames(m, "items") == {1001: "가죽 장화", 1009: long_ok, 1011: "공백 이름"}, str(wnames(m, "items")))
    check("warm_run: 거부된 이름(자리표시·UNKNOWNOBJECT·영어·파이프·101자·제어문자)·이름 없음도 응답 처리(코드 1)",
          set(wdone(m, "items").values()) == {1} and set(wdone(m, "items")) == set(ids["items"]), str(wdone(m, "items")))
    check("warm_run: 주문: 이름 2001 만, 서버 실패 2002 는 코드 2(최종), 자리표시 2003 은 코드 1", wnames(m, "spells") == {2001: "화염구"}
          and wdone(m, "spells") == {2001: 1, 2002: 2, 2003: 1}, str((wnames(m, "spells"), wdone(m, "spells"))))
    check("warm_run: 퀘스트: 한 번 재시도한 3002 는 응답(1)과 이름, 끝내 안 온 3003 은 코드 3(다음 실행에서 다시)",
          wdone(m, "quests") == {3001: 1, 3002: 1, 3003: 3} and wnames(m, "quests") == {3001: "숲의 그림자", 3002: "늦게 오는 퀘스트"}, str((wdone(m, "quests"), wnames(m, "quests"))))
    sv = wsv(m)["warm"]
    check("warm_run: 통계 requests(재요청 포함)·rejected(규칙에 걸린 이름 수)", sv["stats"]["items"] == {"requests": 13, "rejected": 9}
          and sv["stats"]["spells"] == {"requests": 3, "rejected": 1} and sv["stats"]["quests"]["requests"] == 5, str(sv["stats"]))
    check("warm_run: lastRun 기록, objects 표는 비어 있음", isinstance(sv.get("lastRun"), str) and sv["lastRun"] != "" and sv["names"]["objects"] == {} and sv["done"]["objects"] == {}, str(sv.get("lastRun")))
    check("warm_run: 저장에는 done/names/stats/lastRun 만(플레이어·대상 관련 키 없음)", set(sv) == {"done", "names", "stats", "lastRun"}, str(set(sv)))
    m.slash("warm status")
    check("warm_run: status 줄(전체·요청·응답·이름·실패)",
          wsay(m, "items: 전체 13 · 요청 13 · 응답 13 · 이름 3 · 실패 0") and wsay(m, "quests: 전체 3 · 요청 3 · 응답 2 · 이름 2 · 실패 1")
          and wsay(m, "spells: 전체 3 · 요청 3 · 응답 3 · 이름 1 · 실패 1") and wsay(m, "warm 멈춤 (지난 실행: done)"), str(m.chat[-6:]))
    warm_lines = [c for c in m.chat[c0:] if "[dev] warm" in c]
    check("warm_run: 채팅은 단계 시작·끝과 종료 줄뿐(id 마다 찍지 않음)", len(warm_lines) <= 14 and not any(str(i) in c for c in warm_lines for i in (1001, 2001, 3001)), str(len(warm_lines)))
    check("warm_run: 끝 줄에 개수(이름·실패)", wsay(m, "warm items 13/13 이름 3 실패 0 (끝)") and wsay(m, "warm quests 2/3 이름 2 실패 1 (끝)") and wsay(m, "warm 끝"), str(m.chat[c0:][-8:]))
    check("warm_run: 와스크 서비스로 프레임을 보내지 않음(WFA 프레임 불변)", wire(m) == n_frames, f"{n_frames} -> {wire(m)}")
    check("warm_run: 스캔 툴팁은 probe 때만 만듦(새 전역 없음)", not m.lua.eval("function() return WowAskWarmScanTip ~= nil end")())
    common("warm_run", m)

    # ---- 이어 받기: 응답한 id 는 건너뛰고, 코드 3 은 다시 요청
    m.lua.execute("WARM.silent.quests[3003] = 0")
    c1 = len(m.chat)
    m.slash("warm all")
    check("warm_run: 다시 실행하면 응답한 items·spells 는 건너뛰고 quests 1개만", wsay(m, "건너뜀 items: 남은 id 없음", c1) and wsay(m, "건너뜀 spells: 남은 id 없음", c1)
          and wsay(m, "quests 1개", c1) and not wsay(m, "items 1", c1), str(m.chat[c1:]))
    m.slash("warm yes")
    m.run_until(lambda mm: not D(mm).WarmBusy(), 60)
    check("warm_run: 이어 받기: 3003 만 다시 요청해 응답(코드 1)·이름 저장, 아이템·주문 요청은 늘지 않음",
          wreqs(m, "quests")[-1] == 3003 and len(wreqs(m, "quests")) == 6 and len(wreqs(m, "items")) == 13 and len(wreqs(m, "spells")) == 3
          and wdone(m, "quests")[3003] == 1 and wnames(m, "quests").get(3003) == "안 오는 퀘스트", str((wreqs(m, "quests"), wdone(m, "quests"))))
    # ---- 리로드: 저장된 done 으로 계속 건너뛴다(실행 상태는 저장하지 않음)
    sv_src = sv_source(m)
    m2 = new_mock("warm_run_reload", None, extra_addons=[DEV_ADDON])
    m2.boot(sv_src)
    m2.lua.execute(L(WARM_LUA))
    set_ids(m2, ids)
    m2.advance(10)
    m2.slash("warm all")
    check("warm_run: /reload 뒤에도 저장된 done 으로 시작할 것 없음, 실행 중이 아님", not D(m2).WarmBusy() and wsay(m2, "시작할 것이 없습니다") and not wreqs(m2, "items"), str(m2.chat[-3:]))
    m2.slash("warm status")
    check("warm_run: /reload 뒤 status 수치 유지", wsay(m2, "items: 전체 13 · 요청 13 · 응답 13 · 이름 3 · 실패 0"), str(m2.chat[-5:]))
    m2.lua.execute('WowAskDevToolsDB.objectMethod = "a"; WowAskDevToolsDB.warmRate = 3')
    m2.slash("warm reset")
    check("warm_run: reset 은 확인 전에는 지우지 않음", "warm" in wsv(m2) and wsay(m2, "60초 안에 /wask warm yes"))
    m2.slash("warm yes")
    sv2 = wsv(m2)
    check("warm_run: reset yes 뒤 warm 표 삭제, objectMethod·warmRate 유지", "warm" not in sv2 and sv2.get("objectMethod") == "a" and sv2.get("warmRate") == 3, str(sv2))
    n_say = wcount(m2, "먼저 /wask warm")
    m2.slash("warm reset")
    m2.advance(61)
    m2.slash("warm yes")
    check("warm_run: reset 도 60초가 지나면 무효", wcount(m2, "먼저 /wask warm") == n_say + 1)
    common("warm_run_reload", m2)

    # ---- 진행 줄: 250개마다, 이름이 모두 오는 600개
    m3 = warm_mock("warm_progress", ids={"items": list(range(10001, 10601))})
    m3.lua.execute(L('for id = 10001, 10600 do WARM.names.items[id] = "아이템 " .. id end'))
    m3.slash("warm rate 4")
    c = len(m3.chat)
    check("warm_progress: 600개 실행이 끝남", wrun(m3, "items", 200))
    lines = [x for x in m3.chat[c:] if "[dev] warm items" in x]
    check("warm_progress: 단계 시작 + 250 + 500 + 끝 = 4줄, 이름·실패 수 포함", len(lines) == 4 and any("warm items 250/600 이름 250 실패 0" in x for x in lines)
          and any("warm items 500/600 이름 500 실패 0" in x for x in lines) and any("600/600 이름 600 실패 0 (끝)" in x for x in lines), str(lines))
    check("warm_progress: 이름 600개 저장·응답 600개", len(wnames(m3, "items")) == 600 and len(wdone(m3, "items")) == 600)
    common("warm_progress", m3)

    # ---- 요청 안에서 이벤트가 바로 오는 경우(캐시에 있음): 요청 전에 대기 표에 올려 둔다
    m4 = warm_mock("warm_inline", ids={"items": [1, 2, 3], "spells": [4]}, names={"items": {1: "첫째", 2: "둘째", 3: "셋째"}, "spells": {4: "넷째"}})
    m4.lua.execute("WARM.inline = true")
    check("warm_inline: 요청 안에서 이벤트가 바로 와도 처리", wrun(m4, "all", 60) and wdone(m4, "items") == {1: 1, 2: 1, 3: 1}
          and wnames(m4, "items") == {1: "첫째", 2: "둘째", 3: "셋째"} and wnames(m4, "spells") == {4: "넷째"}, str(wsv(m4)))
    common("warm_inline", m4)

    # ---- 이벤트 필터: 우리가 요청하지 않은 id, 다른 단계의 이벤트는 무시. 읽기 값이 없어도 이벤트(success)로 응답 처리
    m6 = warm_mock("warm_events", ids={"items": [1, 2, 3], "spells": [9]})
    m6.lua.execute("for id = 1, 3 do WARM.silent.items[id] = 99 end")
    m6.slash("warm items")
    m6.slash("warm yes")
    m6.advance(1)
    m6.lua.execute(L("WARM.names.items[99] = '남의 아이템'; WARM.loaded.items[99] = true"))
    m6.mock.Fire("ITEM_DATA_LOAD_RESULT", 99, True)
    m6.mock.Fire("SPELL_DATA_LOAD_RESULT", 2, True)
    m6.mock.Fire("QUEST_DATA_LOAD_RESULT", "x", True)
    check("warm_events: 요청하지 않은 id·다른 종류의 이벤트는 무시", wdone(m6, "items") == {} and 99 not in wnames(m6, "items") and D(m6).warm.cur.nout == 3)
    m6.mock.Fire("GET_ITEM_INFO_RECEIVED", 1, True)
    m6.mock.Fire("ITEM_DATA_LOAD_RESULT", 1, True)
    m6.mock.Fire("GET_ITEM_INFO_RECEIVED", 2, False)
    check("warm_events: GET_ITEM_INFO_RECEIVED 도 응답으로 셈(이름은 못 읽어 없음), 두 번째 이벤트는 무시, success=false 는 코드 2",
          wdone(m6, "items") == {1: 1, 2: 2} and wnames(m6, "items") == {} and D(m6).warm.cur.answered == 2, str(wdone(m6, "items")))
    m6.slash("warm stop")
    common("warm_events", m6)

    # ---- 이벤트 두 개(ITEM_DATA_LOAD_RESULT, GET_ITEM_INFO_RECEIVED)가 모두 와도 한 번만 센다
    m5 = warm_mock("warm_dup", ids={"items": [7, 8]}, names={"items": {7: "일곱", 8: "여덟"}})
    m5.lua.execute("""
      local orig = C_Item.RequestLoadItemDataByID
      C_Item.RequestLoadItemDataByID = function(id)
        orig(id)
        C_Timer.After(0.12, function() MOCK.Fire("GET_ITEM_INFO_RECEIVED", id, true) end)
      end""")
    check("warm_dup: 끝나고 응답 2개", wrun(m5, "items", 60) and wdone(m5, "items") == {7: 1, 8: 1})
    m5.slash("warm status")
    check("warm_dup: 두 이벤트가 와도 id 당 한 번만 응답으로 센다", wsay(m5, "items: 전체 2 · 요청 2 · 응답 2 · 이름 2 · 실패 0"), str(m5.chat[-4:]))
    common("warm_dup", m5)


def sc_warm_safety():
    print("[warm_safety] 캐시 워머: 틱당 상한, 대기 요청 64개 상한, 전투·로딩·질문 중 정지와 재개, stop·로그아웃·시간 한도, 미지원 API, 오류")
    # ---- 틱당 상한 (기본 2, rate 4) 과 대기 요청 64개 상한
    for rate, cap in ((None, 2), (4, 4)):
        m = warm_mock(f"warm_cap{rate}", ids={"items": list(range(1, 301))})
        m.lua.execute("for id = 1, 300 do WARM.silent.items[id] = 99 end")
        if rate:
            m.slash(f"warm rate {rate}")
        m.slash("warm items")
        m.slash("warm yes")
        m.advance(4.6)
        mx = max(by_time(m).values())
        check(f"warm_cap: rate {rate or '기본'}: 틱당 요청 {cap}회 이하(관측 최대 {mx})", 0 < mx <= cap, str(sorted(by_time(m).items())[:5]))
        if rate:
            n = len(wreqs(m, "items"))
            check("warm_cap: 응답 없는 요청이 64개가 되면 새 id 를 시작하지 않음", n == 64 and D(m).warm.cur.nout == 64, f"{n} {D(m).warm.cur.nout}")
            m.advance(25)
            check("warm_cap: 이후에도(재요청·시간 초과 뒤) 대기 요청 64개 이하", m.g.WARM_MAXOUT <= 64 and len(wreqs(m, "items")) > 64, str((m.g.WARM_MAXOUT, len(wreqs(m, "items")))))
            check("warm_cap: 재요청까지 포함해 틱당 4회 이하", max(by_time(m).values()) <= 4, str(max(by_time(m).values())))
        m.slash("warm stop")
        common(f"warm_cap{rate}", m)

    # ---- 로딩 중에는 시작해도 요청하지 않음
    m = warm_mock("warm_loading", ids={"items": [1, 2, 3]}, names={"items": {1: "하나", 2: "둘", 3: "셋"}}, settle=False)
    m.slash("warm items")
    m.slash("warm yes")
    m.advance(3)
    check("warm_loading: 월드 진입 직후(loading)에는 요청하지 않고 일시 중지(loading)", not wreqs(m, "items") and wsay(m, "일시 중지(loading)"), str(m.chat[-2:]))
    m.run_until(lambda mm: not D(mm).WarmBusy(), 60)
    check("warm_loading: 로딩이 끝나면 재개해 마침", wsay(m, "warm 재개") and wreqs(m, "items") == [1, 2, 3] and wdone(m, "items") == {1: 1, 2: 1, 3: 1})
    common("warm_loading", m)

    # ---- 전투·질문 중 정지, 재개. 멈춘 시간은 기다린 시간으로 세지 않음
    ids = list(range(1, 201))
    m = warm_mock("warm_gate", ids={"items": ids}, names={"items": {i: f"이름 {i}" for i in ids}})
    m.lua.execute("WARM.silent.items[1] = 1")           # 1 번은 첫 요청에 이벤트가 없다(재요청 시험)
    m.slash("warm rate 1")
    m.slash("warm items")
    m.slash("warm yes")
    m.advance(1.0)
    c = len(m.chat)
    m.mock.combat = True
    m.advance(0.5)
    n0 = len(wreqs(m, "items"))
    m.advance(30)
    check("warm_gate: 전투 중 요청 없음, 일시 중지 줄은 한 번", len(wreqs(m, "items")) == n0 and wcount(m, "일시 중지(combat)", c) == 1 and D(m).warm.paused == "combat",
          str((n0, len(wreqs(m, "items")))))
    m.mock.combat = False
    m.run_until(lambda mm: wsay(mm, "warm 재개"), 5)
    t_resume = m.now_s
    m.advance(1.0)
    check("warm_gate: 전투가 끝나면 재개해 요청을 이어 감", len(wreqs(m, "items")) > n0 and wcount(m, "warm 재개") == 1)
    m.run_until(lambda mm: (mm.g.WARM.cnt["items"][1] or 0) >= 2, 20)
    t1 = wtimes(m, "items", 1)
    check("warm_gate: 멈춘 30초는 기다린 시간이 아님(재요청은 재개 뒤 3초 이상, 처음 요청과는 30초 넘게 차이)", len(t1) == 2 and (t1[1] - t_resume) >= 3.0 and t1[1] - t1[0] > 30, str((t1, t_resume)))
    A(m).Ask("ask", L("워머 중 질문"))
    m.advance(0.6)
    c1 = len(wreqs(m, "items"))
    m.advance(2)
    check("warm_gate: 질문 중 요청 없음(일시 중지 query)", len(wreqs(m, "items")) == c1 and D(m).warm.paused == "query", str(D(m).warm.paused))
    wait_idle(m, 90)
    m.slash("warm stop")
    c2 = len(wreqs(m, "items"))
    m.advance(5)
    check("warm_gate: stop 이면 즉시 멈춤(멈춤 줄, 요청 없음, 이벤트 등록 해제), 응답한 id 는 저장", len(wreqs(m, "items")) == c2 and not D(m).WarmBusy()
          and wsay(m, "warm 멈춤(off)") and not has_event(m, "ITEM_DATA_LOAD_RESULT") and len(wdone(m, "items")) >= 1)
    m.slash("warm status")
    check("warm_gate: 멈춘 뒤 status 는 지난 실행 off", wsay(m, "warm 멈춤 (지난 실행: off)"))
    common("warm_gate", m)

    # ---- 일시 중지 한도, 활동 시간 한도(다시 실행하면 이어 받음)
    m = warm_mock("warm_limits", ids={"items": list(range(1, 61))}, names={"items": {i: f"이름 {i}" for i in range(1, 61)}})
    m.lua.execute("WowAskDevTools.WARM.PAUSE_LIMIT = 5; WowAskDevTools.WARM.TOTAL_LIMIT = 4")
    m.slash("warm rate 1")
    m.slash("warm items")
    m.slash("warm yes")
    m.run_until(lambda mm: not D(mm).WarmBusy(), 30)
    done1 = set(wdone(m, "items"))
    check("warm_limits: 활동 시간 한도(limit)에서 멈춤, 일부만 처리, 이어 받기 안내", D(m).warm.last == "limit" and 0 < len(done1) < 60 and wsay(m, "warm 멈춤(limit)") and wsay(m, "이어 받습니다"),
          str((D(m).warm.last, len(done1))))
    m.lua.execute("WARM.reqs.items = {}")
    m.slash("warm items")
    check("warm_limits: 다시 실행하면 남은 id 만 계획", wsay(m, f"items {60 - len(done1)}개"), str(m.chat[-4:]))
    m.slash("warm yes")
    m.mock.combat = True
    m.advance(7)
    check("warm_limits: 일시 중지가 한도(5초)를 넘으면 pause_limit 로 끝냄", D(m).warm.last == "pause_limit" and not D(m).WarmBusy(), str(D(m).warm.last))
    m.mock.combat = False
    m.slash("warm items")
    m.slash("warm yes")
    m.run_until(lambda mm: not D(mm).WarmBusy(), 30)
    second = set(wreqs(m, "items"))
    check("warm_limits: 이어 받기 요청에는 이미 응답한 id 가 없음", second and not (second & done1), str(sorted(second & done1)[:5]))
    common("warm_limits", m)

    # ---- 로그아웃 때 멈춤, 도는 동안 수집 확인(CP) 미룸과 끝난 뒤 다시 묻기
    m = warm_mock("warm_logout", ids={"items": list(range(1, 31))}, names={"items": {i: f"이름 {i}" for i in range(1, 31)}})
    m.lua.execute("WARMPOLLS = {}; local o = WowAsk.CollectPoll; WowAsk.CollectPoll = function(r) WARMPOLLS[#WARMPOLLS + 1] = r "
                  "if r == 'warm' then return false end return o(r) end")
    m.slash("warm rate 1")
    m.slash("warm items")
    m.slash("warm yes")
    m.advance(1)
    check("warm_logout: 도는 동안 수집 확인(CP)은 보내지 않음(CollectPoll 이 false)", A(m).CollectPoll("timer") is False and D(m).WarmBusy())
    m.mock.Fire("PLAYER_LOGOUT")
    check("warm_logout: 로그아웃에서 멈춤(logout), 이벤트 등록 해제", D(m).warm.last == "logout" and not D(m).WarmBusy() and not has_event(m, "PLAYER_LOGOUT"), str(D(m).warm.last))
    m.advance(5)
    polls = [x for x in m.to_py(m.g.WARMPOLLS).values() if x == "warm"]
    check("warm_logout: NPC 수집을 켜지 않았으면 끝난 뒤 CP 를 다시 묻지 않음", not polls)
    m.lua.execute("WowAskDevToolsDB.npcNames = true")
    m.slash("warm items")
    m.slash("warm yes")
    m.slash("warm stop")
    m.advance(5)
    polls = [x for x in m.to_py(m.g.WARMPOLLS).values() if x == "warm"]
    check("warm_logout: NPC 수집이 켜져 있으면 끝난 뒤 3초 안에 CP 를 한 번 다시 묻음", len(polls) == 1, str(polls))
    m.lua.execute("WowAskDevToolsDB.npcNames = false")
    common("warm_logout", m)

    # ---- 미지원 API 는 보고만(오류 없음)
    m = warm_mock("warm_unsupported", ids={"items": [1, 2], "spells": [3, 4], "quests": [5]},
                  names={"items": {1: "하나", 2: "둘"}, "quests": {5: "퀘스트"}})
    m.lua.execute("C_Spell.RequestLoadSpellData = nil")
    c = len(m.chat)
    m.slash("warm spells")
    m.slash("warm yes")
    check("warm_unsupported: 요청 함수가 없는 종류는 건너뜀 안내, 시작 안 됨, 오류 없음",
          wsay(m, "건너뜀 spells: 이 클라이언트에 요청 함수가 없음(미지원)", c) and not D(m).WarmBusy() and not m.lua_errors)
    check("warm_unsupported: all 은 나머지 종류만 실행", wrun(m, "all", 120) and wreqs(m, "items") == [1, 2] and wreqs(m, "quests") == [5] and wreqs(m, "spells") == [])
    m.slash("warm status")
    check("warm_unsupported: 미지원 종류는 요청 0 으로 보임", wsay(m, "spells: 전체 2 · 요청 0 · 응답 0 · 이름 0 · 실패 0"), str(m.chat[-5:]))
    m.lua.execute("C_Item = nil")
    m.slash("warm items")
    check("warm_unsupported: C_Item 표 자체가 없어도 안내만", wsay(m, "건너뜀 items: 이 클라이언트에 요청 함수가 없음(미지원)") and not m.lua_errors)
    common("warm_unsupported", m)

    # ---- 요청 함수가 오류를 내면 5번 연속 뒤 api 로 끝냄. 완료 표시는 남기지 않음
    m = warm_mock("warm_apierr", ids={"items": list(range(1, 21))})
    m.lua.execute("C_Item.RequestLoadItemDataByID = function(id) error('boom ' .. id) end")
    check("warm_apierr: 요청 오류 연속 5번이면 api 로 끝남", wrun(m, "items", 60) and D(m).warm.last == "api" and wsay(m, "warm 멈춤(api)"))
    check("warm_apierr: 완료 표시 없음, Lua 오류 없음", wdone(m, "items") == {} and not m.lua_errors and not list(A(m).errors.values()), str(wsv(m).get("warm", {}).get("done")))
    common("warm_apierr", m)

    # ---- 루틴 안의 오류는 이번 실행만 끝냄(error), 게임으로 번지지 않음
    m = warm_mock("warm_error", ids={"items": list(range(1, 21))}, names={"items": {i: f"이름 {i}" for i in range(1, 21)}})
    m.slash("warm items")
    m.slash("warm yes")
    m.lua.execute("WARM_GATE0 = WowAskDevTools.Gate; WowAskDevTools.Gate = function() error('gate boom') end")
    m.advance(1)
    errs = [U(e) for e in A(m).errors.values()]
    check("warm_error: 루틴 오류면 error 로 끝나고 A.ReportError 로 기록", D(m).warm.last == "error" and not D(m).WarmBusy() and any("gate boom" in e for e in errs) and not m.lua_errors, str(errs))
    m.lua.execute("WowAskDevTools.Gate = WARM_GATE0; for k in pairs(WowAsk.errors) do WowAsk.errors[k] = nil end")
    common("warm_error", m)


OBJ_LUA = r"""
OBJ = { all = {}, cnt = {}, tipUnit = function(id) return nil end, tipObj = function(id) return nil end,
        infoUnit = function(id) return nil end, infoObj = function(id) return nil end }
local function note(kind, link) OBJ.all[#OBJ.all + 1] = { kind, link, GetTime() } end
local cf = CreateFrame
CreateFrame = function(t, name, ...)
  local f = cf(t, name, ...)
  if t == "GameTooltip" and name == "WowAskWarmScanTip" then
    f.SetHyperlink = function(self, link)
      note("tip", link)
      local uid = tonumber(string.match(link, "^unit:GameObject%-0%-0%-0%-0%-(%d+)%-0$") or "")
      local oid = tonumber(string.match(link, "^object:(%d+)$") or "")
      local txt
      if uid then txt = OBJ.tipUnit(uid) elseif oid then txt = OBJ.tipObj(oid) end
      self._left1._text = txt
    end
  end
  return f
end
C_TooltipInfo = { GetHyperlink = function(link)
  note("info", link)
  local uid = tonumber(string.match(link, "^unit:GameObject%-0%-0%-0%-0%-(%d+)%-0$") or "")
  local oid = tonumber(string.match(link, "^object:(%d+)$") or "")
  local txt
  if uid then txt = OBJ.infoUnit(uid) elseif oid then txt = OBJ.infoObj(oid) end
  if txt == nil then return nil end
  return { lines = { { leftText = txt } } }
end }
function OBJ.later(id) OBJ.cnt[id] = (OBJ.cnt[id] or 0) + 1 return OBJ.cnt[id] >= 2 end   -- 첫 조회는 빈 줄, 두 번째부터 이름
"""


def sc_warm_probe():
    print("[warm_probe] 캐시 워머: 오브젝트 probe(후보 4가지, 여러 번 읽기), 읽는 방법 저장, objects 실행")
    ids = list(range(5001, 5013))
    m = warm_mock("warm_probe", ids={"objects": ids})
    m.lua.execute(L(OBJ_LUA))
    m.lua.execute(L("""
      OBJ.tipUnit = function(id) return "Campfire" end                                      -- a: 이름 줄은 오지만 한글이 아님
      OBJ.infoUnit = function(id) if OBJ.later(id) then return "오브젝트 " .. id end end    -- c1: 두 번째 조회부터 한글 이름
    """))
    n_frames = wire(m)
    m.slash("warm probe foo")
    check("warm_probe: probe 인자가 틀리면 사용법", wsay(m, "사용법: /wask warm probe objects"))
    m.slash("warm objects")
    check("warm_probe: probe 전에는 objects 실행 거부", wsay(m, "건너뜀 objects: 읽는 방법을 아직 못 찾음") and not D(m).WarmBusy())
    c = len(m.chat)
    m.slash("warm probe objects")
    check("warm_probe: probe 시작 안내(10개·후보 4가지·3번씩)", wsay(m, "id 10개를 후보 4가지로 3번씩", c) and D(m).warm.probe is not None, str(m.chat[c:]))
    m.slash("warm items")
    check("warm_probe: probe 중에는 새 계획을 받지 않음", wsay(m, "끝난 뒤에 하세요"))
    check("warm_probe: probe 중 CP 를 보내지 않음", A(m).CollectPoll("timer") is False and D(m).WarmBusy())
    m.mock.combat = True
    m.advance(0.4)
    n0 = len(m.to_py(m.g.OBJ.all))
    m.advance(5)
    check("warm_probe: 전투 중 probe 조회 없음", len(m.to_py(m.g.OBJ.all)) == n0 and D(m).warm.probe is not None)
    m.mock.combat = False
    m.run_until(lambda mm: D(mm).warm.probe is None, 120)
    allc = list(m.to_py(m.g.OBJ.all).values())
    links = {v[2] for v in allc}
    check("warm_probe: 링크 형식 unit:GameObject-0-0-0-0-<id>-0, object:<id>, 앞 10개 id 만", all(re.fullmatch(r"unit:GameObject-0-0-0-0-\d+-0|object:\d+", x) for x in links)
          and "unit:GameObject-0-0-0-0-5001-0" in links and "object:5010" in links and not any("5011" in x or "5012" in x for x in links), str(sorted(links)[:4]))
    per = {}
    for v in allc:
        per[(v[1], v[2])] = per.get((v[1], v[2]), 0) + 1
    check("warm_probe: 후보마다 id 를 3번씩 읽음(첫 조회는 빈 줄일 수 있어서)", len(per) == 40 and all(n == 3 for n in per.values()), str((len(per), sorted(set(per.values())))))
    bt = {}
    for v in allc:
        bt[v[3]] = bt.get(v[3], 0) + 1
    check("warm_probe: 틱당 조회 2회 이하(기본 rate), 총 120회", max(bt.values()) <= 2 and len(allc) == 120, str((max(bt.values()), len(allc))))
    check("warm_probe: 결과 줄: a 는 nohangul(Campfire), b 는 empty, c1 은 이름, c2 는 empty",
          wsay(m, "5001: a=nohangul(Campfire) b=empty c1='오브젝트 5001' c2=empty"), str(m.chat[-16:]))
    check("warm_probe: 요약과 저장: c1 10/10 -> objectMethod=c1", wsay(m, "a 0/10 · b 0/10 · c1 10/10 · c2 0/10") and wsv(m).get("objectMethod") == "c1" and wsay(m, "읽는 방법 c1("),
          str(m.chat[-3:]))
    check("warm_probe: probe 는 응답·이름을 저장하지 않고 프레임도 보내지 않음", "warm" not in wsv(m) and wire(m) == n_frames, str(wsv(m).keys()))
    # objects 실행: 5011·5012 는 처음 읽는 id 라 첫 조회가 비어 5초 뒤 재조회에서 이름
    m.slash("warm objects")
    check("warm_probe: 방법이 정해지면 objects 계획", wsay(m, "objects 12개"), str(m.chat[-4:]))
    m.slash("warm yes")
    check("warm_probe: objects 실행이 끝남", m.run_until(lambda mm: not D(mm).WarmBusy(), 120))
    names = wnames(m, "objects")
    check("warm_probe: 12개 모두 이름 저장, 모두 응답(코드 1)", names == {i: f"오브젝트 {i}" for i in ids} and set(wdone(m, "objects").values()) == {1} and len(wdone(m, "objects")) == 12, str(names))
    st = wsv(m)["warm"]["stats"]["objects"]
    check("warm_probe: 오브젝트 통계 requests=12(재조회는 요청 호출로 세지 않음)", st.get("requests") == 12, str(st))
    check("warm_probe: 오브젝트 단계 줄", wsay(m, "warm objects 시작: 12개") and wsay(m, "warm objects 12/12 이름 12 실패 0 (끝)"))
    check("warm_probe: probe 가 스캔 툴팁을 만듦", m.lua.eval("function() return WowAskWarmScanTip ~= nil end")())
    common("warm_probe", m)

    # ---- a 와 b 가 모두 되면 앞선 a. 마크업 이름은 거부(시간 초과는 코드 3)
    m = warm_mock("warm_probe_a", ids={"objects": [6001, 6002]})
    m.lua.execute(L(OBJ_LUA))
    m.lua.execute(L("""
      OBJ.tipUnit = function(id) if id == 6001 then return "모닥불" end return "|cffffffff색깔 이름|r" end
      OBJ.tipObj = function(id) return "다른 이름 " .. id end
    """))
    m.slash("warm probe objects")
    m.run_until(lambda mm: D(mm).warm.probe is None, 120)
    check("warm_probe_a: 첫 후보 a(툴팁 unit)가 한글 이름을 읽으면 그것을 저장(b 도 되지만 a 우선)", wsv(m).get("objectMethod") == "a" and wsay(m, "a 1/2 · b 2/2"),
          str((wsv(m).get("objectMethod"), m.chat[-3:])))
    check("warm_probe_a: 마크업 이름은 이유와 함께 보임(| 는 || 로)", wsay(m, "6002: a=markup(||cffffffff색깔 이름||r)"), str(m.chat[-5:]))
    m.slash("warm objects")
    m.slash("warm yes")
    m.run_until(lambda mm: not D(mm).WarmBusy(), 120)
    check("warm_probe_a: objects 실행: 6001 은 이름, 6002(마크업)는 시간 초과로 코드 3 이고 이름 없음",
          wnames(m, "objects") == {6001: "모닥불"} and wdone(m, "objects") == {6001: 1, 6002: 3}, str(wsv(m).get("warm")))
    m.slash("warm status")
    check("warm_probe_a: status 오브젝트 읽기 방법 a, 요청 2·응답 1·이름 1·실패 1", wsay(m, "오브젝트 읽기 방법 a") and wsay(m, "objects: 전체 2 · 요청 2 · 응답 1 · 이름 1 · 실패 1"), str(m.chat[-5:]))
    common("warm_probe_a", m)

    # ---- 읽은 방법이 없으면 저장하지 않음, stop 으로 probe 그만둠, 저장된 방법을 못 쓰면 미지원·api
    m = warm_mock("warm_probe_none", ids={"objects": [7001, 7002, 7003]})
    m.lua.execute(L(OBJ_LUA))
    m.slash("warm probe objects")
    m.run_until(lambda mm: D(mm).warm.probe is None, 120)
    check("warm_probe_none: 읽은 방법이 없으면 objectMethod 저장 안 함, objects 는 쓸 수 없음", wsv(m).get("objectMethod") is None and wsay(m, "이름을 읽은 방법이 없습니다")
          and wsay(m, "a 0/3 · b 0/3 · c1 0/3 · c2 0/3"))
    m.slash("warm probe objects")
    m.advance(0.5)
    m.slash("warm stop")
    check("warm_probe_none: stop 은 probe 도 그만둠", D(m).warm.probe is None and wsay(m, "그만뒀습니다"))
    m.lua.execute('WowAskDevToolsDB.objectMethod = "c2"; C_TooltipInfo = nil')
    m.slash("warm objects")
    check("warm_probe_none: 저장된 방법의 API(C_TooltipInfo)가 없으면 미지원 안내", wsay(m, "건너뜀 objects: 이 클라이언트에 요청 함수가 없음(미지원)"), str(m.chat[-3:]))
    m.lua.execute('WowAskDevToolsDB.objectMethod = "a"; WowAskDevTools.warm.tip = nil; local cf = CreateFrame; '
                  "CreateFrame = function(t, ...) if t == 'GameTooltip' then return nil end return cf(t, ...) end")
    wrun(m, "objects", 30)
    check("warm_probe_none: 툴팁을 만들 수 없으면 objects 는 api 로 끝, 오류 없음", D(m).warm.last == "api" and not m.lua_errors and wdone(m, "objects") == {}, str(D(m).warm.last))
    common("warm_probe_none", m)


# ---------------------------------------------------------------------------- 서비스 구동 워머 (계약 docs/11 52절, 같은 Warm.lua 엔진)


def svc_rec(wk, ids, cid, **kw):
    rec = {"status": "collect", "cid": cid, "kind": "warm_names", "wk": wk, "ids": list(ids)}
    rec.update(kw)
    return rec


def svc_mock(name, batches, names=None, settle=True, **kw):
    """CP 응답으로 batches(레코드 dict 목록)를 차례로 준다(more 는 뒤에 남은 묶음이 있으면 1, left 는 남은 id 수). 다 주면 idle."""
    state = {"i": 0}

    def reply(fl):
        if state["i"] >= len(batches):
            return {"status": "idle", "again": 0}
        rec = dict(batches[state["i"]])
        state["i"] += 1
        rec.setdefault("more", 1 if state["i"] < len(batches) else 0)
        rec.setdefault("left", sum(len(b["ids"]) for b in batches[state["i"]:]))
        return rec
    be = Backend(default={"delay": 3.0})
    be.collect = reply
    m = new_mock(name, be, collect_poll=True, extra_addons=[DEV_ADDON], **kw)
    m.boot()
    m.lua.execute(L(WARM_LUA))
    set_names(m, names or {})
    if settle:
        m.advance(10)
    return m, be


def lrec(m, rec):
    """슬롯 레코드(dict)를 Lua 표로(ids 만 중첩 표)."""
    d = dict(rec)
    if isinstance(d.get("ids"), list):
        d["ids"] = m.lua.table_from(d["ids"])
    return m.lua.table_from(d)


def svc_start(m, rec):
    return A(m).CollectStart(lrec(m, rec))


def svc_frames(m, cid):
    """수집 NAMES(nc=<cid>) 프레임을 보낸 순서로."""
    return [f for f in frames(m, "NAMES") if f["fields"].get("nc") == cid]


def svc_pairs(m, cid):
    out = {}
    for f in svc_frames(m, cid):
        out.update({k: v for k, v in f["fields"].items() if re.fullmatch(r"[isq]\d+", k)})
    return out


def svc_codes(m, cid, code):
    out = []
    for f in svc_frames(m, cid):
        v = f["fields"].get(f"o{code}")
        if v:
            out += [int(x) for x in v.split(",")]
    return out


def svc_qs(m, cid, ev):
    return [q for q in qs_frames(m, ev) if q.get("cid") == cid]


def svc_done(m, cid):
    d = svc_qs(m, cid, "done")
    return d[-1] if d else None


def svc_wait(m, cid, sec=120):
    return m.run_until(lambda mm: svc_done(mm, cid) is not None, sec)


def svc_counts(d):
    return tuple(int(d[k]) for k in ("ok", "none", "rej", "to"))


def svc_lines(m):
    """수집 NAMES 줄의 전체 바이트 수(WFA|1| 부터)."""
    out = []
    for ln in m.lines:
        i = ln.find("WFA|1|")
        if i >= 0 and "|NAMES|" in ln and "nc=" in ln:
            out.append(len(ln[i:].encode("utf-8")))
    return out


def svc_cp_ok(be):
    return bool(be.cp) and all(set(c) == {"cpid", "slot", "cv"} and c["cv"] == "1" for c in be.cp)


def svc_cp_lines_ok(m):
    cps = frames(m, "CP")
    return bool(cps) and all(re.fullmatch(r"cpid=[^;]+;slot=\d+;cv=1", f["payload"]) for f in cps)


def sc_warm_svc_batch():
    print("[warm_svc_batch] 서비스 구동 워머: 묶음 처리, 이름·결과 코드 프레임, QS 숫자, 이름 규칙, more 이어받기, CP 불변, 저장 변수 불변")
    long80, long81, long100, long101 = "가" * 80, "가" * 81, "나" * 100, "나" * 101
    names = {
        "items": {101: "가죽 장화", 102: "철제 투구", 103: "English Only", 106: "별★이름", 107: long81, 108: "알 수 없음", 109: "파이프|이름",
                  110: long80, 113: "<b>굵게</b>", 114: "제어\n문자", 115: "늦게 오는 아이템", 116: "O'Neil 경비병 (Red/Blue)",
                  117: "1.60.0 - 시험 아이템"},
        "spells": {2001: "화염구", 2002: "1.60.0 - 아이템 - 시험", 2004: "번개 화살"},
        "quests": {3001: long100, 3002: long101, 3003: "숲의 그림자"},
    }
    items = [101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 113, 114, 115, 116, 117]
    b1 = svc_rec("items", items, "wn000001")
    b2 = svc_rec("spells", [2001, 2002, 2003, 2004], "wn000002")
    b3 = svc_rec("quests", [3001, 3002, 3003, 3004], "wn000003")
    m, be = svc_mock("warm_svc_batch", [b1, b2, b3], names=names, settle=False)
    m.lua.execute("WARM.fail.items[104] = true; WARM.silent.items[105] = 99; WARM.silent.items[115] = 1; "
                  "WARM.fail.spells[2003] = true; WARM.fail.quests[3004] = true")
    check("warm_svc_batch: 서비스가 묶음을 주기 전에는 NAMES·요청 없음", not frames(m, "NAMES") and not wreqs(m, "items"))
    check("warm_svc_batch: 첫 CP 에 응답한 묶음이 시작됨(QS start)", svc_wait(m, "wn000001", 90) and svc_qs(m, "wn000001", "start"))
    st = svc_qs(m, "wn000001", "start")[0]
    check("warm_svc_batch: QS start ids=16, api=req,ev,rd", st.get("ids") == "16" and st.get("api") == "req,ev,rd", str(st))
    d1 = svc_done(m, "wn000001")
    pairs = svc_pairs(m, "wn000001")
    want_names = {"i101": "가죽 장화", "i102": "철제 투구", "i110": long80, "i115": "늦게 오는 아이템", "i116": "O'Neil 경비병 (Red/Blue)",
                  "i117": "1.60.0 - 시험 아이템"}
    check("warm_svc_batch: 이름 쌍 i<id>: 정상·80자·허용 기호·내부 이름 모양 아이템 이름 6개(재요청으로 받은 115 포함)", pairs == want_names, str(pairs))
    check("warm_svc_batch: o2=서버에 없음(104), o3=응답 없음(105, 한 번 다시 요청한 뒤)", svc_codes(m, "wn000001", 2) == [104] and svc_codes(m, "wn000001", 3) == [105],
          f"{svc_codes(m, 'wn000001', 2)} {svc_codes(m, 'wn000001', 3)}")
    check("warm_svc_batch: o4=쓸 수 없는 응답(영어 103, 기호 106, 81자 107, 자리표시 108, 마크업 109·113, 이름 없음 111, 제어문자 114)",
          sorted(svc_codes(m, "wn000001", 4)) == [103, 106, 107, 108, 109, 111, 113, 114], str(svc_codes(m, "wn000001", 4)))
    allcodes = svc_codes(m, "wn000001", 2) + svc_codes(m, "wn000001", 3) + svc_codes(m, "wn000001", 4)
    check("warm_svc_batch: 이름이 온 id 는 o* 목록에 없음", not (set(allcodes) & {101, 102, 110, 115, 116, 117}))
    check("warm_svc_batch: done why=done, ok=6 none=1 rej=8 to=1(합 16 = ids)", d1.get("why") == "done" and svc_counts(d1) == (6, 1, 8, 1) and sum(svc_counts(d1)) == 16, str(d1))
    check("warm_svc_batch: done fr = 보낸 NAMES(nc) 프레임 수", int(d1.get("fr", -1)) == len(svc_frames(m, "wn000001")) > 0, str(d1))
    rs = d1.get("rs", "").split("~")
    check("warm_svc_batch: rs 표본 3개, 형식 <id>:<이유>:<원문>", len(rs) == 3 and all(re.fullmatch(r"\d+:[a-z]+:.*", x) for x in rs)
          and all(int(x.split(":")[0]) in {103, 106, 107, 108, 109, 111, 113, 114} for x in rs), str(rs))
    reasons = {int(x.split(":")[0]): x.split(":")[1] for x in rs}
    check("warm_svc_batch: 표본 이유(영어는 nohangul, 기호는 symbol, 81자는 long)", reasons.get(103, "nohangul") == "nohangul" and reasons.get(106, "symbol") == "symbol"
          and reasons.get(107, "long") == "long", str(rs))
    q = wreqs(m, "items")
    check("warm_svc_batch: 요청은 id 마다 한 번, 이벤트가 안 온 105·115 만 한 번 더", sorted(q) == sorted(items + [105, 115]), str(q))
    check("warm_svc_batch: 입력 방식의 저장 변수는 쓰지 않음(warm 표 없음)", "warm" not in wsv(m), str(wsv(m).keys()))
    check("warm_svc_batch: 이벤트 등록 해제, 실행 상태 idle", not has_event(m, "ITEM_DATA_LOAD_RESULT") and not D(m).WarmBusy() and D(m).warm.svc is None)
    check("warm_svc_batch: 채팅은 묶음 시작·끝 한 줄씩", wsay(m, "warm(서비스) 묶음 시작: items 16개") and wsay(m, "묶음 끝: items 16개 중 이름 6, 서버에 없음 1, 이름 못 씀 8, 응답 없음 1")
          and wsay(m, "남은 약 8개를 이어서 받습니다"), str(m.chat[-4:]))
    # ---- more=1: 끝나고 3초 뒤 CP 를 한 번 더 보내 다음 묶음(주문)을 받음
    check("warm_svc_batch: 둘째 묶음(주문)이 이어서 끝남", svc_wait(m, "wn000002", 60))
    t_done1 = [t for t, f in be.seen if f["kind"] == "QS" and f["fields"].get("cid") == "wn000001" and f["fields"].get("ev") == "done"][0]
    t_cp2 = [t for t, f in be.seen if f["kind"] == "CP"][1]
    check("warm_svc_batch: 다음 CP 는 묶음이 끝나고 3초 뒤(3.0~3.8초)", 3.0 <= t_cp2 - t_done1 <= 3.8, f"{t_cp2 - t_done1:.2f}")
    d2 = svc_done(m, "wn000002")
    check("warm_svc_batch: 주문 묶음은 s<id> 키만: 화염구·번개 화살, o2=2003, o4=2002(내부 이름), ok=2 none=1 rej=1 to=0",
          svc_pairs(m, "wn000002") == {"s2001": "화염구", "s2004": "번개 화살"} and svc_codes(m, "wn000002", 2) == [2003] and svc_codes(m, "wn000002", 4) == [2002]
          and svc_counts(d2) == (2, 1, 1, 0) and d2.get("why") == "done" and d2.get("rs", "").startswith("2002:internal:1.60.0"), str((svc_pairs(m, "wn000002"), d2)))
    check("warm_svc_batch: 주문 묶음의 QS start 에도 api=req,ev,rd", svc_qs(m, "wn000002", "start")[0].get("api") == "req,ev,rd")
    check("warm_svc_batch: 셋째 묶음(퀘스트)이 이어서 끝남", svc_wait(m, "wn000003", 60))
    d3 = svc_done(m, "wn000003")
    check("warm_svc_batch: 퀘스트는 q<id> 키, 100자까지 허용(3001), 101자(3002)는 o4, 서버에 없음 3004 는 o2",
          svc_pairs(m, "wn000003") == {"q3001": long100, "q3003": "숲의 그림자"} and svc_codes(m, "wn000003", 4) == [3002] and svc_codes(m, "wn000003", 2) == [3004]
          and svc_counts(d3) == (2, 1, 1, 0), str((svc_pairs(m, "wn000003"), d3)))
    keyl = {"wn000001": "i", "wn000002": "s", "wn000003": "q"}
    bad = [(c, k) for c, lt in keyl.items() for f in svc_frames(m, c) for k in f["fields"] if k != "nc" and not re.fullmatch(r"o[234]", k) and not re.fullmatch(lt + r"\d+", k)]
    check("warm_svc_batch: 이름 키 글자는 묶음 종류(wk)와 같음(i/s/q 가 섞이지 않음)", not bad, str(bad))
    m.advance(30)
    check("warm_svc_batch: 마지막 묶음(more=0) 뒤에는 CP 를 더 보내지 않음(CP 는 3개)", len(be.cp) == 3, str(len(be.cp)))
    check("warm_svc_batch: CP 필드는 cpid, slot, cv=1 뿐(새 필드 없음), 프레임 줄도 같음", svc_cp_ok(be) and svc_cp_lines_ok(m), str(be.cp[:2]))
    ln = svc_lines(m)
    check("warm_svc_batch: 수집 NAMES 줄은 모두 3500바이트 이하, 프레임당 이름 8개 이하",
          ln and max(ln) <= 3500 and all(sum(1 for k in f["fields"] if re.fullmatch(r"[isq]\d+", k)) <= 8 for c in keyl for f in svc_frames(m, c)), str(max(ln or [0])))
    check("warm_svc_batch: 결과 코드 목록은 필드당 id 40개 이하", all(len(f["fields"].get(f"o{c}", "").split(",")) <= 40 for k in keyl for f in svc_frames(m, k) for c in (2, 3, 4)))
    # ---- 입력 방식도 그대로 동작: 서비스 묶음 뒤 입력 명령으로 실행하면 저장 변수에 쓰고 프레임은 보내지 않는다
    set_ids(m, {"items": [9001, 9002]})
    set_names(m, {"items": {9001: "손으로 입력한 아이템"}})
    n_fr = len(frames(m))
    check("warm_svc_batch: 입력 방식은 서비스 묶음 뒤에도 동작(저장 변수에 응답·이름, 프레임 없음)", wrun(m, "items", 60) and wdone(m, "items") == {9001: 1, 9002: 1}
          and wnames(m, "items") == {9001: "손으로 입력한 아이템"} and len(frames(m)) == n_fr, str(wsv(m).get("warm")))
    common("warm_svc_batch", m)

    # ---- rate: 서비스가 준 값(1~4)을 그 묶음에만 쓴다. 없으면 기본(틱당 2)
    ids = list(range(1, 81))
    nm = {"items": {i: f"이름 {i}" for i in ids}}
    for rate, cap in ((None, 2), (1, 1), (4, 4)):
        kw = {} if rate is None else {"rate": rate}
        mr, ber = svc_mock(f"warm_svc_rate{rate}", [svc_rec("items", ids, "wnrate01", **kw)], names=nm)
        check(f"warm_svc_batch: rate {rate or '없음'}: 묶음이 끝남", svc_wait(mr, "wnrate01", 120) and svc_done(mr, "wnrate01").get("why") == "done")
        mx = max(by_time(mr).values())
        check(f"warm_svc_batch: rate {rate or '없음'}: 틱당 요청 {cap}회 이하(관측 최대 {mx})", 0 < mx <= cap and (rate == 1 or mx == cap), str(mx))
        check(f"warm_svc_batch: rate {rate or '없음'}: 80개 이름이 모두 옴", len(svc_pairs(mr, "wnrate01")) == 80 and svc_counts(svc_done(mr, "wnrate01")) == (80, 0, 0, 0))
        common(f"warm_svc_rate{rate}", mr)
    mr.lua.execute("WowAskDevToolsDB.warmRate = 1")
    mr.slash("warm status")
    check("warm_svc_batch: 묶음이 끝나면 입력 방식은 저장된 warmRate 를 씀(서비스 rate 는 그 묶음에만)", wsay(mr, "속도 틱당 1회"), str(mr.chat[-3:]))
    # ---- 같은 id 가 겹쳐 오면 한 번만 요청·셈
    md, bed = svc_mock("warm_svc_dups", [svc_rec("items", [1, 1, 1], "wndup001")], names={"items": {1: "하나"}})
    svc_wait(md, "wndup001", 60)
    check("warm_svc_batch: 중복 id 는 한 번만 요청·셈(ids=1, ok=1)", svc_qs(md, "wndup001", "start")[0].get("ids") == "1" and svc_counts(svc_done(md, "wndup001")) == (1, 0, 0, 0)
          and wreqs(md, "items") == [1], str(svc_done(md, "wndup001")))
    common("warm_svc_dups", md)
    # ---- 결과 이벤트를 받지 못하는 클라이언트: api 에서 ev 가 빠지고, 읽기만으로도 묶음이 끝난다
    me, bee = svc_mock("warm_svc_noev", [svc_rec("items", [1, 2, 3], "wnnoev01")], names={"items": {1: "하나", 2: "둘", 3: "셋"}}, settle=False)
    me.lua.execute("MOCK.unknownEvents = { ITEM_DATA_LOAD_RESULT = true, GET_ITEM_INFO_RECEIVED = true }")
    svc_wait(me, "wnnoev01", 90)
    check("warm_svc_batch: 이벤트 등록이 안 되면 api=req,rd(ev 빠짐), 5초 뒤 읽기로 이름을 받음",
          svc_qs(me, "wnnoev01", "start")[0].get("api") == "req,rd" and svc_counts(svc_done(me, "wnnoev01")) == (3, 0, 0, 0)
          and svc_pairs(me, "wnnoev01") == {"i1": "하나", "i2": "둘", "i3": "셋"}, str(svc_qs(me, "wnnoev01", "start")))
    common("warm_svc_noev", me)


def sc_warm_svc_frames():
    print("[warm_svc_frames] 서비스 구동 워머: 프레임 3500바이트·이름 8개·코드 목록 40개 상한, pump 규칙, rs 표본 이스케이프")
    # ---- 100자 퀘스트 이름 500개: 프레임마다 이름 8개(= 3500바이트 안), 한 id 도 빠지거나 겹치지 않음
    ids = list(range(1000, 1500))
    m, be = svc_mock("warm_svc_frames_q", [svc_rec("quests", ids, "wnbig001", rate=4)], names={"quests": {i: "나" * 100 for i in ids}})
    check("warm_svc_frames: 500개 묶음이 끝남", svc_wait(m, "wnbig001", 300))
    d = svc_done(m, "wnbig001")
    fr = svc_frames(m, "wnbig001")
    pc = [sum(1 for k in f["fields"] if re.fullmatch(r"q\d+", k)) for f in fr]
    ln = svc_lines(m)
    check("warm_svc_frames: ok=500, done fr = 프레임 수 = 63(8개씩, 마지막 4개)", svc_counts(d) == (500, 0, 0, 0) and int(d["fr"]) == len(fr) == 63 and max(pc) == 8 and pc[-1] == 4, f"{d} {max(pc)} {len(fr)}")
    check("warm_svc_frames: 모든 줄 3500바이트 이하(8개 x 300바이트 이름)", ln and max(ln) <= 3500 and len(ln) == 63, str(max(ln or [0])))
    p = svc_pairs(m, "wnbig001")
    check("warm_svc_frames: 500개 이름이 한 번씩 모두 옴", sorted(int(k[1:]) for k in p) == ids and all(v == "나" * 100 for v in p.values()), str(len(p)))
    fa = frames(m)
    s0 = [f["seq"] for f in frames(m, "QS") if f["fields"].get("cid") == "wnbig001" and f["fields"].get("ev") == "start"][0]
    s1 = [f["seq"] for f in frames(m, "QS") if f["fields"].get("cid") == "wnbig001" and f["fields"].get("ev") == "done"][0]
    pump_groups = sum(1 for f in fa if f["kind"] == "PUMP" and s0 < f["seq"] <= s1 + 14) // 14   # 묶음 중의 pump 와 done 뒤 마지막 pump
    total = sum(ln)
    check("warm_svc_frames: pump 는 바이트(12000)가 쌓였을 때와 끝에서만(프레임마다 아님: 63프레임에 약 13번)", total // (12000 + 3500) <= pump_groups <= total // 12000 + 2, f"{pump_groups} {total}")
    after = [fa[i + 1]["kind"] for i, f in enumerate(fa[:-1]) if f["kind"] == "NAMES" and "nc" in f["fields"]]
    check("warm_svc_frames: NAMES(nc) 바로 뒤가 PUMP 인 경우는 pump 묶음 수 이하", after.count("PUMP") <= pump_groups, f"{after.count('PUMP')} {pump_groups}")
    common("warm_svc_frames_q", m)

    # ---- 결과 코드만 500개(서버에 없음): o2 는 필드당 40개 이하, 13프레임
    ids2 = list(range(2000, 2500))
    m2, be2 = svc_mock("warm_svc_frames_o2", [svc_rec("items", ids2, "wnnone01", rate=4)])
    m2.lua.execute("for id = 2000, 2499 do WARM.fail.items[id] = true end")
    check("warm_svc_frames: 서버에 없는 500개 묶음이 끝남", svc_wait(m2, "wnnone01", 300))
    d2 = svc_done(m2, "wnnone01")
    fr2 = svc_frames(m2, "wnnone01")
    lens = [len(f["fields"].get("o2", "").split(",")) for f in fr2]
    check("warm_svc_frames: none=500, o2 목록 40개씩 13프레임(마지막 20개), 이름 쌍 없음", svc_counts(d2) == (0, 500, 0, 0) and int(d2["fr"]) == len(fr2) == 13
          and max(lens) == 40 and lens[-1] == 20 and not svc_pairs(m2, "wnnone01"), f"{d2} {lens}")
    check("warm_svc_frames: o2 의 id 는 500개 모두 한 번씩", sorted(svc_codes(m2, "wnnone01", 2)) == ids2)
    common("warm_svc_frames_o2", m2)

    # ---- 섞인 묶음: 이름·o2·o3·o4 가 한 프레임에 같이 담길 수 있고 상한을 넘지 않음
    ids3 = list(range(3000, 3300))
    nm3 = {i: ("가나다 " + str(i) if i % 5 else "English " + str(i)) for i in ids3}
    m3, be3 = svc_mock("warm_svc_frames_mix", [svc_rec("spells", ids3, "wnmix001", rate=4)], names={"spells": nm3})
    m3.lua.execute("for id = 3000, 3299 do if id % 7 == 0 then WARM.fail.spells[id] = true end end "
                   "for id = 3000, 3299 do if id % 11 == 0 then WARM.silent.spells[id] = 99 end end")
    check("warm_svc_frames: 섞인 300개 묶음이 끝남", svc_wait(m3, "wnmix001", 300))
    d3 = svc_done(m3, "wnmix001")
    fr3 = svc_frames(m3, "wnmix001")
    allp = sum(1 for f in fr3 for k in f["fields"] if re.fullmatch(r"s\d+", k))
    check("warm_svc_frames: 섞인 묶음: ok+none+rej+to = 300, 이름 쌍 수 = ok, 목록 id 수 = none/to/rej",
          sum(svc_counts(d3)) == 300 and allp == int(d3["ok"]) and len(svc_codes(m3, "wnmix001", 2)) == int(d3["none"])
          and len(svc_codes(m3, "wnmix001", 3)) == int(d3["to"]) and len(svc_codes(m3, "wnmix001", 4)) == int(d3["rej"]) and int(d3["to"]) > 0 and int(d3["rej"]) > 0, str(d3))
    ok_all = all(sum(1 for k in f["fields"] if re.fullmatch(r"s\d+", k)) <= 8 and all(len(f["fields"].get(f"o{c}", "x").split(",")) <= 40 for c in (2, 3, 4)) for f in fr3)
    check("warm_svc_frames: 섞인 묶음: 프레임당 이름 8개 이하, 목록 40개 이하, 줄 3500바이트 이하", ok_all and max(svc_lines(m3)) <= 3500, str(max(svc_lines(m3))))
    named = set(int(k[1:]) for f in fr3 for k in f["fields"] if re.fullmatch(r"s\d+", k))
    check("warm_svc_frames: 섞인 묶음: 이름 쌍과 o* 가 겹치지 않고, 모든 id 가 어딘가에 한 번씩", not (named & set(svc_codes(m3, "wnmix001", 2) + svc_codes(m3, "wnmix001", 3) + svc_codes(m3, "wnmix001", 4)))
          and sorted(named | set(svc_codes(m3, "wnmix001", 2) + svc_codes(m3, "wnmix001", 3) + svc_codes(m3, "wnmix001", 4))) == ids3)
    common("warm_svc_frames_mix", m3)

    # ---- 바이트 상한: 상한을 1200 으로 줄이면 8자리 id + 100자 이름(약 311바이트)은 프레임에 3개까지만 담기고 줄은 상한 안(결과 코드 목록도 같은 상한을 따른다)
    idb = list(range(90000001, 90000041))
    mbud, bebud = svc_mock("warm_svc_frames_budget", [svc_rec("quests", idb, "wnbud001", rate=4)], names={"quests": {i: "나" * 100 for i in idb if i % 10}})
    mbud.lua.execute("WowAskDevTools.WARM.FRAME_BYTES = 1200; for id = 90000001, 90000040 do if id % 10 == 0 then WARM.fail.quests[id] = true end end")
    check("warm_svc_frames: 상한 1200 묶음이 끝남", svc_wait(mbud, "wnbud001", 120))
    frb = svc_frames(mbud, "wnbud001")
    pcb = [sum(1 for k in f["fields"] if re.fullmatch(r"q\d+", k)) for f in frb]
    check("warm_svc_frames: 상한 1200: 모든 줄 1200바이트 이하, 프레임당 이름 3개 이하, 이름 36개·o2 4개 모두 도착(ok=36 none=4)",
          max(svc_lines(mbud)) <= 1200 and max(pcb) <= 3 and len(svc_pairs(mbud, "wnbud001")) == 36 and sorted(svc_codes(mbud, "wnbud001", 2)) == [i for i in idb if i % 10 == 0]
          and svc_counts(svc_done(mbud, "wnbud001")) == (36, 4, 0, 0), f"{max(svc_lines(mbud))} {pcb} {svc_done(mbud, 'wnbud001')}")
    common("warm_svc_frames_budget", mbud)
    idc = list(range(90001001, 90001061))
    mcod, becod = svc_mock("warm_svc_frames_budget_o2", [svc_rec("items", idc, "wnbud002", rate=4)])
    mcod.lua.execute("WowAskDevTools.WARM.FRAME_BYTES = 300; for id = 90001001, 90001060 do WARM.fail.items[id] = true end")
    check("warm_svc_frames: 상한 300 서버에 없는 60개 묶음이 끝남", svc_wait(mcod, "wnbud002", 120))
    frc = svc_frames(mcod, "wnbud002")
    lc = [len(f["fields"].get("o2", "").split(",")) for f in frc]
    check("warm_svc_frames: 상한 300: 모든 줄 300바이트 이하, o2 한 필드에 id 25개 이하(8자리 id 9바이트씩), 60개 모두 한 번씩 도착",
          max(svc_lines(mcod)) <= 300 and max(lc) <= 25 and len(frc) >= 3 and sorted(svc_codes(mcod, "wnbud002", 2)) == idc and svc_counts(svc_done(mcod, "wnbud002")) == (0, 60, 0, 0),
          f"{max(svc_lines(mcod))} {lc}")
    common("warm_svc_frames_budget_o2", mcod)

    # ---- rs 표본: 최대 3개, 원문 40자, `~`·제어 문자는 바꾸고 `;` `=` `%` `|` 는 프레임 이스케이프로 안전하게 간다. 4번째 거부는 표본 없이 센다
    raw1 = "가;나=다%라~마" + "사" * 50
    nm4 = {1: raw1, 2: "파이프|이름", 3: "제어\n문자", 4: "English Only", 5: "정상 이름"}
    m4, be4 = svc_mock("warm_svc_frames_rs", [svc_rec("items", [1, 2, 3, 4, 5], "wnrs0001")], names={"items": nm4})
    check("warm_svc_frames: rs 시험 묶음이 끝남", svc_wait(m4, "wnrs0001", 60))
    d4 = svc_done(m4, "wnrs0001")
    ent = d4.get("rs", "").split("~")
    check("warm_svc_frames: 거부 4개(rej=4), 표본은 앞의 3개만", svc_counts(d4) == (1, 0, 4, 0) and [e.split(":")[0] for e in ent] == ["1", "2", "3"], str(d4))
    e1 = ent[0].split(":", 2)
    check("warm_svc_frames: 표본 1: 이유 symbol, 원문은 40자로 잘리고 `~` 는 `-` 로 바뀜, `;` `=` `%` 는 그대로 도착",
          e1[1] == "symbol" and e1[2] == "가;나=다%라-마" + "사" * 31 and len(e1[2]) == 40, str(e1))
    check("warm_svc_frames: 표본 2(마크업, 파이프 그대로), 표본 3(제어 문자는 ?)", ent[1] == "2:markup:파이프|이름" and ent[2] == "3:ctrl:제어?문자", str(ent))
    line = [x for x in m4.lines if "|QS|" in x and "ev=done" in x and "wnrs0001" in x][0]
    check("warm_svc_frames: 줄 안의 rs 에는 이스케이프되지 않은 구분자가 없음(; 와 = 는 %3B %3D, | 는 %7C, % 는 %25)",
          "rs=" in line and "%3B" in line and "%3D" in line and "%7C" in line and "%25" in line and "\n" not in line, line[-200:])
    common("warm_svc_frames_rs", m4)


def sc_warm_svc_gate():
    print("[warm_svc_gate] 서비스 구동 워머: 전투·질문·로딩 중 일시 중지와 재개, 한도·stop·오류 종료, busy·거부 이유, CP 미룸")
    ids = list(range(1, 41))
    nm = {"items": {i: f"이름 {i}" for i in ids}}
    # ---- 전투: QS pause 한 번, 요청 없음, 받은 이름은 pause 앞에 flush, 전투가 끝나면 resume 과 done
    m, be = svc_mock("warm_svc_gate", [svc_rec("items", ids, "wngate01", rate=1)], names=nm, settle=False)
    m.run_until(lambda mm: svc_qs(mm, "wngate01", "start") != [] and len(wreqs(mm, "items")) >= 14, 60)
    m.mock.combat = True
    m.advance(0.6)
    n0 = len(wreqs(m, "items"))
    named0 = D(m).warm.cur.named
    m.advance(5)
    check("warm_svc_gate: 전투 중 요청 없음, QS pause why=combat 한 번, 일시 중지 상태", len(wreqs(m, "items")) == n0 and [q.get("why") for q in svc_qs(m, "wngate01", "pause")] == ["combat"]
          and D(m).warm.paused == "combat", str(svc_qs(m, "wngate01", "pause")))
    pseq = [f["seq"] for f in frames(m, "QS") if f["fields"].get("ev") == "pause"][0]
    before = sum(1 for f in svc_frames(m, "wngate01") if f["seq"] < pseq for k in f["fields"] if re.fullmatch(r"i\d+", k))
    check("warm_svc_gate: 멈추기 전에 받은 이름은 pause 보다 앞 프레임으로 모두 보냄", before == named0 > 0, f"{before} {named0}")
    check("warm_svc_gate: 전투 중에는 CP 를 보내지 않음(CollectPoll false)", A(m).CollectPoll("timer") is False)
    m.mock.combat = False
    m.advance(1.0)
    check("warm_svc_gate: 전투가 끝나면 QS resume 한 번 뒤 요청 재개", len(svc_qs(m, "wngate01", "resume")) == 1 and len(wreqs(m, "items")) > n0 and D(m).warm.paused is None)
    # ---- 질문 중
    A(m).Ask("ask", L("서비스 워머 중 질문"))
    m.advance(0.6)
    c1 = len(wreqs(m, "items"))
    m.advance(2)
    check("warm_svc_gate: 질문 중 요청 없음, QS pause why=query", len(wreqs(m, "items")) == c1 and [q.get("why") for q in svc_qs(m, "wngate01", "pause")][-1] == "query", str(svc_qs(m, "wngate01", "pause")))
    wait_idle(m, 90)
    svc_wait(m, "wngate01", 120)
    d = svc_done(m, "wngate01")
    check("warm_svc_gate: 전투·질문 일시 중지 뒤에도 done why=done, 40개 모두(ok=40)", d.get("why") == "done" and svc_counts(d) == (40, 0, 0, 0) and len(svc_pairs(m, "wngate01")) == 40, str(d))
    check("warm_svc_gate: pause/resume 짝이 맞음(2번, 2번)", len(svc_qs(m, "wngate01", "pause")) == 2 and len(svc_qs(m, "wngate01", "resume")) == 2)
    common("warm_svc_gate", m)

    # ---- 로딩 중(월드 진입 8초 안)에 받은 묶음은 요청 없이 일시 중지(loading)했다가 로딩이 끝나면 이어서
    ml, bel = svc_mock("warm_svc_gate_load", [], names={"items": {1: "하나", 2: "둘"}}, settle=False)
    ml.advance(3)
    svc_start(ml, svc_rec("items", [1, 2], "wnload01"))
    ml.advance(2)
    check("warm_svc_gate: 로딩 중에는 요청 없음, QS pause why=loading", not wreqs(ml, "items") and [q.get("why") for q in svc_qs(ml, "wnload01", "pause")] == ["loading"], str(svc_qs(ml, "wnload01", "pause")))
    svc_wait(ml, "wnload01", 60)
    check("warm_svc_gate: 로딩이 끝나면 resume 뒤 끝남(ok=2)", len(svc_qs(ml, "wnload01", "resume")) == 1 and svc_counts(svc_done(ml, "wnload01")) == (2, 0, 0, 0), str(svc_done(ml, "wnload01")))
    common("warm_svc_gate_load", ml)

    # ---- 일시 중지 한도(pause_limit)와 활동 시간 한도(limit): 끝낸 시점까지의 숫자만 보낸다(합 < ids)
    mp, bep = svc_mock("warm_svc_gate_limits", [], names=nm)
    mp.lua.execute("WowAskDevTools.WARM.PAUSE_LIMIT = 5; WowAskDevTools.WARM.TOTAL_LIMIT = 4")
    svc_start(mp, svc_rec("items", ids, "wnlim001", rate=1))
    mp.run_until(lambda mm: svc_done(mm, "wnlim001") is not None, 60)
    dl = svc_done(mp, "wnlim001")
    check("warm_svc_gate: 활동 시간 한도면 done why=limit, 처리한 만큼만 셈(합 < 40), 이름도 그만큼 보냄", dl.get("why") == "limit" and 0 < sum(svc_counts(dl)) < 40
          and len(svc_pairs(mp, "wnlim001")) == int(dl["ok"]) and not D(mp).WarmBusy() and not has_event(mp, "ITEM_DATA_LOAD_RESULT"), str(dl))
    mp.mock.combat = True
    svc_start(mp, svc_rec("items", ids, "wnlim002", rate=1))
    mp.advance(7)
    dp = svc_done(mp, "wnlim002")
    check("warm_svc_gate: 일시 중지가 한도(5초)를 넘으면 done why=pause_limit, 숫자 0", dp and dp.get("why") == "pause_limit" and svc_counts(dp) == (0, 0, 0, 0)
          and len(svc_qs(mp, "wnlim002", "pause")) == 1 and not D(mp).WarmBusy(), str(dp))
    common("warm_svc_gate_limits", mp)

    # ---- stop, auto off, 로그아웃은 off 로 끝낸다
    ms, bes = svc_mock("warm_svc_gate_stop", [], names=nm)
    svc_start(ms, svc_rec("items", ids, "wnstop01", rate=1))
    ms.advance(1.5)
    ms.slash("warm stop")
    c = len(wreqs(ms, "items"))
    ms.advance(3)
    ds = svc_done(ms, "wnstop01")
    check("warm_svc_gate: warm stop 이면 done why=off, 요청이 멈춤, 처리한 이름은 보냄", ds and ds.get("why") == "off" and len(wreqs(ms, "items")) == c and not D(ms).WarmBusy()
          and len(svc_pairs(ms, "wnstop01")) == int(ds["ok"]) > 0, str(ds))
    svc_start(ms, svc_rec("items", ids, "wnauto01", rate=1))
    ms.advance(1.5)
    ms.slash("warm auto off")
    da = svc_done(ms, "wnauto01")
    check("warm_svc_gate: warm auto off 는 도는 묶음을 why=off 로 끝내고 저장(warmAuto=false)", da and da.get("why") == "off" and wsv(ms).get("warmAuto") is False and not D(ms).WarmBusy(), str(da))
    ms.slash("warm auto on")
    svc_start(ms, svc_rec("items", ids, "wnlog001", rate=1))
    ms.advance(1.5)
    ms.mock.Fire("PLAYER_LOGOUT")
    dg = svc_done(ms, "wnlog001")
    check("warm_svc_gate: 로그아웃은 done why=off(계약의 why 목록에 logout 없음)", dg and dg.get("why") == "off" and not D(ms).WarmBusy(), str(dg))
    common("warm_svc_gate_stop", ms)

    # ---- 루틴 오류는 묶음만 끝낸다(error), 요청 함수가 5번 연속 오류면 api
    me, bee = svc_mock("warm_svc_gate_err", [], names=nm)
    svc_start(me, svc_rec("items", ids, "wnerr001"))
    me.advance(0.3)
    me.lua.execute("WARM_GATE0 = WowAskDevTools.Gate; WowAskDevTools.Gate = function() error('gate boom') end")
    me.advance(1)
    de = svc_done(me, "wnerr001")
    errs = [U(e) for e in A(me).errors.values()]
    check("warm_svc_gate: 루틴 오류면 done why=error, 상태 idle, A.ReportError 기록", de and de.get("why") == "error" and not D(me).WarmBusy() and any("gate boom" in e for e in errs) and not me.lua_errors, str((de, errs)))
    me.lua.execute("WowAskDevTools.Gate = WARM_GATE0; for k in pairs(WowAsk.errors) do WowAsk.errors[k] = nil end")
    me.lua.execute("C_Item.RequestLoadItemDataByID = function(id) error('boom ' .. id) end")
    svc_start(me, svc_rec("items", ids, "wnapi0001"))
    svc_wait(me, "wnapi0001", 30)
    dpi = svc_done(me, "wnapi0001")
    check("warm_svc_gate: 요청 함수 오류가 연달아 5번이면 done why=api, 결과 없음", dpi and dpi.get("why") == "api" and svc_counts(dpi) == (0, 0, 0, 0) and not me.lua_errors, str(dpi))
    common("warm_svc_gate_err", me)

    # ---- 프레임을 못 보내면(nosend) 묶음을 끝낸다
    mn, ben = svc_mock("warm_svc_gate_nosend", [], names=nm)
    svc_start(mn, svc_rec("items", ids, "wnsend01"))
    mn.lua.execute("C_Log.LogMessage = function() error('log boom') end")
    mn.advance(4)
    check("warm_svc_gate: 프레임을 보낼 수 없으면 묶음을 끝냄(nosend)", D(mn).warm.last == "nosend" and not D(mn).WarmBusy(), str(D(mn).warm.last))

    # ---- busy: 입력 방식, 다른 서비스 묶음, probe, NPC 이름 수집이 도는 동안은 거부하고 도는 것에는 영향이 없다
    mb, beb = svc_mock("warm_svc_gate_busy", [], names={"items": {i: f"이름 {i}" for i in range(1, 31)}})
    set_ids(mb, {"items": list(range(1, 31))})
    mb.slash("warm rate 1")
    mb.slash("warm items")
    mb.slash("warm yes")
    mb.advance(1)
    svc_start(mb, svc_rec("items", [101, 102], "wnbusy01"))
    check("warm_svc_gate: 입력 방식이 도는 중이면 done why=busy, 서비스 요청 없음", svc_done(mb, "wnbusy01") and svc_done(mb, "wnbusy01").get("why") == "busy"
          and 101 not in wreqs(mb, "items") and D(mb).warm.svc is None, str(svc_done(mb, "wnbusy01")))
    check("warm_svc_gate: 입력 방식 실행은 영향 없이 끝남(저장 변수에 30개)", mb.run_until(lambda mm: not D(mm).WarmBusy(), 120) and len(wdone(mb, "items")) == 30)
    svc_start(mb, svc_rec("items", list(range(1, 31)), "wnbusy02", rate=1))
    mb.advance(0.5)
    svc_start(mb, svc_rec("items", [201], "wnbusy03"))
    check("warm_svc_gate: 서비스 묶음이 도는 중 다른 레코드는 done why=busy, 첫 묶음은 계속", svc_done(mb, "wnbusy03").get("why") == "busy" and D(mb).warm.svc is not None and D(mb).warm.svc.cid == "wnbusy02")
    c = len(mb.chat)
    mb.slash("warm items")
    mb.slash("warm yes")
    mb.slash("warm probe objects")
    check("warm_svc_gate: 서비스 묶음이 도는 중 입력 방식·probe 는 시작하지 않음(안내만)", wsay(mb, "이미 실행 중입니다", c) and wsay(mb, "warm 이 도는 중에는", c) and D(mb).warm.svc.cid == "wnbusy02", str(mb.chat[c:]))
    mb.slash("warm status")
    check("warm_svc_gate: status 에 서비스 실행 중 표시와 서비스 구동 켜짐", wsay(mb, "warm 실행 중(서비스): items") and wsay(mb, "서비스 구동 켜짐"), str(mb.chat[-3:]))
    svc_wait(mb, "wnbusy02", 120)
    check("warm_svc_gate: 첫 묶음은 끝까지 감(ok=30)", svc_counts(svc_done(mb, "wnbusy02")) == (30, 0, 0, 0))
    mb.slash("warm status")
    check("warm_svc_gate: status 에 지난 서비스 묶음 요약", wsay(mb, "지난 서비스 묶음: items 30개 중 이름 30"), str(mb.chat[-3:]))
    n_req = len(wreqs(mb, "items"))
    mb.lua.execute("WowAskDevTools.warm.probe = {}")
    svc_start(mb, svc_rec("items", [301], "wnbusy04"))
    mb.lua.execute("WowAskDevTools.warm.probe = nil; WowAskDevTools.npcn.state = 'running'")
    svc_start(mb, svc_rec("items", [301], "wnbusy05"))
    mb.lua.execute("WowAskDevTools.npcn.state = 'idle'")
    check("warm_svc_gate: probe 중·NPC 이름 수집 중에도 done why=busy, 요청 없음", svc_done(mb, "wnbusy04").get("why") == "busy" and svc_done(mb, "wnbusy05").get("why") == "busy"
          and len(wreqs(mb, "items")) == n_req)
    common("warm_svc_gate_busy", mb)

    # ---- 서비스 묶음이 도는 동안 수집 확인(CP)은 미뤄진다(D.WarmBusy)
    mc, bec = svc_mock("warm_svc_gate_poll", [], names=nm)
    svc_start(mc, svc_rec("items", ids, "wnpoll01", rate=1))
    mc.advance(1)
    check("warm_svc_gate: 서비스 묶음이 도는 중 CP 는 미룸(CollectPoll false)", A(mc).CollectPoll("timer") is False and D(mc).WarmBusy())
    svc_wait(mc, "wnpoll01", 120)
    mc.advance(1)
    n_cp = len(bec.cp)
    check("warm_svc_gate: 묶음이 끝나면 CP 를 다시 보낼 수 있음(more=0 이라 자동으로는 보내지 않음)", not D(mc).WarmBusy() and A(mc).CollectPoll("timer") is True and len(bec.cp) == n_cp + 1)
    common("warm_svc_gate_poll", mc)


def sc_warm_svc_isolation():
    print("[warm_svc_isolation] 서비스 구동 워머: 배포 애드온만이면 why=kind, warmAuto=false 면 why=off, 형식·로캘·api 거부, CP 불변, warmAuto 저장")
    rel_lua = ("RELREQ = 0\nC_Item.RequestLoadItemDataByID = function(id) RELREQ = RELREQ + 1 end\n"
               "C_Item.GetItemNameByID = function(id) return nil end\n")
    # ---- 배포 애드온만 로드: 27.7절대로 why=kind, 요청 없음, CP 필드 그대로
    be = Backend(default={"delay": 3.0})
    be.collect = lambda fl: svc_rec("items", [1, 2, 3], "wnrel001") if len(be.cp) == 1 else {"status": "idle", "again": 0}
    m = new_mock("warm_svc_release", be, collect_poll=True)
    m.boot()
    m.lua.execute(L(rel_lua))
    m.advance(16)
    d = svc_done(m, "wnrel001")
    check("warm_svc_isolation: 배포 애드온만 -> CP 응답의 warm_names 레코드는 QS done why=kind, 요청·NAMES 없음", d and d.get("why") == "kind" and m.g.RELREQ == 0 and not frames(m, "NAMES"), str(d))
    check("warm_svc_isolation: 배포 애드온만 -> 전역 WowAskDevTools·WowAskDevToolsDB 없음, CP 필드 불변", m.g.WowAskDevTools is None and m.g.WowAskDevToolsDB is None and svc_cp_lines_ok(m) and svc_cp_ok(be))
    A(m).CollectStart(lrec(m, svc_rec("items", [1], "wnrel002")))
    m.advance(1)
    check("warm_svc_isolation: 배포 애드온만 -> 직접 받은 레코드도 why=kind", svc_done(m, "wnrel002").get("why") == "kind" and m.g.RELREQ == 0)
    common("warm_svc_release", m)
    # 제목 수집이 꺼져 있으면 why=off(배포 애드온의 기존 규칙)
    be2 = Backend(default={"delay": 3.0})
    m2 = new_mock("warm_svc_release_off", be2, collect_poll=True)
    m2.boot("WowAskDB = { state = { collect = false } }")
    A(m2).CollectStart(lrec(m2, svc_rec("items", [1], "wnrel003")))
    m2.advance(1)
    check("warm_svc_isolation: 배포 애드온 + 제목 수집 꺼짐 -> why=off(기존 규칙)", svc_done(m2, "wnrel003").get("why") == "off")
    common("warm_svc_release_off", m2)

    # ---- 개발 애드온을 로드하고 warmAuto=false: why=off, 요청 없음, CP 필드는 그대로
    be3 = Backend(default={"delay": 3.0})
    be3.collect = lambda fl: svc_rec("items", [1, 2, 3], "wnoff001") if len(be3.cp) == 1 else {"status": "idle", "again": 0}
    m3 = new_mock("warm_svc_off", be3, collect_poll=True, extra_addons=[DEV_ADDON])
    m3.boot("WowAskDevToolsDB = { warmAuto = false }")
    m3.lua.execute(L(rel_lua))
    m3.advance(16)
    d3 = svc_done(m3, "wnoff001")
    check("warm_svc_isolation: warmAuto=false -> CP 응답의 레코드는 QS done why=off, 요청·NAMES·start 없음",
          d3 and d3.get("why") == "off" and svc_counts(d3) == (0, 0, 0, 0) and m3.g.RELREQ == 0 and not frames(m3, "NAMES") and not svc_qs(m3, "wnoff001", "start"), str(d3))
    check("warm_svc_isolation: warmAuto=false -> CP 필드는 cpid, slot, cv=1 뿐", svc_cp_lines_ok(m3) and svc_cp_ok(be3), str(be3.cp))
    m3.slash("warm auto")
    m3.slash("warm status")
    check("warm_svc_isolation: warm auto 는 상태를 보이고 status 에도 서비스 구동 꺼짐", wsay(m3, "warm 서비스 구동: 꺼짐") and wsay(m3, "서비스 구동 꺼짐"), str(m3.chat[-3:]))
    common("warm_svc_off", m3)

    # ---- 기본(저장 값 없음)은 켜짐. 켜짐일 때 CP 필드도 그대로, 알 수 없는 kind 는 기존 규칙(kind)
    be4 = Backend(default={"delay": 3.0})
    be4.collect = lambda fl: svc_rec("items", [1], "wnon00001") if len(be4.cp) == 1 else {"status": "idle", "again": 0}
    m4 = new_mock("warm_svc_default", be4, collect_poll=True, extra_addons=[DEV_ADDON])
    m4.boot()
    m4.lua.execute(L(WARM_LUA))
    set_names(m4, {"items": {1: "하나"}})
    m4.advance(16)
    svc_wait(m4, "wnon00001", 30)
    d4 = svc_done(m4, "wnon00001")
    check("warm_svc_isolation: 저장 값이 없으면 켜짐(기본): 묶음이 실행되어 이름을 보냄", d4 and d4.get("why") == "done" and svc_pairs(m4, "wnon00001") == {"i1": "하나"}, str(d4))
    check("warm_svc_isolation: 켜짐에서도 CP 필드는 cpid, slot, cv=1 뿐", svc_cp_lines_ok(m4) and svc_cp_ok(be4), str(be4.cp))
    m4.slash("warm auto")
    check("warm_svc_isolation: 기본 상태 표시는 켜짐, 저장 변수를 만들지 않음", wsay(m4, "warm 서비스 구동: 켜짐") and "warmAuto" not in wsv(m4), str(wsv(m4)))
    A(m4).CollectStart(lrec(m4, {"status": "collect", "cid": "wnkind001", "kind": "warm_things", "wk": "items", "ids": [1]}))
    m4.advance(1)
    check("warm_svc_isolation: 알 수 없는 kind 는 기존 규칙(why=kind)으로 거부", svc_done(m4, "wnkind001").get("why") == "kind")
    common("warm_svc_default", m4)

    # ---- warmAuto 저장: off -> 저장 -> 리로드 뒤에도 off, on -> 저장(true) -> 리로드 뒤 켜짐
    m5, be5 = svc_mock("warm_svc_persist", [], names={"items": {1: "하나"}})
    m5.slash("warm auto off")
    check("warm_svc_isolation: warm auto off 는 warmAuto=false 를 저장", wsv(m5).get("warmAuto") is False and wsay(m5, "warm 서비스 구동: 꺼짐"), str(wsv(m5)))
    sv = sv_source(m5)
    be6 = Backend(default={"delay": 3.0})
    be6.collect = lambda fl: svc_rec("items", [1], "wnper0001") if len(be6.cp) == 1 else {"status": "idle", "again": 0}
    m6 = new_mock("warm_svc_persist", be6, keep_work=True, slots=False, collect_poll=True, extra_addons=[DEV_ADDON])
    m6.boot(sv)
    m6.lua.execute(L(WARM_LUA))
    m6.advance(16)
    check("warm_svc_isolation: /reload 뒤에도 꺼짐 유지 -> 레코드는 why=off", wsv(m6).get("warmAuto") is False and svc_done(m6, "wnper0001") and svc_done(m6, "wnper0001").get("why") == "off")
    m6.slash("warm auto on")
    check("warm_svc_isolation: warm auto on 은 warmAuto=true 를 저장", wsv(m6).get("warmAuto") is True and wsay(m6, "warm 서비스 구동: 켜짐"))
    m6.slash("warm auto maybe")
    check("warm_svc_isolation: warm auto 의 알 수 없는 인자는 사용법", wsay(m6, "사용법: /wask warm auto [on|off]"))
    set_names(m6, {"items": {1: "하나"}})
    svc_start(m6, svc_rec("items", [1], "wnper0002"))
    svc_wait(m6, "wnper0002", 30)
    check("warm_svc_isolation: 다시 켜면 받은 묶음을 실행", svc_done(m6, "wnper0002").get("why") == "done" and svc_pairs(m6, "wnper0002") == {"i1": "하나"})
    common("warm_svc_persist", m6)

    # ---- 형식 검증: why=bad, 요청 없음, start 프레임 없음
    mv, bev = svc_mock("warm_svc_bad", [], names={"items": {1: "하나"}})
    mv.lua.execute(L(rel_lua))
    cases = [("wk 가 objects", {"wk": "objects"}), ("wk 가 npcs", {"wk": "npcs"}), ("wk 없음", {"wk": None}), ("ids 가 비어 있음", {"ids": []}), ("ids 에 0", {"ids": [0]}),
             ("ids 에 소수", {"ids": [1.5]}), ("ids 에 음수", {"ids": [-1]}), ("ids 가 범위 밖", {"ids": [100000000]}), ("ids 501개", {"ids": list(range(1, 502))}),
             ("ids 가 표가 아님", {"ids": 5}), ("rate 0", {"rate": 0}), ("rate 5", {"rate": 5}), ("rate 1.5", {"rate": 1.5}), ("rate 가 문자열", {"rate": "2"})]
    for i, (tag, patch) in enumerate(cases):
        rec = svc_rec("items", [1], f"wnbad{i:04d}")
        for k, v in patch.items():
            if v is None:
                rec.pop(k)
            else:
                rec[k] = v
        r = svc_start(mv, rec)
        dd = svc_done(mv, f"wnbad{i:04d}")
        check(f"warm_svc_isolation: 거부({tag}) why=bad, 시작 안 함, 요청·start 없음", r is False and dd and dd.get("why") == "bad" and mv.g.RELREQ == 0 and not svc_qs(mv, f"wnbad{i:04d}", "start")
              and not D(mv).WarmBusy(), str(dd))
    r = svc_start(mv, svc_rec("items", [1], ""))
    check("warm_svc_isolation: cid 가 없으면 아무 프레임도 보내지 않고 시작하지 않음", r is False and not D(mv).WarmBusy() and not [q for q in qs_frames(mv, "done") if q.get("cid") in ("", None)])
    ok500 = svc_start(mv, svc_rec("items", list(range(1, 501)), "wnbad5000", rate=4))
    check("warm_svc_isolation: id 500개와 rate 4 는 시작", ok500 is True and D(mv).WarmBusy() and D(mv).warm.svc.n == 500)
    mv.slash("warm stop")
    common("warm_svc_bad", mv)

    # ---- 영어 클라이언트와 api 없음
    ml, bel = svc_mock("warm_svc_locale", [], names={"items": {1: "하나"}})
    ml.lua.execute(L(rel_lua))
    ml.lua.execute('MOCK.locale = "enUS"')
    svc_start(ml, svc_rec("items", [1], "wnloc0001"))
    check("warm_svc_isolation: 한국어 클라이언트가 아니면 why=locale, 요청 없음", svc_done(ml, "wnloc0001").get("why") == "locale" and ml.g.RELREQ == 0)
    ml.lua.execute('MOCK.locale = "koKR"; C_Spell.RequestLoadSpellData = nil')
    svc_start(ml, svc_rec("spells", [1], "wnapi0001"))
    check("warm_svc_isolation: 요청 함수가 없으면 why=api(start 없음)", svc_done(ml, "wnapi0001").get("why") == "api" and not svc_qs(ml, "wnapi0001", "start") and not D(ml).WarmBusy())
    ml.lua.execute("C_Item.GetItemNameByID = nil; C_Item.GetItemInfo = nil")
    svc_start(ml, svc_rec("items", [1], "wnapi0002"))
    check("warm_svc_isolation: 읽기 함수가 없으면 why=api", svc_done(ml, "wnapi0002").get("why") == "api" and ml.g.RELREQ == 0)
    ml.lua.execute("C_Item = nil")
    svc_start(ml, svc_rec("items", [1], "wnapi0003"))
    check("warm_svc_isolation: C_Item 표 자체가 없어도 why=api, 오류 없음", svc_done(ml, "wnapi0003").get("why") == "api" and not ml.lua_errors)
    common("warm_svc_locale", ml)



# ---------------------------------------------------------------------------- 서비스-애드온 왕복 (계약 docs/11 52절)
# 위의 서비스 구동 시험(warm_svc_*)은 애드온만, tools/wowf_ask_dev/test_warm_names.py 는 서비스만 각자의 계약 해석으로 시험한다. 이 절은 둘을 붙인다:
# mock 게임의 로그 줄을 실제 서비스(AskService.handle_line → parse_frame → 확장 wask_dev.extension.DevExtension → WarmCollector)에 그대로 먹이고,
# 서비스가 실제 SlotStore 로 쓴 슬롯 레코드를 애드온이 읽어 간다. 확장은 개발 실행기의 시작 훅과 같은 함수(wask_dev.extension.attach)로 붙인다.
# 프레임 해석기와 상태 파일은 서비스 쪽 것을 쓰고, 합성 DB 와 임시 폴더만 쓴다.

_RT = {}


def rt_mods():
    if not _RT:
        tools = os.path.join(os.path.dirname(os.path.dirname(DEV_ADDON)), "tools")
        for d in (os.path.join(tools, "wowf_ask_dev"), os.path.join(tools, "wowf_ask")):
            if d not in sys.path:
                sys.path.insert(0, d)
        import wask.collect as co
        import wask.rpc_bridge as rpcb
        import wask.service as sv
        import wask.slots as sl
        import wask_dev.extension as dx
        import wask_dev.npc_names as nn
        import wask_dev.warm_names as wn
        _RT.update(co=co, nn=nn, rpcb=rpcb, sv=sv, sl=sl, wn=wn, dx=dx)
    return _RT


def make_rt_db(path, rows):
    """rows: {"items": [(id, name_en)], "spells": [...], "quests": [...]} 한국어 이름이 빈 행만 넣는다(wask_dev 의 test_warm_names.make_db 와 같은 표 모양)."""
    import sqlite3
    con = sqlite3.connect(path)
    for t in ("items", "spells", "objects"):
        con.execute(f"CREATE TABLE {t}(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT)")
    con.execute("CREATE TABLE quests(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, "
                "starter_kind TEXT, starter_id INTEGER, ender_kind TEXT, ender_id INTEGER)")
    con.execute("CREATE TABLE npcs(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, ko_source TEXT)")
    con.execute("CREATE TABLE locations(kind TEXT, id INTEGER, role TEXT)")
    for kind, lst in rows.items():
        if kind == "quests":
            con.executemany("INSERT INTO quests(id, name_ko, name_en) VALUES(?,NULL,?)", lst)
        elif kind == "npcs":
            con.executemany("INSERT INTO npcs(id, name_ko, name_en) VALUES(?,NULL,?)", lst)
        else:
            con.executemany(f"INSERT INTO {kind}(id, name_ko, name_en) VALUES(?,NULL,?)", lst)
    con.commit()
    con.close()


class RT:
    """mock 게임 한 세션(또는 /reload 로 이어지는 여러 세션)에 실제 서비스를 붙이는 가짜 백엔드. new_mock(name, backend=rt) 로 쓴다.
    줄은 flush 되는 순서대로 서비스에 들어가고(handle_line), 같은 줄을 서비스의 해석기(parse_frame)로도 풀어 frames 에 모은다."""

    def __init__(self, name, rows, drop=None, dev_env=True):
        M = rt_mods()
        self.M, self.name, self.drop, self.dev_env = M, name, drop, dev_env
        self.dir = Path(R.ROOT) / f"{name}_svc"
        if self.dir.exists():
            shutil.rmtree(self.dir)
        (self.dir / "data" / "db").mkdir(parents=True)
        self.db = self.dir / "data" / "db" / "local.sqlite"
        make_rt_db(self.db, rows)
        self.out, self.frames, self.errors, self.recs = [], [], [], []
        self.base, self.m, self.svc, self.warm, self.npcn, self.ext = 0.0, None, None, None, None, None
        self.sessions = 0
        self.npcn_seen = []                    # NPC 이름 수집기(모든 nc 프레임을 먹는다)에 넘어간 워머 묶음 NAMES 의 cid

    def now(self):
        return self.base + (self.m.now_s - self.m.t0)

    def attach(self, m):
        M = self.M
        if self.m is not None:                 # /reload: 새 mock(새 sid)이 같은 서비스에 붙는다. 서비스 시계는 이어진다
            self.base = self.now() + 1.0
        self.m = m
        self.sessions += 1
        m.on_line.append(self.on_line)
        m.tick_hooks.append(self)
        if self.svc is not None:
            return
        sv, sl, co, dx, rpcb = M["sv"], M["sl"], M["co"], M["dx"], M["rpcb"]
        store = sl.SlotStore(m.slots_dir)      # 서비스의 실제 슬롯 쓰기가 mock 의 슬롯 폴더에 쓴다
        self.store = store
        svc = sv.AskService(self.dir / "game", store, sv.Cache(self.dir / "cache.json"), sv.CostLog(self.dir / "costs.jsonl"),
                            ask_fn=sv.make_fake_ask(delay=0.0), log=self.out.append)
        ch = rpcb.CollectChannel(None, lambda s, c, r: store.write_window(s, c, r), svc.collect_busy)
        svc.collect = co.CollectManager(self.dir, channel=ch, say=self.out.append, db_path=self.db, mono=self.now)
        # 개발 확장: 개발 실행기의 시작 훅과 같은 배선(svc.add_extension, svc._say 로 로그). dev_env=False 는 확장을 붙이지 않은 서비스(= `python -m wask serve`)
        ext = dx.attach(svc, self.dir, ch, self.db) if self.dev_env else None
        warm = ext.warm if ext is not None else None
        if ext is not None:
            self.ext, self.npcn = ext, ext.npcn
            ext.npcn.mono = self.now
            orig_nn = ext.npcn.on_names
            ext.npcn.on_names = lambda sid, payload: (self.npcn_seen.append(payload.get("nc")) if self.warm is not None and payload.get("nc") in self.warm.cids else None) or orig_nn(sid, payload)
        if warm is not None:
            warm.mono = self.now                 # mock 시계(HOLD_SEC 시험용). 벽시계는 날짜 표시에만 쓴다
            orig = warm.on_cp

            def spy(sid, payload):
                r = orig(sid, payload)
                if r is not None:
                    self.recs.append(dict(r))
                return r
            warm.on_cp = spy
        self.svc, self.warm = svc, warm

    def next_due(self):
        return None

    def tick(self, m):
        if self.warm is not None:
            self.warm.tick(self.now())

    def on_line(self, m, line):
        fr = self.M["sv"].parse_frame(line)
        if fr is None:
            return
        self.frames.append((self.now(), fr))
        if self.drop is not None and self.drop(fr):     # 유실 시험: 애드온이 보냈지만 서비스에는 닿지 않은 줄
            return
        try:
            self.svc.handle_line(line)
        except Exception as e:  # noqa: BLE001  (서비스 루프와 같이 한 줄 오류로 멈추지 않고 모아 둔다)
            self.errors.append(f"{type(e).__name__}: {e}")

    # ---- 서비스 쪽 상태 파일
    def jf(self, path):
        return json.loads(Path(path).read_text(encoding="utf-8")) if Path(path).is_file() else None

    def state(self):
        return self.jf(self.warm.state_path)

    def status(self):
        return self.jf(self.warm.status_path)

    def sidecar(self):
        return self.jf(self.warm.sidecar)

    def request(self, kinds, rate=None, stop=False, reset=False):
        argv = ["--repo", str(self.dir)] + (["--stop"] if stop else ["--reset"] if reset else ["--request", kinds]) + (["--rate", str(rate)] if rate else [])
        with umock.patch("sys.stdout", io.StringIO()):
            return self.M["wn"].main(argv)

    # ---- 애드온이 보낸 프레임(서비스 해석기로 푼 것)
    def of(self, kind, **where):
        return [(t, f) for t, f in self.frames if f.kind == kind and all(f.payload.get(k) == v for k, v in where.items())]

    def names(self, cid):
        return [f for _, f in self.of("NAMES", nc=cid)]

    def qs(self, cid, ev):
        return [f.payload for _, f in self.of("QS", cid=cid, ev=ev)]

    def done(self, cid):
        d = self.qs(cid, "done")
        return d[-1] if d else None

    def batch(self, cid):
        """cid 묶음에서 애드온이 보낸 것: 이름 {key: 이름}, o2·o3·o4 id 목록, NAMES 프레임 수."""
        out = {"names": {}, "o2": [], "o3": [], "o4": [], "frames": 0}
        for f in self.names(cid):
            out["frames"] += 1
            for k, v in f.payload.items():
                if re.fullmatch(r"[isq]\d+", k):
                    out["names"][k] = v
                elif k in ("o2", "o3", "o4"):
                    out[k] += [int(x) for x in v.split(",")]
        return out

    def wait_done(self, m, cid, sec=120):
        return m.run_until(lambda mm: self.done(cid) is not None, sec)

    def idle(self, m, sec=300):
        """묶음이 모두 끝나고 서비스가 대기열을 비웠거나(done) 멈출 때까지(error 포함)."""
        return m.run_until(lambda mm: self.warm.inflight is None and self.warm.st["state"] in ("done", "error", "idle"), sec)


def rt_mock(name, rows, names=None, drop=None, boot_sv=None, keep=None, dev=True, dev_env=True, **kw):
    """RT 를 붙인 개발 애드온 mock. 반환: m, rt. keep=이전 rt 이면 /reload(같은 서비스·같은 슬롯 폴더, 새 세션). dev=False 는 배포 애드온만."""
    rt = keep or RT(name, rows, drop=drop, dev_env=dev_env)
    kw2 = dict(kw)
    if keep is not None:
        kw2.update(keep_work=True, slots=False)
    m = new_mock(name, rt, collect_poll=True, extra_addons=[DEV_ADDON] if dev else [], **kw2)
    if keep is not None:
        m.epoch_base += 7000 * rt.sessions          # 세션마다 sid 가 달라지게(같은 sid·seq 는 서비스가 중복으로 버린다)
    m.boot(boot_sv)
    if dev:
        m.lua.execute(L(WARM_LUA))
        set_names(m, names or {})
    if keep is not None:
        m.advance(4)                                # HELLO 는 로드 2초 뒤에 나간다(월드 진입 8초와 CP 12초보다 앞)
    return m, rt


def rt_partition(rt, rec, d):
    """애드온이 보낸 이름·o2·o3·o4 가 묶음 ids 를 겹치지 않게 빠짐없이 나누고 done 의 숫자·fr 와 맞는지. (참/거짓, 메시지)"""
    b = rt.batch(rec["cid"])
    letter = {"items": "i", "spells": "s", "quests": "q"}[rec["wk"]]
    named = {int(k[1:]) for k in b["names"]}
    wrong = [k for k in b["names"] if k[0] != letter]
    parts = [named, set(b["o2"]), set(b["o4"]), set(b["o3"])]      # done 의 ok, none, rej, to 순서
    allv = sorted(named) + b["o2"] + b["o3"] + b["o4"]
    ok = (not wrong and sorted(allv) == sorted(rec["ids"]) and len(allv) == len(set(allv))
          and (int(d["ok"]), int(d["none"]), int(d["rej"]), int(d["to"])) == tuple(len(p) for p in parts) and int(d["fr"]) == b["frames"])
    return ok, f"{rec['cid']} {rec['wk']} names={len(named)} o2={b['o2']} o3={b['o3']} o4={b['o4']} fr={b['frames']} done={d} wrong={wrong}"



def rt_text_in_logs(rt, texts):
    """서비스 콘솔 로그에 이름 원문이 남지 않았는지(계약 52.4: 로그에는 건수만). 남은 원문 목록."""
    blob = "\n".join(rt.out)
    return [t for t in texts if t and t in blob]


def rt_happy():
    """1. 요청 → CP → 슬롯 레코드(kind=warm_names) → QS start → NAMES(nc, i/s/q, o2/o3/o4) → QS done. 세 종류, 재시도, give_up, more/left."""
    print("[warm_roundtrip] 1. 한 번의 전체 왕복: 요청 파일 → CP → 슬롯 레코드 → 애드온 → NAMES·QS → 서비스 상태·사이드카")
    wn = rt_mods()["wn"]
    long80, long81, long100, long101 = "가" * 80, "가" * 81, "나" * 100, "나" * 101
    rows = {"items": [(i, f"Real Sword {i}") for i in range(101, 111)] + [(120, "Unused Test Item"), (121, None)],
            "spells": [(2001, "Fireball"), (2002, "Old Spell"), (2003, "Gone Spell"), (2004, "Bolt")],
            "quests": [(3001, "Quest A"), (3002, "Quest B"), (3003, "Quest C"), (3004, "Quest D")]}
    names = {"items": {101: "가죽 장화", 102: "철제 투구", 105: "English Only", 106: "1.60.0 - 시험 아이템", 107: long81, 108: long80, 109: "아홉째 아이템", 110: "알 수 없음",
                       120: "숲의 칼날", 121: "마지막 칼"},
             "spells": {2001: "화염구", 2002: "1.60.0 - 아이템 - 시험", 2004: "번개 화살"},
             "quests": {3001: long100, 3002: long101, 3003: "숲의 그림자"}}
    m, rt = rt_mock("warm_roundtrip", rows, names)
    m.lua.execute("WARM.fail.items[103] = true; WARM.silent.items[104] = 99; WARM.fail.spells[2003] = true; WARM.fail.quests[3004] = true")
    check("warm_roundtrip: 요청 전에는 서비스가 아무것도 보내지 않음(CP 가 와도 응답 레코드 없음, 제목 수집 관리자가 idle 로 답함)", rt.recs == [] and not rt.of("QS"))
    rt.request("items,spells,quests", rate=3)
    ok = m.run_until(lambda mm: rt.warm.inflight is None and rt.warm.st["state"] in ("done", "error"), 600)
    st, state, side = rt.status(), rt.state(), rt.sidecar()
    check("warm_roundtrip: 요청 파일 → 서비스가 읽어 시작 → 모든 묶음이 끝나 state=done", ok and st["state"] == "done" and st["last_error"] is None, str(st))
    check("warm_roundtrip: 서비스는 오류 없이 모든 줄을 처리함(handle_line 예외 0, stats errors 0)", rt.errors == [] and rt.svc.stats["errors"] == 0, str((rt.errors, rt.svc.stats)))
    recs = rt.recs
    # ---- 묶음 구성: items 묶음이 먼저(실제 이름 → 내부형 → 영어 없음 순), 코드 3(104)은 2번 더 돌려받고 3회째에 포기, spells, quests
    kinds = [r["wk"] for r in recs]
    check("warm_roundtrip: 묶음 순서 items(첫 묶음) → items 재시도 2번(104) → spells → quests", kinds == ["items", "items", "items", "spells", "quests"], str(kinds))
    check("warm_roundtrip: 첫 묶음 ids 는 rank 순(실제 이름 id 순, 그다음 내부형 120, 영어 없음 121)",
          recs[0]["ids"] == list(range(101, 111)) + [120, 121], str(recs[0]["ids"]))
    check("warm_roundtrip: 재시도 묶음은 코드 3 인 104 하나뿐", recs[1]["ids"] == [104] and recs[2]["ids"] == [104], str([r["ids"] for r in recs[1:3]]))
    left_expect = [len(rows["spells"]) + len(rows["quests"])] * 3 + [len(rows["quests"]), 0]
    check("warm_roundtrip: left·more 는 서비스 기준(보내지 않은 다른 종류 id 수), more=1 은 left>0 일 때만",
          [r["left"] for r in recs] == left_expect and [r["more"] for r in recs] == [1 if x else 0 for x in left_expect], str([(r["left"], r["more"]) for r in recs]))
    check("warm_roundtrip: 요청이 준 rate=3 이 레코드에 실림", all(r.get("rate") == 3 for r in recs))
    # ---- 애드온이 받은 레코드와 보낸 프레임이 서로 맞음
    for r in recs:
        d = rt.done(r["cid"])
        s0 = (rt.qs(r["cid"], "start") or [{}])[0]
        check(f"warm_roundtrip: 묶음 {r['cid']}({r['wk']}) QS start ids={len(r['ids'])}, api=req,ev,rd, done why=done", s0.get("ids") == str(len(r["ids"])) and s0.get("api") == "req,ev,rd"
              and d and d.get("why") == "done", str((s0, d)))
        good, msg = rt_partition(rt, r, d)
        check(f"warm_roundtrip: 묶음 {r['cid']} 이름·o2·o3·o4 가 ids 를 겹침 없이 나누고 done 숫자·fr 와 같음", good, msg)
    d1, b1 = rt.done(recs[0]["cid"]), rt.batch(recs[0]["cid"])
    want_items = {101: "가죽 장화", 102: "철제 투구", 106: "1.60.0 - 시험 아이템", 108: long80, 109: "아홉째 아이템", 120: "숲의 칼날", 121: "마지막 칼"}
    check("warm_roundtrip: 아이템 이름 쌍은 i<id> 키만, 서비스가 받은 값과 같음(80자·내부 이름 모양 아이템 포함)", {int(k[1:]): v for k, v in b1["names"].items()} == want_items, str(b1))
    check("warm_roundtrip: o2=서버에 없음 103, o3=응답 없음 104, o4=쓸 수 없음(105 영어, 107 81자, 110 자리표시)",
          b1["o2"] == [103] and b1["o3"] == [104] and sorted(b1["o4"]) == [105, 107, 110], str(b1))
    # ---- 서비스 쪽 결과: 사이드카·상태·표시용 상태
    today = time.strftime("%Y-%m-%d", time.localtime(time.time()))
    want_all = {"items": want_items, "spells": {2001: "화염구", 2004: "번개 화살"}, "quests": {3001: long100, 3003: "숲의 그림자"}}
    got_all = {k: {int(i): v["name"] for i, v in side[k].items()} for k in ("items", "spells", "quests")}
    check("warm_roundtrip: 사이드카 warm_names_ko.json 에 이름이 종류별로 모두 들어감(출처 addon-api, 날짜 표기)", got_all == want_all and side["_meta"]["source"] == "addon-api"
          and all(v["seen"] == today for k in got_all for v in side[k].values()), str(side))
    check("warm_roundtrip: 상태 파일 done: 이름 1, 서버에 없음 2, 쓸 수 없음 4, 시도 횟수는 비고 give_up=[104]",
          state["items"]["done"] == {**{str(i): 1 for i in want_items}, "103": 2, "105": 4, "107": 4, "110": 4} and state["items"]["attempts"] == {} and state["items"]["give_up"] == [104]
          and state["spells"]["done"] == {"2001": 1, "2002": 4, "2003": 2, "2004": 1} and state["quests"]["done"] == {"3001": 1, "3002": 4, "3003": 1, "3004": 2}
          and state["request"]["active"] is False, str(state))
    ex = {"items": dict(total=12, sent=14, named=7, none=1, rejected=3, timeout=3, left=0, give_up=1),
          "spells": dict(total=4, sent=4, named=2, none=1, rejected=1, timeout=0, left=0, give_up=0),
          "quests": dict(total=4, sent=4, named=2, none=1, rejected=1, timeout=0, left=0, give_up=0)}
    check("warm_roundtrip: 상태 파일 숫자(total·sent·named·none·rejected·timeout·left·give_up)가 애드온이 보낸 숫자와 맞음", all(st[k] == ex[k] for k in ex), str({k: st[k] for k in ex}))
    check("warm_roundtrip: 상태: batches=5, api=req,ev,rd, 끊김·버림 0, 세션 지원", st["batches"] == 5 and st["api"] == "req,ev,rd" and st["dropped"] == 0
          and st["frames_missing"] == 0 and st["session_supported"] is True, str(st))
    rs_sent = []
    for r in recs:
        rs_sent += [e for e in (rt.done(r["cid"]).get("rs") or "").split("~") if e]
    check("warm_roundtrip: rejected_samples = 애드온이 done 의 rs 로 보낸 거부된 원문(상태 파일에만, 앞의 3개씩)", st["rejected_samples"] == rs_sent and len(rs_sent) == 5, str((st["rejected_samples"], rs_sent)))
    check("warm_roundtrip: GET /api/collect/status 의 warm 에는 표본이 없고 로그에는 이름 원문이 없음", "rejected_samples" not in rt.svc.collect_status()["warm"]
          and not rt_text_in_logs(rt, [n for k in names for n in names[k].values()]), str(rt_text_in_logs(rt, [n for k in names for n in names[k].values()])))
    # ---- 시간: 묶음이 끝나고 3초 뒤 다음 CP, 요청 속도 rate=3
    cps = [t for t, f in rt.frames if f.kind == "CP"]
    dones = [t for t, f in rt.frames if f.kind == "QS" and f.payload.get("ev") == "done"]
    gaps = [round(c - d, 2) for c, d in zip(cps[1:], dones)]
    check("warm_roundtrip: more=1 이면 묶음이 끝나고 3.0~3.8초 뒤 CP(마지막 묶음 뒤에는 CP 없음)", len(cps) == 5 and all(3.0 <= g <= 3.8 for g in gaps) and len(gaps) == 4, str(gaps))
    check("warm_roundtrip: CP 프레임 필드는 cpid, slot, cv=1 뿐(서비스 해석기로 확인)", all(set(f.payload) == {"cpid", "slot", "cv"} and f.payload["cv"] == "1" for _, f in rt.of("CP")))
    mx = max(by_time(m).values())
    check("warm_roundtrip: 서비스가 준 rate=3 이 애드온 틱당 요청 수 상한이 됨(관측 최대 3)", mx == 3, str(mx))
    check("warm_roundtrip: 서비스가 묶음을 마치면 애드온은 idle, 이벤트 해제, 저장 변수 warm 표 없음", not D(m).WarmBusy() and "warm" not in wsv(m) and not has_event(m, "ITEM_DATA_LOAD_RESULT"))
    check("warm_roundtrip: 애드온이 받은 left 를 채팅으로 보임(more 인 묶음마다 `남은 약 N개를 이어서 받습니다`)",
          all(wsay(m, f"남은 약 {r['left']}개를 이어서 받습니다") for r in recs if r["more"]), str(m.chat[:3]))
    # ---- 서비스가 읽는 프레임 해석기와 시험 하네스의 해석기가 같은 값을 줌(NAMES·QS 줄)
    fb = [(f["kind"], f["fields"]) for f in frames(m) if f["kind"] in ("NAMES", "QS") and (f["fields"].get("nc") or f["fields"].get("cid"))]
    sv_fr = [(f.kind, f.payload) for _, f in rt.frames if f.kind in ("NAMES", "QS") and (f.payload.get("nc") or f.payload.get("cid"))]
    check("warm_roundtrip: 서비스 해석기(parse_frame)와 시험 하네스 해석기가 NAMES·QS 줄에서 같은 값을 줌", fb == sv_fr and len(fb) > 10, f"{len(fb)} {len(sv_fr)}")
    check("warm_roundtrip: 수집 NAMES(nc)는 학습 경로(이름 사전 names_ko.json)로 새지 않음: 이름 사전이 비어 있음(52.3)", rt.svc.names.snapshot() == {} and rt.svc.stats["errors"] == 0, str(rt.svc.names.snapshot()))
    check("warm_roundtrip: 워머 묶음의 NAMES(nc)는 NPC 이름 수집기에도 넘어가지 않음(서비스가 cid 로 가려 워머 수집기만 받음, 52.3)", rt.npcn_seen == [] and len(rt.of("NAMES", nc=rt.recs[0]["cid"])) > 0, str(rt.npcn_seen[:3]))
    common("warm_roundtrip", m)
    rt.warm.close()


def rt_run(m, rt, sec=600, since=None):
    """서비스가 묶음을 모두 끝내고 멈출 때까지. since=이미 받은 레코드 수(그보다 새 레코드가 와야 끝난 것으로 본다. 옛 error·done 상태를 끝으로 착각하지 않게)."""
    return m.run_until(lambda mm: (since is None or len(rt.recs) > since) and rt.warm.inflight is None and rt.warm.st["state"] in ("done", "error"), sec)


def rt_first_done(m, rt, sec=120):
    return m.run_until(lambda mm: bool(rt.recs) and rt.done(rt.recs[0]["cid"]) is not None, sec)


def rt_rejects():
    """2·4. 이름으로 쓸 수 없는 응답(내부 주문 이름·마크업·긴 이름)은 o4+rs 로 가서 서비스가 코드 4 로 센다. 이벤트는 왔는데 읽은 값이 빈 경우도 o4(최종)."""
    print("[warm_roundtrip] 2·4. 쓸 수 없는 이름: o4·rs 표본, 서비스의 코드 4, 성공 이벤트 뒤 빈 값")
    long81 = "가" * 81
    rows = {"spells": [(2101, "Real Spell A"), (2102, "Real Spell B"), (2103, "Real Spell C"), (2104, "Real Spell D"), (2105, "Real Spell E")],
            "items": [(5101, "Real A"), (5102, "Real B"), (5103, "Real C"), (5104, "Real D")]}
    names = {"spells": {2101: "가;나=다|라%마", 2102: "1.60.0 - 시험 주문", 2103: long81, 2105: "좋은 주문"},
             "items": {5104: "좋은 아이템"}}
    m, rt = rt_mock("warm_roundtrip_rej", rows, names)
    # 2104(주문): 이벤트는 오는데 읽은 값이 없음, 5101·5102(아이템): 이벤트는 오는데 읽은 값이 없거나 빈 문자열, 5103: 이벤트가 안 오고 읽어도 없음
    m.lua.execute("WARM.names.items[5102] = ''; WARM.silent.items[5103] = 99")
    rt.request("spells,items", rate=4)
    check("warm_roundtrip: 쓸 수 없는 이름 묶음이 모두 끝남(서비스는 items → spells 순으로 줌)", rt_run(m, rt) and [r["wk"] for r in rt.recs] == ["items", "items", "items", "spells"] or
          [r["wk"] for r in rt.recs][-1:] == ["spells"], str([r["wk"] for r in rt.recs]))
    it, sp = rt.recs[0], rt.recs[-1]
    d, b = rt.done(sp["cid"]), rt.batch(sp["cid"])
    check("warm_roundtrip: 주문 묶음: 내부 이름·마크업·81자·빈 값은 모두 o4, 좋은 이름만 s<id> 로", b["o4"] == [2101, 2102, 2103, 2104] and {int(k[1:]) for k in b["names"]} == {2105}
          and all(k[0] == "s" for k in b["names"]), str((b, d)))
    rs = d["rs"].split("~")
    check("warm_roundtrip: done 의 rs 는 거부된 원문 표본 3개(<id>:<이유>:<원문>), 이유는 markup(; = | % 가 든 원문이 그대로 풀림)·internal·long", [e.split(":")[:2] for e in rs] == [["2101", "markup"], ["2102", "internal"], ["2103", "long"]] and rs[0] == "2101:markup:가;나=다|라%마", str(rs))
    check("warm_roundtrip: 숫자가 서비스 쪽과 맞음: ok=1 none=0 rej=4 to=0, 서비스 rejected=4·named=1", (d["ok"], d["none"], d["rej"], d["to"]) == ("1", "0", "4", "0")
          and rt.status()["spells"]["rejected"] == 4 and rt.status()["spells"]["named"] == 1, str(rt.status()["spells"]))
    sidecar, state = rt.sidecar(), rt.state()
    check("warm_roundtrip: 코드 4 는 최종: 상태 done=4, 사이드카에는 좋은 이름만, 시도 횟수·give_up 없음, 다시 주지 않음",
          state["spells"]["done"] == {"2101": 4, "2102": 4, "2103": 4, "2104": 4, "2105": 1} and list(sidecar["spells"]) == ["2105"]
          and state["spells"]["attempts"] == {} and rt.warm.queues["spells"] == [], str(state["spells"]))
    st = rt.status()
    check("warm_roundtrip: rejected_samples 에는 거부된 원문이 있고(서비스 상태 파일에만), 사이드카·로그·collect_status 에는 없음",
          st["rejected_samples"][-3:] == rs and "1.60.0" not in json.dumps(sidecar, ensure_ascii=False) and not rt_text_in_logs(rt, ["가;나=다|라%마", "1.60.0 - 시험 주문", long81])
          and "rejected_samples" not in rt.svc.collect_status()["warm"], str(st["rejected_samples"]))
    # ---- 4. 성공 이벤트 뒤 읽은 값이 빈 경우: 애드온은 o4(최종), 이벤트가 안 온 빈 읽기는 o3(다시 시도). 서비스는 코드 번호대로만 센다
    check("warm_roundtrip: 아이템 묶음이 끝남", rt.done(it["cid"]) is not None, str(it))
    d2, b2 = rt.done(it["cid"]), rt.batch(it["cid"])
    check("warm_roundtrip: [52.3 해석] 성공 이벤트 뒤 빈 값(5101·5102)은 o4('응답은 왔으나 이름으로 쓸 수 없음', 최종), 이벤트 없는 빈 읽기(5103)는 o3(응답 없음, 다시 시도)",
          b2["o4"] == [5101, 5102] and b2["o3"] == [5103] and {int(k[1:]) for k in b2["names"]} == {5104}, str(b2))
    check("warm_roundtrip: 빈 값 표본은 `<id>:empty:` 로 가고 서비스 정규식을 통과함", d2["rs"].split("~")[:2] == ["5101:empty:", "5102:empty:"] and st["rejected_samples"][-2:] != [] and
          any(x.startswith("5101:empty:") for x in rt.status()["rejected_samples"]), str(d2.get("rs")))
    state = rt.state()
    check("warm_roundtrip: 서비스는 o4 를 최종(done=4)으로 두고 다시 주지 않으며, o3(5103)는 묶음마다 다시 주다 3번째에 포기(give_up) — 빈 읽기를 o3 로 기대하지 않음",
          state["items"]["done"] == {"5101": 4, "5102": 4, "5104": 1} and state["items"]["give_up"] == [5103] and [r["ids"] for r in rt.recs if r["wk"] == "items"] == [[5101, 5102, 5103, 5104], [5103], [5103]]
          and rt.warm.queues["items"] == [], str((state["items"], [r["ids"] for r in rt.recs])))
    common("warm_roundtrip_rej", m)
    rt.warm.close()


def rt_cands():
    """(라벨, 이름). 길이 경계(79/80/81/99/100/101), 한글·라틴 혼합, 괄호·태그, 숫자만, 공백, 제어·보이지 않는 문자, 내부 주문 이름 모양, 자리표시, 허용·비허용 기호, 유니코드 경계."""
    c = []
    for n in (1, 2, 40, 41, 79, 80, 81, 99, 100, 101):
        c.append((f"한글 x{n}", "가" * n))
    for n in (79, 80, 81, 99, 100, 101):
        c += [(f"한글 1자+라틴 len {n}", "가" + "a" * (n - 1)), (f"라틴+한글 1자 len {n}", "a" * (n - 1) + "가")]
    c += [("80+끝 공백", "가" * 79 + " "), ("앞 공백+80", "  " + "가" * 80), ("80+끝 공백 둘", "가" * 80 + "  "), ("대괄호", "[가나다]"), ("소괄호", "(가나다)"), ("태그", "가나다 <b>"),
          ("꺾쇠 한글", "<가나다>"), ("닫히지 않은 태그", "가<b"), ("br 태그", "<br>가나다"), ("i 태그", "<i>가</i>"), ("lt3", "가 <3"), ("숫자만", "12345"), ("한글+숫자", "가1"),
          ("숫자+한글", "1가"), ("양끝 공백", " 가나다 "), ("NBSP 안", "가\u00a0나"), ("NBSP 끝", "가나\u00a0"), ("탭", "가\t나"), ("줄바꿈", "가\n나"), ("NUL", "가\x00나"),
          ("DEL", "가\x7f"), ("ZWSP", "가\u200b나"), ("소프트 하이픈", "가\u00ad나"), ("C1 NEL", "가\u0085나"), ("내부 주문", "1.60.0 - 가나다"), ("내부 주문 붙임", "1.60.0-가나다"),
          ("두 마디 번호", "1.60 - 가나다"), ("내부 주문 공백 둘", "10.0.1  - 가"), ("내부 주문 NBSP", "1.60.0\u00a0- 가나다"), ("내부 주문 앞 NBSP", "\u00a01.60.0 - 가나다"), ("내부 주문 앞 공백", " 1.60.0 - 가나다"),
          ("내부 주문 엔 대시", "1.60.0 – 가나다"), ("중간 번호", "가 1.60.0 - 나"), ("자리표시", "알 수 없음"), ("자리표시 붙임", "알수없음"), ("자리표시 끝 공백", "알 수 없음 "),
          ("자리표시 공백 둘", "알  수 없음"), ("자리표시!", "알 수 없음!"), ("Unknown", "Unknown"), ("???", "???"), ("이모지", "가나다😀"), ("별", "가나다★"), ("라틴 확장", "Éclair 가나"),
          ("키릴", "Привет 가나다"), ("%", "가나다%"), (";", "가나다;"), ("=", "가나다="), ("|", "가나다|"), ("색 코드", "|cffff0000가나다|r"), ("~", "가나다~"), ("+", "가나다+"),
          ("*", "가나다*"), ("#", "가나다#"), ("@", "가나다@"), ("$", "가나다$"), ("_", "가나다_"), ("역슬래시", "가나다\\"), ("백틱", "가나다`"), ("전각 !", "가나다！"), ("말줄임표", "가나다…"),
          ("중점", "가나다·라"), ("가타카나 중점", "가나다・라"), ("엔 대시", "가 – 나"), ("엠 대시", "가 — 나"), ("작은따옴표 곡선", "‘가나다’"), ("큰따옴표 곡선", "“가나다”"),
          ("로마 숫자 Ⅱ", "가나다 Ⅱ"), ("로마 숫자 Ⅻ", "가나다 Ⅻ"), ("로마 숫자 ⅷ", "가나다 ⅷ"), ("동그라미 숫자", "가나다 ①"), ("호환 자모만", "ㄱㄴㄷ"), ("음절+자모", "가ㄱ"),
          ("Ç", "Ça va 가"), ("곱하기", "가×나"), ("나누기", "가÷나"), ("ÿ", "가ÿ"), ("ƒ", "가ƒ"), ("U+024F", "가ɏ"), ("U+0250", "가ɐ"), ("큰따옴표", "가 \"인용\""), ("아포스트로피", "가's 검"),
          ("&", "가 & 나"), (":", "가: 나"), ("/", "가/나"), ("?!", "가?!"), ("쉼표 점", "가,나.다"), ("대시", "-가-"), ("마지막 음절 U+D7A3", "가\ud7a3"), ("U+D7A4", "가\ud7a4"),
          ("U+D7B0", "가\ud7b0"), ("U+A960", "가\ua960"), ("U+3130", "가\u3130"), ("U+318F", "가\u318f"), ("U+3190", "가\u3190"), ("U+2160", "가\u2160"), ("U+2180", "가\u2180"),
          ("U+2012", "가\u2012"), ("U+201A", "가\u201a"), ("U+201E", "가\u201e"), ("전각 쉼표", "가\uff0c"), ("중점 U+00B7 끝", "가\u00b7"), ("U+00B8", "가\u00b8"),
          ("U+3000", "가\u3000나"), ("NFD 만", "\u1100\u1161"), ("음절+NFD", "가\u1100\u1161"), ("결합 악센트", "가e\u0301"), ("NFD 79+2", "가" * 79 + "\u1100\u1161")]
    return c


# 알려진 불일치(현실의 게임 문자열에는 나오지 않는 입력). 새 불일치가 생기면 이 표와 달라져 시험이 실패한다
RT_ADDON_STRICTER = {"items": ["U+3000", "NFD 만", "NFD 79+2", "결합 악센트"], "spells": ["U+3000", "NFD 만", "NFD 79+2", "결합 악센트"], "quests": ["U+3000", "NFD 만", "결합 악센트"]}
RT_COLLECTOR_STRICTER = {"items": ["U+3130", "U+318F"], "spells": ["U+3130", "U+318F"], "quests": ["U+3130", "U+318F"]}


def rt_caps():
    """2. 애드온과 서비스의 이름 규칙·길이 상한(80/80/100)이 같은지 후보 이름 전체로 대조한다(애드온이 보낸 것 ↔ 서비스가 받은 것 ↔ check_name)."""
    print("[warm_roundtrip] 2. 이름 규칙 대조: 같은 이름을 애드온이 받아들이는지와 서비스 check_name 이 받아들이는지")
    wn = rt_mods()["wn"]
    C = rt_cands()
    kinds = ["items", "spells", "quests"]
    cap = {"items": 80, "spells": 80, "quests": 100}
    rows = {k: [(1000 + i, f"Real {k} {i}") for i in range(len(C))] for k in kinds}
    names = {k: {1000 + i: n for i, (_, n) in enumerate(C)} for k in kinds}
    m, rt = rt_mock("warm_roundtrip_caps", rows, names)
    rt.request(",".join(kinds), rate=4)
    check("warm_roundtrip: 후보 이름 묶음(종류마다 %d개)이 모두 끝남" % len(C), rt_run(m, rt, 900) and rt.warm.st["state"] == "done" and len(rt.recs) == 3, str(rt.status()))
    side, st = rt.sidecar(), rt.status()
    check("warm_roundtrip: 서비스가 모든 줄을 오류 없이 받음, 버린 프레임 0, 모자란 프레임 0", rt.errors == [] and st["dropped"] == 0 and st["frames_missing"] == 0, str((rt.errors, st["dropped"], st["frames_missing"])))
    for r in rt.recs:
        good, msg = rt_partition(rt, r, rt.done(r["cid"]))
        check(f"warm_roundtrip: {r['wk']} 묶음 이름·o2·o3·o4 가 ids 를 나눔(후보 {len(C)}개)", good, msg[:300])
    for k in kinds:
        r = next(x for x in rt.recs if x["wk"] == k)
        sent = {int(x[1:]): v for x, v in rt.batch(r["cid"])["names"].items()}
        a_strict, c_strict, bad_len = [], [], []
        for i, (label, n) in enumerate(C):
            id_, addon, py = 1000 + i, (1000 + i) in sent, wn.check_name(k, n)[0] is not None
            stored = str(id_) in side.get(k, {})
            if addon and not py:
                c_strict.append(label)
            if py and not addon:
                a_strict.append(label)
            if addon and py and not stored:
                bad_len.append(label)
            if stored and not py:
                bad_len.append(label + "(저장됨)")
            m0 = re.fullmatch(r"한글 x(\d+)", label)
            if m0 and addon != (int(m0.group(1)) <= cap[k]):          # 상한은 두 구현이 아니라 계약(80/80/100)으로 확인한다
                bad_len.append(label + "(상한)")
        check(f"warm_roundtrip: {k} 길이 상한 {cap[k]}: 한글 1·2·40·41·79·80·81·99·100·101자가 상한 이하일 때만 받아들여짐(애드온 송신 기준)·받은 이름은 모두 서비스에도 저장됨",
              not bad_len, str(bad_len))
        check(f"warm_roundtrip: {k} 애드온은 받았는데 서비스 check_name 이 거부하는 이름 = 알려진 목록뿐(현실에 없는 입력): {RT_COLLECTOR_STRICTER[k]}", sorted(c_strict) == sorted(RT_COLLECTOR_STRICTER[k]), str(c_strict))
        check(f"warm_roundtrip: {k} 서비스는 받는데 애드온이 거르는 이름 = 알려진 목록뿐(분해된 한글·U+3000 등): {RT_ADDON_STRICTER[k]}", sorted(a_strict) == sorted(RT_ADDON_STRICTER[k]), str(a_strict))
        n_o4 = len(rt.batch(r["cid"])["o4"])
        check(f"warm_roundtrip: {k} 서비스 rejected = 애드온 o4 수 + 서비스만 거부한 수, named = 저장된 이름 수", st[k]["rejected"] == n_o4 + len(c_strict) and st[k]["named"] == len(side[k])
              and st[k]["named"] + st[k]["rejected"] == len(C), str((st[k], n_o4, len(c_strict), len(side[k]))))
    check("warm_roundtrip: 서비스가 정리해 저장한 이름은 check_name 이 돌려준 값(NFC·공백 정리)과 같음",
          all(side[k][str(1000 + i)]["name"] == wn.check_name(k, n)[0] for k in kinds for i, (_, n) in enumerate(C) if str(1000 + i) in side[k]))
    check("warm_roundtrip: 내부 주문 이름 모양(1.60.0 - …)은 주문만 o4, 아이템·퀘스트는 받음", all(
        (str(1000 + [x[0] for x in C].index("내부 주문")) in side[k]) == (k != "spells") for k in kinds))
    fb = [(f["kind"], f["fields"]) for f in frames(m) if f["kind"] in ("NAMES", "QS") and (f["fields"].get("nc") or f["fields"].get("cid"))]
    sv_fr = [(f.kind, f.payload) for _, f in rt.frames if f.kind in ("NAMES", "QS") and (f.payload.get("nc") or f.payload.get("cid"))]
    diff = [(a, b) for a, b in zip(fb, sv_fr) if a != b]
    check("warm_roundtrip: 후보 이름 묶음의 NAMES·QS 줄을 서비스 해석기와 하네스 해석기가 같은 값으로 풂", not diff and len(fb) == len(sv_fr) > 5, f"{len(fb)} {len(sv_fr)} {diff[:2]}")
    common("warm_roundtrip_caps", m)
    rt.warm.close()


def rt_partial(rt, rec):
    """끝이 도착한 묶음(done 이 왔고 why 는 무엇이든)의 숫자가 애드온이 보낸 NAMES 와 맞는지. 반환: (맞음, 처리된 id 집합, 메시지)."""
    d, b = rt.done(rec["cid"]), rt.batch(rec["cid"])
    named = {int(k[1:]) for k in b["names"]}
    done_ids = named | set(b["o2"]) | set(b["o3"]) | set(b["o4"])
    ok = (done_ids <= set(rec["ids"]) and (int(d["ok"]), int(d["none"]), int(d["rej"]), int(d["to"])) == (len(named), len(b["o2"]), len(b["o4"]), len(b["o3"]))
          and int(d["fr"]) == b["frames"])
    return ok, done_ids, f"{rec['cid']} done={d} names={sorted(named)} o2={b['o2']} o3={b['o3']} o4={b['o4']} fr={b['frames']}"


def rt_hold_left(rt):
    return rt.warm.hold_until - rt.now()


def rt_gate():
    """3. 애드온이 묶음을 거부·중단하는 이유(why)를 서비스가 계약대로 이해하는가: off(자동 끔·로그아웃·stop), locale, busy, kind, api, error, limit."""
    print("[warm_roundtrip] 3. 거부·중단 why: off(자동 끔)·off(로그아웃)·locale·busy·kind·api·error·limit 을 서비스가 이해하는지, 300초 쉼, HELLO")
    wn = rt_mods()["wn"]
    ids = list(range(1, 31))
    rows = {"items": [(i, f"Real {i}") for i in ids]}
    nm = {"items": {i: f"이름 {i}" for i in ids}}
    ZERO = ("ok", "none", "rej", "to", "fr")

    # ---- (a) 게임 안에서 워머 서비스 구동을 꺼 둠(warmAuto=false) -> why=off, 서비스는 300초 쉼, 쉬는 동안 CP 에는 응답 레코드 없음, 쉼이 끝나면 다시 보냄
    m, rt = rt_mock("warm_roundtrip_off", rows, nm, boot_sv="WowAskDevToolsDB = { warmAuto = false }")
    rt.request("items", rate=4)
    check("warm_roundtrip(off): 첫 CP 에 레코드가 가고 애드온이 QS done 으로 거부함", rt_first_done(m, rt, 90))
    r = rt.recs[0]
    d, w = rt.done(r["cid"]), rt.warm
    check("warm_roundtrip(off): 거부 프레임 모양 why=off, ok·none·rej·to·fr 모두 0, start·NAMES 없음", d["why"] == "off" and all(d[k] == "0" for k in ZERO) and "rs" not in d
          and not rt.qs(r["cid"], "start") and not rt.names(r["cid"]), str(d))
    check("warm_roundtrip(off): 서비스는 on_qs 로 받아 묶음을 끝냄: 진행 중 해제, ids 가 대기열 앞으로, 시도 횟수 0, 상태 파일에 done 없음",
          w.inflight is None and w.queues["items"] == ids and w.data["items"]["attempts"] == {} and rt.state()["items"]["done"] == {}, str((w.queues, w.data["items"])))
    check("warm_roundtrip(off): off 는 HOLD_WHYS: 서비스가 300초 쉼(hold_until ≈ 지금+300), 상태 error 와 안내 문구", 298 <= rt_hold_left(rt) <= 301 and rt.status()["state"] == "error"
          and rt.status()["last_error"] == wn.WHY_TEXT["off"] and "off" in wn.HOLD_WHYS, f"{rt_hold_left(rt)} {rt.status()['last_error']}")
    n_cp = len(rt.of("CP"))
    m.advance(60)
    sent = A(m).CollectPoll("timer")
    m.advance(4)
    check("warm_roundtrip(off): 쉬는 동안의 CP 에는 워머가 응답하지 않고(제목 수집 관리자가 idle 로 답함) 애드온은 서비스를 죽은 것으로 보지 않음",
          sent is True and len(rt.of("CP")) == n_cp + 1 and len(rt.recs) == 1 and not A(m).collect.cpDead, str((sent, len(rt.recs), A(m).collect.cpDead)))
    m.run_until(lambda mm: rt.now() > w.hold_until + 1, 400)
    A(m).CollectPoll("timer")
    m.advance(8)
    check("warm_roundtrip(off): 쉼이 끝나면 같은 ids 를 다시 보냄(애드온이 아직 꺼져 있으면 다시 off, 시도 횟수는 그대로 0)",
          len(rt.recs) >= 2 and rt.recs[1]["ids"] == ids and rt.done(rt.recs[1]["cid"])["why"] == "off" and w.data["items"]["attempts"] == {} and rt_hold_left(rt) > 290)
    m.slash("warm auto on")
    m.run_until(lambda mm: rt.now() > w.hold_until + 1, 400)
    n = len(rt.recs)
    A(m).CollectPoll("timer")
    check("warm_roundtrip(off): 자동을 켜고 쉼이 끝난 뒤의 CP 로 묶음이 끝까지 감(30개 모두 사이드카에)", rt_run(m, rt, 300, since=n) and len(rt.recs) == n + 1 and rt.warm.st["state"] == "done"
          and sorted(int(i) for i in rt.sidecar()["items"]) == ids, str(rt.status()))
    common("warm_roundtrip_off", m)

    # ---- (b) 로그아웃: 애드온은 done why=off(계약의 why 목록에 logout 없음) -> 서비스는 300초 쉬지만, 다음 게임 세션의 HELLO 가 쉼을 풀고 남은 id 만 보냄
    ids40 = list(range(1, 41))
    rows40 = {"items": [(i, f"Real {i}") for i in ids40]}
    nm40 = {"items": {i: f"이름 {i}" for i in ids40}}
    m, rt = rt_mock("warm_roundtrip_logout", rows40, nm40)
    rt.request("items", rate=1)
    m.run_until(lambda mm: D(mm).warm.svc is not None, 90)
    m.advance(3)
    m.mock.Fire("PLAYER_LOGOUT")
    m.advance(1)
    r = rt.recs[0]
    d, w = rt.done(r["cid"]), rt.warm
    good, done_ids, msg = rt_partial(rt, r)
    check("warm_roundtrip(logout): 로그아웃은 QS done why=off, 처리한 만큼만 셈(0 < ok < 40)이고 NAMES 숫자와 맞음", d and d["why"] == "off" and good and 0 < int(d["ok"]) < 40, msg)
    rest = [i for i in ids40 if i not in done_ids]
    check("warm_roundtrip(logout): 서비스는 받은 이름을 사이드카·done 으로 두고 못 받은 id 만 대기열 앞으로(시도 0), 300초 쉼",
          w.inflight is None and w.queues["items"] == rest and w.data["items"]["attempts"] == {} and sorted(int(i) for i in rt.sidecar()["items"]) == sorted(done_ids)
          and 298 <= rt_hold_left(rt) <= 301, f"{rest} {w.queues} {rt_hold_left(rt)}")
    m.advance(30)
    n_rec, sid1 = len(rt.recs), w.sid
    A(m).CollectPoll("timer")
    m.advance(4)
    check("warm_roundtrip(logout): 쉬는 동안(같은 세션)에는 새 묶음을 보내지 않음", len(rt.recs) == n_rec)
    m2, _ = rt_mock("warm_roundtrip_logout", None, nm40, keep=rt)
    n_rec = len(rt.recs)
    check("warm_roundtrip(logout): 새 게임 세션의 HELLO 가 쉼을 풂(hold_until=0, 서비스의 현재 sid 가 새 세션 것)", rt.sessions == 2 and w.hold_until == 0.0 and w.sid != sid1
          and w.sid == [f.sid for _, f in rt.of("HELLO")][-1], f"{w.hold_until} {w.sid} {sid1}")
    check("warm_roundtrip(logout): 새 세션 첫 CP 로 남은 id 만 받고 끝까지 감(이미 받은 이름은 다시 요청하지 않음)", rt_run(m2, rt, 400, since=n_rec) and rt.recs[-1]["ids"] == rest and rt.warm.st["state"] == "done"
          and sorted(int(i) for i in rt.sidecar()["items"]) == ids40 and rt.state()["items"]["done"] == {str(i): 1 for i in ids40}, str((rt.recs[-1]["ids"], rest, rt.status())))
    common("warm_roundtrip_logout", m2)

    # ---- (c) 한국어 클라이언트가 아님 -> why=locale (HOLD). 한국어로 돌아와 쉼이 끝나면 진행
    m, rt = rt_mock("warm_roundtrip_locale", rows, nm)
    m.lua.execute('MOCK.locale = "enUS"')
    rt.request("items", rate=4)
    rt_first_done(m, rt, 90)
    r, w = rt.recs[0], rt.warm
    d = rt.done(r["cid"])
    check("warm_roundtrip(locale): QS done why=locale(숫자 0, start 없음), 서비스는 쉼·ids 되돌림·시도 0·안내 문구", d["why"] == "locale" and all(d[k] == "0" for k in ZERO) and not rt.qs(r["cid"], "start")
          and w.queues["items"] == ids and w.data["items"]["attempts"] == {} and 298 <= rt_hold_left(rt) <= 301 and rt.status()["last_error"] == wn.WHY_TEXT["locale"], str(d))
    m.lua.execute('MOCK.locale = "koKR"')
    m.run_until(lambda mm: rt.now() > w.hold_until + 1, 400)
    A(m).CollectPoll("timer")
    check("warm_roundtrip(locale): 한국어로 돌아와 쉼이 끝나면 묶음이 끝남", rt_run(m, rt, 300, since=1) and rt.warm.st["state"] == "done" and len(rt.sidecar()["items"]) == 30)
    common("warm_roundtrip_locale", m)

    # ---- (d) busy: 입력으로 시작한 워머·NPC 이름 수집이 CP 와 레코드 사이에 시작됨 -> why=busy (HOLD). 도는 쪽은 영향 없음
    m, rt = rt_mock("warm_roundtrip_busy", rows, nm)
    typed = list(range(9001, 9041))
    set_ids(m, {"items": typed})
    set_names(m, {"items": {i: f"손으로 입력한 {i}" for i in typed}})
    rt.request("items", rate=4)
    m.run_until(lambda mm: bool(rt.of("CP")), 90)
    m.slash("warm rate 1")
    m.slash("warm items")
    m.slash("warm yes")
    rt_first_done(m, rt, 30)
    r, w = rt.recs[0], rt.warm
    d = rt.done(r["cid"])
    check("warm_roundtrip(busy): 입력 방식 워머가 도는 중에 받은 레코드는 QS done why=busy(숫자 0), 서비스는 쉼·ids 되돌림·시도 0", d["why"] == "busy" and all(d[k] == "0" for k in ZERO)
          and not rt.names(r["cid"]) and w.queues["items"] == ids and w.data["items"]["attempts"] == {} and 298 <= rt_hold_left(rt) <= 301 and rt.status()["last_error"] == wn.WHY_TEXT["busy"], str(d))
    check("warm_roundtrip(busy): 도는 입력 방식 워머는 영향 없이 끝나고 프레임을 보내지 않음", m.run_until(lambda mm: not D(mm).WarmBusy(), 120) and wdone(m, "items") == {i: 1 for i in typed}
          and not [f for _, f in rt.frames if f.kind == "NAMES" and f.payload.get("nc") == r["cid"]])
    common("warm_roundtrip_busy", m)
    m, rt = rt_mock("warm_roundtrip_busy2", rows, nm)
    rt.request("items", rate=4)
    m.run_until(lambda mm: bool(rt.of("CP")), 90)
    m.lua.execute("WowAskDevTools.npcn.state = 'running'")
    rt_first_done(m, rt, 30)
    m.lua.execute("WowAskDevTools.npcn.state = 'idle'")
    d = rt.done(rt.recs[0]["cid"])
    check("warm_roundtrip(busy): NPC 이름 수집이 도는 중에 받은 레코드도 why=busy, 서비스는 쉼", d["why"] == "busy" and 298 <= rt_hold_left(rt) <= 301 and rt.warm.queues["items"] == ids, str(d))
    common("warm_roundtrip_busy2", m)

    # ---- (e) 개발 애드온이 없는 세션: 배포 애드온은 kind 를 몰라 why=kind -> 서비스는 그 세션에 더 보내지 않고(쉼과는 다름), 새 세션(HELLO)에서 개발 애드온이 있으면 다시 보냄
    m, rt = rt_mock("warm_roundtrip_kind", rows, nm, dev=False)
    rt.request("items", rate=4)
    rt_first_done(m, rt, 90)
    r, w = rt.recs[0], rt.warm
    d = rt.done(r["cid"])
    check("warm_roundtrip(kind): 배포 애드온만이면 QS done why=kind, 서비스는 그 세션(sid)을 제외하고 ids 를 되돌림(쉼 없음)",
          d["why"] == "kind" and w.unsupported_sid == rt.frames[0][1].sid and w.queues["items"] == ids and w.hold_until == 0.0 and rt.status()["session_supported"] is False
          and rt.status()["last_error"] == wn.WHY_TEXT["kind"], str((d, w.unsupported_sid)))
    A(m).CollectPoll("timer")
    m.advance(8)
    check("warm_roundtrip(kind): 그 세션의 다음 CP 에는 워머가 응답하지 않음(레코드 1개 그대로)", len(rt.recs) == 1, str(len(rt.recs)))
    m2, _ = rt_mock("warm_roundtrip_kind", None, nm, keep=rt)
    check("warm_roundtrip(kind): 개발 애드온이 있는 새 세션의 HELLO 가 제외를 풀고 묶음이 끝까지 감", rt_run(m2, rt, 300, since=1) and rt.status()["session_supported"] is True and rt.warm.st["state"] == "done"
          and len(rt.sidecar()["items"]) == 30, str(rt.status()))
    common("warm_roundtrip_kind", m2)

    # ---- (f) 그 종류의 요청 API 가 없음 -> why=api: 그 종류만 건너뛰고 쉬지 않음
    rows_s = {"items": [(1, "Real 1"), (2, "Real 2")], "spells": [(2001, "Real S1"), (2002, "Real S2")]}
    m, rt = rt_mock("warm_roundtrip_api", rows_s, {"items": {1: "하나", 2: "둘"}, "spells": {2001: "화염구", 2002: "번개"}})
    m.lua.execute("C_Spell.RequestLoadSpellData = nil")
    rt.request("items,spells", rate=4)
    check("warm_roundtrip(api): 주문 묶음을 받았는데 요청 함수가 없어 why=api 로 끝남", m.run_until(lambda mm: len(rt.recs) >= 2 and rt.done(rt.recs[1]["cid"]) is not None, 120))
    r, w = rt.recs[1], rt.warm
    d = rt.done(r["cid"])
    check("warm_roundtrip(api): why=api(숫자 0, start 없음), 서비스는 spells 만 건너뜀(api_missing), 쉼 없음, 주문 id 는 대기열에 남김",
          r["wk"] == "spells" and d["why"] == "api" and all(d[k] == "0" for k in ZERO) and not rt.qs(r["cid"], "start") and w.api_missing == {"spells"} and w.hold_until == 0.0
          and w.queues["spells"] == [2001, 2002] and rt.status()["api_missing"] == ["spells"] and rt.status()["last_error"] == wn.WHY_TEXT["api"] and list(rt.sidecar()["items"]) == ["1", "2"], str((d, rt.status())))
    n = len(rt.recs)
    A(m).CollectPoll("timer")
    m.advance(8)
    check("warm_roundtrip(api): 건너뛴 종류만 남았으면 다음 CP 에 응답하지 않음(같은 묶음을 계속 보내지 않음)", len(rt.recs) == n)
    common("warm_roundtrip_api", m)

    # ---- (g) 루틴 오류: why=error(HOLD), 처리한 만큼 셈 / 활동 시간 한도: why=limit(쉬지 않음), 남은 id 를 다음 CP 로
    m, rt = rt_mock("warm_roundtrip_error", rows40, nm40)
    rt.request("items", rate=1)
    m.run_until(lambda mm: D(mm).warm.svc is not None, 90)
    m.advance(2.5)
    m.lua.execute("WARM_GATE0 = WowAskDevTools.Gate; WowAskDevTools.Gate = function() error('gate boom') end")
    m.advance(1)
    r, w = rt.recs[0], rt.warm
    d = rt.done(r["cid"])
    good, done_ids, msg = rt_partial(rt, r)
    check("warm_roundtrip(error): 루틴 오류면 done why=error, 처리한 만큼만 셈이고 NAMES 숫자와 맞음", d and d["why"] == "error" and good and 0 < int(d["ok"]) < 40, msg)
    check("warm_roundtrip(error): 서비스는 error 도 쉼(HOLD), 처리한 id 는 done, 못 받은 id 는 앞으로(시도 0)", w.inflight is None and 298 <= rt_hold_left(rt) <= 301
          and w.queues["items"] == [i for i in ids40 if i not in done_ids] and w.data["items"]["attempts"] == {} and rt.status()["last_error"] == wn.WHY_TEXT["error"], str(rt.status()["last_error"]))
    m.lua.execute("WowAskDevTools.Gate = WARM_GATE0; for k in pairs(WowAsk.errors) do WowAsk.errors[k] = nil end")
    common("warm_roundtrip_error", m)
    m, rt = rt_mock("warm_roundtrip_limit", rows40, nm40)
    m.lua.execute("WowAskDevTools.WARM.TOTAL_LIMIT = 4")
    rt.request("items", rate=1)
    check("warm_roundtrip(limit): 활동 시간 한도면 done why=limit", rt_first_done(m, rt, 90) and rt.done(rt.recs[0]["cid"])["why"] == "limit")
    r, w = rt.recs[0], rt.warm
    good, done_ids, msg = rt_partial(rt, r)
    check("warm_roundtrip(limit): 처리한 만큼만 셈이고 NAMES 숫자와 맞음, 서비스는 쉬지 않고(hold 0) 남은 id 를 앞으로", good and 0 < len(done_ids) < 40 and w.hold_until == 0.0
          and w.queues["items"] == [i for i in ids40 if i not in done_ids] and w.data["items"]["attempts"] == {} and rt.status()["state"] == "queued", msg)
    m.lua.execute("WowAskDevTools.WARM.TOTAL_LIMIT = 1200")
    A(m).CollectPoll("timer")
    check("warm_roundtrip(limit): 다음 CP 에 남은 id 만 받아 끝까지 감", rt_run(m, rt, 300, since=1) and rt.recs[1]["ids"] == [i for i in ids40 if i not in done_ids] and len(rt.sidecar()["items"]) == 40
          and rt.warm.st["state"] == "done", str((rt.recs[1]["ids"] if len(rt.recs) > 1 else None, rt.status())))
    common("warm_roundtrip_limit", m)
    # 일시 중지 한도: why=pause_limit(숫자 0). 서비스는 쉬지 않고 ids 를 되돌리며 시도 횟수는 그대로
    m, rt = rt_mock("warm_roundtrip_pauselimit", rows40, nm40)
    m.lua.execute("WowAskDevTools.WARM.PAUSE_LIMIT = 5")
    m.mock.combat = True
    rt.request("items", rate=4)
    check("warm_roundtrip(pause_limit): 전투 중에 받은 묶음이 일시 중지 한도를 넘으면 done why=pause_limit", rt_first_done(m, rt, 120) and rt.done(rt.recs[0]["cid"])["why"] == "pause_limit")
    r, w = rt.recs[0], rt.warm
    d = rt.done(r["cid"])
    check("warm_roundtrip(pause_limit): 숫자 0·pause 한 번, 서비스는 쉬지 않고(hold 0) ids 를 그대로 앞으로 되돌리고 시도 0", all(d[k] == "0" for k in ("ok", "none", "rej", "to")) and len(rt.qs(r["cid"], "pause")) == 1
          and w.hold_until == 0.0 and w.queues["items"] == ids40 and w.data["items"]["attempts"] == {} and rt.state()["items"]["done"] == {}, str((d, w.queues)))
    common("warm_roundtrip_pauselimit", m)


def rt_more_gates():
    """3 이어서. 개발 확장을 붙이지 않은 서비스, CP 응답 순서(NPC 수집이 먼저), 묶음 형식 거부(bad), 보내기 실패(nosend)."""
    print("[warm_roundtrip] 3. 개발 확장 없는 서비스, CP 응답 순서(nn=1), why=bad(500개 상한 양쪽 대조), why=nosend")
    wn = rt_mods()["wn"]
    ids = list(range(1, 31))
    rows = {"items": [(i, f"Real {i}") for i in ids]}
    nm = {"items": {i: f"이름 {i}" for i in ids}}
    ZERO = ("ok", "none", "rej", "to", "fr")

    # ---- (h) 개발 확장을 붙이지 않은 서비스(= `python -m wask serve`): 워머 수집기가 붙지 않아 레코드·워머 파일·상태 항목이 없고, CP 는 제목 수집 관리자가 평소대로 답함. 애드온이 보내는 CP 필드는 같다
    m0, rt0 = rt_mock("warm_roundtrip_dev_on", rows, nm)
    rt0.request("items", rate=4)
    rt_first_done(m0, rt0, 90)
    m, rt = rt_mock("warm_roundtrip_dev_off", rows, nm, dev_env=False)
    rt.request("items", rate=4)                     # 요청 파일은 있어도 읽는 서비스 쪽 감시가 없다
    m.advance(90)
    cp_on, cp_off = rt0.of("CP"), rt.of("CP")
    slot_text = "".join(Path(r_).read_text(encoding="utf-8", errors="replace") for r_ in Path(m.slots_dir).rglob("Data.lua"))
    stray = sorted(x.name for x in Path(rt.dir).rglob("warm_*") if x.name != "warm_request.json")
    check("warm_roundtrip(nodev): 개발 확장을 붙이지 않으면 서비스에 워머가 붙지 않음(확장 0개)", rt.warm is None and len(rt.svc.extensions) == 0 and "warm" not in rt.svc.collect_status(), str(rt.svc.collect_status().keys()))
    check("warm_roundtrip(nodev): 응답 레코드 없음, 워머 상태·사이드카 파일 없음, 애드온은 CP 응답(제목 수집 관리자 idle)을 받아 서비스를 죽은 것으로 보지 않음",
          len(cp_off) >= 1 and "warm_names" not in slot_text and not stray and not A(m).collect.cpDead and not [f for _, f in rt.of("QS")] and rt.errors == [], str((len(cp_off), stray, A(m).collect.cpDead)))
    check("warm_roundtrip(nodev): 애드온이 보내는 CP 의 필드 이름은 서비스 쪽 스위치와 상관없이 같음", cp_on and set(cp_on[0][1].payload) == set(cp_off[0][1].payload), f"{cp_on[0][1].payload if cp_on else None} {cp_off[0][1].payload}")
    common("warm_roundtrip_nodev", m)

    # ---- (i) CP 응답 순서: NPC 이름 수집(nn=1)이 켜져 있으면 그 CP 의 응답은 NPC 수집 레코드가 먼저. 워머는 그 CP 에 답하지 않고 기다린다
    rows_n = {"items": [(i, f"Real {i}") for i in ids], "npcs": [(501, "Guard"), (502, "Merchant")]}
    m, rt = rt_mock("warm_roundtrip_nn", rows_n, nm)
    m.lua.execute(L(NPCN_LUA))
    rt.request("items", rate=4)
    m.advance(4)                                    # 서비스 감시(2초)가 요청 파일을 읽음
    m.slash("npc start")
    m.slash("npc yes")
    m.advance(3)
    cps = [f.payload for _, f in rt.of("CP")]
    check("warm_roundtrip(nn): nn=1 인 CP 가 나가고, 서비스는 NPC 이름 수집 레코드로 답함(진행 묶음이 생김)", cps and cps[-1].get("nn") == "1" and rt.npcn.inflight is not None, str(cps[-1:]))
    check("warm_roundtrip(nn): 같은 CP 에 워머는 답하지 않음(레코드·진행 묶음 없음, 요청은 대기열에 그대로)", rt.recs == [] and rt.warm.inflight is None and rt.warm.st["state"] in ("queued", "idle")
          and not [f for _, f in rt.of("QS", ev="done") if f.payload.get("why") in ("busy", "kind")], str((rt.recs, rt.warm.st["state"])))
    common("warm_roundtrip_nn", m)

    # ---- (j) why=bad: 서비스 묶음 상한(BATCH_IDS)이 애드온 상한(SVC_ID_MAX)과 같아야 한다. 하나 넘기면 애드온은 형식 거부, 서비스는 쉼
    m, rt = rt_mock("warm_roundtrip_bad", {"items": [(i, f"Real {i}") for i in range(1, 601)]}, {"items": {i: f"이름 {i}" for i in range(1, 601)}})
    cap_lua = int(m.lua.eval("WowAskDevTools.WARM.SVC_ID_MAX"))
    check("warm_roundtrip(bad): 애드온 묶음 상한(SVC_ID_MAX)과 서비스 묶음 상한(BATCH_IDS)이 같음(500)", cap_lua == wn.BATCH_IDS == 500, f"{cap_lua} {wn.BATCH_IDS}")
    old = wn.BATCH_IDS
    wn.BATCH_IDS = old + 1
    try:
        rt.request("items", rate=4)
        rt_first_done(m, rt, 90)
    finally:
        wn.BATCH_IDS = old
    r, w = rt.recs[0], rt.warm
    d = rt.done(r["cid"])
    check("warm_roundtrip(bad): 501개 레코드는 QS done why=bad(숫자 0, start 없음), 서비스는 쉼·ids 전부 앞으로·시도 0·안내 문구",
          len(r["ids"]) == 501 and d["why"] == "bad" and all(d[k] == "0" for k in ZERO) and not rt.qs(r["cid"], "start") and not rt.names(r["cid"]) and 298 <= rt_hold_left(rt) <= 301
          and w.queues["items"] == list(range(1, 601)) and w.data["items"]["attempts"] == {} and rt.status()["last_error"] == wn.WHY_TEXT["bad"], str((len(r["ids"]), d)))
    common("warm_roundtrip_bad", m)

    # ---- (k) why=nosend: 보내기가 한 번 실패(첫 NAMES 줄이 나가지 못함) -> 애드온은 다음 틱에 done why=nosend. 서비스는 쉬고, 못 받은 id 는 시도 횟수 없이 되돌림.
    #      (보내기가 계속 막혀 있으면 done 도 나갈 수 없으므로 서비스는 끝 알림을 잃은 묶음 경로(lost)로만 정리한다: 설계상 nosend 는 일시 실패에만 닿는다)
    m, rt = rt_mock("warm_roundtrip_nosend", {"items": [(i, f"Real {i}") for i in range(1, 41)]}, {"items": {i: f"이름 {i}" for i in range(1, 41)}})
    m.lua.execute(L("""NOSEND_FAIL = 1
local lm = C_Log.LogMessage
C_Log.LogMessage = function(line)
  if NOSEND_FAIL > 0 and string.find(line, "|NAMES|", 1, true) then NOSEND_FAIL = NOSEND_FAIL - 1; error("send failed") end
  return lm(line)
end"""))
    rt.request("items", rate=1)
    rt_first_done(m, rt, 90)
    r, w = rt.recs[0], rt.warm
    d = rt.done(r["cid"])
    got = sorted(int(k[1:]) for k in rt.batch(r["cid"])["names"])
    check("warm_roundtrip(nosend): 한 번 실패한 뒤 done why=nosend 가 나감(받은 NAMES 프레임 수 fr 는 성공한 것만 셈)", d["why"] == "nosend" and int(d["fr"]) == rt.batch(r["cid"])["frames"] and int(d["ok"]) >= len(got), str((d, len(got))))
    check("warm_roundtrip(nosend): 서비스는 nosend 도 쉼(HOLD), 받은 이름만 사이드카에 두고 못 받은 id 는 시도 횟수 없이 앞으로, 안내 문구",
          w.inflight is None and 298 <= rt_hold_left(rt) <= 301 and sorted(int(i) for i in (rt.sidecar() or {"items": {}})["items"]) == got and w.queues["items"] == [i for i in range(1, 41) if i not in got]
          and w.data["items"]["attempts"] == {} and rt.status()["last_error"] == wn.WHY_TEXT["nosend"], str((got, w.queues, rt.status()["last_error"])))
    seqs = [f.seq for _, f in rt.frames]
    holes = sorted(set(range(1, max(seqs) + 1)) - set(seqs))
    check("warm_roundtrip(nosend): 실패한 보내기가 번호(seq) 하나를 쓰고 구멍 하나를 남길 뿐 순서·중복은 정상(서비스는 구멍에 아무 일도 하지 않음), Lua 오류·금지 API 없음",
          len(holes) == 1 and seqs == sorted(seqs) and len(set(seqs)) == len(seqs) and not m.lua_errors and not list(A(m).errors.values()) and not list(m.mock.forbidden.values()) and rt.errors == [], str((holes, m.lua_errors[:2])))


def rt_retry_gap():
    """애드온은 마지막 묶음(more=0) 뒤에는 CP 를 다시 보내지 않으므로, 그 묶음의 코드 3 재시도는 예약 CP(12·600·1800초)를 기다린다(계약 52 가 누가 재시도를 깨우는지 정하지 않음: 고치지 않고 고정만 한다)."""
    print("[warm_roundtrip] 7. 마지막 묶음의 코드 3 재시도 타이밍")
    m, rt = rt_mock("warm_roundtrip_gap", {"items": [(1, "Real 1"), (2, "Real 2")]}, {"items": {1: "하나"}})
    m.lua.execute("WARM.silent.items[2] = 99")
    rt.request("items", rate=4)
    rt_first_done(m, rt, 90)
    t_done = rt.now()
    w = rt.warm
    check("warm_roundtrip(gap): 한 id 가 응답 없음(to=1)으로 끝나면 서비스 상태는 queued, 그 id 는 대기열에, 시도 1", rt.done(rt.recs[0]["cid"])["to"] == "1" and w.queues["items"] == [2]
          and w.data["items"]["attempts"] == {2: 1} and rt.status()["state"] == "queued", str((w.queues, w.data["items"]["attempts"], rt.status()["state"])))
    m.advance(120)
    check("warm_roundtrip(gap): 마지막 묶음 뒤에는 재시도를 깨우는 CP 가 없음(120초 동안 새 레코드 없음, more=0)", len(rt.recs) == 1 and rt.recs[0].get("more") == 0, str((len(rt.recs), rt.recs[0].get("more"))))
    t_hello = rt.of("HELLO")[0][0]
    check("warm_roundtrip(gap): 재시도는 예약 CP 에만 와서(HELLO 뒤 600초, 1800초) 두 번째·세 번째 시도로 포기",
          m.run_until(lambda mm: len(rt.recs) >= 3 and rt.warm.inflight is None and rt.state()["items"]["give_up"] == [2], 2000)
          and [r["ids"] for r in rt.recs] == [[1, 2], [2], [2]] and [round(t - t_hello) // 10 * 10 for t, _ in rt.of("CP")][:3] == [10, 600, 1800], str(([r["ids"] for r in rt.recs], [round(t - t_hello) for t, _ in rt.of("CP")], rt.state()["items"])))
    check("warm_roundtrip(gap): 포기로 끝남(state=done, give_up=[2], 응답 없음 3번), 그 뒤 예약 CP 는 더 없음", rt.warm.st["state"] == "done" and rt.status()["items"]["give_up"] == 1 and rt.status()["items"]["timeout"] == 3
          and not A(m).collect.cpDead and len(rt.of("CP")) == 3, str((rt.status(), len(rt.of("CP")))))
    common("warm_roundtrip_gap", m)


def rt_disconnect():
    """5. 끊김: 묶음 도중 /reload(새 HELLO), 끝 알림(QS done) 유실, NAMES 프레임 유실."""
    print("[warm_roundtrip] 5. 끊김: 묶음 도중 /reload, QS done 유실, NAMES 프레임 유실")
    ids40 = list(range(1, 41))
    rows40 = {"items": [(i, f"Real {i}") for i in ids40]}
    nm40 = {"items": {i: f"이름 {i}" for i in ids40}}
    # ---- (a) 전투로 멈춘 사이(받은 결과는 pause 앞에서 서비스에 갔다) 게임이 /reload: 받은 id 는 남고, 못 받은 id 는 시도 횟수 없이 앞으로
    m, rt = rt_mock("warm_roundtrip_reload", rows40, nm40)
    rt.request("items", rate=1)
    m.run_until(lambda mm: D(mm).warm.svc is not None, 90)
    m.advance(2.5)
    m.mock.combat = True
    m.advance(1.5)
    r, w = rt.recs[0], rt.warm
    b = rt.batch(r["cid"])
    got = {int(k[1:]) for k in b["names"]}
    check("warm_roundtrip(reload): 전투로 멈추기 전에 받은 이름이 서비스에 먼저 도착해 진행 중 묶음에 쌓임(done 은 아직 없음)", 0 < len(got) < 40 and rt.done(r["cid"]) is None and w.inflight is not None
          and set(w.inflight["res"]) == got and rt.qs(r["cid"], "pause"), str((got, w.inflight and sorted(w.inflight["res"]))))
    m2, _ = rt_mock("warm_roundtrip_reload", None, nm40, keep=rt)
    rest = [i for i in ids40 if i not in got]
    check("warm_roundtrip(reload): 새 HELLO 로 진행 중 묶음이 끊김: 받은 이름은 사이드카·done, 못 받은 id 는 시도 횟수 없이(attempts 비어 있음) 대기열 앞으로, 포기·쉼 없음",
          w.inflight is None and w.queues["items"] == rest and w.data["items"]["attempts"] == {} and not w.data["items"]["give_up"] and w.hold_until == 0.0
          and sorted(int(i) for i in rt.sidecar()["items"]) == sorted(got), str((w.queues, sorted(got))))
    check("warm_roundtrip(reload): 새 세션이 남은 id 만 받아 끝까지 감, 전체 40개가 사이드카에", rt_run(m2, rt, 400, since=1) and rt.recs[-1]["ids"] == rest and rt.warm.st["state"] == "done"
          and sorted(int(i) for i in rt.sidecar()["items"]) == ids40 and rt.state()["items"]["attempts"] == {}, str((rt.recs[-1]["ids"], rest, rt.status())))
    check("warm_roundtrip(reload): 옛 묶음 cid 의 끝(done)은 애드온이 보내지 못했고 서비스는 오류 없이 이어 감", rt.done(r["cid"]) is None and rt.errors == [] and rt.svc.stats["errors"] == 0)
    common("warm_roundtrip_reload", m2)

    # ---- (b) NAMES 프레임 하나가 유실됨(done 은 도착): 서비스는 숫자 부족을 알고 못 받은 id 를 시도 횟수 없이 다시 받음. 마지막 묶음(more=0)이라 다음 정기 CP 때 이어 감
    ids20 = list(range(1, 21))
    holder = {"names": 1, "done": 0}

    def drop(fr):
        if holder["names"] and fr.kind == "NAMES" and fr.payload.get("nc"):
            holder["names"] -= 1
            return True
        if holder["done"] and fr.kind == "QS" and fr.payload.get("ev") == "done":
            holder["done"] -= 1
            return True
        return False
    m, rt = rt_mock("warm_roundtrip_lostnames", {"items": [(i, f"Real {i}") for i in ids20]}, {"items": {i: f"이름 {i}" for i in ids20}}, drop=drop)
    rt.request("items", rate=4)
    rt_first_done(m, rt, 90)
    r, w = rt.recs[0], rt.warm
    d = rt.done(r["cid"])
    lost = [f for _, f in rt.of("NAMES", nc=r["cid"])][0]
    lost_ids = sorted(int(k[1:]) for k in lost.payload if re.fullmatch(r"i\d+", k))
    check("warm_roundtrip(lostnames): 애드온은 3프레임을 보냈고 서비스는 2프레임만 받음, done 숫자(ok=20, fr=3)가 받은 것보다 많아 서비스가 frames_missing 으로 셈",
          d["why"] == "done" and d["ok"] == "20" and d["fr"] == "3" and rt.status()["frames_missing"] == 1 and len(lost_ids) == 8, str((d, rt.status()["frames_missing"], lost_ids)))
    check("warm_roundtrip(lostnames): 못 받은 8개는 시도 횟수 없이 대기열 앞으로, 받은 12개는 사이드카에, 쉼 없음, 상태 안내는 프레임 부족",
          w.queues["items"] == lost_ids and w.data["items"]["attempts"] == {} and len(rt.sidecar()["items"]) == 12 and w.hold_until == 0.0 and "모자람" in rt.status()["last_error"], str((w.queues, rt.status()["last_error"])))
    n = len(rt.recs)
    check("warm_roundtrip(lostnames): 애드온은 마지막 묶음(more=0) 뒤 CP 를 보내지 않으므로 서비스의 재전송은 다음 CP 를 기다림", (m.advance(20) or True) and len(rt.recs) == n)
    A(m).CollectPoll("timer")
    check("warm_roundtrip(lostnames): 다음 CP 에 유실된 8개만 받아 끝까지 감(20개 모두 사이드카에)", rt_run(m, rt, 120) and rt.recs[1]["ids"] == lost_ids and rt.warm.st["state"] == "done"
          and sorted(int(i) for i in rt.sidecar()["items"]) == ids20, str((rt.recs[1]["ids"] if len(rt.recs) > 1 else None, rt.status())))
    common("warm_roundtrip_lostnames", m)

    # ---- (c) QS done 이 유실됨: more=1 이라 애드온이 3초 뒤 CP 를 다시 보내면 서비스가 끝 알림을 잃은 묶음으로 보고 정리한다(코드 3 인 id 는 앞으로)
    holder2 = {"done": 1}

    def drop2(fr):
        if holder2["done"] and fr.kind == "QS" and fr.payload.get("ev") == "done":
            holder2["done"] -= 1
            return True
        return False
    rows_c = {"items": [(1, "Real 1"), (2, "Real 2"), (3, "Real 3")], "spells": [(2001, "Real S1")]}
    m, rt = rt_mock("warm_roundtrip_lostdone", rows_c, {"items": {1: "하나", 2: "둘"}, "spells": {2001: "화염구"}}, drop=drop2)
    m.lua.execute("WARM.silent.items[3] = 99")
    rt.request("items,spells", rate=4)
    check("warm_roundtrip(lostdone): 유실된 done 뒤에도 서비스가 이어 받아 모든 묶음이 끝남(아이템 3 은 응답 없음으로 3번 시도 뒤 포기)", rt_run(m, rt, 400) and rt.warm.st["state"] == "done", str(rt.status()))
    first = rt.recs[0]
    check("warm_roundtrip(lostdone): 첫 묶음의 done 은 서비스에 닿지 않았고(애드온은 보냄) 다음 CP 가 3초 뒤 왔으며 서비스가 정리하고 다음 묶음을 줌",
          rt.done(first["cid"]) is not None and [r["wk"] for r in rt.recs][:2] == ["items", "items"] and rt.recs[1]["ids"] == [3], str([(r["wk"], r["ids"]) for r in rt.recs]))
    state = rt.state()
    check("warm_roundtrip(lostdone): 이름은 모두 보존(1·2·2001), 3 은 시도 3번 뒤 give_up, 잃어버린 묶음은 시도 횟수를 늘리지 않음(코드 3 만 셈)",
          sorted(rt.sidecar()["items"]) == ["1", "2"] and state["items"]["give_up"] == [3] and state["items"]["done"] == {"1": 1, "2": 1} and list(rt.sidecar()["spells"]) == ["2001"]
          and [r["ids"] for r in rt.recs if r["wk"] == "items"] == [[1, 2, 3], [3], [3]], str((state["items"], [r["ids"] for r in rt.recs])))
    common("warm_roundtrip_lostdone", m)


def rt_big():
    """500개 묶음 경계: 서비스 BATCH_IDS=500 과 애드온 SVC_ID_MAX=500, id 범위 끝(99999999 는 받고 0·100000000 은 서비스가 고르지 않음), 큰 프레임 수."""
    print("[warm_roundtrip] 6. 500개 묶음과 id 범위 끝")
    wn = rt_mods()["wn"]
    ids = list(range(1, 1101)) + [99999999]
    rows = {"items": [(i, f"Real {i}") for i in ids] + [(0, "Zero"), (100000000, "Too Big")]}
    names = {"items": {i: f"이름 {i}" for i in ids}}
    m, rt = rt_mock("warm_roundtrip_big", rows, names)
    rt.request("items", rate=4)
    check("warm_roundtrip(big): 1101개가 묶음 500·500·101 로 끝까지 감", rt_run(m, rt, 900) and [len(r["ids"]) for r in rt.recs] == [500, 500, 101] and rt.warm.st["state"] == "done", str([len(r["ids"]) for r in rt.recs]))
    check("warm_roundtrip(big): 서비스가 줄 id 는 1..99999999 뿐(0·100000000 은 고르지 않음), 큰 id 도 왕복", all(0 not in r["ids"] and 100000000 not in r["ids"] for r in rt.recs)
          and rt.recs[-1]["ids"][-1] == 99999999 and rt.sidecar()["items"]["99999999"]["name"] == "이름 99999999", str(rt.recs[-1]["ids"][-3:]))
    for r in rt.recs:
        good, msg = rt_partition(rt, r, rt.done(r["cid"]))
        check(f"warm_roundtrip(big): 묶음 {len(r['ids'])}개 done why=done 이고 모든 id 가 한 번씩, NAMES 프레임 수 = fr", good and rt.done(r["cid"])["why"] == "done" and sorted(int(k[1:]) for k in rt.batch(r["cid"])["names"]) == sorted(r["ids"]) and
              rt.done(r["cid"])["fr"] == str((len(r["ids"]) + 7) // 8), msg[:200])
    check("warm_roundtrip(big): 이름 1101개 모두 사이드카, 서비스 버린 프레임·모자란 프레임 0, 오류 0", len(rt.sidecar()["items"]) == 1101 and rt.status()["dropped"] == 0 and rt.status()["frames_missing"] == 0
          and rt.errors == [], str(rt.status()))
    common("warm_roundtrip_big", m)
    rt.warm.close()



def sc_warm_roundtrip():
    rt_happy()
    rt_rejects()
    rt_caps()
    rt_gate()
    rt_more_gates()
    rt_disconnect()
    rt_retry_gap()
    rt_big()


SCENARIOS = [("dev_toc", sc_dev_toc), ("dev_off", sc_dev_off), ("npc_names", sc_npc_names),
             ("warm_confirm", sc_warm_confirm), ("warm_run", sc_warm_run), ("warm_safety", sc_warm_safety), ("warm_probe", sc_warm_probe),
             ("warm_svc_batch", sc_warm_svc_batch), ("warm_svc_frames", sc_warm_svc_frames), ("warm_svc_gate", sc_warm_svc_gate),
             ("warm_svc_isolation", sc_warm_svc_isolation), ("warm_roundtrip", sc_warm_roundtrip)]

if __name__ == "__main__":
    R.SCENARIOS = SCENARIOS
    R.main()
