"""제품 버전(서비스·대시보드·애드온·휠)이 한 값으로 일치하는지 본다. 하나라도 어긋나면 실패한다.

    python -X utf8 -m unittest tools.test_version_sync        (저장소 루트에서)

단일 원천은 `wask.__version__` 이다. 이 시험은 그 값과 애드온 TOC 두 개, `Core/Core.lua` 의 `A.VERSION`, `Core/BuildInfo.lua`(TOC 해시)와 랜딩, README 상태 배지,
서비스 `VERSION`(대시보드 하단 줄), 휠 메타데이터의 출처를 대조한다. 올릴 때는 `python -X utf8 tools/bump_version.py <새 버전>`.
"""
from __future__ import annotations

import contextlib
import dataclasses
import inspect
import io
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(REPO / "tools" / "wowf_ask"))
import bump_version as bv  # noqa: E402
import wask  # noqa: E402
import wask.service as sv  # noqa: E402

NUM = re.compile(r"^\d+\.\d+\.\d+$")


def toc_version(path: Path) -> str:
    m = re.search(r"^## Version:\s*(\S+)\s*$", path.read_text(encoding="utf-8"), re.M)
    return m.group(1) if m else ""


class VersionSyncTest(unittest.TestCase):
    def test_source_is_plain_triple(self):
        self.assertRegex(wask.__version__, NUM)

    def test_service_version_is_the_source_not_a_copy(self):
        self.assertIs(sv.VERSION, wask.__version__)
        src = (REPO / "tools" / "wowf_ask" / "wask" / "service.py").read_text(encoding="utf-8")
        self.assertEqual(len(re.findall(r"^VERSION\s*=", src, re.M)), 1, "VERSION 대입은 한 곳")
        self.assertIsNotNone(re.search(r"^VERSION = __version__", src, re.M))
        self.assertIsNone(re.search(r"^VERSION\s*=\s*[\"']", src, re.M), "서비스에 버전 글자를 적지 않는다")

    def test_state_and_service_info_use_service_version(self):
        src = inspect.getsource(sv.AskService)
        self.assertIn('"version": VERSION', src, "/api/state 의 version")
        self.assertIn("version=VERSION", (REPO / "tools" / "wowf_ask" / "wask" / "service.py").read_text(encoding="utf-8"), "service.json 의 version")

    def test_addon_toc_core_and_devtools_match(self):
        want = wask.__version__
        self.assertEqual(toc_version(REPO / "dev" / "WowAsk" / "WowAsk.toc"), want, "애드온 TOC")
        self.assertEqual(toc_version(REPO / "dev" / "WowAskDevTools" / "WowAskDevTools.toc"), want, "개발 도구 TOC(꼬리 없이 같은 숫자)")
        core = (REPO / "dev" / "WowAsk" / "Core" / "Core.lua").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r'^A\.VERSION = "([^"]+)"', core, re.M), [want], "Core.lua A.VERSION")

    def test_wheel_version_comes_from_the_source_file(self):
        py = (REPO / "pyproject.toml").read_text(encoding="utf-8")
        self.assertRegex(py, r'(?m)^dynamic = \["version"\]')
        self.assertRegex(py, r'(?m)^path = "tools/wowf_ask/wask/__init__\.py"')
        self.assertNotRegex(py, r'(?m)^version\s*=', "pyproject 에 버전을 따로 적지 않는다")

    def test_bump_tool_check_passes(self):
        self.assertEqual(bv.check(), [])

    def test_bump_tool_covers_every_version_holder(self):
        labels = {t.label for t in bv.TARGETS}
        self.assertEqual(labels, {"wask.__version__", "애드온 TOC", "애드온 A.VERSION", "개발 도구 TOC", "README 상태", "README.en 상태"})


class BumpToolTest(unittest.TestCase):
    """도구를 임시 사본에 돌린다(저장소 파일은 건드리지 않는다)."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.targets = []
        for t in bv.TARGETS:
            dst = self.tmp / t.path.relative_to(bv.REPO)
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(t.path, dst)
            self.targets.append(dataclasses.replace(t, path=dst))
        self._saved = (bv.TARGETS, bv.REPO, bv.FOLLOW)
        bv.TARGETS, bv.REPO, bv.FOLLOW = tuple(self.targets), self.tmp, ()    # 원천을 따르는 곳의 검사는 VersionSyncTest 가 저장소 파일로 본다
        self.addCleanup(self._restore)

    def _restore(self):
        bv.TARGETS, bv.REPO, bv.FOLLOW = self._saved

    def test_plan_touches_every_holder_and_only_the_number(self):
        ch = bv.plan("9.8.7")
        self.assertEqual(len(ch), len(self.targets))
        for path, (old, new) in ch.items():
            self.assertEqual(new.count("9.8.7"), 1, path)
            self.assertEqual(new.replace("9.8.7", wask.__version__), old, path)

    def test_plan_skips_files_already_at_the_value(self):
        self.assertEqual(bv.plan(wask.__version__), {})

    def test_one_holder_out_of_step_is_reported(self):
        toc = next(t.path for t in self.targets if t.label == "애드온 TOC")
        toc.write_text(toc.read_text(encoding="utf-8").replace(f"## Version: {wask.__version__}", "## Version: 0.0.1"), encoding="utf-8")
        probs = bv.check()
        self.assertTrue(any(p.startswith("애드온 TOC") for p in probs), probs)

    def test_dev_suffix_is_reported(self):
        toc = next(t.path for t in self.targets if t.label == "개발 도구 TOC")
        toc.write_text(toc.read_text(encoding="utf-8").replace(f"## Version: {wask.__version__}", f"## Version: {wask.__version__}-dev"), encoding="utf-8")
        self.assertTrue(any(p.startswith("개발 도구 TOC") for p in bv.check()))

    def test_lower_version_refused_without_force(self):
        quiet = io.StringIO()
        with contextlib.redirect_stdout(quiet), contextlib.redirect_stderr(quiet):
            with self.assertRaises(SystemExit):
                bv.main(["0.0.1", "--dry-run"])
            self.assertEqual(bv.main([wask.__version__.rsplit(".", 1)[0] + ".99", "--dry-run"]), 0)

    def test_dry_run_writes_nothing(self):
        before = {t.path: t.path.read_bytes() for t in self.targets}
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(bv.main(["9.8.7", "--dry-run"]), 0)
        self.assertEqual({t.path: t.path.read_bytes() for t in self.targets}, before)


if __name__ == "__main__":
    unittest.main()
