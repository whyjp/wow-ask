"""client_cache.py 시험(docs/39). 합성 캐시 바이트와 합성 DB 만 쓴다. 실제 게임 폴더는 읽지 않는다.

    python -X utf8 -m unittest discover -s tools/wowf_db -p "test_client_cache.py"
"""
import json
import shutil
import sqlite3
import struct
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import build as B  # noqa: E402
import client_cache as CC  # noqa: E402

QUIET = dict(log=lambda *_: None)
BUILD = 71346


def entry(thash: int, rid: int, body: bytes, status: int = 1) -> bytes:
    return struct.pack("<4siiIIIIB", b"XFTH", 0, 1, 7, thash, rid, len(body), status) + b"\0\0\0" + body


def dbcache(entries: list[bytes], build: int = BUILD) -> bytes:
    return b"XFTH" + struct.pack("<II", 9, build) + b"\x11" * 32 + b"".join(entries)


def item_body(name: str | None, desc: str | None = None) -> bytes:
    """설명이 있으면 맨 앞(오프셋 0), 이름은 그 뒤. 설명이 없으면 4바이트 필드 뒤에 이름."""
    out = b""
    if desc is not None:
        out += desc.encode() + b"\0" + b"\0" * 4
    else:
        out += b"\0" * 4
    if name is not None:
        out += name.encode() + b"\0"
    return out + b"\0" * 20


def gobj_wdb(recs: dict, build: int = BUILD) -> bytes:
    head = b"BOGW" + struct.pack("<I", build) + b"RKok" + struct.pack("<III", 0x100, 4, 0)
    out = b""
    for rid, name in recs.items():
        body = struct.pack("<II", 7, 39) + name.encode() + b"\0" + b"\0" * 20
        out += struct.pack("<II", rid, len(body)) + body
    return head + out + b"\0" * 8


SAVED = '''WowAskDevToolsDB = {
\t["warm"] = {
\t\t["names"] = {
\t\t\t["items"] = {
\t\t\t\t[100] = "애드온 아이템",
\t\t\t\t[101] = "|cffff0000색 코드",
\t\t\t},
\t\t\t["quests"] = {
\t\t\t\t[500] = "애드온 퀘스트",
\t\t\t},
\t\t},
\t\t["done"] = {
\t\t\t["items"] = {
\t\t\t\t[100] = "가짜 이름",
\t\t\t},
\t\t},
\t},
}
'''


def make_db(path: Path) -> None:
    con = sqlite3.connect(path)
    con.executescript("""
    CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
    INSERT INTO meta VALUES('generated_at','2026-12-11T00:00:00');
    CREATE TABLE items(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, ko_source TEXT);
    CREATE TABLE objects(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, ko_source TEXT);
    CREATE TABLE quests(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, ko_source TEXT);
    CREATE TABLE spells(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT);
    CREATE TABLE names_ko(kind TEXT, id INTEGER, name_ko TEXT, name_en TEXT, in_data INTEGER);
    CREATE TABLE value_fills(table_name TEXT NOT NULL, row_id INTEGER NOT NULL, field TEXT NOT NULL, value TEXT, source TEXT, policy_id TEXT NOT NULL, build_id TEXT);
    INSERT INTO items VALUES(1,NULL,'Empty One',NULL),(2,'',NULL,NULL),(3,'기존 이름','Has',NULL),(4,'다른 이름','Other','wago');
    INSERT INTO objects VALUES(10,NULL,'Chest',NULL),(11,'상자','Box',NULL);
    INSERT INTO quests VALUES(20,NULL,'Q',NULL),(21,'퀘스트','Q2','forever');
    INSERT INTO spells VALUES(30,NULL,'S'),(31,'주문','S2');
    INSERT INTO names_ko VALUES('item',1,NULL,'Empty One',1),('item',2,NULL,NULL,1),('item',3,'기존 이름','Has',1),('object',10,NULL,'Chest',1),('quest',20,NULL,'Q',1);
    """)
    con.commit()
    con.close()


class NamePolicyTest(unittest.TestCase):
    def test_rules(self):
        self.assertEqual(CC.check_name("items", "예리한 칼"), "예리한 칼")
        for bad in ("English only", "|cffffffff색|r", "<b>태그</b>", "알 수 없음", "", None, 5, "가" * 90):
            self.assertIsNone(CC.check_name("items", bad), bad)
        self.assertIsNone(CC.check_name("spells", "1.60.0 - 아이템 - 1 단계 - 사냥꾼 5P 보너스"))
        self.assertEqual(CC.check_name("spells", "암습"), "암습")


class ParseDbCacheTest(unittest.TestCase):
    def test_items_and_spells(self):
        data = dbcache([
            entry(CC.TH_ITEM, 1, item_body("이름만")),
            entry(CC.TH_ITEM, 2, item_body("설명 뒤 이름", desc="설명 문장입니다")),
            entry(CC.TH_ITEM, 3, item_body("English", desc="한글 설명뿐")),         # 이름이 한글이 아님: 설명을 이름으로 쓰면 안 된다
            entry(CC.TH_ITEM, 4, b"", status=3),                                      # 서버가 데이터를 주지 않음
            entry(CC.TH_ITEM, 5, item_body("<b>태그</b> 이름")),
            entry(CC.TH_SPELLNAME, 30, "암습".encode() + b"\0"),
            entry(CC.TH_SPELLNAME, 31, "1.60.0 - 아이템 - 내부".encode() + b"\0"),
            entry(0x12345678, 9, "다른표".encode() + b"\0"),
        ])
        r = CC.parse_dbcache(data)
        self.assertEqual(r["build"], BUILD)
        self.assertEqual(r["entries"], 8)
        self.assertFalse(r["truncated"])
        self.assertEqual(r["items"], {1: "이름만", 2: "설명 뒤 이름"})
        self.assertEqual(r["spells"], {30: "암습"})
        self.assertEqual(r["rejected"], {"items": 1, "spells": 1})

    def test_truncated_keeps_complete_entries(self):
        good = entry(CC.TH_ITEM, 1, item_body("이름만"))
        data = dbcache([good, entry(CC.TH_ITEM, 2, item_body("잘린 이름"))])[:-9]
        r = CC.parse_dbcache(data)
        self.assertTrue(r["truncated"])
        self.assertEqual(r["items"], {1: "이름만"})

    def test_bad_headers(self):
        for data in (b"", b"WMOB" + b"\0" * 60, dbcache([])[:3], b"XFTH" + struct.pack("<II", 8, BUILD) + b"\0" * 40):
            with self.assertRaises(CC.CacheError):
                CC.parse_dbcache(data)

    def test_garbage_entry_stops(self):
        data = dbcache([entry(CC.TH_ITEM, 1, item_body("이름만"))]) + b"JUNKJUNK" * 8
        r = CC.parse_dbcache(data)
        self.assertTrue(r["truncated"])
        self.assertEqual(r["items"], {1: "이름만"})


class ParseGameObjectTest(unittest.TestCase):
    def test_names(self):
        r = CC.parse_gameobject_cache(gobj_wdb({7: "모닥불", 8: "English", 9: "<i>태그</i>"}))
        self.assertEqual(r["names"], {7: "모닥불"})
        self.assertEqual(r["records"], 3)
        self.assertEqual(r["invalid"], 2)

    def test_header_errors(self):
        for data in (b"", b"BOMW" + b"\0" * 40, gobj_wdb({7: "모닥불"}).replace(b"RKok", b"RUne", 1)):
            with self.assertRaises(CC.CacheError):
                CC.parse_gameobject_cache(data)


class SavedVarsTest(unittest.TestCase):
    def test_only_names_section(self):
        r = CC.parse_saved_vars(SAVED)
        self.assertEqual(r["items"], {100: "애드온 아이템"})      # 색 코드는 정책에 걸려 빠지고, done 표의 값은 읽지 않는다
        self.assertEqual(r["quests"], {500: "애드온 퀘스트"})
        self.assertEqual(r["spells"], {})

    def test_escapes_and_junk(self):
        text = SAVED.replace("애드온 아이템", '따옴표 \\"이름\\"').replace("[500]", "[99999999999]")
        r = CC.parse_saved_vars(text)
        self.assertEqual(r["items"], {100: '따옴표 "이름"'})
        self.assertEqual(r["quests"], {})


class HarvestTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="cc_test_"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.game = self.tmp / "game"
        (self.game / "Cache" / "ADB" / "koKR").mkdir(parents=True)
        (self.game / "Cache" / "WDB" / "koKR").mkdir(parents=True)
        sv = self.game / "WTF" / "Account" / "ACC" / "SavedVariables"
        sv.mkdir(parents=True)
        (sv / "WowAskDevTools.lua").write_text(SAVED, encoding="utf-8")
        (self.game / CC.DBCACHE_REL).write_bytes(dbcache([entry(CC.TH_ITEM, 1, item_body("캐시 이름")), entry(CC.TH_ITEM, 100, item_body("캐시 우선"))]))
        (self.game / CC.GOBJ_REL).write_bytes(gobj_wdb({7: "모닥불"}))
        self.side = self.tmp / "collected" / "cache_names_ko.json"

    def test_harvest_merges_and_cache_wins(self):
        r = CC.harvest(self.side, self.game, now="2026-12-11", **QUIET)
        d = json.loads(self.side.read_text(encoding="utf-8"))
        self.assertEqual(d["items"]["1"], {"name": "캐시 이름", "src": "client-cache", "build": BUILD, "seen": "2026-12-11"})
        self.assertEqual(d["items"]["100"]["name"], "캐시 우선")           # 캐시와 애드온 값이 모두 있으면 캐시
        self.assertEqual(d["items"]["100"]["src"], "client-cache")
        self.assertEqual(d["quests"]["500"]["src"], "addon-api")
        self.assertEqual(d["objects"]["7"]["name"], "모닥불")
        self.assertEqual(r["sidecar"], {"items": 2, "spells": 0, "objects": 1, "quests": 1})
        self.assertEqual(d["_meta"]["build"], BUILD)

    def test_harvest_is_idempotent_and_updates(self):
        CC.harvest(self.side, self.game, now="2026-12-11", **QUIET)
        first = self.side.read_text(encoding="utf-8")
        CC.harvest(self.side, self.game, now="2026-12-11", **QUIET)
        self.assertEqual(self.side.read_text(encoding="utf-8"), first)
        (self.game / CC.DBCACHE_REL).write_bytes(dbcache([entry(CC.TH_ITEM, 1, item_body("바뀐 이름"))]))
        r = CC.harvest(self.side, self.game, now="2026-12-12", **QUIET)
        self.assertEqual(json.loads(self.side.read_text(encoding="utf-8"))["items"]["1"]["name"], "바뀐 이름")
        self.assertEqual(r["sources"]["dbcache"]["items_added_changed"], (0, 1))

    def test_service_sidecar_is_merged_read_only(self):
        """서비스 워머 사이드카(docs/11 52.4): 같은 폴더의 warm_names_ko.json 을 읽어 addon-api 로 합친다. 캐시 값이 우선이고 파일은 건드리지 않는다."""
        svc = self.side.parent / CC.SERVICE_SIDECAR_NAME
        svc.parent.mkdir(parents=True, exist_ok=True)
        body = {"_meta": {"source": "addon-api"},
                "items": {"1": {"name": "서비스 이름", "seen": "2026-12-11"}, "5": {"name": "서비스 아이템", "seen": "2026-12-11"},
                          "6": {"name": "English only"}, "x": {"name": "키 오류"}},
                "spells": {"30": {"name": "서비스 주문"}}, "quests": {"500": {"name": "서비스 퀘스트"}}}
        svc.write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")
        before = svc.read_bytes()
        r = CC.harvest(self.side, self.game, now="2026-12-11", **QUIET)
        d = json.loads(self.side.read_text(encoding="utf-8"))
        self.assertEqual(d["items"]["1"]["name"], "캐시 이름")             # 캐시 우선
        self.assertEqual(d["items"]["1"]["src"], "client-cache")
        self.assertEqual(d["items"]["5"], {"name": "서비스 아이템", "src": "addon-api", "build": None, "seen": "2026-12-11"})
        self.assertNotIn("6", d["items"])                                 # 한글 없는 값은 규칙으로 거절
        self.assertEqual(d["spells"]["30"]["name"], "서비스 주문")
        self.assertEqual(d["quests"]["500"]["name"], "서비스 퀘스트")      # SavedVariables 값과 서비스 값이 다르면 나중 원천(서비스)이 이긴다
        self.assertEqual(r["sources"]["service_warm"]["items"], 2)
        self.assertEqual(svc.read_bytes(), before)

    def test_service_sidecar_missing_or_broken_is_ignored(self):
        svc = self.side.parent / CC.SERVICE_SIDECAR_NAME
        svc.parent.mkdir(parents=True, exist_ok=True)
        CC.harvest(self.side, self.game, now="2026-12-11", **QUIET)           # 파일 없음
        svc.write_text("{ not json", encoding="utf-8")
        r = CC.harvest(self.side, self.game, now="2026-12-11", **QUIET)       # 깨진 파일: 오류로 멈추지 않는다
        self.assertEqual(r["sources"]["service_warm"], {"items": 0, "spells": 0, "objects": 0, "quests": 0,
                         "items_added_changed": (0, 0), "spells_added_changed": (0, 0), "objects_added_changed": (0, 0), "quests_added_changed": (0, 0)})

    def test_missing_sources_skip(self):
        (self.game / CC.DBCACHE_REL).unlink()
        (self.game / CC.GOBJ_REL).unlink()
        r = CC.harvest(self.side, self.game, now="2026-12-11", **QUIET)
        self.assertNotIn("dbcache", r["sources"])
        self.assertEqual(r["sidecar"]["quests"], 1)

    def test_broken_cache_or_sidecar_writes_nothing(self):
        (self.game / CC.DBCACHE_REL).write_bytes(b"NOPE" * 20)
        with self.assertRaises(CC.CacheError):
            CC.harvest(self.side, self.game, **QUIET)
        self.assertFalse(self.side.exists())
        (self.game / CC.DBCACHE_REL).write_bytes(dbcache([]))
        self.side.parent.mkdir(parents=True)
        self.side.write_text("{ not json", encoding="utf-8")
        with self.assertRaises(CC.CacheError):
            CC.harvest(self.side, self.game, **QUIET)
        self.assertEqual(self.side.read_text(encoding="utf-8"), "{ not json")


class ApplyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="cc_test_"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.db = self.tmp / "local.sqlite"
        make_db(self.db)
        self.side = CC.sidecar_path_for(self.db)
        self.side.parent.mkdir(parents=True)
        self.write({"items": {"1": ("캐시 이름", "client-cache", BUILD, None), "2": ("애드온 이름", "addon-api", None, "2026-12-11"),
                              "3": ("바뀐 이름", "client-cache", BUILD, None), "4": ("또 다른", "client-cache", BUILD, None),
                              "999": ("없는 행", "client-cache", BUILD, None)},
                    "objects": {"10": ("모닥불", "client-cache", BUILD, None)},
                    "quests": {"20": ("애드온 퀘스트", "addon-api", None, "2026-12-11")},
                    "spells": {"30": ("암습", "client-cache", BUILD, None), "31": ("다른 주문", "client-cache", BUILD, None)}})

    def write(self, sections: dict) -> None:
        d: dict = {"_meta": {"source": "client-cache"}}
        for kind in CC.KINDS:
            d[kind] = {k: {"name": n, "src": s, "build": b, "seen": seen or "2026-12-11"} for k, (n, s, b, seen) in sections.get(kind, {}).items()}
        self.side.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")

    def rows(self, table: str) -> dict:
        con = sqlite3.connect(self.db)
        try:
            cols = [r[1] for r in con.execute(f"PRAGMA table_info({table})")]
            return {r[0]: dict(zip(cols[1:], r[1:])) for r in con.execute(f"SELECT * FROM {table}")}
        finally:
            con.close()

    def test_fills_only_empty_and_never_overwrites(self):
        rep = CC.apply(self.db, self.side, strict=True, **QUIET)
        items = self.rows("items")
        self.assertEqual(items[1]["name_ko"], "캐시 이름")
        self.assertEqual(items[1]["ko_source"], f"client-cache@{BUILD}")
        self.assertEqual(items[2]["name_ko"], "애드온 이름")                    # 빈 문자열도 빈 칸
        self.assertEqual(items[2]["ko_source"], "addon-api@2026-12-11")
        self.assertEqual(items[3]["name_ko"], "기존 이름")                      # 덮어쓰지 않는다
        self.assertEqual(items[4], {"name_ko": "다른 이름", "name_en": "Other", "ko_source": "wago"})
        self.assertEqual(rep["items"]["filled"], 2)
        self.assertEqual(rep["items"]["disagree"], 2)
        self.assertEqual(rep["items"]["unknown_id"], 1)
        self.assertEqual(self.rows("objects")[10]["ko_source"], f"client-cache@{BUILD}")
        q = self.rows("quests")
        self.assertEqual(q[20]["name_ko"], "애드온 퀘스트")
        self.assertIsNone(q[20]["ko_source"])                                     # quests.ko_source 는 목표 문장 표시라 쓰지 않는다
        self.assertEqual(self.rows("spells")[30]["name_ko"], "암습")
        self.assertEqual(self.rows("spells")[31]["name_ko"], "주문")
        con = sqlite3.connect(self.db)
        self.assertEqual(con.execute("SELECT name_ko FROM names_ko WHERE kind='item' AND id=1").fetchone()[0], "캐시 이름")
        self.assertEqual(con.execute("SELECT name_ko FROM names_ko WHERE kind='item' AND id=3").fetchone()[0], "기존 이름")
        self.assertEqual(con.execute("SELECT COUNT(*) FROM value_fills WHERE policy_id=?", (CC.POLICY,)).fetchone()[0], 5)
        self.assertEqual(con.execute("SELECT build_id FROM value_fills LIMIT 1").fetchone()[0], "2026-12-11T00:00:00")
        con.close()

    def test_reapply_is_idempotent_and_reverts_removed(self):
        CC.apply(self.db, self.side, strict=True, **QUIET)
        before = {t: self.rows(t) for t in ("items", "objects", "quests", "spells")}
        rep = CC.apply(self.db, self.side, strict=True, **QUIET)
        self.assertEqual({t: self.rows(t) for t in before}, before)
        self.assertEqual(rep["restored"], 5)
        self.write({"items": {"1": ("캐시 이름", "client-cache", BUILD, None)}})          # 나머지는 사이드카에서 지움
        CC.apply(self.db, self.side, strict=True, **QUIET)
        self.assertEqual(self.rows("items")[1]["name_ko"], "캐시 이름")
        self.assertIsNone(self.rows("items")[2]["name_ko"])
        self.assertIsNone(self.rows("items")[2]["ko_source"])
        self.assertIsNone(self.rows("objects")[10]["name_ko"])
        self.assertEqual(self.rows("items")[3]["name_ko"], "기존 이름")
        con = sqlite3.connect(self.db)
        self.assertIsNone(con.execute("SELECT name_ko FROM names_ko WHERE kind='item' AND id=2").fetchone()[0])
        con.close()

    def test_reset_and_foreign_fills_untouched(self):
        con = sqlite3.connect(self.db)
        con.execute("INSERT INTO value_fills VALUES('items',3,'name_ko','기존 이름','wago','ko_fill_client_db2','x')")
        con.commit()
        con.close()
        CC.apply(self.db, self.side, strict=True, **QUIET)
        self.assertEqual(CC.reset(self.db), 5)
        self.assertIsNone(self.rows("items")[1]["name_ko"])
        self.assertEqual(self.rows("items")[3]["name_ko"], "기존 이름")
        con = sqlite3.connect(self.db)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM value_fills").fetchone()[0], 1)
        con.close()

    def test_later_value_change_is_not_reverted_wrongly(self):
        """다른 단계가 같은 칸을 나중에 바꿨으면(값이 달라짐) 되돌리기가 그 값을 지우지 않는다."""
        CC.apply(self.db, self.side, strict=True, **QUIET)
        con = sqlite3.connect(self.db)
        con.execute("UPDATE items SET name_ko='다른 단계 값', ko_source='forever' WHERE id=1")
        con.commit()
        con.close()
        CC.reset(self.db)
        self.assertEqual(self.rows("items")[1]["name_ko"], "다른 단계 값")

    def test_missing_or_broken_sidecar(self):
        r = CC.apply(self.db, self.tmp / "none.json", **QUIET)
        self.assertIn("skipped", r)
        self.side.write_text("{ nope", encoding="utf-8")
        self.assertIn("skipped", CC.apply(self.db, self.side, **QUIET))
        with self.assertRaises(CC.CacheError):
            CC.apply(self.db, self.side, strict=True, **QUIET)
        self.assertIsNone(self.rows("items")[1]["name_ko"])

    def test_sidecar_policy_filters_hand_edits(self):
        d = json.loads(self.side.read_text(encoding="utf-8"))
        d["items"]["1"]["name"] = "|cffff0000악성|r"
        d["items"]["../x"] = {"name": "키 오류"}
        self.side.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        CC.apply(self.db, self.side, strict=True, **QUIET)
        self.assertIsNone(self.rows("items")[1]["name_ko"])

    def test_verify_is_read_only(self):
        before = self.db.read_bytes()
        v = CC.verify(self.db, self.side)
        self.assertEqual(v["items"], {"sidecar": 5, "pass": 2, "same": 0, "disagree": 2, "unknown_id": 1})
        self.assertEqual(self.db.read_bytes(), before)

    def test_build_hooks(self):
        out = B.cmd_build(False, None, db_path=self.db, cache_names_apply=True, log=lambda *_: None)
        self.assertEqual(out["cache_names"]["items"]["filled"], 2)
        self.assertEqual(out["verify"]["items"]["pass"], 2)


if __name__ == "__main__":
    unittest.main()
