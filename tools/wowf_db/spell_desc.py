"""주문 설명의 $ 변수 풀이(순수 함수, 표준 라이브러리만). 입력은 DB2 사실 값(SpellFacts)뿐이고 네트워크·DB 를 쓰지 않는다.

풀 수 있는 것만 푼다. 플레이어 상태(레벨 `$PL`, 전투력 `$AP`, 귀환 장소 `$z`, 특성·오라 조건 `$?s123[..][..]`)나
알 수 없는 변수는 원문 그대로 두고 그 종류를 `unresolved` 에 남긴다(추측하지 않는다).

규칙과 근거(`[관찰]` = 이 빌드 DB2 값과 알려진 툴팁 대조, `[추정]` = 외부 확인 전):
- `$sN` 기본값 EffectBasePointsF 의 절댓값. Variance > 0 이면 `최소~최대`(min = b*(1-v/2), max = b*(1+v/2)) `[관찰]`
  (화염구 1랭크 18, v 0.444 → 14~22. 원격 koKR 툴팁도 `425~541` 꼴).
- `$mN`/`$MN` 최소/최대, `$oN` 지속 합계 = 기본값 * 지속시간 / 주기(오라 84·85 는 주기 5초), `$tN` 주기(초), `$aN`/`$AN` 반경(야드),
  `$xN` 연쇄 대상 수, `$qN` MiscValue, `$eN` EffectAmplitude, `$fN` ChainAmplitude, `$bN` 연계 점수당 값.
- `$d` 지속시간(본문은 `8초`, `1분` 꼴, `${...}` 안에서는 초 숫자), `$h` 발동 확률(101 은 100), `$u` 최대 중첩,
  `$n` 발동 횟수, `$i` 최대 대상 수, `$v` 최대 대상 레벨, `$r`/`$R` 최대 사거리.
- `$123s1` 처럼 앞에 주문 ID 가 오면 그 주문의 값. `$<이름>` 은 SpellDescriptionVariables 의 정의.
- `${식}` 은 사칙연산과 min/max/floor/ceil/abs/round 만 계산한다(eval 을 쓰지 않는다). 뒤의 `.N` 은 소수 자릿수.
  자릿수가 없으면 반올림한 정수 `[추정]`.
- `$/1000;S1`, `$*2;s1` 은 값을 나누거나 곱한다. `$@spelldesc123`/`$@spellaura123` 은 그 주문 설명(깊이 6까지),
  `$@spellname123` 은 이름, `$@spellicon123`·`$@null` 은 지운다.
- 레벨에 따라 오르는 효과(EffectRealPointsPerLevel)는 주문 레벨 기준 기본값을 쓰고 notes 에 `level_scaled` 를 남긴다.
- 효과 행에서 온 값이 0 이면(`$s1` 기본값 0, 연쇄 대상 0 등) 풀지 않고 `zero_value` 로 남긴다. 서버 스크립트가 정하는
  값일 수 있어서 0 으로 단정하지 않는다.
- 대조한 글자 `[관찰]`: s m M o d t a i x q u n h v r. 대조 못 한 글자 `[추정]`: b(연계 점수당 값) e f proccooldown procrppm.
- 한국어 조사 `|1으로;로;` 는 바로 앞 글자(한글 또는 숫자)의 받침으로 고른다. 앞이 안 풀린 변수면 그대로 둔다.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Callable

# [관찰] 음식(433) 오라 84 는 주기 0 이지만 원문 "18초에 걸쳐 총 $o1"(기본값 17) 이 알려진 61 과 맞으려면 5초 주기다.
REGEN_AURAS, REGEN_PERIOD_MS = {84, 85}, 5000
RANGE_SEP = "~"          # [관찰] 원격 koKR 툴팁 "425~541의 화염 피해"
MAX_DEPTH = 6            # $@spelldesc 재귀 한도
PLAYER_VARS = {"PL", "pl", "AP", "ap", "RAP", "SP", "sp", "SPS", "SPH", "SPI", "STR", "AGI", "INT", "STA", "MWS",
               "mws", "MW", "mw", "mcrit", "ctrmax", "maxcast", "pctH", "bc2", "hnd", "SPFR", "SPN", "SPS", "SPA"}
NAMED_VARS = {"proccooldown", "procrppm"} | PLAYER_VARS
FUNCS = {"max": max, "min": min, "floor": math.floor, "ceil": math.ceil, "abs": abs,
         "round": lambda x: math.floor(x + 0.5)}
EFFECT_LETTERS = set("smMoOtTaAxXqQeEfFbBS")
SPELL_LETTERS = set("dDhHuUnNiIvVrRzZ")


@dataclass
class Effect:
    base: float = 0.0
    variance: float = 0.0
    per_level: float = 0.0
    period_ms: int = 0
    radius: tuple = (None, None)       # (EffectRadiusIndex_0, _1) 의 반경(야드)
    chain_targets: int = 0
    misc: int = 0
    amplitude: float = 0.0
    chain_amplitude: float = 0.0
    per_resource: float = 0.0
    aura: int = 0


@dataclass
class SpellFacts:
    effects: dict = field(default_factory=dict)    # EffectIndex(0부터) -> Effect
    duration_ms: int | None = None
    range_max: tuple = (None, None)                # (적, 아군)
    proc_chance: int | None = None
    proc_charges: int | None = None
    max_stacks: int | None = None
    proc_cooldown_ms: int | None = None
    rppm: float | None = None
    max_targets: int | None = None
    max_target_level: int | None = None
    desc_vars: dict = field(default_factory=dict)  # 이름 -> 정의 원문
    name: str | None = None
    desc: str | None = None
    aura_desc: str | None = None


class Unresolved(Exception):
    def __init__(self, kind: str):
        super().__init__(kind)
        self.kind = kind


@dataclass
class Result:
    text: str
    unresolved: list          # 남은 변수 종류(등장 순, 중복 포함)
    notes: set

    @property
    def ok(self) -> bool:
        return not self.unresolved


# ---------------------------------------------------------------- 숫자/시간 표기

def fmt_num(v: float, prec: int | None = None) -> str:
    if prec is not None:
        v = round(v + (1e-9 if v >= 0 else -1e-9), prec)
        s = f"{v:.{prec}f}"
        return s
    if abs(v - round(v)) < 1e-6:
        return str(int(round(v)))
    return f"{v:.2f}".rstrip("0").rstrip(".")


def _unit(ms: int, size: int, unit: str) -> str | None:
    v = ms / size
    if abs(v * 10 - round(v * 10)) < 1e-9:
        return fmt_num(v) + unit
    return None


def fmt_duration(ms: int) -> str:
    """ms → `8초`, `1.5분`, `1시간`, `2일` [추정: 클라이언트 표기 규칙]. 0.1 단위로 떨어지지 않으면 작은 단위로."""
    if ms < 60000:
        return fmt_num(ms / 1000) + "초"
    for size, unit in ((86400000, "일"), (3600000, "시간"), (60000, "분")):
        if ms >= size:
            s = _unit(ms, size, unit)
            if s:
                return s
    return fmt_num(ms / 1000) + "초"


def _hangul_final(ch: str) -> int | None:
    """한글 음절의 받침 번호(0 = 없음). 한글이 아니면 None."""
    o = ord(ch)
    if 0xAC00 <= o <= 0xD7A3:
        return (o - 0xAC00) % 28
    return None


_DIGIT_FINAL = {"0": 21, "1": 8, "2": 0, "3": 16, "4": 0, "5": 0, "6": 1, "7": 8, "8": 8, "9": 0}   # 영 일 이 삼 사 오 육 칠 팔 구
_ZERO_RUN_FINAL = {1: 17, 2: 1, 3: 4}                       # 십(ㅂ) 백(ㄱ) 천(ㄴ), 4개 이상은 만(ㄴ)


def _number_final(num: str) -> int:
    """숫자 문자열을 한국어로 읽었을 때 마지막 글자의 받침 번호."""
    s = num.split(".")[1] if "." in num else num
    if "." in num:
        return _DIGIT_FINAL[s[-1]]
    if set(s) == {"0"}:
        return _DIGIT_FINAL["0"]
    z = len(s) - len(s.rstrip("0"))
    if z == 0:
        return _DIGIT_FINAL[s[-1]]
    return _ZERO_RUN_FINAL.get(z, 4)


_PARTICLE = re.compile(r"\|1([^;|$]{0,4});([^;|$]{0,4});")
_NUM_TAIL = re.compile(r"[0-9][0-9.]*$")


def _final_before(before: str) -> int | None:
    """조사 앞 글자의 받침 번호. 판단할 수 없으면 None(안 풀린 `$` 변수, 영문, 기호)."""
    if not before or re.search(r"\$\S*$", before):
        return None
    ch = before[-1]
    if _hangul_final(ch) is not None:
        return _hangul_final(ch)
    if ch == "%":
        return 0                                   # 퍼센트
    nm = _NUM_TAIL.search(before)
    if nm and nm.group(0).rstrip("."):
        return _number_final(nm.group(0).rstrip("."))
    return None


def apply_particles(text: str) -> str:
    """`X|1을;를;` → 받침에 맞는 조사. 앞 글자를 판단할 수 없으면 그대로 둔다."""
    out, last = [], 0
    for m in _PARTICLE.finditer(text):
        final = _final_before(text[:m.start()])
        if final is None:
            continue
        a, b = m.group(1), m.group(2)
        pick = a if final else b
        if a == "으로" and final == 8:          # ㄹ 받침 + 으로/로 → 로
            pick = b
        out.append(text[last:m.start()])
        out.append(pick)
        last = m.end()
    out.append(text[last:])
    return "".join(out)


# ---------------------------------------------------------------- 풀이기

_VAR_RE = re.compile(r"(\d*)([A-Za-z]+)(\d*)")
_MOD_RE = re.compile(r"([/*])(\d+(?:\.\d+)?);")
_AT_RE = re.compile(r"@([a-z]+)(?:(\d+)|<(\d+)>)?")
_NAME_RE = re.compile(r"<([A-Za-z0-9_]+)>")
_COND_RE = re.compile(r"[!&|()a-zA-Z0-9$]*")


def _match(text: str, i: int, op: str, cl: str) -> int:
    """text[i] == op 에서 짝이 맞는 cl 위치. 없으면 -1."""
    depth = 0
    for k in range(i, len(text)):
        if text[k] == op:
            depth += 1
        elif text[k] == cl:
            depth -= 1
            if depth == 0:
                return k
    return -1


class Resolver:
    """get(spell_id) -> SpellFacts | None. 한 번 만들어 여러 설명에 쓴다."""

    def __init__(self, get: Callable[[int], SpellFacts | None]):
        self.get = get

    # -- 공개 API
    def resolve(self, text: str | None, spell_id: int, depth: int = 0) -> Result | None:
        if text is None:
            return None
        miss: list = []
        notes: set = set()
        out = self._render(text, spell_id, depth, miss, notes)
        return Result(apply_particles(out), miss, notes)

    # -- 본문(텍스트) 모드
    def _render(self, text: str, sid: int, depth: int, miss: list, notes: set) -> str:
        out, i, n = [], 0, len(text)
        while i < n:
            c = text[i]
            if c != "$":
                out.append(c)
                i += 1
                continue
            j = i + 1
            ch = text[j] if j < n else ""
            try:
                if ch == "{":
                    end = _match(text, j, "{", "}")
                    if end < 0:
                        raise _Raw("syntax", n)
                    k = end + 1
                    pm = re.match(r"\.(\d)", text[k:])
                    prec = int(pm.group(1)) if pm else 0
                    if pm:
                        k += 2
                    try:
                        v = self._eval(text[j + 1:end], sid, depth, notes)
                    except Unresolved as ex:
                        raise _Raw(ex.kind, k) from None
                    if not pm and abs(v - round(v)) > 1e-6:
                        notes.add("rounded")                # 자릿수 표시 없는 소수 결과를 정수로 반올림함 [추정]
                    out.append(fmt_num(v, prec))
                    i = k
                elif ch == "?":
                    i = self._cond(text, j + 1, sid, depth, miss, notes, out)
                elif ch == "@":
                    m = _AT_RE.match(text, j)
                    if not m:
                        raise _Raw("syntax", j)
                    out.append(self._at(m.group(1), m.group(2) or m.group(3) or "", sid, depth, miss, notes, m.end()))
                    i = m.end()
                elif ch == "<":
                    m = _NAME_RE.match(text, j)
                    if not m:
                        raise _Raw("syntax", j)
                    try:
                        out.append(fmt_num(self._named(m.group(1), sid, depth, notes, set())))
                    except Unresolved as ex:
                        raise _Raw(ex.kind, m.end()) from None
                    i = m.end()
                elif ch in "/*":
                    mm = _MOD_RE.match(text, j)
                    vm = _VAR_RE.match(text, mm.end()) if mm else None
                    if not vm:
                        raise _Raw("syntax", j)
                    try:
                        val = self._var(vm, sid, notes, text_mode=False, allow_range=True)
                        f = float(mm.group(2))
                        op = (lambda x: x / f) if mm.group(1) == "/" else (lambda x: x * f)
                        val = tuple(op(x) for x in val) if isinstance(val, tuple) else op(val)
                        out.append(self._show(val))
                    except Unresolved as ex:
                        raise _Raw(ex.kind, vm.end()) from None
                    i = vm.end()
                else:
                    vm = _VAR_RE.match(text, j)
                    if not vm:
                        raise _Raw("literal", j)
                    try:
                        out.append(self._var(vm, sid, notes, text_mode=True))
                    except Unresolved as ex:
                        raise _Raw(ex.kind, vm.end()) from None
                    i = vm.end()
            except _Raw as r:
                miss.append(r.kind)
                end = max(r.end, i + 1)
                out.append(text[i:end])
                i = end
        return "".join(out)

    def _show(self, val) -> str:
        if isinstance(val, tuple):
            lo, hi = fmt_num(val[0]), fmt_num(val[1])
            return lo if lo == hi else f"{lo}{RANGE_SEP}{hi}"
        return fmt_num(val)

    def _cond(self, text, i, sid, depth, miss, notes, out) -> int:
        """`$?cond[A]?cond[B][C]`. 조건은 플레이어 상태라 고르지 않는다: 각 갈래 안만 풀고 구조는 남긴다."""
        parts, k = [], i
        while True:
            m = _COND_RE.match(text, k)
            k2 = m.end()
            if k2 >= len(text) or text[k2] != "[":
                raise _Raw("syntax", i)
            end = _match(text, k2, "[", "]")
            if end < 0:
                raise _Raw("syntax", i)
            parts.append(("?" + text[k:k2], text[k2 + 1:end]))
            k = end + 1
            if k < len(text) and text[k] == "?":
                k += 1
                continue
            if k < len(text) and text[k] == "[":
                end = _match(text, k, "[", "]")
                if end < 0:
                    raise _Raw("syntax", i)
                parts.append(("", text[k + 1:end]))
                k = end + 1
            break
        miss.append("cond")
        buf = ["$"]
        for head, body in parts:
            buf.append(head + "[" + self._render(body, sid, depth, miss, notes) + "]")
        out.append("".join(buf))
        return k

    def _at(self, name, arg, sid, depth, miss, notes, pos) -> str:
        if name == "null" or name == "spellicon":
            return ""
        target = int(arg) if arg else sid
        f = self.get(target)
        if name in ("spelldesc", "spelltooltip") and target == sid:
            raise _Raw("cycle", pos)                       # 자기 설명을 다시 부르면 끝나지 않는다
        if name == "spellname":
            if f and f.name:
                return f.name
            raise _Raw("missing_spell", pos)
        if name in ("spelldesc", "spelltooltip", "spellaura"):
            txt = (f.aura_desc if name == "spellaura" else f.desc) if f else None
            if txt is None or depth >= MAX_DEPTH:
                raise _Raw("missing_spell" if txt is None else "depth", pos)
            sub = self.resolve(txt, target, depth + 1)       # 안 풀린 부분은 원문으로 남고 종류를 이어받는다
            miss.extend(sub.unresolved)
            notes |= sub.notes
            return sub.text
        raise _Raw("@" + name, pos)

    # -- 값
    def _facts(self, ref: str, sid: int) -> SpellFacts:
        target = int(ref) if ref else sid
        f = self.get(target)
        if f is None:
            raise Unresolved("missing_spell")
        return f

    def _var(self, m, sid, notes, text_mode: bool, allow_range: bool = False):
        ref, letters, idx = m.group(1), m.group(2), m.group(3)
        if letters in NAMED_VARS:
            if letters in PLAYER_VARS:
                raise Unresolved("player")
            f = self._facts(ref, sid)
            if letters == "proccooldown":
                if not f.proc_cooldown_ms:
                    raise Unresolved("proccooldown")
                v = f.proc_cooldown_ms / 1000
            else:
                if f.rppm is None:
                    raise Unresolved("procrppm")
                v = f.rppm
            return fmt_num(v) if text_mode else v
        if len(letters) != 1:
            raise Unresolved(letters)
        L = letters
        f = self._facts(ref, sid)
        if L in SPELL_LETTERS:
            if idx and L not in "dD":                  # $d2 처럼 번호가 붙은 지속시간은 주문 하나의 값이라 번호를 무시한다
                raise Unresolved(L + "#")
            return self._spell_value(L, f, text_mode)
        if L not in EFFECT_LETTERS:
            raise Unresolved(L)
        e = f.effects.get((int(idx) if idx else 1) - 1)
        if e is None:
            raise Unresolved("missing_effect")
        if e.per_level and L in "smMoOSb":
            notes.add("level_scaled")
        v = self._effect_value(L, e, f)
        if v == 0 or v == (0, 0):
            raise Unresolved("zero_value")          # 효과 행에 값이 없다(서버 스크립트 등). 0 으로 단정하지 않는다
        if isinstance(v, tuple):
            if text_mode:
                return self._show(v)
            if allow_range:
                return v
            if abs(v[0] - v[1]) < 1e-9:
                return v[0]
            raise Unresolved("range_in_expr")
        return fmt_num(v) if text_mode else v

    @staticmethod
    def _effect_value(L, e: Effect, f: SpellFacts):
        b = abs(e.base)
        if L in "sS":
            if e.variance:
                lo, hi = b * (1 - e.variance / 2), b * (1 + e.variance / 2)
                return (math.floor(lo + 0.5), math.floor(hi + 0.5))
            return b
        if L == "m":
            return math.floor(b * (1 - e.variance / 2) + 0.5) if e.variance else b
        if L == "M":
            return math.floor(b * (1 + e.variance / 2) + 0.5) if e.variance else b
        if L in "oO":
            period = e.period_ms or (REGEN_PERIOD_MS if e.aura in REGEN_AURAS else 0)
            if not period or not f.duration_ms or f.duration_ms <= 0:
                raise Unresolved("o")
            return math.floor(b * f.duration_ms / period + 1e-9)     # [관찰] 음식 434: 58*21/5=243.6 → 알려진 243(버림)
        if L in "tT":
            if not e.period_ms:
                raise Unresolved("t")
            return e.period_ms / 1000
        if L in "aA":
            r0, r1 = e.radius
            v = (r0 if r0 is not None else r1) if L == "a" else (r1 if r1 is not None else r0)
            if v is None:
                raise Unresolved("a")
            return v
        if L in "xX":
            return e.chain_targets
        if L in "qQ":
            return e.misc
        if L in "eE":
            return e.amplitude
        if L in "fF":
            return e.chain_amplitude
        if L in "bB":
            return e.per_resource
        raise Unresolved(L)

    @staticmethod
    def _spell_value(L, f: SpellFacts, text_mode: bool):
        if L in "dD":
            if not f.duration_ms or f.duration_ms <= 0:
                raise Unresolved("d")
            return fmt_duration(f.duration_ms) if text_mode else f.duration_ms / 1000
        if L in "zZ":
            raise Unresolved("z")
        val = {"h": f.proc_chance, "u": f.max_stacks, "n": f.proc_charges, "i": f.max_targets,
               "v": f.max_target_level, "r": f.range_max[0], "R": f.range_max[1] if f.range_max[1] else f.range_max[0]
               }.get(L if L in "rR" else L.lower())
        if val is None or (L.lower() in "univr" and not val):
            raise Unresolved(L.lower())
        if L.lower() == "h":
            val = min(val, 100)
        return fmt_num(val) if text_mode else val

    def _named(self, name, sid, depth, notes, seen: set) -> float:
        f = self.get(sid)
        if f is None or name not in f.desc_vars:
            raise Unresolved("<var>")
        if name in seen:
            raise Unresolved("cycle")
        expr = f.desc_vars[name].strip()
        if expr.startswith("${") and _match(expr, 1, "{", "}") == len(expr) - 1:
            expr = expr[2:-1]
        return self._eval(expr, sid, depth, notes, seen | {name})

    # -- 식 모드: 토큰 → 재귀 하강. 변수는 숫자로 바꾼다.
    def _eval(self, expr: str, sid: int, depth: int, notes: set, seen: set | None = None) -> float:
        toks = self._tokens(expr, sid, depth, notes, seen or set())
        p = _Parser(toks)
        v = p.expr()
        if p.i != len(toks):
            raise Unresolved("syntax")
        if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
            raise Unresolved("syntax")
        return v

    def _tokens(self, s: str, sid, depth, notes, seen) -> list:
        toks, i, n = [], 0, len(s)
        while i < n:
            c = s[i]
            if c.isspace():
                i += 1
            elif c.isdigit() or (c == "." and i + 1 < n and s[i + 1].isdigit()):
                m = re.match(r"\d*\.?\d+(?:[eE][-+]?\d+)?", s[i:])
                toks.append(float(m.group(0)))
                i += m.end()
            elif c in "+-*/(),":
                toks.append(c)
                i += 1
            elif c.isalpha():
                m = re.match(r"[A-Za-z]+", s[i:])
                w = m.group(0)
                if w not in FUNCS:
                    raise Unresolved("syntax")
                toks.append(("fn", w))
                i += m.end()
            elif c == "$":
                nxt = s[i + 1:i + 2]
                if nxt == "?":
                    raise Unresolved("cond")
                if nxt == "<":
                    m = _NAME_RE.match(s, i + 1)
                    if not m:
                        raise Unresolved("syntax")
                    toks.append(float(self._named(m.group(1), sid, depth, notes, seen)))
                    i = m.end()
                elif nxt == "{":
                    end = _match(s, i + 1, "{", "}")
                    if end < 0:
                        raise Unresolved("syntax")
                    toks.append(float(self._eval(s[i + 2:end], sid, depth, notes, seen)))
                    i = end + 1
                elif nxt == "@":
                    raise Unresolved("@expr")
                else:
                    m = _VAR_RE.match(s, i + 1)
                    if not m:
                        raise Unresolved("syntax")
                    toks.append(float(self._var(m, sid, notes, text_mode=False)))
                    i = m.end()
            else:
                raise Unresolved("syntax")
        return toks


class _Raw(Exception):
    """본문 모드에서 원문을 end 까지 그대로 두라는 신호."""

    def __init__(self, kind: str, end: int):
        super().__init__(kind)
        self.kind, self.end = kind, end


class _Parser:
    def __init__(self, toks):
        self.t, self.i = toks, 0

    def peek(self):
        return self.t[self.i] if self.i < len(self.t) else None

    def take(self):
        if self.i >= len(self.t):
            raise Unresolved("syntax")
        self.i += 1
        return self.t[self.i - 1]

    def expr(self):
        v = self.term()
        while self.peek() in ("+", "-"):
            op = self.take()
            r = self.term()
            v = v + r if op == "+" else v - r
        return v

    def term(self):
        v = self.unary()
        while self.peek() in ("*", "/"):
            op = self.take()
            r = self.unary()
            if op == "/":
                if r == 0:
                    raise Unresolved("syntax")
                v = v / r
            else:
                v = v * r
        return v

    def unary(self):
        if self.peek() == "-":
            self.take()
            return -self.unary()
        if self.peek() == "+":
            self.take()
            return self.unary()
        return self.atom()

    def atom(self):
        t = self.take()
        if isinstance(t, float):
            return t
        if t == "(":
            v = self.expr()
            if self.take() != ")":
                raise Unresolved("syntax")
            return v
        if isinstance(t, tuple) and t[0] == "fn":
            if self.take() != "(":
                raise Unresolved("syntax")
            args = [self.expr()]
            while self.peek() == ",":
                self.take()
                args.append(self.expr())
            if self.take() != ")":
                raise Unresolved("syntax")
            fn = FUNCS[t[1]]
            try:
                return float(fn(*args))
            except TypeError:
                raise Unresolved("syntax") from None
        raise Unresolved("syntax")
