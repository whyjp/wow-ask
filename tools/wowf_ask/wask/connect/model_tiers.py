"""모델 단계(tier)와 제공자별 해석 규칙(docs/36e 2.5). 순수 함수와 데이터 표뿐이다(프로세스·파일·시계 없음).

원칙: **모델 id 는 코드에 두지 않는다.** 설정·API·화면은 단계(`default`, `light`, `medium`, `high`)로 말하고,
실제 모델은 실행 시점에 제공자가 주는 목록(또는 제공자가 최신으로 해석하는 별칭)에서 정한다. 목록이 낡았거나 없으면 모델 인자를 붙이지 않는다
(제공자 기본으로 실행). 예외도 연결 실패도 내지 않는다.

제공자별 규칙은 아래 `RULES` 표 한 곳이다.
- 별칭형(`claude.cli`): 단계 → 별칭 고정 표. 조회하지 않는다(CLI 가 별칭을 최신 모델로 푼다).
- 목록형(`codex.cli`, `gemini.agy`): 목록 명령 출력에서 id 를 읽고 `ID_RE` 로 (버전, 묶음 이름)을 뽑는다. 묶음 이름은 `GROUP_TIERS` 표로 단계에 대응하고,
  같은 단계에 대응하는 항목 중 버전이 가장 높은 것을 고른다(같으면 목록에서 먼저 나온 것). 표에 없는 묶음, 파싱 못 하는 줄, 숨김 항목은 무시한다.
  codex 의 묶음은 계열(luna·sol·astra), agy 의 묶음은 추론 강도(low·medium·high)다.
- 규칙이 없는 Route(`claude.oauth`)는 이 모듈이 다루지 않는다(`models.FIXED`).

계열→단계 표의 갱신: 제공자가 새 계열을 내면 `GROUP_TIERS` 에 한 줄을 더한다. 새 버전은 표를 고치지 않아도 자동으로 고른다.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

DEFAULT, LIGHT, MEDIUM, HIGH = "default", "light", "medium", "high"
TIERS = (DEFAULT, LIGHT, MEDIUM, HIGH)
TIER_LABELS = {DEFAULT: "기본", LIGHT: "라이트", MEDIUM: "미디엄", HIGH: "하이"}
TIER_CLASS = {DEFAULT: "cli_default", LIGHT: "fast", MEDIUM: "standard", HIGH: "deep"}      # 화면 등급(models.ModelEntry.cls)

# 해석 결과의 종류(`resolved.source`)
SRC_ALIAS = "alias"            # 제공자가 최신으로 해석하는 별칭(조회 없음)
SRC_LIVE = "live"              # 이 프로세스가 제공자에게 받은 목록(유효 기간 안)
SRC_CACHE = "cache"            # 이전에 받아 둔 목록(저장 파일에서 읽었거나 유효 기간이 지났다)
SRC_FALLBACK = "fallback"      # 해석하지 못해 모델 인자 없이 실행한다
SRC_DEFAULT = "default"        # 기본 단계: 제공자 기본(모델 인자 없음)
SRC_FIXED = "fixed"            # 고정 id 표(claude.oauth)

LIST_MAX = 400                 # 목록에서 읽는 항목 수 상한
ID_MAX = 128


@dataclass(frozen=True)
class Entry:
    """제공자 목록의 모델 하나. 이 둘만 저장·표시한다."""
    id: str
    label: str


@dataclass(frozen=True)
class Resolution:
    model: str | None          # 실행기에 줄 모델(없으면 모델 인자를 붙이지 않는다)
    label: str | None          # 화면에 보일 이름
    source: str                # SRC_*
    stale: bool = False        # 목록을 새로 받지 못했다(유효 기간이 지났거나 마지막 조회가 실패)

    def view(self) -> dict:
        return {"model": self.model, "label": self.label, "source": self.source, "stale": self.stale}


@dataclass(frozen=True)
class Rule:
    aliases: dict = field(default_factory=dict)         # 단계 → 별칭(제공자가 최신으로 해석)
    list_args: tuple = ()                               # 목록 명령 인자(읽기 전용 명령)
    parser: str = ""                                    # PARSERS 의 이름
    id_re: "re.Pattern | None" = None                   # 이름 붙은 묶음: ver(버전), group(묶음 이름)
    group_tiers: dict = field(default_factory=dict)     # 묶음 이름 → 단계
    service_default: bool = False                       # 기본 단계가 서비스 `--model` 값을 쓰는가
    legacy: dict = field(default_factory=dict)          # 예전 저장값의 낱말 → 단계(부분 문자열)


_VER = r"(?P<ver>\d+(?:\.\d+)*)"
RULES: dict = {
    # claude CLI 의 `--model` 별칭은 항상 최신 모델로 풀린다(도움말). 기본 단계는 서비스 `--model`(기본 haiku 별칭)을 그대로 쓴다.
    "claude.cli": Rule(aliases={LIGHT: "haiku", MEDIUM: "sonnet", HIGH: "opus"}, service_default=True,
                       legacy={"haiku": LIGHT, "sonnet": MEDIUM, "opus": HIGH}),
    # `codex debug models`(읽기 전용): visibility 가 list 인 항목. 계열 luna 가벼움, sol 보통, astra 높음. terra 는 어느 단계에도 넣지 않는다.
    "codex.cli": Rule(list_args=("debug", "models"), parser="codex", id_re=re.compile(rf"^gpt-{_VER}-(?P<group>[a-z][a-z0-9]*)$"),
                      group_tiers={"luna": LIGHT, "sol": MEDIUM, "astra": HIGH}),
    # `agy models`(읽기 전용): `<id>\t<표시명>` 줄. 추론 강도 low·medium·high 가 단계. xhigh 는 어느 단계에도 넣지 않는다(이 줄을 지우거나 고쳐 바꾼다).
    "gemini.agy": Rule(list_args=("models",), parser="agy", id_re=re.compile(rf"^gemini-{_VER}-[a-z][a-z0-9]*(?:-[a-z][a-z0-9]*)*?-(?P<group>[a-z]+)$"),
                       group_tiers={"low": LIGHT, "medium": MEDIUM, "high": HIGH}),
}


def tiered(route_id) -> bool:
    return route_id in RULES


def is_listing(route_id) -> bool:
    r = RULES.get(route_id)
    return r is not None and bool(r.list_args)


def valid_tier(value) -> bool:
    return isinstance(value, str) and value in TIERS


# ---------- 목록 읽기(출력 문자열 → Entry 목록) ----------
def describe(route_id: str, model_id: str) -> tuple | None:
    """모델 id 에서 (버전 튜플, 묶음 이름). 모양이 다르면 None. 버전은 숫자 비교(6.2 > 6.1 > 6)."""
    rule = RULES.get(route_id)
    if rule is None or rule.id_re is None or not isinstance(model_id, str):
        return None
    m = rule.id_re.match(model_id)
    if m is None:
        return None
    ver = tuple(int(x) for x in m.group("ver").split("."))
    return ver, m.group("group")


def _clean(s, limit=ID_MAX) -> str:
    return " ".join(str(s).split())[:limit]


def parse_codex(text) -> tuple | None:
    """`codex debug models` 의 JSON `{"models":[{slug, display_name, visibility, …}]}`. visibility 가 list 인 항목만.
    JSON 이 아니거나 읽을 항목이 하나도 없으면 None(실패로 본다)."""
    if not isinstance(text, str):
        return None
    start = text.find("{")
    if start < 0:
        return None
    try:
        doc, _ = json.JSONDecoder().raw_decode(text[start:])
    except ValueError:
        return None
    items = doc.get("models") if isinstance(doc, dict) else None
    if not isinstance(items, list):
        return None
    out = []
    for it in items[:LIST_MAX]:
        if not isinstance(it, dict) or it.get("visibility") != "list":
            continue
        slug = it.get("slug")
        if not isinstance(slug, str) or not slug or len(slug) > ID_MAX or not slug.isascii() or not slug.isprintable() or " " in slug:
            continue
        name = it.get("display_name")
        out.append(Entry(slug, _clean(name) if isinstance(name, str) and name.strip() else slug))
    return tuple(out) or None


def parse_agy(text) -> tuple | None:
    """`agy models` 의 `<id>\\t<표시명>` 줄. 탭이 없는 줄(진행 안내 문구)과 id 모양이 아닌 줄은 무시한다. 읽을 줄이 없으면 None."""
    if not isinstance(text, str):
        return None
    out = []
    for line in text.splitlines()[:LIST_MAX]:
        parts = line.rstrip("\r\n").split("\t")
        if len(parts) < 2:
            continue
        mid = parts[0].strip()
        if not mid or len(mid) > ID_MAX or " " in mid or not mid.isascii() or not mid.isprintable():
            continue
        out.append(Entry(mid, _clean(parts[1]) or mid))
    return tuple(out) or None


PARSERS = {"codex": parse_codex, "agy": parse_agy}


def parse_listing(route_id: str, text) -> tuple | None:
    """그 Route 의 목록 출력 → Entry 튜플. 단계에 대응할 수 있는 항목만 남기지 않고 id 모양이 맞는 항목은 모두 둔다(저장·표시 단위)."""
    rule = RULES.get(route_id)
    fn = PARSERS.get(rule.parser) if rule is not None else None
    if fn is None:
        return None
    entries = fn(text)
    if entries is None:
        return None
    kept = tuple(e for e in entries if describe(route_id, e.id) is not None)
    return kept or None


# ---------- 단계 고르기 ----------
def pick(route_id: str, entries) -> dict:
    """단계 → Entry. 같은 단계에 대응하는 항목 중 버전이 가장 높은 것, 같으면 목록에서 먼저 나온 것. 대응하지 못한 단계는 키가 없다."""
    rule = RULES.get(route_id)
    if rule is None:
        return {}
    best: dict = {}
    for e in entries or ():
        d = describe(route_id, getattr(e, "id", None))
        if d is None:
            continue
        ver, group = d
        tier = rule.group_tiers.get(group)
        if tier is None:
            continue
        cur = best.get(tier)
        if cur is None or ver > cur[0]:
            best[tier] = (ver, e)
    return {t: e for t, (_v, e) in best.items()}


def resolve_static(route_id: str, tier: str, entries=None, service_default: str | None = None) -> tuple:
    """(모델, 표시 이름, 종류). 종류: default | alias | listed | fallback. 목록의 신선도(live/cache)는 호출자가 정한다.

    - 기본 단계: 서비스 기본이 있는 Route 는 그 값(별칭), 아니면 모델 없음(제공자 기본).
    - 별칭형: 고정 별칭. 목록형: `pick`. 모르는 단계·Route 는 fallback."""
    rule = RULES.get(route_id)
    if rule is None or tier not in TIERS:
        return None, None, SRC_FALLBACK
    if tier == DEFAULT:
        if rule.service_default and service_default:
            return service_default, service_default, SRC_ALIAS
        return None, None, SRC_DEFAULT
    alias = rule.aliases.get(tier)
    if alias:
        return alias, alias, SRC_ALIAS
    if rule.list_args:
        e = pick(route_id, entries).get(tier)
        if e is not None:
            return e.id, e.label, "listed"
    return None, None, SRC_FALLBACK


# ---------- 예전 저장값 → 단계 ----------
def legacy_tier(route_id: str, value) -> str | None:
    """예전에 저장된 모델 값을 단계로 옮긴다. 단계 id 는 그대로, 옮길 수 없으면 None(버리고 기본으로).
    claude 별칭·`claude-*` 는 낱말(haiku·sonnet·opus)로, `gemini-*` 는 추론 강도로(규칙 표의 묶음 대응을 따른다), codex 의 `None` 은 기본 단계로 본다."""
    rule = RULES.get(route_id)
    if rule is None:
        return None
    if value is None:
        return DEFAULT if route_id == "codex.cli" else None
    if not isinstance(value, str):
        return None
    if value in TIERS:
        return value
    low = value.lower()
    for word, tier in rule.legacy.items():
        if word in low:
            return tier
    d = describe(route_id, value)
    if d is not None:
        return rule.group_tiers.get(d[1])
    return None


def exact_alias_tier(route_id: str, value) -> str | None:
    """받은 값이 그 Route 의 예전 별칭 그대로(예: claude.cli 의 haiku·sonnet·opus)이면 단계. 부분 일치는 보지 않는다(API·질의 옵션 호환용)."""
    rule = RULES.get(route_id)
    return rule.legacy.get(value) if rule is not None and isinstance(value, str) else None
