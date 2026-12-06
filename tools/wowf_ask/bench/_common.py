"""bench 공통: 경로, 통계(p50/p95), 쓰기 경로 보호, 결과 JSON 저장. 표준 라이브러리만.

읽기 전용 보장(README 참고):
- 쓰기는 `scratch()`가 만든 임시 폴더(시스템 TEMP 아래 `wowf_bench_*`)와 `--out`(기본 docs/results/performance)뿐이다.
- `guard_write(path)`가 저장소 `data/`, `dev/`, 게임 루트 아래 경로를 거부한다. 모든 bench 가 쓰기 전에 이것을 부른다.
- 로컬 DB 는 `file:...?mode=ro` 로만 연다. claude CLI 는 부르지 않는다. 네트워크는 쓰지 않는다.
"""
from __future__ import annotations

import json
import os
import platform
import shutil
import statistics
import sys
import tempfile
import time
from pathlib import Path

BENCH = Path(__file__).resolve().parent
ASK = BENCH.parent
REPO = ASK.parent.parent
DB = REPO / "data" / "db" / "local.sqlite"
WIKI = REPO / "wiki"
CATALOG = REPO / "data" / "ask" / "api" / "catalog.json"
OUT_DEFAULT = REPO / "docs" / "results" / "performance"

if str(ASK) not in sys.path:
    sys.path.insert(0, str(ASK))

import wask.wask_paths as wask_paths  # noqa: E402

GAME_ROOT = Path(wask_paths.resolve_game_root())      # 명시 → WOWF_GAME_ROOT → 기본 경로(36c 5.3)
FORBIDDEN = [REPO / "data", REPO / "dev", GAME_ROOT]


class WriteGuardError(RuntimeError):
    pass


def guard_write(path) -> Path:
    """쓰기 대상이 금지 영역(저장소 data/, dev/, 게임 루트)이면 예외."""
    p = Path(path).resolve()
    for f in FORBIDDEN:
        try:
            p.relative_to(f.resolve())
        except ValueError:
            continue
        raise WriteGuardError(f"쓰기 금지 경로: {rel(p)}")
    return p


_SCRATCH: list = []


def scratch(prefix: str = "wowf_bench_") -> Path:
    d = Path(tempfile.mkdtemp(prefix=prefix))
    guard_write(d)
    _SCRATCH.append(d)
    return d


def cleanup():
    for d in _SCRATCH:
        shutil.rmtree(d, ignore_errors=True)
    _SCRATCH.clear()


def rel(p) -> str:
    """결과에 절대 경로(계정 이름 포함)를 남기지 않는다."""
    p = Path(p)
    try:
        return p.resolve().relative_to(REPO).as_posix()
    except ValueError:
        try:
            return "<TEMP>/" + p.resolve().relative_to(Path(tempfile.gettempdir()).resolve()).as_posix()
        except ValueError:
            return "<external>/" + p.name


def stats(samples_ms) -> dict:
    xs = sorted(float(x) for x in samples_ms)
    if not xs:
        return {"n": 0}
    n = len(xs)

    def pct(q):
        if n == 1:
            return xs[0]
        k = (n - 1) * q
        lo, hi = int(k), min(int(k) + 1, n - 1)
        return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)
    return {"n": n, "p50": round(pct(0.5), 4), "p95": round(pct(0.95), 4), "mean": round(statistics.fmean(xs), 4),
            "min": round(xs[0], 4), "max": round(xs[-1], 4)}


def bench(fn, n: int = 200, warmup: int = 3) -> dict:
    """fn() 을 n 번 실행한 ms 통계."""
    for _ in range(warmup):
        fn()
    out = []
    for _ in range(n):
        t0 = time.perf_counter()
        fn()
        out.append((time.perf_counter() - t0) * 1000)
    return stats(out)


def env_info() -> dict:
    return {"python": sys.version.split()[0], "platform": platform.platform(terse=True), "machine": platform.machine(),
            "cpu_count": os.cpu_count(), "sqlite": __import__("sqlite3").sqlite_version,
            "t": time.strftime("%Y-%m-%dT%H:%M:%S")}


def save(name: str, obj: dict, out: Path | None = None) -> Path:
    out = Path(out or OUT_DEFAULT)
    guard_write(out)
    out.mkdir(parents=True, exist_ok=True)
    p = out / f"{name}.json"
    obj = {"bench": name, "env": env_info(), **obj}
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    return p


def arg_parser(desc: str):
    import argparse
    ap = argparse.ArgumentParser(description=desc)
    ap.add_argument("--out", default=str(OUT_DEFAULT), help="결과 JSON 폴더(기본 docs/results/performance)")
    ap.add_argument("--n", type=int, default=None, help="반복 횟수(기본: 항목별)")
    ap.add_argument("--quick", action="store_true", help="반복을 줄여 빠르게(결과 정밀도 낮음)")
    return ap


def sample_questions(limit: int | None = None) -> list[dict]:
    """평가 문항(합성, 개인정보 없음)과 프로필. 결과에는 문항 원문을 싣지 않는다."""
    p = ASK / "eval_grounding" / "questions.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    prof = d.get("profiles") or {}
    out = []
    for q in d.get("questions") or []:
        pr = prof.get(q.get("profile")) or {}
        out.append({"id": q["id"], "cat": q.get("cat"), "text": q["q"], "profile": pr})
    return out[:limit] if limit else out


def query_dict(text: str, profile: dict | None = None) -> dict:
    pr = profile or {"race": "Human", "faction": "Alliance", "class": "MAGE", "level": 25, "locale": "koKR",
                     "meta": {"zone": "엘윈 숲", "mapid": 1429, "x": 42.0, "y": 65.0}}
    return {"intent": "ask", "race": pr["race"], "faction": pr["faction"], "class": pr["class"],
            "level": pr["level"], "locale": pr.get("locale", "koKR"), "text": text, "meta": dict(pr.get("meta") or {})}
