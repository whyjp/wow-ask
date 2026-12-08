"""제공자 모델 목록 조회·저장(docs/36e 2.5). 목록형 Route(`codex.cli`, `gemini.agy`: 읽기 전용 명령, `claude.oauth`: Models API)의 모델 목록을 받아 두고, 단계를 모델로 푼다.

- **질의 경로는 기다리지 않는다.** `resolve` 는 지금 메모리에 있는 값만 읽는다. 값이 없거나 유효 기간(TTL)이 지났으면 백그라운드 스레드로 갱신을
  시작하고(Route 당 한 번에 하나, 단일 비행) 이번 질의는 있는 값(없으면 fallback = 모델 인자 없음)으로 간다.
  동기 조회(`refresh`)는 사용자의 명시 동작(선택·`연결 확인`)에서만 부른다.
- 조회 실패(없는 CLI, 시간 초과, 출력이 너무 큼, 파싱 불가)는 마지막 성공 값을 그대로 둔다. 예외를 밖으로 내지 않는다. 실패 직후에는 `RETRY_S` 동안 다시 부르지 않는다.
- 저장: 메모리와 `model_cache.json`(모델 id·표시명·출시 시각(있으면)·조회 시각만, 비밀 없음, 원자적 쓰기). 읽기에서 깨진 파일은 무시한다(지우지 않는다).
- 목록 명령의 실행(찾기·자식 환경·프로세스 생성)은 호출자가 준 `lister(route_id, args) -> 출력 문자열 | None` 이 맡는다. 이 모듈은 프로세스를 만들지 않는다.
  시계와 스레드 시작 함수도 주입할 수 있다(시험).
"""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Callable

from wask.connect import model_tiers as mt

TTL_S = 6 * 3600.0               # 목록 유효 기간
RETRY_S = 60.0                   # 실패 뒤 다시 부르지 않는 시간
LIST_TIMEOUT_S = 10.0            # 목록 명령 한 번의 시간 제한(lister 가 지킨다)
OUTPUT_MAX = 4 * 1024 * 1024     # 출력 크기 상한(codex 목록은 안내문이 길어 800KB 가 넘는다 [관찰])
CACHE_FILE = "model_cache.json"
CACHE_SCHEMA = 1


def _spawn_thread(fn: Callable) -> None:
    threading.Thread(target=fn, name="wask-model-list", daemon=True).start()


def _eff_source(kind: str, fresh: str) -> str:
    """깊이 종류 → 해석 출처. 적용했으면 모델과 같은 신선도(alias 는 고정 목록), 덮어쓰지 않았으면 default, 걸 수 없었으면 fallback."""
    return {"default": "default", "fallback": mt.SRC_FALLBACK}.get(kind, fresh)


class _State:
    __slots__ = ("entries", "fetched_at", "from_file", "failed_at", "flight", "scheduled")

    def __init__(self):
        self.entries: tuple = ()
        self.fetched_at: float | None = None
        self.from_file = False
        self.failed_at: float | None = None
        self.flight: threading.Event | None = None
        self.scheduled = False                # 백그라운드 갱신이 예약되어 아직 끝나지 않았다(예약은 하나만)


class ModelDirectory:
    def __init__(self, lister: Callable | None = None, *, cache_path=None, clock: Callable = time.time, ttl_s: float = TTL_S,
                 retry_s: float = RETRY_S, spawn_thread: Callable = _spawn_thread):
        self.lister = lister
        self.cache_path = Path(cache_path) if cache_path is not None else None
        self.clock = clock
        self.ttl_s = ttl_s
        self.retry_s = retry_s
        self._spawn = spawn_thread
        self._lock = threading.Lock()
        self._st: dict = {}
        self._loaded = False

    # ---------- 상태 ----------
    def _state(self, route_id: str) -> _State:
        st = self._st.get(route_id)
        if st is None:
            st = self._st[route_id] = _State()
        return st

    def _now(self) -> float:
        return float(self.clock())

    def _load_file(self) -> None:
        """저장 파일을 한 번 읽는다(잠금 안). 깨졌거나 모양이 다르면 무시한다."""
        if self._loaded:
            return
        self._loaded = True
        if self.cache_path is None:
            return
        try:
            doc = json.loads(self.cache_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        routes = doc.get("routes") if isinstance(doc, dict) and doc.get("schema") == CACHE_SCHEMA else None
        if not isinstance(routes, dict):
            return
        now = self._now()
        for rid, rec in routes.items():
            if not mt.is_listing(rid) or not isinstance(rec, dict):
                continue
            at, items = rec.get("fetched_at"), rec.get("models")
            if isinstance(at, bool) or not isinstance(at, (int, float)) or not isinstance(items, list):
                continue
            entries = []
            for it in items[:mt.LIST_MAX]:
                if isinstance(it, dict) and isinstance(it.get("id"), str) and mt.describe(rid, it["id"]) is not None:
                    lab, cr, lv = it.get("label"), it.get("created"), it.get("levels")
                    entries.append(mt.Entry(it["id"], lab if isinstance(lab, str) and lab else it["id"],
                                            float(cr) if isinstance(cr, (int, float)) and not isinstance(cr, bool) and cr > 0 else None,
                                            tuple(x for x in lv[:16] if isinstance(x, str)) if isinstance(lv, list) else None))
            if entries:
                st = self._state(rid)
                st.entries, st.fetched_at, st.from_file = tuple(entries), min(float(at), now), True

    def _save_file(self) -> None:
        if self.cache_path is None:
            return
        doc = {"schema": CACHE_SCHEMA, "routes": {
            rid: {"fetched_at": st.fetched_at, "models": [{"id": e.id, "label": e.label, **({"created": e.created} if e.created is not None else {}),
                                                    **({"levels": list(e.levels)} if e.levels is not None else {})} for e in st.entries]}
            for rid, st in self._st.items() if st.entries and st.fetched_at is not None}}
        tmp = self.cache_path.with_name(self.cache_path.name + ".tmp")
        try:
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, self.cache_path)
        except OSError:
            try:
                tmp.unlink()
            except OSError:
                pass

    # ---------- 읽기(기다리지 않는다) ----------
    def entries(self, route_id: str) -> tuple:
        with self._lock:
            self._load_file()
            return self._state(route_id).entries

    def resolve(self, route_id: str, tier: str, service_default: str | None = None, effort: str = mt.EFFORT_DEFAULT) -> mt.Resolution:
        """단계(와 깊이) → 모델. 기다리지 않는다. 목록이 필요한데 없거나 낡았으면 갱신을 시작해 두고 지금 값(없으면 fallback)으로 답한다.
        suffix 형 Route(agy)는 깊이가 모델 id 를 정하므로 `effort` 가 결과에 들어간다."""
        return self.resolve_pair(route_id, tier, effort, service_default)[0]

    def resolve_pair(self, route_id: str, tier: str, effort: str = mt.EFFORT_DEFAULT, service_default: str | None = None) -> tuple:
        """(모델 해석, 깊이 해석). 기다리지 않는다(위 `resolve` 와 같다)."""
        rule = mt.RULES.get(route_id)
        model, label, kind, ev, ek = mt.resolve_pair(route_id, tier, effort, self.entries(route_id) if mt.is_listing(route_id) else None, service_default)
        listing = mt.is_listing(route_id)
        if not listing or (tier == mt.DEFAULT and effort == mt.EFFORT_DEFAULT and not (rule is not None and rule.default_tier)):
            return mt.Resolution(model, label, kind), mt.EffortResolution(ev, _eff_source(ek, mt.SRC_ALIAS))
        self.ensure_fresh(route_id)
        with self._lock:
            st = self._state(route_id)
            now = self._now()
            aged = st.fetched_at is not None and now - st.fetched_at > self.ttl_s
            stale = bool(st.failed_at is not None or aged)
            fresh = mt.SRC_LIVE if (not st.from_file and not aged) else mt.SRC_CACHE
        er = mt.EffortResolution(ev, _eff_source(ek, fresh), stale)
        if kind == "listed":
            return mt.Resolution(model, label, fresh, stale), er
        if kind in (mt.SRC_ALIAS, mt.SRC_DEFAULT):          # 목록 없이 정해지는 모델(별칭·기본 단계): 깊이만 목록이 필요했다
            return mt.Resolution(model, label, kind, False), er
        return mt.Resolution(None, None, mt.SRC_UNRESOLVED if rule is not None and rule.requires_model else mt.SRC_FALLBACK, stale), er

    def ensure_fresh(self, route_id: str) -> bool:
        """값이 없거나 TTL 이 지났으면 백그라운드 갱신을 시작한다(이미 진행 중이거나 실패 직후면 하지 않는다). 시작했으면 True."""
        if not mt.is_listing(route_id) or self.lister is None:
            return False
        with self._lock:
            self._load_file()
            st = self._state(route_id)
            now = self._now()
            fresh = st.fetched_at is not None and now - st.fetched_at <= self.ttl_s and st.failed_at is None
            if fresh or st.flight is not None or st.scheduled or (st.failed_at is not None and now - st.failed_at < self.retry_s):
                return False
            st.scheduled = True

        def run():
            try:
                self.refresh(route_id)
            finally:
                with self._lock:
                    self._state(route_id).scheduled = False
        try:
            self._spawn(run)
        except Exception:            # 스레드를 만들지 못했다: 예약을 풀고 다음 질의에서 다시 시도한다
            with self._lock:
                self._state(route_id).scheduled = False
            return False
        return True

    def start(self, route_ids) -> None:
        """서비스 시작 때: 목록형 Route 마다 갱신을 시작한다(백그라운드, 질의를 막지 않는다)."""
        ids = [r for r in route_ids if mt.is_listing(r)]
        if not ids or self.lister is None:
            return

        def run():
            for rid in ids:
                self.refresh(rid)
        self._spawn(run)

    # ---------- 조회 ----------
    def refresh(self, route_id: str) -> bool:
        """목록을 지금 받는다(동기, 최대 `LIST_TIMEOUT_S` 안팎). 같은 Route 의 조회가 이미 진행 중이면 그 끝을 기다린다. 새 값을 얻었으면 True.
        실패해도 예외를 내지 않고 마지막 성공 값을 둔다. 사용자의 명시 동작(선택·연결 확인)과 백그라운드 스레드가 부른다."""
        if not mt.is_listing(route_id) or self.lister is None:
            return False
        with self._lock:
            self._load_file()
            st = self._state(route_id)
            running = st.flight
            if running is None:
                st.flight = threading.Event()
        if running is not None:
            running.wait(LIST_TIMEOUT_S + 5.0)
            with self._lock:
                return self._state(route_id).failed_at is None
        entries = None
        try:
            text = self.lister(route_id, mt.RULES[route_id].list_args)
            if isinstance(text, str) and len(text) <= OUTPUT_MAX:
                entries = mt.parse_listing(route_id, text)
        except Exception:
            entries = None
        with self._lock:
            st = self._state(route_id)
            now = self._now()
            if entries is not None:
                st.entries, st.fetched_at, st.from_file, st.failed_at = entries, now, False, None
                self._save_file()
            else:
                st.failed_at = now
            flight, st.flight = st.flight, None
        if flight is not None:
            flight.set()
        return entries is not None

    def view(self) -> dict:
        """진단용: Route → {count, fetched_at, from_file, failed_at}(모델 id 는 담지 않는다)."""
        with self._lock:
            self._load_file()
            return {rid: {"count": len(st.entries), "fetched_at": st.fetched_at, "from_file": st.from_file, "failed_at": st.failed_at}
                    for rid, st in self._st.items()}
