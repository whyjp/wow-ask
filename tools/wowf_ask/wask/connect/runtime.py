"""연결 계층 런타임(docs/36e 2.7): 질의마다 활성 선택의 스냅샷(`Resolved`)을 만들고, `/api/providers*` 의 동작을 묶는다.

- `resolve(route, model)` 은 Route·모델·답 캐시 서명 앞부분(`cache_route`)·ask 함수·Gate 결과를 한 번에 정한다. 서비스는 질의 접수 때
  `snapshot()` 을 잡아 그 질의의 조회·저장·실행에 끝까지 쓴다(질의 도중 선택이 바뀌어도 그 질의의 서명은 같다).
- 선택이 없으면 `claude.cli` 와 서비스의 `--model` 값(기본 haiku)을 쓴다(A-04). 답 캐시 서명이 지금과 같다(`claude_cli|haiku|…`).
- 모든 Route 의 ask 함수는 `claude_runner.ask` 와 같은 키워드를 받는다(서비스의 `_accepts` 검사를 그대로 통과).
  `**kwargs` 를 받지 않는다(그러면 `_accepts` 가 모든 이름에 참이 된다).
- 추론 전 Gate 를 지나지 못하면 그 질의는 실행하지 않고 `ok=False` 와 `error_kind` 로 끝난다. 다른 경로로 자동 폴백하지 않는다(36b 8절).
  활성 선택(경로를 지정하지 않은 질의)은 활성 경로로 고를 수 있는 Route 인지도 본다(손으로 고친 설정이 매니페스트상 고를 수 없는 경로를 가리키면 막는다).
  playground 의 경로 지정은 이 검사를 하지 않는다(A-17). 이 빌드에 어댑터가 없는 Route(routes.ADAPTERS)는 어느 길로도 막힌다.
- 이 모듈은 `wask.service` 를 import 하지 않는다. 서명 함수(`cache_route`)와 실행 기본값은 생성자로 받는다.
"""
from __future__ import annotations

import hashlib
import importlib
import inspect
import os
import threading
import time
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable

from wask.connect import errors, gate, limit_hold, model_directory, model_tiers, models, notices, routes, selection
from wask.connect.errors import ConnectError
from wask.connect.gate import GateResult
from wask.connect.routes import Route
from wask.connect.status import AuthContext, BaseAuth, RouteStatus, StatusCache

_UNSET = object()
CLAUDE_CLI = "claude.cli"
SIG_NO_MODEL = "~default"       # 답 캐시 서명의 모델 자리: 모델을 해석하지 못했거나 기본이라 모델 인자 없이 실행한다(단계 이름이 아니다)
FAKE_CACHE_ID = "fake"          # --fake 가짜 runner 의 경로 id(서비스의 FAKE_ROUTE_ID 와 같은 값)
POLL_S = 5.0          # 터미널 로그인·로그아웃 뒤 상태 명령을 다시 돌리는 간격(36e 5.5)
POLL_MAX_S = 300.0    # 그 상한(5분)
KEEPER_INTERVAL_S = 240.0     # 주기 상태 확인 간격(36e 2.2). 상태 캐시 TTL(`status.TTL_S`)보다 짧아야 로그인된 경로가 알 수 없음으로 바뀌지 않는다
KEEPER_SKIP_FRESH_S = 30.0    # 이 안에 확인한 경로는 이번 차례를 건너뛴다(방금 사용자가 확인한 경로를 곧바로 다시 부르지 않는다). 간격과 합쳐 TTL 보다 작아야 한다
RENEWABLE_STATES = ("logged_in", "expiring")      # `auto_check=False` 공급자(agy)를 주기로 이어 두는 상태: 이미 연결 확인된 경로
PROBE_STATES = RENEWABLE_STATES + ("unknown",)    # `renew()`(모델 호출 없는 무료 읽기)를 해 볼 상태: 연결 확인됐던 경로와 아직 확인 못 한 경로(서비스를 다시 켠 직후). 로그아웃·미설치·차단은 제외
NO_STATUS_COMMAND = ("gemini.agy",)    # 상태 명령이 없는 Route(폴링하지 않는다)
# 준비 판정의 이유 순서(docs/36e 2.2). 상태 값 → setup.reason
_SETUP_STATES = ("not_installed", "version_unsupported", "policy_blocked", "logged_out", "expired")


@dataclass(frozen=True)
class Resolved:
    route: Route | None         # None: 연결 계층 없이 서비스가 만든 정적 스냅샷(시험, 연결 계층이 없는 실행)
    model: str | None
    cache_route: str            # cache_route(cache_id, model). 답 캐시 조회·저장에 그대로 쓴다
    ask_fn: Callable            # claude_runner.ask 와 같은 키워드를 받는 함수
    gate: GateResult | None
    tier: str | None = None             # 고른 모델 단계(default·light·medium·high). 고정 표 Route 와 정적 스냅샷은 None
    resolution: dict | None = None      # 단계를 모델로 푼 결과 {model, label, source, stale}(트레이스·진단용)
    effort: str | None = None           # 고른 추론 깊이(default·low·medium·high·xhigh). 정적 스냅샷은 None
    effort_resolution: dict | None = None   # 깊이를 건 결과 {value, source, stale}(source: default·alias·live·cache·fallback)


@dataclass(frozen=True)
class RunDefaults:
    """서비스 명령줄의 실행 기본값. model 은 claude.cli 에 기억된 모델이 없을 때만 쓴다."""
    model: str | None = "haiku"
    budget: float | None = None
    timeout: float | None = 180


def _sig8(names, src_dir: Path, variant: str = "") -> str:
    """경로 서명 해시 8자: 재료 파일의 이름과 바이트. 실행 방식 이름(`variant`, codex 전송)이 있으면 앞에 섞는다(없으면 이전 값 그대로)."""
    h = hashlib.sha256()
    if variant:
        h.update(b"variant\0" + variant.encode("utf-8") + b"\0")
    for name in sorted(names):
        h.update(name.encode("utf-8") + b"\0")
        try:
            h.update((src_dir / name).read_bytes())
        except OSError:
            h.update(b"-")
        h.update(b"\0")
    return h.hexdigest()[:8]


def _load(spec: str):
    """`모듈:이름` → 객체. 없으면 None."""
    mod, _, name = spec.partition(":")
    try:
        return getattr(importlib.import_module(mod), name)
    except (ImportError, AttributeError):
        return None


def route_web(route: Route) -> bool:
    """그 경로 실행기의 선언(`caps.web == "client"`: 어댑터가 WebSearch·WebFetch 를 제공한다)에서 파생한다. 실행기 클래스를 못 불러오면 거짓."""
    return getattr(getattr(_load(route.executor_impl), "caps", None), "web", "none") == "client"


def adapter_missing_message(route_id: str) -> str:
    """경로 이름을 넣은 adapter_missing 문구(예: "이 빌드에는 Claude · 구독 로그인(OAuth) 연결 어댑터가 없습니다.")."""
    r = routes.get(route_id)
    return f"이 빌드에는 {r.label} 연결 어댑터가 없습니다." if r is not None else errors.MESSAGES[errors.ADAPTER_MISSING]


def tag_error(res):
    """실패 결과에 error_kind 를 붙인다(성공 결과는 그대로). 같은 dict 를 돌려준다."""
    if isinstance(res, dict) and not res.get("ok") and not res.get("error_kind"):
        kind = errors.classify(res)
        if kind:
            res["error_kind"] = kind
    return res


def claude_limit(seen: list):
    """claude.cli 질의 한 번의 줄 중계기가 모은 한도 신호(`limits.Limit` 목록) → 하나. 결과 문구의 사유를 먼저 쓰고, 리셋 시각은 문구에 없으면 rejected 이벤트의 값."""
    if not seen:
        return None
    res = [x for x in seen if x.source == "claude.result"]
    ev = [x for x in seen if x.source == "claude.event"]
    base = res[-1] if res else ev[-1]
    if base.resets_at is None and ev and ev[-1].resets_at is not None:
        base = replace(base, resets_at=ev[-1].resets_at, scope=base.scope or ev[-1].scope)
    return base


def infer_code(g: GateResult) -> str | None:
    """추론 전 Gate 실패의 사유 코드. 고지가 없거나 낡아서 막힌 경우(Gate 는 `policy_blocked` 와 고지 정보를 함께 준다)는 `notice_required`.
    통과면 None. playground 의 거부 코드와 `readiness()` 가 같은 값을 쓴다."""
    if g.passed:
        return None
    if g.reason == errors.POLICY_BLOCKED and isinstance(g.detail, dict) and "group" in g.detail and "version" in g.detail:
        return "notice_required"
    return g.reason


def _refuse(kind: str) -> Callable:
    """실행하지 않고 실패를 돌려주는 ask 함수(키워드는 claude_runner.ask 와 같다)."""
    def ask_fn(q, on_event=None, state_mcp=None, game_mcp=None, tier="deep", proc_holder=None, timeout=None,
               local_mcp=None, wowdb=True, wiki_mcp=None, evidence=None, on_lines=None):
        return {"ok": False, "error": kind, "error_kind": kind}
    return ask_fn


class ConnectRuntime:
    def __init__(self, settings=None, paths=None, *, cache_route: Callable, defaults: RunDefaults = RunDefaults(),
                 clock=time.time, environ=None, src_dir: Path | None = None, fake_ask: Callable | None = None,
                 status: StatusCache | None = None, auth_context: AuthContext | None = None, runner=None,
                 model_dir: model_directory.ModelDirectory | None = None):
        self.settings = settings                    # SettingsStore(없으면 선택 없음으로 본다)
        self.paths = paths
        self.cache_route_fn = cache_route
        self.defaults = defaults
        self.clock = clock
        self.environ = os.environ if environ is None else environ
        if src_dir is None:
            import wask.wask_paths as wask_paths
            src_dir = wask_paths.CODE_DIR
        self.src_dir = Path(src_dir)
        self.fake_ask = fake_ask                    # --fake: 모든 Route 가 이 함수로 답하고 서명 경로는 "fake"
        self.status = status or StatusCache(clock=clock)
        if auth_context is None:      # B2 가 locate·spawn·terminal 을 채운 컨텍스트를 만든다(없으면 빈 컨텍스트: 현행 그대로)
            from wask.connect import spawn as _spawn
            build = getattr(_spawn, "build_auth_context", None)
            auth_context = (build(paths=paths, settings=settings, clock=clock, environ=self.environ) if build is not None
                            else AuthContext(paths=paths, settings=settings, clock=clock, environ=self.environ))
        self.ctx = auth_context
        if getattr(self.ctx, "status_cache", None) is None:      # 로그인 뒤 확정한 상태를 쓰는 공급자(agy)가 같은 캐시를 쓴다
            self.ctx.status_cache = self.status
        self.runner = runner                        # claude_runner 모듈(시험 주입). None 이면 지연 import
        if model_dir is None:                       # 단계 → 모델 해석(제공자 목록 조회·저장). 시험은 가짜 조회 함수를 담은 인스턴스를 준다
            settings_path = getattr(paths, "settings", None)
            model_dir = model_directory.ModelDirectory(
                self._list_models, cache_path=Path(settings_path).with_name(model_directory.CACHE_FILE) if settings_path else None, clock=clock)
        self.model_dir = model_dir
        self._auth: dict = {}
        self.poll_s, self.poll_max_s = POLL_S, POLL_MAX_S        # 터미널 로그인·로그아웃 뒤 상태 재확인 간격과 상한(36e 5.5)
        self._poll_gen: dict = {}                                  # Route → 세대 번호(새 폴링이 이전 폴링을 끝낸다)
        self._poll_lock = threading.Lock()
        self._auth_lock = threading.Lock()
        self._refresh_lock = threading.Lock()                      # 주기·확인 전 갱신 한 번에 하나(단일 비행)
        self._sig: dict = {}
        from wask import usage as _usage       # 구독 사용량(docs/36h): 저장소·수집 조정. 연결 계층이 질의 경로의 popen 과 질의 끝을 알려 준다
        self.usage = _usage.attach(self)
        self.limit_hold = limit_hold.LimitHold(clock=clock)     # 한도 동안 같은 경로를 부르지 않는 차단(36e 2.3)
        self._pre_limit: dict = {}                              # 경로 → 한도 상태 전의 상태(한도가 풀리면 되돌린다)

    # ---------- 공통 ----------
    def _doc(self) -> dict:
        return self.settings.snapshot() if self.settings is not None else {}

    def _runner(self):
        if self.runner is None:
            import wask.claude_runner as claude_runner
            self.runner = claude_runner
        return self.runner

    def disabled(self, doc: dict | None = None) -> frozenset:
        return gate.disabled_routes(self._doc() if doc is None else doc, self.environ)

    @staticmethod
    def unavailable() -> frozenset:
        """이 빌드에 인증 어댑터가 없는 Route(Gate 의 입력)."""
        return frozenset(r.id for r in routes.ROUTES if routes.adapter_missing(r.id))

    def route_status(self, route_id: str) -> RouteStatus:
        """보기와 Gate 에 쓰는 상태. 어댑터가 없으면 unavailable(adapter_missing), 아니면 캐시 값."""
        if routes.adapter_missing(route_id):
            return RouteStatus("unavailable", reason=errors.ADAPTER_MISSING, message=adapter_missing_message(route_id))
        return self.status.get(route_id)

    def _refuse_unavailable(self, route_id: str) -> None:
        if routes.adapter_missing(route_id):
            raise ConnectError(409, errors.ADAPTER_MISSING)

    def tool_host_factory(self, servers):
        """도구 호스트(36e 6.3 runtime ─▶ tool_host). 실행기는 tool_host 를 import 하지 않고 이 훅으로 받는다(B3b)."""
        import wask.tool_host as th
        build = getattr(th, "build", None)
        if build is None:
            raise NotImplementedError
        return build(servers, spawn=self.ctx.spawn)

    def cache_id(self, route: Route) -> str:
        """답 캐시 경로 id. claude.cli 는 실행기 id 그대로, 새 경로는 ROUTE_SIG_FILES 해시 8자를 붙인다(서비스 수명 동안 고정)."""
        names = routes.ROUTE_SIG_FILES.get(route.id)
        if not names:
            return route.cache_id
        variant = routes.sig_variant(route.id)
        key = (route.id, variant)
        if key not in self._sig:
            self._sig[key] = _sig8(names, self.src_dir, variant)
        return f"{route.cache_id}.{self._sig[key]}"

    def auth(self, route_id: str) -> BaseAuth:
        """Route 의 인증 공급자(한 번 만들어 둔다). 모듈이 아직 없으면 BaseAuth(상태 unknown, 로그인은 not_implemented)."""
        with self._auth_lock:
            a = self._auth.get(route_id)
            if a is None:
                r = routes.get(route_id)
                cls = _load(r.auth_impl) if r is not None else None
                if not (isinstance(cls, type) and issubclass(cls, BaseAuth)):
                    cls = BaseAuth
                a = cls(self.ctx)
                if not a.route_id:
                    a.route_id = route_id
                self._auth[route_id] = a
            return a

    def _model_for(self, route: Route, doc: dict):
        """고른 모델 단계(기억된 값, 없으면 기본 단계). 고정 표 Route(claude.oauth)는 모델 id. 구체 모델은 `_resolution` 이 푼다."""
        sel = selection.current(doc)
        if route.id in sel["models"]:
            return sel["models"][route.id]
        return models.default_model(route.id)

    def _effort_for(self, route: Route, doc: dict) -> str:
        """고른 추론 깊이(기억된 값, 없으면 default). 그 Route 가 지원하지 않는 값이면 default."""
        e = selection.effort_for(doc, route.id)
        return e if models.valid_effort(route.id, e) else model_tiers.EFFORT_DEFAULT

    def _resolve_pair(self, route_id: str, tier, effort=model_tiers.EFFORT_DEFAULT) -> tuple:
        """(모델 해석, 깊이 해석). 기다리지 않는다: 지금 있는 목록으로 풀고, 없으면 모델 인자 없음(깊이는 덮어쓰지 않음), 모델이 필수인 Route 는 unresolved.
        기본 단계의 서비스 `--model` 은 규칙 표가 정한다. 어댑터가 없는 Route 는 목록을 부르지 않고 unresolved 로 둔다(자격 증명이 없다)."""
        rule = model_tiers.RULES.get(route_id)
        miss = model_tiers.SRC_UNRESOLVED if rule is not None and rule.requires_model else model_tiers.SRC_FALLBACK
        none_eff = model_tiers.EffortResolution(None, "default" if effort == model_tiers.EFFORT_DEFAULT else model_tiers.SRC_FALLBACK)
        if rule is None:
            return model_tiers.Resolution(None, None, miss), none_eff
        if rule.requires_model and routes.adapter_missing(route_id):
            return model_tiers.Resolution(None, None, miss), none_eff
        sd = self.defaults.model if rule.service_default else None
        try:
            return self.model_dir.resolve_pair(route_id, tier, effort, sd)
        except Exception:            # 해석 실패가 질의를 막지 않는다(모델이 필수인 Route 만 질의를 거부한다)
            return model_tiers.Resolution(None, None, miss, True), none_eff

    def _resolution(self, route_id: str, tier, effort=model_tiers.EFFORT_DEFAULT) -> model_tiers.Resolution:
        """단계(와 깊이) → 실행할 모델 해석."""
        return self._resolve_pair(route_id, tier, effort)[0]

    def _effort_resolution(self, route_id: str, tier, effort) -> model_tiers.EffortResolution:
        return self._resolve_pair(route_id, tier, effort)[1]

    @staticmethod
    def _exec_effort(route_id: str, er: model_tiers.EffortResolution):
        """실행기에 인자로 넘길 깊이(`model_tiers.exec_effort`)."""
        return model_tiers.exec_effort(route_id, er)

    def _unresolved(self, route_id: str, rs: model_tiers.Resolution) -> bool:
        """모델 인자가 필수인 Route(claude.oauth)인데 단계를 모델로 풀지 못했다."""
        rule = model_tiers.RULES.get(route_id)
        return rule is not None and rule.requires_model and rs.model is None

    def _sig_model(self, route_id: str, model, effort=None):
        """답 캐시 서명의 모델 자리. 해석한 모델 id(모델이 갱신되면 바뀐다). 목록형 Route 에서 해석하지 못했거나 기본이면 `~default`(단계 이름이 아니다).
        깊이를 실제로 건 질의(`effort`: default 가 아닌 걸린 값)는 뒤에 `+<깊이>` 를 덧붙인다. 깊이가 default 면 이전 서명 그대로다."""
        base = SIG_NO_MODEL if model is None and model_tiers.is_listing(route_id) else model
        return f"{base}+{effort}" if effort and base is not None else base

    def _list_models(self, route_id: str, args: tuple):
        """목록형 Route 의 목록을 받아 출력 문자열을 돌려준다(실패는 None). CLI 형은 읽기 전용 목록 명령을 실행하고 API 형(claude.oauth)은 인증 공급자의 `list_models` 를 부른다. 찾기·자식 환경(인증 변수 제거)·Job Object 는 그 Route 의 인증 공급자가
        가진 locator·spawner 를 그대로 쓴다(질의 경로와 같은 규칙: `.cmd` 설치 거부, 명령줄 상한). 모델 호출도 로그인도 없다."""
        if routes.adapter_missing(route_id):
            return None
        a = self.auth(route_id)
        if model_tiers.RULES[route_id].fetch == "api":     # HTTP 목록: 자격 증명을 가진 인증 공급자가 요청하고 응답 본문만 돌려준다(토큰은 이 모듈에 오지 않는다)
            try:
                out = a.list_models(model_directory.LIST_TIMEOUT_S)
            except Exception:
                return None
            return out if isinstance(out, str) else None
        loc, sp = getattr(a, "locator", None), getattr(a, "spawner", None)
        if loc is None or sp is None:
            return None
        located = loc.find()
        if located is None or not located.query_ok:
            return None
        import subprocess
        from wask.connect import jobobj
        try:
            res = sp.run([*located.argv, *args], capture_output=True, timeout=model_directory.LIST_TIMEOUT_S, stdin=subprocess.DEVNULL,
                         text=True, encoding="utf-8", errors="replace", creationflags=jobobj.CREATE_NO_WINDOW)
        except Exception:        # 시간 초과·실행 거부·OS 오류: 목록을 받지 못했다
            return None
        out = getattr(res, "stdout", None)
        return out if getattr(res, "returncode", 1) == 0 and isinstance(out, str) else None

    # ---------- 질의 경로 ----------
    def resolve(self, route: str | None = None, model=_UNSET, effort=_UNSET) -> Resolved:
        """route·model 을 지정하지 않으면 활성 선택(없으면 claude.cli). model 은 모델 **단계**다(claude.cli 는 예전 별칭 haiku·sonnet·opus 도 받아 단계로 옮긴다).
        지정한 Route 가 없으면 ConnectError(404 unknown_route), 지정한 모델이나 깊이(`effort`: 없으면 기억된 값)가 선택지 밖이면 ConnectError(422 invalid, `field`). 단계(와 깊이)는
        `_resolve_pair` 로 구체 모델과 실행 깊이가 되어 `Resolved.model`·서명·실행기에 들어간다. 추론 전 Gate 실패는 예외가 아니라 Resolved.gate 와 거부 ask 함수다."""
        doc = self._doc()
        rid = route if route is not None else (selection.current(doc)["route"] or routes.DEFAULT_ROUTE)
        r = routes.get(rid)
        if r is None:
            raise ConnectError(404, "unknown_route")
        if model is _UNSET:
            tier = self._model_for(r, doc)
        else:
            tier = models.canonical(r.id, model)
            if not models.valid_model(r.id, tier):
                raise ConnectError(422, "invalid", field="model")
        if effort is _UNSET or effort is None:
            eff = self._effort_for(r, doc)
        elif models.valid_effort(r.id, effort):
            eff = effort
        else:
            raise ConnectError(422, "invalid", field="effort")
        rs, er = self._resolve_pair(r.id, tier, eff)
        m = rs.model
        ex_eff = self._exec_effort(r.id, er)
        g = self._infer_gate(r, doc, rs)
        if g.passed and route is None and not routes.selectable(r):    # 활성 선택인데 매니페스트가 활성 경로 선택을 막은 Route
            g = GateResult(False, errors.POLICY_BLOCKED, {"cause": "not_eligible"})
        sig_m = self._sig_model(r.id, m, er.value if er.source not in ("default", model_tiers.SRC_FALLBACK) else None)
        if self.fake_ask is not None:
            cr, fn = self.cache_route_fn(FAKE_CACHE_ID, sig_m), self.fake_ask
        else:
            cr = self.cache_route_fn(self.cache_id(r), sig_m)
            fn = self._ask_fn(r, m, ex_eff) if ex_eff is not None else self._ask_fn(r, m)       # 깊이를 건 질의만 인자가 늘어난다(호출 모양 유지)
        if not g.passed:
            fn = _refuse(g.reason)
        return Resolved(route=r, model=m, cache_route=cr, ask_fn=fn, gate=g,
                        tier=tier if model_tiers.tiered(r.id) else None, resolution=rs.view(),
                        effort=eff if model_tiers.tiered(r.id) else None, effort_resolution=er.view())

    def _infer_gate(self, r: Route, doc: dict, rs: model_tiers.Resolution | None = None) -> GateResult:
        """매 추론 전 Gate(2.4). `resolve` 와 `readiness` 가 같은 계산을 쓴다(selectable 은 보지 않는다, A-17).
        모델 인자가 필수인 Route(claude.oauth)는 나머지 검사를 통과한 뒤 단계를 모델로 풀었는지도 본다(`model_unresolved`)."""
        g = gate.check_infer(r.id, doc, self.disabled(doc), self.status.get(r.id), self.unavailable())
        rule = model_tiers.RULES.get(r.id)
        if g.passed and rule is not None and rule.requires_model:
            if rs is None:
                rs = self._resolution(r.id, self._model_for(r, doc), self._effort_for(r, doc))
            if self._unresolved(r.id, rs):
                return GateResult(False, errors.MODEL_UNRESOLVED)
        return g

    def readiness(self) -> dict:
        """playground 입구가 읽는 준비 상태(36f 2.9). 캐시만 읽는다(서브프로세스 없음).
        `ready`·`setup` 은 `GET /api/providers` 의 같은 이름과 같은 계산(`_setup`)이고, `routes[]` 는 경로를 지정한 질의가 지금 지날 매 추론 전 Gate 의 결과다
        (`ready` 는 통과 여부, `reason` 은 실패 코드). 활성 선택의 추가 검사(`selectable`)는 지정 질의에 적용되지 않으므로 넣지 않는다."""
        doc = self._doc()
        setup = self._setup(doc, selection.current(doc)["route"])
        rows = []
        for r in routes.listed_routes():
            g = self._infer_gate(r, doc)
            rows.append({"id": r.id, "label": r.label, "ready": g.passed, "reason": infer_code(g), "web": route_web(r)})
        return {"ready": not setup["needed"], "setup": setup, "routes": rows}

    def snapshot(self) -> Resolved:
        """질의 접수 때의 활성 선택(선택이 없으면 claude.cli 와 --model). 스냅샷을 만들다 예외가 나면 그 질의를 실행하지 않는다
        (다른 경로로 조용히 보내지 않는다. 실패는 캐시하지 않으므로 서명 값은 의미가 없다)."""
        try:
            return self.resolve()
        except Exception:
            r = routes.get(routes.DEFAULT_ROUTE)
            m = self.defaults.model
            return Resolved(r, m, self.cache_route_fn(r.cache_id, m), _refuse(errors.POLICY_BLOCKED),
                            GateResult(False, errors.POLICY_BLOCKED, {"cause": "snapshot_error"}))

    def _ask_fn(self, route: Route, model, effort=None) -> Callable:
        if route.id == CLAUDE_CLI:
            return self.claude_cli_ask(model) if effort is None else self.claude_cli_ask(model, effort)
        return self._executor_ask(route, model, effort)

    def spawn_kw(self) -> dict:
        """claude_runner.ask 의 popen·runner 주입(B2 가 자식 환경·Job Object 래퍼를 넘긴다). 비어 있으면 현행 그대로."""
        sp = self.ctx.spawn
        kw = dict(sp.runner_kw()) if sp is not None and hasattr(sp, "runner_kw") else {}
        if "popen" in kw and self.usage.enabled:      # claude 의 rate_limit_event 줄만 읽는 중계(원래 줄은 그대로 흐른다)
            from wask import usage_sources
            kw["popen"] = usage_sources.wrap_popen(kw["popen"], lambda ws, extra=None: self.usage.feed_event(CLAUDE_CLI, ws, extra))
        return kw

    def claude_cli_ask(self, model, effort=None) -> Callable:
        """claude.cli: 서비스가 쓰던 claude_runner.ask 호출 그대로(인자·순서 같음). 추론 깊이(`effort`)가 있을 때만 `effort=` 가 더해진다(스트리밍 경로로 간다)."""
        cr = self._runner()
        runner_kw = set(inspect.signature(cr.ask).parameters)
        d = self.defaults
        spawn = self.spawn_kw()

        def ask_fn(q, on_event=None, state_mcp=None, game_mcp=None, tier="deep", proc_holder=None, timeout=None,
                   local_mcp=None, wowdb=True, wiki_mcp=None, evidence=None, on_lines=None):
            held = self._limit_refusal(CLAUDE_CLI, model)
            if held is not None:                 # 한도 차단 중: 부르지 않고 같은 안내로 끝낸다
                return self._note_result(CLAUDE_CLI, held, model)
            if on_event is None and (proc_holder is not None or tier == "deep"):
                # 스트리밍 경로여야 Popen 을 넘겨받아 kill 할 수 있고, wowdb 호출 기록(서킷 브레이커 근거)이 남는다
                on_event = lambda _ev: None  # noqa: E731
            extra = dict(spawn)
            seen: list = []                      # 이 질의의 한도 신호(rate_limit_event rejected, result 오류 문구). 실행기·러너는 고치지 않고 줄 중계기가 읽는다
            if "popen" in extra:
                from wask import usage_sources
                extra["popen"] = usage_sources.wrap_popen(extra["popen"], None, on_limit=seen.append)
            if on_lines is not None and "on_lines" in runner_kw:   # 답 줄 먼저 쓰기(러너 스트림 스레드에서 1회)
                extra["on_lines"] = on_lines
            if evidence is not None:  # salvage(계약 25.2): 러너가 받는 이름으로 증거 요약 전달
                for name in ("evidence", "evidence_digest", "digest"):
                    if name in runner_kw:
                        extra[name] = evidence
                        break
            if effort is not None and "effort" in runner_kw:
                extra["effort"] = effort
            res = cr.ask(q, model=model, budget=d.budget, timeout=int(timeout or d.timeout),
                         on_event=on_event, state_mcp=state_mcp, game_mcp=game_mcp, tier=tier,
                         proc_holder=proc_holder, local_mcp=local_mcp, wowdb=wowdb, wiki_mcp=wiki_mcp,
                         **extra)
            refusal = self._take_refusal(res)
            if refusal:          # 프로세스를 만들지 않고 거부한 구체 사유(B2 spawn). 재확인은 하지 않는다
                res["error_kind"] = refusal
                return self._note_result(CLAUDE_CLI, res, model)
            lim = claude_limit(seen)
            if lim is not None and isinstance(res, dict) and not res.get("ok"):     # 실패한 질의에서만(추가 사용량이 켜져 있으면 rejected 뒤에도 성공할 수 있다)
                res["limit"] = lim.view()
                return self._note_result(CLAUDE_CLI, res, model)
            return self._note_result(CLAUDE_CLI, tag_error(self._recheck_after_failure(CLAUDE_CLI, res)), model)
        return ask_fn

    def _take_refusal(self, res) -> str | None:
        """실패 결과이고 spawn 이 실행을 거부했다면 그 사유(cli_missing | cli_unsupported_install | cmdline_too_long). 한 번 읽으면 지워진다."""
        if not isinstance(res, dict) or res.get("ok"):
            return None
        take = getattr(self.ctx.spawn, "take_refusal", None)
        try:
            kind = take() if take is not None else None
        except Exception:
            return None
        return kind if kind in errors.QUERY_KINDS else None

    def _recheck_after_failure(self, route_id: str, res):
        """실패 뒤 상태 재확인(36e 2.3). 인증 공급자가 should_recheck·classify_failure 를 가질 때만(B2). 상태 확인은 Route 당 10초 1회."""
        if not isinstance(res, dict) or res.get("ok"):
            return res
        a = self.auth(route_id)
        should, classify = getattr(a, "should_recheck", None), getattr(a, "classify_failure", None)
        if should is None or classify is None:
            return res
        try:
            if should(res):
                st = self.status.check(route_id, a)
                res.update(classify(res, st) or {})
        except Exception:
            pass
        return res

    def codex_rate_limit_sink(self) -> Callable:
        """codex app-server 의 `account/rateLimits/updated` 알림(params)을 사용량 창으로 바꿔 사용량 저장소에 넣는 함수(docs/36h, 실행기에 주입한다)."""
        def sink(params):
            if not self.usage.enabled or not isinstance(params, dict):
                return
            from wask import usage_sources
            ws = usage_sources.parse_codex_rate_limits({"rateLimits": params.get("rateLimits")})
            if ws:
                self.usage.feed_event("codex.cli", ws)
        return sink

    def build_executor(self, route: Route, model, proc_holder=None, effort=None):
        """Route 의 실행기. 클래스가 `for_runtime(rt, *, route, model, proc_holder)` 를 가져야 한다(B3b·B5·B6 가 채운다). 깊이를 실행 인자로 거는 실행기(`effort` 를
        받는 `for_runtime`)에만 `effort=` 를 넘긴다(깊이가 없으면 호출 모양은 그대로). 아직 없거나 준비되지 않았으면 None."""
        cls = _load(routes.executor_impl(route))      # codex.cli 는 전송(exec | appserver)에 따라 실행기가 다르다
        make = getattr(cls, "for_runtime", None)
        if make is None:
            return None
        kw = {"effort": effort} if effort is not None and "effort" in inspect.signature(make).parameters else {}
        try:
            return make(self, route=route, model=model, proc_holder=proc_holder, **kw)
        except NotImplementedError:
            return None

    def _executor_ask(self, route: Route, model, effort=None) -> Callable:
        """claude.cli 가 아닌 경로: 실행기를 주입해 claude_runner.ask 를 늘 스트리밍 경로로 부른다(하네스는 하나, 결정 5)."""
        cr = self._runner()
        runner_kw = set(inspect.signature(cr.ask).parameters)
        d = self.defaults

        def ask_fn(q, on_event=None, state_mcp=None, game_mcp=None, tier="deep", proc_holder=None, timeout=None,
                   local_mcp=None, wowdb=True, wiki_mcp=None, evidence=None, on_lines=None):
            held = self._limit_refusal(route.id, model)
            if held is not None:                 # 한도 차단 중: 실행기를 만들지 않고 같은 안내로 끝낸다
                return self._note_result(route.id, held, model)
            if "executor" not in runner_kw:
                return {"ok": False, "error": errors.UNSUPPORTED_CAPABILITY, "error_kind": errors.UNSUPPORTED_CAPABILITY}
            ex = self.build_executor(route, model, proc_holder, effort) if effort is not None else self.build_executor(route, model, proc_holder)
            if ex is None:
                return {"ok": False, "error": errors.UNSUPPORTED_CAPABILITY, "error_kind": errors.UNSUPPORTED_CAPABILITY}
            extra = {}
            if on_lines is not None:
                extra["on_lines"] = on_lines
            if evidence is not None:
                extra["evidence"] = evidence
            res = cr.ask(q, model=model, budget=d.budget, timeout=int(timeout or d.timeout),
                         on_event=on_event or (lambda _ev: None), state_mcp=state_mcp, game_mcp=game_mcp,
                         tier=tier, proc_holder=proc_holder, local_mcp=local_mcp, wowdb=wowdb, wiki_mcp=wiki_mcp,
                         executor=ex, **extra)
            return self._note_result(route.id, tag_error(res), model)
        return ask_fn

    def _family(self, route_id: str, model) -> str | None:
        from wask import usage as _usage
        try:
            return _usage.model_family(model, route_id)
        except Exception:
            return None

    def _limit_family(self, route_id: str, lim):
        """모델 계열을 모를 때(agy 기본 모델): 한도의 리셋 시각과 맞는 사용량 창의 묶음(scope). 모르면 None(경로 전체를 막는다)."""
        from wask import usage as _usage
        try:
            e = self.usage.store.get(route_id) or {}
        except Exception:
            return None
        if not lim.resets_at:
            return None
        near = [w for w in e.get("windows") or [] if w.get("scope") and w.get("resets_at") and abs(w["resets_at"] - lim.resets_at) <= _usage.MATCH_RESET_S]
        scopes = {w["scope"] for w in near}
        return scopes.pop() if len(scopes) == 1 else None

    def _limit_refusal(self, route_id: str, model):
        """한도 차단 중이면 부르지 않고 돌려줄 결과(`limit.held` 참), 아니면 None. 차단 뒤에 받은 사용량 조회 값이 한도 아님을 보이면 풀고 None."""
        fam = self._family(route_id, model)
        held = self.limit_hold.get(route_id, fam)
        if held is None:
            return None
        try:
            from wask import usage as _usage
            v = self.usage.view(route_id)
            if v.get("state") == "ok" and self.limit_hold.release_if_recovered(route_id, fam, v.get("as_of"), _usage.at_limit(v)):
                self._clear_limit_status(route_id)
                return None
        except Exception:
            pass
        return {"ok": False, "error": errors.RATE_LIMITED, "error_kind": errors.RATE_LIMITED, "limit": {**held[0].view(), "held": True}}

    def _clear_limit_status(self, route_id: str) -> None:
        """한도가 풀렸다(사용량 회복, 질의 성공): 경로 상태가 rate_limited 면 한도 전 상태로 되돌린다(모르면 unknown)."""
        st = self.status.get(route_id)
        if st.state == "rate_limited":
            prev = self._pre_limit.pop(route_id, "unknown")
            self.status.set(route_id, replace(st, state=prev, reason=None, message=None, resets_at=None, checked_at=self.clock()))

    def _note_result(self, route_id: str, res, model=None):
        """질의 결과를 경로 상태에 반영한다. 한도 신호(limit_hold.lift)면 결과에 `limit` 을 올리고, 사용 한도(quota_exhausted·rate_limited)는
        차단을 걸고 경로 상태를 rate_limited(사유·리셋 시각)로 둔다(Gate 는 막지 않는다). 서버 혼잡(overloaded)은 상태·차단을 바꾸지 않는다."""
        lim = limit_hold.lift(res)
        self.usage.note_result(route_id, res)
        held = isinstance(res, dict) and isinstance(res.get("limit"), dict) and bool(res["limit"].get("held"))
        if isinstance(res, dict) and res.get("ok"):          # 성공: 한도가 풀렸다(차단과 한도 상태를 지운다)
            self.limit_hold.clear(route_id)
            self._clear_limit_status(route_id)
        if lim is not None and not held and lim.reason != limit_hold.limits.OVERLOADED:
            self.limit_hold.note(route_id, self._family(route_id, model) or self._limit_family(route_id, lim), lim)
            now = self.clock()
            prev = self.status.get(route_id)
            if prev.state != "rate_limited":
                self._pre_limit[route_id] = prev.state if prev.state in ("logged_in", "expiring") else "unknown"
            self.status.set(route_id, RouteStatus("rate_limited", version=prev.version, expires_at=prev.expires_at,
                                                  checked_at=now, env_keys=prev.env_keys, notes=prev.notes, reason=lim.reason,
                                                  message=limit_hold.status_message(lim, now),
                                                  resets_at=lim.resets_at if lim.resets_at and lim.resets_at > now else None))
        return res

    # ---------- 상태 조회 ----------
    def _setup(self, doc: dict, active: str | None) -> dict:
        if active is None or routes.get(active) is None:
            return {"needed": True, "reason": "no_selection"}
        r = routes.get(active)
        if routes.adapter_missing(active):
            return {"needed": True, "reason": errors.ADAPTER_MISSING}
        if not routes.selectable(r):              # 손으로 고친 설정이 매니페스트상 고를 수 없는 경로를 가리킨다
            return {"needed": True, "reason": "not_eligible"}
        nk = notices.notice_key(r)
        if nk is not None and not notices.acked(doc, *nk):
            return {"needed": True, "reason": "notice_required"}
        st = self.status.get(active).state
        if active in self.disabled(doc):
            st = "policy_blocked" if st not in ("not_installed", "version_unsupported") else st
        for reason in _SETUP_STATES:
            if st == reason:
                return {"needed": True, "reason": reason}
        rule = model_tiers.RULES.get(active)
        if rule is not None and rule.requires_model and self._unresolved(active, self._resolution(active, self._model_for(r, doc), self._effort_for(r, doc))):
            return {"needed": True, "reason": errors.MODEL_UNRESOLVED}      # 고른 단계를 모델로 풀지 못했다(선택은 되지만 질의는 거부된다)
        return {"needed": False, "reason": None}

    @staticmethod
    def _selectable(r: Route, st: RouteStatus, disabled: frozenset, unavail: frozenset) -> bool:
        """카드의 `selectable`(화면 라디오와 같은 규칙, 36e 2.4): 매니페스트 허용, 어댑터 있음, 차단 스위치 밖, 연동 상태(`routes.LINKED_STATES`)."""
        return routes.selectable(r) and r.id not in unavail and r.id not in disabled and routes.linked(st.state)

    def providers_view(self) -> dict:
        """`GET /api/providers` 응답. 캐시만 읽는다(서브프로세스를 띄우지 않는다)."""
        doc = self._doc()
        sel = selection.current(doc)
        active = sel["route"]
        disabled = self.disabled(doc)
        unavail = self.unavailable()
        out = []
        for r in routes.listed_routes():
            st = self.route_status(r.id)
            m = self._model_for(r, doc)
            eff = self._effort_for(r, doc)
            g = gate.check_select(r.id, m, doc, disabled, unavail)
            nk = notices.notice_key(r)
            a = self.auth(r.id)
            try:
                busy = bool(a.in_progress())
            except Exception:
                busy = False
            out.append({
                "id": r.id, "provider": r.provider, "label": r.label, "auth": r.auth, "policy": r.policy,
                "selectable": self._selectable(r, st, disabled, unavail), "badges": routes.badges(r, r.id == active),
                "status": st.view(), "gate": g.view() if g.reason != "notice_required" else {"passed": True, "reason": None},
                "models": models.view(r.id, lambda rid, tier, _e=eff: self._resolve_pair(rid, tier, _e)), "model": m,
                "efforts": models.effort_view(r.id, lambda rid, e, _t=m: self._effort_resolution(rid, _t, e)), "effort": eff,
                "login": {"kind": routes.login_kind(r), "in_progress": busy or st.state == "logging_in"},
                "notice": None if nk is None else {"group": nk[0], "key": nk[1], "version": notices.current(*nk)["version"],
                                                   "acked": notices.acked(doc, *nk)},
            })
        setup = self._setup(doc, active)
        return {"schema": 1, "rev": doc.get("rev", 0),
                "selection": {"route": active, "model": self._model_for(routes.get(active), doc) if routes.get(active) else None,
                              "effort": self._effort_for(routes.get(active), doc) if routes.get(active) else None},
                "ready": not setup["needed"], "setup": setup, "routes": out, "notices": notices.view(),
                "tiers_ignored": bool(doc.get("tiers"))}

    def state_summary(self) -> dict:
        """`/api/state` 의 connect 요약."""
        try:
            doc = self._doc()
            active = selection.current(doc)["route"]
            setup = self._setup(doc, active)
            return {"route": active, "ready": not setup["needed"], "reason": setup["reason"], "rev": doc.get("rev", 0)}
        except Exception:
            return {"route": None, "ready": False, "reason": "unknown"}

    # ---------- 동작(API 가 부른다) ----------
    def check(self, route_id: str) -> RouteStatus:
        if routes.get(route_id) is None:
            raise ConnectError(404, "unknown_route")
        self._refuse_unavailable(route_id)
        self.limit_hold.clear(route_id)          # 사용자가 연결 확인을 눌렀다: 한도 차단을 풀고 다음 질의는 실제로 부른다
        st = self.status.check(route_id, self.auth(route_id), force=True)
        self._refresh_models(route_id)
        return st

    def start_background_checks(self) -> threading.Thread:
        """서비스 시작 때 상태 확인 한 번(모델 호출 없음, `auto_check=False` 공급자(agy)는 무료 읽기 `renew()`, A-21)."""
        def run():
            for r in routes.ROUTES:
                if routes.adapter_missing(r.id):
                    continue
                try:
                    a = self.auth(r.id)
                    if getattr(a, "auto_check", True):
                        self.status.check(r.id, a, force=True)
                    elif self.status.peek(r.id) is None:          # agy: 모델 호출 없는 무료 읽기로 연결을 되살린다(연결이 아니면 알 수 없음 그대로)
                        st = a.renew()
                        if st is not None:
                            self.status.set(r.id, st)
                except Exception:
                    pass
        t = threading.Thread(target=run, name="wask-connect-status", daemon=True)
        t.start()
        self.model_dir.start([r.id for r in routes.ROUTES if r.id not in self.disabled() and not routes.adapter_missing(r.id)])   # 모델 목록도 백그라운드로(질의를 막지 않는다)
        return t

    # ---------- 주기 상태 확인(36e 2.2) ----------
    def _refreshable(self, route_id: str, disabled: frozenset) -> bool:
        """주기·확인 전 갱신의 대상인가: 어댑터가 있고 사용자가 끄지 않은 경로."""
        return routes.get(route_id) is not None and not routes.adapter_missing(route_id) and route_id not in disabled

    def status_pending(self, route_id: str) -> bool:
        """카드의 `unknown` 이 아직 확인하지 못한 것인가(게임 `SEL` 이 "확인 중" 으로 알린다). 참이려면 ① 어댑터가 있고 끄지 않았고
        ② 캐시 값이 알 수 없음이고 ③ 확인한 적이 없거나 TTL 이 지났고 ④ 서비스가 스스로 확인할 경로다(`auto_check`, 또는 `renew()` 로 이어 두던 연결).
        방금 확인했는데 알 수 없음이 나온 경로는 확정이다(참이 아님): 그래야 어디도 로그인하지 않은 사용자가 안내를 영영 못 받는 일이 없다."""
        try:
            if self.fake_ask is not None or not self._refreshable(route_id, self.disabled()):
                return False
            st = self.status.get(route_id)
            if st.state != "unknown":
                return False
            if st.checked_at is not None and self.clock() - st.checked_at <= self.status.ttl:
                return False
            if getattr(self.auth(route_id), "auto_check", True):
                return True
            raw = self.status.peek(route_id)
            return raw is None or raw.state in PROBE_STATES
        except Exception:
            return False

    def refresh_statuses(self, pending_only: bool = False) -> list:
        """경로 상태를 한 번 다시 확인한다(모델 호출 없음). 확인한 경로 id 목록을 돌려준다. 한 번에 하나만 돈다(이미 돌고 있으면 빈 목록).
        대상: `_refreshable` 이고 로그인 진행 중이 아니며 한도 상태(`rate_limited`)가 아닌 경로. 방금(`KEEPER_SKIP_FRESH_S`) 확인한 연결은 건너뛴다.
        `auto_check` 공급자는 `status.check`(경로당 최소 간격 적용)로, 아닌 공급자(agy)는 이미 연결 확인돼 있던 경우만 `renew()` 로 이어 둔다.
        `check()`(사용자의 연결 확인)와 달리 한도 차단을 풀지 않고 모델 목록도 받지 않는다. pending_only 면 `status_pending` 인 경로만.
        끝나면 활성 경로의 사용량 갱신을 건다(`_kick_active_usage`)."""
        if self.fake_ask is not None or not self._refresh_lock.acquire(blocking=False):
            return []
        done: list = []
        try:
            disabled = self.disabled()
            for r in routes.ROUTES:
                rid = r.id
                try:
                    if not self._refreshable(rid, disabled):
                        continue
                    if pending_only and not self.status_pending(rid):
                        continue
                    cur = self.status.get(rid)
                    if cur.state in ("logging_in", "rate_limited"):
                        continue
                    a = self.auth(rid)
                    if a.in_progress():
                        continue
                    raw = self.status.peek(rid)
                    if cur.state != "unknown" and raw is not None and raw.checked_at is not None \
                            and self.clock() - raw.checked_at < KEEPER_SKIP_FRESH_S:
                        continue
                    if getattr(a, "auto_check", True):
                        self.status.check(rid, a)
                    elif raw is None or raw.state in PROBE_STATES:
                        st = a.renew()
                        if st is None:
                            if raw is None or raw.state == "unknown":     # 읽어 봤지만 연결이 아님: 확인한 것으로 적어 "확인 중"이 영영 남지 않게 한다
                                self.status.set(rid, RouteStatus("unknown", raw.version if raw else None, None, self.clock(), (), ()))
                            continue
                        self.status.set(rid, st)
                    else:
                        continue
                    done.append(rid)
                except Exception:
                    continue
        finally:
            self._refresh_lock.release()
        self._kick_active_usage()
        return done

    def _kick_active_usage(self) -> None:
        """상태가 복구되면(연결됨) 활성 경로의 사용량 갱신을 건다(명령형 codex·agy 만 해당, 이벤트형 claude 는 아무 일도 없다).
        최소 간격(`COMMAND_GAP_S`)·준비 판정·실패 쉼은 `UsageHub.refresh_async` 가 지킨다. 그래서 첫 질문이 끝난 레코드부터 사용량이 채워져 있다."""
        try:
            if self.usage.enabled:
                self.usage.refresh_async(selection.current(self._doc())["route"] or routes.DEFAULT_ROUTE)
        except Exception:
            pass

    def start_status_keeper(self, stop: threading.Event | None = None, interval: float | None = None) -> threading.Thread:
        """서비스가 도는 동안 `interval`(기본 `KEEPER_INTERVAL_S`)마다 `refresh_statuses` 를 부르는 데몬 스레드. `stop` 이 세워지면 끝난다.
        서비스 시작 때의 한 번(`start_background_checks`)은 따로 있고 이 스레드는 한 간격을 기다린 뒤 시작한다."""
        stop = stop if stop is not None else threading.Event()
        every = KEEPER_INTERVAL_S if interval is None else interval

        def run():
            while not stop.wait(every):
                try:
                    self.refresh_statuses()
                except Exception:
                    pass
        t = threading.Thread(target=run, name="wask-connect-status-keeper", daemon=True)
        t.stop_event = stop
        t.start()
        return t

    def kick_pending(self) -> threading.Thread | None:
        """확인 전인 경로가 있으면 백그라운드로 그 경로만 한 번 확인한다(기다리지 않는다, 단일 비행, 경로당 최소 간격 적용).
        게임 `SEL get` 이 확인 전 경로를 보았을 때 부른다. 없으면 스레드를 만들지 않는다."""
        try:
            disabled = self.disabled()
            if not any(self._refreshable(r.id, disabled) and self.status_pending(r.id) for r in routes.ROUTES):
                return None
        except Exception:
            return None
        t = threading.Thread(target=self.refresh_statuses, kwargs={"pending_only": True}, name="wask-connect-status-kick", daemon=True)
        t.start()
        return t

    def _refresh_models(self, route_id: str, only_if_missing: bool = False) -> None:
        """사용자의 명시 동작(선택·연결 확인)에서만 목록을 동기로 한 번 받는다(최대 `LIST_TIMEOUT_S`). 실패해도 예외를 내지 않는다.
        only_if_missing 이면 아직 받은 목록이 없을 때만(선택은 이미 있는 목록을 다시 받지 않는다)."""
        if not model_tiers.is_listing(route_id) or routes.adapter_missing(route_id) or route_id in self.disabled():
            return
        try:
            if not only_if_missing or not self.model_dir.entries(route_id):
                self.model_dir.refresh(route_id)
        except Exception:
            pass

    def refresh_models_async(self, route_id: str) -> threading.Thread:
        """아직 받은 목록이 없을 때만 모델 목록을 데몬 스레드로 받는다(기다리지 않는다). 게임 쪽 선택(`select(refresh=False)`)의 뒤처리."""
        t = threading.Thread(target=self._refresh_models, args=(route_id, True), name="wask-select-models", daemon=True)
        t.start()
        return t

    def select(self, route_id, model, rev, effort=None, refresh: bool = True) -> dict:
        """선택을 쓰는 함수는 이것 하나다(A-30). 호출자는 HTTP 핸들러(`POST /api/providers/select`)와 게임 프레임 핸들러(`SEL set`, docs/36i).
        refresh=False 면 모델 목록을 동기로 받지 않는다(프레임 읽기 스레드가 기다리지 않게. 호출자가 `refresh_models_async` 로 따로 받는다)."""
        if self.settings is None:
            raise ConnectError(404, "unavailable")
        doc, changed = selection.apply(self.settings, route_id, model, rev, self.disabled(), self.unavailable(), effort)
        if refresh:
            self._refresh_models(route_id, only_if_missing=True)
        sel = selection.current(doc)
        return {"schema": 1, "selection": {"route": sel["route"], "model": sel["models"].get(sel["route"]),
                                           "effort": sel.get("efforts", {}).get(sel["route"], model_tiers.EFFORT_DEFAULT)},
                "rev": doc["rev"], "_changed": changed}

    def login(self, route_id: str, mode: str | None = None) -> dict:
        """로그인 시작. `mode` 는 공급자가 `login_modes` 로 밝힌 보조 방식만 받는다(gemini.agy 의 `code`: 승인 코드 붙여 넣기). 그 밖은 422 `invalid`."""
        r = routes.get(route_id)
        if r is None:
            raise ConnectError(404, "unknown_route")
        if mode is not None and mode not in getattr(self.auth(route_id), "login_modes", ()):
            raise ConnectError(422, "invalid")
        doc = self._doc()
        g = gate.check_login(route_id, doc, self.disabled(doc), self.status.get(route_id), self.unavailable())
        if not g.passed:
            raise ConnectError(409, g.reason, **({k: g.detail[k] for k in ("route", "group", "version")} if g.detail else {}))
        a = self.auth(route_id)
        if a.in_progress():
            raise ConnectError(409, "login_in_progress")
        out = a.login() if mode is None else a.login(mode=mode)
        if out.get("kind") == "terminal" and route_id not in NO_STATUS_COMMAND:
            # 상태 명령이 있는 Route 만: 상태 명령이 없는 Route 는 `logging_in` 을 둘 수도 풀 수도 없어 카드가 멈춘다
            self.status.set(route_id, RouteStatus("logging_in", checked_at=self.clock()))
            self.start_poll(route_id, done=lambda st: st.state not in ("logged_out", "unknown", "logging_in"))
        return out

    def start_poll(self, route_id: str, done) -> threading.Thread | None:
        """터미널에서 벤더 명령을 연 뒤 poll_s 간격으로 최대 poll_max_s 동안 상태 명령을 다시 돌린다(36e 5.5).
        done(상태)가 참이면 그 상태를 캐시에 두고 끝낸다. 끝까지 아니면 마지막으로 본 상태를 둔다. 상태 명령이 없는 Route 는 하지 않는다.
        같은 Route 의 새 폴링은 이전 폴링을 끝낸다. FE 는 /api/providers 를 다시 읽기만 하면 된다."""
        if route_id in NO_STATUS_COMMAND:
            return None
        with self._poll_lock:
            gen = self._poll_gen.get(route_id, 0) + 1
            self._poll_gen[route_id] = gen
        stop = threading.Event()

        def alive():
            with self._poll_lock:
                return self._poll_gen.get(route_id) == gen

        def run():
            a, last, waited = self.auth(route_id), None, 0.0
            while waited < self.poll_max_s and alive():
                stop.wait(self.poll_s)
                waited += self.poll_s
                if not alive():
                    return
                try:
                    st = a.status()
                except Exception:
                    continue
                last = st if st.checked_at is not None else replace(st, checked_at=self.clock())
                if done(last):
                    self.status.set(route_id, last)
                    return
            if last is not None and alive():
                self.status.set(route_id, last)
        t = threading.Thread(target=run, name=f"wask-connect-poll-{route_id}", daemon=True)
        t.start()
        return t

    def login_state(self, route_id: str, login_id: str) -> dict:
        if routes.get(route_id) is None:
            raise ConnectError(404, "unknown_route")
        st = self.auth(route_id).login_state(login_id)
        if st is None:
            raise ConnectError(404, "not_found")
        return st

    def login_code(self, route_id: str, login_id: str, code: str) -> dict:
        if routes.get(route_id) is None:
            raise ConnectError(404, "unknown_route")
        self._refuse_unavailable(route_id)
        return self.auth(route_id).login_code(login_id, code)

    def login_cancel(self, route_id: str, login_id: str) -> dict:
        if routes.get(route_id) is None:
            raise ConnectError(404, "unknown_route")
        self._refuse_unavailable(route_id)
        return self.auth(route_id).login_cancel(login_id)

    def logout(self, route_id: str) -> dict:
        if routes.get(route_id) is None:
            raise ConnectError(404, "unknown_route")
        self._refuse_unavailable(route_id)
        a = self.auth(route_id)
        try:
            out = a.logout()
        finally:          # 성공·실패 모두: 캐시를 비우고 바로 다시 확인한다(카드가 TTL 동안 logged_in 으로 남지 않게)
            self.status.invalidate(route_id)
            if route_id not in NO_STATUS_COMMAND:
                try:
                    self.status.check(route_id, a, force=True)
                except Exception:
                    pass
        if isinstance(out, dict) and out.get("kind") == "terminal":     # 로그아웃 명령은 터미널에서 끝난다
            self.start_poll(route_id, done=lambda st: st.state in ("logged_out", "not_installed", "expired"))
        return out

    def ack(self, route_id: str, group, version) -> dict:
        r = routes.get(route_id)
        if r is None:
            raise ConnectError(404, "unknown_route")
        if self.settings is None:
            raise ConnectError(404, "unavailable")
        nk = notices.notice_key(r)
        if nk is None or group != nk[0]:
            raise ConnectError(422, "invalid")
        cur = notices.current(*nk)
        if version != cur["version"]:
            raise ConnectError(422, "version_mismatch")
        doc = self.settings.set_ack(nk[0], nk[1], version)
        rec = doc["ack"][nk[0]][nk[1]]
        return {"schema": 1, "ack": {"group": nk[0], "key": nk[1], **rec}, "rev": doc["rev"]}
