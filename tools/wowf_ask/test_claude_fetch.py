"""공식 claude 받기(docs/36g 5.3): `wask.connect.claude_fetch`·`install_api`·찾기 순서·자식 환경.

실제 배포 서버에는 한 번도 접속하지 않는다. 받기는 127.0.0.1 의 가짜 HTTP 서버로만 하고, 표(`RELEASES`)는 시험 값으로 바꿔 끼운다.
사용자의 claude 설치·로그인·`~/.claude` 를 건드리지 않는다(서명 시험은 이 PC 의 python.exe 와 임시 파일만 읽는다).

python -X utf8 -m unittest test_claude_fetch   (tools/wowf_ask 폴더에서)
"""
import os as _os_agy
_os_agy.environ.setdefault("WASK_ENABLE_AGY", "1")   # agy 경로는 기본 꺼짐(routes.OPT_IN). 시험은 켠 상태에서 돈다
import hashlib
import json
import os
import shutil
import socket
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from wask import wask_paths  # noqa: E402
from wask.connect import child_env, claude_fetch as cf, cli_locate, install_api  # noqa: E402

WIN = os.name == "nt"
TMP_ROOT = Path(tempfile.gettempdir())
PAYLOAD = bytes((i * 31 + 7) % 251 for i in range(200_003))
SHA = hashlib.sha256(PAYLOAD).hexdigest()
REL = cf.Release("9.9.9", "win32-x64", SHA, len(PAYLOAD))
PLAT_PATH = f"/rel/{REL.version}/{REL.platform}/{cf.EXE_NAME}"


# ---------------------------------------------------------------- 가짜 배포 서버
class FakeServer:
    """모드: normal, wrong_bytes, too_long, short_close, cut_once, ignore_range, r416, notfound, redirect_same, redirect_other, slow."""

    def __init__(self):
        self.mode = "normal"
        self.requests = []
        self.cut_done = False
        outer = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def do_GET(self):
                outer.requests.append((self.path, self.headers.get("Range"), self.headers.get("User-Agent")))
                mode, path = outer.mode, self.path
                if mode == "redirect_same" and not path.startswith("/moved"):
                    return self._redirect(f"http://127.0.0.1:{outer.port}/moved{path}")
                if mode == "redirect_other":
                    return self._redirect(f"http://localhost:{outer.port}{path}")
                if path.startswith("/moved"):
                    path = path[len("/moved"):]
                if path != PLAT_PATH or mode == "notfound":
                    return self._plain(404)
                body = PAYLOAD
                if mode == "wrong_bytes":
                    body = PAYLOAD[:-1] + bytes([(PAYLOAD[-1] + 1) % 256])
                elif mode == "too_long":
                    body = PAYLOAD + b"x" * 50_000
                rng = self.headers.get("Range")
                if rng and mode == "r416":
                    return self._plain(416)
                start = 0
                if rng and mode == "wrong_range":           # 206 인데 요청한 곳이 아닌 처음부터 준다
                    self.send_response(206)
                    self.send_header("Content-Range", f"bytes 0-{len(body) - 1}/{len(body)}")
                elif rng and mode not in ("ignore_range",):
                    start = int(rng.split("=")[1].split("-")[0])
                    self.send_response(206)
                    self.send_header("Content-Range", f"bytes {start}-{len(body) - 1}/{len(body)}")
                else:
                    self.send_response(200)
                part = body[start:]
                if mode == "short_close":
                    self.send_header("Connection", "close")
                    self.end_headers()
                    self.wfile.write(part[: len(part) // 2])
                    self.close_connection = True
                    return
                self.send_header("Content-Length", str(len(part)))
                self.end_headers()
                if mode == "cut_once" and not outer.cut_done:
                    outer.cut_done = True
                    self.wfile.write(part[: len(part) // 2])
                    self.wfile.flush()
                    self.connection.shutdown(socket.SHUT_RDWR)
                    self.close_connection = True
                    return
                if mode == "slow":
                    for i in range(0, len(part), 4096):
                        try:
                            self.wfile.write(part[i:i + 4096])
                            self.wfile.flush()
                        except OSError:
                            return
                        time.sleep(0.05)
                    return
                self.wfile.write(part)

            def _redirect(self, loc):
                self.send_response(302)
                self.send_header("Location", loc)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def _plain(self, code):
                self.send_response(code)
                self.send_header("Content-Length", "0")
                self.end_headers()

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    @property
    def base(self):
        return f"http://127.0.0.1:{self.port}/rel"

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


SERVER = None


def setUpModule():
    global SERVER
    SERVER = FakeServer()
    unittest.addModuleCleanup(SERVER.close)


def free_disk(n):
    return lambda _p: SimpleNamespace(total=n * 10, used=n * 9, free=n)


class Base(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="wask_cf_", dir=TMP_ROOT)) / "claude"
        self.addCleanup(shutil.rmtree, self.root.parent, True)
        SERVER.mode, SERVER.requests[:], SERVER.cut_done = "normal", [], False
        p = mock.patch.object(cf, "RELEASES", (REL,))
        p.start()
        self.addCleanup(p.stop)

    def fetcher(self, **kw):
        kw.setdefault("base_url", SERVER.base)
        kw.setdefault("timeout", 3.0)
        kw.setdefault("chunk", 8192)
        kw.setdefault("sleep", lambda s: None)
        return cf.Fetcher(self.root, REL, **kw)

    def assertFails(self, code, f, cancel=None):
        with self.assertRaises(cf.FetchError) as cm:
            f.run(cancel)
        self.assertEqual(cm.exception.code, code)
        self.assertTrue(cm.exception.message)
        return cm.exception


# ---------------------------------------------------------------- 받기·검증
class FetchTest(Base):
    def test_normal_download_installs_and_points_current(self):
        seen = []
        exe = self.fetcher().run(None, lambda got, total: seen.append((got, total)))
        self.assertEqual(exe.read_bytes(), PAYLOAD)
        self.assertEqual(cf.current_exe(self.root), exe)
        self.assertEqual(cf.current_release(self.root), REL)
        cur = (self.root / cf.CURRENT_FILE).read_text("ascii")
        self.assertRegex(cur, rf"^{SHA}/[0-9a-f]{{32}}$")
        self.assertEqual(exe, self.root / SHA / cur.split("/")[1] / "claude.exe")
        self.assertEqual(seen[-1], (REL.size, REL.size))
        self.assertTrue(all(a <= b for (a, _), (b, _) in zip(seen, seen[1:])))
        self.assertFalse(list(self.root.glob("*.part")))
        path, rng, ua = SERVER.requests[0]
        self.assertEqual(path, PLAT_PATH)
        self.assertIsNone(rng)
        self.assertEqual(ua, cf.USER_AGENT)          # 사용자 이름·경로 없는 일반 이름

    def test_url_is_fixed_shape(self):
        self.assertEqual(cf.url_for(REL), f"https://downloads.claude.ai/claude-code-releases/9.9.9/win32-x64/claude.exe")
        self.assertEqual(cf.BASE_URL, "https://downloads.claude.ai/claude-code-releases")

    def test_hash_mismatch_discards_and_keeps_current(self):
        SERVER.mode = "wrong_bytes"
        self.assertFails("hash_mismatch", self.fetcher())
        self.assertFalse((self.root / cf.CURRENT_FILE).exists())
        self.assertFalse(list(self.root.glob("*.part")))
        self.assertFalse([p for p in self.root.iterdir() if p.is_dir()])

    def test_too_long_aborts_as_soon_as_over_size(self):
        SERVER.mode = "too_long"
        seen = []
        with self.assertRaises(cf.FetchError) as cm:
            self.fetcher().run(None, lambda got, total: seen.append(got))
        self.assertEqual(cm.exception.code, "size_mismatch")
        self.assertLessEqual(max(seen), REL.size)               # 크기를 넘는 순간 멈춘다(넘은 바이트를 쓰지 않는다)
        self.assertFalse(list(self.root.glob("*.part")))
        self.assertIsNone(cf.current_exe(self.root))

    def test_short_body_is_size_mismatch(self):
        SERVER.mode = "short_close"
        self.assertFails("size_mismatch", self.fetcher())
        self.assertIsNone(cf.current_exe(self.root))

    def test_cut_connection_keeps_part_and_resumes_with_range(self):
        SERVER.mode = "cut_once"
        self.assertFails("offline", self.fetcher())
        part = self.root / f"{SHA}.part"
        have = part.stat().st_size
        self.assertTrue(0 < have < REL.size)
        exe = self.fetcher().run()
        self.assertEqual(exe.read_bytes(), PAYLOAD)
        self.assertEqual(SERVER.requests[-1][1], f"bytes={have}-")

    def test_server_ignoring_range_restarts_from_zero(self):
        part = self.root / f"{SHA}.part"
        self.root.mkdir(parents=True)
        part.write_bytes(b"\0" * 1000)               # 틀린 앞부분: 200 이면 버리고 처음부터 쓴다
        SERVER.mode = "ignore_range"
        exe = self.fetcher().run()
        self.assertEqual(exe.read_bytes(), PAYLOAD)
        self.assertEqual(SERVER.requests[0][1], "bytes=1000-")

    def test_206_with_wrong_start_restarts_from_zero(self):
        self.root.mkdir(parents=True)
        (self.root / f"{SHA}.part").write_bytes(PAYLOAD[:1000])
        SERVER.mode = "wrong_range"
        exe = self.fetcher().run()
        self.assertEqual(exe.read_bytes(), PAYLOAD)
        self.assertEqual([r[1] for r in SERVER.requests], ["bytes=1000-", None])

    def test_416_restarts_once_from_zero(self):
        self.root.mkdir(parents=True)
        (self.root / f"{SHA}.part").write_bytes(b"\0" * 10)
        SERVER.mode = "r416"
        exe = self.fetcher().run()
        self.assertEqual(exe.read_bytes(), PAYLOAD)
        self.assertEqual([r[1] for r in SERVER.requests], ["bytes=10-", None])

    def test_oversized_part_is_dropped(self):
        self.root.mkdir(parents=True)
        (self.root / f"{SHA}.part").write_bytes(b"\0" * (REL.size + 5))
        self.fetcher().run()
        self.assertIsNone(SERVER.requests[0][1])

    def test_404_is_http_error(self):
        SERVER.mode = "notfound"
        self.assertFails("http_error", self.fetcher())

    def test_redirect_to_other_origin_is_refused(self):
        SERVER.mode = "redirect_other"
        self.assertFails("redirect_refused", self.fetcher())
        self.assertEqual(len(SERVER.requests), 1)

    def test_redirect_to_same_origin_is_followed(self):
        SERVER.mode = "redirect_same"
        self.assertEqual(self.fetcher().run().read_bytes(), PAYLOAD)

    def test_offline_when_nothing_listens(self):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        self.assertFails("offline", self.fetcher(base_url=f"http://127.0.0.1:{port}/rel"))

    def test_disk_full_before_any_request(self):
        f = self.fetcher(disk_usage=free_disk(int(REL.size * 1.1)))
        self.assertFails("disk_full", f)
        self.assertEqual(SERVER.requests, [])
        self.fetcher(disk_usage=free_disk(int(REL.size * 1.25))).run()      # 1.2 배 이상이면 받는다

    def test_disk_check_counts_existing_part(self):
        self.root.mkdir(parents=True)
        (self.root / f"{SHA}.part").write_bytes(PAYLOAD[:150_000])
        self.fetcher(disk_usage=free_disk(int(REL.size * 1.2) - 140_000)).run()

    def test_slow_download_cancel(self):
        SERVER.mode = "slow"
        ev = threading.Event()
        seen = []

        def progress(got, total):
            seen.append(got)
            if got > 20_000:
                ev.set()
        t0 = time.monotonic()
        with self.assertRaises(cf.FetchError) as cm:
            self.fetcher(chunk=4096).run(ev, progress)
        self.assertEqual(cm.exception.code, "cancelled")
        self.assertLess(time.monotonic() - t0, 5)
        self.assertFalse(list(self.root.glob("*.part")))         # 취소는 받은 부분을 지운다
        self.assertIsNone(cf.current_exe(self.root))

    def test_cancel_before_start(self):
        ev = threading.Event()
        ev.set()
        self.assertFails("cancelled", self.fetcher(), ev)

    def test_signature_flag(self):
        f = self.fetcher(verify_signature=True, signature_check=lambda p: False)
        self.assertFails("signature_invalid", f)
        self.assertFalse(list(self.root.glob("*.part")))
        seen = []
        exe = self.fetcher(verify_signature=True, signature_check=lambda p: seen.append(Path(p).name) or True).run()
        self.assertEqual(seen, [f"{SHA}.part"])
        self.assertTrue(exe.is_file())
        self.fetcher(verify_signature=False, signature_check=lambda p: self.fail("꺼져 있으면 부르지 않는다")).run()


# ---------------------------------------------------------------- 설치 구조
class InstallTest(Base):
    def test_failure_while_switching_current_keeps_old(self):
        old = self.fetcher().run()
        before = (self.root / cf.CURRENT_FILE).read_bytes()
        real = os.replace

        def flaky(a, b):
            if Path(b).name == cf.CURRENT_FILE:
                raise OSError(5, "denied")
            return real(a, b)
        with mock.patch.object(cf.os, "replace", flaky):
            self.assertFails("install_failed", self.fetcher())
        self.assertEqual((self.root / cf.CURRENT_FILE).read_bytes(), before)
        self.assertEqual(cf.current_exe(self.root), old)
        self.assertEqual(len(list((self.root / SHA).iterdir())), 1)       # 새 uuid 폴더는 지웠다
        self.assertFalse(list(self.root.glob("CURRENT.*.tmp")))

    def test_move_retries_permission_error(self):
        real, n = os.replace, []

        def locked(a, b):
            if Path(b).name == cf.EXE_NAME and len(n) < 2:
                n.append(1)
                raise PermissionError(32, "in use")
            return real(a, b)
        with mock.patch.object(cf.os, "replace", locked):
            exe = self.fetcher().run()
        self.assertEqual(len(n), 2)
        self.assertEqual(cf.current_exe(self.root), exe)

    def test_reinstall_cleans_previous_folders(self):
        first = self.fetcher().run()
        (self.root / ("a" * 64)).mkdir()
        (self.root / ("b" * 64 + ".part")).write_bytes(b"x")
        second = self.fetcher().run()
        self.assertNotEqual(first.parent, second.parent)
        self.assertFalse(first.parent.exists())
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), sorted([cf.CURRENT_FILE, SHA]))

    def test_current_validation(self):
        exe = self.fetcher().run()
        cur = self.root / cf.CURRENT_FILE
        good = cur.read_text("ascii")
        uid = good.split("/")[1]
        for bad in ("", "x", f"{SHA}/../../x", f"{SHA}\\{uid}", f"{'c' * 64}/{uid}", f"{SHA.upper()}/{uid}", f"{SHA}/{uid}/claude.exe"):
            cur.write_text(bad, "ascii")
            self.assertIsNone(cf.current_exe(self.root), bad)
        cur.write_text(good + "\n", "ascii")
        self.assertEqual(cf.current_exe(self.root), exe)
        with open(exe, "ab") as f:
            f.write(b"!")
        self.assertIsNone(cf.current_exe(self.root))                 # 크기가 다르면 쓰지 않는다
        self.assertIsNone(cf.current_exe(None))
        self.assertIsNone(cf.current_exe(self.root / "none"))

    def test_unknown_sha_in_current_is_ignored_after_table_change(self):
        self.fetcher().run()
        with mock.patch.object(cf, "RELEASES", ()):
            self.assertIsNone(cf.current_exe(self.root))


# ---------------------------------------------------------------- 표·경로·플랫폼
class TableTest(unittest.TestCase):
    def test_table_values(self):
        r = cf.release_for("win32-x64")
        self.assertEqual((r.version, r.sha256, r.size),
                         ("2.1.337", "22c67de30d21ccd540329b9c81d045f023338be79ebfbce700be8656bae44a9a", 381_035_680))
        for rel in cf.RELEASES:
            self.assertRegex(rel.sha256, r"^[0-9a-f]{64}$")
            self.assertGreater(rel.size, 0)

    def test_table_versions_within_locator_range(self):
        for rel in cf.RELEASES:
            v = cli_locate.parse_version(rel.version)
            self.assertGreaterEqual(v, cli_locate.CLAUDE.min_version)
            self.assertLessEqual(v, cli_locate.CLAUDE.tested_max, "표의 버전을 올리면 tested_max 도 올린다")

    def test_platform_key(self):
        self.assertEqual(cf.platform_key("win32", "AMD64"), "win32-x64")
        for plat, mach in (("win32", "ARM64"), ("darwin", "arm64"), ("linux", "x86_64"), ("win32", "x86")):
            self.assertIsNone(cf.platform_key(plat, mach))
        self.assertIsNone(cf.release_for(None))
        self.assertIsNone(cf.release_for("darwin-arm64"))

    def test_runtime_root(self):
        self.assertEqual(wask_paths.claude_runtime_root({"LOCALAPPDATA": r"C:\L"}, "win32"), Path(r"C:\L") / "wask-runtime" / "claude")
        self.assertEqual(wask_paths.claude_runtime_root({"WASK_CLAUDE_RUNTIME_DIR": r"D:\x", "LOCALAPPDATA": r"C:\L"}, "win32"), Path(r"D:\x"))
        self.assertIsNone(wask_paths.claude_runtime_root({}, "win32"))
        self.assertIsNone(wask_paths.claude_runtime_root({"LOCALAPPDATA": "/x"}, "darwin"))

    def test_locate_current_uses_given_env_only(self):
        self.assertIsNone(cf.locate_current({}))


# ---------------------------------------------------------------- 찾기 순서
class LocateOrderTest(Base):
    def setUp(self):
        super().setUp()
        self.exe = str(self.fetcher().run())
        self.env = {"PATH": "P", "USERPROFILE": "H", "WASK_CLAUDE_RUNTIME_DIR": str(self.root)}

    def loc(self, files=(), which=None, custom=None, fetched=cf.locate_current):
        return cli_locate.CliLocator(cli_locate.CLAUDE, environ=self.env, custom=custom, which=which or (lambda n, path=None: None),
                                     is_file=lambda p: p in files or os.path.isfile(p) and p == self.exe, fetched=fetched)

    def test_fetched_used_when_nothing_installed(self):
        got = self.loc().find()
        self.assertEqual((got.argv, got.source), ((self.exe,), "fetched"))
        self.assertTrue(got.query_ok)

    def test_user_exe_on_path_wins(self):
        got = self.loc(which=lambda n, path=None: r"C:\u\claude.exe" if n == "claude.exe" else None).find()
        self.assertEqual(got.source, "path")

    def test_user_exe_in_known_dir_wins(self):
        known = os.path.join("H", ".local", "bin", "claude.exe")
        self.assertEqual(self.loc(files=(known,)).find().source, "known")

    def test_fetched_beats_wrapper_only_install(self):
        got = self.loc(which=lambda n, path=None: r"C:\npm\claude.cmd" if n == "claude" else None).find()
        self.assertEqual(got.source, "fetched")

    def test_custom_path_is_exclusive(self):
        self.assertIsNone(self.loc(custom=r"C:\nope\claude.exe").find())

    def test_no_fetched_hook_means_no_lookup(self):
        self.assertIsNone(self.loc(fetched=None).find())

    def test_build_auth_context_wires_fetched(self):
        from wask.connect import spawn
        ctx = spawn.build_auth_context(environ=self.env)
        self.assertEqual(ctx.locate.find().source, "fetched")


# ---------------------------------------------------------------- 자식 환경
class ChildEnvAutoupdateTest(unittest.TestCase):
    def test_claude_children_always_disable_autoupdater(self):
        env = child_env.build({"PATH": "p", "disable_autoupdater": "0"}, cli="claude").env
        self.assertEqual(env, {"PATH": "p", "DISABLE_AUTOUPDATER": "1"})
        env = child_env.build({"PATH": "p"}, cli="claude", extra={"DISABLE_AUTOUPDATER": "0"}).env
        self.assertEqual(env["DISABLE_AUTOUPDATER"], "1")
        on = child_env.build({"PATH": "p", "FOO": "1"}, cli="claude", allowlist=True).env
        self.assertEqual(on, {"PATH": "p", "DISABLE_AUTOUPDATER": "1"})

    def test_other_clis_untouched(self):
        for cli in (None, "codex", "agy"):
            self.assertNotIn("DISABLE_AUTOUPDATER", child_env.build({"PATH": "p"}, cli=cli).env)


# ---------------------------------------------------------------- 서명(Windows)
@unittest.skipUnless(WIN, "Windows 전용")
class SignatureTest(unittest.TestCase):
    def test_unsigned_file_is_invalid(self):
        d = Path(tempfile.mkdtemp(prefix="wask_sig_", dir=TMP_ROOT))
        self.addCleanup(shutil.rmtree, d, True)
        p = d / "claude.exe"
        p.write_bytes(b"MZ" + b"\0" * 1000)
        self.assertEqual(cf.authenticode_signer(p), (False, None))
        self.assertFalse(cf.signature_ok(p))
        self.assertEqual(cf.authenticode_signer(d / "missing.exe"), (False, None))

    def test_valid_signature_with_other_signer_is_rejected(self):
        valid, name = cf.authenticode_signer(sys.executable)
        if not valid or not name:
            self.skipTest("이 python.exe 에 내장 서명이 없다")
        self.assertNotEqual(name, cf.SIGNER)
        self.assertFalse(cf.signature_ok(sys.executable))
        self.assertTrue(cf.signature_ok(sys.executable, signer=name))


# ---------------------------------------------------------------- 작업 관리
class ManagerTest(Base):
    def mgr(self, **kw):
        kw.setdefault("fetcher_factory", lambda root, rel: self.fetcher())
        return cf.FetchManager(lambda: self.root, plat="win32-x64", **kw)

    def wait(self, m, jid, states=("done", "failed", "cancelled")):
        for _ in range(400):
            v = m.get(jid)
            if v["state"] in states:
                return v
            time.sleep(0.02)
        self.fail("작업이 끝나지 않았다")

    def test_info_and_done_calls_on_done(self):
        calls = []
        m = self.mgr(on_done=lambda: calls.append(1))
        info = m.info()
        self.assertEqual((info["supported"], info["version"], info["size"], info["fetched"], info["job"]), (True, "9.9.9", REL.size, None, None))
        job = m.start("9.9.9")
        self.assertRegex(job["id"], r"^[0-9a-f]{16}$")
        v = self.wait(m, job["id"])
        self.assertEqual((v["state"], v["received"], v["total"]), ("done", REL.size, REL.size))
        self.assertEqual(calls, [1])
        self.assertEqual(m.info()["fetched"], "9.9.9")

    def test_failure_reason_is_reported(self):
        SERVER.mode = "wrong_bytes"
        m = self.mgr(on_done=lambda: self.fail("실패면 부르지 않는다"))
        v = self.wait(m, m.start("9.9.9")["id"])
        self.assertEqual((v["state"], v["reason"]), ("failed", "hash_mismatch"))
        self.assertIn("해시", v["message"])

    def test_cancel(self):
        SERVER.mode = "slow"
        m = self.mgr()
        jid = m.start("9.9.9")["id"]
        time.sleep(0.2)
        self.assertEqual(m.cancel(jid)["id"], jid)
        v = self.wait(m, jid)
        self.assertEqual((v["state"], v["reason"]), ("cancelled", "cancelled"))
        self.assertIsNone(m.cancel("0" * 16))
        self.assertIsNone(m.get("0" * 16))

    def test_refusals(self):
        with self.assertRaises(ValueError):
            self.mgr().start("1.0.0")
        with self.assertRaises(LookupError):
            self.mgr(installed_fn=lambda: True).start("9.9.9")
        with self.assertRaises(cf.FetchError) as cm:
            cf.FetchManager(lambda: self.root, plat="darwin-arm64").start("9.9.9")
        self.assertEqual(cm.exception.code, "unsupported_platform")
        self.assertFalse(cf.FetchManager(lambda: self.root, plat="darwin-arm64").info()["supported"])
        with self.assertRaises(cf.FetchError) as cm:
            cf.FetchManager(lambda: None, plat="win32-x64").start("9.9.9")
        self.assertEqual(cm.exception.code, "no_root")
        SERVER.mode = "slow"
        m = self.mgr()
        jid = m.start("9.9.9")["id"]
        with self.assertRaises(RuntimeError):
            m.start("9.9.9")
        m.cancel(jid)
        self.wait(m, jid)


# ---------------------------------------------------------------- HTTP API(쓰기 가드·감사)
class InstallApiTest(Base):
    @classmethod
    def setUpClass(cls):
        import test_connect_api as tca
        import test_connect as tc
        tc.install_spawn_guard()
        cls.addClassCleanup(tc.remove_spawn_guard)
        cls.e = tca.Env()
        cls.addClassCleanup(cls.e.close)

    def setUp(self):
        super().setUp()
        self.e.reset()
        self.e.srv.claude_fetch = cf.FetchManager(lambda: self.root, plat="win32-x64", fetcher_factory=lambda root, rel: self.fetcher())
        self.addCleanup(setattr, self.e.srv, "claude_fetch", None)

    def start(self, body=None, **hdr):
        import wask.write_guard as wg
        self.e.srv.guard.limiter = wg.RateLimiter(time.monotonic)       # 시작 경로의 속도 제한(2회/60초)은 test_rate_limit 이 본다
        return self.e.post(install_api.BASE, {"consent": True, "version": "9.9.9"} if body is None else body, **hdr)

    def test_info(self):
        st, out = self.e.get(install_api.BASE)
        self.assertEqual(st, 200)
        self.assertEqual((out["supported"], out["version"], out["size"], out["job"]), (True, "9.9.9", REL.size, None))
        self.assertNotIn(str(self.root), json.dumps(out))

    def test_consent_required(self):
        for body in ({"version": "9.9.9"}, {"consent": False, "version": "9.9.9"}, {"consent": "true", "version": "9.9.9"}):
            st, out = self.start(body)
            self.assertEqual((st, out["error"]), (422, "consent_required"), body)
        st, out = self.start({"consent": True})
        self.assertEqual((st, out["error"]), (422, "invalid"))
        st, out = self.start({"consent": True, "version": "9.9.9", "url": "http://x"})
        self.assertEqual((st, out["error"]), (422, "invalid"))
        self.assertEqual(SERVER.requests, [])

    def test_write_guard_applies(self):
        for over, code in (({"X-Wowf-Token": None}, "bad_token"), ({"Origin": "http://evil.example"}, "forbidden_origin"),
                           ({"Sec-Fetch-Site": "cross-site"}, "forbidden_fetch_site")):
            st, out = self.start(**over)
            self.assertEqual(st, 403, over)
        self.assertEqual(SERVER.requests, [])
        rows = [r for r in self.e.audit_rows() if r["action"] == "provider_install"]
        self.assertEqual(sorted(r["result"] for r in rows), ["bad_token", "forbidden_fetch_site", "forbidden_origin"])

    def test_flow_progress_done_and_audit(self):
        st, out = self.start()
        self.assertEqual(st, 202)
        jid = out["id"]
        for _ in range(400):
            st, v = self.e.get(f"{install_api.BASE}/{jid}")
            if v.get("state") == "done":
                break
            time.sleep(0.02)
        self.assertEqual((st, v["state"], v["received"]), (200, "done", REL.size))
        rows = [r for r in self.e.audit_rows() if r["action"] == "provider_install"]
        self.assertEqual([(r["result"], r["provider"]) for r in rows], [("ok", "claude.cli")])
        st, out = self.e.get(f"{install_api.BASE}/{'0' * 16}")
        self.assertEqual(st, 404)

    def test_cancel_route(self):
        SERVER.mode = "slow"
        jid = self.start()[1]["id"]
        st, out = self.e.post(f"{install_api.BASE}/{jid}/cancel", {})
        self.assertEqual(st, 200)
        st, out = self.e.post(f"{install_api.BASE}/{jid}/cancel", {"x": 1})
        self.assertEqual((st, out["error"]), (422, "invalid"))
        st, out = self.e.post(f"{install_api.BASE}/{'0' * 16}/cancel", {})
        self.assertEqual((st, out["error"]), (404, "not_found"))
        for _ in range(400):
            if self.e.get(f"{install_api.BASE}/{jid}")[1]["state"] == "cancelled":
                break
            time.sleep(0.02)
        self.assertEqual(self.e.get(f"{install_api.BASE}/{jid}")[1]["state"], "cancelled")
        rows = [r["action"] for r in self.e.audit_rows()]
        self.assertIn("provider_install_cancel", rows)

    def test_other_routes_and_methods(self):
        st, _ = self.e.post("/api/providers/codex.cli/install", {"consent": True, "version": "9.9.9"})
        self.assertEqual(st, 405)
        st, _ = self.e.get(f"{install_api.BASE}?x=1")
        self.assertEqual(st, 404)
        self.assertEqual(install_api.write_route(install_api.BASE, "GET"), None)
        self.assertEqual(install_api.methods_for(install_api.BASE), ["POST"])
        self.assertFalse(install_api.reads(f"{install_api.BASE}/{'a' * 16}/cancel"))

    def test_rate_limit(self):
        self.e.srv.claude_fetch.installed_fn = lambda: True
        codes = [self.e.post(install_api.BASE, {"consent": True, "version": "9.9.9"})[0] for _ in range(3)]
        self.assertEqual(codes, [409, 409, 429])

    def test_already_installed_refused(self):
        self.e.srv.claude_fetch.installed_fn = lambda: True
        st, out = self.start()
        self.assertEqual((st, out["error"]), (409, "already_installed"))
        st, out = self.start({"consent": True, "version": "1.2.3"})
        self.assertEqual((st, out["error"]), (409, "version_mismatch"))

    def test_lazy_manager_uses_runtime_env(self):
        self.e.srv.claude_fetch = None
        mgr = install_api.manager(self.e.srv)
        self.assertIs(install_api.manager(self.e.srv), mgr)
        self.assertIsNone(mgr.root_fn())                # 시험 런타임의 환경은 비어 있다: 실제 %LOCALAPPDATA% 를 보지 않는다
        self.assertFalse(mgr.installed_fn())


# ---------------------------------------------------------------- 화면(providers.js)
class FetchViewTest(unittest.TestCase):
    """providers.js 의 `@pure-start fetchview` 를 node 로 실행하고, 호출 자리·문구를 문자열로 본다(node 가 없으면 순수 함수 시험은 건너뜀)."""

    @classmethod
    def setUpClass(cls):
        import re
        cls.js = (HERE / "dashboard" / "providers.js").read_text(encoding="utf-8")
        cls.block = re.search(r"// @pure-start fetchview[^\n]*\n(.*?)// @pure-end fetchview", cls.js, re.S).group(1)

    def test_fetch_view(self):
        import subprocess
        node = shutil.which("node")
        if not node:
            self.skipTest("node 없음")
        body = """
          const info = { supported: true, version: '2.1.337', size: 381035680 };
          return {
            none: fetchView(null, null), unsup: fetchView({ supported: false }, null), idle: fetchView(info, null),
            run: fetchView(info, { state: 'running', received: 50, total: 200 }), over: fetchView(null, { state: 'running', received: 900, total: 200 }),
            ver: fetchView(info, { state: 'verifying', received: 200, total: 200 }),
            fail: fetchView(info, { state: 'failed', message: 'M' }), cancel: fetchView(info, { state: 'cancelled' }),
            done: fetchView(info, { state: 'done' }),
          };"""
        script = self.block + "\nprocess.stdout.write(JSON.stringify((() => {" + body + "})()));\n"
        d = Path(tempfile.mkdtemp(prefix="wask_fv_", dir=TMP_ROOT))
        self.addCleanup(shutil.rmtree, d, True)
        (d / "c.js").write_text(script, encoding="utf-8")
        r = subprocess.run([node, str(d / "c.js")], capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        v = json.loads(r.stdout)
        self.assertIsNone(v["none"])
        self.assertIsNone(v["unsup"])
        self.assertEqual(v["idle"], {"kind": "idle", "text": "", "button": "공식 Claude Code 받기"})
        self.assertEqual((v["run"]["kind"], v["run"]["pct"]), ("progress", 25))
        self.assertEqual(v["over"]["pct"], 100)
        self.assertIn("검증", v["ver"]["text"])
        self.assertEqual((v["fail"]["kind"], v["fail"]["text"], v["fail"]["button"]), ("failed", "M", "다시 받기"))
        self.assertEqual(v["cancel"]["button"], "공식 Claude Code 받기")
        self.assertEqual(v["done"]["kind"], "idle")

    def test_wiring_and_wording(self):
        js = self.js
        self.assertIn("r.id === FETCH_ROUTE ? fetchBox(r) : null", js)
        self.assertIn("await loadFetchInfo();", js)
        self.assertIn("{ consent: true, version: str(info.version) }", js)
        self.assertIn("downloads.claude.ai", js)
        self.assertIn("Anthropic 의 약관이 적용됩니다", js)
        self.assertIn("재배포하지 않으며", js)
        self.assertNotIn("칩", self.block)


if __name__ == "__main__":
    unittest.main()
