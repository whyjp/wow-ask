"""계약 43: NPC 한국어 이름 수집(애드온 툴팁) 관리자. 로컬 개발자 전용 디버그 모드이며 배포 기능이 아니다.

개발 스위치(환경변수 WASK_DEV=1, docs/14 43절)가 켜진 서비스에서만 만들어지고 동작한다. 꺼져 있으면
CP 의 nn, NAMES 의 g<id> 사이드카 기록, 이름 사전 이관, nnd 응답이 모두 일어나지 않는다.
개발 애드온(dev/WowAskDevTools)을 연결한 게임에서 개발자가 `/wask npc start` → `/wask npc yes` 로 켜면 애드온의 수집 확인(CP, 27절)에 `nn=1` 이 실린다.
이 모듈은 그때만 한국어 이름이 빈 NPC id 묶음을 CP 응답 슬롯 레코드(status="collect", kind="npc_names", ids=[…])로 준다.
애드온은 툴팁 첫 줄(이름)만 읽어 기존 NAMES 프레임(`nc=<cid>`, `g<id>=이름`)으로 보내고, 진행은 기존 QS 프레임으로 알린다.
받은 이름은 `data/db/collected/npc_names_ko.json`(client_wdb 사이드카, 출처 addon-tooltip)에만 쌓고,
DB 반영은 `build --npc-names-apply`(또는 전체 build)가 한다. 일반 대화에서 배운 NAMES 의 g<id> 도 같은 사이드카에 넣는다.

진행 상태(남은 id, 실패한 id)는 서비스 쪽 `data/ask/collect/npc_names_status.json` 에만 둔다. 애드온은 켜짐 여부만 저장한다.
로그와 상태 파일에는 건수만 남기고 이름은 남기지 않는다. 모든 파일은 `data/` 아래(gitignore)이고 원격으로 보내지 않는다.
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
from wask.collect import write_json_atomic, _read_json, _int, CID_RE, CPID_RE


def _load_client_wdb():
    """tools/wowf_db/client_wdb.py(표준 라이브러리만)를 sys.path 를 바꾸지 않고 읽는다(같은 이름 모듈과 섞이지 않게)."""
    name = "wowf_db_client_wdb"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, wask_paths.wowf_db_dir() / "client_wdb.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


class _LazyModule:
    """처음 쓸 때 읽는 모듈 자리. 수집은 개발 전용이라 tools/wowf_db 가 없는 설치 환경에서도 이 모듈의 import 는 실패하면 안 된다."""

    def __init__(self, loader):
        self._loader, self._mod = loader, None

    def __getattr__(self, name):
        if self._mod is None:
            self._mod = self._loader()
        return getattr(self._mod, name)


CW = _LazyModule(_load_client_wdb)

DEV_ENV = "WASK_DEV"       # 로컬 개발 스위치. "1" 일 때만 켜짐(기본 꺼짐)


def dev_mode(env=None) -> bool:
    """로컬 개발 스위치가 켜졌는지. env 를 주지 않으면 os.environ."""
    return (os.environ if env is None else env).get(DEV_ENV) == "1"


KIND = "npc_names"
BATCH_IDS = 500            # 애드온 상한 A.NPCN.ID_MAX 와 같다. 레코드 약 4KB(슬롯 Data.lua 상한 24KB)
AGAIN_BUSY = 30
SAVE_SEC = 5.0
FAILED_KEEP = 20000
NAME_KEY_RE = re.compile(r"^g([0-9]{1,8})$")          # 1..99,999,999 (애드온 ID_HI, client_wdb.ADDON_ID_MAX)
WHY_TEXT = {"off": "게임 안에서 수집을 끔(/wask npc stop)", "bad": "묶음 형식 거부", "nosend": "애드온이 프레임을 보내지 못함",
            "error": "애드온 수집 루틴 오류", "api": "툴팁을 만들지 못함", "locale": "한국어 클라이언트가 아님",
            "busy": "애드온이 NPC 이름 확인(probe) 중"}
# why=done 이 아닌 묶음(위 이유, limit, pause_limit, lost)은 실패로 세지 않고 큐 앞으로 되돌린다


def default_npc_ids(db_path: Path | None, have=(), failed=(), skipped=()) -> list[int] | None:
    """로컬 DB(읽기 전용)에서 한국어 이름이 빈 NPC id. 퀘스트 시작·완료 NPC → 좌표가 있는 NPC → 나머지, 안에서는 id 순.
    사이드카에 이미 이름이 있는 id(have, 문자열 키), 실패한 id, 건너뛴 id 는 뺀다.
    DB 가 없거나 npcs 를 읽지 못하면 None(대상 0 과 구분한다. 호출한 쪽은 '끝남'으로 답하지 않는다)."""
    if not (db_path and Path(db_path).is_file()):
        return None
    skip = {int(x) for x in failed} | {int(x) for x in skipped} | {int(x) for x in have if str(x).isdigit()}
    try:
        con = sqlite3.connect(f"file:{Path(db_path).resolve().as_posix()}?mode=ro", uri=True)
        try:
            def ids(sql):
                try:
                    return {r[0] for r in con.execute(sql) if isinstance(r[0], int)}
                except sqlite3.Error:
                    return set()
            quest = ids("SELECT starter_id FROM quests WHERE starter_kind='npc' UNION SELECT ender_id FROM quests WHERE ender_kind='npc'")
            loc = ids("SELECT id FROM locations WHERE kind='npc'")
            rows = [r[0] for r in con.execute("SELECT id FROM npcs WHERE name_ko IS NULL OR name_ko='' ORDER BY id")
                    if isinstance(r[0], int) and 1 <= r[0] <= 99_999_999 and r[0] not in skip]
        finally:
            con.close()
    except sqlite3.Error:
        return None
    return sorted(rows, key=lambda i: (0 if i in quest else 1 if i in loc else 2, i))


class NpcNameCollector:
    def __init__(self, repo: "Path | str | wask_paths.Paths", channel=None, say=print, clock=time.time, mono=time.monotonic,
                 db_path: Path | None = None, enabled: bool | None = None):
        paths = repo if isinstance(repo, wask_paths.Paths) else wask_paths.Paths.dev(repo)
        if paths.collect_dir is None:
            raise ValueError("이 배치에서는 NPC 이름 수집을 쓰지 않는다(Paths.collect_dir 없음)")
        self.repo = paths.write_root
        self.channel, self.say, self.clock, self.mono = channel, say, clock, mono
        self.enabled = dev_mode() if enabled is None else bool(enabled)   # 개발 스위치가 꺼져 있으면 모든 프레임을 무시한다
        self.db_path = Path(db_path) if db_path else paths.db_path
        self.sidecar = CW.sidecar_path_for(self.db_path)
        self.status_path = paths.collect_dir / "npc_names_status.json"
        self.lock = threading.RLock()
        self.sid: str | None = None
        self.queue: list[int] | None = None   # None: 아직 DB 에서 고르지 않음(첫 nn=1 CP 때 고른다)
        self.inflight: dict | None = None
        self.pending: dict[int, str] = {}      # 사이드카에 아직 쓰지 않은 이름
        self.skipped: set[int] = set()         # 애드온이 건너뛴(skip) 묶음에서 이름을 받지 못한 id. 실패로 세지 않고 다음 HELLO 까지 다시 주지 않는다
        self._last_save = 0.0
        st = _read_json(self.status_path) if self.status_path.is_file() else None
        st = st if isinstance(st, dict) else {}
        self.st = {"state": "idle", "updated_at": None, "batches": 0, "ids_sent": 0, "names_received": 0, "names_added": 0,
                   "names_changed": 0, "names_rejected": 0, "ids_failed": 0, "ids_skipped": 0, "ids_left": None, "frames_missing": 0,
                   "last_error": None,
                   "failed_ids": [x for x in st.get("failed_ids", []) if isinstance(x, int)][-FAILED_KEEP:]}

    # ---------- 사이드카 ----------
    def _flush(self) -> None:
        if not self.pending:
            return
        names, self.pending = self.pending, {}
        try:
            r = CW.merge_addon(self.sidecar, names, time.strftime("%Y-%m-%d", time.localtime(self.clock())))
        except (CW.WdbError, OSError) as e:
            self.pending = {**names, **self.pending}       # 깨진 사이드카는 덮어쓰지 않는다. 다음에 다시 시도
            self.st["last_error"] = f"사이드카 쓰기 실패({type(e).__name__})"
            self.say(f"[NPC 이름] 오류: 사이드카 쓰기 실패 ({type(e).__name__}), 이름 {len(names)}개 보류")
            return
        self.st["names_added"] += r["added"]
        self.st["names_changed"] += r["changed"]
        self.st["names_rejected"] += r["rejected"]
        if r["added"] or r["changed"]:
            self.say(f"[NPC 이름] 사이드카 반영: 새 {r['added']}, 바뀜 {r['changed']}, 거부 {r['rejected']} (누적 {r['sidecar_names']})")

    def import_names_ko(self, names: dict) -> dict:
        """data/ask/names_ko.json 에 이미 쌓인 g:<id> 이름을 사이드카로 옮긴다(서비스 시작 때 한 번).
        사이드카에 없는 id 만 더한다(add_only): 더 최근에 받은 툴팁 값을 옛 이름 사전 값으로 되돌리지 않는다.
        이름 사전 값은 30자에서 잘려 오므로 29자 이하만 받는다."""
        if not self.enabled:
            return {"added": 0, "changed": 0, "same": 0, "rejected": 0, "kept": 0}
        pairs = {}
        for k, v in (names or {}).items():
            m = re.fullmatch(r"g:([0-9]{1,8})", str(k))
            if m and isinstance(v, str):
                pairs[m.group(1)] = v
        if not pairs:
            return {"added": 0, "changed": 0, "same": 0, "rejected": 0, "kept": 0}
        try:
            return CW.merge_addon(self.sidecar, pairs, time.strftime("%Y-%m-%d", time.localtime(self.clock())),
                                  max_len=CW.LEARN_NAME_MAX, add_only=True)
        except (CW.WdbError, OSError) as e:
            self.say(f"[NPC 이름] 오류: 이름 사전 옮기기 실패 ({type(e).__name__})")
            return {"error": type(e).__name__}

    def tick(self, now: float | None = None) -> None:
        now = self.mono() if now is None else now
        with self.lock:
            if self.pending and now - self._last_save >= SAVE_SEC:
                self._flush()
                self._write_status()
                self._last_save = now

    def close(self) -> None:
        if not self.enabled:
            return
        with self.lock:
            self._flush()
            self._write_status()

    def _write_status(self) -> None:
        self.st["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(self.clock()))
        self.st["ids_failed"] = len(self.st["failed_ids"])
        if self.queue is not None:
            self.st["ids_left"] = len(self.queue)
        try:
            write_json_atomic(self.status_path, self.st, indent=1)
        except OSError:
            pass

    def status_view(self) -> dict:
        with self.lock:
            v = {k: x for k, x in self.st.items() if k != "failed_ids"}
            v["ids_failed"] = len(self.st["failed_ids"])
            v["enabled"] = self.enabled
            return v

    # ---------- 프레임 ----------
    def on_hello(self, sid: str) -> None:
        with self.lock:
            self.sid = sid
            if self.skipped and self.queue is not None:   # 새 게임 세션: 건너뛴 id 를 다시 줄 수 있다
                self.queue = sorted(self.skipped) + self.queue
            self.skipped.clear()
            self.st["ids_skipped"] = 0
            if self.inflight is not None:            # /reload: 진행 중이던 묶음의 남은 id 는 큐 앞으로
                back = self._without_names(self.inflight["ids"])
                if self.queue is not None:
                    self.queue = back + [i for i in self.queue if i not in set(back)]
                self.inflight = None
                self.st["state"] = "idle"
                self.say(f"[NPC 이름] 게임 리로드로 묶음 중단 (남은 {len(back)}개는 다음 CP 에서 이어감)")

    def on_cp(self, sid: str, payload: dict) -> dict | None:
        """nn=1 인 CP 에만 답한다. 줄 일이 있으면 collect 레코드, 다 끝났으면 idle(nnd=1)을 쓰고 레코드를 돌려준다.
        nn 이 없거나 다른 세션이면 None(제목 수집 관리자가 답한다)."""
        if str(payload.get("nn", "")) != "1" or self.channel is None or not self.enabled:
            return None
        cpid = str(payload.get("cpid", ""))
        slot = _int(str(payload.get("slot", "")), 1, 256)
        if not CPID_RE.match(cpid) or slot is None:
            return None
        with self.lock:
            if self.sid is not None and sid != self.sid:
                return None
            if self.inflight is not None:     # 애드온은 묶음이 끝나야 CP 를 보낸다: 끝 알림(QS done)을 잃은 묶음이다
                self._on_done(self.inflight, {"why": "lost"})
            if self.queue is None:
                have = CW.read_sidecar(self.sidecar, strict=False)["names"]
                q = default_npc_ids(self.db_path, have, self.st["failed_ids"], self.skipped)
                if q is None:
                    # DB 가 없거나 읽지 못함: '끝남(nnd)'으로 답하지 않고 나중에 다시 묻게 한다(애드온 수집은 켜진 채로 남는다)
                    self.st["last_error"] = "대상 DB 를 읽지 못함(data/db/local.sqlite)"
                    self.say("[NPC 이름] 오류: 대상 DB 를 읽지 못해 대상을 고르지 못함, 나중에 다시 시도")
                    rec = {"status": "idle", "qid": cpid, "again": AGAIN_BUSY}
                    written = self.channel.reply(slot, rec)
                    self._write_status()
                    return rec if written else None
                self.queue = q
                self.say(f"[NPC 이름] 대상 {len(self.queue)}개 (한국어 이름이 빈 NPC, 사이드카·실패 제외)")
            if self.channel.question_active():
                rec = {"status": "idle", "qid": cpid, "again": AGAIN_BUSY}
            elif not self.queue:
                rec = {"status": "idle", "qid": cpid, "again": 0, "nnd": 1}
            else:
                batch, rest = self.queue[:BATCH_IDS], self.queue[BATCH_IDS:]
                rec = {"status": "collect", "qid": cpid, "cid": secrets.token_hex(4), "kind": KIND, "ids": batch,
                       "more": 1 if rest else 0, "left": len(rest), "t": int(self.clock())}
            written = self.channel.reply(slot, rec)
            if not written:
                self.say("[NPC 이름] 오류: CP 응답 슬롯 쓰기 실패")
                return None
            if rec["status"] == "collect":
                self.queue = rest
                self.inflight = {"cid": rec["cid"], "ids": list(batch), "frames": 0}
                self.st.update(state="running", batches=self.st["batches"] + 1, ids_sent=self.st["ids_sent"] + len(batch))
                self.say(f"[NPC 이름] 묶음 전송: id {len(batch)}개, 남은 {len(rest)}개 → 슬롯 {written[0]}~{written[-1]}")
            elif rec.get("nnd"):
                self.st["state"] = "done"
            self._write_status()
            return rec

    def on_names(self, sid: str, payload: dict) -> bool:
        """NAMES 의 g<id> 를 사이드카 대기열에 넣는다. 수집 프레임(nc 가 있음)이면 True(이름 사전에는 넣지 않는다).
        값은 이스케이프를 푼 원문 그대로 받고(자르지 않음) 검증은 client_wdb.merge_addon 이 한다(40자 이하).
        학습 프레임(nc 없음)의 이름은 애드온이 30자로 잘라 보내므로 29자를 넘으면 받지 않는다."""
        if not self.enabled:
            return False
        nc = str(payload.get("nc", ""))
        coll = bool(nc) and bool(CID_RE.match(nc))
        pairs = {}
        for k, v in payload.items():
            m = NAME_KEY_RE.match(str(k))
            if m and isinstance(v, str) and len(pairs) < 8:
                if not coll and len(CW.clean_name(v)[1] or "") > CW.LEARN_NAME_MAX:
                    with self.lock:
                        self.st["names_rejected"] += 1
                    continue
                pairs[int(m.group(1))] = v
        with self.lock:
            inf = self.inflight if (coll and self.inflight and self.inflight["cid"] == nc) else None
            if inf is not None:
                inf["frames"] += 1
            if coll:
                self.st["names_received"] += len(pairs)
            self.pending.update(pairs)
        return coll

    def on_qs(self, sid: str, payload: dict) -> bool:
        """이 관리자의 묶음(cid)에 대한 QS 면 처리하고 True."""
        if not self.enabled:
            return False
        cid, ev = str(payload.get("cid", "")), str(payload.get("ev", ""))
        with self.lock:
            inf = self.inflight
            if inf is None or cid != inf["cid"]:
                return False
            if ev == "done":
                self._on_done(inf, payload)
            return True

    def _without_names(self, ids: list) -> list:
        """사이드카(검증을 통과해 쓰인 이름)에 이름이 없는 id 만. 받은 이름을 먼저 쓴다."""
        self._flush()
        have = CW.read_sidecar(self.sidecar, strict=False)["names"]
        return [i for i in ids if str(i) not in have and i not in self.pending]

    def _on_done(self, inf: dict, payload: dict) -> None:
        why = str(payload.get("why", ""))
        fr = _int(str(payload.get("fr", "0")), 0, 100_000) or 0
        missing = max(0, fr - inf["frames"])
        self.st["frames_missing"] += missing
        rest = self._without_names(inf["ids"])
        skip = _int(str(payload.get("skip", "0")), 0, 100_000) or 0
        if why == "done" and not missing and skip:
            # 애드온이 건너뛴 id 가 있다(그 세션에서 이미 보낸 id 등). 어느 id 가 건너뛴 것인지 알 수 없으므로 실패로 세지 않고,
            # 같은 세션에서는 다시 주지 않는다(다시 줘도 또 건너뛴다). 다음 HELLO(리로드·재접속) 때 큐로 돌린다
            self.skipped.update(rest)
            self.st["ids_skipped"] = len(self.skipped)
        elif why == "done" and not missing:
            # 끝까지 돌았는데 이름이 없는 id: 실패(애드온이 3번 조회). 다시 요청하지 않는다
            fs = set(self.st["failed_ids"])
            self.st["failed_ids"] += [i for i in rest if i not in fs]
            self.st["failed_ids"] = self.st["failed_ids"][-FAILED_KEEP:]
        else:
            # 중간에 멈췄거나 프레임이 빠짐: 실패로 세지 않고 큐 앞으로 되돌린다
            if self.queue is not None:
                self.queue = rest + [i for i in self.queue if i not in set(rest)]
            if why in WHY_TEXT:
                self.st["last_error"] = WHY_TEXT[why]
            elif missing:
                self.st["last_error"] = f"NAMES 프레임 {missing}개 누락(해당 id 는 다시 요청)"
        self.inflight = None
        self.st["state"] = "idle"
        self._write_status()
        self.say(f"[NPC 이름] 묶음 끝({why}): 이름 {len(inf['ids']) - len(rest)}/{len(inf['ids'])}, "
                 f"남은 {len(self.queue) if self.queue is not None else '?'}, 실패 누적 {len(self.st['failed_ids'])}")


def attach(svc, repo: "Path | str | wask_paths.Paths", channel, db_path: Path | None, env=None):
    """개발 스위치가 켜져 있을 때만 수집기를 만들어 svc.npcn 에 붙이고 이름 사전의 g:<id> 를 사이드카로 옮긴다(한 번).
    꺼져 있으면 아무것도 하지 않고 None(svc.npcn 은 None 그대로: CP 의 nn, NAMES 의 g<id> 는 기존 경로로만 간다)."""
    if not dev_mode(env):
        return None
    c = NpcNameCollector(repo, channel=channel, say=lambda m: svc._say(m), db_path=db_path, enabled=True)
    svc.npcn = c
    imp = c.import_names_ko(svc.names.snapshot())
    return c, imp


def reset_failed(status_path: Path) -> int:
    """실패한 id 목록을 비운다(서비스를 끈 뒤에). 비운 개수를 준다. 서비스는 시작할 때 이 파일의 실패 목록을 읽는다."""
    st = _read_json(status_path) if Path(status_path).is_file() else None
    if not isinstance(st, dict):
        return 0
    n = len(st.get("failed_ids") or [])
    st["failed_ids"], st["ids_failed"] = [], 0
    write_json_atomic(Path(status_path), st, indent=1)
    return n


def main(argv=None) -> int:
    """상태 보기: python -X utf8 -m wask.npc_names [--repo PATH] [--reset-failed]   (tools/wowf_ask 폴더에서)
    --reset-failed: 실패한 id 를 다시 요청하게 비운다(서비스를 끈 뒤에 실행)."""
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=str(wask_paths.DEV_REPO))
    ap.add_argument("--reset-failed", action="store_true", help="실패한 id 목록을 비움(서비스를 끈 뒤에)")
    a = ap.parse_args(argv)
    p = wask_paths.Paths.dev(a.repo).collect_dir / "npc_names_status.json"
    if a.reset_failed:
        print(f"실패한 id {reset_failed(p)}개를 비웠습니다. 서비스를 다시 켜면 다시 요청합니다")
        return 0
    st = _read_json(p) if p.is_file() else None
    if isinstance(st, dict):
        st = {k: v for k, v in st.items() if k != "failed_ids"} | {"ids_failed": len(st.get("failed_ids") or [])}
    print(json.dumps(st or {"state": "없음"}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
