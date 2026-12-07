"""client_wdb.py 시험. 합성 WDB 바이트와 합성 DB만 쓴다. 실제 캐시 사본 시험(RealCacheTest)만 예외로, 캐시가 있을 때
읽기 전용으로 돈다(게임 폴더에 쓰지 않는다)."""
import contextlib
import hashlib
import io
import json
import os
import shutil
import sqlite3
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import build as B  # noqa: E402
import client_wdb as CW  # noqa: E402
from test_build import fake_fetch, make_lock  # noqa: E402

QUIET = dict(log=lambda *_: None)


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
        self.assertEqual((p["records"], p["invalid"], p["no_hangul"]), (3, 1, 1))

    def test_name_policy(self):
        self.assertEqual(CW.clean_name("야전 지휘관")[0], "ok")
        self.assertEqual(CW.clean_name("Guard 가")[0], "mixed")              # 한글+라틴: 클라이언트 값 그대로, mixed 로 셈
        self.assertEqual(CW.clean_name("Generic Hunter Pet")[0], "no_hangul")  # 한글 없음: 쓰지 않음(name_ko NULL 유지)
        for bad in ("경비​병", "경비\u0085병", "경비­병", "경비﻿병", "경비\x07병", "", "   ", "가" * 101, None):
            self.assertEqual(CW.clean_name(bad)[0], "bad", repr(bad))   # Cf(ZWSP, SHY, BOM), C1, C0, 빈 값, 너무 김
        p = CW.parse_creature_cache(wdb([record(1, "경비​병"), record(2, "Guard 가"), record(3, "MK-II 로봇")]))
        self.assertEqual(p["names"], {2: "Guard 가", 3: "MK-II 로봇"})
        self.assertEqual((p["invalid"], p["mixed"]), (1, 2))

    def test_name_normalization(self):
        self.assertEqual(CW.clean_name(" " + "가" * 99 + " "), ("ok", "가" * 99))    # 공백을 뺀 뒤 길이를 잰다
        self.assertEqual(CW.clean_name("야전\u00a0지휘관\u3000팔란다르"), ("ok", "야전 지휘관 팔란다르"))  # Zs 는 일반 공백으로
        self.assertEqual(CW.clean_name("야전\u2028지휘관")[0], "bad")                   # Zl
        self.assertEqual(CW.clean_name("야전\u2029지휘관")[0], "bad")                   # Zp
        import unicodedata
        self.assertEqual(CW.clean_name(unicodedata.normalize("NFD", "팔란다르")), ("ok", "팔란다르"))   # NFD → NFC
        self.assertEqual(CW.clean_name("Ｇ가")[0], "mixed")                             # 전각 라틴
        self.assertEqual(CW.clean_name("Жук 가")[0], "mixed")                           # 키릴
        self.assertEqual(CW.clean_name("ㄱ가")[0], "ok")                                # 한글 자모는 한글
        self.assertEqual(CW.clean_name("1호 경비병")[0], "ok")                          # 숫자는 글자가 아니다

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
        (2, "옛 이름", "Old", "foreverdb@v1"),             # forever-db 값 → 승격, 이전 값 보존
        (3, "점박이토끼", "Spotted Rabbit", None),          # QuestieDB l10n → 그대로, 다름으로 셈
        (4, "같은 이름", "Same", "wago:Creature@71139"),     # wago 값과 같음 → 그대로
    ])
    con.executemany("INSERT INTO names_ko VALUES('npc', ?, ?, ?, 1)",
                    [(1, None, "Field Captain Palandar"), (2, "옛 이름", "Old")])
    con.commit()
    con.close()


def dump(db: Path) -> dict:
    con = sqlite3.connect(db)
    try:
        src = "ko_source" if any(r[1] == "ko_source" for r in con.execute("PRAGMA table_info(npcs)")) else "NULL"
        out = {"npcs": sorted(con.execute(f"SELECT id, name_ko, {src} FROM npcs")),
               "names_ko": sorted(con.execute("SELECT id, name_ko FROM names_ko"), key=repr), "fills": []}
        if con.execute("SELECT 1 FROM sqlite_master WHERE name='value_fills'").fetchone():
            out["fills"] = sorted(con.execute("SELECT row_id, final_value, source FROM value_fills "
                                              "WHERE policy_id='ko_fill_client_wdb'"))
        return out
    finally:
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

    def harvest_all(self):
        self.write_cache([record(1, "야전 지휘관 팔란다르"), record(2, "새 이름"), record(3, "북극 토끼"),
                          record(4, "같은 이름"), record(99, "없는 NPC")])
        CW.harvest(self.side, self.root, now="2026-12-05", **QUIET)

    def test_harvest_accumulates(self):
        self.write_cache([record(1, "야전 지휘관 팔란다르"), record(2, "새 이름")])
        r = CW.harvest(self.side, self.root, now="2026-12-05", **QUIET)
        self.assertEqual((r["added"], r["sidecar_names"]), (2, 2))
        self.write_cache([record(9, "다른 NPC")], build=71400)            # 캐시가 비워진 뒤에도 앞 이름은 남는다
        r = CW.harvest(self.side, self.root, now="2026-12-06", **QUIET)
        self.assertEqual((r["added"], r["sidecar_names"]), (1, 3))
        side = json.loads(self.side.read_text(encoding="utf-8"))
        self.assertEqual(side["names"]["1"], {"name": "야전 지휘관 팔란다르", "build": 71309, "seen": "2026-12-05"})
        self.assertEqual(side["_meta"]["build"], 71400)

    def test_harvest_without_cache_keeps_sidecar(self):
        r = CW.harvest(self.side, self.d / "nogame", **QUIET)
        self.assertIn("skipped", r)
        self.assertFalse(self.side.exists())

    def test_apply_fill_rules_and_idempotent(self):
        self.harvest_all()
        for _ in range(2):                                             # 다시 돌려도 같은 값과 같은 보고
            r = CW.apply(self.db, None, **QUIET)
            self.assertEqual((r["filled"], r["new"], r["replaced_foreverdb"], r["unknown_npc_ids"], r["disagree"]),
                             (2, 1, 1, 1, 1))
        con = sqlite3.connect(self.db)
        rows = dict((i, (n, s)) for i, n, s in con.execute("SELECT id, name_ko, ko_source FROM npcs"))
        self.assertEqual(rows[1], ("야전 지휘관 팔란다르", "client-wdb@71309"))
        self.assertEqual(rows[2], ("새 이름", "client-wdb@71309"))
        self.assertEqual(rows[3], ("점박이토끼", None))
        self.assertEqual(rows[4], ("같은 이름", "wago:Creature@71139"))
        self.assertEqual(con.execute("SELECT name_ko FROM names_ko WHERE id=1").fetchone()[0], "야전 지휘관 팔란다르")
        rep = json.loads(con.execute("SELECT value FROM meta WHERE key='client_wdb_report'").fetchone()[0])
        self.assertEqual(rep["disagree_sample"], [[3, "점박이토끼", "북극 토끼", None]])
        self.assertEqual(rep["replaced_sample"], [[2, "옛 이름", "새 이름", "foreverdb@v1"]])   # 승격 전 값이 재실행 뒤에도 남는다
        self.assertEqual(con.execute("SELECT name_ko, ko_source FROM client_wdb_prev WHERE npc_id=2").fetchone(),
                         ("옛 이름", "foreverdb@v1"))
        fills = dict(con.execute("SELECT row_id, source FROM value_fills WHERE policy_id='ko_fill_client_wdb'"))
        self.assertEqual(set(fills), {1, 2})
        self.assertIn("이전 foreverdb@v1: 옛 이름", fills[2])
        con.close()

    def test_removed_sidecar_id_restores_previous_value(self):
        self.harvest_all()
        CW.apply(self.db, None, **QUIET)
        side = json.loads(self.side.read_text(encoding="utf-8"))
        del side["names"]["2"], side["names"]["1"]
        self.side.write_text(json.dumps(side, ensure_ascii=False), encoding="utf-8")
        CW.apply(self.db, None, **QUIET)
        d = dump(self.db)
        npcs = {i: (n, s) for i, n, s in d["npcs"]}
        self.assertEqual(npcs[1], (None, None))
        self.assertEqual(npcs[2], ("옛 이름", "foreverdb@v1"))
        self.assertIn((2, "옛 이름"), d["names_ko"])
        wdb_rows = {i for i, (_, s) in npcs.items() if (s or "").startswith("client-wdb@")}
        self.assertEqual(wdb_rows, {f[0] for f in d["fills"]})               # npcs 와 value_fills 가 일치한다

    def test_reset_returns_to_pre_fill_state(self):
        before = dump(self.db)
        self.harvest_all()
        CW.apply(self.db, None, **QUIET)
        self.assertEqual(CW.reset(self.db), 2)
        after = dump(self.db)
        self.assertEqual((after["npcs"], after["names_ko"], after["fills"]), (before["npcs"], before["names_ko"], []))

    def test_apply_without_sidecar_skips(self):
        self.assertIn("skipped", CW.apply(self.db, None, **QUIET))

    def test_missing_sidecar_resets_previous_fills(self):
        before = dump(self.db)
        self.harvest_all()
        CW.apply(self.db, None, **QUIET)
        self.side.unlink()
        r = CW.apply(self.db, None, **QUIET)
        self.assertEqual(r["reset"], 2)
        after = dump(self.db)
        self.assertEqual((after["npcs"], after["names_ko"], after["fills"]), (before["npcs"], before["names_ko"], []))

    def write_side(self, obj):
        self.side.parent.mkdir(parents=True, exist_ok=True)
        self.side.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")

    def test_sidecar_keys_are_normalized(self):
        self.write_side({"names": {"0001": {"name": "앞 0 이름", "build": {"x": 1}}, "1": {"name": "같은 id", "build": 5},
                                   "\uff12": {"name": "전각 숫자"}, "\u00b2": {"name": "위 첨자"}, "-3": {"name": "음수"},
                                   "4": {"name": "같은 이름", "build": True}}})
        side = CW.read_sidecar(self.side)
        self.assertEqual(side["names"], {"1": {"name": "앞 0 이름", "build": None, "seen": None},
                                         "4": {"name": "같은 이름", "build": None, "seen": None}})
        self.assertEqual(side["duplicate_ids"], 1)
        r = CW.apply(self.db, None, **QUIET)                                  # IntegrityError 없이
        self.assertEqual(r["filled"], 1)
        self.assertEqual(dict((i, n) for i, n, _ in dump(self.db)["npcs"])[1], "앞 0 이름")

    def test_sidecar_long_numeric_key_is_dropped_not_crash(self):
        """4,300자리를 넘는 숫자 키는 int() 가 ValueError 를 낸다. 항목만 버리고 센다(strict 든 아니든)."""
        self.write_side({"names": {"9" * 5000: {"name": "가"}, "1" * 11: {"name": "나"}, "0000000001": {"name": "앞 0"},
                                   "1": {"name": "같은 id"}}})
        for strict in (True, False):
            side = CW.read_sidecar(self.side, strict=strict)
            self.assertEqual(list(side["names"]), ["1"])
            self.assertEqual(side["long_keys"], 2)
            self.assertEqual(side["duplicate_ids"], 1)
        self.assertEqual(CW.apply(self.db, None, strict=True, **QUIET)["filled"], 1)
        self.write_cache([record(2, "새 이름")])
        CW.harvest(self.side, self.root, now="2026-12-05", **QUIET)           # --npc-names 도 트레이스백 없이
        saved = json.loads(self.side.read_text(encoding="utf-8"))
        self.assertEqual(sorted(saved["names"], key=int), ["1", "2"])
        self.assertNotIn("long_keys", saved)

    def test_programming_error_in_apply_rolls_back(self):
        """apply 도중 TypeError·KeyError 가 나면 한 트랜잭션이 되돌려져 DB 가 이전 채움 상태 그대로다."""
        self.harvest_all()
        CW.apply(self.db, None, **QUIET)
        before = dump(self.db)
        bad = {"_meta": {}, "names": {"1": {"name": "다른 이름", "build": 1}, "2": {"build": 1}}}   # 2 는 "name" 이 없다
        with mock.patch.object(CW, "read_sidecar", return_value=bad):
            with self.assertRaises(KeyError):
                CW.apply(self.db, None, **QUIET)
        self.assertEqual(dump(self.db), before)

    def test_sidecar_names_not_object(self):
        for bad in ([1], "x", None, 3):
            self.write_side({"names": bad})
            r = CW.apply(self.db, None, **QUIET)
            self.assertIn("skipped", r, bad)
            with self.assertRaises(CW.WdbError):
                CW.apply(self.db, None, strict=True, **QUIET)

    def test_broken_sidecar(self):
        self.side.parent.mkdir(parents=True, exist_ok=True)
        self.side.write_text("{broken", encoding="utf-8")
        self.assertIn("skipped", CW.apply(self.db, None, **QUIET))          # 배포 경로는 건너뛴다
        with self.assertRaises(CW.WdbError):
            CW.apply(self.db, None, strict=True, **QUIET)                    # --npc-names 는 실패


class VerifyTest(HarvestApplyTest):
    """반영 전 검증 보고(verify, 읽기 전용)와 재적용 결정성(docs/14 43.6)."""

    def write_vside(self):
        con = sqlite3.connect(self.db)
        con.executemany("INSERT INTO npcs VALUES(?, NULL, ?, NULL)", [(5, "Markup"), (6, "Cache Symbol")])
        con.commit()
        con.close()
        tip = {"build": None, "seen": "2026-12-05", "src": "addon-tooltip"}
        names = {"99": dict(tip, name="없는 NPC"), "5": dict(tip, name="|cffff0000색깔|r"), "4": dict(tip, name="같은 이름"),
                 "3": dict(tip, name="북극 토끼"), "2": dict(tip, name="새 이름"), "1": dict(tip, name="야전 지휘관 팔란다르", alt=["다른 이름"]),
                 "6": {"name": "캐시 이름★", "build": 71309, "seen": "2026-12-05"}}       # 캐시 학습분도 이름 규칙을 적용(symbol)
        self.side.parent.mkdir(parents=True, exist_ok=True)
        self.side.write_text(json.dumps({"_meta": {}, "names": names}, ensure_ascii=False), encoding="utf-8")   # id 순이 아닌 파일

    def test_verify_report(self):
        self.write_vside()
        before = (self.db.read_bytes(), self.side.read_bytes())
        r = CW.verify(self.db)
        self.assertEqual(before, (self.db.read_bytes(), self.side.read_bytes()))   # 읽기 전용
        self.assertEqual((r["sidecar_names"], r["pass"], r["same"], r["disagree"], r["conflict"], r["rejected"]), (7, 2, 1, 1, 1, 3))
        self.assertEqual(r["reject_reasons"], {"markup": 1, "symbol": 1, "unknown_id": 1})
        self.assertEqual(r["reject_list"], [[5, "markup"], [6, "symbol"], [99, "unknown_id"]])     # id 순
        self.assertEqual(r["disagree_list"], [[3, "점박이토끼", "북극 토끼", None]])   # l10n 값과 다름: 반영하지 않음
        self.assertEqual(r["conflict_list"], [[1, "야전 지휘관 팔란다르", ["다른 이름"]]])
        self.assertNotIn("character", json.dumps(r))
        self.assertIn("error", CW.verify(self.d / "none.sqlite"))

    def test_verify_after_apply_is_same_judgement(self):
        self.write_vside()
        r0 = CW.verify(self.db)
        a = CW.apply(self.db, None, **QUIET)
        self.assertEqual((a["filled"], a["rejected"], a["unknown_npc_ids"], a["disagree"]), (2, 2, 1, 1))   # 규칙 위반 5 는 반영하지 않음
        self.assertIsNone(dict((i, n) for i, n, _ in dump(self.db)["npcs"])[5])
        r1 = CW.verify(self.db)                                     # 이미 반영한 DB 에서도 같은 판정
        self.assertEqual({k: v for k, v in r1.items()}, r0)

    def rows_hash(self, db):
        con = sqlite3.connect(db)
        try:
            h = hashlib.sha256()
            for q in ("SELECT id, name_ko, ko_source FROM npcs ORDER BY id", "SELECT kind, id, name_ko FROM names_ko ORDER BY kind, id",
                      "SELECT table_name, row_id, field, final_value, source, policy_id, build_id FROM value_fills ORDER BY row_id, source",
                      "SELECT npc_id, name_ko, ko_source FROM client_wdb_prev ORDER BY npc_id"):
                h.update(repr(list(con.execute(q))).encode())
            return h.hexdigest()
        finally:
            con.close()

    def test_rebuild_is_deterministic(self):
        self.write_vside()
        base = self.d / "base.sqlite"
        shutil.copy(self.db, base)
        CW.apply(self.db, self.side, **QUIET)
        h1 = self.rows_hash(self.db)
        CW.apply(self.db, self.side, **QUIET)                       # 같은 DB 에 다시
        self.assertEqual(self.rows_hash(self.db), h1)
        other = self.d / "other.sqlite"
        shutil.copy(base, other)
        CW.apply(other, self.side, **QUIET)                         # 같은 원본에서 새로
        self.assertEqual(self.rows_hash(other), h1)

    def test_build_cli_verify(self):
        self.write_vside()
        out = io.StringIO()
        with mock.patch.object(B, "DB_PATH", self.db), contextlib.redirect_stdout(out):
            self.assertEqual(B.main(["npc-names-verify"]), 0)
        self.assertEqual(json.loads(out.getvalue())["rejected"], 3)


class AddonSourceTest(HarvestApplyTest):
    """애드온 툴팁 수집분(src addon-tooltip, docs/14 43절): 사이드카 병합 검증, 적용, 캐시 학습분과 섞였을 때 되돌리기·재실행."""

    def test_merge_addon_rejects_markup_and_symbols(self):
        r = CW.merge_addon(self.side, {1: "|cffff0000색깔|r", 2: "<b>굵게</b>", 3: "이모지😀", 4: "별★표", 5: "세미콜론;이름",
                                       6: "\"꽃미남\" 던컨", 7: "기계타조 (Red/Blue)", 8: "Henria Derth <늑대 조련사>", 9: "Ⅳ 경비병",
                                       10: "중·점 이름", 11: "SI:7 요원", 12: "유도 로봇 OOX-17/TN"}, "2026-12-05")
        self.assertEqual(r["reject_reasons"], {"markup": 2, "symbol": 3})
        self.assertEqual(sorted(CW.read_sidecar(self.side)["names"], key=int), [str(i) for i in range(6, 13)])

    def test_addon_name_check_matches_db_shapes(self):
        for n in ("[NOT USED] 죽음의발톱 새끼용", "환영: 검은용혈족", "매트윈 \"Q\" 폰스", "늑대 조련사", "O'Neil 경비병"):
            self.assertIsNone(CW.addon_name_check(n)[0], n)
        self.assertEqual(CW.addon_name_check("가" * 41)[0], "long")
        self.assertEqual(CW.addon_name_check("가" * 30, CW.LEARN_NAME_MAX)[0], "long")

    def test_merge_addon_validates(self):
        r = CW.merge_addon(self.side, {1: "야전 지휘관 팔란다르", "2": "새 이름", 5: "알 수 없음", 6: "Guard", 7: "가" * 41,
                                       "0": "영", "abc": "가", "1" * 11: "가", 8: "경비\u200b병", 9: None}, "2026-12-05")
        self.assertEqual((r["added"], r["changed"], r["same"], r["rejected"]), (2, 0, 0, 8))
        self.assertEqual(CW.merge_addon(self.side, {True: "참"}, "2026-12-05")["rejected"], 1)   # bool 키는 id 가 아니다
        side = json.loads(self.side.read_text(encoding="utf-8"))
        self.assertEqual(side["names"], {"1": {"name": "야전 지휘관 팔란다르", "build": None, "seen": "2026-12-05", "src": "addon-tooltip"},
                                         "2": {"name": "새 이름", "build": None, "seen": "2026-12-05", "src": "addon-tooltip"}})
        r = CW.merge_addon(self.side, {1: "야전 지휘관 팔란다르", 2: "다른 이름"}, "2026-12-06")
        self.assertEqual((r["added"], r["changed"], r["same"]), (0, 1, 1))
        self.assertEqual(CW.read_sidecar(self.side)["names"]["2"], {"name": "다른 이름", "build": None, "seen": "2026-12-06",
                                                                    "src": "addon-tooltip", "alt": ["새 이름"]})   # 앞 이름은 alt 에
        self.assertEqual(CW.merge_addon(self.side, {3: "가" * 40}, "bad-day")["added"], 1)   # 40자는 받는다, 날짜 형식이 틀리면 오늘
        self.assertRegex(CW.read_sidecar(self.side)["names"]["3"]["seen"], r"^\d{4}-\d{2}-\d{2}$")

    def test_merge_addon_broken_sidecar_is_not_overwritten(self):
        self.side.parent.mkdir(parents=True, exist_ok=True)
        self.side.write_text("{broken", encoding="utf-8")
        with self.assertRaises(CW.WdbError):
            CW.merge_addon(self.side, {1: "이름"}, "2026-12-05")
        self.assertEqual(self.side.read_text(encoding="utf-8"), "{broken")

    def test_apply_addon_source(self):
        CW.merge_addon(self.side, {1: "야전 지휘관 팔란다르", 2: "새 이름", 3: "북극 토끼", 99: "없는 NPC"}, "2026-12-05")
        r = CW.apply(self.db, None, **QUIET)
        self.assertEqual((r["filled"], r["new"], r["replaced_foreverdb"], r["unknown_npc_ids"], r["disagree"]), (2, 1, 1, 1, 1))
        self.assertEqual(r["filled_by_source"], {"client-wdb": 0, "addon-tooltip": 2})
        d = dump(self.db)
        npcs = {i: (n, s) for i, n, s in d["npcs"]}
        self.assertEqual(npcs[1], ("야전 지휘관 팔란다르", "addon-tooltip@2026-12-05"))
        self.assertEqual(npcs[2], ("새 이름", "addon-tooltip@2026-12-05"))
        self.assertEqual(npcs[3], ("점박이토끼", None))                         # l10n 값은 덮어쓰지 않는다
        self.assertTrue(all("koKR addon tooltip" in f[2] for f in d["fills"]), d["fills"])
        self.assertIn((1, "야전 지휘관 팔란다르"), d["names_ko"])

    def test_mixed_sources_idempotent_and_reset(self):
        before = dump(self.db)
        self.write_cache([record(1, "야전 지휘관 팔란다르")])
        CW.harvest(self.side, self.root, now="2026-12-05", **QUIET)
        CW.merge_addon(self.side, {2: "새 이름"}, "2026-12-05")
        CW.apply(self.db, None, **QUIET)
        first = dump(self.db)
        r = CW.apply(self.db, None, **QUIET)                                 # 다시 돌려도 같은 결과(이전 채움을 되돌린 뒤 다시 판단)
        self.assertEqual(dump(self.db), first)
        self.assertEqual(r["filled_by_source"], {"client-wdb": 1, "addon-tooltip": 1})
        npcs = {i: s for i, _, s in first["npcs"]}
        self.assertEqual((npcs[1], npcs[2]), ("client-wdb@71309", "addon-tooltip@2026-12-05"))
        self.assertEqual(CW.reset(self.db), 2)                                # 두 출처 모두 되돌린다
        after = dump(self.db)
        self.assertEqual((after["npcs"], after["names_ko"], after["fills"]), (before["npcs"], before["names_ko"], []))

    def test_conflict_between_sources_latest_wins(self):
        self.write_cache([record(1, "캐시 이름")])
        CW.harvest(self.side, self.root, now="2026-12-05", **QUIET)
        r = CW.merge_addon(self.side, {1: "툴팁 이름"}, "2026-12-06")         # 같은 id 를 툴팁이 다르게 읽음: 충돌로 세고 최신 값
        self.assertEqual(r["changed"], 1)
        self.assertEqual(CW.read_sidecar(self.side)["names"]["1"]["src"], "addon-tooltip")
        h = CW.harvest(self.side, self.root, now="2026-12-07", **QUIET)       # 다음 캐시 학습이 다시 다르게 보면 그 값(src 없음)
        self.assertEqual(h["changed"], 1)
        self.assertNotIn("src", CW.read_sidecar(self.side)["names"]["1"])

    def test_harvest_keeps_addon_entries(self):
        CW.merge_addon(self.side, {2: "새 이름"}, "2026-12-05")
        self.write_cache([record(1, "야전 지휘관 팔란다르")])
        CW.harvest(self.side, self.root, now="2026-12-05", **QUIET)
        names = CW.read_sidecar(self.side)["names"]
        self.assertEqual(names["2"]["src"], "addon-tooltip")
        self.assertNotIn("src", names["1"])

    def test_placeholder_in_sidecar_is_ignored(self):
        self.write_side({"names": {"1": {"name": "알 수 없음", "src": "addon-tooltip"}, "2": {"name": "새 이름", "src": "weird"}}})
        names = CW.read_sidecar(self.side)["names"]
        self.assertEqual(list(names), ["2"])
        self.assertNotIn("src", names["2"])                                   # 모르는 src 는 캐시 학습분으로 본다


class BuildPathTest(unittest.TestCase):
    """배포 경로(전체 build)는 캐시를 읽지 않고, --npc-names 만 읽는다. CLI 오류는 짧은 메시지와 비0 종료."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="wowf_wdb_"))
        self.lock = self.dir / "SOURCES.lock.json"
        B.write_json(self.lock, make_lock())
        self.raw, self.db, self.lic = self.dir / "raw", self.dir / "local.sqlite", self.dir / "licenses"
        self.root = self.dir / "game"
        (self.root / CW.CACHE_REL).parent.mkdir(parents=True)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def build(self, **kw):
        return B.cmd_build(False, kw.pop("only", None), self.raw, self.db, self.lic, self.lock,
                           log=lambda *a: None, fetch=fake_fetch([]), **kw)

    def test_full_build_never_reads_cache(self):
        side = CW.sidecar_path_for(self.db)
        side.parent.mkdir(parents=True, exist_ok=True)
        side.write_text(json.dumps({"names": {"240": {"name": "다른 이름", "build": 1}}}, ensure_ascii=False),
                        encoding="utf-8")
        (self.root / CW.CACHE_REL).write_bytes(wdb([record(240, "캐시 이름")]))
        boom = mock.Mock(side_effect=AssertionError("배포 경로에서 캐시를 읽음"))
        with mock.patch.object(CW, "harvest", boom), mock.patch.object(CW, "parse_creature_cache", boom), \
                mock.patch.dict(os.environ, {"WOWF_GAME_ROOT": str(self.root)}):
            out = self.build(game_root=str(self.root))
        boom.assert_not_called()
        self.assertEqual(out["npc_names"]["disagree"], 1)                    # l10n 값(치안대장 더그한)은 그대로

    def test_bad_sidecar_does_not_stop_full_build(self):
        side = CW.sidecar_path_for(self.db)
        side.parent.mkdir(parents=True, exist_ok=True)
        side.write_text('{"names": [1]}', encoding="utf-8")
        out = self.build()
        self.assertIn("skipped", out["npc_names"])
        for k in ("reward_links", "overrides", "validate"):                  # 이후 단계가 돈다
            self.assertIn(k, out)
        with mock.patch.object(CW, "apply", side_effect=sqlite3.OperationalError("boom")):
            out = self.build()
        self.assertIn("error", out["npc_names"])
        self.assertIn("validate", out)

    def test_programming_error_is_not_swallowed(self):
        """입력 오류는 npc_names.error 로 남기고 넘어가지만, TypeError·KeyError 는 build 를 실패시킨다."""
        self.build()
        for exc in (TypeError("x"), KeyError("y")):
            with mock.patch.object(CW, "apply", side_effect=exc):
                with self.assertRaises(type(exc)):
                    self.build()
        for exc in (CW.WdbError("w"), sqlite3.OperationalError("s"), OSError("o"), ValueError("v")):
            with mock.patch.object(CW, "apply", side_effect=exc):
                self.assertIn("error", self.build()["npc_names"])

    def test_wago_and_foreverdb_paths_reset_first(self):
        """--wago, --foreverdb 는 reset → 자기 채움 → 사이드카 적용 순서다(전체 build 와 같은 결과를 고정)."""
        self.build()
        calls = []

        def rec(name, ret=None):
            return lambda *a, **k: calls.append(name) or (ret if ret is not None else {})
        stubs = {n: rec(n) for n in ("apply_wago", "apply_wowsims", "apply_training", "apply_openmap", "apply_leatrix",
                                     "apply_travel", "apply_validate", "pin_foreverdb")}
        stubs["apply_foreverdb"] = rec("apply_foreverdb")
        stubs["fetch_sources"] = rec("fetch_sources")
        for flag in ("wago", "foreverdb"):
            calls.clear()
            with contextlib.ExitStack() as st:
                for n, f in stubs.items():
                    st.enter_context(mock.patch.object(B, n, f))
                st.enter_context(mock.patch.object(B.RL, "apply", rec("reward_links")))
                st.enter_context(mock.patch.object(B.OV, "apply_sync", rec("overrides")))
                st.enter_context(mock.patch.object(CW, "reset", rec("reset", 0)))
                st.enter_context(mock.patch.object(CW, "apply", rec("cw_apply")))
                self.build(only="sqlite", **{flag: True})
            own = "apply_wago" if flag == "wago" else "apply_foreverdb"
            self.assertIn("reset", calls, flag)
            self.assertLess(calls.index("reset"), calls.index(own), flag)
            self.assertLess(calls.index(own), calls.index("cw_apply"), flag)
            self.assertLess(calls.index("apply_foreverdb"), calls.index("cw_apply"), flag)

    def test_npc_names_reads_cache(self):
        self.build()
        (self.root / CW.CACHE_REL).write_bytes(wdb([record(240, "캐시 이름")]))
        with mock.patch.object(CW, "harvest", wraps=CW.harvest) as h:
            out = self.build(npc_names=True, game_root=str(self.root))
        h.assert_called_once()
        self.assertEqual(out["harvest"]["added"], 1)

    def run_main(self, *args):
        orig = B.cmd_build
        err = io.StringIO()
        with mock.patch.object(B, "cmd_build", lambda *a, **kw: orig(*a, db_path=self.db, **kw)), \
                contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            rc = B.main(list(args))
        return rc, err.getvalue()

    def test_cli_errors_are_short_and_change_nothing(self):
        self.build()
        side = CW.sidecar_path_for(self.db)
        side.parent.mkdir(parents=True, exist_ok=True)
        for cache, sidecar in ((b"XXXX" + b"\x00" * 40, '{"names": {}}'),            # 깨진 캐시
                               (wdb([record(240, "캐시 이름")]), "{broken")):      # 깨진 사이드카
            (self.root / CW.CACHE_REL).write_bytes(cache)
            side.write_text(sidecar, encoding="utf-8")
            before = (dump(self.db), side.read_bytes())
            rc, err = self.run_main("build", "--npc-names", "--game-root", str(self.root))
            self.assertEqual(rc, 2)
            self.assertTrue(err.startswith("오류: "), err)
            self.assertNotIn("Traceback", err)
            self.assertEqual((dump(self.db), side.read_bytes()), before)

    def test_npc_names_apply_never_reads_cache(self):
        self.build()
        CW.merge_addon(CW.sidecar_path_for(self.db), {240: "툴팁 이름"}, "2026-12-05")
        (self.root / CW.CACHE_REL).write_bytes(wdb([record(240, "캐시 이름")]))
        boom = mock.Mock(side_effect=AssertionError("--npc-names-apply 가 캐시를 읽음"))
        with mock.patch.object(CW, "harvest", boom), mock.patch.object(CW, "parse_creature_cache", boom):
            out = self.build(npc_names_apply=True, game_root=str(self.root))
        boom.assert_not_called()
        self.assertEqual(set(out), {"verify", "npc_names", "seconds"})
        self.assertEqual(out["npc_names"]["sidecar_names"], 1)
        side = CW.sidecar_path_for(self.db)
        side.write_text("{broken", encoding="utf-8")
        before = dump(self.db)
        rc, err = self.run_main("build", "--npc-names-apply")
        self.assertEqual(rc, 2)
        self.assertTrue(err.startswith("오류: "), err)
        self.assertEqual(dump(self.db), before)


REAL_CACHE = Path(os.environ.get("WOWF_WDB_CACHE") or CW.cache_path())
REAL_DB = Path(os.environ.get("WOWF_REAL_DB") or HERE.parent.parent / "data" / "db" / "local.sqlite")


@unittest.skipUnless(REAL_CACHE.is_file() and REAL_DB.is_file(), "실제 캐시 또는 실제 DB 없음")
class RealCacheTest(unittest.TestCase):
    """실제 캐시(읽기 전용)의 이름이 DB 의 한국어 이름과 95% 이상 같은지(형식 해석이 맞는지) 본다."""

    def test_agrees_with_db(self):
        p = CW.parse_creature_cache(REAL_CACHE.read_bytes())               # 읽기만 한다
        self.assertGreater(p["records"], 0)
        self.assertLessEqual(p["invalid"], max(2, p["records"] // 20))
        con = sqlite3.connect(f"file:{REAL_DB.as_posix()}?mode=ro", uri=True)
        try:
            src = "ko_source" if any(r[1] == "ko_source" for r in con.execute("PRAGMA table_info(npcs)")) else "NULL"
            prev = {}
            if con.execute("SELECT 1 FROM sqlite_master WHERE name='client_wdb_prev'").fetchone():
                prev = dict(con.execute("SELECT npc_id, name_ko FROM client_wdb_prev"))
            have = {}
            for i, n, s in con.execute(f"SELECT id, name_ko, {src} FROM npcs"):
                if (s or "").startswith("client-wdb@"):               # 이 단계가 채운 값은 빼고, 채우기 전 값과 비교
                    n = prev.get(i)
                if n is not None:
                    have[i] = n
        finally:
            con.close()
        both = [i for i in p["names"] if i in have]
        if len(both) < 20:
            self.skipTest(f"비교할 id 가 적음({len(both)})")
        same = sum(1 for i in both if have[i] == p["names"][i])
        self.assertGreaterEqual(same / len(both), 0.95, f"{same}/{len(both)}")


if __name__ == "__main__":
    unittest.main()
