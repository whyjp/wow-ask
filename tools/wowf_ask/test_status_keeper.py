"""경로 상태가 알 수 없음으로 방치되지 않게 하는 주기 확인(docs/36e 2.2절)과 게임 `SEL` 의 확인 중 표시(docs/36i, 계약 11 의 47·49절).

python -X utf8 -W ignore -m unittest test_status_keeper   (tools/wowf_ask 폴더에서. 벤더 CLI 실행 없음: 인증 공급자는 모두 가짜)"""
import inspect
import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import wask.addon_select as asel  # noqa: E402
from wask.connect import routes, runtime as rtm, status as stm  # noqa: E402
from wask.connect.status import BaseAuth, RouteStatus, StatusCache  # noqa: E402
from wask.settings_store import defaults  # noqa: E402
import test_connect as tc  # noqa: E402
import test_addon_select as tas  # noqa: E402

CLAUDE, CODEX, AGY, SIWC = "claude.cli", "codex.cli", "gemini.agy", "openai.siwc"
T0 = 1_800_000_000.0


def setUpModule():
    unittest.addModuleCleanup(tc.remove_spawn_guard)
    tc.install_spawn_guard()


def tearDownModule():
    assert not tc.SPAWNED, f"벤더 CLI 실행 시도: {tc.SPAWNED}"


class FakeAuth(BaseAuth):
    """상태 확인을 세는 가짜 공급자. out 은 돌려줄 상태(또는 호출 때마다 부르는 함수)."""
    auto_check = True

    def __init__(self, rid, clock, out="logged_in", busy=False):
        super().__init__(None)
        self.route_id, self.clock, self.out, self.busy = rid, clock, out, busy
        self.calls = 0

    def status(self):
        self.calls += 1
        out = self.out() if callable(self.out) else self.out
        return RouteStatus(out, checked_at=self.clock[0])

    def in_progress(self):
        return self.busy


class FakeAgy(FakeAuth):
    """`status()` 는 모델 호출이라 불리면 실패한다. `renew()` 만 허용(무료 읽기)."""
    auto_check = False

    def __init__(self, rid, clock, renew_out="logged_in"):
        super().__init__(rid, clock)
        self.renew_out, self.renews = renew_out, 0

    def status(self):
        raise AssertionError("agy status()(모델 호출)를 불렀다")

    def renew(self):
        self.renews += 1
        out = self.renew_out
        return None if out is None else RouteStatus(out, checked_at=self.clock[0])


def make(states=None, environ=None, agy_renew="logged_in", outs=None):
    """가짜 시계(clock[0]) + 실제 ConnectRuntime + 가짜 인증 공급자. states: {경로: 상태 또는 RouteStatus}."""
    tmp = tempfile.mkdtemp(prefix="wowf_keeper_")
    (Path(tmp) / "settings.json").write_text(json.dumps({**defaults(), "rev": 1, **tc.acked_doc(("transfer", "openai"), ("transfer", "google"))}), encoding="utf-8")
    clock = [T0]
    rt = tc.runtime(tc.store(tmp), environ=environ or {}, clock=lambda: clock[0])
    rt.usage.enabled = False
    outs = outs or {}
    for r in routes.ROUTES:
        rt._auth[r.id] = FakeAgy(r.id, clock, agy_renew) if r.id == AGY else FakeAuth(r.id, clock, outs.get(r.id, "logged_in"))
    for rid, st in (states or {}).items():
        rt.status.set(rid, st if isinstance(st, RouteStatus) else RouteStatus(st, checked_at=clock[0]))
    rt.clock_ref = clock
    return rt, clock


def auth(rt, rid):
    return rt._auth[rid]


class RefreshTest(unittest.TestCase):
    def test_interval_leaves_room_before_the_ttl(self):
        """한 간격 + 건너뛰는 신선 시간이 TTL 보다 작아야 로그인된 경로가 TTL 로 알 수 없음이 되기 전에 다시 확인된다."""
        self.assertLess(rtm.KEEPER_INTERVAL_S + rtm.KEEPER_SKIP_FRESH_S, stm.TTL_S)
        self.assertEqual(inspect.signature(rtm.ConnectRuntime.start_status_keeper).parameters["interval"].default, None)

    def test_ttl_expiry_is_recovered_by_a_refresh(self):
        rt, clock = make({CLAUDE: "logged_in"})
        clock[0] += stm.TTL_S + 1
        self.assertEqual(rt.route_status(CLAUDE).state, "unknown")          # 버그: 5분 뒤 로그인된 경로가 알 수 없음
        done = rt.refresh_statuses()
        self.assertIn(CLAUDE, done)
        self.assertEqual(rt.route_status(CLAUDE).state, "logged_in")
        card = next(c for c in rt.providers_view()["routes"] if c["id"] == CLAUDE)
        self.assertEqual(card["status"]["state"], "logged_in")     # 대시보드 카드도 같은 값

    def test_a_pass_every_interval_keeps_a_login_alive_across_many_ttls(self):
        rt, clock = make({CLAUDE: "logged_in"})
        for _ in range(8):                          # 40분(TTL 8번)을 간격마다 한 번씩
            clock[0] += rtm.KEEPER_INTERVAL_S
            self.assertEqual(rt.route_status(CLAUDE).state, "logged_in")       # 확인 직전에도 TTL 안이다
            rt.refresh_statuses()
        self.assertEqual(auth(rt, CLAUDE).calls, 8)

    def test_providers_view_stays_cache_only(self):
        rt, clock = make({CLAUDE: "logged_in"})
        clock[0] += stm.TTL_S + 1
        rt.providers_view()
        rt.state_summary()
        self.assertEqual(sum(a.calls for a in rt._auth.values() if isinstance(a, FakeAuth)), 0)      # 서브프로세스를 띄우지 않는다

    def test_minimum_interval_per_route_is_kept(self):
        rt, clock = make({CLAUDE: RouteStatus("unknown", checked_at=T0)}, outs={CLAUDE: "unknown"})
        rt.refresh_statuses()
        rt.refresh_statuses()
        clock[0] += 5
        rt.refresh_statuses()
        self.assertEqual(auth(rt, CLAUDE).calls, 1)               # 10초 안의 반복은 공급자를 다시 부르지 않는다
        clock[0] += stm.CHECK_MIN_INTERVAL_S + 1
        rt.refresh_statuses()
        self.assertEqual(auth(rt, CLAUDE).calls, 2)

    def test_recently_confirmed_routes_are_skipped(self):
        rt, clock = make({CLAUDE: "logged_in"})
        clock[0] += rtm.KEEPER_SKIP_FRESH_S - 1
        self.assertNotIn(CLAUDE, rt.refresh_statuses())
        clock[0] += 2
        self.assertIn(CLAUDE, rt.refresh_statuses())

    def test_check_does_not_clear_the_limit_hold_nor_list_models(self):
        """사용자의 `연결 확인`(check)과 달리 주기 확인은 한도 차단을 풀지 않고 모델 목록을 받지 않는다."""
        src = inspect.getsource(rtm.ConnectRuntime.refresh_statuses)
        for banned in ("limit_hold", "_refresh_models", "force=True", "self.check("):
            self.assertNotIn(banned, src, banned)

    def test_rate_limited_route_is_not_overwritten(self):
        lim = RouteStatus("rate_limited", checked_at=T0, reason="quota_exhausted", message="한도 도달", resets_at=int(T0) + 3600)
        rt, clock = make({CODEX: lim})
        clock[0] += stm.TTL_S + 1                    # TTL 은 지났지만 리셋 시각 전이다: 한도 상태가 유지된다
        self.assertEqual(rt.route_status(CODEX).state, "rate_limited")
        self.assertNotIn(CODEX, rt.refresh_statuses())
        self.assertEqual(auth(rt, CODEX).calls, 0)
        self.assertEqual(rt.route_status(CODEX).resets_at, int(T0) + 3600)
        clock[0] += 3600                             # 리셋이 지나면 알 수 없음이 되어 다시 확인한다
        self.assertIn(CODEX, rt.refresh_statuses())
        self.assertEqual(rt.route_status(CODEX).state, "logged_in")

    def test_logging_in_and_in_progress_routes_are_skipped(self):
        rt, clock = make({CLAUDE: RouteStatus("logging_in", checked_at=T0), CODEX: RouteStatus("unknown", checked_at=T0 - 999)})
        auth(rt, CODEX).busy = True                  # 상태는 알 수 없음이지만 로그인 흐름이 진행 중
        clock[0] += stm.TTL_S + 1
        done = rt.refresh_statuses()
        self.assertNotIn(CLAUDE, done)
        self.assertNotIn(CODEX, done)
        self.assertEqual((auth(rt, CLAUDE).calls, auth(rt, CODEX).calls), (0, 0))

    def test_disabled_and_adapterless_routes_are_skipped(self):
        rt, clock = make({CLAUDE: RouteStatus("unknown", checked_at=T0 - 999), CODEX: RouteStatus("unknown", checked_at=T0 - 999)},
                         environ={"WASK_DISABLE_ROUTES": CODEX})
        done = rt.refresh_statuses()
        self.assertIn(CLAUDE, done)
        self.assertNotIn(CODEX, done)                # 사용자가 끈 경로
        missing = [r.id for r in routes.ROUTES if routes.adapter_missing(r.id)]
        self.assertTrue(missing)
        for rid in missing:                          # 이 빌드에 어댑터가 없는 경로
            self.assertNotIn(rid, done)
            self.assertEqual(auth(rt, rid).calls, 0)

    def test_fake_mode_never_refreshes(self):
        rt, clock = make({CLAUDE: RouteStatus("unknown", checked_at=T0 - 999)})
        rt.fake_ask = lambda *a, **k: None
        self.assertEqual(rt.refresh_statuses(), [])
        self.assertFalse(rt.status_pending(CLAUDE))
        self.assertEqual(auth(rt, CLAUDE).calls, 0)

    def test_one_pass_at_a_time(self):
        rt, clock = make({CLAUDE: RouteStatus("unknown", checked_at=T0 - 999)})
        inner = []
        a = auth(rt, CLAUDE)
        a.out = lambda: (inner.append(rt.refresh_statuses()), "logged_in")[1]       # 확인 도중 다시 부르면 바로 빈 목록
        rt.refresh_statuses()
        self.assertEqual(inner, [[]])

    def test_a_failing_provider_does_not_stop_the_others(self):
        rt, clock = make({CLAUDE: RouteStatus("unknown", checked_at=T0 - 999), CODEX: RouteStatus("unknown", checked_at=T0 - 999)})

        def boom():
            raise RuntimeError("x")
        auth(rt, CLAUDE).out = boom
        done = rt.refresh_statuses()
        self.assertEqual(rt.status.get(CLAUDE).state, "unknown")
        self.assertIn(CODEX, done)
        self.assertEqual(rt.status.get(CODEX).state, "logged_in")


class AgyTest(unittest.TestCase):
    """agy 의 `status()` 는 모델 호출 1회라 시작·주기로 부르지 않는다(A-21). 이미 연결 확인된 경로만 `renew()`(무료 읽기)로 이어 둔다."""

    def test_startup_check_skips_agy_by_attribute(self):
        rt, clock = make()
        rt.start_background_checks().join(5)
        self.assertEqual(auth(rt, AGY).renews, 1)                 # 모델 호출(status)이 아니라 무료 읽기만
        self.assertEqual(auth(rt, CLAUDE).calls, 1)
        self.assertEqual(rt.status.peek(AGY).state, "logged_in")

    def test_a_linked_agy_is_renewed_before_and_after_the_ttl(self):
        rt, clock = make({AGY: "logged_in"})
        clock[0] += rtm.KEEPER_INTERVAL_S
        self.assertIn(AGY, rt.refresh_statuses())
        self.assertEqual(auth(rt, AGY).renews, 1)
        self.assertEqual(rt.route_status(AGY).state, "logged_in")
        clock[0] += stm.TTL_S + 1                    # 한 번 놓쳐 TTL 이 지나도 마지막이 연결 확인이었으면 다시 이어 둔다
        self.assertEqual(rt.route_status(AGY).state, "unknown")
        self.assertIn(AGY, rt.refresh_statuses())
        self.assertEqual(rt.route_status(AGY).state, "logged_in")

    def test_agy_is_not_probed_when_logged_out_or_blocked(self):
        for st in ("logged_out", "not_installed", "policy_blocked"):
            rt, clock = make({AGY: st})
            clock[0] += rtm.KEEPER_INTERVAL_S
            self.assertNotIn(AGY, rt.refresh_statuses(), st)
            self.assertEqual(auth(rt, AGY).renews, 0, st)

    def test_unknown_agy_is_probed_by_the_free_read_after_a_restart(self):
        """서비스를 다시 켠 직후(캐시 없음·알 수 없음)에도 무료 읽기로 연결을 되살린다. 모델 호출은 하지 않는다."""
        for st in (None, "unknown"):
            rt, clock = make({AGY: st} if st else {})
            clock[0] += rtm.KEEPER_INTERVAL_S
            self.assertIn(AGY, rt.refresh_statuses(), st)
            self.assertEqual(auth(rt, AGY).renews, 1, st)
            self.assertEqual(rt.route_status(AGY).state, "logged_in", st)

    def test_unknown_agy_that_is_not_linked_stops_counting_as_checking(self):
        """읽어 봤는데 연결이 아니면 확인한 것으로 적는다(확인 중으로 영영 남아 로그인 안내를 막지 않는다)."""
        rt, clock = make({}, agy_renew=None)
        clock[0] += rtm.KEEPER_INTERVAL_S
        self.assertTrue(rt.status_pending(AGY))
        self.assertNotIn(AGY, rt.refresh_statuses())
        self.assertEqual(rt.route_status(AGY).state, "unknown")
        self.assertFalse(rt.status_pending(AGY))

    def test_failed_renewal_leaves_the_state_alone(self):
        rt, clock = make({AGY: "logged_in"}, agy_renew=None)
        clock[0] += rtm.KEEPER_INTERVAL_S
        self.assertNotIn(AGY, rt.refresh_statuses())
        self.assertEqual(rt.status.peek(AGY).checked_at, T0)         # 쓰지 않았다

    def test_auth_contract(self):
        from wask.connect.agy_auth import AgyAuth
        self.assertIs(AgyAuth.auto_check, False)
        self.assertTrue(BaseAuth.auto_check)
        self.assertIsNone(BaseAuth.renew(BaseAuth(None)))
        for rid, mod in ((CLAUDE, "claude_cli_auth"), (CODEX, "codex_auth"), (SIWC, "siwc_auth")):
            cls = rtm._load(routes.get(rid).auth_impl)
            self.assertTrue(cls.auto_check, rid)

    def test_agy_renew_uses_the_free_read_and_never_status(self):
        from unittest import mock
        from wask.connect.agy_auth import AgyAuth
        a = AgyAuth(stm.AuthContext(clock=lambda: T0))
        with mock.patch.object(AgyAuth, "status", side_effect=AssertionError("모델 호출")), \
                mock.patch.object(AgyAuth, "_confirm_status", return_value=RouteStatus("logged_in", checked_at=T0)) as c:
            self.assertEqual(a.renew().state, "logged_in")
            self.assertEqual(c.call_count, 1)
        for bad in (None, RouteStatus("unknown", checked_at=T0)):          # 실패·차단·확인 안 됨: 상태를 쓰지 않는다
            with mock.patch.object(AgyAuth, "_confirm_status", return_value=bad):
                self.assertIsNone(a.renew())


class KeeperThreadTest(unittest.TestCase):
    def test_keeper_runs_periodically_and_stops_with_the_event(self):
        rt, clock = make({CLAUDE: RouteStatus("unknown", checked_at=T0 - 999)}, outs={CLAUDE: "unknown"})
        stop = threading.Event()
        calls = []
        orig = rt.refresh_statuses
        rt.refresh_statuses = lambda *a, **k: (calls.append(1), orig(*a, **k))[1]
        t = rt.start_status_keeper(stop, interval=0.02)
        deadline = time.monotonic() + 3
        while len(calls) < 3 and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertGreaterEqual(len(calls), 3)
        self.assertTrue(t.daemon)
        stop.set()
        t.join(2)
        self.assertFalse(t.is_alive())
        n = len(calls)
        time.sleep(0.1)
        self.assertEqual(len(calls), n)

    def test_keeper_waits_one_interval_before_the_first_pass(self):
        rt, clock = make({CLAUDE: RouteStatus("unknown", checked_at=T0 - 999)})
        stop = threading.Event()
        t = rt.start_status_keeper(stop, interval=30)
        time.sleep(0.15)
        self.assertEqual(auth(rt, CLAUDE).calls, 0)               # 서비스 시작 때의 한 번은 start_background_checks 가 한다
        stop.set()
        t.join(2)
        self.assertFalse(t.is_alive())

    def test_keeper_survives_a_failing_pass(self):
        rt, clock = make()
        stop = threading.Event()
        n = []

        def boom(*a, **k):
            n.append(1)
            raise RuntimeError("x")
        rt.refresh_statuses = boom
        t = rt.start_status_keeper(stop, interval=0.01)
        deadline = time.monotonic() + 3
        while len(n) < 3 and time.monotonic() < deadline:
            time.sleep(0.01)
        stop.set()
        t.join(2)
        self.assertGreaterEqual(len(n), 3)

    def test_service_main_wires_the_keeper_to_the_stop_event(self):
        import wask.service as sv
        src = inspect.getsource(sv._serve)
        self.assertIn("start_status_keeper(svc.stop_event)", src)
        self.assertIn("start_background_checks()", src)


class PendingTest(unittest.TestCase):
    def test_pending_means_unknown_and_not_freshly_checked(self):
        rt, clock = make()
        self.assertTrue(rt.status_pending(CLAUDE))                               # 확인한 적 없음
        rt.status.set(CLAUDE, RouteStatus("unknown", checked_at=T0))
        self.assertFalse(rt.status_pending(CLAUDE))                              # 방금 확인했는데 알 수 없음 = 확정(로그인 안내를 막지 않는다)
        clock[0] += stm.TTL_S + 1
        self.assertTrue(rt.status_pending(CLAUDE))                               # TTL 이 지나 낡은 알 수 없음
        for st in ("logged_in", "logged_out", "not_installed", "expired", "policy_blocked"):
            rt.status.set(CLAUDE, RouteStatus(st, checked_at=clock[0]))
            self.assertFalse(rt.status_pending(CLAUDE), st)

    def test_pending_excludes_disabled_adapterless_and_unrenewable(self):
        rt, clock = make(environ={"WASK_DISABLE_ROUTES": CODEX})
        self.assertFalse(rt.status_pending(CODEX))
        for r in routes.ROUTES:
            if routes.adapter_missing(r.id):
                self.assertFalse(rt.status_pending(r.id), r.id)
        self.assertTrue(rt.status_pending(AGY))                                   # agy: 확인한 적이 없으면 무료 읽기로 확인한다(서비스를 다시 켠 직후)
        rt.status.set(AGY, RouteStatus("logged_out", checked_at=T0))
        self.assertFalse(rt.status_pending(AGY))                                  # 로그아웃으로 확인된 agy 는 서비스가 다시 읽지 않는다
        rt.status.set(AGY, RouteStatus("logged_in", checked_at=T0))
        clock[0] += stm.TTL_S + 1
        self.assertTrue(rt.status_pending(AGY))                                   # 이어 둘 수 있었던 연결이 낡았다
        self.assertFalse(rt.status_pending("nope.none"))

    def test_kick_checks_only_pending_routes_in_the_background(self):
        rt, clock = make({CLAUDE: RouteStatus("unknown", checked_at=T0 - 999), CODEX: "logged_in"})
        t = rt.kick_pending()
        self.assertIsNotNone(t)
        t.join(5)
        self.assertEqual(auth(rt, CLAUDE).calls, 1)
        self.assertEqual(auth(rt, CODEX).calls, 0)                                # 이미 확인된 경로는 부르지 않는다
        self.assertEqual(rt.status.get(CLAUDE).state, "logged_in")

    def test_kick_does_nothing_when_nothing_is_pending(self):
        rt, clock = make({r.id: RouteStatus("logged_out", checked_at=T0) for r in routes.ROUTES if not routes.adapter_missing(r.id)})
        self.assertIsNone(rt.kick_pending())


def sel_make(states, **kw):
    """addon_select 처리기 + 가짜 공급자 런타임. states: {경로: RouteStatus}."""
    rt, h = tas.make(states={})
    clock = [T0]
    rt.clock = lambda: clock[0]
    rt.status.clock = rt.clock
    for r in routes.ROUTES:
        rt._auth[r.id] = FakeAgy(r.id, clock) if r.id == AGY else FakeAuth(r.id, clock, "unknown")
    for rid, st in states.items():
        rt.status.set(rid, st)
    h.clock = rt.clock
    return rt, h, clock


class SelTest(unittest.TestCase):
    def base_states(self, **over):
        st = {CLAUDE: RouteStatus("logged_out", checked_at=T0), CODEX: RouteStatus("logged_out", checked_at=T0),
              AGY: RouteStatus("logged_out", checked_at=T0), SIWC: RouteStatus("logged_out", checked_at=T0)}
        st.update(over)
        return st

    def test_stale_unknown_is_checking_not_unlinked(self):
        rt, h, clock = sel_make(self.base_states(**{CLAUDE: RouteStatus("unknown", checked_at=T0 - 999)}))
        rec = tas.get(h)
        r = tas.row(rec, CLAUDE)
        self.assertEqual((r.get("ok"), r["why"]), (None, "checking"))             # "연결이 풀렸습니다" 가 아니다
        self.assertEqual(rec["chk"], 1)
        self.assertEqual([x["id"] for x in rec["routes"]], [CLAUDE])

    def test_pending_non_active_route_counts_without_a_row(self):
        rt, h, clock = sel_make(self.base_states(**{CODEX: RouteStatus("unknown")}))
        rec = tas.get(h)
        self.assertEqual(rec["chk"], 1)
        self.assertIsNone(tas.row(rec, CODEX))                                    # 고를 수 있는 행이 아니라서 목록에는 없다
        self.assertEqual(tas.row(rec, CLAUDE)["why"], "unlinked")                 # 활성 구독은 확정적으로 로그아웃

    def test_definite_logout_has_no_chk_and_stays_unlinked(self):
        rt, h, clock = sel_make(self.base_states())
        rec = tas.get(h)
        self.assertNotIn("chk", rec)
        self.assertEqual(tas.row(rec, CLAUDE)["why"], "unlinked")

    def test_fresh_unknown_is_definite(self):
        """방금 확인했는데 알 수 없음이 나온 경로는 확인 중이 아니다: 어디에도 로그인하지 않은 사용자의 안내를 막지 않는다."""
        rt, h, clock = sel_make(self.base_states(**{CLAUDE: RouteStatus("unknown", checked_at=T0)}))
        rec = tas.get(h)
        self.assertNotIn("chk", rec)
        self.assertEqual(tas.row(rec, CLAUDE)["why"], "unlinked")

    def test_never_checked_agy_is_pending_until_the_free_read_answers(self):
        rt, h, clock = sel_make(self.base_states(**{AGY: RouteStatus("unknown")}))
        self.assertEqual(tas.get(h)["chk"], 1)

    def test_get_kicks_a_background_check_set_does_not(self):
        rt, h, clock = sel_make(self.base_states(**{CLAUDE: RouteStatus("unknown", checked_at=T0 - 999)}))
        kicks = []
        rt.kick_pending = lambda: kicks.append(1)
        tas.get(h)
        self.assertEqual(kicks, [1])
        tas.put(h, CODEX, "light", n=2)
        self.assertEqual(kicks, [1])
        rt2, h2, _ = sel_make(self.base_states())
        k2 = []
        rt2.kick_pending = lambda: k2.append(1)
        tas.get(h2)
        self.assertEqual(k2, [])                                                  # 확인 중인 경로가 없으면 걸지 않는다

    def test_next_get_is_accurate_after_the_kick(self):
        rt, h, clock = sel_make(self.base_states(**{CLAUDE: RouteStatus("unknown", checked_at=T0 - 999)}))
        auth(rt, CLAUDE).out = "logged_in"
        self.assertEqual(tas.get(h)["chk"], 1)
        for t in list(threading.enumerate()):
            if t.name == "wask-connect-status-kick":
                t.join(5)
        rec = tas.get(h, 2)
        self.assertNotIn("chk", rec)
        self.assertTrue(tas.row(rec, CLAUDE)["ok"])

    def test_record_stays_within_the_allowed_keys_and_size(self):
        rt, h, clock = sel_make(self.base_states(**{CLAUDE: RouteStatus("unknown", checked_at=T0 - 999)}))
        rec = tas.get(h)
        self.assertLessEqual(set(rec), {"status", "qid", "v", "t", "op", "res", "why", "rev", "route", "tier", "routes", "usage", "chk"})
        self.assertEqual(rec["v"], 1)
        self.assertIsInstance(rec["chk"], int)
        self.assertLessEqual(rec["chk"], asel.ROUTES_MAX)

    def test_set_is_still_refused_for_an_unconfirmed_route(self):
        rt, h, clock = sel_make(self.base_states(**{CODEX: RouteStatus("unknown", checked_at=T0 - 999)}))
        rec = tas.put(h, CODEX, "light")
        self.assertEqual((rec["res"], rec["why"]), ("rejected", "not_linked"))


class FakeCollector:
    kind = "command"

    def __init__(self, windows):
        self.windows, self.calls = windows, 0

    def collect(self):
        self.calls += 1
        return self.windows


def win(wid, pct, resets):
    return {"id": wid, "used_pct": pct, "resets_at": resets, "status": "ok", "scope": None}


class UsageTest(unittest.TestCase):
    """같은 뿌리의 `not_ready`: 상태 캐시가 TTL 로 unknown 이 되면 사용량도 `not_ready` 가 된다. 상태 복구가 사용량을 되살린다."""

    def hub(self, states, collectors=None):
        rt, clock = make(states)
        rt.usage.enabled = True
        rt.usage.collectors.update({CODEX: FakeCollector([]), AGY: FakeCollector([])})      # 실제 수집기(벤더 CLI)는 쓰지 않는다
        rt.usage.collectors.update(collectors or {})
        rt.usage._start = lambda route: rt.usage._run(route)          # 백그라운드 스레드 대신 그 자리에서(시험)
        return rt, clock

    def test_claude_event_value_comes_back_after_status_recovery(self):
        rt, clock = self.hub({CLAUDE: "logged_in"})
        rt.usage.feed_event(CLAUDE, [win("5h", 42, int(T0) + 7200)])
        self.assertEqual((rt.usage.view(CLAUDE)["state"], rt.usage.view(CLAUDE)["pct"]), ("ok", 42))
        clock[0] += stm.TTL_S + 1
        self.assertEqual(rt.usage.view(CLAUDE)["state"], "not_ready")        # 버그: 값은 저장돼 있는데 준비 안 됨으로 숨는다
        rt.refresh_statuses()
        v = rt.usage.view(CLAUDE)
        self.assertEqual((v["state"], v["pct"]), ("ok", 42))

    def test_claude_before_the_first_query_is_empty_not_not_ready(self):
        """claude.cli 의 사용량은 질의 중 rate_limit_event 로만 들어온다: 연결이 확인된 뒤 첫 질의 전에는 값이 없는 것이 정상(`empty`)."""
        rt, clock = self.hub({CLAUDE: "logged_in"})
        clock[0] += stm.TTL_S + 1
        self.assertEqual(rt.usage.view(CLAUDE)["state"], "not_ready")
        rt.refresh_statuses()
        v = rt.usage.view(CLAUDE)
        self.assertEqual((v["state"], v["as_of"], v["source"]), ("empty", None, "none"))

    def test_command_routes_fill_after_the_status_recovers(self):
        for rid, wins in ((CODEX, [win("5h", 10, int(T0) + 9000)]), (AGY, [win("5h", 30, int(T0) + 9000)])):
            col = FakeCollector(wins)
            rt, clock = self.hub({rid: "logged_in"}, {rid: col})
            rt.select(rid, "light", rt._doc()["rev"], refresh=False)
            clock[0] += stm.TTL_S + 1
            self.assertEqual(rt.usage.view(rid)["state"], "not_ready", rid)
            self.assertFalse(rt.usage.refresh_async(rid), rid)               # 준비 전에는 수집하지 않는다
            self.assertEqual(col.calls, 0)
            rt.refresh_statuses()                                             # 상태 복구(agy 는 renew)
            self.assertEqual(rt.status.get(rid).state, "logged_in", rid)
            self.assertEqual(col.calls, 1, rid)                               # 활성 경로의 수집이 걸렸다
            v = rt.usage.view(rid)
            self.assertEqual((v["state"], v["pct"], v["source"]), ("ok", wins[0]["used_pct"], "command"), rid)

    def test_usage_is_not_collected_for_a_route_that_is_not_active(self):
        col = FakeCollector([win("5h", 10, int(T0) + 9000)])
        rt, clock = self.hub({CODEX: "logged_in"}, {CODEX: col})          # 활성은 기본(claude.cli)
        clock[0] += rtm.KEEPER_INTERVAL_S
        rt.refresh_statuses()
        self.assertEqual(col.calls, 0)

    def test_usage_collection_keeps_its_own_minimum_gap(self):
        col = FakeCollector([win("5h", 10, int(T0) + 9000)])
        rt, clock = self.hub({CLAUDE: "logged_in"}, {CLAUDE: col})
        col.kind = "command"                                                  # 활성 경로(claude.cli)를 명령형으로 흉내
        rt.refresh_statuses()
        rt.refresh_statuses()
        clock[0] += 100
        rt.refresh_statuses()
        self.assertEqual(col.calls, 1)                                        # 300초 최소 간격은 허브가 지킨다

    def test_disabled_usage_never_collects(self):
        col = FakeCollector([win("5h", 10, int(T0) + 9000)])
        rt, clock = self.hub({CLAUDE: "logged_in"}, {CLAUDE: col})
        rt.usage.enabled = False
        rt.refresh_statuses()
        self.assertEqual(col.calls, 0)


class DocTest(unittest.TestCase):
    def test_docs_describe_the_current_state(self):
        root = HERE.parent.parent / "docs"
        text = (root / "36e-default-login-impl.md").read_text(encoding="utf-8")
        self.assertIn("start_status_keeper", text)
        self.assertIn("renew()", text)
        c11 = (root / "11-mvp-contract.md").read_text(encoding="utf-8")
        self.assertIn("`chk`", c11)
        self.assertIn("checking", c11)


if __name__ == "__main__":
    unittest.main()
