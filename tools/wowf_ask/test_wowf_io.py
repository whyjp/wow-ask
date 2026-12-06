"""wowf.io 질문별 소량 조회(wowf_io.py, wowlocal 도구 wowf_io_lookup) 시험. 네트워크는 가짜 get 으로 바꾼다(실제 사이트 호출 없음)."""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import wask.claude_runner as cr  # noqa: E402
import wask.local_mcp as LM  # noqa: E402
import wask.wowf_io as W  # noqa: E402

PAGE = """<html><body><nav>메뉴 PvP 통계 캐릭터</nav><main class="x"><h1 class="t">40레벨 <b>탈것</b></h1><div>광고</div>
<table><thead><tr><th>종족</th><th>가격</th></tr></thead><tbody>
<tr><td><button>인간</button><p><span>초급 타기 · 말 타기</span><span>교관 · 랜들 헌터 (엘윈 숲)</span></p></td>
<td><span class="text-ink-2">초급 타기</span> <span class="inline-flex" aria-label="90g" role="img"><span class="inline-flex items-center gap-0.5">90<img src="https://assets.wowf.io/icons/ui/coin-gold.png" alt=""/></span><span class="inline-flex items-center gap-0.5">0<img src="https://assets.wowf.io/icons/ui/coin-silver.png" alt=""/></span></span></td></tr>
<tr><td>드워프</td><td><span aria-label="900g 5s" role="img"></span></td></tr></tbody></table>
<script>var secret = 1;</script></main><footer>비공식 팬 사이트입니다.</footer></body></html>"""


class Clock:
    def __init__(self, t=1_000_000.0):
        self.t, self.slept = t, []

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.slept.append(round(s, 3))
        self.t += s


class PathRules(unittest.TestCase):
    def test_allowed(self):
        for p in ("/ko/level-up/mounts", "/ko/items/2411", "/ko/quests/97045", "/ko/news/forever-hotfixes-dec-3", "/ko/races",
                  "/ko/zones/mount-hyjal", "/ko/legacy", "/ko/professions/supply-crates", "/ko/pvp/ranks", "https://wowf.io/ko/items/2411/"):
            self.assertTrue(W.check_path(p).startswith("/ko/"), p)

    def test_players_denied(self):
        for p in ("/ko/players", "/ko/players/guilds", "/ko/players/pvp/ranking", "/players/x", "https://wowf.io/ko/players/abc"):
            with self.assertRaises(W.WowfIoError) as cm:
                W.check_path(p)
            self.assertIn("/players/", str(cm.exception), p)

    def test_other_paths_denied(self):
        for p in ("/ko", "/en/items/2411", "/ko/items/abc", "/ko/items/2411?x=1", "/ko/../ko/items/1", "/ko/auction-house",
                  "/ko/items/2411#a", "https://evil.example/ko/items/1", "/ko/news/" + "a" * 90, "", None, 5,
                  "/ko/items/２４１１", "/ko/items/٢٤١١"):                          # 전각·아랍 숫자(re.ASCII)
            with self.assertRaises(W.WowfIoError, msg=repr(p)):
                W.check_path(p)


class Extract(unittest.TestCase):
    def test_main_only_money_rows(self):
        title, facts, truncated = W.extract(PAGE)
        self.assertEqual(title, "40레벨 탈것")
        self.assertFalse(truncated)
        joined = "\n".join(facts)
        self.assertIn("초급 타기 90골드", joined)
        self.assertIn("900골드 5실버", joined)
        self.assertIn("랜들 헌터 (엘윈 숲)", joined)
        for bad in ("메뉴", "비공식 팬 사이트", "secret", "광고", "coin-gold"):
            self.assertNotIn(bad, joined)
        self.assertLessEqual(sum(len(f.encode()) for f in facts), W.MAX_FACT_BYTES)

    def test_unclosed_blocks_are_linear(self):
        import time
        page = "<main><h1>제목</h1><p>앞줄</p>" + "<script x>" * 8000 + "</main>"
        t0 = time.perf_counter()
        _t, facts, _tr = W.extract(page)
        self.assertLess(time.perf_counter() - t0, 0.2)                 # 정규식 [\s\S]*? 방식은 8,000개에서 약 4초(2차 시간)
        self.assertEqual(facts, ["제목", "앞줄"])                         # 닫히지 않은 블록 뒤는 버린다
        _t, facts, _tr = W.extract("<main><h1>제목</h1><p>앞줄</p><SCRIPT>숨김</script><p>뒷줄</p><style>스타일</style>"
                                   "<svg><path/></svg><noscript>노</noscript><p>끝줄</p></main>")
        self.assertEqual(facts, ["제목", "앞줄", "뒷줄", "끝줄"])

    def test_attribute_order_and_class_independent(self):
        page = ('<main><h1>t</h1><table><tr><td>초급 타기</td><td><span role="img" data-x="1" aria-label="90g">'
                '<span class="flex gap-1">90 <img alt="" src="/i/coin-gold.png"></span></span></td></tr></table></main>')
        _t, facts, _tr = W.extract(page)
        self.assertEqual(facts, ["초급 타기 | 90골드"])

    def test_unparsed_markup_is_an_explicit_failure(self):
        with self.assertRaises(W.ParseError):
            W.extract("<html><body><table><tr><td>90</td></tr></table></body></html>")      # <main> 없음
        with self.assertRaises(W.ParseError):                                               # 금액 표기가 바뀌어 동전 아이콘이 남음
            W.extract('<main><td><b>90<img src="/coin-gold.png"/>5<img src="/coin-silver.png"/></b></td></main>')

    def test_byte_cut_marks_truncated(self):
        rows = "".join(f"<p>{'가' * 150} {i}</p>" for i in range(20))           # 20줄(60줄 상한 아래) × 약 450B > 3000B
        _t, facts, truncated = W.extract(f"<main><h1>t</h1>{rows}</main>")
        self.assertTrue(truncated)
        self.assertLess(len(facts), 20)


class Fetching(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="wowf_io_"))
        self.clock = Clock()
        self.calls = []

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def client(self, status=200, page=PAGE, exc=None, **kw):
        def get(url, timeout):
            self.calls.append((url, timeout))
            if exc:
                raise exc
            return status, page
        return W.WowfIo(cache_dir=self.dir, get=get, clock=self.clock, sleep=self.clock.sleep, **kw)

    def test_result_shape_and_cache(self):
        c = self.client()
        r = c.lookup("/ko/level-up/mounts")
        self.assertEqual(list(r), ["source", "url", "fetched_at", "status", "title", "facts", "facts_truncated", "cached"])
        self.assertEqual((r["source"], r["url"], r["status"], r["cached"]), ("wowf.io", "https://wowf.io/ko/level-up/mounts", "community", False))
        self.assertEqual(self.calls, [("https://wowf.io/ko/level-up/mounts", W.TIMEOUT_S)])
        r2 = self.client().lookup("/ko/level-up/mounts/")              # 새 프로세스여도 디스크 캐시
        self.assertTrue(r2["cached"])
        self.assertEqual(len(self.calls), 1)
        self.clock.t += W.TTL_S + 1                                     # TTL 이 지나면 다시 읽는다
        self.assertFalse(self.client().lookup("/ko/level-up/mounts")["cached"])
        self.assertEqual(len(self.calls), 2)

    def test_min_interval_between_requests_across_instances(self):
        self.client().lookup("/ko/items/1")
        self.client().lookup("/ko/items/2")                             # 다른 인스턴스(다른 프로세스 흉내)도 기록 파일로 간격을 지킨다
        self.assertEqual(self.clock.slept, [W.MIN_INTERVAL_S])
        self.clock.t += 60
        self.client().lookup("/ko/items/3")
        self.assertEqual(self.clock.slept, [W.MIN_INTERVAL_S])

    def test_failures_are_honest_and_cached_briefly(self):
        with self.assertRaises(W.WowfIoError) as cm:
            self.client(status=404, page="").lookup("/ko/items/18241")
        self.assertIn("확인하지 못했다고 답합니다", str(cm.exception))
        with self.assertRaises(W.WowfIoError):
            self.client().lookup("/ko/items/18241")                    # 실패 캐시(10분) 안에서는 다시 요청하지 않는다
        self.assertEqual(len(self.calls), 1)
        with self.assertRaises(W.WowfIoError) as cm:
            self.client(exc=TimeoutError()).lookup("/ko/items/5")
        self.assertIn("TimeoutError", str(cm.exception))
        self.assertIn("확인하지 못했다고", str(cm.exception))

    def test_timeout_is_failure_cached(self):
        with self.assertRaises(W.WowfIoError):
            self.client(exc=TimeoutError()).lookup("/ko/items/6")
        with self.assertRaises(W.WowfIoError) as cm:
            self.client().lookup("/ko/items/6")                        # 10분 안에는 다시 기다리지 않는다(간격 2초 + 시간 제한 4.5초 반복 방지)
        self.assertIn("TimeoutError", str(cm.exception))
        self.assertEqual(len(self.calls), 1)

    def test_per_question_fetch_cap_counts_only_real_requests(self):
        c = self.client()
        c.lookup("/ko/items/1")
        c.lookup("/ko/items/1")                                         # 캐시 적중은 세지 않는다
        c.lookup("/ko/items/2")
        self.assertEqual((c.fetches, len(self.calls)), (W.MAX_FETCHES, 2))
        with self.assertRaises(W.WowfIoError) as cm:
            c.lookup("/ko/items/3")
        self.assertIn(f"질문당 {W.MAX_FETCHES}번", str(cm.exception))
        self.assertEqual(len(self.calls), 2)                            # 상한을 넘으면 요청하지 않는다
        self.assertTrue(c.lookup("/ko/items/2")["cached"])              # 상한 뒤에도 캐시 적중은 된다
        fresh = self.client()                                           # 새 도구 서버(다음 질문)는 다시 센다
        fresh.lookup("/ko/items/4")
        self.assertEqual(fresh.fetches, 1)

    def test_failed_request_counts_toward_cap(self):
        c = self.client(exc=ConnectionError())
        for path in ("/ko/items/7", "/ko/items/8"):
            with self.assertRaises(W.WowfIoError):
                c.lookup(path)
        with self.assertRaises(W.WowfIoError) as cm:
            c.lookup("/ko/items/9")
        self.assertIn("질문당", str(cm.exception))
        self.assertEqual(len(self.calls), 2)

    def test_parse_failure_is_honest_tool_error(self):
        with self.assertRaises(W.WowfIoError) as cm:
            self.client(page="<html>no main</html>").lookup("/ko/items/7")
        self.assertIn("구조를 읽지 못했습니다", str(cm.exception))

    def test_redirect_away_is_refused(self):
        for final in ("https://evil.example/ko/items/1", "http://wowf.io/ko/items/1", "https://wowf.io/ko/players/x",
                      "https://wowf.io.evil.example/ko/items/1", "https://wowf.io/en/items/1"):
            def get(url, timeout, final=final):
                self.calls.append((url, timeout))
                return 200, PAGE, final
            c = W.WowfIo(cache_dir=self.dir / final.replace(":", "_").replace("/", "_"), get=get, clock=self.clock,
                         sleep=self.clock.sleep)
            with self.assertRaises(W.WowfIoError, msg=final):
                c.lookup("/ko/items/1")

    def test_same_site_redirect_reports_real_url(self):
        r = self.client(page=PAGE).lookup("/ko/items/1")
        self.assertEqual(r["url"], "https://wowf.io/ko/items/1")
        c = W.WowfIo(cache_dir=self.dir / "r", get=lambda u, t: (200, PAGE, "https://wowf.io/ko/items/1/"),
                     clock=self.clock, sleep=self.clock.sleep)
        self.assertEqual(c.lookup("/ko/items/1")["url"], "https://wowf.io/ko/items/1/")   # 응답 url 은 실제로 읽은 주소

    def test_redirect_handler_refuses_other_hosts_and_http(self):
        import urllib.error
        import urllib.request
        h = next(x for x in W._opener().handlers if isinstance(x, urllib.request.HTTPRedirectHandler))
        req = urllib.request.Request("https://wowf.io/ko/items/1")
        for bad in ("https://evil.example/ko/items/1", "http://wowf.io/ko/items/1", "https://wowf.io/ko/players/a"):
            with self.assertRaises(urllib.error.HTTPError, msg=bad):
                h.redirect_request(req, None, 302, "Found", {}, bad)
        ok = h.redirect_request(req, None, 301, "Moved", {}, "https://wowf.io/ko/items/1/")
        self.assertEqual(ok.full_url, "https://wowf.io/ko/items/1/")

    def test_denied_path_makes_no_request(self):
        with self.assertRaises(W.WowfIoError):
            self.client().lookup("/ko/players/guilds")
        self.assertEqual(self.calls, [])

    def test_wait_plus_timeout_under_watchdog(self):
        import wask.watchdog as watchdog
        self.assertLess(W.MIN_INTERVAL_S + W.TIMEOUT_S, watchdog.DEFAULT_LIMITS["mcp__wowlocal__"])   # 멈춤 처리 전에 도구 오류가 간다

    def test_user_agent_has_no_personal_data(self):
        self.assertNotIn("@", W.UA)
        self.assertTrue(W.UA.startswith("wowf-ask/"))


class ToolOnServer(unittest.TestCase):
    def srv(self, **kw):
        s = LM.LocalServer(Path(tempfile.gettempdir()) / "no-such-wowf.sqlite")     # 이 도구는 로컬 DB 를 읽지 않는다
        clock = Clock()
        s._wowf_io = W.WowfIo(get=kw.get("get") or (lambda u, t: (200, PAGE)), clock=clock, sleep=clock.sleep)
        return s

    def call(self, s, args):
        r = s.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "wowf_io_lookup", "arguments": args}})["result"]
        return r["isError"], r["content"][0]["text"]

    def test_ok_response(self):
        err, text = self.call(self.srv(), {"path": "/ko/level-up/mounts"})
        self.assertFalse(err, text)
        self.assertLessEqual(len(text.encode("utf-8")), LM.MAX_TEXT_BYTES)
        d = json.loads(text)
        self.assertEqual(list(d)[:2], ["source", "url"])
        self.assertEqual(list(d)[-1], "use")
        self.assertIn("출처", d["use"])

    def test_errors_are_tool_errors(self):
        err, text = self.call(self.srv(), {"path": "/ko/players/pvp"})
        self.assertTrue(err)
        err, text = self.call(self.srv(get=lambda u, t: (500, "")), {"path": "/ko/items/1"})
        self.assertTrue(err)
        self.assertIn("확인하지 못했다", text)

    def test_definition_last_and_short(self):
        t = LM.TOOLS[-1]
        self.assertEqual(t["name"], "wowf_io_lookup")
        self.assertLess(len(t["description"]), 400)
        self.assertIn("근거가 없을 때만", t["description"])
        self.assertEqual(t["inputSchema"]["required"], ["path"])


class RunnerGate(unittest.TestCase):
    LM_CFG = {"command": "python", "args": ["local_mcp.py"]}

    def allowed(self, c):
        return c[c.index("--allowedTools") + 1:c.index("--mcp-config")]

    def test_only_deep_with_remote(self):
        tool = "mcp__wowlocal__wowf_io_lookup"
        self.assertEqual(cr.NET_LOCAL_TOOLS, [tool])
        self.assertNotIn(tool, cr.LOCAL_TOOLS)
        self.assertIn(tool, self.allowed(cr.build_cmd("p", local_mcp=self.LM_CFG)))
        self.assertNotIn(tool, self.allowed(cr.build_cmd("p", local_mcp=self.LM_CFG, remote=False)))
        self.assertNotIn(tool, self.allowed(cr.build_cmd("p", local_mcp=self.LM_CFG, tier="fast")))


if __name__ == "__main__":
    unittest.main()
