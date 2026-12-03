"""출처 하단 표시(attribution.py): Leatrix 값이 도구 결과에 있을 때만 src 와 sources 에 라벨. 합성 결과만 쓴다(실제 데이터 없음)."""
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import attribution as at  # noqa: E402
import test_service as ts  # noqa: E402

LABEL = "리트릭스맵 (Leatrix)"
WITH = {"name": "mcp__wowlocal__local_poi", "ok": True,
        "body": json.dumps({"source": "Leatrix Maps (Leatrix) v9.9.9", "pois": [{"kind": "spirit"}]}, ensure_ascii=False)}
WITHOUT = {"name": "mcp__wowlocal__local_poi", "ok": True,
           "body": json.dumps({"source": "wago.tools DB2@71139", "pois": [], "note": "해당 지점 없음"}, ensure_ascii=False)}


class UnitTest(unittest.TestCase):
    def test_label_only_when_value_present(self):
        r = {"src": "wowlocal", "sources": []}
        self.assertEqual(at.apply(r, [WITHOUT]), [])                      # 도구를 불렀지만 Leatrix 값이 없다
        self.assertEqual((r["src"], r["sources"]), ("wowlocal", []))
        self.assertEqual(at.apply(r, [WITHOUT, WITH]), [LABEL])
        self.assertEqual(r["src"], f"wowlocal, {LABEL}")
        self.assertEqual(r["sources"], [{"title": LABEL, "url": "https://www.curseforge.com/wow/addons/leatrix-maps"}])
        at.apply(r, [WITH])                                               # 두 번 불러도 한 번만
        self.assertEqual((r["src"].count(LABEL), len(r["sources"])), (1, 1))

    def test_failed_call_does_not_count(self):
        r = {"src": "x"}
        self.assertEqual(at.apply(r, [dict(WITH, ok=False)]), [])

    def test_limit_keeps_label_whole(self):
        long = "wowfstate, wowlocal, wowdb, 위키 문서, 공략 글, 게임 클라이언트, 그리고 더 긴 출처 설명"
        out = at.merge_src(long, [LABEL])
        self.assertLessEqual(len(out), at.SRC_MAX)
        self.assertTrue(out.endswith(LABEL))
        self.assertEqual(at.merge_src("", [LABEL]), LABEL)

    def test_dict_body_and_missing_fields(self):
        r = {"src": ""}
        self.assertEqual(at.apply(r, [{"name": "x", "body": {"source": "Leatrix Maps (Leatrix) v1"}}]), [LABEL])
        self.assertEqual(at.apply({"src": ""}, [{"name": "x"}, None, "문자열"]), [])


class ServiceTest(unittest.TestCase):
    def _ask(self, ev):
        def ask(q, **kw):
            return {"ok": True, "lines": ["영혼의 치유사는 여기"], "src": "wowlocal", "conf": "mid", "tool_events": ev}
        return ask

    def _run(self, ev):
        e = ts.Env()
        try:
            e.svc.ask_fn = self._ask(ev)
            e.frame("HELLO", build="71139", slots="64", ver="1")
            e.pump()
            e.frame("Q", **ts.BASE_Q, qid=f"{ts.SID}-1", slot="1")
            e.pump()
            e.settle()
            first = ts.read_slot(e.store.root, 12)
            e.frame("Q", **{**ts.BASE_Q, "level": "13"}, qid=f"{ts.SID}-2", slot="13")   # 같은 키 → 캐시 적중
            e.settle()
            second = ts.read_slot(e.store.root, 24)
            cached = list(e.cache.data.values())[0]
            return first, second, cached
        finally:
            e.close()

    def test_label_in_slot_cache_and_dashboard_sources(self):
        first, second, cached = self._run([WITH])
        self.assertIn(LABEL, first)                                       # 게임 말풍선 출처 줄에 쓰이는 src
        self.assertIn("cached = true", second)
        self.assertIn(LABEL, second)                                      # 캐시 재사용에도 보존
        self.assertIn(LABEL, cached["src"])
        self.assertIn(LABEL, [s["title"] for s in cached["sources"]])     # 대시보드 sources

    def test_no_label_without_value(self):
        first, second, cached = self._run([WITHOUT])
        self.assertNotIn(LABEL, first)
        self.assertNotIn(LABEL, second)
        self.assertEqual(cached["sources"], [])


if __name__ == "__main__":
    unittest.main()
