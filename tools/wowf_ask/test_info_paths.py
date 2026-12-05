"""설치 탭 경로 필드(ipath, dbpath) 서비스 쪽 시험 (docs/11 40절). 게임·claude·네트워크 없음.
python -X utf8 -m unittest tools.wowf_ask.test_info_paths

경로는 슬롯 파일에만 실리고(로그, 상태 API, 질의 기록, 모델 입력에는 없다), 합성 경로만 쓴다(실제 PC 경로를 시험에 쓰지 않는다).
"""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import collect as co  # noqa: E402
import rpc_bridge  # noqa: E402
import qhistory  # noqa: E402
import service as sv  # noqa: E402
import slots as sl  # noqa: E402
import test_service as ts_  # noqa: E402

FAKE_INSTALL = "C:/fake/wask"
FAKE_DB = "C:/fake/wask/data/db/local.sqlite"
FAKE = {"ipath": FAKE_INSTALL, "dbpath": FAKE_DB}


def ask(e, n=1):
    e.frame("HELLO", build="71139", slots="64", ver="1")
    e.pump()
    e.frame("Q", **ts_.BASE_Q, qid=f"{ts_.QC}-{n:03d}", slot=str(1 + 12 * (n - 1)))
    e.pump()
    e.settle()


class PathsInSlotsTest(unittest.TestCase):
    def test_ok_record_carries_both_paths(self):
        e = ts_.Env()
        try:
            e.svc.info_paths = dict(FAKE)
            ask(e)
            txt = ts_.read_slot(e.store.root, 12)
            self.assertIn('status = "ok"', txt)
            self.assertIn(f'ipath = "{FAKE_INSTALL}"', txt)
            self.assertIn(f'dbpath = "{FAKE_DB}"', txt)
            if ts_.LuaRuntime:
                got = ts_.lua_load(e.store.root / "WowfAskSlot001" / "Data.lua", "001")
                self.assertEqual((got["ipath"], got["dbpath"]), (FAKE_INSTALL, FAKE_DB))
                self.assertEqual(got["intent"], "hunt")   # 기존 필드는 그대로
        finally:
            e.close()

    def test_without_info_paths_old_record_shape(self):
        """info_paths 가 없으면(구버전 호출, 시험) 레코드에 두 필드가 없다 = 구버전 서비스와 같은 모양."""
        e = ts_.Env()
        try:
            ask(e)
            txt = ts_.read_slot(e.store.root, 12)
            self.assertNotIn("ipath", txt)
            self.assertNotIn("dbpath", txt)
        finally:
            e.close()

    def test_db_path_omitted_when_no_local_db(self):
        e = ts_.Env()
        try:
            e.svc.info_paths = {"ipath": FAKE_INSTALL, "dbpath": None}
            ask(e)
            txt = ts_.read_slot(e.store.root, 12)
            self.assertIn("ipath", txt)
            self.assertNotIn("dbpath", txt)
        finally:
            e.close()

    def test_too_long_path_is_omitted_not_truncated(self):
        e = ts_.Env()
        try:
            e.svc.info_paths = {"ipath": "C:/" + "a" * sv.INFO_PATH_MAX, "dbpath": FAKE_DB}
            ask(e)
            txt = ts_.read_slot(e.store.root, 12)
            self.assertNotIn("ipath", txt)
            self.assertIn("dbpath", txt)
        finally:
            e.close()

    def test_limit_is_utf8_bytes_like_the_addon(self):
        """애드온 cleanPath 는 string.len(바이트)로 400 을 자르므로 서비스도 UTF-8 바이트로 센다(한글 경로 3바이트/글자)."""
        e = ts_.Env()
        try:
            ok_path = "C:/" + "가" * 132      # 3 + 396 = 399 바이트
            long_path = "C:/" + "가" * 133    # 3 + 399 = 402 바이트 (글자 수 기준이면 통과해 버린다)
            e.svc.info_paths = {"ipath": long_path, "dbpath": ok_path}
            out = e.svc._paths_echo({"status": "ok", "qid": "x"})
            self.assertNotIn("ipath", out)
            self.assertEqual(out["dbpath"], ok_path)
        finally:
            e.close()

    def test_lone_surrogate_path_does_not_break_slot_write(self):
        e = ts_.Env()
        try:
            e.svc.info_paths = {"ipath": "C:/fake/" + chr(0xD800) + "bad", "dbpath": FAKE_DB}
            ask(e)   # write_window 가 예외 없이 끝나야 한다
            txt = ts_.read_slot(e.store.root, 12)
            self.assertIn('status = "ok"', txt)
            self.assertNotIn("ipath", txt)
            self.assertIn("dbpath", txt)
        finally:
            e.close()

    def test_only_final_and_collect_records_are_decorated(self):
        e = ts_.Env()
        try:
            e.svc.info_paths = dict(FAKE)
            for st in ("ok", "error", "idle", "collect"):
                self.assertIn("ipath", e.svc._paths_echo({"status": st, "qid": "x"}))
            for st in ("part", "empty", "call", "busy"):
                self.assertNotIn("ipath", e.svc._paths_echo({"status": st, "qid": "x"}))
        finally:
            e.close()

    def test_record_stays_within_slot_size_limit(self):
        rec = sl.fit_record(1, {"status": "ok", "qid": "x", "lines": ["가" * 80] * 3, **FAKE})
        self.assertLessEqual(len(sl.render_data(1, rec).encode("utf-8")), sl.DATA_MAX_BYTES)
        self.assertEqual((rec["ipath"], rec["dbpath"]), (FAKE_INSTALL, FAKE_DB))


class PathsStayOnThePcTest(unittest.TestCase):
    """경로는 슬롯 파일 밖으로 나가지 않는다: 상태 API, 서비스 로그, 비용 기록, 질의 기록, 모델 입력."""

    def test_paths_not_in_state_log_costs_or_model_input(self):
        e = ts_.Env()
        try:
            e.svc.info_paths = dict(FAKE)
            ask(e)
            self.assertIn(FAKE_INSTALL, ts_.read_slot(e.store.root, 12))
            blob = json.dumps(e.svc.state(), ensure_ascii=False, default=str)
            self.assertNotIn("fake/wask", blob)
            self.assertNotIn("fake/wask", "\n".join(e.out))
            self.assertNotIn("fake/wask", e.costs_path.read_text(encoding="utf-8"))
            self.assertNotIn("fake/wask", json.dumps(e.qs, ensure_ascii=False, default=str))
        finally:
            e.close()

    def test_paths_not_in_query_records_file(self):
        e = ts_.Env()
        try:
            rec_path = e.tmp / "queries.jsonl"
            e.svc.store = sv.QueryStore(file=qhistory.RecordFile(rec_path))
            e.svc.info_paths = dict(FAKE)
            ask(e)
            self.assertIn(FAKE_INSTALL, ts_.read_slot(e.store.root, 12))
            self.assertTrue(rec_path.is_file() and rec_path.stat().st_size > 0)
            self.assertNotIn("fake/wask", rec_path.read_text(encoding="utf-8"))
        finally:
            e.close()

    def test_info_paths_never_enter_non_slot_modules(self):
        """코드로 확인: ipath/dbpath 는 service.py(슬롯 장식)와 collect/slots 렌더 밖에서 읽지 않는다(대시보드, 질의 기록, 러너, MCP)."""
        here = Path(__file__).resolve().parent
        for name in ("dashboard_server.py", "qhistory.py", "claude_runner.py", "local_mcp.py", "rpc_bridge.py", "memory.py", "retention.py"):
            src = (here / name).read_text(encoding="utf-8")
            self.assertNotIn("ipath", src, name)
            self.assertNotIn("info_paths", src, name)


class CollectReplyTest(unittest.TestCase):
    """제목 수집 확인(CP) 응답 레코드도 같은 장식을 받는다(CollectChannel -> svc.slots.write_window)."""

    def test_cp_reply_has_paths(self):
        e = ts_.Env()
        tmp = Path(tempfile.mkdtemp(prefix="wowf_info_cp_"))
        try:
            e.svc.info_paths = dict(FAKE)
            mgr = co.CollectManager(tmp, channel=rpc_bridge.CollectChannel(None, lambda s, c, r: e.svc.slots.write_window(s, c, r)),
                                    say=lambda m: None, db_path=tmp / "none.sqlite")
            mgr.on_hello(ts_.SID, {"col": 1}, "99999")
            rec = mgr.on_cp(ts_.SID, {"cpid": f"{ts_.SID}-c1", "slot": "5", "cv": "1"})
            self.assertEqual(rec["status"], "idle")
            txt = ts_.read_slot(e.store.root, 5)
            self.assertIn('status = "idle"', txt)
            self.assertIn(f'ipath = "{FAKE_INSTALL}"', txt)
            self.assertIn(f'dbpath = "{FAKE_DB}"', txt)
            self.assertNotIn("fake/wask", json.dumps(mgr.status_view(), default=str))
            mgr.close()
        finally:
            e.close()
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
