"""한도 도달 처리(docs/36a 4.4절, 36e 2.3, 36h 3절): 경로별 원시 신호 → 공통 구조(executors/limits.py), 오분류 방지, 연결 계층(lift·차단·상태),
서비스(salvage 없이 안내 답·기록 필드·캐시 제외), 사용량 막대, 대시보드 순수 함수(node).

python -X utf8 -m unittest test_limits   (tools/wowf_ask 폴더에서. 실제 모델·CLI 를 부르지 않는다: agy 는 testdata/fake_cli 의 가짜, 나머지는 기록된 원시 문구)
"""
import os as _os_agy
_os_agy.environ.setdefault("WASK_ENABLE_AGY", "1")   # agy 경로는 기본 꺼짐(routes.OPT_IN). 시험은 켠 상태에서 돈다
import test_support_guard as testguard

testguard.install()       # 실제 벤더 CLI 실행 시도를 막는다(단독 실행에서도)
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import wask.claude_runner as cr  # noqa: E402
import wask.service as sv  # noqa: E402
import wask.usage as U  # noqa: E402
from wask import playground_trace, usage_sources  # noqa: E402
from wask.connect import errors, limit_hold  # noqa: E402
from wask.connect.runtime import claude_limit  # noqa: E402
from wask.connect.status import RouteStatus, StatusCache  # noqa: E402
from wask.executors import codex_cli as cx  # noqa: E402
from wask.executors import limits as L  # noqa: E402

TMP_ROOT = os.environ.get("WASK_TEST_TMP") or None
# [관찰] agy 1.5.26 한도 소진 원시 결과(D:/work-github/tmp/routebench/diag/agy_raw.jsonl, 2026-12-08 21:57 KST 실행)
AGY_RAW = ("Individual quota reached. Please upgrade your subscription to increase your limits. Resets in 160h19m41s.")
AGY_RAW_AT = datetime(2026, 12, 8, 12, 57, 44, tzinfo=timezone.utc).timestamp()          # 원시 기록 시각(파일 수정 시각 21:57 KST 근처)
AGY_USAGE_RESET = datetime(2026, 12, 15, 5, 17, 25, tzinfo=timezone.utc).timestamp()      # 같은 때 `agy usage --json` 의 Gemini 묶음 reset_time [관찰]
NOW = datetime(2026, 12, 9, 10, 0).timestamp()                                            # 지역 시각 기준 고정 시각(문구의 지역 시각 해석 시험)


def local(y, mo, d, h, mi):
    return int(datetime(y, mo, d, h, mi).timestamp())


# ---------------------------------------------------------------- 공통 구조·파서
class DurationAndTimeTest(unittest.TestCase):
    def test_duration(self):
        for s, want in (("160h19m41s", 160 * 3600 + 19 * 60 + 41), ("2d3h", 2 * 86400 + 3 * 3600), ("45m", 2700), ("30s", 30),
                        ("1h 5m", 3900), ("", None), ("abc", None), ("5ms", None), (None, None)):
            self.assertEqual(L.parse_duration(s), want, s)

    def test_resets_from_text_forms(self):
        self.assertEqual(L.resets_from_text("Claude AI usage limit reached|1765790000", 1765700000), 1765790000)
        self.assertEqual(L.resets_from_text("limit reached|1765790000000", 1765700000), 1765790000)          # 밀리초
        self.assertEqual(L.resets_from_text("Resets in 2h5m.", NOW), int(NOW) + 7500)
        self.assertEqual(L.resets_from_text("try again in 30s", NOW), int(NOW) + 30)
        self.assertEqual(L.resets_from_text("resets at 2026-12-15T05:17:25Z", NOW), int(AGY_USAGE_RESET))
        self.assertEqual(L.resets_from_text("Try again at Dec 15th, 2026 5:17 AM.", NOW), local(2026, 12, 15, 5, 17))     # codex: 지역 시각
        self.assertEqual(L.resets_from_text("Try again at 3:45 PM.", NOW), local(2026, 12, 9, 15, 45))                    # 같은 날
        self.assertEqual(L.resets_from_text("Try again at 9:15 AM.", NOW), local(2026, 12, 10, 9, 15))                    # 지났으면 다음 날
        self.assertEqual(L.resets_from_text("resets 3pm", NOW), local(2026, 12, 9, 15, 0))                                # claude 새 문구 꼴 [미검증]

    def test_resets_rejects_nonsense(self):
        for t in ("Resets in 9999h", "limit reached|12", "resets at 1999-01-01T00:00:00Z", "no time here", "", None):
            self.assertIsNone(L.resets_from_text(t, NOW), t)


class RouteSignalGoldenTest(unittest.TestCase):
    """경로별 원시 신호 → Limit(사유·리셋·범위·출처)."""

    def test_agy_observed_quota_matches_the_usage_reset(self):
        lim = L.from_agy_result({"status": "ERROR", "response": "", "error": AGY_RAW, "duration_seconds": 0}, AGY_RAW_AT)
        self.assertEqual((lim.reason, lim.scope, lim.source), ("quota_exhausted", "personal", "agy.result"))
        self.assertEqual(lim.resets_at, int(AGY_RAW_AT) + 577181)
        self.assertLess(abs(lim.resets_at - AGY_USAGE_RESET), 300)          # 오류의 남은 시간 = 사용량 조회의 리셋 시각(같은 창)

    def test_agy_variants(self):
        lim = L.from_agy_result({"status": "ERROR", "error": "Model group quota exceeded for this model. Resets in 2h5m."}, NOW)
        self.assertEqual((lim.reason, lim.scope, lim.resets_at), ("quota_exhausted", "model_group", int(NOW) + 7500))
        self.assertEqual(L.from_agy_result({"status": "ERROR", "error": "model overloaded"}, NOW).reason, "overloaded")
        self.assertIsNone(L.from_agy_result({"status": "ERROR", "error": "internal error while generating the response"}, NOW))
        self.assertIsNone(L.from_agy_result({"status": "SUCCESS", "response": "ok"}, NOW))
        self.assertIsNone(L.from_agy_result({"status": "ERROR", "error": "print timeout after 30s with the turn still in progress"}, NOW))
        self.assertIsNone(L.from_agy_result(None, NOW))

    def test_claude_stream_json(self):
        ev = {"type": "rate_limit_event", "rate_limit_info": {"status": "rejected", "rateLimitType": "five_hour", "resetsAt": NOW + 3600}}
        self.assertEqual(L.from_claude_event(ev, NOW), L.Limit("quota_exhausted", int(NOW) + 3600, "personal", "claude.event"))
        opus = {"type": "rate_limit_event", "rate_limit_info": {"status": "rejected", "rateLimitType": "seven_day_opus", "resetsAt": NOW + 86400}}
        self.assertEqual(L.from_claude_event(opus, NOW).scope, "model_group")
        warn = {"type": "rate_limit_event", "rate_limit_info": {"status": "allowed_warning", "rateLimitType": "five_hour", "utilization": 0.95}}
        self.assertIsNone(L.from_claude_event(warn, NOW))
        res = {"type": "result", "subtype": "success", "is_error": True, "result": f"Claude AI usage limit reached|{int(NOW) + 900}"}
        self.assertEqual(L.from_claude_event(res, NOW), L.Limit("quota_exhausted", int(NOW) + 900, None, "claude.result"))
        self.assertIsNone(L.from_claude_event({"type": "result", "is_error": False, "result": "usage limit reached"}, NOW))
        self.assertIsNone(L.from_claude_event({"type": "result", "is_error": True, "result": "Error: tool failed"}, NOW))

    def test_codex_messages_from_source(self):
        # 근거: codex-rs protocol/src/error.rs(UsageLimitReachedError 의 Display, retry_suffix, QuotaExceeded, ServerOverloaded, RetryLimit)
        lim = L.from_codex_message("You’ve hit your usage limit. Upgrade to Plus to continue using Codex (https://chatgpt.com/explore/plus), "
                                   "or try again at Dec 15th, 2026 5:17 AM.", NOW)
        self.assertEqual((lim.reason, lim.resets_at, lim.scope), ("quota_exhausted", local(2026, 12, 15, 5, 17), "personal"))
        lim = L.from_codex_message("You've hit your usage limit. Try again at 3:45 PM.", NOW)
        self.assertEqual((lim.reason, lim.resets_at), ("quota_exhausted", local(2026, 12, 9, 15, 45)))
        lim = L.from_codex_message("You’ve hit your usage limit for GPT-5.3-Codex-Spark. Switch to another model now, or try again later.", NOW)
        self.assertEqual((lim.reason, lim.resets_at, lim.scope), ("quota_exhausted", None, "model_group"))
        self.assertEqual(L.from_codex_message("Quota exceeded. Check your plan and billing details.", NOW).reason, "quota_exhausted")
        self.assertEqual(L.from_codex_message("You hit your spend cap set in your workspace. Increase your spend cap to continue.", NOW).scope, "all")
        self.assertEqual(L.from_codex_message("Selected model is at capacity. Please try a different model.", NOW).reason, "overloaded")
        self.assertEqual(L.from_codex_message("exceeded retry limit, last status: 429 Too Many Requests", NOW).reason, "rate_limited")
        self.assertIsNone(L.from_codex_message("stream disconnected before completion", NOW))

    def test_anthropic_http(self):
        h = {"anthropic-ratelimit-unified-status": "rejected", "anthropic-ratelimit-unified-reset": str(int(NOW) + 5400)}
        self.assertEqual(L.from_anthropic_http(429, h, b"", NOW), L.Limit("quota_exhausted", int(NOW) + 5400, "personal", "http.429"))
        h = {"Anthropic-Ratelimit-Unified-Status": "rejected", "anthropic-ratelimit-unified-5h-utilization": "1.0",
             "anthropic-ratelimit-unified-5h-reset": str(int(NOW) + 600), "anthropic-ratelimit-unified-7d-utilization": "0.4",
             "anthropic-ratelimit-unified-7d-reset": str(int(NOW) + 86400)}
        self.assertEqual(L.from_anthropic_http(429, h, b"", NOW).resets_at, int(NOW) + 600)       # 한도에 닿은 창의 리셋
        self.assertEqual(L.from_anthropic_http(429, {"retry-after": "30"}, b"", NOW), L.Limit("rate_limited", int(NOW) + 30, None, "http.429"))
        self.assertEqual(L.from_anthropic_http(529, {}, b"", NOW).reason, "overloaded")
        self.assertEqual(L.from_anthropic_http(500, {}, b'{"error":{"type":"overloaded_error"}}', NOW).reason, "overloaded")
        for st in (200, 400, 401, 403, 404, 500):
            self.assertIsNone(L.from_anthropic_http(st, {}, b'{"error":{"type":"api_error"}}', NOW), st)

    def test_openai_siwc_placeholder(self):
        body = json.dumps({"error": {"code": "subscription_sharing_usage_limit_exceeded", "resets_in_seconds": 120}}).encode()
        self.assertEqual(L.from_openai_http(429, body, {}, NOW), L.Limit("quota_exhausted", int(NOW) + 120, "personal", "openai.usage_limit"))
        body = json.dumps({"error": {"type": "usage_limit_reached", "resets_at": int(NOW) + 999}}).encode()
        self.assertEqual(L.from_openai_http(429, body, {}, NOW).resets_at, int(NOW) + 999)
        self.assertEqual(L.from_openai_http(429, b"{}", {"retry-after": "5"}, NOW), L.Limit("rate_limited", int(NOW) + 5, None, "http.429"))
        self.assertEqual(L.from_openai_http(503, json.dumps({"error": {"code": "server_is_overloaded"}}).encode(), {}, NOW).reason, "overloaded")
        self.assertIsNone(L.from_openai_http(400, b'{"error":{"code":"invalid_request_error"}}', {}, NOW))

    def test_view_round_trip_and_attach(self):
        lim = L.Limit("quota_exhausted", int(NOW), "personal", "agy.result")
        self.assertEqual(L.from_view(lim.view()), lim)
        self.assertIsNone(L.from_view({"reason": "nope"}))
        self.assertEqual(L.attach({"timing": {}}, lim)["timing"]["limit"], lim.view())
        self.assertEqual(L.attach({"timing": {}}, None), {"timing": {}})
        self.assertEqual(set(lim.view()), {"reason", "resets_at", "scope", "source"})        # 원문 문구·계정은 담지 않는다


class MisclassificationTest(unittest.TestCase):
    """한도가 아닌 문장은 한도로 보지 않는다(“quota” 한 단어, 시간 초과, 다른 한도, 숫자 429 가 섞인 다른 값)."""
    NOT_LIMIT = ("timeout", "Request timed out after 180s", "print timeout after 30s with the turn still in progress; the response is partial",
                 "quota project not configured", "The quota system documentation", "context window exceeded", "max turns reached",
                 "token limit for this request", "line 4290 col 2", "took 429ms", "v1.429.2", "id-429x", "error", "", "internal error while generating the response",
                 "MCP tool call requires approval", "stream disconnected before completion", "HTTP 500")

    def test_not_limits(self):
        for t in self.NOT_LIMIT:
            self.assertIsNone(L.classify_text(t), t)
            self.assertIsNone(L.from_text(t, "x", NOW), t)
            self.assertNotEqual(cx.classify_message(t), cx.E_RATE_LIMITED, t)

    def test_limits(self):
        for t, want in (("Rate limit reached", "rate_limited"), ("rate_limit_exceeded", "rate_limited"), ("HTTP 429", "rate_limited"),
                        ("Too Many Requests", "rate_limited"), ("usage limit", "quota_exhausted"), ("RESOURCE_EXHAUSTED", "quota_exhausted"),
                        ("Individual quota reached.", "quota_exhausted"), ("overloaded_error", "overloaded"), ("model is at capacity", "overloaded")):
            self.assertEqual(L.classify_text(t), want, t)

    def test_codex_classifier_keeps_its_table_and_tightens_bare_words(self):
        self.assertEqual(cx.classify_message("You’ve hit your usage limit. Try again later."), cx.E_RATE_LIMITED)
        self.assertEqual(cx.classify_message("Selected model is at capacity."), "turn_failed")      # 혼잡은 한도가 아니다(기존 분류 밖)


# ---------------------------------------------------------------- 연결 계층
class LiftAndNoticeTest(unittest.TestCase):
    def test_lift_from_timing_and_fallbacks(self):
        res = {"ok": False, "error": "rate_limited", "timing": {"limit": {"reason": "quota_exhausted", "resets_at": 123, "scope": "personal", "source": "agy.result"}}}
        lim = limit_hold.lift(res)
        self.assertEqual((lim.reason, res["error_kind"], res["limit"]["resets_at"]), ("quota_exhausted", "rate_limited", 123))
        res = {"ok": False, "error": "rate_limited"}
        self.assertEqual((limit_hold.lift(res).reason, res["limit"]["source"]), ("rate_limited", "classify"))
        res = {"ok": False, "error": "x", "timing": {"limit": {"reason": "overloaded"}}}
        self.assertEqual((limit_hold.lift(res).reason, res["error_kind"]), ("overloaded", "overloaded"))
        for r in ({"ok": True}, {"ok": False, "error": "timeout"}, {"ok": False, "error_kind": "auth_required"}, None):
            self.assertIsNone(limit_hold.lift(r))
        self.assertNotIn("limit", {"ok": False, "error": "timeout"})

    def test_notice_lines(self):
        ra = int(NOW) + 6 * 86400 + 16 * 3600 + 5 * 60
        d = datetime.fromtimestamp(ra)
        lines = limit_hold.notice_lines("Gemini · Antigravity", L.Limit("quota_exhausted", ra), NOW)
        self.assertEqual(lines, [f"Gemini · Antigravity 사용 한도에 도달했습니다. {d.month}월 {d.day}일 {d.hour:02d}:{d.minute:02d}(6일 16시간 뒤)에 다시 사용할 수 있습니다.",
                                 limit_hold.GUIDE])
        same = int(NOW) + 2 * 3600 + 13 * 60
        d = datetime.fromtimestamp(same)
        self.assertEqual(limit_hold.notice_lines("Codex", {"reason": "rate_limited", "resets_at": same}, NOW)[0],
                         f"Codex 사용 한도에 도달했습니다. {d.hour:02d}:{d.minute:02d}(2시간 13분 뒤)에 다시 사용할 수 있습니다.")
        self.assertEqual(limit_hold.notice_lines("", L.Limit("rate_limited"), NOW)[0], "사용 한도에 도달했습니다. 한도가 풀린 뒤 다시 사용할 수 있습니다.")
        self.assertEqual(limit_hold.notice_lines("Claude · 로컬 CLI", L.Limit("overloaded"), NOW)[0], "Claude · 로컬 CLI 서버가 혼잡해 답하지 못했습니다. 잠시 뒤 다시 질문하세요.")
        for line in lines:                       # 합쇼체, 개인정보 없음
            self.assertTrue(line.endswith("니다.") or line.endswith("세요."), line)
        self.assertEqual([limit_hold.remain_text(s) for s in (30, 300, 3600, 7980, 86400, 577181)], ["1분 안", "5분", "1시간", "2시간 13분", "1일", "6일 16시간"])

    def test_hold(self):
        clock = [NOW]
        h = limit_hold.LimitHold(clock=lambda: clock[0])
        self.assertIsNone(h.note("codex.cli", None, L.Limit("overloaded")))                       # 혼잡은 걸지 않는다
        self.assertEqual(h.note("codex.cli", None, L.Limit("rate_limited")), NOW + limit_hold.UNKNOWN_HOLD_S)
        self.assertIsNotNone(h.get("codex.cli", "x"))
        clock[0] += limit_hold.UNKNOWN_HOLD_S + 1
        self.assertIsNone(h.get("codex.cli"))                                                       # 시각이 지나면 풀린다
        h.note("gemini.agy", "gemini", L.Limit("quota_exhausted", int(clock[0]) + 3600, "personal"))
        self.assertIsNotNone(h.get("gemini.agy", "gemini"))
        self.assertIsNone(h.get("gemini.agy", "claude_gpt"))                                        # agy 는 모델 묶음별
        h.note("claude.cli", "opus", L.Limit("quota_exhausted", int(clock[0]) + 3600, "personal"))
        self.assertIsNotNone(h.get("claude.cli", "sonnet"))                                         # 개인 한도는 경로 전체
        h.note("claude.oauth", "opus", L.Limit("quota_exhausted", int(clock[0]) + 3600, "model_group"))
        self.assertIsNone(h.get("claude.oauth", "sonnet"))
        self.assertEqual(h.note("codex.cli", None, L.Limit("quota_exhausted", int(clock[0]) + 99 * 86400)), clock[0] + limit_hold.MAX_HOLD_S)
        since = clock[0]
        self.assertFalse(h.release_if_recovered("codex.cli", None, since - 5, False))               # 건 뒤의 값이 아니면 풀지 않는다
        self.assertFalse(h.release_if_recovered("codex.cli", None, since + 5, True))                # 아직 한도
        self.assertTrue(h.release_if_recovered("codex.cli", None, since + 5, False))
        self.assertIsNone(h.get("codex.cli"))
        h.clear("claude.cli")
        self.assertIsNone(h.get("claude.cli", "opus"))

    def test_status_keeps_rate_limited_until_reset(self):
        clock = [NOW]
        c = StatusCache(clock=lambda: clock[0], ttl=300)
        c.set("gemini.agy", RouteStatus("rate_limited", checked_at=NOW, reason="quota_exhausted", resets_at=int(NOW) + 3600))
        clock[0] += 1000                                                     # TTL 이 지나도 리셋 전이면 유지
        self.assertEqual(c.get("gemini.agy").state, "rate_limited")
        self.assertEqual(c.get("gemini.agy").view()["resets_at"], int(NOW) + 3600)
        clock[0] = NOW + 3601                                                # 리셋이 지나면 확인 전
        self.assertEqual((c.get("gemini.agy").state, c.get("gemini.agy").reason), ("unknown", None))
        c.set("codex.cli", RouteStatus("rate_limited", checked_at=clock[0]))
        clock[0] += 301                                                      # 리셋을 모르면 TTL 그대로
        self.assertEqual(c.get("codex.cli").state, "unknown")


class ClaudeTapTest(unittest.TestCase):
    """claude.cli: 실행기·러너(답 캐시 재료)를 고치지 않고 popen 의 stdout 중계기가 한도 신호를 읽는다."""

    class _P:
        def __init__(self, lines):
            self.stdout = iter(lines)

    def test_tee_collects_rejected_event_and_result_text(self):
        seen, sunk = [], []
        lines = [json.dumps({"type": "system", "subtype": "init"}) + "\n",
                 json.dumps({"type": "rate_limit_event", "rate_limit_info": {"status": "rejected", "rateLimitType": "five_hour",
                                                                              "resetsAt": time.time() + 3600}}) + "\n",
                 json.dumps({"type": "result", "subtype": "success", "is_error": True, "result": "Claude AI usage limit reached"}) + "\n"]
        pop = usage_sources.wrap_popen(lambda *a, **k: self._P(list(lines)), lambda ws, extra=None: sunk.append(ws), on_limit=seen.append)
        out = list(pop(["claude", "--output-format", "stream-json"]).stdout)
        self.assertEqual(out, lines)                                         # 줄은 그대로 흐른다
        self.assertEqual([x.source for x in seen], ["claude.event", "claude.result"])
        self.assertEqual(len(sunk), 1)                                       # 사용량 중계는 그대로
        lim = claude_limit(seen)
        self.assertEqual((lim.reason, lim.source), ("quota_exhausted", "claude.result"))
        self.assertEqual(lim.resets_at, seen[0].resets_at)                   # 문구에 리셋이 없으면 이벤트의 값
        self.assertIsNone(claude_limit([]))

    def test_tee_without_sink_and_broken_lines(self):
        seen = []
        tee = usage_sources.TeeLines(iter(['{"type": "rate_limit_event", broken\n', '"is_error" "result" not json\n']), None, seen.append)
        self.assertEqual(len(list(tee)), 2)
        self.assertEqual(seen, [])


class RuntimeAgyTest(unittest.TestCase):
    """런타임 통합: 가짜 agy 가 한도 결과를 내면 rate_limited·limit·경로 상태·차단·재개."""

    def setUp(self):
        import test_agy_adapter as ta
        self.ta = ta

    def rt(self, scenario, clock=time.time):
        rig = self.ta.Rig(self, scenario, clock=clock)
        tmp = tempfile.mkdtemp(dir=TMP_ROOT)
        self.addCleanup(shutil.rmtree, tmp, True)
        rt = rig.runtime(self.ta.acked_store(tmp), clock)
        rt.usage.enabled = False                                             # 사용량 수집(가짜 agy usage)은 이 시험의 대상이 아니다
        return rig, rt

    def test_quota_result_is_rate_limited_with_reset_and_holds_the_route(self):
        rig, rt = self.rt("quota_result")
        t0 = time.time()
        res = rt.resolve(self.ta.ROUTE).ask_fn(self.ta.GOOD, wowdb=False, timeout=60)
        self.assertEqual((res["ok"], res["error"], res["error_kind"]), (False, "rate_limited", "rate_limited"))
        self.assertEqual((res["limit"]["reason"], res["limit"]["scope"], res["limit"]["source"]), ("quota_exhausted", "personal", "agy.result"))
        self.assertAlmostEqual(res["limit"]["resets_at"], t0 + 577181, delta=120)
        self.assertNotIn("final", [e for e in (res.get("timing") or {})])
        self.assertTrue(errors.skip_salvage(res))
        st = rt.status.get(self.ta.ROUTE)
        self.assertEqual((st.state, st.reason, st.resets_at), ("rate_limited", "quota_exhausted", res["limit"]["resets_at"]))
        self.assertTrue(st.message.startswith("한도 도달 · "), st.message)
        self.assertTrue(rt.resolve(self.ta.ROUTE).gate.passed)                # Gate 는 막지 않는다(보내기는 사용자 결정)
        self.assertEqual(len(rig.rows("p")), 1)
        again = rt.resolve(self.ta.ROUTE).ask_fn(self.ta.GOOD, wowdb=False, timeout=60)     # 차단 중: 실행하지 않고 같은 안내
        self.assertEqual((again["error_kind"], again["limit"]["held"], again["limit"]["resets_at"]), ("rate_limited", True, res["limit"]["resets_at"]))
        self.assertEqual(len(rig.rows("p")), 1)
        rt.limit_hold.clear(self.ta.ROUTE)                                   # 연결 확인 버튼이 하는 일(check 는 실제 agy 를 부르므로 여기서는 직접)
        rt.resolve(self.ta.ROUTE).ask_fn(self.ta.GOOD, wowdb=False, timeout=60)
        self.assertEqual(len(rig.rows("p")), 2)

    def test_hold_releases_after_the_reset_time(self):
        clock = [time.time()]
        rig, rt = self.rt("quota_group_result", clock=lambda: clock[0])
        res = rt.resolve(self.ta.ROUTE).ask_fn(self.ta.GOOD, wowdb=False, timeout=60)
        self.assertEqual(res["limit"]["scope"], "model_group")
        rt.resolve(self.ta.ROUTE).ask_fn(self.ta.GOOD, wowdb=False, timeout=60)
        self.assertEqual(len(rig.rows("p")), 1)
        clock[0] = res["limit"]["resets_at"] + 1                             # 리셋이 지나면 다시 부른다
        rt.resolve(self.ta.ROUTE).ask_fn(self.ta.GOOD, wowdb=False, timeout=60)
        self.assertEqual(len(rig.rows("p")), 2)

    def test_overloaded_does_not_hold_or_change_the_status(self):
        rig, rt = self.rt("overloaded_result")
        res = rt.resolve(self.ta.ROUTE).ask_fn(self.ta.GOOD, wowdb=False, timeout=60)
        self.assertEqual((res["error_kind"], res["limit"]["reason"]), ("overloaded", "overloaded"))
        self.assertNotEqual(rt.status.get(self.ta.ROUTE).state, "rate_limited")
        rt.resolve(self.ta.ROUTE).ask_fn(self.ta.GOOD, wowdb=False, timeout=60)
        self.assertEqual(len(rig.rows("p")), 2)

    def test_usage_view_shows_the_limit_and_recovery_releases_the_hold(self):
        clock = [time.time()]
        rig, rt = self.rt("quota_result", clock=lambda: clock[0])
        rt.usage.enabled = True
        rt.usage.collectors = {}                                             # 명령형 수집은 돌리지 않는다(값은 시험이 넣는다)
        rt.usage.collectors[self.ta.ROUTE] = type("C", (), {"kind": "command", "collect": lambda self: None})()
        res = rt.resolve(self.ta.ROUTE).ask_fn(self.ta.GOOD, wowdb=False, timeout=60)
        v = rt.usage.view(self.ta.ROUTE)
        self.assertTrue(U.at_limit(v), v)                                    # 창이 없었으면 한도 창을 만든다(리셋을 알 때)
        self.assertEqual(v["windows"][0]["resets_at"], res["limit"]["resets_at"])
        clock[0] += 60                                                       # 사용량 조회가 회복을 알려 주면 차단이 풀린다
        rt.usage.store.replace(self.ta.ROUTE, [{"id": "week", "used_pct": 10, "resets_at": res["limit"]["resets_at"], "scope": None}], clock[0])
        rt.resolve(self.ta.ROUTE).ask_fn(self.ta.GOOD, wowdb=False, timeout=60)
        self.assertEqual(len(rig.rows("p")), 2)


class CodexExecutorLimitTest(unittest.TestCase):
    """codex 실행기(가짜 codex): turn.failed 의 한도 문구 → final subtype rate_limited + timing.limit(원문 없음)."""

    def test_turn_failed_limit_carries_reason_and_reset(self):
        import test_codex_executor as tc
        rig = tc.Rig(self, "exec_usage_limit_at")
        res = rig.run()
        self.assertEqual(rig.finals()[0]["subtype"], "rate_limited")
        lim = res.extras["timing"]["limit"]
        self.assertEqual((lim["reason"], lim["scope"], lim["source"]), ("quota_exhausted", "personal", "codex.message"))
        d = datetime.fromtimestamp(lim["resets_at"])
        self.assertEqual((d.hour, d.minute), (15, 45))
        self.assertLess(lim["resets_at"] - time.time(), 86400 + 60)
        self.assertNotIn("usage limit", json.dumps(rig.events) + json.dumps(res.extras))
        rig = tc.Rig(self, "exec_rate_limit")                                # "Try again later.": 리셋 모름
        self.assertEqual(rig.run().extras["timing"]["limit"]["resets_at"], None)
        rig = tc.Rig(self, "exec_other_failed")
        self.assertNotIn("limit", rig.run().extras["timing"])


class OauthLoopLimitTest(unittest.TestCase):
    """claude.oauth(모의 Messages 서버, 127.0.0.1): 429 의 통합 한도 헤더 → TransportError.limit → timing.limit, 529 두 번 → overloaded."""

    def test_429_unified_headers_reach_the_run_result(self):
        sys.path.insert(0, str(HERE / "testdata"))
        import test_loop_executor as tl
        from mock_messages import MockMessages, reply, text_block
        ra = int(time.time()) + 5400
        with MockMessages([{"status": 429, "headers": {"anthropic-ratelimit-unified-status": "rejected", "anthropic-ratelimit-unified-reset": str(ra)},
                            "body": {"error": {"type": "rate_limit_error"}}}]) as m:
            res, evs, _h = tl.run_loop(m, tl.make_req())
        self.assertEqual((res.end, res.error.message), ("error", "rate_limited"))
        self.assertEqual(res.extras["timing"]["limit"], {"reason": "quota_exhausted", "resets_at": ra, "scope": "personal", "source": "http.429"})
        self.assertEqual([e["subtype"] for e in evs if e["type"] == "final"], ["rate_limited"])
        with MockMessages([{"status": 529}, {"status": 529}, {"reply": reply(text_block("never"))}]) as m:
            res, evs, _h = tl.run_loop(m, tl.make_req())
        self.assertEqual((res.error.message, res.extras["error_kind"], res.extras["timing"]["limit"]["reason"]), ("overloaded", "overloaded", "overloaded"))


class StatusRecoveryTest(unittest.TestCase):
    """한도가 풀리면(질의 성공, 사용량 회복) 경로 상태가 한도 전 상태로 돌아온다(리셋 시각까지 기다리지 않는다)."""

    def rt(self):
        from test_connect import runtime
        rt = runtime()
        rt.usage.enabled = False
        rt.status.set("codex.cli", RouteStatus("logged_in", checked_at=time.time()))
        rt._note_result("codex.cli", {"ok": False, "error": "rate_limited",
                                      "timing": {"limit": {"reason": "quota_exhausted", "resets_at": int(time.time()) + 6 * 86400}}})
        self.assertEqual(rt.status.get("codex.cli").state, "rate_limited")
        self.assertIsNotNone(rt.limit_hold.get("codex.cli"))
        return rt

    def test_success_clears_the_limit(self):
        rt = self.rt()
        rt._note_result("codex.cli", {"ok": True, "lines": ["x"]})
        st = rt.status.get("codex.cli")
        self.assertEqual((st.state, st.reason, st.resets_at), ("logged_in", None, None))
        self.assertIsNone(rt.limit_hold.get("codex.cli"))

    def test_usage_recovery_releases_the_hold_and_the_status(self):
        rt = self.rt()
        rt.usage.collectors = {"codex.cli": type("C", (), {"kind": "command", "collect": lambda self: None})()}
        rt.usage.ready = lambda r: True
        rt.usage.store.replace("codex.cli", [{"id": "week", "used_pct": 5, "resets_at": int(time.time()) + 86400}], time.time() + 5)
        self.assertIsNone(rt._limit_refusal("codex.cli", None))
        self.assertEqual(rt.status.get("codex.cli").state, "logged_in")


class ClaudeCliRuntimeTest(unittest.TestCase):
    """claude.cli 런타임 통합(가짜 claude): rejected 이벤트와 오류 결과 문구 → 결과 limit·상태·차단. 실행기·러너는 그대로."""

    def test_query_limit_through_the_runtime(self):
        import test_connect_cli as tcc
        from wask.connect.model_directory import ModelDirectory
        from wask.connect.runtime import ConnectRuntime
        a, ctx = tcc.make("query_limit")
        rt = ConnectRuntime(None, None, cache_route=sv.cache_route, environ=ctx.environ, auth_context=ctx, model_dir=ModelDirectory(None))
        rt.usage.enabled = False
        t0 = time.time()
        res = rt.snapshot().ask_fn(dict(tcc.GOOD))
        tcc.join_reapers(10)
        self.assertEqual((res["ok"], res["error_kind"], res["limit"]["reason"], res["limit"]["source"]), (False, "rate_limited", "quota_exhausted", "claude.result"))
        self.assertAlmostEqual(res["limit"]["resets_at"], t0 + 7200, delta=60)
        self.assertEqual(rt.status.get("claude.cli").state, "rate_limited")
        again = rt.snapshot().ask_fn(dict(tcc.GOOD))
        self.assertTrue(again["limit"]["held"])


# ---------------------------------------------------------------- agy 사용량 새 모양(2026-12-09, 결제 뒤): 묶음 둘 × (주간, 5시간), 미사용 묶음의 리셋은 epoch 0
def agy_usage(g_week=1.0, g_5h=1.0, c_week=1.0, c_5h=1.0, c_reset="1970-01-01T00:00:00Z", ids=False):
    def b(bid, name, window, rem, reset):
        out = {"name": name, "description": "", "window": window, "remaining_fraction": rem, "reset_time": reset}
        if ids:
            out["id"] = bid
        return out
    return json.dumps({"status": "SUCCESS", "conversation_id": "conv-secret", "response": "", "command": {"data": {"groups": [
        {"name": "Gemini Models", "description": "x", "buckets": [b("gemini-weekly", "Weekly Limit Remaining", "weekly", g_week, "2026-12-15T17:42:31Z"),
                                                                   b("gemini-5h", "Five Hour Limit Remaining", "five_hour", g_5h, "2026-12-08T22:42:31Z")]},
        {"name": "Claude and GPT models", "description": "x", "buckets": [b("cg-weekly", "Weekly Limit Remaining", "weekly", c_week, c_reset),
                                                                           b("cg-5h", "Five Hour Limit Remaining", "five_hour", c_5h, c_reset)]}]}}})


class AgyUsageShapeTest(unittest.TestCase):
    NOW = datetime(2026, 12, 8, 18, 0, tzinfo=timezone.utc).timestamp()

    def entry(self, **kw):
        return {"as_of": int(self.NOW) - 5, "source": "command", "windows": usage_sources.parse_agy_usage(agy_usage(**kw))}

    def test_parse_four_buckets_with_epoch_zero_as_unknown(self):
        for ids in (False, True):
            ws = usage_sources.parse_agy_usage(agy_usage(ids=ids))
            self.assertEqual(len(ws), 4, ids)
            self.assertEqual(len({w["id"] for w in ws}), 4, ids)                       # 두 묶음의 같은 주기도 id 가 겹치지 않는다
            self.assertEqual([w["scope"] for w in ws], ["gemini", "gemini", "claude_gpt", "claude_gpt"])
            self.assertEqual([U.window_secs(w["id"]) for w in ws], [604800, 18000, 604800, 18000], [w["id"] for w in ws])
            self.assertEqual([w["resets_at"] for w in ws][2:], [None, None])            # 1970-01-01 은 모름(음수 남은 시간·1970년 표시 없음)
            self.assertEqual({w["used_pct"] for w in ws}, {0})
            self.assertNotIn("conv-secret", json.dumps(ws))

    def test_unknown_model_shows_every_group_and_binds_the_earliest_reset(self):
        v = U.view("gemini.agy", self.entry(g_5h=0.99), now=self.NOW, model=None)
        self.assertEqual(len(v["windows"]), 4)                                         # 기본 모델(계열 모름): 쓰지 않은(0%) 묶음·주간 창도 접어 숨기지 않는다
        self.assertEqual(v["binding"], [w["id"] for w in v["windows"] if w["scope"] == "gemini" and U.window_secs(w["id"]) == 18000][0])
        self.assertFalse(U.at_limit(v))
        vg = U.view("gemini.agy", self.entry(), now=self.NOW, model="Gemini 3 Pro")
        self.assertEqual({w["scope"] for w in vg["windows"]}, {"gemini"})               # 계열을 알면 쓰지 않은 다른 묶음은 접는다(36h 3절)

    def test_exhausted_windows(self):
        fivehour = U.view("gemini.agy", self.entry(g_5h=0.0), now=self.NOW, model=None)
        self.assertTrue(U.at_limit(fivehour))
        self.assertEqual(U.window_secs(fivehour["binding"]), 18000)
        weekly = U.view("gemini.agy", self.entry(g_week=0.0), now=self.NOW, model=None)
        self.assertTrue(U.at_limit(weekly))
        self.assertEqual(U.window_secs(weekly["binding"]), 604800)                      # 한도에 닿은 창이 리셋이 이른 창보다 앞선다
        cg = self.entry(c_week=0.0)
        self.assertTrue(U.at_limit(U.view("gemini.agy", cg, now=self.NOW, model=None)))           # 모르면 막힌 묶음을 보인다
        vg = U.view("gemini.agy", cg, now=self.NOW, model="Gemini 3 Pro")
        self.assertFalse(U.at_limit(vg))                                               # Gemini 모델에는 Claude·GPT 묶음 소진이 막대가 아니다
        self.assertTrue(U.at_limit(U.view("gemini.agy", cg, now=self.NOW, model="Claude Sonnet")))
        cgv = U.view("gemini.agy", cg, now=self.NOW, model=None)
        self.assertEqual([w["resets_at"] for w in cgv["windows"] if w["id"] == cgv["binding"]], [None])   # 리셋 모름: "한도 도달" 만

    def test_window_phrases_in_limit_errors(self):
        lim = L.from_agy_result({"status": "ERROR", "error": "Five hour limit reached. Resets in 4h59m."}, NOW)
        self.assertEqual((lim.reason, lim.resets_at), ("quota_exhausted", int(NOW) + 4 * 3600 + 59 * 60))
        lim = L.from_agy_result({"status": "ERROR", "error": "Weekly quota exhausted for this model group. Resets in 160h."}, NOW)
        self.assertEqual((lim.reason, lim.scope), ("quota_exhausted", "model_group"))
        self.assertIsNone(L.from_agy_result({"status": "ERROR", "error": "Five Hour Limit Remaining"}, NOW))
        self.assertIsNone(L.resets_from_text("resets at 1970-01-01T00:00:00Z", NOW))

    def test_hold_follows_the_matching_group_when_the_model_is_unknown(self):
        from test_connect import runtime
        rt = runtime()
        rt.usage.enabled = False
        ws = usage_sources.parse_agy_usage(agy_usage(g_week=0.0))
        rt.usage.store.replace("gemini.agy", ws, time.time())
        week = [w for w in ws if w["scope"] == "gemini" and U.window_secs(w["id"]) == 604800][0]
        rt._note_result("gemini.agy", {"ok": False, "error": "rate_limited",
                                       "timing": {"limit": {"reason": "quota_exhausted", "resets_at": week["resets_at"] - 40, "scope": "personal"}}})
        self.assertIsNotNone(rt.limit_hold.get("gemini.agy", None))                    # 기본 모델: 막힌 묶음이 있으면 막는다
        self.assertIsNotNone(rt.limit_hold.get("gemini.agy", "gemini"))
        self.assertIsNone(rt.limit_hold.get("gemini.agy", "claude_gpt"))               # 다른 묶음 모델은 막지 않는다


# ---------------------------------------------------------------- 사용량
class UsageLimitTest(unittest.TestCase):
    def store(self, clock):
        return U.UsageStore(None, clock=lambda: clock[0])

    def test_mark_full_picks_the_window_with_the_matching_reset(self):
        clock = [NOW]
        s = self.store(clock)
        s.replace("gemini.agy", [{"id": "5h", "used_pct": 95, "resets_at": int(NOW) + 3600}, {"id": "week", "used_pct": 40, "resets_at": int(AGY_USAGE_RESET)}], NOW)
        s.mark_full("gemini.agy", NOW, int(AGY_USAGE_RESET) - 44)            # 오류의 리셋(초 단위 차이) → 주간 창(가장 많이 찬 5시간 창이 아니라)
        ws = {w["id"]: w for w in s.get("gemini.agy")["windows"]}
        self.assertEqual((ws["week"]["status"], ws["week"]["used_pct"], ws["5h"]["status"]), ("full", 100, None))
        s.replace("codex.cli", [{"id": "5h", "used_pct": 95, "resets_at": int(NOW) + 3600}, {"id": "week", "used_pct": 40, "resets_at": int(NOW) + 86400}], NOW)
        s.mark_full("codex.cli", NOW)                                        # 리셋을 모르면 가장 많이 찬 창
        self.assertEqual({w["id"]: w["status"] for w in s.get("codex.cli")["windows"]}, {"5h": "full", "week": None})

    def test_mark_full_creates_a_limit_window_only_with_a_known_reset(self):
        clock = [NOW]
        s = self.store(clock)
        s.mark_full("claude.oauth", NOW)
        self.assertIsNone(s.get("claude.oauth"))
        s.mark_full("claude.oauth", NOW, int(NOW) + 600)
        (w,) = s.get("claude.oauth")["windows"]
        self.assertEqual((w["id"], w["status"], w["resets_at"]), ("limit", "full", int(NOW) + 600))

    def test_unsupported_route_shows_the_limit_until_the_reset(self):
        clock = [NOW]
        s = self.store(clock)
        s.mark_full("claude.oauth", NOW, int(NOW) + 600)
        hub = U.UsageHub(s, collectors={}, clock=lambda: clock[0])
        v = hub.view("claude.oauth")
        self.assertEqual((v["state"], v["binding"], v["level"]), ("ok", "limit", "danger"))
        self.assertTrue(U.at_limit(v))
        clock[0] += 601
        self.assertEqual(hub.view("claude.oauth")["state"], "unsupported")

    def test_held_refusals_do_not_mark(self):
        clock = [NOW]
        s = self.store(clock)
        s.replace("codex.cli", [{"id": "5h", "used_pct": 50, "resets_at": int(NOW) + 3600}], NOW)
        hub = U.UsageHub(s, collectors={}, clock=lambda: clock[0])
        hub.note_result("codex.cli", {"ok": False, "error_kind": "rate_limited", "limit": {"reason": "rate_limited", "held": True}})
        self.assertEqual(s.get("codex.cli")["windows"][0]["used_pct"], 50)
        hub.note_result("codex.cli", {"ok": False, "error_kind": "rate_limited", "limit": {"reason": "quota_exhausted", "resets_at": int(NOW) + 3600}})
        self.assertEqual(s.get("codex.cli")["windows"][0]["status"], "full")

    def test_at_limit(self):
        self.assertFalse(U.at_limit({}))
        self.assertFalse(U.at_limit({"binding": "5h", "windows": [{"id": "5h", "used_pct": 99, "status": None, "reset_passed": False}]}))
        self.assertTrue(U.at_limit({"binding": "5h", "windows": [{"id": "5h", "used_pct": None, "status": "full", "reset_passed": False}]}))
        self.assertFalse(U.at_limit({"binding": "5h", "windows": [{"id": "5h", "used_pct": 100, "status": "full", "reset_passed": True}]}))


# ---------------------------------------------------------------- 서비스
LIMIT = {"reason": "quota_exhausted", "resets_at": None, "scope": "personal", "source": "agy.result"}


class ServiceLimitTest(unittest.TestCase):
    def env(self, fn, fast=False):
        from test_service import Env
        e = Env()
        self.addCleanup(e.close)
        e.svc.ask_fn = fn
        e.svc.fast_enabled = fast
        return e

    def rec(self, e):
        (r,) = list(e.svc._recs.values())
        return r

    def test_single_path_answers_with_the_notice_without_salvage_or_facts(self):
        calls = []
        ra = int(time.time()) + 3 * 3600

        def ask(q, tier="deep", evidence=None, timeout=None, on_event=None):
            calls.append(tier)
            return {"ok": False, "error": "rate_limited", "error_kind": "rate_limited", "limit": {**LIMIT, "resets_at": ra},
                    "tool_events": [{"name": "mcp__wowlocal__x", "body": "{}", "ok": True}]}
        from test_service import BASE_Q, QC
        e = self.env(ask)
        e.frame("Q", **BASE_Q, qid=f"{QC}-001", slot="1")
        e.settle()
        self.assertEqual(calls, ["deep"])                                    # salvage 를 부르지 않았다
        r = self.rec(e)
        self.assertEqual((r["status"], r["err"], r["conf"]), ("done", "rate_limited", "low"))
        self.assertEqual(r["lines"], limit_hold.notice_lines("", L.Limit("quota_exhausted", ra), time.time())[:1] + [limit_hold.GUIDE])
        self.assertEqual({k: r["limit"][k] for k in ("reason", "scope", "resets_at")}, {"reason": "quota_exhausted", "scope": "personal", "resets_at": ra})
        self.assertIn("limit", sv.summary(r))
        self.assertEqual(e.cache.data, {})                                   # 캐시하지 않는다
        self.assertEqual(dict(e.svc.histories), {})                          # 대화 이력에 넣지 않는다
        self.assertNotIn(sv.FALLBACK_HEAD, r["lines"])
        from test_service import read_slot
        self.assertIn("사용 한도에 도달했습니다", read_slot(e.tmp / "slots", 1))      # 게임에는 안내 줄이 답으로 간다(애드온은 바꾸지 않는다)

    def test_classified_only_failure_still_gets_a_notice(self):
        def ask(q, tier="deep", evidence=None, timeout=None, on_event=None):
            return {"ok": False, "error": "rate_limited"}
        from test_service import BASE_Q, QC
        e = self.env(ask)
        e.frame("Q", **BASE_Q, qid=f"{QC}-001", slot="1")
        e.settle()
        r = self.rec(e)
        self.assertEqual((r["status"], r["err"], r["limit"]["reason"], r["limit"]["source"]), ("done", "rate_limited", "rate_limited", "classify"))
        self.assertEqual(r["lines"][0], "사용 한도에 도달했습니다. 한도가 풀린 뒤 다시 사용할 수 있습니다.")

    def test_other_failures_keep_the_existing_path(self):
        def ask(q, tier="deep", evidence=None, timeout=None, on_event=None):
            return {"ok": False, "error": "timeout"}
        from test_service import BASE_Q, QC
        e = self.env(ask)
        e.frame("Q", **BASE_Q, qid=f"{QC}-001", slot="1")
        e.settle()
        r = self.rec(e)
        self.assertEqual(r["status"], "error")
        self.assertIsNone(r.get("limit"))

    def test_multi_path_ends_early_with_the_notice(self):
        calls, gate = [], threading.Event()

        def ask(q, tier="deep", evidence=None, timeout=None, on_event=None, proc_holder=None):
            calls.append(tier)
            if tier == "deep":
                gate.wait(5)                                                 # fast 의 한도 결과가 먼저 온다
            return {"ok": False, "error": "rate_limited", "error_kind": "rate_limited", "limit": dict(LIMIT)}
        from test_service import BASE_Q, QC
        e = self.env(ask, fast=True)
        e.frame("Q", **{**BASE_Q, "intent": "ask", "text": "늑대 어디"}, qid=f"{QC}-001", slot="1")
        e.svc.poll_once()
        end = time.time() + 10
        while time.time() < end and not any(r.get("status") == "done" for r in e.svc._recs.values()):
            time.sleep(0.02)
        gate.set()
        e.svc.jobs.join()
        r = self.rec(e)
        self.assertEqual((r["status"], r["err"], r["limit"]["reason"]), ("done", "rate_limited", "quota_exhausted"))
        self.assertNotIn("salvage", calls)
        self.assertEqual(e.cache.data, {})

    def test_deep_limit_after_a_fast_answer_keeps_the_fast_answer(self):
        def ask(q, tier="deep", evidence=None, timeout=None, on_event=None, proc_holder=None):
            if tier == "fast":
                return {"ok": True, "lines": ["빠른 답"], "conf": "mid", "src": "x"}
            time.sleep(0.3)
            return {"ok": False, "error": "rate_limited", "error_kind": "rate_limited", "limit": dict(LIMIT)}
        from test_service import BASE_Q, QC
        e = self.env(ask, fast=True)
        e.frame("Q", **{**BASE_Q, "intent": "ask", "text": "늑대 어디"}, qid=f"{QC}-001", slot="1")
        e.settle()
        end = time.time() + 10
        while time.time() < end and self.rec(e).get("status") != "done":
            time.sleep(0.02)
        r = self.rec(e)
        self.assertEqual((r["status"], r["err"], r["lines"], r["limit"]["partial"]), ("done", "rate_limited", ["빠른 답"], True))

    def test_overloaded_notice(self):
        def ask(q, tier="deep", evidence=None, timeout=None, on_event=None):
            return {"ok": False, "error": "overloaded", "error_kind": "overloaded", "limit": {"reason": "overloaded"}}
        from test_service import BASE_Q, QC
        e = self.env(ask)
        e.frame("Q", **BASE_Q, qid=f"{QC}-001", slot="1")
        e.settle()
        r = self.rec(e)
        self.assertEqual((r["err"], r["lines"][0]), ("overloaded", "제공자 서버가 혼잡해 답하지 못했습니다. 잠시 뒤 다시 질문하세요."))


class TraceLimitTest(unittest.TestCase):
    def test_trace_records_reason_scope_reset_only(self):
        store = playground_trace.TraceStore()
        store.begin("PL0-1")
        fn = store.tap("PL0-1", lambda q, on_event=None, tier="deep": {"ok": False, "error_kind": "rate_limited",
                                                                       "limit": {"reason": "quota_exhausted", "scope": "personal", "resets_at": 1999999999,
                                                                                 "source": "agy.result", "raw": "SECRET"}})
        fn({}, on_event=lambda ev: None, tier="deep")
        got = store.get("PL0-1")
        (ev,) = [x for x in got["events"] if x["type"] == "limit"]
        self.assertEqual({k: ev.get(k) for k in ("subtype", "reason", "scope", "resets_at")},
                         {"subtype": "rate_limited", "reason": "quota_exhausted", "scope": "personal", "resets_at": 1999999999})
        self.assertNotIn("SECRET", json.dumps(store.get("PL0-1", raw=True)))


# ---------------------------------------------------------------- 대시보드 순수 함수(node)
class DashboardLimitJsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.node = shutil.which("node")
        root = HERE / "dashboard"
        pat = re.compile(r"// @pure-start (\w+)[^\n]*\n(.*?)// @pure-end \1", re.S)
        cls.usage = {m.group(1): m.group(2) for m in pat.finditer((root / "usage.js").read_text(encoding="utf-8"))}
        cls.pg = {m.group(1): m.group(2) for m in pat.finditer((root / "playground.js").read_text(encoding="utf-8"))}

    def run_js(self, src, body):
        if not self.node:
            self.skipTest("node 없음")
        script = src + "\nprocess.stdout.write(JSON.stringify((() => {\n" + body + "\n})()));\n"
        with tempfile.TemporaryDirectory(dir=TMP_ROOT) as d:
            f = Path(d) / "case.js"
            f.write_text(script, encoding="utf-8")
            r = subprocess.run([self.node, str(f)], cwd=d, capture_output=True, text=True, encoding="utf-8", timeout=30,
                               env={**os.environ, "TZ": "Asia/Seoul"})
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_limit_badge_status_and_send_warning(self):
        now = 1765200000                                                     # 2025-12-08 13:20 UTC
        ra = now + 6 * 86400 + 16 * 3600 + 30 * 60
        out = self.run_js(self.usage["usage"], f"""
          const now = {now}, ra = {ra};
          return {{
            q: limitBadge({{reason: 'quota_exhausted', resets_at: ra, scope: 'personal'}}, now),
            held: limitBadge({{reason: 'rate_limited', resets_at: null, held: true}}, now),
            over: limitBadge({{reason: 'overloaded'}}, now),
            part: limitBadge({{reason: 'quota_exhausted', resets_at: ra, partial: true}}, now),
            none: limitBadge(null, now), bad: limitBadge({{reason: 'x'}}, now),
            st: limitStatusText({{state: 'rate_limited', resets_at: ra}}, now), st0: limitStatusText({{state: 'rate_limited'}}, now),
            warn: sendWarning({{route: 'gemini.agy', state: 'ok', binding: 'week', windows: [{{id: 'week', label: '주간', used_pct: 100, status: 'full', resets_at: ra, reset_passed: false}}]}}, now),
            fine: sendWarning({{route: 'gemini.agy', state: 'ok', binding: 'week', windows: [{{id: 'week', label: '주간', used_pct: 40, status: null, resets_at: ra, reset_passed: false}}]}}, now),
            date: fmtDate(ra),
          }};""")
        self.assertEqual(out["q"], {"short": "한도 도달", "long": f"사용 한도에 도달해 답 대신 안내를 보냈습니다 · {out['date']} 리셋(6일 16시간 뒤)", "level": "danger"})
        self.assertEqual(out["held"]["long"], "사용 한도에 도달해 답 대신 안내를 보냈습니다 · 한도 동안 호출하지 않음")
        self.assertEqual((out["over"]["short"], out["over"]["level"]), ("서버 혼잡", "warn"))
        self.assertEqual(out["part"], {"short": "한도 도달(자세한 답)", "long": f"자세한 답이 사용 한도에 걸려 빠른 답만 전달됐습니다 · {out['date']} 리셋(6일 16시간 뒤)",
                                       "level": "danger"})
        self.assertIsNone(out["none"])
        self.assertIsNone(out["bad"])
        self.assertEqual(out["st"], f"사용 한도에 도달함 · {out['date']} 리셋(6일 16시간 뒤)")
        self.assertEqual(out["st0"], "사용 한도에 도달함")
        self.assertEqual(out["warn"], f"이 경로는 사용 한도에 도달했습니다. {out['date']}(6일 16시간 뒤) 리셋 예정입니다. 보내도 한도 안내만 받습니다.")
        self.assertEqual(out["fine"], "")
        for text in (out["q"]["long"], out["st"], out["warn"]):
            self.assertNotIn("칩", text)
            for old in ("예전에는", "이제 "):
                self.assertNotIn(old, text)

    def test_playground_route_warning_for_rate_limited(self):
        out = self.run_js(self.pg["pgbase"] + self.pg["pgroute"], """
          const r = {id: 'gemini.agy', selectable: true, status: {state: 'rate_limited'}};
          const o = {id: 'codex.cli', selectable: true, status: {state: 'logged_out'}};
          return [routeWarn(r, null), routeWarn(o, null), stateText({state: 'rate_limited'})];""")
        self.assertEqual(out, ["이 경로는 사용 한도에 도달했습니다. 보내도 한도 안내만 받습니다.", "이 경로는 지금 상태에서 질문을 거부할 수 있습니다.", "사용 한도에 도달함"])


if __name__ == "__main__":
    unittest.main()
