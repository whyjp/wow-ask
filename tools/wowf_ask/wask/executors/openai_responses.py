"""OpenAI Responses 전송 계층과 SIWC 실행기(docs/36g 5.2, 36a 4절). 표준 라이브러리만 쓴다. 경로 서명 재료(`openai.siwc`).

Sign in with ChatGPT(SIWC) 사용자 토큰으로 `POST https://api.openai.com/v1/responses` 를 부른다. 인증 헤더는 runtime 이 주입하는
credential provider(`credentials() -> dict`, `refresh() -> bool`)로만 받는다(연결 계층을 import 하지 않는다).

중립 블록 계약(W1, `ToolLoop` 과의 경계). ToolLoop 은 응답의 블록과 이력을 아래 모양으로만 다루고, 제공자 형식과의 변환은 전송이 맡는다.
    응답 블록   {"type": "text", "text"} | {"type": "thinking"} | {"type": "tool_use", "id", "name", "input"}
                (`tool_use` 가 tool_call 이다. id 는 결과를 짝짓는 값, name 은 정규 이름, input 은 객체 또는 풀지 못한 원문 문자열)
    이력        {"role": "user", "content": str} | {"role": "assistant", "content": <응답 블록 그대로>}
                | {"role": "user", "content": [{"type": "tool_result", "tool_use_id", "content": str, "is_error"?: True}]}
    도구 정의   {"name", "description", "input_schema"}. 강제 선택은 {"type": "tool", "name"}.
    usage       input_tokens, output_tokens, cache_creation_input_tokens, cache_read_input_tokens(이 전송은 cached_tokens 를 cache_read 로 옮긴다)
  Anthropic Messages 형식이 이 계약과 같아서 `anthropic_messages.py` 는 변환이 없다. 이 전송은 응답 항목마다 블록을 만들고 원래 항목을
  블록의 `raw` 에 붙여 둔다. 다음 요청에서 assistant 이력은 `raw` 를 되돌려 보내고(`function_call`, 암호화 추론 항목, 메시지),
  `tool_result` 는 `function_call_output`(call_id 로 짝짓는다)로 바꾼다.

요청 본문(공식 문서 "Preview limitations"):
- `store: false`, `stream: true`, `include: ["reasoning.encrypted_content"]`. 추론 깊이는 `reasoning.effort`(runtime 이 건 값만).
- 시스템 프롬프트는 하네스 바이트 그대로 `instructions`(기본) 또는 맨 앞 developer 메시지(설정 `system=developer`). `role: "system"` 항목은 보내지 않는다.
- 지원하지 않는 필드(`UNSUPPORTED_FIELDS`, 예: `max_output_tokens`·`temperature`·`previous_response_id`)는 보내지 않는다. 그래서 ToolLoop 의 `max_tokens` 는 쓰지 않는다.
- 도구는 함수 도구를 namespace 하나로 묶어 최상위 `tools` 에 넣는다(기본). 설정 `tools=additional_tools` 면 맨 앞 `additional_tools` 입력 항목으로,
  `tools=flat` 이면 묶지 않는다. 도구 스키마는 원본 그대로 `strict: false`, 답 도구(`StructuredOutput`)만 `codex_cli.to_strict` 로 바꿔 `strict: true`
  (바꿀 수 없으면 원본·`strict: false`). 함수 이름은 `^[A-Za-z0-9_-]{1,64}$` 이고 내장 도구 이름(`web_search` 등)과 겹치면 `wask_` 를 붙여 보낸다.
- 답 도구 강제(ToolLoop 의 마지막 턴): 기본은 그 요청에 답 도구만 넣고 `tool_choice: "required"`(설정 `force=named` 면 `{"type":"function","name"}`).

응답(SSE): `response.output_item.done` 항목을 모으고 `response.completed` 의 `output` 이 있으면 그것을 쓴다. `response.failed`·`error` 는 오류 코드로 분류하고,
`response.incomplete` 는 받은 항목으로 돌려준다(`stop_reason="incomplete:<사유>"`, 쓸 항목이 없으면 `incomplete` 오류). 끝 이벤트 없이 스트림이 끝나면 `transient_network`.
`IDLE_TIMEOUT_S`(60초) 동안 이벤트가 없으면 끊고 `transient_network`. 이벤트가 오면 실행 스레드가 `progress()`(실행기가 heartbeat 이벤트로 잇는다)를 부른다.

오류(`am.TransportError`, kind 는 질의 오류 분류 또는 분류 밖 코드). 예외에는 `code`(SIWC 오류 코드), `param`(400 의 error.param), `limit`(한도 신호) 속성을 붙인다.
본문·헤더·토큰은 예외 문구에 넣지 않는다. 401 은 refresh 한 번 뒤 재시도, 429 는 재시도하지 않는다, 5xx 는 한 번 더, 리다이렉트는 따르지 않는다, 허용 출처는
`https://api.openai.com` 만이다. 취소는 소켓을 닫는다(`am.MessagesTransport` 의 취소·자격 증명 처리를 그대로 쓴다).
"""
from __future__ import annotations

import http.client
import json
import re
import ssl
import threading
import time
from dataclasses import dataclass
from urllib.parse import urlsplit

from wask.executors import anthropic_messages as am
from wask.executors.base import WEB_FETCH, WEB_MCP_NAME, WEB_MCP_TOOL, Capabilities, web_mcp_from
from wask.executors.claude_cli import ANSWER_TOOL
from wask.executors.codex_cli import SchemaUnsupported, to_strict
from wask.executors.loop import LoopExecutor, ToolDef

API_ORIGIN = "https://api.openai.com"
RESPONSES_PATH = "/v1/responses"
MANAGE_USAGE_URL = "https://chatgpt.com/settings/usage"     # 사용량 조회 API 가 없어 사용자를 이 화면으로 보낸다(공식 문서 "Tracking usage")
ROUTE_ID = "openai_siwc"
CAPS = Capabilities(owns_tool_loop=False, structured="schema", partial=False, tool_events=True, web="client",
                    hard_isolation=True, cost="tokens")
IDLE_TIMEOUT_S = 60.0           # 이벤트 사이 최대 무응답(소켓 읽기 한도)
MAX_STREAM_BYTES = 16 << 20     # 스트림 전체 상한
MAX_LINE_BYTES = 8 << 20        # SSE 한 줄 상한
MAX_ERROR_BODY = 64 << 10       # 200 이 아닌 응답에서 읽는 본문 상한
HEARTBEAT_MIN_S = 1.0           # heartbeat 를 내는 최소 간격
RETRY_5XX_MAX = 1
UNSUPPORTED_FIELDS = ("background", "conversation", "max_output_tokens", "max_tool_calls", "metadata", "moderation", "multi_agent",
                      "prompt", "prompt_cache_retention", "safety_identifier", "temperature", "top_logprobs", "top_p", "truncation",
                      "user", "previous_response_id")
RESERVED_NAMES = frozenset({"web_search", "web_search_preview", "file_search", "code_interpreter", "computer_use", "computer_use_preview",
                            "image_generation", "tool_search", "local_shell", "shell", "apply_patch", "mcp"})
NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
ERROR_MARK = "[도구 오류] "      # function_call_output 에는 오류 표지 필드가 없어 본문 앞에 붙인다
NAMESPACE = "wask"
NAMESPACE_DESC = "WoW Forever 질의 도구"

# 분류 밖 실패
INCOMPLETE = "incomplete"                 # response.incomplete 인데 쓸 항목이 없다(추론이 출력 상한을 다 썼다 등)
RESPONSE_FAILED = "response_failed"       # response.failed·error 이벤트(한도·사용량 확인 실패 외)

# SIWC 오류 코드(공식 문서 "Errors and recovery") → 질의 오류 분류
USAGE_LIMIT = "subscription_sharing_usage_limit_exceeded"
USAGE_UNAVAILABLE = "subscription_sharing_usage_unavailable"
_CODE_KIND = {
    USAGE_LIMIT: am.RATE_LIMITED,
    "subscription_sharing_user_not_eligible": am.ENTITLEMENT_MISSING,
    "subscription_sharing_route_not_supported": am.ENTITLEMENT_MISSING,
    "chatpass_v2_scope_not_authorized": am.ENTITLEMENT_MISSING,
    "chatpass_v2_invalid_authorization_context": am.ENTITLEMENT_MISSING,
    "subscription_sharing_invalid_user": am.AUTH_REQUIRED,
    "subscription_sharing_unsupported_capability": "unsupported_capability",
    USAGE_UNAVAILABLE: am.UPSTREAM_ERROR,
    "subscription_sharing_user_unavailable": am.UPSTREAM_ERROR,
}
_CODE_OK = re.compile(r"^[a-z0-9_.]{1,80}$")


# ---------------------------------------------------------------- 한도 신호(공통 구조 `executors/limits.Limit` 과 같은 필드)
@dataclass(frozen=True)
class SiwcLimit:
    """한도 신호. 필드 이름은 공통 구조(`limits.Limit`: reason, resets_at, scope, source)와 같다(병합 때 그 클래스로 바꾼다).
    SIWC 는 리셋 시각을 알려 주지 않고 공식 문서가 추정을 금한다: `resets_at` 은 늘 None. 앱별 상한인지 플랜 전체인지 모른다: `scope` None."""
    reason: str
    resets_at: int | None = None
    scope: str | None = None
    source: str = ""

    def view(self) -> dict:
        return {"reason": self.reason, "resets_at": self.resets_at, "scope": self.scope, "source": self.source}


def limit_from(code, status=None, where: str = "http") -> SiwcLimit | None:
    """SIWC 오류를 한도 신호로 정규화하는 한 곳. 사용 한도 초과만 quota_exhausted, 코드 없는 429 는 rate_limited. 그 밖은 None.
    사용자 한 줄 사유는 연결 계층의 `rate_limited` 문구와 "Manage usage"(MANAGE_USAGE_URL) 동작이 맡는다."""
    if code == USAGE_LIMIT:
        return SiwcLimit("quota_exhausted", None, None, f"siwc.{where}.usage_limit")
    if status == 429:
        return SiwcLimit("rate_limited", None, None, "siwc.http.429")
    return None


def _error(kind: str, status=None, retry_after=None, code=None, param=None, limit=None) -> am.TransportError:
    e = am.TransportError(kind, status, retry_after)
    e.code = code if isinstance(code, str) and _CODE_OK.match(code) else None
    e.param = param if isinstance(param, str) and len(param) <= 120 and param.isprintable() else None
    e.limit = limit
    return e


def error_fields(doc) -> tuple:
    """오류 본문 → (code, param). `{"error":{code,param}}` 와 최상위 `{code,param}`(SSE error 이벤트)를 읽는다. `{"detail":…}` 은 코드가 아니다."""
    if not isinstance(doc, dict):
        return None, None
    err = doc.get("error") if isinstance(doc.get("error"), dict) else doc
    code, param = err.get("code"), err.get("param")
    return (code if isinstance(code, str) else None), (param if isinstance(param, str) else None)


def classify_http(status: int, body: bytes, retry_after=None) -> am.TransportError:
    """200 이 아닌 응답 → 예외. 코드가 있으면 코드 표, 없으면 상태(`am.classify_status`)."""
    try:
        doc = json.loads(body.decode("utf-8", "replace")) if body else None
    except ValueError:
        doc = None
    code, param = error_fields(doc)
    kind = _CODE_KIND.get(code) if code else None
    if kind is None:
        kind = am.classify_status(status, b"")
        if status == 400 and code and "unsupported" in code:
            kind = "unsupported_capability"
    return _error(kind, status, retry_after, code, param, limit_from(code, status, "http") if kind == am.RATE_LIMITED else None)


def classify_failed(doc) -> am.TransportError:
    """스트림 안의 `response.failed`(`response.error`)·`error` 이벤트 → 예외. 사용 한도는 스트림 도중에도 온다."""
    resp = doc.get("response") if isinstance(doc, dict) and isinstance(doc.get("response"), dict) else None
    code, param = error_fields(resp if resp is not None else doc)
    kind = _CODE_KIND.get(code) or RESPONSE_FAILED
    return _error(kind, None, None, code, param, limit_from(code, None, "stream") if kind == am.RATE_LIMITED else None)


# ---------------------------------------------------------------- 설정(결정 대기 항목을 설정으로 둔다)
@dataclass(frozen=True)
class WireConfig:
    tools: str = "namespace"            # namespace | additional_tools | flat
    system: str = "instructions"        # instructions | developer
    force: str = "only_answer"          # only_answer(답 도구만 + required) | named({"type":"function","name"})
    strip_ids: bool = True              # 되돌려 보내는 항목의 id 를 뺀다(store:false 라 서버가 id 로 찾을 수 없다)
    answer_strict: bool = True          # 답 도구에 to_strict 스키마와 strict:true
    prompt_cache_key: bool = False      # [미검증] 지원 여부. 켜면 시스템 프롬프트 해시를 보낸다
    idle_timeout_s: float = IDLE_TIMEOUT_S

    _CHOICES = {"tools": ("namespace", "additional_tools", "flat"), "system": ("instructions", "developer"),
                "force": ("only_answer", "named")}

    @classmethod
    def parse(cls, text) -> "WireConfig":
        """`tools=additional_tools,system=developer,force=named,strip_ids=0,answer_strict=0,prompt_cache_key=1`. 모르는 키·값은 무시한다."""
        kw: dict = {}
        for part in str(text or "").split(","):
            k, _, v = part.strip().partition("=")
            k, v = k.strip(), v.strip()
            if k in cls._CHOICES and v in cls._CHOICES[k]:
                kw[k] = v
            elif k in ("strip_ids", "answer_strict", "prompt_cache_key") and v in ("0", "1"):
                kw[k] = v == "1"
        return cls(**kw)


WIRE_ENV = "WASK_SIWC_WIRE"           # 개발 시험용 설정 문자열(WireConfig.parse). 기본은 비어 있다


# ---------------------------------------------------------------- 이름·도구·이력 변환
def wire_name(name: str) -> str:
    """정규 이름 → 보낼 함수 이름. 모양이 맞고 내장 이름과 겹치지 않으면 그대로."""
    if NAME_RE.match(name) and name.lower() not in RESERVED_NAMES:
        return name
    safe = re.sub(r"[^A-Za-z0-9_-]", "_", name)
    return ("wask_" + safe)[:64]


def _tool_entry(t: dict, wire: str) -> dict:
    schema = t.get("input_schema") if isinstance(t.get("input_schema"), dict) else {"type": "object"}
    return {"type": "function", "name": wire, "description": str(t.get("description") or ""), "strict": False, "parameters": schema}


def tool_specs(api_tools, cfg: WireConfig, forced: bool) -> tuple:
    """(함수 도구 목록, 보낸 이름 → 정규 이름). 강제(only_answer)면 답 도구만."""
    fns, names = [], {}
    for t in api_tools or ():
        name = str(t.get("name") or "")
        if not name:
            continue
        if forced and cfg.force == "only_answer" and name != ANSWER_TOOL:
            continue
        w = wire_name(name)
        names[w] = name
        entry = _tool_entry(t, w)
        if name == ANSWER_TOOL and cfg.answer_strict:
            try:
                entry["parameters"], entry["strict"] = to_strict(t.get("input_schema")), True
            except SchemaUnsupported:
                pass
        fns.append(entry)
    return fns, names


def _clean_item(item: dict, cfg: WireConfig) -> dict:
    out = dict(item)
    if cfg.strip_ids:
        out.pop("id", None)
    return out


def to_input(messages, cfg: WireConfig) -> list:
    """중립 이력 → Responses input 항목."""
    out = []
    for m in messages or ():
        if not isinstance(m, dict):
            continue
        role, content = m.get("role"), m.get("content")
        if role == "assistant":
            for b in content if isinstance(content, list) else ():
                raw = b.get("raw") if isinstance(b, dict) else None
                if isinstance(raw, dict):
                    out.append(_clean_item(raw, cfg))
            continue
        if isinstance(content, str):
            out.append({"type": "message", "role": "user", "content": content})
            continue
        for b in content if isinstance(content, list) else ():
            if not isinstance(b, dict):
                continue
            if b.get("type") == "tool_result":
                body = b.get("content")
                body = body if isinstance(body, str) else json.dumps(body, ensure_ascii=False)
                out.append({"type": "function_call_output", "call_id": str(b.get("tool_use_id")),
                            "output": (ERROR_MARK + body) if b.get("is_error") else body})
            elif b.get("type") == "text":
                out.append({"type": "message", "role": "user", "content": str(b.get("text", ""))})
    return out


def canonical(name, names: dict) -> str:
    """돌아온 함수 이름 → 정규 이름. namespace 접두(`wask.이름`)가 붙어 와도 받는다 `[미검증: 서버가 접두를 붙이는지]`."""
    n = str(name or "")
    for prefix in (NAMESPACE + ".", NAMESPACE + "/"):
        if n.startswith(prefix):
            n = n[len(prefix):]
    return names.get(n, n)


def _parse_args(raw):
    """arguments(JSON 문자열) → 객체. 풀지 못하거나 객체가 아니면 원문(ToolLoop 의 tool_args 가 오류 본문을 돌려준다)."""
    if isinstance(raw, dict):
        return raw
    if not isinstance(raw, str):
        return raw
    try:
        v = json.loads(raw) if raw.strip() else {}
    except ValueError:
        return raw
    return v if isinstance(v, dict) else raw


def output_blocks(items, names: dict) -> list:
    """Responses output 항목 → 중립 블록(원래 항목은 첫 블록의 `raw`)."""
    blocks = []
    for it in items or ():
        if not isinstance(it, dict):
            continue
        t = it.get("type")
        if t == "message":
            parts = [c for c in (it.get("content") or []) if isinstance(c, dict)]
            texts = [str(c.get("text") if c.get("type") == "output_text" else c.get("refusal") or "") for c in parts
                     if c.get("type") in ("output_text", "refusal")]
            blocks.append({"type": "text", "text": "".join(texts), "raw": it})
        elif t == "reasoning":
            blocks.append({"type": "thinking", "raw": it if it.get("encrypted_content") else None})
        elif t == "function_call":
            blocks.append({"type": "tool_use", "id": str(it.get("call_id") or it.get("id") or ""),
                           "name": canonical(it.get("name"), names), "input": _parse_args(it.get("arguments")), "raw": it})
        else:                       # 호스팅 도구 항목 등: 이력에만 되돌린다(ToolLoop 은 모르는 블록을 건너뛴다)
            blocks.append({"type": "item", "raw": it})
    return blocks


def _usable(blocks) -> bool:
    return any(b["type"] == "tool_use" or (b["type"] == "text" and b.get("text")) for b in blocks)


def norm_usage(u) -> dict:
    """Responses usage → ToolLoop usage 키. cached_tokens 는 cache_read_input_tokens 로, 나머지 입력은 input_tokens 로."""
    if not isinstance(u, dict):
        return {}

    def n(v):
        return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else 0
    inp, out = n(u.get("input_tokens")), n(u.get("output_tokens"))
    cached = n((u.get("input_tokens_details") or {}).get("cached_tokens")) if isinstance(u.get("input_tokens_details"), dict) else 0
    cached = min(cached, inp)
    return {"input_tokens": inp - cached, "output_tokens": out, "cache_creation_input_tokens": 0, "cache_read_input_tokens": cached}


def build_body(*, messages, system: str, tools, model: str, tool_choice=None, cfg: WireConfig = WireConfig(), effort=None) -> tuple:
    """(요청 본문, 보낸 이름 → 정규 이름)."""
    forced = isinstance(tool_choice, dict) and tool_choice.get("name") == ANSWER_TOOL
    fns, names = tool_specs(tools, cfg, forced)
    inp = to_input(messages, cfg)
    body: dict = {"model": model, "store": False, "stream": True, "include": ["reasoning.encrypted_content"]}
    if cfg.system == "developer":
        inp.insert(0, {"type": "message", "role": "developer", "content": system})
    else:
        body["instructions"] = system
    if fns:
        if cfg.tools == "flat":
            body["tools"] = fns
        else:
            ns = {"type": "namespace", "name": NAMESPACE, "description": NAMESPACE_DESC, "tools": fns}
            if cfg.tools == "additional_tools":
                inp.insert(0, {"type": "additional_tools", "role": "developer", "tools": [ns]})
            else:
                body["tools"] = [ns]
        if forced:
            body["tool_choice"] = "required" if cfg.force == "only_answer" else {"type": "function", "name": wire_name(ANSWER_TOOL)}
    if effort:
        body["reasoning"] = {"effort": str(effort)}
    if cfg.prompt_cache_key:
        import hashlib
        body["prompt_cache_key"] = "wask-" + hashlib.sha256(system.encode("utf-8")).hexdigest()[:24]
    body["input"] = inp
    return body, names


# ---------------------------------------------------------------- SSE
def iter_sse(readline):
    """줄 읽기 함수 → (event, data 문자열). 주석 줄(`:`)은 ("", None) 으로 낸다(살아 있다는 신호). 빈 줄에서 한 이벤트를 낸다."""
    event, data = "", []
    while True:
        line = readline()
        if not line:
            if data:
                yield event, "\n".join(data)
            return
        s = line.decode("utf-8", "replace").rstrip("\r\n")
        if s == "":
            if data:
                yield event, "\n".join(data)
            event, data = "", []
            continue
        if s.startswith(":"):
            yield "", None
            continue
        name, _, value = s.partition(":")
        value = value[1:] if value.startswith(" ") else value
        if name == "event":
            event = value
        elif name == "data":
            data.append(value)


class _Stream:
    """스트림 하나의 누적 상태(일꾼 스레드가 쓰고 실행 스레드는 events 수만 읽는다)."""

    def __init__(self):
        self.events = 0
        self.items: dict = {}          # output_index → 항목
        self.completed = None          # response 객체
        self.incomplete = None
        self.failed = None             # 오류 이벤트 dict
        self.model = ""


def _feed(st: _Stream, event: str, data: str) -> bool:
    """이벤트 하나를 반영한다. 끝 이벤트면 참."""
    if data is None or data.strip() == "[DONE]":
        return False
    try:
        doc = json.loads(data)
    except ValueError:
        return False
    if not isinstance(doc, dict):
        return False
    t = doc.get("type") or event
    resp = doc.get("response") if isinstance(doc.get("response"), dict) else None
    if resp is not None and isinstance(resp.get("model"), str):
        st.model = resp["model"]
    if t == "response.output_item.done" and isinstance(doc.get("item"), dict):
        idx = doc.get("output_index")
        st.items[idx if isinstance(idx, int) else len(st.items)] = doc["item"]
    elif t == "response.completed" and resp is not None:
        st.completed = resp
        return True
    elif t == "response.incomplete" and resp is not None:
        st.incomplete = resp
        return True
    elif t in ("response.failed", "error"):
        st.failed = doc
        return True
    return False


# ---------------------------------------------------------------- 전송
class ResponsesTransport(am.MessagesTransport):
    """Responses API 호출 하나(`create`). 취소·자격 증명 확인·헤더 검사는 `am.MessagesTransport` 와 같다.
    `progress`: 실행 스레드에서 부르는 콜백(이벤트가 왔을 때, HEARTBEAT_MIN_S 간격). `last_error`: 마지막으로 낸 예외(실행기가 한도 신호를 싣는다)."""

    def __init__(self, credentials, refresh=None, *, origin: str = API_ORIGIN, allowed_origins=None, config: WireConfig | None = None,
                 effort=None, sleep=time.sleep, ssl_context=None, clock=time.monotonic):
        super().__init__(credentials, refresh, origin=origin, allowed_origins=allowed_origins or (API_ORIGIN,),
                         timeout=(config or WireConfig()).idle_timeout_s, sleep=sleep, ssl_context=ssl_context, clock=clock)
        self.url = origin.rstrip("/") + RESPONSES_PATH
        self.cfg = config or WireConfig()
        self.effort = effort
        self.progress = None
        self.last_error = None

    def _post(self, payload: bytes, headers: dict):
        """(status, headers, body, stream). 200 이면 SSE 를 끝까지 읽어 stream(_Stream)을 채운다. 응답 전 연결 실패는 OSError."""
        u = urlsplit(self.url)
        if am.origin_of(self.url) not in self.allowed:
            raise am.TransportError(am.ORIGIN_REFUSED)
        if u.scheme == "https":
            conn = http.client.HTTPSConnection(u.hostname, u.port or 443, timeout=self.timeout, context=am.tls_context(self.ssl_context))
        elif u.scheme == "http":
            conn = http.client.HTTPConnection(u.hostname, u.port or 80, timeout=self.timeout)
        else:
            raise am.TransportError(am.ORIGIN_REFUSED)
        with self._lock:
            if self._aborted:
                raise am.TransportError(am.CANCELLED)
            self._conn = conn
        st = self._stream = _Stream()
        try:
            conn.request("POST", u.path, body=payload, headers=headers)
            resp = conn.getresponse()
            hdrs = {k.lower(): v for k, v in resp.getheaders()}
            if resp.status != 200:
                return resp.status, hdrs, resp.read(MAX_ERROR_BODY), None
            total = 0

            def readline():
                nonlocal total
                line = resp.readline(MAX_LINE_BYTES + 1)
                total += len(line)
                if len(line) > MAX_LINE_BYTES or total > MAX_STREAM_BYTES:
                    raise am.TransportError(am.RESPONSE_TOO_LARGE, 200)
                return line
            st.started = True
            for event, data in iter_sse(readline):
                st.events += 1
                if _feed(st, event, data):
                    break
            return 200, hdrs, b"", st
        finally:
            with self._lock:
                self._conn = None
            try:
                conn.close()
            except Exception:
                pass

    def _wait(self, payload: bytes, headers: dict, cancel):
        """_post 를 일꾼 스레드에서 돌리고 이 스레드는 취소를 보며 이벤트가 오면 progress 를 부른다."""
        box: dict = {}
        done = threading.Event()

        def work():
            try:
                box["r"] = self._post(payload, headers)
            except BaseException as e:      # noqa: BLE001 - 호출 스레드로 그대로 넘긴다
                box["e"] = e
            finally:
                done.set()
        self._stream = None
        threading.Thread(target=work, daemon=True, name="wask-http").start()
        seen, last_beat = 0, None
        while not done.wait(0.05):
            if self._aborted or (cancel is not None and cancel.cancelled):
                self.abort()
                raise am.TransportError(am.CANCELLED)
            st = self._stream
            n = st.events if st is not None else 0
            if n > seen and callable(self.progress) and (last_beat is None or self.clock() - last_beat >= HEARTBEAT_MIN_S):
                seen, last_beat = n, self.clock()
                try:
                    self.progress()
                except Exception:
                    pass
        if "e" in box:
            e = box["e"]
            st = self._stream
            if isinstance(e, (OSError, http.client.HTTPException)) and st is not None and getattr(st, "started", False):
                raise _error(am.TRANSIENT_NETWORK)          # 스트림 도중 끊김·무응답: 같은 요청을 다시 보내지 않는다
            raise e
        return box["r"]

    def create(self, *, messages, system: str, tools, model: str, max_tokens=None, tool_choice=None, cancel=None) -> am.ModelReply:
        try:
            return self._create(messages=messages, system=system, tools=tools, model=model, tool_choice=tool_choice, cancel=cancel)
        except am.TransportError as e:
            self.last_error = e
            raise

    def _create(self, *, messages, system, tools, model, tool_choice, cancel) -> am.ModelReply:
        self.watch(cancel)
        body, names = build_body(messages=messages, system=system, tools=tools, model=model, tool_choice=tool_choice, cfg=self.cfg,
                                 effort=self.effort)
        payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
        creds = self._creds()
        am.build_headers(creds)
        refreshed, net_retry, n5xx, attempts = False, False, 0, 0
        t0 = self.clock()
        while True:
            if self._aborted or (cancel is not None and cancel.cancelled):
                raise am.TransportError(am.CANCELLED)
            attempts += 1
            self.stats["requests"] += 1
            headers = am.build_headers(creds)
            headers["accept"] = "text/event-stream"
            try:
                status, hdrs, raw, st = self._wait(payload, headers, cancel)
            except am.TransportError:
                raise
            except ssl.SSLCertVerificationError:
                raise am.TransportError(am.TLS_FAILED) from None
            except (ValueError, UnicodeError):
                raise am.TransportError(am.AUTH_HEADER_INVALID) from None
            except (OSError, http.client.HTTPException):
                if self._aborted or (cancel is not None and cancel.cancelled):
                    raise am.TransportError(am.CANCELLED) from None
                if not net_retry:
                    net_retry = True
                    self.stats["retries"] += 1
                    continue
                raise am.TransportError(am.TRANSIENT_NETWORK) from None
            if status == 200:
                return self._reply(st, names, model, t0, attempts)
            if status == 401 and not refreshed:
                refreshed = True
                try:
                    ok = bool(self.refresh()) if callable(self.refresh) else False
                except Exception:
                    ok = False
                if ok:
                    creds = self._creds()
                    self.stats["refreshed"] += 1
                    continue
                raise _error(am.AUTH_REQUIRED, status)
            err = classify_http(status, raw, am._retry_after(hdrs))
            if status >= 500 and status != 529 and n5xx < RETRY_5XX_MAX and err.kind == am.UPSTREAM_ERROR:
                n5xx += 1
                self.stats["retries"] += 1
                ra = err.retry_after
                self.sleep(min(ra if ra is not None else 1.0, am.RETRY_5XX_SLEEP_CAP_S))
                continue
            raise err

    def _reply(self, st: _Stream, names: dict, model: str, t0: float, attempts: int) -> am.ModelReply:
        if st is None:
            raise _error(am.BAD_RESPONSE, 200)
        if st.failed is not None:
            raise classify_failed(st.failed)
        resp = st.completed or st.incomplete
        if resp is None:                                       # 끝 이벤트 없이 스트림이 끝났다
            raise _error(am.TRANSIENT_NETWORK, 200)
        out = resp.get("output")
        items = out if isinstance(out, list) and out else [st.items[k] for k in sorted(st.items)]
        blocks = output_blocks(items, names)
        stop = "completed"
        if st.completed is None:
            reason = ((resp.get("incomplete_details") or {}).get("reason") if isinstance(resp.get("incomplete_details"), dict) else None)
            stop = f"incomplete:{reason if isinstance(reason, str) and _CODE_OK.match(reason) else 'unknown'}"
            if not _usable(blocks):
                raise _error(INCOMPLETE, 200)
        return am.ModelReply(content=blocks, stop_reason=stop, usage=norm_usage(resp.get("usage")),
                             model=str(resp.get("model") or st.model or model), http_ms=int((self.clock() - t0) * 1000), attempts=attempts)


# ---------------------------------------------------------------- 실행기
class WebAliasHost:
    """도구 호스트 감싸기: `extra`(wowweb 서버 설정)를 요청의 서버 뒤에 붙이고, wowweb 의 `mcp__wowweb__web_fetch` 를 정규 이름 `WebFetch` 로
    보이고 부른다(이벤트도 `WebFetch`)."""
    RAW = f"mcp__{WEB_MCP_NAME}__{WEB_MCP_TOOL}"

    def __init__(self, inner, extra=()):
        self.inner = inner
        self.extra = tuple(extra)

    def list_tools(self, servers) -> list:
        servers = tuple(servers or ())
        names = {s.name for s in servers}
        servers += tuple(s for s in self.extra if s.name not in names)
        return [ToolDef(WEB_FETCH if d.name == self.RAW else d.name, d.description, d.input_schema) for d in self.inner.list_tools(servers)]

    def call(self, name, args, timeout):
        if name == self.RAW:                   # 원래 이름으로 직접 부르는 것은 허용 밖(보인 이름만 부른다)
            return False, "허용되지 않은 도구입니다."
        return self.inner.call(self.RAW if name == WEB_FETCH else name, args, timeout)

    def servers_info(self):
        info = getattr(self.inner, "servers_info", None)
        return info() if callable(info) else []

    def close(self):
        close = getattr(self.inner, "close", None)
        if callable(close):
            close()


class SiwcLoopExecutor(LoopExecutor):
    """`openai.siwc` 실행기: ToolLoop + Responses 전송 + 도구 호스트(+ wowweb 의 WebFetch). caps·route_id 는 클래스 속성이다
    (runtime 이 클래스의 `caps.web` 으로 웹 도구 제공 여부를 판정한다). 웹 검색(`WebSearch`)은 제공하지 않는다(36g 5.2-4)."""
    route_id = ROUTE_ID
    caps = CAPS

    def __init__(self, transport, tool_host_factory, *, model: str | None = None, clock=time.monotonic, proc_holder: list | None = None,
                 web_mcp=None):
        super().__init__(transport, self._host, model=model, clock=clock, proc_holder=proc_holder, route_id=ROUTE_ID, caps=CAPS)
        self.inner_factory = tool_host_factory
        self.web_mcp = web_mcp
        self._want_web = False

    def _host(self, servers):
        extra = (self.web_mcp,) if self._want_web and self.web_mcp is not None else ()
        return WebAliasHost(self.inner_factory(tuple(servers or ()) + extra), extra)

    def run(self, req, emit, cancel):
        self._want_web = WEB_FETCH in (req.tools or ())
        self.transport.progress = lambda: emit({"type": "heartbeat"})
        self.transport.last_error = None
        try:
            res = super().run(req, emit, cancel)
        finally:
            self.transport.progress = None
        lim = getattr(self.transport.last_error, "limit", None)
        if res.end == "error" and lim is not None and callable(getattr(lim, "view", None)):
            res.extras.setdefault("timing", {}).setdefault("limit", lim.view())
        return res

    @classmethod
    def for_runtime(cls, rt, *, route, model, proc_holder=None, effort=None):
        import os
        factory = getattr(rt, "tool_host_factory", None)
        try:
            provider = getattr(rt.auth(route.id), "credential_provider", None)
        except Exception:
            provider = None
        if not callable(factory) or not callable(provider):
            raise NotImplementedError("credential provider or tool host unavailable")
        try:
            credentials, refresh = provider()
        except Exception:                     # 공급자 내부 값이 메시지로 새지 않게 원인을 버린다. 실행은 auth_required 로 끝난다
            credentials, refresh = _no_credentials, None
        if not callable(credentials):
            credentials, refresh = _no_credentials, None
        environ = getattr(rt, "environ", None) or os.environ
        tr = ResponsesTransport(credentials, refresh, config=WireConfig.parse(environ.get(WIRE_ENV, "")), effort=effort)
        return cls(tr, factory, model=model, proc_holder=proc_holder, web_mcp=web_mcp_from(rt))


def _no_credentials():
    raise RuntimeError("credentials unavailable")


__all__ = ["ResponsesTransport", "SiwcLoopExecutor", "WireConfig", "SiwcLimit", "limit_from", "build_body", "iter_sse", "output_blocks",
           "to_input", "norm_usage", "classify_http", "classify_failed", "WebAliasHost", "MANAGE_USAGE_URL"]
