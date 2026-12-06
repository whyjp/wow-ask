"""순간이동이 최적인 이동 경로에 순간이동 없는 대안·재료·근거를 붙이는 시험(fix/route-cheaper-alt).
합성 소형 DB, 네트워크 없음, LLM 없음. 실제 DB 시험은 WOWF_REAL_DB 환경변수가 있을 때만."""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "wowf_db"))

import wask.local_mcp as LM  # noqa: E402
import wask.routing_geo as G  # noqa: E402
import test_routing_geo as TG  # noqa: E402

ARGS = {"from": {"npc": 1}, "to": {"npc": 2}, "modes": ["walk", "flight", "teleport"]}      # 걸어서 약 50초(347야드), 순간이동 10초


def make_db(path: Path, items: bool = True) -> None:
    TG.make_db(path)
    con = sqlite3.connect(path)
    near = G.to_world(TG.B101, 50, 50)[1:]                      # 도착(npc 2) 바로 위로 떨어지는 순간이동
    far = G.to_world(TG.B102, 50, 50)[1:]                       # 도착에서 먼 곳(걷기가 더 빠름)
    con.execute("INSERT INTO spells VALUES (3561, '순간이동: 스톰윈드', 'Teleport: Stormwind'), (9001, '순간이동: 가까운곳', 'Near'), "
                "(9002, '순간이동: 먼곳', 'Far')")
    con.execute("INSERT INTO abilities VALUES (10, 3561, 128, 77), (11, 9001, 128, 77), (12, 9002, 128, 77)")
    con.execute("INSERT INTO travel_teleports VALUES (10, 3561, 0, ?, ?, 11, 10000, 17031, 't')", near)
    con.execute("INSERT INTO travel_teleports VALUES (11, 9001, 0, ?, ?, 11, 10000, NULL, 't')", near)      # 재료 없음
    con.execute("INSERT INTO travel_teleports VALUES (12, 9002, 0, ?, ?, 11, 10000, 99999, 't')", far)      # 재료 아이템이 items 에 없음
    if items:
        con.execute("CREATE TABLE items(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, buy_price INTEGER)")
        con.execute("INSERT INTO items VALUES (17031, '순간이동의 룬', 'Rune of Teleportation', 1000)")
    con.commit()
    con.close()


class RouteAlt(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="wowf_routealt_"))
        cls.db, cls.noitems = cls.dir / "a.sqlite", cls.dir / "b.sqlite"
        make_db(cls.db)
        make_db(cls.noitems, items=False)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def call(self, args, db=None, spells=None, **kw):
        srv = LM.LocalServer(db or self.db, **kw)
        if spells is not None:
            srv._profile_ids = lambda cat, key: set(spells) if cat == "spells" else None       # 프로필의 아는 주문
        r = srv.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "local_route", "arguments": args}})["result"]
        t = r["content"][0]["text"]
        self.assertFalse(r["isError"], t)
        return json.loads(t), t

    def test_teleport_best_gets_alternative_without_it(self):
        d, raw = self.call(ARGS, spells=[3561], faction="Alliance", klass="MAGE")
        self.assertEqual(d["legs"][0]["mode"], "teleport")
        self.assertEqual(d["total_seconds"], 10)
        tp = d["legs"][0]
        self.assertEqual(tp["basis"], "profile_spells")
        self.assertEqual(tp["reagent"], {"name": "순간이동의 룬", "buy_price_text": "10실버", "price_basis": "client_buy_price(평판 할인 전)"})
        self.assertNotIn("count", tp["reagent"])                                          # 개수는 DB 에 없다: 지어내지 않는다
        alt = d["alternatives"][0]
        self.assertEqual(alt["label"], "재료 없이(순간이동 없이)")
        self.assertEqual([lg["mode"] for lg in alt["legs"]], ["walk"])
        self.assertEqual(alt["total_seconds"], 50)
        self.assertEqual(alt["extra_seconds"], alt["total_seconds"] - d["total_seconds"])
        self.assertEqual(alt["extra_seconds"], 40)
        self.assertIn("그 주문을 아는 캐릭터", alt["note"])
        self.assertIn("reagent 가 있는 구간만", alt["note"])
        self.assertNotIn("시전마다", alt["note"])
        self.assertIn("재료 개수는 DB에 없어 말하지 않는다", alt["note"])
        self.assertIn("1개 구매가(평판 할인 전)", alt["note"])
        self.assertIn("alternatives", list(d)[-1:])                                       # 새 키는 맨 끝
        self.assertLessEqual(len(raw.encode("utf-8")), LM.MAX_TEXT_BYTES)

    def test_class_filter_basis_without_profile(self):
        d, _ = self.call(ARGS, faction="Alliance", klass="MAGE")
        self.assertEqual(d["legs"][0]["mode"], "teleport")
        self.assertEqual(d["legs"][0]["basis"], "class_filter")
        self.assertEqual(d["alternatives"][0]["extra_seconds"], 40)

    def test_not_best_means_no_alternatives(self):
        d, _ = self.call(dict(ARGS, to={"npc": 2}), spells=[9002], faction="Alliance", klass="MAGE")      # 먼곳 순간이동은 걷기보다 느리다
        self.assertEqual([lg["mode"] for lg in d["legs"]], ["walk"])
        self.assertNotIn("alternatives", d)
        for lg in d["legs"]:
            self.assertNotIn("reagent", lg)
            self.assertNotIn("basis", lg)

    def test_spell_not_in_profile_never_appears(self):
        d, _ = self.call(ARGS, spells=[777], faction="Alliance", klass="MAGE")             # 프로필에 맞는 주문이 없다
        self.assertEqual([lg["mode"] for lg in d["legs"]], ["walk"])
        self.assertNotIn("alternatives", d)
        self.assertNotIn("teleport", [lg["mode"] for lg in d["legs"]])
        d, _ = self.call(ARGS, faction="Alliance", klass="WARRIOR")                          # 프로필 없음 + 다른 직업: 직업 근거로 거른다
        self.assertEqual([lg["mode"] for lg in d["legs"]], ["walk"])
        self.assertNotIn("alternatives", d)

    def test_no_teleport_mode_is_unchanged(self):
        d, _ = self.call({"from": {"npc": 1}, "to": {"npc": 2}}, spells=[3561], faction="Alliance", klass="MAGE")
        self.assertNotIn("alternatives", d)

    def test_missing_reagent_data_writes_no_field(self):
        d, _ = self.call(ARGS, spells=[9001], faction="Alliance", klass="MAGE")             # reagent_item 이 NULL
        self.assertEqual(d["legs"][0]["mode"], "teleport")
        self.assertNotIn("reagent", d["legs"][0])
        self.assertEqual(d["legs"][0]["basis"], "profile_spells")
        self.assertIn("alternatives", d)
        d, _ = self.call(ARGS, db=self.noitems, spells=[3561], faction="Alliance", klass="MAGE")   # items 표가 없는 DB
        self.assertEqual(d["legs"][0]["mode"], "teleport")
        self.assertNotIn("reagent", d["legs"][0])
        d, _ = self.call(dict(ARGS, to={"npc": 2}), spells=[3561, 9002], faction="Alliance", klass="MAGE")
        self.assertEqual(d["legs"][0]["spell_id"], 3561)

    def test_reagent_item_missing_from_items_table(self):
        con = sqlite3.connect(self.db)
        near = G.to_world(TG.B101, 50, 50)[1:]
        con.execute("INSERT OR REPLACE INTO travel_teleports VALUES (13, 9003, 0, ?, ?, 11, 5000, 99999, 't')", near)
        con.commit()
        con.close()
        d, _ = self.call(ARGS, spells=[9003], faction="Alliance", klass="MAGE")
        self.assertEqual(d["legs"][0]["mode"], "teleport")
        self.assertNotIn("reagent", d["legs"][0])                                           # 99999 는 items 에 없다
        con = sqlite3.connect(self.db)
        con.execute("DELETE FROM travel_teleports WHERE id=13")
        con.commit()
        con.close()

    def test_alternative_unknown_when_no_path_without_teleport(self):
        args = {"from": {"npc": 1}, "to": {"ui_map_id": 201, "x": 12, "y": 10}, "modes": ["walk", "teleport"]}
        d, _ = self.call(args, spells=[3565], faction="Alliance", klass="MAGE")
        self.assertEqual(d["legs"][0]["mode"], "teleport")
        alt = d["alternatives"][0]
        self.assertEqual(alt["unknown"], "no_cross_continent_link")
        self.assertNotIn("legs", alt)
        self.assertNotIn("extra_seconds", alt)

    def test_size_with_two_routes(self):
        d, raw = self.call(ARGS, spells=[3561], faction="Alliance", klass="MAGE")
        self.assertLess(len(raw.encode("utf-8")), 4000)


@unittest.skipUnless(os.environ.get("WOWF_REAL_DB") and Path(os.environ.get("WOWF_REAL_DB", "")).exists(), "WOWF_REAL_DB 없음")
class RealDb(unittest.TestCase):
    def test_darkshire_to_stormwind(self):
        srv = LM.LocalServer(Path(os.environ["WOWF_REAL_DB"]), faction="Alliance", race="Human", klass="MAGE")
        srv._profile_ids = lambda cat, key: {3561} if cat == "spells" else None
        args = {"from": {"place": "그늘숲"}, "to": {"place": "스톰윈드"}, "modes": ["walk", "flight", "boat", "portal", "teleport"], "mount": "60"}
        r = srv.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "local_route", "arguments": args}})["result"]
        d = json.loads(r["content"][0]["text"])
        self.assertIn("legs", d, d)
        if any(lg["mode"] == "teleport" for lg in d["legs"]):
            self.assertIn("alternatives", d)
            self.assertEqual(d["legs"][0]["reagent"]["name"], "순간이동의 룬")
            self.assertGreater(d["alternatives"][0]["extra_seconds"], 0)
            self.assertLessEqual(len(r["content"][0]["text"].encode("utf-8")), LM.MAX_TEXT_BYTES)


if __name__ == "__main__":
    unittest.main()
