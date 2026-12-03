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
