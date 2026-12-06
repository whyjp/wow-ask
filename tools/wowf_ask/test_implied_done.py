"""후손 퀘스트가 완료·진행 중이면 조상은 이미 지난 것으로 추정한다(implied_done). _gate, local_zone_quests, local_quest 에 반영.
합성 DB·합성 프로필만 쓴다. 실제 DB(WOWF_REAL_DB, 읽기 전용)가 있으면 그늘숲 사례를 합성 프로필로 확인한다. 계정·캐릭터 정보는 쓰지 않는다."""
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

import wask.local_mcp as LM  # noqa: E402
import wask.profiles as pf  # noqa: E402

PID = "3fa9c2d1"
ZONE = 100

# (id, level, group, single, repeatable)
QUESTS = [
    (1, 20, [], [], 0), (2, 20, [], [1], 0), (3, 20, [], [2], 0),             # 선형 1 -> 2 -> 3
    (11, 20, [], [], 0), (12, 20, [], [11], 0),                               # 진행 중 후손
    (21, 20, [], [], 0), (22, 20, [], [], 0), (23, 20, [], [21, 22], 0),      # OR 선행 후보 둘
    (31, 20, [], [], 0), (32, 20, [], [], 0), (33, 20, [31, 32], [], 0),      # AND 선행 둘
    (41, 20, [], [], 0), (42, 20, [], [41], 0),                               # 완료 목록 없는 프로필용
    (51, 20, [], [], 1), (52, 20, [], [51], 0),                               # 반복 퀘스트가 선행
    (61, 20, [62], [63, 64], 0), (62, 20, [], [], 0), (63, 20, [], [], 0), (64, 20, [], [], 0),   # AND + OR 혼합
    (71, 20, [], [], 0), (72, 20, [], [71], 0), (73, 20, [], [72], 0),        # 사슬 가운데가 반복 퀘스트가 아님: 맨 앞 71 은 73 완료로 추정
    (81, 20, [], [82], 0), (82, 20, [], [81], 0),                             # 순환(원천 오류): 끝나야 한다
]


def make_db(path: Path, with_repeatable_col: bool = True) -> None:
    con = sqlite3.connect(path)
    con.executescript("""
    CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
    CREATE TABLE areas(kind TEXT, id INTEGER, name_ko TEXT, name_en TEXT, parent_id INTEGER, continent_id INTEGER,
      exploration_level INTEGER, faction_group_mask INTEGER, flags INTEGER, PRIMARY KEY(kind, id));
    INSERT INTO areas VALUES ('area', 100, '합성 숲', 'Synth Wood', NULL, 0, 0, 0, 0);
    """)
    rep = ", repeatable INTEGER" if with_repeatable_col else ""
    con.execute("CREATE TABLE quests(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, level INTEGER, min_level INTEGER, "
                "race_mask INTEGER, class_mask INTEGER, zone_id INTEGER, starter_kind TEXT, starter_id INTEGER, ender_kind TEXT, "
                "ender_id INTEGER, next_quest INTEGER, objectives_en TEXT, objectives_ko TEXT, pre_quest_group TEXT, "
                f"pre_quest_single TEXT, origin TEXT, exclusive_to TEXT{rep})")
    for qid, lv, grp, sgl, rp in QUESTS:
        vals = (qid, f"퀘스트 {qid}", f"Quest {qid}", lv, 1, 0, None, ZONE, None, None, None, None, None, None, None,
                json.dumps(grp), json.dumps(sgl), "base", "[]")
        con.execute(f"INSERT INTO quests VALUES ({','.join('?' * (len(vals) + (1 if with_repeatable_col else 0)))})",
                    vals + ((rp,) if with_repeatable_col else ()))
    con.commit()
    con.close()


def make_crumb_db(path: Path) -> None:
    """합성 DB + 브레드크럼 열(breadcrumb_for, breadcrumbs). 201 은 202 로 이어지는 건너뛸 수 있는 소개 퀘스트인데 원본 행은 202 의 선행이 [201] 이다
    (148←165 처럼). 203 은 202 의 후손. 211·212 는 서로 택일(exclusive_to)이고 213 은 둘 중 하나를 선행으로, 214 는 211 만 선행으로 둔다."""
    make_db(path)
    con = sqlite3.connect(path)
    con.execute("ALTER TABLE quests ADD COLUMN breadcrumb_for INTEGER")
    con.execute("ALTER TABLE quests ADD COLUMN breadcrumbs TEXT")
    rows = [(201, [], [], 0, 202, None), (202, [], [201], 0, None, [201]), (203, [], [202], 0, None, None),
            (211, [], [], 0, None, None), (212, [], [], 0, None, None), (213, [], [211, 212], 0, None, None),
            (214, [], [211], 0, None, None), (221, [], [], 1, 222, None), (222, [], [221], 0, None, [221])]
    for qid, grp, sgl, rp, bf, bl in rows:
        ex = "[212]" if qid == 211 else "[211]" if qid == 212 else "[]"
        con.execute("INSERT INTO quests(id, name_ko, name_en, level, min_level, race_mask, zone_id, pre_quest_group, pre_quest_single, "
                    "origin, exclusive_to, repeatable, breadcrumb_for, breadcrumbs) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (qid, f"퀘스트 {qid}", f"Quest {qid}", 20, 1, 0, ZONE, json.dumps(grp), json.dumps(sgl), "base", ex, rp, bf,
                     json.dumps(bl) if bl is not None else None))
    con.commit()
    con.close()


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="wowf_implied_"))
        make_db(cls.dir / "local.sqlite")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def setUp(self):
        self.store = pf.ProfileStore(Path(tempfile.mkdtemp(prefix="wowf_implied_p_", dir=self.dir)))
        self.ver = 0

    def send(self, cat, recs):
        self.ver += 1
        self.store.apply_part(PID, cat, self.ver, 1_796_200_000 + self.ver, 1, 1, "~".join(recs))

    def srv(self):
        return LM.LocalServer(self.dir / "local.sqlite", profile=self.store.path(PID))

    def call(self, name, args, srv=None):
        r = (srv or self.srv()).handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                        "params": {"name": name, "arguments": args}})["result"]
        self.assertFalse(r["isError"], r["content"][0]["text"])
        return json.loads(r["content"][0]["text"])

    def zq(self):
        return self.call("local_zone_quests", {"zone": "합성 숲", "level": 20, "limit": 30})

    def listed(self, z):
        return {q["id"]: q for q in z["key_quests"]}

    def gate(self, qid, srv=None):
        srv = srv or self.srv()
        row = srv.db.q("SELECT pre_quest_group, pre_quest_single FROM quests WHERE id=?", (qid,))[0]
        return srv._gate(qid, row[0], row[1], srv._player_progress())


class Breadcrumb(Base):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="wowf_crumb_"))
        make_crumb_db(cls.dir / "local.sqlite")

    def test_target_in_log_skips_the_breadcrumb_without_calling_it_done(self):
        self.send("quests_done", ["999"])
        self.send("quests", ["202,20,0,합성 숲,퀘스트 202,o"])
        g = self.gate(201)
        self.assertEqual((g["state"], g["available"], g["reason"], g["basis"]), ("skipped_breadcrumb", False, "skipped_breadcrumb", "breadcrumb"))
        self.assertEqual(g["breadcrumb_for"], {"id": 202, "display_name": "퀘스트 202", "state": "in_log"})
        self.assertIn("완료했다는 뜻이 아니다", g["note"])
        self.assertIn("community", g["note"])
        z = self.zq()
        self.assertNotIn(201, self.listed(z))
        self.assertEqual(z["skipped_breadcrumb_excluded"], 1)
        self.assertNotIn("already_done_implied", z)
        self.assertEqual(z["already_done_excluded"], 0)                  # 건너뛴 소개 퀘스트는 완료 건수에 들지 않는다

    def test_descendant_done_skips_breadcrumb_but_does_not_imply_it(self):
        self.send("quests_done", ["203"])
        srv = self.srv()
        pp = srv._player_progress()
        self.assertEqual(pp["implied"], {202: 203})                       # 목적 퀘스트는 지난 것으로 추정
        self.assertEqual(pp["skipped"], {201: 202})                       # 브레드크럼은 건너뛴 것, 완료 추정이 아니다
        self.assertEqual(self.gate(201, srv)["reason"], "skipped_breadcrumb")
        self.assertEqual(self.gate(202, srv)["basis"], "implied")

    def test_target_not_started_leaves_breadcrumb_available(self):
        self.send("quests_done", ["999"])
        z = self.zq()
        ids = self.listed(z)
        self.assertIs(ids[201]["available"], True)
        self.assertNotIn("skipped_breadcrumb_excluded", z)

    def test_target_is_available_without_the_breadcrumb(self):
        self.send("quests_done", ["999"])
        g = self.gate(202)
        self.assertIs(g["available"], True)                              # 원본 행은 선행 [201] 이지만 201 은 건너뛸 수 있다
        self.assertTrue(g["requires_any"][0]["optional_breadcrumb"])
        self.assertIs(self.listed(self.zq())[202]["available"], True)

    def test_descendant_stays_blocked_until_target_is_done(self):
        self.send("quests_done", ["201"])
        g = self.gate(203)
        self.assertIs(g["available"], False)
        self.assertEqual([b["id"] for b in g["blocked_by"]], [202])

    def test_breadcrumb_done_by_record_stays_a_record(self):
        self.send("quests_done", ["201", "202"])
        self.assertEqual(self.gate(201)["basis"], "record")

    def test_repeatable_breadcrumb_is_never_skipped(self):
        self.send("quests_done", ["222"])
        pp = self.srv()._player_progress()
        self.assertNotIn(221, pp["skipped"])
        self.assertNotIn(221, pp["implied"])
        self.assertEqual(self.gate(221)["state"], "todo")

    def test_mutually_exclusive_pair_is_not_inferred_from_one_descendant(self):
        self.send("quests_done", ["213"])                                 # 213 의 선행은 211 또는 212(택일 쌍): 어느 쪽인지 모른다
        self.assertEqual(self.srv()._player_progress()["implied"], {})
        self.send("quests_done", ["213", "214"])                          # 214 는 211 만 선행: 211 은 추정, 짝 212 는 추정하지 않는다
        pp = self.srv()._player_progress()
        self.assertEqual(pp["implied"], {211: 214})

    def test_without_done_list_nothing_is_skipped(self):
        self.send("quests", ["202,20,0,합성 숲,퀘스트 202,o"])
        pp = self.srv()._player_progress()
        self.assertEqual((pp["implied"], pp["skipped"]), ({}, {}))

    def test_db_without_breadcrumb_columns_still_works(self):
        d = Path(tempfile.mkdtemp(prefix="wowf_nocrumb_", dir=self.dir))
        make_db(d / "local.sqlite")
        self.send("quests_done", ["3"])
        srv = LM.LocalServer(d / "local.sqlite", profile=self.store.path(PID))
        pp = srv._player_progress()
        self.assertEqual(pp["skipped"], {})
        self.assertEqual(set(pp["implied"]), {1, 2})


class ImpliedDone(Base):
    def test_a_done_descendant_removes_ancestors_and_counts_them(self):
        self.send("quests_done", ["3"])
        z = self.zq()
        ids = self.listed(z)
        self.assertNotIn(1, ids)
        self.assertNotIn(2, ids)
        self.assertNotIn(3, ids)
        self.assertEqual(z["already_done_excluded"], 3)                  # 3 은 기록, 1·2 는 추정
        self.assertEqual(z["already_done_implied"], 2)
        self.assertEqual({(e["id"], e["implied_by"]["id"]) for e in z["already_done_implied_ids"]}, {(1, 3), (2, 3)})
        self.assertEqual(z["already_done_implied_ids"][0]["display_name"], "퀘스트 1")
        self.assertIn("추정", z["already_done_note"])
        for q in (11, 21, 31, 41, 51, 71):                                # 다른 갈래는 그대로
            self.assertIn(q, ids)

    def test_a_gate_marks_basis_and_witness(self):
        self.send("quests_done", ["3"])
        g1, g2, g3 = self.gate(1), self.gate(2), self.gate(3)
        self.assertEqual((g3["state"], g3["available"], g3["reason"], g3["basis"]), ("done", False, "done", "record"))
        for g in (g1, g2):
            self.assertEqual((g["state"], g["available"], g["reason"], g["basis"]), ("implied_done", False, "implied", "implied"))
            self.assertIn("단정하지 않는다", g["note"])
        self.assertEqual(g2["implied_by"]["id"], 3)                       # 가장 가까운 기록 퀘스트
        self.assertEqual(g1["implied_by"]["id"], 3)                       # 1 의 근거도 기록으로 확인된 3
        self.assertEqual(g1["implied_by"]["state"], "done")

    def test_b_in_log_descendant_removes_ancestor(self):
        self.send("quests_done", ["999"])
        self.send("quests", ["12,20,0,합성 숲,퀘스트 12,o"])
        z = self.zq()
        ids = self.listed(z)
        self.assertNotIn(11, ids)
        self.assertEqual(ids[12]["state"], "in_log")
        self.assertEqual(z["already_done_implied"], 1)
        g = self.gate(11)
        self.assertEqual(g["implied_by"], {"id": 12, "display_name": "퀘스트 12", "state": "in_log"})

    def test_c_two_or_candidates_are_not_inferred(self):
        self.send("quests_done", ["23"])
        z = self.zq()
        ids = self.listed(z)
        self.assertIn(21, ids)
        self.assertIn(22, ids)
        self.assertIs(ids[21]["available"], True)
        self.assertEqual(self.gate(21)["state"], "todo")
        self.assertEqual(self.gate(22)["state"], "todo")
        self.assertNotIn("already_done_implied", z)

    def test_and_prerequisites_are_all_inferred(self):
        self.send("quests_done", ["33"])
        ids = self.listed(self.zq())
        self.assertNotIn(31, ids)
        self.assertNotIn(32, ids)

    def test_and_plus_or_only_the_and_part_is_inferred(self):
        self.send("quests_done", ["61"])
        ids = self.listed(self.zq())
        self.assertNotIn(62, ids)                                          # 전부 필요한 선행
        self.assertIn(63, ids)                                             # 하나만 필요한 후보 둘
        self.assertIn(64, ids)

    def test_d_no_done_list_means_no_inference(self):
        self.send("quests", ["42,20,0,합성 숲,퀘스트 42,o"])                # 완료 목록(quests_done) 없이 로그만
        srv = self.srv()
        pp = srv._player_progress()
        self.assertFalse(pp["have_done_list"])
        self.assertEqual(pp["implied"], {})
        g = self.gate(41, srv)
        self.assertEqual(g["state"], "unknown")                        # 41 의 완료 여부를 알 수 없고 추정하지도 않는다
        g = self.gate(41, srv)
        self.assertNotIn("basis", g)
        g = self.gate(42, srv)                                         # 진행 중인 42 는 로그가 있으니 in_log, 선행 41 은 unknown 으로 남는다
        self.assertEqual(g["state"], "in_log")
        self.assertEqual({e["id"]: e["state"] for e in g["requires_any"]}, {41: "unknown"})
        z = self.zq()
        self.assertNotIn("already_done_implied", z)
        self.assertNotIn("basis", json.dumps(z))

    def test_no_profile_means_no_inference(self):
        srv = LM.LocalServer(self.dir / "local.sqlite")
        self.assertIsNone(srv._player_progress())
        row = srv.db.q("SELECT pre_quest_group, pre_quest_single FROM quests WHERE id=1")[0]
        g = srv._gate(1, row[0], row[1], None)
        self.assertEqual(g["state"], "unknown")
        self.assertIsNone(g["available"])

    def test_e_repeatable_prerequisite_is_not_inferred(self):
        self.send("quests_done", ["52"])
        z = self.zq()
        ids = self.listed(z)
        self.assertIn(51, ids)                                             # 반복 퀘스트는 다시 받을 수 있다
        self.assertIs(ids[51]["available"], True)
        self.assertEqual(self.gate(51)["state"], "todo")
        self.assertNotIn("already_done_implied", z)

    def test_inference_walks_through_a_chain_not_only_one_step(self):
        self.send("quests_done", ["73"])
        self.assertEqual({q for q in (71, 72) if self.gate(q)["state"] == "implied_done"}, {71, 72})

    def test_own_record_wins_over_inference(self):
        self.send("quests_done", ["1", "3"])                               # 2 는 기록 없음(누락), 1·3 은 기록
        self.assertEqual(self.gate(1)["basis"], "record")
        self.assertEqual(self.gate(2)["basis"], "implied")

    def test_implied_prerequisite_unblocks_a_later_quest(self):
        # 33 은 31·32 가 끝나야 받는다. 33 의 후손이 없는 대신 31 만 기록이고 32 는 후손 완료로 추정되는 경우
        d = Path(tempfile.mkdtemp(prefix="wowf_implied_2_", dir=self.dir))
        db = d / "local.sqlite"
        make_db(db)
        con = sqlite3.connect(db)
        con.execute("INSERT INTO quests VALUES (34, 'q34', 'Quest 34', 20, 1, 0, NULL, 100, NULL, NULL, NULL, NULL, NULL, NULL, NULL, "
                    "'[]', '[32]', 'base', '[]', 0)")
        con.execute("INSERT INTO quests VALUES (35, 'q35', 'Quest 35', 20, 1, 0, NULL, 100, NULL, NULL, NULL, NULL, NULL, NULL, NULL, "
                    "'[]', '[34]', 'base', '[]', 0)")
        con.commit()
        con.close()
        self.send("quests_done", ["31", "35"])                             # 35 완료 -> 34, 32 추정. 33(31·32 필요)은 받을 수 있다
        srv = LM.LocalServer(db, profile=self.store.path(PID))
        g = self.gate(33, srv)
        self.assertIs(g["available"], True)
        self.assertEqual({e["id"]: e.get("basis") for e in g["requires_all"]}, {31: None, 32: "implied"})

    def test_cycle_terminates(self):
        self.send("quests_done", ["81"])
        pp = self.srv()._player_progress()
        self.assertEqual(pp["implied"], {82: 81})

    def test_old_db_without_repeatable_column(self):
        d = Path(tempfile.mkdtemp(prefix="wowf_implied_old_", dir=self.dir))
        make_db(d / "local.sqlite", with_repeatable_col=False)
        self.send("quests_done", ["3"])
        srv = LM.LocalServer(d / "local.sqlite", profile=self.store.path(PID))
        self.assertEqual(set(srv._player_progress()["implied"]), {1, 2})

    def test_series_hint_is_not_given_for_implied_done_target(self):
        self.send("quests_done", ["3"])
        srv = self.srv()
        self.assertIsNotNone(srv._series_hint(1, {"state": "todo"}))       # 3단계 연쇄라 평소에는 힌트가 나온다
        self.assertIsNone(srv._series_hint(1, self.gate(1, srv)))

    def test_zone_xp_and_route_treat_implied_as_done(self):
        self.send("quests_done", ["3"])
        srv = self.srv()
        self.assertEqual(srv._done_ids(srv._player_progress()), {1, 2, 3})
        self.assertEqual(LM.LocalServer._done_ids(None), set())


REAL = Path(os.environ.get("WOWF_REAL_DB") or HERE.parents[1] / "data" / "db" / "local.sqlite")


@unittest.skipUnless(REAL.is_file(), "로컬 DB(data/db/local.sqlite 또는 WOWF_REAL_DB)가 없으면 건너뜀")
class RealDb(unittest.TestCase):
    """실제 DB(읽기 전용) + 합성 프로필. 그늘숲 연쇄 퀘스트 은둔자(165)는 후손 148·149 등이 완료 목록에 있으면 지난 것이다."""

    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="wowf_implied_real_"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def server(self, done, log=(), name=None):
        self.n = getattr(self, "n", 0) + 1                      # 시험마다 새 프로필 폴더(같은 폴더에 버전 1 을 다시 쓰면 무시된다)
        store = pf.ProfileStore(self.dir / (name or "p") / f"{self.id()}_{self.n}")
        store.apply_part(PID, "quests_done", 1, 1_796_200_000, 1, 1, "~".join(str(x) for x in done))
        if log:
            store.apply_part(PID, "quests", 2, 1_796_200_001, 1, 1, "~".join(f"{q},25,0,그늘숲,시험,o" for q in log))
        return LM.LocalServer(REAL, profile=store.path(PID))

    def call(self, srv, name, args):
        r = srv.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}})["result"]
        self.assertFalse(r["isError"], r["content"][0]["text"])
        return json.loads(r["content"][0]["text"])

    @staticmethod
    def has_crumb_cols() -> bool:
        """DB 에 브레드크럼 열(quests.breadcrumb_for)이 있으면 165 는 건너뛴 소개 퀘스트(skipped), 없으면 후손 완료로 추정(implied)."""
        con = sqlite3.connect(f"file:{REAL.resolve().as_posix()}?mode=ro", uri=True)
        try:
            return "breadcrumb_for" in {r[1] for r in con.execute("PRAGMA table_info(quests)")}
        finally:
            con.close()

    def test_f_duskwood_hermit_is_dropped_when_descendants_are_done(self):
        srv = self.server([148, 149])
        z = self.call(srv, "local_zone_quests", {"zone": "그늘숲", "level": 28, "limit": 30})
        self.assertNotIn(165, {q["id"] for q in z["key_quests"]})
        g = self.call(srv, "local_quest", {"id": 165})["gate"]
        pp = srv._player_progress()
        if self.has_crumb_cols():
            self.assertGreaterEqual(z["skipped_breadcrumb_excluded"], 1)
            self.assertEqual((g["state"], g["reason"], g["basis"]), ("skipped_breadcrumb", "skipped_breadcrumb", "breadcrumb"))
            self.assertEqual(pp["skipped"][165], 148)
            self.assertNotIn(165, pp["implied"])
        else:
            self.assertGreaterEqual(z["already_done_implied"], 1)
            self.assertIn(165, {e["id"] for e in z["already_done_implied_ids"]})
            self.assertEqual((g["state"], g["reason"], g["basis"]), ("implied_done", "implied", "implied"))
            self.assertEqual(pp["implied"][165], 148)

    def test_f_without_descendants_the_hermit_is_offered(self):
        srv = self.server([1])
        z = self.call(srv, "local_zone_quests", {"zone": "그늘숲", "level": 25, "limit": 30})
        self.assertIn(165, {q["id"] for q in z["key_quests"]})
        self.assertEqual(self.call(srv, "local_quest", {"id": 165})["gate"]["state"], "todo")

    def test_f_in_log_descendant_also_counts(self):
        srv = self.server([1], log=[148])
        pp = srv._player_progress()
        self.assertEqual((pp["skipped"] if self.has_crumb_cols() else pp["implied"])[165], 148)

    def test_f_or_candidates_in_real_db_are_never_inferred(self):
        con = sqlite3.connect(f"file:{REAL.resolve().as_posix()}?mode=ro", uri=True)
        rows = con.execute("SELECT id, pre_quest_single FROM quests WHERE pre_quest_group IN ('[]', '') "
                           "AND pre_quest_single LIKE '[%,%]' ORDER BY id LIMIT 200").fetchall()
        con.close()
        self.assertTrue(rows)
        lone = [(i, json.loads(s)) for i, s in rows if len(set(json.loads(s))) > 1]
        self.assertTrue(lone)
        for qid, cands in lone[:20]:
            srv = self.server([qid], name=f"or{qid}")
            implied = srv._player_progress()["implied"]
            self.assertFalse(set(cands) & {k for k, v in implied.items() if v == qid}, (qid, cands))

    def test_series_does_not_imply_both_or_alternatives(self):
        # 687 의 선행은 653 또는 688(하나만 끝내면 됨). 687 이 완료돼도 시리즈 단계에서 둘 다 지난 것으로 보지 않는다
        srv = self.server([687])
        d = self.call(srv, "local_quest_series", {"id": 687})
        both = {s["id"] for s in d["steps"] if s.get("implied_done")} & {653, 688}
        self.assertLess(len(both), 2)
        self.assertEqual(both, set())

    def test_series_still_implies_single_chain_ancestors(self):
        srv = self.server([149])
        d = self.call(srv, "local_quest_series", {"id": 165})
        steps = {s["id"]: s for s in d["steps"]}
        self.assertTrue(steps[165].get("implied_done"))
        self.assertTrue(steps[148].get("implied_done"))

    def test_f_implied_ids_list_is_capped_and_fits_the_size_limit(self):
        con = sqlite3.connect(f"file:{REAL.resolve().as_posix()}?mode=ro", uri=True)
        done = [r[0] for r in con.execute("SELECT id FROM quests WHERE pre_quest_single != '[]' ORDER BY id LIMIT 3000")]
        con.close()
        srv = self.server(done, name="size")
        r = srv.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                        "params": {"name": "local_zone_quests", "arguments": {"zone": "그늘숲", "level": 28, "limit": 30}}})["result"]
        txt = r["content"][0]["text"]
        self.assertFalse(r["isError"], txt)
        self.assertLessEqual(len(txt.encode("utf-8")), LM.MAX_TEXT_BYTES)
        z = json.loads(txt)
        self.assertLessEqual(len(z.get("already_done_implied_ids", [])), 10)
        for e in z.get("already_done_implied_ids", []):
            self.assertIn("display_name", e)
            self.assertIn("id", e["implied_by"])

    def test_f_every_implied_quest_has_a_done_or_logged_witness(self):
        con = sqlite3.connect(f"file:{REAL.resolve().as_posix()}?mode=ro", uri=True)
        done = [r[0] for r in con.execute("SELECT id FROM quests WHERE pre_quest_group != '[]' OR pre_quest_single != '[]' "
                                          "ORDER BY id LIMIT 400")]
        con.close()
        srv = self.server(done, name="many")
        pp = srv._player_progress()
        _, rep, _crumbs = srv._pre_map()
        self.assertTrue(pp["implied"])
        for anc, by in pp["implied"].items():
            self.assertIn(by, pp["done"])
            self.assertNotIn(anc, pp["done"])
            self.assertNotIn(anc, rep)


if __name__ == "__main__":
    unittest.main()
