"""서비스 확장 지점(`wask.extensions`, `AskService.add_extension`, `service.EXTENSIONS`) 시험. 개발 도구와 무관한 가짜 확장만 쓴다(게임·claude·네트워크 없음).

python -X utf8 -m unittest test_extensions      (tools/wowf_ask 폴더에서)
"""
import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wask.extensions as extensions  # noqa: E402
import wask.service as sv  # noqa: E402
import test_service as ts_  # noqa: E402

SID = "AbCd1234"


class Fr:
    """프레임 대역(kind, sid, payload 만 쓴다)."""

    def __init__(self, kind, sid=SID, **payload):
        self.kind, self.sid, self.payload = kind, sid, payload


class Ext:
    """호출을 기록하는 가짜 확장. handlers: {종류: 돌려줄 값 또는 예외}"""

    def __init__(self, name="x", handlers=None, status=None, log=None):
        self.name = name
        self.log = log if log is not None else []
        self.ticks = self.closes = 0
        self.frame_handlers = {k: self._make(k, v) for k, v in (handlers or {}).items()}
        if status is not None:
            self.status = lambda: status
        self._status_value = status

    def _make(self, kind, result):
        def handler(fr):
            self.log.append((self.name, kind))
            if isinstance(result, Exception):
                raise result
            return result
        return handler

    def tick(self):
        self.ticks += 1

    def close(self):
        self.closes += 1


def host(errors=None):
    errors = errors if errors is not None else []
    return extensions.ExtensionHost(sv.KINDS, lambda ext, where, exc: errors.append((getattr(ext, "name", "?"), where, type(exc).__name__))), errors


class HostTest(unittest.TestCase):
    def test_empty_host_does_nothing(self):
        h, errs = host()
        self.assertEqual(len(h), 0)
        self.assertFalse(h.handle_frame(Fr("CP")))
        self.assertEqual(h.status(), {})
        h.tick()
        h.close()
        self.assertEqual(errs, [])

    def test_add_rejects_unknown_kinds_and_duplicates(self):
        h, _ = host()
        with self.assertRaises(ValueError):
            h.add(Ext(handlers={"NOPE": True}))
        a = Ext(handlers={"CP": False})
        h.add(a)
        with self.assertRaises(ValueError):
            h.add(a)
        self.assertEqual(len(h), 1)

    def test_the_service_host_rejects_pump_and_takes_the_other_kinds(self):
        """PUMP 는 서비스가 처리기까지 가기 전에 끝낸다(handle_line). 확장이 PUMP 를 받겠다고 하면 오류다."""
        svc = ts_.Env()
        self.addCleanup(svc.close)
        with self.assertRaises(ValueError):
            svc.svc.add_extension(Ext("p", {"PUMP": True}))
        svc.svc.add_extension(Ext("ok", {k: False for k in sv.KINDS if k != "PUMP"}))

    def test_handlers_run_in_registration_order_and_the_first_true_consumes(self):
        log = []
        h, _ = host()
        h.add(Ext("a", {"CP": False}, log=log))
        h.add(Ext("b", {"CP": True}, log=log))
        h.add(Ext("c", {"CP": True}, log=log))
        self.assertTrue(h.handle_frame(Fr("CP")))
        self.assertEqual(log, [("a", "CP"), ("b", "CP")])                      # c 는 불리지 않는다

    def test_nobody_consumes_means_the_service_handler_runs(self):
        h, _ = host()
        h.add(Ext("a", {"NAMES": False}))
        h.add(Ext("b", {"NAMES": None}))
        self.assertFalse(h.handle_frame(Fr("NAMES")))

    def test_only_the_registered_kind_is_dispatched(self):
        log = []
        h, _ = host()
        h.add(Ext("a", {"CP": True}, log=log))
        self.assertFalse(h.handle_frame(Fr("QS")))
        self.assertEqual(log, [])

    def test_hello_is_never_consumed_and_every_extension_gets_it(self):
        log = []
        h, _ = host()
        h.add(Ext("a", {"HELLO": True}, log=log))
        h.add(Ext("b", {"HELLO": True}, log=log))
        self.assertFalse(h.handle_frame(Fr("HELLO")))
        self.assertEqual(log, [("a", "HELLO"), ("b", "HELLO")])

    def test_a_raising_handler_is_counted_and_counts_as_consumed(self):
        log = []
        h, errs = host()
        h.add(Ext("a", {"NAMES": RuntimeError("x")}, log=log))
        h.add(Ext("b", {"NAMES": True}, log=log))
        self.assertTrue(h.handle_frame(Fr("NAMES")))                           # 이름을 학습 경로로 흘리지 않는다
        self.assertEqual(errs, [("a", "NAMES", "RuntimeError")])
        self.assertEqual(log, [("a", "NAMES")])

    def test_a_raising_hello_handler_does_not_block_the_next_one_or_the_service(self):
        log = []
        h, errs = host()
        h.add(Ext("a", {"HELLO": RuntimeError("x")}, log=log))
        h.add(Ext("b", {"HELLO": None}, log=log))
        self.assertFalse(h.handle_frame(Fr("HELLO")))
        self.assertEqual(log, [("a", "HELLO"), ("b", "HELLO")])
        self.assertEqual(errs, [("a", "HELLO", "RuntimeError")])

    def test_handlers_are_looked_up_at_call_time(self):
        """시험이 처리기를 바꿔 끼워도(감시) 등록 때 잡아 둔 사본이 아니라 지금 것이 불린다."""
        h, _ = host()
        e = Ext("a", {"CP": False})
        h.add(e)
        e.frame_handlers["CP"] = lambda fr: True
        self.assertTrue(h.handle_frame(Fr("CP")))

    def test_status_providers_are_merged_in_order(self):
        h, _ = host()
        h.add(Ext("a", status={"one": 1, "shared": "a"}))
        h.add(Ext("n"))                                                        # status 가 없는 확장
        h.add(Ext("b", status={"two": 2, "shared": "b"}))
        self.assertEqual(h.status(), {"one": 1, "shared": "b", "two": 2})

    def test_a_failing_status_provider_is_reported_once_and_skipped(self):
        h, errs = host()
        bad = Ext("bad")
        bad.status = mock.Mock(side_effect=ValueError("x"))
        h.add(bad)
        h.add(Ext("ok", status={"k": 1}))
        for _ in range(3):
            self.assertEqual(h.status(), {"k": 1})
        self.assertEqual(errs, [("bad", "status", "ValueError")])

    def test_tick_and_close_reach_every_extension_and_survive_errors(self):
        h, errs = host()
        a, b = Ext("a"), Ext("b")
        a.tick = mock.Mock(side_effect=RuntimeError("x"))
        a.close = mock.Mock(side_effect=RuntimeError("y"))
        h.add(a)
        h.add(b)
        for _ in range(3):
            h.tick()
        h.close()
        self.assertEqual(b.ticks, 3)
        self.assertEqual(b.closes, 1)
        self.assertEqual(errs, [("a", "tick", "RuntimeError"), ("a", "close", "RuntimeError")])   # tick 은 한 번만 알린다


class ServiceTest(unittest.TestCase):
    """실제 AskService.handle_line 경로에 확장을 붙인다."""

    def setUp(self):
        self.env = ts_.Env()
        self.addCleanup(self.env.close)

    def feed(self, kind, **kw):
        self.env.frame(kind, **kw)
        self.env.pump()
        self.env.settle()

    def test_no_extension_service_is_the_product_service(self):
        e = self.env
        self.assertEqual(len(e.svc.extensions), 0)
        self.assertEqual(e.svc.collect_status(), {"state": "off", "enabled": False})
        self.feed("HELLO", build="99999", slots="256", ver="1", caps="wp1", col="1")
        self.feed("NAMES", g20="대화에서 배운 이름")
        self.assertEqual(e.svc.names.snapshot().get("g:20"), "대화에서 배운 이름")
        self.assertEqual(e.svc.stats["errors"], 0)

    def test_consumed_frame_skips_the_service_handler(self):
        e = self.env
        seen = []
        ext = Ext("x")
        ext.frame_handlers = {"NAMES": lambda fr: seen.append(dict(fr.payload)) or True}
        e.svc.add_extension(ext)
        self.feed("NAMES", g20="가로챈 이름")
        self.assertEqual(seen, [{"g20": "가로챈 이름"}])
        self.assertEqual(e.svc.names.snapshot(), {})                           # 서비스의 학습 경로까지 가지 않았다
        self.assertEqual(e.svc.stats["frames"] - e.svc.stats["pump"], 1)

    def test_unconsumed_frame_reaches_the_service_handler(self):
        e = self.env
        e.svc.add_extension(Ext("x", {"NAMES": False}))
        self.feed("NAMES", g20="대화에서 배운 이름")
        self.assertEqual(e.svc.names.snapshot().get("g:20"), "대화에서 배운 이름")

    def test_extension_sees_cp_before_the_collect_manager(self):
        e = self.env
        called = []
        e.svc.collect = mock.Mock()
        ext = Ext("x")
        ext.frame_handlers = {"CP": lambda fr: called.append(fr.payload["cpid"]) or True}
        e.svc.add_extension(ext)
        self.feed("CP", cpid=f"{SID}-c1", slot="7", cv="1")
        self.assertEqual(called, [f"{SID}-c1"])
        e.svc.collect.on_cp.assert_not_called()
        e.svc.extensions.add(Ext("y", {"QS": False}))
        self.feed("QS", cid="abcd1234", ev="done")
        e.svc.collect.on_qs.assert_called_once()                               # 먹지 않은 QS 는 서비스 쪽으로

    def test_hello_is_handled_by_the_service_even_when_the_extension_says_true(self):
        e = self.env
        ext = Ext("x", {"HELLO": True})
        e.svc.add_extension(ext)
        self.feed("HELLO", build="99999", slots="256", ver="1", caps="wp1", col="1")
        self.assertEqual(ext.log, [("x", "HELLO")])
        self.assertEqual(e.svc.sid, SID)
        self.assertEqual(e.svc.stats["hello"], 1)

    def test_extension_error_is_counted_logged_and_does_not_stop_the_service(self):
        e = self.env
        e.svc.add_extension(Ext("boom", {"NAMES": RuntimeError("bad frame")}))
        self.feed("NAMES", g20="x")
        self.assertEqual(e.svc.stats["errors"], 1)
        self.assertTrue(any("확장 boom NAMES" in m and "RuntimeError" in m for m in e.out), e.out[-3:])
        self.feed("HELLO", build="99999", slots="256", ver="1", caps="wp1", col="1")
        self.assertEqual(e.svc.stats["hello"], 1)

    def test_status_is_merged_into_collect_status(self):
        e = self.env
        e.svc.add_extension(Ext("x", status={"extra": {"n": 1}}))
        st = e.svc.collect_status()
        self.assertEqual(st["extra"], {"n": 1})
        self.assertEqual(st["state"], "off")                                   # 제품의 상태 키는 그대로

    def test_tick_and_close_run_with_the_service_loop(self):
        e = self.env
        ext = Ext("x")
        e.svc.add_extension(ext)
        e.svc.run(max_seconds=0.15)
        self.assertGreaterEqual(ext.ticks, 1)
        self.assertEqual(ext.closes, 1)

    def test_service_does_not_know_what_the_extension_is(self):
        """확장의 속성 이름이 서비스 객체에 새지 않는다(서비스에는 확장 집합 하나만 있다)."""
        self.assertEqual({a for a in vars(self.env.svc) if a in ("npcn", "warm")}, set())


class StartHookTest(unittest.TestCase):
    """`_serve` 가 시작 훅을 부르는 자리와 인자."""

    def run_main(self, *extra):
        calls = []

        def hook(svc, paths, channel, db_path):
            calls.append((svc, paths, channel, db_path))
        with tempfile.TemporaryDirectory() as d, mock.patch.object(sv, "EXTENSIONS", [hook]), contextlib.redirect_stdout(io.StringIO()):
            rc = sv.main(["--fake", "--repo", d, "--game-root", d, "--no-wowdb", "--no-local", "--no-dashboard", "--no-prefetch",
                          "--max-seconds", "0.2", *extra])
        return rc, calls

    def test_hook_gets_service_paths_channel_and_db_path(self):
        rc, calls = self.run_main()
        self.assertEqual(rc, 0)
        self.assertEqual(len(calls), 1)
        svc, paths, channel, db_path = calls[0]
        self.assertIsInstance(svc, sv.AskService)
        self.assertEqual(db_path, paths.db_path)
        self.assertIsNotNone(channel)
        self.assertIs(channel, svc.collect.channel)

    def test_hook_gets_no_channel_without_collection(self):
        rc, calls = self.run_main("--no-collect")
        self.assertEqual(rc, 0)
        self.assertEqual(len(calls), 1)
        self.assertIsNone(calls[0][2])

    def test_hook_can_add_an_extension_that_the_run_loop_drives(self):
        ext = Ext("x")

        def hook(svc, paths, channel, db_path):
            svc.add_extension(ext)
        with tempfile.TemporaryDirectory() as d, mock.patch.object(sv, "EXTENSIONS", [hook]), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(sv.main(["--fake", "--repo", d, "--game-root", d, "--no-wowdb", "--no-local", "--no-dashboard", "--no-prefetch",
                                      "--max-seconds", "0.2"]), 0)
        self.assertGreaterEqual(ext.ticks, 1)
        self.assertEqual(ext.closes, 1)

    def test_default_extension_list_is_empty(self):
        """제품 서비스의 시작 훅은 없다. (wask_dev 의 실행기가 넣는 것은 그 프로세스에서만이다)"""
        import subprocess
        r = subprocess.run([sys.executable, "-B", "-X", "utf8", "-c", "import wask.service as s; print(len(s.EXTENSIONS))"],
                           cwd=str(Path(__file__).resolve().parent), capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.stdout.strip(), "0", r.stderr[-400:])


if __name__ == "__main__":
    unittest.main()
