"""게임 안 구독·모델 선택(docs/36i, 계약 11 의 47절): SEL 프레임, 응답 레코드(status="sel"), 읽기·쓰기, 거부 사유, 감사, 빈도 제한, 비밀 미노출.

python -X utf8 -m unittest test_addon_select   (tools/wowf_ask 폴더에서. 게임·벤더 CLI 실행·로그인·모델 호출 없음: 런타임은 가짜 상태 캐시, 슬롯은 임시 폴더)
"""
import os as _os_agy
_os_agy.environ.setdefault("WASK_ENABLE_AGY", "1")   # agy 경로는 기본 꺼짐(routes.OPT_IN). 시험은 켠 상태에서 돈다
import inspect
import json
import os
import re
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import wask.addon_select as asel  # noqa: E402
import wask.service as sv  # noqa: E402
import wask.slots as sl  # noqa: E402
import wask.wask_paths as wask_paths  # noqa: E402
from wask import audit_log  # noqa: E402
from wask.audit_log import AuditLog  # noqa: E402
from wask.connect import models, routes, selection  # noqa: E402
from wask.connect.status import RouteStatus  # noqa: E402
from wask.settings_store import RevConflict, defaults  # noqa: E402
import test_connect as tc  # noqa: E402
import test_service as ts_  # noqa: E402

SID = "AbCd1234"
GOLDEN_DIR = wask_paths.DEV_REPO / "dev" / "WowAsk" / "tests" / "golden"
GOLDEN_GET = GOLDEN_DIR / "sel_get.slot.txt"
GOLDEN_SET = GOLDEN_DIR / "sel_set_rejected.slot.txt"
GOLDEN_FRAME = GOLDEN_DIR / "sel_frames.txt"
TIER_IDS = [m.id for m in models.models_for("codex.cli")]


def setUpModule():
    unittest.addModuleCleanup(tc.remove_spawn_guard)
    tc.install_spawn_guard()


def tearDownModule():
    assert not tc.SPAWNED, f"벤더 CLI 실행 시도: {tc.SPAWNED}"


class Writer:
    """슬롯 쓰기 대역: (start, count, record) 를 모은다."""

    def __init__(self, fail=False):
        self.calls, self.fail = [], fail

    def __call__(self, start, count, rec):
        self.calls.append((start, count, rec))
        return ([], []) if self.fail else (list(range(start, start + count)), [])

    @property
    def last(self):
        return self.calls[-1][2]


def make(acked=(("transfer", "openai"), ("transfer", "google")), states=None, environ=None, **rt_kw):
    """실제 ConnectRuntime(가짜 상태 캐시·가짜 모델 목록) + 처리기. states: {경로: 상태 코드}."""
    tmp = tempfile.mkdtemp(prefix="wowf_sel_")
    if acked:      # 고지 확인은 설정 파일에 미리 둔다(게임 채널에는 ack 를 쓰는 길이 없다)
        (Path(tmp) / "settings.json").write_text(json.dumps({**defaults(), "rev": 1, **tc.acked_doc(*acked)}), encoding="utf-8")
    st = tc.store(tmp)
    rt = tc.runtime(st, environ=environ or {}, **rt_kw)
    rt.usage.enabled = False
    for rid, state in (states or {"claude.cli": "logged_in", "codex.cli": "logged_in"}).items():
        rt.status.set(rid, RouteStatus(state))
    audit = AuditLog(Path(tmp) / "audit.jsonl")
    clock = [1_800_000_000.0]
    w = Writer()
    h = asel.AddonSelect(rt, w, audit=audit, clock=lambda: clock[0])
    h.tmp, h.w, h.t, h.audit_path = tmp, w, clock, Path(tmp) / "audit.jsonl"
    return rt, h


def get(h, n=1, slot=5, sid=SID):
    return h.on_sel(sid, {"sq": f"{sid}-s{n}", "slot": str(slot), "op": "get"}, sid)


def put(h, rid, tr=None, n=1, slot=5, sid=SID):
    """set 프레임. 애드온은 그 구독의 기억된 단계를 tr 로 되돌려 보낸다(tr=None 이면 필드를 뺀다: tr 없는 프레임도 받는다)."""
    payload = {"sq": f"{sid}-s{n}", "slot": str(slot), "op": "set", "rt": rid}
    if tr is not None:
        payload["tr"] = tr
    return h.on_sel(sid, payload, sid)


def row(rec, rid):
    return next((r for r in rec["routes"] if r["id"] == rid), None)


class FrameTest(unittest.TestCase):
    def test_frame_golden(self):
        """애드온이 보내는 SEL 줄의 실제 모양(`A.Emit` 결과)을 상수로 고정한다. 같은 파일을 애드온 시험이 대조한다."""
        want = GOLDEN_FRAME.read_text(encoding="utf-8").strip().splitlines()
        got = [sv.encode_frame("S1", 3, "SEL", {"sq": "S1-s1", "slot": 5, "op": "get"}),
               sv.encode_frame("S1", 4, "SEL", {"sq": "S1-s2", "slot": 6, "op": "set", "rt": "codex.cli", "tr": "light"}),
               sv.encode_frame("S1", 5, "SEL", {"sq": "S1-s3", "slot": 7, "op": "get"}, variant="dev")]
        self.assertEqual(got, want)

    def test_parse_accepts_sel_in_both_variants(self):
        for variant, mark in (("prod", "WFA|1|"), ("dev", "WFD|1|")):
            fr = sv.parse_frame(f"{mark}S1|3|SEL|sq=S1-s1;slot=5;op=set;rt=codex.cli;tr=light", variant)
            self.assertEqual((fr.kind, fr.payload), ("SEL", {"sq": "S1-s1", "slot": "5", "op": "set", "rt": "codex.cli", "tr": "light"}))

    def test_old_service_drops_unknown_kind(self):
        """호환: SEL 을 모르는 옛 서비스(KINDS 에 없음)는 줄 전체를 버리고 아무 일도 하지 않는다."""
        old = tuple(k for k in sv.KINDS if k != "SEL")
        with mock.patch.object(sv, "KINDS", old):
            self.assertIsNone(sv.parse_frame("WFA|1|S1|3|SEL|sq=S1-s1;slot=5;op=get"))

    def test_hello_and_general_records_unchanged(self):
        self.assertEqual(sv.KINDS, ("HELLO", "Q", "GIVEUP", "PUMP", "RESET", "NAMES", "STATE", "RPC", "THREAD", "CP", "QT", "QS", "PERSONA", "SEL"))
        self.assertEqual(sl._KEYS[:2], ("status", "qid"))     # 일반 레코드의 키 순서는 그대로(새 키는 정렬 뒷부분)
        self.assertEqual(sv._CAP_RE.pattern, r"^(wp|owm|sq|un)([01])$")    # HELLO.caps 에 새 능력 표지는 없다


class WireTest(unittest.TestCase):
    """서비스의 handle_line 이 SEL 을 처리기에 위임하고, 처리기가 없거나 sid 가 다르면 아무것도 쓰지 않는다."""

    def setUp(self):
        self.env = ts_.Env()
        self.rt, self.h = make()
        self.h.write_window = lambda s, c, r: self.env.svc.slots.write_window(s, c, r)
        self.addCleanup(self.env.close)

    def sel(self, **kw):
        return self.env.frame("SEL", **kw)

    def test_no_handler_ignores_frame(self):
        self.env.frame("HELLO", sid=SID, v="1", build="x")
        self.sel(sq=f"{SID}-s1", slot=5, op="get")
        self.env.svc.poll_once()
        self.assertIn('status = "empty"', ts_.read_slot(self.env.tmp / "slots", 5))

    def test_handler_writes_three_slots_for_current_sid_only(self):
        self.env.svc.addon_select = self.h
        self.env.frame("HELLO", sid=SID)
        self.sel(sq=f"{SID}-s1", slot=5, op="get")
        self.env.svc.poll_once()
        for n in (5, 6, 7):
            data = ts_.read_slot(self.env.tmp / "slots", n)
            self.assertIn('status = "sel"', data)
            self.assertIn(f'qid = "{SID}-s1"', data)
        self.assertIn('status = "empty"', ts_.read_slot(self.env.tmp / "slots", 8))
        before = ts_.read_slot(self.env.tmp / "slots", 9)
        self.env.frame("SEL", sid="Other999", sq="Other999-s1", slot=9, op="get")        # 현재 HELLO 의 sid 가 아니다
        self.env.svc.poll_once()
        self.assertEqual(ts_.read_slot(self.env.tmp / "slots", 9), before)

    def test_late_started_service_joins_the_session_and_answers(self):
        """서비스가 게임 세션 시작(HELLO) 뒤에 켜지면 HELLO 를 못 받는다. 그래도 SEL 에는 응답해야 애드온 시작 확인이 미연결로 오판하지 않는다."""
        self.env.svc.addon_select = self.h
        self.assertEqual(self.env.svc.addon_link_state()["state"], "waiting")
        self.sel(sq=f"{SID}-s1", slot=5, op="get")        # HELLO 없이 바로 SEL
        self.env.svc.poll_once()
        data = ts_.read_slot(self.env.tmp / "slots", 5)
        self.assertIn('status = "sel"', data)
        self.assertIn(f'qid = "{SID}-s1"', data)
        link = self.env.svc.addon_link_state()
        self.assertEqual((link["state"], link["via"]), ("linked", "late_join"))
        # 합류한 뒤에도 다른 sid 의 SEL 은 옛 세션의 것이라 버린다
        before = ts_.read_slot(self.env.tmp / "slots", 9)
        self.env.frame("SEL", sid="Other999", sq="Other999-s1", slot=9, op="get")
        self.env.svc.poll_once()
        self.assertEqual(ts_.read_slot(self.env.tmp / "slots", 9), before)
        # 이후 HELLO 가 오면 정상 세션이 된다
        self.env.frame("HELLO", sid="NewSess01", ver="0.1.1")
        self.env.svc.poll_once()
        link = self.env.svc.addon_link_state()
        self.assertEqual((link["state"], link["via"], link["version"]), ("linked", "hello", "0.1.1"))

    def test_addon_link_state_reports_foreign_variant_marker(self):
        """정식 서비스에 dev 애드온 프레임만 오면(짝이 아님) 대시보드가 그 사실을 보여 줄 수 있어야 한다."""
        self.assertIsNone(self.env.svc.addon_link_state()["foreign"])
        self.env.svc.handle_line("12/10 19:47:37.417  [N][Lua] WFD|1|AbCdEfGh|1|HELLO|build=1")
        link = self.env.svc.addon_link_state()
        self.assertEqual(link["state"], "waiting")
        self.assertEqual(list(link["foreign"]), ["WowAsk-dev"])
        self.assertEqual(link["pair"], "WowAsk")

    def test_sel_does_not_disturb_questions_or_counters(self):
        self.env.svc.addon_select = self.h
        self.env.frame("HELLO", sid=SID)
        self.sel(sq=f"{SID}-s1", slot=5, op="get")
        self.env.svc.poll_once()
        self.assertEqual(self.env.svc.stats["q"], 0)
        self.assertEqual(self.env.svc.stats["errors"], 0)


class GetTest(unittest.TestCase):
    def test_only_linked_routes_listed(self):
        rt, h = make(states={"claude.cli": "logged_in", "codex.cli": "logged_out", "gemini.agy": "expired", "openai.siwc": "rate_limited"})
        rec = get(h)
        self.assertEqual([r["id"] for r in rec["routes"]], ["claude.cli", "openai.siwc"])      # 연결 확인된 구독만, 대시보드 순서
        self.assertEqual((rec["status"], rec["qid"], rec["v"], rec["op"]), ("sel", f"{SID}-s1", 1, "get"))
        self.assertNotIn("res", rec)
        self.assertEqual(rec["route"], "claude.cli")          # 선택이 없으면 서비스의 실효 기본값
        self.assertEqual(h.w.calls[-1][:2], (5, 3))

    def test_row_shape_and_tiers(self):
        rt, h = make()
        r = row(get(h), "claude.cli")
        self.assertEqual((r["name"], r["ok"], r["tier"]), ("Claude", True, "default"))
        self.assertEqual([t["id"] for t in r["tiers"]], ["default", "light", "medium", "high"])
        self.assertEqual(set(r), {"id", "name", "tier", "tiers", "ok"})
        self.assertTrue(all(set(t) <= {"id", "m"} for t in r["tiers"]))

    def test_active_selection_and_remembered_tier(self):
        rt, h = make()
        rt.select("codex.cli", "high", rt.settings.snapshot()["rev"], None, refresh=False)       # 단계는 대시보드(개발 모드)가 정한다
        rt.select("claude.cli", "light", rt.settings.snapshot()["rev"], None, refresh=False)
        put(h, "codex.cli")
        h.t[0] += 5
        rec = get(h, 2)
        self.assertEqual((rec["route"], rec["tier"]), ("codex.cli", "high"))        # 구독을 바꿔도 그 구독의 기억된 단계 그대로
        self.assertEqual(row(rec, "codex.cli")["tier"], "high")
        self.assertEqual(row(rec, "claude.cli")["tier"], "light")

    def test_notice_unacked_row_is_disabled(self):
        rt, h = make(acked=())
        rec = get(h)
        r = row(rec, "codex.cli")
        self.assertEqual((r.get("ok"), r["why"]), (None, "notice"))
        self.assertTrue(row(rec, "claude.cli")["ok"])      # 고지가 없는 경로는 켜져 있다

    def test_blocked_route_row(self):
        rt, h = make(environ={"WASK_DISABLE_ROUTES": "codex.cli"})
        r = row(get(h), "codex.cli")
        self.assertEqual((r.get("ok"), r["why"]), (None, "blocked"))

    def test_adapter_missing_route_is_not_listed(self):
        """어댑터가 없는 경로는 상태가 unavailable 이라 연결 확인된 구독이 아니다(목록에 없다). 활성이면 `missing` 으로 남는다."""
        rt, h = make(states={"claude.cli": "logged_in", "codex.cli": "logged_in"})
        with mock.patch.dict(routes.ADAPTERS, {"codex.cli": False}):
            self.assertIsNone(row(get(h), "codex.cli"))
            self.assertEqual(asel.AddonSelect._row_why({"gate": {"reason": "adapter_missing"}}, False, False), "missing")

    def test_unresolved_model_row(self):
        rt, h = make()
        with mock.patch.object(rt, "providers_view", wraps=rt.providers_view) as pv:
            view = rt.providers_view()
            for c in view["routes"]:
                if c["id"] == "codex.cli":
                    for m in c["models"]:
                        m["resolved"] = {**m["resolved"], "source": "unresolved", "label": None}
            pv.side_effect = lambda: view
            r = row(get(h), "codex.cli")
        self.assertEqual((r.get("ok"), r["why"]), (None, "unresolved"))

    def test_active_route_stays_listed_when_link_is_lost(self):
        rt, h = make(states={"claude.cli": "logged_in", "codex.cli": "logged_in"})
        put(h, "codex.cli")
        h.t[0] += 5
        rt.status.set("codex.cli", RouteStatus("expired"))
        rec = get(h, 2)
        r = row(rec, "codex.cli")
        self.assertEqual((rec["route"], r.get("ok"), r["why"]), ("codex.cli", None, "unlinked"))
        self.assertTrue(row(rec, "claude.cli")["ok"])       # 다른 연결된 구독은 고를 수 있다

    def test_active_route_unlinked_by_default_is_listed_too(self):
        rt, h = make(states={"claude.cli": "logged_out", "codex.cli": "logged_in"})
        rec = get(h)
        self.assertEqual([(r["id"], r.get("why")) for r in rec["routes"]], [("claude.cli", "unlinked"), ("codex.cli", None)])

    def test_no_connected_route(self):
        rt, h = make(states={"claude.cli": "logged_out", "codex.cli": "logged_out"})
        rec = get(h)
        self.assertEqual([r["id"] for r in rec["routes"]], ["claude.cli"])      # 활성(기본) 구독 한 줄만, 고를 수 있는 행은 없다
        self.assertFalse(any(r.get("ok") for r in rec["routes"]))

    def test_limit_row_carries_flag_and_reset(self):
        rt, h = make()
        rt.status.set("codex.cli", RouteStatus("rate_limited", resets_at=1_800_003_600))
        r = row(get(h), "codex.cli")
        self.assertEqual((r["lim"], r["lr"]), (True, 1_800_003_600))
        self.assertTrue(r["ok"])              # 한도에 닿은 구독도 고를 수 있다(대시보드와 같은 규칙)

    def test_usage_percent_on_rows_and_slot_field_on_record(self):
        rt, h = make()
        rt.usage.enabled = True
        rt.usage.view = lambda rid: {"state": "ok", "pct": 42 if rid == "claude.cli" else 7, "level": "ok"}
        rt.usage.slot_field = lambda rid: {"route": rid, "provider": "Claude", "state": "ok", "pct": 42}
        rec = get(h)
        self.assertEqual((row(rec, "claude.cli")["pct"], row(rec, "claude.cli")["level"], row(rec, "codex.cli")["pct"]), (42, "ok", 7))
        self.assertEqual(rec["usage"]["route"], "claude.cli")

    def test_get_does_not_write_settings(self):
        """get 은 읽기다: 설정을 바꾸지 않는다(rev 불변)."""
        rt, h = make()
        r0 = rt.settings.snapshot()["rev"]
        get(h)
        self.assertEqual(rt.settings.snapshot()["rev"], r0)

    def test_size_stays_far_under_slot_limit(self):
        rt, h = make(states={r.id: "logged_in" for r in routes.listed_routes()})
        rec = get(h)
        self.assertLessEqual(len(rec["routes"]), asel.ROUTES_MAX)
        self.assertLess(len(sl.render_data(5, rec).encode("utf-8")), 6000)

    def test_slot_write_failure_returns_none(self):
        rt, h = make()
        h.write_window = Writer(fail=True)
        self.assertIsNone(get(h))


class ParseGuardTest(unittest.TestCase):
    def test_bad_frames_get_no_response(self):
        rt, h = make()
        for payload in ({"sq": "bad id", "slot": "5", "op": "get"}, {"sq": "x" * 41, "slot": "5", "op": "get"},
                        {"sq": "S-1", "slot": "0", "op": "get"}, {"sq": "S-1", "slot": "257", "op": "get"},
                        {"sq": "S-1", "slot": "abc", "op": "get"}, {"sq": "S-1", "slot": "5", "op": "drop"}, {"slot": "5", "op": "get"}):
            self.assertIsNone(h.on_sel(SID, payload, SID), payload)
        self.assertEqual(h.w.calls, [])

    def test_sid_mismatch_or_no_hello_gets_no_response(self):
        rt, h = make()
        self.assertIsNone(h.on_sel("Other", {"sq": "S-1", "slot": "5", "op": "get"}, SID))
        self.assertIsNone(h.on_sel(SID, {"sq": "S-1", "slot": "5", "op": "get"}, None))
        self.assertEqual(h.w.calls, [])

    def test_runtime_error_gets_no_response_and_no_value_in_log(self):
        rt, h = make()
        said = []
        h.say = said.append
        with mock.patch.object(rt, "providers_view", side_effect=RuntimeError("secret-token-xyz")):
            self.assertIsNone(get(h))
        self.assertTrue(said and not any("secret-token-xyz" in s for s in said), said)


class SetTest(unittest.TestCase):
    def test_set_changes_selection_and_returns_new_state(self):
        rt, h = make()
        rec = put(h, "codex.cli")
        self.assertEqual((rec["res"], rec["route"], rec["tier"], rec["op"]), ("ok", "codex.cli", "default", "set"))
        self.assertNotIn("why", rec)
        sel = selection.current(rt.settings.snapshot())
        self.assertEqual((sel["route"], sel["models"]["codex.cli"]), ("codex.cli", "default"))
        self.assertEqual(rt.settings.snapshot()["default_provider"], "codex")
        self.assertEqual(rec["rev"], rt.settings.snapshot()["rev"])
        self.assertEqual(rt.snapshot().route.id, "codex.cli")     # 다음 질문부터 이 경로(질의는 접수 때 스냅샷을 잡는다)

    def test_set_same_result_as_dashboard_select(self):
        rt, h = make()
        rt2, _ = make()
        for r_ in (rt, rt2):        # 단계는 대시보드 길로 미리 정해 둔다
            r_.select("codex.cli", "high", r_.settings.snapshot()["rev"], None, refresh=False)
            r_.select("claude.cli", "default", r_.settings.snapshot()["rev"], None, refresh=False)
        put(h, "codex.cli")
        rt2.select("codex.cli", "high", rt2.settings.snapshot()["rev"])
        a, b = rt.settings.snapshot(), rt2.settings.snapshot()
        self.assertEqual((a["selection"], a["default_provider"]), (b["selection"], b["default_provider"]))

    def test_effort_is_untouched(self):
        rt, h = make()
        rt.settings.update(rt.settings.snapshot()["rev"], {"selection": {"route": "codex.cli", "models": {}, "efforts": {"codex.cli": "high"}}})
        put(h, "codex.cli")
        self.assertEqual(selection.effort_for(rt.settings.snapshot(), "codex.cli"), "high")       # 기억된 깊이 그대로
        with mock.patch.object(rt, "select", wraps=rt.select) as sel:
            h.t[0] += 5
            put(h, "codex.cli")
        self.assertIsNone(sel.call_args.args[1])             # 단계 인자는 None(그 구독의 기억된 단계를 그대로 둔다)
        self.assertIsNone(sel.call_args.args[3])             # effort 인자는 None(바꾸지 않는다)
        self.assertIs(sel.call_args.kwargs.get("refresh"), False)

    # ---- 모델 단계 잠금(애드온에서는 단계를 바꿀 수 없다)
    def tiers_of(self, rt):
        return dict(selection.current(rt.settings.snapshot())["models"])

    def test_tier_change_is_rejected_and_nothing_saved(self):
        """단계만 바꾸는 요청도, 경로를 바꾸면서 다른 단계를 같이 보내는 요청도 거부한다(`tier_locked`). 설정(rev)은 그대로."""
        rt, h = make()
        rt.select("codex.cli", "light", rt.settings.snapshot()["rev"], None, refresh=False)       # 대시보드가 정한 단계
        rev0, tiers0, doc0 = rt.settings.snapshot()["rev"], self.tiers_of(rt), rt.settings.snapshot()
        for n, (rid, tr) in enumerate((("codex.cli", "high"), ("codex.cli", "default"), ("claude.cli", "high"), ("claude.cli", "light"))):
            h.t[0] += 5
            rec = put(h, rid, tr, n=n + 1)
            self.assertEqual((rec["res"], rec["why"]), ("rejected", "tier_locked"), (rid, tr))
            self.assertEqual(rec["route"], "codex.cli")              # 거부 응답도 지금 상태를 싣는다
            self.assertEqual(rec["tier"], "light")
        self.assertEqual((rt.settings.snapshot()["rev"], self.tiers_of(rt)), (rev0, tiers0))
        self.assertEqual(rt.settings.snapshot()["selection"], doc0["selection"])

    def test_route_switch_keeps_each_routes_remembered_tier(self):
        """구독을 바꿔도 두 구독의 기억된 단계 모두 그대로다(새 경로에 이전 경로의 단계를 옮기지도, 기본으로 덮지도 않는다)."""
        rt, h = make()
        rt.select("codex.cli", "high", rt.settings.snapshot()["rev"], None, refresh=False)
        rt.select("claude.cli", "light", rt.settings.snapshot()["rev"], None, refresh=False)
        rec = put(h, "codex.cli")
        self.assertEqual((rec["res"], rec["route"], rec["tier"]), ("ok", "codex.cli", "high"))
        self.assertEqual(self.tiers_of(rt), {"codex.cli": "high", "claude.cli": "light"})
        h.t[0] += 5
        rec = put(h, "claude.cli")
        self.assertEqual((rec["res"], rec["route"], rec["tier"]), ("ok", "claude.cli", "light"))
        self.assertEqual(self.tiers_of(rt), {"codex.cli": "high", "claude.cli": "light"})

    def test_route_without_remembered_tier_gets_default(self):
        rt, h = make()
        rec = put(h, "codex.cli")
        self.assertEqual((rec["res"], rec["tier"]), ("ok", "default"))
        self.assertEqual(self.tiers_of(rt)["codex.cli"], "default")

    def test_old_addon_frame_with_remembered_tier_still_switches_route(self):
        """구애드온은 경로를 바꿀 때 그 구독의 기억된 단계를 `tr` 로 같이 보낸다: 같은 값이면 경로 바꾸기로 받는다(호환)."""
        rt, h = make()
        rt.select("codex.cli", "high", rt.settings.snapshot()["rev"], None, refresh=False)
        rt.select("claude.cli", "light", rt.settings.snapshot()["rev"], None, refresh=False)
        rec = put(h, "codex.cli", "high")
        self.assertEqual((rec["res"], rec["route"], rec["tier"]), ("ok", "codex.cli", "high"))
        h.t[0] += 5
        rec = put(h, "claude.cli", "default", n=2)           # 그 사이 단계가 달라졌다고 믿는 구애드온 값은 거부한다
        self.assertEqual((rec["res"], rec["why"]), ("rejected", "tier_locked"))
        self.assertEqual(rec["route"], "codex.cli")

    def test_dashboard_select_can_still_change_tier(self):
        """단계 변경 길은 대시보드(개발 모드) 한 곳이다: 같은 ConnectRuntime.select 는 단계를 바꾼다."""
        rt, h = make()
        rt.select("codex.cli", "medium", rt.settings.snapshot()["rev"], None, refresh=False)
        self.assertEqual(self.tiers_of(rt)["codex.cli"], "medium")
        h.t[0] += 5
        self.assertEqual(get(h, 2)["tier"], "medium")

    def test_tier_locked_is_audited_and_counts_for_rate_limit(self):
        rt, h = make()
        rec = put(h, "codex.cli", "high")
        self.assertEqual(rec["why"], "tier_locked")
        rows = [json.loads(x) for x in h.audit_path.read_text(encoding="utf-8").splitlines() if x.strip()]
        self.assertEqual([(r["action"], r["result"], r["provider"]) for r in rows], [("game_select", "tier_locked", "codex.cli")])
        h.t[0] += 0.3
        self.assertEqual(put(h, "codex.cli", n=2)["why"], "rate")             # 거부된 시도도 1초 제한 안에 든다

    def test_link_check_comes_before_tier_locked(self):
        """연동이 확인되지 않은 구독은 단계 값과 무관하게 `not_linked`, 확인된 구독에서만 다른 단계 값이 `tier_locked`."""
        rt, h = make(states={"claude.cli": "logged_in", "codex.cli": "expired"})
        self.assertEqual(put(h, "codex.cli", "high", n=1)["why"], "not_linked")
        h.t[0] += 5
        self.assertEqual(put(h, "codex.cli", "default", n=2)["why"], "not_linked")
        h.t[0] += 5
        self.assertEqual(put(h, "codex.cli", n=3)["why"], "not_linked")

    def test_tier_id_must_still_be_a_tier(self):
        rt, h = make()
        for n, tr in enumerate(("turbo", "", "xhigh"), 1):
            self.assertEqual(put(h, "codex.cli", tr, n=n)["why"], "invalid", tr)
            h.t[0] += 5

    def test_other_settings_untouched(self):
        rt, h = make()
        before = rt.settings.snapshot()
        put(h, "codex.cli")
        after = rt.settings.snapshot()
        changed = {k for k in set(before) | set(after) if before.get(k) != after.get(k)}
        self.assertEqual(changed, {"rev", "updated_at", "selection", "default_provider"})      # ack·routes.disabled·로그인 상태 등은 그대로
        self.assertEqual(before.get("ack"), after.get("ack"))
        self.assertEqual(before.get("routes"), after.get("routes"))

    def test_not_linked_is_enforced_by_service(self):
        rt, h = make(states={"claude.cli": "logged_in", "codex.cli": "expired"})
        rec = put(h, "codex.cli")
        self.assertEqual((rec["res"], rec["why"]), ("rejected", "not_linked"))
        self.assertIsNone(selection.current(rt.settings.snapshot())["route"])           # 저장되지 않았다
        for state in ("logged_out", "unknown", "logging_in", "not_installed", "policy_blocked"):
            rt.status.set("codex.cli", RouteStatus(state))
            h.t[0] += 5
            self.assertEqual(put(h, "codex.cli")["why"], "not_linked", state)
        for state in ("logged_in", "expiring", "rate_limited"):                          # 연결된 상태는 통과
            rt.status.set("codex.cli", RouteStatus(state))
            h.t[0] += 5
            self.assertEqual(put(h, "codex.cli")["res"], "ok", state)

    def test_model_unresolved_rejects_set(self):
        """모델 인자가 필수인데 단계를 모델로 풀지 못하면 거부하고 선택을 바꾸지 않는다."""
        rt, h = make()
        with mock.patch.object(rt, "_unresolved", return_value=True):
            rec = put(h, "codex.cli")
        self.assertEqual((rec["res"], rec["why"]), ("rejected", "model_unresolved"))
        self.assertIsNone(selection.current(rt.settings.snapshot())["route"])
        h.t[0] += 5
        self.assertEqual(put(h, "codex.cli", n=2)["res"], "ok")           # 풀리면 통과

    def test_gate_codes_map_to_why(self):
        rt, h = make(acked=())
        self.assertEqual(put(h, "codex.cli")["why"], "notice_required")
        rt, h = make(environ={"WASK_DISABLE_ROUTES": "codex.cli"})
        self.assertEqual(put(h, "codex.cli")["why"], "policy_blocked")
        rt, h = make()
        with mock.patch.dict(routes.ADAPTERS, {"codex.cli": False}):
            rec = put(h, "codex.cli")
            self.assertEqual((rec["res"], rec["why"]), ("rejected", "not_linked"))       # 어댑터가 없으면 상태가 unavailable 이라 연결된 구독이 아니다
        rt, h = make()
        with tc.manifest_not_selectable("codex.cli"):
            self.assertEqual(put(h, "codex.cli")["why"], "not_eligible")
        rt, h = make()
        for i, rid in enumerate(("nope.cli", "claude.oauth", "../x", "claude.cli;x=1", "")):
            self.assertEqual(put(h, rid, n=i + 1)["why"], "invalid", rid)
            h.t[0] += 5
        for tr in ("super", "", "haiku", "xhigh"):                          # 단계 id 가 아닌 값(모델 이름, 추론 깊이)
            self.assertEqual(put(h, "codex.cli", tr)["why"], "invalid", tr)
            h.t[0] += 5
        self.assertIsNone(selection.current(rt.settings.snapshot())["route"])

    def test_set_never_selects_unlisted_or_unlinked_by_gate_alone(self):
        """Gate 는 연동 상태를 보지 않는다(36e 2.4). 연동되지 않은 구독은 `not_linked` 로 서비스가 막는다."""
        rt, h = make(states={"claude.cli": "logged_in", "codex.cli": "logged_out"})
        direct = rt.select("codex.cli", "light", rt.settings.snapshot()["rev"], None, refresh=False)       # 대시보드 길은 막지 않는다
        self.assertEqual(direct["selection"]["route"], "codex.cli")
        rt2, h2 = make(states={"claude.cli": "logged_in", "codex.cli": "logged_out"})
        self.assertEqual(put(h2, "codex.cli")["why"], "not_linked")

    def test_rev_conflict_retried_once(self):
        rt, h = make()
        real, calls = rt.select, []

        def flaky(*a, **k):
            calls.append(a)
            if len(calls) == 1:
                raise RevConflict(99)
            return real(*a, **k)
        with mock.patch.object(rt, "select", side_effect=flaky):
            rec = put(h, "codex.cli")
        self.assertEqual((rec["res"], len(calls)), ("ok", 2))

    def test_rev_conflict_twice_is_busy(self):
        rt, h = make()
        with mock.patch.object(rt, "select", side_effect=RevConflict(99)):
            rec = put(h, "codex.cli")
        self.assertEqual((rec["res"], rec["why"]), ("rejected", "busy"))
        self.assertIsNone(selection.current(rt.settings.snapshot())["route"])

    def test_save_failure_maps_to_save_failed(self):
        from wask.settings_store import SaveFailed
        rt, h = make()
        with mock.patch.object(rt, "select", side_effect=SaveFailed()):
            self.assertEqual(put(h, "codex.cli")["why"], "save_failed")

    def test_rate_limit_one_set_per_second_per_sid(self):
        rt, h = make()
        self.assertEqual(put(h, "codex.cli", n=1)["res"], "ok")
        h.t[0] += 0.4
        self.assertEqual((put(h, "claude.cli", n=2)["why"]), "rate")
        self.assertEqual(selection.current(rt.settings.snapshot())["route"], "codex.cli")           # 두 번째는 적용되지 않았다
        h.t[0] += 0.7
        self.assertEqual(put(h, "claude.cli", n=3)["res"], "ok")
        self.assertEqual(get(h, 4)["op"], "get")           # get 은 제한하지 않는다
        h.t[0] += 0.01
        self.assertEqual(get(h, 5)["op"], "get")
        other = put(h, "codex.cli", n=6, sid="Zz999999")      # 다른 sid 는 따로 센다
        self.assertEqual(other["res"], "ok")

    def test_rejected_response_still_carries_current_state(self):
        rt, h = make(states={"claude.cli": "logged_in", "codex.cli": "expired"})
        rec = put(h, "codex.cli")
        self.assertEqual((rec["status"], rec["res"], rec["route"]), ("sel", "rejected", "claude.cli"))
        self.assertTrue(rec["routes"])

    def test_models_listing_is_not_awaited_on_frame_thread(self):
        """선택은 인라인으로 끝나고 모델 목록 받기는 기다리지 않는다(수집기가 막혀도 반환)."""
        rt, h = make()
        gate, entered = threading.Event(), threading.Event()

        def slow(route_id, only_if_missing=False):
            entered.set()
            gate.wait(5)
        rt._refresh_models = slow
        t0 = time.monotonic()
        rec = put(h, "codex.cli")
        self.assertLess(time.monotonic() - t0, 2.0)
        self.assertEqual(rec["res"], "ok")
        self.assertTrue(entered.wait(2))        # 백그라운드에서 시작은 했다
        gate.set()

    def test_select_refresh_false_skips_model_listing(self):
        rt, _ = make()
        with mock.patch.object(rt, "_refresh_models") as rm:
            rt.select("codex.cli", "light", rt.settings.snapshot()["rev"], None, refresh=False)
            rm.assert_not_called()
            rt.select("codex.cli", "high", rt.settings.snapshot()["rev"])           # 대시보드 길은 지금처럼 받는다
            rm.assert_called_once()

    def test_first_selection_is_consistent_with_implicit_default(self):
        """선택이 없을 때(claude.cli + 서비스 --model)와 게임에서 처음 claude.cli/default 를 고른 뒤의 답 캐시 서명이 같다."""
        rt, h = make()
        before = rt.snapshot().cache_route
        put(h, "claude.cli")
        self.assertEqual(rt.snapshot().cache_route, before)

    def test_cache_signature_follows_selection(self):
        rt, h = make()
        a = rt.snapshot().cache_route
        put(h, "codex.cli")
        b = rt.snapshot().cache_route
        self.assertNotEqual(a, b)                  # 다른 선택이 만든 답은 적중하지 않는다(서명 앞부분이 다르다)
        h.t[0] += 5
        put(h, "claude.cli")
        self.assertEqual(rt.snapshot().cache_route, a)

    def test_playground_route_option_is_unaffected(self):
        rt, h = make()
        put(h, "codex.cli")
        self.assertEqual(rt.resolve("claude.cli").route.id, "claude.cli")      # 질의별 경로 지정은 활성 선택과 무관


class AuditTest(unittest.TestCase):
    def lines(self, h):
        if not h.audit_path.exists():
            return []
        return [json.loads(x) for x in h.audit_path.read_text(encoding="utf-8").splitlines() if x.strip()]

    def test_ok_and_rejected_set_are_audited_with_allowed_fields_only(self):
        rt, h = make(states={"claude.cli": "logged_in", "codex.cli": "logged_in", "gemini.agy": "expired"})
        put(h, "codex.cli", n=1)
        h.t[0] += 5
        put(h, "gemini.agy", n=2)
        h.t[0] += 5
        get(h, 3)                                    # 읽기는 감사하지 않는다
        rows = self.lines(h)
        self.assertEqual([r["result"] for r in rows], ["ok", "not_linked"])
        self.assertTrue(all(r["action"] == "game_select" for r in rows))
        self.assertEqual([r["provider"] for r in rows], ["codex.cli", "gemini.agy"])
        self.assertEqual(rows[0]["changed_keys"], ["default_provider", "selection.models", "selection.route"])
        self.assertTrue(set(rows[0]) <= set(audit_log.FIELDS))
        self.assertNotIn("light", json.dumps(rows))                  # 값은 받는 자리가 없다(단계 이름도 남지 않는다)

    def test_audit_failure_does_not_block_selection(self):
        rt, h = make()
        h.audit = mock.Mock()
        h.audit.record.side_effect = OSError("disk")
        self.assertEqual(put(h, "codex.cli")["res"], "ok")

    def test_no_audit_object_is_fine(self):
        rt, h = make()
        h.audit = None
        self.assertEqual(put(h, "codex.cli")["res"], "ok")


class SecretTest(unittest.TestCase):
    CANARIES = ("canary-token-abc", "canary@example.com", "canary-plan-pro", "C:\\Users\\canary", "canary-credit-99")

    def test_no_account_data_in_any_record(self):
        rt, h = make()
        st = RouteStatus("logged_in", version="9.9.9", env_keys=("ANTHROPIC_API_KEY",), notes=("canary-token-abc",),
                         message="canary@example.com canary-plan-pro", reason="canary-credit-99")
        rt.status.set("claude.cli", st)
        rt.status.set("codex.cli", RouteStatus("rate_limited", message="C:\\Users\\canary", resets_at=1_800_003_600))
        out = [get(h, 1), put(h, "codex.cli", n=2)]
        h.t[0] += 5
        out.append(put(h, "claude.cli", n=3))
        text = json.dumps(out, ensure_ascii=False) + "".join(sl.render_data(5, r) for r in out)
        for c in self.CANARIES + ("ANTHROPIC_API_KEY", "9.9.9"):
            self.assertNotIn(c, text, c)

    def test_record_keys_are_an_allowlist(self):
        rt, h = make()
        rec = put(h, "codex.cli")
        self.assertLessEqual(set(rec), {"status", "qid", "v", "t", "op", "res", "why", "rev", "route", "tier", "routes", "usage", "chk"})
        for r in rec["routes"]:
            self.assertLessEqual(set(r), {"id", "name", "tier", "tiers", "ok", "why", "pct", "level", "lim", "lr"})

    def test_handler_never_calls_login_logout_ack_or_disable(self):
        src = inspect.getsource(asel)
        for name in (".login(", ".logout(", ".ack(", ".login_code(", ".login_cancel(", ".check(", "routes.disabled", "update("):
            self.assertNotIn(name, src, name)
        self.assertEqual(re.findall(r"\.select\(", src), [".select("])      # 선택을 쓰는 호출은 ConnectRuntime.select 하나


class GoldenTest(unittest.TestCase):
    """응답 레코드를 slots.render_data 로 렌더한 Data.lua 를 골든 파일로 고정한다. 같은 파일을 애드온 시험이 로드해 A.NoteSel 이 받는다."""

    @staticmethod
    def fake_view():
        def card(rid, state, model, labels, notice=None, gate="", sel=True, resets=None):
            return {"id": rid, "status": {"state": state, "resets_at": resets}, "selectable": sel, "model": model,
                    "gate": {"passed": not gate, "reason": gate or None},
                    "models": [{"id": t, "resolved": {"label": labels.get(t), "source": "live" if labels.get(t) else "fallback"}} for t in TIER_IDS],
                    "notice": notice}
        return {"rev": 17, "selection": {"route": "claude.cli"}, "routes": [
            card("claude.cli", "logged_in", "light", {"default": "Claude Sonnet 5.5", "light": "Claude Haiku 5.5", "medium": "Claude Sonnet 5.5", "high": "Claude Opus 5.5"}),
            card("gemini.agy", "logged_in", "default", {"light": "Gemini Flash"}, notice={"acked": False}),
            card("codex.cli", "rate_limited", "default", {"default": "GPT-5.5", "high": "GPT-5.5 Pro"}, notice={"acked": True}, resets=1_800_003_600),
            card("openai.siwc", "expired", "default", {}),
        ]}

    class Hub:
        enabled = True

        @staticmethod
        def view(rid):
            return {"state": "ok", "pct": {"claude.cli": 42, "codex.cli": 100}.get(rid), "level": {"claude.cli": "ok", "codex.cli": "danger"}.get(rid)}

        @staticmethod
        def slot_field(rid):
            return {"route": rid, "provider": "Claude", "model": "Claude Haiku 5.5", "tier": "light", "tier_label": "라이트", "state": "ok",
                    "source": "event", "as_of": 1_799_999_880, "binding": "5h", "pct": 42, "level": "ok",
                    "windows": [{"id": "5h", "label": "5시간", "pct": 42, "resets": 1_800_005_400, "status": "ok"}]}

    def handler(self):
        class FakeRt:
            usage = GoldenTest.Hub()
            settings = None
            providers_view = staticmethod(GoldenTest.fake_view)
        w = Writer()
        return asel.AddonSelect(FakeRt(), w, clock=lambda: 1_800_000_000.0), w

    def test_get_record_golden(self):
        h, w = self.handler()
        h.on_sel(SID, {"sq": f"{SID}-s1", "slot": "5", "op": "get"}, SID)
        text = sl.render_data(5, w.last)
        if os.environ.get("WASK_REGEN_GOLDEN") == "1":
            GOLDEN_DIR.mkdir(parents=True, exist_ok=True)
            GOLDEN_GET.write_text(text, encoding="utf-8", newline="\n")
        self.assertEqual(text, GOLDEN_GET.read_text(encoding="utf-8"))

    def test_rejected_record_golden(self):
        h, w = self.handler()
        h.on_sel(SID, {"sq": f"{SID}-s2", "slot": "9", "op": "set", "rt": "openai.siwc"}, SID)
        text = sl.render_data(9, w.last)
        if os.environ.get("WASK_REGEN_GOLDEN") == "1":
            GOLDEN_SET.write_text(text, encoding="utf-8", newline="\n")
        self.assertEqual(text, GOLDEN_SET.read_text(encoding="utf-8"))
        self.assertIn('why = "not_linked"', text)


class DashboardCopyTest(unittest.TestCase):
    def test_applied_tooltip_says_tier_is_dev_mode_only(self):
        """대시보드 "적용 …" 줄 툴팁: 모델 단계는 개발 모드에서만 바꾸고 게임 안에서는 구독만 바꾼다(애드온의 단계 잠금과 같은 말)."""
        js = (HERE / "dashboard" / "providers.js").read_text(encoding="utf-8")
        self.assertIn("모델 단계와 추론 깊이는 하단의 개발 모드를 켜서 바꿉니다. 게임 안에서는 구독만 바꿀 수 있습니다.", js)
        self.assertNotIn("게임 안 와스크 창에서도 고를 수 있고", js)


class AnchorTest(unittest.TestCase):
    """새 모듈은 답 캐시 지문 재료가 아니다(앵커는 test_playground.AnchorTest 가 증명한다)."""

    def test_new_module_is_excluded_from_epoch_with_reason(self):
        self.assertIn("wask/addon_select.py", sv.EPOCH_EXCLUDED)
        self.assertNotIn("wask/addon_select.py", sv.EPOCH_FILES)
        for n in ("on_sel", "SEL", "addon_select"):
            self.assertFalse(any(n in name for name in sv.EPOCH_SERVICE_NAMES), n)


if __name__ == "__main__":
    unittest.main()
