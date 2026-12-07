"""CurseForge 용 zip 검사와 업로드 요청 시험(docs/37 2·3절). 네트워크 호출 없음.

    python -X utf8 -m unittest tools.test_addon_zip
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "wowf_db"))
import build_addon_zip as bz  # noqa: E402
import curseforge_upload as cu  # noqa: E402

SIZE_MAX = 3_000_000                 # 약 2.6MB 가 기준(글꼴 포함). 여유를 두고 상한
BANNED_SUFFIXES = {".py", ".pyc", ".exe", ".dll", ".bat", ".cmd", ".ps1", ".sh", ".so", ".dylib", ".jar", ".vbs", ".msi"}
TEXT_SUFFIXES = {".lua", ".toc", ".txt", ".md", ".xml", ".json"}
PERSONAL = [
    re.compile(r"[A-Za-z]:[\\/]+Users[\\/]+", re.I),          # Windows 사용자 홈
    re.compile(r"/(?:home|Users)/[A-Za-z0-9._-]+/"),          # 유닉스 홈
    re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),   # 이메일 주소
    re.compile(r"WTF[\\/]+Account[\\/]+[^\\/<\s]+[\\/]"),     # 계정 폴더 이름이 든 WTF 경로
]
TOKENS = [
    re.compile(r"pypi-[A-Za-z0-9_-]{16,}"),                    # PyPI 토큰
    re.compile(r"gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{20,}"),   # GitHub 토큰
    re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I),   # UUID 모양(CurseForge 토큰 형식 후보)
    re.compile(r"X-Api-Token|CF_API_KEY|BEGIN [A-Z ]*PRIVATE KEY"),
]


def zip_violations(names) -> list[str]:
    """zip 항목 이름 규칙 위반(시험과 변이 시험이 같이 쓴다)."""
    bad = []
    for n in names:
        parts = n.split("/")
        if "tests" in parts or "__pycache__" in parts or parts[-1] == "README.md":
            bad.append(n)
        elif Path(n).suffix.lower() in BANNED_SUFFIXES:
            bad.append(n)
        elif any(x in n for x in ("Slot", "-dev", "DevTools", "WowAskDev", "WowfAskData")):
            bad.append(n)
    return bad


def copy_tracked(dst_root: Path) -> tuple[Path, set]:
    """추적 파일만 임시 폴더의 WowAsk/ 로 복사한다(변이 시험용). (폴더, 추적 목록)"""
    tracked = bz.tracked_files()
    dst = dst_root / "WowAsk"
    for rel in tracked:
        d = dst / rel
        d.parent.mkdir(parents=True, exist_ok=True)
        d.write_bytes((bz.ADDON / rel).read_bytes())
    return dst, set(tracked)


# 공개해도 된다고 사용자가 정한 값(zip 안 경로, 값의 sha256). 값은 저장소 시험에 쓰지 않는다.
ALLOWED_PUBLIC = {("WowAsk/Core/Info.lua", "6848cfbb6d778a6723cfdee8717cf45db707921ca9e0c80b606f0cd3dea97561")}   # 정보 탭 개발자 연락처


class ZipTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(dir=os.environ.get("WASK_TEST_TMP") or None)
        cls.path = bz.build(Path(cls.tmp.name))
        cls.z = zipfile.ZipFile(cls.path)
        cls.names = cls.z.namelist()

    @classmethod
    def tearDownClass(cls):
        cls.z.close()
        cls.tmp.cleanup()

    def test_single_top_folder_and_toc(self):
        self.assertEqual({n.split("/", 1)[0] for n in self.names}, {"WowAsk"})
        self.assertIn("WowAsk/WowAsk.toc", self.names)
        self.assertFalse([n for n in self.names if n.endswith("/")], "디렉터리 항목 없이 파일만")

    def test_toc_files_present(self):
        toc = self.z.read("WowAsk/WowAsk.toc").decode("utf-8")
        files = bz.toc_files(toc)
        self.assertGreater(len(files), 30)
        for f in files:
            self.assertIn(f"WowAsk/{f}", self.names)

    def test_excluded(self):
        self.assertEqual(zip_violations(self.names), [])

    def test_same_as_source_minus_exclusions(self):
        """원본에서 제외 규칙만 빠진다: 조용히 빠지는 파일이 없다."""
        src = {f"WowAsk/{p.relative_to(bz.ADDON).as_posix()}" for p in bz.ADDON.rglob("*") if p.is_file()
               and "tests" not in p.relative_to(bz.ADDON).parts and "__pycache__" not in p.parts
               and p.name != "README.md" and p.suffix not in (".py", ".pyc")}
        self.assertEqual(set(self.names) - {"WowAsk/LICENSE.txt"}, src)

    def test_size(self):
        self.assertLessEqual(self.path.stat().st_size, SIZE_MAX)

    def test_license_and_font_notices(self):
        lic = self.z.read("WowAsk/LICENSE.txt").decode("utf-8")
        self.assertIn("GNU GENERAL PUBLIC LICENSE", lic)
        self.assertIn("Version 3, 29 June 2007", lic)
        self.assertEqual(lic.encode("utf-8"), bz.LICENSE.read_bytes())
        self.assertIn("WowAsk/Fonts/OFL.txt", self.names)
        self.assertIn("WowAsk/Fonts/NOTICE.txt", self.names)
        self.assertIn("SIL OPEN FONT LICENSE", self.z.read("WowAsk/Fonts/OFL.txt").decode("utf-8").upper())

    def _texts(self):
        for n in self.names:
            if Path(n).suffix.lower() in TEXT_SUFFIXES:
                yield n, self.z.read(n).decode("utf-8").replace("\r", "")

    def test_no_personal_patterns(self):
        """허용 목록(값이 아니라 sha256): 정보 탭의 개발자 연락처는 사용자가 공개해도 된다고 정한 값이다(docs/11 41절).
        그 밖의 이메일, 홈 경로, 계정 폴더 경로는 0건. 허용한 값이 바뀌면 시험이 실패한다(조용히 넓어지지 않는다)."""
        for n, s in self._texts():
            for rx in PERSONAL:
                for m in rx.finditer(s):
                    h = hashlib.sha256(m.group(0).encode("utf-8")).hexdigest()
                    self.assertIn((n, h), ALLOWED_PUBLIC, f"{n}: 허용 목록에 없는 개인정보 형태")

    def test_no_tokens(self):
        for n, s in self._texts():
            for rx in TOKENS:
                m = rx.search(s)
                self.assertIsNone(m, f"{n}: 토큰 모양")

    def test_no_forbidden_values(self):
        import forbidden
        fb = forbidden.load()
        self.assertTrue(fb, "금지 값 목록이 비어 있다")
        for n, s in self._texts():
            self.assertEqual(fb.count(s), 0, n)

    def test_toc_meta(self):
        m = bz.meta()
        self.assertEqual(m["interface"], "16001")
        self.assertEqual(m["game_version"], 17053)
        self.assertGreater(m["project_id"], 0)
        self.assertEqual(self.path.name, f"WowAsk-{m['version']}.zip")

    def test_reproducible(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("WASK_TEST_TMP") or None) as d:
            again = bz.build(Path(d))
            self.assertEqual(hashlib.sha256(again.read_bytes()).hexdigest(), hashlib.sha256(self.path.read_bytes()).hexdigest())

    def test_unknown_interface_fails(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("WASK_TEST_TMP") or None) as d:
            fake = Path(d) / "WowAsk"
            fake.mkdir()
            (fake / "WowAsk.toc").write_text("## Interface: 99999\n## Version: 0.0.1\n## X-Curse-Project-ID: 1\n", encoding="utf-8")
            with self.assertRaises(bz.BuildError):
                bz.meta(fake)


class ZipMutationTest(unittest.TestCase):
    """입력 규칙이 실제로 막는지: 추적하지 않는 파일, 링크, 허용하지 않는 형식, 제외 규칙 삭제, 시각이 다른 재빌드."""

    def setUp(self):
        self.t = tempfile.TemporaryDirectory(dir=os.environ.get("WASK_TEST_TMP") or None)
        self.root = Path(self.t.name)
        self.addon, self.tracked = copy_tracked(self.root / "src")

    def tearDown(self):
        for p in self.addon.rglob("*"):
            if bz._is_link(p):
                os.rmdir(p) if os.name == "nt" else os.unlink(p)
        self.t.cleanup()

    def test_copy_builds(self):
        self.assertEqual(zip_violations(zipfile.ZipFile(bz.build(self.root / "o", self.addon, self.tracked)).namelist()), [])

    def test_untracked_file_fails(self):
        (self.addon / "Media" / "Thumbs.db").write_bytes(b"x")
        with self.assertRaises(bz.BuildError):
            bz.build(self.root / "o", self.addon, self.tracked)
        (self.addon / "Media" / "Thumbs.db").unlink()
        (self.addon / "Media" / "extra.tga").write_bytes(b"x")     # 허용 형식이어도 추적하지 않으면 실패
        with self.assertRaises(bz.BuildError):
            bz.build(self.root / "o", self.addon, self.tracked)

    def test_disallowed_suffix_fails_even_if_tracked(self):
        (self.addon / "Media" / "tool.exe").write_bytes(b"MZ")
        with self.assertRaises(bz.BuildError):
            bz.build(self.root / "o", self.addon, self.tracked | {"Media/tool.exe"})

    def test_link_fails(self):
        other = self.root / "other"
        other.mkdir()
        (other / "a.lua").write_text("x", encoding="utf-8")
        link = self.addon / "Media" / "linked"
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(str(other), str(link))
        else:
            os.symlink(other, link, target_is_directory=True)
        with self.assertRaises(bz.BuildError):
            bz.build(self.root / "o", self.addon, self.tracked | {"Media/linked/a.lua"})

    def test_removing_tests_rule_is_caught(self):
        (self.addon / "tests").mkdir(exist_ok=True)
        (self.addon / "tests" / "fixture.lua").write_text("-- x", encoding="utf-8")
        tracked = self.tracked | {"tests/fixture.lua"}
        saved = bz.EXCLUDE_DIRS
        try:
            bz.EXCLUDE_DIRS = {"__pycache__"}           # 변이: tests 제외 규칙을 지운다
            names = zipfile.ZipFile(bz.build(self.root / "o", self.addon, tracked)).namelist()
        finally:
            bz.EXCLUDE_DIRS = saved
        self.assertIn("WowAsk/tests/fixture.lua", zip_violations(names))
        names = zipfile.ZipFile(bz.build(self.root / "o2", self.addon, tracked)).namelist()
        self.assertEqual(zip_violations(names), [])

    def test_reproducible_across_mtimes(self):
        a = hashlib.sha256(bz.build(self.root / "a", self.addon, self.tracked).read_bytes()).hexdigest()
        for p in self.addon.rglob("*"):
            if p.is_file():
                os.utime(p, (1_000_000_000, 1_000_000_000))      # 원본 시각을 바꿔도
        b = hashlib.sha256(bz.build(self.root / "b", self.addon, self.tracked).read_bytes()).hexdigest()
        self.assertEqual(a, b)
        with zipfile.ZipFile(self.root / "b" / f"WowAsk-{bz.meta(self.addon)['version']}.zip") as z:
            self.assertEqual({i.date_time for i in z.infolist()}, {bz.FIXED_TIME})


class UploadPlanTest(unittest.TestCase):
    def test_tag_rules(self):
        cu.check_tag("v0.0.1", "0.0.1")
        cu.check_tag("v0.0.1-beta.2", "0.0.1")
        cu.check_tag("v0.0.1-alpha", "0.0.1")
        for bad in ("0.0.1", "v0.0.2", "v0.0.1-rc1", "v0.0.1beta", ""):
            with self.assertRaises(cu.UploadError, msg=bad):
                cu.check_tag(bad, "0.0.1")

    def test_release_type(self):
        self.assertEqual(cu.release_type("v0.0.1-beta"), "beta")
        self.assertEqual(cu.release_type("v0.0.1-alpha.3"), "alpha")
        self.assertEqual(cu.release_type("v0.0.1"), "release")
        self.assertEqual(cu.release_type("v0.0.1-beta.2"), "beta")
        self.assertEqual(cu.release_type("v0.0.1-alpha"), "alpha")
        self.assertEqual(cu.release_type(None), "alpha")
        self.assertEqual(cu.release_type(""), "alpha")
        self.assertEqual(cu.release_type("v0.0.1-rc1"), "alpha")
        self.assertEqual(cu.release_type("v0.0.1-rc1-beta"), "alpha")

    def test_plan_dry_run(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("WASK_TEST_TMP") or None) as d:
            z = bz.build(Path(d))
            ver = bz.meta()["version"]
            p = cu.plan(z, f"v{ver}-beta", "First beta.")
            self.assertEqual(p["url"], f"https://wow.curseforge.com/api/projects/{bz.meta()['project_id']}/upload-file")
            self.assertEqual(p["metadata"], {"changelog": "First beta.", "changelogType": "markdown",
                                             "displayName": f"WowAsk {ver}-beta", "releaseType": "beta", "gameVersions": [17053]})
            self.assertEqual(cu.plan(z, None, "")["metadata"]["changelog"], cu.DEFAULT_CHANGELOG)
            with self.assertRaises(cu.UploadError):
                cu.plan(z, "v9.9.9", "")

    def test_multipart_shape(self):
        body, ctype = cu.multipart(json.dumps({"a": 1}), "WowAsk-0.0.1.zip", b"PK\x03\x04")
        b = ctype.split("boundary=", 1)[1]
        self.assertTrue(body.startswith(f"--{b}\r\n".encode()))
        self.assertTrue(body.endswith(f"--{b}--\r\n".encode()))
        self.assertIn(b'name="metadata"', body)
        self.assertIn(b'name="file"; filename="WowAsk-0.0.1.zip"', body)

    def test_main_dry_run_needs_no_token_and_prints_none(self):
        import contextlib
        import io
        import os
        with tempfile.TemporaryDirectory(dir=os.environ.get("WASK_TEST_TMP") or None) as d:
            z = bz.build(Path(d))
            old = os.environ.pop("CF_API_KEY", None)
            os.environ["CF_API_KEY"] = "sentinel-token-value"
            try:
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = cu.main(["--zip", str(z), "--dry-run"])
            finally:
                os.environ.pop("CF_API_KEY", None)
                if old is not None:
                    os.environ["CF_API_KEY"] = old
            self.assertEqual(rc, 0)
            self.assertNotIn("sentinel-token-value", buf.getvalue())
            self.assertIn("dry-run", buf.getvalue())


class WorkflowTest(unittest.TestCase):
    """워크플로 파일의 정적 규칙(문법 검사 도구가 없는 곳에서도 도는 최소 검사)."""

    WF = HERE.parent / ".github" / "workflows" / "curseforge.yml"

    def setUp(self):
        self.s = self.WF.read_text(encoding="utf-8")

    def test_triggers_and_permissions(self):
        self.assertIn('tags: ["v*"]', self.s)
        self.assertIn("workflow_dispatch:", self.s)
        self.assertRegex(self.s, r"dry_run:\s*\n(?:\s+.*\n)*?\s+default: true")
        self.assertRegex(self.s, r"(?m)^permissions:\n  contents: read\n")
        self.assertNotIn("write", re.sub(r"#.*", "", self.s.split("jobs:", 1)[1]).replace("::add-mask::", ""))

    def test_actions_pinned_by_sha(self):
        uses = re.findall(r"uses:\s*(\S+)", self.s)
        self.assertTrue(uses)
        for u in uses:
            self.assertRegex(u, r"^[\w.-]+/[\w.-]+@[0-9a-f]{40}$", u)

    def test_secret_only_in_upload_step(self):
        self.assertEqual(self.s.count("secrets.CF_API_KEY"), 1)
        self.assertIn("::add-mask::", self.s)
        self.assertNotRegex(self.s, r"echo\s+\"?\$\{?CF_API_KEY")
        self.assertNotIn("set -x", self.s)
        package, upload = self.s.split("\n  upload:\n", 1)
        self.assertNotIn("secrets.", package, "빌드·검사 작업에는 비밀이 없다")
        self.assertIn("secrets.CF_API_KEY", upload)

    def test_upload_job_guarded(self):
        upload = self.s.split("\n  upload:\n", 1)[1]
        self.assertIn("    needs: package\n", upload)
        self.assertIn("    environment: curseforge\n", upload)
        cond = re.search(r"(?m)^    if: (.+)$", upload).group(1)
        self.assertEqual(cond, "(github.event_name == 'push' && startsWith(github.ref, 'refs/tags/v')) || "
                               "(github.event_name == 'workflow_dispatch' && inputs.dry_run == false && github.ref == 'refs/heads/main')")
        self.assertNotIn("env.UPLOAD", self.s)
        self.assertIn('if [ "$got" != "$WANT" ]', upload, "올리는 zip 은 검사한 zip 과 같은 바이트")

    def test_checkout_without_persisted_credentials(self):
        n_checkout = len(re.findall(r"uses: actions/checkout@", self.s))
        self.assertGreaterEqual(n_checkout, 2)
        self.assertEqual(len(re.findall(r"uses: actions/checkout@\S+[^\n]*\n\s+with:\n\s+persist-credentials: false\n", self.s)), n_checkout)

    def test_changelog_excludes_signature(self):
        self.assertIn("%(contents:subject)", self.s)
        self.assertIn("%(contents:body)", self.s)
        self.assertNotRegex(self.s, r"%\(contents\)")


if __name__ == "__main__":
    unittest.main()
