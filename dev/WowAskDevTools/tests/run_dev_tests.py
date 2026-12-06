"""개발 전용 애드온 WowAskDevTools 오프라인 시험 (로컬 디버그, 배포하지 않음. docs/14 43.7).
배포 애드온 시험 하네스(dev/WowAsk/tests)를 그대로 쓰고, 두 애드온을 같은 mock 세계에 로드한다.
python -X utf8 dev/WowAskDevTools/tests/run_dev_tests.py [--only npc_names] [--only dev_off]
"""
from __future__ import annotations

import os
import re
import sys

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


SCENARIOS = [("dev_toc", sc_dev_toc), ("dev_off", sc_dev_off), ("npc_names", sc_npc_names)]

if __name__ == "__main__":
    R.SCENARIOS = SCENARIOS
    R.main()
