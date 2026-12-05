"""Claude CLI 어댑터: `claude -p` 의 stream-json 원시 이벤트를 정규 이벤트로 바꾼다.

하네스 모듈을 import 하지 않는다. 도구 이름과 이벤트 형식 같은 Claude 종속 지식은 이 파일 안에서 끝난다.
"""
from __future__ import annotations

import re

ANSWER_TOOL = "StructuredOutput"      # CLI 가 구조화 답(--json-schema)을 받는 가상 도구


# ---------------------------------------------------------------- 구조화 출력 거부 오류의 분류(내용 없이 종류와 경로만)
_REJECT_KINDS = (("parse", ("json", "parse", "unexpected token", "unterminated")),
                 ("max_items", ("maxitems", "more than", "too many", "too_big")),
                 ("max_length", ("maxlength", "longer than", "too long")),
                 ("min_items", ("minitems", "fewer than", "too_small")),
                 ("required", ("required",)),
                 ("additional", ("additional",)),
                 ("type", ("must be", "expected", "type")))
_REJECT_PATH = re.compile(r"(?:^|[\s'\"`(])((?:/[A-Za-z_][\w]*|/\d+){1,8}|(?:[A-Za-z_]\w*)(?:\.(?:[A-Za-z_]\w*|\d+)|\[\d+\]){1,8})")


def _kind_of(low: str) -> str:
    return next((k for k, keys in _REJECT_KINDS if any(s in low for s in keys)), "other")


def reject_kind(body) -> str:
    """구조화 출력 거부 오류를 종류와 경로만으로 줄인다(예: 'max_items /lines, type /report/table'). 200자 이하.
    JSON 파싱 실패 문구는 모델 출력 앞 200바이트를 인용하므로 'parse'만 남긴다. 모르는 형식도 종류만 남긴다(원문 저장 안 함)."""
    text = str(body or "")[:4000]
    low = text.lower()
    if "could not be parsed as json" in low or "you sent" in low:
        return "parse"
    if "required schema:" in low:       # 'Output does not match required schema: /a: msg, /b: msg' (경로와 개수만 담긴다)
        out = []
        for p in re.split(r",\s*(?=/)", text[low.index("required schema:") + len("required schema:"):]):
            m = _REJECT_PATH.search(" " + p.strip())
            out.append(_kind_of(p.lower()) + (" " + m.group(1) if m else ""))
        return ", ".join(dict.fromkeys(out))[:200]
    return _kind_of(low)


def body_text(body) -> str:
    """tool_result 의 content(문자열 또는 블록 목록)를 본문 문자열 하나로."""
    if isinstance(body, list):
        body = " ".join(str(x.get("text", "")) for x in body if isinstance(x, dict))
    return body if isinstance(body, str) else str(body or "")


def final_fields(outer: dict) -> dict:
    """`result` 봉투(raw dict)를 정규 `final` 이벤트로. 키가 없으면 None."""
    return {"type": "final", "is_error": outer.get("is_error"), "subtype": outer.get("subtype"),
            "data": outer.get("structured_output"), "text": outer.get("result"),
            "cost_usd": outer.get("total_cost_usd"), "ms": outer.get("duration_ms"), "turns": outer.get("num_turns")}


class RawEventParser:
    """원시 줄(dict) 하나를 정규 이벤트 목록으로 바꾼다. 줄마다 정규 이벤트가 하나 이상 나온다(없으면 heartbeat).

    상태: tool_use id → 이름, 묶음 번호(같은 message.id 의 도구는 한 묶음), 구조화 답 블록의 번호, 구조화 답 도구의 입력.
    trace=True 이면 줄의 첫 이벤트에 `trace`(원시 이벤트 종류, 블록 종류, message.id)를 붙인다(진단용, 내용 없음).
    """

    def __init__(self, trace: bool = False):
        self.trace = bool(trace)
        self.tool_names: dict = {}        # tool_use id(str) → 도구 이름
        self.so_inputs: dict = {}         # 구조화 답 도구의 tool_use id(str) → 모델이 쓴 입력 전체
        self._answer_open = False
        self._answer_index = None
        self._nb = 0
        self._mid_batch: dict = {}

    def feed(self, ev) -> list:
        if not isinstance(ev, dict):
            return [{"type": "heartbeat"}]
        out: list = []
        t = ev.get("type")
        msg = ev.get("message") or {}
        mid = msg.get("id") if isinstance(msg.get("id"), str) else None
        if t == "system" and ev.get("subtype") == "init":
            out.append({"type": "session", "model": ev.get("model"), "n_tools": len(ev.get("tools") or [])})
        elif t == "stream_event":
            out.extend(self._stream_event(ev))
        elif t in ("assistant", "user"):
            out.extend(self._message(t, msg, mid))
        elif t == "result":
            out.append(final_fields(ev))
        if not out:
            out.append({"type": "heartbeat"})
        if self.trace:
            content = msg.get("content") if isinstance(msg.get("content"), list) else []
            out[0]["trace"] = {"type": str(t), "blocks": [str(c.get("type")) for c in content if isinstance(c, dict)],
                               "message_id": mid}
        return out

    def _stream_event(self, ev: dict) -> list:
        se = ev.get("event") or {}
        cb = se.get("content_block") or {}
        if se.get("type") == "content_block_start" and cb.get("type") == "tool_use" and cb.get("name") == ANSWER_TOOL:
            self._answer_open, self._answer_index = True, se.get("index")
            return [{"type": "mark", "name": "compose_start"}]      # 새 구조화 답 시도의 시작: 하네스가 부분 필드를 새로 잡는다
        if se.get("type") == "content_block_delta" and self._answer_open and se.get("index") == self._answer_index:
            d = se.get("delta") or {}
            if d.get("type") == "input_json_delta":
                return [{"type": "partial", "delta": d.get("partial_json") or ""}]
        return []

    def _message(self, t: str, msg: dict, mid) -> list:
        content = msg.get("content")
        if not isinstance(content, list):
            return []
        out: list = []
        batch = self._mid_batch.get(mid) if mid else None
        for c in content:
            if not isinstance(c, dict):
                continue
            k = c.get("type")
            if k == "tool_use":
                name = str(c.get("name") or "")
                tid = c.get("id")
                answer = name == ANSWER_TOOL
                bt = None
                if t == "assistant" and tid:
                    self.tool_names[str(tid)] = name
                    if answer:
                        self.so_inputs[str(tid)] = c.get("input")
                    else:
                        if batch is None:           # 같은 message.id 의 도구는 이벤트가 쪼개져 와도 한 묶음
                            self._nb += 1
                            batch = self._nb
                            if mid:
                                self._mid_batch[mid] = batch
                        bt = batch
                out.append({"type": "tool_start", "id": tid, "name": name, "input": c.get("input"), "batch": bt,
                            "answer": answer})
            elif k == "tool_result":
                tid = c.get("tool_use_id")
                name = self.tool_names.get(str(tid), "")
                body = body_text(c.get("content"))
                if name == ANSWER_TOOL and c.get("is_error"):
                    out.append({"type": "schema_reject", "id": tid, "kind": reject_kind(body),
                                "input": self.so_inputs.get(str(tid))})
                out.append({"type": "tool_end", "id": tid, "name": name, "ok": not c.get("is_error"), "body": body,
                            "body_kind": "full", "answer": name == ANSWER_TOOL})
            elif k == "text" and t == "assistant":
                out.append({"type": "text", "text": c.get("text", "")})
            elif k == "thinking":
                out.append({"type": "thinking"})
        return out
