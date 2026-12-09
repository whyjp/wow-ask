"""계약 27 퀘스트 제목 수집 백엔드 시험 (게임·claude·네트워크 없음).
python -X utf8 -m unittest discover -s tools/wowf_ask -p "test_collect.py"
"""
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wask.api_catalog as api_catalog  # noqa: E402
import wask.collect as co  # noqa: E402
import wask.rpc_bridge as rpc_bridge  # noqa: E402
import wask.service as sv  # noqa: E402
import wask.slots as sl  # noqa: E402
import test_service as ts_  # noqa: E402

SID = "AbCd1234"
CAPS = {"col": 1}


class FakeChannel:
    def __init__(self, busy=False):
        self.busy, self.sent = busy, []

    def question_active(self):
        return self.busy

    def reply(self, slot, record):
        self.sent.append((slot, record))
        return [slot, slot + 1, slot + 2]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wowf_collect_"))
        self.out = []
        self.ch = FakeChannel()
        self.mgr = co.CollectManager(self.tmp, channel=self.ch, say=self.out.append, db_path=self.tmp / "none.sqlite")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def hello(self, caps=CAPS, sid=SID):
        self.mgr.on_hello(sid, caps, "99999")

    def cp(self, n=1, sid=SID, slot=5):
        return self.mgr.on_cp(sid, {"cpid": f"{SID}-c{n}", "slot": str(slot), "cv": "1"})

    @property
    def sidecar(self):
        return json.loads((self.tmp / "data" / "db" / "collected" / "quest_titles_ko.json").read_text(encoding="utf-8"))

    def status(self):
        self.mgr.close()
        return json.loads((self.tmp / "data" / "ask" / "collect" / "status.json").read_text(encoding="utf-8"))


class ParserTest(unittest.TestCase):
    def test_entries(self):
        d = "T,1001,2548,50,강물터 환영\nL,50,2548,강물터 이야기\nT,1002,2548,0,쉼표, 있는 제목"
        e = co.parse_entries(d)
        self.assertEqual(e["titles"], {1001: "강물터 환영", 1002: "쉼표, 있는 제목"})
        self.assertEqual(e["quests"][1001], (2548, 50))
        self.assertEqual(e["lines"], {50: "강물터 이야기"})
        self.assertEqual(e["bad"], 0)

    def test_bad_entries_rejected_and_no_progress_fields(self):
        d = "\n".join(["P,1001,1", "T,x,2548,50,제목", "T,1,0,0,제목", "T,1,2548,0,", "T,1,2548,0,\x07제목",
                        "T,1,2548", "T,100000000,2548,0,제목", "I,1001,inProgress", "T,5,2548,0," + "가" * 80])
        e = co.parse_entries(d)
        self.assertEqual(e["titles"], {})
        self.assertEqual(e["bad"], 9)

    def test_title_byte_limit(self):
        self.assertEqual(len(co.parse_entries("T,5,2548,0," + "가" * 66)["titles"]), 1)    # 198 바이트
        self.assertEqual(len(co.parse_entries("T,5,2548,0," + "가" * 67)["titles"]), 0)    # 201 바이트


class SidecarTest(Base):
    def test_merge_added_changed_same(self):
        sc = co.TitleSidecar(self.tmp / "t.json")
        self.assertEqual(sc.merge({1: "하나", 2: "둘"}, "100", "2026-12-03T00:00:00Z"), {"added": 2, "changed": 0, "same": 0})
        sc.save()
        sc2 = co.TitleSidecar(self.tmp / "t.json")
        self.assertEqual(sc2.merge({1: "하나", 2: "둘 수정", 3: "셋"}, "101", "2026-12-04T00:00:00Z"),
                         {"added": 1, "changed": 1, "same": 1})
        sc2.save()
        d = json.loads((self.tmp / "t.json").read_text(encoding="utf-8"))
        self.assertEqual(d["titles"], {"1": "하나", "2": "둘 수정", "3": "셋"})
        self.assertEqual(set(d), {"_meta", "titles"})
        self.assertEqual(d["_meta"], {"build": "101", "collected_at": "2026-12-04T00:00:00Z", "source": "game-client"})

    def test_existing_titles_kept_when_not_in_new(self):
        sc = co.TitleSidecar(self.tmp / "t.json")
        sc.merge({10: "열", 2: "둘"})
        sc.save()
        sc2 = co.TitleSidecar(self.tmp / "t.json")
        sc2.merge({3: "셋"})
        sc2.save()
        d = json.loads((self.tmp / "t.json").read_text(encoding="utf-8"))
        self.assertEqual(list(d["titles"]), ["2", "3", "10"])   # questID 숫자 순서

    def test_atomic_write_keeps_old_file_on_failure(self):
        sc = co.TitleSidecar(self.tmp / "t.json")
        sc.merge({1: "하나"})
        sc.save()
        before = (self.tmp / "t.json").read_text(encoding="utf-8")
        sc.merge({2: "둘"})
        real = os.replace

        def boom(*a, **k):
            raise OSError("disk")
        os.replace = boom
        try:
            with self.assertRaises(OSError):
                sc.save()
        finally:
            os.replace = real
        self.assertEqual((self.tmp / "t.json").read_text(encoding="utf-8"), before)   # 반쯤 쓴 파일 없음
        sc.save()
        self.assertIn("둘", (self.tmp / "t.json").read_text(encoding="utf-8"))
        self.assertEqual([p.name for p in self.tmp.glob(".*.tmp")], [])

    def test_gitignored(self):
        repo = Path(__file__).resolve().parents[2]
        txt = (repo / ".gitignore").read_text(encoding="utf-8")
        self.assertRegex(txt, r"(?m)^data/$")


class MapsTest(Base):
    def test_default_without_db(self):
        m = co.default_maps(self.tmp / "none.sqlite")
        self.assertEqual(m[0], 2548)
        self.assertEqual(len(m), len(set(m)))

    def test_default_from_db_priority_and_done(self):
        db = self.tmp / "l.sqlite"
        con = sqlite3.connect(db)
        con.executescript("""
        CREATE TABLE quests(id INTEGER, ui_map_id INTEGER);
        CREATE TABLE zone_levels(ui_map_id INTEGER, level_min INTEGER, level_max INTEGER);
        CREATE TABLE areas(kind TEXT, id INTEGER);
        INSERT INTO quests VALUES (70000, 2548),(70001, 2548),(70002, 2601),(5, 1429);
        INSERT INTO zone_levels VALUES (1429, 1, 10),(1411, 1, 10),(1418, 35, 45);
        INSERT INTO areas VALUES ('uimap', 1429),('uimap', 2400),('area', 99);""")
        con.commit()
        con.close()
        self.assertEqual(co.default_maps(db), [2548, 2601, 1411, 1429, 1418, 2400])
        self.assertEqual(co.default_maps(db, done=[2548, 1429]), [2601, 1411, 1418, 2400])
        con = sqlite3.connect(db)
        con.execute("DELETE FROM zone_levels")
        con.commit()
        con.close()
        # 읽기 전용: 파일이 바뀌지 않았는지(열기만)
        self.assertTrue(co.default_maps(db))


class FlowTest(Base):
    def test_no_collect_cap_old_addon(self):
        self.mgr.request_auto()
        self.hello(caps={})
        st = self.mgr.status_view()
        self.assertEqual(st["state"], "error")
        self.assertIn("col", st["last_error"])
        self.assertIsNone(self.cp())
        self.assertEqual(self.ch.sent, [])

    def test_cp_without_request_idle(self):
        self.hello()
        rec = self.cp()
        self.assertEqual(rec["status"], "idle")
        self.assertEqual(rec["qid"], f"{SID}-c1")
        self.assertEqual(self.ch.sent[0][0], 5)

    def test_auto_request_at_first_hello_once(self):
        self.mgr.request_auto()
        self.assertEqual(self.mgr.status_view()["state"], "waiting_hello")
        self.hello()
        st = self.mgr.status_view()
        self.assertEqual(st["state"], "queued")
        self.assertGreaterEqual(st["maps_total"], 1)
        rec = self.cp()
        self.assertEqual(rec["status"], "collect")
        self.assertEqual(rec["kind"], "quest_titles")
        self.assertEqual(rec["maps"][0], 2548)
        self.assertLessEqual(len(rec["maps"]), 40)
        self.assertTrue(re.fullmatch(r"[0-9a-f]{8}", rec["cid"]))
        self.assertEqual(self.mgr.status_view()["state"], "running")
        self.hello(sid="Other999")      # 두 번째 HELLO 는 새 요청을 만들지 않는다(진행 중이던 요청은 큐로 복귀)
        self.assertEqual(self.mgr.status_view()["state"], "queued")
        self.assertEqual(self.mgr.status_view()["maps_total"], st["maps_total"])

    def test_question_priority(self):
        self.mgr.submit([2548, 1429])
        self.hello()
        self.ch.busy = True
        rec = self.cp()
        self.assertEqual((rec["status"], rec["again"]), ("idle", co.AGAIN_BUSY))
        self.assertEqual(self.mgr.status_view()["maps_pending"], 2)     # 지도는 그대로 대기
        self.ch.busy = False
        self.assertEqual(self.cp(2)["status"], "collect")

    def finish_batch(self, rec):
        for m in rec["maps"]:
            self.mgr.on_qs(SID, {"cid": rec["cid"], "ev": "map", "m": str(m), "res": "empty", "c": "0"})
        self.mgr.on_qs(SID, {"cid": rec["cid"], "ev": "done", "why": "done", "chunks": "0"})

    def test_batch_limit_more_flag(self):
        self.mgr.submit(list(range(1, 101)))
        self.hello()
        r1 = self.cp(1)
        self.assertEqual((len(r1["maps"]), r1["more"]), (40, 1))
        self.finish_batch(r1)
        r2 = self.cp(2)
        self.assertEqual(len(r2["maps"]), 40)
        self.finish_batch(r2)
        r3 = self.cp(3)
        self.assertEqual((len(r3["maps"]), r3["more"]), (20, 0))
        self.finish_batch(r3)
        st = self.mgr.status_view()
        self.assertEqual((st["state"], st["maps_done"]), ("done", 100))

    def test_unfinished_maps_return_to_queue(self):
        self.mgr.submit([1, 2, 3])
        self.hello()
        rec = self.cp()
        self.mgr.on_qs(SID, {"cid": rec["cid"], "ev": "map", "m": "1", "res": "empty", "c": "0"})
        self.mgr.on_qs(SID, {"cid": rec["cid"], "ev": "done", "why": "limit", "chunks": "0"})   # 전체 한도로 중단
        self.assertEqual(self.mgr.status_view()["maps_pending"], 2)
        self.assertEqual(self.cp(2)["maps"], [2, 3])

    def test_reassembly_out_of_order_duplicates_and_status(self):
        self.mgr.submit([2548, 1429])
        self.hello()
        rec = self.cp()
        cid = rec["cid"]
        d1 = "T,1001,2548,50,강물터 환영\nL,50,2548,강물터 이야기"
        d2 = "T,1004,1429,0,악어 사냥"
        # QS map 이 조각보다 먼저, 조각은 거꾸로, 중복 포함
        self.mgr.on_qs(SID, {"cid": cid, "ev": "map", "m": "2548", "res": "ok", "n": "1", "p": "1", "c": "1", "pi": "1005"})
        self.mgr.on_qs(SID, {"cid": cid, "ev": "map", "m": "1429", "res": "ok", "n": "1", "p": "0", "c": "2"})
        self.assertEqual(self.mgr.status_view()["maps_done"], 0)      # 조각이 없어 확정 못 함
        self.mgr.on_qt(SID, {"cid": cid, "k": "2", "b": "99999", "t": "1796200000", "d": d2})
        self.assertEqual(self.mgr.status_view()["maps_done"], 0)      # 1번 조각 없음: 연속 0
        self.mgr.on_qt(SID, {"cid": cid, "k": "1", "b": "99999", "t": "1796200000", "d": d1})
        self.mgr.on_qt(SID, {"cid": cid, "k": "1", "b": "99999", "t": "1796200000", "d": d1})   # 중복
        st = self.mgr.status_view()
        self.assertEqual((st["maps_done"], st["titles_received"], st["titles_added"], st["chunks_received"]), (2, 2, 2, 2))
        self.assertEqual(st["pending_ids"], [1005])
        self.mgr.on_qs(SID, {"cid": cid, "ev": "done", "why": "done", "chunks": "2", "maps": "2", "titles": "2", "pend": "1"})
        st = self.status()
        self.assertEqual((st["state"], st["maps_pending"], st["maps_done"], st["chunks_missing"], st["pending_count"]),
                         ("done", 0, 2, 0, 1))
        self.assertEqual(sorted(st["done_maps"]), [1429, 2548])
        self.assertIsNone(st["last_error"])
        sc = self.sidecar
        self.assertEqual(sc["titles"], {"1001": "강물터 환영", "1004": "악어 사냥"})
        self.assertEqual(sc["_meta"]["source"], "game-client")
        self.assertEqual(sc["_meta"]["build"], "99999")
        self.assertRegex(sc["_meta"]["collected_at"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")

    def test_missing_chunk_requeues_map(self):
        self.mgr.submit([2548, 1429])
        self.hello()
        cid = self.cp()["cid"]
        self.mgr.on_qt(SID, {"cid": cid, "k": "1", "d": "T,1001,2548,0,하나"})
        self.mgr.on_qs(SID, {"cid": cid, "ev": "map", "m": "2548", "res": "ok", "c": "1"})
        self.mgr.on_qs(SID, {"cid": cid, "ev": "map", "m": "1429", "res": "ok", "c": "3"})      # 2,3번 조각 유실
        self.mgr.on_qs(SID, {"cid": cid, "ev": "done", "why": "done", "chunks": "3"})
        st = self.mgr.status_view()
        self.assertEqual(st["maps_done"], 1)
        self.assertEqual(st["chunks_missing"], 2)
        self.assertEqual(st["maps_pending"], 1)       # 1429 는 다시 요청
        self.assertEqual(self.cp(2)["maps"], [1429])

    def test_timeout_map_retries_then_fails(self):
        self.mgr.submit([2548])
        self.hello()
        for i in range(1, co.MAP_TRIES + 1):
            rec = self.cp(i)
            self.assertEqual(rec["maps"], [2548], i)
            self.mgr.on_qs(SID, {"cid": rec["cid"], "ev": "map", "m": "2548", "res": "timeout", "c": "0", "pi": "7"})
            self.mgr.on_qs(SID, {"cid": rec["cid"], "ev": "done", "why": "done", "chunks": "0"})
        st = self.mgr.status_view()
        self.assertEqual((st["maps_failed"], st["maps_pending"], st["state"]), (1, 0, "done"))
        self.assertEqual(self.cp(9)["status"], "idle")

    def test_error_why_from_addon(self):
        self.mgr.submit([2548])
        self.hello()
        cid = self.cp()["cid"]
        self.mgr.on_qs(SID, {"cid": cid, "ev": "done", "why": "off", "chunks": "0"})
        st = self.mgr.status_view()
        self.assertEqual(st["state"], "error")
        self.assertIn("/wfa collect on", st["last_error"])

    def test_reload_midrun_resumes_and_keeps_titles(self):
        self.mgr.submit([2548, 1429, 1411])
        self.hello()
        cid = self.cp()["cid"]
        self.mgr.on_qt(SID, {"cid": cid, "k": "1", "d": "T,1001,2548,0,하나"})
        self.mgr.on_qs(SID, {"cid": cid, "ev": "map", "m": "2548", "res": "ok", "c": "1"})
        self.hello(sid="NewSid99")       # /reload
        st = self.mgr.status_view()
        self.assertEqual((st["state"], st["maps_done"], st["maps_pending"]), ("queued", 1, 2))
        self.assertEqual(self.cp(2, sid="NewSid99")["maps"], [1429, 1411])
        self.mgr.close()
        self.assertEqual(self.sidecar["titles"], {"1001": "하나"})        # 이미 받은 제목 유지
        # 서비스를 다시 시작해도 완료 지도 메모가 남는다(같은 지도를 반복 요청하지 않음)
        m2 = co.CollectManager(self.tmp, channel=FakeChannel(), say=lambda s: None, db_path=self.tmp / "none.sqlite")
        m2.on_hello(SID, CAPS, "1")
        m2.submit([2548, 1429])
        self.assertEqual(m2.status_view()["maps_pending"], 1)
        m2.submit([2548, 1429], force=True)
        self.assertEqual(m2.status_view()["maps_pending"], 2)

    def test_merge_changed_and_existing_kept(self):
        self.mgr.submit([2548])
        self.hello()
        cid = self.cp()["cid"]
        self.mgr.on_qt(SID, {"cid": cid, "k": "1", "d": "T,1001,2548,0,하나\nT,1002,2548,0,둘"})
        self.mgr.close()
        self.mgr.on_qt(SID, {"cid": cid, "k": "2", "d": "T,1001,2548,0,하나 수정\nT,1003,2548,0,셋"})
        st = self.mgr.status_view()
        self.assertEqual((st["titles_added"], st["titles_changed"], st["titles_total"]), (3, 1, 3))
        self.mgr.close()
        self.assertEqual(self.sidecar["titles"], {"1001": "하나 수정", "1002": "둘", "1003": "셋"})

    def test_privacy_only_whitelisted_data_kept(self):
        self.mgr.submit([2548])
        self.hello()
        cid = self.cp()["cid"]
        self.mgr.on_qt(SID, {"cid": cid, "k": "1", "inProgress": "1", "isAccountCompleted": "1", "name": "캐릭터명",
                             "d": "T,1001,2548,0,하나\nP,1001,inProgress\nT,1002,2548,0,둘,inProgress=1"})
        self.mgr.close()
        blob = ""
        for p in (self.tmp / "data").rglob("*.json"):
            blob += p.read_text(encoding="utf-8")
        self.assertNotIn("inProgress", blob.replace("둘,inProgress=1", ""))
        self.assertNotIn("캐릭터명", blob)
        self.assertNotIn("isAccountCompleted", blob)

    def test_stale_cid_titles_still_merged_but_no_map_progress(self):
        self.hello()
        self.mgr.on_qt(SID, {"cid": "oldcid01", "k": "1", "d": "T,1001,2548,0,하나"})
        self.mgr.on_qs(SID, {"cid": "oldcid01", "ev": "map", "m": "2548", "res": "ok", "c": "1"})
        self.assertEqual(self.mgr.status_view()["maps_done"], 0)
        self.assertEqual(self.mgr.status_view()["titles_total"], 1)

    def test_bad_cp_payload_ignored(self):
        self.mgr.submit([2548])
        self.hello()
        for p in ({"cpid": "x y", "slot": "1"}, {"cpid": "ok", "slot": "999"}, {"cpid": "ok", "slot": "0"}, {"cpid": "ok"}):
            self.assertIsNone(self.mgr.on_cp(SID, p))
        self.assertIsNone(self.mgr.on_cp("Other000", {"cpid": "ok", "slot": "3"}))    # 다른 세션
        self.assertEqual(self.ch.sent, [])

    def test_slot_write_failure_keeps_queue(self):
        self.mgr.submit([2548])
        self.hello()
        self.ch.reply = lambda slot, rec: []
        self.assertIsNone(self.cp())
        self.assertEqual(self.mgr.status_view()["maps_pending"], 1)


class IdsTest(Base):
    """ID 직접 조회: 한국어 제목이 없는 퀘스트 ID 를 100개씩 묶어 요청한다."""

    def make_db(self, rows):
        import sqlite3
        db = self.tmp / "local.sqlite"
        con = sqlite3.connect(db)
        con.execute("CREATE TABLE quests(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT)")
        con.executemany("INSERT INTO quests VALUES(?,?,?)", rows)
        con.commit()
        con.close()
        self.mgr.db_path = db

    def run_batch(self, rec, titles=(), res="ok"):
        """애드온이 titles(qid->제목)를 QT 한 조각으로 보내고 map/done 으로 끝냈다고 흉내 낸다."""
        cid = rec["cid"]
        d = "\n".join(f"T,{q},{co.IDS_MARK},0,{t}" for q, t in titles)
        c = 0
        if d:
            self.mgr.on_qt(SID, {"cid": cid, "k": "1", "b": "99999", "t": "1796200000", "d": d})
            c = 1
        self.mgr.on_qs(SID, {"cid": cid, "ev": "map", "m": str(co.IDS_MARK), "res": res, "n": str(len(titles)), "p": "0", "c": str(c)})
        self.mgr.on_qs(SID, {"cid": cid, "ev": "done", "why": "done", "chunks": str(c)})

    def test_default_ids_skips_korean_collected_and_failed_and_orders_delta_first(self):
        self.make_db([(10, "침낭", "Bedroll"), (11, None, "Eleven"), (12, "Twelve", "Twelve"), (9700, None, "Delta A"),
                      (9701, "", "Delta B"), (13, None, "Thirteen")])
        got = co.default_ids(self.mgr.db_path, have={"13": "x"}, failed=[12])
        self.assertEqual(got, [9700, 9701, 11])        # 델타 먼저, 한국어(10)와 수집됨(13)과 실패(12) 제외

    def test_default_ids_without_db_is_empty(self):
        self.assertEqual(co.default_ids(self.tmp / "none.sqlite"), [])

    def test_request_is_one_virtual_map_plus_ids_and_batches_of_100(self):
        self.mgr.submit_ids(list(range(1, 251)))
        self.hello()
        r1 = self.cp(1)
        self.assertEqual((r1["maps"], len(r1["ids"]), r1["more"]), ([co.IDS_MARK], 100, 1))
        self.run_batch(r1, [(q, f"제목{q}") for q in r1["ids"]])
        r2 = self.cp(2)
        self.assertEqual((len(r2["ids"]), r2["more"]), (100, 1))
        self.run_batch(r2, [(q, f"제목{q}") for q in r2["ids"]])
        r3 = self.cp(3)
        self.assertEqual((len(r3["ids"]), r3["more"]), (50, 0))
        self.run_batch(r3, [(q, f"제목{q}") for q in r3["ids"]])
        st = self.status()
        self.assertEqual((st["state"], st["ids_total"], st["ids_done"], st["ids_pending"], st["ids_failed"]), ("done", 250, 250, 0, 0))
        self.assertEqual(len(self.sidecar["titles"]), 250)
        self.assertEqual(st["maps_done"], 0)              # 가상 지도는 지도 장부에 오르지 않는다
        self.assertNotIn(co.IDS_MARK, st["done_maps"])

    def test_titles_from_ids_do_not_pollute_quest_map(self):
        self.mgr.submit_ids([7, 8])
        self.hello()
        rec = self.cp()
        self.run_batch(rec, [(7, "일곱")])
        self.mgr.close()
        self.assertNotIn("7", self.mgr.quest_map)

    def test_unresolved_id_is_retried_once_then_failed_and_not_requested_again(self):
        self.mgr.submit_ids([7, 8])
        self.hello()
        r1 = self.cp(1)
        self.run_batch(r1, [(7, "일곱")])                  # 8 은 제목이 없었다
        st = self.mgr.status_view()
        self.assertEqual((st["ids_done"], st["ids_pending"]), (1, 1))
        r2 = self.cp(2)
        self.assertEqual(r2["ids"], [8])
        self.run_batch(r2, [])                            # 두 번째도 없음: 실패 확정
        st = self.status()
        self.assertEqual((st["ids_failed"], st["ids_pending"], st["state"]), (1, 0, "done"))
        self.assertEqual(self.cp(3)["status"], "idle")
        # 실패한 ID 는 새 요청에서도 제외, force 면 다시 포함
        self.mgr.submit_ids([7, 8, 9])
        self.assertEqual(self.mgr.id_queue, [9])           # 7 은 이미 제목이 있다
        self.mgr.submit_ids([8, 9], force=True)
        self.assertEqual(self.mgr.id_queue, [8, 9])

    def test_error_or_limit_returns_ids_without_counting_a_try(self):
        self.mgr.submit_ids([7])
        self.hello()
        r1 = self.cp(1)
        self.mgr.on_qs(SID, {"cid": r1["cid"], "ev": "done", "why": "limit", "chunks": "0"})
        self.assertEqual((self.mgr.id_queue, self.mgr.id_tries), ([7], {}))
        r2 = self.cp(2)
        self.mgr.on_qs(SID, {"cid": r2["cid"], "ev": "done", "why": "off", "chunks": "0"})
        self.assertEqual(self.mgr.id_queue, [])            # 애드온이 꺼져 있으면 대기열을 비운다(오류 상태)
        self.assertEqual(self.mgr.status_view()["state"], "error")

    def test_reload_midrun_requeues_unresolved_ids(self):
        self.mgr.submit_ids([7, 8])
        self.hello()
        rec = self.cp()
        self.mgr.on_qt(SID, {"cid": rec["cid"], "k": "1", "b": "99999", "t": "1796200000", "d": f"T,7,{co.IDS_MARK},0,일곱"})
        self.hello()                                       # /reload
        self.assertEqual(self.mgr.id_queue, [8])

    def test_auto_ids_starts_at_first_hello_from_db(self):
        self.make_db([(11, None, "Eleven"), (12, "열둘", "Twelve")])
        self.mgr.request_auto(ids=True)
        self.hello()
        self.assertEqual(self.mgr.id_queue, [11])
        self.assertEqual(self.cp()["ids"], [11])

    def test_request_file_ids(self):
        self.make_db([(11, None, "Eleven"), (12, None, "Twelve")])
        req = self.tmp / "data" / "ask" / "collect" / "request.json"
        req.parent.mkdir(parents=True, exist_ok=True)
        req.write_text(json.dumps({"kind": "quest_titles", "ids": "missing"}), encoding="utf-8")
        self.mgr.tick(100.0)
        self.assertEqual(self.mgr.id_queue, [11, 12])
        req.write_text(json.dumps({"kind": "quest_titles", "ids": "bogus"}), encoding="utf-8")
        self.mgr.tick(200.0)
        self.assertIn("형식 오류", self.mgr.st["last_error"])

    def test_status_view_hides_failed_id_list(self):
        self.assertNotIn("failed_ids", self.mgr.status_view())


class RequestFileTest(Base):
    def write_req(self, obj):
        p = self.tmp / "data" / "ask" / "collect" / "request.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(obj if isinstance(obj, str) else json.dumps(obj), encoding="utf-8")
        return p

    def test_watch_consumes_request(self):
        self.hello()
        p = self.write_req({"kind": "quest_titles", "maps": [2548, 1429]})
        self.mgr.tick(now=100.0)
        self.assertFalse(p.exists())
        self.assertTrue(p.with_name("request.done.json").exists())
        st = self.mgr.status_view()
        self.assertEqual((st["maps_total"], st["state"]), (2, "queued"))
        self.assertEqual(self.cp()["maps"], [2548, 1429])

    def test_watch_interval_and_bad_files(self):
        p = self.write_req("{not json")
        self.mgr.tick(now=50.0)
        self.assertTrue(p.with_name("request.bad.json").exists())
        self.assertIn("request.json", self.mgr.status_view()["last_error"])
        for bad in ({"kind": "any_api"}, {"maps": "all"}, {"maps": [1, "x"]}, [1, 2]):
            self.write_req(bad)
            self.mgr.tick(now=1000.0 * (1 + len(self.out)))
            self.assertFalse((self.tmp / "data" / "ask" / "collect" / "request.json").exists())
            self.out.append("x")
        self.assertEqual(self.mgr.status_view()["maps_total"], 0)

    def test_request_waits_while_running(self):
        self.hello()
        self.mgr.submit([2548])
        self.cp()
        p = self.write_req({"kind": "quest_titles", "maps": [1429]})
        self.mgr.tick(now=500.0)
        self.assertTrue(p.exists())       # 진행 중이면 파일을 남겨 둔다

    def test_status_file_written_throttled(self):
        self.mgr.submit([2548])
        self.mgr.tick(now=100.0)
        d = json.loads((self.tmp / "data" / "ask" / "collect" / "status.json").read_text(encoding="utf-8"))
        for k in ("state", "maps_total", "maps_done", "titles_received", "pending_count", "last_error", "updated_at"):
            self.assertIn(k, d)


class ChannelAndServiceTest(unittest.TestCase):
    def test_channel_priority_and_window(self):
        calls = []
        br = rpc_bridge.RpcBridge(Path(tempfile.gettempdir()) / "x_rpc_unused", rpc_bridge.RpcCache(None), lambda s, r: None)
        ch = rpc_bridge.CollectChannel(br, lambda s, c, r: (calls.append((s, c, r)) or ([s, s + 1, s + 2], [])), lambda: False)
        self.assertFalse(ch.question_active())
        self.assertEqual(ch.reply(10, {"status": "idle"}), [10, 11, 12])
        self.assertEqual(calls[0][1], 3)       # 3칸 윈도우(요청 1건 = 슬롯 1~2칸 읽힘)
        br.sessions["q1"] = object()           # 질문 RPC 세션이 열려 있으면 수집은 양보
        self.assertTrue(ch.question_active())
        br.sessions.clear()
        self.assertTrue(rpc_bridge.CollectChannel(None, None, lambda: True).question_active())

    def test_general_rpc_rules_unchanged(self):
        ok, why = api_catalog.is_allowed("C_QuestLine.RequestQuestLinesForMap", None, [2548])
        self.assertEqual((ok, why), (False, "name_pattern"))
        ok, why = api_catalog.is_allowed("C_QuestLog.RequestLoadQuestByID", None, [100])
        self.assertTrue(ok)       # 기존 예외 그대로
        for api in ("COLLECT", "C_Collect.StartCollect", "CollectTitles"):
            self.assertFalse(api_catalog.is_allowed(api, None, [])[0], api)
        self.assertIn("RequestLoad", api_catalog.NAME_PREFIX_RE.pattern)
        self.assertNotIn("Request|", api_catalog.NAME_PREFIX_RE.pattern.replace("RequestLoad", ""))

    def test_service_end_to_end_cp_to_slot(self):
        env = ts_.Env()
        try:
            mgr = co.CollectManager(env.tmp, say=env.out.append, db_path=env.tmp / "none.sqlite")
            mgr.channel = rpc_bridge.CollectChannel(None, lambda s, c, r: env.store.write_window(s, c, r), env.svc.collect_busy)
            env.svc.collect = mgr
            mgr.submit([2548, 1429])
            env.frame("HELLO", build="99999", slots="256", ver="1", caps="wp1;owm1;sq1;un1;ql1", col="1")
            env.pump()
            env.settle()
            self.assertTrue(mgr.addon_col)
            env.frame("CP", cpid=f"{SID}-c1", slot="7", cv="1")
            env.pump()
            env.settle()
            txt = ts_.read_slot(env.store.root, 7)
            self.assertIn('status = "collect"', txt)
            self.assertIn(f'qid = "{SID}-c1"', txt)
            self.assertIn("maps = { 2548, 1429 }", txt)
            self.assertIn('kind = "quest_titles"', txt)
            self.assertIn('status = "collect"', ts_.read_slot(env.store.root, 9))
            self.assertIn('status = "empty"', ts_.read_slot(env.store.root, 10))     # 3칸만
            rec = ts_.lua_load(env.store.root / sl.slot_name(7) / "Data.lua", "007") if ts_.LuaRuntime else None
            if rec:
                self.assertEqual(rec["maps"], [2548, 1429])
            cid = re.search(r'cid = "([0-9a-f]{8})"', txt).group(1)
            env.frame("QT", cid=cid, k="1", b="99999", t="1796200000", d="T,1001,2548,50,강물터 환영\nL,50,2548,강물터 이야기")
            env.frame("QS", cid=cid, ev="map", m="2548", res="ok", n="1", p="0", c="1")
            env.frame("QS", cid=cid, ev="map", m="1429", res="empty", n="0", p="0", c="1")
            env.frame("QS", cid=cid, ev="done", why="done", chunks="1", maps="2", titles="1", pend="0")
            env.pump()
            env.settle()
            mgr.close()
            st = mgr.status_view()
            self.assertEqual((st["state"], st["maps_done"], st["titles_received"]), ("done", 2, 1))
            self.assertEqual(json.loads((env.tmp / "data" / "db" / "collected" / "quest_titles_ko.json")
                                        .read_text(encoding="utf-8"))["titles"], {"1001": "강물터 환영"})
            self.assertEqual(env.svc.collect_status()["state"], "done")
            # 질문이 있으면 CP 는 보류 응답
            mgr.submit([1411])
            env.svc.current = object()
            env.frame("CP", cpid=f"{SID}-c2", slot="20", cv="1")
            env.pump()
            env.settle()
            self.assertIn('status = "idle"', ts_.read_slot(env.store.root, 20))
            env.svc.current = None
        finally:
            env.close()

    def test_old_service_ignores_new_kinds(self):
        env = ts_.Env()
        try:
            self.assertIsNone(env.svc.collect)
            env.frame("HELLO", build="1", slots="256", ver="1", caps="wp1", col="1")
            env.frame("CP", cpid=f"{SID}-c1", slot="3", cv="1")
            env.frame("QT", cid="abc", k="1", d="T,1,2,0,x")
            env.frame("QS", cid="abc", ev="done", why="done")
            env.pump()
            env.settle()
            self.assertIn('status = "empty"', ts_.read_slot(env.store.root, 3))      # 응답 안 함, 오류 없음
            self.assertEqual(env.svc.stats["errors"], 0)
            self.assertEqual(env.svc.collect_status()["state"], "off")
            # 구버전 서비스는 KINDS 에 없는 종류의 줄을 파서에서 버린다(= 오류 없이 무시)
            old = [k for k in sv.KINDS if k not in ("CP", "QT", "QS", "PERSONA", "SEL")]   # PERSONA 는 페르소나 계약(docs/11 38절), SEL 은 구독·모델 선택 계약(docs/11 47절)에서 추가
            self.assertEqual(old, ["HELLO", "Q", "GIVEUP", "PUMP", "RESET", "NAMES", "STATE", "RPC", "THREAD"])
        finally:
            env.close()


class DashboardEndpointTest(unittest.TestCase):
    def test_collect_status_endpoint_read_only(self):
        import test_dashboard as td
        env = td.Env()
        try:
            r, body = env.get("/api/collect/status")
            self.assertEqual(r.status, 200)
            self.assertEqual(json.loads(body)["state"], "off")       # 수집이 꺼진 서비스
            mgr = co.CollectManager(env.tmp, say=lambda m: None, db_path=env.tmp / "none.sqlite")
            env.svc.collect = mgr
            mgr.submit([2548])
            r, body = env.get("/api/collect/status")
            d = json.loads(body)
            self.assertEqual((d["state"], d["maps_total"]), ("waiting_hello", 1))
            self.assertNotIn("titles", d)                              # 제목 내용은 내보내지 않는다
            r, _ = env.get("/api/collect/status", method="POST")
            self.assertNotEqual(r.status, 200)                        # 쓰기 API 없음
        finally:
            env.close()


if __name__ == "__main__":
    unittest.main()
