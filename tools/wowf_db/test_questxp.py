"""build.apply_questxp: 잠금·캐시에 QuestXP 파일이 있으면 quest_xp 표를 만들고, 없으면 건너뛴다. 네트워크 없음."""
import json
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import build as B  # noqa: E402
import questxp as QX  # noqa: E402

SHA = "e1850586952b2968cfe17bc2382eb7ece3cdb5af"
CLASSIC = "QuestXP.db = {\n  [2] = {30, 2450}, -- c\n  [5] = {20, 390},\n  [7] = {2, 170},\n}\n"
TRACES = "QuestXP.db[2] = {30, 2500}\nQuestXP.db[11] = {10, 840}\n"


class ApplyQuestXp(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="wowf_qx2_"))
        self.db = self.dir / "local.sqlite"
        con = sqlite3.connect(self.db)
        con.execute("CREATE TABLE quests(id INTEGER PRIMARY KEY)")
        con.executemany("INSERT INTO quests VALUES(?)", [(2,), (5,), (11,), (99,)])
        con.commit()
        con.close()
        self.raw = self.dir / "raw"

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def lock(self, files=QX.QX_FILES):
        return {"sources": [{"repo": B.QDB_REPO, "sha": SHA, "files": [{"path": p} for p in files]}, {"repo": B.QUESTIE_REPO}]}

    def put(self):
        for p, t in zip(QX.QX_FILES, (CLASSIC, TRACES)):
            f = B.raw_path(B.QDB_REPO, SHA, p, self.raw)
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(t, encoding="utf-8")

    def test_files_are_in_build_list_and_lock(self):
        for p in QX.QX_FILES:
            self.assertIn(p, B.QDB_FILES)
        lock = json.loads((Path(B.LOCK_PATH)).read_text(encoding="utf-8"))
        have = {f["path"]: f for f in lock["sources"][0]["files"]}
        self.assertEqual(have[QX.CLASSIC_FILE]["blob_sha"], "adb35495a783c2d27ccec963001f8a21883096ab")
        self.assertEqual(have[QX.TRACES_FILE]["blob_sha"], "1becb8814463b2b7007fda0669b3cfce52e439d1")

    def test_applies_and_reports(self):
        self.put()
        rep = B.apply_questxp(self.lock(), self.raw, self.db, log=lambda *a: None)
        self.assertEqual((rep["rows"], rep["quests_with_xp"], rep["quests_total"]), (4, 3, 4))
        con = sqlite3.connect(self.db)
        try:
            self.assertEqual(con.execute("SELECT level, xp, source FROM quest_xp WHERE quest_id=2").fetchone(), (30, 2500, "traces"))
            self.assertEqual(con.execute("SELECT value FROM meta WHERE key='questxp_sha'").fetchone()[0], SHA)
        finally:
            con.close()

    def test_skips_without_lock_entry_or_cache(self):
        self.assertIn("skipped", B.apply_questxp(self.lock(files=["LICENSE.md"]), self.raw, self.db, log=lambda *a: None))
        self.assertIn("skipped", B.apply_questxp(self.lock(), self.raw, self.db, log=lambda *a: None))     # 캐시 없음


if __name__ == "__main__":
    unittest.main()
