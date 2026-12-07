"""설정 저장소 `settings.json`(docs/22 4.1~4.2). 표준 라이브러리만. 쓰기 주체는 서비스 프로세스 하나다.

- 문서는 JSON 객체 하나: `schema`(1), `rev`, `updated_at`, `default_provider`, `tiers`, `fallback`, `limits`, `ack`, `selection`.
  **비밀을 담지 않는다.** 값은 정규식과 닫힌 집합으로 걸러서 자유 문장이 들어올 자리가 없다.
- `rev` 는 저장마다 1 오른다. `put()` 은 받은 rev 가 현재와 다르면 `RevConflict` 로 거부한다(낙관적 동시성).
- 알 수 없는 최상위 키는 읽고 쓸 때 보존한다. `put()` 이 받은 문서의 알 수 없는 키는 저장된 값과 같아야 하고, 빠진 키는 저장된 값을 유지한다.
- `ack`(고지 동의 기록)와 `selection`(활성 경로·경로별 모델, docs/36e 2.6)은 `put()` 으로 바뀌지 않는다. 받은 값이 저장된 값과 다르면 거부한다.
  `ack` 는 `set_ack()`, `selection` 은 `update()`(선택 API 가 Gate 를 지난 뒤 부른다) 로만 바뀐다.
- `selection` 의 검증기는 서비스가 주입한다(`validators={"selection": 함수}`, 이 모듈은 연결 계층을 import 하지 않는다).
  파일에서 읽을 때는 모양만 본다(검증기가 없는 저장소도 같은 파일을 버리지 않는다). 모양이 틀리면 그 키만 기본값으로 둔다.
- 쓰기는 같은 폴더의 임시 파일에 쓰고 fsync 한 뒤 `os.replace` 로 놓는다(Windows 공유 위반은 짧게 다시 시도). 실패하면 메모리와 파일 모두 이전 값이다.
- 파일이 깨졌거나 이 코드가 모르는 스키마이면 `settings.json.bad`(있으면 `.bad.1`…)로 옮기고 기본값으로 시작한다. 덮어쓰지 않는다.

제공자·모델이 실제로 쓸 수 있는지, 고지 동의, 기본 제공자 자격(평가), CLI 옵션 고정은 이 모듈이 판단하지 않는다(제공자 계층의 일).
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
KNOWN_PROVIDERS = ("claude", "codex", "gemini")     # 제공자 레지스트리가 생기면 거기서 받는다
TIER_NAMES = ("deep", "salvage", "verify")
_MODEL = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$")
USD_MAX = 1_000_000
TOKENS_MAX = 10 ** 12
REPLACE_TRIES = 5
REPLACE_WAIT_S = 0.05
BAD_TRIES = 100
KNOWN_KEYS = ("schema", "rev", "updated_at", "default_provider", "tiers", "fallback", "limits", "ack", "selection")
_ACK_GROUPS = ("notice", "transfer")
_ACK_KEY = re.compile(r"^[a-z]+(\.[a-z]+)?$")
_ACK_VERSION = re.compile(r"^[A-Za-z0-9._-]{1,32}$")


class SettingsError(Exception):
    pass


class RevConflict(SettingsError):
    def __init__(self, current: int):
        super().__init__("rev_conflict")
        self.current = current


class Invalid(SettingsError):
    def __init__(self, field: str, reason: str):
        super().__init__(f"{field}: {reason}")
        self.field = field
        self.reason = reason


class SaveFailed(SettingsError):
    pass


def defaults() -> dict:
    return {"schema": SCHEMA, "rev": 0, "updated_at": 0, "default_provider": "claude", "tiers": {},
            "fallback": {"enabled": False, "provider": None}, "limits": {"daily_usd": None, "daily_tokens": None}, "ack": {},
            "selection": {"route": None, "models": {}}}


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _provider(v, field: str) -> str:
    if not isinstance(v, str) or v not in KNOWN_PROVIDERS:
        raise Invalid(field, "unknown_provider")
    return v


def _exact_keys(d, allowed, field: str) -> None:
    if not isinstance(d, dict):
        raise Invalid(field, "type")
    extra = set(d) - set(allowed)
    if extra:
        raise Invalid(field, "unknown_key")          # 받은 키 이름은 되돌려 주지 않는다


def _tiers(v) -> dict:
    _exact_keys(v, TIER_NAMES, "tiers")
    out = {}
    for name, t in v.items():
        f = f"tiers.{name}"
        if not isinstance(t, dict):
            raise Invalid(f, "type")
        if set(t) == {"same_as_deep"} and name != "deep":
            if t["same_as_deep"] is not True:
                raise Invalid(f"{f}.same_as_deep", "value")
            out[name] = {"same_as_deep": True}
            continue
        _exact_keys(t, ("provider", "model"), f)
        if set(t) != {"provider", "model"}:
            raise Invalid(f, "missing_key")
        m = t["model"]
        if not isinstance(m, str) or not _MODEL.match(m):
            raise Invalid(f"{f}.model", "bad_model")
        out[name] = {"provider": _provider(t["provider"], f"{f}.provider"), "model": m}
    return out


def _fallback(v) -> dict:
    _exact_keys(v, ("enabled", "provider"), "fallback")
    if set(v) != {"enabled", "provider"}:
        raise Invalid("fallback", "missing_key")
    if v["enabled"] is not False:       # 켜면 다른 회사로 질의가 간다. 고지 동의 흐름이 생기기 전에는 켤 수 없다
        raise Invalid("fallback.enabled", "unsupported")
    prov = v["provider"]
    return {"enabled": False, "provider": None if prov is None else _provider(prov, "fallback.provider")}


def _limits(v) -> dict:
    _exact_keys(v, ("daily_usd", "daily_tokens"), "limits")
    if set(v) != {"daily_usd", "daily_tokens"}:
        raise Invalid("limits", "missing_key")
    usd, tok = v["daily_usd"], v["daily_tokens"]
    if usd is not None and (isinstance(usd, bool) or not isinstance(usd, (int, float)) or not (0 <= usd <= USD_MAX)):
        raise Invalid("limits.daily_usd", "range")
    if tok is not None and (not _is_int(tok) or not (0 <= tok <= TOKENS_MAX)):
        raise Invalid("limits.daily_tokens", "range")
    return {"daily_usd": usd, "daily_tokens": tok}


def _selection_shape(v) -> dict:
    """파일에서 읽은 selection 의 모양만 본다(값의 뜻은 검증기가 본다). 틀리면 기본값."""
    if isinstance(v, dict) and set(v) <= {"route", "models"} and (v.get("route") is None or isinstance(v.get("route"), str))             and isinstance(v.get("models", {}), dict) and all(isinstance(k, str) and (m is None or isinstance(m, str))
                                                                for k, m in v.get("models", {}).items()):
        return {"route": v.get("route"), "models": dict(v.get("models", {}))}
    return {"route": None, "models": {}}


def _validate_known(doc: dict, current: dict) -> dict:
    """알려진 키를 검사해 정규화한 새 문서(rev·updated_at 은 호출하는 쪽이 정한다). 빠진 알려진 키는 current 의 값."""
    new = {}
    if "schema" in doc and doc["schema"] != SCHEMA:
        raise Invalid("schema", "unsupported")
    dp = doc.get("default_provider", current["default_provider"])
    new["default_provider"] = _provider(dp, "default_provider")
    new["tiers"] = _tiers(doc["tiers"]) if "tiers" in doc else copy.deepcopy(current["tiers"])
    new["fallback"] = _fallback(doc["fallback"]) if "fallback" in doc else copy.deepcopy(current["fallback"])
    new["limits"] = _limits(doc["limits"]) if "limits" in doc else copy.deepcopy(current["limits"])
    if "ack" in doc and doc["ack"] != current["ack"]:
        raise Invalid("ack", "read_only")
    new["ack"] = copy.deepcopy(current["ack"])
    if "selection" in doc and doc["selection"] != current["selection"]:
        raise Invalid("selection", "read_only")
    new["selection"] = copy.deepcopy(current["selection"])
    return new


def _changed_keys(old: dict, new: dict) -> list:
    """바뀐 키의 이름(최상위, 한 단계 아래는 `tiers.deep` 꼴). 값은 담지 않는다."""
    out = []
    for k in ("default_provider", "tiers", "fallback", "limits", "selection"):
        a, b = old.get(k), new.get(k)
        if a == b:
            continue
        if isinstance(a, dict) and isinstance(b, dict):
            out += [f"{k}.{s}" for s in sorted(set(a) | set(b)) if a.get(s) != b.get(s)]
        else:
            out.append(k)
    return out


class SettingsStore:
    def __init__(self, path, clock=time.time, sleep=time.sleep, replace=os.replace, validators: dict | None = None):
        self.path = Path(path) if path is not None else None
        self.validators = dict(validators or {})       # 키 이름 → 정규화 함수(실패는 예외). 지금은 "selection" 만
        self.clock, self.sleep, self.replace = clock, sleep, replace
        self.lock = threading.Lock()
        self.bad_moved: Path | None = None
        self._doc = self._load()

    # ---------- 읽기 ----------
    def _load(self) -> dict:
        if self.path is None or not self.path.is_file():
            return defaults()
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict) or raw.get("schema") != SCHEMA or not _is_int(raw.get("rev")) or raw["rev"] < 0:
                raise ValueError("shape")
            base = defaults()
            known = _validate_known({k: raw[k] for k in KNOWN_KEYS if k in raw and k not in ("ack", "selection")}, base)
            known["selection"] = _selection_shape(raw.get("selection", base["selection"]))
            ack = raw.get("ack", {})
            if not isinstance(ack, dict):
                raise ValueError("ack")
            doc = {k: raw[k] for k in raw if k not in KNOWN_KEYS}       # 알 수 없는 키 보존
            doc.update(known, schema=SCHEMA, rev=raw["rev"], ack=ack,
                       updated_at=raw["updated_at"] if _is_int(raw.get("updated_at")) else 0)
            return doc
        except (OSError, ValueError, UnicodeDecodeError, SettingsError):
            self._move_bad()
            return defaults()

    def _move_bad(self) -> None:
        for i in range(BAD_TRIES):
            dst = self.path.with_name(self.path.name + (".bad" if i == 0 else f".bad.{i}"))
            if not dst.exists():
                try:
                    os.replace(self.path, dst)
                    self.bad_moved = dst
                except OSError:
                    pass
                return

    def snapshot(self) -> dict:
        with self.lock:
            return copy.deepcopy(self._doc)

    @property
    def rev(self) -> int:
        with self.lock:
            return self._doc["rev"]

    # ---------- 쓰기 ----------
    def put(self, body) -> tuple:
        """검사하고 저장한다. (새 문서, 바뀐 키 이름 목록). 거부는 RevConflict·Invalid, 쓰기 실패는 SaveFailed(상태는 그대로)."""
        if not isinstance(body, dict):
            raise Invalid("body", "type")
        with self.lock:
            cur = self._doc
            if not _is_int(body.get("rev")):
                raise Invalid("rev", "type")
            if body["rev"] != cur["rev"]:
                raise RevConflict(cur["rev"])
            unknown = {k: v for k, v in body.items() if k not in KNOWN_KEYS}
            for k, v in unknown.items():
                if cur.get(k) != v:
                    raise Invalid("body", "unknown_key")
            new = _validate_known(body, cur)
            doc = {k: copy.deepcopy(v) for k, v in cur.items() if k not in KNOWN_KEYS}
            doc.update(new, schema=SCHEMA, rev=cur["rev"] + 1, updated_at=int(self.clock()))
            changed = _changed_keys(cur, doc)
            self._write(doc)
            self._doc = doc
            return copy.deepcopy(doc), changed

    def update(self, rev, changes: dict) -> tuple:
        """선택 API 의 쓰기: `selection` 과 `default_provider` 를 한 번에 바꾼다. put() 과 같은 rev 충돌·검사를 지난다.
        selection 은 주입된 검증기로 검사한다(검증기가 없으면 거부). (새 문서, 바뀐 키 이름 목록)."""
        if not isinstance(changes, dict) or set(changes) - {"selection", "default_provider"}:
            raise Invalid("body", "unknown_key")
        with self.lock:
            cur = self._doc
            if not _is_int(rev):
                raise Invalid("rev", "type")
            if rev != cur["rev"]:
                raise RevConflict(cur["rev"])
            new = _validate_known({k: v for k, v in changes.items() if k != "selection"}, cur)
            if "selection" in changes:
                fn = self.validators.get("selection")
                if fn is None:
                    raise Invalid("selection", "read_only")
                try:
                    new["selection"] = fn(changes["selection"])
                except (ValueError, TypeError) as e:
                    raise Invalid("selection", "invalid") from e
            doc = {k: copy.deepcopy(v) for k, v in cur.items() if k not in KNOWN_KEYS}
            doc.update(new, schema=SCHEMA, rev=cur["rev"] + 1, updated_at=int(self.clock()))
            changed = _changed_keys(cur, doc)
            self._write(doc)
            self._doc = doc
            return copy.deepcopy(doc), changed

    def set_ack(self, group: str, key: str, version: str) -> dict:
        """고지 확인 기록 `ack.<group>.<key> = {version, at}` 을 한 번의 원자적 쓰기로 넣고 rev+1. 새 문서."""
        if group not in _ACK_GROUPS or not isinstance(key, str) or not _ACK_KEY.match(key):
            raise Invalid("ack", "key")
        if not isinstance(version, str) or not _ACK_VERSION.match(version):
            raise Invalid("ack", "version")
        with self.lock:
            cur = self._doc
            doc = copy.deepcopy(cur)
            ack = doc.setdefault("ack", {})
            if not isinstance(ack.get(group), dict):
                ack[group] = {}
            ack[group][key] = {"version": version, "at": int(self.clock())}
            doc.update(rev=cur["rev"] + 1, updated_at=int(self.clock()))
            self._write(doc)
            self._doc = doc
            return copy.deepcopy(doc)

    def _write(self, doc: dict) -> None:
        if self.path is None:
            return
        tmp = self.path.with_name(self.path.name + ".tmp")        # 쓰기 주체가 하나라 이름이 같다: 쓰다 죽어 남은 임시 파일은 다음 쓰기가 덮어쓴다
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(tmp, "w", encoding="utf-8", newline="\n") as f:
                json.dump(doc, f, ensure_ascii=False, indent=1)
                f.write("\n")
                f.flush()
                os.fsync(f.fileno())
            for attempt in range(REPLACE_TRIES):
                try:
                    self.replace(tmp, self.path)
                    return
                except PermissionError:
                    if attempt == REPLACE_TRIES - 1:
                        raise
                    self.sleep(REPLACE_WAIT_S)
        except OSError as e:
            raise SaveFailed("save") from e
        finally:
            try:
                tmp.unlink()
            except OSError:
                pass
