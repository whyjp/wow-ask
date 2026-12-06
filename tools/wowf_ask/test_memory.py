"""계약 26: L1 스레드 메모리(memory.py), 보관 정리(retention.py), 서비스 연결(tid/tn/nomem, THREAD, RESET tid),
대시보드 API, 개인정보(질문·답 본문이 로그·costs·슬롯에 새지 않음)."""
import json
import os
import re
import sys
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wask.memory as memory  # noqa: E402
import wask.retention as retention  # noqa: E402
import wask.rpc_bridge as rpc_bridge  # noqa: E402
import wask.service as sv  # noqa: E402
from test_service import BASE_Q, SID, QC, Env, read_slot  # noqa: E402

ASK = {**BASE_Q, "intent": "ask"}
TID = "K7R4XQ"   # 대화 식별자 = 스레드 코드(계약 28절)
PID = "0f3a9c21"
SECRET_Q = "비밀질문 디딤돌 어디서 받아"
SECRET_A = "비밀답변 아우버다인 여관"


class Clock:
    def __init__(self, t=1_800_000_000.0):
        self.t = t

    def __call__(self):
        return self.t


def tmpdir():
    return Path(tempfile.mkdtemp(prefix="wowf_mem_test_"))


class ThreadStoreTest(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.st = memory.ThreadStore(tmpdir() / "threads", clock=self.clock)

    def test_constants_follow_runner(self):
        import wask.claude_runner as cr
        self.assertEqual(memory.TURNS_MAX, getattr(cr, "THREAD_TURNS", 4))
        self.assertEqual(memory.TURNS_MAX, 4)
        if hasattr(cr, "THREAD_BLOCK_MAX_CHARS"):
            self.assertEqual(memory.prompt_max_chars(), cr.THREAD_BLOCK_MAX_CHARS)
        self.assertEqual(memory.THREADS_MAX, 15)                  # 계약 24.2: 최근 사용한 스레드 15개(LRU)
        self.assertIs(retention.THREAD_MAX, memory.THREADS_MAX)   # 서비스 쪽 정의는 memory.py 한 곳

    def test_thread_max_matches_addon(self):
        """드리프트 방지: 애드온 Chat.lua 의 A.THREAD_MAX 와 서비스 memory.THREADS_MAX 가 같다."""
        lua = Path(__file__).resolve().parents[2] / "dev" / "WowfAsk" / "Chat" / "Chat.lua"
        src = lua.read_text(encoding="utf-8")
        found = re.findall(r"^A\.THREAD_MAX\s*=\s*(\d+)", src, re.M)
        self.assertEqual(len(found), 1, "Chat.lua 에 A.THREAD_MAX 정의가 하나여야 한다")
        self.assertEqual(int(found[0]), memory.THREADS_MAX)
        turns = re.findall(r"^A\.THREAD_TURNS_SHOWN\s*=\s*(\d+)", src, re.M)
        self.assertEqual(turns, ["10"])                            # 스레드 안 화면 표시 턴 수는 10 그대로(스레드 수와 별개)

    def test_tid_rules(self):
        self.assertEqual(memory.norm_tid(None), "default")
        self.assertEqual(memory.norm_tid(""), "default")
        self.assertEqual(memory.norm_tid("k7r4xq"), "K7R4XQ")     # 대문자로 맞춘다
        self.assertEqual(memory.norm_tid("K7R4XQA"), "K7R4XQA")   # 7자 코드
        self.assertIsNone(memory.norm_tid("ab12cd34"))            # 8자리 16진은 스레드 코드가 아니다
        self.assertIsNone(memory.norm_tid("../x"))
        self.assertIsNone(memory.norm_tid("K7R4X"))
        self.assertEqual(memory.norm_tid("DEFAULT"), "default")
        # valid_tid 는 norm_tid 가 돌려주는 값만: 끝 개행, 대문자 DEFAULT 는 받지 않는다
        self.assertEqual([memory.valid_tid(x) for x in ("K7R4XQ", "default", "DEFAULT", "K7R4XQ\n", "default\n", "k7r4xq")],
                         [True, True, False, False, False, False])
        self.assertFalse(self.st.ensure("../../etc"))

    def test_turns_digest_entities_caps(self):
        for i in range(1, 14):
            self.st.record(TID, q=f"질문{i} " + "가" * 300, a="답" * 500, conf="mid", qid=f"x-{i}", pid=PID, tn=i,
                           ents=[{"k": "q", "id": 1000 + i, "n": f"퀘{i}"}, {"k": "i", "id": 2000 + i, "n": "템"}])
        th = self.st.load(TID)
        self.assertEqual(len(th["turns"]), 4)                     # 최근 4턴
        self.assertEqual(th["turns"][0]["tn"], 10)
        self.assertEqual(len(th["digest"]), 9)                    # 밀려난 1~9턴은 요지 줄
        self.assertLessEqual(len(th["digest"][0]["q"]), 60)
        self.assertLessEqual(len(th["turns"][-1]["q"]), 200)
        self.assertLessEqual(len(th["turns"][-1]["a"]), 400)
        self.assertEqual(len(th["entities"]), 24)
        self.assertNotIn("q:1001", th["entities"])           # 오래된 것부터 빠짐
        self.assertEqual(th["turns"][-1]["pid4"], PID[:4])
        self.assertEqual(th["pids"], [PID])
        for i in range(10):
            self.st.record(TID, q=f"질문d{i}", a="", ok=False, err="deep_timeout", tn=20 + i)
        self.assertEqual(len(self.st.load(TID)["digest"]), 9)
        self.assertEqual(len(self.st.load(TID)["unresolved"]), 5)
        for i in range(3):
            self.st.record(TID, q=f"추가{i}", a="a", conf="mid")
        self.assertEqual(len(self.st.load(TID)["digest"]), 10)    # 요지 ≤10줄

    def test_unresolved_then_answered(self):
        self.st.record(TID, q="그 열쇠는 어디서 얻어?", ok=False, err="deep_timeout")
        th = self.st.load(TID)
        self.assertEqual(th["turns"], [])
        self.assertEqual(th["unresolved"][0]["err"], "deep_timeout")
        self.st.record(TID, q="그 열쇠는 어디서 얻어", a="상자에서", conf="mid")
        th = self.st.load(TID)
        self.assertEqual(th["unresolved"], [])
        self.assertEqual(len(th["turns"]), 1)

    def test_assemble_other_char_and_runner_blocks(self):
        self.st.record(TID, q="아우버다인 어디", a="어둠의 해안", conf="high", pid=PID)
        self.st.record(TID, q="거기 뭐 팔아", a="잘 모름", conf="low", pid="ffff0000")
        self.st.record(TID, q="열쇠", ok=False, err="deep_fail")
        th = self.st.assemble(TID, PID)
        self.assertNotIn("other", th["turns"][0])
        self.assertEqual(th["turns"][1]["other"], 1)
        self.assertEqual(th["turns"][1]["flag"], "uncertain")
        self.assertEqual(th["unresolved"], [{"q": "열쇠", "why": "deep_fail"}])
        import wask.claude_runner as claude_runner
        if hasattr(claude_runner, "validate_thread"):
            v = claude_runner.validate_thread(th)
            self.assertEqual(len(v["turns"]), 2)
            pv = memory.prompt_preview(self.st, TID, PID)
            self.assertIn("아우버다인 어디", pv["text"])
            self.assertIn("(다른 캐릭터)", pv["text"])
            self.assertEqual(pv["max_chars"], memory.prompt_max_chars())
            self.assertGreater(pv["max_chars"], 0)
            self.assertEqual(pv["chars"], len(pv["text"]))

    def test_isolation_clear_delete_rename(self):
        self.st.record(TID, q="A 스레드 질문", a="답", conf="mid")
        self.st.record("M3NPAD", q="B 스레드 질문", a="답", conf="mid")
        self.assertNotIn("B 스레드", json.dumps(self.st.assemble(TID), ensure_ascii=False))
        self.assertTrue(self.st.rename(TID, "새 제목" + "x" * 40))
        self.assertLessEqual(len(self.st.load(TID)["title"]), 24)
        self.assertEqual(self.st.clear(TID), 1)
        self.assertTrue(self.st.exists(TID))                      # 파일은 빈 채로 남는다
        self.assertIsNone(self.st.assemble(TID))
        self.assertTrue(self.st.delete(TID))
        self.assertFalse(self.st.exists(TID))
        self.assertTrue(self.st.exists("M3NPAD"))

    def test_forget_pid_and_listing_detail(self):
        self.st.record(TID, q="q1", a="a1", conf="mid", pid=PID, qid="h-1")
        self.st.record("M3NPAD", q="q2", a="a2", conf="mid", pid="99998888")
        ls = self.st.listing(30)
        self.assertEqual({x["tid"] for x in ls}, {TID, "M3NPAD"})
        self.assertEqual(set(ls[0]), {"tid", "title", "turns", "updated", "lru_rank", "expires_in_days"})
        self.assertEqual([x["lru_rank"] for x in ls], [1, 2])
        self.assertEqual(ls[0]["expires_in_days"], 30)
        d = self.st.detail(TID)
        self.assertEqual(set(d), {"tid", "title", "created", "updated", "turns", "entities", "digest", "unresolved"})
        self.assertEqual(set(d["turns"][0]), {"q", "a", "conf", "qid", "pid4", "t"})
        self.assertEqual(self.st.forget_pid(PID), 1)
        self.assertEqual(self.st.tids(), ["M3NPAD"])
        self.assertEqual(self.st.forget_all(), 1)

    def test_ram_mode_no_files(self):
        root = tmpdir() / "threads"
        st = memory.ThreadStore(root, mode="ram")
        st.record(TID, q="q", a="a", conf="mid")
        self.assertTrue(st.exists(TID))
        self.assertFalse(root.exists())

    def test_corrupt_file_is_ignored(self):
        self.st.root.mkdir(parents=True, exist_ok=True)
        (self.st.root / f"{TID}.json").write_text("{broken", encoding="utf-8")
        self.assertIsNone(self.st.assemble(TID))
        self.st.record(TID, q="q", a="a", conf="mid")
        self.assertEqual(len(self.st.load(TID)["turns"]), 1)

    def test_entities_from_result(self):
        res = {"refs": [{"k": "q", "id": 79192, "n": "Stepping Stones", "ko": "디딤돌"},
                        {"k": "m", "n": "엘윈 숲", "map": 1429, "x": 55.3, "y": 16.2}, {"k": "s", "id": "x"}]}
        ents = memory.entities_from_result(res)
        self.assertEqual([(e["k"], e.get("id")) for e in ents], [("q", 79192), ("m", None)])
        self.assertEqual(ents[0]["n"], "디딤돌")


class RetentionTest(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.root = tmpdir()
        self.st = memory.ThreadStore(self.root / "threads", clock=self.clock)

    def test_threads_age_count_size(self):
        self.st.record("T00001", q="old", a="a", conf="mid")
        self.clock.t += 31 * 86400
        cap = retention.THREAD_MAX
        self.assertEqual(cap, 15)
        for i in range(2, cap + 5):                               # 최근 스레드 cap + 3 개(T00002 ~ T00019)
            self.clock.t += 1
            self.st.record(f"T{i:05d}", q=f"q{i}", a="a", conf="mid")
        self.clock.t += 1
        self.st.touch("T00002")                                 # 사용하면 LRU 순위가 올라간다
        r = retention.Retention(threads=self.st, clock=self.clock)
        r.busy = lambda: {"T00003"}                             # 진행 중 질의의 스레드는 지우지 않는다
        got = r.run("threads")
        self.assertEqual(got["threads"], 1 + 3)                  # 30일 지난 1개 + 15개 상한 초과 3개
        self.assertEqual(len(self.st.tids()), cap)
        self.assertIn("T00002", self.st.tids())
        self.assertIn("T00003", self.st.tids())
        for gone in ("T00004", "T00005", "T00006"):         # 가장 오래 사용하지 않은 것부터(2 는 사용, 3 은 진행 중)
            self.assertNotIn(gone, self.st.tids())
        self.assertIn("T00007", self.st.tids())
        self.assertEqual(r.state()["deleted"]["threads"], 4)
        r2 = retention.Retention(threads=self.st, clock=self.clock, thread_bytes=1)
        r2.run("threads")
        self.assertLessEqual(len(self.st.tids()), 1)
        st = r.state()
        self.assertEqual(set(st), {"last_run", "enabled", "size_bytes", "deleted", "days"})
        self.assertEqual(set(st["deleted"]), {"threads", "cache", "rpc", "profiles", "history"})

    def test_other_named_thread_files(self):
        """이름이 스레드 코드 모양이 아닌 스레드 파일(msgIdV 로 버린 대화의 8자리 16진 tid 등, 계약 28.3):
        목록에는 나오지 않지만 보관 정리가 같은 일수(30일)를 파일 수정 시각으로 지우고, --forget <pid>·all 도 지운다."""
        self.st.record("K7R4XQ", q="새", a="a", conf="mid")
        root = self.root / "threads"
        old, new, mine = root / "a1b2c3d4.json", root / "0f0f0f0f.json", root / "deadbeef.json"
        for p in (old, new):
            p.write_text(json.dumps({"tid": p.stem, "turns": [{"q": "옛 질문", "pid4": "ffff"}]}), encoding="utf-8")
        mine.write_text(json.dumps({"tid": "deadbeef", "pids": [PID], "turns": [{"q": "옛 질문"}]}), encoding="utf-8")
        os.utime(old, (self.clock.t - 31 * 86400, self.clock.t - 31 * 86400))
        os.utime(new, (self.clock.t - 29 * 86400, self.clock.t - 29 * 86400))
        os.utime(mine, (self.clock.t, self.clock.t))
        self.assertEqual(self.st.tids(), ["K7R4XQ"])
        self.assertEqual(retention.THREAD_DAYS, 30)                   # 대시보드의 '삭제까지 N일' 과 같은 일수
        r = retention.Retention(threads=self.st, clock=self.clock)
        self.assertEqual(r.run("threads")["threads"], 1)
        self.assertFalse(old.exists())
        self.assertTrue(new.exists() and mine.exists())
        self.assertEqual(self.st.forget_pid(PID), 1)                  # 파일 안 pids 로 판정
        self.assertFalse(mine.exists())
        self.assertEqual(self.st.forget_all(), 2)                     # 코드 tid 하나 + 남은 다른 이름 파일 하나
        self.assertEqual(sorted(p.name for p in root.glob("*.json")), [])

    def test_disabled(self):
        self.st.record("T00001", q="old", a="a", conf="mid")
        self.clock.t += 400 * 86400
        r = retention.Retention(threads=self.st, clock=self.clock, enabled=False)
        self.assertEqual(r.run(), {})
        self.assertFalse(r.due())
        self.assertEqual(self.st.tids(), ["T00001"])

    def test_cache_rpc_profiles_history(self):
        now = time.time()
        cache = sv.Cache(self.root / "cache.json")
        cache.put("ask|a", {"lines": ["x"], "conf": "mid"}, 1, now=now - 2 * 86400)
        cache.put("hunt|b", {"lines": ["x"], "conf": "mid"}, 1, now=now - 60)
        rc = rpc_bridge.RpcCache(self.root / "rpc_cache.json", clock=lambda: now)
        rc.data = {"p|api:a:1": {"t": now - 600, "ttl": 300, "data": 1}, "p|api:b:1": {"t": now, "ttl": 300, "data": 1}}
        prof = self.root / "profiles"
        prof.mkdir()
        old = prof / f"{PID}.json"
        old.write_text("{}", encoding="utf-8")
        (prof / f"{PID}.wants.json").write_text("{}", encoding="utf-8")
        os.utime(old, (now - 200 * 86400, now - 200 * 86400))
        os.utime(prof / f"{PID}.wants.json", (now - 200 * 86400, now - 200 * 86400))
        (prof / "11112222.json").write_text("{}", encoding="utf-8")
        hist = self.root / "history.jsonl"
        hist.write_text(json.dumps({"t": now - 40 * 86400}) + "\n" + json.dumps({"t": now}) + "\n", encoding="utf-8")
        r = retention.Retention(threads=None, cache=cache, rpc_cache=rc, profiles_dir=prof, history_path=hist,
                                clock=lambda: now)
        got = r.run()
        self.assertEqual(got, {"threads": 0, "cache": 1, "rpc": 1, "profiles": 1, "history": 1})
        self.assertEqual(sorted(p.name for p in prof.iterdir()), ["11112222.json"])
        self.assertEqual(len(hist.read_text(encoding="utf-8").splitlines()), 1)
        self.assertEqual(list(cache.data), ["hunt|b"])
        self.assertEqual(list(rc.data), ["p|api:b:1"])
        self.assertGreater(r.state()["size_bytes"], 0)


class ServiceMemoryTest(unittest.TestCase):
    def setUp(self):
        self.e = Env()
        self.addCleanup(self.e.close)
        self.root = tmpdir()
        self.st = memory.ThreadStore(self.root / "threads")
        self.e.svc.threads = self.st
        self.e.svc.retention = retention.Retention(threads=self.st)
        self.n = 0

    def q(self, text, slot, **extra):
        self.n += 1
        self.e.frame("Q", **ASK, text=text, qid=f"{QC}-{self.n:03d}", slot=str(slot), pid=PID, **extra)
        self.e.settle()
        return self.e.qs[-1] if self.e.qs else None

    def test_tid_flow_and_isolation(self):
        q1 = self.q("첫 질문", 1, tid=TID, tn="1")
        self.assertNotIn("thread", q1)                               # 첫 턴은 맥락 없음
        self.assertTrue(self.st.exists(TID))
        self.assertEqual(len(self.st.load(TID)["turns"]), 1)
        self.assertEqual(self.st.load(TID)["title"], "첫 질문")
        q2 = self.q("두번째 질문", 60, tid=TID, tn="2")
        self.assertEqual(q2["thread"]["turns"][0]["q"], "첫 질문")
        self.assertNotIn("history", q2)
        q3 = self.q("다른 스레드", 120, tid="M3NPAD", tn="1")       # 처음 보는 tid → 생성, 다른 스레드 내용 없음
        self.assertNotIn("thread", q3)
        self.assertTrue(self.st.exists("M3NPAD"))
        q4 = self.q("tid 없음", 180)                                  # 구버전: default
        self.assertNotIn("thread", q4)
        self.assertTrue(self.st.exists("default"))
        self.assertEqual(self.e.cache.data.get(sv.claude_runner.cache_key(q2)), None)   # 맥락 의존 → 캐시 안 함

    def test_nomem(self):
        self.q("기억 질문", 1, tid=TID)
        q2 = self.q("기억 안 함", 60, tid=TID, nomem="1")
        self.assertNotIn("thread", q2)
        self.assertNotIn("history", q2)
        self.assertEqual(len(self.st.load(TID)["turns"]), 1)          # 저장도 안 함
        self.assertEqual(self.e.svc.state()["memory"]["nomem"], 1)

    def test_thread_frames_and_reset(self):
        self.e.frame("THREAD", op="new", tid="P4QR7T")
        self.e.frame("THREAD", op="ren", tid="P4QR7T", title="사냥 계획")
        self.e.frame("THREAD", op="bad", tid="P4QR7T")
        self.e.frame("THREAD", op="new", tid="../x")
        self.e.svc.poll_once()
        self.assertEqual(self.st.load("P4QR7T")["title"], "사냥 계획")
        self.q("질문", 1, tid=TID)
        self.e.frame("RESET", tid=TID)
        self.e.svc.poll_once()
        self.assertTrue(self.st.exists(TID))
        self.assertEqual(self.st.load(TID)["turns"], [])
        self.q("디폴트", 60)
        self.e.frame("RESET")                                         # tid 없음 → default 비움
        self.e.svc.poll_once()
        self.assertEqual(self.st.load("default")["turns"], [])
        self.e.frame("THREAD", op="del", tid="P4QR7T")
        self.e.svc.poll_once()
        self.assertFalse(self.st.exists("P4QR7T"))
        self.assertFalse(any("사냥 계획" in x for x in self.e.out))  # 제목 내용은 로그에 없음

    def test_hello_keeps_memory_and_giveup_skips(self):
        self.q("질문", 1, tid=TID)
        self.e.frame("HELLO", build="1", slots_loaded="1")
        self.e.svc.poll_once()
        self.assertEqual(len(self.st.load(TID)["turns"]), 1)

    def test_error_goes_to_unresolved(self):
        self.e.svc.ask_fn = lambda q, **_kw: {"ok": False, "error": "timeout"}
        self.n += 1
        self.e.frame("Q", **ASK, text="실패 질문", qid=f"{QC}-{self.n:03d}", slot="1", tid=TID)
        self.e.settle()
        th = self.st.load(TID)
        self.assertEqual(th["turns"], [])
        self.assertEqual(th["unresolved"][0]["q"], "실패 질문")

    def test_noted_slot_field(self):
        self.e.svc.ask_fn = lambda q, **_kw: {"ok": True, "lines": ["답"], "conf": "mid", "noted": "대장기술 목표"}
        self.q("질문", 1, tid=TID)
        self.assertIn('noted = "대장기술 목표"', read_slot(self.e.store.root, 1))

    def test_memory_off_keeps_session_history(self):
        self.e.svc.threads = None
        self.q("첫", 1)
        q2 = self.q("둘", 60)
        self.assertEqual(q2["history"][0]["q"], "첫")
        self.assertNotIn("thread", q2)

    def test_privacy_logs_costs_slots(self):
        self.e.svc.ask_fn = lambda q, **_kw: {"ok": True, "lines": [SECRET_A], "conf": "mid"}
        self.q(SECRET_Q, 1, tid=TID)
        self.e.svc.ask_fn = lambda q, **_kw: {"ok": True, "lines": ["다음 답"], "conf": "mid"}
        self.q("후속", 60, tid=TID)
        logs = "\n".join(self.e.out)
        costs = self.e.costs_path.read_text(encoding="utf-8")
        slots = "".join(read_slot(self.e.store.root, n) for n in (1, 60))
        for s in (SECRET_Q, SECRET_A):
            self.assertNotIn(s, logs)
            self.assertNotIn(s, costs)
        self.assertNotIn(SECRET_Q, slots)                             # 질문 원문은 슬롯에 없음
        self.assertNotIn(SECRET_A, read_slot(self.e.store.root, 60))  # 이전 답이 다음 슬롯에 새지 않음
        self.assertIn(SECRET_Q, (self.root / "threads" / f"{TID}.json").read_text(encoding="utf-8"))  # 로컬 L1 만

    def test_service_has_no_upload_code(self):
        for mod in (memory, retention):
            src = Path(mod.__file__).read_text(encoding="utf-8")
            for bad in ("urllib", "requests", "http.client", "socket"):
                self.assertNotIn(bad, src)

    def test_state_and_dashboard_api(self):
        self.q("질문", 1, tid=TID)
        st = self.e.svc.state()
        self.assertEqual(set(st["retention"]) >= {"last_run", "enabled", "size_bytes", "deleted"}, True)
        self.assertTrue(st["memory"]["enabled"])
        import wask.dashboard_server as dashboard_server
        srv = dashboard_server.start(self.e.svc, 0)
        self.addCleanup(dashboard_server.stop, srv)
        port = srv.server_address[1]

        def get(path):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=3) as r:
                    return r.status, json.loads(r.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                return e.code, None
        code, ls = get("/api/threads")
        self.assertEqual((code, ls[0]["tid"], ls[0]["turns"]), (200, TID, 1))
        code, d = get(f"/api/thread/{TID}")
        self.assertEqual((code, d["turns"][0]["q"]), (200, "질문"))
        code, pv = get(f"/api/thread/{TID}/prompt-preview")
        self.assertEqual((code, pv["max_chars"]), (200, memory.prompt_max_chars()))
        self.assertEqual(get("/api/thread/..%2Fx")[0], 400)
        self.assertEqual(get("/api/thread/W9X8Y7")[0], 404)
        self.assertEqual(get(f"/api/thread/{TID}/x")[0], 404)
        code, st = get("/api/state")
        self.assertIn("retention", st)


class OnLinesTest(unittest.TestCase):
    """러너 on_lines: 최종 ok 를 먼저 쓰고, 최종 lines 가 같으면 다시 쓰지 않으며, 다르면 다시 쓴다."""

    def setUp(self):
        self.e = Env()
        self.addCleanup(self.e.close)
        self.e.svc._pass_events = True
        self.seen = {}

    def run_q(self, final_lines, fail=False, early=("먼저 나온 답",)):
        seen = self.seen

        def ask_fn(q, on_event=None, on_lines=None, **_kw):
            on_event({"type": "tool_use", "id": "t1", "name": "mcp__wowlocal__local_place", "input": "x"})
            on_event({"type": "tool_result", "id": "t1", "name": "mcp__wowlocal__local_place", "ok": True,
                      "body": "{}"})
            on_lines(list(early), "high", "로컬 DB")
            on_lines(["두번째 호출은 무시"], "high", "x")
            seen["after_lines"] = read_slot(self.e.store.root, 1)
            seen["mtime"] = (self.e.store.root / "WowfAskSlot001" / "Data.lua").stat().st_mtime_ns
            time.sleep(0.05)
            if fail:
                return {"ok": False, "error": "timeout", "timing": {"lines_ms": 5, "done_ms": 9}}
            return {"ok": True, "lines": list(final_lines), "conf": "high", "src": "로컬 DB",
                    "report": {"headline": "요약", "sections": []}, "sources": [{"url": "https://x"}],
                    "timing": {"lines_ms": 5, "done_ms": 9}}
        self.e.svc.ask_fn = ask_fn
        self.e.frame("Q", **ASK, text="질문", qid=f"{QC}-001", slot="1")
        self.e.settle()
        return self.e.svc.get_query("K7R4XQ-001")

    def test_early_then_same_final(self):
        d = self.run_q(["먼저 나온 답"])
        self.assertIn('status = "ok"', self.seen["after_lines"])
        self.assertIn("먼저 나온 답", self.seen["after_lines"])
        self.assertNotIn("두번째 호출은 무시", self.seen["after_lines"])
        mt = (self.e.store.root / "WowfAskSlot001" / "Data.lua").stat().st_mtime_ns
        self.assertEqual(mt, self.seen["mtime"])                  # 같은 줄이면 다시 쓰지 않음
        self.assertEqual(d["report"]["headline"], "요약")         # 최종 결과의 report/sources 는 대시보드에
        self.assertEqual(d["sources"][0]["url"], "https://x")
        self.assertEqual(d["timing"]["lines_ms"], 5)
        self.assertEqual(self.e.svc._early, {})

    QUEST_BODY = json.dumps({
        "source": "QuestieDB@e185058", "kind": "quest", "id": 396, "name_ko": "국왕 알현", "name_en": "An Audience with the King",
        "level": 31, "min_level": 16,
        "starters": [{"kind": "npc", "id": 1646, "name_ko": "바로스 알렉스턴", "name_en": "Baros Alexston",
                      "loc": [{"ui_map_id": 1453, "x": 57.74, "y": 47.86}]}],
        "enders": [{"kind": "npc", "id": 1749, "name_ko": "여군주 카트라나 프레스톨", "name_en": "Lady Katrana Prestor",
                    "loc": [{"ui_map_id": 1453, "x": 80.1, "y": 38.17}]}],
        "reward_items": [{"kind": "item", "id": 2933, "name_ko": "린의 인장", "name_en": "Seal of Wrynn"}]}, ensure_ascii=False)
    TOKEN_LINES = ["[받는 곳] 시작 NPC는 {g:1646}이고, 같은 퀘스트를 끝내는 NPC는 {g:1749}입니다.",
                   "[주의] 완료 NPC는 {g:1749} 한 명뿐이고, 국왕이 아니라 여군주 카트라나 프레스톨에게 전달합니다. 보상은 {i:2933}입니다."]

    def test_early_keeps_tokens_from_tool_results(self):
        """게임은 먼저 쓴 답만 보여 준다(finish 뒤 슬롯 재기록은 무시). 도구 결과에서 확인된 NPC·아이템 ID 토큰이
        먼저 쓴 답에서 지워지면 '시작 NPC는이고'처럼 이름이 빈다: 먼저 쓴 답도 최종 답과 같은 토큰과 refs 를 가져야 한다."""
        seen = self.seen

        def ask_fn(q, on_event=None, on_lines=None, **_kw):
            on_event({"type": "tool_use", "id": "t1", "name": "mcp__wowlocal__local_quest", "input": "x"})
            on_event({"type": "tool_result", "id": "t1", "name": "mcp__wowlocal__local_quest", "ok": True, "body": self.QUEST_BODY})
            on_lines(list(self.TOKEN_LINES), "high", "로컬 DB")
            seen["early"] = read_slot(self.e.store.root, 1)
            return {"ok": True, "lines": list(self.TOKEN_LINES), "conf": "high", "src": "로컬 DB", "timing": {}}
        self.e.svc.ask_fn = ask_fn
        self.e.frame("Q", **ASK, text="질문", qid=f"{QC}-001", slot="1")
        self.e.settle()
        early = seen["early"]
        for tok in ("{g:1646}", "{g:1749}", "{i:2933}"):
            self.assertIn(tok, early)
        self.assertNotIn("NPC는이고", early)
        self.assertEqual(early.count("{g:1749}"), 3)              # 본문의 평문 이름도 같은 토큰으로 이어진다(자동 링크)
        self.assertNotIn("여군주 카트라나 프레스톨에게", early)
        for ko in ("바로스 알렉스턴", "여군주 카트라나 프레스톨", "린의 인장"):
            self.assertIn(f'ko = "{ko}"', early)                   # refs 에 한글 이름
        self.assertIn("map = 1453", early)

    def test_early_then_different_final(self):
        self.run_q(["최종 답은 다르다"])
        txt = read_slot(self.e.store.root, 1)
        self.assertIn("최종 답은 다르다", txt)
        self.assertNotIn("먼저 나온 답", txt)

    def test_early_then_runner_fails_keeps_answer(self):
        d = self.run_q([], fail=True)
        txt = read_slot(self.e.store.root, 1)
        self.assertIn('status = "ok"', txt)
        self.assertIn("먼저 나온 답", txt)
        self.assertEqual(d["status"], "done")

    def test_thread_not_in_grounding_evidence(self):
        got = {}
        import wask.grounding as grounding
        orig = grounding.grade

        def spy(lines, evidence, lex, ctx=None, question=None):
            got["ctx"], got["ev"] = ctx, evidence
            return orig(lines, evidence, lex, ctx=ctx, question=question)
        grounding.grade = spy
        self.addCleanup(setattr, grounding, "grade", orig)
        self.e.svc.lexicon = object()
        self.e.svc.threads = memory.ThreadStore(tmpdir() / "threads")
        self.e.svc.threads.record(TID, q="이전 질문 비밀", a="이전 답 비밀", conf="mid")
        self.e.svc.ask_fn = lambda q, on_event=None, **_kw: {"ok": True, "lines": ["답"], "conf": "low"}
        self.e.frame("Q", **ASK, text="질문", qid=f"{QC}-001", slot="1", tid=TID)
        self.e.settle()
        if "ctx" in got:
            self.assertNotIn("thread", got["ctx"])
            self.assertNotIn("이전 답 비밀", json.dumps(got["ev"], ensure_ascii=False, default=str))


if __name__ == "__main__":
    unittest.main()
