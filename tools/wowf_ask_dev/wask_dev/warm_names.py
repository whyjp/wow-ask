"""계약 52: 한국어 이름 워머를 서비스가 구동하는 수집기. 로컬 개발자 전용 디버그 모드이며 배포 기능이 아니다. 제품 패키지 `wask` 가 아니라 개발 패키지 `wask_dev` 에 있다.

개발 실행기(`python -X utf8 -m wask_dev serve`, docs/14 43절)로 띄운 서비스에서만 만들어지고 동작한다(실행기가 스위치다). 수집기를 `enabled=False` 로 만들면
CP 응답, NAMES·QS 처리, 요청 파일 감시, 상태·사이드카 쓰기가 모두 일어나지 않는다.
개발자가 서비스 쪽에 요청(`python -X utf8 -m wask_dev.warm_names --request items,spells,quests`)을 두면, 게임의 다음 CP 에 대한 응답으로
한국어 이름이 빈 아이템·주문·퀘스트 id 묶음(슬롯 레코드 status="collect", kind="warm_names", wk, ids)을 준다. 개발 애드온(dev/WowAskDevTools)이
클라이언트에 읽기를 요청해 기존 NAMES 프레임(`nc=<cid>`, `i|s|q<id>=이름`, `o2|o3|o4=<id,…>` 결과 코드)과 QS 프레임으로 결과를 보낸다.
게임 안 입력은 필요 없다. 프로토콜은 docs/11 52절이 원천이다.

- 받은 이름은 `data/db/collected/warm_names_ko.json`(서비스만 쓰는 사이드카, 출처 addon-api)에만 쌓는다. 로컬 DB 는 읽기 전용으로만 연다.
  DB 반영은 `build --cache-names`(docs/39)가 이 파일을 읽어 한다. 학습 NAMES 경로(`names_ko.json`)에는 넣지 않는다.
- 진행 상태는 `data/ask/collect/warm_state.json`(종류별 done·attempts·give_up, 진행 중인 요청), 상태 보기는 `warm_status.json`,
  요청 파일은 `warm_request.json` 이다. 로그에는 건수만 남기고 이름은 남기지 않는다(거부된 원문 표본은 상태 파일에만).
- 대상 id 순서의 원천은 이 모듈의 `rank()` 다(`tools/gen_warm_ids.py` 가 가져다 쓴다).
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import secrets
import sqlite3
import sys
import threading
import time
from pathlib import Path

import wask.wask_paths as wask_paths
import wask_dev.npc_names as npcn_mod
from wask.collect import write_json_atomic, _read_json, _int, CPID_RE

KIND = "warm_names"
KINDS = ("items", "spells", "quests")                      # 묶음을 이어서 주는 순서
LETTER = {"items": "i", "spells": "s", "quests": "q"}       # NAMES 이름 키 글자
NAME_KEY_RE = re.compile(r"^([isq])([0-9]{1,8})$")
ID_MAX = 99_999_999
BATCH_IDS = 500             # 애드온 상한과 같다. 레코드 약 4KB(슬롯 Data.lua 상한 24KB)
NAMES_PER_FRAME = 8
IDS_PER_FIELD = 40
MAX_TRIES = 3               # 코드 3(응답 없음)이 이만큼 되면 give_up
SAMPLES_KEEP = 10
SAMPLES_PER_DONE = 3
SAMPLE_MAX = 90
SEEN_CIDS = 64
WATCH_SEC = 2.0
SAVE_SEC = 5.0
STATUS_SEC = 1.0
HOLD_SEC = 300.0            # 애드온이 시작하지 못한 이유(off, locale, …)로 묶음을 끝내면 이만큼 쉰다(같은 묶음을 계속 보내지 않게)
SIDECAR_REL = Path("collected") / "warm_names_ko.json"
DONE_WHYS = ("done", "off", "locale", "bad", "busy", "kind", "limit", "pause_limit", "nosend", "error", "api")
HOLD_WHYS = frozenset({"off", "locale", "bad", "busy", "nosend", "error"})   # why=api 는 종류별로 건너뛴다(api_missing), why=kind 는 세션을 뺀다
WHY_TEXT = {"off": "워머가 꺼져 있거나 게임에서 로그아웃함(켜려면 /waskdev warm auto on)", "locale": "한국어 클라이언트가 아님", "bad": "묶음 형식 거부",
            "busy": "애드온이 다른 워머 묶음을 처리 중", "nosend": "애드온이 프레임을 보내지 못함", "error": "애드온 워머 루틴 오류",
            "api": "이 클라이언트에 그 종류의 요청·읽기 API 가 없음(그 종류는 다음 게임 세션까지 건너뜀)",
            "kind": "개발 애드온이 없는 세션(why=kind): 이 세션에는 더 보내지 않음"}
API_TOKENS = ("req", "ev", "rd")
REQUEST_HELP = ('warm_request.json 형식 오류 ({"action":"start"|"stop"|"reset", "kinds":["items","spells","quests"] 선택, '
                '"rate":1~4 선택})')

# 영어 이름이 내부·시험용으로 보이는 행(서버에도 한글 이름이 없을 가능성이 높다). 요청에서 뒤로 보낼 뿐 빼지는 않는다
INTERNAL = re.compile(
    r"^(monster\s*-|old|unused|test|zz|\[?ph\]?|dep|deprecated|npc equip|\d+\s*-|dnd|do not use|template|_)"
    r"|\b(test|unused|deprecated|obsolete|do not use|dnd|ph|old|qa)\b|\[ph\]|<nyi>|doodad_",
    re.I)
_TABLES = ("items", "spells", "quests", "objects")


def rank(name_en) -> int:
    """0 실제 이름처럼 보임, 1 내부·시험용처럼 보임, 2 영어 이름도 없음. 목록 앞쪽이 실제 이름 후보다. (id 순서의 단일 원천)"""
    n = (name_en or "").strip()
    if not n:
        return 2
    return 1 if INTERNAL.search(n) else 0


def collect_ids(conn, tables=KINDS) -> dict:
    """한글 이름이 빈 id(1..99,999,999). 실제 이름 후보 → 내부형 → 영어 없음 순, 같은 묶음 안에서는 id 순이다. 표 이름 → id 목록."""
    out = {}
    for t in tables:
        if t not in _TABLES:
            raise ValueError(f"알 수 없는 표: {t}")
        rows = conn.execute(f"SELECT id, name_en FROM {t} WHERE coalesce(name_ko,'') = ''").fetchall()
        ok = [(rank(r[1]), r[0]) for r in rows if isinstance(r[0], int) and not isinstance(r[0], bool) and 1 <= r[0] <= ID_MAX]
        out[t] = [i for _, i in sorted(ok)]
    return out


def read_targets(db_path, tables=KINDS) -> dict | None:
    """로컬 DB 를 읽기 전용으로 열어 collect_ids 를 돌린다. DB 가 없거나 읽지 못하면 None(대상 0 과 구분한다)."""
    if not (db_path and Path(db_path).is_file()):
        return None
    try:
        con = sqlite3.connect(f"file:{Path(db_path).resolve().as_posix()}?mode=ro", uri=True)
        try:
            return collect_ids(con, tables)
        finally:
            con.close()
    except sqlite3.Error:
        return None


# ---------------------------------------------------------------- 이름 검사기 (tools/wowf_db/client_cache.py check_name)
_LOAD_LOCK = threading.Lock()


def _load_client_cache():
    """tools/wowf_db/client_cache.py 를 sys.path 를 바꾸지 않고 읽는다. 그 파일의 `import client_wdb as CW` 는 이미 읽은 같은 사본
    (wask_dev.npc_names 의 `wowf_db_client_wdb`)으로 풀리고, 읽는 동안만 `client_wdb` 이름을 빌린다(끝나면 원래대로 돌려 같은 이름 모듈과 섞이지 않는다)."""
    name = "wowf_db_client_cache"
    with _LOAD_LOCK:
        if name in sys.modules:
            return sys.modules[name]
        cw = npcn_mod._load_client_wdb()
        spec = importlib.util.spec_from_file_location(name, wask_paths.wowf_db_dir() / "client_cache.py")
        mod = importlib.util.module_from_spec(spec)
        prev = sys.modules.get("client_wdb")
        sys.modules["client_wdb"] = cw
        sys.modules[name] = mod
        try:
            spec.loader.exec_module(mod)
        except BaseException:
            sys.modules.pop(name, None)
            raise
        finally:
            if prev is None:
                sys.modules.pop("client_wdb", None)
            else:
                sys.modules["client_wdb"] = prev
        return mod


CC = npcn_mod._LazyModule(_load_client_cache)      # tools/wowf_db 가 없는 환경에서도 이 모듈의 import 는 실패하면 안 된다


def check_name(kind: str, raw) -> tuple:
    """(정리한 이름, None) 또는 (None, 거부 이유). 규칙은 client_cache.check_name 과 같다(한글 음절 필요, 마크업·제어 문자·자리표시 거부,
    아이템·주문 80자, 퀘스트 100자)."""
    name = CC.check_name(kind, raw)
    if name is not None:
        return name, None
    st, t = CC.CW.clean_name(raw)
    if st in ("bad", "no_hangul"):
        return None, st
    if t in CC.CW.PLACEHOLDERS:
        return None, "placeholder"
    return None, CC.CW.addon_name_check(t, CC.NAME_MAX[kind])[0] or "internal"


def _clean_sample(s: str) -> str:
    return re.sub(r"[\x00-\x1f\x7f]", " ", str(s))[:SAMPLE_MAX]


def parse_request(obj) -> dict:
    """요청 파일(또는 명령줄)의 내용 → {"action", "kinds"(None 이면 세 종류 모두), "rate"(None 가능)}. 형식이 틀리면 ValueError."""
    if not isinstance(obj, dict) or obj.get("action") not in ("start", "stop", "reset"):
        raise ValueError("action")
    kinds = obj.get("kinds")
    if kinds is not None:
        if not (isinstance(kinds, list) and kinds and all(isinstance(x, str) and x in KINDS for x in kinds)):
            raise ValueError("kinds")
        kinds = [k for k in KINDS if k in kinds]
    rate = obj.get("rate")
    if rate is not None and not (isinstance(rate, int) and not isinstance(rate, bool) and 1 <= rate <= 4):
        raise ValueError("rate")
    return {"action": obj["action"], "kinds": kinds, "rate": rate}


def _now_iso(epoch: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(epoch))


class WarmCollector:
    def __init__(self, repo: "Path | str | wask_paths.Paths", channel=None, say=print, clock=time.time, mono=time.monotonic,
                 db_path: Path | None = None, enabled: bool = True):
        paths = repo if isinstance(repo, wask_paths.Paths) else wask_paths.Paths.dev(repo)
        if paths.collect_dir is None:
            raise ValueError("이 배치에서는 이름 워머를 쓰지 않는다(Paths.collect_dir 없음)")
        self.repo = paths.write_root
        self.channel, self.say, self.clock, self.mono = channel, say, clock, mono
        self.enabled = bool(enabled)    # False 면 모든 프레임·파일을 무시한다
        self.db_path = Path(db_path) if db_path else paths.db_path
        self.sidecar = self.db_path.parent / SIDECAR_REL
        d = paths.collect_dir
        self.request_path = d / "warm_request.json"
        self.state_path = d / "warm_state.json"
        self.status_path = d / "warm_status.json"
        self.lock = threading.RLock()
        self.sid: str | None = None
        self.unsupported_sid: str | None = None     # QS done why=kind 로 거부한 세션(개발 애드온이 없다). 그 세션에는 더 보내지 않는다
        self.hold_until = 0.0
        self.api_missing: set = set()               # QS done why=api 로 거부한 종류(그 종류의 요청·읽기 API 가 없다). 다음 HELLO·새 요청까지 건너뛴다
        self.active = False                         # 요청이 있고 아직 다 보내지 않음
        self.kinds: list = list(KINDS)
        self.rate: int | None = None
        self.queues: dict | None = None             # None: 아직 DB 에서 고르지 않음(재시작 뒤 첫 CP 에서 고른다)
        self.inflight: dict | None = None
        self.cids: list = []                        # 이 수집기가 낸 최근 cid(늦게 온 프레임을 다른 수집기에 넘기지 않기 위해)
        self.pending = {k: {} for k in KINDS}       # 사이드카에 아직 쓰지 않은 이름 {id: 이름}
        self.data = {k: {"done": {}, "attempts": {}, "give_up": set()} for k in KINDS}
        self.cnt = {k: self._zero() for k in KINDS}
        self.samples: list = []
        self._validator_error: str | None = None
        self._state_dirty = self._status_dirty = False
        ninf = float("-inf")
        self._last_watch = self._last_save = self._last_status = ninf
        self.st = {"state": "idle", "updated_at": None, "batches": 0, "last_batch": None, "api": None, "dropped": 0,
                   "frames_missing": 0, "last_error": None}
        if self.enabled:
            self._load_state()

    @staticmethod
    def _zero() -> dict:
        return {"total": 0, "sent": 0, "named": 0, "none": 0, "rejected": 0, "timeout": 0}

    # ---------- 상태 파일 ----------
    def _load_state(self) -> None:
        st = _read_json(self.state_path) if self.state_path.is_file() else None
        if not isinstance(st, dict):
            return
        for k in KINDS:
            sub = st.get(k)
            if not isinstance(sub, dict):
                continue
            d = self.data[k]
            done, att, give = sub.get("done"), sub.get("attempts"), sub.get("give_up")
            for i, c in (done.items() if isinstance(done, dict) else ()):
                if isinstance(i, str) and i.isdigit() and c in (1, 2, 4):
                    d["done"][int(i)] = c
            for i, n in (att.items() if isinstance(att, dict) else ()):
                if isinstance(i, str) and i.isdigit() and isinstance(n, int) and 0 < n < MAX_TRIES:
                    d["attempts"][int(i)] = n
            d["give_up"] = {i for i in give if isinstance(i, int) and not isinstance(i, bool)} if isinstance(give, list) else set()
        req = st.get("request")
        if isinstance(req, dict) and req.get("active") is True:       # 서비스를 다시 켜도 진행 중이던 요청은 이어 간다(남은 id 는 첫 CP 에서 다시 고른다)
            ks = [k for k in KINDS if k in (req.get("kinds") or [])]
            self.active, self.kinds = bool(ks), ks or list(KINDS)
            r = req.get("rate")
            self.rate = r if isinstance(r, int) and not isinstance(r, bool) and 1 <= r <= 4 else None
            if self.active:
                self.st["state"] = "queued"

    def _write_state(self) -> None:
        obj = {k: {"done": {str(i): c for i, c in sorted(self.data[k]["done"].items())},
                   "attempts": {str(i): n for i, n in sorted(self.data[k]["attempts"].items())},
                   "give_up": sorted(self.data[k]["give_up"])} for k in KINDS}
        obj["request"] = {"active": self.active, "kinds": list(self.kinds), "rate": self.rate}
        try:
            write_json_atomic(self.state_path, obj)
            self._state_dirty = False
        except OSError:
            self.st["last_error"] = "상태 파일 쓰기 실패"

    def _flush_sidecar(self) -> None:
        if not any(self.pending.values()):
            return
        side = {}
        if self.sidecar.is_file():
            side = _read_json(self.sidecar)
            if not isinstance(side, dict):      # 깨진 사이드카는 덮어쓰지 않는다. 이름은 보류하고 다음에 다시 시도한다
                self.st["last_error"] = "사이드카가 깨져 있어 쓰지 않음(이름 보류)"
                self.say("[워머] 오류: 사이드카를 읽지 못해 이름을 보류")
                return
        day = time.strftime("%Y-%m-%d", time.localtime(self.clock()))
        for k in KINDS:
            if self.pending[k]:
                tab = side.get(k) if isinstance(side.get(k), dict) else {}
                tab.update({str(i): {"name": n, "seen": day} for i, n in self.pending[k].items()})
                side[k] = dict(sorted(tab.items(), key=lambda kv: int(kv[0]) if kv[0].isdigit() else 0))
        meta = side.get("_meta") if isinstance(side.get("_meta"), dict) else {}
        side["_meta"] = {**meta, "source": "addon-api"}
        try:
            write_json_atomic(self.sidecar, side)
        except OSError as e:
            self.st["last_error"] = f"사이드카 쓰기 실패({type(e).__name__})"
            self.say(f"[워머] 오류: 사이드카 쓰기 실패 ({type(e).__name__}), 이름 보류")
            return
        n = 0
        for k in KINDS:                          # 사이드카에 쓴 뒤에야 done(코드 1)으로 센다(쓰기 전에 죽어도 다시 요청한다)
            for i in self.pending[k]:
                self.data[k]["done"][i] = 1
                self.data[k]["attempts"].pop(i, None)
                n += 1
            self.pending[k] = {}
        self._state_dirty = True
        self.say(f"[워머] 사이드카 반영: 이름 {n}개")

    def _flush(self) -> None:
        self._flush_sidecar()
        if self._state_dirty:
            self._write_state()
        self._status_dirty = True

    # ---------- 상태 보기 ----------
    def _set_error(self, msg: str) -> None:
        self.st["last_error"] = msg
        self.st["state"] = "error"

    def _status(self, samples: bool) -> dict:
        v = {"state": self.st["state"], "updated_at": _now_iso(self.clock()), "enabled": self.enabled}
        for k in KINDS:
            v[k] = {**self.cnt[k], "left": None if self.queues is None else len(self.queues[k]), "give_up": len(self.data[k]["give_up"])}
        v.update(batches=self.st["batches"], last_batch=self.st["last_batch"], api=self.st["api"], dropped=self.st["dropped"],
                 frames_missing=self.st["frames_missing"], session_supported=self.unsupported_sid is None, api_missing=sorted(self.api_missing),
                 last_error=self.st["last_error"])
        if samples:
            v["rejected_samples"] = list(self.samples)
        return v

    def status_view(self) -> dict:
        """GET /api/collect/status 의 warm. 거부된 원문 표본은 싣지 않는다(상태 파일에만)."""
        with self.lock:
            return self._status(False)

    def _write_status(self) -> None:
        try:
            write_json_atomic(self.status_path, self._status(True), indent=1)
        except OSError:
            pass
        self._status_dirty = False

    def tick(self, now: float | None = None) -> None:
        if not self.enabled:
            return
        now = self.mono() if now is None else now
        with self.lock:
            if now - self._last_watch >= WATCH_SEC:
                self._last_watch = now
                self._watch_request()
            if (any(self.pending.values()) or self._state_dirty) and now - self._last_save >= SAVE_SEC:
                self._last_save = now
                self._flush()
            if self._status_dirty and now - self._last_status >= STATUS_SEC:
                self._last_status = now
                self._write_status()

    def close(self) -> None:
        if not self.enabled:
            return
        with self.lock:
            self._flush()
            self._write_status()

    # ---------- 요청 ----------
    def _watch_request(self) -> None:
        p = self.request_path
        try:
            if not p.is_file():
                return
            raw = p.read_text(encoding="utf-8-sig")
        except OSError:
            return
        try:
            req = parse_request(json.loads(raw))
        except ValueError:
            self.st["last_error"] = REQUEST_HELP
            self._rename(p, "warm_request.bad.json")
            self._status_dirty = True
            return
        self._rename(p, "warm_request.done.json")
        self.submit(req["action"], req["kinds"], req["rate"])

    @staticmethod
    def _rename(p: Path, name: str) -> None:
        try:
            os.replace(p, p.with_name(name))
        except OSError:
            try:
                p.unlink()
            except OSError:
                pass

    def _validator_ready(self) -> bool:
        if self._validator_error is None:
            try:
                CC.check_name  # 처음 쓸 때 읽는다(없으면 FileNotFoundError 등)
            except Exception as e:
                self._validator_error = f"이름 검사기(tools/wowf_db/client_cache.py)를 읽지 못함 ({type(e).__name__})"
        if self._validator_error:
            self._set_error(self._validator_error)
            return False
        return True

    def _eligible(self, k: str, i: int) -> bool:
        """아직 줄 수 있는 id(완료·포기·사이드카 대기·진행 중인 묶음이 아님)."""
        d, inf = self.data[k], self.inflight
        return i not in d["done"] and i not in d["give_up"] and i not in self.pending[k] and not (inf and inf["wk"] == k and i in inf["idset"])

    def _build_queues(self, ks: list) -> bool:
        targets = read_targets(self.db_path, ks)
        if targets is None:
            self._set_error("대상 DB 를 읽지 못함(data/db/local.sqlite)")
            self.say("[워머] 오류: 대상 DB 를 읽지 못해 대상을 고르지 못함")
            return False
        self.queues = {k: ([i for i in targets[k] if self._eligible(k, i)] if k in ks else []) for k in KINDS}
        for k in KINDS:
            self.cnt[k] = {**self._zero(), "total": len(self.queues[k])}
        self.say("[워머] 대상 " + ", ".join(f"{k} {len(self.queues[k])}개" for k in ks) + " (한국어 이름이 빈 id, 완료·포기 제외)")
        return True

    def submit(self, action: str, kinds=None, rate=None) -> dict:
        """요청 처리(start/stop/reset). 요청 파일 감시와 시험이 부른다."""
        with self.lock:
            if not self.enabled:
                return {"ok": False, "err": "disabled"}
            if action == "stop":
                self.active = False
                self.queues = {k: [] for k in KINDS}
                self.st["state"] = "running" if self.inflight else "idle"
                self._write_state()
                self._status_dirty = True
                self.say("[워머] 중지: 대기열을 비움" + (" (진행 중인 묶음은 끝나길 기다림)" if self.inflight else ""))
                return {"ok": True}
            if action == "reset":
                self._flush_sidecar()
                self.data = {k: {"done": {}, "attempts": {}, "give_up": set()} for k in KINDS}
                self.cnt = {k: self._zero() for k in KINDS}
                self.samples = []
                self.say("[워머] 초기화: 완료·시도 상태를 지움")
            ks = [k for k in KINDS if kinds is None or k in kinds]
            self.st["last_error"] = None
            self.hold_until = 0.0
            self.api_missing = set()
            if not self._validator_ready() or not self._build_queues(ks):
                self.active = False
                self._write_state()
                self._status_dirty = True
                return {"ok": False, "err": "error"}
            self.kinds, self.rate = ks, rate
            self.active = any(self.queues[k] for k in KINDS) or self.inflight is not None
            self.st["state"] = "running" if self.inflight else "queued" if self.active else "done"
            self._write_state()
            self._status_dirty = True
            return {"ok": True, "total": sum(len(q) for q in self.queues.values())}

    # ---------- 프레임 ----------
    def on_hello(self, sid: str) -> None:
        if not self.enabled:
            return
        with self.lock:
            self.sid = sid
            self.unsupported_sid = None      # 새 게임 세션: 개발 애드온이 이제 있을 수 있다
            self.api_missing = set()
            self.hold_until = 0.0
            if self.inflight is not None:    # /reload: 진행 중이던 묶음은 끊긴다. 결과를 못 받은 id 는 대기열 앞으로
                inf = self.inflight
                back = self._finish(inf, "reload", short=True)
                self.say(f"[워머] 게임 리로드로 묶음 중단 (남은 {back}개는 다음 CP 에서 이어감)")

    def on_cp(self, sid: str, payload: dict) -> dict | None:
        """대기열이 있고 질문 중이 아니면 collect 레코드를 슬롯에 쓰고 돌려준다. 그 밖에는 None(다음 응답자가 답한다, idle 도 쓰지 않는다)."""
        if self.channel is None or not self.enabled:
            return None
        cpid = str(payload.get("cpid", ""))
        slot = _int(str(payload.get("slot", "")), 1, 256)
        if not CPID_RE.match(cpid) or slot is None:
            return None
        with self.lock:
            if (self.sid is not None and sid != self.sid) or sid == self.unsupported_sid:
                return None
            if self.inflight is not None:    # 애드온은 묶음이 끝나야 CP 를 보낸다: 끝 알림(QS done)을 잃은 묶음이다
                self._finish(self.inflight, "lost", short=True)
            if not self.active or self.mono() < self.hold_until:
                return None
            if self.queues is None and not (self._validator_ready() and self._build_queues(self.kinds)):
                return None
            wk = next((k for k in KINDS if self.queues[k] and k not in self.api_missing), None)
            if wk is None:                   # 줄 것이 없다(끝남), 또는 남은 종류가 모두 이 클라이언트에 API 가 없다(그대로 둔다)
                if not any(self.queues.values()):
                    self._complete()
                return None
            if self.channel.question_active():
                return None
            batch, rest_k = self.queues[wk][:BATCH_IDS], self.queues[wk][BATCH_IDS:]
            left = sum(len(self.queues[k]) for k in KINDS) - len(batch)
            rec = {"status": "collect", "qid": cpid, "cid": secrets.token_hex(4), "kind": KIND, "wk": wk, "ids": batch,
                   "more": 1 if left > 0 else 0, "left": left, "t": int(self.clock())}
            if self.rate:
                rec["rate"] = self.rate
            written = self.channel.reply(slot, rec)
            if not written:
                self.say("[워머] 오류: CP 응답 슬롯 쓰기 실패")
                return None
            self.queues[wk] = rest_k
            self.cids = (self.cids + [rec["cid"]])[-SEEN_CIDS:]
            self.inflight = {"cid": rec["cid"], "wk": wk, "ids": list(batch), "idset": set(batch), "frames": 0, "res": {}, "retry": [],
                             "n_names": 0, "n_none": 0, "n_rej": 0, "n_to": 0}
            self.cnt[wk]["sent"] += len(batch)
            self.st.update(state="running", batches=self.st["batches"] + 1, last_batch={"at": _now_iso(self.clock()), "kind": wk, "ids": len(batch)})
            self._status_dirty = True
            self._write_status()
            self.say(f"[워머] 묶음 전송: {wk} id {len(batch)}개, 남은 {left}개 → 슬롯 {written[0]}~{written[-1]}")
            return rec

    def _complete(self) -> None:
        """보낼 id 를 모두 보냈고 끝난 묶음의 결과도 다 받았다. 이후 CP 에는 응답하지 않는다."""
        if self.inflight is None:
            self.active = False
            if self.st["state"] != "error":
                self.st["state"] = "done"
            self._write_state()
            self._status_dirty = True
            self.say("[워머] 모든 대상을 보냈고 결과를 받음")

    def on_names(self, sid: str, payload: dict) -> bool:
        """이 수집기가 낸 묶음(nc)의 NAMES 면 처리하고 True(이름 사전에는 넣지 않는다). 아니면 False(다른 수집기·학습 경로 차례)."""
        if not self.enabled:
            return False
        nc = str(payload.get("nc", ""))
        if not nc or nc not in self.cids:
            return False
        with self.lock:
            inf = self.inflight
            if inf is None or inf["cid"] != nc:
                return True                  # 이미 끝난 묶음의 늦은 프레임: 먹고 버린다
            inf["frames"] += 1
            if not self._validator_ready():
                return True
            wk, names = inf["wk"], 0
            for k, v in payload.items():
                m = NAME_KEY_RE.match(str(k))
                if not m:
                    continue
                i = int(m.group(2))
                if m.group(1) != LETTER[wk] or not isinstance(v, str) or names >= NAMES_PER_FRAME or i not in inf["idset"] or i in inf["res"]:
                    self.st["dropped"] += 1          # 다른 종류의 글자, 묶음에 없는 id, 중복, 프레임당 8개 초과
                    continue
                names += 1
                inf["n_names"] += 1
                self._on_name(inf, i, v)
            for code in (2, 3, 4):
                self._on_codes(inf, code, payload.get(f"o{code}"))
            self._status_dirty = True
        return True

    def _on_name(self, inf: dict, i: int, raw: str) -> None:
        wk = inf["wk"]
        name, why = check_name(wk, raw)
        if name is None:                         # 응답은 왔으나 이름으로 쓸 수 없음: 코드 4 와 같다(최종)
            inf["res"][i] = 4
            self.data[wk]["done"][i] = 4
            self.data[wk]["attempts"].pop(i, None)
            self.cnt[wk]["rejected"] += 1
            self._add_samples([f"{i}:{why}:{raw[:40]}"])
            self._state_dirty = True
            return
        inf["res"][i] = 1
        self.pending[wk][i] = name
        self.cnt[wk]["named"] += 1

    def _on_codes(self, inf: dict, code: int, raw) -> None:
        if not isinstance(raw, str):
            return
        wk, seen = inf["wk"], 0
        for tok in raw.split(","):
            if not tok.strip():
                continue
            i = _int(tok.strip(), 1, ID_MAX)
            if i is None or seen >= IDS_PER_FIELD or i not in inf["idset"] or i in inf["res"]:
                self.st["dropped"] += 1
                continue
            seen += 1
            inf["res"][i] = code
            d = self.data[wk]
            if code == 3:
                inf["n_to"] += 1
                self.cnt[wk]["timeout"] += 1
                if self._note_try(wk, i):
                    inf["retry"].append(i)
            else:
                inf["n_none" if code == 2 else "n_rej"] += 1
                self.cnt[wk]["none" if code == 2 else "rejected"] += 1
                d["done"][i] = code
                d["attempts"].pop(i, None)
                self._state_dirty = True

    def _note_try(self, wk: str, i: int) -> bool:
        """코드 3(응답 없음) 한 번. 3회가 되면 give_up 으로 두고 False(다시 주지 않음)."""
        d = self.data[wk]
        n = d["attempts"].get(i, 0) + 1
        self._state_dirty = True
        if n >= MAX_TRIES:
            d["attempts"].pop(i, None)
            d["give_up"].add(i)
            return False
        d["attempts"][i] = n
        return True

    def _add_samples(self, items: list) -> None:
        self.samples = (self.samples + [_clean_sample(s) for s in items])[-SAMPLES_KEEP:]

    def on_qs(self, sid: str, payload: dict) -> bool:
        """이 수집기가 낸 묶음(cid)의 QS 면 처리하고 True."""
        if not self.enabled:
            return False
        cid = str(payload.get("cid", ""))
        if not cid or cid not in self.cids:
            return False
        with self.lock:
            inf = self.inflight
            if inf is None or inf["cid"] != cid:
                return True
            ev = str(payload.get("ev", ""))
            if ev == "start":
                api = [t for t in str(payload.get("api", "")).split(",") if t in API_TOKENS]
                self.st["api"] = ",".join(api)
                n = _int(str(payload.get("ids", "")), 0, 100_000)
                if n is not None and n != len(inf["ids"]):
                    self.st["last_error"] = f"애드온이 받은 id 수({n})가 보낸 수({len(inf['ids'])})와 다름"
                self._status_dirty = True
            elif ev == "done":
                self._on_done(inf, sid, payload)
        return True

    def _on_done(self, inf: dict, sid: str, payload: dict) -> None:
        why = str(payload.get("why", ""))
        if why not in DONE_WHYS:
            why = "error"
        num = {k: _int(str(payload.get(k, "0")), 0, 100_000) or 0 for k in ("ok", "none", "rej", "to", "fr")}
        got = inf["n_names"] + inf["n_none"] + inf["n_rej"] + inf["n_to"]
        short = num["ok"] + num["none"] + num["rej"] + num["to"] > got or num["fr"] > inf["frames"]
        if short:
            self.st["frames_missing"] += max(0, num["fr"] - inf["frames"])
        samples = []
        for ent in str(payload.get("rs", "")).split("~")[:SAMPLES_PER_DONE]:
            if re.match(r"^[0-9]{1,8}:[A-Za-z_]{1,16}:", ent):
                samples.append(ent)
        self._add_samples(samples)
        if why == "kind":
            self.unsupported_sid = sid
        self._finish(inf, why, short=short)

    def _finish(self, inf: dict, why: str, short: bool = False) -> int:
        """묶음을 끝낸다. 결과가 없는 id 는 대기열 앞으로 돌아간다(코드 3 재시도 id 도). 앞으로 돌아간 id 수를 준다.
        애드온이 끝까지 돌았다고(why=done, 모자람 없음) 했는데 결과가 없는 id 는 응답 없음(코드 3)과 같이 시도 횟수에 센다.
        그 밖의 끊김(리로드, 끝 알림 유실, 중간 종료)은 시도 횟수에 세지 않는다."""
        wk, res = inf["wk"], inf["res"]
        retry, complete = set(inf["retry"]), why == "done" and not short
        back = []
        for i in inf["ids"]:
            if i in retry:
                back.append(i)
            elif i not in res and (not complete or self._note_try(wk, i)):
                back.append(i)
        self.inflight = None
        if self.active:
            if self.queues is None:
                self.queues = {k: [] for k in KINDS}
            self.queues[wk] = back + self.queues[wk]
        else:
            back = []
        if why in HOLD_WHYS:
            self.hold_until = self.mono() + HOLD_SEC
        elif why == "api":
            self.api_missing.add(wk)
        c = {1: 0, 2: 0, 3: 0, 4: 0}
        for code in res.values():
            c[code] += 1
        if why in WHY_TEXT:
            self._set_error(WHY_TEXT[why])
        elif short:
            self.st["last_error"] = "결과 코드·NAMES 프레임이 모자람(받지 못한 id 는 다시 요청)"
            self.st["state"] = "queued" if self.active else "idle"
        else:
            self.st["last_error"] = None
            self.st["state"] = "queued" if self.active else "idle"
        self._flush()
        if self.active and self.queues is not None and not any(self.queues.values()) and why not in WHY_TEXT:
            self._complete()
        left = sum(len(q) for q in self.queues.values()) if self.queues else 0
        self.say(f"[워머] 묶음 끝({why}): {wk} 이름 {c[1]}, 없음 {c[2]}, 시간초과 {c[3]}, 거부 {c[4]}, 남은 {left}")
        self._write_status()
        return len(back)


def main(argv=None) -> int:
    """요청 두기·상태 보기: python -X utf8 -m wask_dev.warm_names [--repo PATH] (--request items,spells,quests [--rate N] | --stop | --reset [--rate N] | --status)
    (tools/wowf_ask_dev 폴더에서). 요청은 개발 서비스(`python -X utf8 -m wask_dev serve`)가 2초마다 감시하는 파일에 둔다. 인자가 없으면 상태를 본다."""
    import argparse
    ap = argparse.ArgumentParser(prog="python -m wask_dev.warm_names", description=main.__doc__)
    ap.add_argument("--repo", default=str(wask_paths.DEV_REPO))
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--request", metavar="KINDS", help="워머를 시작한다: items,spells,quests 중 쉼표 목록")
    g.add_argument("--stop", action="store_true", help="대기열을 비운다(진행 중인 묶음은 끝나길 기다림)")
    g.add_argument("--reset", action="store_true", help="완료·시도 상태를 지우고 세 종류를 다시 시작한다")
    g.add_argument("--status", action="store_true", help="상태 파일을 본다(기본)")
    ap.add_argument("--rate", type=int, help="애드온 틱당 조회 수 1~4(선택)")
    a = ap.parse_args(argv)
    d = wask_paths.Paths.dev(a.repo).collect_dir
    if not (a.request is not None or a.stop or a.reset):
        st = _read_json(d / "warm_status.json") if (d / "warm_status.json").is_file() else None
        print(json.dumps(st or {"state": "없음"}, ensure_ascii=False, indent=1))
        return 0
    try:
        req = parse_request({"action": "stop" if a.stop else "reset" if a.reset else "start",
                             "kinds": [x for x in a.request.split(",") if x] if a.request is not None else None, "rate": a.rate})
    except ValueError as e:
        print(f"잘못된 인자({e}): 종류는 {','.join(KINDS)} 중에서, rate 는 1~4", file=sys.stderr)
        return 2
    body = {"action": req["action"], **({"kinds": req["kinds"]} if req["kinds"] else {}), **({"rate": req["rate"]} if req["rate"] else {})}
    write_json_atomic(d / "warm_request.json", body, indent=1)
    print(f"요청을 두었습니다: {json.dumps(body, ensure_ascii=False)} (서비스가 2초 안에 읽고, 게임의 다음 CP 에서 시작합니다)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
