"""report 결정적 채움(answer_clean.fill_report): 모델이 report 를 비워도 lines 에서 같은 모양으로 채운다."""
import unittest

import wask.answer_clean as ac

LINES = [
    "방어 전문화라면 {i:12544}를 고르는 편이 낫습니다.",
    "[보상] {q:4004} 완료 때 반지 둘 중 하나를 고릅니다.",
    "· {i:12544}: 방어도와 힘",
    ">· 세부 항목",
    "1) {i:12545}: 주문 계열",
    "[완료] {g:4949}에게 보고합니다.",
    "[주의] 은어 해석은 확인하지 못했습니다.",
]


class FillReportTest(unittest.TestCase):
    def test_empty_report_filled_from_lines(self):
        rep = ac.fill_report({}, LINES)
        self.assertEqual(rep["headline"], LINES[0])
        self.assertEqual([s["heading"] for s in rep["sections"]], ["보상", "완료", "주의"])
        self.assertEqual(rep["sections"][0]["items"], ["{q:4004} 완료 때 반지 둘 중 하나를 고릅니다.", "{i:12544}: 방어도와 힘",
                                                       "세부 항목", "{i:12545}: 주문 계열"])
        self.assertNotIn("caveats", rep)
        self.assertNotIn("table", rep)

    def test_model_values_kept(self):
        rep = ac.fill_report({"headline": "모델 요약", "sections": [{"heading": "A", "items": ["x"]}], "caveats": ["c"]}, LINES)
        self.assertEqual(rep, {"headline": "모델 요약", "sections": [{"heading": "A", "items": ["x"]}], "caveats": ["c"]})

    def test_only_missing_part_filled(self):
        rep = ac.fill_report({"sections": [{"heading": "A", "items": ["x"]}]}, LINES)
        self.assertEqual(rep["headline"], LINES[0])
        self.assertEqual(rep["sections"], [{"heading": "A", "items": ["x"]}])

    def test_no_labels_no_sections(self):
        rep = ac.fill_report({}, ["핵심 답입니다.", "· 항목", "문장"])
        self.assertEqual(rep, {"headline": "핵심 답입니다."})

    def test_first_line_label_and_marker_stripped(self):
        self.assertEqual(ac.fill_report({}, ["[요약] 핵심 답"])["headline"], "핵심 답")
        self.assertEqual(ac.fill_report({}, ["· 핵심 답"])["headline"], "핵심 답")
        rep = ac.fill_report({}, ["[요약] 핵심 답", "[A] 요점"])          # 첫 줄은 headline 이라 섹션으로 다시 쓰지 않는다
        self.assertEqual(rep["sections"], [{"heading": "A", "items": ["요점"]}])

    def test_limits_and_token_safe_cut(self):
        long = "가" * 133 + " {q:12345} 끝"                                    # 140자 경계가 토큰 한가운데에 온다
        rep = ac.fill_report({}, [long] + [f"[S{i}] " + "나" * 300 for i in range(9)] + ["· x"] * 3)
        self.assertEqual(rep["headline"], "가" * 133)                          # 토큰을 반쪽으로 자르지 않고 그 앞에서 자른다
        self.assertEqual(len(rep["sections"]), 6)
        self.assertTrue(all(len(i) <= 220 for s in rep["sections"] for i in s["items"]))
        many = ac.fill_report({}, ["답", "[A] 요점"] + ["· x"] * 12)
        self.assertEqual(len(many["sections"][0]["items"]), 8)

    def test_empty_lines(self):
        self.assertEqual(ac.fill_report({"caveats": ["c"]}, []), {"caveats": ["c"]})

    def test_parse_final_deep_only(self):
        final = {"data": {"lines": LINES, "conf": "mid"}}
        deep = ac.parse_final(final, "deep")
        self.assertEqual(deep["report"]["headline"], LINES[0])
        self.assertEqual(deep["lines"], LINES)                      # 줄은 바꾸지 않는다
        for tier in ("fast", "salvage"):
            self.assertEqual(ac.parse_final(final, tier)["report"], {}, tier)

    def test_idempotent(self):
        once = ac.fill_report({}, LINES)
        self.assertEqual(ac.fill_report(once, LINES), once)
        self.assertEqual(ac.clean_report(once), once)               # 채운 값은 clean_report 한도 안이다


if __name__ == "__main__":
    unittest.main()
