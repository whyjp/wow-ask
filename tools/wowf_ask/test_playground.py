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
from wask.connect import errors as cerrors, notices, routes, selection  # noqa: E402
from wask.connect.runtime import ConnectRuntime  # noqa: E402
from wask.connect.status import RouteStatus  # noqa: E402
from wask.settings_store import SettingsStore  # noqa: E402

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
        self.gets = 0

    def put(self, *a, **kw):
        self.puts += 1
        return super().put(*a, **kw)

    def get(self, *a, **kw):
        self.gets += 1
        return super().get(*a, **kw)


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


class GuardRunner:
    """claude_runner 대역: 실제 실행까지 가면 바로 실패한다(시험이 벤더 CLI 를 띄우지 않게)."""
    MODEL = cr.MODEL

    def ask(self, *a, **kw):
        raise AssertionError("시험이 claude_runner.ask 까지 갔다(실제 실행 금지)")


class FakeRuntime(ConnectRuntime):
    """실제 `ConnectRuntime` 의 경로 해석·Gate·준비 상태 계산을 그대로 쓰고, 실행 함수만 경로마다 가짜(Capture)로 바꾼다.
    `made` 에 resolve 마다 만든 가짜가 `(경로 id, 모델)` 과 함께 쌓인다."""

    def __init__(self, *a, delay=0.0, **kw):
        super().__init__(*a, **kw)
        self.made: list = []
        self.delay = delay
        self.hold = None

    def _ask_fn(self, route, model, effort=None):
        cap = Capture(self.delay)
        cap.route_id, cap.model, cap.effort = route.id, model, effort
        if self.hold is not None and not self.made:     # 첫 실행기만 붙잡아 작업 스레드를 세운다
            cap.gate = self.hold
        self.made.append(cap)
        return cap


def make_runtime(tmp, *, environ=None, delay=0.0, select="claude.cli", status=None, disable=None) -> FakeRuntime:
    """설정 저장소·상태 캐시가 있는 가짜 연결 계층. `select` 는 활성 선택(None 이면 선택 없음), status 는 {경로: 상태 이름}."""
    st = SettingsStore(Path(tmp) / "settings.json", validators={"selection": selection.normalize})
    rt = FakeRuntime(st, None, cache_route=sv.cache_route, environ=environ if environ is not None else {},
                     runner=GuardRunner(), delay=delay)
    if select is not None:
        rt.select(select, None, st.snapshot()["rev"])
    for rid, state in (status or {}).items():
        rt.status.set(rid, RouteStatus(state))
    if disable:                      # 차단 스위치는 선택을 마친 뒤에 켠다(차단된 경로는 고를 수 없다)
        rt.environ = {**rt.environ, "WASK_DISABLE_ROUTES": disable}
    return rt


def ack_route(rt, route_id):
    """그 경로의 고지(위험·전송)를 지금 문안 버전으로 확인한 기록을 남긴다."""
    group, key = notices.notice_key(routes.get(route_id))
    rt.settings.set_ack(group, key, notices.current(group, key)["version"])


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
        self.assertIsNone(r["ctx_label"], "ctx 없는 질의에는 가정 캐릭터 표시가 없다")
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
        self.assert_rejected(ask_req(options={"route": 5}), "bad_query", "options.route")
        self.assert_rejected(ask_req(options={"route": "claude.cli", "model": 7}), "bad_query", "options.model")
        self.assert_rejected(ask_req(options={"model": "haiku"}), "bad_query", "options.model")
        self.assert_rejected(ask_req(options={"effort": "high"}), "bad_query", "options.effort")           # 깊이도 경로와 함께만
        self.assert_rejected(ask_req(options={"route": "claude.cli", "effort": 7}), "bad_query", "options.effort")
        e = self.assert_rejected(ask_req(options={"route": "no.such"}), "invalid", "options.route")
        self.assertEqual(e.status, 400)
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


class RouteTest(Base):
    """docs/36f 3.4·P-17·P-24, 36e A-17: 질의 단위 경로 지정(묶음 G6). 실제 `ConnectRuntime` 의 resolve·Gate·준비 상태에 가짜 실행기만 붙인다."""

    def make_routed(self, **rt_kw):
        self.rt = make_runtime(self.tmp, **rt_kw)
        svc = self.make(router=self.rt)
        self.svc = svc
        return svc

    def pinned(self, route, model=None, **kw):
        return ask_req(options={"route": route, "model": model, **kw})

    def assert_gate_rejected(self, req, code, status=409, field=None, **extra):
        before = (len(self.svc._recs), self.svc.jobs.qsize(), len(self.entrance.sessions()), self.cache.puts, self.cache.gets)
        with self.assertRaises(pg.PlaygroundError) as cm:
            self.entrance.submit(req)
        e = cm.exception
        self.assertEqual((e.code, e.status, e.field), (code, status, field))
        body = e.as_dict()
        for k, v in extra.items():
            self.assertEqual(body.get(k), v, body)
        self.assertTrue(body["message"])
        after = (len(self.svc._recs), self.svc.jobs.qsize(), len(self.entrance.sessions()), self.cache.puts, self.cache.gets)
        self.assertEqual(before, after, "거부된 질의가 기록·큐·세션·캐시에 흔적을 남겼다")
        self.assertEqual(self.rt.made, [], "거부된 질의가 실행기를 만들었다") if code == "setup_required" else None
        return e

    # ---------- 성공 ----------
    def test_pinned_claude_cli_runs_on_that_route_and_model(self):
        self.make_routed()
        r, rec = self.run_one(self.pinned("claude.cli", "sonnet"))
        self.assertEqual(rec["status"], "done")
        ran = [c for c in self.rt.made if c.calls]
        self.assertEqual([(c.route_id, c.model, len(c.calls)) for c in ran], [("claude.cli", "sonnet", 1)])
        self.assertEqual(self.ask.calls, [], "svc.ask_fn 은 불리지 않는다(경로 스냅샷의 실행 함수가 불린다)")

    def test_pinned_model_defaults_to_the_route_default(self):
        self.make_routed()
        self.run_one(self.pinned("claude.cli"))
        self.assertEqual([(c.route_id, c.model) for c in self.rt.made if c.calls], [("claude.cli", "haiku")])

    def test_unverified_route_is_reachable_by_pinning_without_dev_switch(self):
        """관문 전(selectable=False) 경로는 지정 질의로 쓸 수 있고(A-17), 활성 경로로는 고를 수 없다."""
        self.make_routed(status={"codex.cli": "logged_in"})
        ack_route(self.rt, "codex.cli")
        self.assertFalse(routes.selectable(routes.get("codex.cli")))
        self.assertEqual(self.rt.resolve("codex.cli").gate.passed, True)
        with self.assertRaises(selection.GateRejected) as cm:
            self.rt.select("codex.cli", None, self.rt.settings.snapshot()["rev"])
        self.assertEqual(cm.exception.result.reason, "not_eligible")
        r, rec = self.run_one(self.pinned("codex.cli"))
        self.assertEqual(rec["status"], "done")
        self.assertEqual([(c.route_id, c.model) for c in self.rt.made if c.calls], [("codex.cli", None)])

    def test_pinned_depth_is_validated_and_recorded_in_the_trace_summary(self):
        self.make_routed(status={"codex.cli": "logged_in"})
        ack_route(self.rt, "codex.cli")
        e = self.assert_gate_rejected(self.pinned("codex.cli", None, effort="max"), "invalid", 409, field="options.effort")
        self.assertEqual(e.as_dict()["message"], cerrors.API_MESSAGES["invalid"])
        r, rec = self.run_one(self.pinned("codex.cli", None, effort="high"))
        self.assertEqual(rec["status"], "done")
        self.assertEqual([c.effort for c in self.rt.made if c.calls], [None])                                  # 목록이 없어 깊이를 걸지 못한다: 덮어쓰지 않는다

    def test_unverified_route_with_dev_switch_env(self):
        from unittest import mock
        with mock.patch.dict(os.environ, {routes.DEV_UNGATED_ENV: "codex.cli"}):
            self.make_routed(status={"codex.cli": "logged_in"})
            ack_route(self.rt, "codex.cli")
            self.assertTrue(routes.selectable(routes.get("codex.cli")))
            r, rec = self.run_one(self.pinned("codex.cli"))
        self.assertEqual(rec["status"], "done")
        self.assertEqual([c.route_id for c in self.rt.made if c.calls], ["codex.cli"])

    def test_no_route_option_follows_active_selection_as_before(self):
        self.make_routed()
        r, rec = self.run_one()
        self.assertEqual(rec["status"], "done")
        self.assertEqual([(c.route_id, c.model) for c in self.rt.made if c.calls], [("claude.cli", "haiku")])
        self.assertEqual(len(self.rt.made), 1)

    # ---------- 거부 ----------
    def test_gate_rejections_use_connect_codes(self):
        self.make_routed(status={"codex.cli": "logged_in"})
        # 어댑터 없음(이 빌드의 claude.oauth)
        self.assertTrue(routes.adapter_missing("claude.oauth"))
        e = self.assert_gate_rejected(self.pinned("claude.oauth"), cerrors.ADAPTER_MISSING, route="claude.oauth")
        self.assertIn("어댑터", e.message)
        # 고지 미확인(codex 는 전송 고지가 필요하다)
        e = self.assert_gate_rejected(self.pinned("codex.cli"), "notice_required", route="codex.cli")
        self.assertEqual(e.extra["notice"]["group"], "transfer")
        self.assertEqual(e.extra["notice"]["version"], notices.current("transfer", "openai")["version"])
        ack_route(self.rt, "codex.cli")
        # 로그아웃·만료·미설치·버전
        for state, code in (("logged_out", cerrors.AUTH_REQUIRED), ("expired", cerrors.AUTH_REQUIRED),
                            ("not_installed", cerrors.CLI_MISSING), ("version_unsupported", cerrors.CLI_VERSION_UNSUPPORTED)):
            self.rt.status.set("codex.cli", RouteStatus(state))
            self.assert_gate_rejected(self.pinned("codex.cli"), code, route="codex.cli")
        self.rt.status.set("codex.cli", RouteStatus("logged_in"))
        self.run_one(self.pinned("codex.cli"))                      # 상태가 돌아오면 같은 경로가 통과한다

    def test_disabled_route_is_policy_blocked(self):
        self.make_routed(status={"codex.cli": "logged_in"}, disable="codex.cli")
        ack_route(self.rt, "codex.cli")
        self.assert_gate_rejected(self.pinned("codex.cli"), cerrors.POLICY_BLOCKED, route="codex.cli")

    def test_model_outside_catalog_is_invalid_409(self):
        self.make_routed()
        e = self.assert_gate_rejected(self.pinned("claude.cli", "gpt-9"), "invalid", field="options.model", route="claude.cli")
        self.assertNotIn("gpt-9", json.dumps(e.as_dict()))

    def test_unknown_route_is_400_invalid_and_model_needs_route(self):
        self.make_routed()
        self.assert_gate_rejected(self.pinned("no.such"), "invalid", status=400, field="options.route")
        self.assert_gate_rejected(ask_req(options={"model": "haiku"}), "bad_query", status=400, field="options.model")

    def test_pinning_without_a_connect_layer_is_refused(self):
        self.rt = FakeRuntime(None, None, cache_route=sv.cache_route, environ={}, runner=GuardRunner())
        svc = self.make()               # router 없음(가짜 실행기·헤드리스와 같다)
        self.svc = svc
        self.assert_gate_rejected(self.pinned("claude.cli"), "route_unsupported")
        _, rec = self.run_one()         # 지정하지 않은 질의는 그대로 된다
        self.assertEqual(rec["status"], "done")

    def test_setup_required_applies_to_pinned_and_unpinned_queries(self):
        self.make_routed(select=None)
        for req in (ask_req(), self.pinned("claude.cli")):
            e = self.assert_gate_rejected(req, "setup_required", reason="no_selection")
            self.assertEqual(e.status, 409)
        self.assertEqual(self.rt.made, [])
        # 선택이 있어도 그 경로가 준비 안 됨이면(로그아웃) 같은 코드
        self.rt.select("claude.cli", None, self.rt.settings.snapshot()["rev"])
        self.rt.status.set("claude.cli", RouteStatus("logged_out"))
        self.assert_gate_rejected(self.pinned("claude.cli"), "setup_required", reason="logged_out")
        self.rt.status.set("claude.cli", RouteStatus("logged_in"))
        self.run_one(self.pinned("claude.cli"))

    def test_rejection_error_bodies_carry_no_question_or_secrets(self):
        self.make_routed()
        for req, code in ((self.pinned("claude.oauth"), "adapter_missing"), (self.pinned("claude.cli", "x"), "invalid")):
            req["text"] = "비밀문장SENTINEL"
            e = self.assert_gate_rejected(req, code, field="options.model" if code == "invalid" else None)
            self.assertNotIn("SENTINEL", json.dumps(e.as_dict(), ensure_ascii=False))
            self.assertNotIn("SENTINEL", "\n".join(self.logs))

    # ---------- 캐시 0회 ----------
    def test_pinned_query_never_reads_or_writes_the_answer_cache(self):
        self.make_routed()
        _, seeded = self.run_one(ask_req(options={"cache_write": True}))        # 같은 서명(claude_cli|haiku)으로 먼저 저장한다
        self.assertEqual((seeded["status"], self.cache.puts), ("done", 1))
        gets0 = self.cache.gets
        _, rec = self.run_one(self.pinned("claude.cli", cache_read=True, cache_write=True))
        self.assertEqual(rec["status"], "done")
        self.assertFalse(rec.get("cached"), "지정 질의가 캐시 적중으로 끝났다")
        self.assertEqual(self.cache.puts, 1, "지정 질의가 답 캐시에 썼다")
        self.assertEqual(self.cache.gets, gets0, "지정 질의가 답 캐시를 읽었다")
        self.assertEqual(self.svc.stats["cache_hit"], 0)
        self.assertEqual(self.svc.cache_misses, 0, "읽지 않은 질의를 적중률 분모에 넣었다")
        self.assertEqual(len([c for c in self.rt.made if c.calls]), 2)

    # ---------- 접수 시점 고정 ----------
    def test_snapshot_is_taken_at_submit_not_at_run(self):
        self.make_routed()
        self.rt.hold = threading.Event()
        self.addCleanup(self.rt.hold.set)
        self.entrance.submit(ask_req("먼저"))           # 활성 선택(claude.cli|haiku)으로 접수, 곧 실행기에서 멈춘다
        held = self.rt.made[-1]
        self.assertTrue(held.started.wait(WAIT))
        r = self.entrance.submit(self.pinned("claude.cli"))     # 대기열에 들어간 지정 질의(모델 미지정 = 그때의 기본 haiku)
        pinned_cap = self.rt.made[-1]
        self.assertEqual((pinned_cap.route_id, pinned_cap.model), ("claude.cli", "haiku"))
        # 접수 뒤 설정이 바뀐다: 활성 모델 sonnet, 경로 상태 로그아웃
        self.rt.select("claude.cli", "sonnet", self.rt.settings.snapshot()["rev"])
        self.rt.status.set("claude.cli", RouteStatus("logged_out"))
        self.rt.hold.set()
        rec = self.entrance.wait(r["qid"], WAIT)
        self.assertEqual(rec["status"], "done", rec.get("err"))
        self.assertEqual(len(pinned_cap.calls), 1, "접수 때 고정한 실행기가 불리지 않았다")
        self.assertEqual([c.model for c in self.rt.made], ["haiku", "haiku"], "실행 때 다시 해석하면 sonnet 이 섞인다")
        self.assertEqual(self.svc._job_route(sv.Job("x", "s", {}, "k", 0, 0.0, route=None)).model, "sonnet")   # 대조: route 가 없는 Job 은 그때그때 잡는다

    # ---------- 추적·로그 ----------
    def test_trace_and_log_record_route_and_model_only(self):
        self.make_routed()
        r, _ = self.run_one(self.pinned("claude.cli", "sonnet"))
        t = self.entrance.tracer.get(r["qid"])
        self.assertEqual((t["prompt"]["route"], t["prompt"]["model"], t["prompt"]["pinned"]), ("claude.cli", "sonnet", True))
        self.assertTrue(any("경로 claude.cli|sonnet" in m for m in self.logs), self.logs)
        r2, _ = self.run_one()
        t2 = self.entrance.tracer.get(r2["qid"])
        self.assertEqual((t2["prompt"]["route"], t2["prompt"]["model"], t2["prompt"]["pinned"]), ("claude.cli", "haiku", False))

    # ---------- capabilities ----------
    def test_capabilities_connect_matches_provider_view(self):
        self.make_routed(status={"claude.cli": "logged_in", "codex.cli": "logged_out"})
        cap = pg.capabilities(self.svc)["connect"]
        view = self.rt.providers_view()
        self.assertEqual((cap["ready"], cap["setup"]), (view["ready"], view["setup"]))
        by_id = {x["id"]: x for x in cap["routes"]}
        self.assertEqual(list(by_id), [r["id"] for r in view["routes"]])
        ok_states = {"unknown", "logged_in", "expiring", "logging_in", "rate_limited"}
        for card in view["routes"]:
            want = card["status"]["state"] in ok_states and (card["notice"] is None or card["notice"]["acked"])
            self.assertEqual(by_id[card["id"]]["ready"], want, card["id"])
            self.assertEqual(by_id[card["id"]]["ready"], by_id[card["id"]]["reason"] is None)
        self.assertEqual(by_id["claude.oauth"]["reason"], cerrors.ADAPTER_MISSING)
        self.assertEqual(by_id["codex.cli"]["reason"], "notice_required")
        ack_route(self.rt, "codex.cli")
        self.assertEqual({x["id"]: x["reason"] for x in pg.capabilities(self.svc)["connect"]["routes"]}["codex.cli"], cerrors.AUTH_REQUIRED)

    def test_capabilities_without_connect_layer(self):
        self.make()
        self.assertIsNone(pg.capabilities(self.svc)["connect"])

    def test_capabilities_connect_not_ready_without_selection(self):
        self.make_routed(select=None)
        cap = pg.capabilities(self.svc)["connect"]
        self.assertEqual((cap["ready"], cap["setup"]), (False, {"needed": True, "reason": "no_selection"}))


class LocalBase(Base):
    LOCAL_CFG = {"command": "x", "args": ["--db", "d.sqlite"]}

    def make_local(self, **kw):
        local = types.SimpleNamespace(summary=lambda: {"present": True}, path=None, chain_names=lambda f: [])
        return self.make(local=local, local_mcp=dict(self.LOCAL_CFG, args=list(self.LOCAL_CFG["args"])),
                         wiki_mcp={"command": "y", "args": []}, **kw)


class BareQueryTest(LocalBase):
    """질의-답변 채팅(ctx 없음): 가정 캐릭터를 채우지 않는다. 하네스가 네 값을 필수로 받아 자리표시자(`pg.BARE`)를 쓴다."""

    def test_no_ctx_sends_placeholder_not_assumed_character(self):
        self.make()
        for req in (ask_req(), ask_req(ctx=None), ask_req(ctx={})):
            r, rec = self.run_one(req)
            self.assertEqual(rec["status"], "done")
            self.assertIsNone(r["ctx_label"])
            q = self.ask.calls[-1]["q"]
            self.assertEqual((q["race"], q["faction"], q["class"], q["level"]),
                             (pg.BARE["race"], pg.BARE["faction"], pg.BARE["class"], pg.BARE["level"]))
            self.assertEqual(q["meta"], {})
            prompt = cr.build_prompt(q)
            for word in ("Human", "Alliance", "WARRIOR", "얼라이언스", "가정"):
                self.assertNotIn(word, prompt)
            self.assertIn("[캐릭터] 종족 Unknown, 진영 Unknown, 직업 Unknown", prompt)
            self.assertIn("오그리마 경매장 어디야?", prompt)

    def test_placeholder_is_not_a_real_race_faction_or_class(self):
        self.assertNotIn(pg.BARE["faction"], sv.LOCAL_FACTIONS)
        self.assertEqual({pg.BARE["race"], pg.BARE["class"], pg.BARE["faction"]}, {"Unknown"})
        cr.validate_query({"intent": "ask", "text": "x", **pg.BARE})      # 하네스 검사를 지난다

    def test_explicit_ctx_is_unchanged(self):
        self.make()
        r, _ = self.run_one(ask_req(ctx={"race": "Orc", "faction": "Horde", "class": "SHAMAN", "level": 20, "zone": "듀로타"}))
        q = self.ask.calls[-1]["q"]
        self.assertEqual((q["race"], q["faction"], q["class"], q["level"], q["meta"]),
                         ("Orc", "Horde", "SHAMAN", 20, {"zone": "듀로타"}))
        self.assertTrue(r["ctx_label"].startswith(pg.CTX_LABEL_HEAD))
        self.assertIn("Orc", r["ctx_label"])
        r, _ = self.run_one(ask_req(ctx={"zone": "듀로타"}))          # 메타만 보낸 ctx 는 기존 규칙(빠진 캐릭터 값은 가정값)
        q = self.ask.calls[-1]["q"]
        self.assertEqual((q["race"], q["class"], q["level"]), ("Human", "WARRIOR", 60))
        self.assertTrue(r["ctx_label"].startswith(pg.CTX_LABEL_HEAD))

    def test_no_ctx_does_not_pin_local_db_tool_to_placeholder(self):
        svc = self.make_local()
        self.run_one()
        cfg = self.ask.calls[-1]["kw"]["local_mcp"]
        self.assertEqual((cfg["command"], cfg["args"]), ("x", ["--db", "d.sqlite"]))
        for flag in pg.PINNED_LOCAL_FLAGS:
            self.assertNotIn(flag, cfg["args"])
        self.assertEqual(svc.local_mcp["args"], ["--db", "d.sqlite"], "서비스의 설정 사본을 바꾸지 않는다")

    def test_explicit_ctx_pins_local_db_tool_as_before(self):
        self.make_local()
        self.run_one(ask_req(ctx={"race": "Orc", "faction": "Horde", "class": "SHAMAN", "level": 20}))
        args = self.ask.calls[-1]["kw"]["local_mcp"]["args"]
        for flag, val in (("--faction", "Horde"), ("--race", "Orc"), ("--class", "SHAMAN"), ("--level", "20")):
            self.assertEqual(args[args.index(flag) + 1], val, flag)

    def test_unpinned_keeps_other_arguments(self):
        cfg = {"command": "x", "env": {"A": "1"}, "args": ["--db", "d", "--race", "R", "--xp-cur", "3", "--level", "5", "--faction", "Horde"]}
        out = pg._unpinned(cfg)
        self.assertEqual(out, {"command": "x", "env": {"A": "1"}, "args": ["--db", "d", "--xp-cur", "3"]})
        self.assertEqual(len(cfg["args"]), 10)
        self.assertEqual(pg._unpinned(None), None)


class LocalDataOptionTest(LocalBase):
    """`options.local_data`(기본 true): 끄면 이 질의의 실행기 호출에 wowlocal 설정이 없다."""

    def test_default_on_passes_local_tool(self):
        self.make_local()
        r, _ = self.run_one()
        self.assertIn("local_mcp", self.ask.calls[-1]["kw"])
        self.assertTrue({t["name"]: t for t in r["tools"]}["wowlocal"]["active"])
        self.run_one(ask_req(options={"local_data": True}))
        self.assertIn("local_mcp", self.ask.calls[-1]["kw"])

    def test_off_removes_local_tool_only(self):
        self.make_local()
        r, rec = self.run_one(ask_req(options={"local_data": False}))
        self.assertEqual(rec["status"], "done")
        kw = self.ask.calls[-1]["kw"]
        self.assertNotIn("local_mcp", kw)
        self.assertIn("wiki_mcp", kw)
        self.assertIn("wowdb", kw)
        tools = {t["name"]: t for t in r["tools"]}
        self.assertFalse(tools["wowlocal"]["active"])
        self.assertEqual(tools["wowlocal"]["reason"], pg.LOCAL_DATA_OFF)
        self.assertTrue(tools["wowwiki"]["active"])
        self.assertTrue({t["name"]: t for t in pg.capabilities(self.svc)["tools"]}["wowlocal"]["active"], "서비스 전체 상태는 그대로")

    def test_off_with_explicit_ctx(self):
        self.make_local()
        self.run_one(ask_req(ctx={"race": "Orc", "level": 20}, options={"local_data": False}))
        self.assertNotIn("local_mcp", self.ask.calls[-1]["kw"])

    def test_off_applies_to_fast_and_deep_tiers(self):
        self.make_local(fast=True)
        self.run_one(ask_req(options={"local_data": False}))
        tiers = {c["kw"].get("tier") for c in self.ask.calls}
        # 가짜 실행기가 tier 를 이름 있는 인자로 받아 kw 에 없다: 호출 수로 두 단계가 모두 지났는지 본다
        self.assertGreaterEqual(len(self.ask.calls), 2, tiers)
        self.assertTrue(all("local_mcp" not in c["kw"] for c in self.ask.calls))
        self.run_one()
        self.assertTrue(all("local_mcp" in c["kw"] for c in self.ask.calls[-2:]))

    def test_off_in_trace_prompt_tools(self):
        self.make_local()
        r, _ = self.run_one(ask_req(options={"local_data": False}))
        tools = self.entrance.tracer.get(r["qid"])["prompt"]["tools"]
        self.assertNotIn("wowlocal", tools)
        self.assertIn("wowwiki", tools)
        r, _ = self.run_one()
        self.assertIn("wowlocal", self.entrance.tracer.get(r["qid"])["prompt"]["tools"])

    def test_off_never_touches_answer_cache(self):
        self.make_local()
        self.run_one(ask_req(options={"local_data": False, "cache_write": True, "cache_read": True}))
        self.assertEqual((self.cache.puts, self.cache.gets), (0, 0))
        self.run_one(ask_req(options={"cache_write": True, "cache_read": True}))
        self.assertGreater(self.cache.puts + self.cache.gets, 0, "켠 질의는 옵션대로 캐시를 쓴다")

    def test_off_without_local_db_is_harmless(self):
        self.make()
        r, rec = self.run_one(ask_req(options={"local_data": False}))
        self.assertEqual(rec["status"], "done")
        self.assertNotIn("local_mcp", self.ask.calls[-1]["kw"])

    def test_value_must_be_boolean(self):
        self.make()
        for v in ("false", 0, None, "", []):
            with self.subTest(v=v), self.assertRaises(pg.PlaygroundError) as cm:
                self.entrance.submit(ask_req(options={"local_data": v}))
            self.assertEqual((cm.exception.code, cm.exception.field, cm.exception.status),
                             ("bad_query", "options.local_data", 400))

    def test_capabilities_local_data_follows_wowlocal_state(self):
        svc = self.make()
        cap = pg.capabilities(svc)
        self.assertEqual(set(cap["local_data"]), {"present", "reason", "toggle"})
        self.assertEqual((cap["local_data"]["present"], cap["local_data"]["toggle"]), (False, True))
        self.assertIn("데이터 팩", cap["local_data"]["reason"])
        for k in ("executor", "connect", "game", "tools", "grounding", "limits"):
            self.assertIn(k, cap)

    def test_capabilities_local_data_present(self):
        svc = self.make_local()
        cap = pg.capabilities(svc)
        wl = {t["name"]: t for t in cap["tools"]}["wowlocal"]
        self.assertEqual(cap["local_data"], {"present": True, "reason": None, "toggle": True})
        self.assertEqual((cap["local_data"]["present"], cap["local_data"]["reason"] or ""), (wl["active"], wl["reason"]))


PID = "0a1b2c3d"                 # 시험용 합성 프로필 id(실제 계정·캐릭터와 무관)
QUEST_TITLE = "합성퀘스트제목SENTINEL"   # 프로필 레코드 값: 기록·응답·로그에 나오면 안 된다


def make_profiles(root: Path, pid: str = PID):
    """합성 프로필 하나가 든 실제 프로필 저장소(`ProfileLink(ProfileStore)`). 애드온 STATE 조각과 같은 형식으로 넣는다."""
    import wask.profiles as P
    store = P.ProfileStore(root)
    t = int(time.time())
    store.apply_part(pid, "quests", 1, t, 1, 1, f"101,5,0,합성지역,{QUEST_TITLE},목표")
    store.apply_part(pid, "money", 1, t, 1, 1, "12345")
    return sv.ProfileLink(store, root, module=P)


class ProfileOptionTest(LocalBase):
    """`options.profile`: 적재된 프로필을 애드온 질의와 같은 경로(`AskService.bind_profile`)로 싣는다."""

    def make_prof(self, **kw):
        self.prof_root = self.tmp / "data" / "profiles"
        self.link = make_profiles(self.prof_root)
        return self.make_local(profiles=self.link, **kw)

    def prof_req(self, pid=PID, **kw):
        opts = {"profile": pid, **kw.pop("options", {})}
        return ask_req(options=opts, **kw)

    def test_profile_attaches_state_like_addon_query(self):
        svc = self.make_prof()
        r, rec = self.run_one(self.prof_req())
        self.assertEqual(rec["status"], "done")
        call = self.ask.calls[-1]
        q, kw = call["q"], call["kw"]
        self.assertEqual(q["state_index"], self.link.index(PID))                       # 애드온 질의와 같은 목차
        self.assertTrue(q["state_index"])
        snap = self.tmp / "data" / pg.SNAPSHOT_DIR / r["qid"]
        self.assertEqual(kw["state_mcp"], sv.ProfileLink(object(), snap).state_mcp(PID))   # wowfstate 는 질의별 사본
        self.assertNotIn(str(self.prof_root), json.dumps(kw["state_mcp"]))
        largs = kw["local_mcp"]["args"]
        self.assertEqual(largs[largs.index("--profile") + 1], str(self.link.profile_path(PID)))   # wowlocal 은 실제 프로필을 읽기만
        self.assertEqual(svc.sid_pid[pg.SID_PREFIX + r["session"]], PID)
        self.assertTrue({t["name"]: t for t in r["tools"]}["wowfstate"]["active"])
        self.assertEqual(r["profile"], {"used": True, "id6": PID[:6]})
        self.assertEqual(svc.get_query(r["qid"])["profile"], {"used": True, "id6": PID[:6]})
        # 실행기에 가는 요청: 프롬프트에 저장 상태 목차, 허용 도구에 wowfstate
        prompt = cr.build_prompt(q)
        self.assertIn("[저장된 플레이어 정보]", prompt)
        argv = " ".join(cr.build_cmd(prompt, state_mcp=kw["state_mcp"], local_mcp=kw["local_mcp"]))
        self.assertIn("mcp__wowfstate__player_state", argv)

    def test_uses_the_service_bind_profile(self):
        """복제 구현이 아니라 애드온 질의(`on_q`)와 같은 메서드를 부르고, 갱신 요청(want)은 계산하지 않는다."""
        svc = self.make_prof()
        seen = []
        real = svc.bind_profile
        svc.bind_profile = lambda qid, pid, qi, **k: (seen.append((qid, pid, sorted(k), k.get("sv"))), real(qid, pid, qi, **k))[1]
        r, _ = self.run_one(self.prof_req())
        self.assertEqual(seen, [(r["qid"], PID, ["mcp_link"], None)])
        self.assertFalse((self.prof_root / f"{PID}.wants.json").exists())
        self.assertEqual(json.loads((self.prof_root / f"{PID}.json").read_text(encoding="utf-8"))["wants"], [])

    def test_without_profile_nothing_changes_and_session_pid_is_cleared(self):
        svc = self.make_prof()
        r, _ = self.run_one(self.prof_req())
        sid = pg.SID_PREFIX + r["session"]
        self.assertIn(sid, svc.sid_pid)
        r2, rec2 = self.run_one(ask_req(session=r["session"]))
        call = self.ask.calls[-1]
        self.assertNotIn("state_mcp", call["kw"])
        self.assertNotIn("state_index", call["q"])
        self.assertNotIn("--profile", call["kw"]["local_mcp"]["args"])
        self.assertNotIn(sid, svc.sid_pid)
        self.assertIsNone(r2["profile"])
        self.assertIsNone(svc.get_query(r2["qid"])["profile"])
        self.assertNotIn("profile", qhistory.persist_view(rec2))
        self.assertFalse({t["name"]: t for t in r2["tools"]}["wowfstate"]["active"])

    def test_rejections_are_classified_and_create_no_session(self):
        self.make_prof()
        bad = ("0A1B2C3D", "0a1b2c3", "0a1b2c3d0", "../../x", "0a1b2c3d.json", "..\\0a1b2c3d", "0a1b2c3d\n", "", 12345678, True, [PID])
        for v in bad:
            with self.subTest(v=v), self.assertRaises(pg.PlaygroundError) as cm:
                self.entrance.submit(self.prof_req(v))
            self.assertEqual((cm.exception.code, cm.exception.field, cm.exception.status), ("bad_query", "options.profile", 400))
        with self.assertRaises(pg.PlaygroundError) as cm:
            self.entrance.submit(self.prof_req("ffffffff"))
        self.assertEqual((cm.exception.code, cm.exception.field, cm.exception.status), ("profile_not_found", "options.profile", 400))
        self.assertEqual(self.entrance.sessions(), [])
        self.assertEqual(self.ask.calls, [])

    def test_no_profile_store_is_409(self):
        self.make_local()
        with self.assertRaises(pg.PlaygroundError) as cm:
            self.entrance.submit(self.prof_req())
        self.assertEqual((cm.exception.code, cm.exception.status), ("profile_unavailable", 409))
        cap = pg.capabilities(self.svc)
        self.assertEqual(cap["profile"], {"available": False, "reason": pg.PROFILE_NONE})
        self.assertEqual({t["name"]: t for t in cap["tools"]}["wowfstate"]["reason"], pg.PROFILE_NONE)

    def test_record_response_and_log_carry_no_state_values(self):
        svc = self.make_prof()
        r, rec = self.run_one(self.prof_req())
        idx = self.link.index(PID)
        persisted = json.dumps(qhistory.persist_view(rec), ensure_ascii=False)
        self.assertIn('"profile": {"used": true, "id6": "0a1b2c"}', persisted)
        blobs = {"persisted": persisted, "response": json.dumps(r, ensure_ascii=False),
                 "detail": json.dumps(svc.get_query(r["qid"]), ensure_ascii=False), "logs": "\n".join(map(str, self.logs))}
        for name, blob in blobs.items():
            with self.subTest(name=name):
                self.assertNotIn(QUEST_TITLE, blob)
                self.assertNotIn(PID, blob, "프로필 id 전체가 아니라 앞 6자리만")
                for line in idx:
                    self.assertNotIn(line, blob)
        self.assertTrue(any(f"프로필 {PID[:6]}" in str(x) for x in self.logs))

    def test_snapshot_keeps_model_writes_off_the_real_profile(self):
        """모델이 wowfstate 로 메모·갱신 요청을 써도 실제 프로필과 애드온 요청 파일은 그대로다. 사본은 쓰기 차단이 풀릴 때 지운다."""
        import wask.state_mcp as smcp
        self.make_prof()
        real = self.prof_root / f"{PID}.json"
        before = real.read_bytes()
        r, _ = self.run_one(self.prof_req())
        args = self.ask.calls[-1]["kw"]["state_mcp"]["args"]
        server = smcp.StateServer(Path(args[args.index("--profile") + 1]), Path(args[args.index("--wants") + 1]))
        self.assertIn("quests", server.player_state_index({}))
        self.assertIn(QUEST_TITLE, server.player_state({"category": "quests"}))      # 사본이 같은 상태를 읽는다
        server.remember({"note": "시험 메모"})
        server.request_state({"categories": ["bags"]})
        self.assertEqual(real.read_bytes(), before)
        self.assertFalse((self.prof_root / f"{PID}.wants.json").exists())
        snap = self.tmp / "data" / pg.SNAPSHOT_DIR / r["qid"]
        self.assertTrue(snap.is_dir())
        self.entrance._qids[r["qid"]]["final_t"] -= pg.GATE_GRACE_S + 1
        self.entrance.pending()
        self.assertFalse(snap.exists())

    def test_install_clears_stale_snapshots(self):
        stale = self.tmp / "data" / pg.SNAPSHOT_DIR / "PL0AAA-001"
        stale.mkdir(parents=True)
        (stale / f"{PID}.json").write_text("{}", encoding="utf-8")
        self.make_prof()
        self.assertFalse(stale.exists())

    def test_profile_queries_never_touch_answer_cache(self):
        self.make_prof()
        for intent in ("ask", "hunt"):
            req = self.prof_req(options={"cache_write": True, "cache_read": True})
            req["intent"] = intent
            if intent != "ask":
                req.pop("text")
            self.run_one(req)
        self.assertEqual((self.cache.puts, self.cache.gets), (0, 0))

    def test_capabilities_and_trace_summary(self):
        svc = self.make_prof()
        cap = pg.capabilities(svc)
        self.assertEqual(cap["profile"], {"available": True, "reason": None})
        fs = {t["name"]: t for t in cap["tools"]}["wowfstate"]
        self.assertEqual((fs["active"], fs["reason"]), (False, pg.PROFILE_PICK))
        r, _ = self.run_one(self.prof_req())
        self.assertEqual(self.entrance.tracer.get(r["qid"])["prompt"]["profile"], PID[:6])
        # 트레이스(메모리, 이 PC 화면)는 모델이 받은 프롬프트 앞부분을 그대로 보인다: 상태 목차 줄이 들어 있다(docs/36f 2.11)
        self.assertIn("[저장된 플레이어 정보]", self.entrance.tracer.get(r["qid"])["prompt"]["head"])
        self.assertIn("wowfstate", self.entrance.tracer.get(r["qid"])["prompt"]["tools"])
        r, _ = self.run_one()
        self.assertIsNone(self.entrance.tracer.get(r["qid"])["prompt"]["profile"])

    def test_executor_without_state_tool(self):
        """실행기가 state_mcp 를 받지 않으면 wowfstate 는 꺼진 채이고 상태 목차만 실린다(애드온 질의와 같다)."""
        seen = []

        def ask_fn(query, on_event=None, timeout=None, local_mcp=None, wiki_mcp=None, wowdb=True):
            seen.append(query)
            return sv.make_fake_ask(0, long=False)(query)

        self.prof_root = self.tmp / "data" / "profiles"
        self.link = make_profiles(self.prof_root)
        svc = self.make_local(profiles=self.link, ask_fn=ask_fn)
        fs = {t["name"]: t for t in pg.capabilities(svc)["tools"]}["wowfstate"]
        self.assertEqual(fs["reason"], pg.NOT_ACCEPTED)
        r, rec = self.run_one(self.prof_req())
        self.assertEqual(rec["status"], "done")
        self.assertFalse({t["name"]: t for t in r["tools"]}["wowfstate"]["active"])
        self.assertTrue(seen[-1]["state_index"])


class LocalToggleRequestTest(LocalBase):
    """로컬 DB 기본 켬과 playground 토글: 실행기 요청(허용 도구·MCP 설정)이 두 상태에서 다르다."""

    def test_on_and_off_change_the_executor_request(self):
        self.make_local()
        optional = [t for t in cr.LOCAL_TOOLS if t.rsplit("__", 1)[-1] in cr.OPTIONAL_LOCAL_TOOLS]
        self.assertTrue(optional, "선택 로컬 도구가 하나도 없다(local_mcp 소스 확인)")
        out = {}
        for on in (True, False):
            r, rec = self.run_one(ask_req(options={"local_data": on}))
            self.assertEqual(rec["status"], "done")
            kw = self.ask.calls[-1]["kw"]
            out[on] = (" ".join(cr.build_cmd(cr.build_prompt(self.ask.calls[-1]["q"]), local_mcp=kw.get("local_mcp"),
                                             wiki_mcp=kw.get("wiki_mcp"))), {t["name"]: t["active"] for t in r["tools"]}["wowlocal"])
        self.assertTrue(out[True][1])
        self.assertFalse(out[False][1])
        for t in optional + ["mcp__wowlocal__local_search"]:
            self.assertIn(t, out[True][0])
            self.assertNotIn(t, out[False][0])
        self.assertIn("mcp__wowwiki__", out[False][0])

    def test_default_service_has_local_on_and_absent_reason_is_shown(self):
        svc = self.make_local()
        self.assertEqual(pg.capabilities(svc)["local_data"], {"present": True, "reason": None, "toggle": True})
        r, _ = self.run_one()
        self.assertIn("local_mcp", self.ask.calls[-1]["kw"], "옵션 없이 보낸 질의도 로컬 DB 가 붙는다")
        self.assertTrue({t["name"]: t for t in r["tools"]}["wowlocal"]["active"])


class AnchorTest(unittest.TestCase):
    """docs/36f 5.3·6.5: 입구는 답 캐시 앵커에 닿지 않는다.
    기준 값은 G1 착수 때(main b7b7e7a + P5a)의 값이다. 36e B1 처럼 EPOCH_FILES 바이트를 의도해 바꾸는 묶음이 병합되면
    EPOCH_BASELINE 을 그 묶음의 값으로 한 곳에서 고친다(docs/36f 8절, 추가 조정 P-24)."""
    EPOCH_BASELINE = "2835013724b9"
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
        self.assertNotIn(pg.CTX_LABEL_HEAD, out)
        rc, out = self.main("ask", "--intent", "hunt", "--ctx", "level=20")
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
