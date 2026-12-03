"""bench 전체 실행: service, spawn, db, addon, sources → docs/results/performance/*.json

    python -X utf8 tools/wowf_ask/bench/run_all.py [--quick] [--out DIR]

각 스크립트를 별도 프로세스로 돌린다(어휘 캐시·sqlite 페이지 캐시가 서로 섞이지 않게). 결과 요약을 summary.json 에 남긴다.
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _common as C  # noqa: E402

SCRIPTS = ("bench_service.py", "bench_spawn.py", "bench_db.py", "bench_addon.py", "bench_sources.py")


def main(argv=None) -> int:
    ap = C.arg_parser("bench 전체 실행")
    a = ap.parse_args(argv)
    out = Path(a.out)
    C.guard_write(out)
    runs = {}
    for s in SCRIPTS:
        cmd = [sys.executable, "-X", "utf8", str(C.BENCH / s), "--out", str(out)] + (["--quick"] if a.quick else [])
        t0 = time.perf_counter()
        cp = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")
        runs[s] = {"rc": cp.returncode, "s": round(time.perf_counter() - t0, 1), "tail": cp.stdout.strip().splitlines()[-1:]
                   if cp.stdout else [], "stderr": cp.stderr[-400:] if cp.returncode else ""}
        print(f"[run_all] {s} rc={cp.returncode} {runs[s]['s']}s", flush=True)
    p = C.save("summary", {"runs": runs, "quick": bool(a.quick)}, out)
    print(f"[run_all] → {C.rel(p)}")
    return 0 if all(r["rc"] == 0 for r in runs.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
