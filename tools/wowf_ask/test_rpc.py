"""계약 18(게임 API 프록시) 서비스 브리지 테스트. 가짜 wowgame(요청 파일)과 가짜 애드온(RPC 프레임)만 쓴다."""
import json
import sys
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wask.rpc_bridge as rb  # noqa: E402
import wask.service as sv  # noqa: E402
from test_service import BASE_Q, SID, QC, Env, LuaRuntime, lua_load  # noqa: E402

PID = "1a2b3c4d"


class Clock:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t


class OffsetClock:
    """실제 시간 + 주입한 오프셋(감시 주기는 그대로 돌고, 경과 시간만 앞당긴다)."""

    def __init__(self):
        self.off = 0.0

    def __call__(self):
        return time.monotonic() + self.off


def wait_res(d: Path, cid: str, timeout=8.0):
    p = d / f"{cid}.res.json"
    end = time.time() + timeout
    while time.time() < end:
        if p.exists():
            try:
                return json.loads(p.read_text(encoding="utf-8"))
            except ValueError:
                pass
        time.sleep(0.02)
    return None


@unittest.skipIf(LuaRuntime is None, "lupa 없음(가짜 애드온이 슬롯을 Lua로 읽는다)")
class RpcFlowTest(unittest.TestCase):
    def setUp(self):
        self.e = Env()
        svc = self.e.svc
        (self.e.tmp / "catalog.json").write_text('{"functions": []}', encoding="utf-8")
        self.allowed = True
        self.bridge = rb.RpcBridge(self.e.tmp / "rpc", rb.RpcCache(self.e.tmp / "rpc_cache.json"),
                                   write_calls=lambda s, r: None, catalog=None,
                                   check=lambda api, entry, args: (self.allowed and not api.startswith("UnitName"), ""))
        svc.rpc = self.bridge
        self.bridge.write_calls = svc._write_calls
        self.bridge.publish = svc.bus.publish
        svc.catalog_path = self.e.tmp / "catalog.json"
        self.calls = []        # 가짜 ask 가 보낸 요청 목록(질의별)
        self.results = []      # 가짜 ask 가 받은 res
        self.kw = []

        def ask_fn(q, on_event=None, state_mcp=None, game_mcp=None):
            self.kw.append(game_mcp)
            out = []
            if game_mcp:
                d = Path(game_mcp["args"][game_mcp["args"].index("--rpc-dir") + 1])
                reqs = self.calls.pop(0) if self.calls else []
                for r in reqs:
                    rb._write_json_atomic(d / f"{r['id']}.req.json", r)
                for r in reqs:
                    out.append(wait_res(d, r["id"]))
            self.results.append(out)
            return sv.make_fake_ask(delay=0)(q)
        svc.ask_fn = ask_fn
        svc._pass_events = svc._pass_state = svc._pass_game = True
        self.sub = svc.bus.subscribe()
        self.loaded = set()

    def tearDown(self):
        self.e.svc.bus.unsubscribe(self.sub)
        self.e.close()

    def addon_round(self, slot_from=1, reply=True, parts=1):
        """가짜 애드온: 아직 안 읽은 첫 윈도우 슬롯을 읽어 call 이면 실행해 RPC 프레임으로 답한다."""
        for n in range(slot_from, slot_from + 12):
            if n in self.loaded:
                continue
            for _ in range(50):  # 서비스가 같은 파일을 os.replace 하는 순간 Windows 읽기 거부 → 재시도
                try:
                    rec = lua_load(self.e.store.root / f"WowfAskSlot{n:03d}" / "Data.lua", f"{n:03d}")
                    break
                except PermissionError:
                    time.sleep(0.02)
            if rec.get("status") != "call":
                return None
            self.loaded.add(n)
            if reply:
                for c in rec["calls"]:
                    data = json.dumps({"api": c["api"], "args": c.get("args", []), "v": 1429 if "Map" in c["api"] else 12})
                    chunks = [data[i::parts] for i in range(parts)] if parts == 1 else \
                        [data[: len(data) // 2], data[len(data) // 2:]]
                    for i, ch in enumerate(chunks, 1):
                        self.e.frame("RPC", pid=PID, id=c["id"], ok="1", ms="3", part=f"{i}/{len(chunks)}", data=ch)
            return rec
        return None

    def drive(self, until, timeout=10.0, **kw):
        end = time.time() + timeout
        recs = []
        while time.time() < end:
            self.e.svc.poll_once()
            self.bridge.tick()
            r = self.addon_round(**kw)
            if r:
                recs.append(r)
            if until():
                return recs
            time.sleep(0.02)
        self.fail("timeout")

    def q(self, n, slot=1, rpc="1", **kw):
        self.e.frame("Q", **{**BASE_Q, "intent": "ask"}, text=f"질문{n}", pid=PID, rpc=rpc, qid=f"{QC}-{n:03d}",
                     slot=str(slot), **kw)

    def done(self):
        return self.e.svc.jobs.unfinished_tasks == 0

    def logs(self):
        return "\n".join(self.e.out) + json.dumps([d for k, d in self.sub.get_all(0.01) if k == "log"],
                                                  ensure_ascii=False)

    def test_call_round_trip_parts_cache_and_cleanup(self):
        self.calls = [[{"id": "c1", "api": "C_Map.GetBestMapForUnit", "args": ["player"], "ttl": 300, "round": 1,
                        "batch_id": "b1"},
                       {"id": "c2", "api": "UnitLevel", "args": ["player"], "ttl": 0, "round": 1, "batch_id": "b1"}]]
        self.q(1)
        recs = self.drive(self.done, parts=2)
        self.assertEqual(len(recs), 1)
        self.assertEqual([c["id"] for c in recs[0]["calls"]], ["c1", "c2"])
        self.assertEqual(recs[0]["calls"][0]["args"], ["player"])
        self.assertEqual(recs[0]["qid"], f"{QC}-001")
        res = self.results[-1]
        self.assertTrue(all(r["ok"] and not r["cached"] for r in res))
        self.assertEqual(res[0]["data"]["v"], 1429)                  # 2조각 조립
        self.assertEqual(res[0]["ms"], 3)
        gm = self.kw[-1]
        self.assertEqual(gm["command"], sys.executable)
        self.assertEqual(gm["args"][:2], ["-m", "wask.game_mcp"])
        self.assertEqual(gm["args"][4:], ["--catalog", str(self.e.tmp / "catalog.json")])
        self.assertFalse(Path(gm["args"][3]).exists())               # 질의 완료 후 정리
        final = lua_load(self.e.store.root / "WowfAskSlot002" / "Data.lua", "002")
        self.assertEqual(final["status"], "ok")                      # 남은 윈도우 슬롯에 최종 답
        d = self.e.svc.get_query("K7R4XQ-001")
        self.assertEqual([(x["api"], x["ok"], x["cached"]) for x in d["rpc"]],
                         [("C_Map.GetBestMapForUnit", True, False), ("UnitLevel", True, False)])
        self.assertTrue(d["rpc"][0]["bytes"] > 0 and d["rpc"][0]["args"] == '["player"]')
        evs = [x for k, x in self.sub.get_all(0.01) if k == "rpc"]
        self.assertEqual(len(evs), 2)
        lg = "\n".join(self.e.out)
        self.assertIn("게임 호출 2건(캐시 0건) 완료", lg)
        self.assertNotIn("GetBestMapForUnit", lg)
        self.assertNotIn("UnitLevel", lg)
        self.assertFalse(any(k.startswith("ask|") for k in self.e.cache.data))   # 게임 값을 쓴 답은 캐시 안 함
        # 같은 호출은 TTL 안에서 캐시 적중: 슬롯에 call 을 쓰지 않고 즉시 응답
        self.loaded.clear()
        self.calls = [[{"id": "c1", "api": "C_Map.GetBestMapForUnit", "args": ["player"], "ttl": 300}]]
        self.q(2, slot=13)
        recs = self.drive(self.done, slot_from=13)
        self.assertEqual(recs, [])
        self.assertTrue(self.results[-1][0]["cached"])
        self.assertEqual(self.results[-1][0]["data"]["v"], 1429)
        self.assertIn("게임 호출 1건(캐시 1건) 완료", "\n".join(self.e.out))

    def test_rpc_off_denied_badargs(self):
        self.calls = [[{"id": "c1", "api": "UnitLevel", "args": ["player"]}]]
        self.q(1, rpc="0")
        self.drive(self.done)
        self.assertEqual(self.results[-1][0]["err"], "rpc_off")
        self.calls = [[{"id": "d1", "api": "UnitName", "args": ["player"]},
                       {"id": "d2", "api": "_G.loadstring", "args": []},
                       {"id": "d3", "api": "UnitLevel", "args": {"x": 1}}]]
        self.q(2, slot=13)
        self.drive(self.done)
        self.assertEqual([r["err"] for r in self.results[-1]], ["denied", "denied", "badargs"])

    def test_batch_of_14_splits_into_two_slots(self):
        self.calls = [[{"id": f"c{i}", "api": "C_Map.GetMapInfo", "args": [i]} for i in range(1, 15)]]
        self.q(1)
        recs = self.drive(self.done)
        self.assertEqual([len(r["calls"]) for r in recs], [12, 2])
        self.assertTrue(all(r["ok"] for r in self.results[-1]))

    def test_timeout_and_window_exhausted(self):
        old = rb.CALL_TIMEOUT
        rb.CALL_TIMEOUT = 0.3
        try:
            self.calls = [[{"id": "c1", "api": "UnitLevel", "args": ["player"]}]]
            self.q(1)
            self.drive(self.done, reply=False)
            self.assertEqual(self.results[-1][0]["err"], "timeout")
        finally:
            rb.CALL_TIMEOUT = old
        # 호출 묶음을 쓴 뒤 시간이 많이 지나면(폴링 스케줄상 윈도우 소진) 최종 답은 err=slots
        clk = OffsetClock()
        self.bridge.clock = clk
        self.loaded.clear()
        self.calls = [[{"id": "c9", "api": "UnitLevel", "args": ["player"]}]]
        orig = self.bridge.on_frame

        def late(sid, payload):
            clk.off += 100
            return orig(sid, payload)
        self.bridge.on_frame = late
        # ask 는 윈도우 20칸(계약 22)이라 폴링 추정만으로는 소진되지 않는다: 소진 판정을 주입해 오류 경로를 확인
        self.bridge.window_exhausted = lambda s, w: True
        self.q(2, slot=13)
        self.drive(self.done, slot_from=13)
        final = lua_load(self.e.store.root / "WowfAskSlot020" / "Data.lua", "020")
        self.assertEqual((final["status"], final["err"]), ("error", "slots"))
        self.assertEqual(self.e.svc.get_query("K7R4XQ-002")["err"], "slots")

    def test_no_catalog_no_game_mcp(self):
        (self.e.tmp / "catalog.json").unlink()
        self.q(1)
        self.drive(self.done)
        self.assertIsNone(self.kw[-1])
        self.assertEqual(list((self.e.tmp / "rpc").glob("*")) if (self.e.tmp / "rpc").exists() else [], [])


class BridgeUnitTest(unittest.TestCase):
    def test_cache_ttl_and_keys(self):
        clk = Clock()
        c = rb.RpcCache(None, clock=clk)
        c.put(PID, "A.B", [1], {"x": 1}, 300)
        c.put(PID, "A.B", [2], {"x": 2}, 0)          # ttl 0 은 저장 안 함
        self.assertEqual(c.get(PID, "A.B", [1])["data"], {"x": 1})
        self.assertIsNone(c.get(PID, "A.B", [2]))
        self.assertIsNone(c.get("ffffffff", "A.B", [1]))   # pid 별
        clk.t += 301
        self.assertIsNone(c.get(PID, "A.B", [1]))
        self.assertTrue(rb.RpcCache.key(PID, "A.B", [1]).startswith(f"{PID}|api:A.B:"))

    def test_ttl_class(self):
        b = rb.RpcBridge(Path("."), rb.RpcCache(None), lambda s, r: None)
        self.assertEqual(b._ttl({"ttl": 5}, None), 5)
        self.assertEqual(b._ttl({}, {"ttl_class": "static"}), 86400)
        self.assertEqual(b._ttl({}, {"ttl_class": "character"}), 300)
        self.assertEqual(b._ttl({}, {"ttl_class": "volatile"}), 0)
        self.assertEqual(b._ttl({"ttl": True}, None), 0)

    def test_window_estimate(self):
        clk = Clock(0.0)
        b = rb.RpcBridge(Path("."), rb.RpcCache(None), lambda s, r: None, clock=clk)
        s = rb.Session("q", "s", PID, 1, True, Path("."), 0.0)
        clk.t = 14.5
        self.assertFalse(b.window_exhausted(s, 12))   # 5회
        s.batches = 3
        clk.t = 36.5
        self.assertTrue(b.window_exhausted(s, 12))    # 11 + 3


if __name__ == "__main__":
    unittest.main()
