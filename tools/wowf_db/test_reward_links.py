"""수동 퀘스트 보상 연결(reward_links.py) 시험. 작은 합성 DB 만 쓴다.

    python -X utf8 -m unittest discover -s tools/wowf_db -p "test_reward_links.py"
"""
import json
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import overrides as OV  # noqa: E402
import reward_links as RL  # noqa: E402


class TestRewardLinks(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="wowf_rl_"))
        self.db = self.d / "t.sqlite"
        c = sqlite3.connect(str(self.db))
        c.execute("CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT)")
        c.execute("INSERT INTO meta VALUES('generated_at','t0')")
        c.execute("CREATE TABLE quests(id INTEGER PRIMARY KEY, reward_items TEXT)")
        c.execute("CREATE TABLE items(id INTEGER PRIMARY KEY, quest_rewards TEXT)")
        c.executemany("INSERT INTO quests VALUES(?,?)", [(93269, "[]"), (1, "[5]")])
        c.executemany("INSERT INTO items VALUES(?,?)", [(260307, "[]"), (260308, None), (5, "[1]")])
        c.commit()
        c.close()
        self.links = self.d / "l.json"
        self.links.write_text(json.dumps({"links": [{"quest_id": 93269, "item_ids": [260307, 260308, 999],
                                                     "decided_by": "user", "reason": "x", "note": "n"}]}), encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def _q(self, sql):
        c = sqlite3.connect(str(self.db))
        try:
            return c.execute(sql).fetchall()
        finally:
            c.close()

    def test_union_and_audit(self):
        r = RL.apply(self.db, self.links, log=lambda *_: None)
        self.assertEqual(r["linked"], 1)
        self.assertEqual(r["items_updated"], 2)
        self.assertEqual(r["missing"], ["item 999"])
        self.assertEqual(self._q("SELECT reward_items FROM quests WHERE id=93269"), [("[260307, 260308]",)])
        self.assertEqual(self._q("SELECT quest_rewards FROM items WHERE id=260308"), [("[93269]",)])
        self.assertEqual(self._q("SELECT reward_items FROM quests WHERE id=1"), [("[5]",)])   # 다른 퀘스트 불변
        self.assertEqual(self._q("SELECT quest_rewards FROM items WHERE id=5"), [("[1]",)])
        aud = self._q("SELECT table_name, row_id, field, source_value, final_value FROM value_overrides ORDER BY 1, 2")
        self.assertEqual(len(aud), 3)
        self.assertEqual(aud[-1][:4], ("quests", 93269, "reward_items", "[]"))
        self.assertTrue(all(p == RL.POLICY_ID for (p,) in self._q("SELECT policy_id FROM value_overrides")))

    def test_idempotent(self):
        RL.apply(self.db, self.links, log=lambda *_: None)
        snap = (self._q("SELECT * FROM quests"), self._q("SELECT * FROM items"), self._q("SELECT * FROM value_overrides"))
        RL.apply(self.db, self.links, log=lambda *_: None)
        self.assertEqual(snap, (self._q("SELECT * FROM quests"), self._q("SELECT * FROM items"),
                                self._q("SELECT * FROM value_overrides")))

    def test_repo_links_file_is_valid_and_policy_known(self):
        links = RL.read_links()
        self.assertIn(93269, [lk["quest_id"] for lk in links])
        self.assertEqual({lk["quest_id"] for lk in links}, {93269})        # 다른 퀘스트는 건드리지 않는다
        self.assertEqual(sorted(links[0]["item_ids"]), [260307, 260308])
        self.assertIn(RL.POLICY_ID, {r["id"] for r in OV.load_policy()["rules"]})
        self.assertIn("평판", links[0]["note"])                               # 상충 노트 유지

    def test_rejects_non_user_decision(self):
        self.links.write_text(json.dumps({"links": [{"quest_id": 1, "item_ids": [5], "decided_by": "x", "reason": "r"}]}),
                              encoding="utf-8")
        with self.assertRaises(ValueError):
            RL.read_links(self.links)


if __name__ == "__main__":
    unittest.main()
