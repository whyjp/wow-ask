"""탈것 비용 회귀 시험(HCAa1p-1, docs/results/mount-cost-audit.md).

탈것 비용은 타기 기술 교관 훈련비(trainer_fee)와 탈것 아이템 구매가(item_buy) 두 가지다. local_catalog kind=mount 응답이 둘을
종류 키로 나눠 주는지, 섞지 않는지, 훈련비가 없을 때 그 부분만 정직하게 비우는지, 탈것 비용 질문에 하네스 안내가 붙는지 본다.
합성 DB 로 구조를 시험하고, 로컬 DB(data/db/local.sqlite 또는 WOWF_REAL_DB)가 있으면 읽기 전용으로 실제 값을 확인한다. 네트워크 없음.
"""
from __future__ import annotations

import hashlib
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

import categories as C  # noqa: E402
import grounding as gr  # noqa: E402
import local_mcp as LM  # noqa: E402
import prefetch as P  # noqa: E402
import test_sells_list as TS  # noqa: E402

SCHEMA = """
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT); INSERT INTO meta VALUES('source_sha','abcdef0');
CREATE TABLE items(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, quality INTEGER, required_level INTEGER, class_id INTEGER,
  subclass_id INTEGER, vendors TEXT, buy_price INTEGER, min_faction_id INTEGER, min_reputation INTEGER, required_pvp_rank INTEGER);
CREATE TABLE npcs(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, subname_ko TEXT, subname_en TEXT, friendly_to TEXT);
CREATE TABLE spells(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, description_ko TEXT, description_resolved_ko TEXT);
INSERT INTO items VALUES(2411, '흑마 마구', 'Black Stallion Bridle', 3, 40, 15, 5, '[384]', 200000, NULL, NULL, NULL),
  (2414, '적마 마구', 'Pinto Bridle', 3, 40, 15, 5, '[384]', 200000, NULL, NULL, NULL),
  (1132, '회갈색 늑대 뿔피리', 'Horn of the Timber Wolf', 3, 40, 15, 5, '[3362]', 200000, NULL, NULL, NULL),
  (18241, '검은 전투군마 마구', 'Black War Steed Bridle', 4, 40, 15, 5, '[12783]', 1000000, NULL, NULL, NULL),
  (18776, '날쌘 황토마', 'Swift Palomino', 4, 60, 15, 5, '[384]', 2000000, NULL, NULL, NULL),
  (21218, '공명의 푸른 퀴라지 수정', 'Blue Qiraji Resonating Crystal', 3, 60, 15, 5, '[]', 10000000, NULL, NULL, NULL);
INSERT INTO npcs VALUES(384, '케이티 헌터', 'Katie Hunter', NULL, 'Horse Breeder', 'A'),
  (3362, '오구나로 울프러너', 'Ogunaro Wolfrunner', NULL, 'Kennel Master', 'H'),
  (12783, '부관 칼터', 'Lieutenant Karter', NULL, 'Mount Vendor', 'AH'),
  (4732, '랜들 헌터', 'Randal Hunter', NULL, 'Horse Riding Instructor', 'A'),
  (4752, '킬다르', 'Kildar', NULL, 'Wolf Riding Instructor', 'H'),
  (5026, NULL, 'World Horse Riding Trainer', NULL, 'Horse Riding Trainer', 'AH');
INSERT INTO spells VALUES(33388, '초급 타기', 'Apprentice Riding', '75의 타기 숙련도가 필요한 기본 지상 탈것을 탈 수 있도록 합니다.' || char(13, 10) || '습득한 능력', NULL),
  (33391, '수습 타기', 'Journeyman Riding', '150의 타기 숙련도가 필요한 빠른 지상 탈것을 탈 수 있도록 합니다.', NULL);
"""
NOTES = """
CREATE TABLE forever_notes(note_id TEXT NOT NULL, kind TEXT NOT NULL, id INTEGER NOT NULL, ord INTEGER NOT NULL,
  note TEXT NOT NULL, status TEXT NOT NULL, source TEXT, page TEXT NOT NULL, PRIMARY KEY(note_id, kind, id));
INSERT INTO forever_notes VALUES('riding-fee-forever', 'npc', 4732, 0, '훈련비 100골드(웹 가이드)', 'community', NULL, 'guides/forever-mount-costs.md'),
  ('riding-fee-forever', 'npc', 4752, 1, '훈련비 100골드(웹 가이드)', 'community', NULL, 'guides/forever-mount-costs.md'),
  ('black-war-mount-rank', 'npc', 12783, 2, '명예 계급 11 요구(툴팁)', 'conflict', NULL, 'guides/forever-mount-costs.md');
"""


def _db(d: Path, name: str, extra: str = "") -> Path:
    p = d / name
    con = sqlite3.connect(p)
    con.executescript(SCHEMA + extra)
    con.commit()
    con.close()
    return p


def _call(db, args, **kw):
    r = LM.LocalServer(db, **kw).handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                         "params": {"name": "local_catalog", "arguments": args}})["result"]
    return r["isError"], r["content"][0]["text"]


class MountCostResponseTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="wowf_mount_"))
        cls.db = _db(cls.dir, "plain.sqlite")
        cls.noted = _db(cls.dir, "noted.sqlite", NOTES)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def get(self, db=None, **kw):
        err, text = _call(db or self.db, {"kind": "mount"}, **kw)
        self.assertFalse(err, text)
        return text, json.loads(text)

    def test_two_kinds_are_labelled_and_new_keys_at_end(self):
        _t, d = self.get(faction="Alliance")
        self.assertEqual(d["price_kind"], "item_buy")
        self.assertEqual(d["riding"]["fee_kind"], "trainer_fee")
        keys = list(d)
        self.assertEqual(keys[keys.index("note"):], ["note", "price_kind", "price_tiers", "riding"])   # 기존 키 순서 불변, 새 키는 끝

    def test_price_tiers_are_item_prices_with_vendor(self):
        _t, d = self.get(faction="Alliance")
        tiers = {(t["required_level"], t["quality"], t["price_text"]): t for t in d["price_tiers"]}
        self.assertEqual(set(tiers), {(40, 3, "20골드"), (40, 4, "100골드"), (60, 4, "200골드")})   # 판매 NPC 없는 퀴라지 수정 제외
        self.assertEqual(tiers[(40, 3, "20골드")]["count"], 2)                                         # 호드 늑대는 반대 진영
        self.assertEqual(tiers[(40, 3, "20골드")]["example"], {"id": 2411, "name": "흑마 마구", "sold_by": "케이티 헌터"})
        self.assertEqual(tiers[(40, 4, "100골드")]["example"]["id"], 18241)
        by = {m["id"]: m for m in d["mounts"]}
        self.assertEqual(by[2411]["price_text"], "20골드")
        self.assertEqual(by[2411]["sold_by"], [{"id": 384, "name_ko": "케이티 헌터", "faction": "Alliance"}])   # 한국어 이름이 있으면 영어 이름 생략

    def test_riding_block_has_no_item_price_and_honest_null_fee(self):
        _t, d = self.get(faction="Alliance")
        rd = d["riding"]
        self.assertIsNone(rd["trainer_fee"])
        self.assertEqual(rd["trainer_fee_status"], "not_in_local_db")
        self.assertNotIn("골드", json.dumps({k: v for k, v in rd.items() if k != "use"}, ensure_ascii=False))   # 아이템 가격이 섞이지 않는다
        self.assertEqual([s["spell_id"] for s in rd["skills"]], [33388, 33391])
        self.assertEqual(rd["skills"][0]["desc"], "75의 타기 숙련도가 필요한 기본 지상 탈것을 탈 수 있도록 합니다.")
        self.assertEqual([t["id"] for t in rd["trainers"]], [4732])            # 호드 교관, 이름 없는 개발용 NPC(5026) 제외
        self.assertEqual(rd["trainers"][0]["kind"], "npc")
        for frag in ("trainer_fee", "item_buy", "섞거나 바꿔 부르지 않는다", "훈련비만 확인 못 했다", "골드만으로 못 산다"):
            self.assertIn(frag, rd["use"])

    def test_horde_trainers(self):
        _t, d = self.get(faction="Horde")
        self.assertEqual([t["id"] for t in d["riding"]["trainers"]], [4752])

    def test_missing_riding_data_is_empty_not_invented(self):
        p = self.dir / "bare.sqlite"
        con = sqlite3.connect(p)
        con.executescript(SCHEMA.split("CREATE TABLE npcs")[0] + "INSERT INTO items VALUES(2411, '흑마 마구', 'Black Stallion Bridle', "
                          "3, 40, 15, 5, NULL, 200000, NULL, NULL, NULL);")
        con.commit()
        con.close()
        _t, d = self.get(db=p)
        self.assertEqual((d["riding"]["skills"], d["riding"]["trainers"], d["riding"]["trainer_fee"]), ([], [], None))
        self.assertEqual(d["price_tiers"], [])                                 # 판매 NPC 를 모르면 목표 금액 묶음에 넣지 않는다
        self.assertEqual(d["mounts"][0]["price_text"], "20골드")               # 아이템 가격 자체는 그대로 보인다

    def test_forever_notes_attach_via_trainer_and_vendor(self):
        _t, d = self.get(db=self.noted, faction="Alliance")
        about = [n["about"] for n in d["forever_note"]]
        self.assertEqual(about, ["npc 4732", "npc 12783"])                     # 타기 교관(riding.trainers), 판매 NPC(sold_by)
        self.assertEqual(list(d)[-2:], ["forever_note_use", "forever_note"])
        _t, d = self.get(db=self.noted, faction="Horde")
        self.assertEqual([n["about"] for n in d["forever_note"]], ["npc 4752", "npc 12783"])

    def test_response_within_budget(self):
        text, _d = self.get(db=self.noted, faction="Alliance")
        self.assertLessEqual(len(text.encode("utf-8")), LM.MAX_TEXT_BYTES)

    def test_tool_definitions_unchanged(self):
        def sha(tools):
            return hashlib.sha256(json.dumps(tools, ensure_ascii=False, sort_keys=False).encode()).hexdigest()
        self.assertEqual(sha(LM.TOOLS[:-1]), TS.TOOLS_SHA256_WITH_RECIPE_RANGE)   # local_catalog 는 응답만 바꿨다. 앞 도구 정의(캐시 접두)는 그대로
        self.assertEqual(sha(LM.TOOLS), TS.TOOLS_SHA256_WITH_WOWF_IO)              # wowf_io_lookup 만 맨 끝에 더했다
        self.assertEqual(LM.TOOLS[-1]["name"], "wowf_io_lookup")


class MountCostHarnessTest(unittest.TestCase):
    POS = ("탈것 몇 렙부터고 얼마 있어야 돼?", "말 타려면 골드 얼마 필요해?", "승마 훈련 비용", "마운트 가격 알려줘",
           "40렙 되면 탈것 사려면 돈 얼마?", "타기 기술 배우는 데 얼마야", "riding 비용", "에픽 탈것 1000골드 맞아?")
    NEG = ("탈것 타고 어디로 가?", "골드 모으려면 채광이랑 약초 중에 뭐가 나아?", "말 걸면 골드 주나?", "탈것 타고 싸우면 내려져?",
           "알터랙 평판 확고 됐어. 병참장교 무기, 반지랑 탈것 중에 뭐부터 사?", "천골마가 흑마 에픽 탈것 말하는 거임? 그 퀘 몇 렙부터 돼?",
           "소지금 7골드인데 정상이야?", "Mountain 가격", "")

    def test_signal(self):
        for t in self.POS:
            self.assertTrue(C.mount_cost_signal(t), t)
        for t in self.NEG:
            self.assertFalse(C.mount_cost_signal(t), t)
        self.assertFalse(C.mount_cost_signal(None))

    def test_notice_text_and_budget(self):
        self.assertLessEqual(len(C.MOUNT_COST_NOTICE), 1000)
        for frag in ("교관 훈련비", "아이템 구매가", "local_catalog(kind=mount)", "price_kind=item_buy", "trainer_fee", "바꿔 부르지 않는다",
                     "forever_note", "status", "확인하지 못했다고 쓰지 않는다", "확인하지 못한 부분만"):
            self.assertIn(frag, C.MOUNT_COST_NOTICE)

    def test_notice_appended_once_independent_of_category(self):
        for t in self.POS:
            p = C.plan_for(t)
            h = C.harness_for({"text": t})
            self.assertEqual(h.count("[탈것 비용 안내]"), 1, t)
            self.assertEqual(h, C.harness_prompt(p.categories, p.mode) + C.MOUNT_COST_NOTICE, t)
        for t in self.NEG:
            self.assertNotIn("[탈것 비용 안내]", C.harness_for({"text": t}), t)

    def test_scope_notice_stays_last(self):
        t = "결제 오류 났는데 탈것 가격 얼마야?"
        h = C.harness_for({"text": t})
        self.assertTrue(h.endswith(C.SCOPE_NOTICE))
        self.assertIn(C.MOUNT_COST_NOTICE + C.SCOPE_NOTICE, h)


class MountPrefetchTest(unittest.TestCase):
    def test_trim_keeps_tiers_and_riding(self):
        body = json.dumps({"kind": "catalog_mount", "count": 3, "mounts": [{"id": 1}] * 3, "rep_discount": {"x": 1}, "truncated": True,
                           "price_kind": "item_buy", "price_tiers": [{"price_text": "20골드"}], "riding": {"fee_kind": "trainer_fee"},
                           "forever_note": [{"text": "n"}]}, ensure_ascii=False)
        d = json.loads(P._trim_for_block("mcp__wowlocal__local_catalog", body))
        self.assertNotIn("mounts", d)
        self.assertNotIn("rep_discount", d)
        self.assertEqual((d["price_kind"], d["riding"]["fee_kind"], d["forever_note"]), ("item_buy", "trainer_fee", [{"text": "n"}]))
        self.assertIn("local_catalog(kind=mount)", d["mounts_hint"])
        other = json.dumps({"kind": "catalog_trainer", "trainers": []})
        self.assertEqual(P._trim_for_block("mcp__wowlocal__local_catalog", other), other)

    def test_plan_adds_catalog_call_only_for_mount_cost(self):
        d = Path(tempfile.mkdtemp(prefix="wowf_mpf_"))
        try:
            db = _db(d, "pf.sqlite", NOTES)
            pf = P.Prefetcher(db, faction="Alliance", vocab={}, lex=gr.Lexicon(), budget=5)
            _i, matches, calls, _s = pf.plan("탈것 몇 렙부터고 얼마 있어야 돼?", {"level": 42})
            self.assertEqual([(c.tool, c.args) for c in calls], [("mcp__wowlocal__local_catalog", {"kind": "mount"})])
            self.assertEqual(matches, [])                                       # 이름 일치가 아니다: 로컬 우선 모드로 바뀌지 않는다
            _i, _m, calls, _s = pf.plan("소지금 7골드인데 정상이야?", {"level": 30})
            self.assertEqual(calls, [])
            res = pf.run("말 타려면 골드 얼마 필요해?", {"level": 42})
            import claude_runner as cr
            self.assertFalse(cr.local_sufficient(res, {"text": "말 타려면 골드 얼마 필요해?"}))   # 웹·wowf.io 를 빼지 않는다
            block = res.prompt_block()
            self.assertLessEqual(len(block.encode("utf-8")), P.MAX_BLOCK_BYTES)
            self.assertIn('"price_kind":"item_buy"', block)
            self.assertIn('"fee_kind":"trainer_fee"', block)
            self.assertIn("훈련비 100골드(웹 가이드)", block)                    # 포에버 메모는 블록 끝에 한 번
            self.assertNotIn('"mounts":', block)
        finally:
            shutil.rmtree(d, ignore_errors=True)


REAL = Path(os.environ.get("WOWF_REAL_DB") or HERE.parents[1] / "data" / "db" / "local.sqlite")


@unittest.skipUnless(REAL.is_file(), "로컬 DB(data/db/local.sqlite 또는 WOWF_REAL_DB)가 없으면 건너뜀")
class RealDbMountCostTest(unittest.TestCase):
    def get(self, **kw):
        err, text = _call(REAL, {"kind": "mount"}, **kw)
        self.assertFalse(err, text)
        self.assertLessEqual(len(text.encode("utf-8")), LM.MAX_TEXT_BYTES)
        return json.loads(text)

    def test_item_prices_from_client_table(self):
        con = sqlite3.connect(f"file:{REAL.as_posix()}?mode=ro", uri=True)
        try:
            price = dict(con.execute("SELECT id, buy_price FROM items WHERE id IN (2411, 2414, 18241, 18776)").fetchall())
            riding_rows = con.execute("SELECT count(*) FROM trainer_spells WHERE spell_id IN (33388, 33391)").fetchone()[0]
        finally:
            con.close()
        self.assertEqual(price, {2411: 200000, 2414: 200000, 18241: 1000000, 18776: 2000000})   # wago ItemSparse.BuyPrice
        self.assertEqual(riding_rows, 0)                                       # 타기 훈련비는 로컬 원천에 없다(감사 결과)

    def test_level40_kinds_not_mixed(self):
        d = self.get(faction="Alliance", race="Human")
        tiers = {(t["required_level"], t["quality"], t["price_text"]): t for t in d["price_tiers"]}
        self.assertIn((40, 3, "20골드"), tiers)
        self.assertEqual(tiers[(40, 3, "20골드")]["example"]["id"], 2411)
        self.assertIn((40, 4, "100골드"), tiers)
        self.assertIn((60, 4, "200골드"), tiers)
        self.assertEqual(d["price_kind"], "item_buy")
        rd = d["riding"]
        self.assertEqual((rd["fee_kind"], rd["trainer_fee"], rd["trainer_fee_status"]), ("trainer_fee", None, "not_in_local_db"))
        self.assertEqual([s["spell_id"] for s in rd["skills"]], [33388, 33391])
        self.assertIn(4732, [t["id"] for t in rd["trainers"]])                 # 랜들 헌터(말 타기 교관)
        self.assertNotIn("골드", json.dumps({k: v for k, v in rd.items() if k != "use"}, ensure_ascii=False))

    def test_horde_trainers_real(self):
        rd = self.get(faction="Horde", race="Orc")["riding"]
        ids = [t["id"] for t in rd["trainers"]]
        self.assertIn(4752, ids)                                               # 킬다르(늑대 타기 교관)
        self.assertNotIn(4732, ids)

    def test_curated_notes_if_applied(self):
        con = sqlite3.connect(f"file:{REAL.as_posix()}?mode=ro", uri=True)
        try:
            has = con.execute("SELECT count(*) FROM sqlite_master WHERE name='forever_notes'").fetchone()[0] and \
                con.execute("SELECT count(*) FROM forever_notes WHERE note_id='riding-fee-forever'").fetchone()[0]
        finally:
            con.close()
        if not has:
            self.skipTest("위키 forever 블록이 아직 이 DB 에 적용되지 않았다(build --curated 전)")
        d = self.get(faction="Alliance", race="Human")
        about = {n["about"]: n["status"] for n in d["forever_note"]}
        self.assertEqual(about, {"npc 4732": "conflict", "npc 12783": "conflict"})    # 훈련비(Wowhead 100 대 wowf.io 90), 계급 요구(0 대 11)


if __name__ == "__main__":
    unittest.main()
