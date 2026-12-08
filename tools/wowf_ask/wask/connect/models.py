"""모델 단계 표(docs/36e 2.5). 설정·API·화면이 말하는 모델은 **단계**(`default`·`light`·`medium`·`high`)이고, 모든 Route 가 같은 id 를 쓴다.
실제 모델 id 는 코드에 두지 않는다(단계 → 제공자 실시간 해석은 `model_tiers`·`model_directory`, 런타임이 `Resolved.model` 에 넣는다).

등급 `class`(`cli_default` 기본, `fast` 라이트, `standard` 미디엄, `deep` 하이)는 화면 라벨이다. 하네스의 tier(deep, fast, salvage)와 다른 축이고,
고른 단계 하나를 서비스가 부르는 모든 tier 에 쓴다(A-10). 해석한 모델 id 는 답 캐시 서명에 들어간다(같은 경로라도 모델이 다르면 답을 다시 만든다).

`FIXED`: 단계 해석 규칙이 없는 Route 의 고정 id 표(`claude.oauth`). 이 Route 는 어댑터가 없어 고를 수 없다(`routes.ADAPTERS`).
"""
from __future__ import annotations

from dataclasses import dataclass

from wask.connect import model_tiers as mt


@dataclass(frozen=True)
class ModelEntry:
    id: str | None
    label: str
    cls: str                # fast | standard | deep | cli_default
    default: bool = False


FIXED: dict = {
    "claude.oauth": (
        ModelEntry("claude-haiku-5-5", "빠름", "fast", True),          # A-11
        ModelEntry("claude-sonnet-5-5", "표준", "standard"),
        ModelEntry("claude-opus-5-5", "깊음", "deep"),
    ),
}
# 이 Route 를 만들 때는 Models API 목록 조회로 같은 단계 해석을 쓴다 [미검증: 어댑터가 없어 목록 조회·모델 접근 조건을 확인하지 못했다, 36e K-04].

TIER_ENTRIES: tuple = tuple(ModelEntry(t, mt.TIER_LABELS[t], mt.TIER_CLASS[t], t == mt.DEFAULT) for t in mt.TIERS)

DROP = object()         # migrate 가 "버린다"를 돌려주는 값


def models_for(route_id: str) -> tuple:
    if mt.tiered(route_id):
        return TIER_ENTRIES
    return FIXED.get(route_id, ())


def default_model(route_id: str) -> str | None:
    for m in models_for(route_id):
        if m.default:
            return m.id
    return None


def valid_model(route_id: str, model) -> bool:
    """그 Route 의 선택지에 있는 값인가(단계 id, 고정 표 Route 는 모델 id)."""
    return any(m.id == model for m in models_for(route_id))


def migrate(route_id: str, value):
    """파일에서 읽은 예전 값을 지금 선택지의 값으로(단계 id 는 그대로). 옮길 수 없으면 `DROP`."""
    if mt.tiered(route_id):
        t = mt.legacy_tier(route_id, value)
        return DROP if t is None else t
    return value if valid_model(route_id, value) else DROP


def canonical(route_id: str, value):
    """받은 값이 예전 별칭(정확히 일치)이면 단계로, 아니면 그대로(그 뒤 `valid_model` 이 판정한다). 단계 id 가 아닌 임의 문자열을 단계로 바꾸지 않는다."""
    if mt.tiered(route_id) and isinstance(value, str) and not mt.valid_tier(value):
        t = mt.exact_alias_tier(route_id, value)
        return value if t is None else t
    return value


def view(route_id: str, resolve=None) -> list:
    """`GET /api/providers` 의 models 목록. `resolve(route_id, tier) -> Resolution` 이 있으면 `resolved` 를 채운다
    (없으면 해석하지 않은 모양: 단계 Route 는 fallback, 고정 표 Route 는 그 id)."""
    out = []
    for m in models_for(route_id):
        if mt.tiered(route_id):
            res = resolve(route_id, m.id) if resolve is not None else mt.Resolution(None, None, mt.SRC_DEFAULT if m.id == mt.DEFAULT else mt.SRC_FALLBACK)
        else:
            res = mt.Resolution(m.id, None, mt.SRC_FIXED)
        out.append({"id": m.id, "label": m.label, "class": m.cls, "default": m.default, "resolved": res.view()})
    return out
