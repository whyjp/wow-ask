"""하네스 쪽 실행 소비자: 실행기(executors/)가 내보내는 정규 이벤트를 받아 한 번의 실행에서 하네스가 쌓는 것을 만든다.

쌓는 것: 도구 호출 수와 wowdb 호출 기록, 도구 결과(증거), 참조 엔티티, 구조화 답의 부분 필드와 lines 선전달, 거부된 시도 확정,
최종 결과 이벤트, 화면 이벤트(harness_events.to_dashboard). 워치독 판정과 취소는 StallWatch 가 맡는다.
CLI 형식도 프로세스도 모른다. 실행기에게는 emit(RunCollector.handle)과 CancelToken 만 준다.
"""
from __future__ import annotations

import threading

try:
    from answer_clean import FAST_MAX_LINES, PartialFields, accept_rejected, clamp_lines, flat_text, sanitize, strip_en_gloss
    from entities import harvest_result
    from executors.base import CANCEL_ANSWERED, CANCEL_HARD_CAP, CANCEL_STALLED
    from harness_events import short, to_dashboard
    from prompts import MCP_NAME
except ImportError:  # pragma: no cover
    from .answer_clean import FAST_MAX_LINES, PartialFields, accept_rejected, clamp_lines, flat_text, sanitize, strip_en_gloss
    from .entities import harvest_result
    from .executors.base import CANCEL_ANSWERED, CANCEL_HARD_CAP, CANCEL_STALLED
    from .harness_events import short, to_dashboard
    from .prompts import MCP_NAME


class RunCollector:
    """정규 이벤트 하나마다 handle(cev)를 부른다. 실행기와 같은 스레드에서 차례로 불린다."""

    def __init__(self, *, tier: str, wdog, cancel, stop_watch, on_event, clock, t_run0: float, on_lines=None,
                 accept_rejected_on: bool = True, entities: dict | None = None, tool_events: list | None = None):
        self.tier, self.wdog, self.cancel, self.stop_watch = tier, wdog, cancel, stop_watch
        self.on_event, self.on_lines, self.clock, self.t_run0 = on_event, on_lines, clock, t_run0
        self.accept_on = accept_rejected_on
        self.entities = entities if entities is not None else {}
        self.tool_events = tool_events if tool_events is not None else []   # 수집된 도구 결과(salvage 증거)
        self.tc: dict = {}             # 도구 이름 → 호출 수(빠른 답 conf 강등 근거)
        self.wd_started: dict = {}     # wowdb tool_use id → 시작 시각
        self.wd_calls: list = []
        self.schema_errs: list = []    # 구조화 출력 거부마다 오류 종류(reject_kind, 내용 없음)
        self.accepted: list = []       # 거부된 시도로 결과를 확정했으면 그 tool_use id
        self.so_inputs: dict = {}      # 구조화 답 도구의 tool_use id → 모델이 쓴 입력 전체(거부된 시도 확정용)
        self.lines_fired: list = []
        self.final = None              # 정규 final 이벤트(확정된 것)
        self.partial = None
        self._tool_inputs: dict = {}   # tool_use id → 입력(짧게)

    def handle(self, cev: dict) -> None:
        self.wdog.on_event(cev)
        t = cev.get("type")
        if t == "mark" and cev.get("name") == "compose_start":
            self.partial = PartialFields()         # 부분 필드는 매 구조화 답 시도마다 새로 잡는다(거부된 시도의 값으로 확정할 때도 쓴다)
        elif t == "partial":
            self._partial(cev.get("delta") or "")
        elif t == "tool_start":
            self._tool_start(cev)
        elif t == "schema_reject":
            self._schema_reject(cev)
        elif t == "tool_end":
            self._tool_end(cev)
        elif t == "final":
            self._final(cev)
        for d in to_dashboard(cev, with_body=True):
            try:
                self.on_event(d)
            except Exception:
                pass

    def _partial(self, delta: str) -> None:
        if self.partial is None:
            return
        self.partial.feed(delta)
        if self.on_lines is not None and not self.lines_fired and self.partial.lines_ready():
            ls = clamp_lines([strip_en_gloss(x) if isinstance(x, str) else x for x in self.partial.value("lines")])
            conf = self.partial.value("conf") if self.partial.value("conf") in ("high", "mid", "low") else "low"
            self.lines_fired.append(int((self.clock() - self.t_run0) * 1000))
            if self.tier == "fast":
                ls = ls[:FAST_MAX_LINES]
            try:
                if ls:
                    self.on_lines(ls, conf, sanitize(flat_text(self.partial.value("src")))[:60])
            except Exception:
                pass

    def _tool_start(self, cev: dict) -> None:
        tid = cev.get("id")
        if not tid:
            return
        tid, name = str(tid), str(cev.get("name") or "")
        self._tool_inputs[tid] = short(cev.get("input"), 240)
        if cev.get("answer"):
            self.so_inputs[tid] = cev.get("input")
        else:
            self.tc[name] = self.tc.get(name, 0) + 1
        if name.startswith(f"mcp__{MCP_NAME}__"):
            self.wd_started[tid] = self.clock()

    def _schema_reject(self, cev: dict) -> None:
        self.schema_errs.append(cev.get("kind"))
        if self.accept_on and self.final is None:
            data = accept_rejected(cev.get("input"), self.partial)
            if data is not None:
                self.final = _final_event("accepted_rejected", data)
                self.accepted.append(str(cev.get("id")))
                self.stop_watch.set()      # 워치독이 이 취소를 멈춤으로 기록하지 않게 먼저 멈춘다
                self.cancel.cancel(CANCEL_ANSWERED)   # 거부된 시도로 확정: CLI 의 재작성(6~20초)을 기다리지 않는다

    def _tool_end(self, cev: dict) -> None:
        tid, name, body = str(cev.get("id")), cev.get("name") or "", cev.get("body")
        body = body if isinstance(body, str) else str(body or "")
        if not cev.get("answer"):
            self.tool_events.append({"name": name, "ok": bool(cev.get("ok")), "body": body,
                                     "ms": self.wdog.done_ms.get(tid), "input": self._tool_inputs.get(tid)})
        t_start = self.wd_started.pop(tid, None)
        if t_start is not None:
            self.wd_calls.append({"ok": bool(cev.get("ok")), "ms": int((self.clock() - t_start) * 1000)})
        harvest_result(name, body, self.entities)

    def _final(self, cev: dict) -> None:
        self.final = cev
        # 재시도 상한(error_max_structured_output_retries 등)으로 끝났으면 마지막 시도의 부분 필드로 확정한다
        if cev.get("is_error") and not isinstance(cev.get("data"), dict):
            data = accept_rejected(self.so_inputs.get(next(reversed(self.so_inputs), "")), self.partial)
            if data is not None:
                self.final = {**cev, "is_error": False, "subtype": "accepted_after_error",
                              "error_subtype": cev.get("subtype"), "data": data}


def _final_event(subtype: str, data: dict) -> dict:
    return {"type": "final", "is_error": False, "subtype": subtype, "data": data, "text": None, "cost_usd": None, "ms": None,
            "turns": None}


class StallWatch:
    """워치독을 주기적으로 보고 멈춤이면 실행을 취소한다. 진행 표시(stall_candidate, stall_clear)는 바뀔 때만 내보낸다."""

    def __init__(self, wdog, cancel, on_event, poll: float):
        self.wdog, self.cancel, self.on_event, self.poll = wdog, cancel, on_event, poll
        self.stalled: list = []
        self.stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True, name="wowf-watchdog")

    def start(self) -> "StallWatch":
        self._thread.start()
        return self

    def _run(self) -> None:
        last = None
        while not self.stop.wait(self.poll):
            st = self.wdog.check()
            if st:
                self.stalled.append(st)
                self.cancel.cancel(CANCEL_HARD_CAP if st.get("phase") == "hard_cap" else CANCEL_STALLED)
                return
            cand = self.wdog.candidate()
            label = cand["label"] if cand else None
            if label != last:
                last = label
                try:
                    self.on_event({"type": "stall_candidate", **cand} if cand else {"type": "stall_clear"})
                except Exception:
                    pass
