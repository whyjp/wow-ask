"""B. 로컬 DB(SQLite)·위키 검색·어휘 적재 측정. 표준 라이브러리만. DB 는 `mode=ro` 로만 연다.

    python -X utf8 tools/wowf_ask/bench/bench_db.py [--quick]

- tools: wowlocal 대표 도구 호출 20종(한/영 이름, ID, 퀘스트 체인, 지명, NPC, 아이템, 주문, 기술, 제작법, 특성, 던전 …)을
  LocalServer.handle 로 웜 반복(p50/p95). 각 호출이 실제로 실행한 SQL 을 trace 로 잡아 `EXPLAIN QUERY PLAN`(SCAN/SEARCH) 집계
- cold: 새 파이썬 프로세스의 첫 호출(연결 열기 + 페이지 캐시 비어 있음, OS 파일 캐시는 웜일 수 있음) vs 둘째 호출
- open: sqlite3.connect(mode=ro) 비용, 메모리(페이지 캐시 기본값, 프로세스 RSS)
- fts: `:memory:` 에 names_ko 만 복사해 FTS5 trigram 색인 → LIKE '%x%' 스캔 대비(구축 시간, 질의 시간, 2글자 한계)
- lexicon: grounding.Lexicon.from_sqlite vs pickle/marshal 캐시 적재, tracemalloc 메모리
- wiki: 합성 청크 1k/10k Bm25Retriever 색인·검색, WikiStore.refresh 서명(파일 stat) 비용(합성 1k 파일, 임시 폴더)
"""
from __future__ import annotations

import ctypes
import json
import marshal
import pickle
import random
import re
import sqlite3
import subprocess
import sys
import time
import tracemalloc
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _common as C  # noqa: E402

RO = f"file:{C.DB.as_posix()}?mode=ro"


def rss_mb() -> float | None:
    """Windows 프로세스 작업 집합(MB). psutil 없이 ctypes."""
    if sys.platform != "win32":
        return None

    class PMC(ctypes.Structure):
        _fields_ = [("cb", ctypes.c_ulong), ("PageFaultCount", ctypes.c_ulong), ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t), ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t), ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t), ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t)]
    pmc = PMC()
    pmc.cb = ctypes.sizeof(PMC)
    k32 = ctypes.windll.kernel32
    k32.GetCurrentProcess.restype = ctypes.c_void_p
    k32.K32GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.POINTER(PMC), ctypes.c_ulong]
    if not k32.K32GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb):
        return None
    return round(pmc.WorkingSetSize / 1048576, 1)


def picks() -> dict:
    con = sqlite3.connect(RO, uri=True)
    one = lambda sql: (con.execute(sql).fetchone() or [None])[0]  # noqa: E731
    d = {
        "npc_ko": one("SELECT n.name_ko FROM npcs n WHERE n.name_ko IS NOT NULL AND length(n.name_ko)>=3 "
                      "AND EXISTS(SELECT 1 FROM locations l WHERE l.kind='npc' AND l.id=n.id) ORDER BY n.id LIMIT 1 OFFSET 400"),
        "npc_en": one("SELECT name_en FROM npcs WHERE name_en IS NOT NULL ORDER BY id LIMIT 1 OFFSET 900"),
        "quest_ko": one("SELECT name_ko FROM quests WHERE name_ko IS NOT NULL ORDER BY id LIMIT 1 OFFSET 300"),
        "quest_id": one("SELECT id FROM quests ORDER BY id LIMIT 1 OFFSET 1200"),
        "item_ko": one("SELECT name_ko FROM items WHERE name_ko IS NOT NULL AND length(name_ko)>=3 ORDER BY id LIMIT 1 OFFSET 3000"),
        "item_id": one("SELECT id FROM items ORDER BY id LIMIT 1 OFFSET 8000"),
        "spell_en": one("SELECT name_en FROM spells WHERE name_en IS NOT NULL ORDER BY id LIMIT 1 OFFSET 5000"),
        "ability_ko": one("SELECT name_ko FROM abilities WHERE name_ko IS NOT NULL ORDER BY spell_id LIMIT 1 OFFSET 200"),
        "recipe_ko": one("SELECT name_ko FROM recipes WHERE name_ko IS NOT NULL ORDER BY spell_id LIMIT 1 OFFSET 100"),
        "dungeon_ko": one("SELECT name_ko FROM dungeons WHERE name_ko IS NOT NULL ORDER BY id LIMIT 1 OFFSET 10"),
        "place_ko": one("SELECT name_ko FROM areas WHERE kind='area' AND name_ko IS NOT NULL ORDER BY id LIMIT 1 OFFSET 12"),
        "achv_ko": one("SELECT title_ko FROM achievements WHERE title_ko IS NOT NULL ORDER BY id LIMIT 1 OFFSET 20"),
        "faction_ko": one("SELECT name_ko FROM factions WHERE name_ko IS NOT NULL ORDER BY id LIMIT 1 OFFSET 20"),
        "enchant_ko": one("SELECT name_ko FROM enchants WHERE name_ko IS NOT NULL ORDER BY id LIMIT 1 OFFSET 100"),
        "chain_ko": one("SELECT name_ko FROM chains LIMIT 1"),
    }
    con.close()
    return d


def cases(p: dict) -> list[tuple[str, str, dict]]:
    return [
        ("search_ko_npc", "local_search", {"query": p["npc_ko"]}),
        ("search_en", "local_search", {"query": p["npc_en"]}),
        ("search_ko_2char", "local_search", {"query": (p["npc_ko"] or "가나")[:2]}),
        ("npc_ko", "local_npc", {"name": p["npc_ko"]}),
        ("npc_en", "local_npc", {"name": p["npc_en"]}),
        ("quest_name", "local_quest", {"name": p["quest_ko"]}),
        ("quest_id", "local_quest", {"id": p["quest_id"]}),
        ("item_name", "local_item", {"name": p["item_ko"]}),
        ("item_id", "local_item", {"id": p["item_id"]}),
        ("spell_en", "local_spell", {"name": p["spell_en"]}),
        ("ability_ko", "local_ability", {"name": p["ability_ko"]}),
        ("recipe_ko", "local_recipe", {"name": p["recipe_ko"]}),
        ("talent_tree", "local_talent", {"class": "MAGE"}),
        ("dungeon_ko", "local_dungeon", {"name": p["dungeon_ko"]}),
        ("place_city", "local_place", {"name": "스톰윈드"}),
        ("place_ko", "local_place", {"name": p["place_ko"]}),
        ("chain", "local_chain", {"name": p["chain_ko"]}),
        ("achievement", "local_achievement", {"name": p["achv_ko"]}),
        ("faction", "local_faction", {"name": p["faction_ko"]}),
        ("get_quest", "local_get", {"kind": "quest", "id": p["quest_id"]}),
    ]


def b_tools(n: int) -> dict:
    import wask.local_mcp as local_mcp
    p = picks()
    srv = local_mcp.LocalServer(C.DB, faction="Alliance", race="Human", klass="MAGE")
    con = srv.db.con()
    out = {"picked_kinds": sorted(k for k, v in p.items() if v is not None), "cases": {}}
    plan_con = sqlite3.connect(RO, uri=True)
    scans_total = searches_total = 0
    for name, tool, args in cases(p):
        if any(v is None for v in args.values()):
            out["cases"][name] = {"skipped": "표본 없음"}
            continue
        msg = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": args}}
        sqls: list = []
        con.set_trace_callback(sqls.append)
        r = srv.handle(msg)
        con.set_trace_callback(None)
        body = "".join(x.get("text", "") for x in ((r or {}).get("result") or {}).get("content") or [])
        is_err = bool(((r or {}).get("result") or {}).get("isError"))
        st = C.bench(lambda: srv.handle(msg), n, warmup=1)
        plans = {"SCAN": 0, "SEARCH": 0, "scan_tables": set()}
        for s in sqls:
            if not s.lstrip().upper().startswith("SELECT"):
                continue
            try:
                for row in plan_con.execute("EXPLAIN QUERY PLAN " + s):
                    det = str(row[-1])
                    if det.startswith("SCAN"):
                        plans["SCAN"] += 1
                        m = re.match(r"SCAN (\w+)", det)
                        if m and "CONSTANT" not in det:
                            plans["scan_tables"].add(m.group(1))
                    elif det.startswith("SEARCH"):
                        plans["SEARCH"] += 1
            except sqlite3.Error:
                pass
        scans_total += plans["SCAN"]
        searches_total += plans["SEARCH"]
        out["cases"][name] = {"tool": tool, "ms": st, "sql_statements": len(sqls), "plan_scan": plans["SCAN"],
                              "plan_search": plans["SEARCH"], "scan_tables": sorted(plans["scan_tables"]),
                              "result_bytes": len(body.encode("utf-8")), "is_error": is_err}
    p50s = [v["ms"]["p50"] for v in out["cases"].values() if "ms" in v]
    out["summary"] = {"cases": len(p50s), "p50_of_p50": C.stats(p50s)["p50"], "max_p50": max(p50s),
                      "plan_scan_total": scans_total, "plan_search_total": searches_total}
    plan_con.close()
    return out


COLD = r"""
import sys, time, json
sys.path.insert(0, sys.argv[1])
t0 = time.perf_counter()
import local_mcp
t1 = time.perf_counter()
s = local_mcp.LocalServer(sys.argv[2], faction="Alliance")
msg = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": sys.argv[3], "arguments": json.loads(sys.argv[4])}}
t2 = time.perf_counter(); s.handle(msg); t3 = time.perf_counter(); s.handle(msg); t4 = time.perf_counter()
print(json.dumps({"import_ms": (t1-t0)*1000, "first_ms": (t3-t2)*1000, "second_ms": (t4-t3)*1000}))
"""


def b_cold(n: int) -> dict:
    p = picks()
    out = {}
    for name, tool, args in [c for c in cases(p) if c[0] in ("search_ko_npc", "place_city", "quest_id", "ability_ko")]:
        rows = []
        for _ in range(n):
            cp = subprocess.run([sys.executable, "-X", "utf8", "-c", COLD, str(C.ASK), str(C.DB), tool,
                                 json.dumps(args, ensure_ascii=False)], capture_output=True, text=True, encoding="utf-8")
            rows.append(json.loads(cp.stdout.strip().splitlines()[-1]))
        out[name] = {k: C.stats([r[k] for r in rows]) for k in rows[0]}
    out["note"] = "콜드 = 새 프로세스 첫 호출(연결·페이지 캐시 비어 있음). OS 파일 캐시는 비우지 못함(재부팅 필요) → 디스크 콜드 아님"
    return out


def b_open(n: int) -> dict:
    def op():
        c = sqlite3.connect(RO, uri=True)
        c.execute("SELECT 1").fetchone()
        c.close()
    con = sqlite3.connect(RO, uri=True)
    cache = con.execute("PRAGMA cache_size").fetchone()[0]
    page = con.execute("PRAGMA page_size").fetchone()[0]
    pages = con.execute("PRAGMA page_count").fetchone()[0]
    mm = con.execute("PRAGMA mmap_size").fetchone()[0]
    journal = con.execute("PRAGMA journal_mode").fetchone()[0]
    con.close()
    return {"connect_ro": C.bench(op, n), "cache_size_pragma": cache, "page_size": page, "page_count": pages,
            "db_mb": round(page * pages / 1048576, 1), "mmap_size": mm, "journal_mode": journal,
            "write_contention": "서비스·MCP·사전 조회 모두 mode=ro(+PRAGMA query_only) [관찰: local_mcp.LocalDb, localdb.LocalDb, "
                                "prefetch.topic_vocab, grounding.Lexicon.from_sqlite]. 쓰기는 build.py 재생성 때만"}


def b_fts(n: int) -> dict:
    con = sqlite3.connect(":memory:")
    src =sqlite3.connect(RO, uri=True)
    cols = [r[1] for r in src.execute("PRAGMA table_info(names_ko)")]
    rows = src.execute("SELECT kind, id, name_ko, name_en FROM names_ko").fetchall() if {"kind", "id"} <= set(cols) \
        else [(None, None, a, b) for a, b in src.execute("SELECT name_ko, name_en FROM names_ko")]
    src.close()
    con.execute("CREATE TABLE names_ko(kind, id, name_ko, name_en)")
    con.executemany("INSERT INTO names_ko VALUES (?,?,?,?)", rows)
    con.execute("CREATE INDEX nk ON names_ko(name_ko)")
    t0 = time.perf_counter()
    con.execute("CREATE VIRTUAL TABLE f USING fts5(name_ko, name_en, content='names_ko', content_rowid='rowid', tokenize='trigram')")
    con.execute("INSERT INTO f(rowid, name_ko, name_en) SELECT rowid, name_ko, name_en FROM names_ko")
    build_ms = (time.perf_counter() - t0) * 1000
    random.seed(7)
    sample = [r[2] for r in random.sample(rows, 200) if r[2]]
    terms3 = [s[1:4] for s in sample if len(s) >= 4][:60]
    terms2 = [s[:2] for s in sample][:60]
    like = lambda t: con.execute("SELECT rowid FROM names_ko WHERE name_ko LIKE ? OR name_en LIKE ? LIMIT 50",  # noqa: E731
                                 (f"%{t}%", f"%{t}%")).fetchall()
    fts = lambda t: con.execute("SELECT rowid FROM f WHERE f MATCH ? LIMIT 50", (f'"{t}"',)).fetchall()  # noqa: E731
    fts_like = lambda t: con.execute("SELECT rowid FROM f WHERE name_ko LIKE ? LIMIT 50", (f"%{t}%",)).fetchall()  # noqa: E731
    exact = lambda t: con.execute("SELECT rowid FROM names_ko WHERE name_ko = ?", (t,)).fetchall()  # noqa: E731

    def run(fn, terms):
        xs = []
        for _ in range(max(1, n // len(terms))):
            for t in terms:
                t0 = time.perf_counter()
                fn(t)
                xs.append((time.perf_counter() - t0) * 1000)
        return C.stats(xs)
    plan_like = [r[-1] for r in con.execute("EXPLAIN QUERY PLAN SELECT rowid FROM names_ko WHERE name_ko LIKE '%ab%'")]
    plan_fts2 = [r[-1] for r in con.execute("EXPLAIN QUERY PLAN SELECT rowid FROM f WHERE name_ko LIKE '%ab%'")]
    return {"rows": len(rows), "trigram_build_ms": round(build_ms, 1),
            "like_scan_3char": run(like, terms3), "fts_trigram_match_3char": run(fts, terms3),
            "fts_trigram_like_3char": run(fts_like, terms3), "fts_trigram_like_2char": run(fts_like, terms2),
            "like_scan_2char": run(like, terms2), "exact_index": run(exact, [s for s in sample][:60]),
            "plan_like": plan_like, "plan_fts_like_2char": plan_fts2,
            "note": "trigram 은 3글자 이상 부분 일치만 색인을 쓴다. 한국어 2글자 이름(예: 볼진)은 스캔으로 떨어진다. unicode61 은 "
                    "공백 단위 토큰이라 한국어 부분 일치(조사 붙은 어절)를 못 찾는다"}


def b_lexicon(tmp: Path, n: int) -> dict:
    import wask.grounding as gr
    xs = []
    for _ in range(max(3, n)):
        t0 = time.perf_counter()
        lex = gr.Lexicon.from_sqlite(C.DB)
        xs.append((time.perf_counter() - t0) * 1000)
    tracemalloc.start()
    lex = gr.Lexicon.from_sqlite(C.DB)
    cur, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    pk = tmp / "lexicon.pickle"
    C.guard_write(pk)
    t0 = time.perf_counter()
    blob = pickle.dumps(lex, protocol=pickle.HIGHEST_PROTOCOL)
    dump_ms = (time.perf_counter() - t0) * 1000
    pk.write_bytes(blob)
    pl = []
    for _ in range(max(5, n)):
        t0 = time.perf_counter()
        pickle.loads(pk.read_bytes())
        pl.append((time.perf_counter() - t0) * 1000)
    # marshal: 순수 튜플로 평탄화한 뒤 Entity 재구성까지
    flat = {k: [tuple(getattr(e, f) for f in ("kind", "id", "name", "faction")) for e in v] for k, v in lex.by_norm.items()}
    mb = marshal.dumps(flat)
    mf = tmp / "lexicon.marshal"
    C.guard_write(mf)
    mf.write_bytes(mb)
    ml, mr = [], []
    for _ in range(max(5, n)):
        t0 = time.perf_counter()
        d = marshal.loads(mf.read_bytes())
        t1 = time.perf_counter()
        ml.append((t1 - t0) * 1000)
        _ = {k: [gr.Entity(a, b, c, f) for a, b, c, f in v] for k, v in d.items()}
        mr.append((time.perf_counter() - t1) * 1000)
    return {"from_sqlite": C.stats(xs), "entries_by_norm": len(lex.by_norm), "entities_by_id": len(lex.by_id),
            "tracemalloc_mb": round(cur / 1048576, 1), "tracemalloc_peak_mb": round(peak / 1048576, 1),
            "pickle_dump_ms": round(dump_ms, 1), "pickle_bytes": len(blob), "pickle_load": C.stats(pl),
            "marshal_bytes": len(mb), "marshal_load_only": C.stats(ml), "marshal_rebuild_entities": C.stats(mr),
            "note": "marshal 은 kind/id/name/faction 만(축소판). pickle 은 전체 객체 그대로. 캐시는 DB sha 를 키로 무효화해야 한다"}


def synth_chunks(nchunks: int):
    import wask.wiki as W
    random.seed(11)
    syll = [chr(c) for c in range(0xAC00, 0xAC00 + 400, 7)]
    words = ["".join(random.choice(syll) for _ in range(random.randint(2, 4))) for _ in range(3000)] + \
            [f"word{i}" for i in range(500)]
    pages = []
    out = []
    for i in range(nchunks):
        if i % 5 == 0:
            pages.append(W.Page(Path(f"p{i}.md"), f"p{i}.md", {"title": f"페이지 {i}", "tags": [random.choice(words)],
                                                              "factions": ["Alliance"] if i % 2 else []}, ""))
        txt = " ".join(random.choice(words) for _ in range(120))
        out.append(W.Chunk(pages[-1], f"h{i}", txt, W.tokenize(f"h{i} h{i} {txt}"),
                           frozenset(W.tokenize(pages[-1].title))))
    return out, words


def b_wiki(tmp: Path, n: int) -> dict:
    import wask.wiki as W
    out = {"real_pages": len(W.iter_page_paths(C.WIKI))}
    store = W.WikiStore(C.WIKI)
    store.search("퀘스트")
    out["real_search_incl_refresh"] = C.bench(lambda: store.search("퀘스트 체인 보상"), n)
    out["real_signature_only"] = C.bench(store._signature, n)
    for nc in (1000, 10000):
        chunks, words = synth_chunks(nc)
        r = W.Bm25Retriever()
        t0 = time.perf_counter()
        r.index(chunks)
        idx_ms = (time.perf_counter() - t0) * 1000
        qs = [" ".join(random.sample(words, 3)) for _ in range(30)]
        xs = []
        for _ in range(max(1, n // 30)):
            for q in qs:
                t0 = time.perf_counter()
                r.search(q, {"faction": "Alliance"}, 5)
                xs.append((time.perf_counter() - t0) * 1000)
        out[f"bm25_{nc}_chunks"] = {"index_ms": round(idx_ms, 1), "search": C.stats(xs)}
    # 서명 비용(파일 수 비례): 합성 1k 파일
    root = tmp / "wiki1k"
    C.guard_write(root)
    (root / "g").mkdir(parents=True)
    for i in range(1000):
        (root / "g" / f"p{i}.md").write_text(f"---\ntitle: p{i}\nstatus: draft\n---\n# p{i}\n본문 {i}\n", encoding="utf-8")
    s1k = W.WikiStore(root)
    out["signature_1k_files"] = C.bench(s1k._signature, max(10, n // 10))
    out["note"] = ("WikiStore.search 는 호출마다 refresh() → rglob + 파일당 stat 2회로 변경을 확인한다. 검색 자체는 전 청크 선형 BM25"
                   " (역색인 없음: 청크별 tf dict 를 모두 순회).")
    return out


def main(argv=None) -> int:
    ap = C.arg_parser("B. 로컬 DB와 검색")
    ap.add_argument("--only", default=None)
    a = ap.parse_args(argv)
    n = a.n or (20 if a.quick else 60)
    tmp = C.scratch()
    only = set(a.only.split(",")) if a.only else None
    res = {"rss_mb_start": rss_mb()}
    plan = [("tools", lambda: b_tools(n)), ("cold", lambda: b_cold(3 if a.quick else 10)), ("open", lambda: b_open(n * 5)),
            ("fts", lambda: b_fts(n * 5)), ("lexicon", lambda: b_lexicon(tmp, 3 if a.quick else 8)),
            ("wiki", lambda: b_wiki(tmp, n * 2))]
    try:
        for name, fn in plan:
            if only and name not in only:
                continue
            t0 = time.perf_counter()
            try:
                res[name] = fn()
            except Exception as e:
                import traceback
                res[name] = {"error": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()[-800:]}
            print(f"[bench_db] {name} {time.perf_counter() - t0:.1f}s", flush=True)
        res["rss_mb_end"] = rss_mb()
    finally:
        C.cleanup()
    p = C.save("db" if not only else "db_" + "_".join(sorted(only)), {"results": res}, Path(a.out))
    print(f"[bench_db] → {C.rel(p)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
