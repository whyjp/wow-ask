"""export_lua.py 시험: 합성 SQLite 만 쓴다(실제 DB 불필요). lupa 가 있으면 생성 Lua 를 WoW 와 같은 꼴로 로드해 조회한다.

    python -X utf8 -m unittest tools/wowf_db/test_export_lua.py
"""
from __future__ import annotations

import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import build as B  # noqa: E402
import export_lua as X  # noqa: E402

try:
    import lupa.lua51 as lua51  # type: ignore
except ImportError:  # pragma: no cover
    lua51 = None

OPENMAP = [(1411, 14, "Durotar", "듀로타", 1, 10, "Horde", "x", "openmap@0c8c812"),
           (1429, 12, "Elwynn Forest", "엘윈 숲", 1, 10, "Alliance", "x", "openmap@0c8c812"),
           (1413, 17, "The Barrens", "불모의 땅", 10, 25, None, None, "openmap@0c8c812")]
LEATRIX = [(1411, 14, "Durotar", "듀로타", 2, 11, None, None, "leatrix@1.60.39"),
           (9999, None, "Leatrix Only", None, 5, 6, None, None, "leatrix@1.60.39")]


def make_db(path: Path, extra=()) -> Path:
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT)")
    con.executemany("INSERT INTO meta VALUES(?,?)", [("build", "1.60.1.71139"), ("wago_build", "1.60.1.71139"),
                                                     ("generated_at", "2026-12-03T00:00:00")])
    con.execute("CREATE TABLE zone_levels(ui_map_id INT, area_id INT, name_en TEXT, name_ko TEXT, level_min INT, "
                "level_max INT, faction TEXT, faction_basis TEXT, source TEXT, PRIMARY KEY(ui_map_id, source))")
    con.executemany("INSERT INTO zone_levels VALUES(?,?,?,?,?,?,?,?,?)", OPENMAP + LEATRIX + list(extra))
    con.commit()
    con.close()
    return path


def load_pack(pack_dir: Path, preset: str = ""):
    """TOC 순서대로 각 파일을 loadstring(src)(addonName, T) 로 실행(WoW 의 애드온 파일 로드와 같은 꼴)."""
    lua = lua51.LuaRuntime(unpack_returned_tuples=True)
    if preset:
        lua.execute(preset)
    toc = next(pack_dir.glob("*.toc"))
    files = [ln.strip() for ln in toc.read_text(encoding="utf-8").splitlines()
             if ln.strip() and not ln.startswith("##")]
    run = lua.eval("function(src, name, T) local f, e = loadstring(src, name); if not f then error(e) end; "
                   "f(name, T) end")
    T = lua.table()
    for f in files:
        run((pack_dir / f).read_text(encoding="utf-8"), toc.stem, T)
    return lua, T


class TestSerialize(unittest.TestCase):
    def test_lua_value_nested_and_escape(self):
        self.assertEqual(X.lua_row([1, None, "a\"b", [2, [3]], None]), '{1,nil,"a\\"b",{2,{3}}}')
        self.assertEqual(X.lua_value({"k": [1]}), '{["k"]={1}}')
        self.assertEqual(X.lua_key(5), "[5]")
        self.assertEqual(X.lua_key("듀로타"), '["듀로타"]')

    def test_chunk_split_by_constants(self):
        rows = [(i, [i * 10, f"n{i}"]) for i in range(1, 101)]
        with mock.patch.object(B, "MAX_CONSTANTS_PER_FILE", 30):
            files = X.chunk_rows("zz", rows, "-- h\n")
        self.assertGreater(len(files), 1)
        self.assertEqual([f for f, _ in files][:2], ["Data_zz1.lua", "Data_zz2.lua"])
        body = "".join(t for _, t in files)
        self.assertEqual(sum(body.count(f"[{i}]=") for i in range(1, 101)), 100)


class TestPack(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wowf_export_"))
        self.db = make_db(self.tmp / "t.sqlite")
        self.out = self.tmp / "addon_pack"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _pack(self, db=None):
        return X.cmd_pack(db or self.db, self.out, ["zones"], log=lambda *_: None)[0]

    def test_only_openmap_rows_and_license(self):
        r = self._pack()
        d = Path(r["dir"])
        self.assertEqual(r["rows"], {"zl": 3})
        data = (d / "Data_zl1.lua").read_text(encoding="utf-8")
        self.assertNotIn("[9999]", data)          # Leatrix 전용 지도
        self.assertIn("[1411]={1,10}", data)      # OpenMap 값(Leatrix 2~11 아님)
        self.assertNotIn("듀로타", data)          # 이름은 C_Map 으로 얻으므로 싣지 않는다
        self.assertNotIn("leatrix", data.lower())
        self.assertTrue((d / "Licenses" / "OpenMap-MIT.txt").is_file())
        toc = (d / "WowfAskDataZones.toc").read_text(encoding="utf-8")
        self.assertIn("## LoadOnDemand: 1", toc)
        self.assertIn(f"## X-WowfAsk-BuildId: {r['build_id']}", toc)
        self.assertTrue(toc.rstrip().endswith("Data.lua"))   # 로더가 마지막

    def test_build_id_deterministic_and_content_bound(self):
        a = self._pack()["build_id"]
        b = self._pack()["build_id"]
        self.assertEqual(a, b)
        db2 = make_db(self.tmp / "t2.sqlite", extra=[(1417, 45, "Arathi", None, 30, 40, None, None, "openmap@0c8c812")])
        self.assertNotEqual(a, self._pack(db2)["build_id"])
        db3 = make_db(self.tmp / "t3.sqlite", extra=[(8888, None, "L", None, 1, 2, None, None, "leatrix@1.60.39")])
        self.assertEqual(a, self._pack(db3)["build_id"])   # 빠지는 Leatrix 행은 ID 에 영향이 없다

    def test_refuses_dev_and_game_dirs(self):
        with self.assertRaises(X.ExportError):
            X._safe_out(X.REPO_ROOT / "dev" / "WowfAskDataZones")
        with self.assertRaises(X.ExportError):
            X._safe_out(Path(r"C:\World of Warcraft\_forever_\Interface\AddOns"))

    def test_readonly_db(self):
        con = X.open_ro(self.db)
        with self.assertRaises(sqlite3.Error):
            con.execute("DELETE FROM zone_levels")
        con.close()

    @unittest.skipUnless(lua51, "lupa 없음")
    def test_lua_load_and_lookup(self):
        r = self._pack()
        lua, T = load_pack(Path(r["dir"]))
        D = lua.globals().WowfAskData
        self.assertEqual((D.zl[1413][1], D.zl[1413][2]), (10, 25))
        self.assertIsNone(D.zl[9999])
        meta = D.packs["WowfAskDataZones"]
        self.assertEqual(meta.build_id, r["build_id"])
        self.assertEqual(meta.rows, 3)
        self.assertIsNone(T["zl1"])                 # 로더가 조각을 지운다

    @unittest.skipUnless(lua51, "lupa 없음")
    def test_coexists_with_core_pack(self):
        r = self._pack()
        preset = 'WowfAskData = { q = { [1] = {"퀘"} }, meta = { source_sha = "abc" }, parts = {} }'
        lua, _ = load_pack(Path(r["dir"]), preset)
        D = lua.globals().WowfAskData
        self.assertEqual(D.q[1][1], "퀘")             # 코어 표 보존
        self.assertEqual(D.meta.source_sha, "abc")
        self.assertEqual(D.zl[1411][2], 10)

    def test_measure_on_partial_db(self):
        rep = X.cmd_measure(self.db, self.out, runs=1, log=lambda *_: None)
        by = {s["name"]: s for s in rep["sets"]}
        self.assertEqual(by["zone_levels"]["rows"], 3)
        self.assertIn("skipped", by["quests_link"])
        self.assertIn("core_error", rep)              # 코어 표가 없는 합성 DB
        self.assertTrue((self.out / "_measure" / "report.json").is_file())


if __name__ == "__main__":
    unittest.main()
