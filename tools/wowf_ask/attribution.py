"""출처 표시 한 곳: 도구 결과에 특정 출처의 파생 값이 실제로 들어왔을 때만 답 하단 출처(`src`)와 대시보드 `sources` 에 라벨을 붙인다.

- 태그(도구 결과 JSON 에 들어 있는 문자열) → 표시 라벨, 링크. 새 출처는 `TABLE` 에 한 줄 추가한다.
- 도구를 호출만 하고 그 출처의 값이 결과에 없으면 표시하지 않는다(태그가 결과에 있을 때만 값이 있다고 본다).
- `src` 는 모델이 쓰는 60자 이하 문자열이다. 라벨을 붙이면서 넘치면 앞쪽(모델이 쓴 부분)을 줄이고 라벨은 자르지 않는다.
- 도구 결과(wowlocal, prefetch 포함)만 본다. 캐시에는 라벨이 붙은 src/sources 가 저장되므로 캐시 적중에도 보존된다.
"""
from __future__ import annotations

import json

SRC_MAX = 60
TABLE = (
    # (결과에 들어 있는 태그, 표시 라벨, 링크)
    ("Leatrix Maps (Leatrix)", "리트릭스맵 (Leatrix)", "https://www.curseforge.com/wow/addons/leatrix-maps"),
)


def _text(ev) -> str:
    body = ev.get("body") if isinstance(ev, dict) else ev
    if body is None and isinstance(ev, dict):
        body = ev.get("text")
    if isinstance(body, str):
        return body
    try:
        return json.dumps(body, ensure_ascii=False)
    except (TypeError, ValueError):
        return ""


def labels_for(events) -> list[tuple[str, str]]:
    """도구 결과 이벤트들(`{name, body, ok}`)에서 값이 쓰인 출처의 (라벨, 링크). 실패한 호출은 제외, 순서는 TABLE 순."""
    texts = [_text(e) for e in events or [] if not isinstance(e, dict) or e.get("ok", True) is not False]
    return [(label, url) for tag, label, url in TABLE if any(tag in t for t in texts)]


def merge_src(src: str, labels: list[str], limit: int = SRC_MAX) -> str:
    """src 뒤에 라벨을 붙인다(이미 있으면 그대로). 넘치면 src 앞부분을 줄인다."""
    src = (src or "").strip()
    add = [x for x in labels if x not in src]
    if not add:
        return src[:limit]
    tail = ", ".join(add)
    room = limit - len(tail) - (2 if src else 0)
    if room <= 0:
        return tail[:limit]
    head = src if len(src) <= room else src[:max(room - 1, 0)].rstrip(", ") + "…"
    return (head + ", " if head else "") + tail


def apply(res: dict, events) -> list[str]:
    """res(`src`, `sources`)를 제자리에서 고친다. 붙인 라벨 목록을 돌려준다."""
    found = labels_for(events)
    if not found or not isinstance(res, dict):
        return []
    labels = [l for l, _ in found]
    res["src"] = merge_src(str(res.get("src") or ""), labels)
    srcs = [s for s in (res.get("sources") or []) if isinstance(s, dict)]
    have = {s.get("title") for s in srcs}
    for label, url in found:
        if label not in have:
            srcs.append({"title": label, "url": url})
    res["sources"] = srcs
    return labels
