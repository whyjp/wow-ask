"""정규 이벤트 → 대시보드·진행 표시 이벤트(하네스 쪽 파생).

실행기는 정규 이벤트(executors/base.py)만 낸다. 대시보드, progress.py, grounding.py, service.py 와 시험이 읽는 모양
(`init`, `tool_use`, `tool_result`, `text`, `thinking`, `result`, `mark`)은 여기서 한 번만 만든다.
`wowdb.` 접두 변환 같은 화면 규칙도 이 파생 단계의 몫이다.
"""
from __future__ import annotations

import json
import re

try:
    from prompts import MCP_NAME
except ImportError:  # pragma: no cover
    from .prompts import MCP_NAME


def short(v, n: int) -> str:
    t = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
    t = re.sub(r"\s+", " ", t).strip()
    return t if len(t) <= n else t[: n - 1] + "…"


def to_dashboard(cev: dict, with_body: bool = False) -> list:
    """정규 이벤트 하나 → 화면 이벤트 0개 이상. with_body=True 이면 tool_result 에 도구 이름과 본문을 붙인다(서비스가 확인된 사실을 만든다)."""
    t = cev.get("type")
    if t == "session":
        return [{"type": "init", "model": cev.get("model"), "tools": cev.get("n_tools")}]
    if t == "tool_start":
        name = str(cev.get("name") or "")
        return [{"type": "tool_use", "id": cev.get("id"), "name": name.replace(f"mcp__{MCP_NAME}__", "wowdb."),
                 "input": short(cev.get("input"), 240)}]
    if t == "tool_end":
        body = cev.get("body") or ""
        e = {"type": "tool_result", "id": cev.get("id"), "ok": bool(cev.get("ok")), "bytes": len(str(body).encode("utf-8"))}
        if with_body:
            e["name"], e["body"] = cev.get("name") or "", cev.get("body") if cev.get("body") is not None else ""
        return [e]
    if t == "text":
        return [{"type": "text", "text": short(cev.get("text", ""), 800)}]
    if t == "thinking":
        return [{"type": "thinking"}]
    if t == "final":
        return [{"type": "result", "ok": not cev.get("is_error"), "subtype": cev.get("subtype"),
                 "cost_usd": cev.get("cost_usd"), "ms": cev.get("ms"), "turns": cev.get("turns")}]
    if t == "mark":
        return [{"type": "mark", "name": cev.get("name")}]
    return []
