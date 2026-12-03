"""계약 27: 퀘스트 한국어 제목 수집 작업 관리자. 표준 라이브러리만.

애드온(Query/Collect.lua)이 게임 클라이언트에서 퀘스트 제목을 읽어 QT 프레임으로 보내면 이 모듈이
사이드카 `data/db/collected/quest_titles_ko.json` 에 병합한다. 백엔드가 애드온 API 를 부르는 방법은 CP 확인 응답에 실리는
슬롯 레코드(status="collect")뿐이다(전송은 rpc_bridge.CollectChannel).

보내는 필드는 questID, 제목, uiMapID, questLineID, 퀘스트라인 이름, 빌드, 수집 시각뿐이다. 이 모듈은 그 밖의 값을 저장하지 않는다
(진행·완료·로그 값은 프레임에 있어도 파서가 읽지 않는다). 모든 파일은 `data/` 아래(gitignore)이고 원격으로 보내지 않는다.

    python -X utf8 tools/wowf_ask/service.py --collect quests        # 서비스 시작 뒤 첫 HELLO 에서 한 번 시작
    echo {"kind":"quest_titles"} > data/ask/collect/request.json      # 서비스가 감시(2초)
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import re
import secrets
import sqlite3
import threading
import time
from pathlib import Path

KIND = "quest_titles"
BATCH_MAPS = 40            # 애드온 상한(A.COLLECT.MAX_MAPS)과 같다
AGAIN_BUSY = 30            # 질문 중이라 보류할 때 애드온이 다시 묻기까지(초)
MAP_TRIES = 3              # 같은 지도가 timeout 으로 끝난 횟수 상한(넘으면 failed 로 두고 다시 요청하지 않는다)
PENDING_KEEP = 200         # status.json 에 싣는 pending questID 수
DONE_KEEP = 2000
WATCH_SEC = 2.0
STATUS_SEC = 1.0
TITLES_SEC = 5.0
PRIORITY_MAPS = (2548,)    # 강물터(Riverglades): 델타 신규 퀘스트가 가장 많은 지역
FALLBACK_MAPS = (2548, 1411, 1412, 1413, 1416, 1417, 1418, 1419, 1420, 1421, 1422, 1423, 1424, 1425, 1426, 1427,
                 1428, 1429, 1430, 1431, 1432, 1433, 1434, 1435, 1436, 1437, 1438, 1439, 1440, 1441, 1442, 1443)
CPID_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
CID_RE = re.compile(r"^[A-Za-z0-9_-]{1,16}$")
INT_RE = re.compile(r"^[0-9]{1,9}$")
CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")
WHY_ERRORS = {"bad": "수집 요청 형식 거부", "kind": "수집 종류 거부", "nosend": "애드온이 프레임을 보내지 못함",
              "off": "게임 안에서 수집을 꺼 둠 (/wfa collect on)"}


def _now_iso(epoch: float | None = None) -> str:
    t = _dt.datetime.fromtimestamp(epoch, _dt.timezone.utc) if epoch else _dt.datetime.now(_dt.timezone.utc)
    return t.replace(microsecond=0).isoformat().replace("+00:00", "Z")


def write_json_atomic(path: Path, obj, indent=None) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=indent), encoding="utf-8")
    for _ in range(50):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            time.sleep(0.01)
    os.replace(tmp, path)


def _read_json(path: Path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


# ---------------------------------------------------------------- QT 데이터 파서

def _int(s, lo, hi):
    if not isinstance(s, str) or not INT_RE.match(s):
        return None
    v = int(s)
    return v if lo <= v <= hi else None


def _clean_title(s: str) -> str | None:
    s = (s or "").strip()
    if not s or CTRL_RE.search(s) or len(s.encode("utf-8")) > 200:
        return None
    return s


def parse_entries(d: str) -> dict:
    """QT d 필드 → {"titles": {qid: 제목}, "quests": {qid: (map, line)}, "lines": {lineID: 이름}, "bad": 거부 수}.
    줄 형식: `T,<questID>,<uiMapID>,<questLineID|0>,<제목>` / `L,<questLineID>,<uiMapID>,<이름>`. 제목은 마지막이라 쉼표가 들어가도 된다."""
    out = {"titles": {}, "quests": {}, "lines": {}, "bad": 0}
    for raw in str(d or "").split("\n"):
        if not raw:
            continue
        parts = raw.split(",", 4 if raw[:2] == "T," else 3)
        try:
            if parts[0] == "T" and len(parts) == 5:
                qid, mp, ln = _int(parts[1], 1, 99_999_999), _int(parts[2], 1, 99_999), _int(parts[3], 0, 99_999_999)
                title = _clean_title(parts[4])
                if qid is None or mp is None or ln is None or title is None:
                    raise ValueError
                out["titles"][qid] = title
                out["quests"][qid] = (mp, ln)
            elif parts[0] == "L" and len(parts) == 4:
                ln, mp = _int(parts[1], 1, 99_999_999), _int(parts[2], 1, 99_999)
                name = _clean_title(parts[3])
                if ln is None or mp is None or name is None:
                    raise ValueError
                out["lines"][ln] = name
            else:
                raise ValueError
        except ValueError:
            out["bad"] += 1
    return out


# ---------------------------------------------------------------- 사이드카

class TitleSidecar:
    """`{"_meta": {"build","collected_at","source"}, "titles": {"<questID>": "제목"}}`. 기존 제목 유지, 다르면 최신으로 교체."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.titles: dict[str, str] = {}
        self.meta = {"build": "", "collected_at": "", "source": "game-client"}
        d = _read_json(self.path) if self.path.is_file() else None
        if isinstance(d, dict) and isinstance(d.get("titles"), dict):
            self.titles = {str(k): str(v) for k, v in d["titles"].items() if isinstance(v, str)}
            m = d.get("_meta") if isinstance(d.get("_meta"), dict) else {}
            self.meta.update({k: str(m[k]) for k in ("build", "collected_at") if k in m})
        self.dirty = False

    def merge(self, new: dict, build: str = "", collected_at: str = "") -> dict:
        added = changed = same = 0
        for qid, title in new.items():
            k = str(int(qid))
            old = self.titles.get(k)
            if old is None:
                added += 1
            elif old != title:
                changed += 1
            else:
                same += 1
                continue
            self.titles[k] = title
            self.dirty = True
        if (added or changed) and build:
            self.meta["build"] = str(build)
        if (added or changed) and collected_at:
            self.meta["collected_at"] = collected_at
        return {"added": added, "changed": changed, "same": same}

    def save(self) -> bool:
        if not self.dirty:
            return False
        ordered = {k: self.titles[k] for k in sorted(self.titles, key=int)}
        meta = {"build": self.meta.get("build", ""), "collected_at": self.meta.get("collected_at") or _now_iso(),
                "source": "game-client"}
        write_json_atomic(self.path, {"_meta": meta, "titles": ordered}, indent=1)
        self.dirty = False
        return True

    def __len__(self):
        return len(self.titles)


# ---------------------------------------------------------------- 대상 지도

def default_maps(db_path: Path | None, done=(), limit: int = 120) -> list[int]:
    """로컬 DB(읽기 전용)의 지역 지도 우선순위: 강물터 → 델타(id>9665) 신규 퀘스트가 많은 uimap → zone_levels(레벨대가 있는 지역)
    → areas kind='uimap'. DB 가 없으면 작은 기본 목록. mapType(3=지역)은 DB 에 없어 zone_levels 를 지역 지도의 근사로 쓴다 [미검증]."""
    maps: list[int] = list(PRIORITY_MAPS)
    if db_path and Path(db_path).is_file():
        try:
            con = sqlite3.connect(f"file:{Path(db_path).resolve().as_posix()}?mode=ro", uri=True)
            try:
                def q(sql):
                    try:
                        return [r[0] for r in con.execute(sql) if isinstance(r[0], int) and r[0] > 0]
                    except sqlite3.Error:
                        return []
                maps += q("SELECT ui_map_id FROM quests WHERE id>9665 AND ui_map_id IS NOT NULL "
                          "GROUP BY ui_map_id ORDER BY COUNT(*) DESC")
                maps += q("SELECT ui_map_id FROM zone_levels GROUP BY ui_map_id ORDER BY MIN(level_min), ui_map_id")
                maps += q("SELECT id FROM areas WHERE kind='uimap' ORDER BY id")
            finally:
                con.close()
        except sqlite3.Error:
            pass
    else:
        maps += list(FALLBACK_MAPS)
    skip = set(done)
    out, seen = [], set()
    for m in maps:
        if 1 <= m <= 99_999 and m not in seen and m not in skip:
            seen.add(m)
            out.append(m)
    return out[:limit]


# ---------------------------------------------------------------- 관리자

class CollectManager:
    def __init__(self, repo: Path | str, channel=None, say=print, clock=time.time, db_path: Path | None = None,
                 mono=time.monotonic, enabled: bool = True):
        """channel: rpc_bridge.CollectChannel (None 이면 전송 불가: 요청만 쌓임)."""
        self.repo = Path(repo)
        self.channel, self.say, self.clock, self.mono = channel, say, clock, mono
        self.enabled = enabled
        self.dir = self.repo / "data" / "ask" / "collect"
        self.request_path = self.dir / "request.json"
        self.status_path = self.dir / "status.json"
        self.db_path = Path(db_path) if db_path else self.repo / "data" / "db" / "local.sqlite"
        self.titles = TitleSidecar(self.repo / "data" / "db" / "collected" / "quest_titles_ko.json")
        self.lines_path = self.repo / "data" / "db" / "collected" / "quest_lines_ko.json"
        self.lock = threading.RLock()
        self.sid: str | None = None
        self.addon_col = False
        self.build = ""
        self.auto_pending = False       # --collect: 첫 HELLO 에서 시작
        self.queue: list[int] = []
        self.inflight: dict | None = None
        self.tries: dict[int, int] = {}
        self.pending_ids: set[int] = set()
        self.quest_map: dict[str, list] = {}
        self.line_names: dict[str, str] = {}
        self._lines_dirty = False
        self._last_watch = self._last_status = self._last_titles = 0.0
        self._status_dirty = True
        st = _read_json(self.status_path) if self.status_path.is_file() else None
        st = st if isinstance(st, dict) else {}
        self.st = {
            "state": "idle", "request_id": None, "kind": KIND, "started_at": None, "updated_at": None, "completed_at": None,
            "maps_total": 0, "maps_done": 0, "maps_failed": 0, "maps_pending": 0,
            "titles_received": 0, "titles_total": len(self.titles), "titles_added": 0, "titles_changed": 0,
            "pending_count": 0, "pending_ids": [], "chunks_received": 0, "chunks_missing": 0, "bad_entries": 0,
            "build": "", "addon_col": False, "last_error": None,
            "done_maps": [m for m in st.get("done_maps", []) if isinstance(m, int)][-DONE_KEEP:],
            "failed_maps": [m for m in st.get("failed_maps", []) if isinstance(m, int)],
        }
        ql = _read_json(self.lines_path) if self.lines_path.is_file() else None
        if isinstance(ql, dict):
            self.line_names = {str(k): str(v) for k, v in (ql.get("lines") or {}).items()}
            self.quest_map = {str(k): list(v) for k, v in (ql.get("quests") or {}).items() if isinstance(v, list)}

    # ---------- 요청 ----------
    def submit(self, maps=None, force: bool = False, source: str = "request") -> dict:
        """수집 요청을 큐에 넣는다. maps=None 이면 기본 목록(완료한 지도는 force 가 아니면 제외)."""
        with self.lock:
            if not self.enabled:
                return {"ok": False, "err": "disabled"}
            if self.inflight is not None:
                return {"ok": False, "err": "running"}
            done = set() if force else set(self.st["done_maps"]) | set(self.st["failed_maps"])
            if maps is None:
                lst = default_maps(self.db_path, done)
            else:
                lst, seen = [], set()
                for m in maps:
                    if isinstance(m, int) and not isinstance(m, bool) and 1 <= m <= 99_999 and m not in seen and m not in done:
                        seen.add(m)
                        lst.append(m)
            if force:
                self.st["done_maps"] = [m for m in self.st["done_maps"] if m not in set(lst)]
                self.tries = {k: v for k, v in self.tries.items() if k not in set(lst)}
            self.queue = lst
            self.st.update(state="idle", request_id=secrets.token_hex(3), started_at=_now_iso(self.clock()), completed_at=None,
                           maps_total=len(lst), maps_done=0, maps_failed=0, titles_received=0, titles_added=0,
                           titles_changed=0, chunks_received=0, chunks_missing=0, bad_entries=0, last_error=None)
            self._set_state()
            self.say(f"[수집] 요청 접수({source}): 지도 {len(lst)}개")
            self._status_dirty = True
            return {"ok": True, "maps": len(lst)}

    def request_auto(self) -> None:
        """--collect quests: 서비스 시작 뒤 첫 HELLO 에서 한 번 시작."""
        with self.lock:
            self.auto_pending = True
            self.st["state"] = "waiting_hello"
            self._status_dirty = True

    def _set_state(self):
        s = self.st
        s["maps_pending"] = len(self.queue)
        if self.inflight is not None:
            s["state"] = "running"
        elif self.queue:
            s["state"] = "queued" if self.addon_col else ("waiting_hello" if self.sid is None else "error")
        elif s["request_id"] and s["state"] != "error":
            s["state"] = "done"
            s["completed_at"] = s["completed_at"] or _now_iso(self.clock())
        s["pending_count"] = len(self.pending_ids)
        s["pending_ids"] = sorted(self.pending_ids)[:PENDING_KEEP]
        s["titles_total"] = len(self.titles)
        s["addon_col"] = self.addon_col
        s["build"] = self.build
        s["updated_at"] = _now_iso(self.clock())

    def status_view(self) -> dict:
        with self.lock:
            self._set_state()
            v = dict(self.st)
            v["done_maps"] = len(self.st["done_maps"])
            v["failed_maps"] = len(self.st["failed_maps"])
            v["enabled"] = self.enabled
            return v

    # ---------- 감시/주기 ----------
    def tick(self, now: float | None = None) -> None:
        now = self.mono() if now is None else now
        with self.lock:
            if now - self._last_watch >= WATCH_SEC:
                self._last_watch = now
                self._watch_request()
            if self.titles.dirty and now - self._last_titles >= TITLES_SEC:
                self._flush(now)
            if self._status_dirty and now - self._last_status >= STATUS_SEC:
                self._write_status(now)

    def _watch_request(self) -> None:
        p = self.request_path
        try:
            if not p.is_file():
                return
            raw = p.read_text(encoding="utf-8-sig")
        except OSError:
            return
        try:
            req = json.loads(raw)
            if not isinstance(req, dict) or req.get("kind", KIND) != KIND:
                raise ValueError
            maps = req.get("maps")
            if maps is not None and not (isinstance(maps, list) and all(isinstance(x, int) for x in maps)):
                raise ValueError
        except ValueError:
            self.st["last_error"] = "request.json 형식 오류 (kind=quest_titles, maps=[정수...] 선택, force=true 선택)"
            self._rename(p, "request.bad.json")
            self._status_dirty = True
            return
        if self.inflight is not None:
            return    # 진행 중이면 파일을 남겨 두고 끝난 뒤 처리
        self._rename(p, "request.done.json")
        self.submit(maps, force=bool(req.get("force")), source="request.json")

    @staticmethod
    def _rename(p: Path, name: str) -> None:
        try:
            os.replace(p, p.with_name(name))
        except OSError:
            try:
                p.unlink()
            except OSError:
                pass

    def _flush(self, now: float | None = None) -> None:
        try:
            self.titles.save()
            if self._lines_dirty:
                write_json_atomic(self.lines_path, {"_meta": {"build": self.build, "collected_at": _now_iso(self.clock()),
                                                              "source": "game-client"},
                                                    "lines": dict(sorted(self.line_names.items(), key=lambda kv: int(kv[0]))),
                                                    "quests": dict(sorted(self.quest_map.items(), key=lambda kv: int(kv[0])))},
                                  indent=None)
                self._lines_dirty = False
        except OSError as e:
            self.st["last_error"] = f"사이드카 저장 실패 ({type(e).__name__})"
        self._last_titles = self.mono() if now is None else now
        self._status_dirty = True

    def _write_status(self, now: float | None = None) -> None:
        self._set_state()
        try:
            write_json_atomic(self.status_path, self.st, indent=1)
        except OSError:
            pass
        self._last_status = self.mono() if now is None else now
        self._status_dirty = False

    def close(self) -> None:
        with self.lock:
            self._flush()
            self._write_status()

    # ---------- 프레임 ----------
    def on_hello(self, sid: str, caps: dict, build: str = "") -> None:
        with self.lock:
            self.sid = sid
            self.addon_col = bool(caps.get("col"))
            self.build = str(build or self.build)
            if self.inflight is not None:     # /reload 로 진행 중이던 요청이 끊김: 완료 못 한 지도는 큐에 남는다
                self.queue = [m for m in self.inflight["maps"] if m not in self.st["done_maps"]] + self.queue
                self.inflight = None
                self.say("[수집] 게임 리로드로 진행 중이던 요청 중단 (받은 제목은 유지, 남은 지도는 다음 CP 에서 재개)")
            if self.auto_pending:
                if self.addon_col:
                    self.auto_pending = False
                    self.submit(None, source="--collect")
                else:
                    self.st["state"] = "error"
                    self.st["last_error"] = "애드온에 수집 기능이 없음(HELLO 에 col=1 없음). 애드온 배포 확인 후 클라이언트 재시작"
                    self.say("[수집] 오류: " + self.st["last_error"])
            elif self.queue and not self.addon_col:
                self.st["last_error"] = "애드온에 수집 기능이 없음(HELLO 에 col=1 없음)"
            self._set_state()
            self._status_dirty = True

    def on_cp(self, sid: str, payload: dict) -> dict | None:
        """CP(수집 확인) 응답을 슬롯에 쓴다. 쓴 레코드를 돌려준다(없으면 None)."""
        cpid = str(payload.get("cpid", ""))
        slot = _int(str(payload.get("slot", "")), 1, 256)
        if not CPID_RE.match(cpid) or slot is None or self.channel is None:
            return None
        with self.lock:
            if sid != self.sid or not self.addon_col or not self.enabled:
                return None
            if not self.queue or self.inflight is not None:
                rec = {"status": "idle", "qid": cpid, "again": 0}
            elif self.channel.question_active():
                rec = {"status": "idle", "qid": cpid, "again": AGAIN_BUSY}      # 질문이 우선
                self.say("[수집] 질문 처리 중이라 수집 요청 보류")
            else:
                batch, rest = self.queue[:BATCH_MAPS], self.queue[BATCH_MAPS:]
                cid = secrets.token_hex(4)
                rec = {"status": "collect", "qid": cpid, "cid": cid, "kind": KIND, "maps": batch,
                       "more": 1 if rest else 0, "t": int(self.clock())}
            written = self.channel.reply(slot, rec)
            if not written:
                self.say("[수집] 오류: CP 응답 슬롯 쓰기 실패")
                return None
            if rec["status"] == "collect":
                self.queue = rest
                self.inflight = {"cid": rec["cid"], "maps": batch, "chunks": set(), "waits": [], "confirmed": set(),
                                 "t": self.mono()}
                self.say(f"[수집] 요청 전송: 지도 {len(batch)}개 → 슬롯 {written[0]}~{written[-1]} (cid {rec['cid']})")
            self._set_state()
            self._status_dirty = True
            return rec

    def on_qt(self, sid: str, payload: dict) -> None:
        cid, k = str(payload.get("cid", "")), _int(str(payload.get("k", "")), 1, 100_000)
        d = str(payload.get("d", ""))
        if not CID_RE.match(cid) or k is None or len(d) > 6000:
            return
        with self.lock:
            inf = self.inflight if (self.inflight and self.inflight["cid"] == cid) else None
            if inf is not None:
                if k in inf["chunks"]:
                    return    # 같은 조각이 다시 옴: 무시(순서 무관, 멱등)
                inf["chunks"].add(k)
            self.st["chunks_received"] += 1
            ent = parse_entries(d)
            self.st["bad_entries"] += ent["bad"]
            ts = _int(str(payload.get("t", "")), 1, 4_102_444_800)
            res = self.titles.merge(ent["titles"], build=str(payload.get("b", "")) or self.build,
                                    collected_at=_now_iso(ts) if ts else _now_iso(self.clock()))
            if payload.get("b"):
                self.build = str(payload["b"])
            for qid in ent["titles"]:
                self.pending_ids.discard(qid)
            for qid, (mp, ln) in ent["quests"].items():
                self.quest_map[str(qid)] = [mp, ln]
            for ln, name in ent["lines"].items():
                self.line_names[str(ln)] = name
            if ent["quests"] or ent["lines"]:
                self._lines_dirty = True
            self.st["titles_received"] += len(ent["titles"])
            self.st["titles_added"] += res["added"]
            self.st["titles_changed"] += res["changed"]
            self._confirm_maps(inf)
            self._status_dirty = True

    def on_qs(self, sid: str, payload: dict) -> None:
        cid, ev = str(payload.get("cid", "")), str(payload.get("ev", ""))
        if not CID_RE.match(cid):
            return
        with self.lock:
            inf = self.inflight if (self.inflight and self.inflight["cid"] == cid) else None
            if ev == "map" and inf is not None:
                m = _int(str(payload.get("m", "")), 1, 99_999)
                c = _int(str(payload.get("c", "0")), 0, 100_000) or 0
                res = str(payload.get("res", ""))
                if m is not None and m in inf["maps"] and res in ("ok", "empty", "timeout"):
                    for tok in str(payload.get("pi", "")).split(","):
                        q = _int(tok, 1, 99_999_999)
                        if q is not None and str(q) not in self.titles.titles:
                            self.pending_ids.add(q)
                    inf["waits"].append((m, res, c))
                    self._confirm_maps(inf)
            elif ev == "done":
                self._on_done(cid, inf, payload)
            self._status_dirty = True

    def _contig(self, inf) -> int:
        n = 0
        while (n + 1) in inf["chunks"]:
            n += 1
        return n

    def _confirm_maps(self, inf) -> None:
        """QS map 의 c(그 지도까지 보낸 조각 수)를 이미 연속으로 다 받았으면 지도를 완료로 확정한다(순서 무관)."""
        if inf is None:
            return
        contig = self._contig(inf)
        keep = []
        for m, res, c in inf["waits"]:
            if c > contig:
                keep.append((m, res, c))
                continue
            if res in ("ok", "empty"):
                if m not in self.st["done_maps"]:
                    self.st["done_maps"].append(m)
                    self.st["maps_done"] += 1
                self.st["done_maps"] = self.st["done_maps"][-DONE_KEEP:]
                inf["confirmed"].add(m)
            else:
                self.tries[m] = self.tries.get(m, 0) + 1
                inf["confirmed"].add(m)
                if self.tries[m] >= MAP_TRIES:
                    if m not in self.st["failed_maps"]:
                        self.st["failed_maps"].append(m)
                        self.st["maps_failed"] += 1
                else:
                    self.queue.append(m)       # 시간 제한으로 끝난 지도는 나중에 다시
        inf["waits"] = keep

    def _on_done(self, cid: str, inf, payload: dict) -> None:
        why = str(payload.get("why", "done"))
        if inf is None:
            return
        total = _int(str(payload.get("chunks", "0")), 0, 100_000) or 0
        missing = [k for k in range(1, total + 1) if k not in inf["chunks"]]
        self.st["chunks_missing"] += len(missing)
        self._confirm_maps(inf)
        left = [m for m in inf["maps"] if m not in inf["confirmed"]]
        for m, res, c in inf["waits"]:     # 조각이 모자라 확정하지 못한 지도: 큐로 되돌린다
            if m in left and m not in self.queue:
                self.queue.append(m)
        for m in left:
            if m not in self.queue and m not in self.st["done_maps"] and m not in self.st["failed_maps"]:
                self.queue.append(m)       # 중간에 끝나 처리하지 못한 지도(limit, 일시 중지 한도 등)
        self.inflight = None
        if why in WHY_ERRORS:
            self.st["last_error"] = WHY_ERRORS[why]
            self.st["state"] = "error"
            self.queue = []
        elif missing:
            self.st["last_error"] = f"조각 {len(missing)}개 누락(해당 지도는 다시 요청)"
        self._flush()
        self.say(f"[수집] 요청 끝({why}): 제목 {self.st['titles_received']}건(신규 {self.st['titles_added']}, 변경 "
                 f"{self.st['titles_changed']}), 지도 완료 {self.st['maps_done']}, 남은 지도 {len(self.queue)}, "
                 f"pending {len(self.pending_ids)}")
        self._set_state()
