"""용어 '연퀘' 통일 시험(2026-12-05 사용자 결정): 이어지는 퀘스트 묶음은 모델이 읽는 도구 결과와 요청별 안내 꼬리에서 '연퀘'로 부른다.

'연작', '체인퀘스트', '체인 퀘스트'(와 낱말 '체인')는 모델 가시 문자열(도구 결과, 하네스·안내 꼬리)에 없어야 한다.
TOOLS 정의(설명·스키마)와 시스템 프롬프트 상수는 접두 캐시 때문에 대상이 아니다(해시는 test_sells_list 가 지킨다). 코드 식별자(chain_start 등)는 그대로다.
합성 DB 로 구조를, 실제 DB(WOWF_REAL_DB 또는 data/db/local.sqlite, 읽기 전용)가 있으면 그늘숲을 확인한다. 네트워크·모델 없음."""
import json
import os
import re
import shutil
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "wowf_db"))

import categories as C  # noqa: E402
import local_mcp as LM  # noqa: E402
import test_zone_quests as TZ  # noqa: E402

BANNED = re.compile(r"연작|체인 ?퀘스트|체인")
REAL = Path(os.environ.get("WOWF_REAL_DB") or HERE.parents[1] / "data" / "db" / "local.sqlite")


def call(srv, name, args):
    r = srv.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}})["result"]
    return r["content"][0]["text"]


class Notices(unittest.TestCase):
    def test_zone_notice_defines_the_term_within_budget(self):
        self.assertIn("'연퀘'", C.ZONE_QUEST_NOTICE)
        self.assertLessEqual(len(C.ZONE_QUEST_NOTICE), 220)

    def test_no_banned_word_in_quest_notices_and_harness(self):
        for name in ("ZONE_QUEST_NOTICE", "SERIES_NOTICE", "IN_LOG_NOTICE", "QUEST_HARNESS"):
            self.assertIsNone(BANNED.search(getattr(C, name)), name)
        self.assertLessEqual(len(C.QUEST_HARNESS), 1000)
        self.assertIn("연퀘", C.QUEST_HARNESS)

    def test_zone_question_tail_carries_the_term(self):
        h = C.harness_for({"text": "지금 위치에서 할 퀘스트 알려줘"})
        self.assertIn("'연퀘'라고 부른다", h)
        self.assertIsNone(BANNED.search(h))


class SyntheticTools(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        TZ.TestZoneQuests.setUpClass.__func__(cls)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def test_zone_quests_text_has_no_banned_word_and_names_the_term(self):
        srv = LM.LocalServer(self.db, "Alliance")
        for limit in (5, 30):
            txt = call(srv, "local_zone_quests", {"zone": "시험 땅", "limit": limit})
            self.assertLessEqual(len(txt.encode("utf-8")), LM.MAX_TEXT_BYTES)
            self.assertIsNone(BANNED.search(txt), BANNED.search(txt))
            d = json.loads(txt)
            self.assertIn("연퀘 시작점(chain_start", d["ranking"])
            self.assertIn("긴 연퀘(chain_length)", d["ranking"])

    def test_region_fallback_and_series_texts(self):
        srv = LM.LocalServer(self.db, "Alliance")
        for name, args in (("local_chain", {"name": "시험 땅"}), ("local_chain", {"name": "없는 연퀘 이름 ZZ"}),
                           ("local_quest_series", {"id": 95001}), ("local_quest", {"id": 95001})):
            txt = call(srv, name, args)
            self.assertIsNone(BANNED.search(txt), (name, BANNED.search(txt)))

    def test_ranking_note_does_not_grow_past_the_response_budget(self):
        srv = LM.LocalServer(self.db, "Alliance")
        for limit in (8, 15, 30):
            self.assertLessEqual(len(call(srv, "local_zone_quests", {"zone": "시험 땅", "limit": limit}).encode("utf-8")), LM.MAX_TEXT_BYTES)


@unittest.skipUnless(REAL.is_file(), "로컬 DB(data/db/local.sqlite 또는 WOWF_REAL_DB)가 없으면 건너뜀")
class RealDb(unittest.TestCase):
    def test_duskwood_response_has_no_banned_word(self):
        srv = LM.LocalServer(REAL, faction="Alliance", profile=None)
        for limit in (8, 15, 30):
            txt = call(srv, "local_zone_quests", {"zone": "그늘숲", "level": 28, "limit": limit})
            self.assertLessEqual(len(txt.encode("utf-8")), LM.MAX_TEXT_BYTES, limit)
            self.assertIsNone(BANNED.search(txt), (limit, BANNED.search(txt)))
            self.assertIn("연퀘 시작점", json.loads(txt)["ranking"])

    def test_series_and_chain_texts(self):
        srv = LM.LocalServer(REAL, faction="Alliance", profile=None)
        # 위키 큐레이션 단계 본문(local_chain name=아늑한 침낭 의 chain_steps 문장)은 wiki/guides 글에서 온 자료라 대상이 아니다
        for name, args in (("local_quest_series", {"id": 165}), ("local_quest", {"id": 165}), ("local_chain", {"name": "그늘숲"}),
                           ("local_chain", {})):
            txt = call(srv, name, args)
            self.assertIsNone(BANNED.search(txt), (name, BANNED.search(txt)))

    def test_zone_xp_progress_note_uses_the_term(self):
        srv = LM.LocalServer(REAL, faction="Alliance", profile=None)
        d = json.loads(call(srv, "local_zone_xp", {"zone": "그늘숲", "level": 28}))
        self.assertIn("연퀘는 못 셌다", d["progress_note"])
        self.assertIsNone(BANNED.search(d["progress_note"]))


if __name__ == "__main__":
    unittest.main()
