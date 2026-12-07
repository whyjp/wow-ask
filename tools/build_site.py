"""랜딩 페이지(한국어 site/index.html, English site/en/index.html)를 한 원천에서 만든다.

원천(손으로 고치는 곳):
  tools/site/template.html   구조 하나(섹션 id, 순서, 이미지 경로, 링크, 표 구조, 배지 종류). 문장 자리는 {{키}} 로 둔다.
  tools/site/i18n/ko.json    한국어 문장(키 -> 문자열). 문장 안의 인라인 태그(<b>, <code>, <a href>)는 문자열에 그대로 둔다.
  tools/site/i18n/en.json    영어 문장. ko.json 과 키 집합이 같아야 하고, 문장 안의 인라인 태그(속성 포함)도 같아야 한다.
  tools/site/install_steps.json  설치 절의 단계(id, 묶음, 상태, 명령, 언어별 제목과 설명). 평문이며 빌더가 HTML 이스케이프한다.
  dev/WowAsk/WowAsk.toc    버전(## Version).
  css/                       와스크 CSS 원천(대시보드와 함께 쓴다, docs/35). 랜딩이 읽는 파일만 site/css/ 로 옮긴다.
산출물 site/index.html, site/en/index.html, site/css/**, site/OFL.txt 는 생성물이므로 직접 고치지 않는다. 고친 뒤에는 이 스크립트를 다시 돌린다.
site/css/ 의 CSS 와 SVG 는 원천과 바이트가 같은 사본이다. site/css/fonts.css 만 글꼴(woff2)을 data URI 로 넣어 만든다
(Pages 공개 허용 목록에 woff2 가 없다, publish_pages.ALLOWED_SUFFIXES).

    python -X utf8 tools/build_site.py           # 생성
    python -X utf8 tools/build_site.py --check   # 생성물이 원천과 같은지만 확인(다르면 종료 코드 1)
"""
import argparse
import base64
import html
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SRC = REPO / "tools" / "site"
SITE = REPO / "site"
STEPS_JSON = SRC / "install_steps.json"   # publish_pages.STEPS_JSON 과 같은 파일
TOC = REPO / "dev" / "WowAsk" / "WowAsk.toc"
CSS_SRC = REPO / "css"            # 와스크 CSS 원천(docs/35)
SITE_CSS = "css"                 # 사이트 안의 사본 폴더(site/css/)
# 랜딩이 읽는 순서. 초기화 -> 글꼴 -> 공용 토큰과 틀 -> 랜딩 전용 -> 호드 진영 색(마지막)
LANDING_CSS = ("landing-reset.css", "fonts.css", "wow.css", "landing.css", "faction-horde.css")
FONT_URL_RE = re.compile(r'url\("(assets/fonts/[A-Za-z0-9_.-]+\.woff2)"\)')
OFL_SRC = CSS_SRC / "assets" / "fonts" / "OFL.txt"

sys.path.insert(0, str(REPO / "tools"))
import publish_pages as pp  # noqa: E402

BASE = "https://whyjp.github.io/wow-ask/"
GUIDE_DATE = "2026-12-04"        # 가이드의 기능 기준일
INSTALL_DATE = "2026-12-07"      # 설치 단계(install_steps.json)를 마지막으로 확인한 날
LANGS = ("ko", "en")
# 한 줄에 문장 하나: 문장 끝 마침표 뒤에 <br> 를 넣는다(코드, 제목, 버튼, 스크립트 안과 태그 속성은 건드리지 않는다).
SKIP = {"code", "pre", "script", "style", "h1", "h2", "h3", "button", "title", "desc", "text", "noscript"}
KO_END = re.compile(r"(?<=[가-힣\)\]”\"A-Za-z0-9])\.(\s+)(?=[가-힣A-Z“\"(\[])")
EN_END = re.compile(r"(?<=[A-Za-z0-9\)”\"])\.(\s+)(?=[A-Z]|$)")


INLINE_CLOSE = re.compile(r"</(?:code|span|b|a|em|i|strong|small)\s*>", re.I)
EN_VERB = re.compile(r"\b(?:is|are|was|were|not|cannot|can|has|have|does|do|will|may|stored|needs?)\b", re.I)


def is_bold_sentence(text, ko):
    """굵은 글씨가 마침표로 끝날 때, 문장이면 True(뒤에서 줄을 바꾼다), 짧은 라벨이면 False(같은 줄에 둔다)."""
    t = text.strip()
    if not t.endswith("."):
        return False
    if ko:
        return bool(re.search(r"[다요]\.$", t))
    return len(t.split()) >= 4 and bool(EN_VERB.search(t))


def sentence_breaks(text, ko):
    toks = re.split(r"(<[^>]*>)", text)
    depth, out = {}, []
    pat = KO_END if ko else EN_END
    after_bold_sentence = False
    for i, t in enumerate(toks):
        if t.startswith("<"):
            m = re.match(r"<(/?)([a-zA-Z0-9]+)", t)
            if m and m.group(2).lower() in SKIP and not t.endswith("/>"):
                k = m.group(2).lower()
                depth[k] = depth.get(k, 0) + (-1 if m.group(1) else 1)
            after_bold_sentence = bool(re.match(r"</b\s*>", t, re.I)) and i >= 1 and not t.startswith("<b ")                 and is_bold_sentence(toks[i - 1], ko) and not toks[i - 1].startswith("<")
            out.append(t)
            continue
        if any(v > 0 for v in depth.values()) or not t.strip():
            out.append(t)
            after_bold_sentence = False
            continue
        nxt = toks[i + 1] if i + 1 < len(toks) else "</x>"
        prev = toks[i - 1] if i > 0 else ""
        if after_bold_sentence and t[:1].isspace():
            t = "<br>" + chr(10) + t.lstrip()
        elif INLINE_CLOSE.match(prev):
            lead = re.match(r"\.(\s+)(?=[A-Z가-힣“\"(\[])", t)
            if lead:
                t = ".<br>" + chr(10) + t[lead.end():]
        after_bold_sentence = False

        def rp(m, t=t, nxt=nxt):
            pre = t[:m.start()]
            if not ko and re.search(r"(?:\b[eE]\.g|\bi\.e|\bvs|\bNo|\bFig)$", pre):
                return m.group(0)
            if m.end() == len(t) and (nxt.startswith("</") or nxt.lower().startswith("<br")):
                return m.group(0)
            return ".<br>" + chr(10)
        t = pat.sub(rp, t)
        # 글자 덩어리가 문장 끝(다, 요 + 마침표)과 공백으로 끝나고 바로 다음이 코드(<code>)로 시작하는 새 문장이면 거기서도 줄을 바꾼다
        # (정규식은 뒤따르는 글자를 보므로 태그가 오면 문장 끝을 못 찾는다. 라벨 끝 마침표("끄기.")는 문장으로 보지 않는다)
        if ko and re.search(r"[다요]\.\s+$", t) and re.match(r"<code[\s>]", nxt, re.I):
            t = re.sub(r"\s+$", "", t) + "<br>" + chr(10)
        out.append(t)
    return "".join(out)


def load_i18n():
    return {lg: json.loads((SRC / "i18n" / f"{lg}.json").read_text(encoding="utf-8")) for lg in LANGS}


def load_pending():
    """아직 사이트에 파일이 없는 그림 목록(tools/site/pending_images.json). {사이트 상대 경로: 설명}"""
    raw = json.loads((SRC / "pending_images.json").read_text(encoding="utf-8"))
    return {k: v for k, v in raw.items() if not k.startswith("_")}


FIGURE_RE = re.compile(r"[ \t]*<figure\b[^>]*>.*?</figure>[ \t]*" + chr(10) + "?", re.S)
IMG_SRC_RE = re.compile(r'<img\b[^>]*?\bsrc="([^"]+)"')


def drop_pending_figures(text, pending=None, site=None):
    """대기 목록에 있고 파일이 없는 그림만 든 <figure> 를 통째로 뺀다. (새 텍스트, 뺀 그림 목록)을 돌려준다.
    figure 안 그림이 일부만 없으면 오류다. 대기 목록에 없는 누락은 건드리지 않는다(publish_pages 가 막는다)."""
    pending = load_pending() if pending is None else pending
    site = SITE if site is None else Path(site)
    dropped = []

    def rp(m):
        srcs = IMG_SRC_RE.findall(m.group(0))
        missing = [x for x in srcs if x in pending and not (site / x).is_file()]
        if not missing:
            return m.group(0)
        if len(missing) != len(srcs):
            raise ValueError(f"한 figure 안에서 그림이 일부만 대기 중이다: {srcs}")
        dropped.extend(missing)
        return ""
    return FIGURE_RE.sub(rp, text), dropped


def inline_fonts(css, src=None):
    """fonts.css 의 woff2 url() 을 data URI 로 바꾼다(사이트용). 라이선스 안내 경로도 사이트 기준으로 고친다."""
    src = CSS_SRC if src is None else Path(src)

    def rp(m):
        data = base64.b64encode((src / m.group(1)).read_bytes()).decode("ascii")
        return f"url(data:font/woff2;base64,{data})"
    out, n = FONT_URL_RE.subn(rp, css)
    if not n:
        raise ValueError("css/fonts.css 에 woff2 url() 이 없다")
    return out.replace("css/assets/fonts/OFL.txt", "OFL.txt at the site root").replace("assets/fonts/OFL.txt", "사이트 루트의 OFL.txt")


def css_outputs(src=None):
    """랜딩용 와스크 CSS 사본 {사이트 상대 경로: 바이트}. CSS 와 그것이 가리키는 SVG 는 원천 그대로, fonts.css 만 글꼴을 넣는다."""
    src = CSS_SRC if src is None else Path(src)
    out = {}
    for name in LANDING_CSS:
        text = (src / name).read_text(encoding="utf-8")
        for m in pp.CSS_URL_RE.finditer(text):
            url = m.group(2)
            if url.startswith("data:") or FONT_URL_RE.fullmatch(f'url("{url}")'):
                continue
            if not re.fullmatch(r"assets/[a-z0-9-]+\.svg", url) or not (src / url).is_file():
                raise ValueError(f"css/{name}: 원천 폴더의 assets/*.svg 가 아닌 url(): {url}")
            out[f"{SITE_CSS}/{url}"] = (src / url).read_bytes()
        if name == "fonts.css":
            text = inline_fonts(text, src)
            out[f"{SITE_CSS}/{name}"] = text.encode("utf-8")
        else:
            out[f"{SITE_CSS}/{name}"] = (src / name).read_bytes()
    out["OFL.txt"] = (src / "assets" / "fonts" / "OFL.txt").read_bytes()
    return out


def css_links():
    return chr(10).join(f'<link rel="stylesheet" href="{SITE_CSS}/{n}">' for n in LANDING_CSS)


def tr(table, key):
    if key not in table:
        raise KeyError(key)
    return table[key]


def load_steps(path=None):
    """install_steps.json 의 단계 목록(화면 순서). 단계 = {id, group, state, cmd?, ko: {title, desc}, en: {title, desc}}"""
    return pp.load_install_steps(path or STEPS_JSON)


def step_groups(steps):
    """[(묶음 번호, [단계, ...]), ...]. 같은 묶음은 이어져 있어야 한다(순서 = 화면 순서)."""
    out = []
    for s in steps:
        if out and out[-1][0] == s["group"]:
            out[-1][1].append(s)
        else:
            assert all(g != s["group"] for g, _ in out), f"묶음 {s['group']} 의 단계가 떨어져 있다: {s['id']}"
            out.append((s["group"], [s]))
    return out


def install_html(lang, tab, steps):
    ko = lang == "ko"
    groups_out = []
    for gn, group in step_groups(steps):
        who = tr(tab, f"inst.g{gn}.t")
        items = []
        for s in group:
            i = html.escape(s["id"])   # id 는 형식 검사를 거치지만 속성에 들어가므로 한 번 더 이스케이프한다
            title, desc = s[lang]["title"], s[lang]["desc"]
            soon = s["state"] == "soon"
            badge = f'<span class="badge b-wip">{tr(tab, "inst.soon")}</span>' if soon else ""   # 지금 가능한 단계에는 표지를 달지 않는다(준비 중인 단계만)
            sep = "" if ko or not badge else " "
            block = f'<div class="step" id="step-{i}"><div class="who">{html.escape(who, quote=False)}</div><h3>{html.escape(title, quote=False)}</h3><p>{badge}{sep}{html.escape(desc, quote=False)}</p>'
            if s.get("cmd"):
                block += (f'<div class="cmd"><pre tabindex="0"><code id="cmd-{i}">{html.escape(s["cmd"], quote=False)}</code></pre>'
                          f'<button type="button" class="cmd-copy" data-for="cmd-{i}" aria-label="{tr(tab, "inst.copy")}: {html.escape(title)}"></button></div>')
            if s.get("link"):   # 단계 아래 새 탭 버튼(주소 형식은 publish_pages 가 검증하고 여기서도 https 가 아니면 만들지 않는다. 속성에 들어가므로 이스케이프한다)
                lk = s["link"]
                if not str(lk.get("url", "")).startswith("https://"):
                    raise ValueError(f"install_steps.json: [{s['id']}] link.url 은 https:// 로 시작해야 한다: {lk.get('url')!r}")
                block += f'<p class="btnrow"><a class="btn" href="{html.escape(lk["url"])}" target="_blank" rel="noopener noreferrer">{html.escape(lk[lang], quote=False)}</a></p>'
            if s.get("cfPending"):   # CurseForge 승인 심사 안내(승인되면 install_steps.json 에서 cfPending 만 지운다)
                block += f'<p class="note" id="cf-pending">{html.escape(s["cfPending"][lang], quote=False)}</p>'
            items.append("    " + block + "</div>")
        groups_out.append(f'<h3 class="h">{html.escape(who, quote=False)}</h3>\n  <p class="sub" style="margin-top:0">{html.escape(tr(tab, f"inst.g{gn}.d"), quote=False)}</p>\n  <div class="flow flow-cmd">\n' + "\n".join(items) + "\n  </div>")
    return "\n  ".join(groups_out)


def render(lang, i18n=None):
    i18n = i18n or load_i18n()
    tab = i18n[lang]
    ko = lang == "ko"
    steps = load_steps()
    ver = re.search(r"## Version:\s*(\S+)", TOC.read_text(encoding="utf-8")).group(1)
    text = (SRC / "template.html").read_text(encoding="utf-8")
    text, _ = drop_pending_figures(text)
    text = text.replace("{{INSTALL}}", install_html(lang, tab, steps))
    text = re.sub(r"\{\{DIAGRAM:([a-z-]+)\}\}", lambda m: (SRC / "diagrams" / (m.group(1) + ".svg")).read_text(encoding="utf-8").rstrip(chr(10)), text)
    text = text.replace("{{LANGSEL_JS}}", (SRC / "langsel.js").read_text(encoding="utf-8"))
    text = text.replace("{{CSS_LINKS}}", css_links())
    # 문장 키 {{a.01}}, 속성 키 {{@a.01}}
    used = set()

    def key_rp(m):
        key = m.group(1)
        used.add(key)
        return tr(tab, key)
    text = re.sub(r"\{\{@?([a-z]+\.[0-9a-z_]+)\}\}", key_rp, text)
    left = re.findall(r"\{\{[^}]*\}\}", text)
    left = [x for x in left if x not in ("{{LANG}}",) and not re.match(r"\{\{(HREF_|CUR_|URL_|OG_|LANG)", x)]
    assert not left, left
    # 줄바꿈은 문장 단위로(자리표시자 치환 뒤 전체에 적용)
    head, body = text.split("<body>\n", 1)
    body = sentence_breaks(body, ko)
    text = head + "<body>\n" + body
    # 영문판은 한 단계 아래라 상대 경로에 ../ 를 붙인다(외부 주소, #앵커, mailto 는 그대로)
    if not ko:
        text = re.sub(r'\b(src|href)="(?!https?:|#|mailto:|\.\./|\{\{|@@|data:)([^"]+)"', lambda m: f'{m.group(1)}="../{m.group(2)}"', text)
    self_url = BASE if ko else BASE + "en/"
    rep = {
        "{{LANG}}": lang,
        "{{URL_SELF}}": self_url, "{{URL_KO}}": BASE, "{{URL_EN}}": BASE + "en/",
        "{{OG_LOCALE}}": "ko_KR" if ko else "en_US", "{{OG_LOCALE_ALT}}": "en_US" if ko else "ko_KR",
        "{{HREF_KO}}": "./" if ko else "../", "{{HREF_EN}}": "en/" if ko else "./",
        "{{CUR_KO}}": "true" if ko else "false", "{{CUR_EN}}": "false" if ko else "true",
        "@@OTHER_HREF@@": "en/" if ko else "../", "@@OTHER_LANG@@": "en" if ko else "ko",
        "@@DATE@@": GUIDE_DATE, "@@DATE_INSTALL@@": INSTALL_DATE, "@@VER@@": ver,
    }
    for a, b in rep.items():
        text = text.replace(a, b)
    return text, used


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="생성물이 원천과 같은지만 확인한다")
    args = ap.parse_args(argv)
    i18n = load_i18n()
    bad = 0
    waiting = [k for k in load_pending() if not (SITE / k).is_file()]
    if waiting and not args.check:
        print(f"이미지 대기 {len(waiting)}개(파일이 생기면 다시 만들 때 나타난다): " + ", ".join(waiting))
    try:
        css = css_outputs()
    except (ValueError, OSError) as e:
        print(f"오류: {e}")
        return 1
    stale = sorted(p.relative_to(SITE).as_posix() for p in (SITE / SITE_CSS).rglob("*")
                   if p.is_file() and p.relative_to(SITE).as_posix() not in css)
    for rel in sorted(css):
        path = SITE / rel
        if args.check:
            if not path.is_file() or path.read_bytes() != css[rel]:
                print(f"생성물이 원천과 다르다: site/{rel} (원천 css/, python -X utf8 tools/build_site.py 로 다시 만든다)")
                bad = 1
        elif not path.is_file() or path.read_bytes() != css[rel]:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(css[rel])
    for rel in stale:
        if args.check:
            print(f"원천에 없는 생성물이 남아 있다: site/{rel}")
            bad = 1
        else:
            (SITE / rel).unlink()
            print(f"site/{rel}: 원천에 없어 지웠다")
    if not args.check:
        print(f"site/{SITE_CSS}/ 와 site/OFL.txt: 와스크 CSS 사본 {len(css)}개")
    for lang, rel in (("ko", "index.html"), ("en", "en/index.html")):
        try:
            text, _ = render(lang, i18n)
        except ValueError as e:   # 설치 단계 원천(install_steps.json)이 잘못된 경우: traceback 대신 오류 목록
            print(f"오류: {e}")
            return 1
        path = SITE / rel
        if args.check:
            now = path.read_text(encoding="utf-8") if path.is_file() else ""
            if now != text:
                print(f"생성물이 원천과 다르다: site/{rel} (python -X utf8 tools/build_site.py 로 다시 만든다)")
                bad = 1
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="\n")
            print(f"site/{rel}: {len(text):,} 글자")
    return bad


if __name__ == "__main__":
    sys.exit(main())
