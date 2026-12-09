"""구독 사용량(docs/36h): 파서, 병합·판정, 저장소, 수집 조정, 줄 중계기, 슬롯 필드, GET /api/usage.

python -X utf8 -m unittest test_usage   (tools/wowf_ask 폴더에서. 벤더 CLI 실행·로그인·모델 호출 없음: 수집기는 가짜)"""
import os as _os_agy
_os_agy.environ.setdefault("WASK_ENABLE_AGY", "1")   # agy 경로는 기본 꺼짐(routes.OPT_IN). 시험은 켠 상태에서 돈다
import io
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import wask.connect.spawn  # noqa: E402,F401
import wask.dashboard_server as ds  # noqa: E402
import wask.slots as slots  # noqa: E402
import wask.usage as U  # noqa: E402
import wask.usage_api as uapi  # noqa: E402
import wask.usage_sources as S  # noqa: E402
from test_write_security import StubSvc  # noqa: E402
import test_connect as tc  # noqa: E402

NOW = 1_800_000_000


def setUpModule():
    unittest.addModuleCleanup(tc.remove_spawn_guard)
    tc.install_spawn_guard()


def tearDownModule():
    assert not tc.SPAWNED, f"벤더 CLI 실행 시도: {tc.SPAWNED}"


def SINK(got):
    return lambda ws, extra=None: got.append(ws)


def win(wid, pct, resets=None, status=None, scope=None):
    return {"id": wid, "used_pct": pct, "resets_at": resets, "status": status, "scope": scope}


def claude_line(rtype="five_hour", util=0.42, status="allowed", resets=NOW + 3600, **extra):
    info = {"status": status, "rateLimitType": rtype, "utilization": util, "resetsAt": resets, **extra}
    return json.dumps({"type": "rate_limit_event", "rate_limit_info": info, "uuid": "u", "session_id": "s"})


class ClaudeParserTest(unittest.TestCase):
    def test_five_hour_event(self):
        ws = S.parse_claude_event(json.loads(claude_line()))
        self.assertEqual(ws, [{"id": "5h", "used_pct": 42, "resets_at": NOW + 3600, "status": "ok", "scope": None}])

    def test_types_map_to_windows_and_scopes(self):
        for t, wid, scope in (("seven_day", "week", None), ("seven_day_opus", "week_opus", "opus"), ("seven_day_sonnet", "week_sonnet", "sonnet")):
            w = S.parse_claude_event(json.loads(claude_line(t)))[0]
            self.assertEqual((w["id"], w["scope"]), (wid, scope))

    def test_warning_and_rejected(self):
        self.assertEqual(S.parse_claude_event(json.loads(claude_line(status="allowed_warning", util=0.8)))[0]["status"], "warn")
        w = S.parse_claude_event(json.loads(claude_line(status="rejected", util=None)))[0]
        self.assertEqual((w["status"], w["used_pct"]), ("full", 100))

    def test_utilization_is_fraction_and_clamped(self):
        self.assertEqual(S.parse_claude_event(json.loads(claude_line(util=1.7)))[0]["used_pct"], 100)
        self.assertEqual(S.parse_claude_event(json.loads(claude_line(util=0.0)))[0]["used_pct"], 0)

    def test_unknown_type_is_kept_with_raw_label(self):
        w = S.parse_claude_event(json.loads(claude_line("seven_day_fable_5", util=0.25)))[0]
        self.assertEqual((w["id"], w["used_pct"], w["label"]), ("seven_day_fable_5", 25, "seven_day_fable_5"))
        self.assertEqual(U.label_for(w), "seven_day_fable_5")
        o = S.parse_claude_event(json.loads(claude_line("overage", util=0.5)))[0]
        self.assertEqual(o["id"], "overage")

    def test_unsafe_type_text_is_sanitised(self):
        w = S.parse_claude_event(json.loads(claude_line("a b|c\nd", util=0.1)))
        self.assertTrue(w and U.norm_window(w[0]) is not None)
        self.assertNotIn("|", U.label_for(w[0]))

    def test_known_types_have_no_stored_label(self):
        self.assertNotIn("label", S.parse_claude_event(json.loads(claude_line("five_hour")))[0])

    def test_window_map_shape(self):
        ev = {"type": "rate_limit_event", "rate_limit_info": {"windows": {"five_hour": {"utilization": 0.1, "resetsAt": 5, "status": "allowed"},
                                                                       "seven_day": {"utilization": 0.5, "resetsAt": 9, "status": "allowed"}}}}
        self.assertEqual([w["id"] for w in S.parse_claude_event(ev)], ["5h", "week"])

    def test_golden_unified_windows_event(self):
        """Claude Code 2.1.340 의 실제 줄(값 마스킹): 최상위에는 utilization 이 없고 퍼센트는 unifiedWindows 안에 있다."""
        line = (HERE / "testdata" / "claude_rate_limit_event_2_1_340.jsonl").read_text(encoding="utf-8").strip()
        ev = json.loads(line)
        self.assertNotIn("utilization", ev["rate_limit_info"])
        self.assertEqual(S.parse_claude_event(ev), [{"id": "week", "used_pct": 25, "resets_at": 1797303600, "status": "ok", "scope": None}])
        self.assertIs(S.parse_claude_extra(ev), False)

    def test_unified_windows_map_and_list_shapes(self):
        uw = {"five_hour": {"utilization": 0.1, "resetsAt": 5, "status": "allowed"}, "seven_day": {"utilization": 0.5, "resetsAt": 9, "status": "allowed_warning"}}
        ws = S.parse_claude_event({"type": "rate_limit_event", "rate_limit_info": {"unifiedWindows": uw}})
        self.assertEqual([(w["id"], w["used_pct"], w["status"]) for w in ws], [("5h", 10, "ok"), ("week", 50, "warn")])
        lst = [dict(v, rateLimitType=k) for k, v in uw.items()]
        ws = S.parse_claude_event({"type": "rate_limit_event", "rate_limit_info": {"unifiedWindows": lst}})
        self.assertEqual([(w["id"], w["used_pct"]) for w in ws], [("5h", 10), ("week", 50)])

    def test_unified_window_fills_top_level_gaps_and_wins_on_overlap(self):
        info = {"status": "allowed_warning", "rateLimitType": "seven_day", "resetsAt": 777,
                "unifiedWindows": {"seven_day": {"utilization": 0.9}}}
        w = S.parse_claude_event({"type": "rate_limit_event", "rate_limit_info": info})[0]
        self.assertEqual((w["used_pct"], w["status"], w["resets_at"]), (90, "warn", 777))      # 맵에 없는 상태·리셋은 최상위 값
        info["unifiedWindows"]["seven_day"].update(status="rejected", resetsAt=888)
        w = S.parse_claude_event({"type": "rate_limit_event", "rate_limit_info": info})[0]
        self.assertEqual((w["used_pct"], w["status"], w["resets_at"]), (90, "full", 888))      # 겹치면 맵이 이긴다

    def test_unified_windows_bad_entries_do_not_raise(self):
        for uw in ("x", 5, None, ["a", 1], {"seven_day": "x", "five_hour": None, "": {"utilization": 0.5}}, {"seven_day": {"utilization": "x"}}):
            ws = S.parse_claude_event({"type": "rate_limit_event", "rate_limit_info": {"unifiedWindows": uw}})
            self.assertTrue(all(w["used_pct"] is None for w in ws), uw)

    def test_unified_window_rejected_without_utilization_is_full(self):
        info = {"status": "rejected", "rateLimitType": "five_hour", "unifiedWindows": {"five_hour": {"status": "rejected", "resetsAt": 5}}}
        w = S.parse_claude_event({"type": "rate_limit_event", "rate_limit_info": info})[0]
        self.assertEqual((w["id"], w["used_pct"], w["status"]), ("5h", 100, "full"))

    def test_unified_window_utilization_is_fraction_not_percent(self):
        for u, pct in ((0.25, 25), (1.0, 100), (3.0, 100), (0.004, 0)):
            ws = S.parse_claude_event({"type": "rate_limit_event", "rate_limit_info": {"unifiedWindows": {"seven_day": {"utilization": u}}}})
            self.assertEqual(ws[0]["used_pct"], pct, u)

    def test_golden_event_through_tee_reaches_view(self):
        line = (HERE / "testdata" / "claude_rate_limit_event_2_1_340.jsonl").read_text(encoding="utf-8").strip()
        got = []
        for _ in S.TeeLines(io.StringIO(line + chr(10)), SINK(got)):
            pass
        v = U.view("claude.cli", {"as_of": NOW - 10, "source": "event", "windows": got[0]}, now=1797000000)
        self.assertEqual((v["state"], v["binding"], v["pct"], v["level"]), ("ok", "week", 25, "ok"))

    def test_unknown_shapes_are_empty(self):
        for ev in (None, [], {}, {"type": "x"}, {"type": "rate_limit_event"}, {"type": "rate_limit_event", "rate_limit_info": "s"},
                   {"type": "rate_limit_event", "rate_limit_info": {"rateLimitType": "five_hour"}}):
            self.assertEqual(S.parse_claude_event(ev), [], ev)

    def test_bad_values_do_not_raise(self):
        w = S.parse_claude_event(json.loads(claude_line(util="x", resets="y", status="???")))
        self.assertEqual(w[0]["used_pct"], None)
        self.assertEqual(w[0]["resets_at"], None)


class CodexParserTest(unittest.TestCase):
    RL = {"rateLimits": {"primary": {"usedPercent": 12, "windowDurationMins": 300, "resetsAt": NOW + 100},
                         "secondary": {"usedPercent": 71, "windowDurationMins": 10080, "resetsAt": NOW + 200},
                         "credits": {"balance": "5"}, "planType": "plus", "accountId": "acct-secret"}}

    def test_windows_by_duration(self):
        ws = S.parse_codex_rate_limits(self.RL)
        self.assertEqual([(w["id"], w["used_pct"], w["resets_at"]) for w in ws], [("5h", 12, NOW + 100), ("week", 71, NOW + 200)])

    def test_no_account_or_plan_in_output(self):
        txt = json.dumps(S.parse_codex_rate_limits(self.RL))
        for bad in ("acct-secret", "plus", "credits", "balance"):
            self.assertNotIn(bad, txt)

    def test_unknown_duration_gets_generic_id(self):
        ws = S.parse_codex_rate_limits({"rateLimits": {"primary": {"usedPercent": 3, "windowDurationMins": 90}}})
        self.assertEqual(ws[0]["id"], "m90")
        self.assertEqual(U.label_for(ws[0]), "90분")

    def test_window_lengths_have_tolerance_and_auto_labels(self):
        self.assertEqual(U.minutes_id(299), "5h")
        self.assertEqual(U.minutes_id(10079), "week")
        self.assertEqual(U.label_for({"id": U.minutes_id(180)}), "3시간")
        self.assertEqual(U.label_for({"id": U.minutes_id(4320)}), "3일")

    def test_variable_window_count_and_missing_duration(self):
        r = {"rateLimits": {"primary": {"usedPercent": 5, "windowDurationMins": 180, "resetsAt": 1}, "secondary": {"usedPercent": 6}}}
        ws = S.parse_codex_rate_limits(r)
        self.assertEqual([w["id"] for w in ws], ["m180", "secondary"])

    def test_by_limit_id_buckets_are_kept(self):
        r = {"rateLimitsByLimitId": {"codex": {"primary": {"usedPercent": 10, "windowDurationMins": 300}},
                                     "gpt_x": {"limitName": "GPT X", "primary": {"usedPercent": 40, "windowDurationMins": 10080}}}}
        ws = S.parse_codex_rate_limits(r)
        self.assertEqual([w["id"] for w in ws], ["5h", "gpt_x.week"])
        self.assertEqual(ws[1]["label"], "GPT X 주간")

    def test_reached_markers_mark_blocking_window(self):
        r = {"ordinaryUsageAllowed": False, "rateLimits": {"primary": {"usedPercent": 40, "windowDurationMins": 300},
                                                          "secondary": {"usedPercent": 60, "windowDurationMins": 10080}}}
        self.assertEqual([w["status"] for w in S.parse_codex_rate_limits(r)], [None, "full"])
        r = {"rateLimits": {"rateLimitReachedType": "rate_limit_reached", "primary": {"usedPercent": 40, "windowDurationMins": 300}}}
        self.assertEqual(S.parse_codex_rate_limits(r)[0]["status"], "full")
        r["rateLimits"]["rateLimitReachedType"] = None
        self.assertIsNone(S.parse_codex_rate_limits(r)[0]["status"])

    def test_only_one_window_and_missing(self):
        self.assertEqual(len(S.parse_codex_rate_limits({"rateLimits": {"secondary": {"usedPercent": 1, "windowDurationMins": 10080}}})), 1)
        for r in (None, {}, {"rateLimits": None}, {"rateLimits": {"primary": {}}}):
            self.assertEqual(S.parse_codex_rate_limits(r), [])

    def test_full_at_100(self):
        self.assertEqual(S.parse_codex_rate_limits({"rateLimits": {"primary": {"usedPercent": 100, "windowDurationMins": 300}}})[0]["status"], "full")


AGY = {"status": "SUCCESS", "command": {"data": {"groups": [{"name": "Pro", "buckets": [
    {"id": "pro-weekly", "window": "weekly", "remaining_fraction": 0.75, "reset_time": "2026-12-15T00:00:00Z", "conversation_id": "conv-secret"}]}]}}}


class AgyParserTest(unittest.TestCase):
    def test_single_bucket_uses_window_name(self):
        ws = S.parse_agy_usage(json.dumps(AGY))
        self.assertEqual((ws[0]["id"], ws[0]["used_pct"]), ("week", 25))
        self.assertIsInstance(ws[0]["resets_at"], int)
        self.assertNotIn("conv-secret", json.dumps(ws))

    def test_multiple_buckets_keep_ids_and_labels(self):
        d = json.loads(json.dumps(AGY))
        d["command"]["data"]["groups"].append({"name": "Flash", "buckets": [{"id": "flash-daily", "window": "daily", "remaining_fraction": 1.0}]})
        ws = S.parse_agy_usage(json.dumps(d))
        self.assertEqual([w["id"] for w in ws], ["pro-weekly", "flash-daily"])
        self.assertEqual(U.label_for(ws[0]), "Pro 주간" if "label" in ws[0] else "pro-weekly")

    def test_five_hour_and_weekly_groups(self):
        d = {"status": "SUCCESS", "command": {"data": {"groups": [
            {"name": "Gemini Models", "buckets": [{"id": "gemini-5h", "remaining_fraction": 0.9, "reset_time": "2026-12-08T05:00:00Z"},
                                                   {"id": "gemini-weekly", "remaining_fraction": 0.5, "reset_time": "2026-12-14T00:00:00Z"}]}]}}}
        ws = S.parse_agy_usage(json.dumps(d))
        self.assertEqual([(w["id"], w["used_pct"]) for w in ws], [("gemini-5h", 10), ("gemini-weekly", 50)])
        self.assertEqual(U.label_for(ws[0]), "Gemini Models 5시간")

    def test_unknown_usage_is_not_full_and_camel_keys_work(self):
        d = {"status": "SUCCESS", "command": {"data": {"groups": [{"displayName": "G", "buckets": [
            {"bucketId": "x-weekly", "resetTime": "2026-12-14T00:00:00Z"},
            {"bucketId": "y-5h", "remaining": {"remainingFraction": 0.25}}, {"id": "z", "disabled": True, "remaining_fraction": 0}]}]}}}
        ws = S.parse_agy_usage(json.dumps(d))
        self.assertEqual([w["id"] for w in ws], ["x-weekly", "y-5h"])
        self.assertIsNone(ws[0]["used_pct"])
        self.assertIsNone(ws[0]["status"])
        self.assertEqual(ws[1]["used_pct"], 75)

    def test_garbage(self):
        for t in ("", "x", "[]", json.dumps({"status": "ERROR"}), json.dumps({"status": "SUCCESS"}), None):
            self.assertEqual(S.parse_agy_usage(t), [])


class ViewTest(unittest.TestCase):
    def entry(self, wins, as_of=NOW - 10, src="event"):
        return {"as_of": as_of, "source": src, "windows": wins}

    def test_binding_is_nearest_reset_not_largest_pct(self):
        v = U.view("claude.cli", self.entry([win("week", 80, NOW + 5000), win("5h", 30, NOW + 100)]), now=NOW)
        self.assertEqual((v["binding"], v["pct"], v["level"]), ("5h", 30, "ok"))

    def test_binding_blocking_window_wins(self):
        for blocked in (win("week", 100, NOW + 9000), win("week", None, NOW + 9000, status="full")):
            v = U.view("claude.cli", self.entry([win("5h", 30, NOW + 100), blocked]), now=NOW)
            self.assertEqual(v["binding"], "week")
            self.assertEqual(v["level"], "danger")

    def test_blocking_ties_go_to_earlier_reset(self):
        v = U.view("claude.cli", self.entry([win("week", 100, NOW + 900), win("5h", 100, NOW + 90)]), now=NOW)
        self.assertEqual(v["binding"], "5h")

    def test_unknown_reset_goes_last_then_window_order(self):
        v = U.view("claude.cli", self.entry([win("5h", 5, None), win("week", 50, NOW + 900)]), now=NOW)
        self.assertEqual(v["binding"], "week")
        v = U.view("gemini.agy", self.entry([win("week", 5, None), win("5h", 50, None), win("month", 1, None)]), now=NOW)
        self.assertEqual(v["binding"], "5h")

    def test_warn_when_other_window_is_90_or_more(self):
        e = self.entry([win("5h", 10, NOW + 100), win("week", 90, NOW + 9000)])
        self.assertTrue(U.view("claude.cli", e, now=NOW)["warn"])
        e = self.entry([win("5h", 10, NOW + 100), win("week", 89, NOW + 9000)])
        self.assertFalse(U.view("claude.cli", e, now=NOW)["warn"])
        e = self.entry([win("5h", 95, NOW + 100), win("week", 10, NOW + 9000)])      # 막대 창 자신이 높은 것은 경고가 아니라 색
        self.assertFalse(U.view("claude.cli", e, now=NOW)["warn"])
        e = self.entry([win("5h", 10, NOW + 100), win("week", 99, NOW - 1)])          # 리셋이 지난 창은 세지 않는다
        self.assertFalse(U.view("claude.cli", e, now=NOW)["warn"])

    def test_variable_window_counts(self):
        for n in (1, 2, 3, 5):
            e = self.entry([win(f"m{60 * (i + 1)}", i, NOW + 100 + i) for i in range(n)])
            self.assertEqual(len(U.view("codex.cli", e, now=NOW)["windows"]), n)

    def test_levels(self):
        for pct, lv in ((0, "ok"), (69, "ok"), (70, "warn"), (89, "warn"), (90, "danger"), (100, "danger")):
            self.assertEqual(U.level_for(pct, None), lv)
        self.assertEqual(U.level_for(None, "full"), "danger")
        self.assertIsNone(U.level_for(None, None))

    def test_reset_passed_window_is_not_binding(self):
        v = U.view("codex.cli", self.entry([win("5h", 95, NOW - 5), win("week", 20, NOW + 5)]), now=NOW)
        self.assertEqual(v["binding"], "week")
        self.assertTrue(v["windows"][0]["reset_passed"])
        self.assertFalse(v["windows"][1]["reset_passed"])

    def test_scope_window_only_when_model_family_matches(self):
        e = self.entry([win("week", 10, NOW + 9), win("week_opus", 95, NOW + 9, scope="opus")])
        self.assertEqual(U.view("claude.cli", e, now=NOW, model="Sonnet 5.5")["binding"], "week")
        e["windows"][1]["resets_at"] = NOW + 1
        self.assertEqual(U.view("claude.cli", e, now=NOW, model="Opus 5.1")["binding"], "week_opus")
        self.assertEqual(U.view("claude.cli", e, now=NOW, model="Sonnet 5.5")["binding"], "week")

    def test_stale_only_for_command_source(self):
        e = self.entry([win("5h", 1, NOW + 9)], as_of=NOW - 1000, src="command")
        self.assertTrue(U.view("codex.cli", e, now=NOW)["stale"])
        e["as_of"] = NOW - 100
        self.assertFalse(U.view("codex.cli", e, now=NOW)["stale"])
        e = self.entry([win("5h", 1, NOW + 9000)], as_of=NOW - 99999, src="event")      # 이벤트는 값이 바뀔 때만 오므로 나이로 오래됨을 정하지 않는다
        v = U.view("claude.cli", e, now=NOW)
        self.assertFalse(v["stale"])
        self.assertEqual(v["as_of"], NOW - 99999)

    def test_states(self):
        self.assertEqual(U.view("x.y", None, now=NOW)["state"], "empty")
        self.assertEqual(U.view("claude.oauth", None, now=NOW, supported=False)["state"], "unsupported")
        self.assertEqual(U.view("claude.cli", self.entry([win("5h", 1)]), now=NOW, ready=False)["state"], "not_ready")

    def test_status_only_window_has_level_without_pct(self):
        v = U.view("claude.cli", self.entry([win("5h", None, NOW + 5, status="full")]), now=NOW)
        self.assertEqual((v["pct"], v["level"], v["binding"]), (None, "danger", "5h"))
        self.assertIn("warn", v)

    def test_labels(self):
        self.assertEqual(U.label_for({"id": "5h"}), "5시간")
        self.assertEqual(U.label_for({"id": "week"}), "주간")
        self.assertEqual(U.label_for({"id": "m1440"}), "1일")
        self.assertEqual(U.label_for({"id": "x", "label": "A|B\n"}), "AB")

    def test_epoch_ms_is_converted(self):
        self.assertEqual(U.epoch_s(NOW * 1000), NOW)
        self.assertIsNone(U.epoch_s(True))
        self.assertIsNone(U.epoch_s(-5))


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wowf_usage_"))
        self.t = [float(NOW)]
        self.clock = lambda: self.t[0]
        self.path = self.tmp / "usage.json"

    def store(self):
        return U.UsageStore(self.path, clock=self.clock)

    def test_roundtrip_and_allowed_keys(self):
        s = self.store()
        s.update_event("claude.cli", [dict(win("5h", 40, NOW + 9, "ok"), accountId="secret", email="a@b.c", extra={"x": 1})])
        s.flush()
        doc = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(set(doc), {"schema", "routes"})
        e = doc["routes"]["claude.cli"]
        self.assertEqual(set(e), set(U.ENTRY_KEYS))
        for w in e["windows"]:
            self.assertLessEqual(set(w), set(U.WINDOW_KEYS))
        txt = self.path.read_text(encoding="utf-8")
        for bad in ("secret", "a@b.c", "accountId"):
            self.assertNotIn(bad, txt)
        self.assertEqual(self.store().get("claude.cli")["windows"][0]["used_pct"], 40)

    def test_expiry_8_days(self):
        s = self.store()
        s.replace("codex.cli", [win("5h", 5, None)])
        s.flush()
        self.t[0] += U.KEEP_S - 5
        self.assertIsNotNone(self.store().get("codex.cli"))
        self.t[0] += 10
        self.assertIsNone(self.store().get("codex.cli"))

    def test_corrupt_or_foreign_file_is_ignored(self):
        for text in ("{", "[]", json.dumps({"schema": 99, "routes": {}}), json.dumps({"schema": 1, "routes": {"claude.cli": {"as_of": "x"}}})):
            self.path.write_text(text, encoding="utf-8")
            self.assertIsNone(self.store().get("claude.cli"))

    def test_loaded_file_is_resanitised(self):
        self.path.write_text(json.dumps({"schema": 1, "routes": {"claude.cli": {"as_of": NOW, "source": "event", "token": "t0k",
                             "windows": [{"id": "5h", "used_pct": 3, "resets_at": 1, "status": "ok", "scope": None, "sk": "t0k"}]}}}), encoding="utf-8")
        e = self.store().get("claude.cli")
        self.assertNotIn("token", e)
        self.assertNotIn("sk", e["windows"][0])

    def test_event_merge_keeps_other_windows_and_pct(self):
        s = self.store()
        s.update_event("claude.cli", [win("5h", 40, NOW + 9), win("week", 10, NOW + 99)])
        s.update_event("claude.cli", [win("5h", None, NOW + 9, "ok")])      # 퍼센트 없는 같은 창: 이전 퍼센트 유지
        e = s.get("claude.cli")
        self.assertEqual({w["id"]: w["used_pct"] for w in e["windows"]}, {"5h": 40, "week": 10})
        s.update_event("claude.cli", [win("5h", None, NOW + 9000, "ok")])    # 다른 창 인스턴스: 유지하지 않는다
        self.assertIsNone([w for w in s.get("claude.cli")["windows"] if w["id"] == "5h"][0]["used_pct"])

    def test_mark_full(self):
        s = self.store()
        s.update_event("claude.cli", [win("5h", 60, NOW + 9), win("week", 10, NOW + 99)])
        s.mark_full("claude.cli")
        ws = {w["id"]: w for w in s.get("claude.cli")["windows"]}
        self.assertEqual((ws["5h"]["used_pct"], ws["5h"]["status"]), (100, "full"))
        self.assertEqual(ws["week"]["used_pct"], 10)

    def test_writes_are_throttled_until_flush(self):
        s = self.store()
        s.update_event("claude.cli", [win("5h", 1, NOW + 9)])
        s.update_event("claude.cli", [win("5h", 2, NOW + 9)])
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8"))["routes"]["claude.cli"]["windows"][0]["used_pct"], 1)
        s.flush()
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8"))["routes"]["claude.cli"]["windows"][0]["used_pct"], 2)

    def test_max_windows(self):
        s = self.store()
        s.replace("gemini.agy", [win(f"b{i}", i, None) for i in range(10)])
        self.assertEqual(len(s.get("gemini.agy")["windows"]), U.MAX_WINDOWS)


class FakeCollector:
    kind = "command"

    def __init__(self, result=None, boom=False, gate=None):
        self.result, self.boom, self.gate, self.calls = result, boom, gate, 0

    def collect(self):
        self.calls += 1
        if self.gate:
            self.gate.wait(5)
        if self.boom:
            raise RuntimeError("x")
        return self.result


class HubTest(unittest.TestCase):
    def setUp(self):
        self.t = [float(NOW)]
        self.store = U.UsageStore(None, clock=lambda: self.t[0])

    def hub(self, cols, **kw):
        kw.setdefault("start", lambda r: None)
        kw.setdefault("describe", lambda r: {"model": "Sonnet 5.5", "tier": "deep", "tier_label": "정밀"})
        return U.UsageHub(self.store, collectors=cols, clock=lambda: self.t[0], **kw)

    def test_async_start_does_not_block_and_marks_running(self):
        started = []
        col = FakeCollector([win("5h", 5)])
        h = self.hub({"codex.cli": col}, start=started.append)
        self.assertTrue(h.refresh_async("codex.cli"))
        self.assertEqual(started, ["codex.cli"])
        self.assertEqual(col.calls, 0)                          # 시작만 하고 부르지 않았다
        self.assertFalse(h.refresh_async("codex.cli"))          # 이미 도는 중
        h._run("codex.cli")
        self.assertEqual(self.store.get("codex.cli")["windows"][0]["used_pct"], 5)

    def test_real_thread_does_not_block_view(self):
        gate = threading.Event()
        col = FakeCollector([win("5h", 5)], gate=gate)
        h = U.UsageHub(self.store, collectors={"codex.cli": col}, clock=lambda: self.t[0])
        try:
            h.refresh_async("codex.cli")
            v = h.view_all(["codex.cli"])           # 수집이 막혀 있어도 즉시 돌아온다
            self.assertEqual(v["routes"][0]["state"], "empty")
        finally:
            gate.set()
            for th in h.threads:
                th.join(5)
        self.assertEqual(self.store.get("codex.cli")["windows"][0]["used_pct"], 5)

    def test_gap_and_failure_rest(self):
        col = FakeCollector(boom=True)
        h = self.hub({"codex.cli": col})
        self.assertTrue(h.refresh_async("codex.cli"))
        h._run("codex.cli")
        self.assertFalse(h.refresh_async("codex.cli"))          # 실패 직후 쉰다
        self.t[0] += U.FAIL_REST_S + 1
        self.assertTrue(h.refresh_async("codex.cli"))
        h.collectors["codex.cli"] = FakeCollector([win("5h", 1)])
        h._run("codex.cli")
        self.assertFalse(h.refresh_async("codex.cli"))          # 방금 받았다
        self.t[0] += U.COMMAND_GAP_S + 1
        self.assertTrue(h.refresh_async("codex.cli"))

    def test_not_ready_unsupported_and_event_kinds_do_not_start(self):
        h = self.hub({"codex.cli": FakeCollector([]), "claude.cli": S.EventCollector()}, ready=lambda r: False)
        self.assertFalse(h.refresh_async("codex.cli"))
        h2 = self.hub({"claude.cli": S.EventCollector()})
        self.assertFalse(h2.refresh_async("claude.cli"))
        self.assertFalse(h2.refresh_async("claude.oauth"))

    def test_disabled_and_env_off(self):
        h = self.hub({"codex.cli": FakeCollector([])}, enabled=False)
        self.assertFalse(h.refresh_async("codex.cli"))
        h.feed_event("claude.cli", [win("5h", 1)])
        self.assertIsNone(self.store.get("claude.cli"))
        with mock.patch.dict(os.environ, {U.ENV_OFF: "0"}):
            h2 = self.hub({"codex.cli": FakeCollector([])})
        self.assertFalse(h2.enabled)

    def test_view_all_supported_flags_and_unsupported_reason(self):
        h = self.hub({"claude.cli": S.EventCollector()})
        h.feed_event("claude.cli", [win("5h", 33, NOW + 9)])
        v = {r["route"]: r for r in h.view_all(["claude.cli", "claude.oauth"])["routes"]}
        self.assertEqual(v["claude.cli"]["pct"], 33)
        self.assertEqual(v["claude.oauth"]["state"], "unsupported")
        self.assertEqual(v["claude.cli"]["model"], "Sonnet 5.5")

    def test_rate_limited_result_marks_full(self):
        h = self.hub({"claude.cli": S.EventCollector()})
        h.feed_event("claude.cli", [win("5h", 60, NOW + 9)])
        h.note_result("claude.cli", {"ok": False, "error_kind": "rate_limited"})
        self.assertEqual(self.store.get("claude.cli")["windows"][0]["status"], "full")
        h.note_result("claude.cli", None)                       # 이상한 입력에도 예외 없음

    def test_slot_field_shape(self):
        h = self.hub({"claude.cli": S.EventCollector()}, active=lambda: "claude.cli")
        h.feed_event("claude.cli", [win("5h", 33, NOW + 9, "ok"), win("week", 91, NOW - 9, "warn")])
        f = h.slot_field("claude.cli")
        self.assertEqual((f["provider"], f["model"], f["pct"], f["level"], f["binding"]), ("Claude", "Sonnet 5.5", 33, "ok", "5h"))
        self.assertEqual([w["id"] for w in f["windows"]], ["5h", "week"])
        self.assertTrue(f["windows"][1]["passed"])
        self.assertNotIn(None, f.values())
        self.assertNotIn("warn", f)
        h.feed_event("claude.cli", [win("week", 95, NOW + 99999, "warn")])
        self.assertTrue(h.slot_field("claude.cli")["warn"])

    def test_slot_extra_only_on_finished_records(self):
        h = self.hub({"claude.cli": S.EventCollector()}, active=lambda: "claude.cli")
        h.feed_event("claude.cli", [win("5h", 1, NOW + 9)])
        for st in ("ok", "error"):
            self.assertIn("usage", h.slot_extra(None, {"status": st, "lines": ["a"]}))
        for st in ("pending", "empty", "progress", "wait", "stage"):
            self.assertNotIn("usage", h.slot_extra(None, {"status": st}))
        self.assertEqual(h.slot_extra(None, "bad"), "bad")

    def test_slot_extra_never_raises(self):
        h = self.hub({}, active=lambda: 1 / 0)
        rec = {"status": "ok"}
        self.assertEqual(h.slot_extra(None, rec), rec)


class TeeTest(unittest.TestCase):
    def lines(self):
        return ['{"type":"system"}\n', claude_line() + "\n", '{"type":"result","result":"ok"}\n', "not json rate_limit_event\n", ""]

    def test_pass_through_is_byte_identical(self):
        got = []
        tee = S.TeeLines(io.StringIO("".join(self.lines())), SINK(got))
        self.assertEqual(list(tee), [x for x in self.lines() if x])
        self.assertEqual(got[0][0]["used_pct"], 42)
        self.assertEqual(len(got), 1)

    def test_readline_and_attribute_delegation(self):
        got = []
        f = io.StringIO("".join(self.lines()))
        tee = S.TeeLines(f, SINK(got))
        self.assertEqual(tee.readline(), '{"type":"system"}\n')
        tee.readline()
        self.assertEqual(len(got), 1)
        self.assertFalse(tee.closed)
        tee.close()
        self.assertTrue(f.closed)

    def test_sink_error_does_not_reach_reader(self):
        def boom(ws):
            raise RuntimeError("x")
        tee = S.TeeLines(io.StringIO(claude_line() + "\n"), boom)
        self.assertEqual(len(list(tee)), 1)

    def test_wrap_popen_only_stream_json(self):
        class P:
            def __init__(self):
                self.stdout = io.StringIO(claude_line() + "\n")
                self.pid = 7
        got = []
        popen = S.wrap_popen(lambda cmd, *a, **k: P(), SINK(got))
        p1 = popen(["claude", "-p", "x", "--output-format", "json"])
        self.assertIsInstance(p1.stdout, io.StringIO)
        p2 = popen(["claude", "--output-format", "stream-json"])
        self.assertIsInstance(p2.stdout, S.TeeLines)
        self.assertEqual(p2.pid, 7)
        list(p2.stdout)
        self.assertEqual(len(got), 1)

    def test_wrap_popen_passes_args_unchanged(self):
        seen = []

        def inner(cmd, *a, **k):
            seen.append((cmd, a, k))
            raise OSError("no")
        with self.assertRaises(OSError):
            S.wrap_popen(inner, lambda ws: None)(["x"], 1, env={"A": "b"})
        self.assertEqual(seen, [(["x"], (1,), {"env": {"A": "b"}})])


class FakeProc:
    def __init__(self, replies):
        self.sent = []
        out = "".join(json.dumps(r) + "\n" for r in replies)
        self.stdout = io.StringIO(out)
        self.stdin = mock.Mock()
        self.stdin.write = lambda s: self.sent.append(json.loads(s))
        self.killed = False

    def kill(self):
        self.killed = True


class CollectorTest(unittest.TestCase):
    def test_codex_app_server_flow(self):
        proc = FakeProc([{"id": 1, "result": {}}, {"id": 2, "result": CodexParserTest.RL}])
        ws = S.CodexCollector(lambda: proc, timeout=2).collect()
        self.assertEqual([w["id"] for w in ws], ["5h", "week"])
        self.assertEqual([m.get("method") for m in proc.sent], ["initialize", "initialized", "account/rateLimits/read"])
        self.assertTrue(proc.killed)

    def test_codex_failures_return_none(self):
        self.assertIsNone(S.CodexCollector(lambda: None).collect())
        self.assertIsNone(S.CodexCollector(lambda: FakeProc([]), timeout=0.3).collect())
        self.assertIsNone(S.CodexCollector(lambda: FakeProc([{"id": 1, "result": {}}, {"id": 2, "error": {"code": -1}}]), timeout=1).collect())

    def test_agy_collector(self):
        self.assertEqual(S.AgyCollector(lambda: (0, json.dumps(AGY))).collect()[0]["id"], "week")
        self.assertIsNone(S.AgyCollector(lambda: (1, json.dumps(AGY))).collect())
        self.assertIsNone(S.AgyCollector(lambda: (0, "nope")).collect())


class SlotHookTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wowf_usage_slots_"))
        self.store = slots.SlotStore(self.tmp, n_slots=2) if "n_slots" in slots.SlotStore.__init__.__code__.co_varnames else slots.SlotStore(self.tmp)
        self.addCleanup(slots.set_extra, None)
        self.store.init()

    def test_hook_adds_usage_and_is_size_bounded(self):
        slots.set_extra(lambda st, rec: {**rec, "usage": {"route": "claude.cli", "pct": 5, "windows": [{"id": "5h", "label": "5시간", "pct": 5}] * 6}})
        self.store.write_window(1, 1, {"status": "ok", "lines": ["답"]})
        text = (self.store.dir(1) / "Data.lua").read_text(encoding="utf-8")
        self.assertIn("usage = {", text)
        self.assertIn('label = "5시간"', text)
        self.assertLess(len(text.encode("utf-8")), slots.DATA_MAX_BYTES)

    def test_hook_error_does_not_block_write(self):
        def boom(st, rec):
            raise RuntimeError("x")
        slots.set_extra(boom)
        ok, errs = self.store.write_window(1, 1, {"status": "ok", "lines": ["답"]})
        self.assertEqual((ok, errs), ([1], []))

    def test_no_hook_no_usage(self):
        slots.set_extra(None)
        self.store.write_window(1, 1, {"status": "ok", "lines": ["답"]})
        self.assertNotIn("usage", (self.store.dir(1) / "Data.lua").read_text(encoding="utf-8"))


class ApiTest(unittest.TestCase):
    def setUp(self):
        self.t = [float(NOW)]
        self.hub = U.UsageHub(U.UsageStore(None, clock=lambda: self.t[0]), collectors={"claude.cli": S.EventCollector()},
                              clock=lambda: self.t[0], active=lambda: "claude.cli", start=lambda r: None)
        self.hub.feed_event("claude.cli", [win("5h", 12, NOW + 100, "ok")])
        self.svc = StubSvc()
        self.srv = ds.start(self.svc, 0, tick=0.02, rate_global=(10000, 60.0))
        self.addCleanup(ds.stop, self.srv)

    def get(self, path="/api/usage"):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{self.srv.port}{path}", timeout=5) as r:
                return r.status, json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode("utf-8") or "{}")

    def test_404_without_connect(self):
        self.assertEqual(self.get()[0], 404)

    def test_usage_response(self):
        self.srv.connect = mock.Mock(rt=mock.Mock(usage=self.hub))
        code, doc = self.get()
        self.assertEqual(code, 200)
        self.assertEqual(doc["schema"], 1)
        self.assertEqual(doc["active"], "claude.cli")
        r = {x["route"]: x for x in doc["routes"]}
        self.assertEqual(r["claude.cli"]["pct"], 12)
        self.assertNotIn("claude.oauth", r)                                       # 숨긴 경로(listed=False)는 사용량 보기에도 없다
        self.assertEqual(r["openai.siwc"]["state"], "unsupported")
        self.assertEqual(set(r["claude.cli"]["windows"][0]), {"id", "label", "used_pct", "resets_at", "status", "reset_passed", "scope", "exhaust"})
        txt = json.dumps(doc)
        for bad in ("@", "token", "account", "email"):
            self.assertNotIn(bad, txt.lower())

    def test_module_contract(self):
        self.assertIsNone(uapi.write_route("/api/usage", "POST"))
        self.assertEqual(uapi.methods_for("/api/usage"), [])
        self.assertFalse(uapi.handle(mock.Mock(), "GET", "/api/other", None, None))


class AttachTest(unittest.TestCase):
    def test_off_under_fake_runtime(self):
        from wask.connect.runtime import ConnectRuntime
        rt = tc.runtime(None, fake_ask=lambda *a, **k: {})
        self.assertFalse(rt.usage.enabled)
        self.assertEqual(rt.usage.collectors, {})
        self.assertTrue(hasattr(rt.spawn_kw().get("popen"), "__self__"))      # 감싸지 않은 연결 계층의 popen 그대로

    def test_collectors_cover_supported_routes_only(self):
        from wask.connect.runtime import ConnectRuntime
        rt = tc.runtime(None)
        self.assertLessEqual(set(rt.usage.collectors), {"claude.cli", "codex.cli", "gemini.agy"})
        self.assertNotIn("claude.oauth", rt.usage.collectors)

    def test_env_off(self):
        from wask.connect.runtime import ConnectRuntime
        with mock.patch.dict(os.environ, {U.ENV_OFF: "0"}):
            self.assertFalse(tc.runtime(None).usage.enabled)

    def test_popen_is_wrapped_when_enabled_and_event_reaches_store(self):
        rt = tc.runtime(None)

        class P:
            stdout = io.StringIO('{"type":"system"}\n' + claude_line("seven_day", util=0.5) + "\n")
        sp = mock.Mock()
        sp.runner_kw = lambda: {"popen": lambda *a, **k: P()}
        rt.ctx = mock.Mock(spawn=sp)
        popen = rt.spawn_kw()["popen"]
        proc = popen(["claude", "--output-format", "stream-json"])
        self.assertIsInstance(proc.stdout, S.TeeLines)
        self.assertEqual(len(list(proc.stdout)), 2)
        e = rt.usage.store.get("claude.cli")                    # 합성 줄이 실제 런타임 배선(경로 id·허브)을 거쳐 저장소에 닿는다
        self.assertEqual((e["source"], e["windows"][0]["id"], e["windows"][0]["used_pct"]), ("event", "week", 50))

    def test_executor_style_consumption_is_unchanged(self):
        raw = ['{"type":"system"}\n', claude_line() + "\n", '{"type":"result"}\n']
        got = []
        tee = S.TeeLines(io.StringIO("".join(raw)), SINK(got))
        out = []
        for line in iter(tee):                                   # 실행기·정리 스레드가 쓰는 방식
            out.append(line)
        self.assertEqual(out, raw)
        with S.TeeLines(io.StringIO("x\n"), SINK(got)) as t2:
            self.assertEqual(t2.readline(), "x\n")
        self.assertEqual(len(got), 1)


class DefaultCollectorsTest(unittest.TestCase):
    """연결 계층 배선: 가짜 찾기·생성 래퍼로 codex·agy 인자를 확인하고 벤더 프로세스를 띄우지 않는다."""

    class Loc:
        argv = ("C:/fake/codex.exe",)
        query_ok = True

    class Spawner:
        def __init__(self):
            self.calls = []

        def open_pipe(self, located, args):
            self.calls.append(("open_pipe", tuple(located.argv), tuple(args)))
            return FakeProc([{"id": 1, "result": {}}, {"id": 2, "result": CodexParserTest.RL}])

        def probe(self, located, args, timeout=None):
            self.calls.append(("probe", tuple(located.argv), tuple(args)))
            return mock.Mock(returncode=0, stdout=json.dumps(AGY))

    def test_codex_and_agy_argv_and_results(self):
        sp = self.Spawner()
        auth = mock.Mock(locator=mock.Mock(find=lambda: DefaultCollectorsTest.Loc()), spawner=sp)
        rt = tc.runtime(None)
        rt.auth = lambda rid: auth
        with tc.adapter_present("codex.cli"), tc.adapter_present("gemini.agy"):
            cols = S.default_collectors(rt)
        self.assertEqual(set(cols), {"claude.cli", "codex.cli", "gemini.agy"})
        self.assertEqual([w["id"] for w in cols["codex.cli"].collect()], ["5h", "week"])
        self.assertEqual(cols["gemini.agy"].collect()[0]["id"], "week")
        self.assertEqual(sp.calls[0], ("open_pipe", ("C:/fake/codex.exe",), ("app-server", "--stdio")))
        self.assertEqual(sp.calls[1][2], ("usage", "--json"))

    def test_not_located_or_not_query_ok_collects_nothing(self):
        for loc in (None, mock.Mock(argv=("x.cmd",), query_ok=False)):
            sp = self.Spawner()
            auth = mock.Mock(locator=mock.Mock(find=lambda loc=loc: loc), spawner=sp)
            rt = tc.runtime(None)
            rt.auth = lambda rid, a=auth: a
            with tc.adapter_present("codex.cli"), tc.adapter_present("gemini.agy"):
                cols = S.default_collectors(rt)
            self.assertIsNone(cols["codex.cli"].collect())
            self.assertIsNone(cols["gemini.agy"].collect())
            self.assertEqual(sp.calls, [])


class AdoptedRulesTest(unittest.TestCase):
    """docs/36h 3절 정정: 창 라벨 확정 금지, 리셋 지난 창, 모델 계열, 소진 예상, 단위 고정, 추가 사용량."""

    def entry(self, wins, src="event", extra=False):
        e = {"as_of": NOW - 5, "source": src, "windows": wins}
        if extra:
            e["extra"] = True
        return e

    def test_overage_included_keeps_raw_id_and_label(self):
        w = S.parse_claude_event(json.loads(claude_line("seven_day_overage_included", util=0.3)))[0]
        self.assertEqual((w["id"], w["label"]), ("seven_day_overage_included", "seven_day_overage_included"))
        self.assertNotIn("week_extra", U.WINDOW_LABELS)

    def test_passed_window_has_no_pct_or_status(self):
        e = self.entry([win("5h", 100, NOW - 1, "full"), win("week", 40, NOW + 9999)])
        v = U.view("claude.cli", e, now=NOW)
        w5 = [w for w in v["windows"] if w["id"] == "5h"][0]
        self.assertEqual((w5["used_pct"], w5["status"], w5["reset_passed"]), (None, None, True))
        self.assertEqual(v["binding"], "week")
        slot = U.UsageHub(U.UsageStore(None), collectors={"claude.cli": S.EventCollector()}, clock=lambda: NOW,
                          active=lambda: "claude.cli")
        slot.store.update_event("claude.cli", [win("5h", 100, NOW - 1, "full"), win("week", 40, NOW + 9999)], NOW - 5)
        f = slot.slot_field("claude.cli")
        self.assertNotIn("pct", [w for w in f["windows"] if w["id"] == "5h"][0])

    def test_other_model_family_window_does_not_warn_and_zero_group_hidden(self):
        e = self.entry([win("5h", 10, NOW + 100), win("week_opus", 95, NOW + 9000, scope="opus")])
        self.assertFalse(U.view("claude.cli", e, now=NOW, model="Sonnet 5.5")["warn"])
        self.assertTrue(U.view("claude.cli", dict(e, windows=[win("5h", 10, NOW + 100), win("week", 95, NOW + 9000)]), now=NOW)["warn"])
        e0 = self.entry([win("5h", 10, NOW + 100), win("week_opus", 0, NOW + 9000, scope="opus")])
        self.assertEqual([w["id"] for w in U.view("claude.cli", e0, now=NOW, model="Sonnet 5.5")["windows"]], ["5h"])
        self.assertEqual(len(U.view("claude.cli", e0, now=NOW, model="Opus 5.1")["windows"]), 2)

    def test_agy_group_follows_model(self):
        d = {"status": "SUCCESS", "command": {"data": {"groups": [
            {"name": "Gemini Models", "buckets": [{"id": "gemini-5h", "remaining_fraction": 0.8, "reset_time": "2030-01-01T05:00:00Z"}]},
            {"name": "Claude and GPT models", "buckets": [{"id": "cg-5h", "remaining_fraction": 0.4, "reset_time": "2030-01-01T04:00:00Z"},
                                                          {"id": "cg-weekly", "remaining_fraction": 1.0, "reset_time": "2030-01-08T00:00:00Z"}]}]}}}
        ws = S.parse_agy_usage(json.dumps(d))
        self.assertEqual([w["scope"] for w in ws], ["gemini", "claude_gpt", "claude_gpt"])
        e = self.entry(ws, src="command")
        e["windows"] = [dict(w, resets_at=NOW + 100 + i * 100) for i, w in enumerate(ws)]
        v = U.view("gemini.agy", e, now=NOW, model="Gemini 4 Pro")
        self.assertEqual(v["binding"], "gemini-5h")
        self.assertEqual({w["id"] for w in v["windows"]}, {"gemini-5h", "cg-5h"})      # 0% 인 다른 묶음의 주간 창은 접어 숨긴다
        self.assertEqual(U.view("gemini.agy", e, now=NOW, model="Claude Sonnet")["binding"], "cg-5h")
        self.assertFalse(U.view("gemini.agy", e, now=NOW, model="Gemini 4 Pro")["warn"])
        self.assertEqual(U.view("gemini.agy", e, now=NOW, model=None)["binding"], "gemini-5h")      # 모델을 모르면 모든 창이 후보

    def test_exhaust_forecast(self):
        dur = 5 * 3600
        for pct, left, want in ((30, dur - 3600, True), (9, dur - 3600, False), (10, dur - 3600, False), (60, dur // 2, True), (50, dur // 2, True),
                                (49, dur // 2, False), (100, dur - 3600, False), (30, dur - 60, False)):
            w = {"id": "5h", "used_pct": pct, "resets_at": NOW + left}
            self.assertEqual(U.exhaust_forecast(w, NOW), want, (pct, left))
        self.assertFalse(U.exhaust_forecast({"id": "weird", "used_pct": 50, "resets_at": NOW + 100}, NOW))
        self.assertFalse(U.exhaust_forecast({"id": "5h", "used_pct": 50, "resets_at": None}, NOW))
        v = U.view("claude.cli", self.entry([win("5h", 30, NOW + dur - 3600)]), now=NOW)
        self.assertTrue(v["windows"][0]["exhaust"])
        self.assertEqual(U.view("claude.cli", self.entry([win("5h", 9, NOW + dur - 3600)]), now=NOW)["level"], "ok")

    def test_window_secs(self):
        for wid, want in (("5h", 18000), ("week", 604800), ("seven_day_fable_5", 604800), ("m180", 10800), ("gpt_x.week", 604800),
                          ("gemini-5h", 18000), ("cg-weekly", 604800), ("day", 86400), ("month", 2592000), ("overage", None)):
            self.assertEqual(U.window_secs(wid), want, wid)

    def test_units_are_fixed_per_source(self):
        self.assertEqual(S.parse_codex_rate_limits({"rateLimits": {"primary": {"usedPercent": 150, "windowDurationMins": 300}}}), [])
        self.assertEqual(S.parse_codex_rate_limits({"rateLimits": {"primary": {"usedPercent": -1, "windowDurationMins": 300}}}), [])
        self.assertEqual(S.parse_codex_rate_limits({"rateLimits": {"primary": {"usedPercent": 101, "windowDurationMins": 300}}})[0]["used_pct"], 100)
        self.assertEqual(S.parse_codex_rate_limits({"rateLimits": {"primary": {"usedPercent": 1, "windowDurationMins": 300}}})[0]["used_pct"], 1)      # 1 은 1% (0~1 비율로 보지 않는다)
        self.assertEqual(S.parse_claude_event(json.loads(claude_line(util=0.01)))[0]["used_pct"], 1)
        self.assertIsNone(S.parse_claude_event(json.loads(claude_line(util=-0.5)))[0]["used_pct"])
        d = {"status": "SUCCESS", "command": {"data": {"groups": [{"name": "G", "buckets": [{"id": "a-weekly", "remaining_fraction": 1.5}]}]}}}
        self.assertIsNone(S.parse_agy_usage(json.dumps(d))[0]["used_pct"])

    def test_extra_usage_flag(self):
        self.assertIs(S.parse_claude_extra(json.loads(claude_line(isUsingOverage=True))), True)
        self.assertIs(S.parse_claude_extra(json.loads(claude_line(overageInUse=False))), False)
        self.assertIsNone(S.parse_claude_extra(json.loads(claude_line(isUsingOverage="yes"))))
        got = []
        tee = S.TeeLines(io.StringIO(claude_line(isUsingOverage=True) + "\n"), lambda ws, extra=None: got.append((ws, extra)))
        list(tee)
        self.assertIs(got[0][1], True)
        tmp = Path(tempfile.mkdtemp(prefix="wowf_usage_x_"))
        st = U.UsageStore(tmp / "usage.json", clock=lambda: NOW)
        st.update_event("claude.cli", [win("5h", 1, NOW + 9)], NOW, True)
        st.update_event("claude.cli", [win("5h", 2, NOW + 9)], NOW, None)       # 모르면 이전 값 유지
        self.assertTrue(st.get("claude.cli")["extra"])
        st.flush()
        self.assertTrue(U.UsageStore(tmp / "usage.json", clock=lambda: NOW).get("claude.cli")["extra"])
        st.update_event("claude.cli", [win("5h", 3, NOW + 9)], NOW, False)
        self.assertNotIn("extra", st.get("claude.cli"))
        h = U.UsageHub(st, collectors={"claude.cli": S.EventCollector()}, clock=lambda: NOW, active=lambda: "claude.cli")
        self.assertNotIn("extra", h.slot_field("claude.cli"))
        h.feed_event("claude.cli", [win("5h", 4, NOW + 9)], True)
        self.assertTrue(h.slot_field("claude.cli")["extra"])
        self.assertTrue(h.view("claude.cli")["extra"])


class NoForbiddenValuesTest(unittest.TestCase):
    def test_sources_do_not_touch_tokens_or_oauth_api(self):
        for name in ("usage.py", "usage_sources.py", "usage_api.py"):
            src = (HERE / "wask" / name).read_text(encoding="utf-8").lower()
            for bad in (".credentials", "api.anthropic.com", "oauth/usage", "access_token", "refresh_token", "urllib.request", "requests."):
                self.assertNotIn(bad, src, f"{name}: {bad}")


if __name__ == "__main__":
    unittest.main()
