"""Wask 아이콘 생성기. 도형·마스터 정의 한 곳에서 SVG, PNG, 게임용 TGA, ICO 를 만든다.

사용: python -X utf8 tools/brand/make_icons.py
- SVG(C안 헤럴딕 방패 말풍선 순수 벡터)는 표준 라이브러리만으로 쓴다(항상 생성).
- 실행 아이콘 배지 원(dev/WowAsk/Media/wask-badge.tga, 32x32 흰 원 + 알파)도 표준 라이브러리만으로 쓴다(항상 생성). 게임에서 SetVertexColor 로 붉게 칠한다.
- 공급사 로고 텍스처(dev/WowAsk/Media/wask-vendor-*.tga, 32x32 흰 실루엣 + 알파)도 표준 라이브러리만으로 쓴다(항상 생성). 원본은 대시보드의 logo-*.svg 이고,
  SVG path 를 직접 읽어 스캔라인으로 채운다(Pillow·브라우저 필요 없음, 결과는 항상 같다). 게임에서 SetVertexColor 로 공급사 색을 입힌다.
- PNG/TGA/ICO 는 Pillow 가 있을 때만 만든다(래스터 마스터 docs/brand/wask-icon-512.png 기준 축소).
출력: docs/brand/*.svg, docs/brand/wask-logo.png, dev/WowAsk/Media/*.tga, docs/brand/wask.ico(16~256 의 7크기, PNG 내장),
      tools/wowf_ask/dashboard/wask-icon.svg, wask-icon-horde.svg, wask.ico (대시보드 정적 서빙용 사본. wheel 에 실려 `wask install` 의 바로가기 아이콘 원본이 된다),
      site/brand/wask-icon.svg, wask-icon-horde.svg (랜딩 사본. Pages 는 site/ 만 올리므로 사이트 안에 둔다)

디자인(C안 — 헤럴딕 방패 말풍선): 범용 중세 금속 리벳·스크롤 테두리의 말풍선 + 입체 패싯 W + 윗봉우리 위의 물음표.
Blizzard 의 로고/에셋/문장/폰트를 쓰지 않는 직접 그린 도형이다.
"""
from __future__ import annotations

import io
import math
import re
import shutil
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BRAND = ROOT / "docs" / "brand"
MEDIA = ROOT / "dev" / "WowAsk" / "Media"
DASH = ROOT / "tools" / "wowf_ask" / "dashboard"
SITE_BRAND = ROOT / "site" / "brand"

# ---- 색 (docs/brand.md 와 같은 값) ----
NAVY_TOP, NAVY_BOT = "#1d3470", "#0b1534"
GOLD, GOLD_HI, GOLD_LO = "#e0b043", "#f6d77f", "#b9852a"
CREAM = "#fbefc4"
INK = "#14224a"

# 얼라이언스 / 호드(방향 B 오그리마 불꽃): 같은 도형, 색만 바꾼다. 문장·도끼 같은 도안은 쓰지 않는다.
ALLIANCE = {
    "bg_hi": "#2a478f",
    "bg_top": NAVY_TOP,
    "bg_bot": NAVY_BOT,
    "edge_hi": "#fae49c",
    "edge": GOLD,
    "edge_lo": "#8a6019",
    "edge_dark": "#4d3309",
    "inner_line": "#d4a84f",
    "w_hi": "#fae49c",
    "w_mid": GOLD_HI,
    "w_lo": GOLD_LO,
    "w_deep": "#7d5514",
    "cream_hi": "#fff9df",
    "cream": CREAM,
    "cream_lo": "#c99636",
    "shadow": "#060c1f",
}
HORDE = {
    "bg_hi": "#632711",
    "bg_top": "#4a1c0a",
    "bg_bot": "#1c0a03",
    "edge_hi": "#ffd3a1",
    "edge": "#f0a468",
    "edge_lo": "#9e491c",
    "edge_dark": "#4f1e07",
    "inner_line": "#d9874c",
    "w_hi": "#ffd59e",
    "w_mid": "#ffc27a",
    "w_lo": "#d9651c",
    "w_deep": "#85340b",
    "cream_hi": "#fffaf0",
    "cream": "#fff0d2",
    "cream_lo": "#d68c49",
    "shadow": "#100501",
}

# ---- C안 헤럴딕 방패 말풍선 기하 (viewBox 256) ----
# 바깥 테두리 실루엣: 네 모서리 브래킷 리벳 자리의 절제된 방패형 말풍선 + 왼쪽 아래 꼬리
HERALDIC_OUTER_D = (
    "M68 20H188C202 20 212 24 218 30L226 38C232 44 236 54 236 68V154"
    "C236 168 232 178 226 184L218 192C212 198 202 202 188 202H113"
    "L58 238L71 202H68C54 202 44 198 38 192L30 184C24 178 20 168 20 154V68"
    "C20 54 24 44 30 38L38 30C44 24 54 20 68 20Z"
)
# 안쪽 에나멜 면
HERALDIC_INNER_D = (
    "M70 30H186C198 30 206 34 212 40L216 44C222 50 226 58 226 70V152"
    "C226 164 222 172 216 178L212 182C206 188 198 192 186 192H109"
    "L70 218L80 192H70C58 192 50 188 44 182L40 178C34 172 30 164 30 152V70"
    "C30 58 34 50 40 44L44 40C50 34 58 30 70 30Z"
)
# 내부 음각 헤어라인 프레임
HERALDIC_HAIRLINE_D = (
    "M74 37H182C194 37 202 41 207 47L209 49C215 54 219 62 219 74V148"
    "C219 160 215 168 209 173L207 175C202 181 194 185 182 185H107"
    "L77 205L85 185H74C62 185 54 181 49 175L47 173C41 168 37 160 37 148V74"
    "C37 62 41 54 47 49L49 47C54 41 62 37 74 37Z"
)

# 네 모서리 범용 중세 금속 브래킷(리벳 + 절제된 스크롤 2쌍, 4방 대칭)
CORNER_BRACKETS = (
    # 좌상
    ("M30 30L46 30L46 38L38 46L30 46Z", (38, 38), "M47 36C55 36 58 40 53 45M36 47C36 55 40 58 45 53"),
    # 우상
    ("M226 30L210 30L210 38L218 46L226 46Z", (218, 38), "M209 36C201 36 198 40 203 45M220 47C220 55 216 58 211 53"),
    # 좌하
    ("M30 192L46 192L46 184L38 176L30 176Z", (38, 184), "M47 186C55 186 58 182 53 177M36 175C36 167 40 164 45 169"),
    # 우하
    ("M226 192L210 192L210 184L218 176L226 176Z", (218, 184), "M209 186C201 186 198 182 203 177M220 175C220 167 216 164 211 169"),
)

# 조각 패싯 W (상단 세리프 플레어 + 중앙 능선 기준 좌/우 대칭 베벨 면)
W_OUTER_D = (
    "M38 102H77L71 111L96 158L121 120H135L160 158L185 111L179 102H218"
    "L207 112L171 180H154L128 142L102 180H85L49 112Z"
)
# W 의 밝은 면(좌·상단 광원)과 어두운 면(우·하단 음영) — 4개 획 모두 중앙 능선 기준 완벽 대칭
W_FACET_LIGHT = (
    "M38 102H77L62 108L94 170L85 180L49 112Z",
    "M121 120H128V133L102 180H94V170Z",
    "M128 120H135L162 170L154 180L128 133Z",
    "M179 102H218L194 108L162 170L160 158L185 111Z",
)
W_FACET_DARK = (
    "M77 102L71 111L96 158L94 170L62 108Z",
    "M128 133V142L102 180L94 170Z",
    "M128 133L154 180L128 142Z",
    "M218 102L207 112L171 180H154L162 170L194 108Z",
)

# 조각 물음표(?) (상단 후크 + 보석형 점)
Q_HOOK_D = (
    "M106 67C106 50 116 42 129 42C143 42 152 50 152 61C152 72 145 77 137 83"
    "C134 85 133 88 133 92H122C122 84 125 80 131 75C137 70 140 67 140 61"
    "C140 54 136 51 129 51C122 51 118 55 118 65L116 68H106Z"
)
Q_DOT = (127.5, 105, 8.2)

# 워드마크 (viewBox 790x256, 글자는 둥근 선 글리프)
LOGO_STROKE = 21
LETTERS = {
    "W": [("poly", [(300, 66), (336, 188), (372, 100), (408, 188), (444, 66)])],
    "a": [("circle", (506, 148, 40)), ("poly", [(546, 108), (546, 188)])],
    "s": [("cubic", [(648, 118), (630, 100), (588, 102), (588, 128)]),
          ("cubic", [(588, 128), (588, 152), (650, 146), (650, 172)]),
          ("cubic", [(650, 172), (650, 198), (606, 198), (588, 180)])],
    "k": [("poly", [(692, 56), (692, 188)]), ("poly", [(742, 104), (694, 150)]),
          ("poly", [(716, 134), (748, 188)])],
}


def _arc_pt(c, r, deg):
    a = math.radians(deg)
    return c[0] + r * math.cos(a), c[1] + r * math.sin(a)


def poly_d(pts):
    return "M" + "L".join("%s %s" % p for p in pts)


def letter_d(parts):
    out = []
    for kind, v in parts:
        if kind == "poly":
            out.append(poly_d(v))
        elif kind == "circle":
            cx, cy, r = v
            out.append("M%s %sa%s %s 0 1 0 %s 0a%s %s 0 1 0 %s 0" % (cx - r, cy, r, r, 2 * r, r, r, -2 * r))
        else:
            p = v
            out.append("M%s %sC%s %s %s %s %s %s" % (p[0] + p[1] + p[2] + p[3]))
    return "".join(out)


WORD_D = "".join(letter_d(p) for p in LETTERS.values())


def icon_body(defs_prefix="w", pal=ALLIANCE):
    g = defs_prefix
    corners = []
    for bp, (rx, ry), scroll in CORNER_BRACKETS:
        corners.append(
            f'  <path d="{bp}" fill="url(#{g}ed)" stroke="{pal["edge_dark"]}" stroke-width="2" stroke-linejoin="round"/>'
        )
        corners.append(
            f'  <circle cx="{rx}" cy="{ry}" r="3.4" fill="{pal["edge_hi"]}" stroke="{pal["edge_lo"]}" stroke-width="1.3"/>'
        )
        corners.append(
            f'  <path d="{scroll}" fill="none" stroke="{pal["inner_line"]}" stroke-width="2" stroke-linecap="round"/>'
        )
    w_lights = "\n".join(f'  <path d="{d}" fill="url(#{g}wl)"/>' for d in W_FACET_LIGHT)
    w_darks = "\n".join(f'  <path d="{d}" fill="url(#{g}wd)"/>' for d in W_FACET_DARK)
    return f"""<defs>
    <radialGradient id="{g}bg" cx="50%" cy="38%" r="68%">
      <stop offset="0%" stop-color="{pal['bg_hi']}"/>
      <stop offset="52%" stop-color="{pal['bg_top']}"/>
      <stop offset="100%" stop-color="{pal['bg_bot']}"/>
    </radialGradient>
    <linearGradient id="{g}ed" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="{pal['edge_hi']}"/>
      <stop offset="48%" stop-color="{pal['edge']}"/>
      <stop offset="100%" stop-color="{pal['edge_lo']}"/>
    </linearGradient>
    <linearGradient id="{g}wl" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="{pal['w_hi']}"/>
      <stop offset="100%" stop-color="{pal['w_mid']}"/>
    </linearGradient>
    <linearGradient id="{g}wd" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="{pal['w_lo']}"/>
      <stop offset="100%" stop-color="{pal['w_deep']}"/>
    </linearGradient>
    <linearGradient id="{g}qm" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="{pal['cream_hi']}"/>
      <stop offset="68%" stop-color="{pal['cream']}"/>
      <stop offset="100%" stop-color="{pal['cream_lo']}"/>
    </linearGradient>
  </defs>
  <path d="{HERALDIC_OUTER_D}" fill="url(#{g}ed)" stroke="{pal['edge_dark']}" stroke-width="4" stroke-linejoin="round"/>
  <path d="{HERALDIC_INNER_D}" fill="url(#{g}bg)" stroke="{pal['edge_dark']}" stroke-width="2.5" stroke-linejoin="round"/>
  <path d="{HERALDIC_HAIRLINE_D}" fill="none" stroke="{pal['inner_line']}" stroke-width="2" stroke-linejoin="round"/>
{chr(10).join(corners)}
  <g transform="translate(0,4)" opacity="0.52">
    <path d="{W_OUTER_D}" fill="{pal['shadow']}"/>
    <path d="{Q_HOOK_D}" fill="{pal['shadow']}"/>
    <circle cx="{Q_DOT[0]}" cy="{Q_DOT[1]}" r="{Q_DOT[2]}" fill="{pal['shadow']}"/>
  </g>
  <path d="{W_OUTER_D}" fill="url(#{g}wl)" stroke="{pal['edge_dark']}" stroke-width="2.2" stroke-linejoin="round"/>
{w_lights}
{w_darks}
  <path d="{W_OUTER_D}" fill="none" stroke="{pal['edge_dark']}" stroke-width="2" stroke-linejoin="round"/>
  <path d="{Q_HOOK_D}" fill="url(#{g}qm)" stroke="{pal['edge_dark']}" stroke-width="2" stroke-linejoin="round"/>
  <circle cx="{Q_DOT[0]}" cy="{Q_DOT[1]}" r="{Q_DOT[2]}" fill="url(#{g}qm)" stroke="{pal['edge_dark']}" stroke-width="2"/>"""


def svg_icon(pal=ALLIANCE):
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" width="256" height="256" role="img" aria-label="Wask">
  <title>Wask</title>
  {icon_body(pal=pal)}
</svg>
"""


def svg_mono():
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" width="256" height="256" role="img" aria-label="Wask">
  <title>Wask</title>
  <defs>
    <mask id="cut" maskUnits="userSpaceOnUse" x="0" y="0" width="256" height="256">
      <rect width="256" height="256" fill="#fff"/>
      <path d="{W_OUTER_D}" fill="#000"/>
      <path d="{Q_HOOK_D}" fill="#000"/>
      <circle cx="{Q_DOT[0]}" cy="{Q_DOT[1]}" r="{Q_DOT[2]}" fill="#000"/>
    </mask>
  </defs>
  <path d="{HERALDIC_OUTER_D}" fill="#000" stroke="#000" stroke-width="4" stroke-linejoin="round" mask="url(#cut)"/>
</svg>
"""


def svg_logo():
    inner = icon_body("l")
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 790 256" width="790" height="256" role="img" aria-label="Wask">
  <title>Wask</title>
  {inner}
  <g fill="none" stroke-linecap="round" stroke-linejoin="round">
    <path d="{WORD_D}" stroke="{INK}" stroke-width="{LOGO_STROKE + 10}"/>
    <path d="{WORD_D}" stroke="{GOLD_HI}" stroke-width="{LOGO_STROKE}"/>
  </g>
</svg>
"""


# ---------------------------------------------------------------- 래스터 (Pillow)
def _bezier(p, n=24):
    out = []
    for i in range(n + 1):
        t = i / n
        u = 1 - t
        out.append((u**3 * p[0][0] + 3 * u * u * t * p[1][0] + 3 * u * t * t * p[2][0] + t**3 * p[3][0],
                    u**3 * p[0][1] + 3 * u * u * t * p[1][1] + 3 * u * t * t * p[2][1] + t**3 * p[3][1]))
    return out


def _arc_samples(c, r, a0, a1, n=48):
    return [_arc_pt(c, r, a0 + (a1 - a0) * i / n) for i in range(n + 1)]


def _hex(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def render_icon_raster(master_path=None):
    """래스터 마스터(docs/brand/wask-icon-512.png, 512x512 RGBA)를 연다."""
    from PIL import Image
    p = Path(master_path) if master_path else (BRAND / "wask-icon-512.png")
    return Image.open(p).convert("RGBA")


def render_logo_raster(master=None):
    """가로 워드마크 래스터(1580x512): 왼쪽 512x512 아이콘 마스터 + 오른쪽 Wask 워드마크."""
    from PIL import Image, ImageDraw
    icon = master.convert("RGBA") if master is not None else render_icon_raster()
    scale = 4 * 2    # 2048 높이 슈퍼샘플링 후 512 로 축소
    W, H = int(790 * scale), int(256 * scale)
    S = lambda pts: [(x * scale, y * scale) for x, y in pts]

    def stroke_line(draw, pts, width, fill):
        pts = S(pts)
        w = width * scale
        draw.line(pts, fill=fill, width=int(round(w)), joint="curve")
        r = w / 2
        for x, y in pts:
            draw.ellipse([x - r, y - r, x + r, y + r], fill=fill)

    word = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(word)
    ink, gold = _hex(INK) + (255,), _hex(GOLD_HI) + (255,)
    for pass_w, col in ((LOGO_STROKE + 10, ink), (LOGO_STROKE, gold)):
        for parts in LETTERS.values():
            for kind, v in parts:
                if kind == "poly":
                    stroke_line(d, v, pass_w, col)
                elif kind == "circle":
                    stroke_line(d, _arc_samples((v[0], v[1]), v[2], 0, 360, 72), pass_w, col)
                else:
                    stroke_line(d, _bezier(v), pass_w, col)
    logo = word.resize((1580, 512), Image.LANCZOS)
    icon512 = icon.resize((512, 512), Image.LANCZOS)
    logo.alpha_composite(icon512, (0, 0))
    return logo


def write_tga(img, path):
    """32비트 비압축 TGA (type 2, 하단 원점, BGRA, 알파 8비트)."""
    w, h = img.size
    px = img.convert("RGBA").tobytes()
    out = bytearray(struct.pack("<BBBHHBHHHHBB", 0, 0, 2, 0, 0, 0, 0, 0, w, h, 32, 0x08))
    for y in range(h - 1, -1, -1):
        row = px[y * w * 4:(y + 1) * w * 4]
        for i in range(0, len(row), 4):
            out += bytes((row[i + 2], row[i + 1], row[i], row[i + 3]))
    Path(path).write_bytes(bytes(out))


BADGE_PX, BADGE_R = 32, 15   # 배지 원 텍스처: 한 변, 반지름(가장자리 1px 여백)


def badge_tga_bytes():
    """실행 아이콘 배지용 흰 원(알파 가장자리 4x4 슈퍼샘플링) 32비트 비압축 TGA 바이트. 표준 라이브러리만 쓰고 결과는 항상 같다."""
    n = BADGE_PX
    out = bytearray(struct.pack("<BBBHHBHHHHBB", 0, 0, 2, 0, 0, 0, 0, 0, n, n, 32, 0x08))
    for y in range(n):   # 하단 원점
        for x in range(n):
            cov = 0
            for sy in range(4):
                for sx in range(4):
                    px, py = x + (sx + 0.5) / 4 - n / 2, y + (sy + 0.5) / 4 - n / 2
                    if px * px + py * py <= BADGE_R * BADGE_R:
                        cov += 1
            out += bytes((255, 255, 255, round(255 * cov / 16)))
    return bytes(out)


# ---------------------------------------------------------------- 공급사 로고 텍스처 (표준 라이브러리만)
# 원천은 대시보드가 쓰는 lobe-icons 정적 SVG(MIT, NOTICE.md "공급사 로고"). 한 path 의 채움 모양(실루엣)만 쓴다: 색은 게임에서 입힌다.
VENDOR_LOGOS = ("claude", "openai", "gemini")
VENDOR_PX, VENDOR_CONTENT, VENDOR_SS = 32, 30, 8       # 한 변, 그림 한 변(가장자리 1px 여백), 세로 표본 수(가로는 정확한 겹침 길이)
_NUM = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
_ARGS = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "S": 4, "Q": 4, "T": 2, "A": 7, "Z": 0}


def _arc_points(p0, rx, ry, rot, large, sweep, p1):
    """SVG 호(끝점 표기)를 꺾은선으로 편다(SVG 1.1 부록 F.6.5). 시작점은 빼고 끝점을 포함한다."""
    (x1, y1), (x2, y2) = p0, p1
    if rx == 0 or ry == 0 or (x1 == x2 and y1 == y2):
        return [p1]
    rx, ry = abs(rx), abs(ry)
    phi = math.radians(rot)
    cp, sp = math.cos(phi), math.sin(phi)
    dx, dy = (x1 - x2) / 2, (y1 - y2) / 2
    x1p, y1p = cp * dx + sp * dy, -sp * dx + cp * dy
    lam = x1p * x1p / (rx * rx) + y1p * y1p / (ry * ry)
    if lam > 1:
        k = math.sqrt(lam)
        rx, ry = rx * k, ry * k
    num = rx * rx * ry * ry - rx * rx * y1p * y1p - ry * ry * x1p * x1p
    den = rx * rx * y1p * y1p + ry * ry * x1p * x1p
    co = math.sqrt(max(0.0, num / den)) * (-1 if large == sweep else 1)
    cxp, cyp = co * rx * y1p / ry, -co * ry * x1p / rx
    cx, cy = cp * cxp - sp * cyp + (x1 + x2) / 2, sp * cxp + cp * cyp + (y1 + y2) / 2

    def ang(ux, uy, vx, vy):
        return math.atan2(ux * vy - uy * vx, ux * vx + uy * vy)

    th1 = ang(1, 0, (x1p - cxp) / rx, (y1p - cyp) / ry)
    dth = ang((x1p - cxp) / rx, (y1p - cyp) / ry, (-x1p - cxp) / rx, (-y1p - cyp) / ry)
    if not sweep and dth > 0:
        dth -= 2 * math.pi
    elif sweep and dth < 0:
        dth += 2 * math.pi
    n = max(2, int(math.ceil(abs(dth) / (math.pi / 16))))
    out = []
    for i in range(1, n + 1):
        t = th1 + dth * i / n
        ex, ey = rx * math.cos(t), ry * math.sin(t)
        out.append((cp * ex - sp * ey + cx, sp * ex + cp * ey + cy))
    out[-1] = p1
    return out


def svg_path_polys(d):
    """path d 문자열 -> 닫힌 꺾은선 목록(부분 경로마다 하나). 곡선은 고정 분할 수로 편다. M L H V C S Q T A Z 와 소문자(상대)를 읽는다."""
    polys, cur, start, last_c, last_q = [], [], (0.0, 0.0), None, None
    pos, i, cmd = (0.0, 0.0), 0, None

    def num():
        nonlocal i
        while i < len(d) and d[i] in " ,\t\n\r":
            i += 1
        m = _NUM.match(d, i)
        if not m:
            raise ValueError("path 숫자 오류: %r" % d[i:i + 12])
        i = m.end()
        return float(m.group())

    def flag():       # 호의 플래그는 한 글자(0/1)이고 뒤 숫자와 붙어 있을 수 있다
        nonlocal i
        while d[i] in " ,\t\n":
            i += 1
        v = d[i]
        if v not in "01":
            raise ValueError("호 플래그 오류")
        i += 1
        return v == "1"

    def skip():
        nonlocal i
        while i < len(d) and d[i] in " ,\t\n\r":
            i += 1

    def close():
        nonlocal cur
        if len(cur) > 2:
            polys.append(cur)
        cur = []

    while True:
        skip()
        if i >= len(d):
            break
        if d[i].isalpha():
            cmd = d[i]
            i += 1
            if cmd in "zZ":
                close()
                pos = start
                continue
            first = True
        else:
            if cmd is None or cmd in "zZ":
                raise ValueError("path 명령 없음")
            first = False
        up, rel = cmd.upper(), cmd.islower()
        if up not in _ARGS:
            raise ValueError("지원하지 않는 path 명령: " + cmd)
        ox, oy = pos if rel else (0.0, 0.0)
        if up == "M":
            x, y = num() + ox, num() + oy
            close()
            start, pos = (x, y), (x, y)
            cur = [pos]
            cmd = "l" if rel else "L"     # 뒤따르는 짝은 선 긋기
            last_c = last_q = None
            continue
        if up == "L":
            pos = (num() + ox, num() + oy)
            cur.append(pos); last_c = last_q = None
        elif up == "H":
            pos = (num() + (pos[0] if rel else 0.0), pos[1])
            cur.append(pos); last_c = last_q = None
        elif up == "V":
            pos = (pos[0], num() + (pos[1] if rel else 0.0))
            cur.append(pos); last_c = last_q = None
        elif up in "CS":
            if up == "C":
                c1 = (num() + ox, num() + oy)
            else:
                c1 = (2 * pos[0] - last_c[0], 2 * pos[1] - last_c[1]) if last_c else pos
            c2 = (num() + ox, num() + oy)
            p3 = (num() + ox, num() + oy)
            for k in range(1, 17):
                t = k / 16
                u = 1 - t
                cur.append((u**3 * pos[0] + 3 * u * u * t * c1[0] + 3 * u * t * t * c2[0] + t**3 * p3[0],
                            u**3 * pos[1] + 3 * u * u * t * c1[1] + 3 * u * t * t * c2[1] + t**3 * p3[1]))
            pos, last_c, last_q = p3, c2, None
        elif up in "QT":
            if up == "Q":
                c1 = (num() + ox, num() + oy)
            else:
                c1 = (2 * pos[0] - last_q[0], 2 * pos[1] - last_q[1]) if last_q else pos
            p2 = (num() + ox, num() + oy)
            for k in range(1, 17):
                t = k / 16
                u = 1 - t
                cur.append((u * u * pos[0] + 2 * u * t * c1[0] + t * t * p2[0], u * u * pos[1] + 2 * u * t * c1[1] + t * t * p2[1]))
            pos, last_q, last_c = p2, c1, None
        else:   # A
            rx, ry, rot = num(), num(), num()
            large, sweep = flag(), flag()
            p2 = (num() + ox, num() + oy)
            cur.extend(_arc_points(pos, rx, ry, rot, large, sweep, p2))
            pos, last_c, last_q = p2, None, None
    close()
    return polys


def _first_path(svg_text):
    """SVG 문자열 -> (첫 <path> 의 d, evenodd 여부). fill-rule 은 path 또는 루트 <svg> 에 있다."""
    tag = re.search(r"<path\b[^>]*>", svg_text)
    d = re.search(r'\sd="([^"]+)"', tag.group()) if tag else None
    if not d:
        raise ValueError("path 없음")
    return d.group(1), "evenodd" in svg_text[:tag.start()] or "evenodd" in tag.group()


def raster_coverage(polys, view, n, content, ss, evenodd):
    """채움 영역의 픽셀별 덮임(0~1) 행렬 [n][n] (위가 0행). view = SVG viewBox 한 변, 그림은 content 픽셀로 줄여 가운데에 둔다.
    세로 ss 개 표본 줄마다 변과 만나는 x 를 구해 구간을 채우고, 가로는 픽셀과 겹치는 길이를 그대로 더한다."""
    scale, off = content / view, (n - content) / 2
    edges = []
    for poly in polys:
        pts = [(x * scale + off, y * scale + off) for x, y in poly]
        for a, b in zip(pts, pts[1:] + pts[:1]):
            if a[1] != b[1]:
                edges.append((a, b))
    cov = [[0.0] * n for _ in range(n)]
    for row in range(n):
        for s in range(ss):
            y = row + (s + 0.5) / ss
            xs = []
            for (x0, y0), (x1, y1) in edges:
                lo, hi = (y0, y1) if y0 < y1 else (y1, y0)
                if lo <= y < hi:
                    xs.append((x0 + (y - y0) * (x1 - x0) / (y1 - y0), 1 if y1 > y0 else -1))
            xs.sort()
            wind, k = 0, 0
            for k in range(len(xs) - 1):
                wind = (wind + xs[k][1]) if not evenodd else (1 - wind)
                if wind != 0:
                    a, b = max(0.0, xs[k][0]), min(float(n), xs[k + 1][0])
                    if b > a:
                        for col in range(int(a), min(n, int(math.ceil(b)))):
                            cov[row][col] += (min(b, col + 1) - max(a, col)) / ss
    return cov


def vendor_tga_bytes(svg_text):
    """공급사 로고 SVG(첫 path 의 채움)를 흰 실루엣 + 알파의 32x32 32비트 비압축 TGA 바이트로 만든다. 표준 라이브러리만 쓰고 결과는 항상 같다."""
    d, evenodd = _first_path(svg_text)
    vb = re.search(r'viewBox="0 0 (\d+(?:\.\d+)?) \1"', svg_text)
    cov = raster_coverage(svg_path_polys(d), float(vb.group(1)) if vb else 24.0, VENDOR_PX, VENDOR_CONTENT, VENDOR_SS, evenodd)
    n = VENDOR_PX
    out = bytearray(struct.pack("<BBBHHBHHHHBB", 0, 0, 2, 0, 0, 0, 0, 0, n, n, 32, 0x08))
    for y in range(n - 1, -1, -1):   # 하단 원점
        for x in range(n):
            out += bytes((255, 255, 255, min(255, round(255 * cov[y][x]))))
    return bytes(out)


def vendor_tga_files():
    """{파일 이름: 바이트}. 원본은 대시보드의 logo-*.svg."""
    return {"wask-vendor-%s.tga" % name: vendor_tga_bytes((DASH / ("logo-%s.svg" % name)).read_text(encoding="utf-8")) for name in VENDOR_LOGOS}


ICO_SIZES = (16, 24, 32, 48, 64, 128, 256)


def ico_images(big):
    """큰 원본(정사각)에서 ICO 의 크기별 PNG 바이트를 만든다: {크기: PNG 바이트}. 작은 크기도 큰 원본에서 직접 줄인다."""
    from PIL import Image
    out = {}
    for n in ICO_SIZES:
        buf = io.BytesIO()
        big.resize((n, n), Image.LANCZOS).save(buf, "PNG")
        out[n] = buf.getvalue()
    return out


def write_ico_bytes(images):
    """ICO 컨테이너(표준 라이브러리만): 크기별 PNG 를 그대로 담는다(Windows Vista 이후가 읽는다). 항목은 크기 오름차순, 256 은 폭·높이 0 으로 적는다."""
    sizes = sorted(images)
    head = struct.pack("<HHH", 0, 1, len(sizes))
    offset = 6 + 16 * len(sizes)
    table, blobs = b"", b""
    for n in sizes:
        data = images[n]
        table += struct.pack("<BBBBHHII", n % 256, n % 256, 0, 0, 1, 32, len(data), offset + len(blobs))
        blobs += data
    return head + table + blobs


def main():
    BRAND.mkdir(parents=True, exist_ok=True)
    (BRAND / "wask-icon.svg").write_text(svg_icon(), encoding="utf-8")
    (BRAND / "wask-icon-mono.svg").write_text(svg_mono(), encoding="utf-8")
    (BRAND / "wask-logo.svg").write_text(svg_logo(), encoding="utf-8")
    (BRAND / "wask-icon-horde.svg").write_text(svg_icon(HORDE), encoding="utf-8")
    shutil.copyfile(BRAND / "wask-icon.svg", DASH / "wask-icon.svg")
    shutil.copyfile(BRAND / "wask-icon-horde.svg", DASH / "wask-icon-horde.svg")
    SITE_BRAND.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(BRAND / "wask-icon.svg", SITE_BRAND / "wask-icon.svg")
    shutil.copyfile(BRAND / "wask-icon-horde.svg", SITE_BRAND / "wask-icon-horde.svg")
    print("svg: ok")
    MEDIA.mkdir(parents=True, exist_ok=True)
    (MEDIA / "wask-badge.tga").write_bytes(badge_tga_bytes())
    print("badge tga: ok")
    for fname, data in vendor_tga_files().items():
        (MEDIA / fname).write_bytes(data)
    print("vendor tga: ok")
    try:
        from PIL import Image
    except ImportError:
        print("Pillow 없음: PNG/TGA/ICO 는 건너뜀 (pip install Pillow)")
        return 0
    R = Image.LANCZOS
    master = render_icon_raster()
    render_logo_raster(master).save(BRAND / "wask-logo.png")
    MEDIA.mkdir(parents=True, exist_ok=True)
    # 작은 크기는 512 원본에서 직접 축소
    write_tga(master.resize((64, 64), R), MEDIA / "wask-icon.tga")
    write_tga(master.resize((128, 128), R), MEDIA / "wask-icon-128.tga")
    ico = write_ico_bytes(ico_images(master))
    (BRAND / "wask.ico").write_bytes(ico)
    (DASH / "wask.ico").write_bytes(ico)
    print("png/tga/ico: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
