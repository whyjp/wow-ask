"""구독 사용량(docs/36h): 통일 창 스키마, 저장소(`usage.json`), 수집 조정(허브), 애드온 슬롯 필드. 표준 라이브러리만.

- 수집기(`usage_sources`)가 창 목록(`{"id","used_pct","resets_at","status","scope","label"?}`)을 만들면 저장소가 병합·저장하고, 보기(`view`)가
  관측 시각·리셋 시각으로 오래됨(stale)·리셋 지남(reset_passed)·가장 많이 찬 창(binding)을 그때그때 계산한다.
- 질의 경로를 기다리게 하지 않는다: 명령형 수집(codex·agy)은 백그라운드 스레드에서만 돈다. claude 는 질의 중 오는 값을 줄 중계기가 넘긴다.
- 저장 키는 허용 집합(`ENTRY_KEYS`, `WINDOW_KEYS`)뿐이다. 계정·플랜·크레딧·대화 id·토큰은 어느 단계에서도 저장하지 않는다.
"""
from __future__ import annotations

import copy
import json
import os
import re
import threading
import time
from pathlib import Path

SCHEMA = 1
FILE = "usage.json"
KEEP_S = 8 * 86400                      # 이보다 오래된 항목은 읽을 때 버린다
STALE_S = {"command": 900}               # 명령형만 나이로 오래됨을 판정한다. 이벤트형은 값이 바뀔 때만 오므로 나이가 오래됨의 근거가 아니다(나이만 표시)
WARN_PCT, DANGER_PCT = 70, 90           # 기존 색 체계의 임계(주의, 위험)
MAX_WINDOWS = 6
SAVE_GAP_S = 5.0
COMMAND_GAP_S = 300.0                   # 명령형 수집 최소 간격
AFTER_QUERY_GAP_S = 60.0                # 질의 직후 갱신 최소 간격
FAIL_REST_S = 60.0
ENV_OFF = "WASK_USAGE"                  # "0" 이면 수집을 하지 않는다
SOURCES = ("event", "command", "none")
STATUSES = ("ok", "warn", "full")
SCOPES = (None, "opus", "sonnet", "gemini", "claude_gpt")      # 창이 속한 모델 계열(claude 의 모델별 주간 창, agy 의 모델 묶음)
ENTRY_KEYS = ("as_of", "source", "windows")
ENTRY_OPTIONAL = ("extra",)             # 추가 사용량 사용 중(불리언 하나, 개인정보 아님)
PREDICT_MIN_PCT = 10                    # 소진 예상은 사용 10% 미만이면 판정하지 않는다
PREDICT_MIN_FRAC = 0.02
WINDOW_KEYS = ("id", "used_pct", "resets_at", "status", "scope", "label")
LABEL_MAX = 40
LIMIT_WINDOW = "limit"                  # 사용량 출처가 없거나 아직 값이 없는 경로에서 한도 오류(리셋 시각을 아는 것)로 만든 창
MATCH_RESET_S = 1800                    # 한도 오류의 리셋 시각과 이만큼 안쪽인 창을 그 한도의 창으로 본다

WINDOW_LABELS = {"5h": "5시간", "week": "주간", "week_opus": "주간 Opus", "week_sonnet": "주간 Sonnet",
                 "day": "일간", "month": "월간", "limit": "사용 한도"}
WINDOW_ORDER = ("5h", "day", "week", "week_opus", "week_sonnet", "month")
PROVIDER_SHORT = {"claude.cli": "Claude", "claude.oauth": "Claude", "codex.cli": "Codex", "gemini.agy": "Gemini", "openai.siwc": "ChatGPT"}
# 사용량 조회 수단이 없는 경로의 "사용량 관리" 화면(source none). SIWC 는 조회 API 가 없어 ChatGPT 설정의 사용량 화면으로 보낸다(공식 문서 "Tracking usage")
MANAGE_LINKS = {"openai.siwc": "https://chatgpt.com/settings/usage"}
READY_STATES = ("logged_in", "expiring", "rate_limited")
_ID_RE = re.compile(r"^[A-Za-z0-9_.\-]{1,40}$")
_CTRL = re.compile(r"[\x00-\x1f\x7f|]")


# ------------------------------------------------------------------ 창 정규화(순수 함수)
def clean_label(v) -> str | None:
    if not isinstance(v, str):
        return None
    s = _CTRL.sub("", v).strip()[:LABEL_MAX]
    return s or None


def pct_int(v) -> int | None:
    """0~100 정수(반올림, 범위 밖은 자름). 숫자가 아니거나 NaN 이면 None."""
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v:
        return None
    return max(0, min(100, int(round(v))))


def pct_strict(v) -> int | None:
    """0~100 단위로 고정된 출처의 값: 0~101 밖(다른 단위가 샌 값)은 버리고 101 은 100 으로 본다."""
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or v < 0 or v > 101:
        return None
    return min(100, int(round(v)))


def epoch_s(v) -> int | None:
    """epoch 초 정수. 밀리초(1e12 이상)로 보이면 초로 바꾼다. 양수가 아니면 None."""
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or v <= 0:
        return None
    v = v / 1000 if v >= 1e12 else v
    return int(v)


MINUTES_TABLE = ((300, "5h"), (1440, "day"), (10080, "week"), (43200, "month"), (43800, "month"))      # 창 길이(분) → id. 표에 없는 길이는 m<분> 이고 라벨은 N시간·N일


def minutes_id(m) -> str | None:
    """창 길이(분) → 창 id. 모르면 None."""
    if isinstance(m, bool) or not isinstance(m, int) or m <= 0:
        return None
    for ref, wid in MINUTES_TABLE:
        if abs(m - ref) <= ref * 0.05:         # 표의 길이 ±5% 는 같은 창(codex TUI 와 같은 허용)
            return wid
    return f"m{m}"


def label_for(w: dict) -> str:
    wid = w.get("id") or ""
    if wid in WINDOW_LABELS:
        return WINDOW_LABELS[wid]
    lab = clean_label(w.get("label"))
    if lab:
        return lab
    m = re.fullmatch(r"m(\d+)", wid)
    if m:
        n = int(m.group(1))
        if n % 1440 == 0:
            return f"{n // 1440}일"
        if n % 60 == 0:
            return f"{n // 60}시간"
        return f"{n}분"
    return wid or "창"


def norm_window(w) -> dict | None:
    """허용 키만 남긴 창. id 가 없거나 모양이 틀리면 None."""
    if not isinstance(w, dict):
        return None
    wid = w.get("id")
    if not isinstance(wid, str) or not _ID_RE.match(wid):
        return None
    out = {"id": wid, "used_pct": pct_int(w.get("used_pct")), "resets_at": epoch_s(w.get("resets_at")),
           "status": w.get("status") if w.get("status") in STATUSES else None,
           "scope": w.get("scope") if w.get("scope") in SCOPES else None}
    lab = clean_label(w.get("label")) if wid not in WINDOW_LABELS else None
    if lab:
        out["label"] = lab
    return out


def _order(w: dict) -> tuple:
    wid = w["id"]
    return (WINDOW_ORDER.index(wid) if wid in WINDOW_ORDER else len(WINDOW_ORDER), wid)


def level_for(pct, status) -> str | None:
    if pct is not None:
        return "danger" if pct >= DANGER_PCT else "warn" if pct >= WARN_PCT else "ok"
    return {"full": "danger", "warn": "warn"}.get(status)


def _severity(w: dict) -> int:
    if w.get("used_pct") is not None:
        return w["used_pct"]
    return {"full": 100, "warn": WARN_PCT}.get(w.get("status"), -1)


def model_family(model, route=None) -> str | None:
    """지금 모델이 속한 계열. agy 는 모델 묶음(gemini | claude_gpt), 그 밖은 claude 의 opus | sonnet."""
    s = model.lower() if isinstance(model, str) else ""
    if route == "gemini.agy":
        if "gemini" in s:
            return "gemini"
        return "claude_gpt" if any(x in s for x in ("claude", "gpt", "opus", "sonnet", "haiku")) else None
    return "opus" if "opus" in s else "sonnet" if "sonnet" in s else None


def _blocking(w: dict) -> bool:
    """지금 질의를 막고 있는 창: 한도 도달 상태이거나 100% 이상."""
    return w.get("status") == "full" or (w.get("used_pct") is not None and w["used_pct"] >= 100)


def _in_scope(w: dict, fam) -> bool:
    """지금 모델 계열의 창인가. 모델 계열을 모르면(agy 기본 모델 등) 모든 창이 그 계열이다(묶음을 접어 숨기지 않고 경고도 모든 창을 본다)."""
    return fam is None or w.get("scope") is None or w.get("scope") == fam


def pick_binding(windows: list, model=None, route=None):
    """막대에 보일 창. 리셋이 지나지 않은 창 중에서
    1) 이미 한도에 닿아 막고 있는 창이 있으면 그 창(여럿이면 리셋이 이른 창),
    2) 없으면 리셋 시각이 가장 이른 창(다음 한도에 가장 가까운 창. 퍼센트가 큰 창이 아니다). 리셋을 모르는 창은 뒤, 동률은 짧은 창(`WINDOW_ORDER`) 순.
    scope 가 있는 창은 지금 모델이 그 계열일 때만 후보(후보가 하나도 없으면 리셋 전 창 전부)."""
    fam = model_family(model, route)
    live = [w for w in windows if not w["reset_passed"]]
    cands = [w for w in live if _in_scope(w, fam)] or live
    if not cands:
        return None
    key = lambda w: (w["resets_at"] is None, w["resets_at"] or 0, _order(w))      # noqa: E731
    blocked = [w for w in cands if _blocking(w)]
    return sorted(blocked or cands, key=key)[0]


def other_alert(windows: list, binding, model=None, route=None) -> bool:
    """막대에 보이지 않는 다른 창(리셋 전, 지금 모델 계열)이 90% 이상이거나 한도에 닿았는가(작은 경고 표시)."""
    fam = model_family(model, route)
    return any(w["id"] != (binding or {}).get("id") and not w["reset_passed"] and _in_scope(w, fam)
               and (_blocking(w) or (w.get("used_pct") is not None and w["used_pct"] >= DANGER_PCT)) for w in windows)


def window_secs(wid: str) -> int | None:
    """창 길이(초). id 에서 알아낸다(모르면 None)."""
    base = wid.rsplit(".", 1)[-1].lower()
    m = re.fullmatch(r"m(\d+)", base)
    if m:
        return int(m.group(1)) * 60
    if re.search(r"five[-_]?hour|(?<![a-z0-9])5h(?![a-z])", base):
        return 5 * 3600
    if re.search(r"seven[-_]?day|week", base):
        return 7 * 86400
    if re.search(r"month", base):
        return 30 * 86400
    if re.search(r"(?<![a-z])day(?![a-z])|daily", base):
        return 86400
    return None


def at_limit(v: dict) -> bool:
    """보기(`view`)의 막대 창이 한도에 닿아 있는가(리셋 전, 100% 이상이거나 한도 도달 상태)."""
    if not isinstance(v, dict) or not v.get("binding"):
        return False
    b = next((w for w in v.get("windows") or [] if w.get("id") == v["binding"]), None)
    return bool(b and not b.get("reset_passed") and _blocking(b))


def exhaust_forecast(w: dict, now: int) -> bool:
    """지금 속도(지난 비율 대비 사용률)로는 리셋 전에 소진될 것으로 보이는가. 사용 10% 미만이거나 길이·리셋을 모르면 판정하지 않는다."""
    pct, ra, dur = w.get("used_pct"), w.get("resets_at"), window_secs(w["id"])
    if pct is None or ra is None or not dur or pct < PREDICT_MIN_PCT or pct >= 100 or ra <= now:
        return False
    frac = min(1.0, (dur - (ra - now)) / dur)
    return frac >= PREDICT_MIN_FRAC and pct / frac >= 100


# ------------------------------------------------------------------ 보기
def view(route: str, entry: dict | None, *, now: float, model=None, supported: bool = True, ready: bool = True) -> dict:
    """통일 스키마의 경로 하나(docs/36h 3절). entry 는 저장소 항목({as_of, source, windows})."""
    now = int(now)
    out = {"route": route, "as_of": None, "source": "none", "stale": False, "state": "empty", "windows": [], "binding": None,
           "pct": None, "level": None, "warn": False, "extra": False}
    wins = [w for w in ((entry or {}).get("windows") or []) if isinstance(w, dict)]
    if not supported:           # 사용량 출처가 없는 경로: 한도 오류로 만든 창이 리셋 전일 때만 보인다
        wins = [w for w in wins if w.get("resets_at") and w["resets_at"] > now]
        if not wins:
            out["state"] = "unsupported"
            return out
    elif not ready:
        out["state"] = "not_ready"
        return out
    if not wins:
        return out
    src = entry.get("source") if entry.get("source") in SOURCES else "none"
    as_of = epoch_s(entry.get("as_of"))
    ws = []
    for w in sorted(wins, key=_order)[:MAX_WINDOWS]:
        ra = w.get("resets_at")
        passed = bool(ra is not None and ra <= now)
        ws.append({"id": w["id"], "label": label_for(w), "resets_at": ra, "reset_passed": passed, "scope": w.get("scope"),
                   "used_pct": None if passed else w.get("used_pct"),      # 리셋이 지난 창은 새 값을 받기 전까지 이전 퍼센트를 내지 않는다
                   "status": None if passed else w.get("status")})
        ws[-1]["exhaust"] = exhaust_forecast(ws[-1], now)
    b = pick_binding(ws, model, route)
    fam = model_family(model, route)
    shown = [w for w in ws if _in_scope(w, fam) or w["used_pct"] != 0]       # 지금 모델과 무관하고 쓰지 않은(0%) 묶음은 접어 숨긴다
    out.update(state="ok", source=src, as_of=as_of, windows=shown or ws, extra=bool(entry.get("extra")),
               stale=bool(as_of is None or (src == "command" and now - as_of > STALE_S["command"])))
    if b is not None:
        out.update(binding=b["id"], pct=b["used_pct"], level=level_for(b["used_pct"], b["status"]), warn=other_alert(ws, b, model, route))
    return out


# ------------------------------------------------------------------ 저장소
class UsageStore:
    def __init__(self, path=None, clock=time.time):
        self.path = Path(path) if path else None
        self.clock = clock
        self._lock = threading.Lock()
        self._d: dict = {}
        self._dirty = False
        self._last_save = 0.0
        self._load()

    # ---- 읽기
    def _load(self) -> None:
        if self.path is None:
            return
        try:
            doc = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        routes = doc.get("routes") if isinstance(doc, dict) and doc.get("schema") == SCHEMA else None
        if not isinstance(routes, dict):
            return
        now = self.clock()
        for rid, e in routes.items():
            ent = self._valid_entry(e, now)
            if ent is not None and isinstance(rid, str) and re.fullmatch(r"[a-z]+\.[a-z]+", rid):
                self._d[rid] = ent

    @staticmethod
    def _valid_entry(e, now) -> dict | None:
        if not isinstance(e, dict):
            return None
        as_of, src = epoch_s(e.get("as_of")), e.get("source")
        if as_of is None or src not in ("event", "command") or now - as_of > KEEP_S:
            return None
        ws = [x for x in (norm_window(w) for w in (e.get("windows") if isinstance(e.get("windows"), list) else [])) if x]
        if not ws:
            return None
        out = {"as_of": as_of, "source": src, "windows": ws[:MAX_WINDOWS]}
        if e.get("extra") is True:
            out["extra"] = True
        return out

    def get(self, route: str) -> dict | None:
        with self._lock:
            e = self._d.get(route)
            return copy.deepcopy(e) if e else None

    # ---- 쓰기
    def update_event(self, route: str, windows: list, now: float | None = None, extra=None) -> None:
        """같은 id 의 창만 바꾸고 다른 창은 유지한다. 새 값에 퍼센트가 없고 같은 창 인스턴스(리셋 시각이 같거나 새 값에 없다)이면 이전 퍼센트를 유지한다."""
        new = [x for x in (norm_window(w) for w in windows) if x]
        if not new:
            return
        now = int(self.clock() if now is None else now)
        with self._lock:
            old = self._d.get(route)
            cur = {w["id"]: w for w in (old["windows"] if old and old.get("source") == "event" else [])}
            for w in new:
                prev = cur.get(w["id"])
                if prev and w["used_pct"] is None and prev.get("used_pct") is not None and w["status"] != "full" \
                        and (w["resets_at"] is None or w["resets_at"] == prev.get("resets_at")):
                    w["used_pct"] = prev["used_pct"]
                cur[w["id"]] = w
            ent = {"as_of": now, "source": "event", "windows": sorted(cur.values(), key=_order)[:MAX_WINDOWS]}
            keep = old.get("extra") if old and old.get("source") == "event" else None
            if (extra if isinstance(extra, bool) else keep) is True:
                ent["extra"] = True
            self._d[route] = ent
            self._dirty = True
        self._save(False)

    def replace(self, route: str, windows: list, now: float | None = None, source: str = "command") -> None:
        new = [x for x in (norm_window(w) for w in windows) if x]
        if not new or source not in ("event", "command"):
            return
        now = int(self.clock() if now is None else now)
        with self._lock:
            self._d[route] = {"as_of": now, "source": source, "windows": sorted(new, key=_order)[:MAX_WINDOWS]}
            self._dirty = True
        self._save(False)

    def mark_full(self, route: str, now: float | None = None, resets_at=None) -> None:
        """구독 한도 오류: 그 한도의 창을 한도 도달로 올린다. 리셋 시각을 알면 리셋이 `MATCH_RESET_S` 안쪽인 창, 없으면 지금 가장 많이 찬(없으면 첫) 창.
        창이 하나도 없고 리셋 시각을 알면 한도 창(`LIMIT_WINDOW`) 하나를 만든다(리셋을 모르는 한도는 창을 만들지 않는다)."""
        now = int(self.clock() if now is None else now)
        ra = epoch_s(resets_at) if resets_at is not None and epoch_s(resets_at) and epoch_s(resets_at) > now else None
        with self._lock:
            e = self._d.get(route)
            live = [w for w in (e or {}).get("windows") or [] if not (w.get("resets_at") and w["resets_at"] <= now)]
            tgt = None
            if ra is not None:
                near = [w for w in live if w.get("resets_at") and abs(w["resets_at"] - ra) <= MATCH_RESET_S]
                tgt = min(near, key=lambda w: abs(w["resets_at"] - ra), default=None)
            if tgt is None:
                tgt = max(live, key=_severity, default=None)
            if tgt is not None:
                tgt["used_pct"], tgt["status"] = 100, "full"
                if ra is not None and not tgt.get("resets_at"):
                    tgt["resets_at"] = ra
                e["as_of"] = now
                self._dirty = True
            elif ra is not None:
                w = norm_window({"id": LIMIT_WINDOW, "used_pct": 100, "resets_at": ra, "status": "full", "scope": None})
                ws = [x for x in (e or {}).get("windows") or [] if x.get("id") != LIMIT_WINDOW] + [w]
                self._d[route] = {"as_of": now, "source": (e or {}).get("source") or "event", "windows": sorted(ws, key=_order)[:MAX_WINDOWS]}
                self._dirty = True
        self._save(False)

    def flush(self) -> None:
        self._save(True)

    def _save(self, force: bool) -> None:
        if self.path is None:
            return
        with self._lock:
            if not self._dirty or (not force and self.clock() - self._last_save < SAVE_GAP_S):
                return
            body = {"schema": SCHEMA, "routes": {r: {k: e[k] for k in ENTRY_KEYS + ENTRY_OPTIONAL if k in e} for r, e in self._d.items()}}
            self._dirty = False
            self._last_save = self.clock()
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_name(f"{self.path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
            tmp.write_text(json.dumps(body, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            os.replace(tmp, self.path)
        except OSError:
            pass


# ------------------------------------------------------------------ 허브
class UsageHub:
    """수집 조정. 수집기·준비 판정·선택 설명은 런타임이 주입한다(시험은 가짜를 준다).

    collectors: {경로 id: 객체}. 속성 `kind`("event"|"command"), command 는 `collect() -> 창 목록 | None`(실패).
    ready(route) -> bool: 로그인된 경로인가. describe(route) -> {"model","tier","tier_label","effort","effort_label"}(없는 값은 None).
    """

    def __init__(self, store: UsageStore, *, collectors: dict | None = None, ready=None, describe=None, active=None,
                 clock=time.time, enabled: bool = True, start=None):
        self.store = store
        self.collectors = dict(collectors or {})
        self.ready = ready or (lambda _r: True)
        self.describe = describe or (lambda _r: {})
        self.active = active or (lambda: None)
        self.clock = clock
        self.enabled = bool(enabled) and os.environ.get(ENV_OFF, "") != "0"
        self._start = start or self._start_thread
        self._lock = threading.Lock()
        self._running: set = set()
        self._rest_until: dict = {}
        self.threads: list = []

    # ---- 이벤트형 입구(줄 중계기가 부른다)
    def feed_event(self, route: str, windows: list, extra=None) -> None:
        if self.enabled and windows:
            try:
                self.store.update_event(route, windows, self.clock(), extra)
            except Exception:       # 수집 실패가 질의에 번지지 않는다
                pass

    # ---- 명령형 갱신
    def refresh_async(self, route: str, gap: float = COMMAND_GAP_S) -> bool:
        """백그라운드 갱신을 시작한다(기다리지 않는다). 시작했으면 True."""
        col = self.collectors.get(route)
        if not self.enabled or col is None or getattr(col, "kind", None) != "command":
            return False
        try:
            if not self.ready(route):
                return False
        except Exception:
            return False
        now = self.clock()
        with self._lock:
            if route in self._running or self._rest_until.get(route, 0) > now:
                return False
            e = self.store.get(route)
            if e and e.get("source") == "command" and now - e["as_of"] < gap:
                return False
            self._running.add(route)
        self._start(route)
        return True

    def _start_thread(self, route: str) -> None:
        th = threading.Thread(target=self._run, args=(route,), daemon=True, name=f"wask-usage-{route}")
        self.threads = [t for t in self.threads if t.is_alive()] + [th]
        th.start()

    def _run(self, route: str) -> None:
        ok = False
        try:
            ws = self.collectors[route].collect()
            if ws:
                self.store.replace(route, ws, self.clock(), "command")
                self.store.flush()
                ok = True
        except Exception:
            ok = False
        finally:
            with self._lock:
                self._running.discard(route)
                if not ok:
                    self._rest_until[route] = self.clock() + FAIL_REST_S

    def note_result(self, route: str, res) -> None:
        """질의가 끝났다(runtime._note_result). 한도 오류면 그 한도의 창을 가득 찬 것으로 올리고(차단 중이라 부르지 않은 질의는 값을 바꾸지 않는다),
        명령형 경로는 갱신을 시작한다(한도가 풀렸는지 사용량 조회로 확인하는 근거)."""
        try:
            lim = res.get("limit") if isinstance(res, dict) and isinstance(res.get("limit"), dict) else {}
            if isinstance(res, dict) and not res.get("ok") and res.get("error_kind") == "rate_limited" and not lim.get("held"):
                self.store.mark_full(route, self.clock(), lim.get("resets_at"))
            self.store.flush()
            self.refresh_async(route, AFTER_QUERY_GAP_S)
        except Exception:
            pass

    def kick_stale(self) -> None:
        """대시보드가 보고 있을 때: 오래됐거나 비어 있는 명령형 경로를 갱신한다."""
        for r, c in self.collectors.items():
            if getattr(c, "kind", None) == "command":
                self.refresh_async(r)

    # ---- 보기
    def _supported(self, route: str) -> bool:
        c = self.collectors.get(route)
        return c is not None and getattr(c, "kind", None) in ("event", "command")

    def view(self, route: str) -> dict:
        d = {}
        try:
            d = self.describe(route) or {}
        except Exception:
            d = {}
        try:
            rdy = bool(self.ready(route))
        except Exception:
            rdy = False
        v = view(route, self.store.get(route), now=self.clock(), model=d.get("model"), supported=self._supported(route), ready=rdy)
        v.update(provider=PROVIDER_SHORT.get(route), model=d.get("model"), tier=d.get("tier"), tier_label=d.get("tier_label"),
                 effort=d.get("effort"), effort_label=d.get("effort_label"))
        if route in MANAGE_LINKS:
            v["manage_url"] = MANAGE_LINKS[route]
        return v

    def view_all(self, route_ids, kick: bool = False) -> dict:
        if kick:
            self.kick_stale()
        return {"schema": SCHEMA, "now": int(self.clock()), "active": self.active(), "routes": [self.view(r) for r in route_ids]}

    def slot_field(self, route: str) -> dict:
        """슬롯 레코드 `usage`(docs/11 46절). 값은 정수·짧은 문자열뿐이고 모르는 값은 키를 뺀다."""
        v = self.view(route)
        out = {"route": route, "provider": v.get("provider"), "model": v.get("model"), "tier": v.get("tier"), "tier_label": v.get("tier_label"),
               "effort": v.get("effort"), "effort_label": v.get("effort_label"), "state": v["state"], "source": v["source"],
               "as_of": v["as_of"], "stale": v["stale"], "binding": v["binding"], "pct": v["pct"], "level": v["level"], "warn": True if v["warn"] else None,
               "extra": True if v.get("extra") else None}
        out["windows"] = [{k: x for k, x in {"id": w["id"], "label": w["label"], "pct": w["used_pct"], "resets": w["resets_at"], "status": w["status"],
                                             "passed": w["reset_passed"], "ex": True if w["exhaust"] else None}.items() if x is not None}
                          for w in v["windows"]]
        return {k: x for k, x in out.items() if x is not None}

    def slot_extra(self, store, record: dict) -> dict:
        """`slots.set_extra` 에 등록하는 함수. 끝난 레코드(ok/error)에만 `usage` 를 얹고, 어떤 오류도 슬롯 쓰기에 번지지 않는다."""
        try:
            if not self.enabled or not isinstance(record, dict) or record.get("status") not in ("ok", "error") or "usage" in record:
                return record
            route = self.active()
            if not route:
                return record
            return {**record, "usage": self.slot_field(route)}
        except Exception:
            return record


# ------------------------------------------------------------------ 런타임 연결
def describe_route(rt, route_id: str) -> dict:
    """그 경로에 기억된 모델 단계·해석한 모델 표시명·추론 깊이 라벨. 값이 없으면 None(깊이 축이 없는 빌드는 effort 가 없다)."""
    from wask.connect import model_tiers, routes, selection
    r = routes.get(route_id)
    out = {"model": None, "tier": None, "tier_label": None, "effort": None, "effort_label": None}
    if r is None:
        return out
    doc = rt._doc()
    tier = rt._model_for(r, doc)
    if isinstance(tier, str) and tier in model_tiers.TIER_LABELS:
        out["tier"], out["tier_label"] = tier, model_tiers.TIER_LABELS[tier]
    try:
        rs = rt._resolution(route_id, tier)
        out["model"] = clean_label(rs.label or rs.model)
    except Exception:
        pass
    eff_for = getattr(selection, "effort_for", None)        # 추론 깊이 축은 그 축이 있는 빌드에서만 채운다
    if eff_for is not None:
        try:
            eff = eff_for(doc, route_id)
            out["effort"] = eff if isinstance(eff, str) else None
            out["effort_label"] = clean_label(getattr(model_tiers, "EFFORT_LABELS", {}).get(eff))
        except Exception:
            pass
    return out


def attach(rt) -> UsageHub:
    """ConnectRuntime 생성 끝에 부른다. 저장소는 설정 폴더의 usage.json(경로가 없으면 메모리만), 슬롯 필드는 이 런타임의 슬롯 폴더로 쓰는 레코드에만 얹는다."""
    from wask import slots, usage_sources
    from wask.connect import routes, selection
    path = None
    settings_path = getattr(getattr(rt, "paths", None), "settings", None)
    if settings_path:
        path = Path(settings_path).with_name(FILE)
    store = UsageStore(path, clock=rt.clock)
    live = rt.fake_ask is None
    cols = usage_sources.default_collectors(rt) if live else {}
    hub = UsageHub(store, collectors=cols, enabled=live,
                   ready=lambda r: rt.status.get(r).state in READY_STATES and not routes.adapter_missing(r),
                   describe=lambda r: describe_route(rt, r), clock=rt.clock,
                   active=lambda: (selection.current(rt._doc())["route"] or routes.DEFAULT_ROUTE))
    slots_root = getattr(getattr(rt, "paths", None), "slots_root", None)
    if live and slots_root is not None:
        def extra(store_, record, _root=Path(slots_root)):
            try:
                same = os.path.normcase(os.path.abspath(str(store_.root))) == os.path.normcase(os.path.abspath(str(_root)))
            except Exception:
                same = False
            return hub.slot_extra(store_, record) if same else record
        slots.set_extra(extra)
    return hub
