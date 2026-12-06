"""L1 스레드 메모리 (계약 26.1~26.3, docs/19 5.2~5.6). 서비스가 유일한 작성자다.

파일: data/ask/threads/<tid>.json (mode="disk") 또는 프로세스 메모리(mode="ram").
읽기는 그 tid 파일 하나만 연다(스레드 격리). 모델 호출 없음, 결정적 기록만.
원격으로 보내지 않는다. 프롬프트로 나가는 것은 assemble() 결과뿐(러너가 블록으로 만든다).
로그에는 tid 와 건수만 남기고 질문·답 본문은 남기지 않는다(호출자 책임, 이 모듈은 로그를 쓰지 않는다).
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path

from wask.qhistory import THREAD_CODE  # noqa: E402  대화 식별자 = 질의 ID 의 스레드 코드(계약 28절)

TID_RE = re.compile(r"^(?:" + THREAD_CODE + r"|default)\Z")
DEFAULT_TID = "default"
TURNS_MAX = 4                 # 계약 26.1: 이전 대화는 최근 4턴(5번째부터 요지 줄로)
try:  # 러너(Q) 상수와 맞춘다: claude_runner.THREAD_TURNS
    import wask.claude_runner as _cr
    TURNS_MAX = int(getattr(_cr, "THREAD_TURNS", TURNS_MAX))
except Exception:
    pass
THREADS_MAX = 15              # 계약 24.2/26.4: 최근 사용한 스레드 15개(LRU). 서비스 쪽 유일한 정의(retention 이 가져다 쓴다).
                              # 애드온 dev/WowfAsk/Chat/Chat.lua A.THREAD_MAX 와 같아야 한다(test_memory 가 확인)
Q_MAX, A_MAX = 200, 400
DIGEST_MAX, DIGEST_Q = 10, 60
ENT_MAX = 24
OPEN_MAX = 5
TITLE_MAX = 24
PROMPT_MAX_CHARS_FALLBACK = 4550   # 러너가 상수를 노출하지 않을 때만 쓴다
ENT_KINDS = ("a", "m", "q", "g", "i", "s")
_CTRL = re.compile(r"[\x00-\x1f\x7f]+")


def valid_tid(tid) -> bool:
    """스레드 코드 또는 소문자 default 만(norm_tid 가 돌려주는 값과 같은 집합). 대문자 DEFAULT, 끝 개행은 받지 않는다."""
    return isinstance(tid, str) and bool(TID_RE.fullmatch(tid)) and (tid == DEFAULT_TID or tid.lower() != DEFAULT_TID)


def norm_tid(tid) -> str | None:
    """Q 프레임의 tid 를 정규화한다. 없거나 빈 값이면 default, 형식이 틀리면 None."""
    t = str(tid or "").strip()
    if not t or t.lower() == DEFAULT_TID:
        return DEFAULT_TID
    t = t.upper()
    return t if valid_tid(t) else None


def _clean(s, n: int) -> str:
    s = _CTRL.sub(" ", str(s or "")).strip()
    return s if len(s) <= n else s[: n - 1] + "…"


def _same_q(a: str, b: str) -> bool:
    f = lambda s: re.sub(r"[\s?!.,~]+", "", s or "")  # noqa: E731
    return bool(a) and f(a) == f(b)


def _write_atomic(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    for i in range(10):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:   # Windows: 읽는 중이면 잠깐 기다림
            time.sleep(0.02 * (i + 1))
    try:
        tmp.unlink()
    except OSError:
        pass
    raise PermissionError(f"replace failed: {path.name}")


def new_thread(tid: str, now: float, title: str = "") -> dict:
    return {"v": 1, "tid": tid, "title": _clean(title, TITLE_MAX), "created": int(now), "updated": int(now),
            "pids": [], "tn": 0, "turns": [], "digest": [], "entities": {}, "unresolved": []}


class ThreadStore:
    """스레드 메모리 저장소. 모든 공개 메서드는 스레드 안전하다."""

    def __init__(self, root: Path | None, mode: str = "disk", clock=time.time):
        self.mode = mode if mode in ("disk", "ram") else "disk"
        self.root = Path(root) if root else None
        if self.root is None:
            self.mode = "ram"
        self.clock = clock
        self.lock = threading.RLock()
        self._ram: dict = {}

    # ---------- 저수준 ----------
    def path(self, tid: str) -> Path:
        return self.root / f"{tid}.json"

    def _read(self, tid: str) -> dict | None:
        if not valid_tid(tid):
            return None
        if self.mode == "ram":
            th = self._ram.get(tid)
            return json.loads(json.dumps(th)) if th else None
        p = self.path(tid)
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None    # 없거나 깨졌으면 맥락 없이 진행
        return d if isinstance(d, dict) and d.get("tid") == tid else None

    def _save(self, th: dict) -> None:
        if self.mode == "ram":
            self._ram[th["tid"]] = json.loads(json.dumps(th))
            return
        _write_atomic(self.path(th["tid"]), th)

    def tids(self) -> list[str]:
        with self.lock:
            if self.mode == "ram":
                return sorted(self._ram)
            if not self.root.is_dir():
                return []
            return sorted(p.stem for p in self.root.glob("*.json") if valid_tid(p.stem))

    def other_files(self) -> list[Path]:
        """이름이 스레드 코드 모양이 아닌 스레드 파일(`msgIdV` 로 버린 대화의 8자리 16진 tid 등, 계약 28.3).
        목록·조립에는 나오지 않고 보관 정리·`--forget` 만 지운다."""
        with self.lock:
            if self.mode == "ram" or not self.root.is_dir():
                return []
            return sorted(p for p in self.root.glob("*.json") if not valid_tid(p.stem))

    def _unlink(self, p: Path) -> int:
        with self.lock:
            try:
                p.unlink()
                return 1
            except OSError:
                return 0

    def prune_other_files(self, before: float) -> int:
        """스레드 코드 모양이 아닌 스레드 파일 가운데 마지막 수정 시각(mtime)이 before 보다 이른 것을 지운다."""
        n = 0
        for p in self.other_files():
            try:
                old = p.stat().st_mtime < before
            except OSError:
                continue
            if old:
                n += self._unlink(p)
        return n

    # ---------- 읽기 ----------
    def load(self, tid: str) -> dict | None:
        with self.lock:
            return self._read(tid)

    def exists(self, tid: str) -> bool:
        return self.load(tid) is not None

    def assemble(self, tid: str, pid: str = "") -> dict | None:
        """러너 입력 thread={turns(최근 4), digest, entities, unresolved}를 만든다 (계약 26.2, 26.7). 비면 None.
        다른 캐릭터(pid4 가 다름)의 턴은 other=1 로 표지한다."""
        th = self.load(tid)
        if not th:
            return None
        p4 = (pid or "")[:4]
        turns = []
        for x in th.get("turns") or []:
            t = {"q": x.get("q", ""), "a": x.get("a", ""), "conf": x.get("conf")}
            if x.get("flag"):
                t["flag"] = x["flag"]
            if x.get("rq"):
                t["rq"] = x["rq"]
            if p4 and x.get("pid4") and x["pid4"] != p4:
                t["other"] = 1
            turns.append(t)
        out = {}
        if turns:
            out["turns"] = turns[-TURNS_MAX:]
        if th.get("digest"):
            out["digest"] = [{"q": d.get("q", ""), "ents": list(d.get("ents") or [])} for d in th["digest"]]
        if th.get("entities"):
            out["entities"] = {k: dict(v) for k, v in th["entities"].items()}
        if th.get("unresolved"):
            out["unresolved"] = [{"q": u.get("q", ""), "why": u.get("err")} for u in th["unresolved"]]
        return out or None

    def listing(self, days: float | None = None) -> list[dict]:
        """대시보드 /api/threads 용 [{tid, title, turns, updated, lru_rank, expires_in_days?}]. 최근 사용 순(lru_rank 1=가장 최근)."""
        now = self.clock()
        out = []
        for tid in self.tids():
            th = self.load(tid)
            if not th:
                continue
            d = {"tid": tid, "title": th.get("title") or "", "turns": len(th.get("turns") or []),
                 "updated": th.get("updated")}
            if days:
                d["expires_in_days"] = round(max(0.0, days - (now - (th.get("updated") or now)) / 86400), 1)
            out.append(d)
        out.sort(key=lambda d: -(d["updated"] or 0))
        for i, d in enumerate(out, 1):
            d["lru_rank"] = i
        return out

    def detail(self, tid: str) -> dict | None:
        """대시보드 /api/thread/<tid> 응답."""
        th = self.load(tid)
        if not th:
            return None
        return {"tid": tid, "title": th.get("title") or "", "created": th.get("created"), "updated": th.get("updated"),
                "turns": [{"q": x.get("q", "")[:Q_MAX], "a": x.get("a", "")[:A_MAX], "conf": x.get("conf"),
                           "qid": x.get("qid"), "pid4": x.get("pid4"), "t": x.get("t")}
                          for x in th.get("turns") or []],
                "entities": list((th.get("entities") or {}).values()),
                "digest": [d.get("q", "") for d in th.get("digest") or []],
                "unresolved": [{"q": u.get("q", ""), "err": u.get("err"), "t": u.get("t")}
                               for u in th.get("unresolved") or []]}

    def size_bytes(self) -> int:
        with self.lock:
            if self.mode == "ram":
                return sum(len(json.dumps(v, ensure_ascii=False).encode("utf-8")) for v in self._ram.values())
            total = 0
            for tid in self.tids():
                try:
                    total += self.path(tid).stat().st_size
                except OSError:
                    pass
            return total

    def updated_of(self, tid: str) -> tuple[float, int]:
        """retention 용 (updated, 크기). 읽지 못하면 updated 대신 파일 mtime."""
        th = self.load(tid)
        size = 0
        if self.mode == "disk":
            try:
                st = self.path(tid).stat()
                size = st.st_size
                if not th:
                    return st.st_mtime, size
            except OSError:
                return 0.0, 0
        else:
            size = len(json.dumps(th or {}, ensure_ascii=False).encode("utf-8"))
        return float((th or {}).get("updated") or 0), size

    # ---------- 쓰기 ----------
    def ensure(self, tid: str, title: str = "") -> bool:
        """스레드가 없으면 만든다. 새로 만들었으면 True."""
        if not valid_tid(tid):
            return False
        with self.lock:
            if self._read(tid) is not None:
                return False
            self._save(new_thread(tid, self.clock(), title))
            return True

    def touch(self, tid: str) -> bool:
        """updated 를 갱신해 LRU 순위를 올린다. 없으면 만든다."""
        if not valid_tid(tid):
            return False
        with self.lock:
            th = self._read(tid) or new_thread(tid, self.clock())
            th["updated"] = int(self.clock())
            self._save(th)
            return True

    def rename(self, tid: str, title: str) -> bool:
        if not valid_tid(tid):
            return False
        with self.lock:
            th = self._read(tid) or new_thread(tid, self.clock())
            th["title"] = _clean(title, TITLE_MAX)
            th["updated"] = int(self.clock())
            self._save(th)
            return True

    def clear(self, tid: str) -> int:
        """RESET tid: 턴·요지·대상·미해결을 비우고 파일은 남긴다. 지운 턴 수를 돌려준다."""
        if not valid_tid(tid):
            return 0
        with self.lock:
            th = self._read(tid)
            if th is None:
                return 0
            n = len(th.get("turns") or [])
            th.update(turns=[], digest=[], entities={}, unresolved=[], updated=int(self.clock()))
            self._save(th)
            return n

    def delete(self, tid: str) -> bool:
        if not valid_tid(tid):
            return False
        with self.lock:
            if self.mode == "ram":
                return self._ram.pop(tid, None) is not None
            try:
                self.path(tid).unlink()
                return True
            except FileNotFoundError:
                return False
            except PermissionError:   # 읽는 중이면 건너뜀(다음 정리 때)
                return False

    def forget_pid(self, pid: str) -> int:
        """--forget <pid>: 그 pid 가 낀 스레드를 전부 삭제한다. 넘치게 지우는 쪽이 안전하다."""
        p4 = (pid or "")[:4]
        n = 0
        for tid in self.tids():
            th = self.load(tid)
            if th and (pid in (th.get("pids") or []) or any(x.get("pid4") == p4 for x in th.get("turns") or [])):
                n += self.delete(tid)
        for p in self.other_files():   # 이름이 코드 모양이 아닌 파일도 같은 기준(파일 안의 pids·턴 pid4)
            try:
                th = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(th, dict) and (pid in (th.get("pids") or []) or any(isinstance(x, dict) and x.get("pid4") == p4 for x in th.get("turns") or [])):
                n += self._unlink(p)
        return n

    def forget_all(self) -> int:
        """--forget all: 스레드 메모리 파일을 전부 지운다. 스레드 코드 모양이 아닌 이름의 파일(tids() 에 나오지 않는 파일)도 포함."""
        n = sum(self.delete(t) for t in self.tids())
        return n + sum(self._unlink(p) for p in self.other_files())

    def record(self, tid: str, *, q: str, a: str = "", ok: bool = True, err: str | None = None,
               conf: str | None = None, qid: str = "", pid: str = "", tn: int | None = None, rq: str = "",
               gr: float | None = None, ents: list | None = None, title_hint: str = "") -> dict | None:
        """답을 슬롯에 쓴 뒤 한 번 호출한다(docs/19 5.4). ok=False 또는 err 이면 미해결로 기록한다.
        ents: [{k, id, n, role, map?, x?, y?}] (서버가 확인한 대상만)."""
        if not valid_tid(tid):
            return None
        q = _clean(q, Q_MAX)
        if not q:
            return None
        now = int(self.clock())
        with self.lock:
            th = self._read(tid) or new_thread(tid, now)
            if not th.get("title") and title_hint:
                th["title"] = _clean(title_hint, TITLE_MAX)
            th["tn"] = int(tn) if isinstance(tn, int) and tn > 0 else int(th.get("tn") or 0) + 1
            cur = th["tn"]
            if pid and pid not in th.setdefault("pids", []):
                th["pids"].append(pid)
            keys = []
            for e in ents or []:
                k = self._upsert_ent(th, e, cur)
                if k and k not in keys:
                    keys.append(k)
            if not ok or err:
                th["unresolved"] = [u for u in th.get("unresolved") or [] if not _same_q(u.get("q"), q)]
                th["unresolved"].append({"tn": cur, "q": q, "err": str(err or "error")[:40], "t": now})
                th["unresolved"] = th["unresolved"][-OPEN_MAX:]
            else:
                turn = {"tn": cur, "t": now, "pid4": (pid or "")[:4], "qid": qid, "q": q, "a": _clean(a, A_MAX),
                        "conf": conf, "ents": keys,
                        "flag": "uncertain" if conf == "low" or (gr is not None and gr < 0.5) else ""}
                if rq:
                    turn["rq"] = _clean(rq, 120)
                if gr is not None:
                    turn["gr"] = gr
                th.setdefault("turns", []).append(turn)
                while len(th["turns"]) > TURNS_MAX:
                    old = th["turns"].pop(0)
                    th.setdefault("digest", []).append({"tn": old.get("tn"), "q": _clean(old.get("q"), DIGEST_Q),
                                                        "ents": list(old.get("ents") or [])})
                th["digest"] = (th.get("digest") or [])[-DIGEST_MAX:]
                th["unresolved"] = [u for u in th.get("unresolved") or [] if not _same_q(u.get("q"), q)]
            th["updated"] = now
            self._save(th)
            return th

    @staticmethod
    def _upsert_ent(th: dict, e: dict, tn: int) -> str | None:
        k = e.get("k")
        if k not in ENT_KINDS:
            return None
        eid = e.get("id")
        n = _clean(e.get("n") or "", 40)
        if k == "m":
            if not n:
                return None
            key = f"m:{n}"
        else:
            try:
                eid = int(eid)
            except (TypeError, ValueError):
                return None
            key = f"{k}:{eid}"
        ents = th.setdefault("entities", {})
        cur = ents.get(key)
        if cur:
            cur["last"], cur["cnt"] = tn, int(cur.get("cnt") or 0) + 1
            if n and not cur.get("n"):
                cur["n"] = n
            if e.get("role") == "asked":
                cur["role"] = "asked"
        else:
            cur = {"k": k, "id": eid if k != "m" else None, "n": n, "first": tn, "last": tn, "cnt": 1,
                   "role": "asked" if e.get("role") == "asked" else "answered"}
            for f in ("map", "x", "y"):
                if k == "m" and e.get(f) is not None:
                    cur[f] = e[f]
            ents[key] = cur
        if len(ents) > ENT_MAX:   # last 가 오래된 것부터 뺀다
            for old in sorted(ents, key=lambda x: (ents[x].get("last") or 0, ents[x].get("cnt") or 0))[:len(ents) - ENT_MAX]:
                ents.pop(old, None)
        return key if key in ents else None


def entities_from_result(res: dict, question: str = "", answer: str = "", lexicon=None) -> list[dict]:
    """답의 refs/entities_used(서버가 확정한 ID)와 사전 일치 지역(a:<id>)으로 대상 목록을 만든다(모델 호출 없음)."""
    out, seen = [], set()

    def add(e):
        key = (e.get("k"), e.get("id") if e.get("k") != "m" else e.get("n"))
        if key not in seen:
            seen.add(key)
            out.append(e)

    for r in res.get("refs") or []:
        if not isinstance(r, dict):
            continue
        k = r.get("k")
        if k in ("q", "g", "i", "s") and str(r.get("id") or "").isdigit():
            add({"k": k, "id": int(r["id"]), "n": r.get("ko") or r.get("n") or "", "role": "answered"})
        elif k == "m":
            add({"k": "m", "n": r.get("ko") or r.get("n") or "", "map": r.get("map"), "x": r.get("x"),
                 "y": r.get("y"), "role": "answered"})
    if lexicon is not None:
        try:
            import wask.grounding as grounding
            for text, role in ((question, "asked"), (answer, "answered")):
                for sent in grounding.split_sentences(text or ""):
                    for m in grounding.find_mentions(sent, lexicon):
                        for c in m.cands[:1]:
                            if getattr(c, "kind", "") == "place" and str(c.id or "").isdigit():
                                add({"k": "a", "id": int(c.id), "n": c.name, "role": role})
        except Exception:
            pass
    return out


def prompt_max_chars() -> int:
    """미리보기 max_chars. 러너가 노출한 블록 합계 상한(Q 소유)을 쓰고, 없으면 러너의 블록별 상한 합 + 머리 몫."""
    try:
        import wask.claude_runner as cr
    except Exception:
        return PROMPT_MAX_CHARS_FALLBACK
    for name in ("THREAD_BLOCK_MAX_CHARS", "THREAD_BLOCKS_MAX", "THREAD_MAX_CHARS"):
        v = getattr(cr, name, None)
        if isinstance(v, int) and v > 0:
            return v
    parts = [getattr(cr, n, None) for n in ("THREAD_DIGEST_CHARS", "THREAD_ENT_CHARS", "THREAD_HIST_CHARS",
                                             "THREAD_OPEN_CHARS")]
    if all(isinstance(x, int) for x in parts):
        return sum(parts) + 200     # 블록 머리 4개와 줄바꿈 몫
    return PROMPT_MAX_CHARS_FALLBACK


def prompt_preview(store: ThreadStore, tid: str, pid: str = "") -> dict:
    """대시보드 미리보기용 {text, chars, max_chars}: 다음 질의에 붙을 블록. 러너의 검증·블록 함수를 그대로 쓴다."""
    th = store.assemble(tid, pid)
    text = ""
    if th:
        try:
            import wask.claude_runner as claude_runner
            v = claude_runner.validate_thread(th) if hasattr(claude_runner, "validate_thread") else th
            text = claude_runner.thread_blocks(v) if hasattr(claude_runner, "thread_blocks") else ""
        except Exception:
            text = ""
    return {"text": text, "chars": len(text), "max_chars": prompt_max_chars()}
