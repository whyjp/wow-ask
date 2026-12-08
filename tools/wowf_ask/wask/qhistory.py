"""질의 ID로 다시 찾기: 영구 질의 기록(최근 N건), 서비스 로그 링 버퍼, ID 해석.

- 질의 기록 `data/ask/queries.jsonl`(gitignore): 끝난 질의의 **화이트리스트 필드만** 한 줄씩 덧붙인다.
  질문 원문(`question`, QUESTION_MAX자 이하, 줄바꿈 평탄화)은 남긴다(사용자 결정: 이 PC 로컬에만 저장).
  맥락 문장(좌표 포함 가능), 게임 호출 결과, 근거 문장, 사실 본문은 넣지 않는다.
  줄 수가 상한의 2배를 넘으면 최근 N건으로 다시 쓴다. 한 줄은 REC_MAX_BYTES 이하.
- 로그 링: `_say` 한 줄을 (시각, 수준, 콘솔 문장, 대시보드 문장)으로 최근 LOG_MAX 줄 보관(메모리 전용).
- ID: 질의 ID 는 메시지 ID `<스레드 코드>-<일련번호>` 하나다(계약 28절). 애드온 전송 키, 서비스 내부 키, 대시보드,
  이 기록, 비용 기록, 로그가 모두 같은 값을 쓴다. 이 모양이 아닌 줄은 읽을 때 건너뛴다.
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
QUESTION_MAX = 200   # claude_runner.MAX_TEXT_CHARS 와 같다(검증을 거친 값이라 보통 이미 이 안이다)

# 영구 기록에 남기는 필드(맥락 문장·rpc·facts·steps·evidence_index·report 본문은 제외)
PERSIST_KEYS = ("question", "qid", "n", "intent", "status", "cached", "conf", "t_recv", "t_done", "ms", "cost_usd",
                "lines", "headline", "zone", "level", "class", "race", "faction", "has_text", "err", "answers",
                "ttfa_ms", "ttff_ms", "demoted", "salvaged", "stall", "stages", "tools", "key_hash", "turn",
                "history_turns", "tier_runs", "progress_log", "timing", "calls", "plan", "marks", "stage_limits",
                "stall_events", "local_only", "link_conflict", "slots", "grounding", "log", "rpc_n",
                "profile")     # playground 의 사용자 정보 선택 표시({"used", "id6"}). 상태 값은 기록하지 않는다
# 무거워질 수 있는 목록: 한 줄 상한을 넘으면 이 순서로 줄인다
_SHRINK = ("calls", "progress_log", "stage_limits", "log", "answers", "lines")
_ANSWER_KEYS = ("n", "tier", "ms", "cost_usd", "conf", "lines")
_GR_KEYS = ("ratio", "sentence_ratio", "n_claims", "n_supported", "n_unsupported", "n_contradicted", "ms")
# 질의 ID(계약 28절) `<스레드 코드>-<일련번호>`: 대문자·숫자 6~7자, 3자리 이상 번호. 서비스 전체가 이 정규식 하나를 쓴다.
# 알파벳은 애드온 한 곳(Chat/MsgId.lua A.MSGID_ALPHABET)에서 정하고 여기서는 모양만 본다.
THREAD_CODE = r"[A-Z0-9]{6,7}"   # 스레드 코드 = 대화 식별자(tid). memory.TID_RE 도 이 모양을 쓴다
MSG_ID_RE = re.compile(r"^" + THREAD_CODE + r"-\d{3,9}\Z")   # \Z: 끝 개행을 받지 않는다


def sid_hash(sid: str) -> str:
    return hashlib.sha256(sid.encode()).hexdigest()[:6]


def grounding_summary(g) -> dict | None:
    """근거 검증 요약(수치만). 주장 문장·근거 참조(verdicts)는 버린다."""
    if not isinstance(g, dict):
        return None
    return {k: g.get(k) for k in _GR_KEYS if k in g}


def persist_view(rec: dict) -> dict:
    """영구 기록용 사본: 화이트리스트 필드만, 근거 검증은 요약만, rpc 는 건수만, 질문은 정리·상한."""
    out = {k: rec.get(k) for k in PERSIST_KEYS if rec.get(k) is not None}
    if "grounding" in out:
        out["grounding"] = grounding_summary(out["grounding"])
    if "question" in out:   # 질문 필드 정리: 문자열로, 짝 없는 서로게이트는 '?'(다른 필드는 _fit 이 같은 치환), 제어문자·줄바꿈은 공백, 상한
        q = str(out["question"]).encode("utf-8", "replace").decode("utf-8")
        q = re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f\x7f]", " ", q)).strip()[:QUESTION_MAX]
        if q:
            out["question"] = q
        else:
            del out["question"]
    if isinstance(rec.get("rpc"), list):
        out["rpc_n"] = len(rec["rpc"])
    if isinstance(out.get("answers"), list):   # noted(상태 메모) 등은 남기지 않는다
        out["answers"] = [{k: a.get(k) for k in _ANSWER_KEYS if k in a} for a in out["answers"] if isinstance(a, dict)]
    return out


def _utf8_safe(s: str) -> str:
    """UTF-8 로 못 쓰는 문자(짝 없는 서로게이트)를 '?' 로 바꾼다. 어느 필드에 있든 기록 쓰기가 UnicodeEncodeError 로 실패하지 않게."""
    return s.encode("utf-8", "replace").decode("utf-8")


def _fit(rec: dict, limit: int = REC_MAX_BYTES) -> str:
    """한 줄 JSON 이 limit 바이트 이하가 되게 무거운 목록을 뒤에서부터 줄인다. 결과는 UTF-8 로 쓸 수 있는 문자열."""
    rec = dict(rec)
    line = _utf8_safe(json.dumps(rec, ensure_ascii=False))
    for k in _SHRINK:
        items = list(rec.get(k) or [])
        while items and len(line.encode("utf-8")) > limit:
            items = items[:len(items) // 2] if len(items) > 4 else items[:-1]
            rec[k] = items
            rec["trimmed"] = True
            line = _utf8_safe(json.dumps(rec, ensure_ascii=False))
    if len(line.encode("utf-8")) > limit:   # 그래도 크면 핵심 필드만
        rec = {k: rec.get(k) for k in ("qid", "n", "intent", "status", "t_recv", "t_done", "ms",
                                         "err", "cost_usd", "cached", "conf", "question", "has_text") if k in rec}
        rec["trimmed"] = True
        line = _utf8_safe(json.dumps(rec, ensure_ascii=False))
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
            if isinstance(r, dict) and MSG_ID_RE.match(str(r.get("qid") or "")):   # 다른 모양의 줄은 건너뛴다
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
                f.write(_utf8_safe(json.dumps(r, ensure_ascii=False)) + "\n")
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

    def find(self, ids, limit: int = REC_LOG_MAX, since: float | None = None) -> list[dict]:
        """ID 가 들어간 줄. 대시보드 문장(pub)이 있으면 그것을 쓴다(개인 정보를 덜어 낸 문장).
        since: 이 시각(질의 접수 시각) 이후 줄만. 같은 질의 ID 를 다시 받은 경우(28.4) 이전 질의의 줄을 섞지 않는다."""
        pat = id_pattern(ids)
        if pat is None:
            return []
        with self.lock:
            rows = list(self.buf)
        out = [{"t": round(t, 3), "level": lv, "msg": pub if pub is not None else msg}
               for t, lv, msg, pub in rows if (since is None or t >= since)
               and (pat.search(msg) or (pub is not None and pat.search(pub)))]
        return out[-limit:]


def norm_id(key: str) -> str:
    """조회 입력 → 질의 ID 표기(앞뒤 공백 제거, 대문자). ID 는 대문자·숫자와 `-` 뿐이라 대문자로 맞추면 그대로 비교된다."""
    return (key or "").strip().upper()


def valid_id(key: str) -> bool:
    return bool(MSG_ID_RE.match(norm_id(key)))


def resolve(records, key: str) -> dict | None:
    """ID → 레코드(같은 ID 가 여럿이면 가장 최근 접수)."""
    k = norm_id(key)
    hits = [r for r in records if isinstance(r, dict) and r.get("qid") == k]
    if not hits:
        return None
    return max(hits, key=lambda r: r.get("t_recv") or 0)
