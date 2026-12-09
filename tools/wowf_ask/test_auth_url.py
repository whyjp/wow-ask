"""인증 주소 공통 검증기(wask/connect/auth_url.py, docs/36e 4.3): codex·agy 웹 로그인이 같은 규칙을 쓴다.

python -X utf8 -m unittest test_auth_url   (tools/wowf_ask 폴더에서. 벤더 CLI 를 부르지 않는다)
공통 사례 표(허용·거부)는 한 곳에 두고, 두 어댑터가 이 모듈을 그대로 쓰는지(자기 사본이 없는지)도 본다.
"""
import os as _os_agy
_os_agy.environ.setdefault("WASK_ENABLE_AGY", "1")   # agy 경로는 기본 꺼짐(routes.OPT_IN). 시험은 켠 상태에서 돈다
import test_support_guard as testguard

testguard.install()
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from wask.connect import agy_auth, auth_url as au, claude_cli_auth, codex_auth, web_login  # noqa: E402

GOOD = (
    "https://accounts.example.test/o/oauth2/auth?client_id=x&state=y",
    "https://a.example.test:443/p", "https://a.example.test/p", "https://xn--e1afmkfd.xn--p1ai/p", "https://a.b.example.test",
    "https://a-b.example.invalid/x", "https://a1.b2.example.invalid/x", "https://localhost.example.invalid/x", "https://a.example.localhost.invalid/x",
)
BAD = (
    # 스킴·형식
    "http://a.example.test/x", "javascript:alert(1)", "ftp://a.example.test/x", "//a.example.test/x", "https:///x", "https://", "", None, 5,
    # 사용자 정보
    "https://u:pw@a.example.test/x", "https://u@a.example.test/x",
    # IP 표기와 로컬 이름(10진·16진·8진·축약·정수형·IPv6)
    "https://127.0.0.1/x", "https://10.0.0.1/x", "https://0x7f.0.0.1/x", "https://0177.0.0.1/x", "https://127.1/x", "https://2130706433/x",
    "https://0x7f.0x0.0x0.0x1/x", "https://1.2.3.4.5/x", "https://[::1]/x", "https://[2001:db8::1]/x", "https://[::1]:443/x",
    "https://localhost/x", "https://LOCALHOST/x", "https://app.localhost/x", "https://a.b.localhost/x", "https://FOO.LOCALHOST/a",
    # 마지막 라벨
    "https://a.example.123/x", "https://a.example.0x1/x", "https://a.example.a1/x", "https://example.t/x", "https://a.b.c/x", "https://nodot/x", "https://auth",
    # 라벨 하이픈·빈 라벨
    "https://-a.example.test/x", "https://a-.example.test/x", "https://a.-b.example.test/x", "https://a..example.test/x", "https://a.example.test./x",
    "https://.a.example.test/x",
    # 포트(없음 또는 443 만)
    "https://a.example.test:8443/x", "https://a.example.test:/x", "https://a.example.test:/", "https://a.example.test:0/x", "https://a.example.test:0443/x",
    "https://a.example.test:99999/x", "https://a.example.test:x/x",
    # 문자
    "https://a.example.test/has space", "https://a.example.test/é", "https://a.example.test/한글", "https://a.example.test/\\x",
    "https://a.example.test/\x07", "https://a.example.test\n", "https://a.example。test/x", "https://%61.example.test/x",
    # 길이
    "https://" + "a" * 2100 + ".test/",
)


class SharedRulesTest(unittest.TestCase):
    def test_good_addresses_pass_unchanged_and_bad_ones_do_not(self):
        for u in GOOD:
            self.assertEqual(au.auth_url(u), u, u)
            self.assertTrue(au.valid_auth_url(u), u)
            self.assertEqual(au.find_auth_url(f"open {u}"), u, u)
        for u in BAD:
            self.assertIsNone(au.auth_url(u), u)
            self.assertFalse(au.valid_auth_url(u), u)
            if isinstance(u, str) and not any(c.isspace() for c in u):          # 한 줄에서 찾을 때 공백은 후보의 끝이다
                self.assertIsNone(au.find_auth_url(u), u)

    def test_scheme_is_lowercased(self):
        self.assertEqual(au.auth_url("HTTPS://A.EXAMPLE.TEST/p"), "https://A.EXAMPLE.TEST/p")
        self.assertEqual(au.auth_url("Https://a.example.test/P?Q=1"), "https://a.example.test/P?Q=1")
        self.assertEqual(au.find_auth_url("see HTTPS://a.example.test/p"), "https://a.example.test/p")

    def test_length_cap_is_exact(self):
        head = "https://a.example.test/"
        at_cap = head + "a" * (au.URL_MAX - len(head))
        self.assertEqual(len(at_cap), au.URL_MAX)
        self.assertEqual(au.auth_url(at_cap), at_cap)
        self.assertIsNone(au.auth_url(at_cap + "a"))

    def test_ansi_sequences_and_trailing_punctuation_are_stripped(self):
        esc = chr(27)
        u = "https://accounts.example.test/auth?a=1&b=2"
        self.assertEqual(au.find_auth_url(f"{esc}[1mOpen{esc}[0m ({esc}[4m{u}{esc}[0m)."), u)
        self.assertEqual(au.find_auth_url(f"{esc}]8;;x{esc}\\{u}"), u)                      # OSC 시퀀스(하이퍼링크)도 지운다
        for tail in (".", ",", ";", ":", "!", "?", ")", "]", "}", ">", "'", '"', ").", ")."):
            self.assertEqual(au.find_auth_url(f"({u}{tail}"), u, tail)

    def test_balanced_closing_brackets_stay_part_of_the_address(self):
        base = "https://auth.example.invalid/"
        cases = {
            f"{base}a(b)": f"{base}a(b)", f"see {base}a(b).": f"{base}a(b)", f"({base}a(b)).": f"{base}a(b)", f"{base}a(b))": f"{base}a(b)",
            f"{base}a[1]": f"{base}a[1]", f"[{base}a]": f"{base}a", f"{base}a{{x}}": f"{base}a{{x}}", f"{base}a?b=1,": f"{base}a?b=1",
        }
        for line, want in cases.items():
            self.assertEqual(au.find_auth_url(line), want, line)

    def test_a_hinted_address_beats_an_earlier_unhinted_one(self):
        docs, auth = "https://antigravity.example.test/docs/help", "https://accounts.example.test/o/oauth2/auth?client_id=x"
        self.assertEqual(au.find_auth_url(f"Docs: {docs} Sign in: {auth}"), auth)
        self.assertEqual(au.find_auth_url(f"Sign in: {auth} Docs: {docs}"), auth)
        self.assertEqual(au.find_auth_url(f"{docs} and {docs}/more"), docs)                  # 단서가 없으면 첫 유효 후보
        self.assertEqual(au.find_auth_url(f"first http://bad.example.test/x then {docs}"), docs)
        self.assertEqual(au.find_auth_urls(f"{docs} {auth}"), [docs, auth])
        self.assertEqual(au.find_auth_url(f"{docs} https://localhost/oauth"), docs)          # 단서가 있어도 검증을 못 넘으면 후보가 아니다
        self.assertEqual(au.find_auth_url("https://auth.example.invalid/docs https://h.example.invalid/x"), "https://auth.example.invalid/docs")
        self.assertEqual(au.find_auth_url("https://oauth.example.invalid/docs https://h.example.invalid/login"), "https://h.example.invalid/login")   # 호스트의 단서는 세지 않는다

    def test_every_hint_word_counts_in_path_or_query(self):
        docs = "https://d.example.test/help"
        for hint in ("oauth", "auth", "accounts", "login", "signin", "sign-in", "authorize", "client_id=1", "redirect_uri=y", "response_type=code"):
            for where in (f"https://h.example.test/{hint}", f"https://h.example.test/x?{hint}"):
                self.assertEqual(au.find_auth_url(f"{docs} {where}"), where, where)
                self.assertTrue(au.has_auth_hint(where), where)
        self.assertFalse(au.has_auth_hint("https://auth.example.test/docs"))                 # 호스트만이면 단서가 아니다

    def test_non_strings_and_empty_lines_give_nothing(self):
        for v in (None, 5, b"https://a.example.test/x", [], ""):
            self.assertEqual(au.find_auth_urls(v), [])
            self.assertIsNone(au.find_auth_url(v))
        self.assertIsNone(au.pick_auth_url([]))
        self.assertFalse(au.has_auth_hint("https://[bad"))


class AdaptersShareTheModuleTest(unittest.TestCase):
    def test_adapters_have_no_copy_of_the_rules(self):
        self.assertIs(web_login.auth_url, au)                                                # 웹 로그인 공용 흐름(claude·codex)이 이 모듈을 import 해서 쓴다
        for mod in (agy_auth, codex_auth, claude_cli_auth, web_login):
            for name in ("find_auth_url", "find_auth_urls", "valid_auth_url", "pick_auth_url", "_hinted", "has_auth_hint", "URL_MAX"):
                self.assertFalse(hasattr(mod, name), f"{mod.__name__}.{name}")


if __name__ == "__main__":
    unittest.main()
