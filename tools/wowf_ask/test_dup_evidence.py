"""같은 근거가 여러 번 보이던 문제(2026-12-03 보고): 중복 토큰, 토큰 뒤 이름 반복, 같은 엔티티 주장 중복, 화면의 문장 단위 묶음."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wask.autolink as A  # noqa: E402
import wask.claude_runner as cr  # noqa: E402
import wask.grounding as G  # noqa: E402

DASH = Path(__file__).resolve().parent / "dashboard"

ENTS = {"g:344": {"k": "g", "id": 344, "n": "Magistrate Solomon", "ko": "지집정관 솔로몬"},
        "g:382": {"k": "g", "id": 382, "n": "Chief Constable Maris", "ko": "치안대장 매리스"},
        "q:95999": {"k": "q", "id": 95999, "n": "WANTED: Burner Garim", "ko": "현상 수배: 소각자 가림", "lv": 25},
        "q:98387": {"k": "q", "id": 98387, "n": "Blackrock Blockade", "ko": "검은바위 봉쇄선"},
        "q:19": {"k": "q", "id": 19, "n": "Tharil'zun", "ko": "타릴준"},
        "q:115": {"k": "q", "id": 115, "n": "Shadow Magic", "ko": "어둠의 마법"}}


def link(line):
    return A.apply({"lines": [line], "refs": [], "entities_used": dict(ENTS)}, entities=ENTS)["lines"][0]


class NameEchoTest(unittest.TestCase):
    def test_name_written_again_after_the_token_is_dropped(self):
        self.assertEqual(link("· {q:95999} 소각자 가림: 목표 핀은 지역 안에 있습니다."), "· {q:95999}: 목표 핀은 지역 안에 있습니다.")
        self.assertEqual(link("· {q:98387} 검은바위 봉쇄선: 완료는 {g:344} {g:344}에게 합니다."), "· {q:98387}: 완료는 {g:344}에게 합니다.")
        self.assertEqual(link("{q:19} 타릴준과 {q:115} 어둠의 마법은 모두 {g:382} 치안대장 매리스에게서 받으며"),
                         "{q:19}과 {q:115}은 모두 {g:382}에게서 받으며")

    def test_partial_or_different_words_are_kept(self):
        for keep in ("{g:344} 솔로몬에게", "{q:19} 타릴준의 부하", "{q:98387} 검은바위 봉쇄선이라는 이름", "{q:19} 타릴"):
            out = link(keep)
            self.assertIn("{", out)
        self.assertEqual(link("{g:344} 솔로몬에게"), "{g:344} 솔로몬에게")            # 이름의 일부만 쓴 경우는 지우지 않는다
        self.assertEqual(link("{q:19} 타릴준트가"), "{q:19} 타릴준트가")             # 더 긴 낱말의 앞부분
        self.assertEqual(link("{g:344} 마리"), "{g:344} 마리")

    def test_runner_finalize_collapses_tokens_that_resolve_to_the_same_id(self):
        src = (Path(__file__).resolve().parent / "wask" / "entities.py").read_text(encoding="utf-8")
        self.assertIn("dedupe_refs(re.sub(", src)
        self.assertEqual(cr.clamp_lines(["{g:344} {g:344}에게"]), ["{g:344}에게"])

    def test_autolink_applies_dedupe_at_the_end(self):
        res = {"lines": ["완료는 {g:344} {g:344}입니다"], "refs": [], "entities_used": dict(ENTS)}
        self.assertEqual(A.apply(res, entities=ENTS)["lines"][0], "완료는 {g:344}입니다")


class GroundingDedupeTest(unittest.TestCase):
    def claims(self, lines):
        lex = G.Lexicon([G.Entity("quest", 98387, "검은바위 봉쇄선"), G.Entity("npc", 382, "치안대장 매리스")])
        return [c for c in G.extract_claims(lines, lex, {}) if c.kind != "none"]

    def test_same_entity_in_a_sentence_is_one_claim(self):
        once = self.claims(["{q:98387}의 완료는 {g:382}에게 합니다."])
        twice = self.claims(["{q:98387}의 완료는 {g:382} {g:382}에게 합니다."])
        self.assertEqual(len(once), len(twice))
        ents = [c.mention.cands[0].id for c in twice if c.kind == "entity" and c.mention.cands]
        self.assertEqual(len(ents), len(set(ents)))

    def test_repeated_coordinate_tokens_are_one_claim(self):
        cl = self.claims(["{m:붉은마루 산맥@64.5,55.8}과 {m:붉은마루 산맥@64.5,55.8}"])
        self.assertEqual(len([c for c in cl if c.kind == "coord"]), 1)

    def test_different_entities_and_sentences_are_not_merged(self):
        cl = self.claims(["{q:98387}를 합니다. {q:98387}를 또 합니다.", "{g:382}에게 갑니다."])
        keys = {(c.line, c.sent) for c in cl}
        self.assertEqual(keys, {(0, 0), (0, 1), (1, 0)})

    def test_claim_key_distinguishes_kinds_and_values(self):
        base = {"line": 0, "sent": 0, "sentence": "3개입니다"}
        a = G.Claim("count", span="3개", value=3, **base)
        b = G.Claim("count", span="3개", value=4, **base)
        c = G.Claim("count", span="3개", value=3, **base)
        self.assertEqual(len(G._dedupe_claims([a, b, c])), 2)


class DashboardGroupingTest(unittest.TestCase):
    def test_verdicts_are_grouped_per_sentence_in_the_dashboard(self):
        js = (DASH / "app.js").read_text(encoding="utf-8")
        for frag in ("function groupVerdicts", "const VERDICT_ORDER = ['contradicted', 'unsupported', 'supported']",
                     "const main = groupVerdicts(mainRaw)", "주장 ${v._n}개"):
            self.assertIn(frag, js)


if __name__ == "__main__":
    unittest.main()
