"""와스크 CSS 패키지(css/)가 한 원천으로 대시보드와 랜딩에 쓰이고, 블리자드 자산이 들어가지 않는지 본다(docs/35).

    python -X utf8 -m unittest tools.test_css_package

- 랜딩의 모든 페이지가 같은 CSS 파일을 같은 순서로 읽고, 그 파일은 원천과 바이트가 같다(fonts.css 는 글꼴을 넣은 변환본).
- 원천과 사이트 사본이 어긋나면 build_site.py --check 가 실패한다.
- 대시보드 서버는 사본이 아니라 원천 css/ 를 서빙한다.
- CSS 가 가리키는 파일은 패키지 안의 직접 그린 SVG 와 Wanted Sans 글꼴뿐이다(블리자드 글꼴·텍스처·아이콘·로고 금지).
"""
import base64
import hashlib
import http.client
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import unquote

from tools import build_site as bs
from tools import publish_pages as pp

REPO = Path(__file__).resolve().parent.parent
CSS = REPO / "css"
SITE = REPO / "site"
LINK_RE = re.compile(r'<link rel="stylesheet" href="([^"]+)">')
# 패키지에 둘 수 있는 파일(이 밖의 파일, 특히 png/jpg/blp/tga 같은 그림과 다른 글꼴은 넣지 않는다)
ALLOWED_FILE = re.compile(r"(?:[a-z-]+\.css|LICENSE|NOTICE\.md|README\.md|assets/[a-z0-9-]+\.svg"
                          r"|assets/fonts/WantedSans-[A-Za-z]+\.subset\.woff2|assets/fonts/OFL\.txt)")
# font-family 에 올 수 있는 이름: Wanted Sans 서브셋(WantedWow)과 운영체제 기본 글꼴, 일반 이름만
ALLOWED_FONTS = {"WantedWow", "Malgun Gothic", "Apple SD Gothic Neo", "Noto Sans KR", "Consolas", "D2Coding",
                 "sans-serif", "monospace", "ui-monospace", "-apple-system", "BlinkMacSystemFont", "inherit"}
# 게임 클라이언트의 글꼴·자산 이름(어떤 형태로든 CSS 와 SVG 에 나오면 안 된다)
BLIZZARD_WORDS = re.compile(r"friz|frizqt|morpheus|skurri|arialn|blizzard|interface[\\/]|\.blp\b|\.tga\b|wowicon|zamimg|wowhead", re.I)


def css_files():
    return sorted(CSS.glob("*.css"))


def strip_comments(text):
    return re.sub(r"/\*.*?\*/", "", text, flags=re.S)


def check_css_urls(name, text, root=CSS):
    """CSS 하나의 url() 을 검사해 문제 목록을 돌려준다(변이 시험에서도 쓴다)."""
    errs = []
    for m in pp.CSS_URL_RE.finditer(strip_comments(text)):
        url = m.group(2)
        if url.startswith("data:"):
            if not url.startswith("data:image/svg+xml,") and not (name == "fonts.css" and url.startswith("data:font/woff2;")):
                errs.append(f"{name}: SVG 가 아닌 data URI: {url[:40]}")
                continue
            if url.startswith("data:image/svg+xml,"):
                svg = unquote(url[len("data:image/svg+xml,"):])
                errs += [f"{name}: data SVG: {e}" for e in check_svg_text(svg)]
            continue
        if not re.fullmatch(r"assets/(?:[a-z0-9-]+\.svg|fonts/WantedSans-[A-Za-z]+\.subset\.woff2)", url):
            errs.append(f"{name}: 패키지 assets/ 의 SVG·Wanted Sans 가 아닌 url(): {url}")
        elif not (root / url).is_file():
            errs.append(f"{name}: url() 대상이 없다: {url}")
    for fam in re.findall(r"font-family\s*:\s*([^;}]+)", strip_comments(text)) + \
            [m.group(1) for m in re.finditer(r"--font[a-z-]*\s*:\s*([^;}]+)", strip_comments(text))]:
        fam = re.sub(r"var\(\s*--[a-z-]+\s*,?", "", fam).replace(")", "")      # var(--x, 대체 글꼴 목록) 은 대체 목록만 검사한다
        for part in fam.split(","):
            n = part.strip().strip('"').strip("'")
            if n and not n.startswith("var(") and n not in ALLOWED_FONTS:
                errs.append(f"{name}: 허용 목록에 없는 글꼴: {n}")
    bare = re.sub(r"url\(\s*(['\"]?)data:.*?\1\s*\)", "url()", strip_comments(text), flags=re.S)   # 내장 SVG 의 xmlns 는 제외
    if re.search(r"@import|https?://|//[a-z0-9.-]+\.[a-z]{2,}/", bare, re.I):
        errs.append(f"{name}: @import 나 외부 주소가 있다")
    if BLIZZARD_WORDS.search(text):
        errs.append(f"{name}: 게임 자산 이름: {BLIZZARD_WORDS.search(text).group(0)}")
    return errs


def check_svg_text(svg):
    errs = []
    if not re.match(r"\s*<svg\b", svg):
        errs.append("svg 로 시작하지 않는다")
    if re.search(r"<image\b|<foreignObject\b|<script\b|@import|@font-face|<font\b", svg, re.I):
        errs.append("그림·글꼴·스크립트 요소가 있다")
    for href in re.findall(r"(?:xlink:)?href\s*=\s*['\"]([^'\"]*)['\"]", svg):
        if not href.startswith("#"):
            errs.append(f"외부 참조: {href}")
    if BLIZZARD_WORDS.search(svg):
        errs.append("게임 자산 이름")
    return errs


class PackageContentsTest(unittest.TestCase):
    def test_only_allowed_files(self):
        files = [p.relative_to(CSS).as_posix() for p in CSS.rglob("*") if p.is_file()]
        bad = [f for f in files if not ALLOWED_FILE.fullmatch(f)]
        self.assertEqual(bad, [], "패키지에 허용되지 않은 파일(그림·다른 글꼴 금지)")
        for need in ("LICENSE", "README.md", "NOTICE.md", "assets/fonts/OFL.txt", "fonts.css", "wow.css"):
            self.assertIn(need, files)

    def test_license_is_mit_and_notice_says_unaffiliated(self):
        lic = (CSS / "LICENSE").read_text(encoding="utf-8")
        self.assertTrue(lic.startswith("MIT License"))
        self.assertIn("Permission is hereby granted, free of charge", lic)
        notice = (CSS / "NOTICE.md").read_text(encoding="utf-8")
        for s in ("Blizzard Entertainment", "World of Warcraft", "비공식", "제휴", "unofficial", "not affiliated", "비영리", "non-commercial"):
            self.assertIn(s, notice)
        readme = (CSS / "README.md").read_text(encoding="utf-8")
        for s in ("MIT", "GPL-3.0", "OFL", "--gold"):
            self.assertIn(s, readme)

    def test_no_blizzard_assets_in_css(self):
        errs = []
        for p in css_files():
            errs += check_css_urls(p.name, p.read_text(encoding="utf-8"))
        self.assertEqual(errs, [])

    def test_svg_assets_are_drawn_shapes_only(self):
        errs = []
        for p in sorted((CSS / "assets").glob("*.svg")):
            errs += [f"{p.name}: {e}" for e in check_svg_text(p.read_text(encoding="utf-8"))]
        self.assertEqual(errs, [])

    def test_fonts_are_wanted_sans_woff2(self):
        fonts = sorted((CSS / "assets" / "fonts").glob("*.woff2"))
        self.assertEqual([f.name for f in fonts], ["WantedSans-Bold.subset.woff2", "WantedSans-ExtraBold.subset.woff2",
                                                    "WantedSans-Regular.subset.woff2"])
        for f in fonts:
            self.assertEqual(f.read_bytes()[:4], b"wOF2", f.name)
        self.assertIn("SIL OPEN FONT LICENSE", (CSS / "assets" / "fonts" / "OFL.txt").read_text(encoding="utf-8").upper())

    def test_mutations_are_caught(self):
        """검사 함수가 실제로 잡는지: 외부 그림, png data URI, 게임 글꼴, 외부 참조 SVG."""
        for bad in ('a{background:url("assets/x.png")}', 'a{background:url(https://example.com/a.svg)}',
                    'a{background:url("data:image/png;base64,AAAA")}', 'a{font-family:"Friz Quadrata TT"}',
                    "a{background:url(\"data:image/svg+xml,%3Csvg%3E%3Cimage href='http://x/a.png'/%3E%3C/svg%3E\")}",
                    'a{background:url("../Interface/Icons/x.blp")}', '@import "other.css";'):
            self.assertTrue(check_css_urls("x.css", bad), bad)


class SameSourceTest(unittest.TestCase):
    def test_landing_pages_use_the_source_bytes(self):
        want = [f"css/{n}" for n in bs.LANDING_CSS]
        for rel, prefix in (("index.html", ""), ("en/index.html", "../")):
            page = (SITE / rel).read_text(encoding="utf-8")
            hrefs = LINK_RE.findall(page)
            self.assertEqual(hrefs, [prefix + w for w in want], rel)
            self.assertNotIn("<style", page.split("</head>", 1)[0], "인라인 스타일 없이 css/ 의 파일만 읽는다")
        for n in bs.LANDING_CSS:
            site = hashlib.sha256((SITE / "css" / n).read_bytes()).hexdigest()
            src = (CSS / n).read_bytes()
            if n == "fonts.css":
                src = bs.inline_fonts(src.decode("utf-8")).encode("utf-8")
            self.assertEqual(site, hashlib.sha256(src).hexdigest(), n)

    def test_landing_fonts_are_the_package_fonts(self):
        text = (SITE / "css" / "fonts.css").read_text(encoding="utf-8")
        got = {hashlib.sha256(base64.b64decode(b)).hexdigest() for b in re.findall(r"base64,([A-Za-z0-9+/=]+)\)", text)}
        want = {hashlib.sha256(p.read_bytes()).hexdigest() for p in (CSS / "assets" / "fonts").glob("*.woff2")}
        self.assertEqual(got, want)
        self.assertEqual((SITE / "OFL.txt").read_bytes(), (CSS / "assets" / "fonts" / "OFL.txt").read_bytes())

    def test_dashboard_links_the_package(self):
        html = (REPO / "tools" / "wowf_ask" / "dashboard" / "index.html").read_text(encoding="utf-8")
        names = [h.rsplit("/", 1)[1] for h in LINK_RE.findall(html)]
        self.assertEqual(names, ["fonts.css", "wow.css", "dashboard.css", "dashboard-providers.css", "dashboard-playground.css", "dashboard-usage.css", "faction-horde.css"])
        for n in names:
            self.assertTrue((CSS / n).is_file(), n)
        self.assertEqual(list((REPO / "tools" / "wowf_ask" / "dashboard").rglob("*.css")), [])
        self.assertFalse((REPO / "tools" / "wowf_ask" / "dashboard" / "assets").exists())

    def test_shared_files_are_one_file(self):
        """대시보드와 랜딩이 함께 쓰는 파일(wow.css, faction-horde.css)은 사본 없이 같은 파일이다."""
        self.assertEqual(set(bs.LANDING_CSS) & {"fonts.css", "wow.css", "faction-horde.css"}, {"fonts.css", "wow.css", "faction-horde.css"})
        for n in ("wow.css", "faction-horde.css"):
            self.assertEqual((SITE / "css" / n).read_bytes(), (CSS / n).read_bytes(), n)


class LandingSegmentTest(unittest.TestCase):
    """랜딩 상단의 언어·테마 버튼 묶음(span.seg)은 wow.css 의 대시보드 세그먼트 틀(1px 테두리, 그림자)을 받지 않는다.
    받으면 .langbox 높이가 24px 에서 26px 이 되고 상단 바 항목이 움직인다(docs/35 1절, 렌더 확인은 수동)."""

    @staticmethod
    def rule(text, sel):
        body = strip_comments(text)
        found = [m.group(1) for m in re.finditer(r"(?:^|[}\s])" + re.escape(sel) + r"\s*\{([^}]*)\}", body)]
        return {k.strip(): v.strip() for d in found for k, v in (x.split(":", 1) for x in d.split(";") if ":" in x)}

    def test_wow_segment_frame_is_reset_on_landing(self):
        wow = self.rule((CSS / "wow.css").read_text(encoding="utf-8"), ".seg")
        self.assertIn("1px solid", wow.get("border", ""))   # 대시보드 틀(전제)
        land = self.rule((CSS / "landing.css").read_text(encoding="utf-8"), ".seg")
        self.assertEqual((land.get("border"), land.get("box-shadow"), land.get("border-radius"), land.get("overflow")),
                         ("0", "none", "0", "visible"))
        self.assertLess(bs.LANDING_CSS.index("wow.css"), bs.LANDING_CSS.index("landing.css"))   # 같은 명시도라 뒤에 읽혀야 이긴다


class BuildCheckTest(unittest.TestCase):
    """사이트 사본이나 원천이 바뀌면 build_site.py --check 가 1 을 돌려준다."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wask_css_"))
        self.site, self.css = self.tmp / "site", self.tmp / "css"
        shutil.copytree(SITE, self.site)
        shutil.copytree(CSS, self.css)
        self.saved = bs.SITE, bs.CSS_SRC
        bs.SITE, bs.CSS_SRC = self.site, self.css

    def tearDown(self):
        bs.SITE, bs.CSS_SRC = self.saved
        shutil.rmtree(self.tmp, ignore_errors=True)

    def check(self):
        from contextlib import redirect_stdout
        import io
        with redirect_stdout(io.StringIO()):
            return bs.main(["--check"])

    def test_clean_copy_passes(self):
        self.assertEqual(self.check(), 0)

    def test_edited_site_copy_fails(self):
        p = self.site / "css" / "wow.css"
        p.write_bytes(p.read_bytes().replace(b"--gold: #e0b043;", b"--gold: #e0b044;", 1))
        self.assertEqual(self.check(), 1)

    def test_edited_source_fails(self):
        p = self.css / "landing.css"
        p.write_text(p.read_text(encoding="utf-8") + "\n.x{color:red}\n", encoding="utf-8")
        self.assertEqual(self.check(), 1)

    def test_changed_font_fails(self):
        p = self.css / "assets" / "fonts" / "WantedSans-Bold.subset.woff2"
        p.write_bytes(p.read_bytes() + b"\0")
        self.assertEqual(self.check(), 1)

    def test_stale_copy_fails(self):
        (self.site / "css" / "assets" / "old.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>", encoding="utf-8")
        self.assertEqual(self.check(), 1)

    def test_bad_url_in_source_fails(self):
        p = self.css / "landing.css"
        p.write_text(p.read_text(encoding="utf-8") + '\n.x{background:url("assets/logo.png")}\n', encoding="utf-8")
        self.assertEqual(self.check(), 1)


class DashboardServesSourceTest(unittest.TestCase):
    """대시보드 서버(기본 설정)가 /static/*.css 와 에셋을 원천 css/ 에서 그대로 내준다."""

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(REPO / "tools" / "wowf_ask"))
        import wask.dashboard_server as ds
        cls.ds = ds
        cls.srv = ds.start(object(), 0)

    @classmethod
    def tearDownClass(cls):
        cls.ds.stop(cls.srv)

    def get(self, path):
        c = http.client.HTTPConnection("127.0.0.1", self.srv.port, timeout=5)
        c.request("GET", path)
        r = c.getresponse()
        body = r.read()
        c.close()
        return r.status, body

    def test_css_and_assets_come_from_source(self):
        self.assertEqual(self.ds.CSS_DIR.resolve(), CSS.resolve())
        for n in ("fonts.css", "wow.css", "dashboard.css", "dashboard-providers.css", "dashboard-playground.css", "dashboard-usage.css", "faction-horde.css"):
            self.assertEqual(self.get(f"/static/{n}"), (200, (CSS / n).read_bytes()), n)
        self.assertEqual(self.get("/static/assets/tex-leather.svg"), (200, (CSS / "assets" / "tex-leather.svg").read_bytes()))
        status, body = self.get("/static/assets/fonts/WantedSans-Regular.subset.woff2")
        self.assertEqual((status, body[:4]), (200, b"wOF2"))
        self.assertEqual(self.get("/static/LICENSE")[0], 404)       # 패키지의 문서 파일은 서빙하지 않는다
        self.assertEqual(self.get("/static/README.md")[0], 404)


if __name__ == "__main__":
    unittest.main()
