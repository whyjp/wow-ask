"""계약 25.1: 활동 기반 멈춤 감지(watchdog). 표준 라이브러리만, 시계 주입 가능.

질의 전체 시간 한도 대신 **단계별 멈춤**을 본다.
- 도구 호출이 진행 중(inflight)인데 그 도구 한도를 넘으면 멈춤(phase="tool"). 한도: wowlocal/wowwiki/wowfstate 8초,
  wowdb 20초, WebSearch/WebFetch/wowgame 25초.
- 진행 중인 도구가 없는데 이벤트(모델 출력 조각 포함)가 25초 동안 없으면 멈춤(phase="model").
- 하드 상한(안전장치) 180초(phase="hard_cap").
어떤 이벤트든 오면 모델 시계가 리셋된다. 다른 도구가 끝나도 리셋. 그래서 총 시간이 길어도 활동이 이어지면 멈춤이 아니다.

    wd = Watchdog(limits=None, hard_cap=180, clock=time.monotonic)
    wd.on_raw(ev)          # claude stream-json 한 줄(dict)마다
    wd.check()  -> None | {"tool", "phase", "waited_s", "limit_s"}
    wd.candidate() -> None | {"tool", "waited_s", "limit_s", "label"}   # 한도의 절반을 넘은 단계(진행 표시용)
"""
from __future__ import annotations

import time

DEFAULT_LIMITS = {          # 도구 이름 접두 → 초. "_model" 은 진행 중 도구가 없을 때의 무이벤트 한도
    "mcp__wowlocal__": 8.0, "mcp__wowwiki__": 8.0, "mcp__wowfstate__": 8.0,
    "mcp__wowdb__": 20.0, "wowdb.": 20.0,
    "WebSearch": 25.0, "WebFetch": 25.0, "mcp__wowgame__": 25.0,
    "_model": 25.0, "_default": 25.0,
}
HARD_CAP_S = 180.0
DISPLAY = (("mcp__wowlocal__", "로컬 DB"), ("mcp__wowwiki__", "위키"), ("mcp__wowfstate__", "저장된 정보"),
           ("mcp__wowdb__", "wowdb"), ("wowdb.", "wowdb"), ("WebSearch", "웹 검색"), ("WebFetch", "웹 페이지"),
           ("mcp__wowgame__", "게임"), ("_model", "답변 생성"))


def display_name(tool: str) -> str:
    for pre, ko in DISPLAY:
        if tool.startswith(pre):
            return ko
    return "도구"


def merge_limits(overrides: dict | None) -> dict:
    """옵션(--stall-*)을 기본 한도에 덮는다. 키는 접두(mcp__wowdb__ 등)나 짧은 이름(wowdb, wowlocal, web, model, game)."""
    lim = dict(DEFAULT_LIMITS)
    alias = {"wowlocal": ("mcp__wowlocal__",), "wowwiki": ("mcp__wowwiki__",), "wowfstate": ("mcp__wowfstate__",),
             "wowdb": ("mcp__wowdb__", "wowdb."), "web": ("WebSearch", "WebFetch"), "websearch": ("WebSearch",),
             "webfetch": ("WebFetch",), "wowgame": ("mcp__wowgame__",), "game": ("mcp__wowgame__",), "model": ("_model",)}
    for k, v in (overrides or {}).items():
        try:
            v = float(v)
        except (TypeError, ValueError):
            continue
        if v <= 0:
            continue
        for key in alias.get(str(k).lower(), (k,)):
            lim[key] = v
    return lim


class Watchdog:
    def __init__(self, limits: dict | None = None, hard_cap: float | None = HARD_CAP_S, clock=time.monotonic,
                 trace: bool = False):
        self.limits = merge_limits(limits)
        self.hard_cap = float(hard_cap) if hard_cap else None
        self.clock = clock
        self.t0 = clock()
        self.last_event = self.t0
        self.inflight: dict = {}      # tool_use_id → (name, start, batch)
        self.done_ms: dict = {}       # tool_use_id → ms (끝난 도구)
        self.batches: dict = {}       # batch → (start, [도구 이름]) 한 assistant 메시지에서 함께 시작한 도구들
        self._nb = 0
        self._mid_batch: dict = {}    # message.id → batch (같은 메시지의 블록이 이벤트 여러 개로 쪼개져 와도 한 묶음)
        self.trace_on = bool(trace)
        self.trace: list = []         # 진단(기본 꺼짐): [(t초, 이벤트 종류, message.id)] 만. 답 원문·도구 입력은 담지 않는다

    def limit_for(self, name: str) -> float:
        for pre, v in self.limits.items():
            if not pre.startswith("_") and name.startswith(pre):
                return v
        return self.limits.get("_default", 25.0)

    def on_raw(self, ev: dict) -> None:
        now = self.clock()
        self.last_event = now
        if not isinstance(ev, dict):
            return
        msg = ev.get("message") or {}
        mid = msg.get("id") if isinstance(msg.get("id"), str) else None
        if self.trace_on:
            kinds = [str(c.get("type")) for c in (msg.get("content") if isinstance(msg.get("content"), list) else [])
                     if isinstance(c, dict)]
            self.trace.append({"t": round(now - self.t0, 2), "type": str(ev.get("type")), "blocks": kinds, "message_id": mid})
        content = msg.get("content") if isinstance(msg.get("content"), list) else []
        if ev.get("type") == "assistant":
            # 같은 메시지(message.id)의 도구들은 한 묶음(id 가 없으면 이벤트 하나가 한 메시지): CLI 가 묶음 안 도구를 차례로 실행할 수 있어(실측: 40초 wowdb 뒤의 로컬 조회가
            # 8초 한도에 걸림) 묶음 시계 하나로, 묶음 안 가장 큰 한도로 판정한다.
            batch = self._mid_batch.get(mid) if mid else None
            for c in content:
                if isinstance(c, dict) and c.get("type") == "tool_use" and c.get("id") and c.get("name") != "StructuredOutput":
                    if batch is None:
                        self._nb += 1
                        batch = self._nb
                        self.batches[batch] = (now, [])
                        if mid:
                            self._mid_batch[mid] = batch
                    self.batches[batch][1].append(str(c.get("name") or ""))
                    self.inflight.setdefault(str(c["id"]), (str(c.get("name") or ""), now, batch))
        elif ev.get("type") == "user":
            for c in content:
                if isinstance(c, dict) and c.get("type") == "tool_result":
                    tid = str(c.get("tool_use_id"))
                    got = self.inflight.pop(tid, None)
                    if got:
                        self.done_ms[tid] = int((now - got[1]) * 1000)

    def _open_batches(self) -> dict:
        """진행 중 도구가 남은 묶음: batch → (시작, 묶음 도구 이름들, 묶음 한도=가장 큰 한도, (원인 후보 이름, id)).
        원인 후보는 아직 끝나지 않은 도구 중 한도가 가장 큰 것(가장 느린 소스)."""
        out = {}
        for tid, (name, start, b) in self.inflight.items():
            _, names = self.batches.get(b, (start, [name]))
            lim = max(self.limit_for(n) for n in names)
            cur = out.get(b)
            # 시계는 묶음 첫 도구가 아니라 아직 진행 중인 도구 중 가장 먼저 시작한 것의 시작 시각부터
            # (같은 message.id 의 늦은 분할 이벤트의 도구를 첫 이벤트 시각부터 세어 시작 직후 멈춤으로 보지 않는다)
            bstart = start if cur is None else min(cur[0], start)
            culprit = (name, tid) if cur is None or self.limit_for(name) > self.limit_for(cur[3][0]) else cur[3]
            out[b] = (bstart, names, lim, culprit)
        return out

    def check(self, now: float | None = None) -> dict | None:
        now = self.clock() if now is None else now
        if self.hard_cap is not None and now - self.t0 >= self.hard_cap:
            return {"tool": None, "phase": "hard_cap", "waited_s": round(now - self.t0, 1), "limit_s": self.hard_cap}
        worst = None
        for b, (start, names, lim, culprit) in self._open_batches().items():
            waited = now - start
            if waited >= lim and (worst is None or waited - lim > worst[1]):
                worst = ({"tool": culprit[0], "phase": "tool", "waited_s": round(waited, 1), "limit_s": lim,
                          "tool_use_id": culprit[1], "batch": names}, waited - lim)
        if worst:
            return worst[0]
        lim, waited = self.limits.get("_model", 25.0), now - self.last_event
        if not self.inflight and waited >= lim:
            return {"tool": None, "phase": "model", "waited_s": round(waited, 1), "limit_s": lim}
        return None

    def candidate(self, now: float | None = None) -> dict | None:
        """한도의 절반을 넘긴 단계(멈춤 후보). 진행 표시 라벨 `wowdb 응답 대기 12초`."""
        now = self.clock() if now is None else now
        best = None
        for start, names, lim, culprit in self._open_batches().values():
            waited = now - start
            if waited >= lim / 2 and (best is None or waited / lim > best[0]):
                best = (waited / lim, culprit[0], waited, lim)
        if best is None and not self.inflight:
            lim, waited = self.limits.get("_model", 25.0), now - self.last_event
            if waited >= lim / 2:
                best = (waited / lim, "_model", waited, lim)
        if best is None:
            return None
        _, name, waited, lim = best
        return {"tool": None if name == "_model" else name, "waited_s": int(waited), "limit_s": lim,
                "label": f"{display_name(name)} 응답 대기 {int(waited)}초"}
