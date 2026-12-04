"""wowf.io(와우 포에버 비공식 팬 사이트) 질문별 소량 조회. 표준 라이브러리만 쓴다. docs/results/mount-cost-audit.md 8절, NOTICE.md.

- 용도: 로컬 DB 와 forever_note 에 근거가 없을 때 한 페이지에서 사실 몇 줄(수치, 이름)을 읽어 출처(URL, 조회 시각)와 함께 돌려준다.
  탈것·타기 훈련비(/ko/level-up/mounts)와 포에버 전용 정보(새 소식, 아이템·퀘스트 도감)의 교차 확인과 보강에 쓴다.
- 이용 조건(2026-12-05 확인): robots.txt 는 /players/ 아래만 막는다. 이용약관은 출처를 밝힌 인용은 허용하고, 통째 복제와 자동 대량 수집·재게시,
  짧은 시간의 많은 요청을 금지한다. 그래서 허용 경로 목록만 열고, /players/ 는 거부하고, 요청 간격(MIN_INTERVAL_S)과 디스크 캐시(TTL_S)를 두고,
  결과는 본문 앞부분의 짧은 사실 줄로 자른다(MAX_FACT_BYTES). 사이트를 훑거나 DB 에 적재하지 않는다.
- User-Agent 에는 프로젝트 이름만 넣는다(개인 정보, 연락처 없음).
"""
from __future__ import annotations

import hashlib
import html
import json
import os
import re
import threading
import time
from pathlib import Path

BASE = "https://wowf.io"
UA = "wowf-ask/1.0 (wow-f personal addon backend)"
TIMEOUT_S = 4.5               # 간격 대기 + 시간 제한이 워치독 wowlocal 한도(8초)보다 짧아야 정직한 오류가 모델에 간다
MIN_INTERVAL_S = 2.0             # 같은 PC 에서 연속 요청 사이 최소 간격(프로세스 사이도 캐시 폴더의 기록 파일로 지킨다)
TTL_S = 24 * 3600                # 성공 응답 캐시
FAIL_TTL_S = 600                 # 실패(404 등) 캐시
MAX_BODY_BYTES = 2 * 1024 * 1024
MAX_FACT_BYTES = 3000
MAX_FACT_LINES = 60
# 허용 경로(한국어 페이지만). 질문 하나에 필요한 페이지 단위로만 연다. /players/ 와 그 밖의 경로는 거부한다.
ALLOWED = [re.compile(p) for p in (
    r"/ko/level-up/(?:mounts|zones)",
    r"/ko/(?:items|quests)/\d{1,7}",
    r"/ko/news/[a-z0-9-]{1,80}",
    r"/ko/(?:races|zones|legacy|professions|pvp)(?:/[a-z0-9-]{1,60}){0,2}",
)]
DENIED = re.compile(r"(?:^|/)players(?:/|$)")
TERMS_NOTE = ("wowf.io 는 비공식 팬 사이트다(Blizzard 무관). 답에는 사실(수치, 이름)만 쓰고 출처 'wowf.io'와 URL 을 밝힌다. "
              "문장을 통째로 옮기지 않는다. 등급은 community(팬 사이트 정리, 포에버 클라이언트 확인 전)다.")
_lock = threading.Lock()


class WowfIoError(Exception):
    """모델에 보일 짧은 문장을 담는다."""


def check_path(path) -> str:
    """허용 경로면 정규화한 경로를, 아니면 WowfIoError. 쿼리·조각·상위 경로·다른 호스트는 받지 않는다."""
    if not isinstance(path, str) or not path.strip() or len(path) > 120:
        raise WowfIoError("path 는 1~120자 문자열이어야 합니다(예: /ko/level-up/mounts).")
    p = path.strip()
    if p.startswith(BASE):
        p = p[len(BASE):]
    p = p.rstrip("/") or "/"
    if DENIED.search(p):
        raise WowfIoError("wowf.io 의 /players/ 경로(캐릭터·길드 정보)는 조회하지 않습니다.")
    if any(c in p for c in "?#%\\") or ".." in p or not p.startswith("/ko/"):
        raise WowfIoError("허용되지 않은 경로입니다. /ko/ 로 시작하는 허용 경로만 엽니다.")
    if not any(rx.fullmatch(p) for rx in ALLOWED):
        raise WowfIoError("허용 목록에 없는 경로입니다: /ko/level-up/mounts, /ko/items/<id>, /ko/quests/<id>, /ko/news/<slug>, "
                          "/ko/races, /ko/zones, /ko/legacy, /ko/professions, /ko/pvp 아래만 엽니다.")
    return p


def _money(label: str) -> str:
    out = []
    for n, u in re.findall(r"(\d+)\s*([gsc])", label):
        out.append(n + {"g": "골드", "s": "실버", "c": "코퍼"}[u])
    return " ".join(out) or label


def extract(page: str) -> tuple[str | None, list[str]]:
    """HTML → (제목, 본문 사실 줄). <main> 안만 보고, 표는 행마다 한 줄, 동전 아이콘 금액은 'N골드'로 바꾼다."""
    i, j = page.find("<main"), page.find("</main>")
    body = page[i:j] if 0 <= i < j else page
    body = re.sub(r"<(script|style|svg|noscript)[\s\S]*?</\1>", " ", body)
    body = re.sub(r'<span class="inline-flex items-center gap-0\.5">\d+<img[^>]*coin-\w+\.png[^>]*/?></span>', "", body)
    body = re.sub(r'<span[^>]*aria-label="([^"]+)"[^>]*role="img"[^>]*>', lambda m: " " + _money(m.group(1)) + " ", body)
    m = re.search(r"<h1[^>]*>([\s\S]*?)</h1>", body)
    title = html.unescape(re.sub(r"<[^>]+>", " ", m.group(1))).split() if m else None
    body = re.sub(r"</(?:td|th)>", " | ", body)
    body = re.sub(r"<br\s*/?>|</(?:tr|p|li|h[1-6]|dt|dd|section|table)>", "\n", body)
    body = re.sub(r"<[^>]+>", " ", body)
    lines, seen = [], set()
    for raw in html.unescape(body).split("\n"):
        s = re.sub(r"\s+", " ", raw.replace("\xa0", " ")).strip(" |")
        s = re.sub(r"(?:\s*\|\s*)+", " | ", s)
        if len(s) < 2 or (lines and s == lines[-1]) or s.startswith("광고"):
            continue                                     # 바로 앞 줄과 같은 줄만 뺀다(표의 같은 값 행은 종족마다 남긴다)
        lines.append(s[:200])
    out, size = [], 0
    for s in lines[:MAX_FACT_LINES]:
        size += len(s.encode("utf-8")) + 4
        if size > MAX_FACT_BYTES:
            break
        out.append(s)
    return (" ".join(title) if title else None), out


def _default_get(url: str, timeout: float) -> tuple[int, str]:
    import urllib.error
    import urllib.request
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html", "Accept-Language": "ko"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read(MAX_BODY_BYTES).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, ""


class WowfIo:
    """허용 경로 한 페이지 조회. get(url, timeout) -> (status, html) 와 clock, sleep 은 시험에서 바꾼다."""

    def __init__(self, cache_dir: Path | None = None, get=None, clock=time.time, sleep=time.sleep,
                 min_interval: float = MIN_INTERVAL_S, ttl: float = TTL_S, timeout: float = TIMEOUT_S):
        self.cache_dir = Path(cache_dir) if cache_dir else None
        self.get = get or _default_get
        self.clock, self.sleep = clock, sleep
        self.min_interval, self.ttl, self.timeout = min_interval, ttl, timeout
        self._last = 0.0

    def _cache_file(self, path: str) -> Path | None:
        return self.cache_dir / (hashlib.sha256(path.encode()).hexdigest()[:24] + ".json") if self.cache_dir else None

    def _stamp(self) -> Path | None:
        return self.cache_dir / "_last_request" if self.cache_dir else None

    def _wait_turn(self) -> None:
        last = self._last
        st = self._stamp()
        if st and st.is_file():
            try:
                last = max(last, float(st.read_text(encoding="utf-8") or 0))
            except (OSError, ValueError):
                pass
        wait = last + self.min_interval - self.clock()
        if wait > 0:
            self.sleep(wait)
        self._last = self.clock()
        if st:
            try:
                st.parent.mkdir(parents=True, exist_ok=True)
                st.write_text(str(self._last), encoding="utf-8")
            except OSError:
                pass

    def lookup(self, path) -> dict:
        p = check_path(path)
        url = BASE + p
        cf = self._cache_file(p)
        now = self.clock()
        if cf and cf.is_file():
            try:
                c = json.loads(cf.read_text(encoding="utf-8"))
                if now - c["t"] < (self.ttl if c.get("ok") else FAIL_TTL_S):
                    if not c.get("ok"):
                        raise WowfIoError(c.get("err") or "wowf.io 에서 확인하지 못했습니다.")
                    return {**c["res"], "cached": True}
            except (OSError, ValueError, KeyError, TypeError):
                pass
        with _lock:
            self._wait_turn()
            try:
                status, page = self.get(url, self.timeout)
            except Exception as e:                       # 시간 초과·연결 실패는 정직하게 '확인하지 못함'
                raise WowfIoError(f"wowf.io 를 확인하지 못했습니다({type(e).__name__}). 이 출처로는 확인하지 못했다고 답합니다.")
        if status != 200 or not page:
            err = f"wowf.io 에 이 페이지가 없거나 열리지 않았습니다(HTTP {status}). 이 출처로는 확인하지 못했다고 답합니다."
            self._save(cf, {"t": now, "ok": False, "err": err})
            raise WowfIoError(err)
        title, facts = extract(page)
        res = {"source": "wowf.io", "url": url, "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)),
               "status": "community", "title": title, "facts": facts, "facts_truncated": len(facts) >= MAX_FACT_LINES}
        self._save(cf, {"t": now, "ok": True, "res": res})
        return {**res, "cached": False}

    @staticmethod
    def _save(cf: Path | None, obj: dict) -> None:
        if not cf:
            return
        try:
            cf.parent.mkdir(parents=True, exist_ok=True)
            tmp = cf.with_suffix(".tmp")
            tmp.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, cf)
        except OSError:
            pass
