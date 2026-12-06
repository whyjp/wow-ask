"""계약 17(플레이어 상태 기억) 서비스 연동 테스트. E 의 실제 profiles.ProfileStore 를 임시 폴더로 쓴다."""
import http.client
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wask.dashboard_server as ds  # noqa: E402
import wask.profiles as profiles  # noqa: E402
import wask.service as sv  # noqa: E402
from test_service import BASE_Q, SID, QC, Env, LuaRuntime, lua_load, read_slot  # noqa: E402

PID = "1a2b3c4d"
SECRET_TITLE = "비밀퀘스트제목XYZ"


class StateTest(unittest.TestCase):
    def setUp(self):
        self.e = Env()
        self.root = self.e.tmp / "profiles"
        self.store = profiles.ProfileStore(self.root)
        self.link = sv.ProfileLink(self.store, self.root, module=profiles)
        self.e.svc.profiles = self.link
        self.seen_kw = []

        def ask_fn(q, on_event=None, state_mcp=None):
            self.seen_kw.append({"q": q, "state_mcp": state_mcp})
            return sv.make_fake_ask(delay=0)(q)
        self.e.svc.ask_fn = ask_fn
        self.e.svc._pass_events = True
        self.e.svc._pass_state = True
        self.sub = self.e.svc.bus.subscribe()

    def tearDown(self):
        self.e.svc.bus.unsubscribe(self.sub)
        self.e.close()

    def state(self, cat, data, part="1/1", v="3", **kw):
        self.e.frame("STATE", pid=PID, cat=cat, v=v, t="1796200000", part=part, data=data, **kw)

    def logs(self):
        return "\n".join(self.e.out) + json.dumps([d for k, d in self.sub.get_all(0.01) if k == "log"],
                                                  ensure_ascii=False)

    def test_state_parts_off_and_logs(self):
        self.state("quests", f"101,10,0,엘윈 숲,{SECRET_TITLE},늑대 0/8~", part="1/2")
        self.e.svc.poll_once()
        self.assertFalse(self.link.exists(PID))                    # 조각이 다 모이기 전
        self.state("quests", "102,11,1,엘윈 숲,두번째,완료", part="2/2")
        self.state("bags", "", off="1")
        self.e.frame("STATE", pid="NOTAPID!", cat="quests", data="x")   # 잘못된 pid
        self.state("quests", "x", part="5/2")                       # 잘못된 조각
        self.e.svc.poll_once()
        self.assertEqual(self.store.get_category(PID, "quests")["n"], 2)
        self.assertEqual(self.store.summary(PID)["cats"]["bags"]["status"], "off")
        lg = self.logs()
        self.assertIn("STATE quests 2건 수신", lg)
        self.assertIn("STATE bags 꺼짐 수신", lg)
        self.assertIn("STATE 형식이 잘못된", lg)
        for leak in (SECRET_TITLE, "엘윈 숲", "늑대", PID):
            self.assertNotIn(leak, lg)

    def test_want_serialized_and_state_mcp_args(self):
        self.state("quests", f"101,10,0,엘윈 숲,{SECRET_TITLE},x~")
        self.e.svc.poll_once()
        profiles.add_wants_file(self.link.wants_path(PID), ["reputation"])   # 에이전트 request_state
        self.e.frame("Q", **{**BASE_Q, "intent": "ask"}, text="질문", pid=PID, sv="quests:3,taxi:1,bad",
                     qid=f"{QC}-001", slot="1")
        self.e.settle()
        want = ["reputation", "quests_done", "taxi", "skills"]     # 에이전트 요청 > 저장된 적 없음
        txt = read_slot(self.e.store.root, 1)
        self.assertIn('want = { "' + '", "'.join(want) + '" }', txt)
        if LuaRuntime:
            self.assertEqual(lua_load(self.e.store.root / "WowfAskSlot001" / "Data.lua", "001")["want"], want)
        self.assertEqual(profiles.read_wants_file(self.link.wants_path(PID)), [])   # 요청 파일 비움
        kw = self.seen_kw[-1]
        self.assertTrue(kw["q"]["state_index"][0].startswith("quests 1건"))
        smcp = kw["state_mcp"]
        self.assertEqual(smcp["command"], sys.executable)
        self.assertEqual(smcp["args"][:2], ["-m", "wask.state_mcp"])
        self.assertEqual(smcp["args"][2:], ["--profile", str(self.root / f"{PID}.json"),
                                            "--wants", str(self.root / f"{PID}.wants.json")])
        self.assertFalse(any(k.startswith("ask|") for k in self.e.cache.data))   # state_index 있는 ask 는 캐시 안 함
        # 30초 안 같은 카테고리 반복 요청 없음
        self.e.frame("Q", **{**BASE_Q, "intent": "ask"}, text="질문", pid=PID, qid=f"{QC}-002", slot="13")
        self.e.settle()
        self.assertEqual(len(self.seen_kw), 2)
        w2 = lua_load(self.e.store.root / "WowfAskSlot013" / "Data.lua", "013").get("want") if LuaRuntime else None
        if w2:
            self.assertFalse(set(w2) & set(want))
        self.assertNotIn(SECRET_TITLE, self.logs())

    def test_no_profile_file_no_mcp_and_preset_cache(self):
        self.e.frame("Q", **BASE_Q, pid=PID, qid=f"{QC}-001", slot="1")
        self.e.settle()
        self.assertIsNone(self.seen_kw[-1]["state_mcp"])            # 프로필 파일 없음 → MCP 없음
        self.assertNotIn("state_index", self.seen_kw[-1]["q"])
        self.assertIn("want = {", read_slot(self.e.store.root, 1))  # 저장된 적 없으면 요청
        self.assertTrue(any(k.startswith("hunt|") for k in self.e.cache.data))  # 프리셋은 캐시 유지

    def test_hello_pid_carries_to_q(self):
        self.e.frame("HELLO", build="1", slots="64", pid=PID.upper())
        self.e.frame("Q", **BASE_Q, qid=f"{QC}-001", slot="1")        # Q 에 pid 가 없어도 HELLO 의 pid 사용
        self.e.settle()
        self.assertIn("want = {", read_slot(self.e.store.root, 1))

    def test_dashboard_profile_api(self):
        self.state("quests", f"101,10,0,엘윈 숲,{SECRET_TITLE},x~102,1,0,a,b,c")
        self.e.svc.poll_once()
        srv = ds.start(self.e.svc, 0, static_dir=self.e.tmp / "none")
        try:
            def get(p):
                c = http.client.HTTPConnection("127.0.0.1", srv.port, timeout=5)
                c.request("GET", p, headers={"Host": f"127.0.0.1:{srv.port}"})
                r = c.getresponse()
                b = r.read()
                c.close()
                return r.status, (json.loads(b) if b else None)
            st, lst = get("/api/profiles")
            self.assertEqual(st, 200)
            self.assertEqual([(x["pid"], x["pid4"], x["cats"]) for x in lst], [(PID, PID[:4], 1)])
            profiles.add_wants_file(self.link.wants_path(PID), [])
            self.store.add_wants(PID, ["taxi"])
            st, d = get(f"/api/profile/{PID}")
            self.assertEqual((st, d["pid"], d["pid4"]), (200, PID, PID[:4]))
            q = d["cats"]["quests"]
            self.assertEqual((q["n"], q["v"], q["status"]), (2, 3, "fresh"))
            self.assertTrue(q["received"] and q["t"])
            self.assertEqual(d["wants"], ["taxi"])
            self.assertEqual(d["notes"], [])
            self.assertNotIn('"data"', json.dumps(d))                  # 본문 없음
            self.assertNotIn(SECRET_TITLE, json.dumps(d, ensure_ascii=False))
            st, d = get(f"/api/profile/{PID}/quests?limit=1")
            self.assertEqual((st, d["cat"], d["n"], len(d["data"]), d["data"][0]["title"]), (200, "quests", 2, 1, SECRET_TITLE))
            self.assertIn("t", d)
            self.state("bags", "", off="1")
            self.e.svc.poll_once()
            self.assertEqual(get(f"/api/profile/{PID}")[1]["cats"]["bags"]["status"], "off")
            for bad in ("/api/profile/1A2B3C4D", "/api/profile/1a2b3c4", "/api/profile/1a2b3c4d5",
                        "/api/profile/..", "/api/profile/1a2b3c4d/q/x", "/api/profile/"):
                self.assertEqual(get(bad)[0], 400, bad)
            for bad in ("/api/profile/ffffffff", "/api/profile/1a2b3c4d/taxi", "/api/profile/1a2b3c4d/nope",
                        "/api/profile/1a2b3c4d/Quests"):
                self.assertEqual(get(bad)[0], 404, bad)
            c = http.client.HTTPConnection("127.0.0.1", srv.port, timeout=5)
            c.request("POST", "/api/profiles", headers={"Host": f"127.0.0.1:{srv.port}"})
            self.assertEqual(c.getresponse().status, 405)
            c.close()
        finally:
            ds.stop(srv)

    def test_parse_helpers(self):
        self.assertEqual(sv.parse_sv("quests:12,taxi:3, skills:5,Bad:1,x:y,:3"), {"quests": 12, "taxi": 3, "skills": 5})
        self.assertEqual(sv.parse_part("2/3"), (2, 3))
        for bad in ("0/1", "3/2", "1/41", "a/b", "x"):
            self.assertIsNone(sv.parse_part(bad))

    def test_forget_cli(self):
        self.state("quests", "101,10,0,a,b,c")
        self.e.svc.poll_once()
        orig = sv.load_profiles
        sv.load_profiles = lambda root: self.link
        try:
            self.assertEqual(sv.main(["--repo", str(self.e.tmp), "--forget", "zz"]), 2)
            self.assertEqual(sv.main(["--repo", str(self.e.tmp), "--forget", PID]), 0)
            self.assertFalse(self.link.exists(PID))
            self.state("quests", "101,10,0,a,b,c", v="4")
            self.e.svc.poll_once()
            self.assertEqual(sv.main(["--repo", str(self.e.tmp), "--forget", "all"]), 0)
            self.assertEqual(self.store.list_profiles(), [])
        finally:
            sv.load_profiles = orig


if __name__ == "__main__":
    unittest.main()
