"""NPC 종류·툴팁 필드(docs/11 33절): localdb.npc_info, autolink.enrich_npc_refs, strip_ko, 슬롯 크기. 합성 DB."""
from __future__ import annotations

import json
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import wask.autolink as al  # noqa: E402
import wask.localdb as localdb  # noqa: E402
import wask.local_mcp as local_mcp  # noqa: E402
import wask.service as sv  # noqa: E402
import wask.slots as slots  # noqa: E402

ENC1 = [{"id": 1, "name_ko": "보스 갑", "name_en": "Boss A"}]
ENC2 = [{"id": 3, "name_ko": "날개 보스", "name_en": "Wing Boss"}, {"id": 4, "name_ko": "다른 보스", "name_en": "Other Boss"}]
ENC3 = [{"id": 5, "name_ko": "레이드 보스", "name_en": "Raid Boss"}]
ENC4 = [{"id": 6, "name_ko": "모호 보스", "name_en": "Ambiguous Boss"}]
ENC5 = [{"id": 7, "name_ko": "모호 보스", "name_en": "Ambiguous Boss"}]
SCHEMA = f"""
CREATE TABLE dungeons(id INTEGER PRIMARY KEY, name_ko TEXT, instance_kind TEXT, encounters TEXT, map_id INTEGER, map_ko TEXT);
INSERT INTO dungeons VALUES(1, '시험 던전', 'dungeon', '{json.dumps(ENC1, ensure_ascii=False)}', 100, '시험 던전');
INSERT INTO dungeons VALUES(2, '날개 하층', 'dungeon', '{json.dumps(ENC2, ensure_ascii=False)}', 200, '날개 던전');
INSERT INTO dungeons VALUES(3, '날개 상층', 'dungeon', '{json.dumps(ENC2[:1], ensure_ascii=False)}', 200, '날개 던전');
INSERT INTO dungeons VALUES(4, '시험 레이드', 'raid', '{json.dumps(ENC3, ensure_ascii=False)}', 300, '시험 레이드');
INSERT INTO dungeons VALUES(5, '갑 던전', 'dungeon', '{json.dumps(ENC4, ensure_ascii=False)}', 400, '갑 던전');
INSERT INTO dungeons VALUES(6, '을 던전', 'dungeon', '{json.dumps(ENC5, ensure_ascii=False)}', 500, '을 던전');
INSERT INTO dungeons VALUES(7, '전장', 'battleground', '{json.dumps(ENC1[:1], ensure_ascii=False)}', 600, '전장');
CREATE TABLE dungeon_entrances(id INTEGER PRIMARY KEY, dungeon_id INTEGER, instance_map_id INTEGER, ui_map_id INTEGER, x REAL, y REAL);
INSERT INTO dungeon_entrances VALUES(1, NULL, 100, 1413, 47.71, 35.04), (2, 1, 100, 1414, 10.0, 10.0), (3, 4, 300, NULL, NULL, NULL);
CREATE TABLE npcs(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, subname_ko TEXT, level_min INTEGER, level_max INTEGER,
  rank INTEGER, npc_flags INTEGER, friendly_to TEXT);
INSERT INTO npcs VALUES(10, '보스 갑', 'Boss A', '송곳니{chr(160)}군주', 20, 20, 1, 0, NULL);
INSERT INTO npcs VALUES(11, '보스 갑(복사본)', 'Boss A', NULL, 9999, 9999, 1, NULL, NULL);
INSERT INTO npcs VALUES(12, '이름만 같은 쫄', 'Boss A', NULL, 5, 5, 0, 0, NULL);
INSERT INTO npcs VALUES(20, '날개 보스', 'Wing Boss', NULL, 30, 30, 1, 0, NULL);
INSERT INTO npcs VALUES(30, '레이드 보스', 'Raid Boss', NULL, 63, 63, 3, 0, NULL);
INSERT INTO npcs VALUES(31, '월드 보스', 'World Boss', NULL, 60, 60, 3, 0, NULL);
INSERT INTO npcs VALUES(32, '진영 지도자', 'Warchief', NULL, 63, 63, 3, 3, 'H');
INSERT INTO npcs VALUES(33, NULL, 'Test Dummy', NULL, 63, 63, 3, 0, NULL);
INSERT INTO npcs VALUES(34, '중립 던전 보스', 'Boss A', NULL, 20, 20, 1, 0, 'AH');
INSERT INTO npcs VALUES(60, NULL, 'Raid Boss', NULL, 9999, 9999, 3, 0, NULL);
INSERT INTO npcs VALUES(61, NULL, '[NOT USED] Raid Boss', NULL, NULL, NULL, 3, 0, NULL);
INSERT INTO npcs VALUES(62, '우호 레이드 보스', 'Raid Boss', NULL, 63, 63, 3, 0, 'AH');
INSERT INTO npcs VALUES(63, NULL, 'Boss A', NULL, 20, 20, 1, 0, NULL);
INSERT INTO npcs VALUES(40, '모호 보스', 'Ambiguous Boss', NULL, 40, 40, 1, 0, NULL);
INSERT INTO npcs VALUES(50, '여관주인', 'Innkeeper', '여관주인', 30, 30, 0, 135, NULL);
INSERT INTO npcs VALUES(51, '상인', 'Vendor', '무기제작자', 10, 12, 0, 16388, NULL);
INSERT INTO npcs VALUES(52, '교관', 'Trainer', '상급{chr(160)}마법사', 5, 5, 0, 19, NULL);
INSERT INTO npcs VALUES(53, '비행 조련사', 'Flight', '그리핀 조련사', 55, 55, 1, 11, NULL);
INSERT INTO npcs VALUES(54, '은행원', 'Banker', '은행원', 45, 45, 0, 257, NULL);
INSERT INTO npcs VALUES(55, '일반 NPC', 'Plain', NULL, 1, 2, 0, 0, NULL);
INSERT INTO npcs VALUES(56, '희귀 NPC', 'Rare', NULL, 11, 11, 4, 0, NULL);
"""


class NpcInfo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="wowf_npck_"))
        cls.path = cls.dir / "a.sqlite"
        con = sqlite3.connect(cls.path)
        con.executescript(SCHEMA)
        con.commit()
        con.close()
        cls.db = localdb.LocalDb(cls.path)
        cls.info = cls.db.npc_info([10, 11, 12, 20, 30, 31, 32, 33, 34, 60, 61, 62, 63, 40, 50, 51, 52, 53, 54, 55, 56, 999])

    @classmethod
    def tearDownClass(cls):
        cls.db.con.close()
        shutil.rmtree(cls.dir, ignore_errors=True)

    def test_dungeon_boss_by_encounter_name(self):
        i = self.info[10]
        self.assertEqual((i["nk"], i["cl"], i["lv"], i["sub"], i["dg"]), ("boss", 1, 20, "송곳니 군주", "시험 던전"))
        self.assertNotIn("dk", i)
        self.assertEqual(i["entr"][0], 1414)     # 이 던전 id 가 걸린 입구(dungeon_id=1)가 이름만 걸린 입구보다 먼저다

    def test_same_name_trash_and_placeholder_level(self):
        self.assertNotIn("nk", self.info.get(12, {}))        # rank 0 이면 이름이 같아도 보스가 아니다
        self.assertEqual(self.info[11]["nk"], "boss")        # rank 1 사본은 보스(근사)
        self.assertNotIn("lv", self.info[11])                # 9999 자리표시 레벨은 버린다

    def test_wings_share_map_name_and_ambiguous_has_none(self):
        self.assertEqual(self.info[20]["dg"], "날개 던전")      # 같은 지도의 두 날개: 지도 이름
        i = self.info[40]
        self.assertEqual(i["nk"], "boss")
        self.assertNotIn("dg", i)                           # 서로 다른 던전: 이름을 지어내지 않는다
        self.assertNotIn("entr", i)

    def test_raid_and_rank3_and_battleground_excluded(self):
        self.assertEqual((self.info[30]["nk"], self.info[30]["dk"], self.info[30]["dg"]), ("boss", "raid", "시험 레이드"))
        self.assertNotIn("entr", self.info[30])             # 입구 행에 좌표가 없다
        self.assertEqual(self.info[31]["nk"], "boss")       # 던전 목록에 없어도 rank 3 은 보스
        self.assertNotIn("dg", self.info[31])

    def test_rank3_leaders_and_dummies_are_not_bosses(self):
        for nid in (32, 33):                                 # 진영 지도자(우호), 시험용 더미(한국어 이름 없음) [관찰: 실제 DB 에 있다]
            self.assertNotIn("nk", self.info.get(nid, {}), nid)
        self.assertNotIn("cl", self.info[32])                # 우호 rank 3 은 '보스' 등급 글자도 싣지 않는다
        self.assertEqual(self.info[34]["nk"], "boss")        # 던전 보스 목록과 맞으면 friendly_to=AH 여도 보스(크레쉬 등)

    def test_placeholder_copies_get_no_boss_dungeon_or_grade(self):
        for nid in (60, 61):                                  # 한국어 이름 없음 + 레벨 9999/없음 = 자리표시 사본 [관찰: 라그나로스 228438, "[NOT USED] ..."]
            self.assertEqual(self.info.get(nid, {}), {}, nid)
        self.assertEqual(self.info[63]["nk"], "boss")         # 한국어 이름이 없어도 레벨이 정상이면 사본이 아니다(포에버 전용 NPC)
        self.assertEqual(self.info[11]["nk"], "boss")         # 이름이 있으면 레벨이 9999 여도 보스(레벨만 버림)
        self.assertNotIn("lv", self.info[11])

    def test_rank3_matching_dungeon_encounter_is_boss_even_if_friendly(self):
        self.assertEqual(self.info[62]["nk"], "boss")         # 던전 목록 일치가 근거
        self.assertEqual(self.info[62]["dg"], "시험 레이드")
        self.assertEqual(self.info[62]["cl"], 3)

    def test_service_kinds_and_order(self):
        kinds = {i: self.info[i].get("nk") for i in (50, 51, 52, 53, 54, 55, 56)}
        self.assertEqual(kinds, {50: "inn", 51: "vendor", 52: "trainer", 53: "flight", 54: "bank", 55: None, 56: None})
        self.assertEqual(self.info[52]["sub"], "상급 마법사")   # NBSP 정규화
        self.assertEqual((self.info[51]["lv"], self.info[51]["lx"]), (10, 12))
        self.assertEqual(self.info[53]["cl"], 1)
        self.assertEqual(self.info[56]["cl"], 4)
        self.assertNotIn(999, self.info)

    def test_flag_table_matches_place_flags(self):
        for kind, bit in localdb.NPC_FLAG_KINDS:
            key = {"flight": "flight_master", "inn": "innkeeper", "bank": "banker", "trainer": "trainer", "vendor": "vendor"}[kind]
            self.assertEqual(bit, local_mcp.PLACE_FLAGS[key], kind)

    def test_minimal_schema_does_not_raise(self):
        p = self.dir / "min.sqlite"
        con = sqlite3.connect(p)
        con.executescript("CREATE TABLE npcs(id INTEGER, name_ko TEXT, name_en TEXT, level_min INTEGER, ui_map_id INTEGER);"
                          "INSERT INTO npcs VALUES(1, '가', 'A', 7, 1429);")
        con.commit()
        con.close()
        db = localdb.LocalDb(p)
        try:
            self.assertEqual(db.npc_info([1]), {1: {"lv": 7}})
            self.assertEqual(db.npc_info([]), {})
        finally:
            db.con.close()
        q = self.dir / "none.sqlite"
        sqlite3.connect(q).close()
        db = localdb.LocalDb(q)
        try:
            self.assertEqual(db.npc_info([1]), {})
        finally:
            db.con.close()


class Enrich(unittest.TestCase):
    def lookup(self, ids):
        return {10: {"nk": "boss", "cl": 1, "lv": 20, "sub": "직책", "dg": "던전", "entr": (1413, 47.7, 35.0)},
                11: {"nk": "vendor", "lv": 10, "lx": 12}}

    def test_fills_missing_only_and_entrance_when_no_coords(self):
        res = {"refs": [{"k": "g", "id": 10, "n": "A", "lv": 9999}, {"k": "g", "id": 11, "n": "B", "nk": "inn", "map": 1429, "x": 1.0, "y": 2.0},
                        {"k": "q", "id": 5}],
               "entities_used": {"g:10": {"k": "g", "id": 10, "n": "A"}}}
        al.enrich_npc_refs(res, self.lookup)
        a, b, q = res["refs"]
        self.assertEqual((a["nk"], a["lv"], a["sub"], a["dg"], a["map"], a["loc"]), ("boss", 20, "직책", "던전", 1413, "entrance"))
        self.assertEqual((b["nk"], b["lv"], b["lx"], b["map"], b.get("loc")), ("inn", 10, 12, 1429, None))   # 있던 값과 좌표는 그대로
        self.assertEqual(q, {"k": "q", "id": 5})
        self.assertEqual(res["entities_used"]["g:10"]["loc"], "entrance")

    def test_partial_coords_not_mixed(self):
        res = {"refs": [{"k": "g", "id": 10, "map": 1429}]}
        al.enrich_npc_refs(res, self.lookup)
        self.assertNotIn("x", res["refs"][0])
        self.assertEqual(res["refs"][0]["map"], 1429)

    def test_no_lookup_or_failure_is_noop(self):
        for lk in (None, lambda ids: 1 / 0):
            res = {"refs": [{"k": "g", "id": 10, "lv": 9999, "n": "A"}, {"k": "q", "id": 1, "lv": 9999}]}
            al.enrich_npc_refs(res, lk)
            self.assertEqual(res["refs"], [{"k": "g", "id": 10, "n": "A"}, {"k": "q", "id": 1, "lv": 9999}])   # NPC 자리표시 레벨만 버린다

    def test_apply_passes_npc_lookup(self):
        res = {"lines": ["{g:10} 에게 가세요"], "refs": [{"k": "g", "id": 10, "n": "A", "ko": "가"}], "entities_used": {}}
        out = al.apply(res, npc_lookup=self.lookup)
        self.assertEqual(out["refs"][0]["nk"], "boss")

    def test_strip_ko_drops_korean_strings(self):
        res = {"refs": [{"k": "g", "id": 10, "ko": "가", "sub": "직책", "dg": "던전", "nk": "boss"}],
               "entities_used": {"g:10": {"k": "g", "id": 10, "ko": "가", "sub": "직책", "dg": "던전", "nk": "boss"}}}
        sv.strip_ko(res)
        self.assertEqual(res["refs"][0], {"k": "g", "id": 10, "nk": "boss"})
        self.assertEqual(res["entities_used"]["g:10"], {"k": "g", "id": 10, "nk": "boss"})


class FactRef(unittest.TestCase):
    def test_service_enriches_fact_refs(self):
        import types
        fake = types.SimpleNamespace(local=types.SimpleNamespace(npc_info=lambda ids: {10: {"nk": "boss", "lv": 20}}))
        r = {"k": "g", "id": 10, "n": "A"}
        out = sv.AskService.enrich_fact_ref(fake, r)
        self.assertEqual(out, {"k": "g", "id": 10, "n": "A", "nk": "boss", "lv": 20})
        self.assertEqual(r, {"k": "g", "id": 10, "n": "A"})            # 원본은 바꾸지 않는다
        q = {"k": "q", "id": 1}
        self.assertIs(sv.AskService.enrich_fact_ref(fake, q), q)
        self.assertIs(sv.AskService.enrich_fact_ref(types.SimpleNamespace(local=None), r), r)


class SlotBudget(unittest.TestCase):
    def test_sixteen_full_npc_refs_fit_in_slot(self):
        ko24 = "가나다라마바사아" * 3          # sub, dg 상한(24자, 한글 3바이트)을 꽉 채운 최악
        self.assertEqual(len(ko24), 24)
        refs = [{"k": "g", "id": 3000 + i, "n": "Lady Anacondra the Serpent", "ko": "여군주 아나콘드라", "lv": 20, "lx": 22,
                 "nk": "boss", "cl": 1, "sub": ko24, "dg": ko24, "dk": "raid",
                 "map": 1413, "x": 47.7, "y": 35.0, "loc": "entrance", "zone": "The Barrens"} for i in range(16)]
        rec = {"status": "ok", "qid": "q", "lines": ["{g:3000}"] * 16, "refs": refs}
        text = slots.render_data(1, slots.fit_record(1, rec))
        self.assertLessEqual(len(text.encode("utf-8")), slots.DATA_MAX_BYTES)
        self.assertEqual(text.count("nk = \"boss\""), 16)       # 줄이지 않고 16개 모두 싣는다
        self.assertIn("loc = \"entrance\"", text)
        extra = len(text.encode("utf-8")) - len(slots.render_data(1, {**rec, "refs": [{k: v for k, v in r.items() if k not in
                                                                                    ("nk", "cl", "lv", "lx", "sub", "dg", "dk", "loc")}
                                                                                   for r in refs]}).encode("utf-8"))
        self.assertLess(extra / 16, 240)                        # 실측 233바이트(lv, lx, nk, cl, sub 24자, dg 24자, dk, loc 전부) 안쪽
        self.assertLess(extra, 3800)                            # 16개 전부여도 약 3.7KB 증가, 24KB 한도의 16% 안쪽


if __name__ == "__main__":
    unittest.main()
