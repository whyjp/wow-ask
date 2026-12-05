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
  7. (애드온 소스가 있으면) 모든 페이지의 설치 안내 명령이 `dev/WowfAsk/Core/Info.lua` 의 GUIDE_STEPS 와 글자 하나까지 같다
     (한국어 index.html 은 단계 제목도, 그 밖의 페이지는 단계 칸 `id="step-<id>"` 도 확인).

배포(사용자가 직접 실행): `git subtree split` 로 site/ 만의 커밋 이력을 gh-pages 브랜치로 만들어 푸시한다.
"""
import argparse
import html
import posixpath
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SITE_DIR = REPO_ROOT / "site"
INFO_LUA = REPO_ROOT / "dev" / "WowfAsk" / "Core" / "Info.lua"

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
        elif tag == "link":
            rel = set(a.get("rel", "").lower().split())
            href = a.get("href", "")
            self.rels.append((rel, href))
            if href and not (rel & NON_LOADING_RELS):
                self.loads.append(("link", "href", href))
        elif tag == "a":
            if a.get("href"):
                self.links.append(a["href"])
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
    clean = re.split(r"[?#]", url, maxsplit=1)[0]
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


def parse_lua_string(raw):
    q, body = raw[0], raw[1:-1]
    out, i = [], 0
    while i < len(body):
        c = body[i]
        if c == "\\" and i + 1 < len(body):
            n = body[i + 1]
            out.append({"n": "\n", "t": "\t"}.get(n, n))
            i += 2
        else:
            out.append(c)
            i += 1
    return "".join(out)


LUA_FIELD_RE = re.compile(r"(\w+)\s*=\s*(\"(?:[^\"\\]|\\.)*\"|'(?:[^'\\]|\\.)*')")


def parse_guide_steps(lua_text):
    """Core/Info.lua 의 A.GUIDE_STEPS 를 [{id, state, title, desc, cmd?}, ...] 로 읽는다(Lua 를 실행하지 않는다)."""
    start = lua_text.find("A.GUIDE_STEPS")
    if start < 0:
        return []
    block = lua_text[start:]
    steps = []
    for m in re.finditer(r"\{\s*id\s*=.*?\},?\s*(?:\n|$)", block, re.S):
        fields = {k: parse_lua_string(v) for k, v in LUA_FIELD_RE.findall(m.group(0))}
        if "id" in fields:
            steps.append(fields)
    return steps


def check_page(site_dir, rel, errors, warnings):
    text = (site_dir / rel).read_text(encoding="utf-8")
    scan = PageScan()
    scan.feed(text)
    if scan.has_base:
        errors.append(f"{rel}: <base> 는 쓰지 않는다")
    for tag, attr, val in scan.loads:
        check_url(site_dir, rel, f"<{tag} {attr}>", val, errors)
    for href in scan.links:
        h = href.strip()
        if h.startswith("/") and not h.startswith("//"):
            errors.append(f"{rel}: 루트 절대 경로 링크는 하위 경로 배포에서 깨진다: {h}")
        elif not is_external(h) and not h.startswith(("#", "mailto:", "tel:")):
            tgt = resolve_local(site_dir, rel, h)
            if tgt is None or not tgt.exists():
                errors.append(f"{rel}: 링크 대상 파일이 없다: {h}")
    for css in scan.styles:
        check_css_text(site_dir, rel, css, errors)
    for js in scan.scripts:
        m = NETWORK_RE.search(js)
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


def check_site(site_dir, lua_path=None):
    """(errors, warnings, files, total_bytes). site_dir 아래 모든 파일을 검사한다."""
    site_dir = Path(site_dir)
    errors, warnings = [], []
    if not site_dir.is_dir():
        return [f"사이트 폴더가 없다: {site_dir}"], warnings, [], 0
    if not (site_dir / "index.html").is_file():
        errors.append("index.html 이 없다")
    if not (site_dir / ".nojekyll").is_file():
        errors.append(".nojekyll 이 없다(Jekyll 처리를 끈다)")
    files = sorted(p for p in site_dir.rglob("*") if p.is_file())
    total = 0
    page_texts = {}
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
        if suffix in (".html", ".htm"):
            page_texts[rel] = check_page(site_dir, rel, errors, warnings)
        elif suffix == ".css":
            check_css_text(site_dir, rel, p.read_text(encoding="utf-8"), errors)
        elif suffix == ".js":
            if NETWORK_RE.search(p.read_text(encoding="utf-8")):
                errors.append(f"{rel}: 스크립트에 네트워크 호출이 있다(추적·분석 금지)")
        if suffix in TEXT_SUFFIXES or p.name == ".nojekyll":
            try:
                body = p.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                warnings.append(f"{rel}: UTF-8 이 아니라 평문 검사를 건너뜀")
                continue
            if EMAIL_RE.search(body):
                errors.append(f"{rel}: 이메일 평문이 들어 있다(스팸 수집 방지: 스크립트로 조립한다)")
            if HOME_PATH_RE.search(body):
                errors.append(f"{rel}: 사용자 홈 경로가 들어 있다")
    # 어떤 페이지, 스타일, 스크립트에서도 쓰이지 않는 파일(고아)은 공개하지 않는다.
    corpus = ""
    for p in files:
        if p.suffix.lower() in (".html", ".css", ".js"):
            try:
                corpus += p.read_text(encoding="utf-8") + chr(10)
            except UnicodeDecodeError:
                pass
    for p in files:
        rel = p.relative_to(site_dir).as_posix()
        if rel in (".nojekyll", "index.html") or p.suffix.lower() in (".html", ".htm"):
            continue
        if p.name not in corpus:
            errors.append(f"{rel}: 어떤 페이지, 스타일, 스크립트에서도 쓰이지 않는 파일이다(고아 파일)")
    if total > WARN_TOTAL_BYTES:
        warnings.append(f"합계 크기가 크다: {total} 바이트")
    if lua_path is not None and Path(lua_path).is_file() and "index.html" in page_texts:
        steps = parse_guide_steps(Path(lua_path).read_text(encoding="utf-8"))
        if not steps:
            errors.append("Info.lua 에서 설치 단계(GUIDE_STEPS)를 읽지 못했다")
        for rel, raw in sorted(page_texts.items()):
            page = html.unescape(raw)
            for s in steps:
                if s.get("cmd") and s["cmd"] not in page:
                    errors.append(f"{rel}: 애드온 설치 탭의 명령이 페이지에 없거나 다르다 [{s['id']}]: {s['cmd']}")
                # 한국어 페이지(루트 index.html)는 제목도 애드온과 같아야 한다. 영문 페이지는 단계 id 가 있어야 한다.
                if rel == "index.html" and s.get("title") and s["title"] not in page:
                    errors.append(f"{rel}: 애드온 설치 탭의 제목이 페이지에 없거나 다르다 [{s['id']}]: {s['title']}")
                if rel != "index.html" and f'id="step-{s["id"]}"' not in page:
                    errors.append(f"{rel}: 설치 단계 칸이 없다 [{s['id']}]")
    return errors, warnings, files, total


def deploy_commands():
    return [
        "git subtree split --prefix=site --branch=gh-pages",
        "git push origin gh-pages:gh-pages",
    ]


def main(argv=None):
    ap = argparse.ArgumentParser(description="랜딩 페이지(site/) 검사와 gh-pages 배포 명령 출력(읽기 전용)")
    ap.add_argument("--site", default=str(SITE_DIR), help="검사할 폴더(기본 site/)")
    ap.add_argument("--lua", default=str(INFO_LUA), help="설치 명령 기준(기본 dev/WowfAsk/Core/Info.lua)")
    args = ap.parse_args(argv)
    errors, warnings, files, total = check_site(args.site, args.lua)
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
    print("\n배포(병합한 main 의 저장소 루트에서, 직접 실행). 처음이면 gh-pages 브랜치가 만들어지고, 이후에는 같은 두 줄로 갱신한다:")
    for c in deploy_commands():
        print("  " + c)
    print("\n그다음 GitHub 저장소 Settings > Pages 에서 Source 를 'Deploy from a branch', 브랜치 gh-pages, 폴더 / (root) 로 정한다.")
    print("주소: https://whyjp.github.io/wow-ask/ (저장소가 비공개이면 Pages 는 플랜에 따라 막힐 수 있다 [미검증])")
    return 0


if __name__ == "__main__":
    sys.exit(main())
