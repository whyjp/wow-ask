"""모델 카탈로그(docs/36e 2.5). 정적 표이고 CLI 에서 목록을 질의하지 않는다.

등급 `class`(fast 빠름, standard 표준, deep 깊음)는 화면 라벨이다. 하네스의 tier(deep, fast, salvage)와 다른 축이고,
고른 모델 하나를 서비스가 부르는 모든 tier 에 쓴다(A-10). 모델 id `None` 은 실행기에 모델을 지정하지 않는다는 뜻이고, 지금 카탈로그의 모든 경로는 기본 모델 id 를 가진다.
모델 id 는 답 캐시 서명에 들어간다(같은 경로라도 모델이 다르면 답을 다시 만든다).
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ModelEntry:
    id: str | None
    label: str
    cls: str                # fast | standard | deep
    default: bool = False


CATALOG: dict = {
    "claude.oauth": (
        ModelEntry("claude-haiku-5-5", "빠름", "fast", True),          # A-11
        ModelEntry("claude-sonnet-5-5", "표준", "standard"),
        ModelEntry("claude-opus-5-5", "깊음", "deep"),
    ),
    "claude.cli": (
        ModelEntry("haiku", "빠름", "fast", True),                     # 현행 claude_runner.MODEL
        ModelEntry("sonnet", "표준", "standard"),
        ModelEntry("opus", "깊음", "deep"),
    ),
    "gemini.agy": (
        ModelEntry("gemini-4-hydrogen-low", "빠름", "fast", True),      # `agy models` 의 네 모델(1.5.26 [관찰]). 모델 지정은 `--model <id>`
        ModelEntry("gemini-4-hydrogen-medium", "표준", "standard"),
        ModelEntry("gemini-4-hydrogen-high", "깊음", "deep"),
        ModelEntry("gemini-4-hydrogen-xhigh", "최고 깊이", "deep"),   # 등급 라벨은 깊음과 같고(deep) 화면 라벨만 다르다
    ),
    "codex.cli": (
        ModelEntry("gpt-6-luna", "빠름", "fast", True),                 # `codex debug models` 의 노출 목록 [관찰]: 쉬운 작업용 빠르고 저렴한 모델. 모델 지정은 `-m <id>`
        ModelEntry("gpt-6.2-sol", "표준", "standard"),                  # 코딩과 일상 작업의 기본 모델
        ModelEntry("gpt-6.2-astra", "깊음", "deep"),                    # 복잡한 코딩용 가장 능력 있는 모델
    ),
}


def models_for(route_id: str) -> tuple:
    return CATALOG.get(route_id, ())


def default_model(route_id: str) -> str | None:
    for m in models_for(route_id):
        if m.default:
            return m.id
    return None


def valid_model(route_id: str, model) -> bool:
    """카탈로그에 있는 모델 id 인가(None 은 그 Route 에 `None` 항목이 있을 때만)."""
    return any(m.id == model for m in models_for(route_id))


def view(route_id: str) -> list:
    """`GET /api/providers` 의 models 목록."""
    return [{"id": m.id, "label": m.label, "class": m.cls, "default": m.default} for m in models_for(route_id)]
