"""애드온 이름 파생 시험(docs/36c 14.1·14.2): Core.lua 가 애드온 폴더 이름으로 변형별 이름을 정한다.

    python -X utf8 -m unittest tools.test_addon_variants
"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

import lupa.lua51 as lua51

REPO = Path(__file__).resolve().parent.parent
ADDON = REPO / "dev" / "WowAsk"

EXPECT = {
    "WowAsk": {"VARIANT": "prod", "GLOBAL": "WowAsk", "SV": "WowAskDB", "SLOT_PREFIX": "WowAskSlot", "SLOT_DATA": "WowAskSlotData",
               "MARKER": "WFA|1|", "SLASH_KEY": "WOWASK", "NAME_TAG": "", "ADDON_PATH": "Interface\\AddOns\\WowAsk\\"},
    "WowAsk-dev": {"VARIANT": "dev", "GLOBAL": "WowAskDev", "SV": "WowAskDevDB", "SLOT_PREFIX": "WowAskDevSlot",
                   "SLOT_DATA": "WowAskDevSlotData", "MARKER": "WFD|1|", "SLASH_KEY": "WOWASKDEV", "NAME_TAG": " (dev)",
                   "ADDON_PATH": "Interface\\AddOns\\WowAsk-dev\\"},
}


def load_core(name: str):
    lua = lua51.LuaRuntime(unpack_returned_tuples=True)
    ns = lua.table()
    src = (ADDON / "Core" / "Core.lua").read_text(encoding="utf-8")
    lua.execute(src, name, ns)
    return lua, ns


class CoreVariantTest(unittest.TestCase):
    def test_names_from_folder(self):
        for name, exp in EXPECT.items():
            lua, ns = load_core(name)
            for k, v in exp.items():
                self.assertEqual(ns[k], v, f"{name} {k}")
            self.assertEqual(ns.ADDON, name)
            same = lua.eval("function(a, b) return rawequal(a, b) end")
            self.assertTrue(same(lua.globals()[exp["GLOBAL"]], ns), "공개 전역은 이름 공간 표 그 자체")
            self.assertEqual(ns.GName("Frame"), exp["GLOBAL"] + "Frame")

    def test_slash_commands_disjoint(self):
        _, p = load_core("WowAsk")
        _, d = load_core("WowAsk-dev")
        pc, dc = set(p.SLASH_CMDS.values()), set(d.SLASH_CMDS.values())
        self.assertIn("/wask", pc)
        self.assertEqual(dc, {"/waskdev", "/wfd"})
        self.assertFalse(pc & dc)

    def test_sources_have_no_literal_names(self):
        """이름은 Core.lua 한 곳에서 정한다: 다른 Lua 코드 줄(주석 제외)에 전역·저장 변수·표지 이름 글자가 없다.
        LicenseData.lua(생성 자료)의 전문 위치는 정식 폴더 기준 경로를 그대로 보인다(docs/36c 14.2)."""
        bad = re.compile(r'WowAsk|"WF[AD]\|')
        for p in sorted(ADDON.rglob("*.lua")):
            if p.parent.name == "Core" and p.name in ("Core.lua", "LicenseData.lua"):
                continue
            for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
                code = line.split("--", 1)[0]
                self.assertIsNone(bad.search(code), f"{p.relative_to(REPO)}:{i}: {line.strip()[:120]}")

    def test_name_tag_only_dev_and_never_hardcoded_elsewhere(self):
        """화면 이름 옆 (dev) 는 폴더 이름이 -dev 로 끝날 때만 Core.lua 한 곳에서 정한다. 정식 폴더(WowAsk)는 빈 글이고, 다른 파일은 글자를 쓰지 않고 A.NAME_TAG 를 쓴다."""
        for name, tag in (("WowAsk", ""), ("WowAsk-dev", " (dev)"), ("WowAsk-devx", ""), ("wowask-dev", " (dev)"), ("Dev", "")):
            _, ns = load_core(name)
            self.assertEqual(ns.NAME_TAG, tag, name)
        for p in sorted(ADDON.rglob("*.lua")):
            rel = p.relative_to(ADDON).as_posix()
            if rel.startswith("tests/") or rel == "Core/Core.lua":
                continue
            for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
                self.assertNotIn("(dev)", line.split("--", 1)[0], f"{rel}:{i}: 글자로 쓰지 않는다(A.NAME_TAG)")
        self.assertEqual(sum(1 for p in ADDON.rglob("*.lua") if "tests" not in p.parts and "NAME_TAG" in p.read_text(encoding="utf-8")), 5)   # Core, Window, Launcher, InfoTab, Popup

    def test_every_file_uses_namespace(self):
        toc = (ADDON / "WowAsk.toc").read_text(encoding="utf-8")
        files = [ln.strip().replace("\\", "/") for ln in toc.splitlines() if ln.strip() and not ln.startswith("#")]
        for f in files:
            src = (ADDON / f).read_text(encoding="utf-8")
            self.assertRegex(src, r"(?m)^local (?:_|ADDON), A = \.\.\.$", f)


if __name__ == "__main__":
    unittest.main()
