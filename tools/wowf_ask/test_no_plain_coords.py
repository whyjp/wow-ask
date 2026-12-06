"""답변 본문에 좌표 숫자를 쓰지 않는다(사용자 결정 2026-12-03). 위치는 지도 토큰의 툴팁과 클릭 지도 표시로 본다."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wask.autolink as A  # noqa: E402
import wask.categories as C  # noqa: E402
import wask.claude_runner as cr  # noqa: E402

DASH = Path(__file__).resolve().parent / "dashboard"
ZONE = "붉은마루 산맥"


class StripTest(unittest.TestCase):
    def s(self, text, zone=ZONE):
        return A.strip_plain_coords(text, zone)

    def test_real_lines_from_the_report(self):
        self.assertEqual(self.s("{q:169}: 목표 핀 64.5, 55.8, 완료는 {g:344}입니다."),
                         "{q:169}: {m:붉은마루 산맥@64.5,55.8}, 완료는 {g:344}입니다.")      # 위치 설명어는 빼고 토큰만
        self.assertEqual(self.s("{q:98387}: 도난당한 무기 8개가 목표이고 핀은 71.6, 75.8입니다."),
                         "{q:98387}: 도난당한 무기 8개가 목표이고 {m:붉은마루 산맥@71.6,75.8}입니다.")
        self.assertEqual(self.s("완료는 지집정관 솔로몬 (붉은마루 산맥 24.9, 44.5)입니다"), "완료는 지집정관 솔로몬입니다")
        self.assertEqual(self.s("시작과 완료는 {g:382} (붉은마루 산맥 28.4, 49.0)로 바로 옆에 있습니다."), "시작과 완료는 {g:382}로 바로 옆에 있습니다.")

    def test_parenthesised_pairs_and_map_ids_are_removed(self):
        self.assertEqual(self.s("센티넬 언덕 (56.3, 47.5)에서 시작"), "센티넬 언덕에서 시작")
        self.assertEqual(self.s("센티넬 언덕 (지도 1433, 56.3, 47.5)에서 시작"), "센티넬 언덕에서 시작")
        self.assertEqual(self.s("엘윈 숲, 지도 ID 1429에서"), "엘윈 숲에서")
        self.assertEqual(self.s("골드샤이어(1429번 지도)에서"), "골드샤이어에서")

    def test_tokens_are_never_touched(self):
        for t in ("{m:엘윈 숲@55.3,16.2} 근처", "{m:골드샤이어@42.1,65.8}에서 {g:246}를 만난다"):
            self.assertEqual(self.s(t), t)

    def test_only_decimal_pairs_in_range_count_as_coordinates(self):
        for keep in ("레벨 3, 4 짜리 퀘스트", "(3, 4마리)", "(26, 48)", "목표 핀 150.5, 20.1", "몬스터 5, 6마리", "1, 2, 3 순서"):
            self.assertEqual(self.s(keep), keep, keep)

    def test_bare_pair_needs_a_known_zone(self):
        self.assertEqual(self.s("핀은 71.6, 75.8입니다.", zone=None), "핀은 71.6, 75.8입니다.")
        self.assertEqual(self.s("핀은 71.6, 75.8입니다.", zone=""), "핀은 71.6, 75.8입니다.")

    def test_tidy_removes_location_filler_around_the_token(self):
        t = A.tidy_map_phrases
        self.assertEqual(t("목표 핀은 {m:붉은마루 산맥@24.9,44.5}입니다."), "{m:붉은마루 산맥@24.9,44.5}.")
        self.assertEqual(t("지도 지점: {m:엘윈 숲@55.3,16.2}"), "{m:엘윈 숲@55.3,16.2}")
        self.assertEqual(t("위치는 {m:엘윈 숲@55.3,16.2}이고 근처에 상인이 있습니다"), "{m:엘윈 숲@55.3,16.2}이고 근처에 상인이 있습니다")
        self.assertEqual(t("{m:엘윈 숲@55.3,16.2}에서 시작"), "{m:엘윈 숲@55.3,16.2}에서 시작")
        self.assertEqual(t("목표 핀은 지역 안에 있습니다"), "목표 핀은 지역 안에 있습니다")        # 토큰이 없으면 건드리지 않는다
        self.assertEqual(t("핀 {q:1}"), "핀 {q:1}")

    def test_non_strings_and_empty(self):
        self.assertIsNone(self.s(None))
        self.assertEqual(self.s(""), "")
        self.assertEqual(self.s("좌표 없는 문장입니다."), "좌표 없는 문장입니다.")

    def test_apply_runs_the_scrub_and_registers_the_map_token(self):
        res = {"lines": ["{q:169}: 목표 핀 64.5, 55.8, 완료는 {g:344}입니다.", "솔로몬 (붉은마루 산맥 24.9, 44.5)에게 가세요"],
               "refs": [], "entities_used": {}}
        idx = {"붉은마루산맥": {1433}}
        out = A.apply(res, map_index=idx, cur_map=1433, cur_zone=ZONE)
        self.assertEqual(out["lines"][0], "{q:169}: {m:붉은마루 산맥@64.5,55.8}, 완료는 {g:344}입니다.")
        self.assertEqual(out["lines"][1], "솔로몬 {m:붉은마루 산맥@24.9,44.5}에게 가세요")     # link_maps 가 이미 토큰으로 바꿨다(좌표는 토큰 안에만)
        self.assertTrue(any(r.get("k") == "m" and r.get("x") == 64.5 for r in out["refs"]), out["refs"])


class PromptTest(unittest.TestCase):
    def test_prompts_forbid_raw_coordinates_and_ask_for_tokens(self):
        for name, t in (("deep", cr.deep_system_prompt(local_mcp=True)), ("fast", cr.FAST_PROMPT)):
            self.assertIn("좌표 숫자(x, y)와 지도 ID를 직접 쓰지 않", t, name)
            self.assertIn("{m:", t, name)
        self.assertIn("{m:지역 이름@x,y}", cr.GAME_PROMPT)
        self.assertNotIn("지역 이름 (x, y), 지도 ID 번호", cr.GAME_PROMPT)
        self.assertIn("좌표 숫자를 문장에 쓰지 않고", cr.LOCAL_PROMPT)
        self.assertNotIn("한국어 이름과 좌표를 그대로 쓰고", cr.LOCAL_PROMPT)
        self.assertIn("좌표 숫자, 지도 ID, 위치를 설명하는 말", C.LOCATION_HARNESS)
        deep = cr.deep_system_prompt(local_mcp=True)
        for frag in ("위치 아이콘 하나로 보이고", "현재 지역과 다른 곳이면 지역 이름이 함께 보인다", "'목표 핀은', '지도 지점'"):
            self.assertIn(frag, deep, frag)


class DashboardTest(unittest.TestCase):
    def setUp(self):
        self.js = (DASH / "app.js").read_text(encoding="utf-8")

    def test_badges_show_names_only_and_keep_coordinates_in_the_tooltip(self):
        i = self.js.index("function mapBadge")
        badge = self.js[i:i + 900]
        self.assertNotIn("mpt-xy", badge)
        self.assertIn("게임에서 클릭하면 지도에 표시됩니다", badge)
        self.assertIn("${mp.xy}", badge)                          # 툴팁(title)에는 좌표가 있다
        self.assertNotIn("return `${mp.label} (${mp.xy})`", self.js)   # 평문 변환에도 좌표를 붙이지 않는다

    def test_npc_location_is_a_tooltip_not_inline_text(self):
        i = self.js.index("function refGame")
        game = self.js[i:i + 700]
        self.assertIn("const vals = k === 'g' ? [] : entValues(e, k)", game)
        self.assertIn("title: refTitle(e, k)", game)                  # 위치는 title 로(refTitle 이 위치/입구 줄을 만든다)
        rt = self.js[self.js.index("function refTitle"):][:600]
        self.assertIn("entLocation(e)", rt)
        self.assertNotIn("if (k === 'g') { const loc = entLocation(e); if (loc) out.push(loc); }", self.js)


if __name__ == "__main__":
    unittest.main()
