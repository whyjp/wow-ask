"""wowdb(azeroth.wiki) 이름 → 엔티티 해석기 (docs/11 15.2). 표준 라이브러리만.

모델이 쓴 `{s:영어 이름}` 토큰을 숫자 ID 엔티티로 확정한다. 외부로는 게임 엔티티 이름만 보낸다(질문 텍스트 없음).

    python -X utf8 tools/wowf_ask/wowdb.py s "Frostbolt" --level 20   # 실제 1건 조회(수동 확인용)
"""
from __future__ import annotations

import json
import os
import sys
import threading
import time
import urllib.request
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import claude_runner  # noqa: E402  (수정 금지, harvest_entities 사용)

MCP_URL = os.environ.get("WOWF_WOWDB_MCP_DIRECT", "https://azeroth.wiki/api/mcp")
# 기본 python-urllib UA는 403 (2026-12-02 확인). 일반 UA를 쓴다.
UA = "Mozilla/5.0 (compatible; wowf-ask)"
KIND_MAP = {"s": "ability", "i": "item", "q": "quest", "g": "giver"}  # g = 퀘스트 NPC (16.2)
TTL_SEC = 30 * 86400
FAIL_TTL_SEC = 600
CACHE_MAX = 5000
WORKERS = 6
BUDGET_SEC = 12.0


class WowdbError(RuntimeError):
    pass


class WowdbClient:
    """initialize 없이 tools/call 만 보내는 최소 JSON-RPC 클라이언트."""

    def __init__(self, url: str = MCP_URL, timeout: float = 8.0, post=None):
        self.url = url
        self.timeout = timeout
        self._post = post or self._http_post
        self._id = 0
        self._lock = threading.Lock()

    def _http_post(self, body: bytes) -> bytes:
        req = urllib.request.Request(self.url, data=body, method="POST", headers={
            "User-Agent": UA, "Content-Type": "application/json", "Accept": "application/json, text/event-stream"})
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            data = r.read(4 * 1024 * 1024)
            ctype = r.headers.get("Content-Type", "")
        if "text/event-stream" in ctype:  # SSE로 오면 마지막 data: 줄
            lines = [ln[5:].strip() for ln in data.decode("utf-8", "replace").splitlines() if ln.startswith("data:")]
            data = (lines[-1] if lines else "").encode("utf-8")
        return data

    def call(self, tool: str, args: dict) -> str:
        """도구 결과의 text(JSON 문자열)를 돌려준다."""
        with self._lock:
            self._id += 1
            rid = self._id
        body = json.dumps({"jsonrpc": "2.0", "id": rid, "method": "tools/call",
                           "params": {"name": tool, "arguments": args}}).encode("utf-8")
        try:
            o = json.loads(self._post(body))
        except Exception as e:  # 네트워크·JSON 오류
            raise WowdbError(f"{type(e).__name__}") from e
        res = o.get("result") if isinstance(o, dict) else None
        if not isinstance(res, dict) or res.get("isError"):
            raise WowdbError("rpc error")
        for c in res.get("content") or []:
            if isinstance(c, dict) and c.get("type") == "text":
                return c.get("text") or ""
        raise WowdbError("no text content")


class OfflineClient:
    """네트워크를 쓰지 않는 클라이언트(가짜 runner 모드 등): 원격 조회는 항상 실패."""

    def call(self, tool: str, args: dict) -> str:
        raise WowdbError("offline")


class EntityCache:
    """이름 → 엔티티 목록(기술은 랭크 전부). TTL 30일, 실패는 10분, 5000개 상한(오래된 것부터 삭제), 원자적 저장."""

    def __init__(self, path: Path | None, ttl: float = TTL_SEC, fail_ttl: float = FAIL_TTL_SEC,
                 cap: int = CACHE_MAX, clock=time.time):
        self.path = Path(path) if path else None
        self.ttl, self.fail_ttl, self.cap, self.clock = ttl, fail_ttl, cap, clock
        self.lock = threading.Lock()
        self.data: dict = {}
        if self.path and self.path.exists():
            try:
                d = json.loads(self.path.read_text(encoding="utf-8"))
                self.data = d if isinstance(d, dict) else {}
            except (OSError, ValueError):
                self.data = {}

    @staticmethod
    def key(kind: str, name: str) -> str:
        return f"{kind}:{name.strip().lower()}"

    def get(self, kind: str, name: str):
        """(hit, ents). 만료면 (False, None). 실패 캐시면 (True, [])."""
        with self.lock:
            e = self.data.get(self.key(kind, name))
        if not e:
            return False, None
        ttl = self.ttl if e.get("ents") else self.fail_ttl
        if self.clock() - e.get("t", 0) >= ttl:
            return False, None
        return True, list(e.get("ents") or [])

    def put(self, kind: str, name: str, ents: list) -> None:
        k = self.key(kind, name)
        with self.lock:
            self.data.pop(k, None)
            self.data[k] = {"t": self.clock(), "ents": ents}
            while len(self.data) > self.cap:
                self.data.pop(next(iter(self.data)))
            if self.path:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                tmp = self.path.with_name(f"{self.path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
                tmp.write_text(json.dumps(self.data, ensure_ascii=False), encoding="utf-8")
                os.replace(tmp, self.path)


def _split_records(text: str) -> list[str]:
    """퀘스트 get_entity 는 data 가 레코드 1개짜리 배열로 온다(2026-12-02 실측). harvest_entities 는 dict 만 받으므로
    배열이면 레코드마다 {kind, name, data} 로 다시 감싸서 넘긴다."""
    try:
        o = json.loads(text)
    except (TypeError, ValueError):
        return []
    if isinstance(o, dict) and isinstance(o.get("data"), list):
        return [json.dumps({"kind": o.get("kind"), "name": d.get("name") or o.get("name"), "data": d})
                for d in o["data"][:5] if isinstance(d, dict)]
    return [text]


def pick_rank(ents: list, level: int | None):
    """랭크 선택 정책은 claude_runner.pick_rank 와 같다."""
    return claude_runner.pick_rank(ents, level)


class Resolver:
    def __init__(self, client: WowdbClient | None = None, cache: EntityCache | None = None, local=None):
        self.client = client or WowdbClient()
        self.cache = cache or EntityCache(None)
        self.local = local  # localdb.LocalDb (퀘스트·NPC·아이템 이름을 먼저 여기서 찾는다)
        self.stats = {"hits": 0, "lookups": 0, "fails": 0, "local": 0}

    def _lookup(self, kind: str, name: str) -> list:
        """네트워크 조회. 정확히 같은 이름(대소문자 무시) 항목만 채택. 실패는 빈 목록."""
        wk = KIND_MAP[kind]
        text = self.client.call("search", {"query": name, "kind": wk, "limit": 10})
        try:
            entries = json.loads(text).get("entries") or []
        except (ValueError, AttributeError):
            return []
        want = name.strip().lower()
        hit = next((x for x in entries if isinstance(x, dict) and x.get("kind") == wk
                    and str(x.get("name", "")).strip().lower() == want and x.get("path")), None)
        if not hit:
            return []
        store: dict = {}
        # harvest_entities 가 배열 data(퀘스트 등)와 giver(map/x/y/zone), hp 를 처리한다
        claude_runner.harvest_entities(self.client.call("get_entity", {"path": hit["path"]}), store)
        return [e for e in store.values() if e.get("k") == kind]

    def resolve(self, kind: str, name: str, level: int | None = None, remote: bool = True,
                faction: str | None = None, race: str | None = None, cls: str | None = None):
        """remote=False 면 캐시만 쓴다(계약 20.4: fast tier 는 원격 조회 금지)."""
        if kind not in KIND_MAP or not name.strip():
            return None
        if self.local is not None and kind in ("q", "g", "i", "s"):  # 1순위: 로컬 DB (네트워크 없음)
            ent = self.local.resolve(kind, name, level=level, faction=faction, race=race, cls=cls)
            if ent:
                self.stats["local"] += 1
                hit, cached = self.cache.get(kind, name)  # 캐시에 같은 ID가 있으면 아이콘·경로만 보탠다
                same = next((c for c in (cached or []) if c.get("id") == ent["id"]), None) if hit else None
                for f in ("ic", "ip", "hp", "lv", "min"):
                    if same and f in same and f not in ent:
                        ent[f] = same[f]
                return ent
        hit, ents = self.cache.get(kind, name)
        if hit:
            self.stats["hits"] += 1
        elif not remote:
            return None
        else:
            self.stats["lookups"] += 1
            try:
                ents = self._lookup(kind, name)
            except WowdbError:
                ents = []
            self.cache.put(kind, name, ents)  # 실패(빈 목록)도 10분 캐시
        if not ents:
            self.stats["fails"] += 1
        return pick_rank(ents, level)

    def resolve_many(self, pairs, level: int | None = None, workers: int = WORKERS, budget: float = BUDGET_SEC,
                     clock=time.monotonic, tick: float = 0.05, remote: bool = True, faction: str | None = None,
                     race: str | None = None, cls: str | None = None) -> dict:
        """[(kind, name)] → {(kind, name.lower()): ent|None}. 병렬 workers개, 전체 budget초(clock 주입 가능).
        한도를 넘긴 이름은 결과에 넣지 않는다(호출자는 폴백)."""
        pairs = list(dict.fromkeys((k, n.strip()) for k, n in pairs))
        out: dict = {}
        if not pairs:
            return out
        if not remote:  # 캐시만: 네트워크·스레드 없이 즉시
            return {(k, n.lower()): self.resolve(k, n, level, remote=False, faction=faction, race=race, cls=cls)
                    for k, n in pairs}
        ex = ThreadPoolExecutor(max_workers=max(1, workers), thread_name_prefix="wowdb")
        futs = {ex.submit(self.resolve, k, n, level, True, faction, race, cls): (k, n) for k, n in pairs}
        deadline = clock() + budget
        pending = set(futs)
        try:
            while pending and clock() < deadline:
                done, pending = wait(pending, timeout=tick, return_when=FIRST_COMPLETED)
                for f in done:
                    k, n = futs[f]
                    try:
                        out[(k, n.lower())] = f.result()
                    except Exception:
                        out[(k, n.lower())] = None
        finally:
            ex.shutdown(wait=False, cancel_futures=True)
        return out


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="wowdb 이름 해석 1건 (수동 확인)")
    ap.add_argument("kind", choices=list(KIND_MAP))
    ap.add_argument("name")
    ap.add_argument("--level", type=int, default=None)
    a = ap.parse_args(argv)
    t0 = time.time()
    ent = Resolver().resolve(a.kind, a.name, a.level)
    sys.stdout.buffer.write((json.dumps({"ok": bool(ent), "ent": ent, "sec": round(time.time() - t0, 2)},
                                        ensure_ascii=False) + "\n").encode("utf-8"))
    return 0 if ent else 1


if __name__ == "__main__":
    sys.exit(main())
