"""게임 안 구독·모델 선택(docs/36i, 계약 11 의 47절): 애드온의 `SEL` 프레임을 받아 `status="sel"` 응답 레코드를 슬롯에 쓴다.

- `SEL op=get`: 연결이 확인된 구독의 목록(구독별 모델 단계와 해석한 모델 이름)과 지금 활성 선택, 활성 구독의 사용량(`usage`)을 낸다.
  새 계산을 만들지 않고 `ConnectRuntime.providers_view()`(대시보드 카드와 같은 값)를 읽는다.
  상태가 알 수 없음인 경로는 "로그인 안 됨" 으로 보내지 않는다: 아직 확인하지 못한 경로(`ConnectRuntime.status_pending`)가 있으면 응답에 그 수(`chk`)를 싣고
  백그라운드 확인을 건다(`kick_pending`, 기다리지 않는다). 활성 구독 줄의 사유는 연결이 풀림(`unlinked`)이 아니라 확인 중(`checking`)이다.
- `SEL op=set`: 구독 하나를 고른다. **모델 단계는 바꾸지 않는다(잠금)**: 그 구독의 기억된 단계를 그대로 둔다(`ConnectRuntime.select` 에 모델 None).
  `tr`(애드온이 그 구독의 기억된 단계를 되돌려 보내는 값)는 없어도 되고, 있으면 그 구독의 기억된 단계와 같은 값만 받고(경로 바꾸기로 처리) 다른 값은
  `tier_locked` 로 거부한다(조용히 무시하면 단계가 바뀐 것처럼 보이므로 거부해 사유를 보인다). 단계는 대시보드의 개발 모드에서만 바꾼다.
  선택을 쓰는 길은 `ConnectRuntime.select` 한 함수이고(A-30), 이 처리기는 그 함수의 두 번째 호출자다.
  게임 채널은 인증이 없으므로 **이미 연결이 확인되고 Gate 를 통과하는 구독 안에서 고르는 것**만 한다: 로그인·로그아웃·고지 확인(ack)·차단 설정·추론 깊이·
  다른 설정 키는 이 파일이 부르지 않는다(깊이는 `effort=None` 으로 기억된 값을 그대로 둔다).
- 응답에는 계정·이메일·플랜·크레딧·토큰·파일 경로가 없다(허용 필드만 이름으로 조립한다). 감사 로그에는 구독 id 와 결과 코드만 남는다.
- 서비스(`service.py`)는 `on_sel` 하나로 이 처리기에 위임한다. 답 캐시 서명·epoch 재료가 아니다(`service.EPOCH_EXCLUDED`).
"""
from __future__ import annotations

import re
import threading
import time

from wask import usage as usage_mod
from wask.connect import model_tiers, routes
from wask.connect.selection import GateRejected

SCHEMA_V = 1                    # 응답 레코드 `v`. 필드 추가는 올리지 않고 의미가 바뀌는 변경만 올린다
WINDOW = 3                      # 응답을 쓰는 슬롯 수(CP 의 `CollectChannel.WINDOW` 와 같다)
ROUTES_MAX = 5                  # 응답의 구독 수 상한
SET_GAP_S = 1.0                 # sid 당 `set` 최소 간격(초)
STR_MAX = 40                    # 응답 문자열 상한(글자)
SQ_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
RT_RE = re.compile(r"^[a-z]+\.[a-z]+$")
TIER_IDS = tuple(model_tiers.TIERS)           # default·light·medium·high (추론 깊이 필드는 없다)
OPS = ("get", "set")
AUDIT_ACTION = "game_select"

# 행의 사유 코드(응답 `routes[].why`)
WHY_NOTICE, WHY_UNRESOLVED, WHY_BLOCKED, WHY_MISSING, WHY_UNLINKED = "notice", "unresolved", "blocked", "missing", "unlinked"
WHY_CHECKING = "checking"       # 상태가 아직 확인되지 않음(연결이 풀린 것이 아니다)
# 쓰기 거부 코드(응답 `why`, 감사 `result`): docs/36i 4.4. Gate 의 선택 시점 코드는 그대로 둔다
WHY_INVALID, WHY_NOT_LINKED, WHY_RATE, WHY_BUSY, WHY_SAVE_FAILED = "invalid", "not_linked", "rate", "busy", "save_failed"
WHY_MODEL_UNRESOLVED = "model_unresolved"
WHY_TIER_LOCKED = "tier_locked"     # 단계를 바꾸려는 요청(애드온에서는 단계를 바꿀 수 없다)
_GATE_WHY = {"invalid", "adapter_missing", "policy_blocked", "not_eligible", "notice_required"}
_CTRL = re.compile(r"[\x00-\x1f\x7f|]")


def _int(s, lo: int, hi: int):
    try:
        v = int(str(s))
    except (TypeError, ValueError):
        return None
    return v if lo <= v <= hi else None


def _label(v) -> str | None:
    """응답 문자열: 제어 문자와 `|` 를 빼고 40자로 자른다. 비면 None(키를 뺀다)."""
    if not isinstance(v, str):
        return None
    s = _CTRL.sub("", v).strip()[:STR_MAX]
    return s or None


def _prune(d: dict) -> dict:
    return {k: v for k, v in d.items() if v is not None}


class AddonSelect:
    """`SEL` 프레임 처리기. rt = ConnectRuntime, write_window(start, count, record) → (쓴 슬롯, 오류), audit = AuditLog 또는 None."""

    def __init__(self, rt, write_window, audit=None, clock=time.time, say=None):
        self.rt = rt
        self.write_window = write_window
        self.audit = audit
        self.clock = clock
        self.say = say or (lambda msg: None)
        self._lock = threading.Lock()
        self._last_set: dict = {}       # sid → 마지막 set 시각

    # ---------------------------------------------------------------- 프레임
    def on_sel(self, sid: str, payload: dict, current_sid) -> dict | None:
        """SEL 한 건. 응답 레코드를 슬롯에 쓰고 그 레코드를 돌려준다. 응답하지 않는 경우(None): 형식이 틀림, sid 가 현재 HELLO 와 다름, 쓰기 실패."""
        sq = str(payload.get("sq", ""))
        slot = _int(payload.get("slot"), 1, 256)
        op = payload.get("op")
        if not SQ_RE.match(sq) or slot is None or op not in OPS:
            self.say("[선택] 오류: SEL 형식이 잘못된 프레임을 버림")
            return None
        if current_sid is None or sid != current_sid:
            return None
        try:
            rec = self._get(sq) if op == "get" else self._set(sid, sq, payload)
        except Exception as e:      # 응답을 만들 수 없으면 응답하지 않는다(애드온은 응답 없음으로 본다). 값은 로그에 남기지 않는다
            self.say(f"[선택] 오류: SEL {op} 처리 실패({type(e).__name__})")
            return None
        written, _errs = self.write_window(slot, WINDOW, rec)
        if not written:
            self.say("[선택] 오류: SEL 응답 슬롯 쓰기 실패")
            return None
        return rec

    # ---------------------------------------------------------------- 읽기
    def _get(self, sq: str) -> dict:
        rec = self._record(sq, "get")
        if rec.get("chk"):
            try:
                self.rt.kick_pending()          # 확인 전 경로를 백그라운드로 확인한다(다음 조회가 정확해진다)
            except Exception:
                pass
        return rec

    def _record(self, sq: str, op: str, res=None, why=None, view=None) -> dict:
        """응답 레코드. 거부 응답에도 지금 상태를 같이 실어 애드온이 목록을 바로 바로잡게 한다."""
        view = view or self.rt.providers_view()
        sel = view.get("selection") or {}
        active = sel.get("route") if routes.get(sel.get("route")) is not None else routes.DEFAULT_ROUTE
        rows, active_tier, chk = self._rows(view, active)
        rec = {"status": "sel", "qid": sq, "v": SCHEMA_V, "t": int(self.clock()), "op": op,
               "res": res, "why": why, "rev": view.get("rev") if isinstance(view.get("rev"), int) else None,
               "route": active, "tier": active_tier, "routes": rows, "chk": chk or None}
        hub = getattr(self.rt, "usage", None)
        if hub is not None and getattr(hub, "enabled", False):
            try:
                rec["usage"] = hub.slot_field(active)
            except Exception:
                pass
        return _prune(rec)

    def _rows(self, view: dict, active: str) -> tuple:
        """(구독 행 목록, 활성 구독의 기억된 단계, 확인 중인 구독 수). 연결이 확인된 구독만, 단 활성 구독은 연결이 풀렸어도 넣는다
        (`why=unlinked`, 아직 확인하지 못한 것이면 `why=checking`). 확인 중인 구독은 행에 들지 않아도 수(`chk`)에는 센다."""
        rows, active_tier, chk = [], None, 0
        for card in view.get("routes") or []:
            rid = card.get("id")
            state = (card.get("status") or {}).get("state")
            linked = routes.linked(state)
            pending = (not linked) and state == "unknown" and self._pending(rid)
            chk += 1 if pending else 0
            if rid == active:
                active_tier = card.get("model") if card.get("model") in TIER_IDS else None
            if not (linked or rid == active):
                continue
            row = self._row(card, linked, pending)
            rows.append(row)
        return rows[:ROUTES_MAX], active_tier, min(chk, ROUTES_MAX)

    def _pending(self, rid) -> bool:
        try:
            return bool(self.rt.status_pending(rid))
        except Exception:
            return False

    def _row(self, card: dict, linked: bool, pending: bool = False) -> dict:
        rid = card["id"]
        tiers = []
        remembered_unresolved = False
        for m in card.get("models") or []:
            rs = m.get("resolved") or {}
            if m.get("id") not in TIER_IDS:
                continue
            tiers.append(_prune({"id": m["id"], "m": _label(rs.get("label"))}))
            if m["id"] == card.get("model") and rs.get("source") == model_tiers.SRC_UNRESOLVED:
                remembered_unresolved = True
        row = {"id": rid, "name": usage_mod.PROVIDER_SHORT.get(rid) or rid,
               "tier": card.get("model") if card.get("model") in TIER_IDS else None, "tiers": tiers}
        why = self._row_why(card, linked, remembered_unresolved, pending)
        if why is None:
            row["ok"] = True
        else:
            row["why"] = why
        hub = getattr(self.rt, "usage", None)
        if hub is not None:
            try:
                v = hub.view(rid)
                if isinstance(v.get("pct"), int) and v.get("state") == "ok":
                    row["pct"] = max(0, min(100, v["pct"]))
                    if v.get("level") in ("ok", "warn", "danger"):
                        row["level"] = v["level"]
            except Exception:
                pass
        st = card.get("status") or {}
        if st.get("state") == "rate_limited":
            row["lim"] = True
            if isinstance(st.get("resets_at"), int) and not isinstance(st.get("resets_at"), bool):
                row["lr"] = st["resets_at"]
        return _prune(row)

    @staticmethod
    def _row_why(card: dict, linked: bool, unresolved: bool, pending: bool = False):
        """고를 수 없는 사유 코드(없으면 None = 고를 수 있음). 켜진 행은 대시보드 카드의 `selectable`(라디오)과 같은 규칙에 고지 확인과 모델 해석을 더한 것이다."""
        gate_reason = (card.get("gate") or {}).get("reason")
        if gate_reason == "adapter_missing":
            return WHY_MISSING
        if gate_reason in ("policy_blocked", "not_eligible", "invalid") or (linked and not card.get("selectable")):
            return WHY_BLOCKED
        if not linked:
            return WHY_CHECKING if pending else WHY_UNLINKED
        notice = card.get("notice")
        if isinstance(notice, dict) and not notice.get("acked"):
            return WHY_NOTICE
        if unresolved:
            return WHY_UNRESOLVED
        return None

    # ---------------------------------------------------------------- 쓰기
    def _set(self, sid: str, sq: str, p: dict) -> dict:
        rid, tr = p.get("rt", ""), p.get("tr")
        if self._rate_limited(sid):
            return self._reject(sq, WHY_RATE, rid)
        if not RT_RE.match(str(rid)) or (tr is not None and tr not in TIER_IDS):
            return self._reject(sq, WHY_INVALID, rid)
        view = self.rt.providers_view()
        card = next((c for c in view.get("routes") or [] if c.get("id") == rid), None)
        if card is None:
            return self._reject(sq, WHY_INVALID, rid, view)
        if not routes.linked((card.get("status") or {}).get("state")):
            return self._reject(sq, WHY_NOT_LINKED, rid, view)       # Gate 가 보지 않는 연동 상태를 게임 채널은 이 처리기가 강제한다
        stored = card.get("model") if card.get("model") is not None else model_tiers.DEFAULT     # 그 구독의 기억된 단계(없으면 기본 단계)
        if tr is not None and tr != (stored if stored in TIER_IDS else model_tiers.DEFAULT):
            return self._reject(sq, WHY_TIER_LOCKED, rid, view)       # 단계 변경은 게임 채널에서 하지 않는다(대시보드 개발 모드의 일)
        if self.rt._unresolved(rid, self.rt._resolution(rid, stored)):
            return self._reject(sq, WHY_MODEL_UNRESOLVED, rid, view)
        why, out = self._apply(rid)
        if why is not None:
            return self._reject(sq, why, rid)
        self._audit("ok", rid, out["rev"], out.get("_changed"))
        self.say(f"[선택] 게임에서 구독 선택: {rid}")
        try:
            self.rt.refresh_models_async(rid)       # 선택은 인라인으로 끝났다. 모델 목록은 기다리지 않고 백그라운드로
            self.rt.usage.refresh_async(rid)        # 새 활성 구독의 사용량 수집(최소 간격이 그대로 적용된다)
        except Exception:
            pass
        return self._record(sq, "set", res="ok")

    def _apply(self, rid: str) -> tuple:
        """`ConnectRuntime.select`(refresh=False) 호출. 단계는 None: 그 구독의 기억된 단계를 그대로 둔다. rev 충돌이면 한 번 다시 읽어 재시도한다. (거부 코드 또는 None, 결과)."""
        from wask.connect.errors import ConnectError
        from wask.settings_store import Invalid, RevConflict, SaveFailed
        for attempt in (0, 1):
            try:
                rev = self.rt.settings.snapshot()["rev"] if self.rt.settings is not None else 0
                return None, self.rt.select(rid, None, rev, None, refresh=False)
            except RevConflict:
                if attempt == 1:
                    return WHY_BUSY, None
            except GateRejected as e:
                reason = e.result.reason
                return (reason if reason in _GATE_WHY else WHY_INVALID), None
            except Invalid:
                return WHY_INVALID, None
            except (SaveFailed, ConnectError):
                return WHY_SAVE_FAILED, None
        return WHY_BUSY, None

    def _rate_limited(self, sid: str) -> bool:
        now = self.clock()
        with self._lock:
            last = self._last_set.get(sid)
            limited = last is not None and 0 <= now - last < SET_GAP_S
            if not limited:             # 거부된 시도는 시계를 미루지 않는다(1초에 한 건은 통과한다)
                self._last_set[sid] = now
            if len(self._last_set) > 16:        # sid 는 HELLO 마다 새로 생긴다. 오래된 것은 버린다
                for k in [k for k, t in self._last_set.items() if now - t > 60]:
                    del self._last_set[k]
        return limited

    def _reject(self, sq: str, why: str, rid=None, view=None) -> dict:
        self._audit(why, rid)
        self.say(f"[선택] 게임 선택 거부: {why}")
        return self._record(sq, "set", res="rejected", why=why, view=view if why not in (WHY_BUSY, WHY_SAVE_FAILED) else None)

    def _audit(self, result: str, rid=None, rev=None, changed=None) -> None:
        if self.audit is None:
            return
        try:
            if rev is None:
                try:
                    rev = self.rt.settings.snapshot()["rev"]
                except Exception:
                    rev = None
            self.audit.record(AUDIT_ACTION, result, provider=rid if isinstance(rid, str) and RT_RE.match(rid) else None,
                              rev=rev, changed_keys=changed)
        except Exception:       # 감사 쓰기 실패가 선택을 막지 않는다
            pass


def attach(svc, rt, audit=None):
    """서비스에 처리기를 붙인다(`svc.addon_select`). 슬롯 쓰기는 호출 때마다 `svc.slots` 를 읽는다(playground 래퍼가 바꿀 수 있다)."""
    sel = AddonSelect(rt, lambda s, c, r: svc.slots.write_window(s, c, r), audit=audit, say=lambda m: svc._say(m))
    svc.addon_select = sel
    return sel
