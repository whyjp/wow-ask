"""wowlocal 선행 퀘스트 평가(gate). 지금 받을 수 있는 퀘스트인지 플레이어 진행으로 판정한다. 합성 DB와 프로필만 쓴다."""
import json
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wask.local_mcp as LM  # noqa: E402
import wask.profiles as pf  # noqa: E402

PID = "3fa9c2d1"
# 실제 사례: 타릴준(19)과 어둠의 마법(115)은 preQuestGroup [20, 98387] 이라 둘 다 끝내야 받는다. 98387 은 진행 중, 20 은 완료.
QUESTS = [
    (19, "타릴준", "Tharil'zun", "[20, 98387]", "[]"),
    (115, "어둠의 마법", "Shadow Magic", "[20, 98387]", "[]"),
    (20, "시작 퀘스트", "First", "[]", "[]"),
    (98387, "검은바위 봉쇄선", "Blackrock Blockade", "[]", "[]"),
    (50, "택일 퀘스트", "Either", "[]", "[60, 61]"),
    (60, "선행 갑", "Pre A", "[]", "[]"),
    (61, "선행 을", "Pre B", "[]", "[]"),
    (70, "혼합 퀘스트", "Mixed", "[20]", "[60, 61]"),
    (80, "한글 없는 퀘스트", None, "[99]", "[]"),
    (99, None, "Untitled Pre", "[]", "[]"),
]


def make_db(path: Path) -> None:
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT)")
    con.execute("CREATE TABLE quests(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, pre_quest_group TEXT, pre_quest_single TEXT)")
    con.executemany("INSERT INTO quests VALUES(?,?,?,?,?)", QUESTS)
    con.commit()
    con.close()


class GateTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="wowf_gate_"))
        make_db(cls.dir / "local.sqlite")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def setUp(self):
        self.store = pf.ProfileStore(Path(tempfile.mkdtemp(prefix="wowf_gate_p_", dir=self.dir)))   # 시험마다 새 프로필
        self.profile = self.store.path(PID)
        self.ver = 0

    def srv(self, with_profile=True):
        return LM.LocalServer(self.dir / "local.sqlite", profile=self.profile if with_profile else None)

    def send(self, cat, recs, v=None):
        self.ver += 1                                     # 같은 카테고리를 다시 보낼 때마다 버전을 올린다
        self.store.apply_part(PID, cat, self.ver, 1_796_200_000 + self.ver, 1, 1, "~".join(recs))

    def gate(self, qid, srv=None):
        srv = srv or self.srv()
        row = srv.db.q("SELECT pre_quest_group, pre_quest_single FROM quests WHERE id=?", (qid,))[0]
        return srv._gate(qid, row[0], row[1], srv._player_progress())

    def test_group_prerequisite_blocked_by_the_quest_in_progress(self):
        self.send("quests_done", ["20"])
        self.send("quests", ["98387,21,0,붉은마루,검은바위 봉쇄선,o"])
        for qid in (19, 115):
            g = self.gate(qid)
            self.assertIs(g["available"], False, qid)
            self.assertEqual(g["reason"], "prereq")
            self.assertEqual([(b["id"], b["state"]) for b in g["blocked_by"]], [(98387, "in_log")])
            self.assertEqual(g["blocked_by"][0]["display_name"], "검은바위 봉쇄선")
            states = {x["id"]: x["state"] for x in g["requires_all"]}
            self.assertEqual(states, {20: "done", 98387: "in_log"})

    def test_becomes_available_after_the_prerequisite_is_done(self):
        self.send("quests_done", ["20", "98387"])
        self.send("quests", [])
        g = self.gate(19)
        self.assertIs(g["available"], True)
        self.assertNotIn("blocked_by", g)

    def test_ready_to_turn_in_is_not_done(self):
        self.send("quests_done", ["20"])
        self.send("quests", ["98387,21,1,붉은마루,검은바위 봉쇄선,o"])             # 완료 가능(보고만 남음)
        g = self.gate(19)
        self.assertIs(g["available"], False)
        self.assertEqual(g["blocked_by"][0]["state"], "in_log_complete")

    def test_single_prerequisite_needs_only_one(self):
        self.send("quests_done", ["61"])
        self.send("quests", [])
        self.assertIs(self.gate(50)["available"], True)
        self.send("quests_done", ["5"])
        g = self.gate(50)
        self.assertIs(g["available"], False)
        self.assertEqual({b["id"] for b in g["blocked_by"]}, {60, 61})
        self.assertEqual(g["blocked_mode"], "any")

    def test_group_and_single_both_required(self):
        self.send("quests_done", ["20"])
        g = self.gate(70)                                                         # group(20) 충족, single(60|61) 미충족
        self.assertIs(g["available"], False)
        self.assertEqual({b["id"] for b in g["blocked_by"]}, {60, 61})
        self.assertEqual(g["blocked_mode"], "all_and_any")
        self.send("quests_done", ["20", "60"])
        self.assertIs(self.gate(70)["available"], True)

    def test_already_done_or_in_log_is_not_available(self):
        self.send("quests_done", ["20", "60"])
        self.send("quests", ["98387,21,0,붉은마루,검은바위 봉쇄선,o"])
        g = self.gate(20)
        self.assertEqual((g["available"], g["reason"], g["state"]), (False, "done", "done"))
        g = self.gate(98387)
        self.assertEqual((g["available"], g["reason"], g["state"]), (False, "in_log", "in_log"))

    def test_no_prerequisites_is_available_when_progress_known(self):
        self.send("quests_done", ["20"])
        self.assertIs(self.gate(60)["available"], True)

    def test_without_progress_profile_the_answer_is_unknown_not_true(self):
        g = self.gate(19, self.srv(with_profile=False))
        self.assertIsNone(g["available"])
        self.assertEqual(g["state"], "unknown")
        self.assertIsNone(self.gate(60, self.srv(with_profile=False))["available"])

    def test_missing_done_list_is_unknown(self):
        other = pf.ProfileStore(Path(tempfile.mkdtemp(prefix="wowf_gate_o_", dir=self.dir)))
        other.apply_part(PID, "quests", 1, 1_796_200_000, 1, 1, "98387,21,0,붉은마루,봉쇄선,o")
        srv = LM.LocalServer(self.dir / "local.sqlite", profile=other.path(PID))
        g = self.gate(19, srv)
        self.assertIsNone(g["available"])
        self.assertIn("완료 목록", g["note"])

    def test_english_only_names_get_the_missing_marker(self):
        self.send("quests_done", [])
        g = self.gate(80)
        self.assertEqual(g["blocked_by"][0]["display_name"], "Untitled Pre" + LM.MISSING_KO)

    def test_ids_parser(self):
        self.assertEqual(LM.LocalServer._ids("[1, 2]"), [1, 2])
        self.assertEqual(LM.LocalServer._ids([1, True, "3", None, 4]), [1, 4])
        self.assertEqual(LM.LocalServer._ids("{bad"), [])
        self.assertEqual(LM.LocalServer._ids(None), [])

    def test_tool_description_and_runner_prompt_mention_gate(self):
        import wask.claude_runner as cr
        d = [t for t in LM.TOOLS if t["name"] == "local_zone_quests"][0]["description"]
        self.assertIn("available", d)
        self.assertIn("선행", cr.LOCAL_PROMPT)
        self.assertIn("available", cr.LOCAL_PROMPT)


if __name__ == "__main__":
    unittest.main()
