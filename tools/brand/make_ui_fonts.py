"""대시보드 폰트 자체 호스팅: Wanted Sans(OFL) 공식 릴리스를 받아 한글(KS X 1001)+라틴만 서브셋한 woff2 를 만든다.

    python -X utf8 tools/brand/make_ui_fonts.py          # fonttools, brotli 필요(pip install fonttools brotli)

출처(npm 패키지 wanted-sans 1.0.3, 공식 릴리스 미러 jsdelivr). 내려받는 요청에 개인정보는 없다.
산출물: tools/wowf_ask/dashboard/assets/fonts/WantedSans-{Regular,Bold,ExtraBold}.subset.woff2, OFL.txt
"""
import hashlib
import urllib.request
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont

BASE = "https://cdn.jsdelivr.net/npm/wanted-sans@1.0.3/fonts/"
OUT = Path(__file__).resolve().parents[1] / "wowf_ask" / "dashboard" / "assets" / "fonts"
WEIGHTS = ["Regular", "Bold", "ExtraBold"]


def charset() -> list[int]:
    cps = set(range(0x20, 0x7F)) | set(range(0xA0, 0x100)) | set(range(0x2000, 0x2070)) | {0x20A9, 0x2190, 0x2191, 0x2192, 0x2193}
    cps |= set(range(0x3131, 0x318F))             # 호환 자모
    for hi in list(range(0xA1, 0xAD)) + list(range(0xB0, 0xC9)):  # KS X 1001 기호 + 한글 2350자
        for lo in range(0xA1, 0xFF):
            try:
                cps.add(ord(bytes([hi, lo]).decode("euc-kr")))
            except UnicodeDecodeError:
                pass
    return sorted(cps)


def fetch(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=60) as r:
        return r.read()


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "OFL.txt").write_bytes(fetch(BASE + "OFL.txt"))
    cps = charset()
    for w in WEIGHTS:
        src = fetch(f"{BASE}otf/WantedSans-{w}.otf")
        print(w, "source sha256", hashlib.sha256(src).hexdigest())
        tmp = OUT / f"_{w}.otf"
        tmp.write_bytes(src)
        opts = subset.Options()
        opts.flavor = "woff2"
        opts.layout_features = ["kern", "liga", "tnum", "pnum", "ccmp", "locl", "mark", "mkmk"]
        opts.name_IDs = [0, 1, 2, 3, 4, 5, 6, 13, 14]  # 저작권·라이선스 이름은 유지
        opts.notdef_outline = True
        font = TTFont(str(tmp))
        sub = subset.Subsetter(opts)
        sub.populate(unicodes=cps)
        sub.subset(font)
        dst = OUT / f"WantedSans-{w}.subset.woff2"
        font.flavor = "woff2"
        font.save(str(dst))
        tmp.unlink()
        print(" ->", dst.name, dst.stat().st_size, "bytes sha256", hashlib.sha256(dst.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
