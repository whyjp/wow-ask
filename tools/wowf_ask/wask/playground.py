"""playground 입구(docs/36f 2절, 묶음 G1): 애드온·게임 없이 같은 서비스 객체로 하네스를 돌린다.

애드온 프레임 경로(`handle_line`·`on_q`)를 지나지 않는다. 프레임을 흉내 내면 게임 연결 표시가 켜지고 게임 슬롯에 답이 써지기 때문이다.
입구는 `on_q` 의 가운데 부분(검증, 레코드, 캐시 판정, 예산, 큐 넣기)만 따라 하고, 작업 스레드(`_work`)와 답 조립 순서는 그대로 쓴다.

- `SlotGate`: `svc.slots` 를 감싸 playground 질의의 슬롯 쓰기를 버린다(슬롯 번호 0, 등록한 질의 ID).
- `Entrance`: 세션·질의 ID 발급, 질의 조립·검증, 캐시·예산 판정, 큐 넣기, 취소(시작 전 건너뜀·결과 억제), 세션 이력.
  `options.route`(+`options.model`)가 있으면 접수 시점에 연결 계층(`svc.router.resolve`)으로 경로·모델·실행기를 한 번 고정해 `Job.route` 에 넣는다
  (매 추론 전 Gate 를 지나지 못하면 409, 답 캐시는 읽지도 쓰지도 않는다, 36f P-17·P-24).
  `ctx` 를 보내지 않은 질의는 가정 캐릭터 없이 자리표시자(`BARE`)로 하네스에 들어가고(하네스가 네 값을 필수로 받는다), 로컬 DB 도구의 캐릭터 고정 인자는 뺀다.
  `options.local_data=false` 면 실행 함수 호출에서 `local_mcp` 를 뺀다(`_shaped`). 앵커 파일은 건드리지 않는다.
  `options.profile`(적재된 프로필 id)을 주면 애드온 질의와 같은 `AskService.bind_profile` 로 저장 상태 목차·wowfstate 를 싣고
  세션의 `sid_pid` 를 그 프로필로 둔다(wowlocal `--profile`, 퀘스트 로그·장비 후처리). wowfstate 는 질의마다 만든 프로필 사본을 읽고 쓴다
  (`ProfileSnapshots`: 모델의 메모·갱신 요청이 실제 프로필과 애드온 요청에 섞이지 않게). 프로필을 실은 질의는 답 캐시를 읽지도 쓰지도 않는다.
- `capabilities(svc)`: 지금 붙을 도구와 이유, 실행기 준비 상태(`connect`: 활성 선택의 준비 여부와 경로별 Gate 결과), 로컬 데이터(`local_data`).
- `python -m wask.playground ask "질문" [--fake] [--ctx race=Orc,...] [--json]`: 브라우저 없이 한 건을 처리한다.

트레이스(`playground_trace.TraceStore`)는 입구가 질의의 `Job.route` 에 tap 을 넣어 모은다. HTTP·SSE 처리는 `wask.playground_api`(묶음 G2)다.
답 캐시 재료가 아니다(`service.EPOCH_EXCLUDED`).
"""
from __future__ import annotations

import argparse
import collections
import dataclasses
import functools
import json
import re
import secrets
import shutil
import sys
import threading
import time
from pathlib import Path

import wask.claude_runner as claude_runner
from wask.connect import errors as connect_errors, routes as connect_routes
from wask.connect.errors import ConnectError
from wask.connect.gate import GateResult
from wask.connect.runtime import adapter_missing_message, infer_code
from wask.playground_trace import TraceStore, prompt_summary

PREFIX = "PL0"                                   # 애드온 질의 ID 알파벳에는 0 과 L 이 없어 애드온이 이 접두를 만들 수 없다
CODE_ALPHABET = "23456789ACDEFGHJKMNPQRTWXY"     # 애드온 Chat/MsgId.lua 의 MSGID_ALPHABET 과 같다
SESSION_RE = re.compile(r"^" + PREFIX + "[" + CODE_ALPHABET + r"]{3}\Z")
QID_RE = re.compile(r"^" + PREFIX + "[" + CODE_ALPHABET + r"]{3}-[0-9]{3,}\Z")   # 입구가 내는 질의 ID 의 모양
SLOT = 0                                         # 입구가 주는 슬롯 번호. 애드온 경로는 1~256 만 받는다
SID_PREFIX = "pg:"                               # 기록의 세션 값. 애드온 세션과 섞이지 않는다. 프로필은 사용자 정보를 고른 질의에만 붙는다
PROFILE_RE = re.compile(r"^[0-9a-f]{8}\Z")      # 적재된 프로필 id(`profiles.PID_RE` 와 같은 모양). 소문자 16진 8자리만 받는다
SNAPSHOT_DIR = "playground-profiles"            # 프로필 저장소 옆에 두는 질의별 사본 폴더 이름
PROFILE_MARK = 6                                 # 기록·응답·로그에 남기는 프로필 id 앞 글자 수
TEXT_MAX = claude_runner.MAX_TEXT_CHARS
HISTORY_TURNS = 4
HISTORY_A_CHARS = 400
PENDING_PER_SESSION = 1
PENDING_TOTAL = 4
SESSIONS_MAX = 50
GATE_GRACE_S = 10.0                              # 끝난 질의의 쓰기 차단을 유지하는 시간(진행 레코드의 늦은 쓰기)
INTENTS = ("ask", "hunt", "growth")
ASSUMED = {"race": "Human", "faction": "Alliance", "class": "WARRIOR", "level": 60}   # ctx 를 보냈지만 캐릭터 값이 빠진 항목의 기본값
# ctx 를 보내지 않은 질의(질의-답변 채팅)가 하네스에 넣는 자리표시자. 하네스(`validate_query`·`build_prompt`)가 네 값을 필수로 받아
# 줄을 항상 만들기 때문에 값을 비울 수 없다. 실제 종족·진영·직업이 아니라서 로컬 DB 도구의 고정 인자(--race 등)로는 넘기지 않는다.
BARE = {"race": "Unknown", "faction": "Unknown", "class": "Unknown", "level": 60}
PINNED_LOCAL_FLAGS = ("--faction", "--race", "--class", "--level")      # `AskService.local_mcp_for` 가 질의의 캐릭터로 붙이는 인자
CTX_KEYS = ("race", "faction", "class", "level")
META_KEYS = ("zone", "subzone", "xp", "spec")
REQ_KEYS = ("session", "intent", "text", "ctx", "options")
OPTION_DEFAULTS = {"cache_read": False, "cache_write": False, "persona": True, "followup": True,
                   "route": None, "model": None, "effort": None, "local_data": True, "profile": None}
CTX_LABEL_HEAD = "가정 캐릭터(게임 정보 아님)"
FINAL = ("done", "error")
DETAIL_RE = re.compile(r"^[a-z]{2,8}:[A-Za-z0-9._:?\-]{1,64}\Z")   # 어댑터의 오류 상세(`executors.base.err_detail`)의 모양
_CODE_BAD = re.compile(r"[^A-Za-z0-9._:()\- ?]")             # 로그·트레이스에 올리는 오류 코드에서 뺄 문자(본문이 섞여도 한 줄로)

# 입구가 부르는 AskService 멤버. 이름이 바뀌면 test_playground 가 먼저 실패한다(docs/36f P-06)
USES = ("_new_record", "_finish", "_nocache", "_jobs_cv", "jobs", "lock", "giveups", "_kill_active", "_recs",
        "store", "cache", "cache_route", "cache_epoch", "cache_misses", "costs", "daily_usd", "paused", "persona",
        "names", "_apply_local", "_log_quests", "_link_sources", "_drop_ko_missing", "stats", "current", "slots",
        "local", "local_mcp", "wiki_mcp", "wowdb_cb", "lexicon", "_pass_wowdb", "_pass_local", "_pass_wiki",
        "last_frame_t", "_say", "ask_fn", "deep_timeout", "start", "stop", "_snapshot_route", "bus", "router",
        "profiles", "sid_pid", "_mcp_by_qid", "_pass_state", "bind_profile")

MESSAGES = {
    "bad_query": "질문 형식이 올바르지 않습니다: {field}",
    "paused": "질문 처리가 멈춰 있습니다. 트레이에서 다시 시작한 뒤 보내세요.",
    "busy": "이 대화의 앞 질문이 아직 끝나지 않았습니다.",
    "queue_full": "playground 대기 질문이 많습니다. 잠시 뒤 다시 보내세요.",
    "internal": "질문을 접수하지 못했습니다. 서비스 로그를 확인하세요.",
    "setup_required": "연결 설정이 끝나지 않았습니다. 모델 선택에서 경로를 고르고 로그인하세요.",
    "route_unsupported": "이 서비스에는 경로 지정을 받는 연결 계층이 없습니다.",
    "invalid": "경로 지정 값이 올바르지 않습니다: {field}",
    "profile_unavailable": "이 서비스에는 사용자 정보(플레이어 프로필) 저장소가 없습니다.",
    "profile_not_found": "고른 사용자 정보(플레이어 프로필)를 찾지 못했습니다.",
}
STATUS = {"bad_query": 400, "paused": 409, "busy": 409, "queue_full": 409, "internal": 500, "setup_required": 409,
          "route_unsupported": 409, "invalid": 400, "profile_unavailable": 409, "profile_not_found": 400}
GATE_STATUS = 409                                # 경로 지정 질의가 Gate 를 지나지 못한 거부(코드는 연결 계층의 것)
FIELD_MAX = 40                                   # 오류 field 에 넣는 이름의 최대 길이(요청의 키 이름이 들어갈 수 있다)


class PlaygroundError(Exception):
    """입구의 거부. code 는 docs/36f 2.2 의 오류 코드, status 는 HTTP 상태(G2 가 쓴다). 본문에 질문 원문을 넣지 않는다."""

    def __init__(self, code: str, field: str | None = None, *, status: int | None = None, message: str | None = None,
                 extra: dict | None = None):
        field = None if field is None else str(field)[:FIELD_MAX]
        self.code, self.field = code, field
        self.status = STATUS[code] if status is None else status
        self.message = message or MESSAGES[code].format(field=field or "")
        self.extra = dict(extra or {})           # 경로 id·사유·고지 식별자처럼 비밀이 아닌 값만
        super().__init__(self.message)

    def as_dict(self) -> dict:
        out = {"error": self.code, "message": self.message}
        if self.field:
            out["field"] = self.field
        out.update(self.extra)
        return out

    @classmethod
    def gate(cls, route_id: str, reason: str, detail: dict | None = None) -> "PlaygroundError":
        """경로 지정 질의가 매 추론 전 Gate 를 지나지 못했다: 409 와 연결 계층의 사유 코드(`wask/connect/errors.py`)를 그대로 쓴다.
        고지가 없거나 낡아서 막힌 경우(Gate 가 `policy_blocked` 와 고지 정보를 함께 준다)는 `notice_required` 로 말한다."""
        extra: dict = {"route": route_id}
        code = infer_code(GateResult(False, reason or connect_errors.POLICY_BLOCKED, detail))
        if code == "notice_required":
            extra["notice"] = {"group": detail["group"], "key": detail.get("key"), "version": detail["version"]}
        elif code == connect_errors.ADAPTER_MISSING:
            return cls(code, status=GATE_STATUS, message=adapter_missing_message(route_id), extra=extra)
        msg = connect_errors.MESSAGES.get(code) or connect_errors.API_MESSAGES.get(code) or "이 경로는 지금 사용할 수 없습니다."
        return cls(code, status=GATE_STATUS, message=msg, extra=extra)


def _service_module(svc):
    """서비스 객체가 정의된 모듈(`python -m wask.service` 로 띄우면 __main__). 같은 모듈의 함수를 써서 두 번 import 하지 않는다."""
    return sys.modules[type(svc).__module__]


# ---------------------------------------------------------------- 슬롯 쓰기 차단
class SlotGate:
    """`svc.slots` 래퍼. 슬롯 번호 0 이나 등록한 playground 질의 ID 의 쓰기는 버리고 `([], [])` 를 돌려준다.
    그 밖은 안쪽 저장소로 넘긴다. 속성 읽기·쓰기(`decorate` 등)도 안쪽으로 넘긴다(docs/36f 2.7, P-05).
    슬롯 0 판정이 먼저다: 안쪽 `window(0, …)` 는 예외를 내고, 그 예외가 `_finish` 에서 나면 작업 스레드가 끝난다."""

    _OWN = ("_inner", "_blocked", "_gate_lock", "blocked_writes")

    def __init__(self, inner):
        object.__setattr__(self, "_inner", inner)
        object.__setattr__(self, "_blocked", set())
        object.__setattr__(self, "_gate_lock", threading.Lock())
        object.__setattr__(self, "blocked_writes", 0)

    @property
    def inner(self):
        return self._inner

    def block(self, qid: str) -> None:
        with self._gate_lock:
            self._blocked.add(qid)

    def release(self, qid: str) -> None:
        with self._gate_lock:
            self._blocked.discard(qid)

    def blocked(self, qid) -> bool:
        with self._gate_lock:
            return qid in self._blocked

    def _stops(self, start, record) -> bool:
        if start == SLOT:
            return True
        return isinstance(record, dict) and self.blocked(record.get("qid"))

    def _count(self) -> None:
        with self._gate_lock:
            object.__setattr__(self, "blocked_writes", self.blocked_writes + 1)

    def write_window(self, start, count, record):
        if self._stops(start, record):
            self._count()
            return [], []
        return self._inner.write_window(start, count, record)

    def write(self, n, record):
        if self._stops(n, record):
            self._count()
            return None
        return self._inner.write(n, record)

    def __getattr__(self, name):
        return getattr(object.__getattribute__(self, "_inner"), name)

    def __setattr__(self, name, value):
        if name in self._OWN:
            object.__setattr__(self, name, value)
        else:
            setattr(self._inner, name, value)


# ---------------------------------------------------------------- 사용자 정보(프로필)
def profile_mark(pid: str) -> dict:
    """기록·응답에 남기는 프로필 표시: 사용 여부와 id 앞 6자리만(상태 값은 넣지 않는다)."""
    return {"used": True, "id6": pid[:PROFILE_MARK]}


class ProfileSnapshots:
    """질의별 프로필 사본 `<프로필 폴더의 부모>/playground-profiles/<qid>/<pid>.json`.
    wowfstate(`state_mcp`)는 프로필 파일에 메모(remember·forget_note)를 쓰고 `<pid>.wants.json` 에 갱신 요청을 쓴다.
    애드온 질의는 다음 질의 때 그 요청을 가져가 게임에 상태를 달라고 하므로, 시험 질의는 사본에 띄워 실제 프로필과 애드온 요청을 바꾸지 않는다.
    읽기만 하는 곳(wowlocal `--profile`, 답 후처리)은 실제 프로필을 본다. 사본은 질의의 쓰기 차단이 풀릴 때 지운다."""

    def __init__(self, profiles_root, link_cls):
        self.root = Path(profiles_root).parent / SNAPSHOT_DIR
        self._link_cls = link_cls

    def clear(self) -> None:
        """지난 실행이 남긴 사본을 모두 지운다(서비스 시작 때 한 번)."""
        shutil.rmtree(self.root, ignore_errors=True)

    def make(self, qid: str, pid: str, src: Path):
        """사본을 만들고, 그 폴더를 저장소로 보는 `ProfileLink`(서비스와 같은 클래스: 같은 `state_mcp` 인자)를 돌려준다."""
        d = self.root / qid
        d.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, d / f"{pid}.json")
        return self._link_cls(object(), d)

    def drop(self, qid: str) -> None:
        shutil.rmtree(self.root / qid, ignore_errors=True)


# ---------------------------------------------------------------- 세션
class Session:
    def __init__(self, code: str):
        self.code = code
        self.n = 0                     # 마지막으로 낸 질의 번호
        self.turns: collections.deque = collections.deque(maxlen=HISTORY_TURNS)
        self.active: str | None = None  # 대기·실행 중 질의 ID
        self.last_qid: str | None = None
        self.t = time.time()


def _route_label(res) -> str:
    """로그·화면용 `경로|모델` 한 토큰(카탈로그 값만 들어간다)."""
    r = getattr(res, "route", None)
    return f"{getattr(r, 'id', '-')}|{getattr(res, 'model', None) or '-'}"


def ctx_label(q: dict, sv) -> str:
    return f"{CTX_LABEL_HEAD}: {sv.context_line(q)}"


class Entrance:
    """playground 질의의 입구. 스레드 안전(HTTP 처리 스레드 여럿이 불러도 된다). 잠금 순서는 입구 잠금 → `svc.lock` 하나뿐이다."""

    def __init__(self, svc, gate: SlotGate, tracer: "TraceStore | None" = None):
        self.svc, self.gate, self.tracer = svc, gate, tracer
        self.sv = _service_module(svc)
        prof = getattr(svc, "profiles", None)
        self.snapshots = ProfileSnapshots(prof.root, self.sv.ProfileLink) if prof is not None else None
        self._lock = threading.RLock()
        self._sessions: collections.OrderedDict = collections.OrderedDict()
        self._qids: dict = {}          # qid → {"session", "t", "final_t", "cancelled"}

    # ---------- 조회 ----------
    def sessions(self) -> list[dict]:
        """세션 목록(질문 원문 없음): [{session, turns, last_qid, t}]."""
        with self._lock:
            self._reconcile()
            return [{"session": s.code, "turns": len(s.turns), "last_qid": s.last_qid, "t": s.t}
                    for s in reversed(self._sessions.values())]

    def history(self, code: str) -> list[dict]:
        with self._lock:
            self._reconcile()
            s = self._sessions.get(code)
            return [dict(t) for t in s.turns] if s else []

    def is_playground(self, qid: str) -> bool:
        with self._lock:
            return qid in self._qids

    def pending(self) -> int:
        with self._lock:
            self._reconcile()
            return self._pending()

    def _pending(self) -> int:
        return sum(1 for e in self._qids.values() if e["final_t"] is None)

    def _record(self, qid: str) -> dict | None:
        return self.svc._recs.get(qid) or self.svc.store.resolve(qid)

    def _reconcile(self) -> None:
        """끝난 질의를 세션에서 풀고 이력에 넣는다. 유예가 지난 질의는 쓰기 차단과 취소 표시를 지운다.
        버스 이벤트를 기다리지 않는다(시작 전 취소는 `_finish` 를 지나지 않아 answer 이벤트가 없다)."""
        now = time.time()
        for qid, ent in list(self._qids.items()):
            if ent["final_t"] is None:
                rec = self._record(qid)
                status = rec.get("status") if rec else "error"
                if status not in FINAL:
                    continue
                ent["final_t"] = now
                s = self._sessions.get(ent["session"])
                if s is not None:
                    if s.active == qid:
                        s.active = None
                    if rec and status == "done" and not ent["cancelled"]:
                        self._add_turn(s, rec)
            elif now - ent["final_t"] >= GATE_GRACE_S:
                self.gate.release(qid)
                if self.snapshots is not None:
                    self.snapshots.drop(qid)
                with self.svc.lock:
                    self.svc.giveups.discard(qid)
                self.svc._nocache.discard(qid)
                del self._qids[qid]

    def _add_turn(self, s: Session, rec: dict) -> None:
        """`AskService._add_turn` 과 같은 규칙: 토큰을 이름으로, 답 400자, 프리셋은 이름을 질문으로."""
        lines = rec.get("lines") or []
        a = " ".join(self.sv.detokenize(str(x), rec.get("entities") or {}) for x in lines)[:HISTORY_A_CHARS]
        qq = rec.get("question") or self.sv.PRESET_NAMES.get(rec.get("intent"), "")
        if qq and a:
            s.turns.append({"q": qq, "a": a})

    # ---------- 요청 검사 ----------
    @staticmethod
    def _options(req: dict) -> dict:
        raw = req.get("options")
        if raw is None:
            raw = {}
        if not isinstance(raw, dict):
            raise PlaygroundError("bad_query", "options")
        out = dict(OPTION_DEFAULTS)
        for k, v in raw.items():
            if k not in OPTION_DEFAULTS:
                raise PlaygroundError("bad_query", f"options.{k}")
            if k in ("route", "model", "effort", "profile"):
                if v is not None and not isinstance(v, str):
                    raise PlaygroundError("bad_query", f"options.{k}")
            elif not isinstance(v, bool):
                raise PlaygroundError("bad_query", f"options.{k}")
            out[k] = v
        if out["route"] is not None and connect_routes.get(out["route"]) is None:
            raise PlaygroundError("invalid", "options.route")           # 매니페스트에 없는 경로 id
        if out["model"] is not None and out["route"] is None:
            raise PlaygroundError("bad_query", "options.model")         # 모델은 경로와 함께만 받는다
        if out["effort"] is not None and out["route"] is None:
            raise PlaygroundError("bad_query", "options.effort")        # 추론 깊이도 경로와 함께만 받는다
        if out["profile"] is not None and not PROFILE_RE.match(out["profile"]):
            raise PlaygroundError("bad_query", "options.profile")       # 프로필 id 모양만(경로 문자·대문자·길이 위반은 여기서 끝난다)
        return out

    @staticmethod
    def _query_input(req: dict) -> tuple:
        """요청 → (`validate_query` 입력, ctx 없음 여부). 컨텍스트 값은 하네스 규칙이 검사하고, 받는 메타는 지역·하위 지역·경험치·특성뿐이다(P-02).
        ctx 가 없거나 비어 있으면 ctx 없음(`bare`): 캐릭터 자리는 `BARE` 자리표시자이고 메타는 없다. ctx 를 보냈으면 빠진 캐릭터 값만 `ASSUMED` 로 채운다."""
        intent = req.get("intent", "ask")
        if intent not in INTENTS:
            raise PlaygroundError("bad_query", "intent")
        ctx = req.get("ctx")
        if ctx is None:
            ctx = {}
        if not isinstance(ctx, dict):
            raise PlaygroundError("bad_query", "ctx")
        for k in ctx:
            if k not in CTX_KEYS + META_KEYS + ("preset",):
                raise PlaygroundError("bad_query", f"ctx.{k}")
        bare = not ctx
        qi = {"intent": intent, "locale": "koKR"}
        for k in CTX_KEYS:
            v = ctx.get(k)
            qi[k] = (BARE if bare else ASSUMED)[k] if v is None or v == "" else v
        qi["meta"] = {k: ctx[k] for k in META_KEYS if ctx.get(k) not in (None, "")}
        if intent == "ask":
            text = req.get("text")
            if not isinstance(text, str) or not text.strip():
                raise PlaygroundError("bad_query", "text")
            if len(text) > TEXT_MAX:
                raise PlaygroundError("bad_query", "text")
            qi["text"] = text
        return qi, bare

    def _session_for(self, code) -> Session:
        if code is None or code == "":
            return self._new_session()
        if not isinstance(code, str) or not SESSION_RE.match(code):
            raise PlaygroundError("bad_query", "session")
        s = self._sessions.get(code)
        if s is None:                   # 서비스 재시작 뒤 화면이 가진 세션 코드: 이력 없이 다시 만든다
            s = self._sessions[code] = Session(code)
            self._trim_sessions()
        return s

    def _new_session(self) -> Session:
        while True:
            code = PREFIX + "".join(secrets.choice(CODE_ALPHABET) for _ in range(3))
            if code not in self._sessions:
                break
        s = self._sessions[code] = Session(code)
        self._trim_sessions()
        return s

    def _trim_sessions(self) -> None:
        while len(self._sessions) > SESSIONS_MAX:
            old = next((c for c, s in self._sessions.items() if s.active is None), None)
            if old is None:
                return
            del self._sessions[old]
            self.svc.sid_pid.pop(SID_PREFIX + old, None)

    def _next_qid(self, s: Session) -> str:
        """`<세션 코드>-<세 자리 이상 번호>`. 이미 있는 기록(재시작 전 기록 포함)과 겹치는 번호는 건너뛴다."""
        while True:
            s.n += 1
            qid = f"{s.code}-{s.n:03d}"
            if qid not in self.svc._recs and self.svc.store.resolve(qid) is None:
                return qid

    # ---------- 제출 ----------
    def submit(self, req: dict) -> dict:
        """질의 하나를 받는다. 반환: {qid, session, status, queue, ctx_label, tools}. 거부는 PlaygroundError.
        status 가 queued 면 결과는 기록(`svc.get_query(qid)`)과 버스 이벤트로 온다. 캐시 적중·예산 초과는 바로 끝난다."""
        svc, sv = self.svc, self.sv
        if not isinstance(req, dict):
            raise PlaygroundError("bad_query", "body")
        for k in req:
            if k not in REQ_KEYS:
                raise PlaygroundError("bad_query", k)
        opts = self._options(req)
        qi, bare = self._query_input(req)
        with self._lock:
            self._reconcile()
            if svc.paused:              # 트레이의 "질문 처리 멈춤"을 존중한다(P-12)
                raise PlaygroundError("paused")
            code = req.get("session")
            if code not in (None, "") and (not isinstance(code, str) or not SESSION_RE.match(code)):
                raise PlaygroundError("bad_query", "session")
            old = self._sessions.get(code) if code else None
            if old is not None and old.active is not None:
                raise PlaygroundError("busy")
            if self._pending() >= PENDING_TOTAL:
                raise PlaygroundError("queue_full")
            if opts["persona"]:
                pers = svc.persona.get()
                if pers:
                    qi["persona"] = pers
            if qi["intent"] == "ask" and opts["followup"] and old is not None and old.turns:
                qi["history"] = [dict(t) for t in old.turns]
            try:
                q = claude_runner.validate_query(qi)
            except claude_runner.QueryError as e:
                raise PlaygroundError("bad_query", str(e).split(" ", 1)[0]) from None
            pid = opts["profile"]
            if pid is not None:
                self._check_profile(pid)
            self._guard_setup()
            target = self._target(opts)     # 경로 지정 질의: 접수 시점의 경로·모델·실행기 스냅샷(P-24). 거부는 세션·질의 ID 를 만들기 전에
            s = self._session_for(code)
            qid = self._next_qid(s)
            self.gate.block(qid)        # _finish 에 닿을 수 있는 어느 경로보다 먼저
            self._qids[qid] = {"session": s.code, "t": time.time(), "final_t": None, "cancelled": False}
            s.active, s.last_qid, s.t = qid, qid, time.time()
            self._sessions.move_to_end(s.code)
            sid = SID_PREFIX + s.code
            t_recv = time.time()
            if pid is None:
                svc.sid_pid.pop(sid, None)      # 앞 질문에서 고른 사용자 정보가 이 질문에 남지 않게
            else:
                try:
                    q = self._bind_profile(qid, sid, pid, qi)
                except Exception as e:
                    svc._mcp_by_qid.pop(qid, None)
                    self._abort(qid, sid, q, claude_runner.cache_key(q), t_recv, e)
                    raise PlaygroundError("internal") from e
            key = claude_runner.cache_key(q)
            try:
                rec = svc._new_record(qid, sid, {"intent": q["intent"]}, q, key, SLOT, t_recv)
                if pid is not None:
                    rec["profile"] = profile_mark(pid)
                txt = f" 질문 {len(q['text'])}자" if q.get("text") else ""
                if q.get("history"):
                    txt += f" 이력 {len(q['history'])}턴"
                if target is not None:
                    txt += f" 경로 {_route_label(target)}"      # 경로 id 와 모델만(카탈로그 값)
                if pid is not None:
                    txt += f" 프로필 {pid[:PROFILE_MARK]}"      # 프로필 id 앞 6자리만(상태 값 없음)
                svc._say(f"playground 질의 수신 {qid} {q['intent']}{txt}", pub=f"playground 질의 수신 {qid} {q['intent']}{txt}")
                self._admit(qid, sid, q, key, t_recv, opts, target, bare)
            except Exception as e:
                self._abort(qid, sid, q, key, t_recv, e)
                raise PlaygroundError("internal") from e
            self._reconcile()
            return {"qid": qid, "session": s.code, "status": rec["status"],
                    "queue": {"pending": svc.jobs.qsize(), "running": 1 if svc.current else 0},
                    "ctx_label": None if bare else ctx_label(q, sv), "tools": _tools(svc, opts),
                    "profile": None if pid is None else profile_mark(pid)}

    def _check_profile(self, pid: str) -> None:
        """사용자 정보로 고른 프로필이 있는지(형식은 `_options` 가 이미 봤다). 저장소가 없으면 409, 파일이 없으면 400."""
        prof = getattr(self.svc, "profiles", None)
        if prof is None or self.snapshots is None:
            raise PlaygroundError("profile_unavailable")
        try:
            ok = prof.exists(pid)
        except Exception:
            ok = False
        if not ok:
            raise PlaygroundError("profile_not_found", "options.profile")

    def _bind_profile(self, qid: str, sid: str, pid: str, qi: dict) -> dict:
        """애드온 질의와 같은 `AskService.bind_profile` 로 상태 목차·wowfstate 를 싣고, 세션의 `sid_pid` 를 그 프로필로 둔다
        (wowlocal `--profile`, 퀘스트 로그·장비 후처리가 `sid_pid` 로 프로필을 찾는다). wowfstate 는 이 질의의 사본을 띄운다.
        애드온 질의와 달리 갱신 요청(want)은 계산하지 않는다(받을 애드온이 없고, 계산이 프로필에 표시를 남긴다). 반환은 다시 검증한 질의."""
        svc = self.svc
        link = self.snapshots.make(qid, pid, svc.profiles.profile_path(pid))
        svc.sid_pid[sid] = pid
        svc.bind_profile(qid, pid, qi, mcp_link=link)
        return claude_runner.validate_query(qi)

    def _abort(self, qid, sid, q, key, t_recv, exc) -> None:
        """접수 도중 예외: 기록을 오류(internal)로 끝내 세션·대기 수가 풀리게 한다. 큐에는 넣지 않은 상태다.
        `_finish` 마저 실패하면 기록만 직접 오류로 바꾼다(기록이 없으면 `_reconcile` 이 끝난 것으로 본다)."""
        svc = self.svc
        try:
            svc._say(f"오류: playground 접수 실패 {qid} ({type(exc).__name__})", level="error")
        except Exception:
            pass
        rec = svc._recs.get(qid)
        if rec is not None and rec.get("status") not in FINAL:    # 끝난 기록(마무리의 뒷부분에서 실패)은 덮지 않는다
            try:
                svc._finish(qid, sid, q["intent"], key, SLOT, t_recv, {"ok": False, "error": "internal"}, False,
                            has_text="text" in q)
            except Exception:
                pass
        if rec is not None and rec.get("status") not in FINAL:
            rec.update(status="error", err="internal", t_done=time.time())
        svc._nocache.discard(qid)
        self._reconcile()

    def _guard_setup(self) -> None:
        """첫 실행 가드(36e A-05, 36f 8절): 연결 계층이 있고 준비 상태가 거짓이면 409 `setup_required`(사유는 `reason`).
        경로를 지정한 질의에도 같이 적용한다. 연결 계층이 없는 서비스(가짜 실행기·시험)와 준비 상태를 내지 못하는 계층은 막지 않는다."""
        fn = getattr(getattr(self.svc, "router", None), "readiness", None)
        if fn is None:
            return
        try:
            rd = fn()
        except Exception as e:
            raise PlaygroundError("internal") from e
        if not rd["ready"]:
            raise PlaygroundError("setup_required", extra={"reason": (rd.get("setup") or {}).get("reason")})

    def _target(self, opts):
        """`options.route`(+`model`)가 있으면 `ConnectRuntime.resolve` 로 스냅샷을 잡는다(없으면 None: 활성 선택으로 가는 기존 경로).
        매 추론 전 Gate 를 지나지 못하면 409(`PlaygroundError.gate`), 카탈로그 밖 모델은 409 `invalid`. 다른 경로로 폴백하지 않는다."""
        rid = opts["route"]
        if rid is None:
            return None
        router = getattr(self.svc, "router", None)
        resolve = getattr(router, "resolve", None)
        if resolve is None:
            raise PlaygroundError("route_unsupported")
        try:
            kw = {k: opts[k] for k in ("model", "effort") if opts[k] is not None}     # 없으면 그 경로의 기억된 값(깊이를 모르는 라우터에는 넘기지 않는다)
            res = resolve(rid, **kw) if kw else resolve(rid)
        except ConnectError as e:
            if e.code == "unknown_route":
                raise PlaygroundError("invalid", "options.route") from None
            raise PlaygroundError(e.code if e.code in connect_errors.API_CODES else "internal", f"options.{e.extra.get('field', 'model')}",
                                  status=GATE_STATUS, message=e.message, extra={"route": rid}) from None
        except Exception as e:
            raise PlaygroundError("internal") from e
        g = res.gate
        if g is not None and not g.passed:
            raise PlaygroundError.gate(rid, g.reason, g.detail)
        return res

    def _admit(self, qid, sid, q, key, t_recv, opts, target=None, bare=False) -> None:
        """`on_q` 의 캐시 판정·예산·큐 넣기와 같은 순서. 맥락 의존 질의는 옵션과 무관하게 캐시를 읽지도 쓰지도 않는다(36f 2.1 의 7).
        경로를 지정한 질의(`target`)도 옵션과 무관하게 읽지도 쓰지도 않는다(P-17: 서비스의 `cache_route` 는 하나라 다른 경로의 답과 섞이면 안 된다).
        로컬 데이터를 끈 질의도 같다(캐시 키·서명에 도구 구성이 없어 켠 질의의 답과 섞이면 안 된다).
        사용자 정보(프로필)를 실은 질의도 같다(키·서명에 프로필이 없고, 프리셋 질의는 애드온 규칙으로는 상태 목차가 있어도 캐시된다)."""
        svc, sv = self.svc, self.sv
        ctx_dep = bool(q.get("history")) or bool(q.get("thread")) or \
            (q["intent"] == "ask" and bool(q.get("state_index")))
        no_cache = target is not None or not opts["local_data"] or opts.get("profile") is not None
        if ctx_dep or no_cache or not opts["cache_write"]:
            svc._nocache.add(qid)       # _work 의 cache.put 이 이 집합을 본다
        route = self._route(qid, q, target, opts, bare)     # 접수 시점의 경로 스냅샷(`on_q` 와 같다). 실행기 호출에 tap 이 붙는다
        hit = None
        read = not ctx_dep and not no_cache and opts["cache_read"]
        if read:
            hit = svc.cache.get(key, sig=sv.answer_sig(route.cache_route, q), epoch=svc.cache_epoch)
        has_text = "text" in q
        if hit:
            svc.stats["cache_hit"] += 1
            res = sv.apply_locale({"ok": True, "lines": hit["lines"], "src": hit.get("src", ""),
                                   "conf": hit.get("conf", "low"), "report": hit.get("report") or {},
                                   "sources": hit.get("sources") or [], "refs": hit.get("refs") or [],
                                   "entities_used": hit.get("entities_used") or {}},
                                  q["locale"], svc.names.snapshot(), q.get("meta"))
            res = svc._apply_local(res, q["locale"] == "koKR", q.get("meta"))
            if q["locale"] == "koKR":
                res = sv.autolink.apply(res, svc._log_quests("", q), {}, limit=sv.REFS_MAX, **svc._link_sources("", q))
                res = svc._drop_ko_missing(res)
            svc._finish(qid, sid, q["intent"], key, SLOT, t_recv, res, True, has_text=has_text)
            return
        if read:                        # 읽지 않은 질의는 대시보드 적중률에 넣지 않는다
            svc.cache_misses += 1
        if svc.daily_usd is not None and svc.costs.spent_today() >= svc.daily_usd:   # playground 도 같은 예산에 센다(P-16)
            svc._finish(qid, sid, q["intent"], key, SLOT, t_recv, {"ok": False, "error": "daily_budget"}, False,
                        has_text=has_text)
            return
        with svc._jobs_cv:
            svc.jobs.put(sv.Job(qid, sid, q, key, SLOT, t_recv, route=route))
            svc._jobs_cv.notify()

    def _route(self, qid: str, q: dict, target=None, opts=None, bare=False):
        """경로 스냅샷. 경로를 지정한 질의는 접수 때 잡은 `target`, 아니면 활성 선택의 스냅샷이다.
        실행 함수는 `_shaped`(로컬 DB 도구 인자 손질)로 감싸고, 트레이스 저장소가 있으면 항목을 만들고(프롬프트 요약과 경로 id·모델 포함)
        그 바깥에 tap 을 붙인 사본을 돌려준다.
        경로의 실행 함수는 연결 계층이 있으면 `Resolved.ask_fn`, 없으면 `svc.ask_fn` 이라 `Job.route` 로 잡아야 어느 쪽이든 닿는다."""
        route = target if target is not None else self.svc._snapshot_route()
        opts = opts or OPTION_DEFAULTS
        if bare or not opts["local_data"]:
            route = dataclasses.replace(route, ask_fn=_shaped(route.ask_fn, bare, opts["local_data"]))
        tr = self.tracer
        if dataclasses.is_dataclass(route):      # 실패한 호출의 오류 코드·오류 상세를 로그와 트레이스에 qid 와 함께 남긴다
            route = dataclasses.replace(route, ask_fn=_failure_noted(route.ask_fn, self.svc, tr, qid))
        if tr is None:
            return route
        try:
            tools = [t["name"] for t in _tools(self.svc, opts) if t["active"]]
            summary = prompt_summary(q, tools, tr.user_re)
        except Exception:               # 요약 실패가 질의를 막지 않는다
            summary = None
        rid = getattr(getattr(route, "route", None), "id", None)
        summary = {**(summary or {}), "route": rid, "model": getattr(route, "model", None), "pinned": target is not None,
                   "tier": getattr(route, "tier", None), "model_source": (getattr(route, "resolution", None) or {}).get("source"),
                   "effort": getattr(route, "effort", None), "effort_source": (getattr(route, "effort_resolution", None) or {}).get("source"),
                   "profile": (opts.get("profile") or "")[:PROFILE_MARK] or None}
        tr.begin(qid, summary)
        return dataclasses.replace(route, ask_fn=tr.tap(qid, route.ask_fn))

    # ---------- 취소 ----------
    def cancel(self, qid: str) -> dict:
        """결과: skipped(시작 전, 호출하지 않음), suppressed(실행 중, 결과는 기록에만·캐시 쓰기 없음), finished, unknown.
        실행 중인 실행기 자식은 끝나지 않는다(단일 실행 경로는 proc_holder 를 넘기지 않는다. 실제 종료는 묶음 G5)."""
        svc = self.svc
        with self._lock:
            self._reconcile()
            ent = self._qids.get(qid) if isinstance(qid, str) else None
            if ent is None:
                return {"qid": qid if isinstance(qid, str) else None, "result": "unknown"}
            if ent["final_t"] is not None:
                return {"qid": qid, "result": "finished"}
            with svc.lock:              # 작업 스레드가 큐에서 꺼내는 것과 같은 잠금 안에서 판정한다
                queued = any(getattr(j, "qid", None) == qid for j in list(svc.jobs.queue))
                running = not queued and svc.current is not None and svc.current.qid == qid
                if queued or running:
                    svc.giveups.add(qid)
                    svc._nocache.add(qid)
            if not (queued or running):
                self._reconcile()
                return {"qid": qid, "result": "finished"}
            ent["cancelled"] = True
            if queued:                  # 시작 전 취소는 세션을 바로 푼다(작업 스레드가 꺼낼 때 건너뛴다)
                s = self._sessions.get(ent["session"])
                if s is not None and s.active == qid:
                    s.active = None
        svc._kill_active(qid)           # 빠른 답 병렬 경로만 해당한다
        result = "skipped" if queued else "suppressed"
        svc._say(f"playground 취소 {qid} ({result})", pub=f"playground 취소 {qid} ({result})")
        return {"qid": qid, "result": result}

    # ---------- 기다리기(헤드리스·시험) ----------
    def wait(self, qid: str, timeout: float) -> dict | None:
        """기록이 끝날 때까지 기다린다. 끝난 기록(원본) 또는 시간 초과면 None."""
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            rec = self._record(qid)
            if rec is not None and rec.get("status") in FINAL:
                with self._lock:
                    self._reconcile()
                return rec
            time.sleep(0.02)
        return None


# ---------------------------------------------------------------- 로컬 DB 도구 손질
def _unpinned(cfg):
    """wowlocal 실행 설정에서 질의의 캐릭터로 고정하는 인자(--faction·--race·--class·--level 과 값)를 뺀 사본.
    고정되면 모델이 도구 인자로 준 값이 무시되므로, 실제 캐릭터가 없는 질의에서는 자리표시자가 도구를 고정하면 안 된다."""
    if not isinstance(cfg, dict):
        return cfg
    out, args, i = dict(cfg), list(cfg.get("args") or []), 0
    kept = []
    while i < len(args):
        if args[i] in PINNED_LOCAL_FLAGS:
            i += 2
            continue
        kept.append(args[i])
        i += 1
    out["args"] = kept
    return out


def _shaped(ask_fn, bare: bool, local_data: bool):
    """실행 함수 호출의 `local_mcp` 를 질의 옵션에 맞춘다: 로컬 데이터를 껐으면 뺀다(wowlocal 도구도, 그 서버가 필요한 사전 조회도 없다),
    ctx 가 없으면 캐릭터 고정 인자를 뺀다. 다른 인자는 손대지 않고, 없던 `local_mcp` 를 만들어 넣지도 않는다."""
    @functools.wraps(ask_fn)
    def shaped(q, *args, **kw):
        if "local_mcp" in kw:
            if not local_data:
                kw = {k: v for k, v in kw.items() if k != "local_mcp"}
            elif bare:
                kw = {**kw, "local_mcp": _unpinned(kw["local_mcp"])}
        return ask_fn(q, *args, **kw)
    return shaped


def failure_view(res) -> "tuple[str, str | None] | None":
    """실패한 실행 결과의 (오류 코드, 오류 상세). 성공이거나 dict 가 아니면 None. 코드는 60자까지, 상세는 어댑터가 `timing.err_detail` 에 실은
    `<종류>:<이름>` 모양일 때만(그 밖의 값은 버린다: 기록·로그에 임의 문자열이 올라가지 않게)."""
    if not isinstance(res, dict) or res.get("ok"):
        return None
    err = _CODE_BAD.sub("?", str(res.get("error") or "error"))[:60]
    timing = res.get("timing")
    detail = timing.get("err_detail") if isinstance(timing, dict) else None
    return err, (detail if isinstance(detail, str) and DETAIL_RE.match(detail) else None)


def _failure_noted(ask_fn, svc, tracer, qid: str):
    """실행 함수를 감싸 실패한 호출마다 서비스 로그 한 줄(`질의 실패 <qid> 코드[ 상세]`)과 트레이스 이벤트(`failure`)를 남긴다.
    서비스가 마무리 때 쓰는 `오류(<코드>) <qid>` 줄에는 상세가 없어서, 같은 qid 로 한 줄을 더 둔다(질의 기록의 log 에도 같이 붙는다).
    결과는 그대로 돌려주고, 기록 쪽 오류는 질의에 영향을 주지 않는다."""
    @functools.wraps(ask_fn)
    def noted(q, *args, **kw):
        res = ask_fn(q, *args, **kw)
        try:
            v = failure_view(res)
            if v is not None:
                err, detail = v
                svc._say(f"질의 실패 {qid} {err}" + (f" {detail}" if detail else ""), level="error")
                if tracer is not None:
                    tracer.add(qid, {"type": "failure", "ok": False, "subtype": err, "err_detail": detail}, kw.get("tier"))
        except Exception:
            pass
        return res
    return noted


# ---------------------------------------------------------------- 도구 표시
TOOL_LABELS = {"wowdb": "웹 DB", "wowlocal": "로컬 DB", "wowwiki": "위키", "wowfstate": "내 정보", "wowgame": "게임 조회",
               "web": "웹 검색"}
NOT_ACCEPTED = "실행기가 이 도구를 받지 않습니다"
LOCAL_FIRST_NOTE = "로컬 우선 모드: 로컬 자료로 충분한 질문에서는 뺍니다"
LOCAL_DATA_OFF = "이 질문에서 로컬 데이터 사용을 껐습니다"
# 로컬 DB 없이 뜬 서비스: 데이터 팩이 없거나, 스키마가 맞지 않아 `wask serve` 가 `--no-local` 로 띄웠거나, 사용자가 `--no-local` 을 줬다
LOCAL_ABSENT = "로컬 DB 가 꺼져 있습니다: 데이터 팩이 없거나 맞지 않습니다(wask doctor 로 확인)"


def _connect_view(svc) -> dict | None:
    """연결 계층의 준비 상태(`ConnectRuntime.readiness`: `/api/providers` 와 같은 계산). 연결 계층이 없으면 None(가짜 실행기·헤드리스).
    계산이 실패하면 준비 안 됨(`unknown`)으로 낸다."""
    fn = getattr(getattr(svc, "router", None), "readiness", None)
    if fn is None:
        return None
    try:
        rd = fn()
        return {"ready": bool(rd["ready"]), "setup": dict(rd["setup"]), "routes": [dict(r) for r in rd["routes"]]}
    except Exception:
        return {"ready": False, "setup": {"needed": True, "reason": "unknown"}, "routes": []}


def _tools(svc, opts: dict) -> list:
    """이 질의에 붙을 도구 표: 현재 표에서 로컬 데이터를 껐으면 wowlocal 만 끄고, 사용자 정보를 골랐으면 wowfstate 를 켠다
    (실행기가 받는 경우만: 프로필 저장소가 있고 `_pass_state`)."""
    caps = capabilities(svc)
    out = []
    for t in caps["tools"]:
        if t["name"] == "wowlocal" and not opts.get("local_data", True):
            t = {**t, "active": False, "reason": LOCAL_DATA_OFF}
        elif t["name"] == "wowfstate" and opts.get("profile") and caps["profile"]["available"] and svc._pass_state:
            t = {**t, "active": True, "reason": ""}
        out.append(t)
    return out


PROFILE_NONE = "이 서비스에는 플레이어 프로필 저장소가 없습니다"
PROFILE_PICK = "사용자 정보를 고르면 켜집니다"


def capabilities(svc) -> dict:
    """지금 붙을 도구와 이유(docs/36f 2.8), 실행기 준비 상태(2.9). 서비스 객체의 실제 값을 읽기만 한다."""
    sv = _service_module(svc)
    route, _, model = str(svc.cache_route).partition("|")
    unset = getattr(sv, "ROUTE_UNSET", "-")
    local_first = bool(getattr(claude_runner, "LOCAL_FIRST", False))

    def tool(name, active, reason=""):
        return {"name": name, "label": TOOL_LABELS[name], "active": bool(active), "reason": "" if active else reason}

    cb = svc.wowdb_cb.snapshot()
    if not svc._pass_wowdb:
        wowdb = tool("wowdb", False, NOT_ACCEPTED)
    elif cb.get("state") == "open":
        wowdb = tool("wowdb", False, "응답이 없어 이번 질의에서 뺍니다")
    else:
        wowdb = tool("wowdb", True)
        wowdb["reason"] = LOCAL_FIRST_NOTE if local_first else ""
    if svc.local_mcp and svc._pass_local:
        wowlocal = tool("wowlocal", True)
    elif svc.local_mcp:
        wowlocal = tool("wowlocal", False, NOT_ACCEPTED)
    elif svc.local is None:
        wowlocal = tool("wowlocal", False, LOCAL_ABSENT)
    else:
        wowlocal = tool("wowlocal", False, "로컬 DB 도구를 띄울 수 없습니다")
    if svc.wiki_mcp and svc._pass_wiki:
        wowwiki = tool("wowwiki", True)
    elif svc.wiki_mcp:
        wowwiki = tool("wowwiki", False, NOT_ACCEPTED)
    else:
        wowwiki = tool("wowwiki", False, "위키 폴더가 없습니다")
    web = tool("web", True)
    web["reason"] = LOCAL_FIRST_NOTE if local_first else ""
    local_data = {"present": wowlocal["active"], "reason": wowlocal["reason"] or None, "toggle": True}
    has_profiles = getattr(svc, "profiles", None) is not None
    if not has_profiles:
        wowfstate = tool("wowfstate", False, PROFILE_NONE)
    elif not svc._pass_state:
        wowfstate = tool("wowfstate", False, NOT_ACCEPTED)
    else:
        wowfstate = tool("wowfstate", False, PROFILE_PICK)
    # 사용자 정보 선택: 적재된 프로필 목록은 GET /api/profiles. 저장소가 있으면 고를 수 있다(실행기가 wowfstate 를 받지 않아도 상태 목차는 실린다)
    profile = {"available": has_profiles, "reason": None if has_profiles else PROFILE_NONE}
    age = None if svc.last_frame_t is None else time.time() - svc.last_frame_t
    return {"executor": {"route_id": None if route in ("", unset) else route,
                         "model": None if model in ("", unset) else model,
                         "fake": route == getattr(sv, "FAKE_ROUTE_ID", "fake")},
            "connect": _connect_view(svc),
            "local_data": local_data,
            "profile": profile,
            "game": {"connected": age is not None and age <= sv.GAME_CONNECTED_SEC},
            "tools": [wowdb, wowlocal, wowwiki, wowfstate,
                      tool("wowgame", False, "playground 에서는 게임 API 를 부르지 않습니다"),
                      web],
            "grounding": {"active": svc.lexicon is not None,
                          "reason": "" if svc.lexicon is not None else "로컬 DB 가 없어 근거 검증이 꺼져 있습니다"},
            "limits": {"text_max": TEXT_MAX, "pending_per_session": PENDING_PER_SESSION,
                       "pending_total": PENDING_TOTAL}}


# ---------------------------------------------------------------- 설치
def install(svc) -> Entrance:
    """`svc.slots` 를 SlotGate 로 감싸고 입구를 `svc.playground` 에 둔다. 두 번 불러도 한 번만 감싼다."""
    pg = getattr(svc, "playground", None)
    if isinstance(pg, Entrance):
        return pg
    gate = svc.slots if isinstance(svc.slots, SlotGate) else SlotGate(svc.slots)
    svc.slots = gate
    bus = getattr(svc, "bus", None)
    pg = Entrance(svc, gate, tracer=TraceStore(bus.publish if bus is not None else None))
    if pg.snapshots is not None:
        pg.snapshots.clear()
    svc.playground = pg
    return pg


# ---------------------------------------------------------------- 헤드리스 입구
def result_row(rec: dict) -> dict:
    """기록 → 한 줄 결과. 필드 이름은 bench/eval_run 결과 행과 맞춘다(lines, conf, calls, tool_counts, ms, cost_usd …)."""
    return {"qid": rec.get("qid"), "intent": rec.get("intent"), "question": rec.get("question", ""),
            "context": rec.get("context", ""), "status": rec.get("status"), "ok": rec.get("status") == "done",
            "error": rec.get("err") or None, "lines": list(rec.get("lines") or []), "conf": rec.get("conf"),
            "conf_demoted": bool(rec.get("demoted")), "headline": rec.get("headline", ""),
            "cached": bool(rec.get("cached")),
            "sources": [{"title": s.get("title"), "url": s.get("url")} for s in rec.get("sources") or []
                        if isinstance(s, dict)],
            "calls": [c.get("name") for c in rec.get("calls") or [] if isinstance(c, dict)],
            "tool_counts": dict(rec.get("tools") or {}), "marks": dict(rec.get("marks") or {}),
            "timing": rec.get("timing"), "ms": rec.get("ms"), "cost_usd": rec.get("cost_usd"),
            "cost_unknown": bool(rec.get("cost_unknown")), "cost_estimated": bool(rec.get("cost_estimated")),
            "local_only": rec.get("local_only"), "plan": rec.get("plan")}


def runner_ask_fn(model: str, hard_cap: int, budget: float | None = None):
    """실제 실행기(`claude_runner.ask`)를 서비스가 넘기는 인자 이름으로 받는 함수. `service._serve` 의 래퍼와 같은 규칙."""
    # `service._serve` 안의 ask_fn 래퍼와 같은 코드를 따로 둔다(중복). 묶음 G6 에서 연결 계층의 실행기 하나로 합친다
    import inspect
    runner_kw = set(inspect.signature(claude_runner.ask).parameters)

    def ask_fn(q, on_event=None, state_mcp=None, game_mcp=None, tier="deep", proc_holder=None, timeout=None,
               local_mcp=None, wowdb=True, wiki_mcp=None, evidence=None, on_lines=None):
        t = timeout or hard_cap
        if on_event is None and (proc_holder is not None or tier == "deep"):
            on_event = lambda _ev: None  # noqa: E731
        extra = {}
        if on_lines is not None and "on_lines" in runner_kw:
            extra["on_lines"] = on_lines
        if evidence is not None:
            for name in ("evidence", "evidence_digest", "digest"):
                if name in runner_kw:
                    extra[name] = evidence
                    break
        return claude_runner.ask(q, model=model, budget=budget, timeout=int(t), on_event=on_event,
                                 state_mcp=state_mcp, game_mcp=game_mcp, tier=tier, proc_holder=proc_holder,
                                 local_mcp=local_mcp, wowdb=wowdb, wiki_mcp=wiki_mcp, **extra)
    return ask_fn


def parse_ctx(s: str | None) -> dict:
    """`race=Orc,faction=Horde,class=WARRIOR,level=20,zone=…` → dict. 레벨·경험치는 정수로."""
    out = {}
    for part in (s or "").split(","):
        if not part.strip():
            continue
        k, sep, v = part.partition("=")
        if not sep:
            raise ValueError(f"--ctx 항목은 키=값: {part.strip()[:20]}")
        k, v = k.strip(), v.strip()
        out[k] = int(v) if k in ("level", "xp") and v.lstrip("-").isdigit() else v
    return out


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="python -m wask.playground",
                                 description="playground 헤드리스 입구: 애드온·게임·대시보드 없이 질의 한 건을 서비스 전체 경로로 처리한다",
                                 allow_abbrev=False)
    sub = ap.add_subparsers(dest="cmd", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--repo", default=None, help="개발 체크아웃의 저장소 루트(기본은 서비스와 같다)")
    common.add_argument("--resource-dir", default=None, help="설치 환경 배치의 읽기 자원 폴더")
    common.add_argument("--data-dir", default=None, help="쓰기 데이터 폴더(이름 사전·페르소나를 읽는다)")
    common.add_argument("--variant", default=None, help="prod | dev")
    common.add_argument("--no-local", action="store_true", help="로컬 DB(wowlocal) 끔")
    common.add_argument("--fake", action="store_true", help="가짜 실행기(모델 호출 없음)")
    common.add_argument("--fake-delay", type=float, default=0.5)
    common.add_argument("--model", default=claude_runner.MODEL)
    common.add_argument("--timeout", type=int, default=180, help="깊은 답 하드 상한 초")
    ask = sub.add_parser("ask", parents=[common], help="질의 한 건")
    ask.add_argument("text", nargs="?", default="")
    ask.add_argument("--intent", choices=INTENTS, default="ask")
    ask.add_argument("--ctx", default="", help="가정 캐릭터와 메타: race=Orc,faction=Horde,class=WARRIOR,level=20,zone=…")
    ask.add_argument("--cache-read", action="store_true")
    ask.add_argument("--cache-write", action="store_true")
    ask.add_argument("--no-persona", action="store_true")
    ask.add_argument("--daily-usd", type=float, default=None)
    ask.add_argument("--json", action="store_true", help="결과를 JSON 한 줄로")
    sub.add_parser("capabilities", parents=[common], help="지금 붙을 도구와 이유(JSON)")
    return ap


def build_service(a, log=lambda _m: None):
    """헤드리스용 서비스 객체. 게임 폴더·슬롯·프로필·게임 API 통로·스레드 메모리 없음.
    답 캐시·비용·질의 기록은 메모리에만 둔다(서비스와 같은 파일을 동시에 쓰지 않는다. 단일 실행 락을 잡지 않는다).
    `wask.service` 를 가져오는 곳은 이 함수 하나다(헤드리스 진입점 전용, test_wask_package 의 예외). 서비스 프로세스는 이 함수를 부르지 않는다."""
    import wask.service as sv
    import wask.wask_paths as wask_paths
    import wask.persona as persona_mod
    paths = wask_paths.Paths.from_options(repo=a.repo or str(sv.REPO), resource_dir=a.resource_dir,
                                          data_dir=a.data_dir, variant=a.variant)
    wask_paths.activate(paths)
    if a.fake:
        ask_fn = sv.make_fake_ask(a.fake_delay, long=False)
    else:
        ask_fn = runner_ask_fn(a.model, a.timeout)
    local, local_cfg = None, None
    if not a.no_local:
        import wask.localdb as localdb
        local = localdb.LocalDb.open(paths.db_path)
        if local is not None and wask_paths.mcp_available("local_mcp"):
            local_cfg = sv.local_mcp_config(paths, paths.db_path)
    import wask.wowdb as wowdb
    resolver = wowdb.Resolver(client=wowdb.OfflineClient() if a.fake else None, cache=wowdb.EntityCache(None),
                              local=local)
    no_slots = paths.write_root / "playground-no-slots"      # 만들지 않는 폴더: 차단을 빠져나간 쓰기는 SlotError 로 끝난다
    svc = sv.AskService(paths.write_root / "playground-no-game", sv.SlotStore(no_slots, variant=paths.variant),
                        sv.Cache(None), sv.CostLog(None), ask_fn=ask_fn, daily_usd=getattr(a, "daily_usd", None),
                        log=log, names=sv.NamesKo(paths.names_ko), resolver=resolver, local=local,
                        local_mcp=local_cfg, wiki_mcp=sv.wiki_mcp_config(paths),
                        lexicon=sv.load_lexicon(paths.db_path) if local is not None else None,
                        persona=persona_mod.PersonaStore(paths.persona),
                        deep_timeout=a.timeout,
                        route_id=sv.FAKE_ROUTE_ID if a.fake else sv.ClaudeCliExecutor.route_id, model=a.model)
    install(svc)
    return svc


def main(argv=None, out=None) -> int:
    out = out or sys.stdout
    a = build_parser().parse_args(argv)
    import wask.wask_paths as wask_paths
    try:
        svc = build_service(a)
    except ValueError as e:
        print(f"[playground] 오류: {e}", file=out)
        return 2
    try:
        if a.cmd == "capabilities":
            print(json.dumps(capabilities(svc), ensure_ascii=False), file=out)
            return 0
        try:
            ctx = parse_ctx(a.ctx)
        except ValueError as e:
            print(f"[playground] 오류: {e}", file=out)
            return 2
        req = {"intent": a.intent, "ctx": ctx,
               "options": {"cache_read": a.cache_read, "cache_write": a.cache_write, "persona": not a.no_persona,
                           "followup": False}}
        if a.intent == "ask":
            req["text"] = a.text
        svc.start()
        try:
            r = svc.playground.submit(req)
        except PlaygroundError as e:
            print(json.dumps(e.as_dict(), ensure_ascii=False) if a.json else f"[playground] {e.message}", file=out)
            return 2
        rec = svc.playground.wait(r["qid"], a.timeout + 30)
        if rec is None:
            svc.playground.cancel(r["qid"])
            print(json.dumps({"qid": r["qid"], "error": "timeout"}) if a.json else "[playground] 시간 초과", file=out)
            return 1
        row = result_row(rec)
        if a.json:
            print(json.dumps(row, ensure_ascii=False), file=out)
        else:
            print(f"{row['qid']} {row['status']} conf={row['conf']} {row['ms']}ms 도구 {sum(row['tool_counts'].values())}회"
                  + (f" 오류={row['error']}" if row["error"] else ""), file=out)
            if r["ctx_label"]:
                print(r["ctx_label"], file=out)
            for ln in row["lines"]:
                print(f"- {ln}", file=out)
        return 0 if row["ok"] else 1
    finally:
        svc.stop()
        wask_paths.activate(None)


if __name__ == "__main__":
    sys.exit(main())
