"""랜딩 페이지(`site/`) 배포 전 검사와 배포 명령 출력. 표준 라이브러리만 쓰고 파일을 고치지 않는다.

    python -X utf8 tools/publish_pages.py            # 검사 + 배포 명령 출력
    python -X utf8 tools/publish_pages.py --site X   # 다른 폴더 검사(시험용)

검사 항목(하나라도 어기면 종료 코드 1):
  1. site/index.html, site/.nojekyll 이 있다.
  2. 페이지가 읽어 오는 자원(script src, link href, img/source/iframe/audio/video src, CSS url(), @import)이
     모두 사이트 안의 상대 경로이고 실제 파일이 있다. http(s)://, //, 루트 절대 경로(/x), <base> 는 금지
     (프로젝트 페이지는 https://<소유자>.github.io/<저장소>/ 하위 경로로 서빙되므로 루트 절대 경로는 깨진다).
  3. 스크립트에 네트워크 호출(fetch, XMLHttpRequest, sendBeacon, WebSocket, EventSource, import())이 없다(추적·분석 금지).
  4. 이메일 평문과 사용자 홈 경로(C:\\Users\\ 등)가 사이트 파일에 없다(스팸 수집·개인정보 방지).
  5. <html lang>, <title>, meta description, og:title, 파비콘 링크가 있다.
  6. 크기: 파일 하나 25MB 초과는 오류, 합계 10MB 초과는 경고.
  7. (단계 원천이 있으면) 원천 `tools/site/install_steps.json` 의 형식(id 형식과 중복, state, group, ko·en 의 title·desc,
     준비 중 단계에 cmd 없음, 깨진 JSON)이 맞고, 모든 페이지의 설치 안내 명령이 원천과 글자 하나까지 같다
     (모든 페이지에 단계 칸 `id="step-<id>"` 가 있고, 한국어 index.html 은 한국어 제목, 그 밖의 페이지는 영어 제목도 확인).

배포: main 에 합쳐지면 `.github/workflows/pages.yml` 이 같은 검사를 다시 돌리고 site/ 를 GitHub Pages 로 올린다.
저장소 Settings > Pages > Source 는 "GitHub Actions" 로 정해 둔다. 이 스크립트는 배포하지 않는다.
"""
import argparse
import html
import json
import os
import posixpath
import re
import struct
import sys
import xml.etree.ElementTree as ET
import zlib
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote

REPO_ROOT = Path(__file__).resolve().parent.parent
SITE_DIR = REPO_ROOT / "site"
STEPS_JSON = REPO_ROOT / "tools" / "site" / "install_steps.json"

MAX_FILE_BYTES = 25 * 1024 * 1024
WARN_TOTAL_BYTES = 10 * 1024 * 1024
TEXT_SUFFIXES = {".html", ".htm", ".css", ".js", ".svg", ".txt", ".json", ".xml", ".md"}
# 공개해도 되는 파일만 허용한다(실수로 들어간 DB, 메모, 환경 파일, 로그가 그대로 공개되는 일을 막는다).
ALLOWED_SUFFIXES = {".html", ".css", ".js", ".svg", ".png", ".webp"}
ALLOWED_NAMES = {".nojekyll", "OFL.txt"}   # 확장자가 없거나 .txt 인 파일은 이 두 개만(OFL.txt 는 사이트 루트에서만)

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
HOME_PATH_RE = re.compile(r"(?i)(?:[A-Z]:[\\/]+Users[\\/]+|/Users/[^/\s]+/|/home/[^/\s]+/)")
CSS_URL_RE = re.compile(r"url\(\s*(['\"]?)(.*?)\1\s*\)", re.I | re.S)
CSS_IMPORT_RE = re.compile(r"@import\s+(?:url\(\s*)?(['\"]?)([^'\")\s;]+)\1", re.I)
NETWORK_RE = re.compile(r"\b(fetch\s*\(|XMLHttpRequest|sendBeacon|WebSocket\s*\(|EventSource\s*\(|import\s*\()")
NON_LOADING_RELS = {"canonical", "alternate", "author", "license", "me", "help", "next", "prev"}   # 이동·메타 링크라 자원을 읽어 오지 않는다
BACKGROUND_TAGS = {"body", "table", "td", "th", "tr"}
URL_ATTRS = {"script": ["src"], "img": ["src"], "source": ["src"], "iframe": ["src"], "audio": ["src"],
             "video": ["src", "poster"], "embed": ["src"], "track": ["src"], "object": ["data"]}


def is_external(url):
    u = url.strip().lower()
    return u.startswith(("http:", "https:", "//", "ftp:", "ws:", "wss:"))


class PageScan(HTMLParser):
    """HTML 한 파일에서 읽어 오는 자원, 이동 링크, 인라인 스크립트와 스타일, 메타 정보를 모은다."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.loads = []       # (태그, 속성, 값)
        self.links = []       # <a href>
        self.scripts = []     # 인라인 스크립트 본문
        self.styles = []      # 인라인 스타일 본문(<style>과 style="" 속성)
        self.meta = {}        # name/property -> content
        self.title = ""
        self.lang = None
        self.rels = []        # (rel 집합, href)
        self.has_base = False
        self._in = None

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        if tag == "html":
            self.lang = a.get("lang")
        elif tag == "base":
            self.has_base = True
        elif tag == "meta":
            key = a.get("name") or a.get("property")
            if key:
                self.meta[key] = a.get("content", "")
            if a.get("http-equiv", "").lower() == "refresh":   # 자동 이동: 외부 주소로 보내는 우회
                m = re.search(r"url\s*=\s*['\"]?([^'\";]+)", a.get("content", ""), re.I)
                self.loads.append(("meta", "refresh", m.group(1).strip() if m else a.get("content", "")))
        elif tag == "link":
            rel = set(a.get("rel", "").lower().split())
            href = a.get("href", "")
            self.rels.append((rel, href))
            # rel 토큰이 하나라도 자원을 읽어 오는 종류(stylesheet, icon, preload 등)이거나 rel 이 없으면 읽어 오는 링크로 본다
            if href and (not rel or not rel <= NON_LOADING_RELS):
                self.loads.append(("link", "href", href))
        elif tag == "a":
            if a.get("href"):
                self.links.append(a["href"])
            for u in a.get("ping", "").split():
                self.loads.append(("a", "ping", u))
        elif tag == "area" and a.get("ping"):
            for u in a["ping"].split():
                self.loads.append(("area", "ping", u))
        elif tag == "input" and a.get("type", "").lower() == "image" and a.get("src"):
            self.loads.append(("input", "src", a["src"]))
        elif tag in BACKGROUND_TAGS and a.get("background"):
            self.loads.append((tag, "background", a["background"]))
        elif tag in URL_ATTRS:
            for at in URL_ATTRS[tag]:
                if a.get(at):
                    self.loads.append((tag, at, a[at]))
            if tag in ("img", "source") and a.get("srcset"):
                for part in a["srcset"].split(","):
                    if part.strip():
                        self.loads.append((tag, "srcset", part.strip().split()[0]))
        if a.get("style"):
            self.styles.append(a["style"])
        if tag in ("script", "style", "title"):
            self._in = tag
            self._buf = []

    def handle_data(self, data):
        if self._in:
            self._buf.append(data)

    def handle_endtag(self, tag):
        if self._in == tag:
            text = "".join(self._buf)
            if tag == "script":
                self.scripts.append(text)
            elif tag == "style":
                self.styles.append(text)
            elif tag == "title":
                self.title = text.strip()
            self._in = None


def resolve_local(site_dir, from_rel, url):
    """사이트 안 상대 경로면 실제 Path, 사이트 밖으로 나가면 None. 쿼리와 해시는 뗀다."""
    clean = unquote(re.split(r"[?#]", url, maxsplit=1)[0])
    if not clean:
        return site_dir
    base = posixpath.dirname(from_rel)
    joined = posixpath.normpath(posixpath.join(base, clean))
    if joined.startswith("..") or posixpath.isabs(joined):
        return None
    return site_dir / joined


def check_url(site_dir, from_rel, what, url, errors, allow_external=False):
    u = url.strip()
    if not u or u.startswith(("#", "mailto:", "tel:", "javascript:")):
        return
    if u.lower().startswith("data:"):
        return
    if is_external(u):
        if not allow_external:
            errors.append(f"{from_rel}: 외부 URL 로드 금지 ({what}): {u}")
        return
    if "\\" in u:
        errors.append(f"{from_rel}: 경로에 역슬래시(\\)가 있다. 슬래시(/)만 쓴다(Windows 와 Linux 가 다르게 읽는다) ({what}): {u}")
        return
    if u.startswith("/"):
        errors.append(f"{from_rel}: 루트 절대 경로는 하위 경로 배포에서 깨진다 ({what}): {u}")
        return
    target = resolve_local(site_dir, from_rel, u)
    if target is None:
        errors.append(f"{from_rel}: 사이트 밖을 가리키는 경로 ({what}): {u}")
    elif not target.exists():
        errors.append(f"{from_rel}: 파일이 없다 ({what}): {u}")


def check_css_text(site_dir, from_rel, css, errors):
    for m in CSS_URL_RE.finditer(css):
        check_url(site_dir, from_rel, "CSS url()", m.group(2), errors)
    for m in CSS_IMPORT_RE.finditer(css):
        check_url(site_dir, from_rel, "CSS @import", m.group(2), errors)


STEP_ID_RE = re.compile(r"^[a-z][a-z0-9-]*$")
STEP_STATES = ("now", "soon")
STEP_LANGS = ("ko", "en")
STEP_LINK_URL_RE = re.compile(r"^https://www\.curseforge\.com/wow/addons/[a-z0-9][a-z0-9-]*$")   # 설치 단계 링크는 CurseForge 프로젝트 주소만 받는다


def validate_install_steps(data):
    """install_steps.json 을 읽은 값(data)을 검사해 (단계 목록, 오류 목록)을 돌려준다. 예외를 던지지 않는다.
    단계 = {id, group, state, cmd?, ko: {title, desc}, en: {title, desc}}.
    id 는 `^[a-z][a-z0-9-]*$` 이고 겹치지 않는다(HTML id 로 그대로 쓰인다). state 는 now 또는 soon, group 은 정수,
    ko 와 en 모두 title 과 desc 가 있고, link 는 있으면 {url, ko, en}(url 은 CurseForge 프로젝트 주소)이며, cmd 는 있으면 문자열이며 준비 중(soon) 단계에는 없다. cfPending 은 있으면 {ko, en} 문자열 한 쌍이다."""
    errors = []
    steps = data.get("steps") if isinstance(data, dict) else None
    if not isinstance(steps, list):
        return [], ["install_steps.json: 최상위에 단계 목록 `steps` 가 없다"]
    seen = set()
    good = []
    for n, s in enumerate(steps, 1):
        if not isinstance(s, dict):
            errors.append(f"install_steps.json: {n}번째 단계가 객체가 아니다")
            continue
        sid = s.get("id")
        tag = f"{n}번째 단계" + (f" [{sid}]" if isinstance(sid, str) and sid else "")
        before = len(errors)
        if not isinstance(sid, str) or not STEP_ID_RE.fullmatch(sid):
            errors.append(f"install_steps.json: {tag}: id 는 영문 소문자로 시작하고 영문 소문자, 숫자, 하이픈만 쓴다: {sid!r}")
        elif sid in seen:
            errors.append(f"install_steps.json: {tag}: id 가 겹친다")
        else:
            seen.add(sid)
        if s.get("state") not in STEP_STATES:
            errors.append(f"install_steps.json: {tag}: state 는 now 또는 soon 이다: {s.get('state')!r}")
        g = s.get("group")
        if not isinstance(g, int) or isinstance(g, bool):
            errors.append(f"install_steps.json: {tag}: group 은 정수다: {g!r}")
        for lang in STEP_LANGS:
            tx = s.get(lang)
            if not isinstance(tx, dict):
                errors.append(f"install_steps.json: {tag}: {lang} 가 없다")
                continue
            for key in ("title", "desc"):
                if not isinstance(tx.get(key), str) or not tx[key].strip():
                    errors.append(f"install_steps.json: {tag}: {lang}.{key} 가 없다")
        if "cfPending" in s:   # 승인 심사 안내 한 줄(CurseForge 승인 뒤 이 필드만 지운다). 두 언어 모두 있어야 한다
            cp = s["cfPending"]
            if not isinstance(cp, dict) or set(cp) != set(STEP_LANGS) or not all(isinstance(cp[k], str) and cp[k].strip() for k in STEP_LANGS):
                errors.append(f"install_steps.json: {tag}: cfPending 은 ko 와 en 이 모두 비어 있지 않은 문자열인 객체다")
        if "link" in s:   # 선택: {url, ko, en}. url 은 CurseForge 프로젝트 주소 한 형태만, ko 와 en 은 버튼 글(비어 있지 않은 한 줄)
            lk = s["link"]
            if not isinstance(lk, dict) or set(lk) != {"url", *STEP_LANGS}:
                errors.append(f"install_steps.json: {tag}: link 는 url, ko, en 만 가진 객체다")
            else:
                if not isinstance(lk["url"], str) or not STEP_LINK_URL_RE.fullmatch(lk["url"]):
                    errors.append(f"install_steps.json: {tag}: link.url 은 https://www.curseforge.com/wow/addons/<슬러그> 형태여야 한다: {lk['url']!r}")
                for lang in STEP_LANGS:
                    if not isinstance(lk[lang], str) or not lk[lang].strip() or "\n" in lk[lang]:
                        errors.append(f"install_steps.json: {tag}: link.{lang} 는 비어 있지 않은 한 줄 문자열이다")
        if "cmd" in s:
            if not isinstance(s["cmd"], str) or not s["cmd"].strip():
                errors.append(f"install_steps.json: {tag}: cmd 는 비어 있지 않은 문자열이다")
            elif s.get("state") == "soon":
                errors.append(f"install_steps.json: {tag}: 준비 중(soon) 단계에는 cmd 를 두지 않는다")
        if len(errors) == before:
            good.append(s)
    return (good if not errors else []), errors


def read_install_steps(path):
    """파일을 읽어 (단계 목록, 오류 목록). 파일이 없거나 JSON 이 깨져도 오류 목록으로 돌려준다."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:   # JSONDecodeError 와 UnicodeDecodeError 는 ValueError
        return [], [f"install_steps.json 을 읽지 못했다: {type(e).__name__}: {e}"]
    return validate_install_steps(data)


def load_install_steps(path):
    """tools/site/install_steps.json 의 단계 목록. 잘못되었으면 오류 전체를 담은 ValueError 를 던진다(빌더가 메시지로 보여 준다)."""
    steps, errors = read_install_steps(path)
    if errors:
        raise ValueError(chr(10).join(errors))
    return steps


PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
SQLITE_MAGIC = b"SQLite format 3\x00"
TEXT_ONLY_SUFFIXES = {".html", ".htm", ".css", ".js", ".svg", ".txt"}
JS_PATH_RE = re.compile(r"""(["'`])([^"'`\s<>]{1,200}?\.(?:png|webp|svg|css|js|html|txt))\1""", re.I)
META_IMAGE_KEYS = ("og:image", "twitter:image")


def is_link(path):
    """심볼릭 링크나 junction 이면 True(공개 폴더 밖 파일을 끌어들이는 우회를 막는다)."""
    if os.path.islink(path):
        return True
    isj = getattr(os.path, "isjunction", None)
    return bool(isj and isj(path))


def scan_tree(site_dir):
    """(파일 Path 목록, 링크 상대 경로 목록). os.walk 로 링크를 따라 들어가지 않고 돌며 링크는 파일 목록에서 뺀다."""
    files, links = [], []
    for root, dirs, names in os.walk(site_dir, followlinks=False):
        for d in list(dirs):
            if is_link(os.path.join(root, d)):
                links.append(Path(root, d).relative_to(site_dir).as_posix())
                dirs.remove(d)
        for n in names:
            path = Path(root, n)
            if is_link(path):
                links.append(path.relative_to(site_dir).as_posix())
            else:
                files.append(path)
    return sorted(files), sorted(links)


def read_text_file(p):
    """UTF-8 텍스트면 문자열, 아니면 None."""
    try:
        return p.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return None


# PNG 에 들어가도 되는 청크. tEXt, zTXt, iTXt, eXIf 같은 메타데이터 청크는 경로나 이메일을 숨길 수 있어 허용하지 않는다.
PNG_ALLOWED_CHUNKS = {b"IHDR", b"PLTE", b"tRNS", b"IDAT", b"IEND", b"gAMA", b"cHRM", b"sRGB", b"pHYs", b"sBIT", b"bKGD"}
# iCCP 는 압축된 프로필이라 안을 볼 수 없어 허용하지 않는다. 길이가 정해진 청크는 길이를 검사한다.
PNG_FIXED_LEN = {b"IHDR": 13, b"gAMA": 4, b"cHRM": 32, b"sRGB": 1, b"pHYs": 9}
MAX_TEXT_BYTES = 1024 * 1024   # 텍스트(HTML, CSS, JS, SVG)는 1MB 까지: 정규식 검사가 입력 길이에 이차로 늘 수 있어 상한을 둔다
WEBP_ALLOWED_CHUNKS = {b"VP8 ", b"VP8L", b"VP8X", b"ALPH", b"ANIM", b"ANMF"}   # 대소문자 구분. EXIF, XMP, ICCP, 소문자 exif 등은 모두 거부
WEBP_IMAGE_CHUNKS = {b"VP8 ", b"VP8L", b"ANMF"}
SVG_BAD_TAGS = {"script", "foreignobject", "iframe", "embed", "object", "audio", "video"}


def scan_private(rel, label, data, errors):
    """바이트열(이미지의 메타데이터 부분)에 홈 경로나 이메일이 있으면 오류."""
    text = data.decode("latin-1")
    if HOME_PATH_RE.search(text):
        errors.append(f"{rel}: {label}에 사용자 홈 경로가 들어 있다")
    if EMAIL_RE.search(text):
        errors.append(f"{rel}: {label}에 이메일이 들어 있다")


def check_png(rel, data, errors):
    """서명, 청크 길이와 CRC, IHDR 하나로 시작, IEND 로 끝남(뒤 데이터 금지), 허용 청크만, 고정 길이 청크의 길이,
    IDAT 를 이어 zlib 으로 풀어 끝까지 소비되는지(뒤에 붙은 데이터 금지), 메타 청크 안 개인정보."""
    if not data.startswith(PNG_MAGIC):
        errors.append(f"{rel}: PNG 가 아니다(매직 바이트 불일치)")
        return
    i, first, ended, idat, n_ihdr = len(PNG_MAGIC), True, False, [], 0
    while i + 12 <= len(data):
        n = struct.unpack(">I", data[i:i + 4])[0]
        ctype = data[i + 4:i + 8]
        name = ctype.decode("latin-1")
        end = i + 12 + n
        if end > len(data):
            errors.append(f"{rel}: PNG 청크가 파일 끝에서 잘렸다")
            return
        body = data[i + 8:i + 8 + n]
        if zlib.crc32(ctype + body) & 0xFFFFFFFF != struct.unpack(">I", data[i + 8 + n:end])[0]:
            errors.append(f"{rel}: PNG 청크 {name} 의 CRC 가 맞지 않는다")
            return
        if first and ctype != b"IHDR":
            errors.append(f"{rel}: PNG 가 IHDR 로 시작하지 않는다")
            return
        first = False
        if ctype == b"IHDR":
            n_ihdr += 1
        if ctype not in PNG_ALLOWED_CHUNKS:
            errors.append(f"{rel}: PNG 에 허용하지 않는 청크가 있다: {name}(메타데이터와 압축 프로필 청크는 개인정보를 숨길 수 있다)")
        elif ctype in PNG_FIXED_LEN and n != PNG_FIXED_LEN[ctype]:
            errors.append(f"{rel}: PNG 청크 {name} 의 길이가 {PNG_FIXED_LEN[ctype]} 바이트가 아니다({n})")
        if ctype == b"IDAT":
            idat.append(body)
        else:
            scan_private(rel, f"PNG 청크 {name}", body, errors)
        i = end
        if ctype == b"IEND":
            ended = True
            break
    if n_ihdr != 1:
        errors.append(f"{rel}: PNG 의 IHDR 가 {n_ihdr}개다(하나여야 한다)")
    if not ended:
        errors.append(f"{rel}: PNG 가 IEND 로 끝나지 않는다")
    elif i != len(data):
        errors.append(f"{rel}: PNG 의 IEND 뒤에 {len(data) - i} 바이트가 더 붙어 있다")
    if idat:
        d = zlib.decompressobj()
        try:
            d.decompress(b"".join(idat), 1 << 28)
            if d.unconsumed_tail:
                errors.append(f"{rel}: PNG 의 IDAT 를 풀면 256MB 를 넘는다")
            elif not d.eof:
                errors.append(f"{rel}: PNG 의 IDAT zlib 스트림이 끝나지 않았다")
            elif d.unused_data:
                errors.append(f"{rel}: PNG 의 IDAT 압축 스트림 뒤에 {len(d.unused_data)} 바이트가 더 붙어 있다")
        except zlib.error as e:
            errors.append(f"{rel}: PNG 의 IDAT 를 zlib 으로 풀지 못했다({e})")
    else:
        errors.append(f"{rel}: PNG 에 IDAT 가 없다")


def check_webp(rel, data, errors):
    """RIFF 크기가 파일 크기와 같고, 허용 청크(VP8, VP8L, VP8X, ALPH, ANIM, ANMF)만 있고, 이미지 청크가 하나 이상 있다."""
    if not (data[:4] == b"RIFF" and data[8:12] == b"WEBP"):
        errors.append(f"{rel}: WebP 가 아니다(매직 바이트 불일치)")
        return
    if struct.unpack("<I", data[4:8])[0] + 8 != len(data):
        errors.append(f"{rel}: WebP 의 RIFF 크기가 파일 크기와 다르다(뒤에 붙은 데이터가 있을 수 있다)")
        return
    i, image = 12, 0
    while i < len(data):
        if i + 8 > len(data):
            errors.append(f"{rel}: WebP 청크 머리가 잘렸다")
            return
        ctype = data[i:i + 4]
        n = struct.unpack("<I", data[i + 4:i + 8])[0]
        if i + 8 + n > len(data):
            errors.append(f"{rel}: WebP 청크가 파일 끝에서 잘렸다")
            return
        if ctype not in WEBP_ALLOWED_CHUNKS:
            errors.append(f"{rel}: WebP 에 허용하지 않는 청크가 있다: {ctype.decode('latin-1').strip()}")
        image += ctype in WEBP_IMAGE_CHUNKS
        i += 8 + n + (n & 1)
    if not image:
        errors.append(f"{rel}: WebP 에 이미지 청크(VP8, VP8L, ANMF)가 없다")


def check_binary(rel, data, errors):
    """확장자와 내용이 맞는지(그림으로 위장한 DB, 뒤에 붙은 데이터, 메타데이터 속 개인정보)."""
    suffix = Path(rel).suffix.lower()
    if SQLITE_MAGIC in data:
        errors.append(f"{rel}: SQLite 데이터베이스 내용이 들어 있다(공개 금지)")
    if suffix == ".png":
        check_png(rel, data, errors)
    elif suffix == ".webp":
        check_webp(rel, data, errors)


def clean_url_text(v):
    """URL 스킴 검사 전에 HTML 엔티티를 풀고 공백과 제어문자를 지운다(java&#9;script: 같은 우회)."""
    t = html.unescape(v)
    return "".join(ch for ch in t if ord(ch) > 32 and ord(ch) != 127).lower()


def check_svg(rel, body, errors):
    """루트가 svg 인 XML 이어야 하고, 스크립트, 이벤트 속성, 외부 참조, @import, javascript:, DOCTYPE 과 ENTITY 는 금지."""
    low = body.lower()
    if "<!doctype" in low or "<!entity" in low or "<?xml-stylesheet" in low:
        errors.append(f"{rel}: SVG 에 DOCTYPE, ENTITY, xml-stylesheet 는 쓰지 않는다")
        return
    try:
        root = ET.fromstring(body)
    except ET.ParseError as e:
        errors.append(f"{rel}: SVG 를 XML 로 읽지 못했다({e})")
        return
    if root.tag.rsplit("}", 1)[-1] != "svg":
        errors.append(f"{rel}: SVG 의 루트 요소가 svg 가 아니다")
    for el in root.iter():
        if not isinstance(el.tag, str):
            continue
        name = el.tag.rsplit("}", 1)[-1].lower()
        if name in SVG_BAD_TAGS:
            errors.append(f"{rel}: SVG 에 <{name}> 요소가 있다(스크립트와 외부 내용 금지)")
        css = [el.text or ""] if name == "style" else []
        for a, v in el.attrib.items():
            an = a.rsplit("}", 1)[-1].lower()
            cv = clean_url_text(v)
            if an.startswith("on"):
                errors.append(f"{rel}: SVG 에 이벤트 속성({an})이 있다")
            if an == "href" and (is_external(cv) or cv.startswith(("javascript:", "data:", "vbscript:"))):
                errors.append(f"{rel}: SVG 에 외부 또는 스크립트 참조가 있다: {v}")
            elif "javascript:" in cv or "vbscript:" in cv:
                errors.append(f"{rel}: SVG 의 {an} 속성에 javascript: 가 들어 있다(<set>, <animate> 의 to, values 포함)")
            css.append(v)
        for c in css:
            if re.search(r"@import", c, re.I):
                errors.append(f"{rel}: SVG 스타일에 @import 가 있다")
            for m in CSS_URL_RE.finditer(c):
                if is_external(clean_url_text(m.group(2))):
                    errors.append(f"{rel}: SVG 의 url() 이 외부를 가리킨다: {m.group(2)}")


def strip_js_comments(src):
    """JS 의 // 와 /* */ 주석을 지운다(따옴표 안의 // 는 그대로). 정규식 리터럴 속 따옴표는 구분하지 못한다(한계)."""
    out, i, n, q = [], 0, len(src), None
    while i < n:
        c = src[i]
        if q:
            out.append(c)
            if c == "\\" and i + 1 < n:
                out.append(src[i + 1])
                i += 2
                continue
            if c == q:
                q = None
            i += 1
            continue
        if c in "'\"`":
            q = c
            out.append(c)
            i += 1
        elif src.startswith("//", i):
            j = src.find("\n", i)
            i = n if j < 0 else j
        elif src.startswith("/*", i):
            j = src.find("*/", i + 2)
            i = n if j < 0 else j + 2
            out.append(" ")
        else:
            out.append(c)
            i += 1
    return "".join(out)


def local_target(site_dir, from_rel, url, files):
    """상대 URL 이 가리키는 사이트 안 파일의 상대 경로(없으면 None). 폴더 주소는 그 안의 index.html 로 본다."""
    u = url.strip()
    if not u or u.startswith(("#", "mailto:", "tel:", "javascript:", "data:")) or is_external(u) or u.startswith("/") or "\\" in u:
        return None
    t = resolve_local(site_dir, from_rel, u)
    if t is None:
        return None
    rel = Path(t).relative_to(site_dir).as_posix() if Path(t) != site_dir else ""
    if rel in files:
        return rel
    idx = (rel + "/index.html") if rel else "index.html"
    return idx if idx in files else None


def referenced_files(site_dir, texts, files):
    """index.html 에서 출발해 페이지, CSS, JS 가 쓰는 파일의 상대 경로 집합(정확한 경로 대조).
    texts: {상대 경로: 텍스트}(UTF-8 로 읽힌 html, css, js). 읽히지 않는 파일은 따라가지 않는다."""
    seen, queue = set(), ["index.html"] if "index.html" in files else []
    page_dirs = set()
    while True:
        if not queue:   # 더 갈 곳이 없으면 JS 의 파일 이름만 적힌 문자열(예: 같은 폴더의 다른 아이콘으로 바꾸기)을 본다
            queue.extend(bare_name_siblings(texts, files, seen))
            if not queue:
                break
        rel = queue.pop()
        if rel in seen:
            continue
        seen.add(rel)
        suffix = Path(rel).suffix.lower()
        text = texts.get(rel)
        if text is None:
            continue
        found = []
        if suffix in (".html", ".htm"):
            page_dirs.add(posixpath.dirname(rel))
            scan = PageScan()
            scan.feed(text)
            urls = [v for _, _, v in scan.loads] + list(scan.links)
            urls += [scan.meta[k] for k in META_IMAGE_KEYS if scan.meta.get(k)]
            for css in scan.styles:
                urls += [m.group(2) for m in CSS_URL_RE.finditer(css)] + [m.group(2) for m in CSS_IMPORT_RE.finditer(css)]
            found = [local_target(site_dir, rel, u, files) for u in urls]
        elif suffix == ".css":
            urls = [m.group(2) for m in CSS_URL_RE.finditer(text)] + [m.group(2) for m in CSS_IMPORT_RE.finditer(text)]
            found = [local_target(site_dir, rel, u, files) for u in urls]
        elif suffix == ".js":
            # 문자열로 적힌 경로: 문서(페이지 폴더) 기준과 스크립트 폴더 기준 둘 다 본다
            bases = {posixpath.join(d, "x") for d in page_dirs} | {posixpath.join(posixpath.dirname(rel), "x")}
            for m in JS_PATH_RE.finditer(strip_js_comments(text)):
                found += [local_target(site_dir, b, m.group(2), files) for b in bases]
        queue.extend(f for f in found if f and f not in seen)

        # 페이지가 나중에 발견되면 JS 해석 기준이 늘어나므로, JS 는 모든 페이지를 본 뒤 다시 본다
        if suffix in (".html", ".htm"):
            for j in [f for f in seen if f.endswith(".js")]:
                seen.discard(j)
                queue.append(j)
    return seen


def bare_name_siblings(texts, files, seen):
    """이미 쓰이는 파일과 같은 폴더에 있고, 쓰이는 JS 안에 이름이 문자열로 적힌 파일(아직 안 본 것).
    한계: JS 가 그 이름을 실제로 그 폴더에서 여는지는 모른다(예: 아이콘을 다른 아이콘으로 바꾸는 코드). 같은 폴더 안 정확한 이름만 인정해 범위를 좁혔다."""
    dirs = {posixpath.dirname(r) for r in seen if not r.endswith((".js", ".html", ".htm"))}
    names = set()
    for r in seen:
        if r.endswith(".js") and texts.get(r):
            names |= {m.group(2) for m in JS_PATH_RE.finditer(strip_js_comments(texts[r])) if "/" not in m.group(2)}
    return [f for f in files if f not in seen and posixpath.basename(f) in names and posixpath.dirname(f) in dirs]


def check_page(site_dir, rel, errors, text=None):
    text = (site_dir / rel).read_text(encoding="utf-8") if text is None else text
    scan = PageScan()
    scan.feed(text)
    if scan.has_base:
        errors.append(f"{rel}: <base> 는 쓰지 않는다")
    for tag, attr, val in scan.loads:
        check_url(site_dir, rel, f"<{tag} {attr}>", val, errors)
    for href in scan.links:
        h = href.strip()
        if "\\" in h:
            errors.append(f"{rel}: 링크 경로에 역슬래시(\\)가 있다. 슬래시(/)만 쓴다: {h}")
        elif h.startswith("/") and not h.startswith("//"):
            errors.append(f"{rel}: 루트 절대 경로 링크는 하위 경로 배포에서 깨진다: {h}")
        elif not is_external(h) and not h.startswith(("#", "mailto:", "tel:")):
            tgt = resolve_local(site_dir, rel, h)
            if tgt is None or not tgt.exists():
                errors.append(f"{rel}: 링크 대상 파일이 없다: {h}")
    for css in scan.styles:
        check_css_text(site_dir, rel, css, errors)
    for js in scan.scripts:
        m = NETWORK_RE.search(js) or NETWORK_RE.search(strip_js_comments(js))
        if m:
            errors.append(f"{rel}: 스크립트에 네트워크 호출이 있다(추적·분석 금지): {m.group(1)}")
    if not scan.lang:
        errors.append(f"{rel}: <html lang> 가 없다")
    if not scan.title:
        errors.append(f"{rel}: <title> 이 없다")
    if not scan.meta.get("description"):
        errors.append(f"{rel}: meta description 이 없다")
    if rel == "index.html":
        if not scan.meta.get("og:title"):
            errors.append(f"{rel}: og:title 이 없다")
        if not any("icon" in r and h for r, h in scan.rels):
            errors.append(f"{rel}: 파비콘 <link rel=icon> 이 없다")
    return text


def check_site(site_dir, steps_path=None):
    """(errors, warnings, files, total_bytes). site_dir 아래 모든 파일을 검사한다."""
    site_dir = Path(site_dir)
    errors, warnings = [], []
    if not site_dir.is_dir():
        return [f"사이트 폴더가 없다: {site_dir}"], warnings, [], 0
    if not (site_dir / "index.html").is_file():
        errors.append("index.html 이 없다")
    if not (site_dir / ".nojekyll").is_file():
        errors.append(".nojekyll 이 없다(Jekyll 처리를 끈다)")
    files, links = scan_tree(site_dir)
    for rel in links:
        errors.append(f"{rel}: 심볼릭 링크(또는 junction)는 공개하지 않는다(폴더 밖 파일이 딸려 나갈 수 있다)")
    total = 0
    page_texts = {}
    texts = {}
    for p in files:
        rel = p.relative_to(site_dir).as_posix()
        size = p.stat().st_size
        total += size
        if size > MAX_FILE_BYTES:
            errors.append(f"{rel}: 파일이 너무 크다({size} 바이트)")
        suffix = p.suffix.lower()
        if rel not in ALLOWED_NAMES and suffix not in ALLOWED_SUFFIXES:
            errors.append(f"{rel}: 공개 허용 목록에 없는 파일이다(허용: {', '.join(sorted(ALLOWED_SUFFIXES))}, {', '.join(sorted(ALLOWED_NAMES))})")
            continue
        if suffix in (".png", ".webp"):
            check_binary(rel, p.read_bytes(), errors)
            continue
        if suffix not in TEXT_SUFFIXES and p.name != ".nojekyll":
            continue
        if size > MAX_TEXT_BYTES:
            errors.append(f"{rel}: 텍스트 파일이 너무 크다({size} 바이트, 상한 {MAX_TEXT_BYTES})")
            continue
        body = read_text_file(p)
        if body is None:
            errors.append(f"{rel}: UTF-8 이 아니다(텍스트 파일은 UTF-8 만 허용한다)")
            continue
        if chr(0) in body:
            errors.append(f"{rel}: 텍스트 파일에 NUL 바이트가 들어 있다(바이너리를 위장한 파일일 수 있다)")
            continue
        if suffix == ".svg":
            check_svg(rel, body, errors)
        texts[rel] = body
        if suffix in (".html", ".htm"):
            page_texts[rel] = check_page(site_dir, rel, errors, body)
        elif suffix == ".css":
            check_css_text(site_dir, rel, body, errors)
        elif suffix == ".js":
            if NETWORK_RE.search(body) or NETWORK_RE.search(strip_js_comments(body)):
                errors.append(f"{rel}: 스크립트에 네트워크 호출이 있다(추적·분석 금지)")
        if EMAIL_RE.search(body):
            errors.append(f"{rel}: 이메일 평문이 들어 있다(스팸 수집 방지: 스크립트로 조립한다)")
        if HOME_PATH_RE.search(body):
            errors.append(f"{rel}: 사용자 홈 경로가 들어 있다")
    # index.html 에서 출발해 정확한 경로로 이어지지 않는 파일(고아)은 공개하지 않는다.
    relset = {p.relative_to(site_dir).as_posix() for p in files}
    reached = referenced_files(site_dir, texts, relset)
    for rel in sorted(relset):
        if rel != ".nojekyll" and rel not in reached:
            errors.append(f"{rel}: index.html 에서 이어지는 페이지, 스타일, 스크립트 어디에서도 이 경로로 쓰이지 않는 파일이다(고아 파일)")
    if total > WARN_TOTAL_BYTES:
        warnings.append(f"합계 크기가 크다: {total} 바이트")
    if steps_path is not None and Path(steps_path).is_file() and "index.html" in page_texts:
        steps, step_errors = read_install_steps(steps_path)
        errors.extend(step_errors)
        if not steps and not step_errors:
            errors.append("install_steps.json 에서 설치 단계를 읽지 못했다")
        for rel, raw in sorted(page_texts.items()):
            page = html.unescape(raw)
            lang = "ko" if rel == "index.html" else "en"
            for s in steps:
                if s.get("cmd") and s["cmd"] not in page:
                    errors.append(f"{rel}: 설치 단계의 명령이 페이지에 없거나 다르다 [{s['id']}]: {s['cmd']}")
                title = (s.get(lang) or {}).get("title")
                if title and title not in page:
                    errors.append(f"{rel}: 설치 단계의 제목이 페이지에 없거나 다르다 [{s['id']}]: {title}")
                if f'id="step-{s["id"]}"' not in page:
                    errors.append(f"{rel}: 설치 단계 칸이 없다 [{s['id']}]")
    return errors, warnings, files, total


WORKFLOW = ".github/workflows/pages.yml"


def main(argv=None):
    ap = argparse.ArgumentParser(description="랜딩 페이지(site/) 배포 전 검사(읽기 전용)")
    ap.add_argument("--site", default=str(SITE_DIR), help="검사할 폴더(기본 site/)")
    ap.add_argument("--steps", default=str(STEPS_JSON), help="설치 명령 기준(기본 tools/site/install_steps.json)")
    args = ap.parse_args(argv)
    errors, warnings, files, total = check_site(args.site, args.steps)
    print(f"사이트: {args.site}")
    print(f"파일 {len(files)}개, 합계 {total:,} 바이트 ({total / 1024:.1f} KiB)")
    for p in files:
        print(f"  {p.relative_to(args.site).as_posix():45s} {p.stat().st_size:>10,}")
    for w in warnings:
        print(f"경고: {w}")
    for e in errors:
        print(f"오류: {e}")
    if errors:
        print(f"\n검사 실패: 오류 {len(errors)}건. 고친 뒤 다시 실행한다.")
        return 1
    print("\n검사 통과.")
    print(f"\n배포는 main 에 합쳐질 때 {WORKFLOW} 가 한다(같은 검사를 다시 돌린 뒤 site/ 를 올린다).")
    print("저장소 Settings > Pages > Source 가 'GitHub Actions' 인지 확인한다(소유자가 한 번 정한다).")
    print("주소: https://whyjp.github.io/wow-ask/ (저장소는 공개 상태다. 실제 배포는 Settings > Pages 의 Source 를 GitHub Actions 로 정한 뒤에 동작한다)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
