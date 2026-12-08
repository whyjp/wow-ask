"""모델 단계 표(docs/36e 2.5). 설정·API·화면이 말하는 모델은 **단계**(`default`·`light`·`medium`·`high`)이고, 모든 Route 가 같은 id 를 쓴다.
실제 모델 id 는 코드에 두지 않는다(단계 → 제공자 실시간 해석은 `model_tiers`·`model_directory`, 런타임이 `Resolved.model` 에 넣는다).

두 번째 축은 **추론 깊이**(`default·low·medium·high·xhigh`, 화면 "기본·낮음·중간·높음·최고")다. 모델 크기(단계)와 독립이고 Route 가 지원하는 깊이만 낸다
(`efforts_for`, 규칙 표의 `Rule.efforts`). 깊이를 모르는 Route(`claude.oauth`)는 목록이 비어 있다.

등급 `class`(`cli_default` 기본, `fast` 라이트, `standard` 미디엄, `deep` 하이)는 화면 라벨이다. 하네스의 tier(deep, fast, salvage)와 다른 축이고,
고른 단계 하나를 서비스가 부르는 모든 tier 에 쓴다(A-10). 해석한 모델 id 는 답 캐시 서명에 들어간다(같은 경로라도 모델이 다르면 답을 다시 만든다).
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


@dataclass(frozen=True)
class EffortEntry:
    id: str
    label: str
    default: bool = False


def _effort_entries(rule) -> tuple:
    if rule is None or not rule.efforts:
        return ()
    return tuple(EffortEntry(e, mt.EFFORT_LABELS[e], e == mt.EFFORT_DEFAULT) for e in mt.EFFORTS if e == mt.EFFORT_DEFAULT or e in rule.efforts)


TIER_ENTRIES: tuple = tuple(ModelEntry(t, mt.TIER_LABELS[t], mt.TIER_CLASS[t], t == mt.DEFAULT) for t in mt.TIERS)

DROP = object()         # migrate 가 "버린다"를 돌려주는 값


def models_for(route_id: str) -> tuple:
    return TIER_ENTRIES if mt.tiered(route_id) else ()


def efforts_for(route_id: str) -> tuple:
    """그 Route 가 내는 추론 깊이 선택지(기본 포함). 깊이 축이 없는 Route 는 빈 튜플."""
    return _effort_entries(mt.RULES.get(route_id))


def default_effort(route_id: str) -> str:
    return mt.EFFORT_DEFAULT


def valid_effort(route_id: str, effort) -> bool:
    """깊이 값이 그 Route 에서 받을 수 있는가. `default` 는 모든 Route 가 받는다(덮어쓰지 않음)."""
    return effort == mt.EFFORT_DEFAULT or any(e.id == effort for e in efforts_for(route_id))


def default_model(route_id: str) -> str | None:
    for m in models_for(route_id):
        if m.default:
            return m.id
    return None


def valid_model(route_id: str, model) -> bool:
    """그 Route 의 선택지에 있는 값인가(단계 id)."""
    return any(m.id == model for m in models_for(route_id))


def migrate(route_id: str, value):
    """파일에서 읽은 예전 값을 지금 선택지의 값으로(단계 id 는 그대로). 옮길 수 없으면 `DROP`."""
    t = mt.legacy_tier(route_id, value)
    return DROP if t is None else t


def migrate_effort(route_id: str, value):
    """예전 모델 저장값에 든 깊이(agy 의 예전 모델 id 접미사). 없으면 None."""
    return mt.legacy_effort(route_id, value)


def canonical(route_id: str, value):
    """받은 값이 예전 별칭(정확히 일치)이면 단계로, 아니면 그대로(그 뒤 `valid_model` 이 판정한다). 단계 id 가 아닌 임의 문자열을 단계로 바꾸지 않는다."""
    if mt.tiered(route_id) and isinstance(value, str) and not mt.valid_tier(value):
        t = mt.exact_alias_tier(route_id, value)
        return value if t is None else t
    return value


def effort_view(route_id: str, resolve=None) -> list:
    """`GET /api/providers` 의 efforts 목록(Route 가 지원하는 깊이만; 없으면 빈 목록). `resolve(route_id, effort) -> EffortResolution` 이 있으면 `resolved` 를 채운다."""
    out = []
    for e in efforts_for(route_id):
        res = resolve(route_id, e.id) if resolve is not None else mt.EffortResolution(None, "default" if e.default else mt.SRC_FALLBACK)
        out.append({"id": e.id, "label": e.label, "default": e.default, "resolved": res.view()})
    return out


def view(route_id: str, resolve=None) -> list:
    """`GET /api/providers` 의 models 목록. `resolve(route_id, tier) -> Resolution` 또는 `(Resolution, EffortResolution)` 이 있으면 `resolved` 를 채운다
    (없으면 해석하지 않은 모양: 기본 단계는 default, 그 밖은 fallback(모델 인자가 필수인 Route 는 unresolved)).
    깊이 해석을 함께 받으면 그 단계에서 실행 인자로 걸리는 깊이를 `resolved.effort` 로 둔다(걸지 않으면 None)."""
    out = []
    for m in models_for(route_id):
        er = None
        if resolve is not None:
            res = resolve(route_id, m.id)
            if isinstance(res, tuple):
                res, er = res
        else:
            miss = mt.SRC_UNRESOLVED if mt.RULES[route_id].requires_model else mt.SRC_FALLBACK
            res = mt.Resolution(None, None, mt.SRC_DEFAULT if m.id == mt.DEFAULT and not mt.RULES[route_id].requires_model else miss)
        rv = res.view()
        fb = mt.RULES[route_id].fallback_label if route_id in mt.RULES else None
        if fb and rv.get("model") is None:
            rv["label"] = fb                     # 모델 인자 없이 도는 방식이 제공자 기본과 다른 Route(agy 의 --effort low)는 그 이름을 보인다
        if er is not None:
            rv["effort"] = mt.exec_effort(route_id, er)
        out.append({"id": m.id, "label": m.label, "class": m.cls, "default": m.default, "resolved": rv})
    return out
