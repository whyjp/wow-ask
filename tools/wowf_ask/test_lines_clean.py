"""lines_clean.dedupe_refs: 같은 참조 토큰의 바로 이은 반복만 하나로 줄인다."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wask.claude_runner as cr  # noqa: E402
from wask.lines_clean import dedupe_refs, normalize_indent  # noqa: E402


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


class IndentTest(unittest.TestCase):
    def test_existing_lines_unchanged(self):
        base = ["핵심 답입니다.", "[사냥터] 요점 한 문장", "1) 첫째 {i:2589}", "2) 둘째", "· 불릿", "{q:19}은 시작", ""]
        self.assertEqual(normalize_indent(list(base)), base)
        self.assertEqual(cr.clamp_lines(list(base)), [x for x in base if x])

    def test_variants_to_standard_form(self):
        raw = ["1) 상위", "  - 두 칸 대시", "	* 탭 별표", "    • 네 칸 점", "  1. 번호 마침표", "  (2) 괄호 번호", "    3)붙은 번호", "  ·점"]
        self.assertEqual(normalize_indent(raw), [
            "1) 상위", ">· 두 칸 대시", ">>· 탭 별표", ">>· 네 칸 점", ">1) 번호 마침표", ">2) 괄호 번호", ">>3) 붙은 번호", ">· 점"])

    def test_levels_are_relative_and_capped(self):
        self.assertEqual(normalize_indent(["· a", "    · b", "        · c", "                · d"]), ["· a", ">· b", ">>· c", ">>· d"])
        self.assertEqual(normalize_indent(["  · a", "  · b"]), ["· a", "· b"])        # 모두 같은 깊이면 단계 0
        self.assertEqual(normalize_indent(["  · a", "    · b"]), ["· a", ">· b"])
        self.assertEqual(normalize_indent(["· a", "	· b", "    · c"]), ["· a", ">· b", ">· c"])   # 탭 = 네 칸

    def test_plain_lines_never_indented(self):
        self.assertEqual(normalize_indent(["  들여쓴 문장", "  [소제목] 요점"]), ["  들여쓴 문장", "  [소제목] 요점"])
        self.assertEqual(cr.clamp_lines(["  들여쓴 문장", "> 인용문", ">= 10레벨 이상", "> 5이면"]), ["들여쓴 문장", "> 인용문", ">= 10레벨 이상", "> 5이면"])
        self.assertEqual(normalize_indent([">>>>· b", ">>1) c", "> · d"]), [">>· b", ">>1) c", "> · d"])   # 4개 이상은 2단계 상한, 표지가 바로 안 오면 원문

    def test_idempotent_and_cached_lines(self):
        once = normalize_indent(["1) a", "  - b", "    - c"])
        self.assertEqual(normalize_indent(once), once)
        self.assertEqual(cr.clamp_lines(cr.clamp_lines(["1) a", "  - b", "    - c"])), once)

    def test_not_markers(self):
        for keep in ("3.5배 증가", "-5% 감소", "**굵게** 말", "2026년 12월", "10레벨 이후", "-", "·"):
            self.assertEqual(normalize_indent(["  " + keep])[0], "  " + keep, keep)

    def test_tokens_and_limits_preserved(self):
        raw = ["1) 가", "  - {q:19}은 {g:344}에게서 시작 {m:엘윈 숲@55.3,16.2}"]
        out = cr.clamp_lines(raw)
        self.assertEqual(out[1], ">· {q:19}은 {g:344}에게서 시작 {m:엘윈 숲@55.3,16.2}")
        many = ["· 항목"] + ["    · 세부 " + "가" * 800] * 30
        got = cr.clamp_lines(many)
        self.assertTrue(3 <= len(got) <= 16)
        self.assertLessEqual(sum(len(x.encode()) for x in got), cr.MAX_BYTES)
        self.assertTrue(all(len(x) <= cr.MAX_LINE_CHARS for x in got))
        self.assertTrue(all(x.startswith(">· ") for x in got[1:]))

    def test_non_list_and_non_strings(self):
        self.assertEqual(normalize_indent(None), None)
        self.assertEqual(normalize_indent(["  - a", 5, None]), ["· a", 5, None])

    def test_dashboard_reads_the_same_prefix(self):
        js = (Path(__file__).resolve().parent / "dashboard" / "app.js").read_text(encoding="utf-8")
        css = (Path(__file__).resolve().parents[2] / "css" / "dashboard.css").read_text(encoding="utf-8")
        self.assertIn("function splitLevel", js)
        self.assertIn("gl-lv1", css)

    def test_prompt_mentions_indent_without_growing(self):
        self.assertIn("공백 두 칸", cr.SYSTEM_PROMPT)
        self.assertLessEqual(len(cr.SYSTEM_PROMPT.encode()), 7019)         # v13.4: 나열 항목 지시 한 문장(+약 200바이트)을 더한 크기(6818 -> 7019). 더 늘리려면 이유를 적는다


if __name__ == "__main__":
    unittest.main()
