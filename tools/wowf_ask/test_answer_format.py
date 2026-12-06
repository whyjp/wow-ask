"""답 서식 규칙(계약 v13.4): 세 개 이상 나열은 '· ' 항목 줄로, 후처리가 목록 줄을 합치거나 깨뜨리지 않는다. 표준 라이브러리만 쓴다."""
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wask.autolink as al  # noqa: E402
import wask.claude_runner as cr  # noqa: E402
from wask.lines_clean import is_empty_item, normalize_indent  # noqa: E402

# 사용자 질문 예시를 모델이 '- ' 목록으로 쓴 모양
RAW = [
    "28레벨에 새로 배우는 주문은 여섯 개이고 교관에게 배웁니다.",
    "[새로 배우는 주문] 교관 기본 가격은 주문마다 55실버입니다",
    "- 눈보라 (Lv 20) 2레벨",
    "- 마나 마노 창조 (Lv 28)",
    "- 마나 보호막 (Lv 20) 2레벨",
    "- 불태우기 (Lv 22) 2레벨",
    "- 신비한 지능 3레벨",
    "- 얼음창 2레벨",
    "6개 합계는 3골드 30실버입니다(평판 할인 미반영).",
]


class PromptTest(unittest.TestCase):
    def test_deep_prompt_asks_for_bullets_instead_of_commas(self):
        t = cr.SYSTEM_PROMPT
        self.assertIn("세 개 이상 나열은 쉼표 문장으로 잇지 말고 한 줄에 하나씩 '· ' 항목", t)
        self.assertIn("16줄", t)                                  # 줄 수 상한을 같이 알린다
        self.assertNotIn("{s:Cone of Cold}, {s:Frost Nova}", t)   # 쉼표 나열을 가르치던 예시를 없앴다

    def test_fast_and_salvage_prompts_unchanged_in_scope(self):
        self.assertNotIn("세 개 이상 나열", cr.FAST_PROMPT)       # 빠른 답은 2~5줄이라 목록 지시를 넣지 않는다


class PipelineTest(unittest.TestCase):
    def test_dash_list_becomes_standard_bullets(self):
        out = cr.clamp_lines(list(RAW))
        self.assertEqual(out[2:8], ["· " + r[2:] for r in RAW[2:8]])
        self.assertEqual((out[0], out[1], out[8]), (RAW[0], RAW[1], RAW[8]))

    def test_lines_survive_finalize_and_autolink_one_to_one(self):
        res = {"lines": cr.clamp_lines(list(RAW)), "entities": {}}
        res = cr.finalize_refs(res)
        res = al.apply(res)
        self.assertEqual(res["lines"], cr.clamp_lines(list(RAW)))   # 합쳐지거나 줄 머리 표지가 사라지지 않는다
        self.assertEqual(cr.clamp_lines(res["lines"]), res["lines"])  # 두 번 정리해도 같다(캐시된 답)

    def test_bullet_with_unverified_id_token_keeps_marker_and_rest(self):
        res = cr.finalize_refs({"lines": ["· {s:99999} 3레벨", "· 얼음창 2레벨"], "entities": {}})
        self.assertEqual(res["lines"], ["· 3레벨", "· 얼음창 2레벨"])

    def test_bullet_left_empty_by_dropped_token_is_removed(self):
        res = cr.finalize_refs({"lines": ["· {s:99998}", ">· {i:5}", "2) {q:7}", "· 남는 항목"], "entities": {}})
        self.assertEqual(res["lines"], ["· 남는 항목"])

    def test_bullet_left_empty_by_coordinate_strip_is_removed(self):
        res = al.apply({"lines": ["· (12.3, 45.6)", "· 아이템 근처 (12.3, 45.6)"]})
        self.assertEqual(res["lines"], ["· 아이템 근처"])

    def test_clamp_drops_marker_only_lines(self):
        self.assertEqual(cr.clamp_lines(["문장", "- ", "· ", "항목"]) , ["문장", "항목"])

    def test_numbered_and_nested_unchanged(self):
        self.assertEqual(normalize_indent(["1. 가", "  - 나", "    2) 다"]), ["1) 가", ">· 나", ">>2) 다"])


class EmptyItemTest(unittest.TestCase):
    def test_cases(self):
        for t in ("", " ", "·", "· ", ">· ", ">>2)", "3)", "-", "•"):
            self.assertTrue(is_empty_item(t), repr(t))
        for t in ("· 가", "1) 가", "문장", "-5 레벨", ">= 10", "[소제목]", "·가"):
            self.assertFalse(is_empty_item(t), repr(t))
        self.assertFalse(is_empty_item(None))



class StatusLabelParityTest(unittest.TestCase):
    def test_dashboard_and_addon_share_status_labels(self):
        root = Path(__file__).resolve().parent
        js = (root / "dashboard" / "app.js").read_text(encoding="utf-8")
        lua = (root.parent.parent / "dev" / "WowfAsk" / "UI" / "Wrap.lua").read_text(encoding="utf-8")
        mj = re.search(r"STATUS_LABELS = new Set\(\[(.*?)\]\)", js, re.S)
        ml = re.search(r"A\.STATUS_LABELS = \{(.*?)\n\}", lua.replace("\r\n", "\n"), re.S)
        self.assertTrue(mj and ml)
        self.assertEqual(set(re.findall(r"'([^']+)'", mj.group(1))), set(re.findall(r'\["([^"]+)"\]', ml.group(1))))


if __name__ == "__main__":
    unittest.main()
