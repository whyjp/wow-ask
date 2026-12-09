"""모델 단계(tier)와 제공자별 해석 규칙(docs/36e 2.5). 순수 함수와 데이터 표뿐이다(프로세스·파일·시계 없음).

원칙: **모델 id 는 코드에 두지 않는다.** 설정·API·화면은 단계(`default`, `light`, `medium`, `high`)로 말하고,
실제 모델은 실행 시점에 제공자가 주는 목록(또는 제공자가 최신으로 해석하는 별칭)에서 정한다. 목록이 낡았거나 없으면 모델 인자를 붙이지 않는다
(제공자 기본으로 실행). 예외도 연결 실패도 내지 않는다.

제공자별 규칙은 아래 `RULES` 표 한 곳이다.
- 별칭형(`claude.cli`): 단계 → 별칭 고정 표. 조회하지 않는다(CLI 가 별칭을 최신 모델로 푼다).
- 목록형(`codex.cli`, `gemini.agy`): 목록 명령 출력에서 id 를 읽고 `ID_RE` 로 (버전, 묶음 이름)을 뽑는다. 묶음 이름은 `GROUP_TIERS` 표로 단계에 대응하고,
  같은 단계에 대응하는 항목 중 버전이 가장 높은 것을 고른다(같으면 목록에서 먼저 나온 것). 표에 없는 묶음, 파싱 못 하는 줄, 숨김 항목은 무시한다.
  codex 의 묶음은 계열(luna·sol·astra), agy 의 묶음은 계열(모델 크기)이고 id 접미사는 추론 깊이다(아래 두 축).
- API 목록형(`claude.oauth`, `openai.siwc`): `openai.siwc` 는 SIWC 모델 목록(codex 목록과 같은 모양, `parse_siwc`). `claude.oauth` 는 Anthropic Models API(`GET /v1/models`)가 준 JSON 에서 id·display_name·created_at 을 읽는다. 계열(haiku·sonnet·opus)이 단계에 대응하고
  같은 계열 중 `created_at` 이 가장 늦은 것(둘 다 없으면 id 의 버전 숫자가 가장 높은 것)을 고른다. 목록 요청 자체는 이 모듈 밖이다(인증 공급자의 `list_models`).
  Messages API 는 모델 인자가 필수라(`requires_model`) 해석하지 못하면 "인자 없이 실행"이 불가능하다: 결과 종류는 `unresolved` 이고 런타임이 질의를 `model_unresolved` 로 거부한다.

**두 축**(docs/36e 2.5): ① 모델 단계(크기) `default·light·medium·high` ② 추론 깊이 `default·low·medium·high·xhigh`. 둘은 독립이다.
깊이를 거는 방법은 Route 마다 다르다(`Rule.effort_mode`): `param`(실행 인자로 넘긴다: codex `-c model_reasoning_effort`, claude `--effort`), `suffix`(모델 id 의
접미사가 깊이다: agy `gemini-<버전>-<계열>-<깊이>`. 이때 크기는 **계열**로 가른다), 없음(`claude.oauth`: 깊이 축을 내지 않는다). 깊이가 `default` 면
그 단계의 `tier_efforts`(기본 단계는 `default_tier` 의 것)를 쓰고, 그 표가 비어 있으면 아무것도 덮어쓰지 않는다(제공자 기본).

계열→단계 표의 갱신: 제공자가 새 계열을 내면 `GROUP_TIERS` 에 한 줄을 더한다. 새 버전은 표를 고치지 않아도 자동으로 고른다.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime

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
SRC_UNRESOLVED = "unresolved"  # 모델 인자가 필수인 Route(claude.oauth)에서 해석하지 못했다(실행하지 않는다)

# 추론 깊이(두 번째 축)
EFFORT_DEFAULT = "default"
EFFORTS = ("default", "low", "medium", "high", "xhigh")
EFFORT_LABELS = {"default": "기본", "low": "낮음", "medium": "중간", "high": "높음", "xhigh": "최고"}

LIST_MAX = 400                 # 목록에서 읽는 항목 수 상한
ID_MAX = 128


@dataclass(frozen=True)
class Entry:
    """제공자 목록의 모델 하나. id·표시 이름·(있으면) 출시 시각(초)만 저장·표시한다."""
    id: str
    label: str
    created: float | None = None
    levels: tuple | None = None        # 그 모델이 지원하는 추론 깊이(codex `supported_reasoning_levels`). None 이면 목록이 알려 주지 않았다


@dataclass(frozen=True)
class Resolution:
    model: str | None          # 실행기에 줄 모델(없으면 모델 인자를 붙이지 않는다)
    label: str | None          # 화면에 보일 이름
    source: str                # SRC_*
    stale: bool = False        # 목록을 새로 받지 못했다(유효 기간이 지났거나 마지막 조회가 실패)

    def view(self) -> dict:
        return {"model": self.model, "label": self.label, "source": self.source, "stale": self.stale}


@dataclass(frozen=True)
class EffortResolution:
    value: str | None          # 실제로 건 깊이(실행 인자 또는 모델 id 접미사). 덮어쓰지 않으면 None(suffix 형은 고른 모델 id 의 접미사)
    source: str                # default(덮어쓰지 않음) | alias(고정 목록으로 건다) | live | cache(받은 목록으로 확인해 건다) | fallback(요청했지만 걸 수 없어 덮어쓰지 않는다)
    stale: bool = False

    def view(self) -> dict:
        return {"value": self.value, "source": self.source, "stale": self.stale}


@dataclass(frozen=True)
class Rule:
    aliases: dict = field(default_factory=dict)         # 단계 → 별칭(제공자가 최신으로 해석)
    list_args: tuple = ()                               # 목록 명령 인자(읽기 전용 명령)
    parser: str = ""                                    # PARSERS 의 이름
    id_re: "re.Pattern | tuple | None" = None           # 이름 붙은 묶음: ver(버전, 숫자를 `.` 또는 `-` 로 이은 것), group(묶음 이름). 튜플이면 앞에서부터 처음 맞는 것
    fetch: str = "cli"                                  # 목록을 받는 길: "cli"(읽기 전용 명령, list_args 가 인자) | "api"(HTTP, list_args 는 요청 서술)
    requires_model: bool = False                        # 모델 인자가 필수인가(해석 못 하면 실행하지 않는다)
    default_tier: str | None = None                     # 기본 단계가 따라갈 단계(None 이면 제공자 기본 = 모델 인자 없음)
    group_tiers: dict = field(default_factory=dict)     # 묶음 이름 → 단계
    service_default: bool = False                       # 기본 단계가 서비스 `--model` 값을 쓰는가
    legacy: dict = field(default_factory=dict)          # 예전 저장값의 낱말 → 단계(부분 문자열)
    effort_mode: str = ""                               # 추론 깊이를 거는 방법: "param" | "suffix"(모델 id 접미사) | ""(깊이 축 없음)
    efforts: tuple = ()                                 # 이 Route 가 낼 수 있는 깊이(default 제외, EFFORTS 의 부분집합)
    default_effort: str | None = None                   # suffix 형에서 크기를 골랐는데 깊이가 default 일 때 쓰는 접미사
    tier_efforts: dict = field(default_factory=dict)    # 단계 → 깊이가 default 일 때 쓸 깊이 후보(앞에서부터). suffix 형: 목록에 있는 접미사(없으면 default_effort).
                                                        # param 형(목록 Route): 고른 모델이 지원하는 값(`allowed_levels`)을 걸고, 하나도 없으면 걸지 않는다(fallback)
    tier_groups: dict = field(default_factory=dict)     # suffix 형: 단계 → 계열 후보(앞에서부터 목록에 있는 것). 있으면 group_tiers 대신 쓴다(한 계열이 여러 단계를 맡는다)
    fallback_label: str | None = None                   # 모델을 풀지 못했을 때 화면에 보일 이름(실행기가 모델 인자 없이 도는 방식이 제공자 기본과 다를 때)
    sole_group_all_tiers: bool = False                  # 목록에 계열이 하나뿐이면 모든 단계가 그 계열로 풀린다(크기를 가를 수 없다)


_VER = r"(?P<ver>\d+(?:\.\d+)*)"
RULES: dict = {
    # claude CLI 의 `--model` 별칭은 항상 최신 모델로 풀린다(도움말). 기본 단계는 서비스 `--model`(기본 haiku 별칭)을 그대로 쓴다.
    "claude.cli": Rule(aliases={LIGHT: "haiku", MEDIUM: "sonnet", HIGH: "opus"}, service_default=True,
                       legacy={"haiku": LIGHT, "sonnet": MEDIUM, "opus": HIGH},
                       # 깊이: CLI `--effort <값>`(도움말: low, medium, high, xhigh, max). 두 번째 축은 xhigh 까지만 낸다. 모델별 지원 여부는 목록이 없어 확인하지 못한다
                       effort_mode="param", efforts=("low", "medium", "high", "xhigh")),
    # `codex debug models`(읽기 전용): visibility 가 list 인 항목. 계열 luna 가벼움, sol 보통, astra 높음. terra 는 어느 단계에도 넣지 않는다.
    # 기본 단계는 가벼움(luna)에 깊이 low 를 따른다(claude 기본 haiku·agy 기본 hydrogen-low 와 같은 자리, 사용자 지시 2026-12-09).
    # 근거 [관찰 tiercmp, 12문항]: 모델 인자 없음(codex 내장 기본) acc 80.3·p90 30.6초, luna+low acc 85.2·p90 23.1초.
    # 라이트 단계도 깊이를 정하지 않으면 low 다(기본과 같다). 보통·높음은 깊이를 정하지 않으면 덮어쓰지 않는다(모델 기본 깊이).
    # 목록이 없거나 luna 가 low 를 지원하지 않으면 모델·깊이 인자를 붙이지 않는다(제공자 기본).
    "codex.cli": Rule(list_args=("debug", "models"), parser="codex", id_re=re.compile(rf"^gpt-{_VER}-(?P<group>[a-z][a-z0-9]*)$"),
                      group_tiers={"luna": LIGHT, "sol": MEDIUM, "astra": HIGH}, default_tier=LIGHT,
                      # 깊이: `-c model_reasoning_effort="<값>"`. 허용 값은 고른 모델의 supported_reasoning_levels(codex 가 max·ultra 도 주지만 두 번째 축은 xhigh 까지만 낸다)
                      effort_mode="param", efforts=("low", "medium", "high", "xhigh"), tier_efforts={LIGHT: ("low",)}),
    # `agy models`(읽기 전용): `<id>\t<표시명>` 줄. id `gemini-<버전>-<계열>-<깊이>`: 계열이 모델 크기이고 접미사(low·medium·high·xhigh)가 추론 깊이다.
    # 단계 → (계열, 깊이 기본): 기본·가벼움 hydrogen low, 보통 neon low, 높음 neon high(없으면 medium). 기본 단계는 가벼움을 따른다(default_tier).
    # 제공자 기본(Gemini 4 Neon High)은 높음 단계를 명시로 고를 때만 쓴다(사용자 결정 2026-12-09: claude·codex 기본과 같은 자리).
    # 근거 [관찰 gemspeed, 같은 3문항]: hydrogen-low acc 85.5·12.3초, neon-low 82.5·21.7초, neon-medium 81.0·56.6초, neon-high 84.6·103초.
    # 계열 크기는 제공자가 밝히지 않아 이 측정으로 정했다 [미검증]. carbon 은 근거가 없어 어느 단계에도 넣지 않는다.
    # 단계의 계열·깊이가 목록에 없으면 가벼운 쪽으로 푼다(`_light_order`: 단계 표 순서의 계열, 그다음 목록 순서). 목록이 아예 없으면 모델 인자 없이 가고
    # 실행기가 `--effort low` 를 붙인다(agy_cli.FALLBACK_EFFORT: 제공자 기본 모델의 낮은 깊이). 목록에 계열이 하나뿐이면 모든 단계가 그 계열이다.
    "gemini.agy": Rule(list_args=("models",), parser="agy",
                       id_re=re.compile(rf"^gemini-{_VER}-(?P<group>[a-z][a-z0-9]*(?:-[a-z][a-z0-9]*)*?)-(?P<effort>[a-z]+)$"),
                       sole_group_all_tiers=True, effort_mode="suffix", default_tier=LIGHT,
                       tier_groups={LIGHT: ("hydrogen",), MEDIUM: ("neon",), HIGH: ("neon",)},
                       efforts=("low", "medium", "high", "xhigh"), default_effort="medium",
                       tier_efforts={LIGHT: ("low",), MEDIUM: ("low",), HIGH: ("high", "medium")},
                       fallback_label="제공자 기본 모델의 낮은 깊이"),
    # Anthropic Models API(`GET /v1/models`): `{"data":[{id, display_name, created_at}]}`. id 는 `claude-<계열>-<버전>[-<날짜>]` 또는 `claude-<버전>-<계열>[-<날짜>]`
    # (날짜는 8자리 숫자, 버전은 `4`·`4-5` 처럼 `-` 로 잇는다). haiku 가벼움, sonnet 보통, opus 높음. 표에 없는 계열(fable 등)은 어느 단계에도 넣지 않는다.
    # Messages API 는 모델이 필수라 기본 단계도 라이트 단계를 따른다(예전 기본이 가장 작은 계열이었다). 해석하지 못하면 실행하지 않는다.
    "claude.oauth": Rule(list_args=("GET", "/v1/models"), parser="anthropic", fetch="api", requires_model=True, default_tier=LIGHT,
                         id_re=(re.compile(r"^claude-(?P<group>[a-z]+)-(?P<ver>\d+(?:-\d{1,2})?)(?:-\d{8})?$"),
                                re.compile(r"^claude-(?P<ver>\d+(?:-\d{1,2})?)-(?P<group>[a-z]+)(?:-\d{8})?$")),
                         group_tiers={"haiku": LIGHT, "sonnet": MEDIUM, "opus": HIGH},
                         legacy={"haiku": LIGHT, "sonnet": MEDIUM, "opus": HIGH}),
    # SIWC 모델 목록(`GET https://api.openai.com/v1/models`, 사용자 토큰): `{"models":[{slug, display_name, visibility, supported_in_api,
    # supported_reasoning_levels}]}`(codex 목록과 같은 모양). visibility 가 list 이고 supported_in_api 가 거짓이 아닌 항목만. 계열·깊이 규칙은 codex 와 같다.
    # Responses API 는 모델이 필수라(모델 없이 보내는 제공자 기본이 없다) 기본 단계는 라이트 단계(luna)를 따르고(codex.cli 기본과 같은 자리, 사용자 지시 2026-12-09), 해석하지 못하면 실행하지 않는다(model_unresolved). 깊이 기본은 정하지 않는다.
    "openai.siwc": Rule(list_args=("GET", "/v1/models"), parser="siwc", fetch="api", requires_model=True, default_tier=LIGHT,
                        id_re=re.compile(rf"^gpt-{_VER}-(?P<group>[a-z][a-z0-9]*)$"),
                        group_tiers={"luna": LIGHT, "sol": MEDIUM, "astra": HIGH},
                        effort_mode="param", efforts=("low", "medium", "high", "xhigh")),
}


def tiered(route_id) -> bool:
    return route_id in RULES


def is_listing(route_id) -> bool:
    r = RULES.get(route_id)
    return r is not None and bool(r.list_args)


def valid_tier(value) -> bool:
    return isinstance(value, str) and value in TIERS


# ---------- 목록 읽기(출력 문자열 → Entry 목록) ----------
def _match(route_id: str, model_id):
    rule = RULES.get(route_id)
    if rule is None or rule.id_re is None or not isinstance(model_id, str):
        return None
    for pat in (rule.id_re if isinstance(rule.id_re, tuple) else (rule.id_re,)):
        m = pat.match(model_id)
        if m is not None:
            return m
    return None


def describe(route_id: str, model_id: str) -> tuple | None:
    """모델 id 에서 (버전 튜플, 묶음 이름). 모양이 다르면 None. 버전은 숫자 비교(6.2 > 6.1 > 6). 묶음은 모델 크기를 가르는 이름(계열)이다."""
    m = _match(route_id, model_id)
    if m is None:
        return None
    return tuple(int(x) for x in re.split(r"[.-]", m.group("ver"))), m.group("group")


def effort_of(route_id: str, model_id) -> str | None:
    """suffix 형 Route 의 모델 id 에 든 추론 깊이(접미사). 그 Route 의 깊이 목록 밖 접미사나 다른 모양은 None."""
    rule, m = RULES.get(route_id), _match(route_id, model_id)
    if rule is None or m is None or rule.effort_mode != "suffix" or "effort" not in m.re.groupindex:
        return None
    e = m.group("effort")
    return e if e in rule.efforts else None


def _clean(s, limit=ID_MAX) -> str:
    return " ".join(str(s).split())[:limit]


def parse_codex(text, api_only: bool = False) -> tuple | None:
    """`codex debug models` 의 JSON `{"models":[{slug, display_name, visibility, …}]}`. visibility 가 list 인 항목만
    (api_only 면 `supported_in_api` 가 거짓인 항목도 뺀다). JSON 이 아니거나 읽을 항목이 하나도 없으면 None(실패로 본다)."""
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
        if not isinstance(it, dict) or it.get("visibility") != "list" or (api_only and it.get("supported_in_api") is False):
            continue
        slug = it.get("slug")
        if not isinstance(slug, str) or not slug or len(slug) > ID_MAX or not slug.isascii() or not slug.isprintable() or " " in slug:
            continue
        name = it.get("display_name")
        out.append(Entry(slug, _clean(name) if isinstance(name, str) and name.strip() else slug, None, _levels(it.get("supported_reasoning_levels"))))
    return tuple(out) or None


def _levels(v) -> tuple | None:
    """`supported_reasoning_levels`(`[{"effort": "low", …}, …]` 또는 문자열 목록) → 깊이 이름 튜플. 읽지 못하면 None(모른다)."""
    if not isinstance(v, list):
        return None
    out = []
    for x in v[:16]:
        e = x.get("effort") if isinstance(x, dict) else x
        if isinstance(e, str) and e.isascii() and e.isidentifier() and e not in out:
            out.append(e)
    return tuple(out)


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


def _created(v) -> float | None:
    """`created_at`(RFC 3339 문자열 또는 초 단위 숫자) → 초. 읽지 못하면 None."""
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v) if v > 0 else None
    if isinstance(v, str):
        try:
            return datetime.fromisoformat(v.strip().replace("Z", "+00:00")).timestamp()
        except (ValueError, OverflowError, OSError):
            return None
    return None


def parse_anthropic(text) -> tuple | None:
    """Models API 응답 JSON `{"data":[{"type":"model","id","display_name","created_at"}], …}`(최상위 배열도 받는다). 읽을 항목이 없으면 None."""
    if not isinstance(text, str):
        return None
    try:
        doc = json.loads(text)
    except ValueError:
        return None
    items = doc.get("data") if isinstance(doc, dict) else doc
    if not isinstance(items, list):
        return None
    out = []
    for it in items[:LIST_MAX]:
        if not isinstance(it, dict):
            continue
        mid = it.get("id")
        if not isinstance(mid, str) or not mid or len(mid) > ID_MAX or not mid.isascii() or not mid.isprintable() or " " in mid:
            continue
        name = it.get("display_name")
        out.append(Entry(mid, _clean(name) if isinstance(name, str) and name.strip() else mid, _created(it.get("created_at"))))
    return tuple(out) or None


def parse_siwc(text) -> tuple | None:
    """SIWC `GET /v1/models` 본문(codex 목록과 같은 모양). `supported_in_api` 가 거짓인 항목은 뺀다."""
    return parse_codex(text, api_only=True)


PARSERS = {"codex": parse_codex, "agy": parse_agy, "anthropic": parse_anthropic, "siwc": parse_siwc}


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
def _newer(ver, e, cur_ver, cur) -> bool:
    """후보가 지금 고른 것보다 최신인가. 둘 다 출시 시각이 있고 다르면 시각, 아니면 버전 숫자(같으면 먼저 나온 것을 둔다)."""
    a, b = getattr(e, "created", None), getattr(cur, "created", None)
    if a is not None and b is not None and a != b:
        return a > b
    return ver > cur_ver


def _groups(route_id: str, entries) -> dict:
    """계열 → [(버전, 깊이 접미사 또는 None, Entry)]. id 모양이 맞는 항목만."""
    out: dict = {}
    for e in entries or ():
        d = describe(route_id, getattr(e, "id", None))
        if d is not None:
            out.setdefault(d[1], []).append((d[0], effort_of(route_id, e.id), e))
    return out


def _group_for(rule: Rule, groups: dict, tier: str) -> str | None:
    """단계가 가리키는 계열. 계열이 하나뿐이고 규칙이 허용하면 모든 단계(기본 포함)가 그 계열이다. 아니면 표(`group_tiers`)로, 표에 없으면 None."""
    if rule.sole_group_all_tiers and len(groups) == 1:
        return next(iter(groups))
    if tier == DEFAULT:
        return None
    if rule.tier_groups:
        return next((g for g in rule.tier_groups.get(tier, ()) if g in groups), None)
    cands = [g for g in groups if rule.group_tiers.get(g) == tier]
    return max(cands, key=lambda g: max(v for v, _x, _e in groups[g])) if cands else None


def _newest(groups: dict, fam: str, suffix: str):
    """계열 `fam` 에서 깊이 접미사가 `suffix` 인 항목 중 가장 최신. 없으면 None."""
    best = None
    for ver, eff, e in groups.get(fam, ()):
        if eff == suffix and (best is None or _newer(ver, e, best[0], best[1])):
            best = (ver, e)
    return best[1] if best else None


def _wants(rule: Rule, tier: str, effort: str) -> tuple:
    """고를 깊이 접미사 후보(앞에서부터). 깊이를 정했으면 그것 하나, default 면 그 단계의 `tier_efforts`(없으면 `default_effort`)."""
    if effort != EFFORT_DEFAULT:
        return (effort,)
    w = rule.tier_efforts.get(tier, rule.default_effort)
    return tuple(w) if isinstance(w, (tuple, list)) else ((w,) if w else ())


def _light_order(rule: Rule, groups: dict) -> list:
    """가벼운 쪽 폴백에서 볼 계열 순서: 단계 표(`tier_groups`)의 가벼움→보통→높음 순서로 나온 계열, 그다음 표에 없는 계열(목록 순서)."""
    out = []
    for t in (LIGHT, MEDIUM, HIGH):
        for g in rule.tier_groups.get(t, ()):
            if g in groups and g not in out:
                out.append(g)
    return out + [g for g in groups if g not in out]


def pick_suffix(route_id: str, entries, tier: str, effort: str = EFFORT_DEFAULT):
    """suffix 형 Route(agy): 단계가 가리키는 계열에서 깊이 접미사 후보(`_wants`)가 맞는 항목 중 가장 최신. 기본 단계는 `default_tier` 를 따른다.
    단계의 계열이나 그 깊이가 목록에 없고 `default_tier` 가 있으면 가벼운 쪽으로 푼다: `_light_order` 의 계열에서 기본 단계의 깊이 후보
    (깊이를 정했으면 그 깊이). 그래도 없으면 None(모델 인자 없음)."""
    rule = RULES.get(route_id)
    if rule is None or rule.effort_mode != "suffix":
        return None
    groups = _groups(route_id, entries)
    if not groups:
        return None
    t = rule.default_tier if tier == DEFAULT and rule.default_tier else tier
    fam = _group_for(rule, groups, t)
    if fam is not None:
        for w in _wants(rule, t, effort):
            e = _newest(groups, fam, w)
            if e is not None:
                return e
    if not rule.default_tier:
        return None
    wants = _wants(rule, rule.default_tier, effort)
    for g in _light_order(rule, groups):
        for w in wants:
            e = _newest(groups, g, w)
            if e is not None:
                return e
    return None


def pick(route_id: str, entries, effort: str = EFFORT_DEFAULT) -> dict:
    """단계(light·medium·high) → Entry. 같은 단계에 대응하는 항목 중 가장 최신(`_newer`), 같으면 목록에서 먼저 나온 것. 대응하지 못한 단계는 키가 없다.
    suffix 형(agy)은 단계가 가리키는 계열 안에서 깊이 `effort`(default 면 `default_effort`)의 접미사를 가진 항목이다."""
    rule = RULES.get(route_id)
    if rule is None:
        return {}
    if rule.effort_mode == "suffix":
        got = {t: pick_suffix(route_id, entries, t, effort) for t in (LIGHT, MEDIUM, HIGH)}
        return {t: e for t, e in got.items() if e is not None}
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
        if cur is None or _newer(ver, e, cur[0], cur[1]):
            best[tier] = (ver, e)
    return {t: e for t, (_v, e) in best.items()}


def allowed_levels(route_id: str, entries, model_id) -> frozenset:
    """param 형 목록 Route(codex)에서 깊이로 걸 수 있는 값. 고른 모델이 있으면 그 모델의 `levels`, 없으면(기본 단계·해석 못 함) 목록 전체가 공통으로 지원하는 값.
    목록이 깊이를 알려 주지 않았으면 빈 집합(덮어쓰지 않는다)."""
    rule = RULES.get(route_id)
    if rule is None:
        return frozenset()
    es = tuple(entries or ())
    if model_id:
        e = next((x for x in es if getattr(x, "id", None) == model_id), None)
        lv = getattr(e, "levels", None)
        return frozenset(lv) & frozenset(rule.efforts) if lv is not None else frozenset()
    if not es or any(getattr(x, "levels", None) is None for x in es):
        return frozenset()
    common = frozenset.intersection(*[frozenset(x.levels) for x in es])
    return common & frozenset(rule.efforts)


def resolve_pair(route_id: str, tier: str, effort: str = EFFORT_DEFAULT, entries=None, service_default: str | None = None) -> tuple:
    """(모델, 표시 이름, 종류, 깊이 값, 깊이 종류). 모델 종류: default | alias | listed | fallback | unresolved. 목록의 신선도(live/cache)는 호출자가 정한다.
    깊이 종류: `default`(덮어쓰지 않음) | `applied`(깊이 값을 건다) | `fallback`(요청했지만 걸 수 없어 덮어쓰지 않는다).

    - 기본 단계: `default_tier` 가 있는 Route 는 그 단계를 따른다. 서비스 기본이 있는 Route 는 그 값(별칭), 아니면 모델 없음(제공자 기본).
    - 별칭형: 고정 별칭. 목록형: `pick`. 모르는 단계·Route 는 fallback(`requires_model` Route 는 unresolved).
    - 깊이: `param` 형은 모델과 따로 건다(목록 Route 는 고른 모델이 지원하는 값만, 고정 Route 는 규칙의 값). 깊이를 정하지 않았으면 그 단계(기본 단계는
      `default_tier`)의 `tier_efforts` 후보 중 고른 모델이 지원하는 첫 값을 건다(후보가 없으면 default, 모델을 풀지 못했거나 하나도 지원하지 않으면 fallback). `suffix` 형은 모델 id 의 접미사로 고른다
      (그래서 크기와 깊이가 함께 모델을 정한다; `default_tier` 가 없는 Route 에서 크기가 default 이고 깊이도 default 면 모델 인자를 붙이지 않는다). 깊이 축이 없는 Route 는 요청해도 fallback."""
    rule = RULES.get(route_id)
    ask = effort if effort in EFFORTS and effort != EFFORT_DEFAULT else None
    if rule is None or tier not in TIERS:
        return None, None, SRC_FALLBACK, None, "fallback" if ask else "default"
    miss = SRC_UNRESOLVED if rule.requires_model else SRC_FALLBACK
    unsupported = ask is not None and ask not in rule.efforts
    ask_ok = None if unsupported else ask
    bad = "fallback" if ask else "default"
    if rule.effort_mode == "suffix":
        if tier == DEFAULT and ask_ok is None and not rule.default_tier:
            return None, None, SRC_DEFAULT, None, bad
        t = rule.default_tier if tier == DEFAULT and rule.default_tier else tier
        e = pick_suffix(route_id, entries, t, ask_ok or EFFORT_DEFAULT) if rule.list_args else None
        if e is None:
            return None, None, miss, None, bad
        if ask_ok:
            return e.id, e.label, "listed", ask_ok, "applied"
        return e.id, e.label, "listed", effort_of(route_id, e.id), bad
    t = tier
    model = label = None
    kind = miss
    if tier == DEFAULT:
        if rule.default_tier:
            t = rule.default_tier
        elif rule.service_default and service_default:
            model, label, kind = service_default, service_default, SRC_ALIAS
            t = None
        else:
            model, label, kind = None, None, SRC_DEFAULT
            t = None
    if t is not None:
        alias = rule.aliases.get(t)
        if alias:
            model, label, kind = alias, alias, SRC_ALIAS
        elif rule.list_args:
            e = pick(route_id, entries).get(t)
            if e is not None:
                model, label, kind = e.id, e.label, "listed"
    if ask_ok is None:
        wants = _wants(rule, t, EFFORT_DEFAULT) if ask is None and t is not None else ()
        if not wants:
            return model, label, kind, None, bad
        if rule.list_args:          # 모델을 풀지 못했으면(목록 없음) 기본 깊이도 걸지 않는다: 제공자 기본 모델·깊이
            allowed = allowed_levels(route_id, entries, model) if model else frozenset()
        else:
            allowed = frozenset(rule.efforts)
        w = next((x for x in wants if x in allowed), None)
        return (model, label, kind, w, "applied") if w else (model, label, kind, None, "fallback")
    if rule.list_args:
        ok = ask_ok in allowed_levels(route_id, entries, model)
    else:
        ok = True
    return (model, label, kind, ask_ok, "applied") if ok else (model, label, kind, None, "fallback")


def exec_effort(route_id: str, er: EffortResolution) -> str | None:
    """실행기에 인자로 넘길 깊이: param 형 Route 에서 실제로 걸린 값만(suffix 형은 모델 id 에 들어 있어 따로 넘기지 않는다)."""
    rule = RULES.get(route_id)
    return er.value if rule is not None and rule.effort_mode == "param" and er.source not in ("default", SRC_FALLBACK) else None


def resolve_static(route_id: str, tier: str, entries=None, service_default: str | None = None) -> tuple:
    """(모델, 표시 이름, 종류): 깊이를 걸지 않은(default) `resolve_pair` 의 앞 셋."""
    return resolve_pair(route_id, tier, EFFORT_DEFAULT, entries, service_default)[:3]


# ---------- 예전 저장값 → 단계 ----------
def legacy_tier(route_id: str, value) -> str | None:
    """예전에 저장된 모델 값을 단계로 옮긴다. 단계 id 는 그대로, 옮길 수 없으면 None(버리고 기본으로).
    claude 별칭·`claude-*` 는 낱말(haiku·sonnet·opus)로, `gemini-*` 는 크기 기본(깊이는 접미사 `legacy_effort`)으로, codex 의 `None` 은 기본 단계로 본다."""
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
        return DEFAULT if rule.effort_mode == "suffix" else rule.group_tiers.get(d[1])     # 접미사가 깊이인 Route 의 예전 모델 id 는 크기를 기본으로(깊이는 legacy_effort)
    return None


def legacy_effort(route_id: str, value) -> str | None:
    """예전에 저장된 모델 id 에 든 깊이(suffix 형 Route 의 접미사: 예전 `gemini-4-hydrogen-high` → `high`). 없으면 None."""
    return effort_of(route_id, value) if isinstance(value, str) else None


def exact_alias_tier(route_id: str, value) -> str | None:
    """받은 값이 그 Route 의 예전 별칭 그대로(예: claude.cli 의 haiku·sonnet·opus)이면 단계. 부분 일치는 보지 않는다(API·질의 옵션 호환용)."""
    rule = RULES.get(route_id)
    return rule.legacy.get(value) if rule is not None and isinstance(value, str) else None
