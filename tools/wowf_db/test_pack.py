"""packer.py(압축 데이터 팩) 단위 테스트. 작은 가짜 SQLite 로 만들고 검사한다(실제 DB 를 읽지 않는다).

    python -X utf8 -m unittest discover -s tools/wowf_db -p "test_pack.py"
"""
import hashlib
import json
import lzma
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import build as B  # noqa: E402
import packer as PK  # noqa: E402


def make_db(path: Path, extra_text: str = "", rows: int = 3000) -> None:
    Path(path).unlink(missing_ok=True)
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT)")
    con.executemany("INSERT INTO meta VALUES(?,?)", [
        ("schema", "1"), ("source_sha", "a" * 40), ("build", "1.2.3.4"), ("wago_build", "1.2.3.5"),
        ("generated_at", "2026-01-01T00:00:00"), ("report", '{"x": 1}')])
    con.execute("CREATE TABLE npcs(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT)")
    con.executemany("INSERT INTO npcs VALUES(?,?,?)", [(i, f"이름{i}", f"Name {i}") for i in range(rows)])
    if extra_text:
        con.execute("INSERT INTO npcs VALUES(?,?,?)", (rows + 1, extra_text, "x"))
    con.execute("PRAGMA user_version=7")
    con.commit()
    con.close()


class PackBase(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.db = self.dir / "local.sqlite"
        self.out = self.dir / "datapack"
        self.lic = self.dir / "licenses"
        self.lic.mkdir()
        (self.lic / "THIRD_PARTY.txt").write_text("third party\n", encoding="utf-8")
        (self.lic / "CHANGES.txt").write_text("changes\n", encoding="utf-8")
        self.lock = self.dir / "SOURCES.lock.json"
        self.lock.write_text('{"sources": []}\n', encoding="utf-8")
        make_db(self.db)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def pack(self, **kw):
        return PK.cmd_pack(self.db, self.out, self.lic, self.lock, log=lambda *a: None, **kw)

    def check(self, with_db=True):
        return PK.check_pack(self.out, self.lic, self.lock, self.db if with_db else None)


class TestPack(PackBase):
    def test_round_trip(self):
        man = self.pack()
        raw = self.db.read_bytes()
        self.assertEqual(lzma.decompress((self.out / PK.PACK_NAME).read_bytes()), raw)
        self.assertEqual(man["db"]["sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual((self.out / PK.PACK_NAME).read_bytes(), lzma.compress(raw, format=lzma.FORMAT_XZ, check=lzma.CHECK_CRC64, preset=6))   # 선언한 설정 그대로 압축했다
        self.assertEqual(man["db"]["bytes"], len(raw))
        self.assertEqual(man["pack"]["sha256"], PK.sha256_file(self.out / PK.PACK_NAME))
        self.assertEqual(man["pack"]["bytes"], (self.out / PK.PACK_NAME).stat().st_size)
        ok, msgs = self.check()
        self.assertTrue(ok, msgs)

    def test_input_db_unchanged(self):
        before = PK.sha256_file(self.db)
        self.pack()
        self.assertEqual(PK.sha256_file(self.db), before)

    def test_manifest_required_fields(self):
        self.pack()
        man = json.loads((self.out / PK.MANIFEST_NAME).read_text(encoding="utf-8"))
        for k in PK.REQUIRED_FIELDS:
            self.assertIn(k, man)
        self.assertEqual(man["compression"], {"format": "xz", "filter": "lzma2", "preset": 6, "check": "crc64"})
        self.assertEqual(man["schema"], {"meta_schema": "1", "user_version": 7})
        self.assertEqual(man["sources_lock_sha256"], PK.sha256_file(self.lock))
        self.assertEqual(man["meta"]["source_sha"], "a" * 40)
        self.assertEqual([x["file"] for x in man["licenses"]], ["CHANGES.txt", "THIRD_PARTY.txt"])
        self.assertEqual(man["licenses"][0]["sha256"], PK.sha256_file(self.lic / "CHANGES.txt"))
        self.assertNotIn("generated_at", json.dumps(man))                 # 시각 없음

    def test_reproducible_bytes(self):
        self.pack()
        a = ((self.out / PK.PACK_NAME).read_bytes(), (self.out / PK.MANIFEST_NAME).read_bytes())
        shutil.rmtree(self.out)
        self.pack()
        b = ((self.out / PK.PACK_NAME).read_bytes(), (self.out / PK.MANIFEST_NAME).read_bytes())
        self.assertEqual(a, b)

    def test_xz_header_has_no_name_or_time(self):
        self.pack()
        head = (self.out / PK.PACK_NAME).read_bytes()[:6]
        self.assertEqual(head, b"\xfd7zXZ\x00")                           # xz 매직, 파일 이름·시각 필드가 없는 형식
        self.assertNotIn(b"local.sqlite", (self.out / PK.PACK_NAME).read_bytes()[:64])

    def test_manifest_has_no_paths_or_personal_strings(self):
        self.pack()
        text = (self.out / PK.MANIFEST_NAME).read_text(encoding="utf-8")
        for bad in (str(self.dir), self.dir.name, "C:\\", "/Users/", "\\Users\\", "SavedVariables", "WTF"):
            self.assertNotIn(bad, text)
        self.assertNotIn("\\", text)                                       # 경로 구분자 자체가 없다

    def test_not_sqlite_rejected(self):
        self.db.write_bytes(b"not a database")
        with self.assertRaises(PK.PackError):
            self.pack()
        self.assertFalse((self.out / PK.PACK_NAME).exists())

    def test_missing_db_rejected(self):
        self.db.unlink()
        with self.assertRaises(PK.PackError):
            self.pack()


class TestCheck(PackBase):
    def setUp(self):
        super().setUp()
        self.pack()

    def test_flipped_pack_byte_fails(self):
        p = self.out / PK.PACK_NAME
        b = bytearray(p.read_bytes())
        b[len(b) // 2] ^= 0x01
        p.write_bytes(bytes(b))
        ok, msgs = self.check()
        self.assertFalse(ok)
        self.assertTrue(any("압축본이 manifest 와 다름" in m for m in msgs), msgs)

    def test_replaced_pack_with_other_valid_xz_fails(self):
        """sha256 을 manifest 도 같이 맞춰 놓아도 해제본이 원본 해시와 다르면 실패."""
        p = self.out / PK.PACK_NAME
        p.write_bytes(lzma.compress(b"other data", preset=6))
        man = json.loads((self.out / PK.MANIFEST_NAME).read_text(encoding="utf-8"))
        man["pack"]["sha256"], man["pack"]["bytes"] = PK.sha256_file(p), p.stat().st_size
        PK.write_manifest(self.out / PK.MANIFEST_NAME, man)
        ok, msgs = self.check(with_db=False)
        self.assertFalse(ok)
        self.assertTrue(any("원본 sha256 과 다름" in m for m in msgs), msgs)

    def test_truncated_pack_fails(self):
        p = self.out / PK.PACK_NAME
        p.write_bytes(p.read_bytes()[:-10])
        ok, _ = self.check()
        self.assertFalse(ok)

    def test_changed_license_file_fails(self):
        (self.lic / "CHANGES.txt").write_text("changes edited\n", encoding="utf-8")
        ok, msgs = self.check()
        self.assertFalse(ok)
        self.assertTrue(any("licenses 해시" in m and "CHANGES.txt" in m for m in msgs), msgs)

    def test_added_or_removed_license_file_fails(self):
        (self.lic / "NEW.txt").write_text("x", encoding="utf-8")
        ok, msgs = self.check()
        self.assertFalse(ok)
        (self.lic / "NEW.txt").unlink()
        (self.lic / "CHANGES.txt").unlink()
        ok, msgs = self.check()
        self.assertFalse(ok)

    def test_changed_lock_fails(self):
        self.lock.write_text('{"sources": [1]}\n', encoding="utf-8")
        ok, msgs = self.check()
        self.assertFalse(ok)
        self.assertTrue(any("잠금 해시" in m for m in msgs), msgs)

    def test_stale_pack_after_db_change_fails(self):
        con = sqlite3.connect(self.db)
        con.execute("UPDATE npcs SET name_ko='바뀜' WHERE id=1")
        con.commit()
        con.close()
        ok, msgs = self.check()
        self.assertFalse(ok)
        self.assertTrue(any("현재 local.sqlite 와 다름" in m for m in msgs), msgs)
        ok, _ = self.check(with_db=False)                                 # DB 없이도(배포 환경) 팩 자체는 일관
        self.assertTrue(ok)

    def test_missing_pack_or_manifest_fails(self):
        (self.out / PK.PACK_NAME).unlink()
        ok, _ = self.check()
        self.assertFalse(ok)
        (self.out / PK.MANIFEST_NAME).unlink()
        ok, msgs = self.check()
        self.assertFalse(ok)
        self.assertTrue(any("manifest 없음" in m for m in msgs), msgs)

    def test_manifest_missing_subkey_is_a_clean_failure(self):
        base = json.loads((self.out / PK.MANIFEST_NAME).read_text(encoding="utf-8"))
        for top, key in (("db", "sha256"), ("db", "bytes"), ("pack", "sha256"), ("pack", "bytes"), ("pack", "file")):
            man = json.loads(json.dumps(base))
            del man[top][key]
            PK.write_manifest(self.out / PK.MANIFEST_NAME, man)
            ok, msgs = self.check()                                   # KeyError 로 죽지 않는다
            self.assertFalse(ok, (top, key))
            self.assertTrue(any(f"{top}.{key}" in m for m in msgs), msgs)
        for bad in ({"db": "x"}, {"licenses": [{"file": "a"}]}, {"licenses": "x"}, {"sources_lock_sha256": 1}):
            man = dict(base, **bad)
            PK.write_manifest(self.out / PK.MANIFEST_NAME, man)
            ok, _ = self.check()
            self.assertFalse(ok, bad)
        (self.out / PK.MANIFEST_NAME).write_text("[1]", encoding="utf-8")
        ok, _ = self.check()
        self.assertFalse(ok)

    def test_manifest_missing_field_fails(self):
        man = json.loads((self.out / PK.MANIFEST_NAME).read_text(encoding="utf-8"))
        del man["licenses"]
        PK.write_manifest(self.out / PK.MANIFEST_NAME, man)
        ok, msgs = self.check()
        self.assertFalse(ok)
        self.assertTrue(any("licenses" in m for m in msgs), msgs)

    def test_cmd_check_includes_pack_only_when_asked(self):
        raw = self.dir / "raw"
        lock = B.LOCK_PATH
        _, base = B.cmd_check(raw, self.db, self.lic, lock)
        self.assertFalse(any("데이터 팩" in m for m in base))
        (self.lic / "CHANGES.txt").write_text("edited\n", encoding="utf-8")
        ok, msgs = B.cmd_check(raw, self.db, self.lic, lock, pack_dir=self.out)
        self.assertFalse(ok)
        self.assertTrue(any("데이터 팩" in m for m in msgs), msgs)


class TestPrivacy(PackBase):
    def test_clean_db_has_no_hits(self):
        self.assertEqual(PK.audit_privacy(self.db), [])

    def test_windows_path_refused(self):
        make_db(self.db, extra_text="C:\\Users\\someone\\x")
        with self.assertRaises(PK.PackError) as cm:
            self.pack()
        self.assertIn("개인 정보", str(cm.exception))
        self.assertFalse((self.out / PK.PACK_NAME).exists())

    def test_game_paths_and_email_refused(self):
        for bad in ("WTF/Account/123", "x SavedVariables y", "Interface\\AddOns\\Foo", "a.b@example.com",
                    "D:\\Games\\x", "c:\\temp", "see E:\\a", "/home/someone/x", "/Users/someone/x"):
            make_db(self.db, extra_text=bad)
            self.assertTrue(PK.audit_privacy(self.db), bad)

    def test_url_and_version_at_signs_are_not_flagged(self):
        make_db(self.db, extra_text="https://example.com/a/b foreverdb@2026.12.03.70 |cff00ff00:|r 3:30 a:b Note:\\x")
        self.assertEqual(PK.audit_privacy(self.db), [])

    def test_forbid_term(self):
        make_db(self.db, extra_text="캐릭터이름홍")
        self.assertEqual(PK.audit_privacy(self.db), [])
        hits = PK.audit_privacy(self.db, ["캐릭터이름홍"])
        self.assertTrue(hits)
        self.assertNotIn("캐릭터이름홍", " ".join(hits))                   # 보고에 금지 문자열을 되풀이하지 않는다
        with self.assertRaises(PK.PackError):
            self.pack(forbid=["캐릭터이름홍"])


if __name__ == "__main__":
    unittest.main()
