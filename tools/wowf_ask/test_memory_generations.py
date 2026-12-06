"""기억 두 세대(old, current)와 UTC 시각. 같은 카테고리를 덮어쓰지 않고 이전 값을 남겨 변화를 비교할 수 있어야 한다."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wask.profiles as pf  # noqa: E402
import wask.state_mcp as sm  # noqa: E402

PID = "3fa9c2d1"
T0 = 1_796_200_000.0          # 2026-12-02 UTC 근처(유효 범위 안의 고정 시각)


class Clock:
    def __init__(self, t=T0):
        self.t = t

    def __call__(self):
        return self.t


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="wowf_gen_"))
        self.clock = Clock()
        self.st = pf.ProfileStore(self.dir, now=self.clock)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def send(self, cat, recs, v=1, t=None):
        return self.st.apply_part(PID, cat, v, int(t if t is not None else self.clock.t), 1, 1, "~".join(recs))

    def entry(self, cat):
        return json.loads(self.st.path(PID).read_text(encoding="utf-8"))["cats"][cat]


class GenerationTest(Base):
    def test_first_update_has_no_old_and_has_utc_stamps(self):
        self.send("quests", ["1,10,0,숲,첫 퀘스트,목표"])
        e = self.entry("quests")
        self.assertNotIn("old", e)
        self.assertEqual(e["received_utc"], pf.iso_utc(T0))
        self.assertEqual(e["t_utc"], pf.iso_utc(T0))
        self.assertEqual(e["changed_utc"], pf.iso_utc(T0))
        self.assertRegex(e["received_utc"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")

    def test_changed_content_pushes_current_into_old(self):
        self.send("quests", ["1,10,0,숲,첫 퀘스트,목표", "2,11,0,숲,둘째,목표"])
        self.clock.t += 600
        self.send("quests", ["1,10,1,숲,첫 퀘스트,목표", "3,12,0,숲,셋째,목표"], v=2)
        e = self.entry("quests")
        self.assertEqual([r["id"] for r in e["data"]], [1, 3])
        self.assertEqual([r["id"] for r in e["old"]["data"]], [1, 2])               # 덮어쓰지 않고 이전 세대를 남긴다
        self.assertEqual((e["old"]["v"], e["v"]), (1, 2))
        self.assertEqual(e["old"]["received_utc"], pf.iso_utc(T0))
        self.assertEqual(e["received_utc"], pf.iso_utc(T0 + 600))
        self.assertEqual(e["changed_utc"], pf.iso_utc(T0 + 600))
        self.assertEqual(e["old"]["changed_utc"], pf.iso_utc(T0))

    def test_same_content_keeps_old_and_changed_time(self):
        self.send("quests", ["1,10,0,숲,a,o"])
        self.clock.t += 100
        self.send("quests", ["1,10,1,숲,a,o"], v=2)                                  # 바뀜: old 생김
        first_change = self.clock.t
        self.clock.t += 5000
        self.send("quests", ["1,10,1,숲,a,o"], v=3)                                  # 같은 내용 다시 수신
        e = self.entry("quests")
        self.assertEqual(e["old"]["data"][0]["done"], 0)                              # old 유지
        self.assertEqual(e["changed"], int(first_change))                            # '처음 나타난 시각' 유지
        self.assertEqual(e["received"], int(first_change + 5000))                    # 수신 시각은 갱신
        self.assertEqual(e["v"], 3)

    def test_third_update_drops_the_oldest_generation(self):
        self.send("money", ["100"])
        self.clock.t += 1
        self.send("money", ["200"], v=2)
        self.clock.t += 1
        self.send("money", ["300"], v=3)
        e = self.entry("money")
        self.assertEqual((e["data"][0]["copper"], e["old"]["data"][0]["copper"]), (300, 200))
        self.assertNotIn("old", e["old"])                                             # 두 세대만 기억

    def test_off_clears_old_generation(self):
        self.send("bags", ["10,1"])
        self.send("bags", ["10,2"], v=2)
        self.st.mark_off(PID, "bags")
        self.assertNotIn("old", self.entry("bags"))

    def test_summary_has_utc_and_old_flag(self):
        self.send("quests", ["1,10,0,숲,a,o"])
        s = self.st.summary(PID)["cats"]["quests"]
        self.assertFalse(s["has_old"])
        self.send("quests", ["2,10,0,숲,b,o"], v=2)
        s = self.st.summary(PID)["cats"]["quests"]
        self.assertTrue(s["has_old"])
        self.assertEqual(s["received_utc"], pf.iso_utc(T0))

    def test_notes_get_utc(self):
        self.st.add_note(PID, "메모")
        self.assertEqual(self.st.notes(PID)[0]["ts_utc"], pf.iso_utc(T0))

    def test_iso_utc_rejects_nonsense(self):
        for bad in (None, "x", 0, 99, 10 ** 12, True):
            self.assertIsNone(pf.iso_utc(bad), bad)
        self.assertEqual(pf.iso_utc(1_796_200_000), "2026-12-02T08:26:40Z")


class DiffTest(Base):
    def test_keyed_categories(self):
        d = pf.diff_records("quests", [{"id": 1, "done": 0}, {"id": 2, "done": 0}], [{"id": 1, "done": 1}, {"id": 3, "done": 0}])
        self.assertEqual((d["n_added"], d["n_removed"], d["n_changed"]), (1, 1, 1))
        self.assertEqual(d["added"], [{"id": 3, "done": 0}])
        self.assertEqual(d["removed"], [{"id": 2, "done": 0}])
        self.assertEqual(d["changed"], [{"old": {"id": 1, "done": 0}, "new": {"id": 1, "done": 1}}])
        self.assertFalse(d["unchanged"])

    def test_quests_done_is_an_integer_set(self):
        d = pf.diff_records("quests_done", [1, 2, 3], [2, 3, 4, 5])
        self.assertEqual((d["added"], d["removed"], d["n_changed"]), ([4, 5], [1], 0))

    def test_single_record_category_reports_a_change(self):
        d = pf.diff_records("money", [{"copper": 100}], [{"copper": 250}])
        self.assertEqual(d["changed"], [{"old": {"copper": 100}, "new": {"copper": 250}}])
        self.assertEqual((d["n_added"], d["n_removed"]), (0, 0))

    def test_unkeyed_categories_compare_whole_records(self):
        d = pf.diff_records("spells", [{"id": 1}, {"id": 2}], [{"id": 2}, {"id": 9}])
        self.assertEqual((d["added"], d["removed"]), ([{"id": 9}], [{"id": 1}]))

    def test_identical_is_unchanged_and_cap(self):
        self.assertTrue(pf.diff_records("quests", [{"id": 1}], [{"id": 1}])["unchanged"])
        d = pf.diff_records("quests", [], [{"id": i} for i in range(100)])
        self.assertEqual((d["n_added"], len(d["added"])), (100, pf.DIFF_CAP))


class QueryTest(Base):
    def test_category_from_current_old_and_changes(self):
        self.send("quests", ["1,10,0,숲,a,o", "2,10,0,숲,b,o"])
        self.clock.t += 60
        self.send("quests", ["1,10,0,숲,a,o", "3,10,0,숲,c,o"], v=2)
        prof = json.loads(self.st.path(PID).read_text(encoding="utf-8"))
        cur = pf.category_from(prof, "quests", self.clock.t)
        self.assertEqual(cur["changes"]["n_added"], 1)
        self.assertEqual(cur["old"]["received_utc"], pf.iso_utc(T0))
        self.assertEqual(cur["received_utc"], pf.iso_utc(T0 + 60))
        old = pf.category_from(prof, "quests", self.clock.t, which="old")
        self.assertEqual(old["status"], "previous")
        self.assertEqual([r["id"] for r in old["data"]], [1, 2])
        self.assertNotIn("changes", old)
        self.assertEqual(pf.category_from(prof, "taxi", self.clock.t, which="old")["data"], [])

    def test_no_old_status(self):
        self.send("quests", ["1,10,0,숲,a,o"])
        prof = json.loads(self.st.path(PID).read_text(encoding="utf-8"))
        self.assertEqual(pf.category_from(prof, "quests", self.clock.t, which="old")["status"], "no_old")
        self.assertNotIn("changes", pf.category_from(prof, "quests", self.clock.t))

    def test_index_shows_change_hint_only_when_changed(self):
        self.send("quests", ["1,10,0,숲,a,o"])
        self.assertEqual(self.st.index_strings(PID), ["quests 1건(방금)"])
        self.send("quests", ["2,10,0,숲,b,o"], v=2)
        self.assertEqual(self.st.index_strings(PID), ["quests 1건(방금, 직전 대비 +1 -1 ~0)"])
        self.send("quests", ["2,10,0,숲,b,o"], v=3)                                  # 같은 내용: old 는 남지만 현재와 old 는 다르다
        self.assertIn("직전 대비", self.st.index_strings(PID)[0])

    def test_profile_size_cap_drops_old_generation_first(self):
        rec = lambda i: {"id": i, "lv": 1, "done": 0, "zone": "숲", "title": "가" * 120, "obj": "o"}  # noqa: E731
        prof = {"pid": PID, "created": 1, "updated": 1, "notes": [], "wants": [],
                "cats": {"quests": {"v": 2, "t": 1, "n": 50, "data": [rec(i) for i in range(50)], "received": 1,
                                    "old": {"v": 1, "t": 1, "n": 2000, "data": [rec(i) for i in range(2000)], "received": 1}}}}
        raw = pf._shrink(prof, 60_000)
        self.assertLessEqual(len(raw), 60_000)
        q = prof["cats"]["quests"]
        self.assertEqual(len(q["data"]), 50)                                          # 현재 세대는 온전하다
        self.assertTrue(q["old"].get("trimmed"))                                      # 이전 세대부터 비운다
        self.assertNotIn("trimmed", q)


class McpTest(Base):
    def server(self):
        return sm.StateServer(self.st.path(PID), now=self.clock)

    def call(self, name, args=None):
        r = self.server().handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                  "params": {"name": name, "arguments": args or {}}})["result"]
        return r["content"][0]["text"], r["isError"]

    def test_state_returns_utc_changes_and_now(self):
        self.send("quests", ["1,10,0,숲,a,o"])
        self.clock.t += 3600
        self.send("quests", ["1,10,1,숲,a,o"], v=2)
        txt, err = self.call("player_state", {"category": "quests"})
        d = json.loads(txt)
        self.assertFalse(err)
        self.assertEqual(d["now_utc"], pf.iso_utc(T0 + 3600))
        self.assertEqual(d["changes"]["changed"][0]["new"]["done"], 1)
        self.assertEqual(d["old"]["changed_utc"], pf.iso_utc(T0))
        txt, _ = self.call("player_state", {"category": "quests", "which": "old"})
        d = json.loads(txt)
        self.assertEqual((d["status"], d["data"][0]["done"]), ("previous", 0))

    def test_which_validation_and_index_has_now(self):
        self.send("quests", ["1,10,0,숲,a,o"])
        _, err = self.call("player_state", {"category": "quests", "which": "ancient"})
        self.assertTrue(err)
        txt, _ = self.call("player_state_index")
        self.assertIn("현재 시각(UTC) " + pf.iso_utc(T0), txt)
        names = {t["name"]: t for t in sm.TOOLS}
        self.assertIn("which", names["player_state"]["inputSchema"]["properties"])


if __name__ == "__main__":
    unittest.main()
