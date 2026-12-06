"""애드온 로컬 배포와 정식·dev 공존 시험(docs/36c 14절). 게임 폴더는 쓰지 않고 임시 폴더만 쓴다.

    python -X utf8 -m unittest tools.test_addon_deploy
    (임시 루트는 환경 변수 WASK_TEST_TMP 가 있으면 그 아래)
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(REPO / "tools" / "wowf_ask"))
sys.path.insert(0, str(REPO / "dev" / "WowAsk" / "tests"))
import addon_deploy as ad  # noqa: E402
import wask.slots as slots  # noqa: E402
from test_addon_variants import load_core  # noqa: E402


def tmpdir():
    root = os.environ.get("WASK_TEST_TMP")
    if root:
        Path(root).mkdir(parents=True, exist_ok=True)
    return tempfile.TemporaryDirectory(dir=root)


class NamesTest(unittest.TestCase):
    def test_names_match_addon_core_and_slots(self):
        for variant in ("prod", "dev"):
            n = ad.names(variant)
            _, ns = load_core(n["folder"])
            self.assertEqual(ns.VARIANT, variant)
            self.assertEqual(n["global"], ns.GLOBAL)
            self.assertEqual(n["sv"], ns.SV)
            self.assertEqual(n["slot_prefix"], ns.SLOT_PREFIX)
            self.assertEqual(n["slot_data"], ns.SLOT_DATA)
            self.assertEqual(slots.slot_name(1, variant), ns.SLOT_PREFIX + "001")
            self.assertIn(f'{ns.SLOT_DATA}["001"]', slots.render_data(1, variant=variant))
            self.assertIn(f"\\AddOns\\{n['folder']}\\Media\\", slots.render_toc(1, variant))

    def test_dev_toc(self):
        src = (ad.SRC / "WowAsk.toc").read_text(encoding="utf-8") + "## X-Curse-Project-ID: 123\n"
        out = ad.make_toc(src, "dev")
        self.assertIn("## Title: Wow Ask (dev)\n", out)
        self.assertIn("## Title-koKR: 와스크 (dev)\n", out)
        self.assertIn("## SavedVariables: WowAskDevDB\n", out)
        self.assertIn("## IconTexture: Interface\\AddOns\\WowAsk-dev\\Media\\wask-icon\n", out)
        self.assertNotIn("X-Curse", out)
        self.assertNotIn("WowAskDB", out)
        body = lambda t: [ln for ln in t.splitlines() if ln and not ln.startswith("#")]  # noqa: E731
        self.assertEqual(body(out), body(src), "적재 파일 목록과 순서는 같다")
        self.assertEqual(ad.make_toc(src, "prod"), src)


class DeployTest(unittest.TestCase):
    def setUp(self):
        self.t = tmpdir()
        self.root = Path(self.t.name)
        self.addons = self.root / "Interface" / "AddOns"
        self.addons.mkdir(parents=True)

    def tearDown(self):
        for v in ("prod", "dev"):        # 링크를 먼저 지워 정리가 소스를 따라가지 않게 한다
            ad.remove(self.addons, v)
        self.t.cleanup()

    def test_dev_link(self):
        dst = ad.deploy_addon(self.addons, "dev", "link")
        self.assertEqual(dst.name, "WowAsk-dev")
        self.assertTrue((dst / "WowAsk-dev.toc").is_file())
        self.assertFalse((dst / "WowAsk.toc").exists())
        self.assertFalse((dst / "tests").exists())
        for sub in ("Core", "UI", "Media", "Fonts", "Locale"):
            self.assertTrue(ad.is_link(dst / sub), sub)
            self.assertTrue(ad.same_path(ad.link_target(dst / sub), ad.SRC / sub), sub)
        self.assertTrue((dst / "Core" / "Core.lua").is_file())
        ad.deploy_addon(self.addons, "dev", "link")      # 다시 실행해도 된다(이 스크립트가 만든 것)
        self.assertTrue((dst / "WowAsk-dev.toc").is_file())

    def test_prod_and_dev_side_by_side(self):
        p = ad.deploy_addon(self.addons, "prod", "link")
        d = ad.deploy_addon(self.addons, "dev", "link")
        self.assertTrue(ad.is_link(p) and ad.same_path(ad.link_target(p), ad.SRC))
        self.assertEqual((p / "WowAsk.toc").read_text(encoding="utf-8"), (ad.SRC / "WowAsk.toc").read_text(encoding="utf-8"))
        self.assertIn("WowAskDevDB", (d / "WowAsk-dev.toc").read_text(encoding="utf-8"))
        ps = ad.deploy_slots(self.addons, "prod", self.root / "slots-prod", "link")
        ds = ad.deploy_slots(self.addons, "dev", self.root / "slots-dev", "link")
        self.assertEqual((ps, ds), (256, 256))
        names = sorted(x.name for x in self.addons.iterdir())
        self.assertEqual(len(names), 2 + 512)
        self.assertEqual(len([x for x in names if x.startswith("WowAskSlot")]), 256)
        self.assertEqual(len([x for x in names if x.startswith("WowAskDevSlot")]), 256)
        self.assertIn('WowAskDevSlotData["007"]', (self.addons / "WowAskDevSlot007" / "Data.lua").read_text(encoding="utf-8"))
        self.assertIn('WowAskSlotData["007"]', (self.addons / "WowAskSlot007" / "Data.lua").read_text(encoding="utf-8"))
        self.assertEqual(ad.deploy_slots(self.addons, "dev", self.root / "slots-dev", "link"), 0, "다시 실행하면 새로 놓는 것이 없다")
        # dev 만 지우면 정식은 그대로, 소스도 그대로
        self.assertEqual(ad.remove(self.addons, "dev"), 257)
        left = sorted(x.name for x in self.addons.iterdir())
        self.assertEqual(len(left), 257)
        self.assertIn("WowAsk", left)
        self.assertTrue((ad.SRC / "Core" / "Core.lua").is_file())
        self.assertTrue((self.root / "slots-dev" / "WowAskDevSlot001" / "Data.lua").is_file())

    def test_refuses_foreign(self):
        (self.addons / "WowAsk-dev").mkdir()
        with self.assertRaises(ad.DeployError):
            ad.deploy_addon(self.addons, "dev", "link")
        other = self.root / "other"
        other.mkdir()
        ad.make_link(self.addons / "WowAsk", other)
        with self.assertRaises(ad.DeployError):
            ad.deploy_addon(self.addons, "prod", "link")
        self.assertEqual(ad.remove(self.addons, "dev"), 0, "이 스크립트가 만들지 않은 폴더는 지우지 않는다")
        self.assertTrue((self.addons / "WowAsk-dev").is_dir())
        ad.remove_link(self.addons / "WowAsk")

    def test_main_refuses_running_game(self):
        (self.root / "Wow.exe").write_bytes(b"")
        orig = ad.subprocess.run
        ad.subprocess.run = lambda *a, **k: type("R", (), {"stdout": "Wow.exe  1234 Console"})()
        try:
            if os.name == "nt":
                self.assertTrue(ad.game_running(self.addons))
                self.assertEqual(ad.main(["--variant", "dev", "--addons", str(self.addons), "--no-slots"]), 2)
                self.assertFalse((self.addons / "WowAsk-dev").exists())
        finally:
            ad.subprocess.run = orig


class CoexistMockTest(unittest.TestCase):
    """복사 배포한 정식·dev 를 한 mock 세계에 함께 로드해 이름이 겹치지 않음을 본다."""

    @classmethod
    def setUpClass(cls):
        from mock_wow import MockWoW, U
        cls.U = staticmethod(U)
        cls.t = tmpdir()
        root = Path(cls.t.name)
        addons = root / "AddOns"
        addons.mkdir()
        cls.prod = ad.deploy_addon(addons, "prod", "copy")
        cls.dev = ad.deploy_addon(addons, "dev", "copy")
        cls.m = MockWoW(str(cls.prod), str(root / "work"), extra_addons=[str(cls.dev), str(REPO / "dev" / "WowAskDevTools")])
        cls.m.boot()
        cls.m.slash("")                          # 두 변형의 창을 연다(창 프레임과 하위 프레임이 만들어진다)
        cls.m.mock.Slash("", "WOWASKDEV")
        cls.m.run_until(lambda m: False, max_sec=3)

    @classmethod
    def tearDownClass(cls):
        cls.t.cleanup()

    def gkeys(self):
        f = self.m.lua.eval("function() local t = {} for k in pairs(_G) do if type(k) == 'string' then t[#t+1] = k end end return t end")
        return {self.U(v) for v in f().values()}

    def test_no_lua_errors(self):
        self.assertEqual(self.m.lua_errors, [])

    def test_globals_and_saved_variables_separate(self):
        g = self.m.g
        self.assertIsNotNone(g.WowAsk)
        self.assertIsNotNone(g.WowAskDev)
        same = self.m.lua.eval("function(a, b) return rawequal(a, b) end")
        self.assertFalse(same(g.WowAsk, g.WowAskDev))
        self.assertEqual(self.U(g.WowAsk.ADDON), "WowAsk")
        self.assertEqual(self.U(g.WowAskDev.ADDON), "WowAsk-dev")
        self.assertIsNotNone(g.WowAskDB)
        self.assertIsNotNone(g.WowAskDevDB)
        self.assertFalse(same(g.WowAskDB, g.WowAskDevDB))

    def test_named_globals_disjoint(self):
        keys = self.gkeys()
        prod = {k for k in keys if k.startswith("WowAsk") and not k.startswith("WowAskDev")}
        dev = {k for k in keys if k.startswith("WowAskDev") and not k.startswith("WowAskDevTools")}
        self.assertIn("WowAskFrame", prod)
        self.assertIn("WowAskDevFrame", dev)
        suffix_p = {k[len("WowAsk"):] for k in prod}
        suffix_d = {k[len("WowAskDev"):] for k in dev}
        self.assertEqual(suffix_p, suffix_d, "두 변형이 같은 접미의 전역을 각자 만든다")

    def test_slash_commands(self):
        g = self.m.g
        self.assertIsNotNone(g.SlashCmdList["WOWASK"])
        self.assertIsNotNone(g.SlashCmdList["WOWASKDEV"])
        p = {self.U(g["SLASH_WOWASK%d" % i]) for i in range(1, 5)}
        d = {self.U(g["SLASH_WOWASKDEV%d" % i]) for i in range(1, 3)}
        self.assertEqual(d, {"/waskdev", "/wfd"})
        self.assertIn("/wask", p)
        self.assertFalse(p & d)

    def test_frames_marked_per_variant(self):
        lines = self.m.lines
        self.assertTrue(any(ln.startswith("WFA|1|") for ln in lines))
        self.assertTrue(any(ln.startswith("WFD|1|") for ln in lines))
        self.assertTrue(all(ln.startswith(("WFA|1|", "WFD|1|")) for ln in lines if "|1|" in ln[:6]))

    def test_slot_names(self):
        self.assertEqual(self.U(self.m.g.WowAsk.SlotName(1)), "WowAskSlot001")
        self.assertEqual(self.U(self.m.g.WowAskDev.SlotName(1)), "WowAskDevSlot001")

    def test_devtools_attaches_to_dev(self):
        """둘 다 있으면 개발 도구는 dev(WowAskDev)에 붙는다: dev 슬래시의 `npc` 는 개발 도구가 받고, 정식 슬래시의 `npc` 는 사용법 줄만."""
        self.assertIsNotNone(self.m.g.WowAskDevTools)
        n = len(self.m.chat)
        self.m.mock.Slash("npc", "WOWASKDEV")
        dev_out = self.m.chat[n:]
        self.assertTrue(any("NPC 이름 수집" in c for c in dev_out), dev_out)
        n = len(self.m.chat)
        self.m.slash("npc")
        prod_out = self.m.chat[n:]
        self.assertFalse(any("NPC 이름 수집" in c for c in prod_out), prod_out)
        self.assertTrue(any("사용법" in c for c in prod_out), prod_out)
        self.assertEqual(self.m.lua_errors, [])


if __name__ == "__main__":
    unittest.main()
