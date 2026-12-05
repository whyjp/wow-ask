"""client_wdb.py 시험. 합성 WDB 바이트와 합성 DB만 쓴다(실제 게임 캐시를 읽지 않는다)."""
import json
import sqlite3
import struct
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import client_wdb as CW  # noqa: E402


def record(rid: int, name: str | None, raw: bytes | None = None) -> bytes:
    if raw is None:
        nb = name.encode("utf-8") + b"\x00"
        raw = b"\x00" * 4 + bytes([len(nb)]) + b"\x00" * 10 + nb + b"\x00" * 30
    return struct.pack("<II", rid, len(raw)) + raw


def wdb(records: list[bytes], build: int = 71309, locale: bytes = b"RKok") -> bytes:
    head = b"BOMW" + struct.pack("<I", build) + locale + struct.pack("<III", 0x2B0, 4, 0)
    return head + b"".join(records) + b"\x00" * 8


class ParseTest(unittest.TestCase):
    def test_names_and_invalid(self):
        bad_len = b"\x00" * 4 + bytes([40]) + b"\x00" * 10 + "짧음".encode() + b"\x00"   # 길이가 내용보다 큼
        p = CW.parse_creature_cache(wdb([record(221471, "야전 지휘관 팔란다르"), record(7, "Guard"),
                                         record(8, None, bad_len)]))
        self.assertEqual(p["build"], 71309)
        self.assertEqual(p["locale"], "koKR")
        self.assertEqual(p["names"], {221471: "야전 지휘관 팔란다르"})
        self.assertEqual((p["records"], p["invalid"]), (3, 2))          # 한글 없는 이름, 길이 불일치

    def test_header_errors(self):
        with self.assertRaises(CW.WdbError):
            CW.parse_creature_cache(b"XXXX" + b"\x00" * 30)
        with self.assertRaises(CW.WdbError):
            CW.parse_creature_cache(wdb([], locale=b"SUne"))


def make_db(path: Path) -> None:
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT)")
    con.execute("INSERT INTO meta VALUES('generated_at', 'T0')")
    con.execute("CREATE TABLE npcs(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, ko_source TEXT)")
    con.execute("CREATE TABLE names_ko(kind TEXT, id INTEGER, name_ko TEXT, name_en TEXT, in_data INTEGER)")
    con.executemany("INSERT INTO npcs VALUES(?,?,?,?)", [
        (1, None, "Field Captain Palandar", None),        # 빈 칸 → 채움
        (2, "옛 이름", "Old", "foreverdb@v1"),             # forever-db 값 → 승격
        (3, "점박이토끼", "Spotted Rabbit", None),          # QuestieDB l10n → 그대로, 다름으로 셈
        (4, "같은 이름", "Same", "wago:Creature@71139"),     # wago 값과 같음 → 그대로
    ])
    con.executemany("INSERT INTO names_ko VALUES('npc', ?, ?, ?, 1)", [(1, None, "Field Captain Palandar")])
    con.commit()
    con.close()


class HarvestApplyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.root = self.d / "game"
        (self.root / CW.CACHE_REL).parent.mkdir(parents=True)
        self.db = self.d / "local.sqlite"
        self.side = CW.sidecar_path_for(self.db)
        make_db(self.db)

    def tearDown(self):
        self.tmp.cleanup()

    def write_cache(self, recs, build=71309):
        (self.root / CW.CACHE_REL).write_bytes(wdb(recs, build))

    def test_harvest_accumulates(self):
        self.write_cache([record(1, "야전 지휘관 팔란다르"), record(2, "새 이름")])
        r = CW.harvest(self.side, self.root, now="2026-12-05", log=lambda *_: None)
        self.assertEqual((r["added"], r["sidecar_names"]), (2, 2))
        self.write_cache([record(9, "다른 NPC")], build=71400)            # 캐시가 비워진 뒤에도 앞 이름은 남는다
        r = CW.harvest(self.side, self.root, now="2026-12-06", log=lambda *_: None)
        self.assertEqual((r["added"], r["sidecar_names"]), (1, 3))
        side = json.loads(self.side.read_text(encoding="utf-8"))
        self.assertEqual(side["names"]["1"], {"name": "야전 지휘관 팔란다르", "build": 71309, "seen": "2026-12-05"})
        self.assertEqual(side["_meta"]["build"], 71400)

    def test_harvest_without_cache_keeps_sidecar(self):
        r = CW.harvest(self.side, self.d / "nogame", log=lambda *_: None)
        self.assertIn("skipped", r)
        self.assertFalse(self.side.exists())

    def test_apply_fill_rules_and_idempotent(self):
        self.write_cache([record(1, "야전 지휘관 팔란다르"), record(2, "새 이름"), record(3, "북극 토끼"),
                          record(4, "같은 이름"), record(99, "없는 NPC")])
        CW.harvest(self.side, self.root, now="2026-12-05", log=lambda *_: None)
        for new in (1, 0):                                             # 다시 돌려도 같은 값(새로 채운 수만 0)
            r = CW.apply(self.db, None, log=lambda *_: None)
            self.assertEqual((r["filled"], r["new"], r["unknown_npc_ids"], r["disagree"]), (2, new, 1, 1))
        con = sqlite3.connect(self.db)
        rows = dict((i, (n, s)) for i, n, s in con.execute("SELECT id, name_ko, ko_source FROM npcs"))
        self.assertEqual(rows[1], ("야전 지휘관 팔란다르", "client-wdb@71309"))
        self.assertEqual(rows[2], ("새 이름", "client-wdb@71309"))
        self.assertEqual(rows[3], ("점박이토끼", None))
        self.assertEqual(rows[4], ("같은 이름", "wago:Creature@71139"))
        self.assertEqual(con.execute("SELECT name_ko FROM names_ko WHERE id=1").fetchone()[0], "야전 지휘관 팔란다르")
        self.assertEqual(con.execute("SELECT COUNT(*) FROM value_fills WHERE policy_id='ko_fill_client_wdb'").fetchone()[0], 2)
        rep = json.loads(con.execute("SELECT value FROM meta WHERE key='client_wdb_report'").fetchone()[0])
        self.assertEqual(rep["disagree_sample"], [[3, "점박이토끼", "북극 토끼"]])
        con.close()

    def test_apply_without_sidecar_skips(self):
        self.assertIn("skipped", CW.apply(self.db, None, log=lambda *_: None))


if __name__ == "__main__":
    unittest.main()
