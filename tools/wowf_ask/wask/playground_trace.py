"""playground 질의의 트레이스(docs/36f 3.1·3.2, 묶음 G2): 실행기 이벤트 tap, 메모리 저장소, 마스킹, 프롬프트 요약.

- `TraceStore.tap(qid, ask_fn)`: 질의 하나의 실행 함수를 감싼다. 넘어오는 `on_event` 의 사본을 저장소에 넣고(마스킹 뒤) 이벤트 버스에
  `pg_trace` 로 내고, 원래 `on_event` 를 그대로 부른다. 입구(`Entrance`)가 playground 질의의 `Job.route` 에만 이 래퍼를 넣으므로
  애드온 질의는 손대지 않는다. 래퍼는 원래 함수의 서명을 그대로 보인다(`functools.wraps`).
- 저장소는 메모리 전용이다: 최근 `MAX_QUERIES` 질의, 질의당 이벤트 `MAX_EVENTS` 개, 본문 필드당 `BODY_MAX` 글자, 질의당 본문 합계 `QUERY_CHARS_MAX` 글자.
  디스크에 남기지 않는다.
- 저장하기 전에 한 번 마스킹한다: 비밀 값(`secret_mask.mask_secrets`), 드라이브·UNC·홈 경로(`<경로>`), 사용자 이름(`<사용자>`).
  마스킹을 자르기보다 먼저 한다(잘린 토큰의 앞부분이 남지 않게). 마스킹은 저장소 잠금 밖에서 하고(`add` 가 잠금 안에서 하는 일은 번호 매기기와 글자 수 계산·덧붙이기뿐),
  마스킹하는 글자 수는 필드마다 `RAW_CAP`, 이벤트마다 `EVENT_RAW_MAX` 로 묶는다.
- `pg_trace` 이벤트(SSE)는 `{qid, seq, t, type, name?, ok?, bytes?, text?, tier?}` 이고 `text` 는 마스킹한 앞부분 `HEAD_CHARS` 자뿐이다.
  입력·결과 본문·모델 텍스트 전체는 `get(qid, raw=True)` 로만 나간다.

답 캐시 재료가 아니다(`service.EPOCH_EXCLUDED`). 실행기·프롬프트를 바꾸지 않고 읽기만 한다.
"""
from __future__ import annotations

import collections
import functools
import hashlib
import os
import re
import threading
import time
from pathlib import Path

import wask.categories as categories
import wask.claude_runner as claude_runner
import wask.prompts as prompts
import wask.secret_mask as secret_mask

MAX_QUERIES = 30
MAX_EVENTS = 500
BODY_MAX = 8 * 1024              # 이벤트 하나의 입력·본문·텍스트 각각의 최대 글자(마스킹 뒤)
QUERY_CHARS_MAX = 1024 * 1024    # 질의 하나가 저장하는 입력·본문·텍스트 글자 합계의 상한(넘으면 뒤의 본문은 비운다)
HEAD_CHARS = 240                 # SSE 와 요약 보기의 텍스트 앞부분
PROMPT_HEAD_CHARS = 400
RAW_CAP = BODY_MAX               # 마스킹 전에 필드마다 먼저 줄이는 상한(거대한 본문에 정규식을 돌리지 않는다: 마스킹 시간이 글자 수에 제곱으로 늘 수 있다)
EVENT_RAW_MAX = RAW_CAP + RAW_CAP // 2   # 이벤트 하나에서 마스킹하는 본문 글자 합계의 상한
STR_RAW = 256                    # 이름·ID 류 문자열을 마스킹하기 전에 줄이는 길이(저장은 80자)
EVENT = "pg_trace"
NAME_MIN = 2                     # 이보다 짧은 사용자 이름은 가리지 않는다(낱말을 다 가리게 된다)
ALWAYS_KEEP = ("result", "failure", "limit")   # 이벤트 상한을 넘어도 남기는 종류(끝 신호. limit: 한도 도달로 끝난 실행의 사유 코드·범위·리셋 시각)
PATH_MASK = "<경로>"
USER_MASK = "<사용자>"

_NUM_KEYS = ("bytes", "ms", "pf_ms", "turns", "tools", "resets_at")
_FLAG_KEYS = ("ok", "prefetch")
_STR_KEYS = ("id", "name", "subtype", "model", "err_detail", "reason", "scope")
_TEXT_KEYS = ("input", "body", "text")

_DRIVE_RE = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]:[\\/][^\s\"'<>|*?]*")
_UNC_RE = re.compile(r"\\\\[^\s\"'<>|*?]+")
_HOME_RE = re.compile(r"(?<![A-Za-z0-9_.-])/(?:home|Users)/[^\s\"'<>|*?]*")
# 사용자 이름에 공백이 든 프로필 경로(드라이브 뒤 Users 폴더 아래 이름): 이름 뒤 첫 경로 구분자까지를 이름으로 보고 한 덩어리로 가린다(낱말 셋까지)
_NAME_PART = r"[\w.\-]{1,30}(?: [\w.\-]{1,30}){0,2}"
_PROFILE_RE = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]:[\\/](?:Users|Documents and Settings)[\\/]" + _NAME_PART + r"[\\/][^\s\"'<>|*?]*",
                         re.IGNORECASE)
_HOME_NAME_RE = re.compile(r"(?<![A-Za-z0-9_.-])/(?:home|Users)/" + _NAME_PART + r"/[^\s\"'<>|*?]*")


def _login_names() -> list[str]:
    """이 PC 의 사용자 이름 후보: 환경 변수(USERNAME, USER)와 홈 폴더 이름."""
    names = {os.environ.get("USERNAME", ""), os.environ.get("USER", "")}
    try:
        names.add(Path.home().name)
    except (RuntimeError, OSError):
        pass
    return sorted((n for n in names if len(n) >= NAME_MIN), key=len, reverse=True)


def _name_re(names) -> "re.Pattern | None":
    alts = [re.escape(n) for n in sorted({n for n in names if isinstance(n, str) and len(n) >= NAME_MIN},
                                         key=len, reverse=True)]
    if not alts:
        return None
    return re.compile(r"(?<![A-Za-z0-9_])(?:" + "|".join(alts) + r")(?![A-Za-z0-9_])", re.IGNORECASE)


_CUT_CHARS = frozenset(" \t\r\n,;&{}[]")           # 조각을 나눌 수 있는 자리(이 글자 바로 뒤): 이름과 값 사이가 아니라 항목 사이
_KEYISH = re.compile(r"(?:authorization|api[_-]?key|token|secret|passw(?:or)?d|bearer|basic|credential)[\s\"':=\\]*$", re.IGNORECASE)


_OPEN_QUOTE = re.compile(
    r"""(?:authorization|api[_-]?key|token|secret|passwd|password)(?:\\?["'])?\s*[:=]\s*(?P<bs>\\?)(?P<q>["'])""", re.IGNORECASE)


def _unclosed_quote(piece: str):
    """조각 안에서 비밀 이름 바로 뒤에 열린 따옴표가 조각 끝까지 닫히지 않으면 (열림 끝 위치, 닫는 따옴표 정규식), 아니면 None."""
    for m in _OPEN_QUOTE.finditer(piece):
        quote = m.group("q")
        closer = re.compile(re.escape("\\" + quote) if m.group("bs") else r"(?<!\\)" + quote)
        if closer.search(piece, m.end()) is None:
            return m.end(), closer
    return None


def _mask_piece(piece: str, closer, whole: bool):
    """조각 하나를 가린다. `closer` 는 앞 조각에서 열려 아직 닫히지 않은 비밀 따옴표 값의 닫는 따옴표(있으면 닫을 때까지가 값이다).
    돌려주는 값은 (가린 글, 조각 끝에서도 열려 있는 닫는 따옴표 정규식 또는 None)."""
    head = ""
    if closer is not None:
        c = closer.search(piece)
        if c is None:
            return "", closer              # 조각 전체가 값 안: 앞 조각이 이미 `***` 를 냈다
        head, piece = c.group(), piece[c.end():]
    op = _unclosed_quote(piece)
    if whole:
        return head + secret_mask.MASK, (op[1] if op else None)
    if op is None:
        return head + secret_mask.mask_secrets(piece), None
    return head + secret_mask.mask_secrets(piece[:op[0]]) + secret_mask.MASK, op[1]


def mask_secrets_long(text: str) -> str:
    """`secret_mask.mask_secrets` 는 입력이 길면 시간이 제곱으로 늘어나므로(`MASK_INPUT_MAX`) 조각으로 나눠 가린다.
    조각은 공백·구분 글자 바로 뒤에서 나누고, 직전이 이름처럼 보이면(`api_key = `, `Bearer `) 그 자리에서는 나누지 않는다(값이 다음 조각으로 넘어가 남지 않게).
    비밀 이름 뒤에 연 따옴표가 조각 끝까지 닫히지 않으면(공백이 든 값이 경계에 걸림) 거기서부터를 가리고 다음 조각의 닫는 따옴표까지도 가린다.
    구분 글자가 없는 긴 덩어리(절반 넘게 이어진 base64·16진 따위)는 조각째 가린다."""
    width, n = secret_mask.MASK_INPUT_MAX, len(text)
    out, i, closer = [], 0, None
    while i < n:
        j, whole = min(i + width, n), False
        if j < n:
            k = j
            while k > i + width // 2 and (text[k - 1] not in _CUT_CHARS or _KEYISH.search(text, max(i, k - 48), k)):
                k -= 1
            if k > i + width // 2:
                j = k
            else:
                whole = True
        piece, closer = _mask_piece(text[i:j], closer, whole)
        out.append(piece)
        i = j
    return "".join(out)


def mask(text, user_re: "re.Pattern | None" = None) -> str:
    """비밀 값 → 경로 → 사용자 이름 순으로 가린다. 문자열이 아니면 빈 문자열."""
    if not isinstance(text, str) or not text:
        return ""
    out = mask_secrets_long(text)
    out = _UNC_RE.sub(PATH_MASK, out)
    out = _PROFILE_RE.sub(PATH_MASK, out)
    out = _DRIVE_RE.sub(PATH_MASK, out)
    out = _HOME_NAME_RE.sub(PATH_MASK, out)
    out = _HOME_RE.sub(PATH_MASK, out)
    if user_re is not None:
        out = user_re.sub(USER_MASK, out)
    return out


def _sha12(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def prompt_summary(q: dict, tools=None, user_re=None) -> dict:
    """사용자 프롬프트의 요약: 길이, sha12, 앞 400자(마스킹), 범주 판정, 시스템 프롬프트 sha12, 붙은 도구 이름.
    프롬프트를 만드는 순수 함수만 부른다. 사전 조회 블록은 러너 안에서 붙으므로 여기에 없다(계획은 기록의 `plan`)."""
    prompt = claude_runner.build_prompt(q)
    plan = categories.plan_for(q.get("text", ""), q.get("intent"))
    return {"len": len(prompt), "sha12": _sha12(prompt), "head": mask(prompt, user_re)[:PROMPT_HEAD_CHARS],
            "categories": list(plan.categories), "mode": plan.mode, "system_sha12": _sha12(prompts.SYSTEM_PROMPT),
            "tools": list(tools or [])}


class _Entry:
    __slots__ = ("qid", "prompt", "events", "seq", "dropped", "cut", "chars", "t")

    def __init__(self, qid: str, prompt):
        self.qid, self.prompt, self.events, self.seq, self.dropped, self.cut = qid, prompt, [], 0, 0, False
        self.chars = 0                 # 지금까지 저장한 본문 글자 합계
        self.t = time.time()


class TraceStore:
    """질의별 이벤트 저장소(메모리 전용, 스레드 안전). `publish(event, data)` 가 있으면 `pg_trace` 를 낸다(이벤트 버스의 publish)."""

    def __init__(self, publish=None, *, max_queries: int = MAX_QUERIES, max_events: int = MAX_EVENTS,
                 body_max: int = BODY_MAX, query_chars_max: int = QUERY_CHARS_MAX, clock=time.time, user_names=None):
        self._publish = publish
        self.max_queries, self.max_events, self.body_max, self.clock = max_queries, max_events, body_max, clock
        self.query_chars_max = query_chars_max
        self._lock = threading.Lock()
        self._entries: collections.OrderedDict = collections.OrderedDict()
        self.set_user_names(_login_names() if user_names is None else user_names)

    def set_user_names(self, names) -> None:
        self.user_re = _name_re(names)

    def mask(self, text) -> str:
        return mask(text, self.user_re)

    # ---------- 쓰기 ----------
    def begin(self, qid: str, prompt=None) -> None:
        """질의의 항목을 만든다(이벤트가 없어도 `get` 이 빈 목록을 준다). 가득 차면 가장 오래된 질의를 지운다."""
        with self._lock:
            self._entries[qid] = _Entry(qid, prompt)
            self._entries.move_to_end(qid)
            while len(self._entries) > self.max_queries:
                self._entries.popitem(last=False)

    def _cut(self, v, raw_cap: int) -> "tuple[str, bool, int]":
        """본문 하나: 마스킹한 뒤 `body_max` 로 자른다. 거대한 값은 먼저 `raw_cap` 로 줄이되 마지막 공백에서 끊어 잘린 토큰이 남지 않게 한다.
        잠금 밖에서 부른다(마스킹은 입력 길이에 비례해 오래 걸릴 수 있다). (글, 잘렸는가, 마스킹한 원문 글자 수)."""
        s = v if isinstance(v, str) else ("" if v is None else str(v))
        cut = False
        if len(s) > raw_cap:
            s = s[:raw_cap]
            s = s[:max(s.rfind(" "), s.rfind("\n"), 0)]
            cut = True
        used = len(s)
        s = self.mask(s)
        if len(s) > self.body_max:
            s = s[:self.body_max]
            cut = True
        return s, cut, used

    def _clean(self, ev: dict, tier) -> "tuple[dict, bool]":
        """이벤트에서 알려진 필드만 옮긴다(허용 목록). 문자열은 마스킹과 자르기를 거친다. 잠금 밖에서 부른다.
        마스킹하는 글자 수는 이벤트당 `EVENT_RAW_MAX` 로 묶는다(적대적으로 긴 입력이 실행기 쪽 호출을 오래 잡지 못하게). (기록, 잘렸는가)."""
        out: dict = {"type": str(ev.get("type") or "?")[:20]}
        cut = False
        if tier:
            out["tier"] = str(tier)[:12]
        for k in _STR_KEYS:
            if isinstance(ev.get(k), str):
                out[k] = self.mask(ev[k][:STR_RAW])[:80]
        for k in _FLAG_KEYS:
            if isinstance(ev.get(k), bool):
                out[k] = ev[k]
        for k in _NUM_KEYS:
            v = ev.get(k)
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                out[k] = v
        if isinstance(ev.get("cost_usd"), (int, float)) and not isinstance(ev.get("cost_usd"), bool):
            out["cost_usd"] = ev["cost_usd"]
        left = EVENT_RAW_MAX
        for k in _TEXT_KEYS:
            if ev.get(k) is not None:
                out[k], c, used = self._cut(ev[k], min(RAW_CAP, left))
                cut = cut or c
                left -= used
        return out, cut

    def _budget(self, rec: dict, ent: _Entry) -> None:
        """질의 하나의 본문 합계 상한을 적용한다(잠금 안: 글자 수 계산뿐)."""
        for k in _TEXT_KEYS:
            if k in rec:
                room = max(self.query_chars_max - ent.chars, 0)
                if len(rec[k]) > room:
                    rec[k] = rec[k][:room]
                    ent.cut = True
                ent.chars += len(rec[k])

    def add(self, qid: str, ev, tier=None) -> "dict | None":
        """이벤트 하나를 저장하고 `pg_trace` 로 낸다. 항목이 없거나 상한을 넘었으면 None(끝 신호는 상한을 넘어도 남긴다).
        마스킹은 잠금 밖에서 한다: 긴 입력 하나가 다른 질의의 접수(`begin`)·읽기를 막지 않는다."""
        if not isinstance(ev, dict):
            return None
        kind = str(ev.get("type") or "")
        with self._lock:
            ent = self._entries.get(qid)
            if ent is None:
                return None
            ent.seq += 1
            seq = ent.seq
            if len(ent.events) >= self.max_events and kind not in ALWAYS_KEEP:
                ent.dropped += 1
                return None
        rec, cut = self._clean(ev, tier)
        rec["seq"], rec["t"] = seq, round(self.clock(), 3)
        with self._lock:
            if self._entries.get(qid) is not ent:           # 마스킹하는 사이 밀려났다
                return None
            if len(ent.events) >= self.max_events and kind not in ALWAYS_KEEP:
                ent.dropped += 1
                return None
            ent.cut = ent.cut or cut
            self._budget(rec, ent)
            ent.events.append(rec)
            if len(ent.events) > 1 and ent.events[-2]["seq"] > seq:     # 다른 스레드가 먼저 끝났다: 번호 순서를 지킨다
                ent.events.sort(key=lambda e: e["seq"])
            msg = self._summary(qid, rec)
        if self._publish is not None:
            try:
                self._publish(EVENT, msg)
            except Exception:
                pass
        return msg

    @staticmethod
    def _head(rec: dict) -> str:
        for k in _TEXT_KEYS:
            if rec.get(k):
                return rec[k][:HEAD_CHARS]
        return ""

    def _summary(self, qid: str, rec: dict) -> dict:
        """SSE·요약 보기의 모양. 입력·본문·텍스트 전체는 없다."""
        out = {"qid": qid, "seq": rec["seq"], "t": rec["t"], "type": rec["type"]}
        for k in ("tier", "name", "ok", "bytes", "ms", "pf_ms", "prefetch", "subtype", "cost_usd", "turns", "model", "tools", "err_detail",
                  "reason", "scope", "resets_at"):
            if k in rec:
                out[k] = rec[k]
        head = self._head(rec)
        if head:
            out["text"] = head
        return out

    # ---------- 읽기 ----------
    def get(self, qid: str, raw: bool = False) -> "dict | None":
        """{qid, prompt, events[], truncated, dropped}. 요약 보기는 SSE 와 같은 모양, raw 는 입력·본문·텍스트 전체(마스킹 뒤)를 더한다."""
        with self._lock:
            ent = self._entries.get(qid)
            if ent is None:
                return None
            if raw:
                events = [dict(e) for e in ent.events]
            else:
                events = [self._summary(qid, e) for e in ent.events]
                for e in events:
                    del e["qid"]
            return {"qid": qid, "prompt": ent.prompt, "events": events, "truncated": bool(ent.cut or ent.dropped),
                    "dropped": ent.dropped}

    def has(self, qid: str) -> bool:
        with self._lock:
            return qid in self._entries

    # ---------- 실행 함수 감싸기 ----------
    def tap(self, qid: str, ask_fn):
        """`ask_fn(q, **kw)` 를 감싼다. `on_event` 를 받는 호출에서만 사본을 저장소에 넣는다(없던 on_event 를 만들어 넣지 않는다:
        스트리밍 여부가 바뀌면 실행 경로가 달라진다). 저장소의 오류는 질의에 영향을 주지 않는다."""
        store = self

        @functools.wraps(ask_fn)
        def tapped(q, *args, **kw):
            orig = kw.get("on_event")
            if orig is not None:
                tier = kw.get("tier")

                def forward(ev, _orig=orig, _tier=tier):
                    try:
                        store.add(qid, ev, _tier)
                    except Exception:
                        pass
                    return _orig(ev)
                kw = {**kw, "on_event": forward}
            res = ask_fn(q, *args, **kw)
            lim = res.get("limit") if isinstance(res, dict) and not res.get("ok") else None
            if isinstance(lim, dict):            # 한도로 끝난 실행: 사유 코드·범위·리셋 시각만(원문·계정 없음). 차단 중이라 부르지 않은 실행은 subtype held
                try:
                    store.add(qid, {"type": "limit", "subtype": "held" if lim.get("held") else str(res.get("error_kind") or "rate_limited"),
                                    "reason": lim.get("reason"), "scope": lim.get("scope"), "resets_at": lim.get("resets_at")}, kw.get("tier"))
                except Exception:
                    pass
            return res
        return tapped
