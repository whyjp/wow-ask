"""forever_presence.py 시험(docs/39 11절). 합성 CSV 와 합성 DB 만 쓴다. 실제 DB·게임 폴더·네트워크는 쓰지 않는다.

    python -X utf8 -m unittest discover -s tools/wowf_db -p "test_forever_presence.py"
"""
import hashlib
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import build as B  # noqa: E402
import forever_presence as FP  # noqa: E402


def csv_text(ids, extra_col=False):
    head = "ID,Foo\n" if extra_col else "ID\n"
    return head + "".join(f"{i},x\n" if extra_col else f"{i}\n" for i in ids)


def make_raw(d: Path, item=(1, 2, 3, 4, 5), sparse=(1, 2), hotfix=(1, 2, 3), quest=(10, 11)):
    (d / FP.FILES["item"]).write_text(csv_text(item, True), encoding="utf-8")
    (d / FP.FILES["sparse"]).write_text(csv_text(sparse, True), encoding="utf-8")
    (d / FP.FILES["hotfix"]).write_text(csv_text(hotfix, True), encoding="utf-8")
    (d / FP.FILES["quest"]).write_text(csv_text(quest, True), encoding="utf-8")


def make_db(path: Path):
    con = sqlite3.connect(path)
    con.executescript("""
    CREATE TABLE items(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, origin TEXT);
    CREATE TABLE quests(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, origin TEXT);
    CREATE TABLE spells(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT);
    CREATE TABLE npcs(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, origin TEXT);
    CREATE TABLE objects(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, origin TEXT);
    INSERT INTO items VALUES (1,'가','A','base'),(2,'','Monster - Sword','base'),(3,'','Felheart Bracers','delta'),
        (4,NULL,NULL,'foreverdb'),(5,'','Shen''dar Ledgers','delta'),(6,'','Old Gavel','base');
    INSERT INTO quests VALUES (10,'','Real Quest','delta'),(11,'제목','Real','base'),(12,'','Test of Endurance','base'),(13,'','<NYI> Quest','foreverdb');
    INSERT INTO spells VALUES (100,'','S03 - Item - Scarlet Enclave'),(101,'주문','Frostbolt'),(102,'','1.60.0 - Item - Tier 1 - Mage');
    INSERT INTO npcs VALUES (200,'','Old Man Heming','base'),(201,'','[UNUSED] Mana Beast','foreverdb');
    INSERT INTO objects VALUES (300,'','Campfire','base'),(301,'','Doodad_Test','delta');
    """)
    con.commit()
    con.close()


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=os.environ.get("WASK_TEST_TMP"))
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.raw = self.dir / "raw"
        self.raw.mkdir()
        make_raw(self.raw)
        self.db = self.dir / "t.sqlite"
        make_db(self.db)


class RegistryTest(Base):
    def test_item_classes(self):
        reg = FP.Registry.from_dir(self.raw)
        self.assertEqual(reg.of("item", 1), "data")         # ItemSparse 에 있음
        self.assertEqual(reg.of("item", 3), "hotfix_en")    # Item + 영어 핫픽스, 기본 Sparse 없음
        self.assertEqual(reg.of("item", 4), "stub")         # Item 만
        self.assertEqual(reg.of("item", 99), "none")        # Item 에 없음

    def test_hotfix_only_row_is_not_data(self):
        reg = FP.Registry.from_dir(self.raw)
        self.assertNotEqual(reg.of("item", 3), "data")

    def test_quest_membership_is_positive_evidence_only(self):
        reg = FP.Registry.from_dir(self.raw)
        self.assertEqual(reg.of("quest", 10), "data")
        self.assertEqual(reg.of("quest", 12), "unchecked")  # QuestV2 에 없다고 "없음"이 아니다

    def test_spell_npc_object(self):
        reg = FP.Registry.from_dir(self.raw)
        self.assertEqual(reg.of("spell", 12345), "data")
        self.assertEqual(reg.of("npc", 1), "unchecked")
        self.assertEqual(reg.of("object", 1), "unchecked")

    def test_missing_files_become_unchecked(self):
        (self.raw / FP.FILES["item"]).unlink()
        reg = FP.Registry.from_dir(self.raw)
        self.assertEqual(reg.of("item", 1), "unchecked")
        (self.raw / FP.FILES["quest"]).unlink()
        reg = FP.Registry.from_dir(self.raw)
        self.assertEqual(reg.of("quest", 10), "unchecked")

    def test_missing_sparse_file_makes_items_unchecked(self):
        (self.raw / FP.FILES["sparse"]).unlink()
        self.assertEqual(FP.Registry.from_dir(self.raw).of("item", 1), "unchecked")

    def test_empty_item_or_sparse_csv_is_an_error_not_all_none(self):
        (self.raw / FP.FILES["item"]).write_text("ID,Foo\n", encoding="utf-8")
        with self.assertRaises(FP.PresenceError):
            FP.Registry.from_dir(self.raw)
        make_raw(self.raw)
        (self.raw / FP.FILES["sparse"]).write_text("ID,Foo\n", encoding="utf-8")
        with self.assertRaises(FP.PresenceError):
            FP.Registry.from_dir(self.raw)

    def test_missing_hotfix_file_never_yields_hotfix_en(self):
        (self.raw / FP.FILES["hotfix"]).unlink()
        reg = FP.Registry.from_dir(self.raw)
        self.assertEqual(reg.of("item", 3), "stub")

    def test_load_ids_errors_and_junk(self):
        with self.assertRaises(FP.PresenceError):
            FP.load_ids(self.raw / "nope.csv")
        p = self.raw / "j.csv"
        p.write_text("ID,x\n7,a\n,b\nabc,c\n-1,d\n 8 ,e\n", encoding="utf-8")
        self.assertEqual(FP.load_ids(p), {7, -1, 8})


class FlagKoTest(unittest.TestCase):
    def test_flags(self):
        self.assertEqual(FP.flags_of("[UNUSED] Mana Beast", "npc"), ["placeholder"])
        self.assertEqual(FP.flags_of("<NYI> Quest", "quest"), ["placeholder"])
        self.assertEqual(FP.flags_of("Monster - Sword", "item"), ["internal"])
        self.assertEqual(FP.flags_of("S03 - Item - Scarlet Enclave", "spell"), ["unreleased"])
        self.assertEqual(FP.flags_of("1.60.0 - Item - Tier 1 - Mage", "spell"), ["internal"])
        self.assertEqual(FP.flags_of("", "item"), [])
        self.assertEqual(FP.flags_of(None, "item"), [])

    def test_each_pattern_part_flags(self):
        f = FP.flags_of
        self.assertEqual(f("[DNT] Thing", "item"), ["internal"])                 # 머리 대괄호
        self.assertEqual(f("<TXT> Thing", "quest"), ["internal"])                # 머리 꺾쇠
        self.assertEqual(f("1.60.0 - Item - Tier 1", "spell"), ["internal"])    # 버전 머리
        self.assertEqual(f("Monster - Sword", "item"), ["internal"])
        self.assertEqual(f("QAEnchantFoo", "spell"), ["internal"])
        self.assertEqual(f("Foo (PT)", "spell"), ["internal"])                   # 괄호 표기
        self.assertEqual(f("Foo [test]", "npc"), ["internal"])                   # 괄호 표기는 NPC·퀘스트에도 적용
        self.assertEqual(f("Gouge Stun Test", "spell"), ["internal"])            # 낱말 표기(아이템·주문·오브젝트)
        self.assertEqual(f("Delete Me", "spell"), ["internal"])
        self.assertEqual(f("Deprecated Belt", "item"), ["internal"])
        self.assertEqual(f("[PH] Thing", "item"), ["placeholder"])
        self.assertEqual(f("<UNUSED> Thing", "object"), ["placeholder"])
        self.assertEqual(f("<NYI> Thing", "quest"), ["placeholder"])
        self.assertEqual(f("S03 - X", "spell"), ["unreleased"])
        self.assertEqual(f("S1 - X", "spell"), [])                               # S0n 만
        self.assertEqual(f("S03 Foo (PT)", "spell"), ["internal", "unreleased"])     # 둘은 함께 달린다

    def test_common_words_alone_do_not_flag(self):
        f = FP.flags_of
        for name, kind in (("Old Lion Statue", "object"), ("Old Town", "object"), ("Scale of Old Murk-Eye", "item"),
                           ("Summon Spirit of Old", "spell"), ("Monster Slayer", "item"), ("Qatar Sword", "item"),
                           ("Temple of Atal'Hakkar", "object"), ("Target Dummy", "spell")):
            self.assertEqual(f(name, kind), [], name)

    def test_word_marks_are_not_used_for_quests_and_npcs(self):
        self.assertEqual(FP.flags_of("Deprecated Scout", "npc"), [])
        self.assertEqual(FP.flags_of("Delete the Evidence", "quest"), [])

    def test_real_quest_and_npc_names_are_not_flagged(self):
        self.assertEqual(FP.flags_of("Test of Endurance", "quest"), [])
        self.assertEqual(FP.flags_of("Old Man Heming", "npc"), [])
        self.assertEqual(FP.flags_of("Felheart Bracers", "item"), [])

    def test_ko_state(self):
        self.assertEqual(FP.ko_of("가", "none"), "has")
        self.assertEqual(FP.ko_of("", "data"), "en_only")
        self.assertEqual(FP.ko_of("", "data", "spell"), "en_only")
        self.assertEqual(FP.ko_of("", "data", "quest"), "not_asked")      # QuestV2 에는 이름 열이 없다
        self.assertEqual(FP.ko_of(None, "hotfix_en"), "no_record")
        self.assertEqual(FP.ko_of("  ", "stub"), "not_asked")
        self.assertEqual(FP.ko_of("", "unchecked"), "not_asked")



class EnumTest(Base):
    def test_computed_values_stay_inside_the_enums(self):
        rows = FP.compute(self.db, FP.Registry.from_dir(self.raw))
        self.assertTrue(rows)
        for r in rows:
            self.assertIn(r["registry"], FP.REGISTRY)
            self.assertIn(r["ko"], FP.KO)
            self.assertTrue(set(r["flags"]) <= set(FP.FLAGS), r)
        self.assertEqual({r["registry"] for r in rows}, {"data", "hotfix_en", "stub", "none", "unchecked"})
        self.assertEqual({r["ko"] for r in rows}, {"has", "en_only", "no_record", "not_asked"})
        self.assertEqual({f for r in rows for f in r["flags"]}, {"internal", "placeholder", "unreleased"})


class ComputeTest(Base):
    def test_compute_rows(self):
        rows = FP.compute(self.db, FP.Registry.from_dir(self.raw))
        by = {(r["kind"], r["id"]): r for r in rows}
        self.assertEqual(by[("item", 1)]["ko"], "has")
        self.assertEqual(by[("item", 2)]["registry"], "data")
        self.assertEqual(by[("item", 2)]["ko"], "en_only")
        self.assertEqual(by[("item", 3)]["registry"], "hotfix_en")
        self.assertEqual(by[("item", 3)]["ko"], "no_record")
        self.assertEqual(by[("item", 4)]["registry"], "stub")
        self.assertEqual(by[("item", 5)]["registry"], "stub")
        self.assertEqual(by[("item", 6)]["registry"], "none")      # DB 에만 있고 Item 에 없음
        self.assertEqual(by[("item", 6)]["origin"], "base")
        self.assertEqual(by[("spell", 100)]["flags"], ["unreleased"])
        self.assertIsNone(by[("spell", 100)]["origin"])           # spells 에 origin 열이 없다
        self.assertEqual(len(rows), 6 + 4 + 3 + 2 + 2)

    def test_evidence_tags(self):
        rows = FP.compute(self.db, FP.Registry.from_dir(self.raw))
        by = {(r["kind"], r["id"]): r for r in rows}
        self.assertEqual(by[("item", 3)]["evidence"], ["wago:Item@raw", "wago:ItemSparse@raw", "wago:ItemSparse+hotfix(enUS)@raw"])
        self.assertEqual(by[("item", 4)]["evidence"], ["wago:Item@raw", "wago:ItemSparse@raw"])
        self.assertEqual(by[("quest", 10)]["evidence"], ["wago:QuestV2@raw"])
        self.assertEqual(by[("quest", 12)]["evidence"], [])          # unchecked 는 근거가 없다
        self.assertEqual(by[("npc", 200)]["evidence"], [])
        self.assertEqual(by[("spell", 100)]["evidence"], ["wago:SpellName"])

    def test_quest_data_rows_are_not_en_only(self):
        rows = FP.compute(self.db, FP.Registry.from_dir(self.raw))
        by = {(r["kind"], r["id"]): r for r in rows}
        self.assertEqual(by[("quest", 10)]["registry"], "data")
        self.assertEqual(by[("quest", 10)]["ko"], "not_asked")
        self.assertEqual(by[("spell", 100)]["ko"], "en_only")

    def test_evidence_for_item_none_and_unchecked_item(self):
        reg = FP.Registry.from_dir(self.raw)
        self.assertEqual(FP.evidence_of("item", "none", "b"), ["wago:Item@b", "wago:ItemSparse@b"])   # 등록부에 없다는 것도 근거다
        self.assertEqual(FP.evidence_of("item", "unchecked", "b"), [])
        self.assertEqual(FP.evidence_of("npc", "data", "b"), [])
        rows = {(r["kind"], r["id"]): r for r in FP.compute(self.db, reg)}
        self.assertEqual(rows[("item", 6)]["evidence"], ["wago:Item@raw", "wago:ItemSparse@raw"])

    def test_compute_is_read_only(self):
        before = sha(self.db)
        FP.compute(self.db, FP.Registry.from_dir(self.raw))
        FP.run(self.db, self.raw)
        self.assertEqual(sha(self.db), before)

    def test_database_is_opened_with_mode_ro(self):
        seen = []
        real = sqlite3.connect

        def spy(target, *a, **k):
            seen.append((target, k))
            return real(target, *a, **k)
        sqlite3.connect = spy
        try:
            FP.compute(self.db, FP.Registry.from_dir(self.raw))
        finally:
            sqlite3.connect = real
        self.assertEqual(len(seen), 1)
        target, kw = seen[0]
        self.assertTrue(kw.get("uri"))
        self.assertTrue(target.endswith("?mode=ro"), target)

    def test_read_only_open_refuses_writes(self):
        # 읽기 전용으로 열렸다면 같은 방식으로 연 연결의 쓰기는 실패한다(열기 방식 자체를 확인).
        con = sqlite3.connect(self.db.resolve().as_uri() + "?mode=ro", uri=True)
        with self.assertRaises(sqlite3.OperationalError):
            con.execute("CREATE TABLE x(a)")
        con.close()

    def test_special_characters_in_db_path_stay_read_only(self):
        for name in ("a#b.sqlite", "a%41b.sqlite", "a b.sqlite", "한글#1.sqlite"):
            sub = self.dir / "p"
            sub.mkdir(exist_ok=True)
            dst = sub / name
            dst.write_bytes(self.db.read_bytes())
            before = sorted(x.name for x in sub.iterdir())
            rows = FP.compute(dst, FP.Registry.from_dir(self.raw))
            self.assertEqual(len(rows), 17, name)
            self.assertEqual(sorted(x.name for x in sub.iterdir()), before, name)       # 잘린 경로에 빈 파일을 만들지 않는다

    def test_missing_db_and_foreign_file_and_no_tables_are_errors(self):
        reg = FP.Registry.from_dir(self.raw)
        with self.assertRaises(FP.PresenceError):
            FP.compute(self.dir / "nope.sqlite", reg)
        junk = self.dir / "junk.sqlite"
        junk.write_bytes(b"not a database" * 100)
        with self.assertRaises(FP.PresenceError):
            FP.compute(junk, reg)
        empty = self.dir / "empty.sqlite"
        sqlite3.connect(empty).close()
        with self.assertRaises(FP.PresenceError):
            FP.compute(empty, reg)

    def test_missing_table_is_skipped_not_fatal(self):
        con = sqlite3.connect(self.db)
        con.execute("DROP TABLE quests")
        con.commit()
        con.close()
        rows = FP.compute(self.db, FP.Registry.from_dir(self.raw))
        self.assertEqual({r["kind"] for r in rows}, {"item", "spell", "npc", "object"})
        self.assertEqual(len(rows), 6 + 3 + 2 + 2)

    def test_summarize_counts_only_empty_rows(self):
        out = FP.run(self.db, self.raw)
        self.assertEqual(out["rows"], 17)
        self.assertEqual(out["empty"], 17 - 3)                   # 한글 이름이 있는 item1, quest11, spell101 은 뺀다
        self.assertEqual(out["by_registry"]["item/stub"], 2)
        self.assertEqual(out["by_registry"]["item/none"], 1)
        self.assertEqual(out["by_registry"]["quest/unchecked"], 2)
        self.assertEqual(out["by_registry_origin"]["item/stub/delta"], 1)
        self.assertEqual(out["flags"]["quest/placeholder"], 1)
        self.assertEqual(out["missing_sources"], [])

    def test_summary_flags_count_only_rows_without_korean_name(self):
        con = sqlite3.connect(self.db)
        con.execute("INSERT INTO items VALUES (7,'있음','[PH] Real Korean',NULL)")      # 한글 이름이 있으니 flags 요약에서 빠진다
        con.commit()
        con.close()
        out = FP.run(self.db, self.raw)
        self.assertNotIn("item/placeholder", out["flags"])
        self.assertEqual(out["flags"]["item/internal"], 1)                              # id 2 만
        rows = FP.compute(self.db, FP.Registry.from_dir(self.raw))
        self.assertIn("placeholder", {f for r in rows if r["kind"] == "item" and r["id"] == 7 for f in r["flags"]})

    def test_summary_has_ko_counts_over_all_rows(self):
        out = FP.run(self.db, self.raw)
        self.assertEqual(out["by_ko"]["item/has"], 1)
        self.assertEqual(out["by_ko"]["item/en_only"], 1)
        self.assertEqual(out["by_ko"]["item/no_record"], 1)
        self.assertEqual(out["by_ko"]["quest/not_asked"], 3)           # 10, 12, 13: 퀘스트 data 도 not_asked
        self.assertEqual(out["by_ko"]["spell/en_only"], 2)

    def test_missing_sources_listed(self):
        (self.raw / FP.FILES["hotfix"]).unlink()
        out = FP.run(self.db, self.raw)
        self.assertEqual(out["missing_sources"], [FP.FILES["hotfix"]])
        self.assertNotIn("item/hotfix_en", out["by_registry"])

    def test_no_forever_presence_table_is_created(self):
        FP.run(self.db, self.raw)
        con = sqlite3.connect(self.db)
        names = {r[0] for r in con.execute("SELECT name FROM sqlite_master")}
        con.close()
        self.assertNotIn("forever_presence", names)


class CliTest(Base):
    def test_build_subcommand(self):
        import contextlib
        import io
        buf = io.StringIO()
        old = B.DB_PATH
        B.DB_PATH = self.db
        try:
            with contextlib.redirect_stdout(buf):
                rc = B.main(["forever-presence", "--raw", str(self.raw)])
        finally:
            B.DB_PATH = old
        self.assertEqual(rc, 0)
        out = json.loads(buf.getvalue())
        self.assertEqual(out["by_registry"]["item/hotfix_en"], 1)

    def test_build_subcommand_missing_db_is_rc2_with_json_error(self):
        import contextlib
        import io
        buf = io.StringIO()
        old = B.DB_PATH
        B.DB_PATH = self.dir / "nowhere.sqlite"
        try:
            with contextlib.redirect_stdout(buf):
                rc = B.main(["forever-presence", "--raw", str(self.raw)])
        finally:
            B.DB_PATH = old
        self.assertEqual(rc, 2)
        self.assertIn("error", json.loads(buf.getvalue()))

    def test_build_subcommand_reports_missing_dir(self):
        import contextlib
        import io
        buf = io.StringIO()
        old = B.DB_PATH
        B.DB_PATH = self.db
        try:
            with contextlib.redirect_stdout(buf):
                rc = B.main(["forever-presence", "--raw", str(self.dir / "nowhere")])
        finally:
            B.DB_PATH = old
        self.assertEqual(rc, 0)                                   # 파일이 없으면 unchecked 로 계산하고 missing_sources 에 적는다
        self.assertEqual(len(json.loads(buf.getvalue())["missing_sources"]), 4)


if __name__ == "__main__":
    unittest.main()
