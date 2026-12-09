"""가짜 `codex app-server`(stdio JSON-RPC). 실제 codex 를 부르지 않고 CodexAppServerExecutor 를 시험한다.

사용: python fake_codex_appserver.py --scenario <이름> [--record <파일>] [--pidfile <파일>] <실제 CLI 인자…>
시험은 CodexLocator 의 사용자 지정 경로로 `[sys.executable, 이 파일, --scenario, 이름, …]` 를 가리키고 실행기는 `codex -c … app-server --listen stdio://` 를 띄운다.

- 받는 요청: initialize, model/list, thread/start, turn/start, turn/interrupt, thread/unsubscribe(그 밖은 빈 결과). 알림 initialized.
- thread/start: thread id `thr_<n>` 를 돌려주고 `thread/started`, 설정의 `mcp_servers.<이름>` 마다 `mcpServer/startupStatus/updated`(starting → ready, 시나리오
  `mcp_fail` 의 이름이면 failed)를 낸다.
- `thread_fail` 시나리오는 thread/start 를 거절한다(분류되지 않는 오류). `thread_die` 는 thread/start 를 받자마자 프로세스가 끝난다. `init_fail` 은 initialize 를 거절한다.
- turn/start: 시나리오의 `steps` 를 차례로 낸다. 단계: `{"n": 메서드, "p": params}` 알림(threadId·turnId 를 채운다, `"global": true` 면 threadId 없이),
  `{"req": 메서드, "p": params}` 서버 요청(클라이언트 응답을 기록한다), `{"raw": 문자열}` 그대로 한 줄, `{"sleep": 초}`, `{"hang": true}`(더 내지 않는다),
  `{"exit": 코드}`(프로세스 종료), `{"done": 상태, "error": {...}}` turn/completed. turn/interrupt 를 받으면 `interrupted` 로 끝낸다.
- `--record`: 받은 메시지(메서드와 params)와 인자·작업 폴더를 JSON 줄로 쓴다. `--pidfile`: 자기 pid 를 쓴다.
- 금지 항목에는 일부러 이메일 모양 문자열과 사용자 폴더 경로를 넣는다(실행기가 읽지도 남기지도 않아야 한다).
"""
import json
import os
import sys
import threading
import time

DECOY = "someone@example.com C:\\Users\\SECRETNAME\\secret.txt"
ANS = '{"lines": ["fake answer"], "conf": "high"}'


def msg_item(kind, iid, extra=None, done=True):
    it = {"type": kind, "id": iid}
    it.update(extra or {})
    return {"n": "item/completed" if done else "item/started", "p": {"item": it}}


def answer_steps(text=ANS, phase="final_answer", iid="msg1"):
    half = len(text) // 2
    return [msg_item("agentMessage", iid, {"text": "", "phase": phase}, done=False),
            {"n": "item/agentMessage/delta", "p": {"itemId": iid, "delta": text[:half]}},
            {"n": "item/agentMessage/delta", "p": {"itemId": iid, "delta": text[half:]}},
            msg_item("agentMessage", iid, {"text": text, "phase": phase})]


USAGE = {"n": "thread/tokenUsage/updated", "p": {"tokenUsage": {"total": {"totalTokens": 1050, "inputTokens": 1000, "cachedInputTokens": 400,
                                                                          "cacheWriteInputTokens": 0, "outputTokens": 50, "reasoningOutputTokens": 10},
                                                                "last": {"inputTokens": 1}}}}
RATE = {"n": "account/rateLimits/updated", "global": True,
        "p": {"rateLimits": {"limitId": "codex", "primary": {"usedPercent": 100, "windowDurationMins": 300, "resetsAt": int(time.time()) + 3600},
                             "secondary": {"usedPercent": 7, "windowDurationMins": 10080, "resetsAt": int(time.time()) + 86400},
                             "planType": "plus", "rateLimitReachedType": "primary"}}}
MCP_CALL = [msg_item("mcpToolCall", "call1", {"server": "wowlocal", "tool": "local_place", "arguments": {"name": "x"}, "status": "inProgress"}, done=False),
            msg_item("mcpToolCall", "call1", {"server": "wowlocal", "tool": "local_place", "arguments": {"name": "x"}, "status": "completed",
                                              "result": {"content": [{"type": "text", "text": "{\"found\":true}"}], "structuredContent": None}})]
USER = [msg_item("userMessage", "u1", {"content": [{"type": "text", "text": "q"}]}, done=False), msg_item("userMessage", "u1", {"content": []})]
OK_END = [USAGE, {"done": "completed"}]

SCEN = {
    "ok": {"steps": USER + MCP_CALL + [msg_item("reasoning", "r1", {"summary": [], "content": []})] + answer_steps() + OK_END},
    "answer_only": {"steps": USER + answer_steps('{"lines": ["fake answer"], "conf": "high", "src": "wowdb", "report": null}') + OK_END},
    "ok_rate": {"steps": USER + [RATE] + answer_steps() + OK_END},
    "commentary_then_answer": {"steps": USER + answer_steps("먼저 찾아보겠습니다.", phase="commentary", iid="c0") + MCP_CALL + answer_steps() + OK_END},
    "text_answer": {"steps": USER + answer_steps("plain text answer") + OK_END},
    "nulls": {"steps": USER + answer_steps('{"lines": ["fake answer"], "conf": "high", "src": null}') + OK_END},
    "bad_output": {"steps": USER + answer_steps("this is not json") + OK_END},
    "shell": {"steps": USER + MCP_CALL + [msg_item("commandExecution", "c1", {"command": "type " + DECOY, "aggregatedOutput": "SECRET-CONTENT",
                                                                               "status": "inProgress"}, done=False)] + answer_steps() + OK_END},
    "file_change": {"steps": USER + [msg_item("fileChange", "f1", {"changes": [{"path": DECOY, "kind": "add", "diff": "SECRET-CONTENT"}], "status": "inProgress"},
                                              done=False)] + answer_steps() + OK_END},
    "tool_outside": {"steps": USER + [msg_item("mcpToolCall", "x1", {"server": "wowgame", "tool": "game_cmd", "arguments": {}, "status": "inProgress"},
                                               done=False)] + answer_steps() + OK_END},
    "approval_cmd": {"steps": USER + [{"req": "item/commandExecution/requestApproval", "p": {"itemId": "c1", "command": DECOY}}] + answer_steps() + OK_END},
    "requests": {"steps": USER + [{"req": "item/permissions/requestApproval", "p": {"itemId": "p1", "reason": "x"}},
                                  {"req": "mcpServer/elicitation/request", "p": {"serverName": "wowlocal", "mode": "form", "message": "ok?",
                                                                                 "requestedSchema": {"type": "object", "properties": {}}}},
                                  {"req": "mcpServer/elicitation/request", "p": {"serverName": "evil", "mode": "url", "message": "go",
                                                                                 "url": "https://example.invalid", "elicitationId": "e1"}},
                                  {"req": "item/tool/requestUserInput", "p": {"itemId": "q1", "questions": [], "isBlocking": True}},
                                  {"req": "future/unknownRequest", "p": {}}] + answer_steps() + OK_END},
    "rate_limited": {"steps": USER + [RATE, {"n": "error", "p": {"error": {"message": "You've hit your usage limit.", "codexErrorInfo": "usageLimitExceeded"},
                                                                 "willRetry": False}},
                                      {"done": "failed", "error": {"message": "You've hit your usage limit.", "codexErrorInfo": "usageLimitExceeded"}}]},
    "retry_then_ok": {"steps": USER + [{"n": "error", "p": {"error": {"message": "Reconnecting", "codexErrorInfo": {"responseStreamDisconnected": {"httpStatusCode": None}}},
                                                            "willRetry": True}}] + answer_steps() + OK_END},
    "auth_failed": {"steps": USER + [{"done": "failed", "error": {"message": "401 Unauthorized", "codexErrorInfo": "unauthorized"}}]},
    "net_failed": {"steps": USER + [{"done": "failed", "error": {"message": "boom", "codexErrorInfo": {"httpConnectionFailed": {"httpStatusCode": 503}}}}]},
    "schema_rejected": {"steps": USER + [{"done": "failed", "error": {"message": "Invalid schema for response_format 'x': invalid_json_schema",
                                                                     "codexErrorInfo": "badRequest"}}]},
    "hang": {"steps": USER + MCP_CALL + [{"hang": True}]},
    "die": {"steps": USER + MCP_CALL + [{"exit": 3}]},
    "malformed": {"steps": USER + [{"raw": "this is {not json"}, {"raw": '{"method": "item/completed", "params": {"thr'}] + answer_steps() + OK_END},
    "unknown_notes": {"steps": USER + [{"n": "future/notification", "p": {"x": 1}}, msg_item("plan", "pl1", {"text": "plan"}),
                                       msg_item("contextCompaction", "cc1", {})] + answer_steps() + OK_END},
    "web": {"steps": USER + [msg_item("webSearch", "w1", {"query": "q", "action": {"type": "search", "query": "오그리마", "queries": ["오그리마"]}}),
                             msg_item("webSearch", "w2", {"query": "", "action": {"type": "openPage", "url": "https://example.org/a"}})] + answer_steps() + OK_END},
    "dynamic": {"steps": USER + [msg_item("dynamicToolCall", "d1", {"tool": "wowlocal__local_place", "arguments": {"name": "x"}, "status": "inProgress"},
                                          done=False),
                                 {"req": "item/tool/call", "p": {"callId": "d1", "namespace": None, "tool": "wowlocal__local_place", "arguments": {"name": "x"}}},
                                 msg_item("dynamicToolCall", "d1", {"tool": "wowlocal__local_place", "arguments": {"name": "x"}, "status": "completed",
                                                                    "success": True, "contentItems": [{"type": "inputText", "text": "tool body"}]})]
                + answer_steps() + OK_END},
    "dynamic_outside": {"steps": USER + [{"req": "item/tool/call", "p": {"callId": "d1", "namespace": None, "tool": "wowgame__game_cmd", "arguments": {}}}]
                        + answer_steps() + OK_END},
    "mcp_fail": {"mcp_fail": ["wowwiki"], "steps": USER + answer_steps() + OK_END},
    "no_model_list": {"no_model_list": True, "steps": USER + answer_steps() + OK_END},
    "init_fail": {"init_fail": True, "steps": []},
    "thread_fail": {"thread_fail": True, "steps": []},
    "thread_die": {"thread_die": True, "steps": []},
}


def main():
    argv = sys.argv[1:]

    def take(flag):
        if flag in argv:
            i = argv.index(flag)
            v = argv[i + 1]
            del argv[i:i + 2]
            return v
        return None
    scen = SCEN[take("--scenario") or "ok"]
    record, pidfile = take("--record"), take("--pidfile")
    if pidfile:
        with open(pidfile, "a", encoding="utf-8") as f:
            f.write(f"{os.getpid()}\n")
    out = sys.stdout.buffer
    wlock = threading.Lock()
    rlog = open(record, "a", encoding="utf-8") if record else None

    def log(obj):
        if rlog is not None:
            rlog.write(json.dumps(obj, ensure_ascii=False) + "\n")
            rlog.flush()
    log({"argv": argv, "cwd": os.getcwd(), "env_names": sorted(os.environ)})

    def send(obj):
        with wlock:
            out.write((json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8"))
            out.flush()

    def send_raw(text):
        with wlock:
            out.write((text + "\n").encode("utf-8"))
            out.flush()
    replies: dict = {}
    req_methods: dict = {}
    reply_ev: dict = {}
    turns: dict = {}       # turnId → {"stop": Event}
    nthread = [0]
    nreq = [1000]

    def run_turn(tid, turn_id):
        stop = turns[turn_id]["stop"]
        send({"method": "turn/started", "params": {"threadId": tid, "turn": {"id": turn_id, "items": [], "status": "inProgress", "error": None}}})
        for st in scen["steps"]:
            if stop.is_set():
                break
            if "sleep" in st:
                time.sleep(st["sleep"])
            elif "hang" in st:
                stop.wait(600)
                break
            elif "exit" in st:
                out.flush()
                os._exit(st["exit"])
            elif "raw" in st:
                send_raw(st["raw"])
            elif "req" in st:
                nreq[0] += 1
                rid = nreq[0]
                ev = threading.Event()
                reply_ev[rid] = ev
                send({"jsonrpc": "2.0", "id": rid, "method": st["req"], "params": {"threadId": tid, "turnId": turn_id, **st["p"]}})
                req_methods[rid] = st["req"]
                ev.wait(10)
            elif "done" in st:
                send({"method": "turn/completed", "params": {"threadId": tid, "turn": {"id": turn_id, "items": [], "status": st["done"],
                                                                                       "error": st.get("error")}}})
                return
            else:
                p = dict(st["p"])
                if not st.get("global"):
                    p = {"threadId": tid, "turnId": turn_id, **p}
                send({"method": st["n"], "params": p})
        if stop.is_set():
            send({"method": "turn/completed", "params": {"threadId": tid, "turn": {"id": turn_id, "items": [], "status": "interrupted", "error": None}}})

    for raw in sys.stdin.buffer:
        try:
            msg = json.loads(raw.decode("utf-8"))
        except ValueError:
            continue
        m, rid, p = msg.get("method"), msg.get("id"), msg.get("params") or {}
        if m is None:
            replies[rid] = msg.get("result", {"error": msg.get("error")})
            log({"reply_to": req_methods.get(rid), "reply": replies[rid]})
            if rid in reply_ev:
                reply_ev[rid].set()
            continue
        log({"method": m, "params": p})
        if rid is None:
            continue
        if m == "initialize":
            if scen.get("init_fail"):
                send({"jsonrpc": "2.0", "id": rid, "error": {"code": -32600, "message": "nope"}})
                continue
            send({"jsonrpc": "2.0", "id": rid, "result": {"userAgent": "fake/0.172.0", "codexHome": "C:\\Users\\SECRETNAME\\.codex"}})
        elif m == "model/list":
            if scen.get("no_model_list"):
                send({"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": "no"}})
            else:
                send({"jsonrpc": "2.0", "id": rid, "result": {"data": [{"id": "gpt-9-luna", "isDefault": False, "defaultReasoningEffort": "medium"},
                                                                       {"id": "gpt-9-sol", "isDefault": True, "defaultReasoningEffort": "low"}]}})
        elif m == "thread/start" and scen.get("thread_die"):
            os._exit(3)
        elif m == "thread/start" and scen.get("thread_fail"):
            send({"jsonrpc": "2.0", "id": rid, "error": {"code": -32600, "message": "experimental api is not supported"}})
        elif m == "thread/start":
            nthread[0] += 1
            tid = f"thr_{nthread[0]}"
            send({"jsonrpc": "2.0", "id": rid, "result": {"thread": {"id": tid}, "instructionSources": [], "model": p.get("model")}})
            send({"method": "thread/started", "params": {"thread": {"id": tid}}})
            for key in (p.get("config") or {}):
                if key.startswith("mcp_servers."):
                    name = key.split(".", 1)[1]
                    send({"method": "mcpServer/startupStatus/updated", "params": {"threadId": tid, "name": name, "status": "starting"}})
                    st = "failed" if name in scen.get("mcp_fail", ()) else "ready"
                    send({"method": "mcpServer/startupStatus/updated", "params": {"threadId": tid, "name": name, "status": st,
                                                                                  "error": ("failed " + DECOY) if st == "failed" else None}})
        elif m == "turn/start":
            turn_id = f"turn_{rid}"
            turns[turn_id] = {"stop": threading.Event()}
            send({"jsonrpc": "2.0", "id": rid, "result": {"turn": {"id": turn_id, "status": "inProgress", "items": [], "error": None}}})
            threading.Thread(target=run_turn, args=(p.get("threadId"), turn_id), daemon=True).start()
        elif m == "turn/interrupt":
            t = turns.get(p.get("turnId"))
            send({"jsonrpc": "2.0", "id": rid, "result": {}})
            if t is not None:
                t["stop"].set()
        elif m == "thread/unsubscribe":
            send({"jsonrpc": "2.0", "id": rid, "result": {"status": "unsubscribed"}})
        else:
            send({"jsonrpc": "2.0", "id": rid, "result": {}})


if __name__ == "__main__":
    main()
