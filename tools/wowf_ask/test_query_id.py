"""질의 ID: 고유성(충돌 접미사), ID 해석, 한 번에 보는 리포트(개인 정보 필터), 재시작 후 조회, 없는 ID.
실제 ThreadingHTTPServer 를 임시 포트로 띄운다. 게임·claude 실행 없음."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import qhistory  # noqa: E402
import report  # noqa: E402
import service as sv  # noqa: E402
from test_dashboard import Env, Q  # noqa: E402

SID = "AbCd1234"
SID2 = "AbCd12zz"          # 앞 6자가 같은 다른 세션
SECRET = "비밀질문텍스트XYZ"
X, Y = "41.3", "65.9"      # 정확한 좌표(리포트·기록에 나오면 안 된다)
XY = f"{X}, {Y}"           # 맥락 문장에 들어가는 모양
SUBZ = "비밀하위지역"


class QueryIdTest(unittest.TestCase):
    def setUp(self):
        self.e = Env()
        self.rec_path = self.e.tmp / "queries.jsonl"
        self.e.svc.store = sv.QueryStore(file=qhistory.RecordFile(self.rec_path))

    def tearDown(self):
        self.e.close()

    def q(self, sid=SID, n=1, slot="7", **kw):
        self.e.frame("Q", sid=sid, **{**Q, "qid": f"{sid}-{n}", "slot": slot, "zone": "엘윈 숲", **kw})
        self.e.settle()

    def test_collision_gets_suffix_and_both_resolve(self):
        self.q(SID, 1)
        self.q(SID2, 1, slot="30")
        ids = sorted(x["qid"] for x in self.e.svc.list_queries(10))
        self.assertEqual(ids, ["AbCd12-1", "AbCd12-1b"])
        a, b = self.e.svc.get_query("AbCd12-1"), self.e.svc.get_query("AbCd12-1b")
        self.assertNotEqual(a["log_id"], b["log_id"])
        # 애드온 원본 qid(8자 sid)와 로그 ID 로도 정확한 질의가 풀린다
        self.assertEqual(self.e.svc.get_query(f"{SID2}-1")["qid"], "AbCd12-1b")
        self.assertEqual(self.e.svc.get_query(a["log_id"])["qid"], "AbCd12-1")
        self.assertEqual(self.e.svc.get_query("abcd12-1B")["qid"], "AbCd12-1b")   # 대소문자 무시
        # 게임 화면은 접미사를 모른다: 접미사 없는 ID 리포트는 가장 최근 것 + 나머지 목록
        rep = json.loads(self.e.get("/api/query/AbCd12-1/report")[1])
        self.assertEqual((rep["id"], rep["also_matched"]), ("AbCd12-1b", ["AbCd12-1"]))
        rep = json.loads(self.e.get("/api/query/AbCd12-1b/report")[1])   # 접미사를 정확히 주면 그 질의
        self.assertEqual((rep["id"], rep["also_matched"]), ("AbCd12-1b", []))

    def test_same_query_twice_keeps_id(self):
        self.q(SID, 1)
        self.q(SID, 1)
        self.assertEqual([x["qid"] for x in self.e.svc.list_queries(10)], ["AbCd12-1"])

    def test_cost_and_log_use_log_id(self):
        self.q(SID, 1)
        rec = self.e.svc.get_query("AbCd12-1")
        self.assertEqual(rec["log_id"], f"{sv.sid_hash(SID)}-1")
        costs = [json.loads(x) for x in (self.e.tmp / "costs.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual(costs[-1]["qid"], rec["log_id"])
        self.assertTrue(any("AbCd12-1" in x["msg"] for x in rec["log"]))

    def test_report_api_json_md_and_privacy(self):
        self.q(SID, 1, text=SECRET, x=X, y=Y, subzone=SUBZ, intent="ask")
        ctx = self.e.svc.get_query("AbCd12-1")["context"]   # 원본 레코드에는 좌표·하위 지역이 있다(필터가 의미 있음)
        self.assertIn(XY, ctx)
        self.assertIn(SUBZ, ctx)
        r, b = self.e.get("/api/query/AbCd12-1/report")
        self.assertEqual(r.status, 200)
        rep = json.loads(b)
        for k in ("id", "t_recv_utc", "context", "plan", "marks", "tier_runs", "calls", "lines", "conf",
                  "grounding", "cost", "cache", "problems", "log", "repro"):
            self.assertIn(k, rep)
        self.assertEqual(rep["context"]["race"], "Human")
        self.assertEqual(rep["context"]["level"], 12)
        self.assertEqual(rep["cost"]["usd"], 0.02)
        self.assertGreaterEqual(len(rep["cost"]["rows"]), 1)
        self.assertTrue(rep["log"])
        body = b.decode("utf-8")
        for bad in (XY, SUBZ, SID):
            self.assertNotIn(bad, body)
        r, md = self.e.get("/api/query/abcd12-1/report?format=md")
        self.assertEqual(r.status, 200)
        self.assertTrue(r.getheader("Content-Type").startswith("text/plain"))
        md = md.decode("utf-8")
        self.assertIn("# 질의 AbCd12-1", md)
        for bad in (XY, SUBZ, SID):
            self.assertNotIn(bad, md)
        # 질문 원문은 로그(콘솔·대시보드 로그)에 새로 퍼지지 않는다
        self.assertFalse(any(SECRET in str(x) for x in self.e.out))
        self.assertFalse(any(SECRET in x["msg"] for x in rep["log"]))

    def test_cli_live_offline_unknown(self):
        import subprocess
        self.q(SID, 1)
        repo = self.e.tmp / "repo"
        (repo / "data" / "ask").mkdir(parents=True)
        cli = [sys.executable, "-X", "utf8", str(Path(report.__file__)), "--repo", str(repo)]
        run = lambda *a: subprocess.run(cli + list(a), capture_output=True, timeout=30)  # noqa: E731
        r = run("abcd12-1", "--port", str(self.e.port))
        self.assertEqual(r.returncode, 0, r.stderr)
        out = r.stdout.decode("utf-8")
        self.assertIn("# 질의 AbCd12-1", out)
        self.assertIn("(출처: 서비스)", out)
        r = run("AbCd12-1", "--port", str(self.e.port), "--json")
        self.assertEqual(json.loads(r.stdout)["id"], "AbCd12-1")
        self.assertEqual(run("Zz9999-1", "--port", str(self.e.port)).returncode, 1)
        self.assertEqual(run("a b").returncode, 2)
        # 서비스 없이 파일만
        (repo / "data" / "ask" / "queries.jsonl").write_text(self.rec_path.read_text(encoding="utf-8"), encoding="utf-8")
        r = run("AbCd12-1", "--offline")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("data/ask/queries.jsonl", r.stdout.decode("utf-8"))
        self.assertEqual(run("Zz9999-1", "--offline").returncode, 1)

    def test_unknown_and_bad_id(self):
        self.assertEqual(self.e.get("/api/query/Zz9999-1/report")[0].status, 404)
        self.assertEqual(self.e.get("/api/query/a%20b/report")[0].status, 400)
        self.assertEqual(self.e.get("/api/query/Zz9999-1")[0].status, 404)

    def test_restart_restores_without_question(self):
        self.q(SID, 1, text=SECRET, x=X, y=Y, subzone=SUBZ, intent="ask")
        raw = self.rec_path.read_text(encoding="utf-8")
        for bad in (SECRET, XY, SUBZ, SID):
            self.assertNotIn(bad, raw)
        # 새 서비스(재시작)가 같은 파일을 읽는다
        st = sv.QueryStore(file=qhistory.RecordFile(self.rec_path))
        rec = st.get("AbCd12-1")
        self.assertTrue(rec["restored"])
        self.assertEqual(rec["status"], "done")
        self.assertIsNone(rec["question"])
        self.assertTrue(rec["log"])
        # 재시작 뒤 같은 앞 6자·같은 번호의 새 세션은 접미사
        self.e.svc.store = st
        self.q(SID2, 1, slot="30")
        self.assertIn("AbCd12-1b", [x["qid"] for x in self.e.svc.list_queries(10)])
        # 오프라인 CLI 경로(서비스 없이 파일만)
        repo = self.e.tmp / "repo"
        (repo / "data" / "ask").mkdir(parents=True)
        (repo / "data" / "ask" / "queries.jsonl").write_text(raw, encoding="utf-8")
        rep = report.offline_report("abcd12-1", repo)
        self.assertEqual(rep["id"], "AbCd12-1")
        self.assertTrue(rep["restored"])
        self.assertIsNone(rep["question"]["text"])
        self.assertIsNone(report.offline_report("nope-9", repo))


class MsgIdTest(unittest.TestCase):
    """메시지 ID(계약 28절): 애드온이 Q 의 qref 로 보낸 `<스레드 코드>-<일련번호>` 가 대시보드 ID 가 된다.
    전송 키(qid = <sid>-<세션 번호>)와 로그 ID(<sid 해시>-<세션 번호>)는 그대로다."""

    def setUp(self):
        self.e = Env()
        self.e.svc.store = sv.QueryStore(file=qhistory.RecordFile(self.e.tmp / "queries.jsonl"))

    def tearDown(self):
        self.e.close()

    def q(self, sid=SID, n=1, slot="7", **kw):
        self.e.frame("Q", sid=sid, **{**Q, "qid": f"{sid}-{n}", "slot": slot, **kw})
        self.e.settle()

    def ids(self):
        return sorted(x["qid"] for x in self.e.svc.list_queries(20))

    def test_qref_is_dashboard_id_and_wire_keys_stay(self):
        self.q(SID, 1, qref="K7R4XQ-001")
        rec = self.e.svc.get_query("K7R4XQ-001")
        self.assertEqual((rec["qid"], rec["base_id"], rec["n"]), ("K7R4XQ-001", "K7R4XQ-001", 1))
        self.assertEqual(rec["log_id"], f"{sv.sid_hash(SID)}-1")       # 비용·콘솔 로그 키는 세션 고유 그대로
        costs = [json.loads(x) for x in (self.e.tmp / "costs.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual(costs[-1]["qid"], rec["log_id"])
        self.assertTrue(any("K7R4XQ-001" in x["msg"] for x in rec["log"]))   # 대시보드 로그 줄은 메시지 ID
        # 대소문자 무시(코드 대문자로 정규화), 애드온 전송 키, 로그 ID 로도 풀린다
        for key in ("k7r4xq-001", "K7r4Xq-001", f"{SID}-1", rec["log_id"]):
            self.assertEqual(self.e.svc.get_query(key)["qid"], "K7R4XQ-001", key)
        rep = json.loads(self.e.get("/api/query/k7r4xq-001/report")[1])
        self.assertEqual(rep["id"], "K7R4XQ-001")

    def test_two_threads_same_session_serials_do_not_mix(self):
        # 한 세션에서 두 대화가 각자 001 을 쓴다: 전송 키는 세션 번호라 겹치지 않고 기록도 따로다
        self.q(SID, 1, qref="K7R4XQ-001")
        self.q(SID, 2, slot="30", qref="M3NPAD-001")
        self.q(SID, 3, slot="60", qref="K7R4XQ-002")
        self.assertEqual(self.ids(), ["K7R4XQ-001", "K7R4XQ-002", "M3NPAD-001"])
        logs = {self.e.svc.get_query(i)["log_id"] for i in self.ids()}
        self.assertEqual(len(logs), 3)

    def test_same_msg_id_from_other_session_gets_suffix(self):
        # SavedVariables 가 되감겨(비정상 종료) 같은 메시지 ID 가 다른 세션에서 다시 오면 접미사로 가른다
        self.q(SID, 1, qref="K7R4XQ-001")
        self.q(SID2, 1, slot="30", qref="K7R4XQ-001")
        self.assertEqual(self.ids(), ["K7R4XQ-001", "K7R4XQ-001b"])
        self.assertEqual(self.e.svc.get_query("k7r4xq-001B")["qid"], "K7R4XQ-001b")
        rep = json.loads(self.e.get("/api/query/K7R4XQ-001/report")[1])
        self.assertEqual((rep["id"], rep["also_matched"]), ("K7R4XQ-001b", ["K7R4XQ-001"]))
        # 같은 질의(같은 세션·같은 전송 키)가 다시 오면 같은 ID
        self.q(SID, 1, qref="K7R4XQ-001")
        self.assertEqual(self.ids(), ["K7R4XQ-001", "K7R4XQ-001b"])

    def test_bad_qref_falls_back_to_compat_id(self):
        for i, bad in enumerate(("k7r4xq-001", "K7R4XQ-1", "K7R4XQ1-001", "K7R4XQ-001x", "", "K7R4XQ_001"), start=1):
            self.q(SID, i, slot=str(i * 20), qref=bad)
        self.assertEqual(self.ids(), sorted(f"AbCd12-{i}" for i in range(1, 7)))

    def test_compat_ids_match_exact_case_first(self):
        # 호환 형식은 대소문자가 섞인 세션 앞 6자라 `AbCd12-1` 과 `abcd12-1` 은 다른 세션일 수 있다
        self.q("AbCd1234", 1)
        self.q("abcd1234", 1, slot="30")
        self.assertEqual(self.e.svc.get_query("AbCd12-1")["qid"], "AbCd12-1")
        self.assertEqual(self.e.svc.get_query("abcd12-1")["qid"], "abcd12-1")
        rep = json.loads(self.e.get("/api/query/AbCd12-1/report")[1])
        self.assertEqual((rep["id"], rep["also_matched"]), ("AbCd12-1", []))
        self.assertIn(self.e.svc.get_query("ABCD12-1")["qid"], ("AbCd12-1", "abcd12-1"))   # 둘 다 아니면 대소문자 무시

    def test_shape_and_normalize(self):
        ok = ("K7R4XQ-001", "K7R4XQ-999", "K7R4XQ-1000", "K7R4XQ-12345", "AB-001")
        bad = ("K7R4XQ-01", "k7r4xq-001", "K7R4XQX-001", "K7R4XQ-001b", "AbCd12-1", "K7R4XQ-")
        self.assertTrue(all(qhistory.MSG_ID_RE.match(x) for x in ok))
        self.assertFalse(any(qhistory.MSG_ID_RE.match(x) for x in bad))
        self.assertEqual(qhistory.norm_msg_id(" k7r4xq-001B "), "K7R4XQ-001b")
        self.assertEqual(qhistory.norm_msg_id("AbCd12-1"), "AbCd12-1")       # 호환 형식은 적힌 그대로
        self.assertTrue(qhistory.valid_id("K7R4XQ-1000b"))


class DashboardMsgIdJsTest(unittest.TestCase):
    """app.js 의 qid-pure 구간(메시지 ID 나누기)을 node 로 돌린다. node 가 없으면 건너뛴다."""

    def run_js(self, script):
        import shutil
        import subprocess
        node = shutil.which("node")
        if not node:
            raise unittest.SkipTest("node 없음")
        js = (Path(__file__).resolve().parent / "dashboard" / "app.js").read_text(encoding="utf-8")
        pure = js[js.index("// <qid-pure>"):js.index("// </qid-pure>")]
        out = subprocess.run([node, "-e", pure + script], capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)

    def test_parts_and_norm(self):
        r = self.run_js("""console.log(JSON.stringify({
  a: qidParts('K7R4XQ-001'), b: qidParts('K7R4XQ-1000b'), c: qidParts('AbCd12-3'), d: qidParts(''),
  e: qidParts('AbCd12-100'), f: qidParts('k7r4xq-001') }));""")
        self.assertEqual(r["a"], {"code": "K7R4XQ", "seq": "-001"})
        self.assertEqual(r["b"], {"code": "K7R4XQ", "seq": "-1000b"})
        for k in ("c", "d", "e", "f"):   # 호환 형식(대소문자 섞임)과 소문자는 나누지 않는다
            self.assertIsNone(r[k], k)

    def test_url_qid_adopts_server_id(self):
        # 주소 ?qid= 는 적힌 그대로 서버에 묻고(서버가 대소문자·별칭을 푼다) 돌려받은 대시보드 ID 로 맞춘다.
        # 호환 형식 `AbCd12-100` 을 화면에서 대문자로 바꾸지 않는다(다른 세션 `ABCD12-100` 과 섞이지 않게).
        js = (Path(__file__).resolve().parent / "dashboard" / "app.js").read_text(encoding="utf-8")
        self.assertIn("selected: params.get('qid') || null,", js)
        self.assertIn("S.selected = body.qid;", js)


class RecordFileTest(unittest.TestCase):
    def test_cap_and_compaction(self):
        with tempfile.TemporaryDirectory() as d:
            rf = qhistory.RecordFile(Path(d) / "q.jsonl", maxn=5)
            for i in range(23):
                rf.append({"qid": f"Ab-{i}", "t_recv": i, "question": SECRET, "context": X, "rpc": [{"a": 1}]})
            lines = (Path(d) / "q.jsonl").read_text(encoding="utf-8").splitlines()
            self.assertLessEqual(len(lines), 10)
            got = rf.load()
            self.assertEqual([r["qid"] for r in got], [f"Ab-{i}" for i in range(18, 23)])
            self.assertNotIn(SECRET, "".join(lines))
            self.assertNotIn(X, "".join(lines))
            self.assertEqual(got[-1]["rpc_n"], 1)

    def test_answers_whitelisted(self):
        v = qhistory.persist_view({"qid": "Ab-1", "answers": [{"n": 1, "lines": ["a"], "noted": "상태메모", "refs": [1]}]})
        self.assertEqual(v["answers"], [{"n": 1, "lines": ["a"]}])

    def test_record_byte_cap(self):
        big = {"qid": "Ab-1", "calls": [{"name": "x" * 40, "t0": i} for i in range(5000)], "lines": ["가" * 300] * 16}
        line = qhistory._fit(qhistory.persist_view(big))
        self.assertLessEqual(len(line.encode("utf-8")), qhistory.REC_MAX_BYTES)
        self.assertTrue(json.loads(line)["trimmed"])

    def test_log_ring_word_boundary(self):
        ring = qhistory.LogRing()
        ring.add(1.0, "info", "완료 ab12cd-1 100ms", "완료 AbCd12-1 100ms")
        ring.add(2.0, "info", "완료 ab12cd-12 100ms", "완료 AbCd12-12 100ms")
        self.assertEqual([x["msg"] for x in ring.find(("AbCd12-1", "ab12cd-1"))], ["완료 AbCd12-1 100ms"])


if __name__ == "__main__":
    unittest.main()
