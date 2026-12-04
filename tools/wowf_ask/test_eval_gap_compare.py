import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "bench"))
sys.path.insert(0, str(HERE))
import eval_gap_compare as G  # noqa: E402

SET = HERE / "bench" / "eval_capability.json"
WEB_IDS = ["CQ-013", "CQ-028", "CQ-030", "CQ-040", "CQ-047", "CQ-048", "CQ-075", "CQ-095", "CQ-096", "CQ-103", "CQ-108", "CQ-117", "CQ-134"]


class TestRecount(unittest.TestCase):
    def test_recount_uses_labels_only(self):
        rows = [{"id": "a", "remote_total": 2}, {"id": "b", "remote_total": 1}, {"id": "c", "remote_total": 0}, {"id": "d", "remote_total": 3}]
        r = G.recount(rows, {"a": "data", "b": "web", "c": "data", "d": "none"})
        self.assertEqual((r["n"], r["remote"], r["avoidable"], r["avoidable_q"]), (4, 3, 2, ["a", "d"]))

    def test_set_v3_relabels_web_questions_and_keeps_history(self):
        doc = json.loads(SET.read_text(encoding="utf-8"))
        self.assertGreaterEqual(doc["version"], 3)   # v4 이후도 v3 의 재분류를 유지
        by = {q["id"]: q for q in doc["questions"]}
        for i in WEB_IDS:
            self.assertEqual((by[i]["expected_gap"], by[i]["gap_prev"]), ("web", "data"), i)
        self.assertEqual(sum(1 for q in doc["questions"] if q["expected_gap"] == "web"), 26)
        self.assertTrue(all("gap_prev" in q for q in doc["questions"] if q["expected_gap"] == "web"))
        for i in ("CQ-055", "CQ-060", "CQ-115"):     # 보고서가 원격 유지가 합리라고 한 문항은 그대로
            self.assertEqual(by[i]["expected_gap"], "data")

    def test_web_gap_is_not_avoidable(self):
        import eval_speed as SP
        pm = SP.process_metrics({"calls": ["WebSearch"]}, {"expected_gap": "web"}, True)
        self.assertFalse(pm["avoidable_remote"])
