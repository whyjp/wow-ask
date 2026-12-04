"""인게임 설정 > 라이선스 탭의 항목 데이터(dev/WowfAsk/Core/LicenseData.lua) 생성과 검사.

    python -X utf8 tools/gen_addon_licenses.py            # LicenseData.lua 를 다시 쓴다
    python -X utf8 tools/gen_addon_licenses.py --check    # 쓰지 않고 검증 + 커밋된 파일이 최신인지만 확인(다르면 종료 코드 1)

입력은 tools/addon_licenses.json(인게임에 맞춰 줄인 문구)이고 사실의 근거는 NOTICE.md 다.
JSON 항목마다 section(NOTICE.md 의 `##` 제목, 머리말은 "머리말")과 terms(그 절의 한 줄 안에 그대로 있어야 하는 문구)를 적어 두고,
라이선스는 licenseLine(그 절의 `- 라이선스:` 줄, 요약 표의 해당 행, 머리말 줄 중 한 줄 안에 있어야 하는 문구)으로 따로 묶는다.
표시용 license 값의 라이선스 이름(MIT, GPL-3.0, All Rights Reserved, OFL)은 licenseLine 에 같은 이름이 있어야 한다.
NOTICE.md 의 사실이 바뀌면 이 검사가 실패해 인게임 문구를 다시 맞추게 한다. NOTICE.md 전체의 해시에는 묶지 않는다(문서를 고칠 때마다 깨지지 않게).
data/ 는 gitignore 대상이라 JSON 은 tools/ 에 둔다.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "tools" / "addon_licenses.json"
NOTICE = ROOT / "NOTICE.md"
OUT = ROOT / "dev" / "WowfAsk" / "Core" / "LicenseData.lua"

PREAMBLE = "머리말"
META_SECTIONS = {"요약", "한계"}   # 요약은 항목 전체의 표, 한계는 footer 가 맡는다
REQUIRED_IDS = ("wask", "wanted-sans", "questie", "wago", "leatrix", "godjohnson")
FIELDS = ("id", "name", "use", "license", "cond", "src", "tip", "section")

# 글자 폭 예산(em). 한글 등 비 ASCII 1.0em, ASCII 0.55em(시험 mock 과 같은 모델). 줄 폭: 516px(PW 540 - 24).
# 이름은 글자 크기 16 에서 앞쪽 272px, 라이선스는 13 에서 오른쪽 182px, use/cond 는 13 에서 한 줄 516px, 출처 칸은 13 에서 470px.
BUDGET = {"name": 17.0, "license": 14.0, "use": 38.0, "cond": 38.0, "src": 34.0}
MAX_TIP = 420
MAX_FOOTER_EM = 38.0
MAX_NOTE_EM = 76.0   # 안내문은 두 줄까지


def em(s: str) -> float:
    return sum(0.55 if ord(c) < 128 else 1.0 for c in s)


def sections(text: str) -> dict[str, str]:
    """NOTICE.md 를 `## 제목` 단위로 쪼갠다. 머리말(첫 `##` 앞)은 PREAMBLE 키."""
    out: dict[str, list[str]] = {PREAMBLE: []}
    cur = PREAMBLE
    for line in text.splitlines():
        m = re.match(r"^## (.+?)\s*$", line)
        if m:
            cur = m.group(1)
            out.setdefault(cur, [])
        else:
            out[cur].append(line)
    return {k: "\n".join(v) for k, v in out.items()}


_LIC_TOKENS = (("GPL3", r"GPL-?v?3(?:\.0)?"), ("GPL2", r"GPL-?v?2(?:\.0)?"), ("MIT", r"\bMIT\b"), ("ARR", r"All Rights Reserved"), ("OFL", r"\bOFL\b|Open Font License"),
               ("CC", r"CC0|CC BY"), ("Apache", r"Apache"), ("BSD", r"\bBSD\b"))


def license_tokens(s: str) -> set[str]:
    """라이선스 이름을 비교용 표기로 줄인다(GPL-3.0 = GPLv3, OFL = Open Font License)."""
    return {name for name, rx in _LIC_TOKENS if re.search(rx, s)}


def license_lines(secs: dict[str, str], section: str, row: str | None) -> list[str]:
    """항목의 라이선스를 적은 NOTICE 줄들: 그 절의 `- 라이선스:` 줄, 요약 표에서 첫 칸에 row 가 있는 행, 머리말 절이면 머리말 전체 줄."""
    out: list[str] = []
    body = secs.get(section, "")
    for ln in body.splitlines():
        if ln.startswith("- 라이선스:") or section == PREAMBLE:
            out.append(ln)
    if row:
        for ln in secs.get("요약", "").splitlines():
            cells = ln.split("|")
            if ln.startswith("|") and len(cells) > 2 and row in cells[1]:
                out.append(ln)
    return out


def validate(data: dict, notice_text: str, root: Path = ROOT) -> list[str]:
    errs: list[str] = []
    secs = sections(notice_text)
    entries = data.get("entries")
    if data.get("schema") != 1:
        errs.append("schema 는 1")
    if not isinstance(entries, list) or not entries:
        return errs + ["entries 가 비었다"]

    def bad_text(where: str, s: object) -> None:
        if not isinstance(s, str) or not s.strip():
            errs.append(f"{where}: 비어 있거나 문자열이 아니다")
            return
        if "|" in s:
            errs.append(f"{where}: '|' 는 게임 글자 이스케이프라 쓰지 않는다")
        if "--" in s:
            errs.append(f"{where}: '--' 는 쓰지 않는다(Lua 주석과 시험 정규식)")
        if any(ord(c) < 32 for c in s):
            errs.append(f"{where}: 제어 문자 금지")

    ids = [e.get("id") for e in entries]
    if len(set(ids)) != len(ids):
        errs.append("id 가 겹친다")
    for need in REQUIRED_IDS:
        if need not in ids:
            errs.append(f"필수 항목 없음: {need}")
    covered = set()
    for e in entries:
        eid = e.get("id", "?")
        for f in FIELDS:
            bad_text(f"{eid}.{f}", e.get(f))
        for f, lim in BUDGET.items():
            v = e.get(f)
            if isinstance(v, str) and em(v) > lim:
                errs.append(f"{eid}.{f}: 폭 {em(v):.1f}em > {lim}em ({v})")
        if isinstance(e.get("tip"), str) and len(e["tip"]) > MAX_TIP:
            errs.append(f"{eid}.tip: {len(e['tip'])}자 > {MAX_TIP}")
        sec = e.get("section")
        body = secs.get(sec) if isinstance(sec, str) else None
        if body is None:
            errs.append(f"{eid}: NOTICE.md 에 절이 없다: {sec}")
        else:
            covered.add(sec)
            lines = body.splitlines()
            for t in e.get("terms") or []:
                if not any(t in ln for ln in lines):   # 절 안의 다른 줄(라이선스 전문 등)에 우연히 있어도 한 줄 안에서만 인정
                    errs.append(f"{eid}: 절 '{sec}' 의 한 줄 안에 문구가 없다: {t}")
            if not e.get("terms"):
                errs.append(f"{eid}: terms 가 비었다")
            ll = e.get("licenseLine")
            if not isinstance(ll, str) or not ll:
                errs.append(f"{eid}: licenseLine 이 없다")
            else:
                cand = license_lines(secs, sec, e.get("row"))
                if not any(ll in ln for ln in cand):
                    errs.append(f"{eid}: 라이선스 줄이 NOTICE.md 에 없다(절 '{sec}' 의 `- 라이선스:` 줄 또는 요약 표 행 '{e.get('row')}'): {ll}")
                disp = license_tokens(str(e.get("license", "")))
                if not disp <= license_tokens(ll):
                    errs.append(f"{eid}: 표시 라이선스 {e.get('license')} 의 이름 {sorted(disp - license_tokens(ll))} 이 NOTICE 줄에 없다")
            if e.get("check") and not any(m in body for m in ("[미검증]", "미확인", "[추정]")):
                errs.append(f"{eid}: check 항목인데 NOTICE.md 절 '{sec}' 에 [미검증]/미확인/[추정] 단서가 없다")
        src = e.get("src", "")
        if isinstance(src, str) and src.startswith("http") and src not in notice_text:
            errs.append(f"{eid}: 출처 URL 이 NOTICE.md 에 없다: {src}")
        for p in e.get("files") or []:
            if not (root / p).is_file():
                errs.append(f"{eid}: 파일이 없다: {p}")
        needs_check = bool(e.get("check"))
        if needs_check != ("확인 필요" in str(e.get("cond", ""))):
            errs.append(f"{eid}: check 와 cond 의 '확인 필요' 가 맞지 않는다")
    for h in secs:
        if h != PREAMBLE and h not in META_SECTIONS and h not in covered:
            errs.append(f"NOTICE.md 절에 대응 항목이 없다: {h}")
    # 인게임 문구에 쓰지 않는 NOTICE 표기가 새어 들어가지 않게
    for e in entries:
        for f in ("name", "use", "license", "cond", "tip"):
            v = str(e.get(f, ""))
            for w in ("[미검증]", "[추정]", "[관찰]", "칩"):
                if w in v:
                    errs.append(f"{e.get('id')}.{f}: 사용자 문구에 '{w}' 금지")
    if "leatrix" in ids:
        leat = entries[ids.index("leatrix")]
        if not leat.get("check") or "All Rights Reserved" not in leat.get("license", ""):
            errs.append("leatrix 는 All Rights Reserved 와 확인 필요 표기를 유지한다")
    for k, lim in (("footer", MAX_FOOTER_EM), ("listNote", MAX_NOTE_EM)):
        v = data.get(k)
        bad_text(k, v)
        if isinstance(v, str) and em(v) > lim:
            errs.append(f"{k}: 폭 {em(v):.1f}em > {lim}em")
    fs = data.get("footerSection")
    if fs not in secs or any(t not in secs[fs] for t in data.get("footerTerms") or [None]):
        errs.append(f"footer 근거 절/문구가 NOTICE.md 에 없다: {fs}")
    return errs


def lua_str(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def split_files(files: list[str]) -> tuple[list[str], list[str]]:
    """전문 파일을 (설치한 AddOns 폴더 안 경로, 저장소 경로)로 나눈다. dev/WowfAsk/ 와 dev/WowfAskData/ 는 AddOns 폴더에 연결되므로 dev/ 를 뗀 경로로 보이고, 나머지(docs/, tools/, NOTICE.md, LICENSE)는 게임 폴더에 없다."""
    inst, repo = [], []
    for f in files:
        if f.startswith("dev/WowfAsk/") or f.startswith("dev/WowfAskData/"):
            inst.append(f[len("dev/"):])
        else:
            repo.append(f)
    return inst, repo


def render(data: dict) -> str:
    lines = [
        "-- WowfAsk Core/LicenseData: 설정 > 라이선스 탭의 항목 목록. 생성 파일이라 직접 고치지 않는다.",
        "-- files 는 설치한 AddOns 폴더 안 경로, repo 는 저장소에만 있는 경로. 원본 tools/addon_licenses.json, 사실의 근거 NOTICE.md. 다시 만들기: python -X utf8 tools/gen_addon_licenses.py (검사: --check). UI 는 UI/License.lua.",
        "local A = WowfAsk",
        "",
        f"A.LICENSE_NOTE = {lua_str(data['listNote'])}",
        f"A.LICENSE_FOOTER = {lua_str(data['footer'])}",
        "A.LICENSES = {",
    ]
    for e in data["entries"]:
        inst, repo = split_files(e.get("files") or [])
        lines.append(
            "  { id = %s, name = %s, use = %s, license = %s, cond = %s, src = %s, tip = %s, files = { %s }, repo = { %s }, check = %s },"
            % (lua_str(e["id"]), lua_str(e["name"]), lua_str(e["use"]), lua_str(e["license"]), lua_str(e["cond"]), lua_str(e["src"]),
               lua_str(e["tip"]), ", ".join(lua_str(f) for f in inst), ", ".join(lua_str(f) for f in repo), "true" if e.get("check") else "false"))
    lines.append("}")
    return "\n".join(lines) + "\n"


def load() -> dict:
    return json.loads(SRC.read_text(encoding="utf-8"))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="검증하고 커밋된 LicenseData.lua 가 최신인지만 본다")
    ap.add_argument("--notice", type=Path, default=NOTICE, help="대조할 NOTICE.md (시험이 고친 사본으로 검사할 때)")
    args = ap.parse_args()
    data = load()
    errs = validate(data, args.notice.read_text(encoding="utf-8"))
    for e in errs:
        print("FAIL", e)
    if errs:
        return 1
    text = render(data)
    n = len(data["entries"])
    if args.check:
        have = OUT.read_bytes().decode("utf-8") if OUT.is_file() else None
        if have != text:
            print("FAIL LicenseData.lua 이 최신이 아니다: python -X utf8 tools/gen_addon_licenses.py")
            return 1
        print(f"OK LicenseData.lua 최신 (항목 {n}개)")
        return 0
    OUT.write_bytes(text.encode("utf-8"))   # LF 고정
    print(f"wrote {OUT.relative_to(ROOT)} (항목 {n}개)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
