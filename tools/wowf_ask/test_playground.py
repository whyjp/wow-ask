"""playground 입구(docs/36f 6.1·6.2·6.5, 묶음 G1) 시험. 가짜 실행기만 쓴다(모델 호출 없음). 임시 폴더는 WASK_TEST_TMP 아래."""
import hashlib
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import wask.claude_runner as cr  # noqa: E402
import wask.playground as pg  # noqa: E402
import wask.qhistory as qhistory  # noqa: E402
import wask.service as sv  # noqa: E402
import wask.slots as sl  # noqa: E402

FAKE_DELAY = 0.05
WAIT = 10.0


class CountingStore(sl.SlotStore):
    """안쪽 슬롯 저장소: write_window 호출과 레코드를 센다."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.calls = []

    def write_window(self, start, count, record):
        self.calls.append((start, dict(record)))
        return super().write_window(start, count, record)


class CountingCache(sv.Cache):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.puts = 0

    def put(self, *a, **kw):
        self.puts += 1
        return super().put(*a, **kw)


class Capture:
    """가짜 실행기를 감싸 질의별 인자를 남긴다. gate 가 있으면 그 Event 가 켜질 때까지 실행을 붙잡는다."""

    def __init__(self, delay=FAKE_DELAY):
        self.inner = sv.make_fake_ask(delay, long=False)
        self.calls = []
        self.gate = None
        self.started = threading.Event()

    def __call__(self, query, on_event=None, tier="deep", proc_holder=None, timeout=None, **kw):
        self.calls.append({"q": query, "kw": dict(kw)})
        self.started.set()
        if self.gate is not None:
            self.gate.wait(WAIT)
        return self.inner(query, on_event=on_event, tier=tier, proc_holder=proc_holder, timeout=timeout, **kw)


def tmpdir():
    return Path(tempfile.mkdtemp(prefix="wask_pg_", dir=os.environ.get("WASK_TEST_TMP") or None))


def ask_req(text="오그리마 경매장 어디야?", **kw):
    return {"intent": "ask", "text": text, **kw}


class Base(unittest.TestCase):
    init_slots = True

    def setUp(self):
        self.tmp = tmpdir()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.logs = []
        self.ask = Capture()

    def make(self, **kw):
        store = CountingStore(self.tmp / "slots", variant="dev")
        if self.init_slots:
            store.init()
        self.store = store
        self.cache = kw.pop("cache", None) or CountingCache(None)
        svc = sv.AskService(self.tmp / "no-game", store, self.cache, sv.CostLog(None), ask_fn=kw.pop("ask_fn", self.ask),
                            log=self.logs.append, route_id="fake", model="haiku", **kw)
        self.entrance = pg.install(svc)
        svc.start()
        self.addCleanup(svc.stop)
        self.svc = svc
        return svc

    def run_one(self, req=None, **kw):
        r = self.entrance.submit(req or ask_req(**kw))
        rec = self.entrance.wait(r["qid"], WAIT)
        self.assertIsNotNone(rec, "시간 안에 끝나지 않음")
        return r, rec


class SlotGateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tmpdir()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.inner = CountingStore(self.tmp / "slots", variant="dev")
        self.inner.init()
        self.gate = pg.SlotGate(self.inner)

    def test_slot_zero_never_reaches_inner(self):
        """슬롯 0 은 qid 와 무관하게 막는다(안쪽 window(0) 은 예외를 내고, _finish 에서 나면 작업 스레드가 끝난다)."""
        with self.assertRaises(ValueError):
            self.inner.window(0, 12)
        self.assertEqual(self.gate.write_window(0, 12, {"qid": "XXXXXX-001"}), ([], []))
        self.assertIsNone(self.gate.write(0, {"qid": "XXXXXX-001"}))
        self.assertEqual(self.inner.calls, [])
        self.assertEqual(self.gate.blocked_writes, 2)

    def test_registered_qid_blocked_others_pass(self):
        self.gate.block("PL0AAA-001")
        self.assertEqual(self.gate.write_window(5, 3, {"qid": "PL0AAA-001", "status": "ok"}), ([], []))
        self.assertEqual(self.inner.calls, [])
        written, errs = self.gate.write_window(5, 3, {"qid": "K7QWXY-001", "status": "ok"})
        self.assertEqual((written, errs), ([5, 6, 7], []))
        self.gate.release("PL0AAA-001")
        self.assertEqual(self.gate.write_window(5, 1, {"qid": "PL0AAA-001"})[0], [5])

    def test_collect_id_with_pl0_prefix_is_not_blocked(self):
        """제목 수집 채널의 cpid 는 PL0 로 시작할 수 있다: 판정은 접두가 아니라 등록 집합이다."""
        self.assertEqual(self.gate.write_window(9, 1, {"qid": "PL0collect_1"})[0], [9])

    def test_attribute_delegation(self):
        f = lambda r: r  # noqa: E731
        self.gate.decorate = f
        self.assertIs(self.inner.decorate, f)
        self.assertEqual(self.gate.root, self.inner.root)
        self.assertEqual(self.gate.variant, "dev")
        self.assertEqual(self.gate.n, self.inner.n)
        self.assertEqual(self.gate.window(1, 2), [1, 2])

    def test_install_is_idempotent_and_service_decorate_survives(self):
        svc = sv.AskService(self.tmp / "g", self.inner, sv.Cache(None), sv.CostLog(None), ask_fn=sv.make_fake_ask(0),
                            log=lambda m: None)
        a = pg.install(svc)
        b = pg.install(svc)
        self.assertIs(a, b)
        self.assertIsInstance(svc.slots, pg.SlotGate)
        self.assertIs(svc.slots.inner, self.inner)
        self.assertEqual(svc.slots.decorate, svc._decorate)
        self.assertIs(svc.playground, a)


class PrivateMembersTest(unittest.TestCase):
    def test_service_members_used_by_entrance_exist(self):
        """입구가 부르는 AskService 비공개 멤버(docs/36f P-06). 리팩터링으로 이름이 바뀌면 여기서 먼저 깨진다."""
        tmp = tmpdir()
        self.addCleanup(shutil.rmtree, tmp, True)
        svc = sv.AskService(tmp / "g", sl.SlotStore(tmp / "s"), sv.Cache(None), sv.CostLog(None),
                            ask_fn=sv.make_fake_ask(0), log=lambda m: None)
        for name in pg.USES:
            self.assertTrue(hasattr(svc, name), name)
        for name in ("apply_locale", "answer_sig", "autolink", "REFS_MAX", "Job", "detokenize", "PRESET_NAMES",
                     "context_line", "GAME_CONNECTED_SEC", "FAKE_ROUTE_ID", "ROUTE_UNSET"):
            self.assertTrue(hasattr(sv, name), name)
        self.assertEqual([f for f in sv.Job.__dataclass_fields__], ["qid", "sid", "q", "key", "slot", "t_recv", "route"])


class EndToEndTest(Base):
    def test_submit_runs_to_done_without_game_side_effects(self):
        svc = self.make()
        sub = svc.bus.subscribe()
        r, rec = self.run_one()
        self.assertTrue(r["qid"].startswith("PL0"))
        self.assertRegex(r["qid"], qhistory.MSG_ID_RE)
        self.assertRegex(r["session"], pg.SESSION_RE)
        self.assertEqual(rec["status"], "done")
        self.assertTrue(rec["lines"])
        self.assertTrue(r["ctx_label"].startswith(pg.CTX_LABEL_HEAD))
        self.assertEqual([t["name"] for t in r["tools"]], ["wowdb", "wowlocal", "wowwiki", "wowfstate", "wowgame", "web"])
        events = {e for e, _ in sub.get_all(0.5)}
        self.assertTrue({"query", "stage", "answer"} <= events, events)
        self.assertFalse(svc.state()["game"]["connected"])
        self.assertIsNone(svc.last_frame_t)
        self.assertEqual(svc.stats["frames"], 0)
        self.assertEqual(svc.sessions, {})
        self.assertEqual(svc.seen, set())
        self.assertEqual(self.store.calls, [], "슬롯 쓰기가 안쪽 저장소에 닿았다")
        self.assertGreater(svc.slots.blocked_writes, 0)
        self.assertEqual(svc.histories, {}, "게임 대화 이력에 들어가면 안 된다")
        self.assertEqual(len(self.entrance.history(r["session"])), 1)
        self.assertEqual(svc.stats["slot_errors"], 0)
        self.assertNotIn("slots", rec.get("err") or "")
        # 질의 기록·대시보드에서 같은 ID 로 열린다
        self.assertEqual(svc.get_query(r["qid"])["qid"], r["qid"])

    def test_progress_event_for_slower_answer(self):
        self.ask = Capture(delay=0.6)
        svc = self.make()
        sub = svc.bus.subscribe()
        r, rec = self.run_one()
        self.assertEqual(rec["status"], "done")
        self.assertIn("progress", {e for e, _ in sub.get_all(0.5)})
        self.assertEqual(self.store.calls, [])

    def test_no_game_or_state_tools_even_with_catalog_and_rpc(self):
        catalog = self.tmp / "catalog.json"
        catalog.write_text("{}", encoding="utf-8")
        opened = []
        rpc = types.SimpleNamespace(open=lambda *a, **k: opened.append(a) or self.tmp, get=lambda q: None,
                                    close=lambda q: None, tick=lambda: None)
        svc = self.make(rpc=rpc, catalog_path=catalog)
        r, rec = self.run_one()
        self.assertEqual(rec["status"], "done")
        self.assertEqual(opened, [])
        kw = self.ask.calls[-1]["kw"]
        self.assertNotIn("game_mcp", kw)
        self.assertNotIn("state_mcp", kw)
        self.assertIsNone(svc.sid_pid.get(pg.SID_PREFIX + r["session"]))

    def test_followup_sends_history_and_new_session_does_not(self):
        self.make()
        r1, _ = self.run_one()
        r2, rec2 = self.run_one(ask_req("거기 가는 길은?", session=r1["session"]))
        self.assertEqual(r2["session"], r1["session"])
        self.assertEqual(r2["qid"], r1["session"] + "-002")
        self.assertEqual(rec2["history_turns"], 1)
        self.assertEqual(self.ask.calls[-1]["q"]["history"][0]["q"], "오그리마 경매장 어디야?")
        _, rec3 = self.run_one(ask_req("거기 가는 길은?", session=r1["session"], options={"followup": False}))
        self.assertEqual(rec3["history_turns"], 0)
        _, rec4 = self.run_one(ask_req("다른 질문"))
        self.assertEqual(rec4["history_turns"], 0)

    def test_history_keeps_four_turns(self):
        self.make()
        code = None
        for i in range(6):
            r, _ = self.run_one(ask_req(f"질문 {i}", session=code))
            code = r["session"]
        h = self.entrance.history(code)
        self.assertEqual(len(h), 4)
        self.assertEqual(h[-1]["q"], "질문 5")
        self.assertTrue(all(len(t["a"]) <= 400 for t in h))
        self.assertEqual(self.entrance.sessions()[0]["turns"], 4)

    def test_preset_intents(self):
        self.make()
        for intent in ("hunt", "growth"):
            r, rec = self.run_one({"intent": intent, "ctx": {"level": 30}})
            self.assertEqual(rec["status"], "done", intent)
            self.assertEqual(rec["level"], 30)
            self.assertEqual(self.entrance.history(r["session"])[0]["q"], sv.PRESET_NAMES[intent])

    def test_persona_option(self):
        svc = self.make()
        svc.persona.set("형", "짧게")
        self.run_one()
        self.assertTrue(self.ask.calls[-1]["q"].get("persona"))
        self.run_one(ask_req(options={"persona": False}))
        self.assertFalse(self.ask.calls[-1]["q"].get("persona"))

    def test_assumed_character_and_meta(self):
        self.make()
        _, rec = self.run_one(ask_req(ctx={"preset": "assumed", "zone": "듀로타", "xp": 40, "spec": "고양"}))
        q = self.ask.calls[-1]["q"]
        self.assertEqual((q["race"], q["faction"], q["class"], q["level"]), ("Human", "Alliance", "WARRIOR", 60))
        self.assertEqual(q["meta"], {"zone": "듀로타", "xp": 40, "spec": "고양"})
        self.assertEqual(rec["zone"], "듀로타")


class CacheTest(Base):
    def test_default_is_no_cache_write(self):
        self.make()
        _, rec = self.run_one()
        self.assertEqual(rec["status"], "done")
        self.assertEqual(self.cache.puts, 0)
        self.assertEqual(self.svc._nocache, set())   # _finish 가 비운다

    def test_cache_write_then_read(self):
        self.make()
        _, rec = self.run_one(ask_req(options={"cache_write": True}))
        self.assertEqual(self.cache.puts, 1)
        r, rec2 = self.run_one(ask_req(options={"cache_read": True}))
        self.assertEqual(r["status"], "done", "캐시 적중은 바로 끝난다")
        self.assertTrue(rec2["cached"])
        self.assertEqual(len(self.ask.calls), 1)
        self.assertEqual(self.svc.stats["cache_hit"], 1)
        self.assertEqual(self.store.calls, [])
        _, rec3 = self.run_one()           # 읽기 끔: 다시 실행한다
        self.assertFalse(rec3["cached"])
        self.assertEqual(len(self.ask.calls), 2)

    def test_followup_never_writes_or_reads_cache(self):
        self.make()
        r1, _ = self.run_one(ask_req(options={"cache_write": True}))
        self.assertEqual(self.cache.puts, 1)
        _, rec = self.run_one(ask_req(session=r1["session"], options={"cache_write": True, "cache_read": True}))
        self.assertFalse(rec["cached"])
        self.assertEqual(rec["history_turns"], 1)
        self.assertEqual(self.cache.puts, 1)

    def test_daily_budget(self):
        self.make(daily_usd=0.0)
        r, rec = self.run_one()
        self.assertEqual(r["status"], "error")
        self.assertEqual(rec["err"], "daily_budget")
        self.assertEqual(self.ask.calls, [])
        self.assertEqual(self.store.calls, [])
        self.assertEqual(self.entrance.sessions()[0]["turns"], 0)


class GuardTest(Base):
    def assert_rejected(self, req, code, field=None):
        with self.assertRaises(pg.PlaygroundError) as cm:
            self.entrance.submit(req)
        self.assertEqual(cm.exception.code, code)
        self.assertEqual(cm.exception.field, field)
        body = cm.exception.as_dict()
        self.assertEqual(body["error"], code)
        if isinstance(req, dict) and isinstance(req.get("text"), str) and len(req["text"]) > 3:
            self.assertNotIn(req["text"], json.dumps(body, ensure_ascii=False))
        return cm.exception

    def test_paused(self):
        svc = self.make()
        svc.paused = True
        e = self.assert_rejected(ask_req(), "paused")
        self.assertEqual(e.status, 409)
        self.assertEqual(self.entrance.pending(), 0)

    def test_bad_query_fields(self):
        self.make()
        self.assert_rejected(ask_req("가" * (pg.TEXT_MAX + 1)), "bad_query", "text")
        self.assert_rejected(ask_req("   "), "bad_query", "text")
        self.assert_rejected(ask_req(ctx={"class": "WAR RIOR"}), "bad_query", "class")
        self.assert_rejected(ask_req(ctx={"level": 101}), "bad_query", "level")
        self.assert_rejected(ask_req(ctx={"x": 1}), "bad_query", "ctx.x")
        self.assert_rejected(ask_req(options={"route": "claude.cli"}), "bad_query", "options.route")
        self.assert_rejected(ask_req(options={"cache_read": "yes"}), "bad_query", "options.cache_read")
        self.assert_rejected(ask_req(options={"zzz": True}), "bad_query", "options.zzz")
        long_key = "k" * 300
        e = self.assert_rejected({**ask_req(), long_key: 1}, "bad_query", long_key[:pg.FIELD_MAX])
        self.assertLessEqual(len(e.field), pg.FIELD_MAX)
        self.assertLessEqual(len(self.assert_rejected(ask_req(ctx={long_key: 1}), "bad_query",
                                                      ("ctx." + long_key)[:pg.FIELD_MAX]).field), pg.FIELD_MAX)
        self.assertLessEqual(len(self.assert_rejected(ask_req(options={long_key: 1}), "bad_query",
                                                      ("options." + long_key)[:pg.FIELD_MAX]).field), pg.FIELD_MAX)
        self.assert_rejected(ask_req(session="PL0LLL"), "bad_query", "session")
        self.assert_rejected(ask_req(session="K7QWXY"), "bad_query", "session")
        self.assert_rejected({"intent": "chat", "text": "x"}, "bad_query", "intent")
        self.assert_rejected({**ask_req(), "slot": 3}, "bad_query", "slot")
        e = self.assert_rejected("text", "bad_query", "body")
        self.assertEqual(e.status, 400)
        self.assertEqual(self.svc._recs, {}, "거부한 질의는 기록을 남기지 않는다")
        self.assertEqual(self.entrance.sessions(), [])

    def test_busy_and_queue_full(self):
        self.make()
        self.ask.gate = threading.Event()
        self.addCleanup(self.ask.gate.set)
        first = self.entrance.submit(ask_req())
        self.assert_rejected(ask_req(session=first["session"]), "busy")
        for _ in range(pg.PENDING_TOTAL - 1):
            self.entrance.submit(ask_req())
        self.assertEqual(self.entrance.pending(), pg.PENDING_TOTAL)
        e = self.assert_rejected(ask_req(), "queue_full")
        self.assertEqual(e.status, 409)
        self.ask.gate.set()
        deadline = time.monotonic() + WAIT
        while self.entrance.pending() and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertEqual(self.entrance.pending(), 0)
        self.entrance.submit(ask_req(session=first["session"]))   # 끝나면 같은 세션에 다시 보낼 수 있다

    def test_client_session_code_after_restart_skips_existing_ids(self):
        self.make()
        r1, _ = self.run_one()
        code = r1["session"]
        self.entrance._sessions.clear()   # 재시작 흉내: 세션은 비고 기록은 남는다
        r2, _ = self.run_one(ask_req(session=code))
        self.assertEqual(r2["qid"], code + "-002")
        r3, _ = self.run_one(ask_req(session="PL0K7Q"))
        self.assertEqual(r3["qid"], "PL0K7Q-001")


class FailureTest(Base):
    """접수 도중 예외가 나도 세션·대기 수가 풀린다."""

    def assert_recovers(self, r_session=None):
        self.assertEqual(self.entrance.pending(), 0)
        _, rec = self.run_one(ask_req("다시", session=r_session))
        self.assertEqual(rec["status"], "done")

    def test_cache_read_error_ends_record_and_frees_session(self):
        svc = self.make()
        orig = svc.cache.get

        def boom(*a, **k):
            raise OSError("disk")
        svc.cache.get = boom
        with self.assertRaises(pg.PlaygroundError) as cm:
            self.entrance.submit(ask_req("한 번", options={"cache_read": True}))
        svc.cache.get = orig
        self.assertEqual((cm.exception.code, cm.exception.status), ("internal", 500))
        qid, ent = next(iter(self.entrance._qids.items()))
        self.assertEqual((svc._recs[qid]["status"], svc._recs[qid]["err"]), ("error", "internal"))
        self.assertEqual(self.entrance.cancel(qid)["result"], "finished")
        self.assertNotIn(qid, svc._nocache)
        self.assertEqual(self.store.calls, [])
        self.assert_recovers(ent["session"])

    def test_finish_also_failing_marks_record_directly(self):
        svc = self.make()

        def boom(*a, **k):
            raise OSError("disk")
        orig_get, orig_finish = svc.cache.get, svc._finish
        svc.cache.get, svc._finish = boom, boom
        with self.assertRaises(pg.PlaygroundError):
            self.entrance.submit(ask_req(options={"cache_read": True}))
        svc.cache.get, svc._finish = orig_get, orig_finish
        qid, ent = next(iter(self.entrance._qids.items()))
        self.assertEqual((svc._recs[qid]["status"], svc._recs[qid]["err"]), ("error", "internal"))
        self.assertNotIn(qid, svc._nocache)
        self.assert_recovers(ent["session"])

    def test_finish_failure_on_budget_path_still_frees(self):
        svc = self.make(daily_usd=0.0)
        orig = svc.costs.add

        def boom(*a, **k):
            raise OSError("disk")
        svc.costs.add = boom
        with self.assertRaises(pg.PlaygroundError):
            self.entrance.submit(ask_req())
        svc.costs.add = orig
        qid, ent = next(iter(self.entrance._qids.items()))
        self.assertIn(svc._recs[qid]["status"], ("done", "error"))
        self.assertEqual(svc._recs[qid]["err"], "daily_budget", "끝난 기록은 internal 로 덮지 않는다")
        svc.daily_usd = None
        self.assert_recovers(ent["session"])

    def test_record_creation_failure(self):
        svc = self.make()
        orig = svc._new_record

        def boom(*a, **k):
            raise RuntimeError("x")
        svc._new_record = boom
        for _ in range(pg.PENDING_TOTAL + 1):   # 쌓여도 queue_full 이 되지 않는다
            with self.assertRaises(pg.PlaygroundError):
                self.entrance.submit(ask_req())
        svc._new_record = orig
        self.assert_recovers()


class ServiceStateTest(Base):
    def test_install_and_submit_keep_cache_signature(self):
        store = CountingStore(self.tmp / "slots", variant="dev")
        svc = sv.AskService(self.tmp / "no-game", store, CountingCache(None), sv.CostLog(None), ask_fn=self.ask,
                            log=self.logs.append, route_id="fake", model="haiku", cache_epoch="e0e0e0e0e0e0")
        before = (svc.cache_epoch, svc.cache_route)        # install 전
        self.assertEqual(before, ("e0e0e0e0e0e0", "fake|haiku"))
        self.entrance = pg.install(svc)
        self.assertEqual((svc.cache_epoch, svc.cache_route), before, "install 이 답 캐시 서명을 바꿨다")
        svc.start()
        self.addCleanup(svc.stop)
        self.run_one(ask_req(options={"cache_read": True, "cache_write": True}))
        self.assertEqual((svc.cache_epoch, svc.cache_route), before, "submit 이 답 캐시 서명을 바꿨다")

    def test_record_key_is_the_harness_cache_key(self):
        self.make()
        _, rec = self.run_one(ask_req("키 확인", ctx={"zone": "듀로타", "level": 12}))
        qi = {"intent": "ask", "race": "Human", "faction": "Alliance", "class": "WARRIOR", "level": 12,
              "locale": "koKR", "text": "키 확인", "meta": {"zone": "듀로타"}}
        self.assertEqual(rec["key_hash"], sv.key_hash(cr.cache_key(cr.validate_query(qi))))

    def test_cache_misses_count_only_real_reads(self):
        svc = self.make()
        self.run_one()
        self.assertEqual(svc.cache_misses, 0)
        self.run_one(ask_req(options={"cache_read": True}))
        self.assertEqual(svc.cache_misses, 1)

    def test_sessions_max_evicts_oldest_idle(self):
        self.make()
        orig = pg.SESSIONS_MAX
        pg.SESSIONS_MAX = 3
        self.addCleanup(setattr, pg, "SESSIONS_MAX", orig)
        codes = [self.run_one()[0]["session"] for _ in range(4)]
        listed = [x["session"] for x in self.entrance.sessions()]
        self.assertEqual(len(listed), 3)
        self.assertNotIn(codes[0], listed)
        self.assertEqual(set(listed), set(codes[1:]))

    def test_sessions_max_keeps_active_session_even_if_oldest(self):
        self.make()
        orig = pg.SESSIONS_MAX
        pg.SESSIONS_MAX = 3
        self.addCleanup(setattr, pg, "SESSIONS_MAX", orig)
        self.ask.gate = threading.Event()
        self.addCleanup(self.ask.gate.set)
        busy = self.entrance.submit(ask_req("붙잡는 질문"))["session"]     # 가장 오래된 세션, 실행 중
        self.assertTrue(self.ask.started.wait(WAIT))
        idle = []
        for _ in range(2):                                              # 시작 전 취소로 바로 풀린 세션 둘
            r = self.entrance.submit(ask_req())
            self.assertEqual(self.entrance.cancel(r["qid"])["result"], "skipped")
            idle.append(r["session"])
        self.entrance.submit(ask_req())
        listed = [x["session"] for x in self.entrance.sessions()]
        self.assertEqual(len(listed), 3)
        self.assertIn(busy, listed, "실행 중 세션을 내보냈다")
        self.assertNotIn(idle[0], listed)


class CancelTest(Base):
    def test_cancel_before_start_skips_the_call(self):
        self.make()
        self.ask.gate = threading.Event()
        self.addCleanup(self.ask.gate.set)
        a = self.entrance.submit(ask_req("첫 질문"))
        self.assertTrue(self.ask.started.wait(WAIT))
        self.assertEqual(self.svc.current.qid, a["qid"])
        b = self.entrance.submit(ask_req("둘째 질문"))
        self.assertEqual(self.entrance.cancel(b["qid"]), {"qid": b["qid"], "result": "skipped"})
        self.entrance.submit(ask_req("같은 세션 다시", session=b["session"]))   # 시작 전 취소는 세션을 바로 푼다
        self.ask.gate.set()
        rec_b = self.entrance.wait(b["qid"], WAIT)
        self.assertEqual((rec_b["status"], rec_b["err"]), ("error", "giveup"))
        self.assertNotIn("둘째 질문", [c["q"].get("text") for c in self.ask.calls])
        self.assertEqual(self.entrance.cancel(b["qid"])["result"], "finished")

    def test_cancel_running_suppresses_cache_write(self):
        self.make()
        self.ask.gate = threading.Event()
        self.addCleanup(self.ask.gate.set)
        a = self.entrance.submit(ask_req(options={"cache_write": True}))
        self.assertTrue(self.ask.started.wait(WAIT))
        self.assertEqual(self.svc.current.qid, a["qid"])
        self.assertEqual(self.entrance.cancel(a["qid"])["result"], "suppressed")
        self.ask.gate.set()
        rec = self.entrance.wait(a["qid"], WAIT)
        self.assertIsNotNone(rec)
        self.assertEqual(self.cache.puts, 0)
        self.assertEqual(self.store.calls, [])
        self.assertEqual(self.entrance.history(a["session"]), [], "취소한 질의는 이력에 넣지 않는다")

    def test_cancel_unknown_and_finished(self):
        self.make()
        self.assertEqual(self.entrance.cancel("K7QWXY-001")["result"], "unknown")
        self.assertEqual(self.entrance.cancel(None)["result"], "unknown")
        r, _ = self.run_one()
        self.assertEqual(self.entrance.cancel(r["qid"])["result"], "finished")

    def test_reconcile_releases_gate_after_grace(self):
        self.make()
        r, _ = self.run_one()
        self.assertTrue(self.svc.slots.blocked(r["qid"]))
        ent = self.entrance._qids[r["qid"]]
        ent["final_t"] -= pg.GATE_GRACE_S + 1
        self.entrance.pending()
        self.assertFalse(self.svc.slots.blocked(r["qid"]))
        self.assertNotIn(r["qid"], self.entrance._qids)
        self.assertEqual(self.store.calls, [])


class MixedWithAddonTest(Base):
    SID = "AdD0n123"

    def addon_q(self, qid, seq, text="애드온 질문"):
        fields = {"qid": qid, "slot": "1", "intent": "ask", "race": "Orc", "faction": "Horde", "class": "WARRIOR",
                  "level": "20", "locale": "koKR", "text": text}
        return self.svc.handle_line(sv.encode_frame(self.SID, seq, "Q", fields, variant="dev"))

    def test_slots_only_for_addon_and_both_histories(self):
        svc = self.make(threads=None)
        self.assertTrue(self.addon_q("K7QWXY-001", 1))
        r, _ = self.run_one()
        deadline = time.monotonic() + WAIT
        while svc._recs["K7QWXY-001"]["status"] not in ("done", "error") and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertTrue(self.addon_q("K7QWXY-002", 2))
        r2, _ = self.run_one(ask_req(session=r["session"]))
        while svc._recs["K7QWXY-002"]["status"] not in ("done", "error") and time.monotonic() < deadline:
            time.sleep(0.02)
        qids = {rec.get("qid") for _, rec in self.store.calls}
        self.assertEqual(qids, {"K7QWXY-001", "K7QWXY-002"})
        self.assertTrue(all(start == 1 for start, _ in self.store.calls))
        self.assertEqual(len(svc.histories.get(self.SID, ())), 2)
        self.assertEqual(len(self.entrance.history(r["session"])), 2)
        self.assertEqual(svc._recs["K7QWXY-002"]["history_turns"], 1, "애드온 이력에 playground 턴이 섞이지 않는다")
        self.assertEqual(svc._recs[r2["qid"]]["history_turns"], 1)


class NoGameDataTest(Base):
    """docs/36f 6.2 의 앞 여섯 행."""
    init_slots = False

    def test_missing_game_root_slots_names_profiles_still_answer(self):
        svc = self.make()
        self.assertFalse(self.store.root.exists())
        _, rec = self.run_one()
        self.assertEqual(rec["status"], "done")
        self.assertFalse(svc.state()["game"]["connected"])
        self.assertEqual(svc.stats["slot_errors"], 0)
        self.assertFalse(any("슬롯 쓰기 실패" in m for m in self.logs), "슬롯 폴더 없음 오류 로그가 찍혔다")
        self.assertEqual(len(svc.names), 0)

    def test_capabilities_without_db_wiki_catalog(self):
        svc = self.make(catalog_path=self.tmp / "missing-catalog.json")
        cap = pg.capabilities(svc)
        tools = {t["name"]: t for t in cap["tools"]}
        self.assertEqual(cap["executor"], {"route_id": "fake", "model": "haiku", "fake": True})
        self.assertFalse(cap["game"]["connected"])
        self.assertFalse(tools["wowlocal"]["active"])
        self.assertIn("데이터 팩", tools["wowlocal"]["reason"])
        self.assertFalse(tools["wowwiki"]["active"])
        self.assertTrue(tools["wowwiki"]["reason"])
        self.assertFalse(tools["wowgame"]["active"])
        self.assertFalse(tools["wowfstate"]["active"])
        self.assertTrue(tools["wowdb"]["active"])
        self.assertTrue(tools["web"]["active"])
        self.assertFalse(cap["grounding"]["active"])
        self.assertTrue(cap["grounding"]["reason"])
        self.assertEqual(cap["limits"]["text_max"], 200)
        self.assertTrue(all(t["reason"] for t in cap["tools"] if not t["active"]))

    def test_capabilities_with_db_wiki_and_open_breaker(self):
        local = types.SimpleNamespace(summary=lambda: {"present": True}, path=None, chain_names=lambda f: [])
        svc = self.make(local=local, local_mcp={"command": "x", "args": []}, wiki_mcp={"command": "y", "args": []},
                        lexicon=object())
        for _ in range(20):
            svc.wowdb_cb.report([{"ok": False, "ms": 1}], False)
        tools = {t["name"]: t for t in pg.capabilities(svc)["tools"]}
        self.assertTrue(tools["wowlocal"]["active"])
        self.assertTrue(tools["wowwiki"]["active"])
        self.assertTrue(pg.capabilities(svc)["grounding"]["active"])
        self.assertEqual(svc.wowdb_cb.snapshot()["state"], "open")
        self.assertFalse(tools["wowdb"]["active"])
        self.assertIn("응답이 없어", tools["wowdb"]["reason"])

    def test_capabilities_real_executor_route(self):
        tmp = self.tmp
        svc = sv.AskService(tmp / "g", sl.SlotStore(tmp / "s"), sv.Cache(None), sv.CostLog(None),
                            ask_fn=sv.make_fake_ask(0), log=lambda m: None, route_id="claude.cli", model="haiku")
        self.assertEqual(pg.capabilities(svc)["executor"], {"route_id": "claude.cli", "model": "haiku", "fake": False})


class AnchorTest(unittest.TestCase):
    """docs/36f 5.3·6.5: 입구는 답 캐시 앵커에 닿지 않는다.
    기준 값은 G1 착수 때(main b7b7e7a + P5a)의 값이다. 36e B1 처럼 EPOCH_FILES 바이트를 의도해 바꾸는 묶음이 병합되면
    EPOCH_BASELINE 을 그 묶음의 값으로 한 곳에서 고친다(docs/36f 8절, 추가 조정 P-24)."""
    EPOCH_BASELINE = "8260843b4b69"
    BODY_BASELINE = "5cda3634d7f72b34"

    def test_module_is_excluded_not_material(self):
        self.assertIn("wask/playground.py", sv.EPOCH_EXCLUDED)
        self.assertNotIn("wask/playground.py", sv.EPOCH_FILES)
        self.assertNotIn("playground", " ".join(sv.EPOCH_SERVICE_NAMES))

    def test_schema_and_prompt(self):
        self.assertEqual(sv.CACHE_SCHEMA, 2)
        self.assertEqual(hashlib.sha256(cr.SYSTEM_PROMPT.encode("utf-8")).hexdigest()[:12], "62daab772287")

    def test_service_names_body_hash(self):
        p = sv.service_name_sources((HERE / "wask" / "service.py").read_text(encoding="utf-8"))
        h = hashlib.sha256()
        for n in sorted(p):
            h.update(n.encode() + b"\0" + (p[n] or "-").encode() + b"\0")
        self.assertEqual(h.hexdigest()[:16], self.BODY_BASELINE)

    def test_epoch_without_db_and_wiki(self):
        tmp = tmpdir()
        self.addCleanup(shutil.rmtree, tmp, True)
        self.assertEqual(sv.compute_cache_epoch(HERE, None, src_dir=HERE, wiki_dir=tmp), self.EPOCH_BASELINE)


class HeadlessTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tmpdir()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.data = self.tmp / "data"

    def main(self, *argv):
        out = io.StringIO()
        rc = pg.main(list(argv) + ["--fake", "--fake-delay", "0.05", "--data-dir", str(self.data)], out=out)
        return rc, out.getvalue()

    def test_ask_json_row(self):
        rc, out = self.main("ask", "오그리마 경매장 어디야?", "--json", "--ctx", "race=Orc,faction=Horde,class=SHAMAN,level=20")
        self.assertEqual(rc, 0, out)
        row = json.loads(out)
        self.assertTrue(row["ok"])
        self.assertTrue(row["qid"].startswith("PL0"))
        self.assertIn("Orc", row["context"])
        for k in ("lines", "conf", "calls", "tool_counts", "ms", "cost_usd", "error"):
            self.assertIn(k, row)
        self.assertFalse(self.data.exists(), "헤드리스 입구가 데이터 폴더에 썼다")

    def test_text_output_and_preset(self):
        rc, out = self.main("ask", "--intent", "hunt")
        self.assertEqual(rc, 0, out)
        self.assertIn(pg.CTX_LABEL_HEAD, out)

    def test_rejections(self):
        rc, out = self.main("ask", "", "--json")
        self.assertEqual(rc, 2)
        self.assertEqual(json.loads(out)["field"], "text")
        rc, out = self.main("ask", "질문", "--ctx", "level")
        self.assertEqual(rc, 2)

    def test_capabilities(self):
        rc, out = self.main("capabilities")
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out)["executor"]["fake"], True)

    def test_real_runner_wrapper_passes_service_arguments(self):
        """실제 실행기 래퍼(헤드리스 비가짜 경로)의 인자 전달. claude_runner.ask 는 바꿔치기해 부르지 않는다."""
        seen = {}
        orig = cr.ask

        def fake_runner(q, **kw):
            seen.update(kw)
            return {"ok": False, "error": "x"}
        fake_runner.__signature__ = __import__("inspect").signature(orig)
        cr.ask = fake_runner
        self.addCleanup(setattr, cr, "ask", orig)
        fn = pg.runner_ask_fn("haiku", 180)
        for name in ("on_event", "local_mcp", "wiki_mcp", "wowdb", "timeout", "on_lines", "tier", "proc_holder",
                     "state_mcp", "game_mcp", "evidence"):
            self.assertTrue(sv._accepts(fn, name), name)
        fn({"intent": "ask"}, timeout=7, local_mcp={"a": 1}, wowdb=False)
        self.assertEqual((seen["model"], seen["timeout"], seen["local_mcp"], seen["wowdb"]), ("haiku", 7, {"a": 1}, False))
        self.assertTrue(callable(seen["on_event"]))
        fn({"intent": "ask"})
        self.assertEqual(seen["timeout"], 180)


if __name__ == "__main__":
    unittest.main()
