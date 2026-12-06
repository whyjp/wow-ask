"""계약 18.3: wowgame MCP 서버를 실제 subprocess로 띄워 검사 (네트워크 없음, 가짜 응답자 스레드)."""
import json
import queue
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import wask.game_mcp as gm  # noqa: E402
from test_api_catalog import sample_catalog  # noqa: E402

SERVER = ["-m", "wask.game_mcp"]          # 자식은 모듈로 실행한다(작업 폴더가 코드 폴더이면 wask 를 찾는다)


class Responder(threading.Thread):
    """rpc 폴더를 감시하다 req.json이 생기면 res.json을 써 준다(서비스 B 역할 흉내)."""

    def __init__(self, rpc_dir: Path, make=None):
        super().__init__(daemon=True)
        self.rpc_dir, self.stop_ev, self.seen = rpc_dir, threading.Event(), []
        self.make = make or (lambda req: {"id": req["id"], "ok": True, "ms": 3,
                                          "data": {"api": req["api"], "args": req["args"]}, "cached": False})

    def run(self):
        done = set()
        while not self.stop_ev.is_set():
            for p in sorted(self.rpc_dir.glob("c*.req.json")):
                if p.name in done:
                    continue
                done.add(p.name)
                req = json.loads(p.read_text(encoding="utf-8"))
                self.seen.append(req)
                res = self.make(req)
                if res is None:
                    continue
                out = self.rpc_dir / (req["id"] + ".res.json")
                tmp = out.with_name(out.name + ".tmp")
                tmp.write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
                tmp.replace(out)
            time.sleep(0.02)


class McpTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.rpc = self.d / "rpc" / "q1"
        self.rpc.mkdir(parents=True)
        cat, _ = sample_catalog()
        self.catalog = self.d / "catalog.json"
        self.catalog.write_text(json.dumps(cat, ensure_ascii=False), encoding="utf-8")
        self.proc = None
        self.resp = None

    def tearDown(self):
        if self.resp:
            self.resp.stop_ev.set()
            self.resp.join(2)
        if self.proc:
            self.proc.kill()
            self.proc.wait(5)
            for s in (self.proc.stdin, self.proc.stdout):
                s.close()
        self.tmp.cleanup()

    def start(self, *extra, responder=True, make=None):
        self.proc = subprocess.Popen(
            [sys.executable, *SERVER, "--rpc-dir", str(self.rpc), "--catalog", str(self.catalog), *extra],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, cwd=str(HERE))
        self.lines = queue.Queue()

        def reader():
            for line in self.proc.stdout:
                self.lines.put(line)
        threading.Thread(target=reader, daemon=True).start()
        if responder:
            self.resp = Responder(self.rpc, make)
            self.resp.start()
        self.nid = 0
        r = self.rpc_call("initialize", {"protocolVersion": "2025-03-26", "capabilities": {},
                                         "clientInfo": {"name": "t", "version": "0"}})
        self.assertEqual(r["result"]["protocolVersion"], "2025-03-26")
        self.send({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def send(self, msg):
        self.proc.stdin.write((json.dumps(msg) + "\n").encode("utf-8"))
        self.proc.stdin.flush()

    def rpc_call(self, method, params=None, timeout=20):
        self.nid += 1
        self.send({"jsonrpc": "2.0", "id": self.nid, "method": method, "params": params or {}})
        line = self.lines.get(timeout=timeout)
        msg = json.loads(line.decode("utf-8"))
        self.assertEqual(msg["id"], self.nid)
        return msg

    def tool(self, name, args):
        r = self.rpc_call("tools/call", {"name": name, "arguments": args})["result"]
        text = r["content"][0]["text"]
        self.assertLessEqual(len(text.encode("utf-8")), gm.MAX_BODY)
        return json.loads(text), r["isError"]

    def reqs(self):
        return sorted(p.name for p in self.rpc.glob("*.req.json"))

    # ---------------------------------------------------------------- 테스트

    def test_initialize_list_ping(self):
        self.start()
        tools = self.rpc_call("tools/list")["result"]["tools"]
        self.assertEqual([t["name"] for t in tools], ["wow_api_search", "wow_api_info", "wow_call", "wow_batch"])
        batch_desc = tools[3]["description"]
        for kw in ("3~8초", "2라운드", "24", "캐시"):
            self.assertIn(kw, batch_desc)
        self.assertEqual(self.rpc_call("ping")["result"], {})
        self.assertEqual(self.rpc_call("nope")["error"]["code"], -32601)

    def test_search_and_info(self):
        self.start(responder=False)
        out, err = self.tool("wow_api_search", {"query": "quest log info"})
        self.assertFalse(err)
        self.assertEqual(out["results"][0]["sig"], "C_QuestLog.GetInfo(questLogIndex) → info")
        out, err = self.tool("wow_api_info", {"api": "C_Map.GetMapInfo"})
        self.assertTrue(out["allowed"])
        self.assertEqual(out["ttl_class"], "static")
        self.assertEqual(out["default_ttl"], 86400)
        self.assertEqual([f["name"] for f in out["returns"][0]["fields"]], ["mapID", "name", "mapType", "parentMapID"])
        out, _ = self.tool("wow_api_info", {"api": "C_QuestLog.GetSecretThing"})
        self.assertEqual((out["allowed"], out["reason"]), (False, "restricted"))
        out, _ = self.tool("wow_api_info", {"api": "IsInRaid"})
        self.assertFalse(out["in_catalog"])
        self.assertEqual(self.reqs(), [])

    def test_call(self):
        self.start()
        out, err = self.tool("wow_call", {"api": "C_Map.GetMapInfo", "args": [1415]})
        self.assertFalse(err)
        self.assertEqual(out["id"], "c1")
        self.assertTrue(out["ok"])
        self.assertEqual(out["data"], {"api": "C_Map.GetMapInfo", "args": [1415]})
        self.assertEqual((out["round"], out["rounds_left"], out["calls_left"]), (1, 1, 23))
        req = json.loads((self.rpc / "c1.req.json").read_text(encoding="utf-8"))
        self.assertEqual(req, {"id": "c1", "api": "C_Map.GetMapInfo", "args": [1415], "ttl": 86400,
                               "round": 1, "batch_id": "b1"})
        self.assertEqual(list(self.rpc.glob("*.tmp")), [])

    def test_batch_rounds_and_limits(self):
        self.start()
        calls = [{"api": "UnitClass", "args": ["player"]}, {"api": "C_QuestLog.GetInfo", "args": [1], "ttl": 0},
                 {"api": "UnitClass", "args": ["target"]}, {"api": "SetCVar", "args": ["a", "b"]}]
        out, err = self.tool("wow_batch", {"calls": calls})
        self.assertFalse(err)
        self.assertEqual(out["round"], 1)
        r = out["results"]
        self.assertTrue(r[0]["ok"] and r[1]["ok"])
        self.assertEqual(r[2], {"api": "UnitClass", "ok": False, "err": "denied:other_unit:1"})
        self.assertEqual(r[3]["err"], "denied:name_pattern")
        self.assertEqual(self.reqs(), ["c1.req.json", "c2.req.json"])  # 거부 항목은 파일 없음
        reqs = {q["id"]: q for q in self.resp.seen}
        self.assertEqual(reqs["c1"]["ttl"], 300)
        self.assertEqual(reqs["c2"]["ttl"], 0)
        self.assertEqual({q["batch_id"] for q in self.resp.seen}, {"b1"})
        # 2라운드: 호출 한도 24 - 2 = 22 남음 → 12개 묶음 OK
        out, err = self.tool("wow_batch", {"calls": [{"api": "GetTime"}] * 12})
        self.assertFalse(err)
        self.assertEqual((out["round"], out["rounds_left"], out["calls_left"]), (2, 0, 10))
        # 3라운드 초과
        out, err = self.tool("wow_call", {"api": "GetTime"})
        self.assertTrue(err)
        self.assertIn("rounds_exceeded", out["error"])
        self.assertEqual(len(self.reqs()), 14)

    def test_call_limit_and_batch_size(self):
        self.start("--max-rounds", "5", "--max-calls", "13")
        out, err = self.tool("wow_batch", {"calls": [{"api": "GetTime"}] * 13})
        self.assertTrue(err)
        self.assertIn("batch_too_large", out["error"])
        self.tool("wow_batch", {"calls": [{"api": "GetTime"}] * 12})
        out, err = self.tool("wow_batch", {"calls": [{"api": "GetTime"}] * 2})
        self.assertTrue(err)
        self.assertIn("calls_exceeded", out["error"])
        self.assertEqual(len(self.reqs()), 12)

    def test_denied_only_costs_nothing(self):
        self.start("--max-rounds", "1")
        out, err = self.tool("wow_call", {"api": "_G.GetMoney"})
        self.assertFalse(out["ok"])
        self.assertEqual(out["err"], "denied:forbidden_path")
        for api, args in (("loadstring", ["x"]), ("C_Map.GetMapInfo", [{"a": 1}]), ("UnitName", ["player"]),
                          ("a.b.c", []), ("C_QuestLog.GetSecretThing", [])):
            out, _ = self.tool("wow_call", {"api": api, "args": args})
            self.assertTrue(out["err"].startswith("denied:"), out)
        self.assertEqual(self.reqs(), [])
        out, err = self.tool("wow_call", {"api": "GetTime"})  # 거부는 라운드를 쓰지 않는다
        self.assertTrue(out["ok"])

    def test_timeout(self):
        self.start("--timeout", "0.4", responder=False)
        t0 = time.monotonic()
        out, err = self.tool("wow_call", {"api": "GetTime"})
        self.assertLess(time.monotonic() - t0, 3)
        self.assertEqual((out["ok"], out["err"]), (False, "timeout"))
        self.assertEqual(self.reqs(), ["c1.req.json"])

    def test_error_and_bad_response(self):
        def make(req):
            if req["api"] == "GetTime":
                return {"id": req["id"], "ok": False, "ms": 0, "err": "combat"}
            return {"id": "c999", "ok": True, "data": 1}  # 다른 id → 거부
        self.start(make=make)
        out, _ = self.tool("wow_batch", {"calls": [{"api": "GetTime"}, {"api": "GetMoney"}]})
        self.assertEqual(out["results"][0]["err"], "combat")
        self.assertEqual(out["results"][1]["err"], "bad_response")

    def test_truncation_korean(self):
        big = "가나다라마바사" * 3000  # UTF-8 약 63KB
        self.start(make=lambda req: {"id": req["id"], "ok": True, "ms": 1, "data": {"t": big}, "cached": True})
        out, err = self.tool("wow_call", {"api": "GetTime"})
        self.assertTrue(out["trunc"])
        self.assertTrue(out["cached"])
        self.assertIsInstance(out["data"], str)
        out, err = self.tool("wow_batch", {"calls": [{"api": "GetMoney"}] * 3})
        self.assertTrue(all(r["trunc"] for r in out["results"]))

    def test_truncation_full_batch_stays_parseable(self):
        def make(req):
            n = int(req["id"][1:])
            if n % 3 == 0:  # 작은 응답은 그대로, 따옴표 많은 응답은 이스케이프까지 고려해 잘림
                return {"id": req["id"], "ok": True, "ms": 1, "data": [1, 2]}
            return {"id": req["id"], "ok": True, "ms": 1, "data": {"q": '"\\' * 4000, "k": "한글" * 2000}}
        self.start(make=make)
        out, err = self.tool("wow_batch", {"calls": [{"api": "GetMoney"}] * 12})  # tool()이 12KB 이하를 확인
        self.assertFalse(err)
        self.assertEqual(len(out["results"]), 12)
        self.assertEqual(out["results"][2]["data"], [1, 2])
        self.assertNotIn("trunc", out["results"][2])
        self.assertTrue(out["results"][0]["trunc"])

    def test_restart_continues_counts(self):
        (self.rpc / "c5.req.json").write_text(json.dumps({"id": "c5", "api": "GetTime", "args": [], "ttl": 0,
                                                          "round": 2, "batch_id": "b2"}), encoding="utf-8")
        self.start()
        out, err = self.tool("wow_call", {"api": "GetTime"})
        self.assertTrue(err)
        self.assertIn("rounds_exceeded", out["error"])


class PathTest(unittest.TestCase):
    def test_callid_escape_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            self.assertEqual(gm.safe_call_path(base, "c12", ".res.json"), (base / "c12.res.json").resolve())
            for bad in ("../c1", "c1/../../x", "..\\c1", "c0", "c01", "x1", "c1.res", "C1", "c", "", None,
                        "c1234567", "/etc/passwd", "c1\x00"):
                with self.subTest(bad=bad):
                    with self.assertRaises(gm.ToolError):
                        gm.safe_call_path(base, bad, ".res.json")
            with self.assertRaises(gm.ToolError):
                gm.safe_call_path(base, "c1", "/../x.json")

    def test_fit_data(self):
        self.assertEqual(gm.fit_data({"a": 1}, 100), ({"a": 1}, False))
        s, tr = gm.fit_data("한" * 100, 50)
        self.assertTrue(tr)
        self.assertLessEqual(len(s.encode("utf-8")), 50)


if __name__ == "__main__":
    unittest.main()
