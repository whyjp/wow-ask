"""lines_clean.dedupe_refs: 같은 참조 토큰의 바로 이은 반복만 하나로 줄인다."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import claude_runner as cr  # noqa: E402
from lines_clean import dedupe_refs  # noqa: E402


class DedupeTest(unittest.TestCase):
    def test_real_cases(self):
        self.assertEqual(dedupe_refs("완료는 {g:344} {g:344}입니다."), "완료는 {g:344}입니다.")
        self.assertEqual(dedupe_refs("{q:95999} ({q:95999}, 레벨 25): 목표 핀 72.8, 86.3"), "{q:95999}: 목표 핀 72.8, 86.3")
        self.assertEqual(dedupe_refs("중 {q:19} ({q:19}, 레벨 25)은 매리스에게서 시작"), "중 {q:19}은 매리스에게서 시작")
        self.assertEqual(dedupe_refs("시작과 완료는 {g:382} {g:382}로 바로 옆"), "시작과 완료는 {g:382}로 바로 옆")

    def test_variants(self):
        self.assertEqual(dedupe_refs("{q:1} ({q:1})"), "{q:1}")
        self.assertEqual(dedupe_refs("{q:1}({q:1}, Lv 7)"), "{q:1}")
        self.assertEqual(dedupe_refs("{q:1} {q:1} {q:1}"), "{q:1}")                      # 세 번 이상
        self.assertEqual(dedupe_refs("{m:엘윈 숲@55.3,16.2} {m:엘윈 숲@55.3,16.2}"), "{m:엘윈 숲@55.3,16.2}")
        self.assertEqual(dedupe_refs("{s:Frostbolt} ({s:Frostbolt}, 레벨 4)"), "{s:Frostbolt}")

    def test_does_not_touch_meaningful_text(self):
        for keep in ("{q:1} 와 {q:2}", "{q:1} ({q:2})", "{q:1} (레벨 25)", "{q:1}, 그다음 {q:1}",
                     "{q:1} ({q:1}을 받은 뒤)", "{g:1} {q:1}", "토큰 없음", "{중괄호만}", ""):
            self.assertEqual(dedupe_refs(keep), keep, keep)

    def test_non_strings_pass_through(self):
        self.assertIsNone(dedupe_refs(None))
        self.assertEqual(dedupe_refs(5), 5)

    def test_runner_applies_it_to_every_answer_line(self):
        out = cr.clamp_lines(["{g:344} {g:344}입니다", "{q:19} ({q:19}, 레벨 25)은 시작"])
        self.assertEqual(out, ["{g:344}입니다", "{q:19}은 시작"])


if __name__ == "__main__":
    unittest.main()
