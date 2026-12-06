"""python -X utf8 -m unittest discover -s tools/wowf_ask -p "test_*.py"   (게임·claude 실행 없음)"""
import json
import re
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wask.claude_runner as cr  # noqa: E402
import wask.service as sv  # noqa: E402
import wask.slots as sl  # noqa: E402

try:
    import lupa  # noqa: F401
    from lupa import LuaRuntime
except ImportError:  # 표준 venv가 아니면 lupa 테스트는 건너뜀
    LuaRuntime = None

SID = "AbCd1234"
QC = "K7R4XQ"   # 질의 ID 스레드 코드(계약 28절): 시험 질의 ID 는 f"{QC}-001" 모양
BASE_Q = {"intent": "hunt", "race": "Human", "faction": "Alliance", "class": "HUNTER", "level": "12", "locale": "koKR"}
SECRET = "비밀질문텍스트XYZ"
ZONE = "엘윈 숲"


def ts():
    t = time.time()
    lt = time.localtime(t)
    return f"{lt.tm_mon}/{lt.tm_mday} {time.strftime('%H:%M:%S', lt)}.{int(t * 1000) % 1000:03d}"


def lua_load(path: Path, key: str):
    lua = LuaRuntime(unpack_returned_tuples=True)
    lua.execute(path.read_bytes().decode("utf-8"))
    t = lua.globals().WowfAskSlotData[key]

    def conv(v):
        if hasattr(v, "items"):
            d = {k: conv(x) for k, x in v.items()}
            if d and all(isinstance(k, int) for k in d):
                return [d[i] for i in sorted(d)]
            return d
        return v
    return conv(t)


def read_slot(root: Path, n: int) -> str:
    return (root / sl.slot_name(n) / "Data.lua").read_text(encoding="utf-8")


class Env:
    """임시 게임/슬롯/캐시 + 서비스."""

    def __init__(self, delay=0.0, fail=None, conf="mid", daily_usd=None, cost=0.0):
        self.tmp = Path(tempfile.mkdtemp(prefix="wowf_ask_test_"))
        self.log_path = self.tmp / "game" / "Logs" / "General.log"
        self.log_path.parent.mkdir(parents=True)
        self.log_path.write_text(f"{ts()}  [N][Console] old session\n", encoding="utf-8")
        self.store = sl.SlotStore(self.tmp / "slots")
        self.store.init()
        self.out: list[str] = []
        self.calls = 0
        fake = sv.make_fake_ask(delay=delay, fail=fail, conf=conf, cost=cost)

        self.qs: list = []

        def counting(q):
            self.calls += 1
            self.qs.append(q)
            return fake(q)
        self.cache = sv.Cache(self.tmp / "cache.json")
        self.costs_path = self.tmp / "costs.jsonl"
        self.svc = sv.AskService(self.tmp / "game", self.store, self.cache, sv.CostLog(self.costs_path),
                                 ask_fn=counting, daily_usd=daily_usd, log=self.out.append)
        self.svc.start()
        self.svc.poll_once()  # 파일 끝에서 시작
        self.seq = 0

    def frame(self, kind, sid=SID, seq=None, **fields):
        if seq is None:
            self.seq += 1
            seq = self.seq
        with open(self.log_path, "ab") as f:
            f.write(f"{ts()}  [N][Lua] {sv.encode_frame(sid, seq, kind, fields)}\n".encode("utf-8"))
        return seq

    def pump(self, n=3, sid=SID):
        for i in range(1, n + 1):
            self.frame("PUMP", sid=sid, n=i, pad="x" * 3900)

    def settle(self):
        self.svc.poll_once()
        self.svc.jobs.join()

    def close(self):
        self.svc.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)


class ParserTest(unittest.TestCase):
    def test_parse_prefix_and_escape(self):
        line = f"{ts()}  [N][Lua] " + sv.encode_frame(SID, 7, "Q", {"qid": f"{QC}-001", "text": "a;b=c|d%e\n한글"})
        fr = sv.parse_frame(line + "\r\n")
        self.assertEqual((fr.sid, fr.seq, fr.kind), (SID, 7, "Q"))
        self.assertEqual(fr.payload["text"], "a;b=c|d%e\n한글")

    def test_pump_and_bad_frames(self):
        fr = sv.parse_frame(f"WFA|1|{SID}|3|PUMP|n=1;pad=xxxx")
        self.assertEqual((fr.kind, fr.payload), ("PUMP", {}))
        for bad in ("no marker", "WFA|1|S|x|Q|a=1", "WFA|1|S|1|NOPE|a=1", "WFA|1|S"):
            self.assertIsNone(sv.parse_frame(bad))

    def test_query_input_meta(self):
        p = {**BASE_Q, "intent": "ask", "text": SECRET, "zone": ZONE, "subzone": "골드샤이어", "mapid": "1429",
             "x": "41.5", "y": "66.1", "xp": "30", "talents": "2", "group": "party", "combat": "0",
             "profs": "약초채집:75,채광:bad,무두질 :1", "quests": "늑대 사냥~~숲의 위협", "bogus": "1"}
        qi = sv.query_input(p)
        self.assertEqual(qi["meta"]["profs"], [["약초채집", "75"], ["채광", "bad"], ["무두질", "1"]])
        self.assertEqual(qi["meta"]["quests"], ["늑대 사냥", "숲의 위협"])
        self.assertNotIn("bogus", qi["meta"])
        q = cr.validate_query(qi)
        self.assertEqual(q["meta"]["profs"], [["약초채집", 75], ["무두질", 1]])  # 잘못된 숙련도는 버림
        self.assertEqual((q["meta"]["mapid"], q["meta"]["x"], q["meta"]["group"]), (1429, 41.5, "party"))
        bad = cr.validate_query(sv.query_input({**BASE_Q, "x": "500", "group": "guild", "xp": "abc"}))
        self.assertEqual(bad["meta"], {})  # 잘못된 메타는 무시, 오류 아님

    def test_query_input_xp_pair(self):
        """v13.5: 프레임의 xpc, xpm 이 메타로 들어가고(문자열 → 정수) 짝이 틀리면 버려진다."""
        ok = cr.validate_query(sv.query_input({**BASE_Q, "xp": "30", "xpc": "300", "xpm": "1000"}))
        self.assertEqual((ok["meta"]["xp"], ok["meta"]["xpc"], ok["meta"]["xpm"]), (30, 300, 1000))
        bad = cr.validate_query(sv.query_input({**BASE_Q, "xpc": "3000", "xpm": "1000"}))
        self.assertEqual(bad["meta"], {})


class SlotTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wowf_ask_slots_"))
        self.store = sl.SlotStore(self.tmp)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_init_idempotent_and_toc(self):
        self.assertEqual(sl.N_SLOTS, 256)
        self.assertEqual(self.store.init(), sl.N_SLOTS * 2)
        self.assertEqual(self.store.init(), 0)
        toc = (self.tmp / "WowfAskSlot256" / "WowfAskSlot256.toc").read_text(encoding="utf-8")
        self.assertEqual(toc, "## Interface: 16001\n## Title: Wask Slot 256\n## Title-koKR: 와스크 슬롯 256\n"
                         "## Notes: Data slot Wask uses to deliver answers. Do not disable.\n"
                         "## Notes-koKR: 와스크가 답을 전달하는 데이터 슬롯입니다. 끄지 마세요.\n"
                         "## IconTexture: Interface\\AddOns\\WowfAsk\\Media\\wask-icon\n"
                         "## Group: 와스크\n## Category: 와스크\n## LoadOnDemand: 1\nData.lua\n")
        self.assertEqual(read_slot(self.tmp, 1),
                         'WowfAskSlotData = WowfAskSlotData or {}\nWowfAskSlotData["001"] = { status = "empty" }\n')

    def test_window_boundary(self):
        self.store.init()
        self.assertEqual(self.store.window(252, 12), [252, 253, 254, 255, 256])
        self.assertEqual(self.store.window(1, 12), list(range(1, 13)))
        self.assertEqual(self.store.window(60, 12), list(range(60, 72)))
        ok, errs = self.store.write_window(252, 12, {"status": "ok", "qid": "q-1", "lines": ["a"]})
        self.assertEqual((ok, errs), ([252, 253, 254, 255, 256], []))
        self.assertIn('qid = "q-1"', read_slot(self.tmp, 256))
        self.assertIn('status = "empty"', read_slot(self.tmp, 251))
        with self.assertRaises(ValueError):
            self.store.window(257, 12)

    def test_missing_folder_continues(self):
        self.store.init()
        shutil.rmtree(self.tmp / "WowfAskSlot003")
        ok, errs = self.store.write_window(1, 5, {"status": "ok", "qid": "q"})
        self.assertEqual(ok, [1, 2, 4, 5])
        self.assertEqual(len(errs), 1)
        self.assertFalse((self.tmp / "WowfAskSlot003").exists())  # 실행 중 새 폴더를 만들지 않는다

    def test_reset(self):
        self.store.init()
        self.store.write_window(1, 12, {"status": "ok", "qid": "q"})
        self.assertEqual(self.store.reset(), 12)
        self.assertIn('status = "empty"', read_slot(self.tmp, 5))

    def test_lua_escape(self):
        s = sl.lua_str('a"b\\c\nd\x01\x7f한글]]')
        self.assertEqual(s, '"a\\"b\\\\c\\nd\\001\\127한글]]"')

    @unittest.skipIf(LuaRuntime is None, "lupa 없음")
    def test_lua_roundtrip_lupa(self):
        self.store.init()
        nasty = ['따옴표 " 와 \\ 백슬래시', "개행\n다음 \t탭 \x01제어", "]] [[ -- 주석아님 %s 1\\0072"]
        rec = {"status": "ok", "qid": "AbCd1234-3", "intent": "ask", "lines": nasty, "src": "wowdb guide",
               "conf": "low", "cached": False, "t": 1796207657, "ms": 12345}
        self.store.write(7, rec)
        got = lua_load(self.tmp / "WowfAskSlot007" / "Data.lua", "007")
        self.assertEqual(got["lines"], nasty)
        self.assertEqual({k: got[k] for k in ("status", "qid", "intent", "src", "conf", "cached", "t", "ms")},
                         {k: rec[k] for k in ("status", "qid", "intent", "src", "conf", "cached", "t", "ms")})
        self.store.reset()
        self.assertEqual(lua_load(self.tmp / "WowfAskSlot007" / "Data.lua", "007"), {"status": "empty"})


class CacheTest(unittest.TestCase):
    def test_ttl(self):
        c = sv.Cache(None)
        now = 1_000_000.0
        c.put("hunt|A|H|C|10-14|", {"lines": ["x"], "conf": "high"}, 10, now=now)
        c.put("ask|A|H|C|10-14||abc", {"lines": ["x"], "conf": "mid"}, 10, now=now)
        c.put("growth|A|H|C|10-14|", {"lines": ["x"], "conf": "low"}, 10, now=now)
        self.assertIsNotNone(c.get("hunt|A|H|C|10-14|", now + 6 * 86400))
        self.assertIsNone(c.get("hunt|A|H|C|10-14|", now + 7 * 86400 + 1))
        self.assertIsNotNone(c.get("ask|A|H|C|10-14||abc", now + 86000))
        self.assertIsNone(c.get("ask|A|H|C|10-14||abc", now + 86401))
        self.assertIsNotNone(c.get("growth|A|H|C|10-14|", now + 3500))
        self.assertIsNone(c.get("growth|A|H|C|10-14|", now + 3601))

    def test_get_checks_sig_and_epoch(self):
        c = sv.Cache(None)
        k = "hunt|A|H|C|10-14|"
        c.put(k, {"lines": ["x"], "conf": "high"}, 1, sig="12|||0||", epoch="e1")
        self.assertIsNotNone(c.get(k, sig="12|||0||", epoch="e1"))
        self.assertIsNone(c.get(k, sig="13|||0||", epoch="e1"))      # 레벨이 다름
        self.assertIsNone(c.get(k, sig="12|||0||", epoch="e2"))      # 지문이 다름
        self.assertEqual(c.stale, 2)
        self.assertIsNotNone(c.get(k))                               # 검사 값을 안 주면 예전처럼 동작

    def test_legacy_entry_without_sig_is_rejected_when_checked(self):
        c = sv.Cache(None)
        k = "growth|A|H|C|25-29|"
        c.put(k, {"lines": ["x"], "conf": "high"}, 1)               # 서명 없는 옛 항목
        self.assertIsNone(c.get(k, sig="25|||0||", epoch="e1"))

    def test_cache_sig_uses_exact_level_and_xp_bucket(self):
        q = lambda **m: cr.validate_query(sv.query_input({**BASE_Q, "level": "25", **m}))  # noqa: E731
        self.assertNotEqual(cr.cache_sig(q()), cr.cache_sig({**q(), "level": 26}))
        self.assertEqual(cr.cache_sig(q(xp="21")), cr.cache_sig(q(xp="24")))
        self.assertNotEqual(cr.cache_sig(q(xp="19")), cr.cache_sig(q(xp="21")))
        self.assertNotEqual(cr.cache_sig(q(talents="0")), cr.cache_sig(q(talents="1")))

    def test_epoch_changes_with_db_file_and_not_otherwise(self):
        with tempfile.TemporaryDirectory() as d:
            repo = Path(d)
            db = repo / "local.sqlite"
            db.write_bytes(b"one")
            a = sv.compute_cache_epoch(repo, db)
            self.assertEqual(a, sv.compute_cache_epoch(repo, db))
            db.write_bytes(b"two!")
            self.assertNotEqual(a, sv.compute_cache_epoch(repo, db))

    def test_cache_key_differs_by_text_and_zone(self):
        k = lambda **kw: cr.cache_key(cr.validate_query(sv.query_input({**BASE_Q, **kw})))  # noqa: E731
        self.assertNotEqual(k(intent="ask", text="질문 하나"), k(intent="ask", text="질문 둘"))
        self.assertEqual(k(intent="ask", text="질문  하나"), k(intent="ask", text="질문 하나"))
        self.assertNotEqual(k(zone=ZONE), k(zone="서부 몰락지대"))
        self.assertNotEqual(k(), k(intent="growth"))
        self.assertEqual(k(level="10"), k(level="14"))


class ServiceTest(unittest.TestCase):
    def test_q_writes_window_then_cache_hit(self):
        e = Env()
        try:
            e.frame("HELLO", build="71139", slots="64", ver="1")
            e.pump()
            e.frame("Q", **BASE_Q, qid=f"{QC}-001", slot="1")
            e.pump()
            e.settle()
            self.assertEqual(e.calls, 1)
            for n in range(1, 13):
                self.assertIn(f'qid = "{QC}-001"', read_slot(e.store.root, n))
            self.assertIn('status = "empty"', read_slot(e.store.root, 13))
            txt = read_slot(e.store.root, 12)
            self.assertIn('status = "ok"', txt)
            self.assertIn("cached = false", txt)
            if LuaRuntime:
                got = lua_load(e.store.root / "WowfAskSlot001" / "Data.lua", "001")
                self.assertEqual(got["intent"], "hunt")
                self.assertTrue(got["lines"][1].endswith('"따옴표" \\ 백슬래시'))
            e.frame("Q", **BASE_Q, qid=f"{QC}-002", slot="13")  # 같은 레벨, 같은 상태 → 캐시
            e.settle()
            self.assertEqual(e.calls, 1)
            self.assertIn("cached = true", read_slot(e.store.root, 24))
            self.assertEqual(e.svc.stats["pump"], 6)
            costs = [json.loads(x) for x in e.costs_path.read_text(encoding="utf-8").splitlines()]
            self.assertEqual([c["cached"] for c in costs], [False, True])
            self.assertTrue(all(SID not in json.dumps(c) for c in costs))
            self.assertEqual(costs[0]["qid"], f"{QC}-001")   # 28절: 비용 기록도 질의 ID 그대로(해시 ID 없음)
        finally:
            e.close()

    def test_cache_is_not_served_for_a_different_level_in_the_same_bracket(self):
        """답변 본문에 현재 레벨이 들어가므로 같은 5레벨 구간이라도 레벨이 다르면 캐시를 쓰지 않는다."""
        e = Env()
        try:
            e.frame("HELLO", build="71139", slots="64", ver="1")
            e.pump()
            e.frame("Q", **BASE_Q, qid=f"{QC}-001", slot="1")
            e.pump()
            e.settle()
            self.assertEqual(e.calls, 1)
            e.frame("Q", **{**BASE_Q, "level": "13"}, qid=f"{QC}-002", slot="13")
            e.settle()
            self.assertEqual(e.calls, 2)
            self.assertIn("cached = false", read_slot(e.store.root, 24))
            self.assertEqual(e.svc.cache.stale, 1)
        finally:
            e.close()

    def test_cache_is_dropped_when_epoch_changes(self):
        """데이터, 프롬프트, 코드 지문이 바뀌면 같은 질문이라도 옛 캐시를 쓰지 않는다."""
        e = Env()
        try:
            e.svc.cache_epoch = "epoch-A"
            e.frame("HELLO", build="71139", slots="64", ver="1")
            e.pump()
            e.frame("Q", **BASE_Q, qid=f"{QC}-001", slot="1")
            e.pump()
            e.settle()
            e.frame("Q", **BASE_Q, qid=f"{QC}-002", slot="13")
            e.settle()
            self.assertEqual(e.calls, 1)                 # 같은 지문: 적중
            e.svc.cache_epoch = "epoch-B"
            e.frame("Q", **BASE_Q, qid=f"{QC}-003", slot="25")
            e.settle()
            self.assertEqual(e.calls, 2)                 # 지문이 달라짐: 새로 생성
            e.frame("Q", **BASE_Q, qid=f"{QC}-004", slot="37")
            e.settle()
            self.assertEqual(e.calls, 2)                 # 새 지문으로 다시 저장됐으므로 적중
        finally:
            e.close()

    def test_dup_seq_dropped(self):
        e = Env()
        try:
            e.frame("Q", **BASE_Q, qid=f"{QC}-001", slot="1", seq=5)
            e.frame("Q", **BASE_Q, qid=f"{QC}-001", slot="1", seq=5)
            e.frame("Q", **BASE_Q, qid="OtherSid-1", slot="20", sid="OtherSid", seq=5)  # 다른 sid는 별개
            e.settle()
            self.assertEqual((e.svc.stats["dup"], e.svc.stats["q"]), (1, 2))
        finally:
            e.close()

    def test_ask_intent_and_no_text_in_logs(self):
        e = Env()
        try:
            e.frame("Q", **{**BASE_Q, "intent": "ask"}, text=SECRET, zone=ZONE, quests="비밀퀘스트~둘",
                    profs="약초채집:75", qid=f"{QC}-001", slot="1")
            e.frame("Q", **{**BASE_Q, "intent": "ask"}, text="", qid=f"{QC}-002", slot="60")  # 빈 질문 → 오류
            e.settle()
            self.assertIn('intent = "ask"', read_slot(e.store.root, 1))
            self.assertIn('status = "error"', read_slot(e.store.root, 60))   # ask 윈도우가 48칸(계약 22)이라 겹치지 않게
            self.assertIn('err = "bad_query"', read_slot(e.store.root, 60))
            logs = "\n".join(e.out)
            costs = e.costs_path.read_text(encoding="utf-8")
            for leak in (SECRET, ZONE, "비밀퀘스트", "약초채집", SID):
                self.assertNotIn(leak, logs)
                self.assertNotIn(leak, costs)
            self.assertIn(f"질문 {len(SECRET)}자", logs)
            rows = [json.loads(x) for x in costs.splitlines()]
            self.assertEqual(sorted((r["intent"], r["has_text"], r["ok"]) for r in rows),
                             [("ask", False, False), ("ask", True, True)])
            self.assertTrue(all("key" not in r and "text" not in r for r in rows))
        finally:
            e.close()

    def test_hello_resets_slots(self):
        e = Env()
        try:
            e.frame("Q", **BASE_Q, qid=f"{QC}-001", slot="1")
            e.settle()
            self.assertIn('status = "ok"', read_slot(e.store.root, 3))
            e.frame("HELLO", sid="NewSid99", build="71139", slots="64")
            e.settle()
            for n in (1, 3, 12, 64):
                self.assertEqual(read_slot(e.store.root, n).count("empty"), 1)
            self.assertEqual(e.svc.sid, "NewSid99")
        finally:
            e.close()

    def test_giveup_keeps_cache_skips_slots(self):
        e = Env(delay=0.4)
        try:
            e.frame("Q", **BASE_Q, qid=f"{QC}-001", slot="1")
            e.svc.poll_once()
            time.sleep(0.1)  # 작업 시작
            e.frame("GIVEUP", qid=f"{QC}-001", reason="cancel")
            e.settle()
            self.assertIn('status = "empty"', read_slot(e.store.root, 1))
            self.assertEqual(e.calls, 1)
            key = cr.cache_key(cr.validate_query(sv.query_input(BASE_Q)))
            self.assertIsNotNone(e.cache.get(key))  # 비용 들인 결과는 캐시에 남음
        finally:
            e.close()

    def test_error_and_daily_budget(self):
        e = Env(fail="timeout", cost=0.05, daily_usd=0.04)
        try:
            e.frame("Q", **BASE_Q, qid=f"{QC}-001", slot="1")
            e.settle()
            self.assertIn('err = "timeout"', read_slot(e.store.root, 1))
            e.frame("Q", **{**BASE_Q, "class": "MAGE"}, qid=f"{QC}-002", slot="13")
            e.settle()
            self.assertIn('err = "daily_budget"', read_slot(e.store.root, 13))
            self.assertEqual(e.calls, 1)
        finally:
            e.close()

    def test_log_recreated(self):
        e = Env()
        try:
            e.frame("Q", **BASE_Q, qid=f"{QC}-001", slot="1")
            e.settle()
            # 클라이언트 재시작: 더 긴 새 파일로 교체
            pad = "".join(f"{ts()}  [N][Console] NEW SESSION {i:03d} {'y' * 50}\n" for i in range(50))
            e.log_path.write_text(pad + f"{ts()}  [N][Lua] "
                                  + sv.encode_frame("Sess2xyz", 1, "Q", {**BASE_Q, "class": "WARRIOR",
                                                                          "qid": "M3NPAD-001", "slot": "30"}) + "\n",
                                  encoding="utf-8")
            e.settle()
            self.assertIn('qid = "M3NPAD-001"', read_slot(e.store.root, 30))
            e.log_path.write_bytes(b"")  # 절단
            e.svc.poll_once()
            e.frame("Q", **{**BASE_Q, "class": "ROGUE"}, qid="M3NPAD-002", slot="45", sid="Sess2xyz", seq=2)
            e.settle()
            self.assertIn('qid = "M3NPAD-002"', read_slot(e.store.root, 45))
            self.assertGreaterEqual(e.svc.tail.resets, 2)
        finally:
            e.close()

    def test_bad_slot_and_qid_ignored(self):
        e = Env()
        try:
            e.frame("Q", **BASE_Q, qid=f"{QC}-001", slot="257")
            e.frame("Q", **BASE_Q, qid="bad qid!", slot="1")
            e.settle()
            self.assertEqual(e.calls, 0)
            self.assertIn('status = "empty"', read_slot(e.store.root, 1))
        finally:
            e.close()


class ConversationTest(unittest.TestCase):
    """계약 11.1(퀘스트·장비) / 12.3(대화 이어가기, RESET)."""

    def ask(self, e, text, sid=SID, **kw):
        e.n = getattr(e, "n", 0) + 1
        e.frame("Q", sid=sid, **{**BASE_Q, "intent": "ask"}, text=text, qid=f"{QC}-{e.n:03d}", slot="1",
                turn=str(e.n), **kw)
        e.settle()
        return e.qs[-1] if e.qs else None

    def test_quest_gear_parsing(self):
        p = {**BASE_Q, "quests": "123,10,1,늑대 사냥~456,12,0,숲의 위협~bad,x,0,제목만~옛제목", "ilvl": "31",
             "items": "2589,3, ,abc,7", "spec": "사격", "turn": "3"}
        q = cr.validate_query(sv.query_input(p))
        qs = q["meta"]["quests"]
        self.assertEqual(qs[0], {"title": "늑대 사냥", "id": 123, "lv": 10, "done": 1})
        self.assertEqual(qs[1], {"title": "숲의 위협", "id": 456, "lv": 12})
        self.assertEqual(qs[2], {"title": "제목만"})      # 잘못된 id/lv는 버리고 제목 유지
        self.assertEqual(qs[3], {"title": "옛제목"})      # 제목만 있는 문자열 형식 호환
        self.assertEqual(q["meta"]["gear"], {"ilvl": 31, "items": [2589, 3, 7]})
        ctx = sv.context_line(q)
        self.assertIn("평균 아이템 레벨 31", ctx)
        self.assertIn("늑대 사냥", ctx)
        self.assertNotIn("gear", cr.validate_query(sv.query_input(BASE_Q))["meta"])

    def test_history_limit_preset_and_cache_skip(self):
        e = Env()
        try:
            e.n = 0
            e.frame("Q", **BASE_Q, qid=f"{QC}-100", slot="1")  # 프리셋: 이력 없이, 그 턴은 이력에 추가
            e.settle()
            self.assertNotIn("history", e.qs[-1])
            q1 = self.ask(e, "첫 질문")
            self.assertEqual(q1["history"][0]["q"], "추천 사냥터")
            self.assertTrue(q1["history"][0]["a"].startswith("[가짜]"))
            for i in range(2, 7):
                last = self.ask(e, f"질문 {i}")
            self.assertEqual(len(last["history"]), 4)                  # 최근 4턴만
            self.assertEqual([h["q"] for h in last["history"]], ["질문 2", "질문 3", "질문 4", "질문 5"])
            self.assertTrue(all(len(h["a"]) <= 400 for h in last["history"]))
            # 이력이 있는 질의는 캐시 조회·저장 생략: 같은 질문을 다시 해도 호출
            calls = e.calls
            self.ask(e, "질문 6")
            self.assertEqual(e.calls, calls + 1)
            self.assertFalse(any("|h" in k for k in e.cache.data))
            # 프리셋은 계속 캐시 사용
            e.frame("Q", **BASE_Q, qid=f"{QC}-101", slot="1")
            e.settle()
            self.assertEqual(e.calls, calls + 1)  # 캐시 적중(호출 없음)
            self.assertTrue(e.svc.get_query("K7R4XQ-101")["cached"])
            self.assertEqual(e.svc.get_query("K7R4XQ-007")["history_turns"], 4)
        finally:
            e.close()

    def test_reset_and_hello_clear_history(self):
        e = Env()
        try:
            e.n = 0
            self.ask(e, "하나")
            self.assertIn("history", self.ask(e, "둘"))
            e.frame("RESET")
            e.svc.poll_once()
            self.assertEqual(e.svc.history_for(SID), [])
            self.assertNotIn("history", self.ask(e, "셋"))
            self.assertTrue(any("대화 이력 초기화" in x for x in e.out))
            self.ask(e, "넷")
            self.assertTrue(e.svc.history_for(SID))
            e.frame("HELLO", sid="NewSid99", build="71139", slots="64")
            e.svc.poll_once()
            self.assertEqual(e.svc.history_for(SID), [])
            self.assertEqual(sv.parse_frame(f"WFA|1|{SID}|9|RESET|").kind, "RESET")
            self.assertEqual(sv.parse_frame(f"WFA|1|{SID}|9|RESET").kind, "RESET")
        finally:
            e.close()

    def test_no_question_or_quest_text_in_logs(self):
        e = Env()
        sub = e.svc.bus.subscribe()
        try:
            e.n = 0
            self.ask(e, SECRET, quests="123,10,0,비밀퀘스트제목", ilvl="31", items="2589", zone=ZONE)
            self.ask(e, SECRET + " 후속", quests="123,10,0,비밀퀘스트제목", zone=ZONE)
            e.frame("RESET")
            e.svc.poll_once()
            logs = "\n".join(e.out) + json.dumps([d for k, d in sub.get_all(0.01) if k == "log"], ensure_ascii=False)
            costs = e.costs_path.read_text(encoding="utf-8")
            for leak in (SECRET, "비밀퀘스트제목", ZONE, SID):
                self.assertNotIn(leak, logs)
                self.assertNotIn(leak, costs)
            self.assertIn("이력 1턴", logs)
            d = e.svc.get_query("K7R4XQ-002")  # 대시보드 상세(메모리 전용)에는 있어도 된다
            self.assertIn("비밀퀘스트제목", d["context"])
        finally:
            e.svc.bus.unsubscribe(sub)
            e.close()


class RepoSlotsTest(unittest.TestCase):
    def test_committed_initial_slots(self):
        root = sl.DEFAULT_ROOT
        if not root.is_dir():
            self.skipTest("dev/WowfAskSlots 없음")
        names = sorted(p.name for p in root.iterdir() if p.is_dir())
        self.assertEqual(names, [sl.slot_name(n) for n in range(1, sl.N_SLOTS + 1)])
        for n in (1, sl.N_SLOTS):
            # 실제 사용 중이면 Data.lua 에 응답이 들어 있다. 구조(슬롯 표 선언)만 확인하고 내용 일치는 보지 않는다.
            text = (root / sl.slot_name(n) / "Data.lua").read_text(encoding="utf-8")
            self.assertIn('WowfAskSlotData = WowfAskSlotData or {}', text)
            self.assertIn('WowfAskSlotData["%03d"] = {' % n, text)
            self.assertTrue(re.search(r"## LoadOnDemand: 1", (root / sl.slot_name(n) / f"{sl.slot_name(n)}.toc")
                                      .read_text(encoding="utf-8")))


if __name__ == "__main__":
    unittest.main()
