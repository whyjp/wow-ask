"""커밋된 데이터 팩(datapack/)이 저장소의 licenses/ 와 잠금 파일에 맞고 git 에 들어가는지 본다(DB 없이).

    python -X utf8 -m unittest discover -s tools/wowf_db -p "test_pack_committed.py"
"""
import json
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import build as B  # noqa: E402
import packer as PK  # noqa: E402

REPO = PK.REPO_ROOT


class TestCommittedPack(unittest.TestCase):
    def test_pack_matches_manifest_licenses_and_lock(self):
        ok, msgs = PK.check_pack(PK.DATAPACK_DIR, B.LICENSES_DIR, B.LOCK_PATH, None)
        self.assertTrue(ok, msgs)        # 실패하면 licenses/ 나 잠금을 고친 뒤 `build.py pack` 을 다시 돌리지 않은 것

    def test_size_under_github_limit_and_no_lfs(self):
        size = (PK.DATAPACK_DIR / PK.PACK_NAME).stat().st_size
        self.assertLess(size, 100 * 1000 * 1000)
        attrs = (REPO / ".gitattributes").read_text(encoding="utf-8")
        self.assertNotIn("filter=lfs", attrs)

    def test_manifest_has_no_personal_or_path_strings(self):
        text = (PK.DATAPACK_DIR / PK.MANIFEST_NAME).read_text(encoding="utf-8")
        man = json.loads(text)
        self.assertEqual(man["format"], PK.MANIFEST_FORMAT)
        self.assertNotIn("\\", text)
        for bad in ("C:/", "/Users/", "SavedVariables", "WTF", "@"):
            self.assertNotIn(bad, text)
        self.assertEqual(man["compression"]["preset"], 6)

    def test_datapack_files_are_not_ignored(self):
        for name in (PK.PACK_NAME, PK.MANIFEST_NAME):
            r = subprocess.run(["git", "check-ignore", "-q", f"datapack/{name}"], cwd=REPO)
            self.assertEqual(r.returncode, 1, f"{name} 이 gitignore 에 걸림")
        r = subprocess.run(["git", "check-ignore", "-q", "data/db/local.sqlite"], cwd=REPO)
        self.assertEqual(r.returncode, 0)    # 원본 DB 는 계속 제외


if __name__ == "__main__":
    unittest.main()
