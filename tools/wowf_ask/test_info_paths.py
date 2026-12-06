"""서비스가 슬롯 레코드에 설치 경로와 DB 경로(ipath, dbpath)를 싣지 않는 것을 확인하는 시험 (docs/11 42.3절). 게임·claude·네트워크 없음.
python -X utf8 -m unittest tools.wowf_ask.test_info_paths

경로에는 Windows 사용자 이름이 들어갈 수 있다. 예전 서비스(41.5절)는 슬롯 레코드에 두 필드를 실었고 지금은 싣지 않는다.
합성 경로만 쓴다(실제 PC 경로를 시험에 쓰지 않는다).
"""
import inspect
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wask.collect as co  # noqa: E402
import wask.rpc_bridge as rpc_bridge  # noqa: E402
import wask.service as sv  # noqa: E402
import test_service as ts_  # noqa: E402

FAKE_INSTALL = "C:/fake/wask"
FAKE_DB = "C:/fake/wask/data/db/local.sqlite"
HERE = Path(__file__).resolve().parent


def ask(e, n=1):
    e.frame("HELLO", build="71139", slots="64", ver="1")
    e.pump()
    e.frame("Q", **ts_.BASE_Q, qid=f"{ts_.QC}-{n:03d}", slot=str(1 + 12 * (n - 1)))
    e.pump()
    e.settle()


class NoPathsInSlotsTest(unittest.TestCase):
    def test_service_has_no_path_option(self):
        """AskService 는 경로를 받는 인자도, 경로 필드를 만드는 코드도 갖지 않는다."""
        self.assertNotIn("info_paths", inspect.signature(sv.AskService.__init__).parameters)
        self.assertFalse(hasattr(sv, "INFO_PATH_MAX"))
        for path in sorted(HERE.glob("*.py")):
            if path.name.startswith("test_"):
                continue
            src = path.read_text(encoding="utf-8")
            self.assertNotIn("ipath", src, path.name)
            self.assertNotIn("dbpath", src, path.name)
            self.assertNotIn("info_paths", src, path.name)

    def test_ok_record_has_no_paths(self):
        e = ts_.Env()
        try:
            ask(e)
            txt = ts_.read_slot(e.store.root, 12)
            self.assertIn('status = "ok"', txt)
            self.assertNotIn("ipath", txt)
            self.assertNotIn("dbpath", txt)
            self.assertNotIn(str(sv.REPO.resolve()).replace("\\", "/"), txt.replace("\\", "/"))
        finally:
            e.close()

    def test_leftover_info_paths_attribute_is_ignored(self):
        """예전 호출부가 info_paths 속성을 붙여도 슬롯 레코드에는 실리지 않는다."""
        e = ts_.Env()
        try:
            e.svc.info_paths = {"ipath": FAKE_INSTALL, "dbpath": FAKE_DB}
            ask(e)
            txt = ts_.read_slot(e.store.root, 12)
            self.assertIn('status = "ok"', txt)
            self.assertNotIn("fake/wask", txt)
            for st in ("ok", "error", "idle", "collect"):
                out = e.svc._decorate({"status": st, "qid": "x"})
                self.assertNotIn("ipath", out)
                self.assertNotIn("dbpath", out)
        finally:
            e.close()


class CollectReplyTest(unittest.TestCase):
    """제목 수집 확인(CP) 응답 레코드에도 경로가 없다(CollectChannel -> svc.slots.write_window)."""

    def test_cp_reply_has_no_paths(self):
        e = ts_.Env()
        tmp = Path(tempfile.mkdtemp(prefix="wowf_info_cp_"))
        try:
            e.svc.info_paths = {"ipath": FAKE_INSTALL, "dbpath": FAKE_DB}
            mgr = co.CollectManager(tmp, channel=rpc_bridge.CollectChannel(None, lambda s, c, r: e.svc.slots.write_window(s, c, r)),
                                    say=lambda m: None, db_path=tmp / "none.sqlite")
            mgr.on_hello(ts_.SID, {"col": 1}, "99999")
            rec = mgr.on_cp(ts_.SID, {"cpid": f"{ts_.SID}-c1", "slot": "5", "cv": "1"})
            self.assertEqual(rec["status"], "idle")
            txt = ts_.read_slot(e.store.root, 5)
            self.assertIn('status = "idle"', txt)
            self.assertNotIn("ipath", txt)
            self.assertNotIn("dbpath", txt)
            mgr.close()
        finally:
            e.close()
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
