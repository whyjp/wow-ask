"""spell_desc(설명 $ 변수 풀이) 단위 시험. 값은 이 빌드 DB2 에서 본 꼴을 줄인 합성 표본이다.

    python -X utf8 -m unittest discover -s tools/wowf_db -p "test_*.py"
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import spell_desc as SD  # noqa: E402

E, F = SD.Effect, SD.SpellFacts
FACTS = {
    # 화염구 1랭크: 18 ± 44.4% → 14~22, 2초 주기 도트 1, 지속 4초
    133: F(effects={0: E(base=18, variance=0.44444444776, per_level=0.2), 1: E(base=1, period_ms=2000)},
           duration_ms=4000, range_max=(35.0, 35.0), name="화염구"),
    # 얼음 화살: 감속 -40(절댓값), 피해 19 ± 10.5% → 18~20
    116: F(effects={0: E(base=-40), 1: E(base=19, variance=0.10526315868)}, duration_ms=5000, name="얼음 화살",
           desc_vars={"frostdamage": "$?s12953[${1.06}][${1.0}]", "mult": "${1.5}", "two": "${$<mult>*2}",
                      "lvl": "${$PL*2}", "self": "${$<self>+1}"}),
    # 부패: 3초마다 10, 12초 → 40
    172: F(effects={0: E(base=10, period_ms=3000)}, duration_ms=12000, name="부패"),
    # 음식: 오라 84, 주기 0, 18초 → 17*18/5 = 61.2 → 61
    433: F(effects={0: E(base=17, aura=84)}, duration_ms=18000),
    7376: F(effects={0: E(base=-10), 1: E(base=-10), 2: E(base=80)}),
    1449: F(effects={0: E(base=32, variance=0.125, radius=(10.0, None))}, name="신비한 폭발"),
    17: F(effects={0: E(base=44)}, duration_ms=30000, desc="보호막 $s1, $d 동안."),
    900: F(desc="$@spelldesc17 그리고 $@spellname133. $@spellicon133$@null끝"),
    901: F(desc="$@spelldesc901"),
    902: F(desc="$@spelldesc<17>"),
    10: F(effects={0: E(base=0, radius=(None, 8.0))}, duration_ms=90000, proc_chance=101, max_stacks=5,
          proc_charges=3, max_targets=4, proc_cooldown_ms=1500),
    8690: F(duration_ms=None),
}


def R(text, sid=133):
    return SD.Resolver(FACTS.get).resolve(text, sid)


class TestResolve(unittest.TestCase):
    def test_effect_values_and_range(self):
        r = R("적에게 $s1의 화염 피해, $d에 걸쳐 총 $o2.")
        self.assertEqual(r.text, "적에게 14~22의 화염 피해, 4초에 걸쳐 총 2.")
        self.assertTrue(r.ok)
        self.assertIn("level_scaled", r.notes)                   # EffectRealPointsPerLevel 이 있는 효과
        self.assertEqual(R("$m1에서 $M1", 133).text, "14에서 22")
        self.assertEqual(R("$t2초마다", 133).text, "2초마다")

    def test_abs_and_cross_spell(self):
        self.assertEqual(R("이동 속도 $s1% 감소, $m2~$M2", 116).text, "이동 속도 40% 감소, 18~20")
        self.assertEqual(R("$7376s1%, $7376s3%", 116).text, "10%, 80%")
        self.assertEqual(R("총 $172o1", 116).text, "총 40")

    def test_regen_aura_total_floor(self):
        self.assertEqual(R("$d에 걸쳐 총 $o1", 433).text, "18초에 걸쳐 총 61")

    def test_expression_and_precision(self):
        self.assertEqual(R("${$172s1*2}", 116).text, "20")
        self.assertEqual(R("${$7376s3/3}.1%", 116).text, "26.7%")
        self.assertEqual(R("${max($7376s3,100)-1}", 116).text, "99")
        self.assertEqual(R("${$d*2}", 172).text, "24")              # 식 안의 $d 는 초 숫자
        self.assertEqual(R("$/10;s1초", 433).text, "1.7초")
        self.assertEqual(R("$/1000;s1", 116).text, "0.04")
        self.assertEqual(R("$*2;s1", 172).text, "20")

    def test_desc_vars(self):
        self.assertEqual(R("${$s1*$<mult>}", 172).text, "${$s1*$<mult>}")    # 172 에는 변수 정의가 없다
        r = R("배수 $<mult>, 두 배 $<two>", 116)
        self.assertEqual(r.text, "배수 1.5, 두 배 3")               # 변수 단독은 값 그대로, ${} 결과는 정수 반올림
        r = R("${$m2*$<frostdamage>}", 116)                         # 특성 조건이 든 변수는 풀지 않는다
        self.assertEqual((r.text, r.unresolved), ("${$m2*$<frostdamage>}", ["cond"]))
        self.assertEqual(R("$<lvl>", 116).unresolved, ["player"])
        self.assertEqual(R("$<self>", 116).unresolved, ["cycle"])
        self.assertEqual(R("$<nope>", 116).unresolved, ["<var>"])

    def test_spell_level_values(self):
        r = R("$h% 확률, $u회 중첩, $n회, 최대 $i명, $a1미터, $proccooldown초, $d", 10)
        self.assertEqual(r.text, "100% 확률, 5회 중첩, 3회, 최대 4명, 8미터, 1.5초, 1.5분")
        self.assertEqual(R("$a1미터 $r미터", 1449).text, "10미터 $r미터")   # 사거리 없음 → 원문

    def test_player_state_unresolved(self):
        r = R("$z|1으로;로; 귀환합니다. ${$PL*5}|1을;를; 넘는 $AP", 8690)
        self.assertEqual(r.text, "$z|1으로;로; 귀환합니다. ${$PL*5}|1을;를; 넘는 $AP")
        self.assertEqual(r.unresolved, ["z", "player", "player"])

    def test_conditional_keeps_structure(self):
        r = R("$?a14748[${$s1*2}][$s1]의 피해", 17)
        self.assertEqual(r.text, "$?a14748[88][44]의 피해")
        self.assertEqual(r.unresolved, ["cond"])
        r = R("$?s1[A]?s2[B][$s1]끝", 17)
        self.assertEqual(r.text, "$?s1[A]?s2[B][44]끝")

    def test_spelldesc_name_icon_null(self):
        r = R(FACTS[900].desc, 900)
        self.assertEqual(r.text, "보호막 44, 30초 동안. 그리고 화염구. 끝")
        self.assertEqual(R(FACTS[901].desc, 901).unresolved, ["cycle"])
        self.assertEqual(R(FACTS[902].desc, 902).text, "보호막 44, 30초 동안.")
        self.assertEqual(R("$@spelldesc55555", 900).unresolved, ["missing_spell"])

    def test_malformed_input_does_not_crash(self):
        for t in ("${$m2$*2}", "${($s1+1}", "${1/0}", "$?s1[열림", "끝에 $", "${__import__('os')}", "$@", "$<",
                  "${$s1", "$/x;s1"):
            r = R(t, 116)
            self.assertEqual(r.text, t, t)
            self.assertTrue(r.unresolved, t)

    def test_missing_effect_and_duration(self):
        self.assertEqual(R("$s3", 133).unresolved, ["missing_effect"])
        self.assertEqual(R("$d", 8690).unresolved, ["d"])
        self.assertEqual(R("$o1", 116).unresolved, ["o"])
        self.assertEqual(R("$1234567s1", 133).unresolved, ["missing_spell"])

    def test_zero_effect_value_is_not_asserted(self):
        r = R("$s1의 피해, ${$m1*2}%", 10)                              # 기본값 0 인 효과
        self.assertEqual((r.text, r.unresolved), ("$s1의 피해, ${$m1*2}%", ["zero_value", "zero_value"]))

    def test_rounding_note(self):
        self.assertIn("rounded", R("${$172s1/3}", 116).notes)            # 3.33 → 3
        self.assertNotIn("rounded", R("${$172s1/3}.1", 116).notes)

    def test_range_in_expression_is_not_guessed(self):
        r = R("${$s1*2}", 133)
        self.assertEqual(r.unresolved, ["range_in_expr"])


class TestFormat(unittest.TestCase):
    def test_duration(self):
        self.assertEqual([SD.fmt_duration(x) for x in (1500, 8000, 60000, 90000, 100000, 1800000, 3600000, 86400000)],
                         ["1.5초", "8초", "1분", "1.5분", "100초", "30분", "1시간", "1일"])

    def test_particles(self):
        p = SD.apply_particles
        self.assertEqual(p("3분|1이;가; 지나면"), "3분이 지나면")
        self.assertEqual(p("1000|1을;를;"), "1000을")             # 천(ㄴ)
        self.assertEqual(p("5|1을;를;"), "5를")                   # 오
        self.assertEqual(p("10|1으로;로;"), "10으로")             # 십(ㅂ)
        self.assertEqual(p("1|1으로;로;"), "1로")                 # 일(ㄹ) + 으로/로 → 로
        self.assertEqual(p("전류|1으로;로;"), "전류로")
        self.assertEqual(p("스톰윈드|1으로;로;"), "스톰윈드로")
        self.assertEqual(p("$z|1으로;로;"), "$z|1으로;로;")       # 앞이 안 풀린 변수면 그대로
        self.assertEqual(p("50%|1을;를;"), "50%를")

    def test_numbers(self):
        self.assertEqual((SD.fmt_num(2.0), SD.fmt_num(0.5), SD.fmt_num(26.666, 1), SD.fmt_num(1.25)),
                         ("2", "0.5", "26.7", "1.25"))


if __name__ == "__main__":
    unittest.main()
