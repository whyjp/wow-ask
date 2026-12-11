"""서비스가 슬롯 refs 에 채우는 한국어 이름, NPC 좌표, 퀘스트 시작 NPC(st), 택일(alt).
임시 SQLite 픽스처(네트워크 없음). 판정 원천은 build.py 와 같은 tools/wowf_db/quest_alts.py 다."""
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wask.localdb as localdb  # noqa: E402
import wask.service as sv  # noqa: E402
from test_service import BASE_Q, QC, Env  # noqa: E402

GOAL = json.dumps(["Bring 10 Lightforge Ingots to Glorin Steelbrow in Thelsamar."])


def make_db(path: Path):
    c = sqlite3.connect(path)
    c.executescript("""
    CREATE TABLE meta(key TEXT, value TEXT);
    CREATE TABLE quests(id INTEGER, name_ko TEXT, name_en TEXT, level INTEGER, min_level INTEGER, race_mask INTEGER,
                        starter_kind TEXT, starter_id INTEGER, ender_kind TEXT, ender_id INTEGER,
                        objectives_ko TEXT, objectives_en TEXT, exclusive_to TEXT);
    CREATE TABLE npcs(id INTEGER, name_ko TEXT, name_en TEXT, level_min INTEGER, ui_map_id INTEGER, ko_source TEXT);
    CREATE TABLE items(id INTEGER, name_ko TEXT, name_en TEXT, item_level INTEGER);
    CREATE TABLE locations(kind TEXT, id INTEGER, role TEXT, area_id INTEGER, ui_map_id INTEGER, x REAL, y REAL,
                           zone_name_ko TEXT, status TEXT, origin TEXT);
    CREATE TABLE names_ko(kind TEXT, id INTEGER, name_ko TEXT, name_en TEXT, in_data INTEGER);
    INSERT INTO meta VALUES ('source', 'QuestieDB'), ('source_sha', '08d2eaa6f4bc3db7cd5577dc3ecef91d5a4ecc29'), ('schema', '1'),
                            ('foreverdb_version', '2026.12.03.70'), ('wago_source', 'wago.tools DB2@71139');
    INSERT INTO npcs VALUES (1217, '글로린 스틸브로우', 'Glorin Steelbrow', 30, 1437, NULL),
                            (240, '치안대장 더그한', 'Marshal Dughan', 25, 1429, 'client-wdb@71309'),
                            (241, '포에버 이름', 'Forever Name', 5, 1429, 'foreverdb@2026.12.03.70'),
                            (242, '와고 이름', 'Wago Name', 5, 1429, 'wago:Creature@71139');
    INSERT INTO locations VALUES ('npc', 1217, 'spawn', 1, 1437, 10.62, 60.58, NULL, 'ok', 'delta'),
                                 ('npc', 240, 'spawn', 12, 1429, 42.11, 65.93, NULL, 'ok', 'foreverdb');
    INSERT INTO items VALUES (2589, '리넨 옷감', 'Linen Cloth', 5);
    INSERT INTO names_ko VALUES ('npc', 77777, '이름표에만 있는 NPC', 'Name Table Only', 0);
    """)
    c.executemany("INSERT INTO quests VALUES (?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?)", [
        (324, '사라진 주괴', 'The Lost Ingots', 29, 20, 'object', 2734, 'npc', 1217, '라이트포지 주괴 10개', GOAL, '[526]'),
        (526, '라이트포지 주괴', 'Lightforge Ingots', 29, 20, 'npc', 1217, 'npc', 1217, '라이트포지 주괴 10개', GOAL, '[324]'),
        (994, '무력 탈출', 'Escape Through Force', 30, 20, 'npc', 240, 'npc', 240, '가', '["Escape by force."]', '[995]'),
        (995, '은밀한 탈출', 'Escape Through Stealth', 30, 20, 'npc', 240, 'npc', 240, '나', '["Escape by stealth."]', '[994]'),
        (7777, '디딤돌', 'Stepping Stones', 24, 14, 'npc', 1217, 'npc', 1217, '다', '["x"]', '[]'),
    ])
    c.commit()
    c.close()


class AddonFieldsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wowf_addon_fields_"))
        make_db(self.tmp / "local.sqlite")
        self.db = localdb.LocalDb.open(self.tmp / "local.sqlite")
        self.e = Env()
        self.e.svc.local = self.db
        self.e.svc.local_summary = self.db.summary()

    def tearDown(self):
        self.e.close()
        self.db.con.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def fields(self, refs, locale="koKR"):
        self.e.svc._recs["t1"] = {"locale": locale}
        return {(r["k"], r["id"]): r for r in self.e.svc._addon_fields([dict(r) for r in refs], "t1")}

    def test_quest_starter_and_alt(self):
        out = self.fields([{"k": "q", "id": 526, "n": "Lightforge Ingots"}, {"k": "q", "id": 324, "n": "The Lost Ingots"}])
        q526, q324 = out[("q", 526)], out[("q", 324)]
        self.assertEqual(q526["st"], {"id": 1217, "lk": "글로린 스틸브로우", "ds": "QuestieDB@08d2eaa",
                                      "map": 1437, "x": 10.6, "y": 60.6, "dx": "QuestieDB@08d2eaa"})
        self.assertEqual((q526["alt"], q324["alt"]), ([{"id": 324, "lk": "사라진 주괴", "ds": "QuestieDB@08d2eaa"}],
                                                      [{"id": 526, "lk": "라이트포지 주괴", "ds": "QuestieDB@08d2eaa"}]))
        self.assertNotIn("st", q324)                                   # 시작이 오브젝트면 st 없음
        self.assertEqual(q526["lk"], "라이트포지 주괴")                  # ko 가 아니라 lk: 클라이언트 이름이 앞선다
        self.assertNotIn("ko", q526)

    def test_alt_same_goal_only(self):
        out = self.fields([{"k": "q", "id": 994, "n": "Escape Through Force"}])
        self.assertNotIn("alt", out[("q", 994)])                       # 목표가 다른 택일(994/995)은 뺀다(build.py 와 같은 판정)

    def test_quest_with_target_coords_has_no_starter(self):
        out = self.fields([{"k": "q", "id": 526, "n": "x", "map": 1437, "x": 20.0, "y": 30.0}])
        self.assertNotIn("st", out[("q", 526)])                        # 클릭은 목표 좌표로 간다: 시작 NPC 는 보내지 않는다

    def test_npc_ko_coords_and_name_table_only(self):
        out = self.fields([{"k": "g", "id": 240, "n": "Marshal Dughan"}, {"k": "g", "id": 77777, "n": "Name Table Only"},
                           {"k": "i", "id": 2589, "n": "Linen Cloth"}])
        g = out[("g", 240)]
        self.assertEqual((g["lk"], g["map"], g["x"], g["y"]), ("치안대장 더그한", 1429, 42.1, 65.9))
        self.assertEqual((g["ds"], g["dx"]), ("게임 클라이언트@71309", "foreverdb@2026.12.03.70"))   # ko_source, locations.origin
        self.assertEqual(out[("g", 77777)]["lk"], "이름표에만 있는 NPC")   # entity() 에 없는 names_ko 전용 id
        self.assertEqual(out[("i", 2589)]["lk"], "리넨 옷감")

    def test_source_labels_from_db_fields(self):
        """출처 표기는 DB 필드(ko_source, locations.origin, meta)에서만 만든다. 배포 금칙 문자열(수집 방식)은 표기에 나오지 않는다."""
        L = self.db
        self.assertEqual(L.base_source(), "QuestieDB@08d2eaa")
        self.assertEqual([L.name_source("g", i) for i in (1217, 240, 241, 242, 77777)],
                         ["QuestieDB@08d2eaa", "게임 클라이언트@71309", "foreverdb@2026.12.03.70", "wago.tools DB2@71139",
                          "QuestieDB@08d2eaa"])
        self.assertEqual(L.source_label("addon-tooltip@2026-12-05"), "게임 클라이언트@2026-12-05")
        self.assertEqual([L.coord_source("g", i) for i in (1217, 240)], ["QuestieDB@08d2eaa", "foreverdb@2026.12.03.70"])
        for bad in ("addon-tooltip", "client-wdb", "NPC 이름 수집", "WowAskDevTools"):
            self.assertNotIn(bad, L.source_label("addon-tooltip@x") + L.source_label("client-wdb@1")
                             + L.source_label("client-cache@71346") + L.source_label("addon-api@2026-12-11"))
        self.assertEqual(L.source_label("client-cache@71346"), "게임 클라이언트@71346")
        self.assertEqual(L.source_label("addon-api@2026-12-11"), "게임 클라이언트@2026-12-11")

    def test_no_meta_no_label(self):
        """meta 에 원천 이름이 없으면 출처 표기를 만들지 않는다(값을 지어내지 않는다)."""
        self.db.con.close()
        c = sqlite3.connect(self.tmp / "local.sqlite")
        c.execute("DELETE FROM meta WHERE key = 'source'")
        c.commit()
        c.close()
        self.db = localdb.LocalDb.open(self.tmp / "local.sqlite")
        self.e.svc.local = self.db
        q = self.fields([{"k": "q", "id": 526, "n": "x"}])[("q", 526)]
        self.assertEqual(q["lk"], "라이트포지 주괴")
        self.assertNotIn("ds", q)
        self.assertNotIn("ds", q["st"])

    def test_existing_values_kept(self):
        out = self.fields([{"k": "g", "id": 240, "n": "x", "ko": "백엔드 이름", "map": 1, "x": 1.0, "y": 2.0}])
        g = out[("g", 240)]
        self.assertEqual((g["ko"], g["map"], g["x"], "lk" in g, "ds" in g, "dx" in g), ("백엔드 이름", 1, 1.0, False, False, False))

    def test_prefilled_local_values_get_sources(self):
        """앞 단계(_apply_local, 자동 링크, 로컬 도구 엔티티)가 로컬 DB 값으로 채운 ko·좌표에도 출처를 싣는다."""
        out = self.fields([{"k": "g", "id": 240, "n": "Marshal Dughan", "ko": "치안대장 더그한", "map": 1429, "x": 42.1, "y": 65.9},
                           {"k": "q", "id": 526, "n": "Lightforge Ingots", "ko": "라이트포지 주괴"}])
        g, q = out[("g", 240)], out[("q", 526)]
        self.assertEqual((g["ds"], g["dx"], "lk" in g), ("게임 클라이언트@71309", "foreverdb@2026.12.03.70", False))
        self.assertEqual(q["ds"], "QuestieDB@08d2eaa")

    def test_prefilled_other_values_no_sources(self):
        """게임·wowdb 가 준 다른 값(퀘스트 로그 제목, 다른 좌표)에는 출처를 싣지 않는다."""
        out = self.fields([{"k": "g", "id": 240, "n": "x", "ko": "치안대장 더그한", "map": 1429, "x": 50.0, "y": 40.0},
                           {"k": "q", "id": 526, "n": "x", "ko": "게임 속 다른 제목", "map": 1437, "x": 1.0, "y": 2.0}])
        g, q = out[("g", 240)], out[("q", 526)]
        self.assertEqual(("ds" in g, "dx" in g, g["x"]), (True, False, 50.0))   # 이름은 DB 와 같고 좌표는 다르다
        self.assertFalse({"ds", "dx", "st"} & set(q))

    def test_enus_prefilled_no_name_source(self):
        """koKR 이 아니면 이름 출처(ds)를 싣지 않는다(이름은 클라이언트 언어). 좌표 출처는 같다."""
        out = self.fields([{"k": "g", "id": 240, "n": "Marshal Dughan", "map": 1429, "x": 42.1, "y": 65.9}], locale="enUS")
        g = out[("g", 240)]
        self.assertEqual(("ds" in g, g.get("dx")), (False, "foreverdb@2026.12.03.70"))

    def test_enus_no_korean(self):
        out = self.fields([{"k": "q", "id": 526, "n": "Lightforge Ingots"}, {"k": "g", "id": 240, "n": "Marshal Dughan"}],
                          locale="enUS")
        self.assertFalse({"ko", "lk"} & set(out[("q", 526)]))
        self.assertEqual(out[("q", 526)]["st"], {"id": 1217, "n": "Glorin Steelbrow", "map": 1437, "x": 10.6, "y": 60.6,
                                                 "dx": "QuestieDB@08d2eaa"})   # 좌표 출처는 로케일과 무관
        self.assertEqual(out[("g", 240)]["x"], 42.1)                   # 좌표는 로케일과 무관(애드온 RefCoords 와 같다)

    def test_no_local_db_passthrough(self):
        self.e.svc.local = None
        refs = [{"k": "q", "id": 526, "n": "x"}]
        self.assertEqual(self.e.svc._addon_fields(refs, "t1"), refs)

    def test_slot_record_carries_fields(self):
        """새 답이 슬롯 Data.lua 에 st/alt 를 싣는다(Q 프레임 → 가짜 답 → _finish)."""
        self.e.svc.ask_fn = lambda q, **kw: {"ok": True, "src": "fake", "conf": "mid", "lines": ["{q:526} 와 {q:7777}"],
                                            "meta": {}, "entities": {}}
        self.e.frame("Q", **BASE_Q, qid=f"{QC}-001", slot="1")
        self.e.settle()
        txt = (self.e.store.root / "WowAskSlot001" / "Data.lua").read_text(encoding="utf-8")
        self.assertIn('alt = { { id = 324, ds = "QuestieDB@08d2eaa", lk = "사라진 주괴" } }', txt)
        self.assertIn("st = { id = 1217", txt)

    def test_early_lines_path_carries_fields(self):
        """줄 먼저 쓰기(_on_lines)로 쓴 최종 ok 레코드에도 보강이 있다. 최종 줄이 같으면 _finish 는 슬롯을 다시 쓰지 않으므로
        게임은 이 레코드만 본다(인게임에서 자료 줄이 빠졌던 경로)."""
        self.e.svc._pass_events = True
        seen = {}

        def ask_fn(q, on_event=None, on_lines=None, **_kw):
            on_lines(["{q:526} 확인"], "high", "로컬 DB")
            seen["early"] = (self.e.store.root / "WowAskSlot001" / "Data.lua").read_text(encoding="utf-8")
            return {"ok": True, "lines": ["{q:526} 확인"], "conf": "high", "src": "로컬 DB", "timing": {}}
        self.e.svc.ask_fn = ask_fn
        self.e.frame("Q", **{**BASE_Q, "intent": "ask"}, text="질문", qid=f"{QC}-001", slot="1")
        self.e.settle()
        early = seen["early"]
        self.assertIn("st = { id = 1217", early)
        self.assertIn('ds = "QuestieDB@08d2eaa"', early)
        self.assertIn("alt = {", early)

    def test_refs_log_env(self):
        """WASK_REFS_LOG=1 이면 슬롯 refs 요약 한 줄을 로그에 남긴다(이름 값 없음). 기본은 꺼짐."""
        import os
        self.e.svc._recs["t9"] = {"locale": "koKR"}
        n0 = len(self.e.out)
        self.e.svc._slot_refs([{"k": "g", "id": 240, "n": "Marshal Dughan"}], "t9")
        self.assertFalse(any(x.startswith("refs q=") or " refs q=" in x for x in self.e.out[n0:]))
        os.environ["WASK_REFS_LOG"] = "1"
        self.addCleanup(os.environ.pop, "WASK_REFS_LOG", None)
        self.e.svc._slot_refs([{"k": "g", "id": 240, "n": "Marshal Dughan"}, {"k": "q", "id": 526, "n": "x"}], "t9")
        line = next(x for x in self.e.out[n0:] if "refs q=t9" in x)
        self.assertIn("n=2", line)
        self.assertIn("g240 ko- lk", line)
        self.assertIn("ds", line)
        self.assertIn("st(lk,ds,dx)", line)
        self.assertNotIn("치안대장", line)        # 이름 값은 싣지 않는다
        self.assertNotIn("42.1", line)

    def test_write_part_answers_carry_fields(self):
        """--fast-answer 의 빠른 답 part 레코드(_answer → _write_part)의 answers refs 에도 보강이 있다."""
        import time
        e = self.e
        e.svc._pass_events = True
        e.svc.fast_enabled = True
        e.svc.fast_timeout, e.svc.deep_timeout = 2.0, 4.0

        def ask_fn(q, on_event=None, tier="deep", proc_holder=None, timeout=None, **_kw):
            if tier == "fast":
                return {"ok": True, "tier": "fast", "lines": ["{q:526} 빠른 답"], "conf": "low", "src": "로컬 DB",
                        "meta": {}, "entities": {}}
            time.sleep(1.5)
            return {"ok": True, "tier": "deep", "lines": ["{q:526} 자세한 답"], "conf": "mid", "src": "로컬 DB",
                    "meta": {}, "entities": {}}
        e.svc.ask_fn = ask_fn
        e.frame("Q", **{**BASE_Q, "intent": "ask"}, text="질문", qid=f"{QC}-001", slot="1")
        e.svc.poll_once()
        part = None
        end = time.time() + 6
        while time.time() < end and part is None:
            try:
                txt = self.slot_text(1)
            except (OSError, PermissionError):
                txt = ""
            if 'status = "part"' in txt and "answers = " in txt and "빠른 답" in txt:
                part = txt
            time.sleep(0.02)
        self.assertIsNotNone(part, "빠른 답 part 레코드를 보지 못함")
        self.assertIn("st = { id = 1217", part)
        self.assertIn('alt = { { id = 324, ds = "QuestieDB@08d2eaa"', part)
        e.settle()

    def slot_text(self, n):
        return (self.e.store.root / f"WowAskSlot{n:03d}" / "Data.lua").read_text(encoding="utf-8")

    def test_answers_path_carries_fields(self):
        """누적 답(20.2)의 각 답 refs 도 보강된다(_finish 의 answers 경로). 최상위 refs 는 비워 이 경로만 본다."""
        qid = f"{QC}-002"
        self.e.svc._recs[qid] = {"locale": "koKR", "question": "", "intent": "ask"}
        self.e.svc._complete_record = lambda *a, **k: None   # 대시보드 기록 마무리는 이 시험의 대상이 아니다(슬롯은 그 전에 쓴다)
        ans = [{"tier": "fast", "lines": ["빠른 답 {q:526}"], "refs": [{"k": "q", "id": 526, "n": "Lightforge Ingots"}]}]
        self.e.svc._finish(qid, "AbCd1234", "ask", "k", 2, __import__("time").time(), {"ok": True, "lines": ["자세한 답"]},
                           False, answers=ans, cost_row=False)
        txt = self.slot_text(2)
        self.assertIn("answers = ", txt)
        self.assertIn("st = { id = 1217", txt)
        self.assertIn('alt = { { id = 324, ds = "QuestieDB@08d2eaa", lk = "사라진 주괴" } }', txt)

    def test_progress_factrefs_carry_fields(self):
        """진행 레코드(22절)의 사실 버튼 factrefs 도 보강된다(_write_progress_record 경로)."""
        qid = f"{QC}-003"
        self.e.svc._recs[qid] = {"locale": "koKR", "question": ""}
        self.e.svc._write_progress_record(qid, "ask", 3, __import__("time").time(), {}, [], [],
                                          [{"k": "q", "id": 526, "n": "Lightforge Ingots"}, {"k": "g", "id": 240, "n": "x"}])
        txt = self.slot_text(3)
        self.assertIn("factrefs = ", txt)
        self.assertIn("st = { id = 1217", txt)
        self.assertIn('lk = "치안대장 더그한"', txt)


class QuestNameSourceFixtureTest(unittest.TestCase):
    """합성 DB: quests.ko_source(목표 문장 채움 표시)는 제목 출처가 아니고, 제목 사이드카와 같은 제목은 게임 클라이언트."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wowf_qname_"))
        c = sqlite3.connect(self.tmp / "local.sqlite")
        c.executescript("""
        CREATE TABLE meta(key TEXT, value TEXT);
        CREATE TABLE quests(id INTEGER, name_ko TEXT, name_en TEXT, origin TEXT, ko_source TEXT);
        CREATE TABLE quest_titles_ko(quest_id INTEGER PRIMARY KEY, title_ko TEXT NOT NULL, collected_at TEXT);
        INSERT INTO meta VALUES ('source', 'QuestieDB'), ('source_sha', '08d2eaa6f4bc'), ('titles_ko_build', '71139'),
                                ('foreverdb_version', '2026.12.03.70');
        INSERT INTO quests VALUES (1, '기본 제목', 'Base', 'base', 'foreverdb@x'),
                                  (2, '게임 제목', 'Client', 'delta', 'foreverdb@x'),
                                  (3, '포에버 행', 'Forever', 'foreverdb', NULL);
        INSERT INTO quest_titles_ko VALUES (2, '게임 제목', '2026-12-05');
        """)
        c.commit()
        c.close()
        self.db = localdb.LocalDb.open(self.tmp / "local.sqlite")

    def tearDown(self):
        self.db.con.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_ko_source_not_title_source(self):
        self.assertEqual(self.db.name_source("q", 1), "QuestieDB@08d2eaa")      # ko_source='foreverdb@x' 이어도 기본 원천

    def test_sidecar_title_is_client(self):
        self.assertEqual(self.db.name_source("q", 2), "게임 클라이언트@71139")

    def test_forever_origin_row(self):
        self.assertEqual(self.db.name_source("q", 3), "foreverdb@2026.12.03.70")


REAL_DB = Path(os.environ.get("WASK_TEST_DB") or Path(__file__).resolve().parent.parent.parent / "data" / "db" / "local.sqlite")   # 워크트리에서는 WASK_TEST_DB 로 지정


@unittest.skipUnless(REAL_DB.is_file(), "data/db/local.sqlite 없음")
class RealDbNameSourceTest(unittest.TestCase):
    """실제 DB 로 고정한 이름 출처: quests.ko_source(foreverdb@…)는 목표 문장(objectives_ko) 표시라 제목 출처가 아니다."""

    def setUp(self):
        self.db = localdb.LocalDb.open(REAL_DB)
        self.addCleanup(self.db.con.close)

    def test_quest_title_sources(self):
        L_ = self.db
        ks = dict(L_._q("SELECT id, ko_source FROM quests WHERE id IN (7, 8152, 76156)"))
        self.assertTrue(str(ks[8152]).startswith("foreverdb@") and str(ks[76156]).startswith("foreverdb@"))   # 전제: 목표 문장 채움 표시
        self.assertEqual(L_.name_source("q", 7), L_.base_source())
        for qid in (8152, 76156):
            label = L_.name_source("q", qid)
            self.assertFalse(label.startswith("foreverdb@"), (qid, label))
            in_titles = L_._q("SELECT 1 FROM quest_titles_ko q JOIN quests t ON t.id = q.quest_id "
                              "WHERE q.quest_id = ? AND q.title_ko = t.name_ko", (qid,))
            self.assertEqual(label.startswith("게임 클라이언트"), bool(in_titles), (qid, label))

    def test_npc_item_ko_source_is_name_source(self):
        L_ = self.db
        nid = L_._q("SELECT id FROM npcs WHERE ko_source LIKE 'foreverdb@%' AND name_ko IS NOT NULL LIMIT 1")[0][0]
        self.assertTrue(L_.name_source("g", nid).startswith("foreverdb@"))
        iid = L_._q("SELECT id FROM items WHERE ko_source LIKE 'foreverdb@%' AND name_ko IS NOT NULL LIMIT 1")[0][0]
        self.assertTrue(L_.name_source("i", iid).startswith("foreverdb@"))


if __name__ == "__main__":
    unittest.main()
