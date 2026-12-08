"""서비스 시작 문제의 수정 시험(docs/36c 7·10절).

1. 사용자 환경의 `SSLKEYLOGFILE`: uv 가 관리하는 Python(OpenSSL 3.5.5)은 이 변수가 있으면 첫 HTTPS 연결에서 `OPENSSL_Uplink` 를 내고 죽는다 `[관찰]`.
   진입점(`cli.main`, `cli.main_gui`)이 지우고, 서비스·창 프로세스를 띄우는 환경에서도 빠지는지 본다. 진짜 HTTPS 연결은 하지 않는다
   (변수를 읽는 지점인 `ssl.create_default_context().keylog_filename` 과 자식이 받은 환경만 본다).
2. `wask install` 끝의 서비스 자동 시작(`cli.start_service_after_install`)과 `--no-start`, `--dry-run`.
3. 서비스 시작 실패 상자·`tray.log`·`window.log` 에 `service.log` 의 마지막 의미 있는 줄.

진짜 메시지 상자·창·트레이·탐색기·브라우저에 닿지 않는다(`test_app_shell.TmpCase` 의 보호). 진짜 서비스를 띄우는 시험은 `--fake`, 임시 데이터 폴더,
OS 가 고른 포트(`--dashboard-port 0`)만 쓴다. 사용자의 서비스와 `%LOCALAPPDATA%\\wask`, 바탕화면·시작 메뉴, 실제 AddOns 는 건드리지 않는다.
"""
import contextlib
import io
import json
import os
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import wask.app as app  # noqa: E402
import wask.cli as cli  # noqa: E402
import wask.file_log as file_log  # noqa: E402
import wask.wask_paths as wp  # noqa: E402
import test_addon_link as tal  # noqa: E402
import test_app_shell as tas  # noqa: E402
import test_tray as tt  # noqa: E402

WIN = sys.platform == "win32"
KEY = "SSLKEYLOGFILE"
START_MARK = f"--- wask app {app.SERVICE_LOG_MARK} ---"
OPENSSL_LINE = "OPENSSL_Uplink(00007FFB12340000,08): no OPENSSL_Applink"
REAL_START = cli.start_service_after_install            # test_addon_link.Base 가 시험마다 가짜로 바꾸므로 import 시점의 진짜를 잡아 둔다


def run_child(code: str, *args, env_extra=None, cwd=None):
    """`SSLKEYLOGFILE` 를 지닌 자식 프로세스. 결과는 마지막 `RESULT:` 줄의 JSON 이다."""
    env = {**os.environ, "PYTHONPATH": str(HERE), "PYTHONUTF8": "1", **(env_extra or {})}
    r = subprocess.run([sys.executable, "-X", "utf8", "-c", code, *args], capture_output=True, text=True, encoding="utf-8", env=env, cwd=cwd, timeout=120)
    marks = [ln for ln in r.stdout.splitlines() if ln.startswith("RESULT:")]
    return r, (json.loads(marks[-1][len("RESULT:"):]) if marks else None)


PROBE_TAIL = r"""
import json, os, ssl, subprocess, sys
import wask.executors.claude_cli as cc
grand = subprocess.run([sys.executable, "-c", "import os; print(os.environ.get('SSLKEYLOGFILE'))"], capture_output=True, text=True).stdout.strip()
print("RESULT:" + json.dumps({
    "env": os.environ.get("SSLKEYLOGFILE"),
    "keylog": ssl.create_default_context().keylog_filename,
    "claude_env": "SSLKEYLOGFILE" in cc.claude_env(),
    "grandchild": grand,
}))
"""


class ScrubEnvTest(unittest.TestCase):
    def test_removes_the_variable_case_insensitively_and_keeps_the_rest(self):
        env = {"SSLKEYLOGFILE": "a", "sslkeylogfile": "b", "SslKeyLogFile": "c", "PATH": "p", "WASK_X": "1"}
        gone = wp.scrub_process_env(env)
        self.assertEqual(sorted(gone), ["SSLKEYLOGFILE", "SslKeyLogFile", "sslkeylogfile"])
        self.assertEqual(env, {"PATH": "p", "WASK_X": "1"})
        self.assertEqual(wp.scrub_process_env(env), [])                       # 없으면 아무것도 하지 않는다

    def test_child_env_is_a_copy_without_the_variable(self):
        src = {"SSLKEYLOGFILE": "a", "PATH": "p"}
        out = wp.child_env(src)
        self.assertEqual(out, {"PATH": "p"})
        self.assertIn("SSLKEYLOGFILE", src)                                    # 원본은 건드리지 않는다
        with mock.patch.dict(os.environ, {KEY: "z"}):
            self.assertNotIn(KEY, wp.child_env())
            self.assertIn(KEY, os.environ)

    def test_scrubbing_the_process_environment_reaches_the_c_environment(self):
        """`os.environ` 에서 지우면 OpenSSL 이 읽는 C 환경에서도 없어진다(자식이 물려받지 않는다)."""
        with mock.patch.dict(os.environ, {KEY: "x"}):
            wp.scrub_process_env()
            r = subprocess.run([sys.executable, "-c", "import os; print(os.environ.get('SSLKEYLOGFILE'))"], capture_output=True, text=True)
        self.assertEqual(r.stdout.strip(), "None")


KEEP = wp.ENV_KEEP_SSLKEYLOGFILE
PROBE_ENV = """
import json, os, subprocess, sys
grand = subprocess.run([sys.executable, "-c", "import os; print(os.environ.get('SSLKEYLOGFILE'))"], capture_output=True, text=True).stdout.strip()
print("RESULT:" + json.dumps({"env": os.environ.get("SSLKEYLOGFILE"), "grandchild": grand}))
"""


class KeepSwitchTest(tas.TmpCase):
    """`WASK_KEEP_SSLKEYLOGFILE`: 비어 있지 않으면 제거를 건너뛴다(TLS 디버깅용). 없거나 비어 있으면 기본대로 지운다. 판단은 `wask_paths.keep_unsafe_env` 한 곳이다."""

    def test_keep_decision_is_one_function_with_the_expected_truth_table(self):
        self.assertFalse(wp.keep_unsafe_env({}))
        self.assertFalse(wp.keep_unsafe_env({KEEP: ""}))
        self.assertFalse(wp.keep_unsafe_env({KEEP: "   "}))
        self.assertTrue(wp.keep_unsafe_env({KEEP: "1"}))
        self.assertTrue(wp.keep_unsafe_env({KEEP: "yes"}))
        self.assertTrue(wp.keep_unsafe_env({KEEP.lower(): "1"}))                 # 윈도우 환경 변수 이름은 대소문자를 가리지 않는다
        for off in ("0", "false", "False", "FALSE", "no", "No", "off", "OFF", " off ", " 0 "):          # 끄는 값(대소문자·앞뒤 공백 무시): 제거를 유지한다
            with self.subTest(off=off):
                self.assertFalse(wp.keep_unsafe_env({KEEP: off}))
        for on in ("1", "true", "yes", "on", "2", "enabled", "00"):                        # 그 밖의 비어 있지 않은 값은 켠다
            with self.subTest(on=on):
                self.assertTrue(wp.keep_unsafe_env({KEEP: on}))

    def test_scrub_respects_the_switch_for_set_unset_and_empty(self):
        for label, extra, removed in (("없음", {}, True), ("빈 값", {KEEP: ""}, True), ("공백", {KEEP: " "}, True), ("0", {KEEP: "0"}, True), ("False", {KEEP: "False"}, True),
                                    ("off", {KEEP: "off"}, True), ("켬", {KEEP: "1"}, False)):
            with self.subTest(keep=label):
                env = {KEY: "k.log", "PATH": "p", **extra}
                gone = wp.scrub_process_env(env)
                self.assertEqual(KEY in env, not removed)
                self.assertEqual(gone, [KEY] if removed else [])
                self.assertEqual(env["PATH"], "p")
                if "켬" == label:
                    self.assertEqual(env[KEEP], "1")                              # 스위치 자신은 건드리지 않는다

    def test_child_env_respects_the_switch(self):
        self.assertEqual(wp.child_env({KEY: "k", KEEP: "1", "P": "p"}), {KEY: "k", KEEP: "1", "P": "p"})
        self.assertEqual(wp.child_env({KEY: "k", KEEP: "", "P": "p"}), {KEEP: "", "P": "p"})
        self.assertEqual(wp.child_env({KEY: "k", KEEP: "0", "P": "p"}), {KEEP: "0", "P": "p"})
        self.assertEqual(wp.child_env({KEY: "k", "P": "p"}), {"P": "p"})
        with mock.patch.dict(os.environ, {KEY: "k", KEEP: "1"}):
            self.assertEqual(wp.child_env()[KEY], "k")
        with mock.patch.dict(os.environ, {KEY: "k", KEEP: ""}):
            self.assertNotIn(KEY, wp.child_env())

    def test_spawn_service_environment_keeps_it_only_when_asked(self):
        for extra, kept in (({}, False), ({KEEP: ""}, False), ({KEEP: "0"}, False), ({KEEP: "no"}, False), ({KEEP: "1"}, True)):
            with self.subTest(extra=extra):
                calls = []
                app.spawn_service(self.paths(), popen=lambda cmd, **kw: calls.append(kw) or mock.Mock(pid=1), environ={KEY: "C:\\k\\ssl.log", "PATH": "p", **extra})
                self.assertEqual(KEY in calls[0]["env"], kept)

    def test_tray_window_process_environment_keeps_it_only_when_asked(self):
        for extra, kept in (({}, False), ({KEEP: ""}, False), ({KEEP: "0"}, False), ({KEEP: "no"}, False), ({KEEP: "1"}, True)):
            with self.subTest(extra=extra):
                rig = tt.Rig("setUp")
                rig.setUp()
                self.addCleanup(rig.doCleanups)
                ctl = rig.controller()
                ctl.d.environ = {KEY: "C:\\k\\ssl.log", "PATH": "p", **extra}
                ctl.spawn_window()
                self.assertEqual(KEY in rig.spawned[0][1]["env"], kept)

    def run_entry(self, entry, keep):
        extra = {KEY: str(self.td / "ssl.log")}
        if keep is not None:
            extra[KEEP] = keep
        code = ("import sys, wask.cli as c\ntry:\n    c." + entry + "\nexcept SystemExit:\n    pass\n") + PROBE_ENV
        r, res = run_child(code, str(self.td / "data"), env_extra=extra)
        self.assertEqual(r.returncode, 0, r.stderr)
        return res

    def test_entry_points_keep_or_remove_by_the_switch_for_the_process_and_its_children(self):
        keylog = str(self.td / "ssl.log")
        for entry in ("main(['--version'])", "main_gui(['--data-dir', sys.argv[1], '--help'])"):
            for keep, kept in ((None, False), ("", False), ("0", False), ("OFF", False), ("1", True)):
                with self.subTest(entry=entry.split("(")[0], keep=keep):
                    res = self.run_entry(entry, keep)
                    self.assertEqual(res, {"env": keylog, "grandchild": keylog} if kept else {"env": None, "grandchild": "None"})


class EntryPointTest(tas.TmpCase):
    """진입점이 변수를 지운다: 자식 프로세스에 변수를 준 채 실제로 진입점을 부르고 그 프로세스와 그 자식이 받은 환경을 본다."""

    def setUp(self):
        super().setUp()
        self.keylog = str(self.td / "keylog" / "ssl.log")
        self.extra = {KEY: self.keylog}

    def test_control_without_the_entry_point_the_variable_reaches_openssl(self):
        """대조군: 진입점을 거치지 않으면 변수가 환경과 키 로그 경로에 그대로 있다(수정이 막는 상황이다)."""
        code = PROBE_TAIL
        (self.td / "keylog").mkdir()
        r, res = run_child(code, env_extra=self.extra)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(res["env"], self.keylog)
        self.assertEqual(res["keylog"], self.keylog)
        self.assertEqual(res["grandchild"], self.keylog)
        self.assertTrue(res["claude_env"])

    def test_cli_main_removes_it_for_the_process_and_its_children(self):
        (self.td / "keylog").mkdir()
        code = "import wask.cli as c\ntry:\n    c.main(['--version'])\nexcept SystemExit:\n    pass\n" + PROBE_TAIL
        r, res = run_child(code, env_extra=self.extra)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(res, {"env": None, "keylog": None, "claude_env": False, "grandchild": "None"})
        self.assertFalse((self.td / "keylog" / "ssl.log").exists())            # 키 로그 파일을 열려 하지 않았다

    def test_cli_main_gui_removes_it_before_anything_else(self):
        (self.td / "keylog").mkdir()
        code = ("import sys, wask.cli as c\ntry:\n    c.main_gui(['--data-dir', sys.argv[1], '--help'])\nexcept SystemExit:\n    pass\n" + PROBE_TAIL)
        r, res = run_child(code, str(self.td / "data"), env_extra=self.extra)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(res, {"env": None, "keylog": None, "claude_env": False, "grandchild": "None"})

    def test_python_m_wask_entry_removes_it(self):
        """`python -m wask`(콘솔 진입과 같은 `cli.main`)로 `--version` 을 부른 프로세스의 종료 코드는 0 이고 키 로그 파일을 만들지 않는다."""
        (self.td / "keylog").mkdir()
        env = {**os.environ, "PYTHONPATH": str(HERE), "PYTHONUTF8": "1", **self.extra}
        r = subprocess.run([sys.executable, "-X", "utf8", "-m", "wask", "--version"], capture_output=True, text=True, env=env, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse((self.td / "keylog" / "ssl.log").exists())


class SpawnEnvTest(tas.TmpCase):
    """서비스·창을 띄우는 환경에서도 변수가 빠진다(진입점이 이미 지웠더라도 환경을 직접 주는 호출을 막는다)."""

    def test_spawn_service_environment_has_no_keylog_variable(self):
        calls = []
        env_in = {KEY: "C:\\keylog\\ssl.log", "sslkeylogfile": "lower", "PATH": "p"}
        app.spawn_service(self.paths(), popen=lambda cmd, **kw: calls.append(kw) or mock.Mock(pid=1), environ=env_in)
        env = calls[0]["env"]
        self.assertEqual([k for k in env if k.upper() == KEY], [])
        self.assertEqual(env["PATH"], "p")
        self.assertIn(KEY, env_in)                                            # 넘겨 준 환경은 바꾸지 않는다

    def test_spawn_service_default_environment_is_the_process_environment_without_it(self):
        calls = []
        with mock.patch.dict(os.environ, {KEY: "C:\\keylog\\ssl.log"}):
            app.spawn_service(self.paths(), popen=lambda cmd, **kw: calls.append(kw) or mock.Mock(pid=1))
        self.assertNotIn(KEY, calls[0]["env"])

    @unittest.skipUnless(WIN, "Windows")
    def test_real_service_process_does_not_receive_it(self):
        """진짜 분리 프로세스(서비스 명령만 탐침으로 바꾼다)가 받은 환경에 변수가 없다."""
        probe = [sys.executable, "-c", "import os; print('KEY=' + str(os.environ.get('SSLKEYLOGFILE')))"]
        p = self.paths()
        with mock.patch.object(app, "service_command", lambda forward=(), serve_args=(): probe):
            proc = app.spawn_service(p, popen=subprocess.Popen, environ={**os.environ, KEY: "C:\\keylog\\ssl.log"})
        self.assertEqual(proc.wait(timeout=30), 0)
        log = (p.log_dir / "service.log").read_text(encoding="utf-8")
        self.assertIn("KEY=None", log)
        self.assertNotIn("keylog", log)

    def test_tray_window_process_environment_has_no_keylog_variable(self):
        rig = tt.Rig("setUp")                                                  # 가짜 바깥 동작이 든 틀을 재사용한다(진짜 프로세스는 띄우지 않는다)
        rig.setUp()
        self.addCleanup(rig.doCleanups)
        ctl = rig.controller()
        ctl.d.environ = {KEY: "C:\\keylog\\ssl.log", "PATH": "p"}
        ctl.spawn_window()
        cmd, kw = rig.spawned[0]
        self.assertEqual([k for k in kw["env"] if k.upper() == KEY], [])
        self.assertEqual(kw["env"]["PATH"], "p")


class MeaningfulTailTest(tas.TmpCase):
    def write(self, text, name="service.log"):
        p = self.td / name
        p.write_text(text, encoding="utf-8")
        return p

    def test_the_openssl_line_is_what_the_user_sees(self):
        p = self.write(file_log.stamp(START_MARK) + "\n" + OPENSSL_LINE + "\n")
        self.assertEqual(file_log.meaningful_tail(p, 2, after=app.SERVICE_LOG_MARK), [OPENSSL_LINE])

    def test_at_most_n_lines_the_last_ones_in_order(self):
        p = self.write("a\nb\nc\nd\n")
        self.assertEqual(file_log.meaningful_tail(p, 2), ["c", "d"])
        self.assertEqual(file_log.meaningful_tail(p, 1), ["d"])
        self.assertEqual(file_log.meaningful_tail(p, 0), [])

    def test_traceback_frames_are_dropped_and_the_exception_line_stays(self):
        text = ("서비스 시작 준비\nTraceback (most recent call last):\n  File \"x.py\", line 3, in <module>\n    boom()\n"
                "    ^^^^^^\nValueError: 포트가 이미 사용 중입니다\n")
        got = file_log.meaningful_tail(self.write(text), 2)
        self.assertEqual(got, ["서비스 시작 준비", "ValueError: 포트가 이미 사용 중입니다"])
        self.assertFalse([g for g in got if "File " in g or "boom" in g])

    def test_blank_lines_and_separators_are_skipped(self):
        got = file_log.meaningful_tail(self.write("\n\n--- 구분 ---\n   \n진짜 줄\n\n"), 2)
        self.assertEqual(got, ["진짜 줄"])

    def test_only_lines_after_the_last_start_mark_are_shown(self):
        text = f"옛 실행의 오류\n{file_log.stamp(START_MARK)}\n이전 줄\n{file_log.stamp(START_MARK)}\n"
        p = self.write(text)
        self.assertEqual(file_log.meaningful_tail(p, 2, after=app.SERVICE_LOG_MARK), [])      # 이번 시작 뒤에 쓰인 줄이 없다
        p = self.write(text + "이번 오류\n")
        self.assertEqual(file_log.meaningful_tail(p, 2, after=app.SERVICE_LOG_MARK), ["이번 오류"])

    def test_long_lines_are_cut_and_control_characters_become_spaces(self):
        got = file_log.meaningful_tail(self.write("가" * 500 + "\n" + "a\x07b\x01c\n"), 2, line_max=40)
        self.assertEqual(len(got[0]), 40)
        self.assertTrue(got[0].endswith("…"))
        self.assertEqual(got[1], "a b c")

    def test_missing_or_unreadable_file_gives_nothing(self):
        self.assertEqual(file_log.meaningful_tail(self.td / "none.log"), [])
        self.assertEqual(file_log.meaningful_tail(self.td), [])                # 폴더

    def test_only_the_end_of_a_big_file_is_read(self):
        p = self.write("처음 줄\n" + ("x" * 100 + "\n") * 1000 + "끝 줄\n")
        self.assertEqual(file_log.meaningful_tail(p, 1), ["끝 줄"])

    # ---- ESC 시퀀스
    def test_ansi_escape_sequences_are_removed_entirely(self):
        esc = chr(27)
        text = f"{esc}[31mERROR{esc}[0m 서비스 {esc}[1;33;40m경고{esc}[m 끝\n{esc}]0;제목{chr(7)}OSC 뒤\n{esc}[?25l커서{esc}[2K\n"
        got = file_log.meaningful_tail(self.write(text), 3)
        self.assertEqual(got, ["ERROR 서비스 경고 끝", "OSC 뒤", "커서"])
        for g in got:
            self.assertNotIn("[31m", g)
            self.assertNotIn("[0m", g)
            self.assertNotIn(esc, g)

    def test_a_bracket_that_is_not_an_escape_sequence_stays(self):
        self.assertEqual(file_log.meaningful_tail(self.write("값 [31m 은 그대로\n"), 1), ["값 [31m 은 그대로"])

    # ---- 비밀 값 가리기
    def test_secrets_are_masked_and_ordinary_lines_are_untouched(self):
        ant = "sk-ant-api03-AbCdEfGhIjKlMnOpQrStUvWx"
        cases = {
            f"인증 실패 키 {ant} 입니다": ("인증 실패 키 *** 입니다", ant),
            "Authorization: Bearer abc123def456ghi": ("Authorization: ***", "abc123def456ghi"),
            "authorization=Basic dXNlcjpwYXNzd29yZA==": ("authorization=***", "dXNlcjpwYXNzd29yZA"),
            "요청 헤더 Bearer ya29.a0AfH6SMBx_tokenvalue": ("요청 헤더 Bearer ***", "ya29"),
            'cfg {"api_key": "hunter2xyz", "n": 1}': ('cfg {"api_key": "***", "n": 1}', "hunter2xyz"),
            "X-API-Key=ABCD1234efgh": ("X-API-Key=***", "ABCD1234"),
            "token=abc123": ("token=***", "abc123"),
            "client_secret: s3cr3tValue": ("client_secret: ***", "s3cr3t"),
            "password=hunter": ("password=***", "hunter"),
            "https://x/?access_token=zzzz9999&a=1": ("https://x/?access_token=***&a=1", "zzzz9999"),
            "gh 토큰 ghp_abcdefghijklmnopqrstuv9": ("gh 토큰 ***", "ghp_abcdef"),
            "jwt eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0.SflKxwRJSMeKKF2QT4 끝": ("jwt *** 끝", "eyJhbGci"),
        }
        for line, (want, leaked) in cases.items():
            with self.subTest(line=line):
                got = file_log.meaningful_tail(self.write(line + "\n"), 1)
                self.assertEqual(got, [want])
                self.assertNotIn(leaked, got[0])

    def test_general_sentences_are_not_masked(self):
        plain = ["token: expired", "the token limit is 5", "Bearer authentication failed", "tokenizer: ok", "비밀번호 확인 필요",
                 "password 가 필요합니다", "secret 은 없습니다", "ask-1234 처리 완료", "sk-short", OPENSSL_LINE,
                 "ValueError: 포트가 이미 사용 중입니다", r"C:\Users\x\AppData\Local\wask\logs\service.log"]
        for line in plain:
            with self.subTest(line=line):
                self.assertEqual(file_log.meaningful_tail(self.write(line + "\n"), 1), [line])

    def test_masking_happens_before_the_cut_so_no_token_prefix_remains(self):
        ant = "sk-ant-api03-" + "A1b2C3d4E5" * 8
        line = "가" * 150 + " " + ant + " 끝"
        got = file_log.meaningful_tail(self.write(line + "\n"), 1)
        self.assertNotIn("sk-", got[0])
        self.assertNotIn("A1b2", got[0])
        self.assertLessEqual(len(got[0]), file_log.LINE_MAX)

    def test_masked_text_reaches_the_error_box_text_and_the_install_output(self):
        p = self.paths()
        p.log_dir.mkdir(parents=True, exist_ok=True)
        ant = "sk-ant-api03-AbCdEfGhIjKlMnOpQrStUvWx"
        (p.log_dir / "service.log").write_text(f"--- wask app {app.SERVICE_LOG_MARK} ---\nAuthorization: Bearer {ant}\nanthropic 오류 {ant}\n", encoding="utf-8")
        text = app.with_log_tail("서비스가 시작하지 못하고 끝났습니다(종료 코드 1)", p)
        self.assertNotIn("sk-ant", text)
        self.assertNotIn("AbCdEf", text)
        self.assertIn("Authorization: ***", text)
        self.assertIn("anthropic 오류 ***", text)

    def masked(self, line):
        return file_log.meaningful_tail(self.write(line + "\n"), 1)

    def test_environment_style_names_with_a_prefix_are_masked_and_the_name_stays(self):
        cases = {
            "ANTHROPIC_API_KEY=abcd1234efgh": ("ANTHROPIC_API_KEY=***", "abcd1234efgh"),
            "GITHUB_TOKEN: abcd1234": ("GITHUB_TOKEN: ***", "abcd1234"),
            "MY_SECRET=abcd1234": ("MY_SECRET=***", "abcd1234"),
            "CLAUDE_CODE_OAUTH_TOKEN=abcdefghijklmnop": ("CLAUDE_CODE_OAUTH_TOKEN=***", "abcdefghijklmnop"),
            "OPENAI_API_KEY=abcdef123456": ("OPENAI_API_KEY=***", "abcdef123456"),
            "x-api-key: abcd1234": ("x-api-key: ***", "abcd1234"),
            "env csrf_token=abcdef12 end": ("env csrf_token=*** end", "abcdef12"),
        }
        for line, (want, leaked) in cases.items():
            with self.subTest(line=line):
                got = self.masked(line)
                self.assertEqual(got, [want])
                self.assertNotIn(leaked, got[0])

    def test_names_that_only_contain_the_word_and_empty_values_are_kept(self):
        for line in ("ANTHROPIC_API_KEY=", "ANTHROPIC_API_KEY is not set", "max_tokens=4096 reached", "tokens=100000 exceeded", 'password=""',
                     "api_key=", "secret = None", "token: null", "token=true", "password: undefined"):
            with self.subTest(line=line):
                self.assertEqual(self.masked(line), [line])

    def test_quoted_values_are_masked_up_to_the_closing_quote(self):
        cases = {
            'password="my pass phrase"': 'password="***"',
            '{"access_token": "abc def ghi jkl"}': '{"access_token": "***"}',
            "secret='two words' next": "secret='***' next",
            'cfg {"token": "expired", "n": 1}': 'cfg {"token": "***", "n": 1}',            # 따옴표 값은 낱말이어도 값으로 본다
            'password="abcdefgh': 'password=***',                                            # 닫히지 않은 따옴표도 값은 가린다(여는 따옴표는 값에 딸려 간다)
        }
        for line, want in cases.items():
            with self.subTest(line=line):
                got = self.masked(line)
                self.assertEqual(got, [want])

    def test_korean_values_are_masked_not_kept_as_words(self):
        self.assertEqual(self.masked("password: 비밀번호"), ["password: ***"])
        self.assertEqual(self.masked("token=한글값입니다"), ["token=***"])
        self.assertEqual(self.masked("secret: 시크릿값"), ["secret: ***"])

    def test_plain_english_words_after_a_colon_or_spaced_equals_are_kept(self):
        for line in ("token: expired", "token: invalid_grant", "error: not_found token=None", "token = invalid", "secret = missing", "password: incorrect"):
            with self.subTest(line=line):
                self.assertEqual(self.masked(line), [line])
        # 붙여 쓴 `=` 와 따옴표는 낱말이어도 값으로 본다
        self.assertEqual(self.masked("password=hunter"), ["password=***"])
        self.assertEqual(self.masked("token = invalid1"), ["token = ***"])                  # 숫자가 있으면 낱말이 아니다

    def test_base64_shaped_and_long_all_letter_values_are_masked_not_kept_as_words(self):
        """영문자만 12~24자인 값(base64 `dXNlcjpwYXNz`, 숫자 없는 키, 긴 구절)을 낱말로 보존하면 비밀이 그대로 보인다: 소문자·`_` 만 낱말이고 길이 한도가 있다."""
        cases = {
            "Authorization: Basic dXNlcjpwYXNz": "Authorization: ***",
            "Proxy-Authorization: Basic dXNlcjpwYXNz": "Proxy-Authorization: ***",
            "Authorization: Bearer abcdefghijklmnop": "Authorization: ***",             # 접두가 있으면 소문자 낱말이어도 가린다
            "authorization: basic abcdefghijkl": "authorization: ***",
            "Authorization: Bearer abcdefghij": "Authorization: ***",                   # 접두가 있으면 한도 안의 짧은 소문자 낱말도 가린다
            "authorization: basic secretword": "authorization: ***",
            "api_key: abcdefghijkl": "api_key: ***",                                    # 이름이 token 계열이 아니면 낱말은 11자까지
            "secret: correct_horse_battery": "secret: ***",
            "token: abcdefghijklmnopqrstuvwx": "token: ***",                            # token 계열도 23자까지
            "password: Incorrect": "password: ***",                                     # 대문자가 섞이면 낱말이 아니다
            "token: AbCdEfGhIjKl": "token: ***",
        }
        for line, want in cases.items():
            with self.subTest(line=line):
                self.assertEqual(self.masked(line), [want])

    def test_short_lowercase_words_and_oauth_error_words_are_kept(self):
        for line in ("token: invalid_grant", "token: not_found", "password: incorrect", "secret: not found", "authorization: failed", "token: expired",
                     "id_token: authorization_pending", "access_token: invalid_token", "api_key: missing", "secret: not_set"):
            with self.subTest(line=line):
                self.assertEqual(self.masked(line), [line])

    def test_escaped_quotes_inside_a_quoted_value_stay_inside_the_value(self):
        b = chr(92)
        cases = {
            'password="a' + b + '"b c"': 'password="***"',
            '{"password": "he said ' + b + '"hi there' + b + '" ok"}': '{"password": "***"}',
            "password='it" + b + "'s a secret'": "password='***'",
            'password="a' + b + b + '" tail': 'password="***" tail',                     # 이스케이프된 역슬래시 뒤의 따옴표는 닫는 따옴표다
            '{' + b + '"password' + b + '": ' + b + '"hunter2xyz' + b + '"}': '{' + b + '"password' + b + '": ' + b + '"***' + b + '"}',      # JSON 안의 JSON
            'secret: ' + b + '"abc def' + b + '"': 'secret: ' + b + '"***' + b + '"',
            'cfg {"token": "a' + b + '"b", "n": 1}': 'cfg {"token": "***", "n": 1}',
        }
        for line, want in cases.items():
            with self.subTest(line=line):
                got = self.masked(line)
                self.assertEqual(got, [want])
                for leaked in ("hi there", "b c", "a secret", "hunter2xyz", "abc def"):
                    self.assertNotIn(leaked, got[0])

    def test_quoted_value_patterns_do_not_backtrack(self):
        """따옴표 값(이스케이프 포함)은 구분 단위가 하나뿐이라 닫히지 않은 따옴표와 역슬래시 반복에서도 시간이 늘지 않는다(1024자 입력의 최악이 100ms 미만)."""
        b = chr(92)
        inputs = ['password="' + ("a" + b + '"') * 300, 'password="' + b * 900, "password=" + b + '"' + "a " * 450, ("password=" + b + '"x ') * 120,
                  ('token="' + b) * 150, "password='" + ("a" + b + "'") * 300, 'password="' + ('"' + b) * 400]
        for s in inputs:
            s = s[:file_log.MASK_INPUT_MAX]
            t0 = time.time()
            file_log.mask_secrets(s)
            self.assertLess(time.time() - t0, 0.1, s[:30])

    def test_a_name_with_letters_or_digits_glued_in_front_still_masks_the_value(self):
        """접두를 통째로 허용하는 이름 규칙: 영숫자가 이름에 붙어도(`dbpassword`, `ClientSecret`) 값은 가린다."""
        for line, want in (("dbpassword=abcd1234", "dbpassword=***"), ("ClientSecret=abcd1234", "ClientSecret=***"), ("db2password: abcd1234", "db2password: ***"),
                           ("myauth_token=abcd1234", "myauth_token=***"), ("X-Client-Secret: abcd1234", "X-Client-Secret: ***")):
            with self.subTest(line=line):
                self.assertEqual(self.masked(line), [want])

    def test_values_that_are_not_values_stay_even_with_a_glued_equals(self):
        for line in ("token=undefined", "password=None", "secret=null", "api_key=false", "token=TRUE"):
            with self.subTest(line=line):
                self.assertEqual(self.masked(line), [line])

    def test_values_starting_with_a_digit_are_masked_on_purpose(self):
        """`token=1234 exceeded` 처럼 숫자로 시작하는 값은 비밀 값일 수 있어 가린다. 이름이 정확히 token 일 때만이고 `max_tokens=4096` 은 위에서 보존한다(의도)."""
        self.assertEqual(self.masked("token=1234 exceeded"), ["token=*** exceeded"])
        self.assertEqual(self.masked("secret: 12345678"), ["secret: ***"])

    def test_a_path_fragment_that_looks_like_sk_is_not_a_token_but_real_keys_are_masked(self):
        path = "C:/Users/x/sk-learn-something-long-folder-name/a.py"
        for line in (path, r"C:\Users\x\sk-learn-something-long-folder-name\a.py", "see ./sk-learn-something-long-folder-name", "pkg.sk-learn-something-long-name"):
            with self.subTest(line=line):
                self.assertEqual(self.masked(line), [line])
        key = "sk-ant-api03-AbCdEfGhIjKlMnOpQrStUvWx"
        self.assertEqual(self.masked(key), ["***"])
        self.assertEqual(self.masked(f"key {key}"), ["key ***"])
        self.assertEqual(self.masked(f"({key})"), ["(***)"])
        self.assertEqual(self.masked(f"in {path} key {key}"), [f"in {path} key ***"])

    def test_known_token_shapes_and_bearer_thresholds(self):
        cases = {
            "gcp AIzaSyA1234567890abcdefghijklmnopqrstu x": "gcp *** x",                    # AIza + 35자 = 39자
            "slack xoxb-1234567890-abcdefghijkl x": "slack *** x",
            "Bearer abcdefghijklmnopqrstuvwxyz": "Bearer ***",                              # 숫자 없는 20자 이상
            "Bearer ab12cd34ef": "Bearer ***",                                              # 숫자 포함 6자 이상
        }
        for line, want in cases.items():
            with self.subTest(line=line):
                self.assertEqual(self.masked(line), [want])
        # 임계값 아래는 일반 낱말이다
        self.assertEqual(self.masked("Bearer abcdefghij"), ["Bearer abcdefghij"])           # 숫자 없고 20자 미만
        self.assertEqual(self.masked("Bearer a1b2"), ["Bearer a1b2"])                       # 숫자는 있지만 6자 미만

    def test_a_very_long_line_is_masked_quickly_and_is_cut(self):
        """접두를 허용하는 이름 정규식은 `-`·`_` 가 이어진 아주 긴 줄에서 시간이 제곱으로 늘어난다(8천 자에 약 1.6초). 그래서 가리기에 넣는 글자 수를 `MASK_INPUT_MAX` 로 자른다."""
        line = "a-" * 4000 + " token=abcd1234"
        seen = []
        real = file_log.mask_secrets
        with mock.patch.object(file_log, "mask_secrets", lambda text: seen.append(len(text)) or real(text)):
            t0 = time.time()
            got = self.masked(line)
            took = time.time() - t0
        self.assertEqual(seen, [file_log.MASK_INPUT_MAX])
        self.assertLess(took, 5)
        self.assertLessEqual(len(got[0]), file_log.LINE_MAX)

    # ---- ESC 시퀀스 변형
    def test_escape_sequence_variants_are_all_removed(self):
        esc = chr(27)
        variants = {
            f"{esc}[38:2:1:2:3mX": "X",                                    # 매개 문자 `:`
            f"{esc}[>4;2mX": "X",                                          # `>` 매개
            f"{esc}[=1uX": "X",                                            # `=` 매개
            f"{esc}[<1;2;3MX": "X",                                        # `<` 매개
            f"{esc}[?25lX{esc}[?25h": "X",
            f"{esc}[31": "",                                               # 줄이 끝나서 잘린 CSI 도 `31` 꼬리를 남기지 않는다
            f"X{esc}[38;5;": "X",
            f"X{esc}[": "X",
            f"{esc}[1 qX": "X",                                            # 중간 문자
            f"{esc}(BX": "X",                                              # 문자 집합 지정
            f"{esc}7X{esc}8": "X",                                         # 커서 저장·복원
            f"{esc}cX": "X",                                               # 초기화
            f"{esc}]0;제목 끝 없음": "",                                    # 종결 없는 OSC 는 줄 끝까지
            f"{esc}]0;제목{chr(7)}X": "X",                                 # BEL 종결
            f"{esc}]8;;http://x{esc}\\링크{esc}]8;;{esc}\\": "링크",          # ST(ESC 역슬래시) 종결
            f"{esc}]0;제목{esc}[31mX": "X",                                # 종결 없는 OSC 뒤에 다른 시퀀스
            f"{chr(0x9b)}31mX": "X",                                       # 8비트 CSI
            f"{chr(0x9d)}0;제목{chr(7)}X": "X",                            # 8비트 OSC
        }
        for raw, want in variants.items():
            with self.subTest(raw=raw):
                got = file_log.meaningful_tail(self.write("앞 " + raw + "\n"), 1)
                self.assertEqual(got, [("앞 " + want).strip()] if want else ["앞"])

    def test_plain_bracket_text_without_an_escape_is_kept(self):
        for line in ("값 [31m 은 그대로", "서비스(pid 12) [ok]", "[INFO] 시작 [1;2m", "배열 a[0]=1"):
            with self.subTest(line=line):
                self.assertEqual(self.masked(line), [line])

    # ---- 160자 상한(오류 상자 경로)
    def test_with_log_tail_cuts_each_line_at_the_default_limit(self):
        p = self.paths()
        p.log_dir.mkdir(parents=True, exist_ok=True)
        (p.log_dir / "service.log").write_text(f"--- wask app {app.SERVICE_LOG_MARK} ---\n" + "가" * 500 + "\n" + "b" * 161 + "\n", encoding="utf-8")
        text = app.with_log_tail("메시지", p)
        lines = text.splitlines()[2:]
        self.assertEqual([len(x) for x in lines], [160, 160])
        self.assertTrue(all(x.endswith("…") for x in lines))
        self.assertEqual(file_log.LINE_MAX, 160)
        (p.log_dir / "service.log").write_text(f"--- wask app {app.SERVICE_LOG_MARK} ---\n" + "c" * 160 + "\n", encoding="utf-8")
        self.assertEqual(app.with_log_tail("메시지", p).splitlines()[2], "c" * 160)            # 정확히 160자는 자르지 않는다

    # ---- 시작 표시줄
    def test_the_start_mark_is_found_for_both_starters_and_for_old_logs(self):
        for starter in (app.STARTER_APP, app.STARTER_INSTALL, "wask app"):
            with self.subTest(starter=starter):
                text = f"옛 오류\n--- {starter} {app.SERVICE_LOG_MARK} ---\n이번 오류\n"
                self.assertEqual(file_log.meaningful_tail(self.write(text), 2, after=app.SERVICE_LOG_MARK), ["이번 오류"])


class FailureShownTest(tas.TmpCase):
    """오류 상자와 `tray.log` 에 service.log 의 마지막 줄이 같이 나온다."""

    def seed_log(self, p, *lines):
        p.log_dir.mkdir(parents=True, exist_ok=True)
        (p.log_dir / "service.log").write_text(file_log.stamp(START_MARK) + "\n" + "".join(ln + "\n" for ln in lines), encoding="utf-8")

    def dead_spawn(self, *lines, rc=1):
        def spawn(paths, forward=(), serve_args=()):
            self.seed_log(paths, *lines)
            return mock.Mock(poll=lambda: rc, pid=1)
        return spawn

    def ensure(self, p, spawn, **kw):
        return app.ensure_service(p, read=lambda _p: None, held_by=lambda _l: None, spawn=spawn, sleep=lambda s: None, say=lambda m: None, **kw)

    def test_exit_message_has_the_exit_code_log_path_and_the_last_line(self):
        p = self.paths()
        with self.assertRaises(app.ServiceError) as cm:
            self.ensure(p, self.dead_spawn(OPENSSL_LINE))
        text = str(cm.exception)
        self.assertIn("종료 코드 1", text)
        self.assertIn(str(p.log_dir / "service.log"), text)
        self.assertIn(OPENSSL_LINE, text)

    def test_at_most_two_lines_and_no_stack(self):
        p = self.paths()
        lines = ["첫째 줄", "Traceback (most recent call last):", '  File "service.py", line 9, in main', "    run()", "RuntimeError: 마지막 이유"]
        with self.assertRaises(app.ServiceError) as cm:
            self.ensure(p, self.dead_spawn(*lines))
        text = str(cm.exception)
        self.assertIn("RuntimeError: 마지막 이유", text)
        self.assertIn("첫째 줄", text)
        self.assertNotIn("File ", text)
        self.assertNotIn("Traceback", text)
        self.assertLessEqual(len(text.splitlines()), 4)                         # 문장 한 줄 + 제목 한 줄 + 로그 두 줄

    def test_a_log_with_nothing_after_the_start_mark_adds_nothing(self):
        p = self.paths()
        with self.assertRaises(app.ServiceError) as cm:
            self.ensure(p, self.dead_spawn())
        self.assertNotIn("마지막 줄", str(cm.exception))
        self.assertEqual(len(str(cm.exception).splitlines()), 1)

    def test_old_lines_from_a_previous_start_are_not_shown(self):
        p = self.paths()
        p.log_dir.mkdir(parents=True, exist_ok=True)
        (p.log_dir / "service.log").write_text("지난 실행의 오류\n", encoding="utf-8")

        def spawn(paths, forward=(), serve_args=()):
            with open(paths.log_dir / "service.log", "a", encoding="utf-8") as fh:
                fh.write(file_log.stamp(START_MARK) + "\n이번 오류\n")
            return mock.Mock(poll=lambda: 1, pid=1)
        with self.assertRaises(app.ServiceError) as cm:
            self.ensure(p, spawn)
        self.assertIn("이번 오류", str(cm.exception))
        self.assertNotIn("지난 실행", str(cm.exception))

    def test_timeout_message_has_the_tail_too(self):
        p = self.paths()
        now = [0.0]

        def spawn(paths, forward=(), serve_args=()):
            self.seed_log(paths, "데이터를 푸는 중")
            return mock.Mock(poll=lambda: None, pid=1)
        with self.assertRaises(app.ServiceError) as cm:
            self.ensure(p, spawn, wait_s=1, clock=lambda: now.__setitem__(0, now[0] + 0.6) or now[0])
        self.assertIn("1초 안에 준비되지 않았습니다", str(cm.exception))
        self.assertIn("데이터를 푸는 중", str(cm.exception))
        self.assertIsInstance(cm.exception, app.ServiceTimeout)                  # 아직 뜨는 중일 수 있는 경우(설치가 "다시 시작" 대신 기다리라고 안내한다)

    def test_a_service_that_exited_is_not_a_timeout(self):
        with self.assertRaises(app.ServiceError) as cm:
            self.ensure(self.paths(), self.dead_spawn(OPENSSL_LINE))
        self.assertNotIsInstance(cm.exception, app.ServiceTimeout)

    def test_message_box_text_and_app_log_carry_the_tail(self):
        """창 없는 실행(`waskw`)의 흐름: `run` 이 실패를 `show_error` 로 알리면 상자 글과 로그(표준 출력 = tray.log)에 같은 줄이 있다."""
        p = self.paths()
        boxes = []
        deps = app.Deps(acquire=lambda name: mock.Mock(release=lambda: None), activate=lambda info: True,
                        ensure_service=lambda paths, forward, serve_args, wait_s: self.ensure(paths, self.dead_spawn(OPENSSL_LINE)),
                        say=lambda m: None, pid=1)
        out = io.StringIO()
        with mock.patch.object(app, "_message_box", lambda t, x: boxes.append((t, x))), mock.patch.dict(os.environ, {app.NO_DIALOG_ENV: ""}), \
                mock.patch.object(sys, "stdout", out):
            rc = app.run(p, deps=deps, notify=app.show_error)
        self.assertEqual(rc, 1)
        self.assertEqual(len(boxes), 1)
        self.assertIn(OPENSSL_LINE, boxes[0][1])
        self.assertIn("종료 코드 1", boxes[0][1])
        self.assertIn(OPENSSL_LINE, out.getvalue())                             # tray.log 로 가는 표준 출력에도 남는다
        self.assertIn("service.log", out.getvalue())

    def test_default_waskw_tray_path_shows_the_tail_in_the_box_and_the_log(self):
        """사용자가 실제로 부딪힌 경로: 인자 없는 `waskw`(= 트레이 프로세스)가 서비스를 못 띄우면 `ServiceUnavailable` 의 문장 전체(마지막 줄 포함)가
        메시지 상자 글과 로그(표준 출력 = tray.log)에 그대로 간다. 서비스 분리 실행만 가짜(바로 종료 코드 1 로 끝나며 service.log 에 OpenSSL 줄을 남김)다."""
        boxes = []
        out = io.StringIO()
        data = self.td / "data"
        fake = {"spawn": self.dead_spawn(OPENSSL_LINE), "held_by": lambda _l: None, "read": lambda _p: None, "sleep": lambda s: None}
        with mock.patch.dict(app.ensure_service.__kwdefaults__, fake), mock.patch.object(app, "_message_box", lambda t, x: boxes.append((t, x))),                 mock.patch.dict(os.environ, {app.NO_DIALOG_ENV: ""}), mock.patch.object(sys, "stdout", out):
            rc = cli.main_gui(["--data-dir", str(data), "--variant", "dev"])
        self.assertEqual(rc, 1, out.getvalue())
        self.assertEqual(len(boxes), 1, boxes)
        self.assertIn("종료 코드 1", boxes[0][1])
        self.assertIn("서비스 로그의 마지막 줄", boxes[0][1])
        self.assertIn(OPENSSL_LINE, boxes[0][1])
        self.assertIn(OPENSSL_LINE, out.getvalue())

    def test_no_window_flow_prints_the_tail_on_the_console(self):
        p = self.paths()
        deps = app.Deps(ensure_service=lambda paths, forward, serve_args, wait_s: self.ensure(paths, self.dead_spawn(OPENSSL_LINE)), say=lambda m: None, pid=1)
        shown = []
        rc = app.run(p, no_window=True, deps=deps, notify=lambda t, x: shown.append(x))
        self.assertEqual(rc, 1)
        self.assertIn(OPENSSL_LINE, shown[0])


class InstallStartTest(tal.Base):
    """`wask install` 끝의 서비스 자동 시작. 진짜 서비스는 띄우지 않는다(가짜 `ensure_service`)."""

    def setUp(self):
        super().setUp()
        self.start_mock.stop()                                                  # test_addon_link.Base 의 막이를 풀고 진짜 함수를 쓴다(아래에서 안쪽을 가짜로)
        self.addCleanup(self.start_mock.start)                                   # (Base 의 addCleanup 이 stop 을 다시 부르므로 짝을 맞춘다)
        self.ensured = []
        self.fake_info = {"schema": 1, "service": "WowAskService", "pid": 99, "url": "http://127.0.0.1:18007/"}
        self.service_state = None                                               # service_info.read 의 값(떠 있는 서비스)

        def ensure(paths, forward=(), serve_args=(), **kw):
            self.ensured.append((paths, list(forward), list(serve_args), kw))
            return self.fake_info
        self.ensure_fn = ensure
        for p in (mock.patch.object(app, "ensure_service", lambda *a, **k: self.ensure_fn(*a, **k)),
                  mock.patch("wask.service_info.read", lambda paths: self.service_state)):
            p.start()
            self.addCleanup(p.stop)

    def test_install_starts_the_service_once_with_the_installed_layout_options(self):
        rc, out = self.install()
        self.assertEqual(rc, 0, out)
        self.assertEqual(len(self.ensured), 1)
        paths, forward, serve_args, kw = self.ensured[0]
        self.assertEqual(paths.variant, "prod")
        self.assertEqual(forward[:2], ["--game-root", str(self.game)])          # 연결한 AddOns 의 게임 폴더
        self.assertIn("--data-dir", forward)
        self.assertIn("--resource-dir", forward)
        self.assertEqual(serve_args, [])
        self.assertIn("서비스: WowAskService 를 시작했습니다", out)
        self.assertIn("http://127.0.0.1:18007/", out)
        self.assertIn("service.log", out)
        self.assertEqual(len(self.names()), tal.N)                              # 연결은 그대로 만들어졌다

    def test_no_start_does_not_start_and_says_so(self):
        rc, out = self.install("--no-start")
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.ensured, [])
        self.assertIn("--no-start 라 시작하지 않습니다", out)
        self.assertIn("`wask serve`", out)                                        # 직접 시작하는 안내가 남는다

    def test_dry_run_never_starts_or_even_looks(self):
        reads = []
        self.service_state = None
        with mock.patch("wask.service_info.read", lambda paths: reads.append(paths)):
            rc, out = self.run_cli("install", "--game-root", str(self.game), "--dry-run")
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.ensured, [])
        self.assertEqual(reads, [])
        self.assertIn("--dry-run: 아무것도 쓰지 않았습니다", out)

    def test_already_running_service_is_not_started_again(self):
        self.service_state = {"service": "WowAskService", "pid": 4321, "url": "http://127.0.0.1:18000/"}
        rc, out = self.install()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.ensured, [])
        self.assertIn("이미 실행 중이라 시작하지 않습니다", out)
        self.assertIn("4321", out)

    def test_start_failure_does_not_undo_the_install_and_keeps_the_exit_code(self):
        msg = f"서비스가 시작하지 못하고 끝났습니다(종료 코드 1). 로그: D:\\x\\service.log\n서비스 로그의 마지막 줄:\n{OPENSSL_LINE}"

        def boom(*a, **k):
            raise app.ServiceError(msg)
        self.ensure_fn = boom
        rc, out = self.install()
        self.assertEqual(rc, 0, out)                                             # 종료 코드는 기존 규칙(정상 0)
        self.assertEqual(len(self.names()), tal.N)                               # 연결이 지워지지 않았다
        self.assertIsNotNone(self.marker())                                      # 연결 기록도 남아 있다
        self.assertIn("설치는 끝났지만 서비스를 시작하지 못했습니다", out)
        self.assertIn("종료 코드 1", out)
        self.assertIn(OPENSSL_LINE, out)
        self.assertIn("service.log", out)

    def test_unexpected_exception_in_start_is_reported_as_a_fact_and_install_still_succeeds(self):
        def boom(*a, **k):
            raise PermissionError(13, "쓸 수 없다")
        self.ensure_fn = boom
        rc, out = self.install()
        self.assertEqual(rc, 0, out)
        self.assertIn("PermissionError", out)
        self.assertEqual(len(self.names()), tal.N)

    def test_a_failed_install_does_not_start(self):
        (self.addons / "WowAsk").mkdir()                                         # 겹치는 폴더(WowAsk.toc 없음)
        rc, out = self.install()
        self.assertEqual(rc, 1, out)
        self.assertEqual(self.ensured, [])

    def test_cancelled_install_does_not_start(self):
        rc, out = self.run_cli("install", "--game-root", str(self.game), stdin=["n"])
        self.assertEqual(rc, 1, out)
        self.assertEqual(self.ensured, [])

    def test_dev_variant_does_not_start(self):
        rc, out = self.install("--variant", "dev")
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.ensured, [])

    def test_ctrl_c_while_waiting_returns_130_and_keeps_the_links(self):
        def interrupt(*a, **k):
            raise KeyboardInterrupt
        self.ensure_fn = interrupt
        rc, out = self.install()
        self.assertEqual(rc, 130, out)
        self.assertEqual(len(self.names()), tal.N)
        self.assertIsNotNone(self.marker())

    def test_start_runs_after_the_links_and_shortcuts_are_recorded(self):
        seen = []

        def ensure(paths, forward=(), serve_args=(), **kw):
            seen.append((len(self.names()), self.marker() is not None))
            return self.fake_info
        self.ensure_fn = ensure
        self.install()
        self.assertEqual(seen, [(tal.N, True)])

    def test_a_failed_shortcut_step_still_starts_the_service_and_keeps_exit_code_1(self):
        """정책: 연결이 끝난 뒤에는 바로가기 단계가 실패(종료 코드 1)해도 서비스를 시작한다. 종료 코드는 1 그대로다."""
        from types import SimpleNamespace
        item = SimpleNamespace(state="new", kind="desktop", path="x")
        with mock.patch.object(cli, "_shortcut_plan", lambda a, paths, marker: ([item], "waskw.exe")), \
                mock.patch.object(cli, "_apply_shortcuts", lambda *a, **k: 1):
            rc, out = self.install()
        self.assertEqual(rc, 1, out)
        self.assertEqual(len(self.ensured), 1)
        self.assertIn("서비스: WowAskService 를 시작했습니다", out)
        self.assertEqual(len(self.names()), tal.N)

    def test_ctrl_c_in_the_shortcut_step_does_not_start_the_service(self):
        from types import SimpleNamespace
        item = SimpleNamespace(state="new", kind="desktop", path="x")
        with mock.patch.object(cli, "_shortcut_plan", lambda a, paths, marker: ([item], "waskw.exe")), \
                mock.patch.object(cli, "_apply_shortcuts", lambda *a, **k: 130):
            rc, out = self.install()
        self.assertEqual(rc, 130, out)
        self.assertEqual(self.ensured, [])

    def test_the_install_start_marks_service_log_as_started_by_wask_install(self):
        self.install()
        spawn = self.ensured[0][3]["spawn"]
        calls = []
        with mock.patch.object(app, "spawn_service", lambda *a, **k: calls.append((a, k)) or mock.Mock(pid=1)):
            spawn("P", ["--x"], ["--y"])
        self.assertEqual(calls, [(("P", ["--x"], ["--y"]), {"starter": "wask install"})])

    def test_spawn_service_writes_the_starter_in_the_mark_line(self):
        for starter, kw in (("wask app", {}), ("wask install", {"starter": app.STARTER_INSTALL})):
            with self.subTest(starter=starter):
                td = Path(tal.tempfile.mkdtemp(prefix="wask_mark_", dir=os.environ.get("WASK_TEST_TMP") or None))
                self.addCleanup(tal.shutil.rmtree, td, True)
                p = wp.Paths.dev(None, td, variant="dev")
                app.spawn_service(p, popen=lambda cmd, **k: mock.Mock(pid=1), **kw)
                first = (p.log_dir / "service.log").read_text(encoding="utf-8").splitlines()[0]
                self.assertTrue(first.endswith(f"--- {starter} 이 서비스를 시작합니다 ---"), first)

    def test_timeout_is_reported_as_still_starting_and_does_not_suggest_wask_serve(self):
        def slow(*a, **k):
            raise app.ServiceTimeout("서비스가 30초 안에 준비되지 않았습니다. 시작 중일 수 있으니 잠시 뒤 다시 실행하거나 로그를 보세요: D:\\x\\service.log")
        self.ensure_fn = slow
        rc, out = self.install()
        self.assertEqual(rc, 0, out)
        self.assertIn("서비스가 아직 준비되지 않았습니다", out)
        self.assertNotIn("시작하지 못했습니다", out)
        tail = out[out.index("다음 할 일"):]
        self.assertIn("잠시 뒤 `waskw` 를 실행합니다", tail)                    # 바로가기를 만들지 않았으니 아이콘 얘기는 없다
        self.assertNotIn("바탕화면", tail)
        self.assertNotIn("시작 메뉴", tail)
        self.assertIn("`wask doctor`", tail)
        self.assertNotIn("`wask serve`", tail)
        self.assertEqual(len(self.names()), tal.N)

    def pending_with_shortcuts(self, kinds, states="new", apply_rc=0, stdin=None):
        """타임아웃 설치의 "다음 할 일" 줄. 바로가기 계획·적용은 가짜(진짜 PowerShell 에 닿지 않는다)."""
        from types import SimpleNamespace
        items = [SimpleNamespace(state=states, kind=k, path=k) for k in kinds]

        def slow(*a, **k):
            raise app.ServiceTimeout("서비스가 30초 안에 준비되지 않았습니다")
        self.ensure_fn = slow
        with mock.patch.object(cli, "_shortcut_plan", lambda a, paths, marker: (items, "waskw.exe")), \
                mock.patch.object(cli, "_apply_shortcuts", lambda *a, **k: apply_rc):
            if stdin is None:
                rc, out = self.install()
            else:
                rc, out = self.run_cli("install", "--game-root", str(self.game), stdin=stdin)
        return rc, out[out.index("다음 할 일"):]

    def test_pending_hint_names_the_desktop_icon_only_when_it_exists(self):
        rc, tail = self.pending_with_shortcuts(["desktop", "programs"])
        self.assertEqual(rc, 0, tail)
        self.assertIn("바탕화면의 와스크 아이콘(또는 `waskw`)을 실행합니다", tail)
        rc, tail = self.pending_with_shortcuts(["desktop"], states="same")                  # 이미 같은 것으로 있어도 있는 것이다
        self.assertIn("바탕화면의 와스크 아이콘", tail)

    def test_pending_hint_falls_back_to_the_start_menu_then_to_waskw(self):
        rc, tail = self.pending_with_shortcuts(["programs"])
        self.assertIn("시작 메뉴의 와스크(또는 `waskw`)를 실행합니다", tail)
        self.assertNotIn("바탕화면", tail)
        rc, tail = self.pending_with_shortcuts(["desktop", "programs"], states="conflict")  # 남의 것이 있어 하나도 만들지 않았다
        self.assertIn("잠시 뒤 `waskw` 를 실행합니다", tail)
        self.assertNotIn("바탕화면", tail)

    def test_pending_hint_has_no_icon_when_the_shortcut_step_failed_or_was_declined(self):
        rc, tail = self.pending_with_shortcuts(["desktop"], apply_rc=1)                     # 바로가기 단계 실패(종료 코드 1)
        self.assertEqual(rc, 1, tail)
        self.assertIn("잠시 뒤 `waskw` 를 실행합니다", tail)
        self.assertNotIn("바탕화면", tail)
        rc, tail = self.pending_with_shortcuts(["desktop"], stdin=["y", "n"])               # 연결 y, 바로가기 n
        self.assertEqual(rc, 0, tail)
        self.assertIn("잠시 뒤 `waskw` 를 실행합니다", tail)
        self.assertNotIn("바탕화면", tail)

    def test_pending_hint_has_no_icon_without_the_window_exe_or_with_no_shortcuts_option(self):
        def slow(*a, **k):
            raise app.ServiceTimeout("서비스가 30초 안에 준비되지 않았습니다")
        self.ensure_fn = slow
        with mock.patch.object(cli, "_shortcut_plan", lambda a, paths, marker: ([], None)):          # 창 시작 파일이 없어 바로가기 계획이 비어 있다
            rc, out = self.install()
        self.assertNotIn("바탕화면", out[out.index("다음 할 일"):])
        rc, out = self.install("--no-shortcuts")
        self.assertEqual(rc, 0, out)
        self.assertNotIn("바탕화면", out[out.index("다음 할 일"):])

    def test_a_dead_service_still_suggests_wask_serve(self):
        def boom(*a, **k):
            raise app.ServiceError("서비스가 시작하지 못하고 끝났습니다(종료 코드 1). 로그: D:\\x\\service.log")
        self.ensure_fn = boom
        rc, out = self.install()
        self.assertEqual(rc, 0, out)
        self.assertIn("`wask serve`", out[out.index("다음 할 일"):])

    def test_relative_path_options_reach_the_service_as_absolute_paths(self):
        """작업 폴더가 사용자 데이터 폴더인 서비스에 상대 경로를 그대로 주면 `user\\user` 같은 엉뚱한 폴더가 된다."""
        old = os.getcwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, old)
        rel = lambda p: os.path.relpath(p, self.root)                              # noqa: E731
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cli.main(["install", "--resource-dir", rel(self.res), "--data-dir", rel(self.user), "--game-root", rel(self.game) + os.sep, "--yes"])
        self.assertEqual(rc, 0, buf.getvalue())
        forward = self.ensured[0][1]
        want = {"--game-root": os.path.abspath(self.game), "--resource-dir": os.path.abspath(self.res), "--data-dir": os.path.abspath(self.user)}
        for flag, val in want.items():
            got = forward[forward.index(flag) + 1]
            self.assertTrue(os.path.isabs(got), (flag, got))
            self.assertEqual(os.path.normcase(os.path.realpath(got)), os.path.normcase(os.path.realpath(val)), flag)
            self.assertNotIn("..", got)

    def test_the_wait_is_bounded(self):
        self.install()
        self.assertEqual(self.ensured[0][3]["wait_s"], cli.INSTALL_START_WAIT_S)
        self.assertLessEqual(cli.INSTALL_START_WAIT_S, 60)

    def test_parser_and_help_know_no_start(self):
        a = cli.build_parser().parse_args(["install", "--no-start"])
        self.assertTrue(a.no_start)
        self.assertFalse(cli.build_parser().parse_args(["install"]).no_start)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), self.assertRaises(SystemExit):
            cli.main(["install", "--help"])
        self.assertIn("--no-start", buf.getvalue())

    def test_the_real_helper_is_not_the_test_double(self):
        self.assertIs(cli.start_service_after_install, REAL_START)


class ServiceForwardTest(tas.TmpCase):
    """`wask app`/`waskw` 가 시작할 서비스에 넘기는 옵션도 절대 경로다(서비스의 작업 폴더는 데이터 폴더다)."""

    def test_service_forward_makes_paths_absolute_and_leaves_the_variant(self):
        from types import SimpleNamespace
        a = SimpleNamespace(resource_dir="res", data_dir="user", variant="dev")
        old = os.getcwd()
        os.chdir(self.td)
        self.addCleanup(os.chdir, old)
        got = cli._service_forward(a, "game")
        self.assertEqual(got, ["--game-root", os.path.abspath("game"), "--resource-dir", os.path.abspath("res"), "--data-dir", os.path.abspath("user"), "--variant", "dev"])
        self.assertEqual(cli._service_forward(SimpleNamespace(resource_dir=None, data_dir="", variant=None)), [])
        self.assertEqual(cli._service_forward(SimpleNamespace(resource_dir=None, data_dir="a/../b", variant=None)), ["--data-dir", os.path.abspath("b")])

    def test_wask_app_passes_absolute_data_dir_to_the_service_start(self):
        seen = {}

        def fake_run(paths, **kw):
            seen.update(kw)
            return 0
        old = os.getcwd()
        os.chdir(self.td)
        self.addCleanup(os.chdir, old)
        with mock.patch.object(app, "run", fake_run), contextlib.redirect_stdout(io.StringIO()):
            rc = cli.main(["app", "--no-window", "--data-dir", "user", "--variant", "dev", "--", "--fake"])
        self.assertEqual(rc, 0)
        self.assertEqual(seen["forward"], ["--data-dir", os.path.abspath("user"), "--variant", "dev"])
        self.assertEqual(seen["serve_args"], ["--fake"])


@unittest.skipUnless(WIN, "Windows")
class RealStartTest(tas.TmpCase):
    """진짜 분리 프로세스: `start_service_after_install` 이 `--fake` 서비스를 한 번 띄우고, 두 번째는 건너뛴다."""

    def setUp(self):
        super().setUp()
        self.data = self.td / "data"
        self.game = self.td / "game"
        (self.game / "Logs").mkdir(parents=True)
        self.pids = set()
        self.addCleanup(self.kill)
        # TmpCase 가 막아 둔 분리 실행을 이 시험에서만 푼다(서비스는 --fake, 임시 폴더, OS 가 고른 포트)
        p = mock.patch.dict(app.spawn_service.__kwdefaults__, {"popen": subprocess.Popen})
        p.start()
        self.addCleanup(p.stop)
        self.paths_ = wp.Paths.dev(None, self.data, variant="dev")
        self.forward = ["--data-dir", str(self.data), "--variant", "dev"]
        self.serve = ["--fake", "--no-wowdb", "--no-local", "--no-collect", "--game-root", str(self.game), "--dashboard-port", "0", "--max-seconds", "120"]

    def kill(self):
        for pid in self.pids:
            subprocess.run(["taskkill", "/PID", str(pid), "/F", "/T"], capture_output=True)

    def test_first_call_starts_second_call_skips_and_the_service_outlives_the_caller(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch.dict(os.environ, {KEY: str(self.td / "ssl.log")}):
            state = REAL_START(self.paths_, self.forward, self.serve, wait_s=90)
        self.assertEqual(state, "started", out.getvalue())
        info = json.loads((self.data / "service.json").read_text(encoding="utf-8"))
        self.pids.add(info["pid"])
        self.assertIn(info["url"], out.getvalue())
        out2 = io.StringIO()
        with contextlib.redirect_stdout(out2):
            state2 = REAL_START(self.paths_, self.forward, self.serve, wait_s=90)
        self.assertEqual(state2, "running", out2.getvalue())
        self.assertEqual(json.loads((self.data / "service.json").read_text(encoding="utf-8"))["pid"], info["pid"])
        log = (self.data / "ask" / "logs" / "service.log").read_text(encoding="utf-8")
        self.assertEqual(log.count("서비스를 시작합니다"), 1)
        self.assertFalse((self.td / "ssl.log").exists())

    def test_a_service_that_dies_at_start_is_reported_with_its_last_log_line(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            state = REAL_START(self.paths_, self.forward, ["--no-such-option"], wait_s=60)
        self.assertEqual(state, "failed", out.getvalue())
        text = out.getvalue()
        self.assertIn("설치는 끝났지만 서비스를 시작하지 못했습니다", text)
        self.assertIn("종료 코드 2", text)
        self.assertIn("unrecognized arguments", text)                            # service.log 의 마지막 줄


if __name__ == "__main__":
    unittest.main()
