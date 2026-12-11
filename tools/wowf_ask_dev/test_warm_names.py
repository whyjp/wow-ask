"""계약 52 한국어 이름 워머 구동 백엔드 시험 (게임·claude·네트워크 없음, 합성 DB 와 임시 폴더만 쓴다).
python -X utf8 -m unittest test_warm_names      (tools/wowf_ask_dev 폴더에서)
"""
import json
import re
import shutil
import sqlite3
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import wask_dev  # noqa: E402,F401  (개발 체크아웃의 tools/wowf_ask 를 모듈 경로에 둔다)
sys.path.insert(0, str(HERE.parent / "wowf_ask"))           # 서비스 시험 도구(test_service.Env)

import wask.collect as co  # noqa: E402
import wask.rpc_bridge as rpc_bridge  # noqa: E402
import wask_dev.extension as ext_mod  # noqa: E402
import wask_dev.npc_names as nn  # noqa: E402
import wask_dev.warm_names as wn  # noqa: E402
import test_service as ts_  # noqa: E402

SID = "AbCd1234"
CLOCK = 1796400000
TODAY = time.strftime("%Y-%m-%d", time.localtime(CLOCK))
NAMES_USED = ("검의 이름", "다른 검", "불덩이 주문", "새 퀘스트", "서리 화살", "비밀 이름 텍스트")


class FakeChannel:
    def __init__(self, busy=False):
        self.busy, self.sent = busy, []

    def question_active(self):
        return self.busy

    def reply(self, slot, record):
        self.sent.append((slot, record))
        return [slot, slot + 1, slot + 2]


def make_db(path: Path, big: int = 0) -> None:
    """items 1,5(실제 이름), 2,6(내부형), 3(영어 없음) 가 빈 칸, 4 는 이름 있음. id 범위 밖(0, 100000000)은 대상이 아니다."""
    con = sqlite3.connect(path)
    for t in ("items", "spells", "objects"):
        con.execute(f"CREATE TABLE {t}(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT)")
    con.execute("CREATE TABLE quests(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, "
                "starter_kind TEXT, starter_id INTEGER, ender_kind TEXT, ender_id INTEGER)")
    con.execute("CREATE TABLE npcs(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, ko_source TEXT)")
    con.execute("CREATE TABLE locations(kind TEXT, id INTEGER, role TEXT)")
    con.executemany("INSERT INTO items VALUES(?,?,?)", [(1, None, "Real Sword"), (2, None, "Unused Test Item"), (3, None, None),
                                                        (4, "이름있음", "Named"), (5, "", "Another Real"), (6, None, "Monster - Torch"),
                                                        (0, None, "Zero"), (100000000, None, "Too Big")])
    con.executemany("INSERT INTO items VALUES(?,?,?)", [(1000 + i, None, f"Plain Item {i}") for i in range(big)])
    con.executemany("INSERT INTO spells VALUES(?,?,?)", [(10, None, "Fireball"), (11, None, "Old Spell"), (12, "있음", "x")])
    con.executemany("INSERT INTO quests(id, name_ko, name_en) VALUES(?,?,?)", [(20, None, "A Quest"), (21, "있음", "x")])
    con.executemany("INSERT INTO objects VALUES(?,?,?)", [(30, None, "Campfire")])
    con.executemany("INSERT INTO npcs(id, name_ko) VALUES(?,?)", [(40, None), (60, None)])
    con.commit()
    con.close()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wowf_warm_"))
        self.db = self.tmp / "data" / "db" / "local.sqlite"
        self.db.parent.mkdir(parents=True)
        make_db(self.db)
        self.out = []
        self.ch = FakeChannel()
        self.now = 1000.0
        self.c = self.make()
        self.c.on_hello(SID)

    def make(self, db=None, **kw):
        return wn.WarmCollector(self.tmp, channel=self.ch, say=self.out.append, db_path=db or self.db, clock=lambda: CLOCK,
                                mono=lambda: self.now, **kw)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    # ---- 보조 ----
    def start(self, kinds=None, rate=None, c=None):
        return (c or self.c).submit("start", kinds, rate)

    def cp(self, n=1, c=None, sid=SID, **extra):
        return (c or self.c).on_cp(sid, {"cpid": f"{sid}-c{n}", "slot": str(n), "cv": "1", **extra})

    def names(self, rec, c=None, **kv):
        return (c or self.c).on_names(SID, {"nc": rec["cid"], **kv})

    def qs(self, rec, ev, c=None, **kv):
        return (c or self.c).on_qs(SID, {"cid": rec["cid"], "ev": ev, **{k: str(v) for k, v in kv.items()}})

    def done(self, rec, why="done", c=None, **kv):
        for k in ("ok", "none", "rej", "to", "fr"):
            kv.setdefault(k, 0)
        return self.qs(rec, "done", c=c, why=why, **kv)

    def answer_none(self, rec, c=None):
        """묶음의 모든 id 를 코드 2(서버가 데이터를 주지 않음)로 답하고 done."""
        ids, fr = rec["ids"], 0
        for k in range(0, len(ids), wn.IDS_PER_FIELD):
            self.names(rec, c=c, o2=",".join(map(str, ids[k:k + wn.IDS_PER_FIELD])))
            fr += 1
        self.done(rec, c=c, none=len(ids), fr=fr)

    def sidecar(self):
        return json.loads(self.c.sidecar.read_text(encoding="utf-8")) if self.c.sidecar.is_file() else None

    def state_file(self):
        return json.loads(self.c.state_path.read_text(encoding="utf-8"))

    def status_file(self):
        return json.loads(self.c.status_path.read_text(encoding="utf-8"))

    def tick_at(self, n):
        """요청 감시(2초)·저장(5초)·상태(1초) 간격을 넘기는 시각으로 tick."""
        self.now = 100.0 * n
        self.c.tick(self.now)

    def put_request(self, obj):
        self.c.request_path.parent.mkdir(parents=True, exist_ok=True)
        self.c.request_path.write_text(obj if isinstance(obj, str) else json.dumps(obj), encoding="utf-8")


class OrderingTest(Base):
    def test_rank_values(self):
        self.assertEqual([wn.rank(n) for n in ("Campfire", "Unused Black Pants", "OLDRecruit's Belt", "Blackwing Mace1H[PH]", "Monster - Torch",
                                               "Doodad_Fire01", "<NYI> <TXT> Quest", "", None, "Shiny Green Apple", "  ")],
                         [0, 1, 1, 1, 1, 1, 1, 2, 2, 0, 2])

    def test_collect_ids_order_range_and_gen_script_shares_it(self):
        con = sqlite3.connect(self.db)
        try:
            got = wn.collect_ids(con)
        finally:
            con.close()
        self.assertEqual(got, {"items": [1, 5, 2, 6, 3], "spells": [10, 11], "quests": [20]})   # 0, 100000000 은 범위 밖, 4 는 이름 있음
        self.assertEqual(wn.read_targets(self.db), got)
        self.assertEqual(wn.read_targets(self.db, ("objects",)), {"objects": [30]})
        self.assertIsNone(wn.read_targets(self.tmp / "none.sqlite"))      # DB 없음은 대상 0 과 구분
        con = sqlite3.connect(self.db)
        try:
            with self.assertRaises(ValueError):
                wn.collect_ids(con, ("items; drop table items",))
        finally:
            con.close()
        sys.path.insert(0, str(HERE.parent))
        import gen_warm_ids as G
        self.assertIs(G.rank, wn.rank)                                    # 규칙 사본이 하나다
        with G.GNI.open_db(self.db) as c:
            self.assertEqual(G.collect(c)["items"], got["items"])


class FlowTest(Base):
    def test_no_request_no_answer(self):
        self.assertIsNone(self.cp())
        self.assertEqual(self.ch.sent, [])
        self.assertIsNone(self.cp(nn="1"))                                 # nn 은 NPC 수집기 몫, 워머는 요청이 없으면 답하지 않는다
        self.assertFalse(self.c.state_path.exists() and self.c.active)

    def test_record_fields(self):
        self.assertEqual(self.start(), {"ok": True, "total": 8})
        rec = self.cp()
        self.assertEqual((rec["status"], rec["kind"], rec["wk"], rec["ids"], rec["more"], rec["left"], rec["qid"]),
                         ("collect", "warm_names", "items", [1, 5, 2, 6, 3], 1, 3, f"{SID}-c1"))
        self.assertTrue(re.fullmatch(r"[0-9a-f]{8}", rec["cid"]))
        self.assertEqual(rec["t"], CLOCK)
        self.assertNotIn("rate", rec)
        self.assertNotIn("maps", rec)
        self.assertEqual(self.ch.sent[-1], (1, rec))
        self.assertEqual(self.c.status_view()["state"], "running")

    def test_rate_is_passed_when_requested(self):
        self.start(["items"], rate=3)
        self.assertEqual(self.cp()["rate"], 3)

    def test_one_kind_per_batch_items_spells_quests_then_silent(self):
        self.start()
        r1 = self.cp(1)
        self.answer_none(r1)
        r2 = self.cp(2)
        self.assertEqual((r2["wk"], r2["ids"], r2["more"], r2["left"]), ("spells", [10, 11], 1, 1))
        self.answer_none(r2)
        r3 = self.cp(3)
        self.assertEqual((r3["wk"], r3["ids"], r3["more"], r3["left"]), ("quests", [20], 0, 0))
        self.assertEqual(self.c.status_view()["state"], "running")
        self.answer_none(r3)
        self.assertEqual(self.c.status_view()["state"], "done")
        self.assertIsNone(self.cp(4))                                       # 끝난 뒤 CP 에는 응답하지 않는다
        self.assertEqual(len(self.ch.sent), 3)

    def test_kinds_subset_and_order(self):
        self.start(["quests", "items"])                                    # 순서는 요청이 아니라 items → spells → quests
        self.assertEqual(self.cp(1)["wk"], "items")
        self.assertEqual(self.c.queues["spells"], [])                       # 요청하지 않은 종류는 대기열이 비어 있다
        c2 = self.make()
        c2.on_hello(SID)
        c2.submit("start", ["spells"])
        self.assertEqual(self.cp(1, c=c2)["ids"], [10, 11])
        self.assertEqual((c2.queues["items"], c2.queues["quests"]), ([], []))

    def test_batch_split_500_more_and_left(self):
        make_db(self.tmp / "big.sqlite", big=1200)
        c = self.make(db=self.tmp / "big.sqlite")
        c.on_hello(SID)
        c.submit("start", ["items"])
        r1 = self.cp(1, c=c)
        self.assertEqual((len(r1["ids"]), r1["more"], r1["left"]), (500, 1, 705))   # 대상 1205개(빈 칸 5 + 1200)
        self.assertLess(len(json.dumps(r1)), 24 * 1024)
        self.answer_none(r1, c=c)
        r2 = self.cp(2, c=c)
        self.assertEqual((len(r2["ids"]), r2["more"], r2["left"]), (500, 1, 205))
        self.answer_none(r2, c=c)
        r3 = self.cp(3, c=c)
        self.assertEqual((len(r3["ids"]), r3["more"], r3["left"]), (205, 0, 0))
        self.assertEqual(sorted(r1["ids"] + r2["ids"] + r3["ids"]), sorted(set(r1["ids"] + r2["ids"] + r3["ids"])))   # 겹치지 않는다
        self.assertEqual(c.status_view()["items"]["sent"], 1205)

    def test_question_active_gets_no_reply_not_even_idle(self):
        self.start()
        self.ch.busy = True
        self.assertIsNone(self.cp())
        self.assertEqual(self.ch.sent, [])
        self.assertEqual(self.c.status_view()["items"]["left"], 5)         # 대기열은 그대로
        self.ch.busy = False
        self.assertEqual(self.cp(2)["wk"], "items")

    def test_other_session_and_bad_cp_ignored(self):
        self.start()
        self.assertIsNone(self.cp(sid="Other999"))
        self.assertIsNone(self.c.on_cp(SID, {"cpid": "bad cpid!", "slot": "1"}))
        self.assertIsNone(self.c.on_cp(SID, {"cpid": f"{SID}-c1", "slot": "0"}))
        self.assertIsNone(self.c.on_cp(SID, {"cpid": f"{SID}-c1", "slot": "999"}))
        self.assertEqual(self.ch.sent, [])

    def test_slot_write_failure_keeps_queue(self):
        self.start()
        with mock.patch.object(self.ch, "reply", return_value=[]):
            self.assertIsNone(self.cp())
        self.assertIsNone(self.c.inflight)
        self.assertEqual(self.c.queues["items"], [1, 5, 2, 6, 3])

    def test_db_unreadable_is_error_not_done(self):
        c = self.make(db=self.tmp / "nope" / "local.sqlite")
        self.assertEqual(c.submit("start"), {"ok": False, "err": "error"})
        v = c.status_view()
        self.assertEqual(v["state"], "error")
        self.assertIn("DB", v["last_error"])
        self.assertIsNone(self.cp(c=c))
        bad = self.tmp / "bad.sqlite"
        bad.write_bytes(b"not a database" * 100)
        self.assertEqual(self.make(db=bad).submit("start")["ok"], False)

    def test_nothing_to_do_is_done(self):
        e = sqlite3.connect(self.tmp / "empty.sqlite")
        for t in ("items", "spells", "quests"):
            e.execute(f"CREATE TABLE {t}(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT)")
        e.commit()
        e.close()
        c = self.make(db=self.tmp / "empty.sqlite")
        self.assertEqual(c.submit("start"), {"ok": True, "total": 0})
        self.assertEqual(c.status_view()["state"], "done")
        self.assertIsNone(self.cp(c=c))


class NamesTest(Base):
    def batch(self):
        self.start(["items"])
        return self.cp()                                                    # items [1, 5, 2, 6, 3]

    def test_names_codes_and_wrong_letters(self):
        rec = self.batch()
        self.qs(rec, "start", ids=5, api="req,ev,rd")
        coll = self.names(rec, i1="검의 이름", i5="다른 검", i2="알 수 없음", i6="Plain English",
                          s3="주문 글자", q3="퀘스트 글자", s10="불덩이 주문", q20="새 퀘스트", i999="목록 밖 이름", o2="3")
        self.assertTrue(coll)
        self.assertEqual(self.c.st["dropped"], 5)                           # s3·q3(묶음 id 인데 글자가 items 가 아님), s10·q20·i999(묶음에 없음)
        self.done(rec, ok=4, none=1, fr=1)
        side = self.sidecar()
        self.assertEqual(side["_meta"], {"source": "addon-api"})
        self.assertEqual(side["items"], {"1": {"name": "검의 이름", "seen": TODAY}, "5": {"name": "다른 검", "seen": TODAY}})
        self.assertNotIn("spells", side)
        self.assertNotIn("quests", side)
        v = self.c.status_view()
        self.assertEqual({k: v["items"][k] for k in ("sent", "named", "none", "rejected", "timeout")}, {"sent": 5, "named": 2, "none": 1, "rejected": 2, "timeout": 0})
        self.assertEqual(self.c.data["items"]["done"], {1: 1, 5: 1, 3: 2, 2: 4, 6: 4})
        self.assertEqual(v["api"], "req,ev,rd")
        self.assertIsNone(v["last_error"])

    def test_result_code_lists(self):
        rec = self.batch()
        self.names(rec, o2="1,junk,,99999999999,5,5", o3="2", o4="6,3,1")   # 5 중복, 1 은 이미 코드 2, 이상한 토큰은 버림
        self.done(rec, none=2, rej=2, to=1, fr=1)
        self.assertEqual(self.c.data["items"]["done"], {1: 2, 5: 2, 6: 4, 3: 4})
        self.assertEqual(self.c.data["items"]["attempts"], {2: 1})
        self.assertEqual(self.c.queues["items"], [2])                       # 코드 3 은 다시 줄 수 있다
        self.assertGreaterEqual(self.c.st["dropped"], 3)

    def test_ids_per_field_and_names_per_frame_caps(self):
        make_db(self.tmp / "big.sqlite", big=60)
        c = self.make(db=self.tmp / "big.sqlite")
        c.on_hello(SID)
        c.submit("start", ["items"])
        rec = self.cp(c=c)
        ids = rec["ids"]
        self.names(rec, c=c, o2=",".join(map(str, ids[:45])))
        self.assertEqual(len(c.inflight["res"]), 40)                        # 한 필드 40개까지
        nm = {f"i{i}": f"이름 {i}" for i in ids[40:49]}                      # 9개
        self.names(rec, c=c, **nm)
        self.assertEqual(c.inflight["n_names"], 8)                          # 프레임당 8개까지
        self.assertEqual(c.cnt["items"]["named"], 8)

    def test_name_rules_applied_on_service_side(self):
        rec = self.batch()
        self.names(rec, i1="가" * 81)                                       # 아이템 80자 초과
        self.names(rec, i5="가" * 80)                                       # 80자는 통과
        self.names(rec, i2="<b>굵게</b>")                                   # 태그 모양
        self.names(rec, i6="한글\x01제어")                                  # 제어 문자
        self.names(rec, i3="Only English")                                  # 한글 없음
        self.done(rec, ok=5, fr=5)
        self.assertEqual(list(self.sidecar()["items"]), ["5"])
        self.assertEqual({k: v for k, v in self.c.data["items"]["done"].items()}, {1: 4, 2: 4, 3: 4, 5: 1, 6: 4})
        samples = self.status_file()["rejected_samples"]
        self.assertEqual(sorted(s.split(":")[1] for s in samples), ["bad", "long", "markup", "no_hangul"])   # 거부 이유가 붙는다
        self.assertTrue(all(re.match(r"^[0-9]+:[a-z_]+:", s) and not re.search(r"[\x00-\x1f]", s) for s in samples))

    def test_quest_limit_is_100_and_spell_internal_name_rejected(self):
        self.start(["spells", "quests"])
        rec = self.cp(1)
        self.assertEqual(rec["wk"], "spells")
        self.names(rec, s10="1.60.0 - 아이템 - 시험", s11="서리 화살")
        self.done(rec, ok=2, fr=1)
        self.assertEqual(list(self.sidecar()["spells"]), ["11"])
        rec = self.cp(2)
        self.names(rec, q20="가" * 100)
        self.done(rec, ok=1, fr=1)
        self.assertEqual(len(self.sidecar()["quests"]["20"]["name"]), 100)

    def test_collection_names_do_not_reach_learning_and_are_consumed_only_by_own_cid(self):
        rec = self.batch()
        self.assertFalse(self.c.on_names(SID, {"i1": "학습 프레임"}))             # nc 없음: 학습 경로 차례
        self.assertFalse(self.c.on_names(SID, {"nc": "deadbeef", "i1": "남의 묶음"}))   # 모르는 cid
        self.assertFalse(self.c.on_names(SID, {"nc": "", "i1": "빈 nc"}))
        self.assertEqual(self.c.inflight["res"], {})
        self.assertTrue(self.names(rec, i1="검의 이름"))
        self.done(rec, ok=1, fr=1)
        self.assertTrue(self.names(rec, i5="늦게 온 프레임"))                    # 끝난 묶음의 늦은 프레임: 먹고 버린다
        self.assertEqual(list(self.sidecar()["items"]), ["1"])

    def test_non_string_values_and_keys_ignored(self):
        rec = self.batch()
        self.names(rec, **{"i1": 7, "i12345678901": "긴 키", "i-5": "음수", "ix": "글자", "g40": "엔피씨", "o2": 5})
        self.assertEqual(self.c.inflight["res"], {})
        self.assertEqual(self.c.inflight["frames"], 1)                      # 프레임으로는 센다


class QsTest(Base):
    def batch(self):
        self.start(["items"])
        return self.cp()

    def test_start_validation(self):
        rec = self.batch()
        self.qs(rec, "start", ids=5, api="rd,bogus,req")
        self.assertEqual(self.c.status_view()["api"], "rd,req")             # 모르는 기능 이름은 버린다
        self.assertIsNone(self.c.status_view()["last_error"])
        self.qs(rec, "start", ids=4, api="req")
        self.assertIn("4", self.c.status_view()["last_error"])
        self.assertTrue(self.qs(rec, "pause", why="combat"))                  # pause·resume 은 알아보고 넘어간다
        self.assertTrue(self.qs(rec, "resume"))

    def test_unknown_cid_is_not_ours(self):
        rec = self.batch()
        self.assertFalse(self.c.on_qs(SID, {"cid": "deadbeef", "ev": "done", "why": "done"}))
        self.assertFalse(self.c.on_qs(SID, {"ev": "done"}))
        self.assertIsNotNone(self.c.inflight)

    def test_count_mismatch_requeues_missing_ids_without_attempt(self):
        rec = self.batch()
        self.names(rec, i1="검의 이름", i5="다른 검")
        self.done(rec, ok=5, fr=1)                                          # 5개를 보냈다는데 2개만 받음
        self.assertEqual(self.c.queues["items"], [2, 6, 3])
        self.assertEqual(self.c.data["items"]["attempts"], {})
        self.assertIn("모자람", self.c.status_view()["last_error"])
        self.assertEqual(self.c.status_view()["state"], "queued")

    def test_missing_frames_requeue(self):
        rec = self.batch()
        self.names(rec, i1="검의 이름")
        self.done(rec, ok=1, fr=3)                                          # 3개 보냈는데 1개만 옴
        self.assertEqual(self.c.st["frames_missing"], 2)
        self.assertEqual(self.c.queues["items"], [5, 2, 6, 3])

    def test_complete_done_with_unanswered_ids_counts_like_code3(self):
        rec = self.batch()
        self.names(rec, i1="검의 이름", i5="다른 검")
        self.done(rec, ok=2, fr=1)                                          # 숫자는 맞는데 3개가 결과가 없다: 응답 없음으로 센다
        self.assertEqual(self.c.queues["items"], [2, 6, 3])
        self.assertEqual(self.c.data["items"]["attempts"], {2: 1, 6: 1, 3: 1})

    def test_code3_retries_three_times_then_give_up(self):
        make_db(self.tmp / "one.sqlite")
        con = sqlite3.connect(self.tmp / "one.sqlite")
        con.execute("DELETE FROM items WHERE id <> 1")
        con.commit()
        con.close()
        c = self.make(db=self.tmp / "one.sqlite")
        c.on_hello(SID)
        c.submit("start", ["items"])
        for n in (1, 2, 3):
            rec = self.cp(n, c=c)
            self.assertEqual(rec["ids"], [1], n)
            self.names(rec, c=c, o3="1")
            self.done(rec, c=c, to=1, fr=1)
            self.assertEqual(c.data["items"]["attempts"].get(1), n if n < 3 else None)
        self.assertEqual(c.data["items"]["give_up"], {1})
        self.assertIsNone(self.cp(4, c=c))                                  # 다시 주지 않는다
        v = c.status_view()
        self.assertEqual((v["state"], v["items"]["timeout"], v["items"]["give_up"], v["items"]["left"]), ("done", 3, 1, 0))
        self.assertEqual(self.state_file()["items"]["give_up"], [1])
        c.submit("start", ["items"])                                        # 포기한 id 는 새 요청에도 들어가지 않는다
        self.assertEqual(c.queues["items"], [])
        c.submit("reset")                                                   # reset 이 지운다
        self.assertEqual(c.queues["items"], [1])

    def test_named_after_timeout_clears_attempts(self):
        rec = self.batch()
        self.names(rec, o3="1", o2="5,2,6,3")
        self.done(rec, none=4, to=1, fr=1)
        self.assertEqual(self.c.data["items"]["attempts"], {1: 1})
        self.assertEqual(self.c.queues["items"], [1])
        rec = self.cp(2)
        self.names(rec, i1="검의 이름")
        self.done(rec, ok=1, fr=1)
        self.assertNotIn(1, self.c.data["items"]["attempts"])
        self.assertEqual(self.c.data["items"]["done"][1], 1)

    def test_why_kind_excludes_the_session(self):
        rec = self.batch()
        self.done(rec, why="kind")
        v = self.c.status_view()
        self.assertEqual((v["session_supported"], v["state"]), (False, "error"))
        self.assertIn("kind", v["last_error"])
        self.assertEqual(self.c.queues["items"], [1, 5, 2, 6, 3])           # id 는 대기열 앞으로
        self.assertIsNone(self.cp(2))                                       # 그 세션에는 더 보내지 않는다(다음 응답자가 답한다)
        self.assertIsNone(self.cp(3))
        self.assertEqual(len(self.ch.sent), 1)
        self.c.on_hello("NewSid01")                                         # 새 세션은 다시 시도한다
        self.assertTrue(self.c.status_view()["session_supported"])
        self.assertEqual(self.cp(1, sid="NewSid01")["ids"], [1, 5, 2, 6, 3])

    def test_why_off_holds_then_resumes(self):
        for why in ("off", "locale", "bad", "busy", "error", "nosend"):
            c = self.make()
            c.on_hello(SID)
            c.submit("start", ["items"])
            rec = self.cp(1, c=c)
            self.done(rec, why=why, c=c)
            self.assertEqual(c.status_view()["state"], "error", why)
            self.assertEqual(c.queues["items"], [1, 5, 2, 6, 3], why)
            self.assertEqual(c.data["items"]["attempts"], {}, why)
            self.assertIsNone(self.cp(2, c=c), why)                         # 같은 묶음을 계속 보내지 않는다
            self.now += wn.HOLD_SEC + 1
            self.assertEqual(self.cp(3, c=c)["ids"], [1, 5, 2, 6, 3], why)
        self.c.submit("start", ["items"])
        rec = self.cp(1)
        self.done(rec, why="off")
        self.assertIsNone(self.cp(2))
        self.c.on_hello(SID)                                                # 새 게임 세션이면 바로 다시
        self.assertIsNotNone(self.cp(3))

    def test_why_api_skips_only_that_kind_until_next_session(self):
        self.start()
        r1 = self.cp(1)
        self.done(r1, why="api")                                            # 이 클라이언트에 아이템 요청·읽기 API 가 없다
        v = self.c.status_view()
        self.assertEqual((v["state"], v["api_missing"], v["items"]["left"]), ("error", ["items"], 5))
        self.assertIn("API", v["last_error"])
        r2 = self.cp(2)                                                     # 쉬지 않고 다음 종류로 간다
        self.assertEqual((r2["wk"], r2["ids"]), ("spells", [10, 11]))
        self.answer_none(r2)
        r3 = self.cp(3)
        self.assertEqual(r3["wk"], "quests")
        self.done(r3, why="api")
        self.assertEqual(self.c.status_view()["api_missing"], ["items", "quests"])
        self.assertIsNone(self.cp(4))                                       # 남은 종류가 모두 API 없음: 보내지 않는다(끝난 것도 아니다)
        self.assertEqual(self.c.status_view()["state"], "error")
        self.assertTrue(self.c.active)
        self.assertEqual(self.c.queues["items"], [1, 5, 2, 6, 3])           # id 는 그대로 대기열에 있다
        self.assertEqual(self.c.data["items"]["attempts"], {})
        self.c.on_hello("NewSid01")                                         # 새 게임 세션은 다시 시도한다
        self.assertEqual(self.c.status_view()["api_missing"], [])
        self.assertEqual(self.cp(1, sid="NewSid01")["wk"], "items")

    def test_limit_requeues_and_continues_at_once(self):
        rec = self.batch()
        self.names(rec, i1="검의 이름", i5="다른 검")
        self.done(rec, why="limit", ok=2, fr=1)
        self.assertEqual(self.c.queues["items"], [2, 6, 3])
        self.assertEqual(self.c.data["items"]["attempts"], {})
        self.assertEqual(self.cp(2)["ids"], [2, 6, 3])
        self.assertEqual(self.c.status_view()["state"], "running")

    def test_unknown_why_is_error(self):
        rec = self.batch()
        self.done(rec, why="martian")
        self.assertEqual(self.c.status_view()["state"], "error")


class RecoveryTest(Base):
    def test_reload_requeues_unanswered_ids_to_front(self):
        self.start(["items"])
        rec = self.cp()
        self.names(rec, i1="검의 이름", o4="5")
        self.c.on_hello("NewSid01")                                         # /reload
        self.assertIsNone(self.c.inflight)
        self.assertEqual(self.c.queues["items"], [2, 6, 3])                  # 이름이 온 1, 코드 4 인 5 는 빠짐
        self.assertEqual(self.c.data["items"]["attempts"], {})               # 끊김은 시도 횟수에 세지 않는다
        self.assertEqual(self.sidecar()["items"]["1"]["name"], "검의 이름")      # 받은 이름은 쓴다
        rec2 = self.cp(1, sid="NewSid01")
        self.assertEqual(rec2["ids"], [2, 6, 3])
        self.assertIn("리로드", " ".join(self.out))

    def test_lost_done_is_recovered_on_next_cp(self):
        self.start(["items"])
        rec = self.cp()
        self.names(rec, i1="검의 이름")
        rec2 = self.cp(2)                                                   # done 을 잃은 채 다음 CP
        self.assertEqual(rec2["ids"], [5, 2, 6, 3])
        self.assertNotEqual(rec2["cid"], rec["cid"])
        self.assertEqual(self.c.data["items"]["attempts"], {})
        self.assertTrue(self.names(rec, i5="이전 묶음의 늦은 프레임"))            # 이전 cid 의 프레임은 먹고 버린다
        self.assertNotIn(5, self.c.inflight["res"])

    def test_service_restart_resumes_the_request(self):
        self.start()
        rec = self.cp()
        self.names(rec, i1="검의 이름", i5="다른 검", o2="2,6,3")
        self.done(rec, ok=2, none=3, fr=1)
        self.c.close()
        self.assertEqual(self.state_file()["request"], {"active": True, "kinds": ["items", "spells", "quests"], "rate": None})
        c2 = self.make()                                                    # 서비스를 다시 켬
        self.assertTrue(c2.active)
        self.assertEqual(c2.status_view()["state"], "queued")
        c2.on_hello(SID)
        r2 = self.cp(1, c=c2)
        self.assertEqual((r2["wk"], r2["ids"]), ("spells", [10, 11]))        # 끝난 items 는 다시 주지 않는다
        c2.submit("stop")
        c3 = self.make()
        self.assertFalse(c3.active)
        self.assertIsNone(self.cp(1, c=c3))

    def test_restart_with_lost_inflight_batch_gives_unanswered_ids_again(self):
        self.start(["items"])
        rec = self.cp()
        self.names(rec, i1="검의 이름")
        self.c.close()                                                      # 묶음 도중 서비스 종료
        c2 = self.make()
        c2.on_hello(SID)
        self.assertEqual(self.cp(1, c=c2)["ids"], [5, 2, 6, 3])

    def test_stop_waits_for_inflight_then_stays_quiet(self):
        self.start()
        rec = self.cp()
        self.c.submit("stop")
        self.assertEqual(self.c.status_view()["state"], "running")          # 진행 중 묶음은 끝나길 기다린다
        self.assertEqual(self.c.queues, {"items": [], "spells": [], "quests": []})
        self.names(rec, i1="검의 이름")
        self.done(rec, ok=1, fr=1)
        self.assertEqual(self.c.status_view()["state"], "idle")
        self.assertEqual(self.c.queues["items"], [])                        # 되돌리지 않는다
        self.assertIsNone(self.cp(2))
        self.assertFalse(self.state_file()["request"]["active"])
        self.assertEqual(self.sidecar()["items"]["1"]["name"], "검의 이름")


class FilesTest(Base):
    def test_state_sidecar_status_and_no_names_in_logs(self):
        self.start(["items"])
        rec = self.cp()
        self.qs(rec, "start", ids=5, api="req,ev,rd")
        self.names(rec, i1=NAMES_USED[0], i5=NAMES_USED[1], i2="알 수 없음", o2="3", o4="6")
        self.qs(rec, "done", why="done", ok="3", none="1", rej="1", to="0", fr="1", rs="2:placeholder:알 수 없음~9:long:" + "가" * 40)
        self.assertEqual(self.sidecar()["items"]["1"], {"name": NAMES_USED[0], "seen": TODAY})
        st = self.state_file()
        self.assertEqual(st["items"], {"done": {"1": 1, "2": 4, "3": 2, "5": 1, "6": 4}, "attempts": {}, "give_up": []})
        self.assertEqual(st["spells"], {"done": {}, "attempts": {}, "give_up": []})
        sf = self.status_file()
        self.assertEqual(sf["state"], "queued" if sf["items"]["left"] else "done")
        for key in ("state", "updated_at", "items", "spells", "quests", "batches", "last_batch", "api", "rejected_samples", "session_supported", "last_error"):
            self.assertIn(key, sf)
        self.assertEqual(sf["last_batch"], {"at": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(CLOCK)), "kind": "items", "ids": 5})
        self.assertEqual(sf["batches"], 1)
        self.assertEqual({k: sf["items"][k] for k in ("total", "sent", "named", "none", "rejected", "timeout", "left")},
                         {"total": 5, "sent": 5, "named": 2, "none": 1, "rejected": 2, "timeout": 0, "left": 0})
        self.assertEqual(len(sf["rejected_samples"]), 3)                     # 서비스 거부 1(알 수 없음) + done 의 rs 2
        text = json.dumps(sf, ensure_ascii=False) + json.dumps(st, ensure_ascii=False)
        for n in NAMES_USED[:2]:
            self.assertNotIn(n, text)                                        # 받은 이름은 상태·상태 파일에 없다
        self.assertFalse(any(n in m for n in NAMES_USED for m in self.out), self.out)    # 로그에는 건수만
        self.assertFalse(any("알 수 없음" in m or "가가가가" in m for m in self.out), self.out)   # 거부된 원문 표본도 로그에 없다
        view = self.c.status_view()
        self.assertNotIn("rejected_samples", view)                           # API 에는 표본이 없다

    def test_sidecar_merge_keeps_other_entries_and_updates_same_id(self):
        self.sidecar_dir = self.c.sidecar.parent
        self.sidecar_dir.mkdir(parents=True, exist_ok=True)
        self.c.sidecar.write_text(json.dumps({"_meta": {"source": "addon-api", "note": "x"}, "items": {"1": {"name": "옛 이름", "seen": "2026-01-01"},
                                                                                                         "7": {"name": "보존", "seen": "2026-01-02"}},
                                              "objects": {"3": {"name": "그대로", "seen": "2026-01-03"}}}), encoding="utf-8")
        self.start(["items"])
        rec = self.cp()
        self.names(rec, i1="새 이름")
        self.done(rec, ok=1, fr=1)
        side = self.sidecar()
        self.assertEqual(side["items"]["1"], {"name": "새 이름", "seen": TODAY})
        self.assertEqual(side["items"]["7"]["name"], "보존")
        self.assertEqual(side["objects"]["3"]["name"], "그대로")
        self.assertEqual(side["_meta"], {"source": "addon-api", "note": "x"})

    def test_broken_sidecar_is_not_overwritten_and_names_not_done(self):
        self.c.sidecar.parent.mkdir(parents=True, exist_ok=True)
        self.c.sidecar.write_text("{broken", encoding="utf-8")
        self.start(["items"])
        rec = self.cp()
        self.names(rec, i1="검의 이름")
        self.done(rec, ok=1, fr=1)
        self.assertEqual(self.c.sidecar.read_text(encoding="utf-8"), "{broken")
        self.assertEqual(self.c.pending["items"], {1: "검의 이름"})
        self.assertNotIn(1, self.c.data["items"]["done"])                    # 사이드카에 쓰기 전에는 완료로 세지 않는다
        self.assertIn("사이드카", self.c.status_view()["last_error"])
        self.c.sidecar.write_text("{}", encoding="utf-8")                    # 고치면 다음 저장에서 들어간다
        self.c.tick(10_000.0)
        self.assertEqual(self.sidecar()["items"]["1"]["name"], "검의 이름")
        self.assertEqual(self.c.data["items"]["done"][1], 1)

    def test_tick_saves_every_5_seconds_and_status_every_second(self):
        self.start(["items"])
        rec = self.cp()
        self.names(rec, i1="검의 이름")
        self.now = 1000.0
        self.c.tick(1000.0)
        self.assertEqual(self.sidecar()["items"]["1"]["name"], "검의 이름")
        self.assertTrue(self.c.status_path.is_file())
        self.names(rec, i5="다른 검")
        self.c.tick(1002.0)                                                  # 5초 전: 아직 쓰지 않는다
        self.assertNotIn("5", self.sidecar()["items"])
        self.c.tick(1006.0)
        self.assertIn("5", self.sidecar()["items"])

    def test_request_file_lifecycle(self):
        self.put_request({"action": "start", "kinds": ["items"], "rate": 3})
        self.tick_at(1)
        self.assertFalse(self.c.request_path.exists())
        self.assertTrue(self.c.request_path.with_name("warm_request.done.json").is_file())
        rec = self.cp()
        self.assertEqual((rec["wk"], rec["rate"], rec["more"]), ("items", 3, 0))
        self.names(rec, i1="검의 이름")
        self.done(rec, ok=1, fr=1)
        self.put_request({"action": "stop"})
        self.tick_at(2)
        self.assertEqual(self.c.queues["items"], [])
        self.assertIsNone(self.cp(2))
        self.put_request('{"action": "fly"}')                               # 형식 오류
        self.tick_at(3)
        self.assertTrue(self.c.request_path.with_name("warm_request.bad.json").is_file())
        self.assertFalse(self.c.request_path.exists())
        self.assertIn("warm_request.json", self.c.status_view()["last_error"])
        self.put_request("not json")
        self.tick_at(4)
        self.assertTrue(self.c.request_path.with_name("warm_request.bad.json").is_file())
        self.put_request({"action": "start", "kinds": ["items"]})            # 완료한 id(1)는 다시 주지 않는다
        self.tick_at(5)
        self.assertEqual(self.cp(3)["ids"], [5, 2, 6, 3])
        self.assertNotIn("rate", self.ch.sent[-1][1])
        self.put_request({"action": "reset"})                                # 상태를 지우고 세 종류 모두 다시
        self.tick_at(6)
        self.assertEqual(self.c.data["items"]["done"], {})
        self.assertEqual({k: len(v) for k, v in self.c.queues.items()}, {"items": 1, "spells": 2, "quests": 1})   # 진행 중 묶음(5,2,6,3)의 id 는 뺀다
        self.assertEqual(self.sidecar()["items"]["1"]["name"], "검의 이름")      # 사이드카는 지우지 않는다

    def test_request_file_checked_every_2_seconds_only(self):
        self.put_request({"action": "start"})
        self.c.tick(5000.0)
        self.assertTrue(self.c.active)
        self.c.submit("stop")
        self.put_request({"action": "start"})
        self.c.tick(5001.0)                                                  # 1초 뒤: 아직 읽지 않는다
        self.assertTrue(self.c.request_path.exists())
        self.c.tick(5003.0)
        self.assertFalse(self.c.request_path.exists())

    def test_parse_request(self):
        self.assertEqual(wn.parse_request({"action": "start"}), {"action": "start", "kinds": None, "rate": None})
        self.assertEqual(wn.parse_request({"action": "start", "kinds": ["quests", "items"], "rate": 4}),
                         {"action": "start", "kinds": ["items", "quests"], "rate": 4})
        for bad in (None, [], {}, {"action": "go"}, {"action": "start", "kinds": []}, {"action": "start", "kinds": ["objects"]},
                    {"action": "start", "kinds": "items"}, {"action": "start", "rate": 0}, {"action": "start", "rate": 5},
                    {"action": "start", "rate": True}, {"action": "start", "rate": "2"}):
            with self.assertRaises(ValueError, msg=bad):
                wn.parse_request(bad)


class DevSwitchTest(Base):
    """개발 실행기가 스위치다(환경 변수는 없다). 수집기는 enabled=False 로 만들면 아무것도 하지 않는다."""

    def test_no_env_switch_in_the_dev_package(self):
        self.assertFalse(hasattr(wn, "dev_mode"))
        self.assertFalse(hasattr(wn, "DEV_ENV"))
        self.assertFalse(hasattr(nn, "dev_mode"))
        self.assertTrue(self.c.enabled)                                     # 기본은 켜짐

    def test_gate_off_does_nothing_and_writes_no_files(self):
        self.put_request({"action": "start"})
        c = self.make(enabled=False)
        self.assertFalse(c.enabled)
        c.cids = ["abcd1234"]                                               # 일부러 알고 있는 cid 가 있어도
        c.on_hello(SID)
        self.assertEqual(c.submit("start"), {"ok": False, "err": "disabled"})
        self.assertIsNone(self.cp(c=c))
        self.assertFalse(c.on_names(SID, {"nc": "abcd1234", "i1": "이름"}))
        self.assertFalse(c.on_qs(SID, {"cid": "abcd1234", "ev": "done", "why": "done"}))
        c.tick(1e9)
        c.close()
        self.assertTrue(c.request_path.exists())                            # 요청 파일은 읽지도 옮기지도 않는다
        self.assertEqual(sorted(p.name for p in c.request_path.parent.iterdir()), ["warm_request.json"])
        self.assertFalse(c.sidecar.exists())
        self.assertFalse(c.state_path.exists())
        self.assertFalse(c.status_path.exists())
        self.assertEqual(self.ch.sent, [])
        self.assertFalse(c.status_view()["enabled"])

    def test_attach_without_channel_and_with_channel(self):
        class Names:
            def snapshot(self):
                return {}

        class Svc:
            names = Names()

            def __init__(self):
                self.added = []

            def _say(self, m):
                pass

            def add_extension(self, ext):
                self.added.append(ext)
        svc = Svc()
        self.assertIsNone(ext_mod.attach(svc, self.tmp, None, self.db))     # 수집 채널이 없으면 아무것도 붙이지 않는다
        self.assertEqual(svc.added, [])
        ext = ext_mod.attach(svc, self.tmp, self.ch, self.db)
        self.assertEqual(svc.added, [ext])
        self.assertTrue(ext.warm.enabled and ext.npcn.enabled)

    def test_cli_writes_without_any_environment_switch(self):
        """요청 두기 명령은 환경 변수 없이 요청 파일을 쓴다(서비스가 개발 실행기로 떠 있을 때만 읽는다). 읽기 전용 상태 보기도 같다."""
        d = self.c.request_path.parent
        with mock.patch.dict("os.environ", clear=False), mock.patch("sys.stdout"):
            self.assertEqual(wn.main(["--repo", str(self.tmp), "--status"]), 0)
            self.assertEqual(wn.main(["--repo", str(self.tmp), "--request", "items"]), 0)
        self.assertEqual(json.loads((d / "warm_request.json").read_text(encoding="utf-8")), {"action": "start", "kinds": ["items"]})


class CliTest(Base):
    def run_cli(self, *args):
        with mock.patch("sys.stdout") as out:
            rc = wn.main(["--repo", str(self.tmp), *args])
        return rc, "".join(c.args[0] for c in out.write.call_args_list)

    def test_request_stop_reset_status(self):
        rc, _ = self.run_cli("--request", "items,spells", "--rate", "2")
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(self.c.request_path.read_text(encoding="utf-8")), {"action": "start", "kinds": ["items", "spells"], "rate": 2})
        self.assertEqual(self.run_cli("--stop")[0], 0)
        self.assertEqual(json.loads(self.c.request_path.read_text(encoding="utf-8")), {"action": "stop"})
        self.assertEqual(self.run_cli("--reset")[0], 0)
        self.assertEqual(json.loads(self.c.request_path.read_text(encoding="utf-8")), {"action": "reset"})
        self.tick_at(1)                                                      # 서비스가 읽는다
        self.assertTrue(self.c.active)
        rc, text = self.run_cli("--status")
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(text)["state"], "queued")
        self.assertEqual(self.run_cli()[0], 0)                               # 인자가 없으면 상태

    def test_bad_arguments(self):
        for args in (("--request", "objects"), ("--request", ""), ("--request", "items", "--rate", "9"), ("--request", "items", "--rate", "0")):
            with mock.patch("sys.stderr"):
                self.assertEqual(self.run_cli(*args)[0], 2, args)
        self.assertFalse(self.c.request_path.exists())

    def test_help_exit(self):
        with mock.patch("sys.stdout"), self.assertRaises(SystemExit) as e:
            wn.main(["--help"])
        self.assertEqual(e.exception.code, 0)


class ClientCacheLoaderTest(unittest.TestCase):
    def test_validator_loads_without_polluting_module_names(self):
        before = "client_wdb" in sys.modules
        wn.check_name("items", "서리 화살")
        self.assertEqual("client_wdb" in sys.modules, before)                # 읽는 동안만 이름을 빌리고 돌려준다
        self.assertIn("wowf_db_client_cache", sys.modules)
        self.assertEqual(wn.check_name("items", "서리 화살"), ("서리 화살", None))
        self.assertEqual(wn.check_name("items", "Frost"), (None, "no_hangul"))
        self.assertEqual(wn.check_name("items", "알 수 없음"), (None, "placeholder"))
        self.assertEqual(wn.check_name("items", "|cff0000ff색|r"), (None, "markup"))
        self.assertEqual(wn.check_name("items", "가" * 81), (None, "long"))
        self.assertEqual(wn.check_name("quests", "가" * 100)[0], "가" * 100)
        self.assertEqual(wn.check_name("spells", "1.60.0 - 아이템 - 시험"), (None, "internal"))
        self.assertEqual(wn.check_name("items", "줄\n바꿈"), (None, "bad"))

    def test_missing_validator_is_an_error_not_a_crash(self):
        tmp = Path(tempfile.mkdtemp(prefix="wowf_warm_"))
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        db = tmp / "local.sqlite"
        make_db(db)
        c = wn.WarmCollector(tmp, channel=FakeChannel(), say=lambda m: None, enabled=True, db_path=db)

        def boom():
            raise FileNotFoundError("client_cache.py")
        with mock.patch.object(wn, "CC", wn.npcn_mod._LazyModule(boom)):       # 설치 환경처럼 tools/wowf_db/client_cache.py 가 없다
            self.assertEqual(c.submit("start"), {"ok": False, "err": "error"})
            self.assertIn("검사기", c.status_view()["last_error"])
            self.assertEqual(c.status_view()["state"], "error")
            self.assertFalse(c.active)


class ServiceTest(unittest.TestCase):
    """service.py 연결: CP 응답 순서(NPC 수집기 → 워머 → 제목 수집 관리자), NAMES·QS 를 cid 로 가름, collect_status 의 warm."""

    def setUp(self):
        self.env = ts_.Env()
        e = self.env
        self.db = e.tmp / "data" / "db" / "local.sqlite"
        self.db.parent.mkdir(parents=True)
        make_db(self.db)
        ch = rpc_bridge.CollectChannel(None, lambda s, c, r: e.store.write_window(s, c, r), e.svc.collect_busy)
        e.svc.collect = co.CollectManager(e.tmp, channel=ch, say=e.out.append, db_path=self.db)
        self.npcn = nn.NpcNameCollector(e.tmp, channel=ch, say=e.out.append, db_path=self.db)
        self.warm = wn.WarmCollector(e.tmp, channel=ch, say=e.out.append, db_path=self.db)
        e.svc.add_extension(ext_mod.DevExtension(npcn=self.npcn, warm=self.warm))      # 서비스에는 확장으로 붙는다(실제 handle_line 경로)
        e.frame("HELLO", build="99999", slots="256", ver="1", caps="wp1", col="1")
        e.pump()
        e.settle()

    def tearDown(self):
        self.env.close()

    def cp(self, slot, **extra):
        e = self.env
        e.frame("CP", cpid=f"{SID}-c{slot}", slot=str(slot), cv="1", **extra)
        e.pump()
        e.settle()
        return ts_.read_slot(e.store.root, slot)

    def test_end_to_end_and_status_api(self):
        e = self.env
        self.warm.submit("start", ["items"], rate=2)
        txt = self.cp(7)
        self.assertIn('kind = "warm_names"', txt)
        self.assertIn('wk = "items"', txt)
        self.assertIn("ids = { 1, 5, 2, 6, 3 }", txt)
        self.assertIn("rate = 2", txt)
        cid = re.search(r'cid = "([0-9a-f]{8})"', txt).group(1)
        e.frame("QS", cid=cid, ev="start", ids="5", api="req,ev,rd")
        e.frame("NAMES", nc=cid, i1="서리 화살", i5="비밀 이름 텍스트", i2="알 수 없음", o2="3", o4="6")
        e.frame("NAMES", g20="대화에서 배운 이름", s116="학습 주문")          # 일반 학습 프레임은 그대로 이름 사전으로
        e.frame("QS", cid=cid, ev="done", why="done", ok="3", none="1", rej="1", to="0", fr="1", rs="2:placeholder:알 수 없음")
        e.pump()
        e.settle()
        self.warm.close()
        self.assertEqual(e.svc.names.snapshot(), {"g:20": "대화에서 배운 이름", "s:116": "학습 주문"})   # 수집 NAMES 는 학습 경로로 가지 않는다
        side = json.loads(self.warm.sidecar.read_text(encoding="utf-8"))
        self.assertEqual({k: v["name"] for k, v in side["items"].items()}, {"1": "서리 화살", "5": "비밀 이름 텍스트"})
        st = e.svc.collect_status()
        self.assertEqual(st["warm"]["items"]["named"], 2)
        self.assertEqual(st["warm"]["api"], "req,ev,rd")
        self.assertNotIn("rejected_samples", st["warm"])
        self.assertIn("npc_names", st)
        self.assertFalse(any("서리 화살" in m or "비밀 이름 텍스트" in m for m in e.out))

    def test_cp_order_npc_then_warm_then_titles(self):
        e = self.env
        e.svc.collect.submit([2548])
        self.warm.submit("start", ["spells"])
        self.assertIn('kind = "npc_names"', self.cp(7, nn="1"))              # nn=1 이면 NPC 수집기가 먼저
        txt = self.cp(8)                                                    # nn 이 없으면 워머
        self.assertIn('kind = "warm_names"', txt)
        self.assertEqual(e.svc.collect.inflight, None)                      # 제목 수집은 아직 답하지 않았다
        self.assertEqual(e.svc.collect.queue, [2548])
        cid = re.search(r'cid = "([0-9a-f]{8})"', txt).group(1)
        e.frame("NAMES", nc=cid, s10="서리 화살", o2="11")
        e.frame("QS", cid=cid, ev="done", why="done", ok="1", none="1", rej="0", to="0", fr="1")
        e.pump()
        e.settle()
        self.assertEqual(self.warm.status_view()["state"], "done")
        self.assertIn('kind = "quest_titles"', self.cp(9))                  # 워머가 끝나 None 이면 제목 수집 관리자 차례

    def test_warm_frames_are_not_eaten_by_others_and_vice_versa(self):
        e = self.env
        self.warm.submit("start", ["items"])
        npc_txt = self.cp(7, nn="1")
        npc_cid = re.search(r'cid = "([0-9a-f]{8})"', npc_txt).group(1)
        self.warm.on_cp(SID, {"cpid": f"{SID}-c8", "slot": "8"})            # 워머 묶음을 직접 연다(NPC 묶음이 진행 중이어도 cid 가 다르다)
        warm_cid = self.warm.inflight["cid"]
        with mock.patch.object(self.npcn, "on_names", wraps=self.npcn.on_names) as npc_names, \
                mock.patch.object(e.svc.collect, "on_qs", wraps=e.svc.collect.on_qs) as title_qs, \
                mock.patch.object(self.npcn, "on_qs", wraps=self.npcn.on_qs) as npc_qs:
            e.frame("NAMES", nc=warm_cid, i1="서리 화살")
            e.frame("QS", cid=warm_cid, ev="done", why="limit", ok="1", fr="1")
            e.pump()
            e.settle()
            npc_names.assert_not_called()                                    # NPC 수집기는 모든 nc 프레임을 먹으므로 워머가 먼저 받는다
            npc_qs.assert_not_called()
            title_qs.assert_not_called()
        self.warm.close()
        self.assertEqual(json.loads(self.warm.sidecar.read_text(encoding="utf-8"))["items"]["1"]["name"], "서리 화살")
        with mock.patch.object(self.warm, "on_names", wraps=self.warm.on_names) as warm_names:
            e.frame("NAMES", nc=npc_cid, g40="퀘스트 주는 이")                # NPC 묶음의 프레임은 워머가 먹지 않는다
            e.frame("QS", cid=npc_cid, ev="done", why="done", names="1", fail="1", fr="1")
            e.pump()
            e.settle()
        self.assertEqual(warm_names.call_count, 1)                           # 워머가 먼저 물어보지만 자기 cid 가 아니라 받지 않는다
        self.assertEqual(self.npcn.st["names_received"], 1)
        self.assertEqual(self.warm.cnt["items"]["named"], 1)                # 워머 카운터는 그대로

    def test_hello_requeues_through_service(self):
        e = self.env
        self.warm.submit("start", ["items"])
        self.cp(7)
        self.assertIsNotNone(self.warm.inflight)
        e.frame("HELLO", sid="NewSid01", build="99999", slots="256", ver="1", caps="wp1", col="1")
        e.pump(sid="NewSid01")
        e.settle()
        self.assertIsNone(self.warm.inflight)
        self.assertEqual(self.warm.queues["items"], [1, 5, 2, 6, 3])

    def test_question_active_gets_no_warm_record(self):
        e = self.env
        self.warm.submit("start", ["items"])
        with mock.patch.object(self.warm.channel, "busy", lambda: True):
            txt = self.cp(7)
        self.assertNotIn("warm_names", txt)
        self.assertIsNone(self.warm.inflight)


class ServiceDevOffTest(unittest.TestCase):
    """확장을 붙이지 않은 서비스(= `python -m wask serve`): 워머가 없다."""

    def setUp(self):
        self.env = ts_.Env()
        e = self.env
        self.db = e.tmp / "data" / "db" / "local.sqlite"
        self.db.parent.mkdir(parents=True)
        make_db(self.db)
        self.ch = rpc_bridge.CollectChannel(None, lambda s, c, r: e.store.write_window(s, c, r), e.svc.collect_busy)

    def tearDown(self):
        self.env.close()

    def test_service_without_extension_has_no_warm(self):
        e = self.env
        self.assertEqual(len(e.svc.extensions), 0)
        self.assertNotIn("warm", e.svc.collect_status())
        (e.tmp / "data" / "ask" / "collect").mkdir(parents=True)
        (e.tmp / "data" / "ask" / "collect" / "warm_request.json").write_text('{"action":"start"}', encoding="utf-8")
        e.frame("HELLO", build="99999", slots="256", ver="1", caps="wp1", col="1")
        e.frame("CP", cpid=f"{SID}-c1", slot="7", cv="1")
        e.frame("NAMES", g20="대화에서 배운 이름")
        e.pump()
        e.settle()
        self.assertNotIn("warm_names", ts_.read_slot(e.store.root, 7))
        self.assertFalse((e.tmp / "data" / "ask" / "collect" / "warm_status.json").exists())
        self.assertFalse((self.db.parent / "collected" / "warm_names_ko.json").exists())
        self.assertEqual(e.svc.names.snapshot().get("g:20"), "대화에서 배운 이름")


if __name__ == "__main__":
    unittest.main()
