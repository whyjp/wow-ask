"""계약 25(활동 기반 타임아웃): 하트비트, 윈도우 48, 멈춤 → salvage/폴백/오류, 하드 상한, 쓰기 직렬화."""
import json
import sys
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wask.service as sv  # noqa: E402
from test_service import BASE_Q, SID, QC, Env, LuaRuntime, lua_load, read_slot  # noqa: E402

ASK = {**BASE_Q, "intent": "ask"}


def slot(e, n=1):
    for _ in range(80):
        try:
            if LuaRuntime:
                return lua_load(e.store.root / f"WowfAskSlot{n:03d}" / "Data.lua", f"{n:03d}")
            txt = read_slot(e.store.root, n)
            return {"status": txt.split('status = "', 1)[1].split('"', 1)[0], "_raw": txt}
        except (PermissionError, IndexError):
            time.sleep(0.02)
    raise AssertionError("slot unreadable")


def body(i):
    return json.dumps({"source": "QuestieDB@x", "kind": "place", "name_ko": f"장소{i}", "faction": "Alliance"},
                      ensure_ascii=False)


class HeartbeatTest(unittest.TestCase):
    def setUp(self):
        self.e = Env()
        self.e.svc._pass_events = True
        self.e.svc.hb_interval = 0.15          # 시간 주입: 3초 대신 0.15초
        self.sub = self.e.svc.bus.subscribe()
        self.addCleanup(self.e.close)

    def ask(self, n=1, slot_n=1):
        self.e.frame("Q", **ASK, text="질문", qid=f"{QC}-{n:03d}", slot=str(slot_n))
        self.e.svc.poll_once()

    def test_hb_increases_and_stops_on_finish(self):
        gate = threading.Event()

        def ask_fn(q, on_event=None, **_kw):
            on_event({"type": "tool_use", "id": "t1", "name": "mcp__wowdb__search", "input": "x"})
            gate.wait(3)
            return {"ok": True, "lines": ["답"], "conf": "low"}
        self.e.svc.ask_fn = ask_fn
        self.ask()
        seen = []
        end = time.time() + 2
        while time.time() < end and len(seen) < 5:
            r = slot(self.e, 1)
            if LuaRuntime and r.get("hb") and (not seen or r["hb"] > seen[-1]):
                seen.append(r["hb"])
                self.assertIn("el", r)
            time.sleep(0.05)
        if LuaRuntime:
            self.assertGreaterEqual(len(seen), 3)                      # 내용이 같아도 hb 만 올라간다
            self.assertEqual(slot(self.e, sv.WINDOW_MULTI)["status"], "part")   # 48칸 전체
        gate.set()
        self.e.svc.jobs.join()
        self.assertEqual(slot(self.e, 1)["status"], "ok")
        time.sleep(0.5)                                                # 최종 뒤에는 하트비트가 덮어쓰지 않는다
        self.assertEqual(slot(self.e, 1)["status"], "ok")
        self.assertEqual(self.e.svc._beats, {})
        d = self.e.svc.get_query("K7R4XQ-001")
        self.assertIn("last_hb_age_s", d["heartbeat"])

    def test_hb_stops_when_worker_dead(self):
        gate = threading.Event()
        self.e.svc.ask_fn = lambda q, on_event=None, **_kw: (gate.wait(3), {"ok": True, "lines": ["답"]})[1]
        self.ask()
        time.sleep(0.4)
        b = self.e.svc._beats.get(f"{QC}-001")
        self.assertIsNotNone(b)
        self.e.svc.stop_event.set()                                    # 서비스 종료 → hb 멈춤
        time.sleep(0.4)
        hb1 = b.hb
        time.sleep(0.5)
        self.assertEqual(b.hb, hb1)
        gate.set()

    def test_stall_label_in_record(self):
        gate = threading.Event()

        def ask_fn(q, on_event=None, **_kw):
            on_event({"type": "tool_use", "id": "t1", "name": "mcp__wowlocal__local_place", "input": "x"})
            gate.wait(6)
            return {"ok": True, "lines": ["답"], "conf": "low"}
        self.e.svc.ask_fn = ask_fn
        self.ask()
        r = None
        end = time.time() + 6
        while time.time() < end:                                       # wowlocal 한도 8초의 절반(4초) 넘으면 표시
            r = slot(self.e, 1)
            if LuaRuntime and r.get("stall"):
                break
            time.sleep(0.1)
        gate.set()
        self.e.svc.jobs.join()
        if LuaRuntime:
            self.assertIn("로컬 DB 응답 대기", r.get("stall", ""))

    def test_long_activity_succeeds(self):
        # 전체 55초 한도가 없다: 하드 상한 안에서 활동이 이어지면 성공(시간은 축소: 하드 상한을 크게 둔다)
        self.assertEqual(sv.DEEP_TIMEOUT, 180)

        def ask_fn(q, on_event=None, timeout=None, **_kw):
            self.assertEqual(timeout, self.e.svc.deep_timeout)
            for i in range(5):
                on_event({"type": "tool_use", "id": f"t{i}", "name": "WebSearch", "input": "x"})
                time.sleep(0.1)
                on_event({"type": "tool_result", "id": f"t{i}", "name": "WebSearch", "ok": True, "body": body(i)})
            return {"ok": True, "lines": ["오래 걸렸지만 완료"], "conf": "low"}
        self.e.svc.ask_fn = ask_fn
        self.e.svc.deep_timeout = 180
        self.ask()
        self.e.svc.jobs.join()
        self.assertIn("오래 걸렸지만 완료", read_slot(self.e.store.root, 1))


class StallSalvageTest(unittest.TestCase):
    def setUp(self):
        self.e = Env()
        self.e.svc._pass_events = True
        self.e.svc.hb_interval = 0.2
        self.addCleanup(self.e.close)
        self.calls = []

    def make(self, salvage_result, events=True, stalled=True):
        def ask_fn(q, on_event=None, tier="deep", evidence=None, **_kw):
            self.calls.append((tier, evidence))
            if tier == "salvage":
                return dict(salvage_result) if salvage_result else {"ok": False, "error": "salvage_fail"}
            if events:
                on_event({"type": "tool_use", "id": "t1", "name": "mcp__wowlocal__local_place", "input": "x"})
                on_event({"type": "tool_result", "id": "t1", "name": "mcp__wowlocal__local_place", "ok": True,
                          "body": body(1)})
            out = {"ok": False, "error": "stalled"}
            if stalled:
                out["stalled"] = {"tool": "mcp__wowdb__search", "phase": "tool", "waited_s": 22.4}
            return out
        return ask_fn

    def run_q(self):
        self.e.frame("Q", **ASK, text="질문", qid=f"{QC}-001", slot="1")
        self.e.settle()

    def test_stall_then_salvage(self):
        self.e.svc.ask_fn = self.make({"ok": True, "lines": ["장소1 은 얼라이언스 지역입니다"], "conf": "high", "src": "x"})
        cb_before = self.e.svc.wowdb_cb.snapshot()["consecutive"]
        self.run_q()
        self.assertEqual([t for t, _ in self.calls], ["deep", "salvage"])
        self.assertIn("장소1", self.calls[1][1])                          # 증거 요약 전달
        txt = read_slot(self.e.store.root, 1)
        self.assertIn('status = "ok"', txt)
        self.assertIn("salvaged = true", txt)
        self.assertIn('conf = "mid"', txt)                               # conf 최대 mid
        d = self.e.svc.get_query("K7R4XQ-001")
        self.assertTrue(d["salvaged"])
        self.assertEqual(d["stall_events"][0]["tool"], "mcp__wowdb__search")
        st = self.e.svc.state()
        tools = {t["tool"]: t for t in st["stall"]["tools"]}
        self.assertEqual(tools["wowdb"]["stalls"], 1)
        self.assertEqual((st["stall"]["queries"], st["stall"]["total"]), (1, 1))
        self.assertEqual((st["salvage"]["count"], st["salvage"]["attempts"]), (1, 1))
        self.assertEqual(d["stall"], "wowdb")                           # 요약 stall = 도구(출처) 이름
        self.assertIsInstance(d["stage_limits"], list)
        self.assertTrue(d["stages"] and "name" in d["stages"][0])     # 기존 stages 는 그대로
        if self.e.svc._pass_wowdb:
            self.assertGreater(self.e.svc.wowdb_cb.snapshot()["consecutive"], cb_before)
        self.assertFalse([k for k in self.e.cache.data if k.startswith("ask|")])

    def test_salvage_fails_then_fact_fallback(self):
        orig = sv.facts_from_tool_result
        sv.facts_from_tool_result = lambda n, b, c: [{"text": "장소1: 얼라이언스 지역 (자료: 로컬 DB)", "kind": "place",
                                                       "src": "local"}]
        try:
            self.e.svc.ask_fn = self.make(None)
            self.run_q()
        finally:
            sv.facts_from_tool_result = orig
        txt = read_slot(self.e.store.root, 1)
        self.assertIn('status = "ok"', txt)
        self.assertIn(sv.FALLBACK_HEAD, txt)

    def test_no_evidence_stall_error(self):
        self.e.svc.ask_fn = self.make(None, events=False)
        self.run_q()
        self.assertEqual([t for t, _ in self.calls], ["deep"])          # 증거 없으면 salvage 안 함
        txt = read_slot(self.e.store.root, 1)
        self.assertIn('status = "error"', txt)
        self.assertIn("wowdb 응답이 없어 중단했습니다", txt)
        self.assertEqual(self.e.svc.get_query("K7R4XQ-001")["err"], "stall")

    def test_no_salvage_option(self):
        self.e.svc.salvage_enabled = False
        self.e.svc.ask_fn = self.make({"ok": True, "lines": ["x"], "conf": "mid"})
        self.run_q()
        self.assertEqual([t for t, _ in self.calls], ["deep"])


class WindowAndWriteTest(unittest.TestCase):
    def test_window_48_and_preset_12(self):
        self.assertEqual(sv.WINDOW_MULTI, 48)
        e = Env()
        try:
            e.svc.ask_fn = lambda q, **_kw: {"ok": True, "lines": ["답"], "conf": "low"}
            e.frame("Q", **ASK, text="질문", qid=f"{QC}-001", slot="250")   # 풀 경계: 250..256
            e.settle()
            self.assertIn('status = "ok"', read_slot(e.store.root, 256))
            e.frame("Q", **BASE_Q, qid=f"{QC}-002", slot="100")
            e.settle()
            self.assertIn('status = "ok"', read_slot(e.store.root, 111))
            self.assertIn('status = "empty"', read_slot(e.store.root, 112))
        finally:
            e.close()

    def test_ask_polls_and_slots_err(self):
        self.assertEqual(sv.ask_polls(1), 0)
        self.assertEqual(sv.ask_polls(60), 15)
        self.assertEqual(sv.ask_polls(68), 16)
        self.assertLess(sv.ask_polls(300), 48)                          # 300초 안에서는 48칸이 소진되지 않는다
        self.assertGreaterEqual(sv.ask_polls(330), 48)

    def test_serialized_writes(self):
        e = Env()
        try:
            e.svc.hb_interval = 0.01                                    # 하트비트와 진행 쓰기를 최대한 겹치게
            stop = threading.Event()

            def ask_fn(q, on_event=None, **_kw):
                for i in range(40):
                    on_event({"type": "tool_use", "id": f"t{i}", "name": ("WebSearch", "WebFetch")[i % 2], "input": "x"})
                    time.sleep(0.005)
                return {"ok": True, "lines": ["끝"], "conf": "low"}
            e.svc._pass_events = True
            e.svc.ask_fn = ask_fn
            e.frame("Q", **ASK, text="질문", qid=f"{QC}-001", slot="1")
            e.settle()
            stop.set()
            time.sleep(0.1)
            self.assertIn('status = "ok"', read_slot(e.store.root, 1))   # 최종이 하트비트에 덮이지 않음
            self.assertEqual(e.svc.stats["slot_errors"], 0)
        finally:
            e.close()


if __name__ == "__main__":
    unittest.main()
