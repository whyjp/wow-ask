"""tools/publish_pages.py 시험. 합성 사이트 폴더로 검사 로직을 보고, 실제 site/ 가 검사를 통과하는지와 문서 링크도 본다.

    python -X utf8 -m unittest tools.test_publish_pages
"""
import json
import os
import re
import shutil
import struct
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

from tools import publish_pages as pp

REPO = Path(__file__).resolve().parent.parent

def make_png(chunks=(), trailing=b"", idat=None, ihdr_count=1):
    """합성 PNG 바이트: IHDR(1x1) + 추가 청크 + IDAT + IEND. 청크 CRC 를 맞춰 만든다."""
    def chunk(t, body=b""):
        return struct.pack(">I", len(body)) + t + body + struct.pack(">I", zlib.crc32(t + body) & 0xFFFFFFFF)
    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    idat = zlib.compress(b"\x00\x00\x00\x00") if idat is None else idat
    out = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) * ihdr_count
    for t, body in chunks:
        out += chunk(t, body)
    return out + chunk(b"IDAT", idat) + chunk(b"IEND") + trailing


PNG_BYTES = make_png()

GOOD_HTML = """<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><title>t</title>
<meta name="description" content="d"><meta property="og:title" content="t">
<link rel="icon" href="assets/i.svg"><link rel="canonical" href="https://example.github.io/x/">
<link rel="stylesheet" href="style.css"><style>.a{background:url("assets/i.svg")}</style></head>
<body><a href="https://example.com/">out</a><img src="assets/i.svg" alt=""><script src="app.js"></script></body></html>
"""

STEPS = {"steps": [
    {"id": "uv", "group": 1, "state": "now", "cmd": 'powershell -c "irm https://x/i.ps1 | iex"',
     "ko": {"title": "1. uv", "desc": "d"}, "en": {"title": "1. Install uv", "desc": "d"}},
    {"id": "db", "group": 2, "state": "now", "cmd": "python -X utf8 tools\\wowf_db\\build.py build",
     "ko": {"title": "3-2. DB", "desc": "d"}, "en": {"title": "3-2. Build the DB", "desc": "d"}},
    {"id": "soon", "group": 3, "state": "soon", "ko": {"title": "준비 중", "desc": "d"}, "en": {"title": "Coming", "desc": "d"}},
]}


class SiteCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.site = self.tmp / "site"
        (self.site / "assets").mkdir(parents=True)
        (self.site / "index.html").write_text(GOOD_HTML, encoding="utf-8")
        (self.site / ".nojekyll").write_text("", encoding="utf-8")
        (self.site / "assets" / "i.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>", encoding="utf-8")
        (self.site / "style.css").write_text("body{background:url(assets/i.svg)}", encoding="utf-8")
        (self.site / "app.js").write_text("document.title='x';", encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def errors(self, steps=None):
        return pp.check_site(self.site, steps)[0]

    def steps_file(self):
        p = self.tmp / "install_steps.json"
        p.write_text(json.dumps(STEPS, ensure_ascii=False), encoding="utf-8")
        return p

    def put(self, rel, text):
        p = self.site / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        if rel == "en/index.html":   # 영문 페이지는 한국어 페이지에서 이어져야 고아가 아니다
            idx = self.site / "index.html"
            body = idx.read_text(encoding="utf-8")
            if 'href="en/"' not in body:
                idx.write_text(body.replace("</body>", '<a href="en/">English</a></body>'), encoding="utf-8")

    def html_with(self, extra_head="", extra_body=""):
        self.put("index.html", GOOD_HTML.replace("</head>", extra_head + "</head>").replace("</body>", extra_body + "</body>"))

    def test_good_site_passes(self):
        errors, warnings, files, total = pp.check_site(self.site)
        self.assertEqual(errors, [])
        self.assertEqual(len(files), 5)
        self.assertGreater(total, 0)

    def test_leaked_files_rejected(self):
        """DB, Lua 메모, 환경 파일, 대화 기록 같은 파일이 site/ 에 들어오면 허용 목록 위반으로 막는다."""
        for rel, data in (("leak.sqlite", "SQLite format 3"), ("notes.lua", "x = 1"), ("secret.env", "TOKEN=x"),
                          ("chat.txt", "채팅 기록"), ("sub/dump.json", "{}"), ("assets/.DS_Store", "x"),
                          ("OFL.txt.bak", "x"), ("sub/OFL.txt", "x")):
            with self.subTest(rel=rel):
                self.put(rel, data)
                errs = self.errors()
                self.assertTrue(any(rel in e and "허용 목록" in e for e in errs), (rel, errs))
                (self.site / rel).unlink()
        self.assertEqual(self.errors(), [])

    def test_allowed_names_pass(self):
        self.put("OFL.txt", "SIL Open Font License")
        self.html_with(extra_body='<a href="OFL.txt">OFL</a>')
        self.assertEqual(self.errors(), [])

    def test_orphan_file_rejected(self):
        self.put("img/orphan.png", "png")
        errs = self.errors()
        self.assertTrue(any("orphan.png" in e and "고아" in e for e in errs), errs)
        self.html_with(extra_body='<img src="img/orphan.png" alt="">')
        self.assertFalse(any("고아" in e for e in self.errors()))

    def test_orphan_check_uses_exact_paths_not_file_names(self):
        """같은 이름의 다른 폴더 파일이나 이름만 닮은 문자열로는 참조로 치지 않는다."""
        self.put("logs/guide.js", "document.title='x';")
        self.put("logs/style.css", "body{}")
        errs = self.errors()
        self.assertTrue(any(e.startswith("logs/guide.js") and "고아" in e for e in errs), errs)
        self.assertTrue(any(e.startswith("logs/style.css") and "고아" in e for e in errs), errs)
        # 본문에 파일 이름이 적혀 있어도(텍스트, 주석) 경로가 이어지지 않으면 고아
        self.html_with(extra_body="<p>img/notes.png 와 logs/guide.js 를 설명하는 글</p>")
        (self.site / "img").mkdir(exist_ok=True)
        (self.site / "img" / "notes.png").write_bytes(PNG_BYTES)
        self.assertTrue(any(e.startswith("img/notes.png") and "고아" in e for e in self.errors()))
        # 정확한 경로로 이어지면 통과
        self.html_with(extra_body='<img src="img/notes.png" alt=""><script src="logs/guide.js"></script>')
        self.put("logs/style.css", "body{}")
        errs = self.errors()
        self.assertFalse(any(e.startswith(("img/notes.png", "logs/guide.js")) for e in errs), errs)

    def test_orphan_reachable_through_css_and_js(self):
        self.put("fonts/a.svg", "<svg xmlns='http://www.w3.org/2000/svg'/>")
        self.put("style.css", "body{background:url(fonts/a.svg)}")
        self.put("assets/other.svg", "<svg xmlns='http://www.w3.org/2000/svg'/>")
        self.put("app.js", "var x = 'other.svg';")   # 이미 쓰이는 assets/i.svg 와 같은 폴더의 다른 파일 이름
        self.assertEqual(self.errors(), [])
        self.put("logs/other.svg", "<svg xmlns='http://www.w3.org/2000/svg'/>")   # 쓰이는 파일이 없는 폴더의 같은 이름
        self.assertTrue(any(e.startswith("logs/other.svg") and "고아" in e for e in self.errors()))

    def test_disguised_files_rejected(self):
        """확장자와 내용이 다른 파일(그림으로 위장한 DB, 스크립트)은 참조돼도 막는다."""
        self.put("img/r.png", "SQLite format 3" + chr(0) + "rest")
        self.html_with(extra_body='<img src="img/r.png" alt="">')
        errs = self.errors()
        self.assertTrue(any(e.startswith("img/r.png") for e in errs), errs)
        (self.site / "img" / "r.png").write_bytes(b"<script>alert(1)</script>")
        self.assertTrue(any(e.startswith("img/r.png") and "PNG" in e for e in self.errors()))
        (self.site / "img" / "r.png").write_bytes(PNG_BYTES)
        self.assertEqual(self.errors(), [])
        self.put("assets/i.svg", "not an svg")
        self.assertTrue(any(e.startswith("assets/i.svg") and "SVG" in e for e in self.errors()))

    def png_site(self, data):
        (self.site / "img").mkdir(exist_ok=True)
        (self.site / "img" / "p.png").write_bytes(data)
        self.html_with(extra_body='<img src="img/p.png" alt="">')
        return self.errors()

    def test_png_valid_synthetic_passes(self):
        self.assertEqual(self.png_site(PNG_BYTES), [])

    def test_png_with_sqlite_appended_after_iend_rejected(self):
        errs = self.png_site(make_png(trailing=b"SQLite format 3" + chr(0).encode() + b"x" * 40))
        self.assertTrue(any(e.startswith("img/p.png") and "IEND 뒤" in e for e in errs), errs)
        self.assertTrue(any(e.startswith("img/p.png") and "SQLite" in e for e in errs), errs)

    def test_png_with_any_trailing_bytes_rejected(self):
        errs = self.png_site(make_png(trailing=b"junk"))
        self.assertTrue(any("IEND 뒤에 4 바이트" in e for e in errs), errs)

    def test_png_text_chunks_rejected(self):
        """tEXt, zTXt, iTXt, eXIf 청크는 경로나 이메일을 숨길 수 있어 막는다(내용 검사도 한다)."""
        for t in (b"tEXt", b"zTXt", b"iTXt", b"eXIf"):
            with self.subTest(chunk=t):
                errs = self.png_site(make_png([(t, b"Comment" + chr(0).encode() + b"saved at C:" + chr(92).encode() + b"Users" + chr(92).encode() + b"someone" + chr(92).encode())]))
                self.assertTrue(any(e.startswith("img/p.png") and t.decode() in e for e in errs), errs)

    def test_png_iccp_rejected(self):
        """iCCP 는 압축된 프로필이라 안을 볼 수 없어 허용하지 않는다."""
        errs = self.png_site(make_png([(b"iCCP", b"sRGB" + chr(0).encode() * 2 + zlib.compress(b"profile"))]))
        self.assertTrue(any("iCCP" in e and "허용하지 않는" in e for e in errs), errs)

    def test_png_allowed_ancillary_chunk_with_home_path_rejected(self):
        """허용 목록의 보조 청크(tRNS)라도 안에 홈 경로나 이메일이 있으면 막는다."""
        body = b"C:" + chr(92).encode() + b"Users" + chr(92).encode() + b"x" + chr(92).encode() + b" me@example.com"
        errs = self.png_site(make_png([(b"tRNS", body)]))
        self.assertTrue(any("홈 경로" in e for e in errs), errs)
        self.assertTrue(any("이메일" in e for e in errs), errs)

    def test_png_bad_crc_and_truncated_rejected(self):
        bad = bytearray(PNG_BYTES)
        bad[20] ^= 0xFF   # IHDR 본문 변조
        self.assertTrue(any("CRC" in e for e in self.png_site(bytes(bad))))
        self.assertTrue(any("잘렸다" in e or "IEND" in e for e in self.png_site(PNG_BYTES[:-10])))

    def test_png_idat_stream_must_end_cleanly(self):
        good = zlib.compress(b"\x00\x00\x00\x00")
        errs = self.png_site(make_png(idat=good + b"SQLite format 3" + chr(0).encode()))   # IDAT 안, 압축 스트림 뒤에 붙인 데이터
        self.assertTrue(any("IDAT 압축 스트림 뒤" in e for e in errs), errs)
        errs = self.png_site(make_png(idat=good[:-6]))
        self.assertTrue(any("IDAT" in e and ("끝나지 않았다" in e or "풀지 못했다" in e) for e in errs), errs)
        errs = self.png_site(make_png(idat=b"not zlib at all"))
        self.assertTrue(any("IDAT" in e for e in errs), errs)

    def test_png_ihdr_once_and_fixed_length_chunks(self):
        errs = self.png_site(make_png(ihdr_count=2))
        self.assertTrue(any("IHDR 가 2개" in e for e in errs), errs)
        errs = self.png_site(make_png([(b"gAMA", b"abc")]))
        self.assertTrue(any("gAMA" in e and "4 바이트" in e for e in errs), errs)
        errs = self.png_site(make_png([(b"pHYs", b"x" * 9), (b"gAMA", b"abcd")]))
        self.assertEqual(errs, [])

    def test_webp_riff_size_and_metadata(self):
        def webp(extra=b"", pad=b""):
            body = b"WEBP" + b"VP8 " + struct.pack("<I", 4) + b"abcd" + extra
            return b"RIFF" + struct.pack("<I", len(body)) + body + pad
        (self.site / "img").mkdir(exist_ok=True)
        self.html_with(extra_body='<img src="img/w.webp" alt="">')
        (self.site / "img" / "w.webp").write_bytes(webp())
        self.assertEqual(self.errors(), [])
        (self.site / "img" / "w.webp").write_bytes(webp(pad=b"SQLite format 3" + chr(0).encode()))
        errs = self.errors()
        self.assertTrue(any("RIFF 크기" in e for e in errs) and any("SQLite" in e for e in errs), errs)
        (self.site / "img" / "w.webp").write_bytes(webp(extra=b"EXIF" + struct.pack("<I", 2) + b"zz"))
        self.assertTrue(any("EXIF" in e for e in self.errors()))
        (self.site / "img" / "w.webp").write_bytes(webp(extra=b"exif" + struct.pack("<I", 2) + b"zz"))   # 소문자도 허용 목록 밖
        self.assertTrue(any("exif" in e for e in self.errors()))
        (self.site / "img" / "w.webp").write_bytes(webp(extra=b"junk" + struct.pack("<I", 0)))
        self.assertTrue(any("허용하지 않는 청크" in e for e in self.errors()))
        only_meta = b"WEBP" + b"ALPH" + struct.pack("<I", 2) + b"zz"
        (self.site / "img" / "w.webp").write_bytes(b"RIFF" + struct.pack("<I", len(only_meta)) + only_meta)
        self.assertTrue(any("이미지 청크" in e for e in self.errors()))
        (self.site / "img" / "w.webp").write_bytes(webp(extra=b"ANIM" + struct.pack("<I", 2) + b"zz"))
        self.assertEqual(self.errors(), [])

    def test_svg_must_be_clean_xml_with_svg_root(self):
        bad = {
            "root": "<html xmlns='http://www.w3.org/1999/xhtml'><svg/></html>",
            "script": "<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>",
            "onload": "<svg xmlns='http://www.w3.org/2000/svg' onload='x()'/>",
            "href": "<svg xmlns='http://www.w3.org/2000/svg' xmlns:xlink='http://www.w3.org/1999/xlink'><use xlink:href='https://evil.example/a.svg#x'/></svg>",
            "doctype": "<!DOCTYPE svg [<!ENTITY a 'b'>]><svg xmlns='http://www.w3.org/2000/svg'/>",
            "url": "<svg xmlns='http://www.w3.org/2000/svg'><rect style='fill:url(https://evil.example/x)'/></svg>",
            "broken": "<svg xmlns='http://www.w3.org/2000/svg'><g></svg>",
            "import": "<svg xmlns='http://www.w3.org/2000/svg'><style>@import 'https://evil.example/a.css';</style></svg>",
            "tab-js": "<svg xmlns='http://www.w3.org/2000/svg' xmlns:xlink='http://www.w3.org/1999/xlink'><a xlink:href='java&#9;script:alert(1)'><rect/></a></svg>",
            "entity-js": "<svg xmlns='http://www.w3.org/2000/svg'><a href='&#106;avascript:alert(1)'><rect/></a></svg>",
            "set-to": "<svg xmlns='http://www.w3.org/2000/svg'><a><set attributeName='href' to='javascript:alert(1)'/><rect/></a></svg>",
            "animate-values": "<svg xmlns='http://www.w3.org/2000/svg'><a><animate attributeName='href' values='x;java&#10;script:alert(1)'/></a></svg>",
        }
        for name, text in bad.items():
            with self.subTest(case=name):
                self.put("assets/i.svg", text)
                errs = [e for e in self.errors() if e.startswith("assets/i.svg")]
                self.assertTrue(errs, name)
        self.put("assets/i.svg", "<svg xmlns='http://www.w3.org/2000/svg'><path d='M0 0'/></svg>")
        self.assertEqual(self.errors(), [])

    def test_html_loading_vectors_rejected(self):
        cases = {
            "stylesheet canonical": ('<link rel="stylesheet canonical" href="https://evil.example/a.css">', ""),
            "no rel": ('<link href="https://evil.example/a.css">', ""),
            "meta refresh": ('<meta http-equiv="refresh" content="0; url=https://evil.example/">', ""),
            "input image": ("", '<input type="image" src="https://evil.example/a.png">'),
            "ping": ("", '<a href="#x" ping="https://evil.example/p">x</a>'),
            "area ping": ("", '<map name="m"><area href="#x" ping="https://evil.example/p"></map>'),
            "background": ("", '<table background="https://evil.example/b.png"><tr><td>x</td></tr></table>'),
            "body background": ("", '<td background="//evil.example/b.png">x</td>'),
        }
        for name, (head, body) in cases.items():
            with self.subTest(case=name):
                self.html_with(extra_head=head, extra_body=body)
                errs = [e for e in self.errors() if "외부 URL" in e]
                self.assertTrue(errs, name)
        self.html_with(extra_head='<link rel="canonical alternate" href="https://whyjp.github.io/wow-ask/">')
        self.assertFalse([e for e in self.errors() if "외부 URL" in e])   # 이동·메타 링크만이면 통과

    def test_anchor_backslash_rejected(self):
        self.html_with(extra_body='<a href="en\\index.html">x</a>')
        self.assertTrue(any("역슬래시" in e for e in self.errors()))

    def test_network_call_hidden_by_comment_rejected(self):
        self.put("app.js", "fetch/**/('https://evil.example/x');")
        self.assertTrue(any(e.startswith("app.js") and "네트워크" in e for e in self.errors()))
        self.html_with(extra_body="<script>navigator.sendBeacon /* x */ ('a')</script>")
        self.put("app.js", "document.title='x';")
        self.assertTrue(any("네트워크" in e for e in self.errors()))
        self.html_with(extra_body="<script>/* fetch( */ var a = 1;</script>")
        self.assertTrue(any("네트워크" in e for e in self.errors()))   # 주석 속 fetch( 는 원문 검사에서 걸린다(보수적: 거짓 양성 허용)

    def test_text_file_size_cap(self):
        self.put("app.js", "var a='" + "x" * (pp.MAX_TEXT_BYTES + 10) + "';")
        self.assertTrue(any(e.startswith("app.js") and "너무 크다" in e for e in self.errors()))

    def test_percent_encoding_and_backslash_paths(self):
        (self.site / "img").mkdir(exist_ok=True)
        (self.site / "img" / "a b.png").write_bytes(PNG_BYTES)
        self.html_with(extra_body='<img src="img/a%20b.png" alt="">')
        self.assertEqual(self.errors(), [])   # %20 은 공백 파일 이름으로 풀어서 본다(고아도 아니다)
        self.html_with(extra_body='<img src="img\\a b.png" alt="">')
        errs = self.errors()
        self.assertTrue(any("역슬래시" in e for e in errs), errs)

    def test_js_comment_strings_are_not_references(self):
        self.put("assets/other.svg", "<svg xmlns='http://www.w3.org/2000/svg'/>")
        self.put("app.js", "// 예전에는 other.svg 를 썼다: var a = 'other.svg';\n/* 'other.svg' */ var b = 'http://x/y';")
        errs = self.errors()
        self.assertTrue(any(e.startswith("assets/other.svg") and "고아" in e for e in errs), errs)
        self.put("app.js", "var a = 'other.svg'; // 주석")
        self.assertFalse(any(e.startswith("assets/other.svg") for e in self.errors()))
        self.assertEqual(pp.strip_js_comments("var u='a//b'; // c\nvar v=1; /* d */"), "var u='a//b'; \nvar v=1;  ")

    def test_text_file_with_nul_rejected(self):
        self.put("app.js", "var a = 1;" + chr(0) + "SQLite")
        self.assertTrue(any(e.startswith("app.js") and "NUL" in e for e in self.errors()))

    def test_non_utf8_text_reported_without_traceback(self):
        for rel in ("app.js", "style.css", "index.html"):
            with self.subTest(rel=rel):
                original = (self.site / rel).read_bytes()
                (self.site / rel).write_bytes(b"\xff\xfe\xfa bad " + original[:10])
                errs = self.errors()
                self.assertTrue(any(e.startswith(rel) and "UTF-8 이 아니다" in e for e in errs), errs)
                (self.site / rel).write_bytes(original)
        self.assertEqual(self.errors(), [])

    def test_symlinks_rejected(self):
        outside = self.tmp / "secret.png"
        outside.write_bytes(PNG_BYTES)
        link = self.site / "img-link.png"
        try:
            os.symlink(outside, link)
        except (OSError, NotImplementedError, AttributeError):
            self.skipTest("이 환경에서는 심볼릭 링크를 만들 수 없다(코드 경로는 test_link_detection_with_patched_islink 가 본다)")
        self.html_with(extra_body='<img src="img-link.png" alt="">')
        errs = self.errors()
        self.assertTrue(any(e.startswith("img-link.png") and "심볼릭" in e for e in errs), errs)
        (self.site / "d").mkdir()
        link.unlink()
        try:
            os.symlink(self.tmp, self.site / "d" / "up", target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("디렉터리 링크를 만들 수 없다")
        self.assertTrue(any(e.startswith("d/up") and "심볼릭" in e for e in self.errors()))

    def test_link_detection_with_patched_islink(self):
        """링크를 만들 수 없는 환경에서도 탐지 코드 경로를 본다: 파일 링크와 폴더 링크를 흉내 내고 따라 들어가지 않는지 확인."""
        (self.site / "real").mkdir()
        (self.site / "real" / "inner.png").write_bytes(PNG_BYTES)
        (self.site / "linkdir").mkdir()
        (self.site / "linkdir" / "deep.png").write_bytes(PNG_BYTES)
        (self.site / "filelink.png").write_bytes(PNG_BYTES)
        fake = {str(self.site / "linkdir"), str(self.site / "filelink.png")}
        real_islink = os.path.islink
        with mock.patch.object(pp.os.path, "islink", lambda p: str(p) in fake or real_islink(p)):
            files, links = pp.scan_tree(self.site)
            errs = self.errors()
        rels = {f.relative_to(self.site).as_posix() for f in files}
        self.assertEqual(links, ["filelink.png", "linkdir"])
        self.assertIn("real/inner.png", rels)
        self.assertNotIn("linkdir/deep.png", rels)   # 링크 폴더 안으로 들어가지 않는다
        self.assertNotIn("filelink.png", rels)
        self.assertTrue(any(e.startswith("linkdir") and "심볼릭" in e for e in errs), errs)
        self.assertTrue(any(e.startswith("filelink.png") and "심볼릭" in e for e in errs), errs)

    def test_missing_site_dir(self):
        self.assertTrue(pp.check_site(self.tmp / "none")[0])

    def test_requires_index_and_nojekyll(self):
        (self.site / ".nojekyll").unlink()
        self.assertTrue(any(".nojekyll" in e for e in self.errors()))
        (self.site / "index.html").unlink()
        self.assertTrue(any("index.html" in e for e in self.errors()))

    def test_external_loads_rejected(self):
        for tag in ('<script src="https://cdn.example.com/x.js"></script>',
                    '<link rel="stylesheet" href="//fonts.googleapis.com/css">',
                    '<img src="http://example.com/a.png" alt="">',
                    '<link rel="preload" href="https://x/y.woff2" as="font">',
                    '<iframe src="https://example.com"></iframe>'):
            self.html_with(extra_body=tag)
            errs = self.errors()
            self.assertTrue(any("외부 URL" in e for e in errs), tag + str(errs))

    def test_external_links_and_canonical_allowed(self):
        self.html_with(extra_head='<link rel="alternate" hreflang="en" href="https://example.github.io/x/en/">', extra_body='<a href="https://github.com/o/r">g</a>')
        self.assertEqual(self.errors(), [])

    def test_root_absolute_paths_rejected(self):
        self.html_with(extra_body='<img src="/assets/i.svg" alt="">')
        self.assertTrue(any("루트 절대 경로" in e for e in self.errors()))
        self.html_with(extra_body='<a href="/other/">x</a>')
        self.assertTrue(any("루트 절대 경로" in e for e in self.errors()))

    def test_missing_and_escaping_paths_rejected(self):
        self.html_with(extra_body='<img src="assets/none.svg" alt="">')
        self.assertTrue(any("파일이 없다" in e for e in self.errors()))
        self.html_with(extra_body='<img src="../outside.svg" alt="">')
        self.assertTrue(any("사이트 밖" in e for e in self.errors()))
        self.html_with(extra_body='<a href="gone.html">x</a>')
        self.assertTrue(any("링크 대상" in e for e in self.errors()))

    def test_nested_page_relative_paths(self):
        self.put("en/index.html", GOOD_HTML.replace('href="assets/i.svg"', 'href="../assets/i.svg"').replace('href="style.css"', 'href="../style.css"').replace('src="assets/i.svg"', 'src="../assets/i.svg"').replace('src="app.js"', 'src="../app.js"').replace('url("assets/i.svg")', 'url("../assets/i.svg")'))
        self.assertEqual(self.errors(), [])
        self.put("en/index.html", GOOD_HTML)   # en/ 기준으로 assets/i.svg 는 없다
        self.assertTrue(any(e.startswith("en/index.html") and "파일이 없다" in e for e in self.errors()))

    def test_css_urls_checked(self):
        self.put("style.css", "@import url('https://fonts.googleapis.com/css');")
        self.assertTrue(any("외부 URL" in e for e in self.errors()))
        self.put("style.css", "a{background:url(//cdn.example.com/a.png)}")
        self.assertTrue(any("외부 URL" in e for e in self.errors()))
        self.put("style.css", "a{background:url(assets/gone.svg)}")
        self.assertTrue(any("파일이 없다" in e for e in self.errors()))
        self.put("style.css", "a{background:url(data:image/svg+xml,%3Csvg%3E)}")
        self.assertEqual(self.errors(), [])

    def test_network_calls_rejected(self):
        for js in ("fetch('/x')", "new XMLHttpRequest()", "navigator.sendBeacon('u')", "new WebSocket('ws://x')", "import('./m.js')"):
            self.put("app.js", js)
            self.assertTrue(any("네트워크 호출" in e for e in self.errors()), js)
        self.html_with(extra_body="<script>fetch('x')</script>")
        self.assertTrue(any("네트워크 호출" in e for e in self.errors()))

    def test_email_and_home_path_rejected(self):
        self.html_with(extra_body='<p>contact someone@example.com</p>')
        self.assertTrue(any("이메일" in e for e in self.errors()))
        self.put("index.html", GOOD_HTML)
        self.put("app.js", "var a='x@y.io'")
        self.assertTrue(any("이메일" in e for e in self.errors()))
        self.put("app.js", "var u=['a','b'].join('.')+String.fromCharCode(64)+['gmail','com'].join('.')")
        self.assertEqual(self.errors(), [])
        self.html_with(extra_body='<p>C:\\Users\\someone\\x</p>')
        self.assertTrue(any("홈 경로" in e for e in self.errors()))

    def test_required_metadata(self):
        self.put("index.html", GOOD_HTML.replace('<html lang="ko">', "<html>"))
        self.assertTrue(any("lang" in e for e in self.errors()))
        self.put("index.html", GOOD_HTML.replace('<meta name="description" content="d">', ""))
        self.assertTrue(any("description" in e for e in self.errors()))
        self.put("index.html", GOOD_HTML.replace('<meta property="og:title" content="t">', ""))
        self.assertTrue(any("og:title" in e for e in self.errors()))
        self.put("index.html", GOOD_HTML.replace('<link rel="icon" href="assets/i.svg">', ""))
        self.assertTrue(any("파비콘" in e for e in self.errors()))
        self.put("index.html", GOOD_HTML.replace("<title>t</title>", ""))
        self.assertTrue(any("title" in e for e in self.errors()))

    def test_base_tag_rejected(self):
        self.html_with(extra_head='<base href="/">')
        self.assertTrue(any("<base>" in e for e in self.errors()))

    def test_size_limits(self):
        old = pp.MAX_FILE_BYTES, pp.WARN_TOTAL_BYTES
        try:
            pp.MAX_FILE_BYTES, pp.WARN_TOTAL_BYTES = 10, 20
            errors, warnings, _, _ = pp.check_site(self.site)
            self.assertTrue(any("너무 크다" in e for e in errors))
            self.assertTrue(any("합계" in w for w in warnings))
        finally:
            pp.MAX_FILE_BYTES, pp.WARN_TOTAL_BYTES = old

    def test_steps_loader(self):
        steps = pp.load_install_steps(self.steps_file())
        self.assertEqual([s["id"] for s in steps], ["uv", "db", "soon"])
        self.assertEqual(steps[0]["cmd"], 'powershell -c "irm https://x/i.ps1 | iex"')
        self.assertEqual(steps[1]["cmd"], "python -X utf8 tools\\wowf_db\\build.py build")   # JSON 의 \\ 는 역슬래시 하나
        self.assertNotIn("cmd", steps[2])

    def step_errors(self, mutate):
        """STEPS 를 복사해 mutate(data) 로 망가뜨린 뒤 단계 검사 오류 목록을 돌려준다(두 경로: 검사 함수와 check_site 7)."""
        data = json.loads(json.dumps(STEPS))
        mutate(data)
        p = self.tmp / "bad_steps.json"
        p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        steps, errs = pp.read_install_steps(p)
        self.assertEqual(steps, [] if errs else steps)
        site_errs = self.errors(p)
        self.assertTrue(all(e in site_errs for e in errs), (errs, site_errs))
        if errs:
            with self.assertRaises(ValueError):
                pp.load_install_steps(p)
        else:
            self.assertEqual(pp.load_install_steps(p), steps)
        return errs

    def test_steps_schema_valid_has_no_errors(self):
        self.assertEqual(self.step_errors(lambda d: None), [])
        steps, errs = pp.read_install_steps(self.steps_file())
        self.assertEqual((len(steps), errs), (3, []))

    def test_steps_schema_bad_id(self):
        for bad in ('a"><script>alert(1)</script>', "Upper", "9lead", "has space", "under_score", "", "-x"):
            with self.subTest(bad=bad):
                errs = self.step_errors(lambda d: d["steps"][0].update(id=bad))
                self.assertTrue(any("id" in e and "소문자" in e for e in errs), errs)
        errs = self.step_errors(lambda d: d["steps"][0].update(id=7))
        self.assertTrue(any("id" in e for e in errs), errs)
        self.assertEqual(self.step_errors(lambda d: d["steps"][0].update(id="uv-winget2")), [])

    def test_steps_schema_duplicate_id(self):
        errs = self.step_errors(lambda d: d["steps"][1].update(id="uv"))
        self.assertTrue(any("겹친다" in e and "uv" in e for e in errs), errs)

    def test_steps_schema_state_group(self):
        errs = self.step_errors(lambda d: d["steps"][0].update(state="later"))
        self.assertTrue(any("state" in e for e in errs), errs)
        for bad in ("1", 1.5, True, None):
            with self.subTest(group=bad):
                errs = self.step_errors(lambda d: d["steps"][0].update(group=bad))
                self.assertTrue(any("group" in e for e in errs), errs)

    def test_steps_schema_missing_translation(self):
        errs = self.step_errors(lambda d: d["steps"][1].pop("en"))
        self.assertTrue(any("[db]" in e and "en" in e for e in errs), errs)
        errs = self.step_errors(lambda d: d["steps"][1]["en"].pop("desc"))
        self.assertTrue(any("[db]" in e and "en.desc" in e for e in errs), errs)
        errs = self.step_errors(lambda d: d["steps"][1]["ko"].update(title="  "))
        self.assertTrue(any("[db]" in e and "ko.title" in e for e in errs), errs)

    def test_steps_schema_soon_has_no_cmd(self):
        errs = self.step_errors(lambda d: d["steps"][2].update(cmd="git clone x"))
        self.assertTrue(any("[soon]" in e and "준비 중" in e for e in errs), errs)
        errs = self.step_errors(lambda d: d["steps"][0].update(cmd=""))
        self.assertTrue(any("[uv]" in e and "cmd" in e for e in errs), errs)

    def test_steps_schema_cf_pending(self):
        ok = {"ko": "승인 심사 중입니다", "en": "Under review"}
        self.assertEqual(self.step_errors(lambda d: d["steps"][0].update(cfPending=ok)), [])
        for bad in ("문자열", {"ko": "가"}, {"ko": "가", "en": " "}, {"ko": "가", "en": "x", "fr": "y"}, {"ko": 1, "en": "x"}, None):
            with self.subTest(bad=bad):
                errs = self.step_errors(lambda d: d["steps"][0].update(cfPending=bad))
                self.assertTrue(any("[uv]" in e and "cfPending" in e for e in errs), errs)

    def test_steps_schema_link(self):
        """link = {url, ko, en}. url 은 CurseForge 프로젝트 주소 한 형태만 받는다(앱 직접 설치 주소, 다른 호스트, http, 질의·조각, 공백, 줄바꿈은 거부)."""
        ok = {"url": "https://www.curseforge.com/wow/addons/wowask", "ko": "열기", "en": "Open"}
        self.assertEqual(self.step_errors(lambda d: d["steps"][0].update(link=ok)), [])
        bad_urls = ("http://www.curseforge.com/wow/addons/wowask", "https://curseforge.com/wow/addons/wowask", "https://www.curseforge.com.evil.test/wow/addons/wowask",
                    "https://www.curseforge.com/wow/addons/wowask?x=1", "https://www.curseforge.com/wow/addons/wowask#a", "https://www.curseforge.com/wow/addons/wowask/",
                    "https://www.curseforge.com/wow/addons/wowask\n", "https://www.curseforge.com/wow/addons/wow ask", "https://www.curseforge.com/wow/addons/",
                    "https://www.curseforge.com/minecraft/mc-mods/x", "curseforge://install?addonId=1855158&fileId=1", "javascript:alert(1)", "", None, 5,
                    "https://WWW.curseforge.com/wow/addons/wowask", "https://wwwXcurseforge.com/wow/addons/wowask", "https://www.curseforge.com/wow/addons/WowAsk",
                    "https://www.curseforge.com/wow/addons/wow_ask", "https://www.curseforgeXcom/wow/addons/wowask", "https://www.curseforge.com/wow/addons/-wowask", "HTTPS://www.curseforge.com/wow/addons/wowask")
        for bad in bad_urls:
            with self.subTest(url=bad):
                errs = self.step_errors(lambda d: d["steps"][0].update(link=dict(ok, url=bad)))
                self.assertTrue(any("[uv]" in e and "link" in e for e in errs), errs)
        for bad in ("문자열", None, {"url": ok["url"], "ko": "열기"}, dict(ok, fr="x"), dict(ok, en=" "), dict(ok, ko=3), dict(ok, ko="a\nb")):
            with self.subTest(link=bad):
                errs = self.step_errors(lambda d: d["steps"][0].update(link=bad))
                self.assertTrue(any("[uv]" in e and "link" in e for e in errs), errs)

    def test_steps_broken_json_is_error_list_not_traceback(self):
        p = self.tmp / "broken.json"
        for text in ("{not json", "", '{"steps": 5}', "[]", '{"steps": [1]}', '{"steps": [{}]}'):
            with self.subTest(text=text):
                p.write_text(text, encoding="utf-8")
                steps, errs = pp.read_install_steps(p)
                self.assertEqual(steps, [])
                self.assertTrue(errs)
                site_errs = self.errors(p)   # 예외 없이 오류 목록으로 나온다
                self.assertTrue(all(e in site_errs for e in errs))
                with self.assertRaises(ValueError):
                    pp.load_install_steps(p)
        p.write_bytes(bytes([0xFF, 0xFE, 0x00]) + b"bad")   # UTF-8 이 아니다
        self.assertTrue(pp.read_install_steps(p)[1])

    def test_build_site_escapes_step_ids(self):
        """id 형식을 검사하지만 빌더도 속성에 들어가는 id 를 이스케이프한다(이중 방어)."""
        from tools import build_site as bs
        tab = bs.load_i18n()["ko"]
        evil = {"id": 'a"><script>x</script>', "group": 1, "state": "now", "cmd": "c",
                "ko": {"title": "t", "desc": "d"}, "en": {"title": "t", "desc": "d"}}
        out = bs.install_html("ko", tab, [evil])
        self.assertNotIn("<script>", out)
        self.assertIn('id="step-a&quot;&gt;&lt;script&gt;x&lt;/script&gt;"', out)
        self.assertIn('data-for="cmd-a&quot;&gt;&lt;script&gt;', out)

    def test_commands_must_match_steps(self):
        sf = self.steps_file()
        steps_html = ('<div id="step-uv"><h3>1. uv</h3><pre>powershell -c &quot;irm https://x/i.ps1 | iex&quot;</pre></div>'
                      '<div id="step-db"><h3>3-2. DB</h3><pre>python -X utf8 tools\\wowf_db\\build.py build</pre></div>'
                      '<div id="step-soon"><h3>준비 중</h3></div>')
        self.html_with(extra_body=steps_html)
        self.assertEqual(self.errors(sf), [])
        self.html_with(extra_body=steps_html.replace("build.py build", "build.py build --x"))
        self.assertEqual(self.errors(sf), [])   # 접두가 같으면 포함 검사를 통과한다(원문이 그대로 들어 있음)
        self.html_with(extra_body=steps_html.replace("wowf_db", "wowf_xx"))
        self.assertTrue(any("[db]" in e and "명령" in e for e in self.errors(sf)))
        self.html_with(extra_body=steps_html.replace("3-2. DB", "3-2. 다른 제목"))
        self.assertTrue(any("[db]" in e and "제목" in e for e in self.errors(sf)))
        self.html_with(extra_body=steps_html.replace('id="step-soon"', 'id="x"'))
        self.assertTrue(any(e.startswith("index.html") and "[soon]" in e and "칸" in e for e in self.errors(sf)))

    def test_other_pages_need_step_cells_and_english_titles(self):
        sf = self.steps_file()
        ko_html = ('<div id="step-uv"><h3>1. uv</h3><pre>powershell -c &quot;irm https://x/i.ps1 | iex&quot;</pre></div>'
                   '<div id="step-db"><h3>3-2. DB</h3><pre>python -X utf8 tools\\wowf_db\\build.py build</pre></div><div id="step-soon"><h3>준비 중</h3></div>')
        en_html = (ko_html.replace("<h3>1. uv</h3>", "<h3>1. Install uv</h3>").replace("<h3>3-2. DB</h3>", "<h3>3-2. Build the DB</h3>")
                   .replace("<h3>준비 중</h3>", "<h3>Coming</h3>"))
        self.html_with(extra_body=ko_html)
        en = GOOD_HTML.replace('href="assets/i.svg"', 'href="../assets/i.svg"').replace('href="style.css"', 'href="../style.css"').replace('src="assets/i.svg"', 'src="../assets/i.svg"').replace('src="app.js"', 'src="../app.js"').replace('url("assets/i.svg")', 'url("../assets/i.svg")')
        self.put("en/index.html", en.replace("</body>", en_html + "</body>"))
        self.assertEqual(self.errors(sf), [])
        self.put("en/index.html", en.replace("</body>", en_html.replace('id="step-soon"', 'id="x"') + "</body>"))
        self.assertTrue(any(e.startswith("en/index.html") and "[soon]" in e for e in self.errors(sf)))
        self.put("en/index.html", en.replace("</body>", en_html.replace("Build the DB", "Other") + "</body>"))
        self.assertTrue(any(e.startswith("en/index.html") and "[db]" in e and "제목" in e for e in self.errors(sf)))

    def test_main_exit_codes_and_commands(self):
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = pp.main(["--site", str(self.site), "--steps", str(self.tmp / "none.json")])
        out = buf.getvalue()
        self.assertEqual(rc, 0)
        self.assertIn(pp.WORKFLOW, out)
        self.assertIn("GitHub Actions", out)
        self.assertNotIn("subtree", out)
        self.assertTrue((REPO / pp.WORKFLOW).is_file(), "배포 워크플로 파일이 없다")
        (self.site / ".nojekyll").unlink()
        with redirect_stdout(io.StringIO()):
            self.assertEqual(pp.main(["--site", str(self.site)]), 1)


class WorkflowCase(unittest.TestCase):
    """배포 워크플로가 검사를 돌린 뒤에만 site/ 를 올리고, 풀 리퀘스트에서는 배포하지 않는다."""

    def setUp(self):
        self.yml = (REPO / pp.WORKFLOW).read_text(encoding="utf-8")

    def test_runs_the_same_checks(self):
        for cmd in ("tools/build_site.py --check", "tools/publish_pages.py", "unittest tools.test_site_sync tools.test_publish_pages"):
            self.assertIn(cmd, self.yml)

    def test_deploys_only_site_after_checks(self):
        self.assertIn("path: site", self.yml)
        self.assertIn("needs: check", self.yml)
        self.assertIn("if: github.event_name != 'pull_request'", self.yml)
        self.assertIn("pages: write", self.yml)

    def test_actions_pinned_to_commit_shas(self):
        """외부 액션은 움직이는 태그(@v4) 대신 커밋 SHA 40자로 고정하고, 원래 태그는 같은 줄 주석에 남긴다."""
        uses = re.findall(r"^\s*(?:-\s*)?uses:\s*(\S+)(.*)$", self.yml, flags=re.M)
        self.assertGreaterEqual(len(uses), 5)
        for ref, rest in uses:
            # 한계: 형식(40자 16진수)만 본다. 0 40개 같은 가짜 SHA 나 실제 태그와의 일치는 확인하지 못한다(gh api 로 따로 확인한다).
            self.assertRegex(ref, r"^[\w.-]+/[\w.-]+@[0-9a-f]{40}$", f"SHA 로 고정되지 않음: {ref}")
            self.assertRegex(rest, r"#\s*v\d+\.\d+\.\d+", f"태그 주석 없음: {ref}")

    def test_deploy_job_declares_contents_read(self):
        deploy = self.yml.split("deploy:", 1)[1].split("environment:", 1)[0]
        self.assertIn("contents: read", deploy)

    def test_minimal_default_permissions(self):
        head = self.yml.split("jobs:", 1)[0]
        self.assertIn("contents: read", head)
        self.assertNotIn("write", head)


class RealSiteCase(unittest.TestCase):
    def test_real_site_passes_checks(self):
        errors, warnings, files, total = pp.check_site(pp.SITE_DIR, pp.STEPS_JSON)
        self.assertEqual(errors, [])
        self.assertTrue((pp.SITE_DIR / "index.html").is_file())
        self.assertTrue((pp.SITE_DIR / "en" / "index.html").is_file())
        self.assertLess(total, 25 * 1024 * 1024)

    def test_tab_row_is_responsive(self):
        """탭 줄: 고정 폭과 말줄임이 없고(가변 폭, 안 잘림), 넘치면 이전/다음 버튼으로 가로 이동한다."""
        css = (pp.SITE_DIR / "css" / "landing.css").read_text(encoding="utf-8")
        tail = css[css.index("탭 줄 반응형"):]
        self.assertRegex(tail, r"\.view-link \{[^}]*flex: 0 0 auto;[^}]*width: auto;[^}]*overflow: visible;[^}]*text-overflow: clip")
        self.assertIn("overflow-x: auto", css)
        js = (pp.SITE_DIR / "guide.js").read_text(encoding="utf-8")
        self.assertIn("views-prev", js)
        for rel in ("index.html", "en/index.html"):
            page = (pp.SITE_DIR / rel).read_text(encoding="utf-8")
            self.assertEqual(page.count('class="view-link"'), 13, rel)
            self.assertEqual(len(re.findall(r'<button type="button" class="views-btn views-(?:prev|next)" aria-label="[^"]+" hidden>', page)), 2, rel)

    def test_install_steps_shape(self):
        """정식 설치 안내: 4단계 묶음(1 준비물, 2 애드온, 3 서비스, 4 실행)과 제거(5). 서비스 단계는 설치 두 줄뿐이고 `wask serve` 단계는 없다(`wask install` 이 서비스를 한 번 시작하고 평소에는 와스크 아이콘으로 켠다). 저장소 받기·Python·gh 같은 개발자 절차는 사용자 안내에 없다."""
        steps = pp.load_install_steps(pp.STEPS_JSON)
        self.assertEqual([s["id"] for s in steps],
                         ["uv", "claude", "claude-login", "addon", "uv-tool", "wask-install", "wask-run", "service-stop", "wask-uninstall", "uv-uninstall", "addon-remove"])
        self.assertEqual(sorted({s["group"] for s in steps}), [1, 2, 3, 4, 5])
        self.assertNotIn("wask-serve", [s["id"] for s in steps], "서비스 실행 단계는 없다(wask serve 는 문제 해결 문서에만 있다)")
        self.assertFalse([s["id"] for s in steps if s.get("cmd") == "wask serve"])
        self.assertEqual(len({s["id"] for s in steps}), len(steps), "단계 id 가 겹친다")
        self.assertEqual([s["id"] for s in steps if s["state"] == "soon"], [])
        for s in steps:
            self.assertIn(s["state"], ("now", "soon"), s["id"])
            for lang in ("ko", "en"):
                self.assertTrue(s[lang]["title"].strip() and s[lang]["desc"].strip(), (s["id"], lang))
            if s["state"] == "soon":
                self.assertNotIn("cmd", s, "준비 중 단계에는 명령을 쓰지 않는다")
        for gone in ("repo", "python", "gh", "gh-login", "slots", "db", "link", "run", "uninstall", "remove"):
            self.assertNotIn(gone, [s["id"] for s in steps], "개발 체크아웃 절차는 CONTRIBUTING 으로 옮겼다")
        # CurseForge 에서 검색해 설치하는 것을 전제로 하므로 승인 심사 안내(cfPending)는 두지 않는다
        self.assertEqual([s["id"] for s in steps if "cfPending" in s], [])

    def test_install_steps_match_sources(self):
        """설치 명령은 공식 문서 원문과 README·CONTRIBUTING 의 명령을 따른다(개발 체크아웃 명령은 실제 스크립트로 확인한다)."""
        by = {s["id"]: s for s in pp.load_install_steps(pp.STEPS_JSON)}
        cmd = {k: s.get("cmd") for k, s in by.items()}
        # uv 공식 설치 문서(docs.astral.sh/uv/getting-started/installation)와 Claude Code 설치 문서(code.claude.com/docs/en/setup)의 원문
        self.assertEqual(cmd["uv"], 'powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"')
        self.assertEqual((cmd["claude"], cmd["claude-login"]), ("irm https://claude.ai/install.ps1 | iex", "claude"))
        # 정식 설치(PyPI): uv tool install wow-ask -> wask install -> 와스크 아이콘 실행(명령 없음), 제거는 wask uninstall -> uv tool uninstall wow-ask -> CurseForge 에서 애드온 제거
        self.assertEqual([cmd[k] for k in ("uv-tool", "wask-install", "wask-uninstall", "uv-uninstall")],
                         ["uv tool install wow-ask", "wask install", "wask uninstall", "uv tool uninstall wow-ask"])
        self.assertEqual([by[k]["group"] for k in ("uv", "claude", "claude-login")], [1, 1, 1])
        self.assertEqual(by["addon"]["group"], 2)
        self.assertEqual([by[k]["group"] for k in ("uv-tool", "wask-install")], [3, 3])
        self.assertEqual(by["wask-run"]["group"], 4)
        self.assertEqual([by[k]["group"] for k in ("service-stop", "wask-uninstall", "uv-uninstall", "addon-remove")], [5, 5, 5, 5])
        ids = [s["id"] for s in by.values()]
        self.assertLess(ids.index("service-stop"), ids.index("wask-uninstall"), "제거는 서비스를 먼저 끈다")
        self.assertTrue(all(c is None for k, c in cmd.items() if k in ("addon", "wask-run", "service-stop", "addon-remove")))   # CurseForge 단계, 아이콘 실행, 서비스 끄기(트레이)는 명령이 아니다
        for k in ("addon", "addon-remove"):
            for lang in ("ko", "en"):
                self.assertIn("CurseForge", by[k][lang]["title"] + by[k][lang]["desc"], (k, lang))
        readme = (pp.REPO_ROOT / "README.md").read_text(encoding="utf-8")
        readme_en = (pp.REPO_ROOT / "README.en.md").read_text(encoding="utf-8")
        for r in (readme, readme_en):
            for k in ("uv", "claude", "uv-tool", "wask-install", "wask-uninstall", "uv-uninstall"):
                self.assertIn(cmd[k], r, k)
        # README 의 설치 절도 같은 단계다: 서비스를 따로 실행하는 단계가 없고 와스크 아이콘 실행이 있다
        for r, a, b, icon in ((readme, "## 설치", "## 사용법", "와스크` 아이콘"), (readme_en, "## Install", "## Usage", "`와스크` (Wask) icon")):
            sect = r[r.index(a):r.index(b)]
            self.assertNotIn("wask serve", sect)
            self.assertIn(icon, sect)
        for k in ("wask-install", "wask-run"):
            for lang in ("ko", "en"):
                self.assertNotIn("wask serve", by[k][lang]["desc"], (k, lang))
        # 옵션과 문제 해결(게임 폴더 지정, wask serve)은 문제 해결 문서 한 곳에 있다
        trouble = (pp.REPO_ROOT / "docs" / "install-troubleshooting.md").read_text(encoding="utf-8")
        for t in ("--game-root", "wask serve", "WOWF_GAME_ROOT", "종료 코드 3"):
            self.assertIn(t, trouble, t)
        self.assertIn("update-shell", by["uv-tool"]["ko"]["desc"])   # 설치 직후 wask 가 PATH 에 없을 때의 안내(docs/36c 7절)
        self.assertIn("update-shell", by["uv-tool"]["en"]["desc"])
        # 개발 체크아웃 명령(저장소 받기, 슬롯, DB, install.ps1, 서비스 실행)은 CONTRIBUTING 에 있고 실제 스크립트가 그 명령을 받는다
        contrib = (pp.REPO_ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
        for c in ("git clone https://github.com/whyjp/wow-ask.git",
                  "pushd tools\\wowf_ask; python -X utf8 -m wask.slots init --variant dev; popd",
                  "python -X utf8 tools\\wowf_db\\build.py build",
                  "powershell -ExecutionPolicy Bypass -File tools\\wowf_ask\\install.ps1",
                  "pushd tools\\wowf_ask; python -X utf8 -m wask serve --game-root",
                  "powershell -ExecutionPolicy Bypass -File tools\\wowf_ask\\uninstall.ps1"):
            self.assertIn(c, contrib, c)
        pyproject = (pp.REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn('requires-python = ">=3.11"', pyproject)
        self.assertIn("Python 3.11", contrib)
        # 제거: uninstall.ps1 이 있고 -GameRoot 를 받으며, 연결 257개 = install.ps1 의 애드온 1 + 슬롯 1..256 (WowfAskData 는 연결하지 않는다)
        ins = (pp.REPO_ROOT / "tools" / "wowf_ask" / "install.ps1").read_text(encoding="utf-8")
        unins = (pp.REPO_ROOT / "tools" / "wowf_ask" / "uninstall.ps1").read_text(encoding="utf-8")
        for src in (ins, unins):
            self.assertIn("[string]$GameRoot", src)
        # install.ps1 은 tools/addon_deploy.py 로 dev 변형(WowAsk-dev + WowAskDevSlot001..256 = 257)을 놓는다. 정식 이름(-Variant prod)도 고를 수 있다
        self.assertTrue("addon_deploy.py" in ins and "'dev'" in ins and "ValidateSet('dev', 'prod')" in ins and "WowfAskData" not in ins)
        self.assertTrue("1..256" in unins and "'WowAsk-dev'" in unins and "'WowAsk'" in unins and "WowAskDevSlot{0:D3}" in unins)
        self.assertIn("'WowfAskData'", unins)   # 남아 있는 데이터 폴더 연결은 제거 스크립트가 지운다
        self.assertIn("-Variant prod", contrib)
        self.assertIn("257", contrib)
        # DB 위치는 빌드 스크립트의 경로와 같다(개발 체크아웃 제거 안내가 지우라고 하는 파일)
        build = (pp.REPO_ROOT / "tools" / "wowf_db" / "build.py").read_text(encoding="utf-8")
        self.assertIn('DB_PATH = REPO_ROOT / "data" / "db" / "local.sqlite"', build)
        self.assertIn("data/db/local.sqlite", contrib)

    def test_curseforge_link_single_source(self):
        """CurseForge 주소는 install_steps.json 의 addon 단계 link.url 한 곳이 원천이다. 랜딩 두 언어의 버튼, README 두 개, 문제 해결 문서, 게임 안 정보 탭(Info.lua), 등록 문안의 공개 주소 행이 모두 같은 값이다.
        앱 직접 설치 주소(curseforge://)는 파일 ID 를 고정해 새 버전이 나와도 옛 파일을 설치하므로 어디에도 쓰지 않는다. 사이트 접속 확인은 자동으로 하지 않았다(봇 차단 403): 사용자 확인이 남아 있다."""
        by = {s["id"]: s for s in pp.load_install_steps(pp.STEPS_JSON)}
        link = by["addon"]["link"]
        url = link["url"]
        self.assertEqual(url, "https://www.curseforge.com/wow/addons/wowask")
        self.assertEqual([s["id"] for s in by.values() if "link" in s], ["addon"], "링크는 애드온 단계에만 있다")
        for lang in ("ko", "en"):
            self.assertTrue(link[lang].strip())
        for rel, lang in (("index.html", "ko"), ("en/index.html", "en")):
            page = (pp.SITE_DIR / rel).read_text(encoding="utf-8")
            btn = '<p class="btnrow"><a class="btn" href="' + url + '" target="_blank" rel="noopener noreferrer">' + link[lang] + '</a></p>'
            self.assertEqual(page.count(btn), 1, rel)
            self.assertEqual(page.count(url), 1, (rel, "랜딩의 다른 곳에는 이 주소가 없다"))
            i = page.index(btn)
            self.assertLess(page.rindex('id="step-addon"', 0, i), i)                       # 버튼은 addon 단계 안에 있다
            self.assertNotIn('id="step-', page[page.rindex('id="step-addon"', 0, i) + 10:i])   # 다음 단계로 넘어가지 않았다
        for rel in ("README.md", "README.en.md", "docs/install-troubleshooting.md", "dev/WowAsk/README.md"):
            self.assertIn(url, (pp.REPO_ROOT / rel).read_text(encoding="utf-8"), rel)
        listing = (pp.REPO_ROOT / "docs" / "curseforge-listing.md").read_text(encoding="utf-8")
        self.assertIn("| 공개 주소 | `" + url + "`", listing)
        self.assertNotIn("404", listing)
        release = (pp.REPO_ROOT / "docs" / "37-curseforge-release.md").read_text(encoding="utf-8")
        self.assertIn("| 공개 주소 | `" + url + "`", release)
        self.assertNotIn("지금은 404", release)
        info = (pp.REPO_ROOT / "dev" / "WowAsk" / "Core" / "Info.lua").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r'curseUrl = "([^"]*)"', info), [url])
        for rel in ("README.md", "README.en.md", "docs/install-troubleshooting.md", "docs/curseforge-listing.md", "tools/site/install_steps.json",
                    "tools/site/i18n/ko.json", "tools/site/i18n/en.json", "site/index.html", "site/en/index.html", "dev/WowAsk/Core/Info.lua"):
            self.assertNotIn("curseforge://", (pp.REPO_ROOT / rel).read_text(encoding="utf-8"), rel)

    def test_removal_order_stops_service_first(self):
        """제거 순서는 한·영 모든 안내에서 같다: 서비스 끄기(트레이 종료) -> wask uninstall -> uv tool uninstall wow-ask -> CurseForge 에서 애드온 제거.
        wask uninstall 은 서비스를 끄지 않으므로 서비스 끄기가 첫째이고, 트레이 아이콘이 없을 때의 길(와스크 아이콘을 실행한 뒤 종료)이 함께 적혀 있다."""
        def order(text, *keys):
            pos = [text.index(k) for k in keys]
            self.assertEqual(pos, sorted(pos), keys)
        readme = (pp.REPO_ROOT / "README.md").read_text(encoding="utf-8")
        sect = readme[readme.index("**제거.**"):]
        sect = sect[:sect.index("\n")]
        order(sect, "`종료`로 서비스를 끕니다", "`와스크` 아이콘을 실행한 뒤 `종료`", "`wask uninstall`", "`uv tool uninstall wow-ask`", "CurseForge에서 제거")
        readme_en = (pp.REPO_ROOT / "README.en.md").read_text(encoding="utf-8")
        sect = readme_en[readme_en.index("**Uninstall.**"):]
        sect = sect[:sect.index("\n")]
        order(sect, "stop the service with `종료` (Exit)", "run the `와스크` icon first, then `종료`", "`wask uninstall`", "`uv tool uninstall wow-ask`", "remove the addon in CurseForge")
        listing = (pp.REPO_ROOT / "docs" / "curseforge-listing.md").read_text(encoding="utf-8")
        sect = listing[listing.index("To remove it,"):]
        sect = sect[:sect.index("\n")]
        order(sect, "stop the service with Exit in the tray menu", "run the Wask icon first, then Exit", "`wask uninstall`", "`uv tool uninstall wow-ask`", "remove this addon here")
        trouble = (pp.REPO_ROOT / "docs" / "install-troubleshooting.md").read_text(encoding="utf-8")
        sect = trouble[trouble.index("순서는 (1) 트레이 메뉴의 `종료`로 서비스 끄기"):]
        sect = sect[:sect.index("\n")]
        order(sect, "(1) 트레이 메뉴의 `종료`", "(2) `wask uninstall`", "(3) `uv tool uninstall wow-ask`", "(4) CurseForge에서 애드온 제거")
        self.assertIn("`wask uninstall`은 서비스를 끄지 않는다", sect)
        mvp = (pp.REPO_ROOT / "docs" / "11-mvp-contract.md").read_text(encoding="utf-8")
        sect = mvp[mvp.index("- 제거 흐름은"):]
        sect = sect[:sect.index("\n")]
        order(sect, "서비스 끄기(트레이 `종료`)", "`wask uninstall`", "`uv tool uninstall wow-ask`", "CurseForge 에서 애드온 제거")
        by = {s["id"]: s for s in pp.load_install_steps(pp.STEPS_JSON)}
        for lang, word in (("ko", "종료"), ("en", "Exit")):
            self.assertIn(word, by["service-stop"][lang]["desc"], lang)
        for rel in ("index.html", "en/index.html"):
            page = (pp.SITE_DIR / rel).read_text(encoding="utf-8")
            order(page, 'id="step-service-stop"', 'id="step-wask-uninstall"', 'id="step-uv-uninstall"', 'id="step-addon-remove"')

    def test_no_login_screen_claim_and_no_stale_curseforge_row(self):
        """트레이 `로그인…` 은 대시보드 창을 열 뿐 로그인 화면이 따로 없다. 사용자 설명(README, 랜딩, 등록 문안)은 `로그인…` 을 말하지 않고, 랜딩 프로젝트 정보 표의 CurseForge 행은 현재 사실이다(아직 없음/None yet 이 아니다)."""
        for rel in ("README.md", "README.en.md", "docs/curseforge-listing.md", "tools/site/i18n/ko.json", "tools/site/i18n/en.json", "site/index.html", "site/en/index.html"):
            txt = (pp.REPO_ROOT / rel).read_text(encoding="utf-8")
            self.assertNotIn("로그인…", txt, rel)
        trouble = (pp.REPO_ROOT / "docs" / "install-troubleshooting.md").read_text(encoding="utf-8")
        self.assertIn("| `모델 선택…` | 대시보드의 `모델 선택` 화면을 연다 |", trouble)
        self.assertNotIn("로그인 화면", trouble)
        for rel in ("index.html", "en/index.html"):
            page = (pp.SITE_DIR / rel).read_text(encoding="utf-8")
            rows = re.findall(r'<tr><td class="k">CurseForge</td><td>(.*?)</td></tr>', page)
            self.assertEqual(len(rows), 1, rel)
            self.assertIn("WowAsk", rows[0], rel)
            for stale in ("아직 없음", "None yet", "준비 중", "Preparing"):
                self.assertNotIn(stale, rows[0], (rel, stale))

    def test_install_steps_cf_pending_rendered_only_when_present(self):
        """cfPending 이 있는 단계에만 승인 심사 안내가 붙고, 없으면 페이지에 그 안내가 없다(승인 뒤 필드를 지워도 시험이 깨지지 않는다)."""
        steps = pp.load_install_steps(pp.STEPS_JSON)
        want = sum(1 for s in steps if "cfPending" in s)
        for rel in ("index.html", "en/index.html"):
            page = (pp.SITE_DIR / rel).read_text(encoding="utf-8")
            self.assertEqual(page.count('id="cf-pending"'), want, rel)

    def test_no_plain_email_in_site(self):
        for p in pp.SITE_DIR.rglob("*"):
            if p.is_file() and p.suffix.lower() in (".html", ".js", ".css", ".svg", ".txt"):
                self.assertIsNone(pp.EMAIL_RE.search(p.read_text(encoding="utf-8")), p.name)

    def test_site_links_both_languages(self):
        ko = (pp.SITE_DIR / "index.html").read_text(encoding="utf-8")
        en = (pp.SITE_DIR / "en" / "index.html").read_text(encoding="utf-8")
        self.assertIn('lang="ko"', ko)
        self.assertIn('lang="en"', en)
        self.assertIn('href="en/"', ko)
        self.assertIn('href="../"', en)
        for page in (ko, en):
            self.assertIn("https://github.com/whyjp/wow-ask", page)
            self.assertIn("NOTICE.md", page)
        self.assertIn("영문 지원은 아직 준비되지 않았습니다", ko)
        self.assertIn("English support in the addon and the service is not ready yet", en)

    def test_hreflang_and_canonical_both_pages(self):
        ko = (pp.SITE_DIR / "index.html").read_text(encoding="utf-8")
        en = (pp.SITE_DIR / "en" / "index.html").read_text(encoding="utf-8")
        for page, canon in ((ko, "https://whyjp.github.io/wow-ask/"), (en, "https://whyjp.github.io/wow-ask/en/")):
            self.assertIn('<link rel="canonical" href="%s">' % canon, page)
            self.assertIn('hreflang="ko" href="https://whyjp.github.io/wow-ask/"', page)
            self.assertIn('hreflang="en" href="https://whyjp.github.io/wow-ask/en/"', page)
            self.assertIn('hreflang="x-default" href="https://whyjp.github.io/wow-ask/en/"', page)

    def test_language_auto_select_script(self):
        """루트와 영문 페이지 head 의 인라인 언어 선택 스크립트: 저장값 키, ?lang, 첫 언어 기준 ko 외 영어 폴백, 외부 요청 없음."""
        for rel in ("index.html", "en/index.html"):
            page = (pp.SITE_DIR / rel).read_text(encoding="utf-8")
            head = page.split("</head>", 1)[0]
            self.assertIn("wask.lang", head, rel)
            self.assertIn("lang=(ko|en)", head, rel)
            self.assertIn("navigator.languages", head, rel)
            self.assertIn("location.replace", head, rel)
            self.assertLess(head.index("location.replace"), head.index("<link rel=\"stylesheet\""), rel)   # 스타일보다 먼저(깜빡임 방지)
            self.assertNotRegex(head, r"fetch\(|XMLHttpRequest|sendBeacon", rel)
        js = (pp.SITE_DIR / "guide.js").read_text(encoding="utf-8")
        self.assertIn("wask.lang", js)   # 전환 링크가 선택을 저장한다

    def test_install_boxes_cannot_overflow_panel(self):
        """긴 명령이 카드 밖으로 밀어내지 않게 격자 항목과 명령 상자에 min-width:0 이 있다(브라우저 측정은 수동 시험)."""
        css = (pp.SITE_DIR / "css" / "landing.css").read_text(encoding="utf-8")
        self.assertIn(".flow.flow-cmd { grid-template-columns: minmax(0, 1fr); }", css)
        self.assertIn(".flow > * { min-width: 0; }", css)
        self.assertIn(".step .cmd { min-width: 0; max-width: 100%; }", css)

    def test_copy_buttons_are_icon_only(self):
        for rel in ("index.html", "en/index.html"):
            page = (pp.SITE_DIR / rel).read_text(encoding="utf-8")
            self.assertEqual(len(re.findall(r'<button type="button" class="cmd-copy" data-for="cmd-[a-z-]+" aria-label="[^"]+"></button>', page)), 7, rel)
        self.assertTrue((pp.SITE_DIR / "css" / "assets" / "ic-copy.svg").is_file())

    def test_notice_and_privacy_links(self):
        ko = (pp.SITE_DIR / "index.html").read_text(encoding="utf-8")
        en = (pp.SITE_DIR / "en" / "index.html").read_text(encoding="utf-8")
        for page in (ko, en):
            self.assertIn("docs/privacy.md", page)
            self.assertIn("Anthropic", page)
        self.assertIn("개발자가 운영하는 서버를 두지 않고", ko)
        self.assertIn("no server run by the developer", en)


def md_links(path):
    text = path.read_text(encoding="utf-8")
    text = re.sub(r"```.*?```", "", text, flags=re.S)
    out = []
    for m in re.finditer(r"\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)", text):
        target = m.group(1)
        if target.startswith(("http:", "https:", "mailto:", "#")):
            continue
        out.append(target.split("#")[0])
    return out


class DocsLinksCase(unittest.TestCase):
    """docs/index.md, CONTRIBUTING.md, SECURITY.md, docs/privacy.md 의 상대 링크가 실제 파일을 가리킨다(README 는 별도 작성자 몫)."""

    def test_relative_links_exist(self):
        for rel in ("docs/index.md", "CONTRIBUTING.md", "SECURITY.md", "docs/privacy.md"):
            p = REPO / rel
            if not p.is_file():
                self.fail(f"{rel} 가 없다")
            for target in md_links(p):
                if not target:
                    continue
                self.assertTrue((p.parent / target).exists(), f"{rel}: 링크 대상이 없다: {target}")


if __name__ == "__main__":
    unittest.main()
