"""힐클라임 아티팩트 내보내기(bench/eval_artifact_export.py) 시험. 합성 입력만 쓴다."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "bench"))

import eval_artifact_export as X  # noqa: E402
import eval_common as C  # noqa: E402

SECRET = "비밀문자열XYZ"


def make_set(path: Path) -> None:
    path.write_text(json.dumps({
        "profiles": {"P": {"race": "Human", "faction": "Alliance", "class": "MAGE", "level": 27,
                           "meta": {"zone": "붉은마루 산맥"}}},
        "questions": [
            {"id": "T-1", "category": "quest", "difficulty": 1, "question": "질문 하나", "profile": "P",
             "state": {"quests_done": [123456], "note": SECRET}, "needs": ["local_quest", "wiki"],
             "checks": [{"id": "a", "type": "tool_call", "desc": "local_quest 를 부른다"},
                        {"id": "b", "type": "scope", "desc": "범위를 말한다"}],
             "source": "dc", "expected_gap": "data", "basis": SECRET, "note": SECRET},
            {"id": "T-2", "category": "other:경제", "difficulty": 3, "question": "질문 둘", "profile": "P",
             "state": {}, "needs": [], "checks": [{"id": "c", "type": "scope", "desc": "말한다"}],
             "source": "inven", "expected_gap": "none"},
        ]}, ensure_ascii=False), encoding="utf-8")


def hist(tag, dev, ho, mean=None, split="all", ids=None, set_hash="h1", note=""):
    return {"tag": tag, "utc": "2026-12-03T10:00:00+00:00", "commit": "abc", "dirty": False, "note": note,
            "set_hash": set_hash, "scorer": "1", "judge_model": "sonnet", "split": split, "ids": ids, "category": None,
            "n": 2, "mean": mean, "dev": dev, "holdout": ho, "by_category": {"quest": dev, "other": ho},
            "by_difficulty": {"1": dev}, "answer_usd": 0.5, "judge_usd": 0.1, "wall_s": 61.4}


def scores_doc(total):
    row = {"id": "T-1", "rep": 0, "total": total, "parts": {"C": 0.5, "G": None, "F": 1.0, "L": 0.8, "K": 1.0},
           "error": SECRET,
           "checks": [{"id": "a", "verdict": "pass", "pass": True, "reason": SECRET, "evidence": SECRET},
                      {"id": "b", "verdict": "unclear", "pass": False, "reason": SECRET},
                      {"id": "needs_tools", "by": "rule", "pass": False, "score": 0.5, "reason": SECRET}],
           "format": [{"id": "no_plain_coords", "pass": False, "reason": "본문 좌표: " + SECRET}],
           "lines": [SECRET]}
    return {"rows": [row], "questions": {"T-1": {"mean": total, "sd": None, "n": 1, "C": 0.5, "errors": 0}}}


class ExportTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wowf_art_"))
        self.root = self.tmp / "eval"
        self.root.mkdir()
        make_set(self.tmp / "set.json")
        self.st = C.load_set(self.tmp / "set.json")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def put(self, rows, scores=None):
        (self.root / "history.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
                                                 encoding="utf-8")
        for tag, total in (scores or {}).items():
            (self.root / tag).mkdir(exist_ok=True)
            (self.root / tag / "scores.json").write_text(json.dumps(scores_doc(total), ensure_ascii=False),
                                                         encoding="utf-8")
            (self.root / tag / "results.json").write_text(json.dumps({"rows": [{"lines": [SECRET]}]}),
                                                          encoding="utf-8")

    def test_empty_root_measuring(self):
        obj = X.build(self.st, self.root)
        t = obj["tables"]
        self.assertEqual(t["info"]["rows"][0]["status"], "measuring")
        self.assertEqual(len(t["questions"]["rows"]), 2)
        self.assertEqual(t["runs"]["rows"], [])
        for name, tab in t.items():
            self.assertEqual(tab["columns"], X.COLUMNS[name])
        q2 = t["questions"]["rows"][1]
        self.assertEqual((q2["category"], q2["category_full"]), ("other", "other:경제"))

    def test_no_private_fields(self):
        self.put([hist("base-01", 50, 40, note="기준선")], {"base-01": 55.55})
        p = X.write(X.build(self.st, self.root), self.root / "artifact_export.json", self.root)
        text = p.read_text(encoding="utf-8")
        self.assertNotIn(SECRET, text)
        self.assertNotIn("123456", text)            # 상태의 퀘스트 id 는 개수만
        self.assertNotIn(str(self.tmp), text)
        obj = json.loads(text)
        allowed = set().union(*X.COLUMNS.values())
        for tab in obj["tables"].values():
            for row in tab["rows"]:
                self.assertLessEqual(set(row), allowed)

    def test_score_rows(self):
        self.put([hist("base-01", 50, 40)], {"base-01": 55.55})
        t = X.build(self.st, self.root)["tables"]
        s = t["scores"]["rows"][0]
        self.assertEqual((s["key"], s["total"], s["C"], s["G"]), ("base-01|T-1", 55.5, 0.5, None))
        self.assertEqual((s["pass_ids"], s["fail_ids"], s["unclear_ids"]), ("a", "needs_tools", "b"))
        self.assertEqual({r["check_id"]: r["verdict"] for r in t["check_results"]["rows"]},
                         {"a": "pass", "b": "unclear", "needs_tools": "fail"})
        g = {(r["kind"], r["group"]): r["mean"] for r in t["groups"]["rows"]}
        self.assertEqual(g[("category", "quest")], 50)

    def test_axis_fields_default_null_and_speed_adoption(self):
        new = dict(hist("imp-dev", 50.5, None, split="dev"), dev_acc=50.5, dev_speed=60)
        ho = dict(hist("imp-ho", None, 41, split="holdout"), holdout_acc=41, holdout_speed=55)
        base = dict(hist("base-01", 50, 40), dev_acc=50, holdout_acc=40, dev_speed=50, holdout_speed=50)
        self.put([base, new, ho, hist("old", 70, 70)])
        runs = {r["tag"]: r for r in X.build(self.st, self.root)["tables"]["runs"]["rows"]}
        self.assertEqual((runs["imp-dev"]["dev_speed"], runs["old"]["acc"], runs["old"]["avoidable_remote"]), (60, None, None))
        self.assertEqual(runs["imp-dev"]["decision"], "채택")              # speed +10, acc +0.5, holdout 유지
        self.assertIn("speed", runs["imp-dev"]["decision_reason"])
        for k in ("acc", "speed", "remote_total", "avoidable_remote", "cache_hit_ratio"):
            self.assertIn(k, X.COLUMNS["scores"])

    def test_decisions(self):
        self.put([hist("base-01", 50, 40),
                  hist("imp1-dev", 54, None, split="dev"), hist("imp1-ho", None, 41, split="holdout"),
                  hist("imp2-dev", 55, None, split="dev"),                               # 54 대비 +1
                  hist("imp3-dev", 58, None, split="dev"), hist("imp3-ho", None, 39, split="holdout"),
                  hist("imp4-dev", 60, None, split="dev"),
                  hist("dbg", 70, None, split="all", ids="T-1"),
                  hist("other", 90, 90, set_hash="h2")])
        runs = {r["tag"]: r for r in X.build(self.st, self.root)["tables"]["runs"]["rows"]}
        d = {k: v["decision"] for k, v in runs.items()}
        self.assertEqual(d["base-01"], "기준선")
        self.assertEqual(d["imp1-dev"], "채택")
        self.assertEqual(d["imp1-ho"], "채택")
        self.assertEqual(d["imp2-dev"], "보류")
        self.assertEqual(d["imp3-dev"], "보류")       # holdout 41 → 39
        self.assertEqual(d["imp4-dev"], "판정 대기")
        self.assertEqual(d["dbg"], "부분 실행")
        self.assertEqual(d["other"], "비교 불가")
        self.assertFalse(runs["other"]["comparable"])
        self.assertEqual((runs["imp1-dev"]["group"], runs["imp1-dev"]["scope"], runs["dbg"]["scope"]),
                         ("imp1", "dev", "ids"))
        self.assertEqual(runs["base-01"]["wall_s"], 61)

    def test_cli_writes_default_path(self):
        self.put([hist("base-01", 50, 40)], {"base-01": 60})
        self.assertEqual(X.main(["--eval-root", str(self.root), "--set", str(self.tmp / "set.json")]), 0)
        obj = json.loads((self.root / "artifact_export.json").read_text(encoding="utf-8"))
        self.assertEqual(obj["tables"]["info"]["rows"][0]["baseline"], "base-01")
        self.assertEqual(obj["meta"][0]["type"], "code")

    def test_patch(self):
        blob = "/_blob/" + "a" * 32
        self.assertEqual(X.main(["--eval-root", str(self.root), "--patch", blob]), 0)
        p = json.loads((self.root / "artifact_dataset_patch.json").read_text(encoding="utf-8"))
        self.assertEqual(p["source"], {"kind": "file", "url": blob, "name": "artifact_export.json", "format": "json"})
        self.assertEqual(p["updated"]["by"], "eval_artifact_export.py")
        with self.assertRaises(ValueError):
            X.dataset_patch("https://example.com/x")


if __name__ == "__main__":
    unittest.main()
