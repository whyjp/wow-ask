"""A. 서비스 경로 지연(LLM 제외) 측정. 표준 라이브러리만. claude 를 부르지 않는다.

    python -X utf8 tools/wowf_ask/bench/bench_service.py [--quick] [--out docs/results/performance]

측정 항목
- frame: `WFA|1|` 라인 파서(parse_frame + query_input)
- tail: FileTail.poll 한 번(새 줄 없음/1줄 추가), 로그 크기 1MB·16MB, 서비스 폴링 주기 20ms 기준 CPU 비율
- prespawn: validate_query → cache_key → prompt_with_prefetch(사전 조회 포함) → build_cmd (평가 74문항, 웜)
- prespawn_cold: 새 파이썬 프로세스에서 첫 질의(임포트 + 어휘 적재 포함)와 둘째 질의
- stream: 합성 stream-json(도구 1회 + 부분 메시지 + 결과)을 가짜 popen 으로 재생한 ask_stream 처리 시간
- service_e2e: 임시 폴더에 AskService 를 띄우고 가짜 popen 러너로 Q 프레임 추가 → 슬롯 Data.lua 에 최종 ok 가 보일 때까지
  (+ _finalize, _ground, write_window, cache.put, thread 기록 구간별 계측: 인스턴스 메서드를 감싸 시간만 잰다)
- slots: render_data/fit_record, write_window 12칸·48칸, 쓰기 직후 다른 핸들에서 읽기(가시성)
- cache_put: Cache.put(전체 파일 indent=1 재기록) 항목 수별
- json: 스트림 한 줄/결과 json.loads·dumps, SSE detail 직렬화
쓰기는 모두 임시 폴더. 로컬 DB·위키는 읽기 전용.
"""
from __future__ import annotations

import io
import json
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _common as C  # noqa: E402

import wask.claude_runner as claude_runner  # noqa: E402
import wask.service as service  # noqa: E402
import wask.wask_paths as wask_paths  # noqa: E402
from wask.slots import SlotStore, render_data, fit_record  # noqa: E402


# ---------------------------------------------------------------- 공통 재료
def local_cfg():
    return wask_paths.mcp_command("local_mcp", "--db", str(C.DB), "--faction", "Alliance", "--race", "Human", "--class", "MAGE")


def wiki_cfg():
    return wask_paths.mcp_command("wiki_mcp", "--wiki-dir", str(C.WIKI))


def q_frame_fields(text: str, slot: int = 1, qid: str = "BENCHQ-001", tid: str | None = None) -> dict:
    f = {"qid": qid, "intent": "ask", "text": text, "race": "Human", "faction": "Alliance", "class": "MAGE",
         "level": "25", "locale": "koKR", "slot": str(slot), "turn": "1", "t_epoch": str(int(time.time())),
         "zone": "엘윈 숲", "subzone": "골드샤인", "mapid": "1429", "x": "42.1", "y": "65.3", "spec": "냉기",
         "xp": "36", "talents": "0", "ilvl": "14", "quests": "60,10,0,가짜 퀘스트 하나~61,11,0,가짜 퀘스트 둘",
         "profs": "재봉:75,요리:40"}
    if tid:
        f.update(tid=tid, tn="1")
    return f


def log_line(sid, seq, kind, fields) -> str:
    return "12/3 12:00:00.000  [N][Lua] " + service.encode_frame(sid, seq, kind, fields) + "\n"


def answer_lines(names: list[str]) -> list[str]:
    nm = names or ["스톰윈드"]
    out = []
    for i in range(6):
        n = nm[i % len(nm)]
        out.append(f"{i + 1}. {n}은(는) 얼라이언스 지역에 있으며 레벨 {10 + i} 구간에서 방문하기 좋습니다. 좌표 (42.{i}, 65.{i}) 근처를 확인하세요.")
    return out


def synthetic_stream(tool_body: str, lines: list[str], n_chunks: int = 40) -> list[str]:
    out_obj = {"lines": lines, "conf": "high", "src": "로컬 DB",
               "report": {"headline": "요약", "sections": [{"heading": "답", "items": lines[:3]}]}, "sources": []}
    js = json.dumps(out_obj, ensure_ascii=False)
    step = max(1, len(js) // n_chunks)
    ev = [json.dumps({"type": "system", "subtype": "init", "model": "haiku", "tools": ["x"]}),
          json.dumps({"type": "assistant", "message": {"content": [
              {"type": "tool_use", "id": "t1", "name": "mcp__wowlocal__local_place", "input": {"name": "x"}}]}}),
          json.dumps({"type": "user", "message": {"content": [
              {"type": "tool_result", "tool_use_id": "t1", "content": [{"type": "text", "text": tool_body}]}]}},
                     ensure_ascii=False),
          json.dumps({"type": "stream_event", "event": {"type": "content_block_start", "index": 1,
                                                        "content_block": {"type": "tool_use", "name": "StructuredOutput"}}})]
    for i in range(0, len(js), step):
        ev.append(json.dumps({"type": "stream_event", "event": {"type": "content_block_delta", "index": 1,
                                                                "delta": {"type": "input_json_delta",
                                                                          "partial_json": js[i:i + step]}}},
                             ensure_ascii=False))
    ev.append(json.dumps({"type": "assistant", "message": {"content": [
        {"type": "tool_use", "id": "t2", "name": "StructuredOutput", "input": out_obj}]}}, ensure_ascii=False))
    ev.append(json.dumps({"type": "user", "message": {"content": [
        {"type": "tool_result", "tool_use_id": "t2", "content": [{"type": "text", "text": "ok"}]}]}}))
    ev.append(json.dumps({"type": "result", "is_error": False, "subtype": "success", "total_cost_usd": 0.0,
                          "duration_ms": 1, "num_turns": 2, "structured_output": out_obj}, ensure_ascii=False))
    return ev


def make_popen(stream_lines: list[str]):
    class FakeProc:
        returncode = 0

        def __init__(self, *a, **k):
            self.stdout = io.StringIO("\n".join(stream_lines) + "\n")
            self.stderr = io.StringIO("")

        def wait(self):
            return 0

        def kill(self):
            pass
    return FakeProc


class StubWowdb:
    """원격 wowdb 대신: 네트워크 없이 즉시 실패(원격 해석 구간은 문헌·이전 실측으로 따로 적는다)."""

    def call(self, tool, args):
        import wask.wowdb as wowdb
        raise wowdb.WowdbError("bench: network disabled")


def tool_body_for(text: str, prof: dict) -> tuple[str, list[str]]:
    """질문의 사전 조회 계획 첫 조회를 프로세스 안에서 실행한 본문(합성 스트림의 도구 결과로 쓴다)과 일치 이름."""
    import wask.prefetch as prefetch
    pf = prefetch.Prefetcher.from_configs(local_cfg(), wiki_cfg())
    _intent, matches, calls, _sk = pf.plan(text)
    names = [n for _k, n in matches]
    if calls:
        c = pf._exec(calls[0])
        if c.ok:
            return c.body, names
    return json.dumps({"kind": "none", "results": []}), names


# ---------------------------------------------------------------- 항목
def b_frame(n: int) -> dict:
    line = log_line("ABCDEFGH", 12, "Q", q_frame_fields("엘윈 숲에서 늑대 가죽은 어디서 구해?"))
    pump = log_line("ABCDEFGH", 13, "PUMP", {"n": 1, "pad": "x" * 3880})
    return {"line_bytes": len(line.encode("utf-8")),
            "parse_frame_q": C.bench(lambda: service.parse_frame(line), n),
            "parse_frame_pump": C.bench(lambda: service.parse_frame(pump), n),
            "parse_plus_query_input": C.bench(lambda: service.query_input(service.parse_frame(line).payload), n),
            "decode_utf8": C.bench(lambda: line.encode("utf-8").decode("utf-8"), n)}


def b_tail(tmp: Path, n: int) -> dict:
    out = {"poll_sec": service.POLL_SEC}
    for size_mb in (1, 16):
        p = tmp / f"General_{size_mb}.log"
        C.guard_write(p)
        with open(p, "wb") as f:
            chunk = (b"12/3 12:00:00.000  [N][Lua] filler line for size " + b"x" * 60 + b"\n") * 8000
            while f.tell() < size_mb * 1024 * 1024:
                f.write(chunk)
        tail = service.FileTail(p, start_at_end=True)
        tail.poll()
        idle = C.bench(tail.poll, n)
        line = log_line("ABCDEFGH", 1, "Q", q_frame_fields("질문")).encode("utf-8")
        samples = []
        for _ in range(min(n, 200)):
            with open(p, "ab") as f:
                f.write(line)
            t0 = time.perf_counter()
            got = tail.poll()
            samples.append((time.perf_counter() - t0) * 1000)
            assert got, "tail 이 새 줄을 읽지 못함"
        out[f"{size_mb}MB"] = {"idle_poll": idle, "poll_one_line": C.stats(samples),
                               "cpu_share_idle_pct": round(idle["p50"] / (service.POLL_SEC * 1000) * 100, 2)}
    # 프레임이 로그에 보인 뒤 서비스가 읽기까지의 평균 대기 = 폴링 주기/2 (+ 처리 시간)
    out["expected_wait_ms"] = {"mean": service.POLL_SEC * 1000 / 2, "max": service.POLL_SEC * 1000}
    return out


def b_prespawn(qs: list[dict], n_rep: int) -> dict:
    lc, wc = local_cfg(), wiki_cfg()
    # 첫 호출(어휘·주제어 적재)은 예산 밖: 여기서 미리 적재해 웜 상태만 잰다
    t0 = time.perf_counter()
    claude_runner.prompt_with_prefetch(claude_runner.validate_query(C.query_dict("스톰윈드")), "deep", lc, wc)
    first_ms = (time.perf_counter() - t0) * 1000
    parts = {"validate_query": [], "cache_key": [], "build_prompt": [], "prefetch_total": [], "build_cmd": [],
             "total": []}
    pf_counts, pf_ms_internal, prompt_bytes, sys_bytes, cmd_bytes = [], [], [], [], []
    for _ in range(n_rep):
        for item in qs:
            qd = C.query_dict(item["text"], item["profile"] or None)
            t0 = time.perf_counter()
            q = claude_runner.validate_query(qd)
            t1 = time.perf_counter()
            claude_runner.cache_key(q)
            t2 = time.perf_counter()
            claude_runner.build_prompt(q)
            t3 = time.perf_counter()
            prompt, pf = claude_runner.prompt_with_prefetch(q, "deep", lc, wc)
            t4 = time.perf_counter()
            cmd = claude_runner.build_cmd(prompt, local_mcp=lc, wiki_mcp=wc, state_mcp=None, game_mcp=None)
            t5 = time.perf_counter()
            for k, a, b in (("validate_query", t0, t1), ("cache_key", t1, t2), ("build_prompt", t2, t3),
                            ("prefetch_total", t3, t4), ("build_cmd", t4, t5), ("total", t0, t5)):
                parts[k].append((b - a) * 1000)
            if pf is not None:
                s = pf.summary()
                pf_counts.append(s["n"])
                pf_ms_internal.append(s["ms"])
            prompt_bytes.append(len(prompt.encode("utf-8")))
            sys_bytes.append(len(cmd[cmd.index("--system-prompt") + 1].encode("utf-8")))
            cmd_bytes.append(sum(len(str(x).encode("utf-8")) + 1 for x in cmd))
    return {"n_questions": len(qs), "reps": n_rep, "first_call_ms_incl_lexicon": round(first_ms, 1),
            **{k: C.stats(v) for k, v in parts.items()},
            "prefetch_internal_ms": C.stats(pf_ms_internal), "prefetch_calls_per_q": C.stats(pf_counts),
            "prefetch_any_rate": round(len(pf_counts) / (len(qs) * n_rep), 3),
            "user_prompt_bytes": C.stats(prompt_bytes), "system_prompt_bytes": C.stats(sys_bytes),
            "cmdline_bytes": C.stats(cmd_bytes),
            "note": "Windows CreateProcess 명령줄 한도 32,767자. 시스템 프롬프트·스키마·MCP 구성을 모두 인자로 넘긴다."}


COLD_SNIPPET = r"""
import sys, time, json
t0 = time.perf_counter()
sys.path.insert(0, sys.argv[1])
import wask.claude_runner as claude_runner, wask.prefetch as prefetch, wask.grounding, wask.local_mcp, wask.wiki_mcp, wask.wask_paths as wask_paths
t1 = time.perf_counter()
lc = wask_paths.mcp_command("local_mcp", "--db", sys.argv[2], "--faction", "Alliance")
wc = wask_paths.mcp_command("wiki_mcp", "--wiki-dir", sys.argv[3])
q = claude_runner.validate_query({"intent": "ask", "race": "Human", "faction": "Alliance", "class": "MAGE", "level": 25,
                                  "locale": "koKR", "text": sys.argv[4], "meta": {}})
t2 = time.perf_counter()
claude_runner.prompt_with_prefetch(q, "deep", lc, wc)
t3 = time.perf_counter()
claude_runner.prompt_with_prefetch(q, "deep", lc, wc)
t4 = time.perf_counter()
t5 = time.perf_counter(); grounding.Lexicon.from_sqlite(sys.argv[2]); t6 = time.perf_counter()
print(json.dumps({"import_ms": (t1-t0)*1000, "first_prefetch_ms": (t3-t2)*1000, "second_prefetch_ms": (t4-t3)*1000,
                  "service_load_lexicon_again_ms": (t6-t5)*1000}))
"""


def b_prespawn_cold(n: int) -> dict:
    res = {"import_ms": [], "first_prefetch_ms": [], "second_prefetch_ms": [], "service_load_lexicon_again_ms": [],
           "process_wall_ms": []}
    for _ in range(n):
        t0 = time.perf_counter()
        cp = subprocess.run([sys.executable, "-X", "utf8", "-c", COLD_SNIPPET, str(C.ASK), str(C.DB), str(C.WIKI),
                             "스톰윈드는 어떤 도시야?"], capture_output=True, text=True, encoding="utf-8", timeout=120)
        wall = (time.perf_counter() - t0) * 1000
        if cp.returncode != 0:
            return {"error": cp.stderr[-300:]}
        d = json.loads(cp.stdout.strip().splitlines()[-1])
        for k, v in d.items():
            res[k].append(v)
        res["process_wall_ms"].append(wall)
    out = {k: C.stats(v) for k, v in res.items()}
    out["note"] = ("서비스는 시작 시 load_lexicon 으로 근거 검증 사전을 1회 적재하지만, 사전 조회(prefetch.lexicon)는 "
                   "별도 캐시라 첫 질의에서 같은 사전을 한 번 더 적재한다(first_prefetch_ms).")
    return out


def b_stream(qs: list[dict], n: int) -> dict:
    lc, wc = local_cfg(), wiki_cfg()
    samples_pf, samples_nopf, n_lines = [], [], []
    for item in qs[:12]:
        body, names = tool_body_for(item["text"], item["profile"])
        stream = synthetic_stream(body, answer_lines(names))
        n_lines.append(len(stream))
        pop = make_popen(stream)
        qd = C.query_dict(item["text"], item["profile"] or None)
        for _ in range(max(1, n // 12)):
            got = []
            t0 = time.perf_counter()
            r = claude_runner.ask(qd, on_event=got.append, popen=pop, local_mcp=lc, wiki_mcp=wc,
                                  on_lines=lambda *a: None)
            samples_pf.append((time.perf_counter() - t0) * 1000)
            assert r.get("ok"), r.get("error")
            t0 = time.perf_counter()
            claude_runner.ask(qd, on_event=got.append, popen=pop, local_mcp=lc, wiki_mcp=wc, prefetch=False,
                              on_lines=lambda *a: None)
            samples_nopf.append((time.perf_counter() - t0) * 1000)
    return {"stream_events_per_run": C.stats(n_lines), "ask_stream_with_prefetch": C.stats(samples_pf),
            "ask_stream_no_prefetch": C.stats(samples_nopf),
            "note": "watchdog 스레드 시작·정지(poll 0.5s, 이벤트 대기) 포함. 실제 CLI 에서는 이벤트가 수 초 간격으로 와서 파싱은 이벤트당 수십 µs."}


def b_slots(tmp: Path, n: int) -> dict:
    root = tmp / "slots"
    C.guard_write(root)
    st = SlotStore(root, n_slots=64)
    st.init()
    final = {"status": "ok", "qid": "BENCHQ-001", "intent": "ask", "cached": False, "t": int(time.time()), "ms": 21000,
             "lines": answer_lines(["스톰윈드", "골드샤인", "호숫골"]) * 2,
             "src": "로컬 DB", "conf": "high",
             "refs": [{"k": "g", "id": 1000 + i, "n": f"NPC {i}", "ko": f"엔피시 {i}", "map": 1429, "x": 42.5, "y": 65.1}
                      for i in range(16)]}
    part = {"status": "part", "qid": "BENCHQ-001", "intent": "ask", "t": int(time.time()), "ms": 9000, "hb": 3, "el": 9.0,
            "progress": {"stage": "lookup", "label": "로컬 DB에서 스톰윈드 확인", "n": 2, "ms": 9000},
            "steps": ["질문 분석", "미리 확인"],
            "facts": [{"text": "스톰윈드: 엘윈 숲의 얼라이언스 도시, 비행 조련사 (자료: 로컬 DB)", "kind": "place", "src": "local"}] * 6}
    out = {"final_bytes": len(render_data(1, fit_record(1, final)).encode("utf-8")),
           "part_bytes": len(render_data(1, fit_record(1, part)).encode("utf-8")),
           "render_final": C.bench(lambda: render_data(1, final), n),
           "fit_record_final": C.bench(lambda: fit_record(1, final), n),
           "write_window_12_final": C.bench(lambda: st.write_window(1, 12, final), max(20, n // 10)),
           "write_window_48_part": C.bench(lambda: st.write_window(1, 48, part), max(20, n // 10)),
           "write_one_part": C.bench(lambda: st.write(1, part), max(50, n // 4)),
           "fsync": "없음 [관찰: slots._write_atomic 은 write→os.replace, flush/fsync 호출 없음]"}
    # 가시성: 다른 핸들로 즉시 읽어 새 내용이 보이는가(같은 머신, NTFS)
    vis = []
    for i in range(50):
        rec = dict(part, hb=1000 + i)
        t0 = time.perf_counter()
        st.write(5, rec)
        txt = (root / "WowfAskSlot005" / "Data.lua").read_text(encoding="utf-8")
        vis.append((time.perf_counter() - t0) * 1000)
        assert f"hb = {1000 + i}" in txt
    out["write_then_read_visible_ms"] = C.stats(vis)
    # 질의당 슬롯 파일 쓰기 수 추정(40초 질의): 하트비트 3초 + 진행 갱신(최소 1.5초 간격, 도구 이벤트 때만)
    hb = 40 / service.HB_SEC
    prog = 8
    w48 = out["write_window_48_part"]["p50"]
    out["per_query_estimate_40s"] = {"window_writes": round(hb + prog), "file_writes": round((hb + prog) * 48),
                                     "write_ms_total": round((hb + prog) * w48, 1),
                                     "note": "백그라운드(하트비트 스레드)에서 일어나 응답 지연에는 직접 더해지지 않음. 디스크 쓰기량·Defender 검사 부하"}
    return out


def b_cache_put(tmp: Path, n: int) -> dict:
    out = {}
    res = {"ok": True, "lines": answer_lines(["스톰윈드"]), "src": "로컬 DB", "conf": "high",
           "report": {"headline": "h", "sections": [{"heading": "a", "items": ["x" * 200] * 5}]},
           "sources": [{"title": "t", "url": "https://example.com"}],
           "refs": [{"k": "g", "id": i, "n": "x"} for i in range(16)], "entities_used": {}}
    for entries in (6, 200, 1000):
        p = tmp / f"cache_{entries}.json"
        C.guard_write(p)
        c = service.Cache(p)
        for i in range(entries):
            c.data[f"ask|k{i}"] = {"t": time.time(), **{k: v for k, v in res.items() if k != "ok"}, "ms": 1}
        k = [0]

        def put():
            k[0] += 1
            c.put(f"ask|bench{k[0] % 5}", res, 20000)
        out[f"entries_{entries}"] = {"put": C.bench(put, max(10, n // 20)), "file_bytes": p.stat().st_size}
    return out


def b_json(n: int) -> dict:
    ev = {"type": "stream_event", "event": {"type": "content_block_delta", "index": 1,
                                            "delta": {"type": "input_json_delta", "partial_json": "줄 내용 " * 8}}}
    line = json.dumps(ev, ensure_ascii=False)
    big = json.dumps({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t",
                                                               "content": [{"type": "text", "text": "가" * 6000}]}]}},
                     ensure_ascii=False)
    detail = {"qid": "x", "lines": answer_lines(["a"]), "report": {"sections": [{"items": ["y" * 200] * 8}] * 4},
              "grounding": {"verdicts": [{"claim": "z" * 80, "verdict": "supported"}] * 60},
              "progress_log": [{"stage": "lookup", "label": "로컬 DB", "ms": 1}] * 10,
              "entities": {f"g:{i}": {"k": "g", "id": i, "n": "x", "map": 1, "x": 1.0, "y": 2.0} for i in range(30)}}
    return {"loads_stream_delta": C.bench(lambda: json.loads(line), n * 5),
            "loads_tool_result_6KB": C.bench(lambda: json.loads(big), n),
            "dumps_sse_detail": C.bench(lambda: json.dumps(detail, ensure_ascii=False), n),
            "detail_bytes": len(json.dumps(detail, ensure_ascii=False).encode("utf-8")),
            "orjson": "미설치(설치 금지) → 측정 없음. 비교는 [문헌]으로만 적는다"}


# ---------------------------------------------------------------- 서비스 e2e
class Timed:
    """인스턴스 메서드를 감싸 호출 시간만 모은다(코드 수정 없음)."""

    def __init__(self):
        self.t: dict = {}

    def wrap(self, obj, name, key=None):
        fn = getattr(obj, name)
        key = key or name
        bucket = self.t.setdefault(key, [])

        def w(*a, **k):
            t0 = time.perf_counter()
            try:
                return fn(*a, **k)
            finally:
                bucket.append((time.perf_counter() - t0) * 1000)
        setattr(obj, name, w)


def b_service_e2e(tmp: Path, qs: list[dict], n: int) -> dict:
    import wask.localdb as localdb
    import wask.memory as memory
    import wask.wowdb as wowdb
    (tmp / "game" / "Logs").mkdir(parents=True, exist_ok=True)
    glog = tmp / "game" / "Logs" / "General.log"
    glog.write_text("", encoding="utf-8")
    slots_root = tmp / "slots_e2e"
    for p in (glog, slots_root):
        C.guard_write(p)
    st = SlotStore(slots_root)
    st.init()
    local = localdb.LocalDb.open(C.DB)
    lc = wask_paths.mcp_command("local_mcp", "--db", str(C.DB))
    lex = service.load_lexicon(C.DB)
    streams = {}
    for item in qs:
        body, names = tool_body_for(item["text"], item["profile"])
        streams[item["id"]] = synthetic_stream(body, answer_lines(names))
    current = {"stream": None}

    def ask_fn(q, on_event=None, state_mcp=None, game_mcp=None, tier="deep", proc_holder=None, timeout=None,
               local_mcp=None, wowdb=True, wiki_mcp=None, on_lines=None, **_kw):
        return claude_runner.ask(q, on_event=on_event or (lambda e: None), popen=make_popen(current["stream"]),
                                 state_mcp=state_mcp, game_mcp=game_mcp, tier=tier, local_mcp=local_mcp, wowdb=wowdb,
                                 wiki_mcp=wiki_mcp, on_lines=on_lines, timeout=timeout or 180)

    resolver = wowdb.Resolver(client=StubWowdb(), cache=wowdb.EntityCache(tmp / "entities_cache.json"), local=local)
    threads = memory.ThreadStore(tmp / "threads")
    svc = service.AskService(tmp / "game", st, service.Cache(tmp / "cache.json"), service.CostLog(tmp / "costs.jsonl"),
                             ask_fn=ask_fn, log=lambda *_a: None, names=service.NamesKo(tmp / "names_ko.json"),
                             resolver=resolver, profiles=None, rpc=None, local=local, local_mcp=lc,
                             wiki_mcp=service.wiki_mcp_config(C.REPO), lexicon=lex, threads=threads)
    tm = Timed()
    for name in ("_finalize", "_ground", "_on_lines", "_finish", "_link_sources", "_thread_turn", "_apply_local"):
        tm.wrap(svc, name)
    tm.wrap(svc.slots, "write_window")
    tm.wrap(svc.cache, "put", "cache_put")
    tm.wrap(svc, "on_q")
    # SSE 소비자: 대시보드 스트림과 같은 직렬화 비용
    sub = svc.bus.subscribe()
    sse = {"n": 0, "ms": []}
    stop = threading.Event()

    def consume():
        while not stop.is_set():
            for ev, data in sub.get_all(0.2):
                t0 = time.perf_counter()
                json.dumps(data, ensure_ascii=False)
                sse["ms"].append((time.perf_counter() - t0) * 1000)
                sse["n"] += 1
    threading.Thread(target=consume, daemon=True).start()
    runner = threading.Thread(target=svc.run, daemon=True)
    runner.start()
    time.sleep(0.5)
    seq = [0]

    def frame(kind, **f):
        seq[0] += 1
        with open(glog, "a", encoding="utf-8") as fh:
            fh.write(log_line("BENCHSID", seq[0], kind, {k: str(v) for k, v in f.items()}))
    frame("HELLO", build="71139", slots="256", ver="1", t_epoch=str(int(time.time())))
    time.sleep(0.5)
    rows = []
    slot = 1
    runs = 0
    while runs < n:
        for item in qs:
            if runs >= n:
                break
            current["stream"] = streams[item["id"]]
            qid = f"BENCHQ-{runs + 1:03d}"   # 질의 ID 형식(계약 28절)
            path = slots_root / f"WowfAskSlot{slot:03d}" / "Data.lua"
            t0 = time.perf_counter()
            frame("Q", **q_frame_fields(item["text"], slot=slot, qid=qid, tid="BENCHT"))
            t_part = t_ok = None
            deadline = time.perf_counter() + 20
            while time.perf_counter() < deadline:
                try:
                    txt = path.read_text(encoding="utf-8")
                except OSError:
                    txt = ""
                if qid in txt:
                    if t_part is None and 'status = "part"' in txt:
                        t_part = (time.perf_counter() - t0) * 1000
                    if 'status = "ok"' in txt or 'status = "error"' in txt:
                        t_ok = (time.perf_counter() - t0) * 1000
                        break
                time.sleep(0.001)
            # 작업 스레드가 끝날 때까지(최종 _finish) 기다린다
            while svc.current is not None or not svc.jobs.empty():
                time.sleep(0.002)
            t_done = (time.perf_counter() - t0) * 1000
            rows.append({"first_part_ms": t_part, "ok_visible_ms": t_ok, "job_done_ms": t_done})
            runs += 1
            slot = slot + service.WINDOW_MULTI if slot + 2 * service.WINDOW_MULTI <= 256 else 1
    stop.set()
    svc.stop_event.set()
    runner.join(5)
    out = {"n": len(rows),
           "q_to_first_part_visible": C.stats([r["first_part_ms"] for r in rows if r["first_part_ms"] is not None]),
           "q_to_final_ok_visible": C.stats([r["ok_visible_ms"] for r in rows if r["ok_visible_ms"] is not None]),
           "q_to_job_done": C.stats([r["job_done_ms"] for r in rows]),
           "sections": {k: C.stats(v) for k, v in tm.t.items() if v},
           "sse": {"events": sse["n"], "per_query": round(sse["n"] / max(1, len(rows)), 1), "dumps_ms": C.stats(sse["ms"])},
           "early_lines_used": sum(1 for r in rows if r["ok_visible_ms"] is not None),
           "note": ("LLM 시간 0(가짜 popen 이 합성 stream-json 을 즉시 재생). 포함: 로그 tail 폴링(20ms), 프레임 파싱, on_q(스레드 "
                    "메모리 조립·캐시 조회·하트비트 첫 레코드), 작업 스레드 대기, 사전 조회, 명령 구성, 스트림 처리, on_lines 선기록"
                    "(_finalize remote=False, autolink, grounding, 48칸 쓰기), 최종 _finish. 원격 wowdb 이름 해석은 스텁으로 즉시 실패."
                    " 제외: claude 프로세스·MCP 서버 기동(bench_spawn), 애드온 폴링 대기(평균 2초).")}
    return out


def main(argv=None) -> int:
    ap = C.arg_parser("A. 서비스 경로 지연(LLM 제외)")
    ap.add_argument("--only", default=None, help="쉼표로 구분한 항목만 (frame,tail,prespawn,prespawn_cold,stream,service_e2e,slots,cache_put,json)")
    a = ap.parse_args(argv)
    n = a.n or (60 if a.quick else 300)
    qs = C.sample_questions()
    tmp = C.scratch()
    only = set(a.only.split(",")) if a.only else None
    res = {}
    plan = [("frame", lambda: b_frame(n * 10)),
            ("tail", lambda: b_tail(tmp, n)),
            ("prespawn", lambda: b_prespawn(qs, 1 if a.quick else 3)),
            ("prespawn_cold", lambda: b_prespawn_cold(3 if a.quick else 10)),
            ("stream", lambda: b_stream(qs, 24 if a.quick else 60)),
            ("service_e2e", lambda: b_service_e2e(tmp, qs[:20], 20 if a.quick else 40)),
            ("slots", lambda: b_slots(tmp, n)),
            ("cache_put", lambda: b_cache_put(tmp, n)),
            ("json", lambda: b_json(n))]
    try:
        for name, fn in plan:
            if only and name not in only:
                continue
            t0 = time.perf_counter()
            try:
                res[name] = fn()
            except Exception as e:  # 한 항목 실패가 전체를 막지 않게
                import traceback
                res[name] = {"error": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()[-800:]}
            print(f"[bench_service] {name} {time.perf_counter() - t0:.1f}s", flush=True)
    finally:
        C.cleanup()
    p = C.save("service" if not only else "service_" + "_".join(sorted(only)), {"results": res}, Path(a.out))
    print(f"[bench_service] → {C.rel(p)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
