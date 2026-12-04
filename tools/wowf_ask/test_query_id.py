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

    def test_restart_restores_with_question(self):
        """방침(사용자 결정: 이 PC 로컬에만 저장): 질문 원문은 queries.jsonl 에 남아 재시작 뒤에도 복원된다.
        좌표·하위 지역·sid 원문은 여전히 남기지 않는다."""
        self.q(SID, 1, text=SECRET, x=X, y=Y, subzone=SUBZ, intent="ask")
        raw = self.rec_path.read_text(encoding="utf-8")
        self.assertIn(SECRET, raw)
        for bad in (XY, SUBZ, SID):
            self.assertNotIn(bad, raw)
        # 새 서비스(재시작)가 같은 파일을 읽는다
        st = sv.QueryStore(file=qhistory.RecordFile(self.rec_path))
        rec = st.get("AbCd12-1")
        self.assertTrue(rec["restored"])
        self.assertEqual(rec["status"], "done")
        self.assertEqual(rec["question"], SECRET)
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
        self.assertEqual(rep["question"]["text"], SECRET)
        self.assertIsNone(report.offline_report("nope-9", repo))


class RestoredQuestionTest(unittest.TestCase):
    """질문 원문 방침(사용자 결정: 이 PC 로컬 `data/` 에만 저장, 게임 데이터 질의는 동의한 것으로 간주):
    queries.jsonl 에 `question` 을 남겨 재시작 뒤에도 복원한다. 로그·progress_log·costs·콘솔 출력에는 넣지 않는다.
    질문 필드가 없는 옛 기록은 상세 응답에서만 스레드 턴으로 보충한다."""

    def setUp(self):
        import memory
        self.e = Env()
        self.rec_path = self.e.tmp / "queries.jsonl"
        self.e.svc.store = sv.QueryStore(file=qhistory.RecordFile(self.rec_path))
        self.e.svc.threads = memory.ThreadStore(self.e.tmp / "threads")

    def tearDown(self):
        self.e.close()

    def ask(self, n=1, text=SECRET, **kw):
        self.e.frame("Q", sid=SID, **{**Q, "qid": f"{SID}-{n}", "slot": "7", "zone": "엘윈 숲", "intent": "ask",
                                     "text": text, "tid": "0a1b2c3d", **kw})
        self.e.settle()

    def restart(self):
        self.e.svc.store = sv.QueryStore(file=qhistory.RecordFile(self.rec_path))

    def strip_question_from_file(self):
        """질문 필드가 없는 옛 기록 흉내."""
        rows = [json.loads(x) for x in self.rec_path.read_text(encoding="utf-8").splitlines()]
        for r in rows:
            r.pop("question", None)
        self.rec_path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")

    def test_question_persisted_but_not_in_logs_or_costs(self):
        self.ask()
        live = self.e.svc.get_query("AbCd12-1")
        self.assertEqual(live["question"], SECRET)
        self.assertNotIn("question_src", live)   # 레코드 자체의 원문이면 보충 표시 없음
        rows = [json.loads(x) for x in self.rec_path.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(rows[-1]["question"], SECRET)
        self.assertFalse(any(SECRET in str(x) for x in self.e.out))                       # 콘솔 출력
        self.assertFalse(any(SECRET in str(x) for x in rows[-1].get("log") or []))         # 레코드의 로그 줄
        self.assertFalse(any(SECRET in str(x) for x in rows[-1].get("progress_log") or []))
        self.assertNotIn(SECRET, (self.e.tmp / "costs.jsonl").read_text(encoding="utf-8"))
        self.assertFalse(any(SECRET in str(x) for x in live.get("log") or []))

    def test_main_wires_records_under_data_ask_and_data_is_gitignored(self):
        """소스 배선 단언: service.main 이 질의 기록기를 repo 의 data/ask/queries.jsonl 로 만들고, .gitignore 가 data/ 를 제외한다.
        (기록기가 받은 경로에만 쓰는 것은 이 클래스의 다른 시험이 임시 디렉터리에서 확인한다.)"""
        root = Path(__file__).resolve().parents[2]
        src = (Path(__file__).resolve().parent / "service.py").read_text(encoding="utf-8")
        self.assertIn('qhistory.RecordFile(repo / "data" / "ask" / "queries.jsonl")', src)
        self.assertIn("data/", [x.strip() for x in (root / ".gitignore").read_text(encoding="utf-8").splitlines()])

    def test_restart_restores_question_without_thread(self):
        self.ask()
        self.e.svc.threads = None   # 스레드 없이도 파일만으로 복원
        self.restart()
        d = self.e.svc.get_query("AbCd12-1")
        self.assertTrue(d["restored"])
        self.assertEqual(d["question"], SECRET)
        self.assertNotIn("question_src", d)
        r, b = self.e.get("/api/query/AbCd12-1")
        self.assertEqual(json.loads(b)["question"], SECRET)

    def test_legacy_record_falls_back_to_thread_turn(self):
        self.ask()
        th = self.e.svc.threads.load("0a1b2c3d")
        self.assertEqual([t["qid"] for t in th["turns"]], ["AbCd12-1"])   # 스레드 턴은 대시보드 ID 를 남긴다
        self.strip_question_from_file()
        self.restart()
        self.assertIsNone(self.e.svc.store.get("AbCd12-1")["question"])   # 옛 기록: 필드 없음
        d = self.e.svc.get_query("AbCd12-1")
        self.assertTrue(d["restored"])
        self.assertEqual((d["question"], d["question_src"]), (SECRET, "thread"))
        r, b = self.e.get("/api/query/AbCd12-1")
        self.assertEqual(json.loads(b)["question_src"], "thread")

    def test_legacy_record_without_thread_match_stays_empty(self):
        self.ask()
        self.strip_question_from_file()
        self.restart()
        # 같은 대시보드 ID 라도 턴 시각이 접수~완료 구간 밖이면 다른 질의(ID 재사용)로 보고 쓰지 않는다
        th = self.e.svc.threads.load("0a1b2c3d")
        th["turns"][0]["t"] = int(th["turns"][0]["t"]) - 3600
        self.e.svc.threads._save(th)
        d = self.e.svc.get_query("AbCd12-1")
        self.assertIsNone(d["question"])
        self.assertNotIn("question_src", d)
        self.e.svc.threads = None   # 스레드 저장소가 꺼져 있어도 상세는 그대로
        self.assertIsNone(self.e.svc.get_query("AbCd12-1")["question"])

    def test_restored_preset_has_no_question(self):
        self.e.frame("Q", sid=SID, **{**Q, "qid": f"{SID}-2", "slot": "7", "zone": "엘윈 숲", "tid": "0a1b2c3d"})
        self.e.settle()
        self.assertNotIn('"question"', self.rec_path.read_text(encoding="utf-8"))   # 빈 질문은 쓰지 않는다
        self.restart()
        d = self.e.svc.get_query("AbCd12-2")
        self.assertFalse(d["has_text"])
        self.assertIsNone(d["question"])   # 버튼 질문은 화면이 의도 이름으로 보인다(스레드의 의도 이름을 원문처럼 쓰지 않음)

    def test_question_capped_and_flattened(self):
        """레코드와 파일의 question: 200자 상한, 줄바꿈·제어문자는 공백."""
        import claude_runner
        self.ask(text="줄1\n줄2 " + "가" * 400)
        q = self.e.svc.get_query("AbCd12-1")["question"]
        self.assertLessEqual(len(q), claude_runner.MAX_TEXT_CHARS)
        self.assertNotIn("\n", q)
        row = json.loads(self.rec_path.read_text(encoding="utf-8").splitlines()[-1])
        self.assertEqual(row["question"], q)
        self.assertEqual(qhistory.QUESTION_MAX, claude_runner.MAX_TEXT_CHARS)
        # 저장 단계 방어: 검증을 거치지 않은 값이 와도 정리·상한
        v = qhistory.persist_view({"qid": "Ab-1", "question": "a\nb\x00c\t" + "x" * 500})
        self.assertEqual(len(v["question"]), qhistory.QUESTION_MAX)
        self.assertTrue(v["question"].startswith("a b c x"))
        self.assertNotIn("question", qhistory.persist_view({"qid": "Ab-1", "question": " \n "}))
        # 짝 없는 서로게이트는 '?' 로 바뀌어 기록 쓰기가 UnicodeEncodeError 로 건너뛰어지지 않는다
        self.assertEqual(qhistory.persist_view({"qid": "Ab-1", "question": "x\ud800y"})["question"], "x?y")
        with tempfile.TemporaryDirectory() as d:
            rf = qhistory.RecordFile(Path(d) / "q.jsonl")
            rf.append({"qid": "Ab-1", "question": "x\ud800y", "t_recv": 1})
            self.assertEqual(rf.load()[0]["question"], "x?y")
            # 다른 필드(zone, headline, lines)도 같은 치환으로 기록이 남는다(UnicodeEncodeError 가 호출부로 새지 않음)
            rf.append({"qid": "Ab-2", "zone": "z\ud800", "headline": "h\udfffx", "lines": ["l\ud800"], "t_recv": 2})
            got = {r["qid"]: r for r in rf.load()}["Ab-2"]
            self.assertEqual((got["zone"], got["headline"], got["lines"]), ("z?", "h?x", ["l?"]))
            rf.maxn = 2
            for i in range(3, 12):   # 압축(_compact)으로 다시 쓰는 경로
                rf.append({"qid": f"Ab-{i}", "zone": "z\ud800", "t_recv": i})
            self.assertEqual(rf.load()[-1]["zone"], "z?")
        # 한 줄 상한을 넘겨 핵심 필드만 남길 때도 질문은 남는다
        big = {"qid": "Ab-1", "question": "질문", "calls": [{"name": "x" * 40, "t0": i} for i in range(5000)]}
        self.assertEqual(json.loads(qhistory._fit(qhistory.persist_view(big), limit=200))["question"], "질문")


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
            self.assertIn(SECRET, "".join(lines))       # 질문 원문은 남는다(로컬 저장 방침)
            self.assertNotIn(X, "".join(lines))          # 맥락 문장(좌표)은 남기지 않는다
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
