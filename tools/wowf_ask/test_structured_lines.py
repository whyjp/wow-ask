"""구조형 답변 줄: 프롬프트 규칙과 대시보드 표시. 모델 호출 없음."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wask.claude_runner as cr  # noqa: E402

DASH = Path(__file__).resolve().parent / "dashboard"


class PromptRulesTest(unittest.TestCase):
    def test_every_tier_asks_for_paragraphs_not_one_numbered_list(self):
        for name in ("SYSTEM_PROMPT", "FAST_PROMPT", "SALVAGE_PROMPT"):
            t = getattr(cr, name)
            self.assertIn("[소제목]", t, name)
            self.assertIn("1) ", t, name)
            self.assertIn("하나의 번호 목록으로 만들지", t, name)
            self.assertNotIn("목록이 필요하면 줄 앞에 번호를 붙인다", t, name)
            self.assertNotIn("항목마다 한 줄씩", t, name)

    def test_deep_prompt_explains_structure_in_detail(self):
        t = cr.SYSTEM_PROMPT
        for frag in ("첫 줄은 질문의 핵심 답 한 문장", "단락", "· ", "목록마다 1부터 다시 센다", "문장, 목록, 문장, 목록"):
            self.assertIn(frag, t)

    def test_lines_limits_unchanged(self):
        self.assertEqual((cr.MAX_LINES, cr.MAX_LINE_CHARS), (16, 700))


class DashboardLinesTest(unittest.TestCase):
    def test_game_box_has_no_line_number_gutter_and_knows_the_kinds(self):
        js = (DASH / "app.js").read_text(encoding="utf-8")
        css = (DASH.parents[2] / "css" / "dashboard.css").read_text(encoding="utf-8")
        for frag in ("function lineKind", "gl-head", "gl gl-${k.kind}", "kind: 'ol'", "kind: 'ul'", "gl-label"):
            self.assertIn(frag, js)
        self.assertNotIn("counter-increment: gl", css)           # 줄 번호 칸(번호 두 번 붙는 원인) 제거
        self.assertNotIn("counter(gl)", css)
        for frag in (".gl-head", ".gl-label", ".gl-mark"):
            self.assertIn(frag, css)

    def test_jump_selector_still_matches_lines(self):
        js = (DASH / "app.js").read_text(encoding="utf-8")
        self.assertIn(".game-lines li[data-ln=", js)
        self.assertIn("'data-ln': String(i)", js)


if __name__ == "__main__":
    unittest.main()
