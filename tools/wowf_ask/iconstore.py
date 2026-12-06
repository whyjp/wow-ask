"""대시보드 아이콘 저장소: 아이콘 fileID → PNG (docs/12 5절, 계약 19.6 조건 준용). 표준 라이브러리 우선.

- 디스크 캐시 `<cache_dir>/f<fileID>.png`(영구). 있으면 네트워크를 쓰지 않는다.
- 없으면 wago.tools `/api/casc/<fileID>?version=1.60.1.71139` 에서 원본(BLP2)을 받아 PNG 로 바꿔 저장한다.
  고정 호스트, 리다이렉트는 같은 호스트만, UA `wowf-db/1.0 (personal use)`, 응답 512KB 상한, 매직 바이트 검사.
- 요청은 작업자 스레드 하나가 직렬 큐로 처리한다(동시 1건, 요청 사이 최소 1.25초). 같은 fileID 는 한 번만 받는다.
- 실패(HTTP 오류, 형식 불일치, 변환 실패)는 10분 음성 캐시. 호출자 대기 시간 초과는 실패가 아니다(작업은 계속되어
  디스크에 남는다).
- 프리페치하지 않는다. `warm` 명령은 사용자가 직접 실행할 때만 장비/가방/기술 아이콘을 순차로 받는다.

    python -X utf8 tools/wowf_ask/iconstore.py warm --from-profile <pid> [--max 60]

아이콘 이미지 권리는 Blizzard Entertainment 에 있다. 개인 PC 로컬 캐시 용도이며 배포하지 않는다.
"""
from __future__ import annotations

import argparse
import collections
import io
import os
import re
import sqlite3
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import wask.wask_paths as wask_paths

HERE = Path(__file__).resolve().parent
WAGO_HOST = "wago.tools"
WAGO_BUILD = "1.60.1.71139"
URL_FMT = "https://" + WAGO_HOST + "/api/casc/{fid}?version=" + WAGO_BUILD
USER_AGENT = "wowf-db/1.0 (personal use)"
MIN_INTERVAL = 1.25
NEG_TTL = 600.0
MAX_BYTES = 512 * 1024
FETCH_TIMEOUT = 20
MAX_PENDING = 64
FID_MIN, FID_MAX = 1, 10_000_000
_FID_RE = re.compile(r"^[1-9][0-9]{0,7}$")
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
BLP_MAGIC = b"BLP2"


def parse_fid(v) -> int | None:
    """fileID: 정수 1~10,000,000 만. 문자열은 앞자리 0, 부호, 공백 없이 숫자만."""
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        n = v
    elif isinstance(v, str) and _FID_RE.match(v):
        n = int(v)
    else:
        return None
    return n if FID_MIN <= n <= FID_MAX else None


def kind_of(data: bytes | None) -> str | None:
    if not data:
        return None
    if data[:8] == PNG_MAGIC:
        return "png"
    if data[:4] == BLP_MAGIC:
        return "blp"
    return None


# ---------------------------------------------------------------- 변환
def _pillow_png(blob: bytes) -> bytes | None:
    from PIL import Image  # ImportError 는 호출자가 순수 파이썬 경로로 넘긴다
    try:
        with Image.open(io.BytesIO(blob)) as im:
            if im.format != "BLP" or im.width > 1024 or im.height > 1024:
                return None
            out = io.BytesIO()
            im.convert("RGBA").save(out, "PNG", optimize=True)
            return out.getvalue()
    except Exception:
        return None


def to_png(data: bytes, use_pillow: bool = True) -> bytes | None:
    """BLP2/PNG → PNG. Pillow 가 있으면 Pillow, 없거나 실패하면(또는 use_pillow=False) 순수 파이썬 디코더."""
    k = kind_of(data)
    if k == "png":
        return data
    if k != "blp":
        return None
    if use_pillow:
        try:
            png = _pillow_png(data)
            if png:
                return png
        except ImportError:
            pass  # Pillow 없음 또는 Pillow 가 못 읽음 → 순수 파이썬 디코더
    import wask.iconstore_blp as iconstore_blp
    try:
        return iconstore_blp.blp_to_png(data)
    except Exception:
        return None


# ---------------------------------------------------------------- 네트워크
class _SameHostRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        u = urllib.parse.urlsplit(newurl)
        if u.scheme != "https" or (u.hostname or "").lower() != WAGO_HOST or u.port not in (None, 443):
            return None  # 다른 호스트로는 따라가지 않는다(HTTPError 로 끝남)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_OPENER = urllib.request.build_opener(_SameHostRedirect())


def default_fetch(url: str, max_bytes: int = MAX_BYTES) -> bytes | None:
    """GET 1건. 200 이 아니거나 상한 초과면 None. URL 은 IconStore 가 고정 형식으로만 만든다."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/octet-stream"})
    try:
        with _OPENER.open(req, timeout=FETCH_TIMEOUT) as r:
            final = (urllib.parse.urlsplit(r.geturl()).hostname or "").lower()
            if r.status != 200 or final != (urllib.parse.urlsplit(url).hostname or "").lower():
                return None
            data = r.read(max_bytes + 1)
    except (urllib.error.URLError, OSError, ValueError):
        return None
    return data if len(data) <= max_bytes else None



# ---------------------------------------------------------------- 저장소
class _Job:
    __slots__ = ("fid", "done", "ok")

    def __init__(self, fid):
        self.fid, self.done, self.ok = fid, threading.Event(), False


class IconStore:
    """get_icon(fid) -> (png 바이트, 'image/png') | None. 스레드 안전."""

    def __init__(self, cache_dir: Path, fetch=None, network: bool = True, interval: float = MIN_INTERVAL,
                 neg_ttl: float = NEG_TTL, max_bytes: int = MAX_BYTES, clock=time.monotonic, sleep=time.sleep,
                 use_pillow: bool = True, max_pending: int = MAX_PENDING):
        self.dir = Path(cache_dir)
        self.fetch = fetch or (lambda url: default_fetch(url, max_bytes))
        self.network = network
        self.interval, self.neg_ttl, self.max_bytes = interval, neg_ttl, max_bytes
        self.clock, self.sleep = clock, sleep
        self.use_pillow = use_pillow
        self.max_pending = max_pending
        self.lock = threading.Lock()
        self.cv = threading.Condition(self.lock)
        self.queue: collections.deque[_Job] = collections.deque()
        self.jobs: dict[int, _Job] = {}
        self.neg: dict[int, float] = {}
        self.last_fetch: float | None = None
        self.worker: threading.Thread | None = None
        self.stopping = False
        self.stats = {"disk": 0, "fetched": 0, "failed": 0, "neg_hits": 0, "timeouts": 0, "dropped": 0}

    def path(self, fid: int) -> Path:
        return self.dir / f"f{fid}.png"

    def url(self, fid: int) -> str:
        return URL_FMT.format(fid=int(fid))

    def _disk(self, fid: int) -> bytes | None:
        p = self.path(fid)
        try:
            data = p.read_bytes() if p.is_file() else None
        except OSError:
            return None
        return data if kind_of(data) == "png" else None

    def get_icon(self, file_id, timeout: float | None = 10.0):
        fid = parse_fid(file_id)
        if fid is None:
            return None
        data = self._disk(fid)
        if data is not None:
            self.stats["disk"] += 1
            return data, "image/png"
        if not self.network:
            return None
        with self.lock:
            until = self.neg.get(fid)
            if until is not None:
                if self.clock() < until:
                    self.stats["neg_hits"] += 1
                    return None
                del self.neg[fid]
            job = self.jobs.get(fid)
            if job is None:
                if len(self.queue) >= self.max_pending:
                    self.stats["dropped"] += 1
                    return None  # 큐가 가득 차면 거절(음성 캐시 안 함). 화면이 나중에 다시 요청한다
                job = self.jobs[fid] = _Job(fid)
                self.queue.append(job)
                self._ensure_worker()
                self.cv.notify()
        if not job.done.wait(timeout):
            self.stats["timeouts"] += 1
            return None
        if not job.ok:
            return None
        data = self._disk(fid)
        return (data, "image/png") if data is not None else None

    # ---- 작업자 ----
    def _ensure_worker(self):
        if self.worker is None or not self.worker.is_alive():
            self.worker = threading.Thread(target=self._run, name="wowf-iconstore", daemon=True)
            self.worker.start()

    def _run(self):
        while True:
            with self.lock:
                while not self.queue and not self.stopping:
                    self.cv.wait(1.0)
                if self.stopping:
                    return
                job = self.queue.popleft()
            ok = False
            try:
                ok = self._process(job.fid)
            except Exception:
                ok = False
            with self.lock:
                if not ok:
                    self.neg[job.fid] = self.clock() + self.neg_ttl
                    self.stats["failed"] += 1
                self.jobs.pop(job.fid, None)
            job.ok = ok
            job.done.set()

    def _process(self, fid: int) -> bool:
        if self._disk(fid) is not None:  # 큐에 있는 동안 다른 경로(warm)가 채웠을 수 있다
            return True
        if self.last_fetch is not None:
            wait = self.interval - (self.clock() - self.last_fetch)
            if wait > 0:
                self.sleep(wait)
        try:
            raw = self.fetch(self.url(fid))
        finally:
            self.last_fetch = self.clock()
            self.stats["fetched"] += 1
        if not raw or len(raw) > self.max_bytes or kind_of(raw) is None:
            return False
        png = to_png(raw, self.use_pillow)
        if not png or kind_of(png) != "png":
            return False
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            p = self.path(fid)
            tmp = p.with_name(f"{p.name}.{threading.get_ident()}.tmp")
            tmp.write_bytes(png)
            os.replace(tmp, p)
        except OSError:
            return False
        return True

    def close(self):
        with self.lock:
            self.stopping = True
            self.cv.notify_all()


# ---------------------------------------------------------------- warm (선택 기능, 기본 꺼짐)
def profile_file_ids(profile: dict, db_path: Path, limit: int = 60) -> list[int]:
    """프로필의 장비/가방/기술 ID → 로컬 DB 의 아이콘 fileID(중복 제거, 순서 유지, 최대 limit)."""
    cats = (profile or {}).get("cats") or {}

    def rows(cat):
        c = cats.get(cat) or {}
        d = c.get("data") if isinstance(c, dict) else None
        return d if isinstance(d, list) else []

    items, spells = [], []
    for cat in ("equipment", "bags"):
        for r in rows(cat):
            v = r.get("itemID", r.get("id")) if isinstance(r, dict) else None
            if isinstance(v, int) and v > 0:
                items.append(v)
    for r in rows("spells"):
        v = r.get("id") if isinstance(r, dict) else r
        if isinstance(v, int) and v > 0:
            spells.append(v)
    out: list[int] = []
    con = sqlite3.connect(f"file:{Path(db_path).as_posix()}?mode=ro", uri=True)
    try:
        for table, ids in (("items", items), ("spells", spells)):
            for i in ids:
                if len(out) >= limit:
                    return out
                try:
                    r = con.execute(f"SELECT icon_file_id FROM {table} WHERE id = ?", (i,)).fetchone()
                except sqlite3.Error:
                    break
                fid = parse_fid(r[0]) if r else None
                if fid is not None and fid not in out:
                    out.append(fid)
    finally:
        con.close()
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="대시보드 아이콘 캐시 (wago.tools /api/casc, 요청 시 1회)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    w = sub.add_parser("warm", help="프로필의 장비/가방/기술 아이콘을 순차로 미리 받는다(선택)")
    w.add_argument("--from-profile", required=True, metavar="PID")
    w.add_argument("--max", type=int, default=60)
    w.add_argument("--repo", default=str(wask_paths.DEV_REPO))
    w.add_argument("--icons-dir", default=None)
    w.add_argument("--dry-run", action="store_true", help="받지 않고 대상 fileID 만 출력")
    a = ap.parse_args(argv)
    paths = wask_paths.Paths.dev(a.repo)
    pid = a.from_profile.lower()
    if not re.match(r"^[0-9a-f]{8}$", pid):
        print("pid 는 8자리 16진")
        return 2
    sys.path.insert(0, str(HERE))
    import wask.profiles as P
    prof = P.read_json(paths.profiles_dir / f"{pid}.json")
    if not isinstance(prof, dict):
        print("프로필 없음")
        return 1
    fids = profile_file_ids(prof, paths.db_path, max(1, min(a.max, 500)))
    store = IconStore(Path(a.icons_dir) if a.icons_dir else paths.icons_dir)
    todo = [f for f in fids if store._disk(f) is None]
    print(f"대상 {len(fids)}개, 캐시 없음 {len(todo)}개")
    if a.dry_run:
        print(" ".join(map(str, todo)))
        return 0
    ok = 0
    for f in todo:
        ok += store.get_icon(f, timeout=None) is not None
    print(f"받음 {ok}/{len(todo)} (요청 {store.stats['fetched']}건)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
