"""로컬 DB(docs/14) 서비스 연동 테스트. 임시 SQLite 픽스처와 가짜 wowdb 클라이언트를 쓴다(네트워크 없음)."""
import json
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wask.localdb as localdb  # noqa: E402
import wask.service as sv  # noqa: E402
import wask.wowdb as wd  # noqa: E402
from test_service import BASE_Q, SID, QC, Env  # noqa: E402
from test_wowdb import FakeClient  # noqa: E402

REAL_DB = Path(__file__).resolve().parent.parent.parent / "data" / "db" / "local.sqlite"


def make_db(path: Path):
    c = sqlite3.connect(path)
    c.executescript("""
    CREATE TABLE meta(key TEXT, value TEXT);
    CREATE TABLE quests(id INTEGER, name_ko TEXT, name_en TEXT, level INTEGER, min_level INTEGER, race_mask INTEGER);
    CREATE TABLE npcs(id INTEGER, name_ko TEXT, name_en TEXT, level_min INTEGER, ui_map_id INTEGER);
    CREATE TABLE items(id INTEGER, name_ko TEXT, name_en TEXT, item_level INTEGER);
    CREATE TABLE locations(kind TEXT, id INTEGER, role TEXT, area_id INTEGER, ui_map_id INTEGER, x REAL, y REAL,
                           zone_name_ko TEXT, status TEXT);
    CREATE TABLE names_ko(kind TEXT, id INTEGER, name_ko TEXT, name_en TEXT, in_data INTEGER);
    INSERT INTO meta VALUES ('source_sha', '08d2eaa6f4bc3db7cd5577dc3ecef91d5a4ecc29'), ('schema', '1');
    INSERT INTO npcs VALUES (240, '치안대장 더그한', 'Marshal Dughan', 25, 1429), (999, NULL, 'Marshal Dughan', 1, NULL);
    INSERT INTO locations VALUES ('npc', 240, 'spawn', 12, 1429, 42.11, 65.93, NULL, 'ok');
    INSERT INTO quests VALUES (7, '코볼트 사냥', 'Kobold Camp Cleanup', 4, 2, 0);
    INSERT INTO quests VALUES (101, '외교관 A', 'The Missing Diplomat', 26, 20, 4294967373),
                              (102, '외교관 B', 'The Missing Diplomat', 30, 28, 4294967373),
                              (103, '외교관 H', 'The Missing Diplomat', 26, 20, 8589934770),
                              (201, '쌍둥이 1', 'Twin Quest', 10, 5, 0), (202, '쌍둥이 2', 'Twin Quest', 10, 5, 0);
    INSERT INTO npcs VALUES (300, NULL, 'Guard Twin', 10, 1429), (301, NULL, 'Guard Twin', 10, 1429);
    INSERT INTO locations VALUES ('npc', 300, 'spawn', 12, 1429, 10, 10, NULL, 'ok'),
                                 ('npc', 301, 'spawn', 12, 1429, 20, 20, NULL, 'ok');
    INSERT INTO items VALUES (2589, '리넨 옷감', 'Linen Cloth', 5);
    INSERT INTO names_ko VALUES ('npc', 240, '치안대장 더그한', 'Marshal Dughan', 1);
    """)
    c.commit()
    c.close()


class LocalTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wowf_local_"))
        make_db(self.tmp / "local.sqlite")
        self.db = localdb.LocalDb.open(self.tmp / "local.sqlite")
        self.client = FakeClient()
        self.r = wd.Resolver(self.client, wd.EntityCache(None), local=self.db)

    def tearDown(self):
        self.db.con.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_missing_db(self):
        self.assertIsNone(localdb.LocalDb.open(self.tmp / "nope.sqlite"))
        e = Env()
        try:
            self.assertEqual(e.svc.state()["local_db"], {"present": False})
        finally:
            e.close()

    def test_summary(self):
        s = self.db.summary()
        self.assertEqual((s["present"], s["source_sha7"], s["quests"], s["npcs"], s["items"]), (True, "08d2eaa", 6, 4, 1))

    def test_local_first_then_remote(self):
        g = self.r.resolve("g", "marshal dughan")
        self.assertEqual((g["id"], g["map"], g["x"], g["y"], g["ko"], g["src"]), (240, 1429, 42.1, 65.9, "치안대장 더그한", "local"))
        self.assertEqual(self.r.resolve("i", "Linen Cloth")["ko"], "리넨 옷감")
        self.assertEqual(self.client.calls, [])                          # 로컬 적중: 원격 0건
        q = self.r.resolve("q", "Stepping Stones")                       # 로컬에 없음 → wowdb 폴백
        self.assertEqual((q["id"], q.get("src")), (79192, None))
        s = self.r.resolve("s", "Frostbolt", 20)                          # 기술은 로컬에 없다
        self.assertEqual(s["id"], 7322)
        self.assertEqual([a for t, a in self.client.calls if t == "search"], ["Stepping Stones", "Frostbolt"])

    def test_local_merges_cached_icon(self):
        cache = wd.EntityCache(None)
        cache.put("i", "Linen Cloth", [{"k": "i", "id": 2589, "n": "Linen Cloth", "ic": 132889,
                                        "ip": "/assets/forever/icons/132889-3afada81e35e.webp"}])
        r = wd.Resolver(self.client, cache, local=self.db)
        i = r.resolve("i", "linen cloth")
        self.assertEqual((i["src"], i["ic"], i["ko"]), ("local", 132889, "리넨 옷감"))

    def svc(self, **kw):
        e = Env()
        e.svc.local = self.db
        e.svc.resolver = self.r
        e.svc.local_summary = self.db.summary()
        e.svc.names = sv.NamesKo(None)
        self.addCleanup(e.close)
        return e

    def test_fast_finalize_no_remote_and_ko_precedence(self):
        e = self.svc()
        e.svc.names.update({"g:240": "학습된 다른 이름"})
        res = {"ok": True, "conf": "mid", "lines": ["{g:Marshal Dughan}에게 가세요 {g:Nobody Here} {s:Unknown Spell}",
                                                    "{q:Kobold Camp Cleanup}"], "entities": {}}
        out = e.svc._finalize(json.loads(json.dumps(res)), {**BASE_Q, "level": 12, "locale": "koKR", "meta": {}},
                              None, remote=False)
        self.assertEqual(self.client.calls, [])                          # fast: 원격 wowdb 0건
        refs = {(r["k"], r["id"]): r for r in out["refs"]}
        self.assertEqual(refs[("g", 240)]["ko"], "학습된 다른 이름")       # NAMES 학습 > 로컬 name_ko
        self.assertEqual((refs[("g", 240)]["map"], refs[("g", 240)]["x"]), (1429, 42.1))
        self.assertEqual(refs[("q", 7)]["ko"], "코볼트 사냥")
        self.assertIn("Nobody Here", out["lines"][0])                    # 해석 실패는 글자만
        self.assertNotIn("{g:Nobody", out["lines"][0])
        self.assertEqual(out["entities_used"]["g:240"]["src"], "local")
        out2 = e.svc._finalize(json.loads(json.dumps(res)), {**BASE_Q, "level": 12, "locale": "koKR", "meta": {}},
                               None, remote=True)
        self.assertEqual(sorted(a for t, a in self.client.calls if t == "search"), ["Nobody Here", "Unknown Spell"])
        en = e.svc._finalize(json.loads(json.dumps(res)), {**BASE_Q, "level": 12, "locale": "enUS", "meta": {}},
                             None, remote=False)
        self.assertTrue(all("ko" not in r for r in en["refs"]))         # enUS: 한국어 없음
        self.assertTrue(out2["refs"])

    def test_harvested_npc_gets_local_coords(self):
        e = self.svc()
        res = {"ok": True, "conf": "mid", "lines": ["{g:240} 위치"],
               "entities": {"g:240": {"k": "g", "id": 240, "n": "Marshal Dughan", "map": 1, "x": 1.0, "y": 1.0,
                                      "hp": "/forever/quests/givers/marshal-dughan"}}}
        out = e.svc._finalize(res, {**BASE_Q, "level": 12, "locale": "koKR", "meta": {}}, None)
        g = out["refs"][0]
        self.assertEqual((g["map"], g["x"], g["y"]), (1, 1.0, 1.0))          # wowdb 값은 로컬이 덮지 않는다
        self.assertEqual(g["ko"], "치안대장 더그한")                          # 빈 한국어 이름만 로컬로 채움
        self.assertEqual(out["entities_used"]["g:240"]["hp"], "/forever/quests/givers/marshal-dughan")

    def test_local_mcp_attached_both_tiers_and_slot_refs(self):
        e = self.svc()
        seen = []
        fake = sv.make_fake_ask(delay=0.3, fast_delay=0.05)

        def ask_fn(q, on_event=None, state_mcp=None, game_mcp=None, tier="deep", proc_holder=None, timeout=None,
                   local_mcp=None):
            seen.append((tier, local_mcp))
            return fake(q, tier=tier, proc_holder=proc_holder, timeout=timeout)
        e.svc.ask_fn = ask_fn
        e.svc._pass_local = True
        e.svc.fast_enabled = True
        cfg = {"command": sys.executable, "args": ["local_mcp.py", "--db", str(self.tmp / "local.sqlite")]}
        e.svc.local_mcp = cfg
        e.frame("Q", **{**BASE_Q, "intent": "ask"}, text="질문", qid=f"{QC}-001", slot="1")
        e.settle()
        self.assertEqual(sorted(t for t, c in seen if c and c["args"][:3] == cfg["args"]), ["deep", "fast"])
        txt = (e.store.root / "WowfAskSlot001" / "Data.lua").read_text(encoding="utf-8")
        self.assertNotIn("src = \"local\"", txt)                         # 게임 refs 에는 src 를 넣지 않는다
        e.svc.local_mcp = None
        e.frame("Q", **BASE_Q, qid=f"{QC}-002", slot="30")
        e.settle()
        self.assertEqual(seen[-1][1], None)
        self.assertEqual(e.svc.state()["local_db"]["npcs"], 4)


class LocalRulesTest(unittest.TestCase):
    """결정 사항: 퀘스트 로그 제목 > NAMES > 로컬, wowdb 값 보존, 동명 후보는 확신 없으면 폴백."""
    setUp = LocalTest.setUp
    tearDown = LocalTest.tearDown
    svc = LocalTest.svc

    def test_quest_log_title_first(self):
        e = self.svc()
        e.svc.names.update({"q:7": "학습된 제목"})
        res = {"ok": True, "conf": "mid", "lines": ["{q:Kobold Camp Cleanup} 진행"], "entities": {}}
        meta = {"quests": [{"id": 7, "lv": 4, "title": "게임 속 제목"}]}
        out = e.svc._finalize(res, {**BASE_Q, "level": 12, "locale": "koKR", "meta": meta}, None, remote=False)
        self.assertEqual(out["refs"][0]["ko"], "게임 속 제목")
        out = e.svc._finalize({"ok": True, "conf": "mid", "lines": ["{q:Kobold Camp Cleanup}"], "entities": {}},
                              {**BASE_Q, "level": 12, "locale": "koKR", "meta": {}}, None, remote=False)
        self.assertEqual(out["refs"][0]["ko"], "학습된 제목")

    def test_wowdb_coords_not_overwritten_partial(self):
        e = self.svc()
        res = {"ok": True, "conf": "mid", "lines": ["{g:240}"],
               "entities": {"g:240": {"k": "g", "id": 240, "n": "Marshal Dughan", "map": 1436}}}
        g = e.svc._finalize(res, {**BASE_Q, "level": 12, "locale": "koKR", "meta": {}}, None)["refs"][0]
        self.assertEqual(g["map"], 1436)
        self.assertNotIn("x", g)                                     # 다른 지도의 좌표를 섞지 않는다

    def test_duplicate_quest_pick_or_fallback(self):
        self.assertEqual(self.db.resolve("q", "The Missing Diplomat", level=27, faction="Alliance")["id"], 101)
        self.assertEqual(self.db.resolve("q", "The Missing Diplomat", level=29, faction="Alliance")["id"], 102)
        self.assertEqual(self.db.resolve("q", "The Missing Diplomat", level=27, faction="Horde")["id"], 103)
        self.assertIsNone(self.db.resolve("q", "The Missing Diplomat", level=27))      # 진영 모름: 후보 여럿
        self.assertIsNone(self.db.resolve("q", "Twin Quest", level=10, faction="Alliance"))  # 동률 → 폴백
        self.assertIsNone(self.db.resolve("g", "Guard Twin"))                          # 좌표 있는 후보 둘 → 폴백
        r = wd.Resolver(self.client, wd.EntityCache(None), local=self.db)
        self.assertIsNone(r.resolve("q", "Twin Quest", 10, faction="Alliance"))          # 로컬 폴백 → wowdb 에도 없음
        self.assertEqual([a for t, a in self.client.calls if t == "search"], ["Twin Quest"])
        self.assertEqual(r.resolve("q", "The Missing Diplomat", 27, remote=False, faction="Horde")["id"], 103)


class FactionTest(unittest.TestCase):
    setUp = LocalTest.setUp
    tearDown = LocalTest.tearDown
    svc = LocalTest.svc

    def test_local_mcp_faction_arg(self):
        e = self.svc()
        e.svc.local_mcp = {"command": sys.executable, "args": ["local_mcp.py", "--db", "x.sqlite"]}
        e.svc._local_faction_ok = True
        e.svc._local_race_ok = e.svc._local_class_ok = False
        seen = []

        def ask_fn(q, on_event=None, state_mcp=None, game_mcp=None, tier="deep", proc_holder=None, timeout=None,
                   local_mcp=None):
            seen.append((tier, q["faction"], local_mcp["args"]))
            return sv.make_fake_ask(delay=0.1, fast_delay=0.02)(q, tier=tier, proc_holder=proc_holder, timeout=timeout)
        e.svc.ask_fn = ask_fn
        e.svc._pass_local = True
        e.svc.fast_enabled = True
        e.frame("Q", **{**BASE_Q, "intent": "ask"}, text="질문", qid=f"{QC}-001", slot="1")
        e.frame("Q", **{**BASE_Q, "intent": "ask", "faction": "Horde", "race": "Orc"}, text="질문2",
                qid=f"{QC}-002", slot="30")
        e.settle()
        got = {(t, f): a[3:] for t, f, a in seen}
        for tier in ("fast", "deep"):
            self.assertEqual(got[(tier, "Alliance")], ["--faction", "Alliance"] + ["--level", str(BASE_Q["level"])])
            self.assertEqual(got[(tier, "Horde")], ["--faction", "Horde"] + ["--level", str(BASE_Q["level"])])
        self.assertEqual(e.svc.local_mcp["args"], ["local_mcp.py", "--db", "x.sqlite"])   # 원본은 그대로
        e.svc._local_faction_ok = False                       # 서버가 인자를 모르면 붙이지 않는다
        self.assertNotIn("--faction", e.svc.local_mcp_for({"faction": "Horde"})["args"])

    def test_local_mcp_race_arg(self):
        e = self.svc()
        e.svc.local_mcp = {"command": sys.executable, "args": ["local_mcp.py", "--db", "x.sqlite"]}
        e.svc._local_faction_ok = e.svc._local_race_ok = True
        e.svc._local_class_ok = False
        seen = []

        def ask_fn(q, on_event=None, state_mcp=None, game_mcp=None, tier="deep", proc_holder=None, timeout=None,
                   local_mcp=None):
            seen.append((tier, q["race"], local_mcp["args"][3:]))
            return sv.make_fake_ask(delay=0.1, fast_delay=0.02)(q, tier=tier, proc_holder=proc_holder, timeout=timeout)
        e.svc.ask_fn = ask_fn
        e.svc._pass_local = True
        e.svc.fast_enabled = True
        for n, (race, fac) in enumerate((("Human", "Alliance"), ("NightElf", "Alliance"), ("Orc", "Horde")), 1):
            e.frame("Q", **{**BASE_Q, "intent": "ask", "race": race, "faction": fac}, text=f"질문{n}",
                    qid=f"{QC}-{n:03d}", slot=str(1 + (n - 1) * 25))
        e.settle()
        got = {(t, r): a for t, r, a in seen}
        for tier in ("fast", "deep"):
            self.assertEqual(got[(tier, "Human")], ["--faction", "Alliance", "--race", "Human"] + ["--level", str(BASE_Q["level"])])
            self.assertEqual(got[(tier, "NightElf")], ["--faction", "Alliance", "--race", "NightElf"] + ["--level", str(BASE_Q["level"])])
            self.assertEqual(got[(tier, "Orc")], ["--faction", "Horde", "--race", "Orc"] + ["--level", str(BASE_Q["level"])])
        import wask.claude_runner as cr
        self.assertIn("|Human|", cr.cache_key(cr.validate_query(BASE_Q)))      # 응답 캐시 키에 종족

    def test_race_filter_excludes_other_race(self):
        self.db.con.close()
        c = sqlite3.connect(self.tmp / "local.sqlite")
        c.executemany("INSERT INTO quests VALUES (?, ?, ?, ?, ?, ?)", [
            (601, '엘프 전용', 'Racial Quest', 10, 5, 8 | (1 << 32)),       # NightElf 전용(Questie 표식 비트 포함)
            (602, '인간 전용', 'Racial Quest', 10, 5, 1 | (1 << 32)),       # Human 전용
            (603, '드워프 전용', 'Dwarf Only Quest', 10, 5, 4)])
        c.commit()
        c.close()
        self.db = localdb.LocalDb.open(self.tmp / "local.sqlite")
        self.assertEqual(self.db.resolve("q", "Racial Quest", 10, "Alliance", "NightElf")["id"], 601)
        self.assertEqual(self.db.resolve("q", "Racial Quest", 10, "Alliance", "Human")["id"], 602)
        self.assertIsNone(self.db.resolve("q", "Racial Quest", 10, "Alliance"))          # 종족 모름: 둘 다 남음
        self.assertIsNone(self.db.resolve("q", "Dwarf Only Quest", 10, "Alliance", "Human"))  # 같은 진영 다른 종족
        self.assertEqual(self.db.resolve("q", "Kobold Camp Cleanup", 5, "Horde", "Orc")["id"], 7)   # 공용
        r = wd.Resolver(self.client, wd.EntityCache(None), local=self.db)
        self.assertIsNone(r.resolve("q", "Dwarf Only Quest", 10, faction="Alliance", race="Human"))
        self.assertEqual([a for t, a in self.client.calls if t == "search"], ["Dwarf Only Quest"])   # wowdb 폴백

    def test_opposite_faction_quest_excluded(self):
        # Horde 전용 단일 후보: Alliance 질의에서는 제외 → None(wowdb 폴백)
        self.db.con.close()
        c = sqlite3.connect(self.tmp / "local.sqlite")
        c.execute("INSERT INTO quests VALUES (501, '호드 전용', 'Horde Only Quest', 20, 10, 8589934770)")
        c.commit()
        c.close()
        self.db = localdb.LocalDb.open(self.tmp / "local.sqlite")
        self.assertIsNone(self.db.resolve("q", "Horde Only Quest", level=20, faction="Alliance"))
        self.assertEqual(self.db.resolve("q", "Horde Only Quest", level=20, faction="Horde")["id"], 501)
        self.assertEqual(self.db.resolve("q", "Kobold Camp Cleanup", level=5, faction="Horde")["id"], 7)  # 공용
        r = wd.Resolver(self.client, wd.EntityCache(None), local=self.db)
        self.assertIsNone(r.resolve("q", "Horde Only Quest", 20, faction="Alliance"))
        self.assertEqual([a for t, a in self.client.calls if t == "search"], ["Horde Only Quest"])   # 폴백 시도
        self.assertIn("Alliance", sys.modules["wask.claude_runner"].cache_key(sys.modules["wask.claude_runner"].validate_query(BASE_Q)))


@unittest.skipUnless(REAL_DB.is_file(), "data/db/local.sqlite 없음")
class RealDbTest(unittest.TestCase):
    def test_marshal_dughan(self):
        db = localdb.LocalDb.open(REAL_DB)
        try:
            g = db.resolve("g", "Marshal Dughan")
            self.assertEqual((g["id"], g["map"], g["src"]), (240, 1429, "local"))
            self.assertTrue(g.get("ko"))
            self.assertTrue(db.summary()["present"])
        finally:
            db.con.close()


if __name__ == "__main__":
    unittest.main()
