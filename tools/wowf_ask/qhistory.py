"""질의 ID로 다시 찾기: 영구 질의 기록(최근 N건), 서비스 로그 링 버퍼, ID 해석.

- 질의 기록 `data/ask/queries.jsonl`(gitignore): 끝난 질의의 **화이트리스트 필드만** 한 줄씩 덧붙인다.
  질문 원문, 맥락 문장(좌표 포함 가능), 게임 호출 결과, 근거 문장, 사실 본문은 넣지 않는다.
  줄 수가 상한의 2배를 넘으면 최근 N건으로 다시 쓴다. 한 줄은 REC_MAX_BYTES 이하.
- 로그 링: `_say` 한 줄을 (시각, 수준, 콘솔 문장, 대시보드 문장)으로 최근 LOG_MAX 줄 보관(메모리 전용).
- ID: 대시보드 ID `<sid 앞 6자>-<n>`(충돌하면 뒤에 b, c… 접미사), 로그·비용 ID `<sid 해시 6자>-<n>`,
  애드온 원본 `<sid 8자>-<n>` 모두 같은 레코드로 풀린다(대소문자 무시).
"""
from __future__ import annotations

import collections
import hashlib
import json
import os
import re
import threading
from pathlib import Path

PERSIST_MAX = 200
REC_MAX_BYTES = 32 * 1024
LOG_MAX = 2000
REC_LOG_MAX = 40

# 영구 기록에 남기는 필드(질문 원문·맥락 문장·rpc·facts·steps·evidence_index·report 본문은 제외)
PERSIST_KEYS = ("qid", "base_id", "log_id", "n", "intent", "status", "cached", "conf", "t_recv", "t_done", "ms", "cost_usd",
                "lines", "headline", "zone", "level", "class", "race", "faction", "has_text", "err", "answers",
                "ttfa_ms", "ttff_ms", "demoted", "salvaged", "stall", "stages", "tools", "key_hash", "turn",
                "history_turns", "tier_runs", "progress_log", "timing", "calls", "plan", "marks", "stage_limits",
                "stall_events", "local_only", "link_conflict", "slots", "grounding", "log", "rpc_n")
# 무거워질 수 있는 목록: 한 줄 상한을 넘으면 이 순서로 줄인다
_SHRINK = ("calls", "progress_log", "stage_limits", "log", "answers", "lines")
_ANSWER_KEYS = ("n", "tier", "ms", "cost_usd", "conf", "lines")
_GR_KEYS = ("ratio", "sentence_ratio", "n_claims", "n_supported", "n_unsupported", "n_contradicted", "ms")
_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
# 메시지 ID(계약 28절) `<스레드 코드>-<일련번호>`: 대문자·숫자 1~6자, 3자리 이상 번호. 알파벳은 애드온 한 곳
# (Chat/MsgId.lua A.MSGID_ALPHABET)에서 정하고 여기서는 모양만 본다(알파벳을 바꿔도 서비스는 그대로).
MSG_ID_RE = re.compile(r"^[A-Z0-9]{1,6}-\d{3,9}$")
_MSG_KEY_RE = re.compile(r"^([A-Za-z0-9]{1,6})-(\d{3,9})([A-Za-z]?)$")


def sid_hash(sid: str) -> str:
    return hashlib.sha256(sid.encode()).hexdigest()[:6]


def grounding_summary(g) -> dict | None:
    """근거 검증 요약(수치만). 주장 문장·근거 참조(verdicts)는 버린다."""
    if not isinstance(g, dict):
        return None
    return {k: g.get(k) for k in _GR_KEYS if k in g}


def persist_view(rec: dict) -> dict:
    """영구 기록용 사본: 화이트리스트 필드만, 근거 검증은 요약만, rpc 는 건수만."""
    out = {k: rec.get(k) for k in PERSIST_KEYS if rec.get(k) is not None}
    if "grounding" in out:
        out["grounding"] = grounding_summary(out["grounding"])
    if isinstance(rec.get("rpc"), list):
        out["rpc_n"] = len(rec["rpc"])
    if isinstance(out.get("answers"), list):   # noted(상태 메모) 등은 남기지 않는다
        out["answers"] = [{k: a.get(k) for k in _ANSWER_KEYS if k in a} for a in out["answers"] if isinstance(a, dict)]
    return out


def _fit(rec: dict, limit: int = REC_MAX_BYTES) -> str:
    """한 줄 JSON 이 limit 바이트 이하가 되게 무거운 목록을 뒤에서부터 줄인다."""
    rec = dict(rec)
    line = json.dumps(rec, ensure_ascii=False)
    for k in _SHRINK:
        items = list(rec.get(k) or [])
        while items and len(line.encode("utf-8")) > limit:
            items = items[:len(items) // 2] if len(items) > 4 else items[:-1]
            rec[k] = items
            rec["trimmed"] = True
            line = json.dumps(rec, ensure_ascii=False)
    if len(line.encode("utf-8")) > limit:   # 그래도 크면 핵심 필드만
        rec = {k: rec.get(k) for k in ("qid", "log_id", "n", "intent", "status", "t_recv", "t_done", "ms",
                                         "err", "cost_usd", "cached", "conf")}
        rec["trimmed"] = True
        line = json.dumps(rec, ensure_ascii=False)
    return line


class RecordFile:
    """끝난 질의의 영구 기록(JSONL). 상한 maxn 건, 파일은 2*maxn 줄을 넘으면 압축."""

    def __init__(self, path: Path | str, maxn: int = PERSIST_MAX):
        self.path = Path(path)
        self.maxn = maxn
        self.lock = threading.Lock()
        self.lines = 0

    def load(self) -> list[dict]:
        """최근 maxn 건(같은 qid 는 마지막 것). 깨진 줄은 건너뛴다."""
        try:
            raw = self.path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            return []
        self.lines = len(raw)
        recs: collections.OrderedDict = collections.OrderedDict()
        for ln in raw:
            try:
                r = json.loads(ln)
            except ValueError:
                continue
            if isinstance(r, dict) and isinstance(r.get("qid"), str):
                recs.pop(r["qid"], None)
                recs[r["qid"]] = r
        return list(recs.values())[-self.maxn:]

    def append(self, rec: dict) -> None:
        line = _fit(persist_view(rec))
        with self.lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.path, "a", encoding="utf-8", newline="\n") as f:
                f.write(line + "\n")
            self.lines += 1
            if self.lines > self.maxn * 2:
                self._compact()

    def _compact(self) -> None:
        keep = self.load()
        tmp = self.path.with_name(self.path.name + ".tmp")
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            for r in keep:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        os.replace(tmp, self.path)
        self.lines = len(keep)


def id_pattern(ids) -> re.Pattern | None:
    """ID 들이 낱말로 들어 있는 줄을 찾는 정규식(AbCd12-1 이 AbCd12-12 에 걸리지 않게)."""
    ids = [i for i in ids if i]
    if not ids:
        return None
    return re.compile(r"(?<![A-Za-z0-9_-])(?:" + "|".join(re.escape(i) for i in ids) + r")(?![A-Za-z0-9_])")


class LogRing:
    """서비스 로그 최근 maxlen 줄(메모리). 질문 원문은 원래 로그에 없다(_say 규칙)."""

    def __init__(self, maxlen: int = LOG_MAX):
        self.buf: collections.deque = collections.deque(maxlen=maxlen)
        self.lock = threading.Lock()

    def add(self, t: float, level: str, msg: str, pub: str | None = None) -> None:
        with self.lock:
            self.buf.append((t, level, msg, pub))

    def find(self, ids, limit: int = REC_LOG_MAX) -> list[dict]:
        """ID 가 들어간 줄. 대시보드 문장(pub)이 있으면 그것을 쓴다(대시보드 ID 표기)."""
        pat = id_pattern(ids)
        if pat is None:
            return []
        with self.lock:
            rows = list(self.buf)
        out = [{"t": round(t, 3), "level": lv, "msg": pub if pub is not None else msg}
               for t, lv, msg, pub in rows if pat.search(msg) or (pub is not None and pat.search(pub))]
        return out[-limit:]


def norm_msg_id(key: str) -> str:
    """메시지 ID 모양의 입력을 정규 표기로: 코드는 대문자, 충돌 접미사(b, c, …)는 소문자. 그 밖은 그대로."""
    m = _MSG_KEY_RE.match((key or "").strip())
    if not m:
        return (key or "").strip()
    return f"{m.group(1).upper()}-{m.group(2)}{m.group(3).lower()}"


def candidates(key: str) -> tuple[str, set]:
    """조회 문자열 → (키, 같은 질의를 가리킬 수 있는 소문자 별칭들).
    애드온 원본 `<sid 8자>-<n>` 이면 대시보드 ID `<앞 6자>-<n>` 과 로그 ID `<해시 6자>-<n>` 도 넣는다."""
    k = (key or "").strip()
    alts = {k.lower()}
    m = re.match(r"^([A-Za-z0-9]{7,})-(\d+)$", k)
    if m:
        alts.add(f"{m.group(1)[:6]}-{m.group(2)}".lower())
        alts.add(f"{sid_hash(m.group(1))}-{m.group(2)}")
    return k, alts


def valid_id(key: str) -> bool:
    return bool(_ID_RE.match(key or ""))


def resolve(records, key: str) -> tuple[dict | None, list[str]]:
    """ID → (레코드, 같은 ID 로 풀린 다른 대시보드 ID). 규칙:
    - 접미사가 붙은 ID(`AbCd12-1b`)를 정확히 주면 그 레코드.
    - 그 밖(접미사 없는 ID, 로그 ID, 애드온 원본 qid, 대소문자 차이)은 일치하는 것 중 **가장 최근** 레코드, 나머지는 목록으로.
      게임 화면은 접미사를 모르므로 `AbCd12-1` 은 접미사 형제(`AbCd12-1b` …)까지 후보에 넣는다."""
    k, alts = candidates(key)
    recs = [r for r in records if isinstance(r, dict)]
    # 대소문자: 적힌 그대로 → 메시지 ID 정규 표기(코드 대문자) → 대소문자 무시 순. 호환 형식 ID 는 대소문자가 섞여
    # 있어(`AbCd12-1` 과 `abcd12-1` 은 다른 세션일 수 있다) 적힌 그대로 맞는 것이 먼저다.
    keys = [k] + ([norm_msg_id(k)] if norm_msg_id(k) != k else [])
    for kk in keys:
        for r in recs:
            if r.get("qid") == kk and r.get("base_id") and r.get("base_id") != kk:
                return r, []
    hits = []
    for kk in keys:
        hits = [r for r in recs if kk in (r.get("qid"), r.get("log_id"), r.get("base_id"))]
        if hits:
            break
    if not hits:
        hits = [r for r in recs if str(r.get("qid") or "").lower() in alts or str(r.get("log_id") or "").lower() in alts
                or str(r.get("base_id") or "").lower() in alts]
    if not hits:
        return None, []
    hits.sort(key=lambda r: r.get("t_recv") or 0)
    return hits[-1], [r.get("qid") for r in hits[:-1]]
