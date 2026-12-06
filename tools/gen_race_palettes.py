"""종족 색 팔레트를 JSON 으로 내보낸다 (진실 공급원은 dev/WowAsk/Core/Theme.lua).

사용:
    python -X utf8 tools/gen_race_palettes.py            # tools/wowf_ask/themes/race-palettes.json 을 다시 쓴다
    python -X utf8 tools/gen_race_palettes.py --check    # 쓰지 않고, 파일이 Lua 표와 같은지만 확인(다르면 종료 코드 1)

Lua 표를 lupa(Lua 5.1)로 읽어 진영 기본 팔레트 2개와 종족별 팔레트를 만들고, 웹 CSS 토큰 매핑과 대비비 결과를 함께 담는다.
게임 클라이언트·다른 파일은 읽지 않는다. 대시보드(웹)가 이 JSON 을 가져다 쓴다.

cssMap 은 "웹이 재사용할 값 표"이지 faction-horde.css 와 1:1 이 아니다: --link, --warn, --ink, --muted, --surface, --surface-2 는 값이 다르고,
--bar/--bar-hi/--bar-lo/--ink-body/--bubble-*/--surface-edge/--hot/--sel/--sel-ink 는 웹에 없는 이름이다(웹은 --top-hi/--top-lo).
웹 이름에 맞추는 일은 후속 대시보드 작업에서 한다.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import lupa.lua51 as lua51

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
THEME_LUA = os.path.join(REPO, "dev", "WowAsk", "Core", "Theme.lua")
OUT = os.path.join(HERE, "wowf_ask", "themes", "race-palettes.json")

SCHEMA = 1
TEXT_MIN = 4.5    # 본문·보조 글자 (WCAG AA)
NATIVE_LABEL = "#ffd100"   # 기본 버튼 글자색(GameFontNormal 금색) [미검증: 클라이언트 글꼴 객체]
UI_MIN = 3.0      # 테두리, 강조 선 같은 비글자 요소

# 대비를 재는 쌍: (이름, 앞(글자/선) 토큰, 바탕 토큰, 기준). 바탕이 반투명이면 아래 compose 규칙으로 합성한다.
# 앞 토큰은 팔레트 토큰, 의미 색(SEMANTIC.text/ui/ref)이나 고정값("btnLabel")도 쓴다.
PAIRS = [
    ("창 글자 / 창 바탕", "text", "bg", TEXT_MIN),
    ("보조 글자 / 창 바탕", "dim", "bg", TEXT_MIN),
    ("링크·알림 글자 / 창 바탕", "link", "bg", TEXT_MIN),
    ("제목 글자 / 제목 줄", "title", "bar", TEXT_MIN),
    ("부제(보조) / 제목 줄", "dim", "bar", TEXT_MIN),
    ("대화 영역 글자 / 대화 영역", "text", "chatBg", TEXT_MIN),
    ("보조 글자 / 대화 영역", "dim", "chatBg", TEXT_MIN),
    ("링크 글자 / 대화 영역", "link", "chatBg", TEXT_MIN),
    ("답 말풍선 본문 / 답 말풍선", "body", "bot", TEXT_MIN),
    ("보조 글자 / 답 말풍선", "dim", "bot", TEXT_MIN),
    ("내 말풍선 글자 / 내 말풍선", "text", "user", TEXT_MIN),
    ("오류 말풍선 본문 / 오류 말풍선", "body", "err", TEXT_MIN),
    ("패널 글자 / 패널", "text", "panelBg", TEXT_MIN),
    ("보조 글자 / 패널", "dim", "panelBg", TEXT_MIN),
    ("선택 항목 글자 / 선택 항목", "selText", "sel", TEXT_MIN),
    ("항목 시각(보조) / 선택 항목", "dim", "sel", TEXT_MIN),
    ("버튼 글자 / 버튼 위(btnHi)", "btnText", "btnHi", TEXT_MIN),
    ("버튼 기본 글자(금색) / 버튼 위(btnHi)", "btnNative", "btnHi", TEXT_MIN),   # 클라이언트가 글자색을 기본으로 되돌려도(Enable/Disable, 마우스 올림) 읽혀야 한다
    ("버튼 기본 글자(금색) / 버튼 아래(btnLo)", "btnNative", "btnLo", TEXT_MIN),
    ("버튼 글자 / 버튼 아래(btnLo)", "btnText", "btnLo", TEXT_MIN),
    ("강조선 / 제목 줄 (비글자)", "accent", "bar", UI_MIN),
    ("본인 말풍선 테두리 / 대화 영역 (비글자)", "userBorder", "chatBg", UI_MIN),
    ("창 테두리 / 창 바탕 (비글자)", "border", "bg", UI_MIN),
    # 의미 색: 답 말풍선 위에서도 읽혀야 한다(종족과 무관한 값이 모든 팔레트의 말풍선 바탕에서 통과하는지)
    ("경고 / 답 말풍선", "warn", "bot", TEXT_MIN),
    ("주의(hot) / 답 말풍선", "hot", "bot", TEXT_MIN),
    ("일부 확인(salvage) / 답 말풍선", "salvage", "bot", TEXT_MIN),
    ("항목 표지 / 답 말풍선", "mark", "bot", TEXT_MIN),
    ("머리말·금(gold) / 답 말풍선", "head", "bot", TEXT_MIN),
    ("은(silver) / 답 말풍선", "silver", "bot", TEXT_MIN),
    ("동(copper) / 답 말풍선", "copper", "bot", TEXT_MIN),
    ("회색(gray) / 답 말풍선", "gray", "bot", TEXT_MIN),
    ("멈춤 줄(stall) / 답 말풍선", "stall", "bot", TEXT_MIN),
    ("참조 기술(s) / 답 말풍선", "ref.s", "bot", TEXT_MIN),
    ("참조 아이템(i) / 답 말풍선", "ref.i", "bot", TEXT_MIN),
    ("참조 퀘스트(q) / 답 말풍선", "ref.q", "bot", TEXT_MIN),
    ("참조 NPC(g) / 답 말풍선", "ref.g", "bot", TEXT_MIN),
    ("참조 지도(m) / 답 말풍선", "ref.m", "bot", TEXT_MIN),
    ("보스 NPC 참조 / 답 말풍선", "ref.boss", "bot", TEXT_MIN),
    ("활성(ok) / 패널", "ok", "panelBg", TEXT_MIN),
]


def hexc(c) -> str:
    return "#%02x%02x%02x" % tuple(int(round(max(0.0, min(1.0, c[i])) * 255)) for i in (1, 2, 3))


def rgb(h: str):
    return tuple(int(h[i:i + 2], 16) / 255 for i in (1, 3, 5))


def lin(v: float) -> float:
    return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4


def lum(h: str) -> float:
    r, g, b = (lin(x) for x in rgb(h))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def ratio(a: str, b: str) -> float:
    la, lb = lum(a), lum(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def over(fg: str, bg: str, alpha: float) -> str:
    """fg(알파 alpha)를 bg 위에 얹은 색."""
    f, b = rgb(fg), rgb(bg)
    return "#%02x%02x%02x" % tuple(int(round((f[i] * alpha + b[i] * (1 - alpha)) * 255)) for i in range(3))


def load_theme():
    lua = lua51.LuaRuntime(unpack_returned_tuples=True)
    ns = lua.table()                      # 애드온 이름 공간: WoW 가 파일마다 `...` 의 두 번째 값으로 주는 표
    with open(THEME_LUA, encoding="utf-8") as fh:
        lua.execute(fh.read(), "WowAsk", ns)
    return lua, ns.Theme


def lua_list(t):
    return [t[i] for i in range(1, len(t) + 1)]


def palette_json(pal) -> dict:
    tokens, alpha, flags = {}, {}, {}
    for k in sorted(pal.keys()):
        v = pal[k]
        if v is True or v is False:
            if k == "barLine":   # false = 제목 줄 선 없음
                tokens[k] = None
            else:
                flags[k] = v
            continue
        tokens[k] = hexc(v)
        a = v[4]
        if abs(a - 1.0) > 1e-9:
            alpha[k] = round(a, 4)
    return {"tokens": tokens, "alpha": alpha, "flags": flags}


def resolve_tokens(pj: dict, sem: dict) -> dict:
    """대비 계산용 평면 표: 팔레트 토큰 + 의미 색(text/ui/ref) + 고정값."""
    flat = {k: v for k, v in pj["tokens"].items() if v}
    flat["btnNative"] = NATIVE_LABEL
    flat.update(sem["text"])
    for k, v in sem["ref"].items():
        flat["ref." + k] = v
    # 반투명 바탕은 아래 면과 합성한 값으로 잰다: 창 바탕은 흰 세계 위(최악), 선택 항목은 대화 영역 위
    if pj["tokens"].get("barLine"):
        flat["barLine"] = pj["tokens"]["barLine"]
    return flat


def contrast_for(pj: dict, sem: dict) -> dict:
    flat = resolve_tokens(pj, sem)
    flat_bg = dict(flat)
    # 합성: bg(alpha) over 흰색 = 최악, sel(alpha) over chatBg
    a = pj["alpha"]
    if "bg" in a:
        flat_bg["bg"] = over(flat["bg"], "#ffffff", a["bg"])
    if "sel" in a:
        flat_bg["sel"] = over(flat["sel"], flat["chatBg"], a["sel"])
    rows = []
    for name, fg, bg, need in PAIRS:
        r = ratio(flat[fg], flat_bg[bg])
        rows.append({"name": name, "fg": fg, "bg": bg, "ratio": round(r, 2), "min": need, "pass": r >= need})
    return {"min": min(x["ratio"] for x in rows), "pass": all(x["pass"] for x in rows), "pairs": rows}


def build() -> dict:
    lua, T = load_theme()
    sem_ui = {k: T.SEMANTIC.ui[k] for k in T.SEMANTIC.ui.keys()}
    sem = {
        "ui": dict(sorted(sem_ui.items())),
        "text": {k: T.SEMANTIC.text[k] for k in sorted(T.SEMANTIC.text.keys())},
        "ref": {k: T.SEMANTIC.ref[k] for k in sorted(T.SEMANTIC.ref.keys())},
    }
    css = {k: T.CSS[k] for k in sorted(T.CSS.keys())}
    out = {
        "schema": SCHEMA,
        "source": "dev/WowAsk/Core/Theme.lua",
        "generator": "tools/gen_race_palettes.py",
        "note": "값은 Lua 표에서 생성한다. 직접 고치지 말고 Theme.lua 를 고친 뒤 생성기를 다시 돌린다. 종족 키는 UnitRace 의 raceFile 과 같다(웹 data-race 속성).",
        "colorFormat": "tokens 는 #rrggbb(불투명 부분), 알파는 alpha 에 따로(없으면 1). barLine 은 제목 줄 아래 선 색(없으면 null).",
        "contrastRule": {"textMin": TEXT_MIN, "uiMin": UI_MIN, "compose": "bg 는 흰 세계 위(최악), sel 은 chatBg 위에 합성해서 잰다"},
        "cssMapNote": "cssMap 은 웹이 재사용할 값 표다(대시보드 faction-horde.css 변수 이름과 1:1 이 아님, docs/11 34.5절).",
        "cssMap": css,
        "semantic": sem,
        "factions": {},
        "races": {},
    }
    for f in lua_list(T.FACTIONS):
        pj = palette_json(T.Build(f, None))
        pj["contrast"] = contrast_for(pj, sem)
        pj["nameKo"] = T.FACTION_KO[f]
        out["factions"][f] = pj
    race_keys = list(T.RACE.keys())
    order = lua_list(T.ORDER)
    for k in order + sorted(set(race_keys) - set(order)):
        r = T.RACE[k]
        fixed = r.faction
        facs = [fixed] if fixed else lua_list(T.FACTIONS)
        entry = {
            "name": r.name, "listed": bool(r.listed), "faction": fixed, "factions": facs,
            "accent": r.accent, "btnHi": r.btnHi, "btnLo": r.btnLo, "palettes": {},
        }
        for f in facs:
            pj = palette_json(T.Build(f, k))
            pj["contrast"] = contrast_for(pj, sem)
            entry["palettes"][f] = pj
        out["races"][k] = entry
    out["aliases"] = {k: T.ALIAS[k] for k in T.ALIAS.keys()}
    return out


def dump(data: dict) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="파일을 쓰지 않고 현재 JSON 이 Lua 표와 같은지만 확인")
    args = ap.parse_args()
    text = dump(build())
    if args.check:
        cur = open(OUT, encoding="utf-8").read() if os.path.exists(OUT) else ""
        if cur != text:
            print("race-palettes.json 이 Theme.lua 와 다릅니다. python -X utf8 tools/gen_race_palettes.py 를 다시 실행하세요", file=sys.stderr)
            return 1
        print("race-palettes.json 최신")
        return 0
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    print("wrote", os.path.relpath(OUT, REPO))
    return 0


if __name__ == "__main__":
    sys.exit(main())
