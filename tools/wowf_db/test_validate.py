"""교차 검증(validate.py, godjohnson.py) 시험. 합성 표본과 임시 '설치본' 폴더만 쓴다(실제 애드온·네트워크 없음)."""
from __future__ import annotations

import copy
import json
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import godjohnson as GJ  # noqa: E402
import overrides as OV  # noqa: E402
import validate as VD  # noqa: E402

CATALOG = """-- synthetic
local C=GJCompanion
C.ItemCatalogData315={build="x",items={
[1]={["id"]=1,["classID"]=15,["subClassID"]=5,["inventoryType"]=0,["quality"]=4,["itemLevel"]=40,["requiredLevel"]=40,["name"]="a"},
[2]={["id"]=2,["classID"]=4,["subClassID"]=1,["inventoryType"]=5,["quality"]=2,["itemLevel"]=10,["requiredLevel"]=5},
[3]={["id"]=3,["classID"]=2,["subClassID"]=7,["registeredOnly"]=true},
}}
"""
COOKING = """local destinations={
 {101,'요리사','Alliance','엘윈 숲',1429,44.3,66.0,'안내 문장'},
 {102,'요리사2','Horde','듀로타',1411,50.0,50.0,'안내 문장'},
}
"""


def fake_install(root: Path) -> Path:
    a = root / "Interface" / "AddOns"
    for d, f, txt in ((GJ.MAIN_DIR, f"{GJ.MAIN_DIR}.toc", "## Version: 9.9.9\n"), (GJ.BIS_DIR, GJ.ITEM_CATALOG[1], CATALOG),
                      (GJ.PROF_DIR, GJ.COOKING[1], COOKING)):
        (a / d).mkdir(parents=True, exist_ok=True)
        (a / d / f).write_text(txt, encoding="utf-8")
    return a


def make_con():
    con = sqlite3.connect(":memory:")
    con.executescript(
        "CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT); INSERT INTO meta VALUES('generated_at','b1');"
        "CREATE TABLE items(id INTEGER PRIMARY KEY, quality INTEGER, item_level INTEGER, required_level INTEGER,"
        " inventory_type INTEGER, class_id INTEGER, subclass_id INTEGER);"
        "INSERT INTO items VALUES(1, 4, 40, 40, 0, 15, 5), (2, 2, 11, 5, 5, 4, 1), (3, NULL, NULL, NULL, 13, 2, 7);"
        "CREATE TABLE locations(kind TEXT, id INTEGER, role TEXT, area_id INTEGER, ui_map_id INTEGER, x REAL, y REAL,"
        " zone_name_ko TEXT, status TEXT, origin TEXT);"
        "INSERT INTO locations(kind, id, ui_map_id, x, y) VALUES('npc', 101, 1429, 44.0, 66.5), ('npc', 102, 1411, 60.0, 50.0);")
    return con


def ws_row(iid, q, il, rl, stats=None, suffix=None):
    return {"id": iid, "quality": q, "item_level": il, "required_level": rl,
            "stats": json.dumps(stats) if stats else None, "random_suffix": suffix, "stats_source": "wowsims@x:db"}


def isp_row(iid, inv, *mods):
    r = {"ID": str(iid), "InventoryType": str(inv)}
    r.update({f"StatModifier_bonusStat_{i}": str(mods[i] if i < len(mods) else -1) for i in range(10)})
    return r


class TestValidate(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="wowf_val_"))
        self.addons = fake_install(self.dir)
        self.policy = OV.load_policy()
        self.con = make_con()
        isp = {1: isp_row(1, 0), 2: isp_row(2, 5, 3, 7), 4: isp_row(4, 1)}
        item = {1: {"ID": "1", "InventoryType": "0"}, 2: {"ID": "2", "InventoryType": "5"}, 4: {"ID": "4", "InventoryType": "1"}}
        ws = {1: ws_row(1, 4, 40, 40), 2: ws_row(2, 2, 10, 5, {"Agility": 3, "Stamina": 2}),
              3: ws_row(3, 3, 20, 15, {"Strength": 1}, suffix=1)}
        self.ctx = VD.Ctx(self.con, isp, item, ws, self.addons)

    def tearDown(self):
        self.con.close()
        shutil.rmtree(self.dir, ignore_errors=True)

    def by(self, report):
        return {r["rule_id"]: r for r in report}

    def relaxed(self):
        pol = copy.deepcopy(self.policy)
        for c in pol["cross_checks"]:
            c["min_source_rows"] = 0                                        # 합성 표본은 작다
        return pol

    def test_rules(self):
        rep, rows = VD.run(self.ctx, self.relaxed())
        r = self.by(rep)
        self.assertEqual(r["item_inventory_type_itemsparse_vs_item"]["status"], "pass")
        self.assertEqual(r["item_quality_vs_wowsims"]["status"], "pass")
        lv = r["item_levels_vs_wowsims"]                                    # 2: 템렙 11 대 10
        self.assertEqual((lv["status"], lv["disagree"], lv["examples"][0]), ("warn", 1,
                         {"id": 2, "field": "item_level", "stored": 11, "other": 10}))
        self.assertEqual(r["item_stat_types_wowsims_vs_itemsparse"]["status"], "pass")    # 접미사 아이템(3)은 제외
        gj = r["godjohnson_item_catalog"]
        self.assertEqual((gj["status"], gj["disagree"], gj["source_rows"]), ("warn", 1, 3))
        self.assertEqual(gj["source"]["license_class"], "A")
        ck = r["godjohnson_cooking_trainers"]                               # 102 는 10%p 떨어짐
        self.assertEqual((ck["status"], ck["disagree"], ck["examples"]), ("warn", 1, [{"id": 102, "field": "location(ui_map_id, x, y)", "stored": None}]))
        cook_rows = [x for x in rows if x[7] == "godjohnson_cooking_trainers"]
        self.assertEqual([(x[5], x[9]) for x in cook_rows], [(None, None)])  # D 분류: 갓존슨 값·거리 저장 안 함
        self.assertTrue(VD.ok_of(rep))                                        # warn 은 실패가 아니다

    def test_first_party_mismatch_fails(self):
        self.ctx.item[2]["InventoryType"] = "20"
        rep, _ = VD.run(self.ctx, self.relaxed())
        r = self.by(rep)["item_inventory_type_itemsparse_vs_item"]
        self.assertEqual(r["status"], "fail")
        self.assertFalse(VD.ok_of(rep))

    def test_min_source_rows_and_drop(self):
        rep, _ = VD.run(self.ctx, self.relaxed(), {"rules": [{"rule_id": "item_quality_vs_wowsims", "compared": 500}]})
        self.assertEqual(self.by(rep)["item_quality_vs_wowsims"]["status"], "fail")          # 500 → 2: 감소
        rep, _ = VD.run(self.ctx, self.policy)                                                  # 실제 정책: 표본이 작아 실패
        self.assertIn("출처 파싱 행", " ".join(self.by(rep)["godjohnson_item_catalog"].get("fail_reasons", [])))

    def test_skipped_without_sources(self):
        rep, rows = VD.run(VD.Ctx(self.con, None, None, None, None), self.policy)
        self.assertEqual({r["status"] for r in rep}, {"skipped"})
        self.assertEqual(rows, [])

    def test_write_and_check(self):
        pol = self.relaxed()
        db = self.dir / "v.sqlite"
        disk = sqlite3.connect(db)
        self.con.backup(disk)
        disk.close()
        out = VD.write(db, lambda con: VD.Ctx(con, self.ctx.isp, self.ctx.item, self.ctx.wowsims, self.addons), pol,
                       log=lambda *a: None)
        self.assertTrue(out["ok"])
        con = sqlite3.connect(db)
        try:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM value_conflicts").fetchone()[0], out["conflict_rows"])
            self.assertEqual(con.execute("SELECT DISTINCT build_id FROM value_conflicts").fetchall(), [("b1",)])
            stored = json.loads(con.execute("SELECT value FROM meta WHERE key='validation_report'").fetchone()[0])
            self.assertTrue(stored["ok"])
            ok, msgs, _ = VD.check(con, VD.Ctx(con, self.ctx.isp, self.ctx.item, self.ctx.wowsims, self.addons), pol)
            self.assertTrue(ok, msgs)
        finally:
            con.close()


class TestGodJohnsonReader(unittest.TestCase):
    def test_reader_and_find(self):
        d = Path(tempfile.mkdtemp(prefix="wowf_gj_"))
        try:
            a = fake_install(d)
            self.assertEqual(GJ.find_addons(d), a)
            self.assertIsNone(GJ.find_addons(d / "nope"))
            cat, info = GJ.item_catalog(a)
            self.assertEqual(cat[1], {"class_id": 15, "subclass_id": 5, "inventory_type": 0, "quality": 4,
                                      "item_level": 40, "required_level": 40})
            self.assertEqual(cat[3], {"class_id": 2, "subclass_id": 7})
            self.assertEqual((info["rows"], len(info["sha256"])), (3, 64))
            pts, _ = GJ.cooking_trainers(a)
            self.assertEqual(pts, [(101, 1429, 44.3, 66.0), (102, 1411, 50.0, 50.0)])
            self.assertEqual(GJ.version(a), "9.9.9")
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_policy_cross_checks_have_functions(self):
        for c in OV.load_policy()["cross_checks"]:
            self.assertIn(c["check"], VD.CHECKS, c["id"])
            if c["other_class"] == "community" and "갓존슨" in c["other"]:
                self.assertFalse(c["store_other"], c["id"])                 # D 분류는 값 저장 안 함


if __name__ == "__main__":
    unittest.main()
