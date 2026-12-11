"""override 정책(override_policy.json)과 감사 표(value_overrides) 시험. 작은 합성 입력만 쓴다."""
from __future__ import annotations

import copy
import json
import re
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
sys.path.insert(0, str(HERE))

import overrides as OV  # noqa: E402
import wago_transform as WT  # noqa: E402
from test_db_items import _empty_tables, isp_row  # noqa: E402


class TestPolicyFile(unittest.TestCase):
    def setUp(self):
        self.p = OV.load_policy()

    def test_schema_and_ids(self):
        ids = {r["id"] for r in self.p["rules"]}
        self.assertLessEqual({"item_level_client_wins", "item_required_level_client_wins", "quest_name_ko_client_title",
                              "questie_delta_layers", "item_quality_fill", "quest_reward_manual_link", "item_fill_wago_hotfix"}, ids)
        for r in self.p["rules"]:
            self.assertEqual((r["decided_by"] in ("user",) or r["decided_by"].startswith("기존 구현")), True, r["id"])
            self.assertIn(r["date"], ("2026-12-03", "2026-12-04", "2026-12-05", "2026-12-11"), r["id"])   # 12-04: quest_reward_manual_link(사용자 승인), 12-05: ko_fill_client_wdb, 12-11: item_fill_wago_hotfix

    def test_impl_points_to_real_functions(self):
        for r in self.p["rules"]:
            for impl in r["impl"]:
                m = re.match(r"(\S+\.py) (\w+)", impl)
                self.assertIsNotNone(m, impl)
                src = (REPO / m.group(1)).read_text(encoding="utf-8")
                self.assertRegex(src, rf"\b(def {m.group(2)}\b|{m.group(2)}\()", impl)

    def _bad(self, mutate):
        p = copy.deepcopy(self.p)
        mutate(p)
        d = Path(tempfile.mkdtemp(prefix="wowf_pol_"))
        try:
            f = d / "p.json"
            f.write_text(json.dumps(p, ensure_ascii=False), encoding="utf-8")
            with self.assertRaises(OV.PolicyError):
                OV.load_policy(f)
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_schema_errors(self):
        self._bad(lambda p: p["rules"][0].pop("reason"))
        self._bad(lambda p: p["rules"][0].update(rule="whatever"))
        self._bad(lambda p: next(r for r in p["rules"] if r["audit"] is False).pop("audit_reason"))   # audit=false 인데 사유 없음
        self._bad(lambda p: p["rules"][0].update(sources_in_priority_order=["one"]))
        self._bad(lambda p: p.update(rules=[r for r in p["rules"] if r["id"] != "questie_delta_layers"]))
        self._bad(lambda p: p["rules"].append(dict(p["rules"][0])))                 # id 중복


ITEMS = ("CREATE TABLE items(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, quality INTEGER, icon_file_id INTEGER,"
         " item_level INTEGER, required_level INTEGER, class_id INTEGER, subclass_id INTEGER, start_quest INTEGER,"
         " npc_drops TEXT, object_drops TEXT, item_drops TEXT, vendors TEXT, quest_rewards TEXT, teaches_spell INTEGER);"
         "CREATE TABLE sources(entity_kind TEXT NOT NULL, entity_id INTEGER NOT NULL, source TEXT, sha TEXT,"
         " license TEXT, PRIMARY KEY(entity_kind, entity_id));"
         "CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT); INSERT INTO meta VALUES('generated_at', '2026-12-03T10:00:00');")


class TestClientWins(unittest.TestCase):
    """클라이언트 값 있음/없음/같음/다름(의심 포함)과 감사 표 완전성."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="wowf_ov_"))
        self.db = self.dir / "local.sqlite"
        con = sqlite3.connect(self.db)
        con.executescript(ITEMS + "INSERT INTO items(id, name_en, item_level, required_level) VALUES"
                          "(1, 'Differ', 30, 25), (2, 'Same', 10, 5), (3, 'No Client', 40, 35), (4, 'Suspect', 60, 58),"
                          "(5, 'Questie Null', NULL, NULL);")
        con.commit()
        con.close()
        t = _empty_tables()
        t.update(items_wago=[], items_icon_only=[], items_attrs=[
            WT.item_attrs(1, isp_row(ItemLevel=31, RequiredLevel=26)), WT.item_attrs(2, isp_row(ItemLevel=10, RequiredLevel=5)),
            WT.item_attrs(4, isp_row(ItemLevel=1, RequiredLevel=0)), WT.item_attrs(5, isp_row(ItemLevel=7, RequiredLevel=2)),
            WT.item_attrs(99, isp_row(ItemLevel=9, RequiredLevel=9))])
        self.stats = WT.write(self.db, {"tables": t, "report": {}}, {"files": []})

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def q(self, sql, a=()):
        con = sqlite3.connect(self.db)
        try:
            return con.execute(sql, a).fetchall()
        finally:
            con.close()

    def test_final_values(self):
        got = dict((r[0], r[1:]) for r in self.q("SELECT id, item_level, required_level FROM items"))
        self.assertEqual(got[1], (31, 26))          # 다르면 클라이언트
        self.assertEqual(got[2], (10, 5))
        self.assertEqual(got[3], (40, 35))          # 클라이언트 없음: QuestieDB 그대로
        self.assertEqual(got[4], (1, 0))            # 의심이어도 클라이언트 값을 쓴다
        self.assertEqual(got[5], (7, 2))            # 원본이 비었으면 채움(감사 대상 아님)

    def test_audit_rows(self):
        rows = self.q("SELECT row_id, field, source_value, final_value, policy_id, build_id, note FROM value_overrides "
                      "ORDER BY row_id, field")
        self.assertEqual(rows, [
            (1, "item_level", "30", "31", "item_level_client_wins", "2026-12-03T10:00:00", None),
            (1, "required_level", "25", "26", "item_required_level_client_wins", "2026-12-03T10:00:00", None),
            (4, "item_level", "60", "1", "item_level_client_wins", "2026-12-03T10:00:00", OV.SUSPECT),
            (4, "required_level", "58", "0", "item_required_level_client_wins", "2026-12-03T10:00:00", OV.SUSPECT)])
        lv = self.stats["level_overrides"]
        self.assertEqual((lv["item_level_client_wins"], lv["item_required_level_client_wins"], lv["suspect"]), (2, 2, 2))

    def test_rebuild_is_idempotent(self):
        con = sqlite3.connect(self.db)
        try:
            with con:
                OV.record_client_wins(con, [{"id": 1, "item_level": 31, "required_level": 26}], "c", "q")
        finally:
            con.close()
        self.assertEqual(self.q("SELECT COUNT(*) FROM value_overrides")[0][0], 0)   # 이미 클라이언트 값: 새 행 없음, 옛 행 지움

    def test_check(self):
        policy = OV.load_policy()
        lv = lambda a, b: {"item_level": a, "required_level": b}  # noqa: E731
        client = {1: lv(31, 26), 2: lv(10, 5), 4: lv(1, 0), 5: lv(7, 2)}
        questie = {1: lv(30, 25), 2: lv(10, 5), 3: lv(40, 35), 4: lv(60, 58), 5: lv(None, None)}
        con = sqlite3.connect(self.db)
        try:
            ok, msgs, det = OV.check(con, policy, client, questie, None)
            self.assertTrue(ok, msgs)
            self.assertEqual({k: v for k, v in det["item_client_fields"].items() if k != "fields"},
                             {"final_not_client": 0, "audit_final_mismatch": 0, "unaudited": 0})
            self.assertEqual(det["suspect_client_value"], 2)
            ok, msgs, det = OV.check(con, policy, client, {**questie, 2: lv(11, 5)}, None)   # 감사 누락
            self.assertFalse(ok)
            self.assertEqual(det["item_client_fields"]["unaudited"], 1)
            con.execute("UPDATE items SET item_level=30 WHERE id=1")                              # 정책 위반 최종 값
            ok, msgs, det = OV.check(con, policy, client, questie, None)
            self.assertFalse(ok)
            self.assertEqual(det["item_client_fields"]["final_not_client"], 1)
            con.execute("INSERT INTO value_overrides(table_name,row_id,field,policy_id) VALUES('items',1,'x','nope')")
            self.assertFalse(OV.check(con, policy, None, None, None)[0])                          # 정책에 없는 id
        finally:
            con.close()


class TestClassClientWins(unittest.TestCase):
    """분류(class_id/subclass_id): Item 표 값 우선, 빈 칸 채움, 다른 원본은 감사(의심 표시 없음)."""

    def test_class(self):
        d = Path(tempfile.mkdtemp(prefix="wowf_cls_"))
        try:
            db = d / "local.sqlite"
            con = sqlite3.connect(db)
            con.executescript(ITEMS + "INSERT INTO items(id, name_en, class_id, subclass_id) VALUES"
                              "(1, 'Mount', NULL, NULL), (2, 'Moved', 4, 0), (3, 'Same', 7, 5), (4, 'No Client', 2, 7);")
            con.commit()
            con.close()
            t = _empty_tables()
            t.update(items_wago=[], items_icon_only=[], items_attrs=[], items_class=[
                {"id": 1, "class_id": 15, "subclass_id": 5}, {"id": 2, "class_id": 15, "subclass_id": 5},
                {"id": 3, "class_id": 7, "subclass_id": 5}, {"id": 99, "class_id": 1, "subclass_id": 1}])
            st = WT.write(db, {"tables": t, "report": {}}, {"files": []})
            con = sqlite3.connect(db)
            got = {r[0]: r[1:] for r in con.execute("SELECT id, class_id, subclass_id FROM items")}
            aud = con.execute("SELECT row_id, field, source_value, final_value, policy_id, note FROM value_overrides "
                              "ORDER BY row_id, field").fetchall()
            client = {1: {"class_id": 15, "subclass_id": 5}, 2: {"class_id": 15, "subclass_id": 5},
                      3: {"class_id": 7, "subclass_id": 5}}
            questie = {1: {"class_id": None, "subclass_id": None}, 2: {"class_id": 4, "subclass_id": 0},
                       3: {"class_id": 7, "subclass_id": 5}, 4: {"class_id": 2, "subclass_id": 7}}
            ok, msgs, det = OV.check(con, OV.load_policy(), client, questie, None)
            con.close()
        finally:
            shutil.rmtree(d, ignore_errors=True)
        self.assertEqual(got, {1: (15, 5), 2: (15, 5), 3: (7, 5), 4: (2, 7)})
        self.assertEqual(aud, [(2, "class_id", "4", "15", "item_class_client_wins", None),
                               (2, "subclass_id", "0", "5", "item_class_client_wins", None)])
        self.assertEqual((st["class_null_before"], st["class_null_after"], st["class_overrides"]["item_class_client_wins"]),
                         (1, 0, 2))
        self.assertTrue(ok, msgs)


class TestLayerSync(unittest.TestCase):
    def test_sync_and_title_check(self):
        con = sqlite3.connect(":memory:")
        con.executescript(
            "CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT); INSERT INTO meta VALUES('generated_at','b1');"
            "CREATE TABLE items(id INTEGER PRIMARY KEY, item_level INTEGER, required_level INTEGER);"
            "CREATE TABLE quests(id INTEGER PRIMARY KEY, name_ko TEXT);"
            "CREATE TABLE quest_titles_ko(quest_id INTEGER PRIMARY KEY, title_ko TEXT NOT NULL, collected_at TEXT);"
            "CREATE TABLE delta_overrides(kind TEXT NOT NULL, id INTEGER NOT NULL, field TEXT, layer TEXT, old_value TEXT,"
            " new_value TEXT);"
            "INSERT INTO quests VALUES(7, '새 제목'), (8, '그대로');"
            "INSERT INTO quest_titles_ko VALUES(7, '새 제목', 'x'), (8, '그대로', 'x');"
            "INSERT INTO delta_overrides VALUES('quest', 7, 'name_ko', 'client', '옛 제목', '새 제목'),"
            "('npc', 3, 'minLevel', 'traces', '10', '12'), ('item', 5, 'name_ko', 'l10n_override', 'a', 'b'),"
            "('npc', 3, 'x', 'unknown_layer', '1', '2');")
        out = OV.sync_layer_overrides(con)
        self.assertEqual(out, {"item_name_ko_l10n_override": 1, "quest_name_ko_client_title": 1, "questie_delta_layers": 1})
        self.assertEqual(OV.sync_layer_overrides(con), out)                       # 다시 해도 같은 수
        self.assertEqual(con.execute("SELECT table_name, source_value, final_value FROM value_overrides WHERE row_id=7")
                         .fetchone(), ("quests", "옛 제목", "새 제목"))
        policy = OV.load_policy()
        ok, msgs, det = OV.check(con, policy, None, None, {7: "옛 제목", 8: "그대로"})
        self.assertTrue(ok, msgs)
        ok, msgs, det = OV.check(con, policy, None, None, {7: "옛 제목", 8: "다른 원래 제목"})   # 감사 누락
        self.assertFalse(ok)
        self.assertEqual(det["quest_titles"]["unaudited"], 1)
        con.close()


if __name__ == "__main__":
    unittest.main()
