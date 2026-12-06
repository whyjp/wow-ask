import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import wask.profiles as pf  # noqa: E402

PID = "3fa9c2d1"
SERVER = ["-m", "wask.state_mcp"]          # 자식은 모듈로 실행한다(작업 폴더가 코드 폴더이면 wask 를 찾는다)


def run_server(args, messages, timeout=20):
    """서버를 실제로 띄워 메시지를 한 번에 보내고(EOF로 종료) 응답 목록을 id 순 사전으로 돌려준다."""
    payload = "".join((m if isinstance(m, str) else json.dumps(m, ensure_ascii=False)) + "\n" for m in messages)
    p = subprocess.run([sys.executable, "-X", "utf8", *SERVER, *args], input=payload.encode("utf-8"),
                       capture_output=True, timeout=timeout, cwd=str(HERE))
    lines = [json.loads(x) for x in p.stdout.decode("utf-8").splitlines() if x.strip()]
    return p.returncode, lines


def call(i, name, arguments=None):
    return {"jsonrpc": "2.0", "id": i, "method": "tools/call", "params": {"name": name, "arguments": arguments or {}}}


INIT = [{"jsonrpc": "2.0", "id": 0, "method": "initialize",
         "params": {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"}]


class TestStateMcp(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="wowf_mcp_"))
        self.st = pf.ProfileStore(self.dir)
        recs = "~".join(f"{i},10,0,엘윈 숲,멀록 {'가' * 100} {i},처치\x01 {i}/8" for i in range(1, 100))
        chunks, cur = [], ""
        for r in recs.split("~"):
            if cur and len(cur) + len(r) + 1 > 2800:
                chunks.append(cur)
                cur = r
            else:
                cur = r if not cur else cur + "~" + r
        chunks.append(cur)
        for i, c in enumerate(chunks, 1):
            self.st.apply_part(PID, "quests", 3, 100, i, len(chunks), c)
        self.st.apply_part(PID, "taxi", 1, 100, 1, 1, "2,스톰윈드,1453~5,호수마을,1433")
        self.st.apply_part(PID, "quests_done", 1, 100, 1, 1, "100-120~300")
        self.st.add_note(PID, "골드샤이어에 귀환석 설정")
        self.profile = self.st.path(PID)
        self.wants = self.dir / f"{PID}.wants.json"

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def args(self, wants=True):
        return ["--profile", str(self.profile)] + (["--wants", str(self.wants)] if wants else [])

    def test_handshake_and_list(self):
        rc, out = run_server(self.args(), INIT + [{"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                                                  {"jsonrpc": "2.0", "id": 2, "method": "ping"},
                                                  {"jsonrpc": "2.0", "id": 3, "method": "nope"}])
        self.assertEqual(rc, 0)
        self.assertEqual([m["id"] for m in out], [0, 1, 2, 3])              # 알림에는 응답 없음
        self.assertEqual(out[0]["result"]["protocolVersion"], "2025-03-26")
        self.assertEqual(out[0]["result"]["serverInfo"]["name"], "wowfstate")
        names = [t["name"] for t in out[1]["result"]["tools"]]
        self.assertEqual(names, ["player_state_index", "player_state", "player_notes", "remember", "forget_note",
                                 "request_state"])
        for t in out[1]["result"]["tools"]:
            self.assertTrue(t["description"])
            self.assertEqual(t["inputSchema"]["type"], "object")
        self.assertEqual(out[2]["result"], {})
        self.assertEqual(out[3]["error"]["code"], -32601)

    def test_read_tools_and_truncation(self):
        rc, out = run_server(self.args(), INIT + [
            call(1, "player_state_index"),
            call(2, "player_state", {"category": "quests"}),
            call(3, "player_state", {"category": "taxi", "contains": "호수"}),
            call(4, "player_state", {"category": "quests_done", "contains": "105 200"}),
            call(5, "player_notes"),
        ])
        r = {m["id"]: m["result"] for m in out}
        self.assertIn("quests 99건(방금)", r[1]["content"][0]["text"])
        txt = r[2]["content"][0]["text"]
        self.assertFalse(r[2]["isError"])
        self.assertLessEqual(len(txt.encode("utf-8")), 12 * 1024)
        d = json.loads(txt)
        self.assertTrue(d["truncated"])
        self.assertEqual(d["n"], 99)
        self.assertLess(len(d["data"]), 50)
        self.assertEqual(d["shown"], len(d["data"]))
        self.assertNotIn("\x01", txt)                                          # 제어문자 제거
        self.assertEqual(json.loads(r[3]["content"][0]["text"])["data"], [{"nodeID": 5, "name": "호수마을", "map": 1433}])
        self.assertEqual(json.loads(r[4]["content"][0]["text"])["data"],
                         [{"id": 105, "done": True}, {"id": 200, "done": False}])
        self.assertEqual(r[5]["content"][0]["text"], "0. 골드샤이어에 귀환석 설정")

    def test_invalid_inputs(self):
        before = self.profile.read_bytes()
        rc, out = run_server(self.args(), INIT + [
            call(1, "player_state", {"category": "../../etc"}),
            call(2, "player_state", {"category": "quests", "contains": "x" * 61}),
            call(3, "player_state", {"category": "quests", "limit": 51}),
            call(4, "request_state", {"categories": ["quests", "evil"]}),
            call(5, "forget_note", {"index": 7}),
            call(6, "remember", {"note": "   "}),
            call(7, "no_such_tool"),
            call(8, "player_state", {}),
            "{not json",
            {"jsonrpc": "2.0", "id": 9, "method": "tools/call", "params": {"name": "remember", "arguments": "x"}},
        ])
        by = {m["id"]: m for m in out}
        for i in range(1, 9):
            self.assertTrue(by[i]["result"]["isError"], i)
        self.assertTrue(by[9]["result"]["isError"])
        self.assertEqual(by[None]["error"]["code"], -32700)
        self.assertEqual(self.profile.read_bytes(), before)                     # 실패한 호출은 아무것도 쓰지 않음
        self.assertFalse(self.wants.exists())

    def test_write_tools_only_touch_notes_and_wants(self):
        before = json.loads(self.profile.read_text(encoding="utf-8"))
        rc, out = run_server(self.args(), INIT + [
            call(1, "remember", {"note": "늑대 펫\x07을 선호"}),
            call(2, "remember", {"note": "늑대 펫 을 선호"}),
            call(3, "forget_note", {"index": 0}),
            call(4, "request_state", {"categories": ["taxi", "bags"]}),
            call(5, "request_state", {"categories": ["quests", "taxi"]}),
        ])
        by = {m["id"]: m["result"] for m in out}
        self.assertFalse(by[1]["isError"])
        self.assertIn("이미", by[2]["content"][0]["text"])
        self.assertFalse(by[3]["isError"])
        self.assertFalse(by[5]["isError"])
        after = json.loads(self.profile.read_text(encoding="utf-8"))
        self.assertEqual(after["cats"], before["cats"])
        self.assertEqual(after["wants"], before["wants"])                       # --wants 가 있으면 프로필 wants 는 그대로
        self.assertEqual([n["text"] for n in after["notes"]], ["늑대 펫 을 선호"])
        changed = {k for k in set(after) | set(before) if after.get(k) != before.get(k)}
        self.assertIn("notes", changed)
        self.assertLessEqual(changed, {"notes", "updated"})
        d = json.loads(self.wants.read_text(encoding="utf-8"))
        self.assertEqual(d["wants"], ["taxi", "bags", "quests"])
        self.assertEqual(pf.take_wants_file(self.wants), ["taxi", "bags", "quests"])

    def test_large_quests_done_truncated_at_range_boundary(self):
        toks = [str(10000 + 2 * i) for i in range(3000)]                       # 이어지지 않는 ID 3000개
        chunks = ["~".join(toks[i:i + 400]) for i in range(0, 3000, 400)]
        for i, c in enumerate(chunks, 1):
            self.st.apply_part(PID, "quests_done", 2, 200, i, len(chunks), c)
        rc, out = run_server(self.args(), INIT + [call(1, "player_state", {"category": "quests_done"}),
                                                  call(2, "player_state", {"category": "quests_done",
                                                                           "contains": "10004 10005"})])
        txt = out[1]["result"]["content"][0]["text"]
        self.assertLessEqual(len(txt.encode("utf-8")), 12 * 1024)
        d = json.loads(txt)
        self.assertTrue(d["truncated"])
        self.assertEqual(d["n"], 3000)
        rng = d["data"][0]["ranges"]
        self.assertGreater(len(rng), 8000)
        self.assertTrue(rng.startswith("10000~10002"))
        self.assertTrue(all(t.isdigit() for t in rng.split("~")))               # 토큰 경계에서 자름
        self.assertEqual(json.loads(out[2]["result"]["content"][0]["text"])["data"],
                         [{"id": 10004, "done": True}, {"id": 10005, "done": False}])

    def test_request_state_without_wants_file(self):
        rc, out = run_server(self.args(wants=False), INIT + [call(1, "request_state", {"categories": ["equipment"]})])
        self.assertFalse(out[1]["result"]["isError"])
        self.assertEqual(json.loads(self.profile.read_text(encoding="utf-8"))["wants"], ["equipment"])

    def test_missing_profile(self):
        missing = self.dir / "00000000.json"
        rc, out = run_server(["--profile", str(missing)], INIT + [call(1, "player_state_index"),
                                                               call(2, "player_state", {"category": "taxi"})])
        self.assertEqual(rc, 0)
        self.assertIn("없습니다", out[1]["result"]["content"][0]["text"])
        self.assertEqual(json.loads(out[2]["result"]["content"][0]["text"])["status"], "missing")
        self.assertFalse(missing.exists())


if __name__ == "__main__":
    unittest.main()
