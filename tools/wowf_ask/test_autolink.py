"""결정적 자동 링크(autolink.py) 테스트: 퀘스트 로그 제목·wowlocal 결과의 한글 이름 → 참조 토큰과 refs."""
import json
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wask.autolink as al  # noqa: E402
import wask.service as sv  # noqa: E402
from test_service import BASE_Q, SID, QC, Env  # noqa: E402

# 사용자 스크린샷 사례: 로그 퀘스트 2개, wowlocal(local_quest 301) 결과의 NPC 2명
LOG = [{"id": 301, "title": "아이언포지에 보고", "lv": 15}, {"id": 256, "title": "초크술 현상수배", "lv": 22}]
LOCAL_Q301 = {"source": "QuestieDB@08d2eaa", "kind": "quest", "id": 301, "name_ko": "아이언포지에 보고",
              "name_en": "Report to Ironforge", "level": 15, "min_level": 10,
              "starters": [{"kind": "npc", "id": 1105, "name_ko": "예른 혼헬름", "name_en": "Jern Hornhelm",
                            "loc": [{"ui_map_id": 1432, "x": 37.24, "y": 47.38}]}],
              "enders": [{"kind": "npc", "id": 1356, "name_ko": "발굴조사단장 스톰파이크", "name_en": "Prospector Stormpike",
                          "loc": [{"ui_map_id": 1455, "x": 74.64, "y": 11.74}]}],
              "rewards": [{"kind": "item", "id": 2589, "name_ko": "리넨 옷감", "name_en": "Linen Cloth"}]}


def harvested():
    st = {}
    al.harvest_local(json.dumps(LOCAL_Q301, ensure_ascii=False), st)
    return st


class HarvestTest(unittest.TestCase):
    def test_harvest_local_shapes(self):
        st = harvested()
        self.assertEqual(st["g:1105"], {"k": "g", "id": 1105, "src": "local", "n": "Jern Hornhelm", "ko": "예른 혼헬름",
                                        "map": 1432, "x": 37.2, "y": 47.4})
        self.assertEqual((st["q:301"]["ko"], st["q:301"]["lv"], st["q:301"]["min"]), ("아이언포지에 보고", 15, 10))
        self.assertEqual(st["i:2589"]["ko"], "리넨 옷감")
        st2 = {"g:240": {"k": "g", "id": 240, "n": "Marshal Dughan", "map": 1436}}     # wowdb 값은 덮지 않음
        al.harvest_local(json.dumps({"source": "QuestieDB@x", "kind": "npc", "data": {
            "id": 240, "name_ko": "치안대장 더그한", "locations": [{"ui_map_id": 1429, "x": 42.1, "y": 65.9}]}}), st2)
        self.assertEqual((st2["g:240"]["map"], st2["g:240"]["ko"]), (1436, "치안대장 더그한"))
        for bad in ("not json", json.dumps({"kind": "npc", "id": 1, "name_ko": "가나"}), json.dumps([1, 2])):
            s = {}
            al.harvest_local(bad, s)
            self.assertEqual(s, {})                                         # wowlocal 결과가 아니면 무시


class LinkTest(unittest.TestCase):
    def apply(self, lines, refs=(), log=LOG, ents=None):
        res = {"lines": list(lines), "refs": list(refs), "entities_used": {}}
        return al.apply(res, log, harvested() if ents is None else ents)

    def test_screenshot_case(self):
        out = self.apply(["먼저 '아이언포지에 보고'를 완료하세요.",
                          "예른 혼헬름에게서 받아 발굴조사단장 스톰파이크에게 가져갑니다.",
                          "다음으로 “초크술 현상수배”도 진행하세요."])
        self.assertEqual(out["lines"], ["먼저 {q:301}를 완료하세요.",
                                        "{g:1105}에게서 받아 {g:1356}에게 가져갑니다.",
                                        "다음으로 {q:256}도 진행하세요."])
        self.assertEqual([(r["k"], r["id"]) for r in out["refs"]], [("q", 301), ("g", 1105), ("g", 1356), ("q", 256)])
        g = out["refs"][1]
        self.assertEqual((g["map"], g["x"], g["y"], g["ko"]), (1432, 37.2, 47.4, "예른 혼헬름"))
        q = out["refs"][0]
        self.assertEqual((q["ko"], q["lv"]), ("아이언포지에 보고", 15))       # 로그 퀘스트가 우선
        self.assertIn("q:256", out["entities_used"])

    def test_ambiguous_not_linked(self):
        ents = {"g:1": {"k": "g", "id": 1, "ko": "경비병"}, "g:2": {"k": "g", "id": 2, "ko": "경비병"},
                "q:9": {"k": "q", "id": 9, "ko": "아이언포지에 보고"}}
        out = self.apply(["경비병에게 말을 거세요. 아이언포지에 보고"], ents=ents)
        self.assertEqual(out["lines"], ["경비병에게 말을 거세요. {q:301}"])      # 동명은 로그 퀘스트 우선, NPC 동명은 비치환
        out = self.apply(["아이언포지에 보고"], log=[{"id": 1, "title": "아이언포지에 보고"},
                                                     {"id": 2, "title": "아이언포지에 보고"}], ents={})
        self.assertEqual(out["lines"], ["아이언포지에 보고"])                  # 로그 안에서도 모호하면 그대로

    def test_existing_token_and_adjacent_token(self):
        out = self.apply(["{q:301} 아이언포지에 보고 를 끝내세요", "이미 {g:1105} 있음", "{q:301}"],
                         refs=[{"k": "q", "id": 301, "n": "Report to Ironforge"}])
        self.assertEqual(out["lines"], ["{q:301} 아이언포지에 보고 를 끝내세요", "이미 {g:1105} 있음", "{q:301}"])
        self.assertEqual(self.apply(["{q:아이언포지에 보고}"])["lines"], ["{q:아이언포지에 보고}"])  # 토큰 안은 그대로

    def test_non_hangul_and_short_untouched(self):
        ents = {"g:5": {"k": "g", "id": 5, "ko": "Hogger"}, "g:6": {"k": "g", "id": 6, "ko": "곰"}}
        out = self.apply(["Hogger 근처의 곰 Report to Ironforge"], ents=ents, log=[])
        self.assertEqual(out["lines"], ["Hogger 근처의 곰 Report to Ironforge"])

    def test_repeated_name_all_replaced_one_ref(self):
        out = self.apply(["아이언포지에 보고, 다시 아이언포지에 보고", "또 '아이언포지에 보고'"])
        self.assertEqual(out["lines"], ["{q:301}, 다시 {q:301}", "또 {q:301}"])
        self.assertEqual([r["id"] for r in out["refs"]], [301])

    def test_longest_first(self):
        ents = {"g:1356": {"k": "g", "id": 1356, "ko": "발굴조사단장 스톰파이크"}, "g:7": {"k": "g", "id": 7, "ko": "스톰파이크"}}
        out = self.apply(["발굴조사단장 스톰파이크와 스톰파이크"], ents=ents, log=[])
        self.assertEqual(out["lines"], ["{g:1356}와 {g:7}"])

    def test_refs_limit_16(self):
        log = [{"id": 1000 + i, "title": f"퀘스트제목{i:02d}"} for i in range(20)]
        out = self.apply([" ".join(f"퀘스트제목{i:02d}" for i in range(20))], log=log, ents={})
        self.assertEqual(len(out["refs"]), 16)
        self.assertEqual(out["refs"][0]["id"], 1000)
        self.assertEqual(out["lines"][0].count("{q:"), 16)                  # refs 가 있는 토큰만 남는다
        self.assertTrue(out["lines"][0].endswith("퀘스트제목16 퀘스트제목17 퀘스트제목18 퀘스트제목19"))   # 넘친 것은 평문 이름


class RefsOverflowTest(unittest.TestCase):
    """애드온은 refs 를 16개까지만 받는다(A.REF_MAX). 넘친 토큰은 refs 가 없어 이름이 비므로 평문 이름으로 바꾼다."""

    @staticmethod
    def run22(extra_map=True):
        ents = {}
        toks = []
        for i in range(8):
            ents[f"q:{i}"] = {"k": "q", "id": i, "ko": f"퀘스트{i}"}
            toks.append(f"{{q:{i}}}")
        for i in range(8):
            ents[f"g:{i}"] = {"k": "g", "id": i, "ko": f"엔피씨{i}"}
            toks.append(f"{{g:{i}}}")
        for i in range(4):
            ents[f"i:{i}"] = {"k": "i", "id": i, "ko": f"아이템{i}"}
            toks.append(f"{{i:{i}}}")
        lines = ["{m:스톰윈드@10.0,20.0} 근처 " + " ".join(toks[:11]), " ".join(toks[11:]) + " 끝"]
        if not extra_map:
            lines[0] = lines[0].replace("{m:스톰윈드@10.0,20.0} 근처 ", "")
        res = {"ok": True, "lines": lines, "refs": [], "entities_used": ents}
        return al.apply(res, [], {}, limit=16, map_index={})

    def test_gqi_first_overflow_plain(self):
        out = self.run22()
        keys = [f"{r['k']}:{r.get('id', r.get('n'))}" for r in out["refs"]]
        self.assertEqual(len(out["refs"]), 16)
        self.assertFalse(any(r["k"] == "m" for r in out["refs"]))             # g/q/i 가 지도 지점보다 먼저
        text = " ".join(out["lines"])
        self.assertIn("{m:스톰윈드@10.0,20.0} 근처", text)                      # 넘친 지도 토큰은 그대로(애드온이 아이콘과 이름만 그린다)
        for r in out["refs"]:
            self.assertIn("{%s:%s}" % (r["k"], r["id"]), text)
        # 화면에 남은 토큰은 모두 refs 가 있다
        import re
        for m in re.finditer(r"\{([gqis]):(\d+)\}", text):
            self.assertIn((m.group(1), int(m.group(2))), {(r["k"], r["id"]) for r in out["refs"]}, keys)
        self.assertIn("아이템3", text)                                         # 뒤쪽 g/q/i: 넘치면 이름으로

    def test_finalize_refs_also_limits(self):
        """finalize_refs 만 거치는 경로(먼저 쓰는 답)도 같은 규칙: 넘친 토큰은 평문, 상한 이하는 그대로."""
        import wask.claude_runner as cr
        ents = {f"q:{i}": {"k": "q", "id": i, "ko": f"퀘스트{i}"} for i in range(20)}
        line = " ".join("{q:%d}" % i for i in range(20))
        r = cr.finalize_refs({"lines": [line], "entities": dict(ents)})
        self.assertEqual(len(r["refs"]), 16)
        self.assertEqual(r["lines"][0].count("{q:"), 16)
        self.assertTrue(r["lines"][0].endswith("퀘스트16 퀘스트17 퀘스트18 퀘스트19"))
        small = " ".join("{q:%d}" % i for i in range(16))
        r = cr.finalize_refs({"lines": [small], "entities": dict(ents)})
        self.assertEqual((len(r["refs"]), r["lines"][0]), (16, small))

    def test_under_limit_unchanged(self):
        res = {"ok": True, "lines": ["{q:1}과 {g:2}와 {m:스톰윈드@10.0,20.0}"], "refs": [],
               "entities_used": {"q:1": {"k": "q", "id": 1, "ko": "가"}, "g:2": {"k": "g", "id": 2, "ko": "나"}}}
        out = al.apply(res, [], {}, limit=16, map_index={})
        self.assertEqual(out["lines"], ["{q:1}과 {g:2}와 {m:스톰윈드@10.0,20.0}"])
        self.assertEqual([r["k"] for r in out["refs"]], ["q", "g", "m"])

    def test_map_gets_leftover_slots(self):
        out = self.run22()
        # 22종 중 g/q/i 가 20개라 지도 칸은 없다. g/q/i 가 16개 미만이면 지도가 남은 칸을 쓴다
        lines = ["{m:스톰윈드@10.0,20.0} " + " ".join("{q:%d}" % i for i in range(15)) + " {m:엘윈 숲@30.0,40.0}"]
        ents = {f"q:{i}": {"k": "q", "id": i, "ko": f"퀘스트{i}"} for i in range(15)}
        out = al.apply({"ok": True, "lines": lines, "refs": [], "entities_used": ents}, [], {}, limit=16, map_index={})
        self.assertEqual(len(out["refs"]), 16)
        self.assertEqual([r["k"] for r in out["refs"]].count("m"), 1)
        self.assertEqual(out["lines"][0].count("{m:"), 2)                       # refs 없는 지도 토큰은 그대로 남는다


class LongestNameWinsTest(unittest.TestCase):
    """더 긴 아이템 이름 안의 짧은 이름(기술 '검은 전투군마')이 먼저 링크되어 '{s:22717} 마구'가 되지 않는다(질의 DY3Q7K-001)."""
    ITEM = {"k": "i", "id": 18241, "ko": "검은 전투군마 마구", "n": "Black War Steed Bridle"}
    SPELL = {"k": "s", "id": 22717, "ko": "검은 전투군마", "n": "Black War Steed"}

    def lookup(self, ph):
        out = []
        if "검은 전투군마 마구" in ph:
            out.append(("검은 전투군마 마구", "i:18241", dict(self.ITEM)))
        if "검은 전투군마" in ph:
            out.append(("검은 전투군마", "s:22717", dict(self.SPELL)))
        return out

    def test_phrases_reach_item_with_glued_tail(self):
        ln = ["판매 NPC는입니다. 검은 전투군마 마구는이며 가격은 100골드입니다."]
        self.assertNotIn("검은 전투군마 마구", al.phrases(ln))                  # 기본 구절은 그대로
        self.assertIn("검은 전투군마 마구", al.phrases(ln, glued=True))
        seen = []
        al.apply({"ok": True, "lines": ln, "refs": []}, [], {}, local_lookup=lambda ph: seen.append(set(ph)) or ())
        self.assertIn("검은 전투군마 마구", seen[0])

    def test_glued_phrases_do_not_crowd_out_base(self):
        """기본 구절이 이미 400개 이상이면 보조 구절을 더하지 않는다(조회기가 앞에서부터 400개만 본다)."""
        words = [f"가{chr(0xAC00 + i)}{chr(0xAC00 + j)}나다라" for i in range(20) for j in range(0, 20)]
        ln = [" ".join(words)]
        base = al.phrases(ln)
        self.assertGreater(len(base), 400)
        seen = []
        al.apply({"ok": True, "lines": ln, "refs": []}, [], {}, local_lookup=lambda ph: seen.append(set(ph)) or ())
        self.assertEqual(seen[0], base)

    def test_item_wins_over_spell(self):
        res = {"ok": True, "lines": ["검은 전투군마 마구는이며 가격은 100골드입니다.", "검은 전투군마를 탑니다."], "refs": []}
        out = al.apply(res, [], {}, limit=16, local_lookup=self.lookup)
        self.assertEqual(out["lines"], ["{i:18241}는이며 가격은 100골드입니다.", "{s:22717}를 탑니다."])

    def test_fuzzy_skips_inside_longer_name(self):
        ents = {"g:5": {"k": "g", "id": 5, "ko": "검은 전투군바"}}      # 한 글자 차이 NPC
        cands = al.build_candidates(entities={"i:18241": dict(self.ITEM)})
        t, added = al.link_fuzzy("검은 전투군마 마구를 샀다", ents, protect=cands)
        self.assertEqual((t, added), ("검은 전투군마 마구를 샀다", []))
        t, added = al.link_fuzzy("검은 전투군마를 샀다", ents, protect=cands)       # 긴 이름 밖이면 기존대로 보정
        self.assertEqual((t, added), ("{g:5}를 샀다", ["g:5"]))


class EnglishAndHarvestTest(unittest.TestCase):
    def test_harvest_place_and_spell(self):
        st = {}
        al.harvest_local(json.dumps({"source": "wago.tools DB2@1 + QuestieDB@x", "kind": "place", "facilities": {
            "trainer": {"npcs": [{"id": 812, "name_ko": "알마 제인로즈", "ui_map_id": 1433, "x": 16.6, "y": 45.77}]}}}), st)
        al.harvest_local(json.dumps({"source": "wago.tools DB2@1", "kind": "spell", "id": 818, "name_ko": "작은 모닥불",
                                     "name_en": "Basic Campfire"}), st)
        self.assertEqual(st["g:812"]["map"], 1433)
        self.assertEqual(st["s:818"]["ko"], "작은 모닥불")
        t, added = al.link_text("교관은 알마 제인로즈, 주문은 작은 모닥불", al.build_candidates(entities=st))
        self.assertEqual(added, ["g:812", "s:818"])

    def test_english_to_token_and_paren_cleanup(self):
        ent = {"k": "i", "id": 4471, "n": "Flint and Tinder", "ko": "부싯돌과 불쏘시개"}
        res = {"lines": ["도구는 Flint and Tinder입니다.", "재료는 {i:4470} 1개(Simple Wood, ), 끝.",
                         "주문 {s:818}({s:818}, 주문 1229737)입니다."],
               "entities_used": {"i:4470": {"k": "i", "id": 4470, "n": "Simple Wood", "ko": "장작나무"},
                                 "s:818": {"k": "s", "id": 818, "n": "Basic Campfire", "ko": "작은 모닥불"}}}
        out = al.apply(res, en_lookup=lambda ph: [("flint and tinder", "i:4471", ent),
                                                    ("simple wood", "i:4470", {"k": "i", "id": 4470, "ko": "장작나무"})])
        self.assertEqual(out["lines"][0], "도구는 {i:4471}입니다.")
        self.assertEqual(out["lines"][1], "재료는 {i:4470} 1개, 끝.")
        self.assertEqual(out["lines"][2], "주문 {s:818}입니다.")

    def test_english_phrases_skip_tokens(self):
        ph = al.english_phrases(["{i:1} Flint and Tinder 와 Simple Wood"])
        self.assertIn("Flint and Tinder", ph)
        self.assertIn("Simple Wood", ph)


class LinkRobustnessTest(unittest.TestCase):
    ENTS = {"g:151": {"k": "g", "id": 151, "ko": "브로그 햄피스트", "map": 1429, "x": 44.0, "y": 65.9},
            "i:278083": {"k": "i", "id": 278083, "ko": "의식용 부싯돌과 불쏘시개"},
            "i:281044": {"k": "i", "id": 281044, "ko": "의식용 부싯돌과 불쏘시개"},
            "i:4471": {"k": "i", "id": 4471, "ko": "부싯돌과 불쏘시개"}}

    def test_ambiguous_longer_name_blocks_short_name(self):
        res = {"lines": ["비슷한 '의식용 부싯돌과 불쏘시개'는 아닙니다. 필요한 것은 부싯돌과 불쏘시개입니다."], "entities_used": {}}
        out = al.apply(res, entities=self.ENTS)["lines"][0]
        self.assertIn("'의식용 부싯돌과 불쏘시개'", out)
        self.assertIn("{i:4471}입니다", out)

    def test_fuzzy_npc_one_syllable_and_coords(self):
        res = {"lines": ["엘윈 숲(지도 1429)에서 브로그 햄퍼스트에게 삽니다. 좌표는 (44.0, 65.9)이고 같은 지도입니다."],
               "entities_used": {}}
        out = al.apply(res, entities=self.ENTS)["lines"][0]
        self.assertEqual(out, "엘윈 숲에서 {g:151}에게 삽니다. 같은 지도입니다.")

    def test_fuzzy_needs_unique_and_not_exact(self):
        ents = {"g:1": {"k": "g", "id": 1, "ko": "브로그 햄피스트"}, "g:2": {"k": "g", "id": 2, "ko": "브로그 햄피스터"}}
        t, added = al.link_fuzzy("브로그 햄피스타가 있다", ents)      # 두 NPC 와 한 글자 차이 → 건드리지 않음
        self.assertEqual((t, added), ("브로그 햄피스타가 있다", []))


class ObjectMapLinkTest(unittest.TestCase):
    IDX = {"붉은마루산맥": {1433}, "엘윈숲": {1429}}

    def test_object_name_with_map_id_and_bare_coords(self):
        ln = "시작은 돌망루 요새 근처의 오래된 사자상(1433번 지도, 79.4, 46.8)이고, 종료는 빈 항아리(58.2, 49.8)입니다."
        out, added = al.link_maps(ln, self.IDX)
        self.assertEqual(out, "시작은 돌망루 요새 근처의 {m:오래된 사자상@79.4,46.8}이고, 종료는 {m:빈 항아리@58.2,49.8}입니다.")
        self.assertEqual({e["map"] for _, e in added}, {1433})

    def test_unknown_map_id_or_no_map_context_untouched(self):
        self.assertEqual(al.link_maps("사자상(99999번 지도, 1.0, 2.0)입니다", self.IDX)[0],
                         "사자상(99999번 지도, 1.0, 2.0)입니다")
        self.assertEqual(al.link_maps("빈 항아리(58.2, 49.8)입니다", self.IDX)[0], "빈 항아리(58.2, 49.8)입니다")


class ServiceAutolinkTest(unittest.TestCase):
    def test_finalize_links_log_and_local(self):
        e = Env()
        try:
            e.svc.names = sv.NamesKo(None)
            res = {"ok": True, "conf": "mid", "lines": ["'아이언포지에 보고'를 들고 예른 혼헬름에게"],
                   "entities": harvested()}
            out = e.svc._finalize(res, {**BASE_Q, "level": 15, "locale": "koKR", "meta": {"quests": LOG}}, None,
                                  remote=False)
            self.assertEqual(out["lines"], ["{q:301}를 들고 {g:1105}에게"])
            self.assertEqual([(r["k"], r["id"]) for r in out["refs"]], [("q", 301), ("g", 1105)])
        finally:
            e.close()

    def test_fast_tier_gets_refs_from_quest_log(self):
        e = Env()
        try:
            def ask_fn(q, on_event=None, tier="deep", proc_holder=None, timeout=None, **_):
                return {"ok": True, "tier": tier, "conf": "low", "src": "fake",
                        "lines": ["진행 중인 '초크술 현상수배'부터 끝내세요" if tier == "fast" else "자세히: 초크술 현상수배"]}
            e.svc.ask_fn = ask_fn
            e.svc.fast_enabled = True
            e.frame("Q", **{**BASE_Q, "intent": "ask"}, text="뭐부터 할까", quests="256,22,0,초크술 현상수배",
                    qid=f"{QC}-001", slot="1")
            e.settle()
            d = e.svc.get_query("K7R4XQ-001")
            self.assertEqual([a["lines"] for a in d["answers"]], [["진행 중인 {q:256}부터 끝내세요"], ["자세히: {q:256}"]])
            txt = (e.store.root / "WowfAskSlot001" / "Data.lua").read_text(encoding="utf-8")
            self.assertIn("{q:256}", txt)
            self.assertIn('ko = "초크술 현상수배"', txt)              # 빠른 답에도 refs
        finally:
            e.close()


# ---------------------------------------------------------------- local_recipe 응답 수집 (kind:"recipe", ID 필드 spell_id)
WAGO = "wago.tools DB2@71139"
RECIPE_ID = {"source": WAGO, "kind": "recipe", "spell_id": 1257410, "name_ko": "진줏빛 화장복", "name_en": "Pearly Gown",
             "trivial_low": 130, "min_skill_line_rank": 1, "learn_skill_rank": 110,
             "reagents": [{"id": 4305, "name_ko": "푸른 비단 두루마리", "count": 12}, {"id": 5498, "name_ko": "작은 진주", "count": 6},
                          {"id": 9999999, "missing": True, "count": 1}],
             "product": {"id": 253969, "name_ko": "진줏빛 화장복", "name_en": "Pearly Gown", "quality": 2},
             "taught_by_items": [{"id": 253970, "name_ko": "도안: 진줏빛 화장복"}],
             "learn": {"teach_item": {"id": 253970, "name_ko": "도안: 진줏빛 화장복"}, "level": 40}}
RECIPE_NAME = {**RECIPE_ID, "candidates": [{"spell_id": 777, "name_ko": "다른 화장복", "name_en": "Other Gown"}]}
RECIPE_PROF = {"source": WAGO, "kind": "recipe", "profession": "재봉술", "count": 1,
               "training_ranks": [{"spell_id": 3908, "level": 5, "teach_item": {"id": 555, "name_ko": "교본"}}],
               "recipes": [{"spell_id": 1257410, "name_ko": "진줏빛 화장복", "trivial_low": 130, "product_item_id": 253969}]}


def harvest(o):
    st = {}
    al.harvest_local(json.dumps(o, ensure_ascii=False), st)
    return st


RANGE_BODY = {"source": WAGO, "kind": "recipe_range", "profession": "응급치료", "window": {"skill_from": 150, "skill_to": 300},
              "training_ranks": [
                  {"spell_id": 7924, "rank": "Expert", "teach_item": {"id": 16084, "name_ko": "고급 응급치료서"},
                   "vendors": [{"npc": 2805, "name_ko": "데네브 워커", "name_en": "Deneb Walker",
                                "loc": [{"ui_map_id": 1417, "x": 26.97, "y": 58.83}], "faction": "Alliance"}]},
                  {"spell_id": 10846, "rank": "Artisan", "book_item": {"id": 16085, "name_ko": "전문 응급치료서"},
                   "quests": [{"id": 6624, "name_ko": "응급 치료", "level": 45,
                               "starters": [{"npc": 12939, "name_ko": "의사 구스타프 밴하우젠",
                                             "loc": [{"ui_map_id": 1445, "x": 67.76, "y": 48.97}]}],
                               "preceded_by": [{"id": 6625, "name_ko": "얼라이언스 응급의학회",
                                                "starters": [{"npc": 5150, "name_ko": "니사 파이어스톤",
                                                              "loc": [{"ui_map_id": 1455, "x": 55.09, "y": 58.26}]}]}]}]}],
              "recipes": [{"spell_id": 7929, "name_ko": "두꺼운 비단 붕대", "trivial_low": 180, "product_item_id": 6451,
                           "reagents": [[4306, 2]], "taught_by_items": [16112]}]}


class RecipeRangeHarvestTest(unittest.TestCase):
    def test_range_and_tier_npcs_with_locations(self):
        st = harvest(RANGE_BODY)
        self.assertEqual(st["g:2805"]["ko"], "데네브 워커")
        self.assertEqual((st["g:2805"]["map"], st["g:2805"]["x"], st["g:2805"]["y"]), (1417, 27.0, 58.8))   # 책 판매 NPC 위치
        self.assertEqual(st["g:12939"]["map"], 1445)                                                        # 퀘스트 시작 NPC
        self.assertEqual(st["g:5150"]["ko"], "니사 파이어스톤")                                                # 앞 퀘스트 시작 NPC(교관)
        for k in ("q:6624", "q:6625", "i:16084", "i:16085", "i:6451", "i:16112", "s:7929", "s:7924", "s:10846"):
            self.assertIn(k, st, k)
        self.assertEqual(st["q:6624"]["ko"], "응급 치료")
        self.assertNotIn("i:4306", st)                                    # 이름 없는 재료 id 는 수집하지 않는다

    def test_local_recipe_tiers_use_same_keys(self):
        body = {"source": WAGO, "kind": "recipe", "profession": "응급치료", "count": 0,
                "training_ranks": RANGE_BODY["training_ranks"], "recipes": []}
        st = harvest(body)
        self.assertTrue({"g:2805", "g:12939", "g:5150", "q:6624", "q:6625", "i:16084", "i:16085"} <= set(st))

    def test_learn_vendors_keep_location(self):
        body = {**RECIPE_ID, "learn": {"vendors": [{"npc": 2805, "name_ko": "데네브 워커",
                                                    "loc": [{"ui_map_id": 1417, "x": 26.97, "y": 58.83}]}]}}
        self.assertEqual(harvest(body)["g:2805"]["map"], 1417)


class RecipeHarvestTest(unittest.TestCase):
    def test_id_mode(self):
        st = harvest(RECIPE_ID)
        self.assertEqual(st["s:1257410"], {"k": "s", "id": 1257410, "src": "local", "n": "Pearly Gown", "ko": "진줏빛 화장복",
                                         "_rc": True})
        self.assertNotIn("lv", st["s:1257410"])                       # 제작 숙련 level 은 주문 레벨이 아니다
        for k in ("i:253969", "i:5498", "i:4305", "i:253970"):
            self.assertIn(k, st)
        self.assertEqual(st["i:5498"]["ko"], "작은 진주")
        self.assertEqual(sorted(st), ["i:253969", "i:253970", "i:4305", "i:5498", "s:1257410"])   # missing 항목은 제외

    def test_name_mode_candidates(self):
        st = harvest(RECIPE_NAME)
        self.assertIn("s:777", st)
        self.assertIn("s:1257410", st)

    def test_profession_mode(self):
        st = harvest(RECIPE_PROF)
        self.assertEqual(st["s:1257410"]["ko"], "진줏빛 화장복")
        self.assertIn("i:555", st)                                     # 단계 교본
        self.assertIn("s:3908", st)                                    # 숙련 단계 주문
        self.assertIn("i:253969", st)                                  # 목록의 product_item_id(이름 없이 id 만)

    def test_other_tools_unchanged(self):
        st = harvest({"source": WAGO, "kind": "spell", "id": 818, "name_ko": "작은 모닥불", "name_en": "Basic Campfire",
                      "reagents": [{"id": 1, "name_ko": "가나다"}], "product": {"id": 2, "name_ko": "라마바"}})
        self.assertEqual(sorted(st), ["i:1", "s:818"])                 # reagents[] 는 부모 키로 아이템(kind 없는 행 일반 규칙), product 는 recipe 응답에서만

    def test_finalize_keeps_harvested_tokens(self):
        from wask.claude_runner import finalize_refs
        res = {"lines": ["제작법 {s:1257410}: 재료 {i:5498} 6개, 결과 {i:253969}."], "entities": harvest(RECIPE_ID)}
        out = finalize_refs(res)
        self.assertEqual(out["lines"], ["제작법 {s:1257410}: 재료 {i:5498} 6개, 결과 {i:253969}."])
        self.assertEqual([r["id"] for r in out["refs"]], [1257410, 5498, 253969])

    def test_unharvested_id_still_dropped_and_punct_tidied(self):
        from wask.claude_runner import finalize_refs
        res = {"lines": ["재료는 진주 2개({i:5498}, {i:42}), 끝.", "( {i:42} ) 시작 {i:5498}", "그냥 문장, (괄호) 유지."],
               "entities": harvest(RECIPE_ID)}
        out = finalize_refs(res)
        self.assertEqual(out["lines"][0], "재료는 진주 2개({i:5498}), 끝.")
        self.assertEqual(out["lines"][1], "시작 {i:5498}")
        self.assertEqual(out["lines"][2], "그냥 문장, (괄호) 유지.")        # 토큰이 없는 문장은 불변
        out = finalize_refs({"lines": ["진주 2개({i:42}, ), 끝", "가({i:42})나"], "entities": {}})
        self.assertEqual(out["lines"], ["진주 2개, 끝", "가나"])


RECIPE_LEARN = {**RECIPE_ID, "learn": {"teach_item": {"id": 253970, "name_ko": "도안: 진줏빛 화장복"}, "level": 40,
                                       "vendors": [{"npc": 248202, "area": 17, "faction": "Horde", "name_ko": "짐베크", "name_en": "Jim'bek"}],
                                       "quests": [{"npc": 5, "id": 6610, "area": 1, "level": 30}]},
                "training_ranks": [{"spell_id": 3909, "rank_ko": "수습", "level": 10, "teach_item": {"id": 555, "name_ko": "교본"},
                                    "quests": [{"kind": "quest", "id": 6611, "name_ko": "조개 별미", "name_en": "Clamlette"}]}]}
DUNGEON = {"source": WAGO + " + openmap@x", "kind": "dungeon", "id": 36, "name_ko": "죽음의 폐광",
           "encounters": [{"id": 2741, "name_ko": "라크조르", "name_en": "Rhahk'Zor", "npc_ids": [644, 274298],
                           "loot": [{"id": 5187, "name_ko": "라크조르의 해머", "name_en": "Rhahk'Zor's Hammer", "quality": 3, "chance_pct": 95.0},
                                    {"id": 5191, "name_ko": "코발트 철퇴", "level": 99}]}]}


class RecipeExtraHarvestTest(unittest.TestCase):
    def test_learn_and_ranks(self):
        st = harvest(RECIPE_LEARN)
        self.assertEqual((st["g:248202"]["ko"], st["g:248202"]["n"]), ("짐베크", "Jim'bek"))
        self.assertEqual(st["q:6610"], {"k": "q", "id": 6610, "src": "local"})          # 이름 없이도 수집, level 은 퀘스트 레벨이 아님
        self.assertEqual(st["q:6611"]["ko"], "조개 별미")
        self.assertEqual(st["s:3909"]["id"], 3909)
        self.assertIn("i:555", st)

    def test_profession_product_item_id(self):
        st = harvest(RECIPE_PROF)
        self.assertEqual(st["i:253969"], {"k": "i", "id": 253969, "src": "local"})      # 이름 없는 목록 항목

    def test_dungeon_loot_only(self):
        st = harvest(DUNGEON)
        self.assertEqual(sorted(st), ["i:5187", "i:5191"])                               # 인카운터 id·npc_ids·던전 id 는 제외
        self.assertEqual(st["i:5187"]["ko"], "라크조르의 해머")
        self.assertNotIn("lv", st["i:5191"])
        self.assertEqual(harvest({**DUNGEON, "kind": "place"}), {})                      # 다른 kind 는 불변

    def test_finalize_keeps_vendor_and_loot(self):
        from wask.claude_runner import finalize_refs
        out = finalize_refs({"lines": ["{g:248202}에게서 {i:253970}을, 드롭은 {i:5187}"],
                             "entities": {**harvest(RECIPE_LEARN), **harvest(DUNGEON)}})
        self.assertEqual(out["lines"], ["{g:248202}에게서 {i:253970}을, 드롭은 {i:5187}"])


class RecipeNameCollisionTest(unittest.TestCase):
    LINES = ["진줏빛 화장복은 재봉술로 만듭니다."]

    def test_item_wins_over_recipe_spell(self):
        st = harvest(RECIPE_ID)
        self.assertTrue(st["s:1257410"].get("_rc"))
        c = al.build_candidates(entities=st)
        self.assertEqual(c["진줏빛 화장복"][0], "i:253969")
        t, added = al.link_text(self.LINES[0], c)
        self.assertEqual((t, added), ("{i:253969}은 재봉술로 만듭니다.", ["i:253969"]))
        out = al.apply({"lines": list(self.LINES), "entities_used": {}}, entities=st)
        self.assertEqual(out["lines"], ["{i:253969}은 재봉술로 만듭니다."])
        self.assertTrue(all("_rc" not in r for r in out["refs"]))

    def test_recipe_spell_alone_still_links_without_marker(self):
        st = harvest({**RECIPE_ID, "product": None, "reagents": [], "taught_by_items": [], "learn": None})
        c = al.build_candidates(entities=st)
        self.assertEqual(c["진줏빛 화장복"][0], "s:1257410")
        self.assertNotIn("_rc", c["진줏빛 화장복"][1])

    def test_other_collisions_unchanged(self):
        ss = {"s:1": {"k": "s", "id": 1, "ko": "가나다", "_rc": True}, "s:2": {"k": "s", "id": 2, "ko": "가나다"},
              "i:3": {"k": "i", "id": 3, "ko": "가나다"}}
        self.assertNotIn("가나다", al.build_candidates(entities=ss))                 # 일반 s 가 섞이면 모호
        ii = {"i:3": {"k": "i", "id": 3, "ko": "라마바"}, "i:4": {"k": "i", "id": 4, "ko": "라마바"},
              "s:5": {"k": "s", "id": 5, "ko": "라마바", "_rc": True}}
        self.assertNotIn("라마바", al.build_candidates(entities=ii))                 # i·i 충돌은 그대로
        plain = {"s:1": {"k": "s", "id": 1, "ko": "사아자"}, "i:3": {"k": "i", "id": 3, "ko": "사아자"}}
        self.assertNotIn("사아자", al.build_candidates(entities=plain))              # 표식 없는 s·i 는 그대로


class DropTidyTest(unittest.TestCase):
    def fin(self, *lines, ents=None):
        from wask.claude_runner import finalize_refs
        return finalize_refs({"lines": list(lines), "entities": ents or {}})["lines"]

    def test_separators_around_dropped(self):
        self.assertEqual(self.fin("재료: {i:1}, {i:2}, 천."), ["재료: 천."])
        self.assertEqual(self.fin("재료는 {i:1}·{i:2}·{i:3}, 결과는 끝"), ["재료는, 결과는 끝"])
        self.assertEqual(self.fin("[ {i:1} ] 참고"), ["참고"])
        self.assertEqual(self.fin("진주 2개({i:1}, ), 끝", "가({i:1})나", "( {i:1}, 가)", "천, {i:1}."),
                         ["진주 2개, 끝", "가나", "(가)", "천."])
        self.assertEqual(self.fin("1개, {i:1}, 끝"), ["1개, 끝"])

    def test_unrelated_text_untouched(self):
        line = "가격 1 ,000 골드, f(a ,b), 3 . 5골드, (주) ,"
        self.assertEqual(self.fin(line + " {i:1}"), [line])                              # 지운 자리 밖은 그대로
        self.assertEqual(self.fin(line + " {i:5498}", ents={"i:5498": {"k": "i", "id": 5498}}), [line + " {i:5498}"])


REAL_DB = Path(os.environ.get("WOWF_REAL_DB") or Path(__file__).resolve().parent.parent.parent / "data" / "db" / "local.sqlite")


@unittest.skipUnless(REAL_DB.is_file(), "data/db/local.sqlite(또는 WOWF_REAL_DB) 없음")
class RecipeRealDbTest(unittest.TestCase):
    def test_pearly_gown_three_modes(self):
        import wask.local_mcp as local_mcp
        srv = local_mcp.LocalServer(REAL_DB)
        try:
            for args in ({"id": 1257410}, {"name": "진줏빛 화장복"}, {"profession": "재봉술"}):
                body = json.loads(srv.local_recipe(args))
                st = harvest(body)
                if "profession" in args:                       # 목록은 400건 제한이라 특정 제작법이 없을 수 있다
                    ids = {r["spell_id"] for r in body["recipes"]}
                    self.assertTrue(ids and {int(k[2:]) for k in st if k.startswith("s:")} >= ids)
                    continue
                self.assertIn("s:1257410", st, args)
                for k in ("i:253969", "i:5498"):
                    self.assertIn(k, st, args)
        finally:
            pass


@unittest.skipUnless(REAL_DB.is_file(), "data/db/local.sqlite(또는 WOWF_REAL_DB) 없음")
class ExtraRealDbTest(unittest.TestCase):
    def test_dungeon_loot_and_vendors(self):
        import wask.local_mcp as local_mcp
        srv = local_mcp.LocalServer(REAL_DB)
        st = harvest(json.loads(srv.local_dungeon({"name": "죽음의 폐광"})))
        self.assertIn("i:5187", st)
        self.assertGreaterEqual(sum(1 for k in st if k.startswith("i:")), 20)
        self.assertEqual(sorted({k[0] for k in st}), ["i"])
        st = harvest(json.loads(srv.local_recipe({"name": "진줏빛 화장복"})))
        self.assertTrue({"g:248202", "g:256735"} <= set(st))                              # 도안 판매 NPC
        st = harvest(json.loads(srv.local_recipe({"profession": "재봉술"})))
        self.assertTrue({"s:3909", "s:3910", "s:12180"} <= set(st))                       # 숙련 단계 주문
        srv = local_mcp.LocalServer(REAL_DB, faction="Alliance")
        r = srv.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
            "name": "local_recipe_range", "arguments": {"profession": "응급치료", "skill_from": 150, "skill_to": 300}}})
        st = harvest(json.loads(r["result"]["content"][0]["text"]))
        self.assertTrue({"g:2805", "g:12939", "g:5150", "q:6624", "q:6625", "i:16084", "i:16085"} <= set(st))
        self.assertEqual(st["g:2805"]["map"], 1417)
        self.assertNotIn("g:13476", st)                                                    # 반대 진영 판매 NPC


CATALOG_MOUNT = {"source": "QuestieDB@e185058", "kind": "catalog_mount", "viewer_faction": "Alliance", "count": 2,
                 "mounts": [{"id": 18241, "name_ko": "검은 전투군마 마구", "name_en": "Black War Steed Bridle", "quality": 4,
                             "required_level": 40, "price_text": "100골드",
                             "sold_by": [{"id": 12783, "name_ko": "부관 칼터", "faction": "both"}]},
                            {"id": 1041, "name_ko": "검은 늑대 뿔피리", "name_en": "Horn of the Black Wolf", "quality": 3,
                             "required_level": 40, "price_text": "20골드"}],
                 "riding": {"trainers": [{"kind": "npc", "id": 4732, "name_ko": "랜들 헌터"}]}}


def kindless(body):
    st = {}
    al.harvest_local(json.dumps(body, ensure_ascii=False), st)
    return st


class CatalogMountHarvestTest(unittest.TestCase):
    """local_catalog(mount) 의 mounts[] 행과 sold_by[] 는 kind 가 없다. 수집하지 못하면 모델이 쓴 {i:ID} {g:ID} 가
    확인되지 않은 ID 로 지워져 '판매 NPC는입니다. 마구는이며' 처럼 이름이 빈다(질의 DY3Q7K-001)."""

    def test_rows_and_vendors_harvested(self):
        st = kindless(CATALOG_MOUNT)
        self.assertEqual((st["i:18241"]["ko"], st["i:18241"]["n"]), ("검은 전투군마 마구", "Black War Steed Bridle"))
        self.assertEqual(st["g:12783"]["ko"], "부관 칼터")
        self.assertIn("i:1041", st)
        self.assertIn("g:4732", st)                       # 기존: kind 가 있는 타기 교관
        self.assertNotIn("lv", st["i:18241"])             # required_level 은 아이템 레벨이 아니다

    def test_tokens_survive_finalize(self):
        import wask.claude_runner as cr
        line = "[구매 조건] 판매 NPC는 {g:12783}입니다. 마구는 {i:18241}이며 가격은 100골드입니다."
        r = cr.finalize_refs({"lines": [line], "entities": kindless(CATALOG_MOUNT)})
        self.assertEqual(r["lines"], [line])
        self.assertEqual({(x["k"], x["id"]) for x in r["refs"]}, {("g", 12783), ("i", 18241)})

    def test_harvest_result_dispatch(self):
        import wask.claude_runner as cr
        st = {}
        cr.harvest_result("mcp__wowlocal__local_catalog", json.dumps(CATALOG_MOUNT, ensure_ascii=False), st)
        self.assertIn("g:12783", st)
        cr.harvest_result("mcp__wowfstate__player_state", "not json", st)       # 깨진 본문은 무시
        cr.harvest_result(None, None, st)


SRC = "QuestieDB@e185058"


class KindlessRowsTest(unittest.TestCase):
    """kind 없는 행은 부모 키 이름으로 종류를 정한다(harvest_local 한 곳)."""

    def test_npc_sells(self):                                      # local_npc(판매 NPC)
        st = kindless({"source": SRC, "kind": "npc", "id": 12783, "name_ko": "부관 칼터",
                       "sells": [{"id": 18241, "name_ko": "검은 전투군마 마구", "price_text": "100골드"}]})
        self.assertEqual(st["i:18241"]["ko"], "검은 전투군마 마구")
        self.assertIn("g:12783", st)

    def test_quest_acquire_item_and_reagents(self):                # local_quest.acquire[].item, methods[].reagents[], vendors[]
        st = kindless({"source": SRC, "kind": "quest", "id": 22, "name_ko": "퀘스트", "acquire": [
            {"item": {"id": 723, "name_ko": "곰 발톱"},
             "methods": [{"method": "craft", "reagents": [{"id": 2589, "name_ko": "리넨 옷감", "count": 2}]},
                         {"method": "vendor", "vendors": [{"kind": "npc", "id": 1471, "name_ko": "상인"}]}]}]})
        self.assertEqual({k for k in st if k[0] == "i"}, {"i:723", "i:2589"})
        self.assertIn("g:1471", st)

    def test_npc_absent(self):                                     # npc, quests[], candidates[]
        st = kindless({"source": SRC, "kind": "npc_absent", "npc": {"id": 1646, "name_ko": "바로스 알렉스턴", "faction": "Alliance"},
                       "quests": [{"id": 389, "name_ko": "바질 스레드", "role": "start", "level": 22}],
                       "candidates": [{"id": 311, "name_ko": "스벤 요르겐"}]})
        self.assertEqual(sorted(st), ["g:1646", "g:311", "q:389"])
        self.assertEqual(st["q:389"]["lv"], 22)

    def test_gear_list(self):                                      # local_list(gear): items[] + drop_from[]
        st = kindless({"source": SRC, "kind": "gear", "items": [
            {"id": 7691, "name_ko": "미이라 수의", "quality": 3, "item_level": 35,
             "drop_from": [{"id": 6488, "name_ko": "타락한 용사", "name_en": "Fallen Champion"}]}]})
        self.assertEqual(sorted(st), ["g:6488", "i:7691"])

    def test_trainer_catalog(self):                                # vendors[](npc 키), starters[], preceded_by[], teach_item, book_item
        st = kindless({"source": SRC, "kind": "catalog_trainer", "training_ranks": [
            {"teach_item": {"id": 16084, "name_ko": "고급 응급치료서"}, "book_item": {"id": 16085, "name_ko": "전문 응급치료서"},
             "vendors": [{"npc": 2805, "name_ko": "데네브 워커", "loc": [{"ui_map_id": 1417, "x": 27.0, "y": 58.8}]}],
             "quests": [{"id": 6624, "name_ko": "응급 치료", "level": 45,
                         "starters": [{"npc": 12939, "name_ko": "의사 구스타프 밴하우젠"}],
                         "preceded_by": [{"id": 6625, "name_ko": "얼라이언스 응급의학회"}]}]}]})
        self.assertEqual(sorted(st), ["g:12939", "g:2805", "i:16084", "i:16085", "q:6624", "q:6625"])
        self.assertEqual((st["g:2805"]["map"], st["g:2805"]["x"]), (1417, 27.0))

    def test_spell_rows_and_place_quest_sample(self):              # ranks[]/racial_abilities[](spell_id), quests_started.sample[]
        st = kindless({"source": "wago.tools DB2@1", "kind": "ability", "ranks": [{"spell_id": 133, "name_ko": "화염구"}],
                       "racial_abilities": [{"spell_id": 20597, "name_ko": "무정함"}],
                       "quests_started": {"count": 1, "sample": [{"id": 579, "name_ko": "스톰윈드 도서관", "level": 1}]}})
        self.assertEqual(sorted(st), ["q:579", "s:133", "s:20597"])

    def test_not_entities_are_not_harvested(self):
        """이름 공간이 다른 id 는 수집하지 않는다: 후보 목록(지역, 주문), 인카운터, 오브젝트, 이름만 있는 reward_of 행, 템 레벨 없는 items."""
        st = kindless({"source": SRC, "kind": "place", "id": 1519, "name_ko": "스톰윈드",
                       "candidates": [{"id": 16509, "name_ko": "스톰윈드"}],
                       "encounters": [{"id": 2756, "name_ko": "타고르", "npc_ids": [1696]}],
                       "starters": [{"kind": "object", "id": 59, "name_ko": "흙무더기"}],
                       "reward_of": [{"id": 389, "name": "바질 스레드", "level": 22}],
                       "items": [{"id": 9, "name_ko": "퀘스트 보상 요약"}],
                       "sells": [{"id": 5}, {"id": 6, "name_ko": ""}], "zone": {"id": 10, "name_ko": "그늘숲"}})
        self.assertEqual(st, {})

    def test_kind_row_not_overridden(self):
        st = kindless({"source": SRC, "kind": "quest", "id": 1, "name_ko": "q",
                       "starters": [{"kind": "npc", "id": 7, "name_ko": "NPC"}]})
        self.assertEqual(sorted(st), ["g:7", "q:1"])

    def test_autolink_leaves_existing_token_lines_alone(self):
        """수집한 엔티티가 늘어도 이름이 따로 없는 토큰 줄은 자동 링크가 건드리지 않는다. (평문 이름 + 같은 ID 토큰이 이어진 줄은 이 시험 대상이 아니다: 기존 동작, 보고서 참고)"""
        st = kindless(CATALOG_MOUNT)
        res = {"ok": True, "lines": ["판매 NPC는 {g:12783}입니다."], "refs": [{"k": "g", "id": 12783, "ko": "부관 칼터"}],
               "entities": st}
        out = al.apply(res, [], {k: dict(v) for k, v in st.items()}, limit=16)
        self.assertEqual(out["lines"], ["판매 NPC는 {g:12783}입니다."])


class KoNameTokenTest(unittest.TestCase):
    def test_korean_name_token_resolves_to_known_entity(self):
        """모델이 한글 이름 토큰({g:발굴조사단장 스톰파이크})을 써도 이미 아는 엔티티(한 개)면 원격 조회 없이 같은 ID 로 확정한다."""
        import wask.claude_runner as cr
        r = cr.finalize_refs({"lines": ["끝내는 NPC는 {g:발굴조사단장 스톰파이크}입니다."], "entities": harvested()})
        self.assertEqual(r["lines"], ["끝내는 NPC는 {g:1356}입니다."])

    def test_same_korean_name_twice_stays_plain(self):
        """같은 한글 이름이 둘 이상이면 어느 것인지 모른다: 임의 링크 대신 평문(영어 이름의 기존 동작은 그대로)."""
        import wask.claude_runner as cr
        ents = {"q:174": {"k": "q", "id": 174, "n": "Star Watching A", "ko": "별 관측"},
                "q:175": {"k": "q", "id": 175, "n": "Star Watching B", "ko": "별 관측"},
                "g:1": {"k": "g", "id": 1, "n": "Guard", "ko": "경비병", "lv": 10},
                "g:2": {"k": "g", "id": 2, "n": "Guard", "ko": "경비병", "lv": 60}}
        r = cr.finalize_refs({"lines": ["{q:별 관측} 다음 {q:174}", "{g:경비병}에게", "{g:Guard}에게"], "entities": ents}, level=20)
        self.assertEqual(r["lines"][0], "별 관측 다음 {q:174}")
        self.assertEqual(r["lines"][1], "경비병에게")
        self.assertEqual(r["lines"][2], "{g:1}에게")           # 영어 이름은 기존대로 pick_rank (레벨 20 이하 중 최고)

    def test_service_known_counts_unique_korean_names_only(self):
        """_finalize 의 원격 해석 제외 목록: 한글 이름이 하나뿐일 때만 이미 아는 이름이다."""
        import wask.claude_runner as cr
        seen = []

        class Svc(sv.AskService):
            def __init__(self):                 # 최소 속성만
                self.resolver = type("R", (), {"resolve_many": lambda s, pairs, **kw: seen.append(list(pairs)) or {}})()
                self.local = None
                self.names = type("N", (), {"snapshot": lambda s: {}})()
                self.profiles = None
                self.stats = {}

            def _say(self, *a, **k): pass
            def _keep_quest_ids(self, *a, **k): pass
            def _apply_local(self, res, koKR, meta=None): return res
            def _link_sources(self, pid, q): return {}
            def _log_quests(self, pid, q): return []
        ents = {"q:174": {"k": "q", "id": 174, "ko": "별 관측"}, "q:175": {"k": "q", "id": 175, "ko": "별 관측"},
                "g:9": {"k": "g", "id": 9, "ko": "유일 NPC"}}
        res = {"ok": True, "lines": ["{q:별 관측} {g:유일 NPC}"], "entities": ents, "refs": []}
        Svc()._finalize(res, {"locale": "koKR"}, None, remote=True)
        self.assertEqual(seen, [[("q", "별 관측")]])        # 동명 둘은 원격 해석에 맡기고 유일한 한글 이름은 보내지 않는다


REAL = Path(os.environ.get("WOWF_REAL_DB") or Path(__file__).resolve().parents[2] / "data" / "db" / "local.sqlite")


@unittest.skipUnless(REAL.is_file(), "로컬 DB(data/db/local.sqlite 또는 WOWF_REAL_DB)가 없으면 건너뜀")
class KindlessRealDbTest(unittest.TestCase):
    """실제 DB 로 local_* 응답을 만들어, 표에 있는 부모 키 아래의 id+이름 행이 하나도 빠지지 않고 수집되는지 본다."""
    CALLS = [("local_npc", {"id": 12783}), ("local_npc", {"id": 1646}), ("local_catalog", {"kind": "mount"}),
             ("local_catalog", {"kind": "trainer", "profession": "응급치료"}), ("local_npc_absent", {"id": 1646}),
             ("local_npc_absent", {"name": "요르겐"}), ("local_list", {"kind": "gear", "level_min": 20, "level_max": 30, "slot": "머리"}),
             ("local_place", {"name": "스톰윈드"}), ("local_ability", {"name": "화염구"}), ("local_race", {"name": "인간"}),
             ("local_quest", {"id": 396}), ("local_zone_quests", {"zone": "그늘숲"})]

    def test_table_rows_all_collected(self):
        import wask.local_mcp as local_mcp
        import wask.claude_runner as cr
        checked = 0
        for name, args in self.CALLS:
            srv = local_mcp.LocalServer(REAL, faction="Alliance", race="Skyborne", klass="MAGE", level=28)
            srv._begin(args)
            body = getattr(srv, name)(dict(args))
            st = {}
            cr.harvest_result("mcp__wowlocal__" + name, body, st)
            ids = {int(k.split(":")[1]) for k in st}
            root = json.loads(body).get("kind")

            def walk(x, key=None):
                nonlocal checked
                if isinstance(x, list):
                    for y in x:
                        walk(y, key)
                elif isinstance(x, dict):
                    rk = al._ROW_KIND.get(key) if x.get("kind") is None else None
                    if key == "candidates" and root == "npc_absent":
                        rk = "npc"
                    if rk and not (key == "items" and "item_level" not in x):
                        ident = x.get("spell_id") if rk == "spell" else (x.get("id") if isinstance(x.get("id"), int) else x.get("npc"))
                        if isinstance(ident, int) and (x.get("name_ko") or x.get("name_en")):
                            checked += 1
                            self.assertIn(ident, ids, f"{name}{args} {key}: {x}")
                    for k, v in x.items():
                        if isinstance(v, (list, dict)):
                            walk(v, k)
            walk(json.loads(body))
        self.assertGreater(checked, 20)


if __name__ == "__main__":
    unittest.main()
