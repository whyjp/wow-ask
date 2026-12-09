"""Wask 아이콘 생성기. 도형 정의 한 곳에서 SVG, PNG, 게임용 TGA 를 만든다.

사용: python -X utf8 tools/brand/make_icons.py
- SVG 는 표준 라이브러리만으로 쓴다(항상 생성).
- 실행 아이콘 배지 원(dev/WowAsk/Media/wask-badge.tga, 32x32 흰 원 + 알파)도 표준 라이브러리만으로 쓴다(항상 생성). 게임에서 SetVertexColor 로 붉게 칠한다.
- PNG/TGA/ICO 는 Pillow 가 있을 때만 만든다(4배 슈퍼샘플링 후 축소).
출력: docs/brand/*.svg, docs/brand/*.png, dev/WowAsk/Media/*.tga, docs/brand/wask.ico(16~256 의 7크기, PNG 내장),
      tools/wowf_ask/dashboard/wask-icon.svg, wask-icon-horde.svg, wask.ico (대시보드 정적 서빙용 사본. wheel 에 실려 `wask install` 의 바로가기 아이콘 원본이 된다),
      site/brand/wask-icon.svg, wask-icon-horde.svg (랜딩 사본. Pages 는 site/ 만 올리므로 사이트 안에 둔다)

디자인: 말풍선(질문) 모양의 둥근 사각 배경 + 금색 W + 윗봉우리 위의 물음표.
Blizzard 의 로고/에셋/폰트를 쓰지 않는 직접 그린 도형이다.
"""
from __future__ import annotations

import io
import math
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
# 호드 변형(docs/brand.md "호드 변형", 방향 B 오그리마 불꽃): 같은 도형, 색만 바꾼다. 문장·도끼 같은 도안은 쓰지 않는다.
HORDE = {"bg_top": "#4a1c0a", "bg_bot": "#1c0a03", "edge": "#f0a468", "w_hi": "#ffc27a", "w_lo": "#d9651c", "cream": "#fff0d2"}
ALLIANCE = {"bg_top": NAVY_TOP, "bg_bot": NAVY_BOT, "edge": GOLD, "w_hi": GOLD_HI, "w_lo": GOLD_LO, "cream": CREAM}

# ---- 기하 (viewBox 256) ----
BUBBLE_D = ("M64 16H192A48 48 0 0 1 240 64V160A48 48 0 0 1 192 208H112"
            "L50 243L64 208A48 48 0 0 1 16 160V64A48 48 0 0 1 64 16Z")
W_PTS = [(48, 98), (86, 178), (128, 126), (170, 178), (208, 98)]
W_STROKE = 24
Q_ARC = ((128, 52), 17, 180.0, 400.0)       # 중심, 반지름, 시작각, 끝각(도, y 아래 방향)
Q_TAIL = (128, 80)
Q_DOT = (128, 96, 7.5)
Q_STROKE = 11

# 워드마크 (viewBox 780x256, 글자는 둥근 선 글리프)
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


def _fmt(v):
    return ("%.2f" % v).rstrip("0").rstrip(".")


def q_arc_path():
    c, r, a0, a1 = Q_ARC
    x0, y0 = _arc_pt(c, r, a0)
    x1, y1 = _arc_pt(c, r, a1)
    return "M%s %sA%s %s 0 1 1 %s %sL%s %s" % (_fmt(x0), _fmt(y0), r, r, _fmt(x1), _fmt(y1), Q_TAIL[0], Q_TAIL[1])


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
    return f"""<defs>
    <linearGradient id="{g}bg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{pal['bg_top']}"/><stop offset="1" stop-color="{pal['bg_bot']}"/></linearGradient>
    <linearGradient id="{g}gd" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{pal['w_hi']}"/><stop offset="1" stop-color="{pal['w_lo']}"/></linearGradient>
  </defs>
  <path d="{BUBBLE_D}" fill="url(#{g}bg)" stroke="{pal['edge']}" stroke-width="8" stroke-linejoin="round"/>
  <path d="{poly_d(W_PTS)}" fill="none" stroke="url(#{g}gd)" stroke-width="{W_STROKE}" stroke-linecap="round" stroke-linejoin="round"/>
  <path d="{q_arc_path()}" fill="none" stroke="{pal['cream']}" stroke-width="{Q_STROKE}" stroke-linecap="round" stroke-linejoin="round"/>
  <circle cx="{Q_DOT[0]}" cy="{Q_DOT[1]}" r="{Q_DOT[2]}" fill="{pal['cream']}"/>"""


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
      <path d="{poly_d(W_PTS)}" fill="none" stroke="#000" stroke-width="{W_STROKE}" stroke-linecap="round" stroke-linejoin="round"/>
      <path d="{q_arc_path()}" fill="none" stroke="#000" stroke-width="{Q_STROKE}" stroke-linecap="round" stroke-linejoin="round"/>
      <circle cx="{Q_DOT[0]}" cy="{Q_DOT[1]}" r="{Q_DOT[2]}" fill="#000"/>
    </mask>
  </defs>
  <path d="{BUBBLE_D}" fill="#000" stroke="#000" stroke-width="8" stroke-linejoin="round" mask="url(#cut)"/>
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


def _bubble_pts():
    pts = [(64, 16), (192, 16)]
    pts += _arc_samples((192, 64), 48, -90, 0, 16)
    pts += [(240, 160)] + _arc_samples((192, 160), 48, 0, 90, 16)
    pts += [(112, 208), (50, 243), (64, 208)]
    pts += _arc_samples((64, 160), 48, 90, 180, 16)
    pts += [(16, 64)] + _arc_samples((64, 64), 48, 180, 270, 16)
    return pts


def _hex(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def _render(Image, ImageDraw, box, scale, with_word):
    """box=(w,h) viewBox 단위. scale = 최종 픽셀/단위 * 4(슈퍼샘플)."""
    W, H = int(box[0] * scale), int(box[1] * scale)
    S = lambda pts: [(x * scale, y * scale) for x, y in pts]

    def grad(color_a, color_b, y0, y1):
        g = Image.new("RGBA", (W, H))
        d = ImageDraw.Draw(g)
        ca, cb = _hex(color_a), _hex(color_b)
        for y in range(H):
            t = min(1, max(0, (y / scale - y0) / (y1 - y0)))
            d.line([(0, y), (W, y)], fill=tuple(int(ca[i] + (cb[i] - ca[i]) * t) for i in range(3)) + (255,))
        return g

    def stroke_line(draw, pts, width, fill):
        pts = S(pts)
        w = width * scale
        draw.line(pts, fill=fill, width=int(round(w)), joint="curve")
        r = w / 2
        for x, y in (pts[0], pts[-1]):
            draw.ellipse([x - r, y - r, x + r, y + r], fill=fill)
        for x, y in pts[1:-1]:           # 둥근 이음
            draw.ellipse([x - r, y - r, x + r, y + r], fill=fill)

    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    # 배경(그라데이션) + 금 테두리
    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).polygon(S(_bubble_pts()), fill=255)
    img.paste(grad(NAVY_TOP, NAVY_BOT, 0, 256), (0, 0), mask)
    d = ImageDraw.Draw(img)
    bp = S(_bubble_pts())
    d.line(bp + [bp[0], bp[1]], fill=_hex(GOLD) + (255,), width=int(8 * scale), joint="curve")
    for x, y in bp:
        r = 4 * scale
        d.ellipse([x - r, y - r, x + r, y + r], fill=_hex(GOLD) + (255,))
    # W (금 그라데이션)
    wl = Image.new("L", (W, H), 0)
    stroke_line(ImageDraw.Draw(wl), W_PTS, W_STROKE, 255)
    img.paste(grad(GOLD_HI, GOLD_LO, 98 - 12, 178 + 12), (0, 0), wl)
    d = ImageDraw.Draw(img)
    cream = _hex(CREAM) + (255,)
    c, r, a0, a1 = Q_ARC
    stroke_line(d, _arc_samples(c, r, a0, a1) + [Q_TAIL], Q_STROKE, cream)
    x, y, rr = Q_DOT
    d.ellipse([(x - rr) * scale, (y - rr) * scale, (x + rr) * scale, (y + rr) * scale], fill=cream)
    if with_word:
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
    return img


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
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        print("Pillow 없음: PNG/TGA/ICO 는 건너뜀 (pip install Pillow)")
        return 0
    R = Image.LANCZOS
    big = _render(Image, ImageDraw, (256, 256), 4 * 2, False)           # 2048
    icon512 = big.resize((512, 512), R)
    icon512.save(BRAND / "wask-icon-512.png")
    logo = _render(Image, ImageDraw, (790, 256), 4 * 2, True).resize((1580, 512), R)
    logo.save(BRAND / "wask-logo.png")
    MEDIA.mkdir(parents=True, exist_ok=True)
    # 작은 크기는 512 에서 한 번 더 줄이는 대신 큰 원본에서 직접 축소
    write_tga(big.resize((64, 64), R), MEDIA / "wask-icon.tga")
    write_tga(big.resize((128, 128), R), MEDIA / "wask-icon-128.tga")
    ico = write_ico_bytes(ico_images(big))
    (BRAND / "wask.ico").write_bytes(ico)
    (DASH / "wask.ico").write_bytes(ico)
    print("png/tga/ico: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
