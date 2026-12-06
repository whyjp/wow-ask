"""forbidden.py(저장소에 쓰지 않기로 한 문자열의 해시 목록) 시험. 합성 값만 쓴다. 실제 금지 값은 이 파일에도 없다.

    python -X utf8 -m unittest discover -s tools/wowf_db -p "test_forbidden.py"
"""
import json
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import forbidden as FB  # noqa: E402
import packer as PK  # noqa: E402

# 합성 표본. 목록에 실제로 들어 있는 카나리아 값은 조각으로 이어 붙여 이 파일에 연속된 글자열로 남지 않게 한다.
CANARY = "금지" + "표본값-카나리아-" + "0001"


def fb_of(*values):
    return FB.Forbidden([FB.entry_for(v) for v in values])


class DetectorTest(unittest.TestCase):
    def test_finds_value_at_word_start_with_case_and_space_folding(self):
        fb = fb_of("표본닉네임", "Sample Blog Title Here")
        self.assertEqual(fb.count("출처: 표본닉네임, 2026"), 1)
        self.assertEqual(fb.count("표본닉네임의 글"), 1)                      # 조사가 뒤에 붙어도 찾는다
        self.assertEqual(fb.count("(sample   BLOG title here)"), 1)         # 대소문자, 공백 접기
        self.assertEqual(fb.count("표본 닉네임"), 0)                          # 공백이 들어간 다른 글자열은 같은 값이 아니다

    def test_counts_every_occurrence_and_ignores_clean_text(self):
        fb = fb_of("표본닉네임")
        self.assertEqual(fb.count("표본닉네임 그리고 표본닉네임"), 2)
        self.assertEqual(fb.count("로컬 DB local:third-party-public-guide-a"), 0)
        self.assertEqual(fb.count(""), 0)
        self.assertEqual(FB.Forbidden([]).count("표본닉네임"), 0)

    def test_value_glued_after_other_letters_is_not_a_word_start(self):
        # 낱말 앞에 글자가 붙은 경우는 찾지 않는다(알려진 한계. docs/14 44절)
        self.assertEqual(fb_of("표본닉네임").count("가표본닉네임"), 0)

    def test_short_values_are_refused(self):
        with self.assertRaises(ValueError):
            FB.entry_for("abc")

    def test_entries_hold_no_literal_value(self):
        e = FB.entry_for("표본닉네임")
        self.assertEqual(set(e), {"len", "head", "sha256"})
        self.assertNotIn("표본", json.dumps(e, ensure_ascii=False))

    def test_add_is_idempotent_and_sorted(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "f.json"
            FB.add(["표본닉네임", "다른표본값"], p)
            n = FB.add(["표본닉네임"], p)
            self.assertEqual(n, 2)
            fb = FB.load(p)
            self.assertEqual(fb.count("다른표본값"), 1)


class CommittedListTest(unittest.TestCase):
    def test_committed_list_is_hashes_only_and_catches_the_canary(self):
        raw = (HERE / "forbidden_sources.json").read_text(encoding="utf-8")
        d = json.loads(raw)
        self.assertEqual(d["format"], FB.FORMAT)
        self.assertGreaterEqual(len(d["entries"]), 10)
        for e in d["entries"]:
            self.assertEqual(set(e), {"len", "head", "sha256"})
            self.assertRegex(e["sha256"], r"^[0-9a-f]{64}$")
        self.assertIsNone(re.search(r"[가-힣]", raw), "해시 목록에 한글이 있다")
        self.assertEqual(set(d), {"format", "entries"})
        fb = FB.load()
        self.assertEqual(fb.count("출처 " + CANARY), 1)
        self.assertEqual(fb.count(CANARY.upper()), 1)

    def test_tracked_files_have_no_forbidden_value(self):
        """저장소가 추적하는 모든 텍스트 파일(위키, 문서, 코드, 사이트, 데이터)에 금지 값이 없다."""
        root = HERE.parent.parent
        try:
            files = FB.tracked_text_files(root)
        except (OSError, subprocess.CalledProcessError):
            self.skipTest("git 이 없다")
        hits = [(f, n) for f, n in FB.scan_files(files, FB.load())
                if Path(f).name not in ("test_forbidden.py",)]
        self.assertEqual(hits, [], "금지 값이 있는 파일(값은 적지 않는다): " + ", ".join(f for f, _ in hits))

    def test_wiki_front_matter_and_chain_sources_use_only_allowed_keys(self):
        """위키 frontmatter sources 항목은 url, title, date, accessed 만 쓰고(author 금지), 제3자 공개 글은 local: 중립 항목이다."""
        wiki = HERE.parent.parent / "wiki"
        for p in sorted(wiki.rglob("*.md")):
            fm = p.read_text(encoding="utf-8").split("\n---\n", 1)[0]
            for ln in fm.split("\n"):
                if ln.lstrip().startswith('- {"url"'):
                    d = json.loads(ln.lstrip()[2:])
                    self.assertLessEqual(set(d), {"url", "title", "date", "accessed"}, f"{p.name}: {sorted(d)}")
                    if d["url"].startswith("local:third-party-"):
                        self.assertIn("식별 정보 생략", d["title"], p.name)
                        self.assertNotIn("date", d, p.name)
                        # 플랫폼 이름과 연재 번호는 검색 단서라 중립 제목에 쓰지 않는다(wiki/README.md 출처와 저작권)
                        self.assertIsNone(re.search(r"인벤|티스토리|디시|포럼|연재|\d+편 중", d["title"]), f"{p.name}: {d['url']}")


class CliExitCodeTest(unittest.TestCase):
    def test_scan_exits_1_on_a_forbidden_value_and_0_when_clean(self):
        with tempfile.TemporaryDirectory() as d:
            bad, good = Path(d) / "bad.md", Path(d) / "good.md"
            bad.write_text("출처 " + CANARY + "\n", encoding="utf-8")
            good.write_text("출처 local:third-party-public-guide-a\n", encoding="utf-8")
            run = lambda p: subprocess.run([sys.executable, "-X", "utf8", str(HERE / "forbidden.py"), "scan", str(p)],
                                           capture_output=True, encoding="utf-8")
            r_bad, r_good = run(bad), run(good)
            self.assertEqual(r_bad.returncode, 1, r_bad.stdout + r_bad.stderr)
            self.assertNotIn(CANARY, r_bad.stdout)                  # 값은 출력하지 않는다
            self.assertEqual(r_good.returncode, 0, r_good.stdout + r_good.stderr)


class PackAuditTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.db = self.dir / "local.sqlite"

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def _db(self, text):
        con = sqlite3.connect(self.db)
        con.execute("CREATE TABLE chains(id TEXT, sources_json TEXT)")
        con.execute("INSERT INTO chains VALUES('c', ?)", (text,))
        con.commit()
        con.close()

    def test_audit_flags_a_forbidden_value_in_any_cell_without_printing_it(self):
        self._db(json.dumps({"Alliance": [{"url": "local:x", "title": "제목 " + CANARY}]}, ensure_ascii=False))
        hits = PK.audit_privacy(self.db)
        self.assertEqual(len(hits), 1)
        self.assertIn("chains.sources_json", hits[0])
        self.assertNotIn(CANARY, hits[0])

    def test_audit_passes_neutral_sources(self):
        self._db(json.dumps({"Alliance": [{"url": "local:third-party-public-guide-a",
                                           "title": "제3자 공개 공략 글 1편(식별 정보 생략)", "accessed": "2026-12-03"}]},
                            ensure_ascii=False))
        self.assertEqual(PK.audit_privacy(self.db), [])

    def test_pack_refuses_when_audit_hits(self):
        self._db(CANARY)
        out = self.dir / "pack"
        lic = self.dir / "lic"
        lic.mkdir()
        lock = self.dir / "lock.json"
        lock.write_text("{}", encoding="utf-8")
        with self.assertRaises(PK.PackError):
            PK.cmd_pack(self.db, out, lic, lock, log=lambda *_: None)
        self.assertFalse((out / PK.PACK_NAME).exists())

    def test_file_audit_finds_deleted_row_left_in_the_file_and_vacuum_clears_it(self):
        con = sqlite3.connect(self.db)
        con.execute("PRAGMA secure_delete=OFF")
        con.execute("CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT)")
        con.execute("CREATE TABLE chains(id TEXT, sources_json TEXT)")
        con.execute("INSERT INTO chains VALUES('c', ?)", ("출처 " + CANARY,))
        con.commit()
        con.execute("DELETE FROM chains")
        con.commit()
        con.close()
        if CANARY.encode("utf-8") not in self.db.read_bytes():
            self.skipTest("이 SQLite 는 지운 내용을 바로 덮어쓴다")
        self.assertEqual(PK.audit_privacy(self.db), [])          # 살아 있는 칸에는 없다
        self.assertEqual(PK.audit_file_bytes(self.db), {"금지 값(저장소 해시 목록)": 1})        # 파일 바이트에는 남아 있다
        lic = self.dir / "lic"
        lic.mkdir()
        lock = self.dir / "lock.json"
        lock.write_text("{}", encoding="utf-8")
        with self.assertRaises(PK.PackError):
            PK.cmd_pack(self.db, self.dir / "pack", lic, lock, log=lambda *_: None)
        con = sqlite3.connect(self.db)
        con.execute("VACUUM")
        con.close()
        self.assertEqual(PK.audit_file_bytes(self.db), {})
        PK.cmd_pack(self.db, self.dir / "pack", lic, lock, log=lambda *_: None)

    def test_file_audit_also_applies_privacy_patterns_and_forbid_terms(self):
        con = sqlite3.connect(self.db)
        con.execute("PRAGMA secure_delete=OFF")
        con.execute("CREATE TABLE t(v TEXT)")
        con.execute("INSERT INTO t VALUES(?)", ("경로 C:" + chr(92) + "표본" + chr(92) + "경로 그리고 표본캐릭터",))
        con.commit()
        con.execute("DELETE FROM t")
        con.commit()
        con.close()
        if "표본캐릭터".encode("utf-8") not in self.db.read_bytes():
            self.skipTest("이 SQLite 는 지운 내용을 바로 덮어쓴다")
        found = PK.audit_file_bytes(self.db, forbid=["표본캐릭터"])
        self.assertEqual(found, {"윈도 경로": 1, "금지 문자열 #1": 1})
        self.assertEqual(PK.audit_privacy(self.db, forbid=["표본캐릭터"]), [])     # 살아 있는 칸에는 없다

    def test_curated_apply_overwrites_dropped_pages(self):
        """curated.apply 는 표를 지우고 다시 만들 때 secure_delete 로 지운 표의 값을 파일에서 덮어쓴다."""
        import curated as CU
        wiki = self.dir / "wiki"
        (wiki / "guides").mkdir(parents=True)
        db = self.dir / "c.sqlite"
        con = sqlite3.connect(db)
        con.execute("PRAGMA secure_delete=OFF")
        con.executescript(CU.SCHEMA)
        con.execute("INSERT INTO chains VALUES('x','x','x','x',?, 'x','[]')", (json.dumps({"A": [{"url": "u", "title": CANARY}]}, ensure_ascii=False),))
        con.commit()
        con.close()
        if CANARY.encode("utf-8") not in db.read_bytes():
            self.skipTest("표본이 파일에 없다")
        CU.apply(db, wiki, log=lambda *_: None)
        self.assertEqual(PK.audit_file_bytes(db), {})


if __name__ == "__main__":
    unittest.main()
