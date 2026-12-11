"""계약 43 NPC 한국어 이름 수집 백엔드 시험 (게임·claude·네트워크 없음).
python -X utf8 -m unittest test_npc_names      (tools/wowf_ask_dev 폴더에서)
"""
import json
import re
import shutil
import sqlite3
import sys
import tempfile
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
import test_service as ts_  # noqa: E402

SID = "AbCd1234"
CW = nn.CW


class FakeChannel:
    def __init__(self, busy=False):
        self.busy, self.sent = busy, []

    def question_active(self):
        return self.busy

    def reply(self, slot, record):
        self.sent.append((slot, record))
        return [slot, slot + 1, slot + 2]


def make_db(path: Path, n_plain: int = 0) -> None:
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT)")
    con.execute("CREATE TABLE npcs(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, ko_source TEXT)")
    con.execute("CREATE TABLE quests(id INTEGER PRIMARY KEY, starter_kind TEXT, starter_id INTEGER, ender_kind TEXT, ender_id INTEGER)")
    con.execute("CREATE TABLE locations(kind TEXT, id INTEGER, role TEXT)")
    rows = [(10, None), (20, None), (30, "이름 있음"), (40, None), (50, ""), (60, None), (70, None)]
    rows += [(1000 + i, None) for i in range(n_plain)]
    con.executemany("INSERT INTO npcs(id, name_ko) VALUES(?,?)", rows)
    con.executemany("INSERT INTO quests VALUES(?,?,?,?,?)", [(1, "npc", 60, "npc", 40), (2, "object", 10, "npc", 30)])
    con.execute("INSERT INTO locations VALUES('npc', 20, 'spawn')")
    con.commit()
    con.close()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wowf_npcn_"))
        self.db = self.tmp / "data" / "db" / "local.sqlite"
        self.db.parent.mkdir(parents=True)
        make_db(self.db)
        self.out = []
        self.ch = FakeChannel()
        self.c = nn.NpcNameCollector(self.tmp, channel=self.ch, say=self.out.append, db_path=self.db, clock=lambda: 1796400000)
        self.c.on_hello(SID)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def cp(self, n=1, **extra):
        return self.c.on_cp(SID, {"cpid": f"{SID}-c{n}", "slot": str(n), "cv": "1", **extra})

    def side(self):
        return CW.read_sidecar(self.c.sidecar)["names"]


class TargetsTest(Base):
    def test_order_quest_then_location_then_rest(self):
        self.assertEqual(nn.default_npc_ids(self.db), [40, 60, 20, 10, 50, 70])   # 30 은 이름 있음, 50 은 빈 문자열
        self.assertEqual(nn.default_npc_ids(self.db, have={"60": 1}, failed=[10]), [40, 20, 50, 70])
        self.assertIsNone(nn.default_npc_ids(self.tmp / "none.sqlite"))   # DB 없음은 대상 0 과 구분


class FlowTest(Base):
    def test_no_nn_no_answer(self):
        self.assertIsNone(self.cp())
        self.assertIsNone(self.cp(nn="0"))
        self.assertEqual(self.ch.sent, [])
        self.assertIsNone(self.c.on_cp("Other999", {"cpid": "Other999-c1", "slot": "1", "nn": "1"}))   # 다른 세션

    def test_batch_names_and_failures(self):
        rec = self.cp(nn="1")
        self.assertEqual((rec["status"], rec["kind"], rec["ids"], rec["more"], rec["left"]), ("collect", "npc_names", [40, 60, 20, 10, 50, 70], 0, 0))
        self.assertTrue(re.fullmatch(r"[0-9a-f]{8}", rec["cid"]))
        self.assertNotIn("maps", rec)
        cid = rec["cid"]
        coll = self.c.on_names(SID, {"nc": cid, "g40": "퀘스트 주는 이", "g60": "알 수 없음", "g20": "가" * 41, "g999": "목록 밖"})
        self.assertTrue(coll)
        self.assertFalse(self.c.on_names(SID, {"g70": "대화에서 배운 이름"}))       # 일반 NAMES: 이름 사전도 갱신하라는 뜻
        self.assertTrue(self.c.on_qs(SID, {"cid": cid, "ev": "done", "why": "done", "names": "4", "fail": "2", "fr": "1"}))
        side = self.side()
        self.assertEqual({k: v["name"] for k, v in side.items()}, {"40": "퀘스트 주는 이", "999": "목록 밖", "70": "대화에서 배운 이름"})
        self.assertTrue(all(v["src"] == "addon-tooltip" and v["seen"] for v in side.values()))
        st = self.c.status_view()
        self.assertEqual((st["names_rejected"], st["names_added"], st["state"]), (2, 3, "idle"))
        self.assertEqual(sorted(self.c.st["failed_ids"]), [10, 20, 50, 60])    # 끝까지 돌았는데 이름 없음(거부된 60·20 포함)
        rec = self.cp(2, nn="1")
        self.assertEqual((rec["status"], rec.get("nnd")), ("idle", 1))         # 남은 대상 없음
        self.assertFalse(any("퀘스트 주는 이" in m or "목록 밖" in m for m in self.out), self.out)

    def test_batches_of_500_and_question_priority(self):
        make_db(self.tmp / "big.sqlite", n_plain=1200)
        c = nn.NpcNameCollector(self.tmp, channel=self.ch, say=self.out.append, db_path=self.tmp / "big.sqlite")
        c.on_hello(SID)
        self.ch.busy = True
        rec = c.on_cp(SID, {"cpid": f"{SID}-c1", "slot": "1", "nn": "1"})
        self.assertEqual((rec["status"], rec["again"]), ("idle", 30))           # 질문이 우선
        self.ch.busy = False
        rec = c.on_cp(SID, {"cpid": f"{SID}-c2", "slot": "2", "nn": "1"})
        self.assertEqual((len(rec["ids"]), rec["more"], rec["left"]), (500, 1, 706))
        self.assertLess(len(json.dumps(rec)), 24 * 1024)

    def test_interrupted_batch_is_requeued_not_failed(self):
        for why in ("off", "limit", "pause_limit", "error", "nosend", "locale", "api"):
            self.c.queue = None
            self.c.st["failed_ids"] = []
            rec = self.cp(nn="1")
            self.c.on_names(SID, {"nc": rec["cid"], "g40": "퀘스트 주는 이"})
            self.c.on_qs(SID, {"cid": rec["cid"], "ev": "done", "why": why, "fr": "1"})
            self.assertEqual(self.c.st["failed_ids"], [], why)
            self.assertEqual(self.c.queue[:5], [60, 20, 10, 50, 70], why)        # 이름이 온 40 만 빠지고 앞으로 되돌림
            if why == "off":
                self.assertIn("/wask npc stop", self.c.st["last_error"])

    def test_missing_frames_requeue(self):
        rec = self.cp(nn="1")
        self.c.on_names(SID, {"nc": rec["cid"], "g40": "퀘스트 주는 이"})
        self.c.on_qs(SID, {"cid": rec["cid"], "ev": "done", "why": "done", "fr": "3"})   # 3개 보냈는데 1개만 옴
        self.assertEqual(self.c.st["failed_ids"], [])
        self.assertEqual(self.c.st["frames_missing"], 2)
        self.assertEqual(self.c.queue, [60, 20, 10, 50, 70])

    def test_reload_and_lost_done(self):
        rec = self.cp(nn="1")
        self.c.on_names(SID, {"nc": rec["cid"], "g40": "퀘스트 주는 이"})
        self.c.on_hello("NewSid01")                                             # /reload: 남은 id 는 큐 앞으로
        self.assertIsNone(self.c.inflight)
        self.assertEqual(self.c.queue, [60, 20, 10, 50, 70])
        rec = self.c.on_cp("NewSid01", {"cpid": "NewSid01-c1", "slot": "1", "nn": "1"})
        self.assertEqual(rec["ids"], [60, 20, 10, 50, 70])
        rec2 = self.c.on_cp("NewSid01", {"cpid": "NewSid01-c2", "slot": "2", "nn": "1"})   # done 을 잃은 채 다음 CP
        self.assertEqual(rec2["ids"], [60, 20, 10, 50, 70])
        self.assertEqual(self.c.st["failed_ids"], [])

    def test_qs_of_other_cid_is_not_ours(self):
        self.assertFalse(self.c.on_qs(SID, {"cid": "deadbeef", "ev": "done", "why": "done"}))
        self.cp(nn="1")
        self.assertFalse(self.c.on_qs(SID, {"cid": "deadbeef", "ev": "done", "why": "done"}))

    def test_bad_keys_and_values(self):
        rec = self.cp(nn="1")
        self.c.on_names(SID, {"nc": rec["cid"], "g12345678901": "긴 키", "g0": "영", "g-5": "음수", "gx": "글자",
                              "g40": "줄\n바꿈", "g60": 7, "s116": "기술"})
        self.c.close()
        self.assertEqual(self.side(), {})
        self.assertFalse(self.c.on_names(SID, {"nc": "bad cid!", "g40": "이름"}))   # nc 형식이 틀리면 수집 프레임이 아니다

    def test_broken_sidecar_keeps_pending(self):
        self.c.sidecar.parent.mkdir(parents=True, exist_ok=True)
        self.c.sidecar.write_text("{broken", encoding="utf-8")
        self.c.on_names(SID, {"g40": "퀘스트 주는 이"})
        self.c.close()
        self.assertEqual(self.c.sidecar.read_text(encoding="utf-8"), "{broken")   # 덮어쓰지 않는다
        self.assertEqual(self.c.pending, {40: "퀘스트 주는 이"})
        self.assertIn("사이드카 쓰기 실패", self.c.st["last_error"])

    def test_import_names_ko(self):
        r = self.c.import_names_ko({"g:221471": "야전 지휘관 팔란다르", "m:1429": "엘윈 숲", "s:116": "서리 화살", "g:7": "Guard"})
        self.assertEqual((r["added"], r["rejected"]), (1, 1))
        self.assertEqual(list(self.side()), ["221471"])

    def test_reset_failed(self):
        rec = self.cp(nn="1")
        self.c.on_qs(SID, {"cid": rec["cid"], "ev": "done", "why": "done", "fr": "0"})
        self.assertEqual(len(self.c.st["failed_ids"]), 6)
        self.assertEqual(nn.reset_failed(self.c.status_path), 6)
        c2 = nn.NpcNameCollector(self.tmp, channel=self.ch, say=self.out.append, db_path=self.db)   # 서비스 다시 시작
        c2.on_hello(SID)
        self.assertEqual(c2.on_cp(SID, {"cpid": f"{SID}-c9", "slot": "9", "nn": "1"})["ids"], [40, 60, 20, 10, 50, 70])
        self.assertEqual(nn.reset_failed(self.tmp / "none.json"), 0)

    def test_status_file_has_no_names(self):
        rec = self.cp(nn="1")
        self.c.on_names(SID, {"nc": rec["cid"], "g40": "퀘스트 주는 이"})
        self.c.on_qs(SID, {"cid": rec["cid"], "ev": "done", "why": "done", "fr": "1"})
        txt = self.c.status_path.read_text(encoding="utf-8")
        self.assertNotIn("퀘스트 주는 이", txt)
        self.assertEqual(json.loads(txt)["ids_left"], 0)


class ReviewFixTest(Base):
    """독립 검수 지적(2026-12-05) 회귀: 건너뜀은 실패가 아님, 이름 사전 옮기기는 추가만, DB 오류는 끝남이 아님, 길이·id 상한."""

    def test_skipped_ids_are_not_failed(self):
        c = nn.NpcNameCollector(self.tmp, channel=self.ch, say=self.out.append, db_path=self.db)   # 새 수집기(재현 조건)
        c.on_hello(SID)
        rec = c.on_cp(SID, {"cpid": f"{SID}-c1", "slot": "1", "nn": "1"})
        self.assertEqual(rec["ids"], [40, 60, 20, 10, 50, 70])
        c.on_qs(SID, {"cid": rec["cid"], "ev": "done", "why": "done", "names": "0", "fail": "0", "skip": "6", "fr": "0"})
        self.assertEqual(c.st["failed_ids"], [])                               # 건너뛴 id 는 실패로 기록하지 않는다
        self.assertEqual(c.status_view()["ids_skipped"], 6)
        rec = c.on_cp(SID, {"cpid": f"{SID}-c2", "slot": "2", "nn": "1"})
        self.assertNotEqual(rec["status"], "collect")                          # 같은 세션에는 다시 주지 않는다(또 건너뛴다)
        c.on_hello(SID)                                                        # 리로드·재접속 뒤에는 다시 준다
        rec = c.on_cp(SID, {"cpid": f"{SID}-c3", "slot": "3", "nn": "1"})
        self.assertEqual(sorted(rec["ids"]), [10, 20, 40, 50, 60, 70])
        self.assertEqual(c.status_view()["ids_skipped"], 0)

    def test_skip_with_some_names_and_real_failures(self):
        rec = self.cp(nn="1")
        self.c.on_names(SID, {"nc": rec["cid"], "g40": "퀘스트 주는 이"})
        self.c.on_qs(SID, {"cid": rec["cid"], "ev": "done", "why": "done", "names": "1", "fail": "3", "skip": "2", "fr": "1"})
        self.assertEqual(self.c.st["failed_ids"], [])
        self.assertEqual(sorted(self.c.skipped), [10, 20, 50, 60, 70])

    def test_import_names_ko_adds_only(self):
        CW.merge_addon(self.c.sidecar, {10: "새이름"}, "2026-12-05")
        r = self.c.import_names_ko({"g:10": "옛이름", "g:11": "다른 엔피씨", "g:12": "가" * 30, "s:5": "기술"})
        self.assertEqual((r["added"], r["changed"], r["kept"], r["rejected"]), (1, 0, 1, 1))   # 30자는 잘린 값일 수 있어 거부
        side = self.side()
        self.assertEqual((side["10"]["name"], side["11"]["name"]), ("새이름", "다른 엔피씨"))

    def test_learning_vs_collection_length(self):
        rec = self.cp(nn="1")
        self.c.on_names(SID, {"nc": rec["cid"], "g40": "가" * 39})              # 수집 프레임: 40자까지
        self.c.on_names(SID, {"g60": "나" * 30})                                # 학습 프레임: 30자는 잘렸을 수 있다
        self.c.on_names(SID, {"g20": "다" * 29})
        self.c.close()
        side = self.side()
        self.assertEqual(sorted(side), ["20", "40"])

    def test_id_cap(self):
        rec = self.cp(nn="1")
        self.c.on_names(SID, {"nc": rec["cid"], "g4294967296": "너무 큰 아이디", "g100000000": "범위 밖", "g99999999": "범위 끝"})
        self.c.close()
        self.assertEqual(sorted(self.side()), ["99999999"])
        r = CW.merge_addon(self.c.sidecar, {4294967296: "큰 수", "9999999999": "열 자리", 100000000: "범위 밖"}, "2026-12-05")
        self.assertEqual((r["added"], r["rejected"], r["reject_reasons"]), (0, 3, {"id": 3}))

    def test_db_error_is_not_done(self):
        missing = self.tmp / "nope" / "local.sqlite"
        c = nn.NpcNameCollector(self.tmp, channel=self.ch, say=self.out.append, db_path=missing)
        c.on_hello(SID)
        rec = c.on_cp(SID, {"cpid": f"{SID}-c1", "slot": "1", "nn": "1"})
        self.assertEqual(rec["status"], "idle")
        self.assertNotIn("nnd", rec)                                           # 끝남이 아니다(애드온이 수집을 끄지 않는다)
        self.assertGreaterEqual(rec["again"], 10)                              # 애드온이 다시 묻는 범위(10~3600)
        self.assertIn("DB", c.status_view()["last_error"])
        st = json.loads(c.status_path.read_text(encoding="utf-8"))
        self.assertIn("DB", st["last_error"])
        missing.parent.mkdir(parents=True)
        make_db(missing)
        rec = c.on_cp(SID, {"cpid": f"{SID}-c2", "slot": "2", "nn": "1"})
        self.assertEqual(rec["status"], "collect")                             # DB 가 생기면 다음 CP 에서 시작
        bad = self.tmp / "bad.sqlite"
        bad.write_bytes(b"not a database" * 100)
        c2 = nn.NpcNameCollector(self.tmp, channel=self.ch, say=self.out.append, db_path=bad)
        c2.on_hello(SID)
        rec = c2.on_cp(SID, {"cpid": f"{SID}-c3", "slot": "3", "nn": "1"})
        self.assertEqual((rec["status"], "nnd" in rec), ("idle", False))      # SQLite 오류도 같다


class ServiceTest(unittest.TestCase):
    def setUp(self):
        self.env = ts_.Env()
        e = self.env
        self.db = e.tmp / "data" / "db" / "local.sqlite"
        self.db.parent.mkdir(parents=True)
        make_db(self.db)
        ch = rpc_bridge.CollectChannel(None, lambda s, c, r: e.store.write_window(s, c, r), e.svc.collect_busy)
        e.svc.collect = co.CollectManager(e.tmp, channel=ch, say=e.out.append, db_path=self.db)
        self.npcn = nn.NpcNameCollector(e.tmp, channel=ch, say=e.out.append, db_path=self.db)
        e.svc.add_extension(ext_mod.DevExtension(npcn=self.npcn))      # 서비스에는 확장으로 붙는다(실제 handle_line 경로)

    def tearDown(self):
        self.env.close()

    def test_end_to_end(self):
        e = self.env
        e.frame("HELLO", build="99999", slots="256", ver="1", caps="wp1", col="1")
        e.frame("CP", cpid=f"{SID}-c1", slot="7", cv="1", nn="1")
        e.pump()
        e.settle()
        txt = ts_.read_slot(e.store.root, 7)
        self.assertIn('kind = "npc_names"', txt)
        self.assertIn("ids = { 40, 60, 20, 10, 50, 70 }", txt)
        cid = re.search(r'cid = "([0-9a-f]{8})"', txt).group(1)
        e.frame("NAMES", nc=cid, g40="퀘스트 주는 이", g60="두번째 이름", g10="|cffff0000색깔|r")   # 색 코드는 거부
        e.frame("NAMES", g20="대화에서 배운 이름", s116="서리 화살")              # 일반 학습 프레임
        e.frame("QS", cid=cid, ev="done", why="done", names="2", fail="4", fr="1")
        e.pump()
        e.settle()
        self.npcn.close()
        names = e.svc.names.snapshot()
        self.assertEqual(names, {"g:20": "대화에서 배운 이름", "s:116": "서리 화살"})   # 수집 프레임은 이름 사전에 넣지 않는다
        side = CW.read_sidecar(self.npcn.sidecar)["names"]
        self.assertEqual({k: v["name"] for k, v in side.items()}, {"40": "퀘스트 주는 이", "60": "두번째 이름", "20": "대화에서 배운 이름"})
        self.assertEqual(e.svc.collect_status()["npc_names"]["names_added"], 3)
        self.assertFalse(any("퀘스트 주는 이" in m for m in e.out))
        # DB 반영(build --npc-names-apply 와 같은 함수): ko_source 가 addon-tooltip@날짜
        r = CW.apply(self.db, None, log=lambda *_: None)
        self.assertEqual(r["filled_by_source"]["addon-tooltip"], 3)

    def test_qc0_cp_never_gets_quest_record(self):
        e = self.env
        e.svc.collect.submit([2548])
        e.frame("HELLO", build="99999", slots="256", ver="1", caps="wp1", col="1")
        self.npcn.queue = []
        e.frame("CP", cpid=f"{SID}-c1", slot="9", cv="1", nn="1", qc="0")
        e.pump()
        e.settle()
        txt = ts_.read_slot(e.store.root, 9)
        self.assertIn('status = "idle"', txt)
        self.assertIn("nnd = 1", txt)
        e.frame("CP", cpid=f"{SID}-c2", slot="20", cv="1", qc="0")              # 제목 수집 꺼짐 + NPC 도 아님: 응답 없음
        e.pump()
        e.settle()
        self.assertIn('status = "empty"', ts_.read_slot(e.store.root, 20))
        self.assertEqual(e.svc.collect.queue, [2548])                           # 제목 요청은 그대로 남는다


class DevSwitchTest(unittest.TestCase):
    """개발 실행기가 스위치다. 확장을 붙이지 않은 서비스(= `python -m wask serve`)는 이 기능의 부수 효과가 하나도 없다. 두 곳(서비스, 수집기)을 따로 시험한다."""

    def setUp(self):
        self.env = ts_.Env()
        e = self.env
        self.db = e.tmp / "data" / "db" / "local.sqlite"
        self.db.parent.mkdir(parents=True)
        make_db(self.db)
        self.ch = rpc_bridge.CollectChannel(None, lambda s, c, r: e.store.write_window(s, c, r), e.svc.collect_busy)
        e.svc.collect = co.CollectManager(e.tmp, channel=self.ch, say=e.out.append, db_path=self.db)
        e.svc.names.update({"g:77": "옛 이름 사전 엔피씨"})
        self.sidecar = CW.sidecar_path_for(self.db)
        self.status = e.tmp / "data" / "ask" / "collect" / "npc_names_status.json"

    def tearDown(self):
        self.env.close()

    def test_no_env_switch_in_the_dev_package(self):
        """환경 변수 스위치는 없다: 수집기는 enabled 인자(기본 켜짐)로만 끄고, 모듈에 스위치 판정 함수가 없다."""
        self.assertFalse(hasattr(nn, "dev_mode"))
        self.assertFalse(hasattr(nn, "DEV_ENV"))
        self.assertTrue(nn.NpcNameCollector(self.env.tmp, channel=FakeChannel(), say=lambda m: None, db_path=self.db).enabled)

    def test_attach_without_channel_does_nothing(self):
        e = self.env
        with mock.patch.object(nn.NpcNameCollector, "import_names_ko") as imp:
            self.assertIsNone(ext_mod.attach(e.svc, e.tmp, None, self.db))
            imp.assert_not_called()
        self.assertEqual(len(e.svc.extensions), 0)
        self.assertFalse(self.sidecar.exists())     # 이름 사전 이관 없음

    def test_attach_on(self):
        e = self.env
        ext = ext_mod.attach(e.svc, e.tmp, self.ch, self.db)
        self.assertIsNotNone(ext)
        self.assertEqual(len(e.svc.extensions), 1)
        self.assertEqual(ext.names_import["added"], 1)
        self.assertEqual(CW.read_sidecar(self.sidecar)["names"]["77"]["name"], "옛 이름 사전 엔피씨")
        self.assertIn("npc_names", e.svc.collect_status())

    def _run(self, nn_field: bool):
        e = self.env
        e.frame("HELLO", build="99999", slots="256", ver="1", caps="wp1", col="1")
        extra = {"nn": "1"} if nn_field else {}
        e.frame("CP", cpid=f"{SID}-c1", slot="7", cv="1", **extra)
        e.frame("NAMES", g20="대화에서 배운 이름")
        e.pump()
        e.settle()
        return ts_.read_slot(e.store.root, 7)

    def test_service_without_extension_ignores_nn_and_learning(self):
        e = self.env
        txt = self._run(nn_field=True)
        self.assertNotIn("npc_names", txt)
        self.assertNotIn("nnd", txt)
        self.assertEqual(e.svc.names.snapshot().get("g:20"), "대화에서 배운 이름")   # 일반 학습(이름 사전)은 그대로
        self.assertFalse(self.sidecar.exists())                                     # 사이드카 쓰기 없음
        self.assertFalse(self.status.exists())
        self.assertNotIn("npc_names", e.svc.collect_status())

    def test_service_without_extension_response_same_as_without_nn(self):
        a = self._run(nn_field=True)
        self.env.close()
        self.setUp()
        b = self._run(nn_field=False)
        strip = lambda t: re.sub(r"\b(t|cid|ts|at) = [^,\n}]+", "", t)
        self.assertEqual(strip(a), strip(b))

    def test_collector_gate_off(self):
        """확장 없이 만든 수집기도 enabled=False 면 아무것도 하지 않는다."""
        c = nn.NpcNameCollector(self.env.tmp, channel=FakeChannel(), say=lambda m: None, db_path=self.db, enabled=False)
        self.assertFalse(c.enabled)
        c.on_hello(SID)
        self.assertIsNone(c.on_cp(SID, {"cpid": f"{SID}-c1", "slot": "1", "cv": "1", "nn": "1"}))
        self.assertFalse(c.on_names(SID, {"nc": "abcd1234", "g40": "이름"}))
        self.assertFalse(c.on_names(SID, {"g40": "이름"}))
        self.assertEqual(c.pending, {})
        self.assertEqual(c.import_names_ko({"g:40": "이름"})["added"], 0)
        self.assertFalse(c.on_qs(SID, {"cid": "abcd1234", "ev": "done"}))
        c.tick(1e9)
        c.close()
        self.assertFalse(self.sidecar.exists())
        self.assertFalse(self.status.exists())


class InstallIsolationTest(unittest.TestCase):
    """설치 스크립트와 설치 안내는 개발 전용 애드온(dev/WowAskDevTools)을 연결하지도 언급하지도 않는다."""
    REPO = Path(__file__).resolve().parent.parent.parent

    def test_install_scripts_skip_dev_addon(self):
        for rel in ("tools/wowf_ask/install.ps1", "tools/wowf_ask/uninstall.ps1", "tools/site/install_steps.json"):
            txt = (self.REPO / rel).read_text(encoding="utf-8")
            self.assertNotIn("WowAskDevTools", txt, rel)
        txt = (self.REPO / "tools/wowf_ask/install.ps1").read_text(encoding="utf-8")
        names = set(re.findall(r"@\('([A-Za-z]+)'", txt))
        self.assertEqual(names, set())                                 # 이름을 직접 나열하지 않고 tools/addon_deploy.py 가 WowAsk-dev 와 슬롯만 놓는다
        self.assertIn("addon_deploy.py", txt)
        self.assertNotIn("Get-ChildItem", txt)                         # dev 아래를 훑어 연결하지 않는다


if __name__ == "__main__":
    unittest.main()
