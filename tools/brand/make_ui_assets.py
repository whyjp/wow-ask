"""대시보드 UI 에셋 생성기 (재현 가능, 외부 이미지·폰트 없음).

    python -X utf8 tools/brand/make_ui_assets.py

산출물: css/assets/*.svg (와스크 CSS 원천, docs/35. 대시보드는 서버가 이 폴더를 서빙하고 랜딩은 tools/build_site.py 가 site/css/ 로 옮긴다)
- 모서리 장식(corner-*.svg), 금색 구분선(divider.svg)
- 가죽/양피지 질감 타일(tex-leather.svg, tex-parchment.svg): SVG feTurbulence, 반투명이라 어떤 바탕색 위에도 얹힌다
- 도트(픽셀) 아이콘(ic-*.svg): 12x12 격자를 rect 로 찍은 단색 마스크. CSS mask-image + currentColor 로 색을 입힌다
모두 직접 그린 도형이며 Blizzard 의 텍스처·로고·폰트를 쓰지 않는다. 팔레트는 docs/brand.md 의 UI 팔레트 절.
"""
from pathlib import Path

OUT = Path(__file__).resolve().parents[2] / "css" / "assets"
NS = 'xmlns="http://www.w3.org/2000/svg"'

GOLD_HI, GOLD, GOLD_LO = "#f6d77f", "#e0b043", "#b9852a"   # docs/brand.md


def write(name: str, body: str) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / name).write_text(body.strip() + "\n", encoding="utf-8", newline="\n")


# ------------------------------------------------------------------ 모서리 장식
def corner(flip_x: bool, flip_y: bool) -> str:
    """16x16, 왼쪽 위 기준: ㄱ자 금속 브래킷 + 다이아 장식. 반전으로 네 모서리를 만든다."""
    sx, sy = (-1 if flip_x else 1), (-1 if flip_y else 1)
    tx, ty = (16 if flip_x else 0), (16 if flip_y else 0)
    return f"""<svg {NS} width="16" height="16" viewBox="0 0 16 16">
<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{GOLD_HI}"/><stop offset="1" stop-color="{GOLD_LO}"/></linearGradient></defs>
<g transform="translate({tx} {ty}) scale({sx} {sy})" shape-rendering="crispEdges">
<path d="M0 0h12v2H2v10H0z" fill="#000" opacity=".65"/>
<path d="M0 0h11v1H1v10H0z" fill="url(#g)"/>
<path d="M2 2h6v1H3v5H2z" fill="{GOLD_LO}"/>
<path d="M4 4h3v3H4z" fill="url(#g)"/>
<path d="M5 5h1v1H5z" fill="#3a2a14"/>
<path d="M11 0h2v1h-2zM0 11h1v2H0z" fill="{GOLD_HI}"/>
</g></svg>"""


# ------------------------------------------------------------------ 금색 구분선
DIVIDER = f"""<svg {NS} width="640" height="14" viewBox="0 0 640 14" preserveAspectRatio="xMidYMid meet">
<defs>
<linearGradient id="l" x1="0" x2="1"><stop offset="0" stop-color="{GOLD}" stop-opacity="0"/><stop offset=".18" stop-color="{GOLD}"/><stop offset=".5" stop-color="{GOLD_HI}"/><stop offset=".82" stop-color="{GOLD}"/><stop offset="1" stop-color="{GOLD}" stop-opacity="0"/></linearGradient>
<linearGradient id="d" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{GOLD_HI}"/><stop offset="1" stop-color="{GOLD_LO}"/></linearGradient>
</defs>
<g shape-rendering="crispEdges">
<rect x="0" y="6" width="640" height="1" fill="url(#l)"/>
<rect x="0" y="8" width="640" height="1" fill="url(#l)" opacity=".4"/>
<rect x="296" y="5" width="48" height="4" fill="#000" opacity=".55"/>
<path d="M320 0l7 7-7 7-7-7z" fill="url(#d)"/>
<path d="M320 3l4 4-4 4-4-4z" fill="#2a1d0a"/>
<path d="M320 5l2 2-2 2-2-2z" fill="{GOLD_HI}"/>
<path d="M300 6h8v2h-8zM332 6h8v2h-8z" fill="{GOLD_HI}"/>
</g></svg>"""


# ------------------------------------------------------------------ 질감 (반투명 타일)
LEATHER = f"""<svg {NS} width="192" height="192" viewBox="0 0 192 192">
<filter id="n" x="0" y="0" width="100%" height="100%">
<feTurbulence type="fractalNoise" baseFrequency=".85" numOctaves="3" seed="11" stitchTiles="stitch" result="t"/>
<feColorMatrix in="t" type="matrix" values="0 0 0 0 .86  0 0 0 0 .72  0 0 0 0 .5  0 0 0 1.1 -.5"/>
</filter>
<filter id="m" x="0" y="0" width="100%" height="100%">
<feTurbulence type="fractalNoise" baseFrequency=".035 .05" numOctaves="2" seed="4" stitchTiles="stitch" result="t"/>
<feColorMatrix in="t" type="matrix" values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 1.3 -.5"/>
</filter>
<rect width="192" height="192" filter="url(#m)" opacity=".55"/>
<rect width="192" height="192" filter="url(#n)" opacity=".16"/>
</svg>"""

PARCHMENT = f"""<svg {NS} width="256" height="256" viewBox="0 0 256 256">
<filter id="f" x="0" y="0" width="100%" height="100%">
<feTurbulence type="fractalNoise" baseFrequency=".9" numOctaves="3" seed="23" stitchTiles="stitch" result="t"/>
<feColorMatrix in="t" type="matrix" values="0 0 0 0 .35  0 0 0 0 .24  0 0 0 0 .1  0 0 0 1.2 -.5"/>
</filter>
<filter id="b" x="0" y="0" width="100%" height="100%">
<feTurbulence type="fractalNoise" baseFrequency=".012 .018" numOctaves="3" seed="9" stitchTiles="stitch" result="t"/>
<feColorMatrix in="t" type="matrix" values="0 0 0 0 .5  0 0 0 0 .33  0 0 0 0 .12  0 0 0 1.4 -.55"/>
</filter>
<rect width="256" height="256" filter="url(#b)" opacity=".3"/>
<rect width="256" height="256" filter="url(#f)" opacity=".28"/>
</svg>"""


# ------------------------------------------------------------------ 도트 아이콘 (12x12)
ICONS = {
    # 탭
    "ic-dash": """
.##########.
.#........#.
.#.##..##.#.
.#.##..##.#.
.#........#.
.#.##..##.#.
.#.##..##.#.
.#........#.
..#......#..
...#....#...
....####....
............""",
    "ic-report": """
..########..
.##......##.
.#.######.#.
.#........#.
.#.######.#.
.#........#.
.#.######.#.
.#........#.
.#.####...#.
.##......##.
..########..
............""",
    "ic-console": """
############
#..........#
#.#........#
#..#.......#
#...#......#
#..#.......#
#.#...####.#
#..........#
############
............
............
............""",
    "ic-queries": """
............
.####..####.
#...#.#...##
#.#.#.#.#.##
#...#.#...##
#.#.#.#.#.##
#...#.#...##
#.#.#.#.#.##
#...#.#...##
.####..####.
............
............""",
    "ic-stats": """
............
..........#.
..........#.
.....##...#.
.....##...#.
.##..##...#.
.##..##.###.
.##..##.###.
############
............
............
............""",
    "ic-memory": """
....####....
...#.##.#...
..#..##..#..
.#...##...#.
############
.#...##...#.
..#..##..#..
...#.##.#...
....####....
............
............
............""",
    # 상태
    "ic-check": """
............
..........#.
.........##.
........##..
#......##...
##....##....
.##..##.....
..####......
...##.......
............
............
............""",
    "ic-cross": """
............
.##......##.
..##....##..
...##..##...
....####....
.....##.....
....####....
...##..##...
..##....##..
.##......##.
............
............""",
    "ic-hourglass": """
.##########.
.##########.
..#......#..
...#....#...
....#..#....
.....##.....
....#..#....
...#.##.#...
..#.####.#..
.##########.
.##########.
............""",
    "ic-warn": """
.....##.....
....####....
....#..#....
...##..##...
...#.##.#...
..##.##.##..
..#..##..#..
.##......##.
.#...##...#.
.##########.
............
............""",
    "ic-dot": """
............
............
............
............
...######...
...######...
...######...
...######...
............
............
............
............""",
    "ic-chev": """
............
...##.......
....##......
.....##.....
......##....
.....##.....
....##......
...##.......
............
............
............
............""",
    "ic-pin": """
....####....
...######...
..###..###..
..##....##..
..###..###..
...######...
....####....
.....##.....
.....##.....
......#.....
............
............""",
}


def icon_svg(rows: list[str]) -> str:
    rects = []
    for y, row in enumerate(rows):
        x = 0
        while x < len(row):
            if row[x] == "#":
                x0 = x
                while x < len(row) and row[x] == "#":
                    x += 1
                rects.append(f'<rect x="{x0}" y="{y}" width="{x - x0}" height="1"/>')
            else:
                x += 1
    return (f'<svg {NS} width="12" height="12" viewBox="0 0 12 12" shape-rendering="crispEdges">'
            f'<g fill="#000">{"".join(rects)}</g></svg>')


def main() -> None:
    for fx, fy, n in ((0, 0, "tl"), (1, 0, "tr"), (0, 1, "bl"), (1, 1, "br")):
        write(f"corner-{n}.svg", corner(bool(fx), bool(fy)))
    write("divider.svg", DIVIDER)
    write("tex-leather.svg", LEATHER)
    write("tex-parchment.svg", PARCHMENT)
    for name, art in ICONS.items():
        rows = [r for r in art.strip("\n").split("\n")]
        rows += ["." * 12] * (12 - len(rows))
        assert len(rows) == 12 and all(len(r) == 12 for r in rows), name
        write(f"{name}.svg", icon_svg(rows))
    print(f"wrote {len(list(OUT.glob('*.svg')))} files to {OUT}")


if __name__ == "__main__":
    main()
