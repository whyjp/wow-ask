"""클라이언트 DB2(Creature, GameObjects) 한국어 이름 채우기(fill_client_names) 결정적 시험."""
from __future__ import annotations

import sqlite3
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wago_transform as WT  # noqa: E402


def db():
    con = sqlite3.connect(":memory:")
    con.executescript("""
CREATE TABLE npcs(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, ko_source TEXT);
CREATE TABLE objects(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT);
CREATE TABLE names_ko(kind TEXT, id INTEGER, name_ko TEXT, name_en TEXT, in_data INTEGER, PRIMARY KEY(kind, id));
INSERT INTO npcs VALUES(1, NULL, 'Blue Baby Murloc', NULL), (2, NULL, 'Spotted Rabbit', NULL),
  (3, '퀘스티 이름', 'Kept', NULL), (4, '포에버db 이름', 'Upgraded', 'foreverdb@2026.12.03.70'), (5, NULL, 'No Korean', NULL);
INSERT INTO objects VALUES(80, NULL, 'Old Coast Road');
INSERT INTO names_ko VALUES('npc', 1, NULL, 'Blue Baby Murloc', 1), ('object', 80, NULL, 'Old Coast Road', 1);
""")
    return con


NAMES = {"npcs": [(1, "Blue Baby Murloc", "푸른 아기 멀록"), (2, "Arctic Hare", "북극토끼"), (3, "Kept", "클라 이름"),
                  (4, "Upgraded", "클라 이름 4"), (5, "No Korean", "No Korean"), (99, "Missing", "없는 행")],
         "objects": [(80, "Old Coast Road ", "오래된 해안길")]}


class TestClientNames(unittest.TestCase):
    def test_fill_rules(self):
        con = db()
        st = WT.fill_client_names(con, NAMES, "wago@71139", "b1")
        q = lambda t, i: con.execute(f"SELECT name_ko, ko_source FROM {t} WHERE id=?", (i,)).fetchone()
        self.assertEqual(q("npcs", 1), ("푸른 아기 멀록", "wago:Creature@71139"))
        self.assertEqual(q("npcs", 2), (None, None))                              # 영어가 다르면(포에버에서 바뀐 NPC) 안 씀
        self.assertEqual(q("npcs", 3), ("퀘스티 이름", None))                     # 이미 있는 값은 그대로
        self.assertEqual(q("npcs", 4), ("클라 이름 4", "wago:Creature@71139"))    # forever-db 채움 값은 클라이언트로 승격
        self.assertEqual(q("npcs", 5), (None, None))                              # 한글이 없으면 안 씀
        self.assertEqual(con.execute("SELECT name_ko FROM objects WHERE id=80").fetchone()[0], "오래된 해안길")   # 공백 차이는 같은 이름
        self.assertEqual(st["npcs"], {"filled": 2, "replaced_foreverdb": 1, "skipped_en_differs": 1})
        self.assertEqual(con.execute("SELECT name_ko FROM names_ko WHERE kind='npc' AND id=1").fetchone()[0], "푸른 아기 멀록")
        fills = con.execute("SELECT table_name, row_id, policy_id, build_id FROM value_fills ORDER BY 1, 2").fetchall()
        self.assertEqual(fills, [("npcs", 1, WT.KO_CLIENT_POLICY, "b1"), ("npcs", 4, WT.KO_CLIENT_POLICY, "b1"),
                                 ("objects", 80, WT.KO_CLIENT_POLICY, "b1")])

    def test_rerun_idempotent_and_empty(self):
        con = db()
        WT.fill_client_names(con, NAMES, "wago@71139")
        st = WT.fill_client_names(con, NAMES, "wago@71139")                       # 다시 돌려도 같은 결과(이 단계 값은 비우고 다시)
        self.assertEqual(st["npcs"]["filled"], 2)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM value_fills").fetchone()[0], 3)
        self.assertEqual(WT.fill_client_names(db(), {}, "wago@71139"), {})        # 예전 잠금(표 없음)


class TestClientNameCheck(unittest.TestCase):
    def test_cross_check(self):
        import overrides as OV
        import validate as VD
        con = db()
        con.execute("UPDATE npcs SET name_ko='다른 이름' WHERE id=1")
        WT.fill_client_names(con, NAMES, "wago@71139")
        client = {"npcs": {i: (en, ko) for i, en, ko in NAMES["npcs"]}}
        pol = OV.load_policy()
        pol["cross_checks"] = [c for c in pol["cross_checks"] if c["id"] == "client_npc_name_ko"]
        pol["cross_checks"][0]["min_source_rows"] = 0
        r = VD.run(VD.Ctx(con, client_names=client), pol)[0][0]
        # 1(우리 '다른 이름' 대 클라이언트) 다름, 3(같은 영어, 다른 한국어) 다름, 2(영어 다름)·4(이 규칙이 채움)·5(한글 없음)는 비교 안 함
        self.assertEqual((r["compared"], r["disagree"]), (2, 2))
        self.assertEqual(VD.run(VD.Ctx(con), pol)[0][0]["status"], "skipped")


if __name__ == "__main__":
    unittest.main()
