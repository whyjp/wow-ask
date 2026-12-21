"""원시 루프 골든(docs/36a 11절 3): popen 스텁이 내보내는 stream-json 으로 `ask_stream` 을 돌려, 반환값 전체, on_event 로 나간 이벤트
순서, 줄 선전달(on_lines) 호출, 프로세스 종료 호출, 실행 인자를 골든과 비교한다.

시계는 스텁이 줄을 내보낼 때만 진행한다(호출 횟수에 의존하지 않는다). 시각과 무관하게 흔들리는 값(결과 뒤 정리 스레드의 실측 시간,
호스트 CPU %, 멈춤 후보 표시 이벤트)은 비교 전에 걸러낸다.
골든 갱신: `WASK_UPDATE_GOLDEN=1 python -X utf8 test_rawloop_golden.py` (의도한 동작 변경일 때만).
"""
import io
import json
import os
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wask.claude_runner as cr
import wask.prefetch as prefetch

HERE = Path(__file__).resolve().parent
GOLDEN = HERE / "testdata" / "rawloop_golden.json"

Q = cr.validate_query({"intent": "ask", "race": "Human", "faction": "Alliance", "class": "MAGE", "level": 25,
                       "text": "아우버다인에 가면 뭐해?"})
Q_FAST = cr.validate_query({"intent": "ask", "race": "Human", "faction": "Alliance", "class": "MAGE", "level": 25,
                            "text": "마법사 기본 주문 알려줘"})


class Clock:
    def __init__(self):
        self.t = 1000.0
        self.lock = threading.Lock()

    def __call__(self):
        with self.lock:
            return self.t

    def add(self, s):
        with self.lock:
            self.t += s


# ---------------------------------------------------------------- 스트림 조각
def init(model="claude-haiku-5-5", servers=(("wowlocal", "connected"), ("wowdb", "connected"))):
    return {"type": "system", "subtype": "init", "model": model, "tools": ["a", "b", "c"],
            "mcp_servers": [{"name": n, "status": s} for n, s in servers]}


def msg_start(mid, usage=None):
    return {"type": "stream_event", "event": {"type": "message_start", "message": {
        "id": mid, "model": "claude-haiku-5-5",
        "usage": usage or {"input_tokens": 3, "output_tokens": 1, "cache_creation_input_tokens": 10,
                           "cache_read_input_tokens": 100}}}}


def msg_delta(out):
    return {"type": "stream_event", "event": {"type": "message_delta", "usage": {"output_tokens": out}}}


def so_start(index=1, tid="so1"):
    return {"type": "stream_event", "event": {"type": "content_block_start", "index": index,
                                              "content_block": {"type": "tool_use", "id": tid, "name": "StructuredOutput"}}}


def so_delta(piece, index=1):
    return {"type": "stream_event", "event": {"type": "content_block_delta", "index": index,
                                              "delta": {"type": "input_json_delta", "partial_json": piece}}}


def text_delta(index=0):
    return {"type": "stream_event", "event": {"type": "content_block_delta", "index": index,
                                              "delta": {"type": "text_delta", "text": "..."}}}


def assistant(mid, *blocks):
    return {"type": "assistant", "message": {"id": mid, "content": list(blocks)}}


def tool_use(tid, name, inp=None):
    return {"type": "tool_use", "id": tid, "name": name, "input": inp if inp is not None else {}}


def user(*results):
    return {"type": "user", "message": {"content": list(results)}}


def tool_result(tid, body, err=False, as_list=True):
    return {"type": "tool_result", "tool_use_id": tid, "is_error": err,
            "content": [{"type": "text", "text": body}] if as_list else body}


QUEST_BODY = json.dumps({"kind": "quest", "name": "Stepping Stones", "path": "/forever/quest/79192",
                         "data": [{"id": 79192, "level": 20, "minimumLevel": 18, "name": "Stepping Stones"}]})
ITEM_BODY = json.dumps({"kind": "item", "name": "Linen Cloth", "data": {"id": 2589, "itemLevel": 5}})
LOCAL_BODY = json.dumps({"source": "QuestieDB", "kind": "quest", "id": 79192, "name_ko": "징검돌", "level": 20})

ANSWER = {"lines": ["아우버다인은 어둠의 해안에 있습니다. {q:79192}", "다음으로 {i:2589} 를 모읍니다."], "conf": "high",
          "src": "로컬 DB", "report": {"headline": "요약", "sections": [{"heading": "h", "items": ["a"]}]},
          "sources": [{"title": "t", "url": "https://example.com/a"}], "rq": "아우버다인 할 일"}
ANSWER_JSON = json.dumps(ANSWER, ensure_ascii=False)


def pieces(s, n=7):
    k = max(1, len(s) // n)
    return [s[i:i + k] for i in range(0, len(s), k)]


def final_ok(**kw):
    ev = {"type": "result", "subtype": "success", "is_error": False, "total_cost_usd": 0.012, "duration_ms": 4321,
          "num_turns": 3, "structured_output": ANSWER,
          "usage": {"input_tokens": 9, "output_tokens": 20, "cache_creation_input_tokens": 30, "cache_read_input_tokens": 300,
                    "cache_creation": {"ephemeral_1h_input_tokens": 30, "ephemeral_5m_input_tokens": 0}}}
    ev.update(kw)
    return ev


def normal_stream():
    """정상: 도구 셋(wowlocal, wowdb, WebSearch)을 한 메시지로 병렬 호출 → 최종 답(StructuredOutput) → result."""
    s = [(0, init()), (1, msg_start("m1")), (1, text_delta()),
         (0, assistant("m1", {"type": "thinking", "thinking": "x"}, {"type": "text", "text": "조회합니다 " * 3},
                       tool_use("t1", "mcp__wowlocal__local_quest", {"id": 79192}),
                       tool_use("t2", "mcp__wowdb__get_entity", {"kind": "quest", "id": 79192}))),
         (0, assistant("m1", tool_use("t3", "WebSearch", {"query": "WoW Forever Auberdine"}))),
         (2, user(tool_result("t1", LOCAL_BODY), tool_result("t2", QUEST_BODY))),
         (3, user(tool_result("t3", ITEM_BODY, as_list=False))),
         (1, msg_start("m2")), (0, so_start())]
    s += [(0, so_delta(p)) for p in pieces(ANSWER_JSON)]
    s += [(0, msg_delta(55)),
          (0, assistant("m2", tool_use("so1", "StructuredOutput", ANSWER))),
          (1, user(tool_result("so1", "Structured output provided successfully"))),
          (1, final_ok())]
    return s


def reject_stream():
    """스키마 거부 뒤 확정(accept_rejected): StructuredOutput 의 tool_result 가 오류이고 입력이 온전하면 결과로 확정하고 끊는다."""
    return [(0, init()), (1, msg_start("m1")),
            (0, assistant("m1", tool_use("t1", "mcp__wowlocal__local_quest", {"id": 79192}))),
            (1, user(tool_result("t1", LOCAL_BODY))),
            (1, msg_start("m2")), (0, so_start())] + [(0, so_delta(p)) for p in pieces(ANSWER_JSON, 5)] + [
        (0, assistant("m2", tool_use("so1", "StructuredOutput", ANSWER))),
        (1, user(tool_result("so1", "Output does not match required schema: /lines: must NOT have more than 16 items", err=True))),
        (1, msg_start("m3")), (5, final_ok(subtype="should_not_be_reached"))]


def reject_after_error_stream():
    """재시도 상한으로 끝난 result(is_error)를 마지막 시도의 부분 필드로 확정한다(accepted_after_error)."""
    s = [(0, init()), (1, msg_start("m1")), (0, so_start())] + [(0, so_delta(p)) for p in pieces(ANSWER_JSON, 5)]
    s += [(0, assistant("m1", tool_use("so1", "StructuredOutput", ANSWER))),
          (1, user(tool_result("so1", "Output does not match required schema: /report/table: type", err=True))),
          (1, {"type": "result", "subtype": "error_max_structured_output_retries", "is_error": True,
               "total_cost_usd": 0.02, "duration_ms": 9000, "num_turns": 4})]
    return s


def stall_stream():
    """wowdb 도구가 끝나지 않아 멈춤 판정(한도 20초) 뒤 프로세스를 끊는다."""
    return [(0, init()), (1, msg_start("m1")),
            (0, assistant("m1", tool_use("t1", "mcp__wowdb__search", {"q": "x"}), tool_use("t2", "mcp__wowlocal__local_search", {}))),
            (1, user(tool_result("t2", LOCAL_BODY))),
            ("stall", 30)]


def no_result_stream():
    return [(0, init()), (1, msg_start("m1")),
            (0, assistant("m1", tool_use("t1", "mcp__wowlocal__local_quest", {}))),
            (1, user(tool_result("t1", LOCAL_BODY))), (1, "not json at all"), (0, "")]


def bad_final_stream():
    """result 의 구조화 출력이 비어 있다(lines 없음) → empty answer."""
    return [(0, init()), (1, msg_start("m1")), (1, final_ok(structured_output={"lines": [], "conf": "high"}))]


def result_text_stream():
    """structured_output 이 없고 result 문자열만 온다(JSON 문자열, 그리고 JSON 이 아닌 문자열)."""
    return [(0, init()), (1, final_ok(structured_output=None, result=json.dumps({"lines": ["문자열 결과"], "conf": "mid"})))]


def error_final_stream():
    return [(0, init()), (1, {"type": "result", "subtype": "error_during_execution", "is_error": True,
                              "total_cost_usd": 0.001, "duration_ms": 10, "num_turns": 1})]


def no_tools_stream():
    """도구 호출 0 이고 conf high: demote_conf 가 low 로 내린다."""
    return [(0, init()), (1, msg_start("m1")), (0, so_start())] + [(0, so_delta(p)) for p in pieces(ANSWER_JSON)] + [
        (1, final_ok())]


def salvage_stream():
    return [(0, init()), (1, msg_start("m1")), (0, so_start())] + [(0, so_delta(p)) for p in pieces(ANSWER_JSON)] + [
        (1, final_ok(structured_output={**ANSWER, "conf": "high"}))]


def fast_stream():
    ans = {"lines": ["1", "2", "3", "4", "5", "6", "7", "8"], "conf": "mid", "src": "로컬"}
    return [(0, init()), (1, msg_start("m1")),
            (0, assistant("m1", tool_use("t1", "mcp__wowlocal__local_search", {"q": "x"}))),
            (1, user(tool_result("t1", LOCAL_BODY))), (1, msg_start("m2")), (0, so_start())] + [
        (0, so_delta(p)) for p in pieces(json.dumps(ans, ensure_ascii=False))] + [(1, final_ok(structured_output=ans))]


def make_popen(script, clock, cmds, holder=None, stderr="", returncode=0, kwlist=None):
    class P:
        def __init__(self, cmd, *a, **k):
            cmds.append(list(cmd))
            if kwlist is not None:
                kwlist.append(dict(k))
            self.killed = threading.Event()
            self.kills = 0
            self.returncode = returncode
            self.stderr = io.StringIO(stderr)
            self.stdout = self._gen()
            self.pid = None
            if holder is not None:
                holder.append(self)

        def _gen(self):
            for adv, ev in script:
                if self.killed.is_set():
                    return
                if adv == "stall":
                    clock.add(ev)
                    self.killed.wait(5.0)
                    return
                clock.add(adv)
                yield (json.dumps(ev, ensure_ascii=False) if isinstance(ev, dict) else ev) + "\n"

        def wait(self):
            return self.returncode

        def kill(self):
            self.kills += 1
            self.killed.set()
    return P


class FakePrefetch:
    """사전 조회 결과 대역(prefetch.Prefetcher.from_configs 를 대신한다)."""

    class Call:
        def __init__(self, tool, args, body, ok=True, ms=12):
            self.tool, self.args, self.body, self.ok, self.ms = tool, args, body, ok, ms

    def __init__(self):
        self.calls = [self.Call("local_quest", {"id": 79192}, LOCAL_BODY), self.Call("wiki_search", {"q": "x"}, "{}", ok=False, ms=40)]
        self.matches = ["아우버다인"]
        self.skipped = []
        self.dropped = 0

    def events(self):
        out = []
        for c in self.calls:
            out.append({"type": "tool_use", "id": f"pf-{c.tool}", "name": "prefetch." + c.tool, "input": json.dumps(c.args)})
            out.append({"type": "tool_result", "id": f"pf-{c.tool}", "ok": c.ok, "bytes": len(c.body),
                        "name": "prefetch." + c.tool, "body": c.body})
        return out

    def summary(self):
        return {"n_ok": 1, "n": 2, "ms": 40}

    def prompt_block(self):
        return "[사전 조회 결과]\n(대역)"

    def run(self, text, q, candidates=None):
        return self

    @classmethod
    def from_configs(cls, local_mcp, wiki_mcp):
        return cls()


LOCAL = {"command": "PYX", "args": ["local_srv.py"]}

SCENARIOS = {
    "normal": dict(script=normal_stream, kw=dict(prefetch=False), on_lines=True),
    "normal_wait_mode": dict(script=normal_stream, kw=dict(prefetch=False, early_return=False), on_lines=True),
    "normal_with_servers": dict(script=normal_stream, kw=dict(prefetch=False, local_mcp=LOCAL, wiki_mcp={"command": "PYX", "args": ["w.py"]},
                                                              state_mcp={"command": "PYX", "args": ["s.py"]}, budget=0.5, max_turns=6),
                                on_lines=True),
    "reject_accepted": dict(script=reject_stream, kw=dict(prefetch=False), on_lines=True),
    "reject_accept_disabled": dict(script=reject_stream, kw=dict(prefetch=False), on_lines=True, accept_rejected=False),
    "reject_after_error": dict(script=reject_after_error_stream, kw=dict(prefetch=False), on_lines=True),
    "stall_tool": dict(script=stall_stream, kw=dict(prefetch=False, watch_poll=0.01), on_lines=False),
    "no_result": dict(script=no_result_stream, kw=dict(prefetch=False), on_lines=False, stderr="boom happened", returncode=2),
    "bad_final": dict(script=bad_final_stream, kw=dict(prefetch=False), on_lines=False),
    "result_text": dict(script=result_text_stream, kw=dict(prefetch=False), on_lines=False),
    "error_final": dict(script=error_final_stream, kw=dict(prefetch=False), on_lines=False),
    "no_tools_demote": dict(script=no_tools_stream, kw=dict(prefetch=False), on_lines=True),
    "prefetch": dict(script=normal_stream, kw=dict(local_mcp=LOCAL), on_lines=True, fake_prefetch=True),
    "prefetch_demote_skipped": dict(script=no_tools_stream, kw=dict(local_mcp=LOCAL), on_lines=False, fake_prefetch=True),
    "salvage": dict(script=salvage_stream, kw=dict(prefetch=False, tier="salvage", evidence=[
        {"name": "mcp__wowlocal__local_quest", "body": LOCAL_BODY, "ok": True, "ms": 5, "input": "{}"},
        {"name": "prefetch.wiki_search", "body": "{}", "ok": False, "ms": 9, "input": "{}"}]), on_lines=True),
    "fast": dict(script=fast_stream, kw=dict(prefetch=False, tier="fast", local_mcp=LOCAL), on_lines=True, q="fast"),
    "popen_missing": dict(script=None, kw=dict(prefetch=False), on_lines=False, missing=True),
}


def _scrub(o):
    if isinstance(o, dict):
        return {k: _scrub(v) for k, v in o.items() if k != "host_cpu_pct"}
    if isinstance(o, list):
        return [_scrub(x) for x in o]
    return o


def run_scenario(name: str) -> dict:
    sc = SCENARIOS[name]
    clock, cmds, holder, events, lines = Clock(), [], [], [], []
    ev_lock = threading.Lock()

    def on_event(e):
        if e.get("type") in ("stall_candidate", "stall_clear"):
            return
        with ev_lock:
            events.append(e)

    def on_lines(ls, conf, src):
        lines.append([ls, conf, src])

    if sc.get("missing"):
        def popen(*a, **k):
            raise FileNotFoundError("claude")
    else:
        popen = make_popen(sc["script"](), clock, cmds, holder, stderr=sc.get("stderr", ""), returncode=sc.get("returncode", 0))
    kw = dict(sc["kw"])
    q = Q_FAST if sc.get("q") == "fast" else Q
    patches = [mock.patch.object(cr, "ACCEPT_REJECTED", sc.get("accept_rejected", True))]
    if sc.get("fake_prefetch"):
        patches.append(mock.patch.object(prefetch.Prefetcher, "from_configs", FakePrefetch.from_configs))
    for p in patches:
        p.start()
    try:
        res = cr.ask_stream(q, on_event, popen=popen, clock=clock, on_lines=on_lines if sc["on_lines"] else None, **kw)
        cr.join_reapers(10)
    finally:
        for p in patches:
            p.stop()
    snap = json.loads(json.dumps(res, ensure_ascii=False, default=str))
    ex = (snap.get("timing") or {}).get("exit")
    if isinstance(ex, dict):                      # 실측 시간은 흔들린다: 숫자인지 여부만 남긴다
        for k in ("eof_ms", "wait_ms"):
            if ex.get(k) is not None:
                ex[k] = "<int>"
    snap = _scrub(snap)
    cmd = cmds[0] if cmds else None
    cmd_snap = None
    if cmd is not None:
        cmd_snap = []
        for a in cmd:
            a = a.replace(sys.executable, "<PY>").replace(json.dumps(sys.executable)[1:-1], "<PY>")
            a = a.replace(str(HERE), "<TOOLS>").replace(json.dumps(str(HERE))[1:-1], "<TOOLS>")
            cmd_snap.append(a if len(a) <= 200 else f"<{len(a)}:{__import__('hashlib').sha256(a.encode()).hexdigest()}>")
    return {"result": snap, "events": _scrub(json.loads(json.dumps(events, ensure_ascii=False, default=str))),
            "on_lines": lines, "cmd": cmd_snap, "kills": [p.kills > 0 for p in holder]}


def all_snapshots() -> dict:
    return {name: run_scenario(name) for name in SCENARIOS}


class RawLoopGoldenTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.want = json.loads(GOLDEN.read_text(encoding="utf-8"))

    def test_scenarios_listed(self):
        self.assertEqual(sorted(self.want), sorted(SCENARIOS))

    def test_each_scenario_matches_golden(self):
        for name in SCENARIOS:
            with self.subTest(name):
                got = json.loads(json.dumps(run_scenario(name), ensure_ascii=False, default=str))
                self.assertEqual(got, self.want[name])

    def test_popen_kwargs(self):
        """프로세스 생성 인자: 작업 폴더, 파이프, 텍스트 모드와 utf-8 인코딩, 환경(MCP 도구 한도)."""
        import subprocess
        clock, cmds, kws = Clock(), [], []
        popen = make_popen(normal_stream(), clock, cmds, kwlist=kws)
        cr.ask_stream(Q, lambda e: None, popen=popen, clock=clock, prefetch=False)
        cr.join_reapers(10)
        self.assertEqual(len(kws), 1)
        k = kws[0]
        self.assertEqual(k["cwd"], str(cr.sandbox_dir()))
        self.assertEqual((k["stdout"], k["stderr"]), (subprocess.PIPE, subprocess.PIPE))
        self.assertIs(k["text"], True)
        self.assertEqual(k["encoding"], "utf-8")
        expected = {"cwd", "stdout", "stderr", "text", "encoding", "env"}
        if os.name == "posix":
            expected.add("start_new_session")
            self.assertIs(k["start_new_session"], True)
        self.assertEqual(set(k), expected)
        self.assertIn("MCP_TOOL_TIMEOUT", k["env"])

    def test_golden_covers_key_behaviors(self):
        w = self.want
        self.assertEqual(w["normal"]["result"]["conf"], "high")
        self.assertTrue(w["normal"]["on_lines"])
        self.assertEqual(w["reject_accepted"]["result"]["timing"]["schema_accepted"], True)
        self.assertEqual(w["reject_accepted"]["kills"], [True])
        self.assertEqual(w["stall_tool"]["result"]["error"], "stalled")
        self.assertTrue(w["no_result"]["result"]["error"].startswith("no result (exit 2)"))
        self.assertEqual(w["no_tools_demote"]["result"]["conf"], "low")
        self.assertTrue(w["prefetch"]["result"]["prefetch"])
        self.assertTrue(w["salvage"]["result"]["salvaged"])
        self.assertEqual(w["popen_missing"]["result"]["error"], "claude CLI not found")


if __name__ == "__main__":
    if os.environ.get("WASK_UPDATE_GOLDEN"):
        GOLDEN.parent.mkdir(exist_ok=True)
        data = json.loads(json.dumps(all_snapshots(), ensure_ascii=False, default=str))
        GOLDEN.write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        print("wrote", GOLDEN, len(data))
    else:
        unittest.main()
