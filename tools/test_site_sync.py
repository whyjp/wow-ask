"""한국어와 영어 랜딩 페이지가 한 원천에서 어긋나지 않게 만들어지는지 본다.

    python -X utf8 -m unittest tools.test_site_sync

원천: tools/site/template.html(구조), tools/site/i18n/ko.json 과 en.json(문장), tools/site/install_steps.json(설치 단계). 생성은 tools/build_site.py.
"""
import json
import re
import shutil
import tempfile
import unittest
from collections import Counter

from tools import build_site as bs
from tools import publish_pages as pp

I18N = bs.SRC / "i18n"
HANGUL = re.compile(r"[가-힣]")
LATIN = re.compile(r"[A-Za-z]")
TAG = re.compile(r"<[^>]+>")
# 영어 문자열이 한국어와 같아도 되는 키(언어 이름 등)
SAME_OK = set()
BUILDER_KEYS = ("inst.", "m.")   # 템플릿이 아니라 빌더가 쓰는 키


def load(lang):
    return json.loads((I18N / f"{lang}.json").read_text(encoding="utf-8"))


def template_keys():
    text = (bs.SRC / "template.html").read_text(encoding="utf-8")
    for svg in (bs.SRC / "diagrams").glob("*.svg"):
        text += svg.read_text(encoding="utf-8")
    return set(re.findall(r"\{\{@?([a-z]+\.[0-9a-z_]+)\}\}", text))


def inline_tags(s):
    """문장 안 인라인 태그(속성 포함) 목록. 순서는 번역에서 바뀔 수 있어 개수 집합으로 비교한다."""
    return Counter(re.sub(r"\s+", " ", t) for t in TAG.findall(s))


def code_texts(s):
    return Counter(re.findall(r"<code[^>]*>(.*?)</code>", s, flags=re.S))


def placeholders(s):
    return Counter(re.findall(r"@@[A-Z_]+@@", s))


def hangul_share(s):
    s = re.sub(r"<code[^>]*>.*?</code>", "", s, flags=re.S)
    s = TAG.sub("", s)
    h, a = len(HANGUL.findall(s)), len(LATIN.findall(s))
    return h / (h + a) if h + a else 0.0


class KeysCase(unittest.TestCase):
    def setUp(self):
        self.ko, self.en = load("ko"), load("en")
        self.steps = bs.load_steps()

    def test_key_sets_match(self):
        self.assertEqual(sorted(set(self.ko) - set(self.en)), [], "영어에 없는 키")
        self.assertEqual(sorted(set(self.en) - set(self.ko)), [], "한국어에 없는 키")

    def test_build_rejects_non_https_link(self):
        """빌더는 link.url 이 https:// 로 시작하지 않으면 버튼을 만들지 않는다(검증은 publish_pages 에도 있다. 한 곳이 비어도 javascript: 같은 주소가 속성에 들어가지 않는다)."""
        import copy
        for bad in ("javascript:alert(1)", "http://www.curseforge.com/wow/addons/wowask", "curseforge://install?addonId=1", ""):
            steps = copy.deepcopy(self.steps)
            next(s for s in steps if s["id"] == "addon")["link"]["url"] = bad
            with self.assertRaises(ValueError, msg=bad):
                bs.install_html("ko", self.ko, steps)
        self.assertIn('href="https://www.curseforge.com/wow/addons/wowask"', bs.install_html("en", self.en, self.steps))

    def test_install_steps_both_languages(self):
        """설치 단계는 install_steps.json 한 곳에 두 언어가 함께 있다. 영어 문장에 한글 문장이 남지 않고, 묶음 제목 키가 i18n 에 있다."""
        for s in self.steps:
            for lang in ("ko", "en"):
                self.assertEqual(set(s[lang]), {"title", "desc"}, (s["id"], lang))
            self.assertNotEqual(s["ko"]["title"], s["en"]["title"], s["id"])
            self.assertLessEqual(hangul_share(s["en"]["title"] + " " + s["en"]["desc"]), 0.5, s["id"])
        for g, _ in bs.step_groups(self.steps):
            for k in (f"inst.g{g}.t", f"inst.g{g}.d"):
                self.assertIn(k, self.ko)
        self.assertFalse([k for k in self.en if k.startswith("step.")], "단계 문장은 i18n 이 아니라 install_steps.json 에 둔다")

    def test_template_uses_every_key(self):
        used = template_keys()
        for k in self.ko:
            if k.startswith(BUILDER_KEYS):
                continue
            self.assertIn(k, used, f"템플릿이 쓰지 않는 키: {k}")
        for k in used:
            self.assertIn(k, self.ko, f"ko.json 에 없는 키: {k}")

    def test_no_empty_or_untranslated(self):
        for k, v in self.en.items():
            self.assertTrue(v.strip(), f"빈 번역: {k}")
            if k in SAME_OK or k not in self.ko:
                continue
            if HANGUL.search(re.sub(r"<code[^>]*>.*?</code>", "", self.ko[k], flags=re.S)):
                self.assertNotEqual(v, self.ko[k], f"번역하지 않음: {k}")
        for k, v in self.en.items():
            self.assertLessEqual(hangul_share(v), 0.5, f"한글 문장이 남음({k}): {v[:80]}")

    def test_inline_structure_matches(self):
        """태그(속성 포함), <code> 안 글자, 자리표시자는 두 언어가 같다. 링크 주소와 명령은 한 곳의 값을 따른다."""
        for k, ko in self.ko.items():
            en = self.en[k]
            self.assertEqual(inline_tags(ko), inline_tags(en), f"인라인 태그가 다름: {k}")
            self.assertEqual(code_texts(ko), code_texts(en), f"<code> 안 글자가 다름: {k}")
            self.assertEqual(placeholders(ko), placeholders(en), f"자리표시자가 다름: {k}")

    def test_attribute_keys_have_no_quotes(self):
        text = (bs.SRC / "template.html").read_text(encoding="utf-8")
        for k in re.findall(r'="\{\{@([a-z]+\.[0-9a-z_]+)\}\}"', text):
            self.assertNotIn('"', self.en[k], k)
            self.assertNotIn('"', self.ko[k], k)


class PagesCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ko = (pp.SITE_DIR / "index.html").read_text(encoding="utf-8")
        cls.en = (pp.SITE_DIR / "en" / "index.html").read_text(encoding="utf-8")

    def test_generated_pages_are_current(self):
        self.assertEqual(bs.main(["--check"]), 0, "site/ 가 원천과 다르다. python -X utf8 tools/build_site.py 를 다시 돌린다")

    @staticmethod
    def attrs(page, name):
        return re.findall(r'\b%s="([^"]*)"' % name, page)

    @staticmethod
    def norm_path(p):
        p = p[3:] if p.startswith("../") else p
        p = p.replace("img/promo/en/", "img/promo/ko/")   # 소개 카드는 언어별 폴더(ko/en)에 같은 번호로 둔다
        return re.sub(r"-en\.png$", ".png", p)       # 영문 화면 캡처(`-en.png`)는 같은 그림 자리의 영문판

    def test_same_structure(self):
        self.assertEqual(self.attrs(self.ko, "id"), self.attrs(self.en, "id"), "id 목록과 순서")
        self.assertEqual(len(re.findall(r'class="view-link"', self.ko)), 14)
        self.assertEqual(len(re.findall(r'class="view-link"', self.en)), 14)
        self.assertEqual(re.findall(r"<(h[1-4]|section|table|figure|figcaption|li|tr|td|th)\b", self.ko),
                         re.findall(r"<(h[1-4]|section|table|figure|figcaption|li|tr|td|th)\b", self.en), "요소 순서와 개수")

    def test_same_images_commands_links(self):
        self.assertEqual([self.norm_path(p) for p in self.attrs(self.ko, "src")], [self.norm_path(p) for p in self.attrs(self.en, "src")], "이미지와 스크립트 경로")
        cmds = lambda page: re.findall(r'<code id="cmd-[^"]+">(.*?)</code>', page, flags=re.S)
        self.assertEqual(cmds(self.ko), cmds(self.en), "설치 명령")
        self.assertEqual(len(cmds(self.ko)), 5)   # uv, uv tool install, wask install, wask uninstall, uv tool uninstall
        skip = {"./", "../", "en/"}
        links = lambda page: [self.norm_path(h) for h in re.findall(r"<a [^>]*?href=\"([^\"]*)\"", page) if h not in skip]
        self.assertEqual(links(self.ko), links(self.en), "링크 목록")
        self.assertEqual(Counter(re.findall(r'class="(badge [^"]+|tag [^"]+)"', self.ko)), Counter(re.findall(r'class="(badge [^"]+|tag [^"]+)"', self.en)), "배지 종류와 개수")

    def test_architecture_svg_same_shapes(self):
        """구조도는 한 파일(tools/site/diagrams/architecture.svg)에서 만든다. 두 페이지의 도형 구조(요소, 좌표, 클래스, 화살표 id)는 같고 글자만 다르다."""
        def svg(page):
            m = re.search(r"<svg viewBox=\"0 0 960 400\".*?</svg>", page, flags=re.S)
            self.assertIsNotNone(m)
            return m.group(0)
        ko, en = svg(self.ko), svg(self.en)
        strip = lambda x: re.sub(r">[^<]+<", "><", x)
        self.assertEqual(strip(ko), strip(en), "도형 구조가 다름")
        self.assertIn("aria-labelledby=\"dgT dgD\"", en)
        for tag in ("title", "desc"):
            kt = re.search(r"<%s[^>]*>(.*?)</%s>" % (tag, tag), ko, flags=re.S).group(1)
            et = re.search(r"<%s[^>]*>(.*?)</%s>" % (tag, tag), en, flags=re.S).group(1)
            self.assertTrue(et.strip() and not HANGUL.search(et), f"영문 SVG 의 {tag} 가 번역되지 않음")
            self.assertNotEqual(kt, et)
        self.assertFalse(HANGUL.search(re.sub(r"<[^>]+>", "", en)), "영문 SVG 에 한글이 남음")
        src = (bs.SRC / "diagrams" / "architecture.svg").read_text(encoding="utf-8")
        dg = set(re.findall(r"\{\{(dg\.[0-9]+)\}\}", src))
        self.assertEqual(dg, {k for k in load("ko") if k.startswith("dg.") and "@" not in k} , "dg.* 키와 SVG 원천이 다름")

    def test_english_page_has_no_korean_prose(self):
        """영어 페이지 본문 줄마다 한글 비율이 낮다. 게임 안 화면 글자(버튼, 탭 이름)는 한국어로 두므로 비율로 본다. <code>, <pre>, 언어 링크는 제외."""
        body = self.en.split("<body>", 1)[1]
        body = re.sub(r"<(code|pre|script|style)\b.*?</\1>", "", body, flags=re.S)
        body = re.sub(r"<a [^>]*lang=\"ko\"[^>]*>.*?</a>", "", body, flags=re.S)
        body = re.sub(r"</?(b|a|span|em|i|strong|small)\b[^>]*>", "", body)
        bad = []
        for line in TAG.sub("\n", body).splitlines():
            h, a = len(HANGUL.findall(line)), len(LATIN.findall(line))
            if h and h / (h + a) > 0.5 and line.strip() != "한국어":
                bad.append(line.strip()[:100])
        self.assertEqual(bad, [], "영어 페이지에 한국어 문장이 남음")

    def test_one_sentence_per_line(self):
        """문장 끝 마침표 뒤에는 줄을 바꾼다. 같은 줄에 다음 문장이 오면 위반이다.
        예외: 굵은 짧은 라벨(<b>라벨.</b> 문장), 약어(e.g., i.e.), 번호(1. 항목), 코드·제목·버튼·SVG 글자."""
        for lang, page in (("ko", self.ko), ("en", self.en)):
            body = page.split("<body>", 1)[1]
            toks = re.split(r"(<[^>]*>)", body)
            depth, bad = {}, []
            for i, t in enumerate(toks):
                if t.startswith("<"):
                    m = re.match(r"<(/?)([a-zA-Z0-9]+)", t)
                    if m and m.group(2).lower() in bs.SKIP and not t.endswith("/>"):
                        key = m.group(2).lower()
                        depth[key] = depth.get(key, 0) + (-1 if m.group(1) else 1)
                    continue
                if any(v > 0 for v in depth.values()) or not t.strip():
                    continue
                prev = toks[i - 1] if i else ""
                node = t
                if bs.INLINE_CLOSE.match(prev):
                    node = t   # 닫는 태그 바로 뒤의 ". 다음 문장"도 같은 규칙으로 잡힌다(앞 글자가 없으므로 번호·약어 예외에 걸리지 않는다)
                for m in re.finditer(r"(?<![0-9])\.[ 	]+(?=[A-Z가-힣“\"(\[])", node):
                    pre = node[max(0, m.start() - 6):m.start()]
                    if re.search(r"(?:e\.g|i\.e|vs|No|Fig)$", pre):
                        continue
                    bad.append(f"{lang}: {node[max(0, m.start() - 30):m.end() + 20]!r}")
                # 문장 끝(다, 요 + 마침표) 바로 뒤에 코드(<code>)로 시작하는 문장이 이어지면 거기서도 줄을 바꾼다(글자 덩어리가 공백으로 끝나 위 검사가 못 잡는다)
                nxt = toks[i + 1] if i + 1 < len(toks) else ""
                if lang == "ko" and re.search(r"[다요]\.[ 	]+$", t) and re.match(r"<code[\s>]", nxt, re.I):
                    bad.append(f"{lang}: 코드로 시작하는 다음 문장이 같은 줄에 있다 {t[-30:]!r}")
                # 굵은 글씨가 문장이면 그 뒤에서 줄을 바꾼다
                if re.match(r"</b\s*>", prev, re.I) and i >= 2 and bs.is_bold_sentence(toks[i - 2], lang == "ko")                         and t[:1].isspace():
                    bad.append(f"{lang}: 굵은 문장 뒤에 줄바꿈이 없다 {toks[i - 2][:40]!r}")
            self.assertEqual(bad, [], "한 줄에 문장 하나 규칙 위반")

    def test_pending_images_are_managed_in_one_place(self):
        """사이트에 파일이 없는 그림은 tools/site/pending_images.json 한 곳에만 적고, 그런 그림이 든 figure 는 통째로 빠진다.
        파일이 생기면 목록에 남아 있어도 나타나고, 목록에 없는 누락은 publish_pages 가 막는다."""
        pending = bs.load_pending()
        template = (bs.SRC / "template.html").read_text(encoding="utf-8")
        srcs = set(re.findall(r'<img\b[^>]*?\bsrc="(img/[^"]+)"', template))
        self.assertEqual(sorted(set(pending) - srcs), [], "대기 목록에 있지만 원문(template.html)이 쓰지 않는 그림")
        for page in (self.ko, self.en):
            for rel in srcs:
                exists = (pp.SITE_DIR / rel).is_file()
                with self.subTest(rel=rel):
                    if exists:
                        self.assertIn(rel, page)
                    elif rel in pending:
                        self.assertNotIn(rel, page, "파일이 없는 대기 그림이 페이지에 남았다")
                    else:
                        self.fail(f"사이트에 없는 그림이 대기 목록에도 없다: {rel}")
        # 한 figure 에 일부만 대기면 오류, 모두 대기면 통째로 뺀다
        two = '<figure id="x"><img src="img/a.png" alt=""><img src="img/b.png" alt=""></figure>'
        with self.assertRaises(ValueError):
            bs.drop_pending_figures(two, pending={"img/a.png": ""}, site=self.tmp_site())
        src = "<p>가</p>" + chr(10) + "  " + two + chr(10) + "<p>나</p>"
        out, dropped = bs.drop_pending_figures(src, pending={"img/a.png": "", "img/b.png": ""}, site=self.tmp_site())
        self.assertEqual(out, "<p>가</p>" + chr(10) + "<p>나</p>")
        self.assertEqual(dropped, ["img/a.png", "img/b.png"])

    def tmp_site(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        return d

    def test_all_seven_settings_tabs_are_introduced(self):
        """설정 창의 탭 7개가 모두 표에 소개돼 있다(애드온 Settings.lua 의 탭 이름과 같은 순서). 설치 탭은 없고, 기본 탭 줄이 설치 방법 버튼을 소개한다."""
        ko_tabs = ["기본", "페르소나", "연동", "알림", "기억", "라이선스", "정보"]
        lua = (bs.REPO / "dev" / "WowAsk" / "UI" / "Settings.lua").read_text(encoding="utf-8")
        specs = lua[lua.index("local TAB_SPECS"):]
        specs = specs[:specs.index("\n}\n")]
        self.assertEqual(re.findall(r'\{ id = "[a-z]+", label = (?:N\()?"([^"]+)"', specs), ko_tabs, "애드온의 탭 이름과 순서")
        for page in (self.ko, self.en):
            row = re.search(r'id="settings-tabs".*?<tr><td class="k">[^<]*기본[^<]*</td>(.*?)</tr>', page, re.S).group(1)
            self.assertIn("<code>설치 방법</code>", row)
        m = re.search(r'id="settings-tabs".*?</table>', self.ko, re.S)
        self.assertTrue(m, "설정 창의 탭 표가 없다")
        self.assertEqual(re.findall(r'<td class="k">([^<]+)</td>', m.group(0)), ko_tabs)
        m = re.search(r'id="settings-tabs".*?</table>', self.en, re.S)
        firsts = re.findall(r'<td class="k">([^<]+)</td>', m.group(0))
        self.assertEqual([re.search(r"[(]([^)]+)[)]", t).group(1) for t in firsts], ko_tabs)

    def test_language_labels(self):
        self.assertIn('lang="ko"', self.ko.split("<head>", 1)[0])
        self.assertIn('lang="en"', self.en.split("<head>", 1)[0])
        for page in (self.ko, self.en):
            self.assertEqual(len(re.findall(r'class="btn btn-ghost btn-sm toggle" href="[^"]*" lang="(ko|en)"', page)), 2)


if __name__ == "__main__":
    unittest.main()
