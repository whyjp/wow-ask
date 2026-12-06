"""A. 프로세스 기동 비용과 MCP 상주 vs 호출마다 기동 비교. 표준 라이브러리만. claude 를 부르지 않는다.

    python -X utf8 tools/wowf_ask/bench/bench_spawn.py [--quick]

- python: `python -c pass`, `python -X utf8 -c "import json,sqlite3"` (CreateProcess + 인터프리터)
- node: `node -e 0` (claude CLI 는 Node 런타임. CLI 자체 기동 3.0s 는 이전 실측 인용, 여기서는 런타임 하한만 대리 측정)
- mcp_cold: 서버별(wowlocal, wowwiki, wowfstate, wowgame) 기동 → initialize 응답 → tools/list → tools/call 1회 → 종료
- mcp_parallel4: 4개를 동시에 띄워 모두 initialize 응답까지(CLI 가 병렬로 띄운다고 가정한 임계 경로 [추정])
- mcp_warm: 상주 프로세스에 같은 tools/call 을 반복(stdio 왕복) vs 프로세스 안 handle() 직접 호출
쓰기: 임시 폴더(합성 프로필, rpc 폴더)만. 로컬 DB·위키·카탈로그는 읽기 전용.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _common as C  # noqa: E402
import wask.wask_paths as wask_paths  # noqa: E402

PY = sys.executable
ENV = {**os.environ, **wask_paths.mcp_env()}      # 자식이 `python -m wask.<모듈>` 로 뜨려면 코드 폴더가 모듈 경로에 있어야 한다
INIT = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "bench", "version": "0"}}}
INITED = {"jsonrpc": "2.0", "method": "notifications/initialized"}
LIST = {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}


def servers(tmp: Path) -> dict:
    prof = tmp / "profile_bench.json"
    C.guard_write(prof)
    if not prof.exists():
        prof.write_text(json.dumps({"v": 1, "pid": "00000000", "cats": {}}), encoding="utf-8")
    rpc = tmp / "rpc"
    rpc.mkdir(exist_ok=True)
    return {
        "wowlocal": ([PY, "-X", "utf8", "-m", "wask.local_mcp", "--db", str(C.DB), "--faction", "Alliance"],
                     {"name": "local_place", "arguments": {"name": "스톰윈드"}}),
        "wowwiki": ([PY, "-X", "utf8", "-m", "wask.wiki_mcp", "--wiki-dir", str(C.WIKI)],
                    {"name": "wiki_search", "arguments": {"query": "퀘스트 체인"}}),
        "wowfstate": ([PY, "-X", "utf8", "-m", "wask.state_mcp", "--profile", str(prof)],
                      {"name": "player_state_index", "arguments": {}}),
        "wowgame": ([PY, "-X", "utf8", "-m", "wask.game_mcp", "--rpc-dir", str(rpc), "--catalog", str(C.CATALOG)],
                    {"name": "wow_api_search", "arguments": {"query": "quest location"}}),
    }


class Proc:
    def __init__(self, cmd):
        self.t0 = time.perf_counter()
        self.p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                  cwd=str(C.REPO), env=ENV)

    def send(self, obj):
        self.p.stdin.write((json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8"))
        self.p.stdin.flush()

    def recv(self):
        line = self.p.stdout.readline()
        return json.loads(line) if line else None

    def rpc(self, obj):
        self.send(obj)
        while True:
            r = self.recv()
            if r is None or r.get("id") == obj.get("id"):
                return r

    def close(self):
        try:
            self.p.stdin.close()
        except OSError:
            pass
        try:
            self.p.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.p.kill()


def b_exec(cmd, n) -> dict:
    out = []
    for _ in range(n):
        t0 = time.perf_counter()
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=ENV)
        out.append((time.perf_counter() - t0) * 1000)
    return C.stats(out)


def b_mcp_cold(srv: dict, n: int) -> dict:
    res = {}
    for name, (cmd, call) in srv.items():
        ti, tl, tc, tt = [], [], [], []
        for _ in range(n):
            p = Proc(cmd)
            r = p.rpc(INIT)
            t_init = time.perf_counter()
            assert r and "result" in r, (name, r)
            p.send(INITED)
            p.rpc(LIST)
            t_list = time.perf_counter()
            p.rpc({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": call})
            t_call = time.perf_counter()
            p.close()
            ti.append((t_init - p.t0) * 1000)
            tl.append((t_list - t_init) * 1000)
            tc.append((t_call - t_list) * 1000)
            tt.append((time.perf_counter() - p.t0) * 1000)
        res[name] = {"spawn_to_initialize": C.stats(ti), "tools_list": C.stats(tl), "first_tools_call": C.stats(tc),
                     "total_incl_exit": C.stats(tt)}
    return res


def b_mcp_parallel(srv: dict, n: int) -> dict:
    out = []
    for _ in range(n):
        t0 = time.perf_counter()
        procs = [Proc(cmd) for cmd, _ in srv.values()]
        ths = [threading.Thread(target=p.rpc, args=(INIT,)) for p in procs]
        for t in ths:
            t.start()
        for t in ths:
            t.join()
        out.append((time.perf_counter() - t0) * 1000)
        for p in procs:
            p.close()
    return {"all_4_initialized": C.stats(out),
            "note": "claude CLI 가 MCP 서버를 동시에 띄운다고 가정한 값(임계 경로 = 가장 느린 서버) [추정: CLI 내부 동작 미확인]"}


def b_mcp_warm(srv: dict, n: int) -> dict:
    import wask.local_mcp as local_mcp
    import wask.wiki_mcp as wiki_mcp
    res = {}
    for name in ("wowlocal", "wowwiki"):
        cmd, call = srv[name]
        p = Proc(cmd)
        p.rpc(INIT)
        p.send(INITED)
        msg = {"jsonrpc": "2.0", "id": 9, "method": "tools/call", "params": call}
        for _ in range(3):
            p.rpc(msg)
        st = []
        for _ in range(n):
            t0 = time.perf_counter()
            p.rpc(msg)
            st.append((time.perf_counter() - t0) * 1000)
        p.close()
        if name == "wowlocal":
            s = local_mcp.LocalServer(C.DB, faction="Alliance")
        else:
            s = wiki_mcp.WikiServer(C.WIKI)
        s.handle(msg)
        inproc = C.bench(lambda: s.handle(msg), n)

        def fresh():   # prefetch._exec 방식: 호출마다 서버 객체(연결) 새로
            if name == "wowlocal":
                local_mcp.LocalServer(C.DB, faction="Alliance").handle(msg)
            else:
                wiki_mcp.WikiServer(C.WIKI).handle(msg)
        res[name] = {"stdio_roundtrip_warm": C.stats(st), "inprocess_handle_warm": inproc,
                     "inprocess_new_server_each_call": C.bench(fresh, max(20, n // 3))}
    return res


def main(argv=None) -> int:
    ap = C.arg_parser("A. 프로세스 기동·MCP 상주 비교")
    a = ap.parse_args(argv)
    n = a.n or (8 if a.quick else 30)
    tmp = C.scratch()
    srv = servers(tmp)
    res = {}
    try:
        t0 = time.perf_counter()
        res["python_c_pass"] = b_exec([PY, "-c", "pass"], n)
        res["python_import_json_sqlite"] = b_exec([PY, "-X", "utf8", "-c", "import json, sqlite3"], n)
        try:
            res["node_e_0"] = b_exec(["node", "-e", "0"], max(5, n // 2))
        except FileNotFoundError:
            res["node_e_0"] = {"skipped": "node 없음"}
        res["claude_cli_bare_start_ms"] = {"value": 3000, "basis": "이전 실측 인용(claude -p bare 3.0s). 이번에는 비용 때문에 부르지 않음"}
        print(f"[bench_spawn] exec {time.perf_counter() - t0:.1f}s", flush=True)
        res["mcp_cold"] = b_mcp_cold(srv, max(5, n // 2))
        print("[bench_spawn] mcp_cold", flush=True)
        res["mcp_parallel4"] = b_mcp_parallel(srv, max(5, n // 3))
        res["mcp_warm"] = b_mcp_warm(srv, 200 if not a.quick else 50)
    finally:
        C.cleanup()
    p = C.save("spawn", {"results": res}, Path(a.out))
    print(f"[bench_spawn] → {C.rel(p)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
