"""진행 중 퀘스트의 목표별 진행(남은 목표) 전달 시험. 합성 DB와 합성 프로필만 쓴다(실제 계정, 캐릭터 정보 없음). 네트워크, LLM 없음.

증상: 이미 진행 중이고 목표 4개 중 3개를 끝낸 퀘스트를 '마무리하려면 어디로 가?'라고 물었는데 시작 방법을 안내했다.
프로필 quests 의 obj('1/1 …; 0/1 …')가 모델 입력에 전달되지 않았기 때문이다. local_quest 가 진행 중이면 progress 를 싣고,
질문이 진행 중 퀘스트를 가리킬 때만 하네스 꼬리 문장(IN_LOG_NOTICE)을 붙인다.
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
sys.path.insert(0, str(HERE.parent / "wowf_db"))

import wask.categories as C  # noqa: E402
import wask.local_mcp as LM  # noqa: E402
import wask.prefetch as PF  # noqa: E402
import test_quest_series as TS  # noqa: E402

# 합성 퀘스트: 4001 "혼자"(시작 가 NPC, 완료 가 NPC). 목표 4개 중 3개 완료 상태를 만든다.
OBJ_3_OF_4 = "1/1 가 NPC에게 지시서 받기; 1/1 나 NPC와 대화; 1/1 다 NPC와 대화; 0/1 라 NPC와 대화"
OBJ_ALL = "1/1 가 NPC에게 지시서 받기; 1/1 나 NPC와 대화; 1/1 다 NPC와 대화; 1/1 라 NPC와 대화"


def write_profile(path: Path, log: list, done=()) -> Path:
    """log: [(id, 완료 여부(0/1), obj)]"""
    cats = {"quests": {"v": 1, "t": 1, "n": len(log), "received": 1,
                       "data": [{"id": i, "lv": 10, "done": d, "zone": "", "title": f"퀘스트 {i}", "obj": o} for i, d, o in log]},
            "quests_done": {"v": 1, "t": 1, "n": len(done), "received": 1, "data": list(done)}}
    path.write_text(json.dumps({"pid": "abcd1234", "created": 1, "updated": 1, "notes": [], "wants": [], "cats": cats},
                               ensure_ascii=False), encoding="utf-8")
    return path


class ProgressTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="wowf_qprog_"))
        cls.db = cls.dir / "s.sqlite"
        TS.build_db(cls.db)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def lq(self, qid, profile=None):
        err, d = TS.call(self.db, "local_quest", {"id": qid}, faction="Alliance", profile=profile)
        self.assertFalse(err, d)
        return d

    def raw(self, qid, profile=None):
        return json.dumps(self.lq(qid, profile), ensure_ascii=False, sort_keys=False)

    # (a) 질문이 가리키는 퀘스트가 진행 중이면 남은 목표가 입력에 들어간다
    def test_in_log_quest_reports_remaining_objectives(self):
        p = write_profile(self.dir / "a.json", [(4001, 0, OBJ_3_OF_4)])
        d = self.lq(4001, p)
        pr = d["progress"]
        self.assertEqual(d["gate"]["state"], "in_log")
        self.assertEqual((pr["objectives_done"], pr["objectives_total"]), (3, 4))
        self.assertEqual(pr["remaining"], ["0/1 라 NPC와 대화"])
        self.assertEqual(len(pr["finished"]), 3)
        self.assertNotIn("라 NPC", " ".join(pr["finished"]))              # 끝낸 목록에 남은 목표가 섞이지 않는다
        self.assertIn("남은 목표를 묻는 질문에서는 시작", pr["use"])             # 무조건 금지가 아니라 조건부
        self.assertIn("starters", pr["use"])
        keys = list(d)
        self.assertEqual(keys[keys.index("gate") + 1], "progress")         # 응답이 잘려도 남도록 gate 바로 뒤
        self.assertLessEqual(len(json.dumps(pr, ensure_ascii=False).encode("utf-8")), 900)

    # (b) 가리키지 않는 퀘스트의 응답은 늘지 않는다(바이트 동일)
    def test_other_quest_response_is_unchanged(self):
        with_obj = write_profile(self.dir / "b1.json", [(4001, 0, OBJ_3_OF_4)])
        no_obj = write_profile(self.dir / "b2.json", [(4001, 0, "")])
        self.assertNotIn("progress", self.lq(1001, with_obj))              # 로그에 없는 다른 퀘스트
        self.assertEqual(self.raw(1001, with_obj), self.raw(1001, no_obj))
        self.assertEqual(self.raw(1001, with_obj).encode("utf-8"), self.raw(1001, no_obj).encode("utf-8"))
        done = write_profile(self.dir / "b3.json", [], done=[4001])        # 완료한 퀘스트도 progress 없음
        self.assertNotIn("progress", self.lq(4001, done))

    # (c) 진행 정보가 없는 프로필, 프로필 없음: 변화 없음
    def test_no_progress_info_is_unchanged(self):
        no_obj = write_profile(self.dir / "c1.json", [(4001, 0, "")])
        d = self.lq(4001, no_obj)
        self.assertEqual(d["gate"]["state"], "in_log")
        self.assertNotIn("progress", d)
        self.assertNotIn("progress", self.lq(4001))                         # 프로필 없음
        base = {k: v for k, v in self.lq(4001, write_profile(self.dir / "c2.json", [(4001, 0, OBJ_3_OF_4)])).items() if k != "progress"}
        self.assertEqual(base, d)                                           # progress 만 다르다

    # (d) 모든 목표 완료(제출 대기)
    def test_all_objectives_done_points_to_turn_in(self):
        p = write_profile(self.dir / "d1.json", [(4001, 1, OBJ_ALL)])
        d = self.lq(4001, p)
        pr = d["progress"]
        self.assertEqual(d["gate"]["state"], "in_log_complete")
        self.assertEqual(pr["remaining"], [])
        self.assertEqual((pr["objectives_done"], pr["objectives_total"]), (4, 4))
        self.assertIn("enders", pr["use"])
        # 퀘스트 완료 표시가 없어도 목표가 모두 차 있으면 제출만 남았다고 안내한다
        p2 = write_profile(self.dir / "d2.json", [(4001, 0, OBJ_ALL)])
        pr2 = self.lq(4001, p2)["progress"]
        self.assertEqual(pr2["remaining"], [])
        self.assertIn("enders", pr2["use"])

    def test_cut_objective_string_is_flagged_and_last_piece_dropped(self):
        long = "1/1 " + "가" * 40 + "; 1/1 " + "나" * 40 + "; 0/1 " + "다" * 30      # 120자: 끝이 잘렸을 수 있다
        self.assertGreaterEqual(len(long), 120)
        pr = self.lq(4001, write_profile(self.dir / "e.json", [(4001, 0, long[:120])]))["progress"]
        self.assertTrue(pr["objectives_cut"])
        self.assertNotIn("objectives_total", pr)                            # 잘렸으면 합계를 모른다: 2/2 처럼 완결돼 보이지 않게 개수를 뺀다
        self.assertNotIn("objectives_done", pr)
        self.assertEqual(pr["remaining"], [])
        self.assertIn("더 있을 수", pr["use"])
        self.assertIn("개수는 쓰지 않고", pr["use"])
        self.assertNotIn("제출만", pr["use"])                                # 다 끝낸 것으로 쓰지 않는다
        self.assertIn("starters", pr["use"])                                # 시작 NPC를 직접 물으면 답할 수 있다
        both = self.lq(4001, write_profile(self.dir / "e2.json", [(4001, 1, long[:120])]))["progress"]
        self.assertNotIn("objectives_total", both)                          # 제출 대기여도 잘린 합계는 내지 않는다
        self.assertIn("enders", both["use"])

    def test_objectives_without_counts_are_unclear_not_remaining(self):
        pr = self.lq(4001, write_profile(self.dir / "f.json", [(4001, 0, "1/1 가 NPC와 대화; 스톰윈드 방문")]))["progress"]
        self.assertEqual(pr["unclear"], ["스톰윈드 방문"])
        self.assertEqual(pr["remaining"], [])
        self.assertIn("일부 모른다", pr["use"])                              # 아는 목표만 말하고 모르는 것은 모른다고 한다
        self.assertIn("모른다고 한다", pr["use"])
        self.assertNotIn("제출만", pr["use"])                                # 모두 끝낸 것으로 쓰지 않는다
        self.assertEqual((pr["objectives_done"], pr["objectives_total"]), (1, 2))
        self.assertIn("starters", pr["use"])                                # 시작 NPC를 직접 물으면 답할 수 있다

    def test_caps(self):
        many = "; ".join(f"0/1 {'가' * 30} {i}" for i in range(30))[:119]
        pr = self.lq(4001, write_profile(self.dir / "g.json", [(4001, 0, many)]))["progress"]
        self.assertLessEqual(len(pr["remaining"]), LM.LocalServer.PROGRESS_ITEMS)
        self.assertTrue(all(len(x) <= 60 for x in pr["remaining"]))

    # 사전 조회 블록(모델이 실제로 받는 입력)에 남은 목표가 들어간다
    def test_prefetch_block_carries_remaining_objective(self):
        p = write_profile(self.dir / "h.json", [(4001, 0, OBJ_3_OF_4)])
        pf = PF.Prefetcher(self.db, faction="Alliance", profile=p)
        res = PF.PrefetchResult(calls=[pf._exec(PF.Call("mcp__wowlocal__local_quest", {"id": 4001}, "혼자"))])
        block = res.prompt_block()
        self.assertIn("0/1 라 NPC와 대화", block)
        self.assertIn("remaining", block)
        none = PF.PrefetchResult(calls=[pf._exec(PF.Call("mcp__wowlocal__local_quest", {"id": 1001}, "선형 하나"))])
        self.assertNotIn("progress", none.prompt_block())

    # ---- 하네스 꼬리 문장
    def test_notice_only_when_question_names_a_quest_in_the_log(self):
        meta = {"quests": [{"id": 4001, "title": "혼자 가는 퀘스트", "lv": 10}, {"title": "다른 퀘스트"}]}
        q = {"text": "현재 혼자 가는 퀘스트를 마무리 하려면 어딜가야해? 가는방법은?", "meta": meta}
        h = C.harness_for(q)
        self.assertEqual(h.count(C.IN_LOG_NOTICE), 1)
        self.assertTrue(h.startswith(C.harness_for({"text": q["text"]})))   # 기본 하네스는 그대로, 꼬리만 붙는다
        self.assertEqual(h, C.harness_for({"text": q["text"]}) + C.IN_LOG_NOTICE)
        spaced = {"text": "현재 혼자가는퀘스트 마무리 하려면 어딜가야해?", "meta": meta}        # 공백 차이는 무시
        self.assertIn(C.IN_LOG_NOTICE, C.harness_for(spaced))
        self.assertLessEqual(len(C.IN_LOG_NOTICE), 400)

    def test_notice_absent_without_match(self):
        meta = {"quests": [{"id": 4001, "title": "혼자 가는 퀘스트"}]}
        for q in ({"text": "스톰윈드 대장장이 퀘스트는 어디서 받아?", "meta": meta},      # 로그에 없는 퀘스트
                  {"text": "혼자 가는 퀘스트 어디야?"},                                  # 메타 없음
                  {"text": "혼자 가는 퀘스트 어디야?", "meta": {}},
                  {"text": "혼자 가는 퀘스트 어디야?", "meta": {"quests": []}},
                  {"text": "마나 물약 얼마야", "meta": {"quests": [{"title": "마나"}]}}):  # 퀘스트 범주가 아니면 안 붙는다
            self.assertNotIn(C.IN_LOG_NOTICE, C.harness_for(q), q)

    def test_notice_reaches_deep_tier_query_from_game_payload(self):
        """게임 Q 페이로드 -> service.query_input -> validate_query -> harness_for 로 이어져도 meta.quests 가 남아 꼬리 문장이 붙는다."""
        import wask.claude_runner as cr
        import wask.service as S
        p = {"intent": "ask", "race": "Human", "faction": "Alliance", "class": "MAGE", "level": 28, "locale": "koKR",
             "text": "현재 혼자 가는 퀘스트를 마무리 하려면 어딜가야해? 가는방법은?",
             "quests": "174,25,0,별 관측~4001,13,0,혼자 가는 퀘스트"}
        q = cr.validate_query(S.query_input(p))
        self.assertEqual(C.harness_for(q), C.harness_for({"text": p["text"]}) + C.IN_LOG_NOTICE)

    @unittest.skipUnless(Path(os.environ.get("WOWF_REAL_DB") or HERE.parents[1] / "data" / "db" / "local.sqlite").is_file(),
                         "실제 DB(WOWF_REAL_DB 또는 data/db/local.sqlite)가 없다")
    def test_real_db_quest_93963_shape(self):
        real = Path(os.environ.get("WOWF_REAL_DB") or HERE.parents[1] / "data" / "db" / "local.sqlite")
        p = write_profile(self.dir / "r.json", [(93963, 0, OBJ_3_OF_4)])
        err, d = TS.call(real, "local_quest", {"id": 93963}, faction="Alliance", profile=p)
        self.assertFalse(err, d)
        self.assertEqual(d["gate"]["state"], "in_log")
        self.assertEqual(d["progress"]["remaining"], ["0/1 라 NPC와 대화"])
        self.assertTrue(d["enders"])                                          # 완료 NPC 정보는 그대로 있다


if __name__ == "__main__":
    unittest.main()
