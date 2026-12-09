"""docs/privacy.md 의 경로별 표와 영문 요약이 연결 계층의 현재 상태(routes.listed_routes()·ADAPTERS, 숨긴 Route 는 제외)와 맞는지 고정한다.

- Route 마다 경로 표에 `<route id>` 로 시작하는 행이 하나 있고, 목적지 제공자 칸이 Route.provider 와 맞는다.
- 어댑터가 없는 Route(adapter_missing)의 행만 "질문이 나가지 않습니다" 를 담는다. 어댑터가 있는 Route 의 행은 "질문이 나갑니다" 를 담는다.
- 어느 행도 유료 관문이나 개발 스위치(`WASK_DEV_UNGATED`)를 적지 않는다(그런 장치가 코드에 없다).
- 영문 요약도 Route id 를 모두 적고, 어댑터 없는 Route 는 "no question is sent" 문장과 함께 적는다.
"""
import os as _os_agy
_os_agy.environ.setdefault("WASK_ENABLE_AGY", "1")   # agy 경로는 기본 꺼짐(routes.OPT_IN). 시험은 켠 상태에서 돈다
import re
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from wask.connect import routes  # noqa: E402

PRIVACY = HERE.parents[1] / "docs" / "privacy.md"
PROVIDER_NAMES = {"anthropic": "Anthropic", "openai": "OpenAI", "google": "Google"}


def _route_rows(text: str) -> dict:
    """경로 표의 행: 첫 칸이 `<id>` 인 표 행 → 칸 목록."""
    rows = {}
    for line in text.splitlines():
        m = re.match(r"^\|\s*`([a-z]+\.[a-z]+)`\s*\|", line)
        if m:
            rows.setdefault(m.group(1), []).append([c.strip() for c in line.strip().strip("|").split("|")])
    return rows


class PrivacyRoutesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = PRIVACY.read_text(encoding="utf-8")
        cls.ko, _, cls.en = cls.text.partition("## Summary in English")
        cls.rows = _route_rows(cls.ko)

    def test_every_route_has_exactly_one_row(self):
        self.assertEqual(set(self.rows), {r.id for r in routes.listed_routes()})
        for rid, rows in self.rows.items():
            self.assertEqual(len(rows), 1, rid)

    def test_provider_column_matches_manifest(self):
        for r in routes.listed_routes():
            self.assertEqual(self.rows[r.id][0][1], PROVIDER_NAMES[r.provider], r.id)

    def test_adapter_state_matches_question_flow(self):
        for r in routes.listed_routes():
            row = " ".join(self.rows[r.id][0])
            if routes.adapter_missing(r.id):
                self.assertIn("질문이 나가지 않습니다", row, r.id)
                self.assertNotIn("질문이 나갑니다", row, r.id)
            else:
                self.assertIn("질문이 나갑니다", row, r.id)
                self.assertNotIn("나가지 않습니다", row, r.id)

    def test_no_paid_gate_switch_is_mentioned(self):
        for r in routes.listed_routes():
            row = " ".join(self.rows[r.id][0])
            self.assertNotIn("WASK_DEV_UNGATED", row, r.id)
            self.assertNotIn("관문", row, r.id)
        self.assertNotIn("WASK_DEV_UNGATED", self.en)

    def test_english_summary_names_every_route(self):
        for r in routes.listed_routes():
            self.assertIn(f"`{r.id}`", self.en, r.id)
        missing = [r.id for r in routes.listed_routes() if routes.adapter_missing(r.id)]
        for rid in missing:
            seg = self.en[self.en.index(f"`{rid}`"):]
            self.assertIn("no question is sent", seg.split("\n", 1)[0], rid)

    def test_no_stale_single_route_claim(self):
        self.assertNotIn("뿐입니다 `[관찰]` `wask/connect/routes.py` `ADAPTERS`", self.text)
        self.assertNotIn("have no adapter yet", self.text)


if __name__ == "__main__":
    unittest.main()
