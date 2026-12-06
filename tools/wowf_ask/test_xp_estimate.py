"""퀘스트 경험치 예상(xp_estimate.py, local_quest 의 xp_estimate) 시험. 순수 함수 경계와 실제 DB(읽기 전용) 응답 필드.
네트워크·모델 없음. 실제 DB 는 WOWF_REAL_DB 또는 data/db/local.sqlite 가 있을 때만.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import wask.local_mcp as LM  # noqa: E402
import wask.prefetch as PF  # noqa: E402
import wask.xp_estimate as XE  # noqa: E402

REAL = Path(os.environ.get("WOWF_REAL_DB") or HERE.parents[1] / "data" / "db" / "local.sqlite")
WOLF = [{"id": 533, "name": "흑마술사", "lmin": 27, "lmax": 28, "elite": False, "count": 6, "count_src": "objectives"}]


class MobXp(unittest.TestCase):
    def test_same_level(self):
        self.assertEqual(XE.mob_xp(28, 28), 185)                 # 28*5+45
        self.assertEqual(XE.mob_xp(10, 10), 95)

    def test_higher_mob_capped_at_plus4(self):
        self.assertEqual(XE.mob_xp(28, 29), 194)                 # +5%
        self.assertEqual(XE.mob_xp(28, 32), XE.mob_xp(28, 40))   # +4 레벨 위로는 같다
        self.assertEqual(XE.mob_xp(28, 32), 222)

    def test_lower_mob_zero_difference(self):
        self.assertEqual(XE.zero_diff(28), 11)
        self.assertEqual(XE.mob_xp(28, 27), 185 * 10 // 11)
        self.assertEqual(XE.gray_level(28), 21)
        self.assertEqual(XE.mob_xp(28, 22), 84)
        self.assertEqual(XE.mob_xp(28, 21), 0)                   # 회색
        self.assertEqual(XE.gray_level(5), 0)
        self.assertGreater(XE.mob_xp(5, 1), 0)
        self.assertEqual(XE.gray_level(50), 39)

    def test_elite_double_and_max_level(self):
        self.assertEqual(XE.mob_xp(28, 28, elite=True), 370)
        self.assertEqual(XE.mob_xp(60, 60), 0)
        self.assertEqual(XE.mob_xp_range(28, 27, 28), (168, 185))
        self.assertEqual(XE.mob_xp_range(28, None, 28), (185, 185))
        self.assertIsNone(XE.mob_xp_range(28, None, None))

    def test_placeholder_levels(self):
        self.assertIsNone(XE.mob_xp_range(28, 9999, 9999))       # 원천 자리값
        self.assertIsNone(XE.mob_xp_range(28, 30, 27))           # 뒤집힌 범위
        self.assertIsNone(XE.mob_xp_range(28, 27, 101))
        r = XE.estimate(28, 1150, [{"id": 9, "name": "아에사", "lmin": 9999, "lmax": 9999, "elite": True, "count": 1}],
                        xp_cur=0, xp_max=41400)
        self.assertTrue(r["kills"][0]["level_unknown"])
        self.assertIn("아에사: 레벨을 몰라 처치 경험치 계산 안 함", r["summary"])
        self.assertNotIn("kills_of_main", r["to_level"])
        self.assertTrue(r["kill_xp_partial"])

    def test_zero_diff_table(self):
        self.assertEqual([XE.zero_diff(x) for x in (7, 9, 11, 15, 19, 29, 39, 44, 49, 54, 59, 60)],
                         [5, 6, 7, 8, 9, 11, 12, 13, 14, 15, 16, 17])
        self.assertEqual(XE.mob_xp(52, 45), (52 * 5 + 45) * (15 - 7) // 15)

    def test_almost_levelup_policy(self):
        r = XE.estimate(28, 1150, None, xp_cur=40240, xp_max=41400)     # 41,390: 반올림하면 100.0% 인데 10 부족
        p = r["progress"]
        self.assertEqual((p["pct_after_quest"], p["almost_levelup"], p["levelup"]), (100.0, True, "no"))
        self.assertIn("레벨업 직전(약 10 부족)", r["summary"])
        self.assertNotIn("99.9%", r["summary"])

    def test_level_table(self):
        self.assertEqual(XE.level_need(28), (41400, "classic_table"))      # 게임 상태 UnitXPMax 와 같은 값 [관찰]
        self.assertEqual(XE.level_need(28, 41000), (41000, "game"))         # 게임 값이 있으면 그 값
        self.assertEqual(XE.level_need(60), (None, None))
        self.assertEqual((XE.LEVEL_XP[45], XE.LEVEL_XP[59], XE.LEVEL_XP[1]), (117500, 209800, 400))
        self.assertEqual(len(XE.LEVEL_XP), 59)


class KillVerb(unittest.TestCase):
    def setUp(self):
        self.srv = LM.LocalServer.__new__(LM.LocalServer)

    def k(self, text, name="가"):
        return self.srv._xpe_is_kill([text], name)

    def test_conjugations(self):
        for t in ("가를 처치해야 합니다.", "가를 물리친 후 돌아가야 합니다.", "가를 물리치고 돌아가야 합니다.",
                  "가를 쓰러트려야 합니다.", "가를 쓰러뜨려야 합니다.", "가를 격퇴해야 합니다.", "가와 전면전을 벌이십시오.",
                  "가의 죽음을 보고하십시오.", "가 6마리를 잡아야 합니다.", "가를 해치운 후 대화하십시오.", "Kill 가."):
            self.assertTrue(self.k(t), t)

    def test_talk_targets(self):
        for t in ("가와 대화하십시오.", "가의 이야기를 들어야 합니다.", "가를 찾아 대화해야 합니다.",
                  "나를 처치하십시오. 가에게 돌아가야 합니다."):
            self.assertFalse(self.k(t), t)

    def test_name_sentence_without_verb_uses_whole_text(self):
        self.assertTrue(self.k("위협의 근원을 파괴해야 합니다. 가라는 이름을 외치는 것을 들었습니다."))
        self.assertFalse(self.k("나를 처치해야 합니다. 가에게 돌아가 보고하십시오."))

    def test_internal_names(self):
        for nm in ("PvP Tower Credit Marker", "[DNT] Kill Credit: Place Explosives"):
            self.assertFalse(self.srv._xpe_is_kill(["깃발을 파괴한 후 돌아가야 합니다."], nm), nm)
        self.assertTrue(self.srv._xpe_is_kill([], "가"))                  # 목표 문장이 없으면 처치 대상으로 둔다


class Estimate(unittest.TestCase):
    def test_known_xp_progress(self):
        r = XE.estimate(28, 1150, WOLF, xp_cur=16560, xp_max=41400, next_step={"id": 221, "xp": 1750})
        self.assertEqual(r["quest_xp"], 1150)
        self.assertEqual(r["quest_pct_of_level"], 2.8)
        self.assertEqual(r["kill_xp"], [1008, 1110])
        self.assertEqual(r["total_xp"], [2158, 2260])
        p = r["progress"]
        self.assertEqual((p["pct_now"], p["pct_after_quest"], p["levelup"]), (40.0, 42.8, "no"))
        self.assertEqual(p["pct_after_all"], [45.2, 45.5])
        self.assertEqual(r["to_level"], {"xp": 24840, "quests_like_this": 22, "kills_of_main": 141})
        for s in ("1,150", "2.8%", "168~185", "1,008~1,110", "40.0%", "42.8%", "45.2~45.5%", "연퀘 다음 단계 보상 1,750",
                  "휴식 경험치는 반영하지 않았다"):
            self.assertIn(s, r["summary"])
        self.assertIn("[미검증", r["basis"])
        self.assertNotIn("player_xp_known", r)

    def test_unknown_current_xp(self):
        r = XE.estimate(28, 1150, WOLF)
        self.assertFalse(r["player_xp_known"])
        self.assertNotIn("progress", r)
        self.assertEqual(r["level_xp_src"], "classic_table")
        self.assertIn("현재 경험치를 몰라", r["summary"])
        self.assertIn("2.8%", r["summary"])                      # 필요 경험치 대비 %는 낸다(표 기준)
        self.assertIn("클래식 표[미검증]", r["basis"])

    def test_levelup_by_quest_overflow(self):
        r = XE.estimate(28, 1150, WOLF, xp_cur=40500, xp_max=41400)
        self.assertTrue(r["progress"]["levelup_by_quest"])
        self.assertEqual(r["progress"]["levelup"], "expected")
        self.assertIn("퀘스트 보상만으로 레벨업 예상(넘치는 경험치 250, 처치 경험치는 더하지 않은 값)", r["summary"])

    def test_levelup_with_kills_and_borderline(self):
        r = XE.estimate(28, 1150, WOLF, xp_cur=39300, xp_max=41400)        # 39300+2158 >= 41400
        self.assertEqual(r["progress"]["levelup"], "expected")
        self.assertIn("처치까지 더하면 레벨업 예상", r["summary"])
        r = XE.estimate(28, 1150, WOLF, xp_cur=39200, xp_max=41400)        # 41358 < 41400 <= 41460
        self.assertEqual(r["progress"]["levelup"], "borderline")
        r = XE.estimate(28, 1150, WOLF, xp_cur=38994, xp_max=41400)        # 관찰된 상태(94%): 직전
        self.assertEqual(r["progress"]["levelup"], "no")
        self.assertEqual(r["progress"]["xp_left_after"], [146, 248])

    def test_next_step_levelup(self):
        r = XE.estimate(28, 1150, WOLF, xp_cur=38994, xp_max=41400, next_step={"id": 221, "xp": 1750})
        self.assertEqual(r["next_step"], {"id": 221, "xp": 1750, "levelup": True})
        self.assertIn("이 퀘스트의 보상과 처치에 다음 단계 보상까지 더하면 레벨업 예상, 넘치는 경험치 약 1,502", r["summary"])
        self.assertEqual(38994 + 1150 + 1008 + 1750 - 41400, 1502)       # 처치 포함(낮은 값). 보상만이면 494
        r = XE.estimate(28, 1150, WOLF, xp_cur=16560, xp_max=41400, next_step={"id": 221, "xp": 1750})
        self.assertEqual(r["next_step"]["pct_after"], 49.4)
        r = XE.estimate(28, 1150, WOLF, xp_cur=40500, xp_max=41400, next_step={"id": 221, "xp": 1750})
        self.assertNotIn("levelup", r["next_step"])                # 이 퀘스트로 이미 레벨업: 다음 단계 계산 없음
        r = XE.estimate(28, 1150, WOLF, next_step={"id": 221, "xp": 1750})
        self.assertEqual(r["next_step"], {"id": 221, "xp": 1750})    # 현재 경험치를 모르면 보상만

    def test_rested_applies_to_kills_only(self):
        r = XE.estimate(28, 1150, WOLF, xp_cur=16560, xp_max=41400, rested=500)
        self.assertEqual(r["rested_bonus"], [500, 500])
        self.assertEqual(r["total_xp"], [2658, 2760])
        self.assertNotIn("휴식 경험치는 반영하지 않았다", r["summary"])
        r = XE.estimate(28, 1150, None, xp_cur=16560, xp_max=41400, rested=5000)
        self.assertNotIn("rested_bonus", r)                      # 처치가 없으면 휴식 보너스 없음

    def test_gray_and_unknown_count(self):
        r = XE.estimate(28, 420, [{"id": 1, "name": "트로그", "lmin": 11, "lmax": 12, "count": 10},
                                  {"id": 2, "name": "정찰병", "lmin": 28, "lmax": 28, "count": None}],
                        xp_cur=0, xp_max=41400)
        self.assertTrue(r["kills"][0]["gray"])
        self.assertIn("트로그: 회색 몹이라 처치 경험치 없음", r["summary"])
        self.assertIn("처치 수나 레벨을 모르는 목표의 경험치는 빠져", r["summary"])   # 처치 수 모르는 목표가 섞인 no 판정
        self.assertIsNone(r["kills"][1]["count"])
        self.assertNotIn("kill_xp", r)                           # 수를 아는 대상의 경험치가 0이면 합계 없음
        self.assertEqual(r["progress"]["levelup"], "no")

    def test_partial_counts(self):
        r = XE.estimate(28, 1000, WOLF + [{"id": 2, "name": "x", "lmin": 28, "lmax": 28, "count": None}],
                        xp_cur=0, xp_max=41400)
        self.assertTrue(r["kill_xp_partial"])

    def test_no_quest_xp_kills_only(self):
        r = XE.estimate(28, None, WOLF, xp_cur=0, xp_max=41400)
        self.assertIn("완료 보상 경험치는 자료에 없음", r["summary"])
        self.assertNotIn("total_xp", r)
        self.assertEqual(r["progress"]["pct_after_all"], [2.4, 2.7])

    def test_zero_need_and_max_level(self):
        r = XE.estimate(28, 1150, WOLF, xp_cur=0, xp_max=0)      # 필요 경험치 0(잘못된 값): 표로 돌아가고 진행률은 없다
        self.assertEqual(r["level_xp_src"], "classic_table")
        self.assertNotIn("progress", r)
        self.assertIsNone(XE.estimate(60, 1150, WOLF, xp_cur=0, xp_max=1))   # 최대 레벨: 붙이지 않는다(응답 불변)

    def test_drop_rate_count_label(self):
        r = XE.estimate(28, 1000, [{"id": 1, "name": "놀", "lmin": 28, "lmax": 28, "count": 20, "count_src": "drop_rate"}])
        self.assertIn("20마리(드롭 확률로 추정한 처치 수) 약 3,700", r["summary"])


def _npc_name(nid: int) -> str:
    import sqlite3
    c = sqlite3.connect(f"file:{REAL}?mode=ro", uri=True)
    try:
        return c.execute("SELECT COALESCE(name_ko, name_en) FROM npcs WHERE id=?", (nid,)).fetchone()[0]
    finally:
        c.close()


def _name_in_objectives(qid: int, nid: int) -> bool:
    import sqlite3
    c = sqlite3.connect(f"file:{REAL}?mode=ro", uri=True)
    try:
        nm = c.execute("SELECT name_ko FROM npcs WHERE id=?", (nid,)).fetchone()
        ob = c.execute("SELECT objectives_ko FROM quests WHERE id=?", (qid,)).fetchone()
    finally:
        c.close()
    return bool(nm and nm[0] and ob and ob[0] and nm[0] in ob[0])


@unittest.skipUnless(REAL.is_file(), "실제 DB(WOWF_REAL_DB 또는 data/db/local.sqlite)가 없다")
class RealDb(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="wowf_xpe_"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def lq(self, qid, **kw):
        kw.setdefault("faction", "Alliance")
        r = LM.LocalServer(REAL, **kw).handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                               "params": {"name": "local_quest", "arguments": {"id": qid}}})["result"]
        t = r["content"][0]["text"]
        self.assertFalse(r["isError"], t)
        self.assertLessEqual(len(t.encode("utf-8")), LM.MAX_TEXT_BYTES)
        return json.loads(t)

    def test_173_with_xp(self):
        d = self.lq(173, level=28, xp_cur=16560, xp_max=41400)
        xe = d["xp_estimate"]
        self.assertEqual(list(d)[-1], "xp_estimate")              # 새 키는 맨 끝
        self.assertEqual(xe["quest_xp"], 1150)                    # wowf.io 가 말한 값과 같다
        k = {x["id"]: x for x in xe["kills"]}[533]
        self.assertEqual(k["count"], 6)                              # 대상이 하나라 이름이 달라도 '6마리'를 쓴다
        self.assertEqual(k["per_kill"], [168, 185])
        self.assertEqual(xe["next_step"], {"id": 221, "xp": 1750, "levelup": False, "pct_after": 49.4})
        self.assertEqual(xe["progress"]["pct_after_all"], [45.2, 45.5])

    def test_173_without_level_unchanged(self):
        d = self.lq(173)
        self.assertNotIn("xp_estimate", d)                        # 레벨을 모르면 응답 불변

    def test_222_two_targets(self):
        xe = self.lq(222, level=28)["xp_estimate"]
        k = {x["id"]: x for x in xe["kills"]}
        self.assertEqual(set(k), {206, 920})
        for nid in (206, 920):                                      # 이름이 목표 문장과 맞을 때만 수를 안다(이름 표기가 바뀌어도 깨지지 않게)
            if _name_in_objectives(222, nid):
                self.assertEqual(k[nid]["count"], 8)
        self.assertFalse(xe["player_xp_known"])

    def test_81730_no_xp_row(self):
        xe = self.lq(81730, level=28)["xp_estimate"]
        self.assertNotIn("quest_xp", xe)
        self.assertIn("완료 보상 경험치는 자료에 없음", xe["summary"])
        self.assertTrue(all(k["count"] is None for k in xe["kills"]))

    def test_item_drop_estimate(self):
        xe = self.lq(11, level=10)["xp_estimate"]                  # 놀의 화려한 완장 8개: 드롭 확률로 처치 수 추정
        k = xe["kills"][0]
        self.assertEqual(k["count_src"], "drop_rate")
        self.assertGreaterEqual(k["count"], 8)

    def test_in_log_progress_remaining(self):
        prof = self.dir / "p.json"
        cats = {"quests": {"v": 1, "t": 1, "n": 1, "received": 1,
                           "data": [{"id": 173, "lv": 28, "done": 0, "zone": "", "title": "숲 속의 늑대인간",
                                     "obj": f"2/6 {_npc_name(533)} 처치"}]}}
        prof.write_text(json.dumps({"pid": "abcd1234", "created": 1, "updated": 1, "notes": [], "wants": [], "cats": cats},
                                   ensure_ascii=False), encoding="utf-8")
        xe = self.lq(173, level=28, profile=prof)["xp_estimate"]
        self.assertEqual((xe["kills"][0]["count"], xe["kills"][0]["count_src"]), (4, "progress"))

    def test_in_log_objective_already_met(self):
        prof = self.dir / "m.json"
        cats = {"quests": {"v": 1, "t": 1, "n": 1, "received": 1,
                           "data": [{"id": 222, "lv": 31, "done": 0, "zone": "", "title": "숲 속의 늑대인간",
                                     "obj": f"8/8 {_npc_name(206)} 처치; 3/8 {_npc_name(920)} 처치"}]}}
        prof.write_text(json.dumps({"pid": "abcd1234", "created": 1, "updated": 1, "notes": [], "wants": [], "cats": cats},
                                   ensure_ascii=False), encoding="utf-8")
        xe = self.lq(222, level=28, profile=prof)["xp_estimate"]
        k = {x["id"]: x for x in xe["kills"]}
        self.assertTrue(k[206]["done"])
        self.assertEqual(k[920]["count"], 5)
        self.assertIn(f"{_npc_name(206)}: 처치 목표는 이미 채움", xe["summary"])
        self.assertNotIn(f"{_npc_name(206)} 1마리", xe["summary"])

    def test_done_quest_has_no_estimate(self):
        prof = self.dir / "d.json"
        cats = {"quests_done": {"v": 1, "t": 1, "n": 1, "received": 1, "data": [173]}}
        prof.write_text(json.dumps({"pid": "abcd1234", "created": 1, "updated": 1, "notes": [], "wants": [], "cats": cats}),
                        encoding="utf-8")
        self.assertNotIn("xp_estimate", self.lq(173, level=28, profile=prof))

    def test_talk_targets_are_not_kills(self):
        # 이야기 듣기(92708)·대화(93739) 대상은 처치 대상이 아니다. 문장에 처치 동사가 없으면 뺀다
        for qid in (92708, 93739):
            d = self.lq(qid, level=28, xp_cur=0, xp_max=41400)
            xe = d.get("xp_estimate") or {}
            self.assertFalse(xe.get("kills"), (qid, xe.get("summary")))
            self.assertNotIn("마리", xe.get("summary", ""))
            self.assertNotIn("kills_of_main", xe.get("to_level") or {})

    def test_kill_quests_kept(self):
        # 활용형(물리친), 어휘(전면전, 죽음을), 이름이 없는 문장의 처치 동사(4701)로 처치 대상이 남는다
        want = {6136: 11896, 7631: 14502, 4701: 10220, 6187: 11878, 6641: 12940, 95682: 275045}
        for qid, nid in want.items():
            xe = self.lq(qid, level=55).get("xp_estimate") or {}
            self.assertIn(nid, {k["id"] for k in xe.get("kills") or []}, (qid, xe.get("summary")))
        ids = {k["id"] for k in self.lq(95682, level=55)["xp_estimate"]["kills"]}
        self.assertTrue({275045, 275044} <= ids)

    def test_internal_credit_npcs_excluded(self):
        for qid in (7102, 92753):
            xe = self.lq(qid, level=55).get("xp_estimate") or {}
            self.assertFalse(xe.get("kills"), (qid, xe.get("summary")))
            self.assertNotIn("Credit", xe.get("summary", ""))

    def test_placeholder_level_npc(self):
        for qid in (81837, 92709):
            xe = self.lq(qid, level=28, xp_cur=0, xp_max=41400).get("xp_estimate") or {}
            self.assertNotIn("444", xe.get("summary", ""))
            for k in xe.get("kills") or []:
                self.assertTrue(k.get("level_unknown"), (qid, k))

    def test_boss_rank_is_elite(self):
        xe = self.lq(8995, level=58)["xp_estimate"]                # 군주 발타라크(rank 3, 63레벨)
        k = {x["id"]: x for x in xe["kills"]}[16042]
        self.assertTrue(k["elite"])
        self.assertEqual(k["per_kill"], [804, 804])                # 일반이면 402

    def test_reward_decay_at_other_level(self):
        import wask.zone_xp as ZX
        xe = self.lq(173, level=35)["xp_estimate"]                  # 퀘스트 28레벨을 35레벨이 받으면 60%
        self.assertEqual(xe["quest_xp"], ZX.scaled_xp(1150, 28, 35))
        self.assertEqual(xe["quest_xp"], 700)

    def test_estimate_failure_keeps_response(self):
        import wask.xp_estimate as X
        orig = X.estimate
        X.estimate = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("주입"))
        try:
            d = self.lq(173, level=28)
        finally:
            X.estimate = orig
        self.assertNotIn("xp_estimate", d)
        self.assertEqual(d["id"], 173)

    def test_max_level_unchanged(self):
        self.assertEqual(self.lq(173, level=60), self.lq(173))       # 60레벨이면 꼬리 없음(응답 불변)

    def test_prefetch_passes_xp_and_trims(self):
        cfg = {"command": "py", "args": ["local_mcp.py", "--db", str(REAL), "--faction", "Alliance", "--level", "28",
                                         "--xp-cur", "16560", "--xp-max", "41400"]}
        pf = PF.Prefetcher.from_configs(cfg)
        self.assertEqual((pf.xp_cur, pf.xp_max), (16560, 41400))
        c = pf._exec(PF.Call("mcp__wowlocal__local_quest", {"id": 173}, "숲 속의 늑대인간"))
        self.assertTrue(c.ok)
        xe = json.loads(c.body)["xp_estimate"]
        self.assertEqual(set(xe), {"summary", "basis", "use"})
        self.assertIn("45.2~45.5%", xe["summary"])


if __name__ == "__main__":
    unittest.main()
