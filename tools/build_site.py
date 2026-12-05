"""랜딩 페이지(한국어 site/index.html, English site/en/index.html)를 한 원천에서 만든다.

원천(손으로 고치는 곳):
  tools/site/template.html   구조 하나(섹션 id, 순서, 이미지 경로, 링크, 표 구조, 배지 종류). 문장 자리는 {{키}} 로 둔다.
  tools/site/i18n/ko.json    한국어 문장(키 -> 문자열). 문장 안의 인라인 태그(<b>, <code>, <a href>)는 문자열에 그대로 둔다.
  tools/site/i18n/en.json    영어 문장. ko.json 과 키 집합이 같아야 하고, 문장 안의 인라인 태그(속성 포함)도 같아야 한다.
  dev/WowfAsk/Core/Info.lua  설치 단계(id, 제목, 명령). 한국어 제목과 설명은 여기서 온다. 영어는 en.json 의 step.<id>.title/desc.
  dev/WowfAsk/WowfAsk.toc    버전(## Version).
산출물 site/index.html, site/en/index.html 은 생성물이므로 직접 고치지 않는다. 고친 뒤에는 이 스크립트를 다시 돌린다.

    python -X utf8 tools/build_site.py           # 생성
    python -X utf8 tools/build_site.py --check   # 생성물이 원천과 같은지만 확인(다르면 종료 코드 1)
"""
import argparse
import html
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SRC = REPO / "tools" / "site"
SITE = REPO / "site"
INFO_LUA = REPO / "dev" / "WowfAsk" / "Core" / "Info.lua"
TOC = REPO / "dev" / "WowfAsk" / "WowfAsk.toc"

sys.path.insert(0, str(REPO / "tools"))
import publish_pages as pp  # noqa: E402

BASE = "https://whyjp.github.io/wow-ask/"
GUIDE_DATE = "2026-12-04"        # 가이드의 기능 기준일
INSTALL_DATE = "2026-12-05"      # 설치 단계가 게임 안 설치 탭과 같음을 확인한 날
LANGS = ("ko", "en")
GROUPS = [   # (그룹 번호, 단계 id 들). 제목과 설명은 i18n 의 inst.g<번호>.t / .d
    (1, ["uv", "uv-winget", "claude", "claude-login", "python", "gh", "gh-login"]),
    (2, ["repo", "slots", "db", "link", "run"]),
    (3, ["uv-tool", "wask", "shortcut"]),
    (4, ["uninstall", "remove"]),
]
# 한 줄에 문장 하나: 문장 끝 마침표 뒤에 <br> 를 넣는다(코드, 제목, 버튼, 스크립트 안과 태그 속성은 건드리지 않는다).
SKIP = {"code", "pre", "script", "style", "h1", "h2", "h3", "button", "title", "desc", "text", "noscript"}
KO_END = re.compile(r"(?<=[다요죠까음임\)\]”\"])\.(\s+)")
EN_END = re.compile(r"(?<=[a-z0-9\)”\"])\.(\s+)(?=[A-Z]|$)")


def sentence_breaks(text, ko):
    toks = re.split(r"(<[^>]*>)", text)
    depth, out = {}, []
    pat = KO_END if ko else EN_END
    for i, t in enumerate(toks):
        if t.startswith("<"):
            m = re.match(r"<(/?)([a-zA-Z0-9]+)", t)
            if m and m.group(2).lower() in SKIP and not t.endswith("/>"):
                k = m.group(2).lower()
                depth[k] = depth.get(k, 0) + (-1 if m.group(1) else 1)
            out.append(t)
            continue
        if any(v > 0 for v in depth.values()) or not t.strip():
            out.append(t)
            continue
        nxt = toks[i + 1] if i + 1 < len(toks) else "</x>"

        def rp(m, t=t, nxt=nxt):
            pre = t[:m.start()]
            if not ko and re.search(r"(?:\b[eE]\.g|\bi\.e|\bvs|\bNo|\bFig)$", pre):
                return m.group(0)
            if m.end() == len(t) and (nxt.startswith("</") or nxt.lower().startswith("<br")):
                return m.group(0)
            return ".<br>\n"
        out.append(pat.sub(rp, t))
    return "".join(out)


def load_i18n():
    return {lg: json.loads((SRC / "i18n" / f"{lg}.json").read_text(encoding="utf-8")) for lg in LANGS}


def tr(table, key):
    if key not in table:
        raise KeyError(key)
    return table[key]


def install_html(lang, tab, steps):
    ko = lang == "ko"
    by = {s["id"]: s for s in steps}
    groups_out = []
    for gn, ids in GROUPS:
        who = tr(tab, f"inst.g{gn}.t")
        items = []
        for i in ids:
            s = by[i]
            title = s["title"] if ko else tr(tab, f"step.{i}.title")
            desc = s["desc"] if ko else tr(tab, f"step.{i}.desc")
            soon = s["state"] == "soon"
            badge = f'<span class="badge b-wip">{tr(tab, "inst.soon")}</span>' if soon else f'<span class="badge b-ok">{tr(tab, "inst.now")}</span>'
            sep = "" if ko else " "
            block = f'<div class="step" id="step-{i}"><div class="who">{html.escape(who, quote=False)}</div><h3>{html.escape(title, quote=False)}</h3><p>{badge}{sep}{html.escape(desc, quote=False)}</p>'
            if s.get("cmd"):
                block += (f'<div class="cmd"><pre tabindex="0"><code id="cmd-{i}">{html.escape(s["cmd"], quote=False)}</code></pre>'
                          f'<button type="button" class="cmd-copy" data-for="cmd-{i}" aria-label="{tr(tab, "inst.copy")}: {html.escape(title)}"></button></div>')
            items.append("    " + block + "</div>")
        groups_out.append(f'<h3 class="h">{html.escape(who, quote=False)}</h3>\n  <p class="sub" style="margin-top:0">{html.escape(tr(tab, f"inst.g{gn}.d"), quote=False)}</p>\n  <div class="flow flow-cmd">\n' + "\n".join(items) + "\n  </div>")
    return "\n  ".join(groups_out)


def render(lang, i18n=None):
    i18n = i18n or load_i18n()
    tab = i18n[lang]
    ko = lang == "ko"
    steps = pp.parse_guide_steps(INFO_LUA.read_text(encoding="utf-8"))
    assert sum([g[1] for g in GROUPS], []) == [s["id"] for s in steps], "Info.lua 의 단계가 GROUPS 와 다르다"
    ver = re.search(r"## Version:\s*(\S+)", TOC.read_text(encoding="utf-8")).group(1)
    text = (SRC / "template.html").read_text(encoding="utf-8")
    text = text.replace("{{INSTALL}}", install_html(lang, tab, steps))
    text = re.sub(r"\{\{DIAGRAM:([a-z-]+)\}\}", lambda m: (SRC / "diagrams" / (m.group(1) + ".svg")).read_text(encoding="utf-8").rstrip(chr(10)), text)
    text = text.replace("{{LANGSEL_JS}}", (SRC / "langsel.js").read_text(encoding="utf-8"))
    text = text.replace("{{WRAP_CSS}}", (SRC / "wrap.css").read_text(encoding="utf-8"))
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
    for lang, rel in (("ko", "index.html"), ("en", "en/index.html")):
        text, _ = render(lang, i18n)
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
