"""질의 ID(계약 28절): 애드온 전송 qid = 서비스 내부 키 = 대시보드 ID = 질의 기록 = 비용 기록 = 로그, 하나의 값.
같은 ID 가 다시 올 때의 규칙(28.4), 한 번에 보는 리포트(개인 정보 필터), 재시작 후 조회, 형식이 다른 ID 거부.
실제 ThreadingHTTPServer 를 임시 포트로 띄운다. 게임·claude 실행 없음."""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wask.qhistory as qhistory  # noqa: E402
import wask.report as report  # noqa: E402
import wask.service as sv  # noqa: E402
from test_dashboard import Env, Q  # noqa: E402
from test_service import read_slot  # noqa: E402

HERE = Path(__file__).resolve().parent
SID = "AbCd1234"
SID2 = "Zx9Yw8Vu"          # 다른 게임 세션(되감김 뒤 다시 시작)
QID = "K7R4XQ-001"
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

    def q(self, qid=QID, sid=SID, slot="7", **kw):
        self.e.frame("Q", sid=sid, **{**Q, "qid": qid, "slot": slot, "zone": "엘윈 숲", **kw})
        self.e.settle()

    def ids(self):
        return sorted(x["qid"] for x in self.e.svc.list_queries(20))

    def costs(self):
        return [json.loads(x) for x in (self.e.tmp / "costs.jsonl").read_text(encoding="utf-8").splitlines()]

    def test_one_id_end_to_end(self):
        # 전송 qid → 슬롯 레코드 → 대시보드 상세 → 질의 기록 → 비용 기록 → 로그 → 리포트가 모두 같은 값이다
        self.q()
        self.assertIn(f'qid = "{QID}"', read_slot(self.e.store.root, 7))
        rec = self.e.svc.get_query(QID)
        self.assertEqual((rec["qid"], rec["n"]), (QID, 1))
        for k in ("base_id", "log_id", "qref", "also_matched"):
            self.assertNotIn(k, rec)
        self.assertEqual(self.costs()[-1]["qid"], QID)
        self.assertEqual([json.loads(x)["qid"] for x in self.rec_path.read_text(encoding="utf-8").splitlines()], [QID])
        self.assertTrue(any(QID in x["msg"] for x in rec["log"]))
        self.assertTrue(any(QID in x for x in self.e.out))            # 콘솔 로그도 같은 ID
        rep = json.loads(self.e.get(f"/api/query/{QID}/report")[1])
        self.assertEqual(rep["id"], QID)
        self.assertNotIn("log_id", rep)
        self.assertNotIn("also_matched", rep)
        self.assertGreaterEqual(len(rep["cost"]["rows"]), 1)
        self.assertEqual(self.e.svc.get_query("k7r4xq-001")["qid"], QID)   # 대소문자 무시(대문자로 맞춤)

    def test_seven_char_code_and_serials(self):
        self.q("K7R4XQA-001")
        self.q("K7R4XQ-1000", slot="30")
        self.assertEqual(self.ids(), ["K7R4XQ-1000", "K7R4XQA-001"])
        self.assertEqual(self.e.svc.get_query("K7R4XQ-1000")["n"], 1000)

    def test_other_shapes_are_dropped(self):
        # 질의 ID 모양이 아니면(세션 기반 번호, 8자 코드, 소문자, 2자리 번호, 접미사) 질의로 받지 않는다
        for i, bad in enumerate(("AbCd1234-1", "K7R4XQAB-001", "k7r4xq-001", "K7R4XQ-01", "K7R4XQ-001b", "K7R4X-001"), start=1):
            self.q(bad, slot=str(i * 20))
        self.assertEqual(self.ids(), [])
        self.assertTrue(any("qid 형식이 잘못된 질의를 버림" in x for x in self.e.out))

    def test_two_threads_same_session(self):
        self.q("K7R4XQ-001")
        self.q("M3NPAD-001", slot="30")
        self.q("K7R4XQ-002", slot="60")
        self.assertEqual(self.ids(), ["K7R4XQ-001", "K7R4XQ-002", "M3NPAD-001"])

    def test_same_id_again_after_done_replaces_record(self):
        # 되감김(28.4): 끝난 질의와 같은 ID 가 다른 세션에서 다시 오면 새 질의로 받고 기록은 새 것으로 바뀐다.
        # 앞 질의가 남긴 GIVEUP 표시는 지워져 새 답이 슬롯에 쓰인다.
        self.q(QID)
        self.e.frame("GIVEUP", sid=SID, qid=QID, reason="cancel")
        self.e.settle()
        t1 = self.e.svc.get_query(QID)["t_recv"]
        # 되감김은 비정상 종료 뒤 다시 시작한 경우다: 앞 질의의 비용 행을 10분 전으로 옮겨 시간 차를 흉내 낸다
        cp = self.e.tmp / "costs.jsonl"
        cp.write_text("".join(json.dumps({**r, "t": r["t"] - 600}) + "\n" for r in self.costs()), encoding="utf-8")
        self.e.store.reset()
        self.q(QID, sid=SID2, slot="30", intent="growth")
        rec = self.e.svc.get_query(QID)
        self.assertEqual(self.ids(), [QID])
        self.assertGreater(rec["t_recv"], t1)
        self.assertEqual(rec["intent"], "growth")
        self.assertIn(f'qid = "{QID}"', read_slot(self.e.store.root, 30))
        rows = report.cost_rows(self.e.tmp / "costs.jsonl", QID, rec["t_recv"], rec["t_done"])
        self.assertEqual(len(rows), 1)   # 앞 질의의 비용 행은 접수 시각 범위로 거른다
        # 레코드·리포트의 로그 줄은 새 접수 시각 이후 것만(앞 질의의 'GIVEUP 수신' 줄이 섞이지 않는다)
        self.assertTrue(rec["log"] and all(x["t"] >= round(rec["t_recv"], 3) - 0.001 for x in rec["log"]))
        self.assertFalse(any("GIVEUP" in x["msg"] for x in rec["log"]))
        rep = json.loads(self.e.get(f"/api/query/{QID}/report")[1])
        self.assertFalse(any("GIVEUP" in x["msg"] for x in rep["log"]))

    def test_same_id_while_running_is_dropped(self):
        # 같은 ID 의 작업이 아직 대기·실행 중이면 새 Q 를 버린다(이전 답이 새 질문 슬롯에 들어가지 않게)
        busy = type("J", (), {"qid": QID})()
        with self.e.svc.lock:
            self.e.svc.current = busy
        try:
            self.e.frame("Q", sid=SID2, **{**Q, "qid": QID, "slot": "30"})
            self.e.svc.poll_once()
        finally:
            with self.e.svc.lock:
                if self.e.svc.current is busy:
                    self.e.svc.current = None
        self.assertEqual(self.ids(), [])
        self.assertTrue(any("같은 질의 ID 가 아직 처리 중이라 버림" in x for x in self.e.out))

    def test_same_id_while_worker_holds_job(self):
        # 실제 작업 스레드가 같은 ID 를 들고 있는 동안(큐에서 꺼낸 직후 포함) 온 Q 는 버리고 하트비트도 덮어쓰지 않는다
        import threading
        gate = threading.Event()
        started = threading.Event()

        def slow_ask(query, on_event=None, **_kw):
            started.set()
            gate.wait(5)
            return {"ok": True, "lines": ["첫 답"], "conf": "mid", "src": "x"}
        self.e.svc.ask_fn = slow_ask
        self.e.frame("Q", sid=SID, **{**Q, "intent": "ask", "text": "첫", "qid": QID, "slot": "7"})
        self.e.svc.poll_once()
        self.assertTrue(started.wait(5))
        beat = self.e.svc._beats.get(QID)
        self.e.frame("Q", sid=SID2, **{**Q, "intent": "ask", "text": "둘", "qid": QID, "slot": "30"})
        self.e.svc.poll_once()
        self.assertIs(self.e.svc._beats.get(QID), beat)
        self.assertTrue(any("같은 질의 ID 가 아직 처리 중이라 버림" in x for x in self.e.out))
        gate.set()
        self.e.settle()
        self.assertEqual(self.e.svc.get_query(QID)["question"], "첫")

    def test_worker_idle_wakes_at_most_ten_per_second(self):
        # 빈 큐에서는 조건 변수로 기다린다(0.1초마다 한 번만 깸). 작업이 들어오면 바로 깨운다
        import time as _t
        w0 = self.e.svc._idle_wakes
        _t.sleep(1.0)
        self.assertLessEqual(self.e.svc._idle_wakes - w0, 12)
        t0 = _t.time()
        self.q()
        self.assertLess(_t.time() - t0, 3.0)
        self.assertEqual(self.e.svc.get_query(QID)["status"], "done")

    def test_giveup_shape_checked(self):
        self.e.frame("GIVEUP", sid=SID, qid="AbCd1234-1", reason="cancel")
        self.e.frame("GIVEUP", sid=SID, qid=QID, reason="cancel")
        self.e.svc.poll_once()
        self.assertEqual(self.e.svc.giveups, {QID})
        self.assertTrue(any("qid 형식이 잘못된 GIVEUP 을 버림" in x for x in self.e.out))

    def test_report_api_json_md_and_privacy(self):
        self.q(text=SECRET, x=X, y=Y, subzone=SUBZ, intent="ask")
        ctx = self.e.svc.get_query(QID)["context"]   # 원본 레코드에는 좌표·하위 지역이 있다(필터가 의미 있음)
        self.assertIn(XY, ctx)
        self.assertIn(SUBZ, ctx)
        r, b = self.e.get(f"/api/query/{QID}/report")
        self.assertEqual(r.status, 200)
        rep = json.loads(b)
        for k in ("id", "t_recv_utc", "context", "plan", "marks", "tier_runs", "calls", "lines", "conf",
                  "grounding", "cost", "cache", "problems", "log", "repro"):
            self.assertIn(k, rep)
        self.assertEqual(rep["context"]["race"], "Human")
        self.assertEqual(rep["context"]["level"], 12)
        self.assertEqual(rep["cost"]["usd"], 0.02)
        self.assertTrue(rep["log"])
        body = b.decode("utf-8")
        for bad in (XY, SUBZ, SID):
            self.assertNotIn(bad, body)
        r, md = self.e.get("/api/query/k7r4xq-001/report?format=md")
        self.assertEqual(r.status, 200)
        self.assertTrue(r.getheader("Content-Type").startswith("text/plain"))
        md = md.decode("utf-8")
        self.assertIn(f"# 질의 {QID}", md)
        for bad in (XY, SUBZ, SID):
            self.assertNotIn(bad, md)
        self.assertFalse(any(SECRET in str(x) for x in self.e.out))
        self.assertFalse(any(SECRET in x["msg"] for x in rep["log"]))

    def test_cli_live_offline_unknown(self):
        self.q()
        repo = self.e.tmp / "repo"
        (repo / "data" / "ask").mkdir(parents=True)
        cli = [sys.executable, "-X", "utf8", "-m", "wask.report", "--repo", str(repo)]
        run = lambda *a: subprocess.run(cli + list(a), capture_output=True, timeout=30, cwd=str(Path(report.__file__).parent.parent))  # noqa: E731
        r = run("k7r4xq-001", "--port", str(self.e.port))
        self.assertEqual(r.returncode, 0, r.stderr)
        out = r.stdout.decode("utf-8")
        self.assertIn(f"# 질의 {QID}", out)
        self.assertIn("(출처: 서비스)", out)
        r = run(QID, "--port", str(self.e.port), "--json")
        self.assertEqual(json.loads(r.stdout)["id"], QID)
        self.assertEqual(run("M3NPAD-009", "--port", str(self.e.port)).returncode, 1)
        self.assertEqual(run("a b").returncode, 2)
        self.assertEqual(run("AbCd12-1").returncode, 2)   # 질의 ID 모양이 아니다
        (repo / "data" / "ask" / "queries.jsonl").write_text(self.rec_path.read_text(encoding="utf-8"), encoding="utf-8")
        (repo / "data" / "ask" / "costs.jsonl").write_text((self.e.tmp / "costs.jsonl").read_text(encoding="utf-8"), encoding="utf-8")
        r = run(QID, "--offline")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("data/ask/queries.jsonl", r.stdout.decode("utf-8"))
        self.assertEqual(json.loads(run(QID, "--offline", "--json").stdout)["cost"]["usd"], 0.02)   # 비용 기록도 같은 ID
        self.assertEqual(run("M3NPAD-009", "--offline").returncode, 1)

    def test_unknown_and_bad_id(self):
        self.assertEqual(self.e.get("/api/query/M3NPAD-009/report")[0].status, 404)
        self.assertEqual(self.e.get("/api/query/a%20b/report")[0].status, 400)
        self.assertEqual(self.e.get("/api/query/AbCd12-1/report")[0].status, 400)
        self.assertEqual(self.e.get("/api/query/M3NPAD-009")[0].status, 404)

    def test_restart_restores_with_question_and_skips_other_shapes(self):
        """방침(사용자 결정: 이 PC 로컬에만 저장): 질문 원문은 queries.jsonl 에 남아 재시작 뒤에도 복원된다.
        좌표·하위 지역·sid 원문은 남기지 않는다. 질의 ID 모양이 아닌 줄은 건너뛴다."""
        self.q(text=SECRET, x=X, y=Y, subzone=SUBZ, intent="ask")
        raw = self.rec_path.read_text(encoding="utf-8")
        self.assertIn(SECRET, raw)
        for bad in (XY, SUBZ, SID):
            self.assertNotIn(bad, raw)
        # 질의 ID 모양이 아닌 줄(다른 형식으로 쌓인 기록)은 읽을 때 예외 없이 건너뛴다
        with open(self.rec_path, "a", encoding="utf-8") as f:
            f.write(json.dumps({"qid": "AbCd12-1", "base_id": "AbCd12-1", "log_id": "4d6826-1", "status": "done"}) + "\n")
            f.write("{깨진 줄\n")
        st = sv.QueryStore(file=qhistory.RecordFile(self.rec_path))
        self.assertEqual(list(st.data), [QID])
        rec = st.get(QID)
        self.assertTrue(rec["restored"])
        self.assertEqual(rec["status"], "done")
        self.assertEqual(rec["question"], SECRET)
        self.assertTrue(rec["log"])
        repo = self.e.tmp / "repo"
        (repo / "data" / "ask").mkdir(parents=True)
        (repo / "data" / "ask" / "queries.jsonl").write_text(self.rec_path.read_text(encoding="utf-8"), encoding="utf-8")
        rep = report.offline_report("k7r4xq-001", repo)
        self.assertEqual(rep["id"], QID)
        self.assertTrue(rep["restored"])
        self.assertEqual(rep["question"]["text"], SECRET)
        self.assertIsNone(report.offline_report("AbCd12-1", repo))


class RestoredQuestionTest(unittest.TestCase):
    """질문 원문 방침(사용자 결정: 이 PC 로컬 `data/` 에만 저장, 게임 데이터 질의는 동의한 것으로 간주):
    queries.jsonl 에 `question` 을 남겨 재시작 뒤에도 복원한다. 로그·progress_log·costs·콘솔 출력에는 넣지 않는다.
    질문 필드가 없는 기록은 원문 없음으로 둔다(스레드 턴에서 보충하지 않는다)."""

    def setUp(self):
        import wask.memory as memory
        self.e = Env()
        self.rec_path = self.e.tmp / "queries.jsonl"
        self.e.svc.store = sv.QueryStore(file=qhistory.RecordFile(self.rec_path))
        self.e.svc.threads = memory.ThreadStore(self.e.tmp / "threads")

    def tearDown(self):
        self.e.close()

    def ask(self, n=1, text=SECRET, **kw):
        self.e.frame("Q", sid=SID, **{**Q, "qid": f"K7R4XQ-{n:03d}", "slot": "7", "zone": "엘윈 숲", "intent": "ask",
                                     "text": text, "tid": "K7R4XQ", **kw})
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
        live = self.e.svc.get_query("K7R4XQ-001")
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
        """소스 배선 단언: service.main 이 질의 기록기를 경로 계층의 queries 로 만들고(개발 배치의 그 값은 repo 의 data/ask/queries.jsonl),
        .gitignore 가 data/ 를 제외한다. (기록기가 받은 경로에만 쓰는 것은 이 클래스의 다른 시험이 임시 디렉터리에서 확인한다.)"""
        root = Path(__file__).resolve().parents[2]
        src = (Path(__file__).resolve().parent / "wask" / "service.py").read_text(encoding="utf-8")
        self.assertIn('qhistory.RecordFile(paths.queries)', src)
        import wask.wask_paths as wask_paths
        self.assertEqual(wask_paths.Paths.dev().queries, root / "data" / "ask" / "queries.jsonl")
        self.assertIn("data/", [x.strip() for x in (root / ".gitignore").read_text(encoding="utf-8").splitlines()])

    def test_restart_restores_question_without_thread(self):
        self.ask()
        self.e.svc.threads = None   # 스레드 없이도 파일만으로 복원
        self.restart()
        d = self.e.svc.get_query("K7R4XQ-001")
        self.assertTrue(d["restored"])
        self.assertEqual(d["question"], SECRET)
        self.assertNotIn("question_src", d)
        r, b = self.e.get("/api/query/K7R4XQ-001")
        self.assertEqual(json.loads(b)["question"], SECRET)

    def test_record_without_question_stays_empty(self):
        # 질문 필드가 없는 기록은 원문 없음(스레드 턴의 같은 질의 ID 로 보충하지 않는다)
        self.ask()
        self.assertEqual([t["qid"] for t in self.e.svc.threads.load("K7R4XQ")["turns"]], ["K7R4XQ-001"])   # 턴도 같은 질의 ID
        self.strip_question_from_file()
        self.restart()
        d = self.e.svc.get_query("K7R4XQ-001")
        self.assertTrue(d["restored"])
        self.assertIsNone(d["question"])
        self.assertNotIn("question_src", d)

    def test_restored_preset_has_no_question(self):
        self.e.frame("Q", sid=SID, **{**Q, "qid": "K7R4XQ-002", "slot": "7", "zone": "엘윈 숲", "tid": "K7R4XQ"})
        self.e.settle()
        self.assertNotIn('"question"', self.rec_path.read_text(encoding="utf-8"))   # 빈 질문은 쓰지 않는다
        self.restart()
        d = self.e.svc.get_query("K7R4XQ-002")
        self.assertFalse(d["has_text"])
        self.assertIsNone(d["question"])   # 버튼 질문은 화면이 의도 이름으로 보인다(스레드의 의도 이름을 원문처럼 쓰지 않음)

    def test_question_capped_and_flattened(self):
        """레코드와 파일의 question: 200자 상한, 줄바꿈·제어문자는 공백."""
        import wask.claude_runner as claude_runner
        self.ask(text="줄1\n줄2 " + "가" * 400)
        q = self.e.svc.get_query("K7R4XQ-001")["question"]
        self.assertLessEqual(len(q), claude_runner.MAX_TEXT_CHARS)
        self.assertNotIn("\n", q)
        row = json.loads(self.rec_path.read_text(encoding="utf-8").splitlines()[-1])
        self.assertEqual(row["question"], q)
        self.assertEqual(qhistory.QUESTION_MAX, claude_runner.MAX_TEXT_CHARS)
        # 저장 단계 방어: 검증을 거치지 않은 값이 와도 정리·상한
        v = qhistory.persist_view({"qid": "K7R4XQ-001", "question": "a\nb\x00c\t" + "x" * 500})
        self.assertEqual(len(v["question"]), qhistory.QUESTION_MAX)
        self.assertTrue(v["question"].startswith("a b c x"))
        self.assertNotIn("question", qhistory.persist_view({"qid": "K7R4XQ-001", "question": " \n "}))
        # 짝 없는 서로게이트는 '?' 로 바뀌어 기록 쓰기가 UnicodeEncodeError 로 건너뛰어지지 않는다
        self.assertEqual(qhistory.persist_view({"qid": "K7R4XQ-001", "question": "x\ud800y"})["question"], "x?y")
        with tempfile.TemporaryDirectory() as d:
            rf = qhistory.RecordFile(Path(d) / "q.jsonl")
            rf.append({"qid": "K7R4XQ-001", "question": "x\ud800y", "t_recv": 1})
            self.assertEqual(rf.load()[0]["question"], "x?y")
            # 다른 필드(zone, headline, lines)도 같은 치환으로 기록이 남는다(UnicodeEncodeError 가 호출부로 새지 않음)
            rf.append({"qid": "K7R4XQ-002", "zone": "z\ud800", "headline": "h\udfffx", "lines": ["l\ud800"], "t_recv": 2})
            got = {r["qid"]: r for r in rf.load()}["K7R4XQ-002"]
            self.assertEqual((got["zone"], got["headline"], got["lines"]), ("z?", "h?x", ["l?"]))
            rf.maxn = 2
            for i in range(3, 12):   # 압축(_compact)으로 다시 쓰는 경로
                rf.append({"qid": f"K7R4XQ-{i:03d}", "zone": "z\ud800", "t_recv": i})
            self.assertEqual(rf.load()[-1]["zone"], "z?")
        # 한 줄 상한을 넘겨 핵심 필드만 남길 때도 질문은 남는다
        big = {"qid": "K7R4XQ-001", "question": "질문", "calls": [{"name": "x" * 40, "t0": i} for i in range(5000)]}
        self.assertEqual(json.loads(qhistory._fit(qhistory.persist_view(big), limit=200))["question"], "질문")


class RecordFileTest(unittest.TestCase):
    def test_cap_and_compaction(self):
        with tempfile.TemporaryDirectory() as d:
            rf = qhistory.RecordFile(Path(d) / "q.jsonl", maxn=5)
            for i in range(23):
                rf.append({"qid": f"K7R4XQ-{i + 1:03d}", "t_recv": i, "question": SECRET, "context": X, "rpc": [{"a": 1}]})
            lines = (Path(d) / "q.jsonl").read_text(encoding="utf-8").splitlines()
            self.assertLessEqual(len(lines), 10)
            got = rf.load()
            self.assertEqual([r["qid"] for r in got], [f"K7R4XQ-{i + 1:03d}" for i in range(18, 23)])
            self.assertIn(SECRET, "".join(lines))       # 질문 원문은 남는다(로컬 저장 방침)
            self.assertNotIn(X, "".join(lines))          # 맥락 문장(좌표)은 남기지 않는다
            self.assertEqual(got[-1]["rpc_n"], 1)

    def test_answers_whitelisted(self):
        v = qhistory.persist_view({"qid": QID, "answers": [{"n": 1, "lines": ["a"], "noted": "상태메모", "refs": [1]}]})
        self.assertEqual(v["answers"], [{"n": 1, "lines": ["a"]}])

    def test_record_byte_cap(self):
        big = {"qid": QID, "calls": [{"name": "x" * 40, "t0": i} for i in range(5000)], "lines": ["가" * 300] * 16}
        line = qhistory._fit(qhistory.persist_view(big))
        self.assertLessEqual(len(line.encode("utf-8")), qhistory.REC_MAX_BYTES)
        self.assertTrue(json.loads(line)["trimmed"])

    def test_log_ring_since(self):
        ring = qhistory.LogRing()
        ring.add(1.0, "info", "GIVEUP 수신 K7R4XQ-001")
        ring.add(5.0, "info", "질의 수신 K7R4XQ-001")
        self.assertEqual([x["msg"] for x in ring.find((QID,), since=5.0)], ["질의 수신 K7R4XQ-001"])
        self.assertEqual(len(ring.find((QID,))), 2)

    def test_log_ring_word_boundary(self):
        ring = qhistory.LogRing()
        ring.add(1.0, "info", "완료 K7R4XQ-001 100ms")
        ring.add(2.0, "info", "완료 K7R4XQ-0012 100ms")
        ring.add(3.0, "info", "완료 K7R4XQA-001 100ms")
        self.assertEqual([x["msg"] for x in ring.find((QID,))], ["완료 K7R4XQ-001 100ms"])

    def test_shape(self):
        ok = ("K7R4XQ-001", "K7R4XQ-999", "K7R4XQ-1000", "K7R4XQA-001", "K7R4XQ-123456789")
        bad = ("K7R4XQ-01", "k7r4xq-001", "K7R4XQAB-001", "K7R4X-001", "K7R4XQ-001b", "AbCd12-1", "K7R4XQ-")
        self.assertTrue(all(qhistory.MSG_ID_RE.match(x) for x in ok))
        self.assertFalse(any(qhistory.MSG_ID_RE.match(x) for x in bad))
        self.assertTrue(qhistory.valid_id(" k7r4xq-001 "))
        self.assertFalse(qhistory.valid_id("AbCd12-1"))
        self.assertIs(sv._QID_RE, qhistory.MSG_ID_RE)   # 서비스 전체가 정규식 하나를 쓴다

    def test_no_other_id_systems(self):
        # 질의 ID 외의 ID 계통(로그 ID, 접미사 붙은 표시 ID, 별도 표시 필드, sid 기반 번호)이 코드에 남아 있지 않다
        for name in ("wask/service.py", "wask/qhistory.py", "wask/report.py", "dashboard/app.js", "wask/dashboard_server.py"):
            src = (HERE / name).read_text(encoding="utf-8")
            for word in ("log_id", "base_id", "_display_id", "anon_qid", "qref", "also_matched", "sid 앞 6자"):
                self.assertNotIn(word, src, f"{name}: {word}")


class DashboardMsgIdJsTest(unittest.TestCase):
    """app.js 의 qid-pure 구간(질의 ID 나누기)을 node 로 돌린다. node 가 없으면 건너뛴다."""

    def run_js(self, script):
        node = shutil.which("node")
        if not node:
            raise unittest.SkipTest("node 없음")
        js = (HERE / "dashboard" / "app.js").read_text(encoding="utf-8")
        pure = js[js.index("// <qid-pure>"):js.index("// </qid-pure>")]
        out = subprocess.run([node, "-e", pure + script], capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)

    def test_parts(self):
        r = self.run_js("""console.log(JSON.stringify(['K7R4XQ-001', 'K7R4XQA-1000', 'AbCd12-3', '', 'K7R4XQ-001b',
  'k7r4xq-001', 'K7R4XQAB-001'].map(qidParts)));""")
        self.assertEqual(r[0], {"code": "K7R4XQ", "seq": "-001"})
        self.assertEqual(r[1], {"code": "K7R4XQA", "seq": "-1000"})
        self.assertEqual(r[2:], [None] * 5)

    def test_new_run_resets(self):
        r = self.run_js("""console.log(JSON.stringify([isNewRun({t_recv: 1}, {t_recv: 2}), isNewRun({t_recv: 1}, {t_recv: 1}),
  isNewRun(undefined, {t_recv: 1}), isNewRun({}, {t_recv: 1})]));""")
        self.assertEqual(r, [True, False, False, False])
        # 동작: 같은 qid 의 답·진행·상세·상세 실패·실시간 단계·로그 중복 키를 비우고 다른 qid 는 그대로
        r = self.run_js("""
const Q = 'K7R4XQ-001', O = 'M3NPAD-001';
const maps = ['answers', 'prog', 'details', 'detailFail', 'live'].map(() => new Map([[Q, 1], [O, 2]]));
const parts = new Set([`${Q}#1`, `${Q}#2`, `${O}#1`]), steps = new Set([`${Q}@1`, `${Q}~wowdb`, `${O}@1`, 'K7R4XQ-0010#1']);
clearQidState(Q, maps, [parts, steps]);
console.log(JSON.stringify({ maps: maps.map((m) => [...m.keys()]), parts: [...parts], steps: [...steps].sort() }));""")
        self.assertEqual(r["maps"], [["M3NPAD-001"]] * 5)
        self.assertEqual(r["parts"], ["M3NPAD-001#1"])
        self.assertEqual(r["steps"], ["K7R4XQ-0010#1", "M3NPAD-001@1"])   # 접두가 같은 다른 ID(-0010)는 남는다
        js = (HERE / "dashboard" / "app.js").read_text(encoding="utf-8")
        body = js[js.index("function resetQid("):js.index("function onQuery(")]
        self.assertIn("clearQidState(qid, [ANSWERS, PROG, S.details, S.detailFail, S.live], [loggedParts, loggedSteps]);", body)
        self.assertIn("if (isNewRun(prev, q)) { resetQid(q.qid);", js)

    def test_url_qid_adopts_server_id(self):
        # 주소 ?qid= 는 적힌 그대로 서버에 묻고(서버가 대문자로 맞춘다) 돌려받은 질의 ID 로 선택을 맞춘다
        js = (HERE / "dashboard" / "app.js").read_text(encoding="utf-8")
        self.assertIn("selected: params.get('qid') || null,", js)
        self.assertIn("S.selected = body.qid;", js)
        self.assertIsNotNone(re.search(r"const MSG_ID_RE = /\^\(\[A-Z0-9\]\{6,7\}\)", js))


if __name__ == "__main__":
    unittest.main()
