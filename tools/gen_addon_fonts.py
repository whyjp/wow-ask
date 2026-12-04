"""와스크 인게임 글꼴(Wanted Sans Regular, OFL 1.1) 생성과 검사.

    python -X utf8 tools/gen_addon_fonts.py --src <WantedSans-Regular.otf>   # 변환 + 서브셋, dev/WowfAsk/Fonts 에 쓴다
    python -X utf8 tools/gen_addon_fonts.py --check                          # 저장소에 커밋된 결과만 검사(원본 OTF 불필요)

WoW 클라이언트는 woff2 를 읽지 못하고, CFF 윤곽 .otf 를 읽는지 확인하지 못했다(docs/11 35절).
그래서 원본 OTF 를 서브셋한 뒤 TrueType 윤곽(.ttf, sfnt 0x00010000)으로 바꾼다.
원본 OTF 는 저장소에 넣지 않는다. 원본 sha256 은 NOTICE.md 와 같은 값이어야 하며 다르면 중단한다.
애드온 코드는 글꼴 굵기를 쓰지 않으므로(SetFont flags "" 고정) Regular 하나만 만든다.
필요: fonttools (pip install fonttools)
"""
from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "dev" / "WowfAsk" / "Fonts"
OFL_DEFAULT = ROOT / "tools" / "wowf_ask" / "dashboard" / "assets" / "fonts" / "OFL.txt"
TTF_NAME = "WantedSans-Regular.ttf"
OFL_NAME = "OFL.txt"
NOTICE_NAME = "NOTICE.txt"

# NOTICE.md(저장소 루트)에 기록된 원본 해시. 다른 파일이면 중단한다.
SRC_SHA256 = "1944767d948318570793eda00986d463e07017d9dcc7cef3bd7e77fe032fd2fb"
MAX_BYTES = 3 * 1024 * 1024
MAX_LINE_EM = 1.4   # hhea ascent + descent + lineGap 상한(em 비율). 게임 글꼴 줄 높이 비교용 상한

# 글자 범위(원본에 없는 코드 포인트는 건너뛴다). 한글 음절은 전부 있어야 한다.
HANGUL = range(0xAC00, 0xD7A4)
RANGES = [
    range(0x0020, 0x007F),   # ASCII
    range(0x00A0, 0x0100),   # Latin-1
    range(0x0100, 0x0250),   # 라틴 확장 A, B
    range(0x0250, 0x0370),   # IPA, 수정 문자, 결합 부호
    range(0x1D00, 0x1DC0),   # 음성 확장
    range(0x1E00, 0x1F00),   # 라틴 확장 추가
    range(0x2000, 0x2070),   # 일반 문장부호
    range(0x2070, 0x20A0),   # 위·아래 첨자
    range(0x20A0, 0x20D0),   # 통화 기호(원, 유로)
    range(0x20D0, 0x2100),   # 기호용 결합 부호
    range(0x2100, 0x2190),   # 문자형 기호(™, ℃), 분수
    range(0x2190, 0x2200),   # 화살표
    range(0x2200, 0x2300),   # 수학 기호
    range(0x2460, 0x2500),   # 원 숫자(① ❶ 등)
    range(0x25A0, 0x2600),   # 도형
    range(0x2600, 0x27C0),   # 기타 기호, 딩뱃(★ ☆ ♥ ⚠ ✓ ✗)
    range(0x2C60, 0x2C80),   # 라틴 확장 C
    range(0x2E00, 0x2E80),   # 보조 문장부호
    range(0x3000, 0x3040),   # CJK 기호
    range(0x3130, 0x3190),   # 한글 호환 자모
    range(0x3200, 0x3300),   # 괄호·원 한글/CJK
    HANGUL,
    range(0xFB00, 0xFB50),   # 라틴 합자
    range(0xFF00, 0xFFF0),   # 전각
    [0x20A9],                # 원 기호
]


# 응답 본문에 자주 나올 만한 기호(원본에 있는 것). 없으면 --check 가 실패한다.
SAMPLE_SYMBOLS = "★☆♥⚠✓✗①❶™€℃°±×÷≈≠→←↑↓●○■□·…“”‘’"


def wanted_codepoints() -> list[int]:
    out: set[int] = set()
    for r in RANGES:
        out.update(r)
    return sorted(out)


def sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def contour_count(glyphset, name: str) -> int:
    from fontTools.pens.recordingPen import RecordingPen
    pen = RecordingPen()
    glyphset[name].draw(pen)
    return sum(1 for op, _ in pen.value if op in ("closePath", "endPath"))


def _to_truetype(font, max_err: float = 1.0) -> None:
    """CFF(3차) -> glyf(2차). fontTools Snippets/otf2ttf.py 와 같은 절차."""
    from fontTools.pens.cu2quPen import Cu2QuPen
    from fontTools.pens.ttGlyphPen import TTGlyphPen
    from fontTools.ttLib import newTable

    order = font.getGlyphOrder()
    gs = font.getGlyphSet()
    quad = {}
    for name in order:
        tt = TTGlyphPen(gs)
        gs[name].draw(Cu2QuPen(tt, max_err, reverse_direction=True))
        quad[name] = tt.glyph()
    font["loca"] = newTable("loca")
    font["glyf"] = glyf = newTable("glyf")
    glyf.glyphOrder = order
    glyf.glyphs = quad
    del font["CFF "]
    if "VORG" in font:
        del font["VORG"]
    glyf.compile(font)
    hmtx = font["hmtx"]
    for name in order:
        g = glyf[name]
        g.recalcBounds(glyf)
        adv = hmtx[name][0]
        hmtx[name] = (adv, getattr(g, "xMin", 0) if g.numberOfContours else 0)
    maxp = font["maxp"] = newTable("maxp")
    maxp.tableVersion = 0x00010000
    maxp.maxZones = 1
    maxp.maxTwilightPoints = 0
    maxp.maxStorage = 0
    maxp.maxFunctionDefs = 0
    maxp.maxInstructionDefs = 0
    maxp.maxStackElements = 0
    maxp.maxSizeOfInstructions = 0
    maxp.maxComponentElements = max((len(getattr(g, "components", ())) for g in quad.values()), default=0)
    post = font["post"]
    post.formatType = 3.0   # 글리프 이름 없음(서브셋 뒤 이름은 의미가 없다)
    post.extraNames = []
    post.mapping = {}
    font.sfntVersion = "\000\001\000\000"


def build(src: Path, ofl: Path, out: Path) -> dict:
    from fontTools import version as ft_version
    from fontTools import subset
    from fontTools.ttLib import TTFont

    raw = src.read_bytes()
    if sha256(raw) != SRC_SHA256:
        raise SystemExit(f"원본 sha256 이 NOTICE.md 와 다르다: {sha256(raw)}")
    ofl_bytes = ofl.read_bytes()
    if not ofl_bytes.startswith(b"Copyright 2024 The Wanted Sans Project Authors"):
        raise SystemExit(f"OFL 파일이 Wanted Sans 의 것이 아니다: {ofl}")

    font = TTFont(str(src), recalcTimestamp=False)
    cmap = font.getBestCmap()
    missing_hangul = [c for c in HANGUL if c not in cmap]
    if missing_hangul:
        raise SystemExit(f"원본에 한글 음절 {len(missing_hangul)}자가 없다")
    want = [c for c in wanted_codepoints() if c in cmap]

    opts = subset.Options()
    opts.layout_features = []        # WoW 는 GSUB/GPOS 를 쓰지 않는다
    opts.hinting = False
    opts.glyph_names = False
    opts.notdef_outline = True
    opts.name_IDs = [0, 1, 2, 3, 4, 5, 6, 13, 14]   # 저작권·라이선스 문구 유지
    opts.drop_tables += ["DSIG"]
    sub = subset.Subsetter(opts)
    sub.populate(unicodes=want)
    sub.subset(font)
    for t in ("GSUB", "GPOS", "GDEF"):
        if t in font:
            del font[t]

    src_gs = font.getGlyphSet()
    src_info = {n: (contour_count(src_gs, n), font["hmtx"][n][0]) for n in font.getGlyphOrder()}
    _to_truetype(font)

    out.mkdir(parents=True, exist_ok=True)
    ttf = out / TTF_NAME
    font.save(str(ttf))

    # 변환에서 빠진 것이 없는지: 글리프 수, 윤곽 수, 폭, cmap
    chk = TTFont(str(ttf), recalcTimestamp=False)
    glyf = chk["glyf"]
    errors = []
    if set(src_info) != set(chk.getGlyphOrder()) and len(src_info) != len(chk.getGlyphOrder()):
        errors.append(f"글리프 수 불일치 {len(src_info)} != {len(chk.getGlyphOrder())}")
    for (name, (n_src, adv)), new in zip(src_info.items(), chk.getGlyphOrder()):
        if glyf[new].numberOfContours != n_src:
            errors.append(f"윤곽 수 불일치 {name}: {n_src} -> {glyf[new].numberOfContours}")
        if chk["hmtx"][new][0] != adv:
            errors.append(f"폭 불일치 {name}")
    cm2 = chk.getBestCmap()
    errors += [f"cmap 에서 빠짐 U+{c:04X}" for c in want if c not in cm2]
    if errors:
        raise SystemExit("변환 검증 실패:\n" + "\n".join(errors[:20]))

    (out / OFL_NAME).write_bytes(ofl_bytes)
    h = chk["hhea"]
    upm = chk["head"].unitsPerEm
    notice = "\n".join([
        "와스크 인게임 글꼴: Wanted Sans Regular (TrueType 변환, 서브셋)",
        "",
        "저작권: Copyright 2024 The Wanted Sans Project Authors (https://github.com/wanteddev/wanted-sans)",
        "라이선스: SIL Open Font License 1.1. 전문은 같은 폴더의 OFL.txt. Reserved Font Name 지정 없음.",
        f"글꼴 name 표의 저작권 문구(원본 그대로): {chk['name'].getDebugName(0)}",
        "출처: npm 패키지 wanted-sans 1.0.3, otf/WantedSans-Regular.otf (저장소에는 넣지 않았다)",
        f"원본 sha256: {SRC_SHA256}",
        "",
        "변경 내용(OFL 의 파생본 표시): 필요한 글자만 남긴 서브셋, CFF 3차 윤곽을 TrueType 2차 윤곽으로 변환(fontTools cu2qu, 최대 오차 1 단위),",
        "  힌팅과 OpenType 레이아웃 표(GSUB, GPOS, GDEF) 제거, 글리프 이름 제거(post 3.0). 글리프 모양, 폭, 이름·라이선스 문구는 유지했다.",
        f"글자: ASCII, Latin-1, 라틴 확장, 위·아래 첨자, 통화·문자형 기호, 화살표, 수학 기호, 원 숫자, 도형, 기타 기호·딩뱃, CJK 기호, 한글 호환 자모, 한글 음절 {len(HANGUL)}자 전부, 전각 (원본에 있는 것만, 총 {len(cm2)}자, 글리프 {len(chk.getGlyphOrder())}개)",
        f"줄 높이(hhea, em={upm}): ascent {h.ascent}, descent {h.descent}, lineGap {h.lineGap}",
        f"결과 {TTF_NAME}: {ttf.stat().st_size} 바이트, sha256 {sha256(ttf.read_bytes())}",
        f"생성: python -X utf8 tools/gen_addon_fonts.py --src <WantedSans-Regular.otf> (fontTools {ft_version})",
        "",
    ])
    (out / NOTICE_NAME).write_text(notice, encoding="utf-8", newline="\n")
    return {"size": ttf.stat().st_size, "chars": len(cm2), "glyphs": len(chk.getGlyphOrder())}


def check(out: Path = OUT_DIR) -> list[str]:
    """커밋된 결과를 검사한다. 오류 문자열 목록(비어 있으면 통과)."""
    from fontTools.ttLib import TTFont

    errors: list[str] = []
    ttf = out / TTF_NAME
    for name in (TTF_NAME, OFL_NAME, NOTICE_NAME):
        if not (out / name).is_file():
            errors.append(f"파일 없음: {out / name}")
    if errors:
        return errors
    data = ttf.read_bytes()
    if len(data) > MAX_BYTES:
        errors.append(f"크기 초과: {len(data)} > {MAX_BYTES}")
    if data[:4] != b"\x00\x01\x00\x00":
        errors.append(f"sfnt 버전이 TrueType 이 아니다: {data[:4]!r}")
    f = TTFont(str(ttf), recalcTimestamp=False)
    if "glyf" not in f or "CFF " in f or "CFF2" in f:
        errors.append("glyf 표가 없거나 CFF 가 남아 있다")
        return errors
    cm = f.getBestCmap()
    gone = [c for c in HANGUL if c not in cm]
    if gone:
        errors.append(f"한글 음절 {len(gone)}자 없음 (예: U+{gone[0]:04X})")
    lost = [c for c in SAMPLE_SYMBOLS if ord(c) not in cm]
    if lost:
        errors.append("기호 누락: " + "".join(lost))
    glyf = f["glyf"]
    empty = [c for c in HANGUL if c in cm and glyf[cm[c]].numberOfContours == 0]
    if empty:
        errors.append(f"윤곽 없는 한글 글리프 {len(empty)}개 (예: U+{empty[0]:04X})")
    for c in range(0x30, 0x3A):
        if c not in cm or glyf[cm[c]].numberOfContours == 0:
            errors.append(f"숫자 U+{c:04X} 없음")
    if f["post"].formatType != 3.0:
        errors.append(f"post 형식이 3.0 이 아니다: {f['post'].formatType}")
    for t in ("GSUB", "GPOS", "GDEF", "DSIG"):
        if t in f:
            errors.append(f"불필요한 표 {t} 가 남아 있다")
    h, upm = f["hhea"], f["head"].unitsPerEm
    line = (h.ascent - h.descent + h.lineGap) / upm
    if not 1.0 <= line <= MAX_LINE_EM:
        errors.append(f"줄 높이 비율이 범위 밖: {line:.3f}")
    names = {n.nameID: n.toUnicode() for n in f["name"].names if n.platformID == 3}
    if "Wanted Sans" not in names.get(1, ""):
        errors.append(f"글꼴 이름이 Wanted Sans 가 아니다: {names.get(1)!r}")
    if "Copyright" not in names.get(0, "") or "Wanted" not in names.get(0, ""):
        errors.append("name 표에 저작권 문구가 없다")
    ofl = (out / OFL_NAME).read_bytes()
    if not ofl.startswith(b"Copyright 2024 The Wanted Sans Project Authors") or b"SIL OPEN FONT LICENSE Version 1.1" not in ofl:
        errors.append("OFL.txt 가 Wanted Sans 의 OFL 1.1 전문이 아니다")
    notice = (out / NOTICE_NAME).read_text(encoding="utf-8")
    if sha256(data) not in notice:
        errors.append("NOTICE.txt 의 결과 sha256 이 현재 TTF 와 다르다(다시 생성 필요)")
    if SRC_SHA256 not in notice:
        errors.append("NOTICE.txt 에 원본 sha256 이 없다")
    return errors


def report(out: Path = OUT_DIR) -> str:
    from fontTools.ttLib import TTFont
    f = TTFont(str(out / TTF_NAME), recalcTimestamp=False)
    h, o, upm = f["hhea"], f["OS/2"], f["head"].unitsPerEm
    return (f"{TTF_NAME}: {(out / TTF_NAME).stat().st_size} bytes, glyphs {len(f.getGlyphOrder())}, cmap {len(f.getBestCmap())}, em {upm}, "
            f"hhea ascent {h.ascent / upm:.3f} descent {h.descent / upm:.3f} lineGap {h.lineGap / upm:.3f}, "
            f"win {o.usWinAscent / upm:.3f}/{o.usWinDescent / upm:.3f}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--src", type=Path, help="원본 WantedSans-Regular.otf")
    ap.add_argument("--ofl", type=Path, default=OFL_DEFAULT, help="OFL 전문(기본: 대시보드 글꼴 폴더의 OFL.txt)")
    ap.add_argument("--out", type=Path, default=OUT_DIR)
    ap.add_argument("--check", action="store_true", help="커밋된 결과만 검사한다")
    args = ap.parse_args()
    if args.check:
        errs = check(args.out)
        for e in errs:
            print("FAIL", e)
        if errs:
            return 1
        print("OK", report(args.out))
        return 0
    if not args.src:
        ap.error("--src 가 필요하다")
    info = build(args.src, args.ofl, args.out)
    print("built", info)
    errs = check(args.out)
    for e in errs:
        print("FAIL", e)
    print(report(args.out))
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
