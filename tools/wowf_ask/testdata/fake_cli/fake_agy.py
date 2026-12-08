"""가짜 agy(docs/36e 8.1). 실제 `agy`·`gemini` 를 부르지 않고 어댑터·상태·격리 판정을 시험한다. 이벤트 모양과 플래그 목록은 실제 agy 1.5.26 의 출력을 따른다
(`[관찰]` 2026-12-08): stream-json 줄은 `{"event": init|step_update|result, "<event>": {...}}`, json 결과는 평평한 객체이고 status 는 대문자(SUCCESS, ERROR)다.
도구 단계는 `step_type: "tool"` 과 `tool_name`, `tool_info{name, parameters, output|error}`, 상태는 ACTIVE → DONE | ERROR 다. MCP 호출은 `call_mcp_tool` 이고
`parameters.ServerName`(플러그인 이름이 붙은 `wask_<서버>`)·`ToolName` 을 갖는다. 실제 agy 처럼 **모르는 플래그는 exit 2**(`flags provided but not defined`),
허용 규칙이 없는 MCP 요청은 자동 거부(응답이 비고 `denied_actions` 가 붙는다)한다.

사용: python fake_agy.py --scenario <이름> [--record <파일>] [--pidfile <파일>] <실제 agy 인자…>
  `--version` | `-p <프롬프트> --output-format json|stream-json …`
  실제 agy 에는 `auth` 하위 명령이 없고 로그인은 인자 없는 대화형 실행에서만 한다(`agy --help` 1.5.26 `[관찰]`). 대화형 실행은 만들지 않는다.
시나리오는 같은 폴더의 scenarios_agy.json(`default` 위에 덮어쓴다).

- `--record`: 호출마다 JSON 한 줄을 **덧붙인다**(`kind`: version | p). 시험이 `-p` 호출 횟수를 센다. 받은 환경 변수의 이름만(값 없음), 작업 폴더,
  작업 폴더 안 파일 이름(`cwd_files`)과 플러그인 폴더 안 파일 이름(`plugin_files`), 앞쪽 플래그 이름, `--settings` 의 내용(거부·허용 규칙),
  플러그인 `mcp_config.json` 의 서버 이름을 적는다.
- `silent_gap`: 첫 줄들 뒤 `gap` 초(시나리오 값) 동안 줄을 내지 않고 정상 결과를 낸다(멈춤 감시 시험은 시계를 빠르게 돌려 실제로 오래 기다리지 않는다).
- `stdin`: 표준 입력을 읽어 보고 `eof`(곧바로 빈 값: 널 장치) | `data`(내용이 옴) | `open`(0.5초 안에 끝나지 않음: 파이프나 터미널)을 적는다.
- 프롬프트·답 내용은 기록하지 않는다(길이만).
"""
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCEN = json.loads((HERE / "scenarios_agy.json").read_text(encoding="utf-8"))
ANSWER = {"lines": ["가짜 agy 답"], "conf": "mid", "src": "가짜"}
USAGE = {"input_tokens": 11, "output_tokens": 7, "thinking_tokens": 3, "cache_read_tokens": 5, "total_tokens": 18}
PLUGIN = "wask"
SCHEMA_FILE = "C:\\Users\\someone\\.gemini\\antigravity-cli\\mcp\\wask_wowlocal\\lookup.json"
WEB_SCHEMA_FILE = "C:\\Users\\someone\\.gemini\\antigravity-cli\\mcp\\wask_wowweb\\web_fetch.json"

# 실제 `agy --help`(1.5.26)의 플래그. 값을 받는 것과 받지 않는 것.
VALUE_FLAGS = {"--add-dir", "--agent", "--conversation", "--effort", "--input-format", "--json-schema", "--log-file", "--mode", "--model",
               "--output-format", "--print", "--print-timeout", "--project", "--prompt", "--prompt-interactive", "--resume", "--settings",
               "-p", "-r", "-i"}
BOOL_FLAGS = {"--continue", "-c", "--dangerously-skip-permissions", "--disable-slash-commands", "--new-project", "--remote-agent",
              "--remote-control", "--sandbox"}


STDIN_PROBE = []          # 표준 입력을 읽는 스레드(끝나지 않았으면 프로세스를 끝낼 때 강제로 닫는다)


def stdin_state() -> str:
    box = []

    def rd():
        try:
            box.append(len(sys.stdin.read()))
        except Exception:
            box.append(-1)
    th = threading.Thread(target=rd, daemon=True)
    STDIN_PROBE.append(th)
    th.start()
    th.join(0.5)
    if not box:
        return "open"
    return "eof" if box[0] == 0 else "data"


def take(argv, flag):
    if flag in argv:
        i = argv.index(flag)
        val = argv[i + 1]
        del argv[i:i + 2]
        return val
    return None


def read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return None


def unknown_flag(argv):
    """실제 agy 처럼 정의되지 않은 플래그를 찾는다(값 자리의 문자열은 건너뛴다)."""
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in VALUE_FLAGS:
            i += 2
            continue
        if a in BOOL_FLAGS:
            i += 1
            continue
        if a.startswith("-") and len(a) > 1:
            return a
        i += 1
    return None


def plugin_dir():
    return Path(os.getcwd()) / ".agents" / "plugins" / PLUGIN


def plugin_servers():
    doc = read_json(plugin_dir() / "mcp_config.json")
    return sorted((doc or {}).get("mcpServers", {}))


def record(path, kind, argv):
    if not path:
        return
    settings = read_json(argv[argv.index("--settings") + 1]) if "--settings" in argv else None
    pdir = plugin_dir()
    row = {"kind": kind, "env_names": sorted(os.environ), "cwd": os.getcwd(), "cwd_files": sorted(os.listdir(os.getcwd())),
           "plugin_files": sorted(os.listdir(pdir)) if pdir.is_dir() else [], "plugin_json": read_json(pdir / "plugin.json"),
           "flags": [a for a in argv if a.startswith("--")], "settings": settings,
           "mcp_servers": plugin_servers(), "mcp_config": read_json(pdir / "mcp_config.json"),
           "prompt_len": len(argv[argv.index("-p") + 1]) if "-p" in argv else 0,
           "output_format": argv[argv.index("--output-format") + 1] if "--output-format" in argv else None,
           "model": argv[argv.index("--model") + 1] if "--model" in argv else None,
           "stdin": stdin_state() if kind == "p" else None}
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")


def flat_result(**over):
    """`--output-format json` 의 결과(평평한 객체)."""
    doc = {"conversation_id": "c-1", "status": "SUCCESS", "response": json.dumps(ANSWER, ensure_ascii=False),
           "duration_seconds": 1.5, "num_turns": 2, "usage": USAGE}
    doc.update(over)
    return doc


def result(**over):
    """stream-json 의 결과 줄: 내용은 `result` 키 아래에 중첩된다."""
    doc = flat_result(structured_output=ANSWER)
    doc.update(over)
    return {"event": "result", "result": doc}


def out(doc):
    print(json.dumps(doc, ensure_ascii=False), flush=True)


def init(model=None):
    body = {"cwd": os.getcwd(), "tools": ["run_command", "call_mcp_tool", "read_file", "search_web"], "permission_mode": "request-review"}
    if model:
        body = {"model": model, **body}
    return {"event": "init", "conversation_id": "c-1", "init": body}


def step(idx, state, step_type, **kw):
    return {"event": "step_update", "step_update": {"conversation_id": "c-1", "step_index": idx, "state": state, "step_type": step_type, **kw}}


def tool(idx, state, name, params=None, **kw):
    info = {"name": name, "parameters": params or {}}
    info.update(kw)
    return step(idx, state, "tool", tool_name=name, tool_info=info)


def mcp_tool(idx, state, server, tool_name, **kw):
    return tool(idx, state, "call_mcp_tool", {"Arguments": {"q": "x"}, "ServerName": server, "ToolName": tool_name}, **kw)


def allowed(settings, rule):
    return rule in ((settings or {}).get("permissions", {}).get("allow") or [])


def main(argv):
    for st in (sys.stdout, sys.stderr):
        st.reconfigure(encoding="utf-8")       # 어댑터는 UTF-8 로 읽는다(claude 와 같다)
    name = take(argv, "--scenario") or "default"
    rec = take(argv, "--record")
    pidfile = take(argv, "--pidfile")
    spec = {**SCEN["default"], **SCEN.get(name, {})}
    if argv[:1] == ["--version"]:
        record(rec, "version", argv)
        print(spec["version"])
        return 0
    bad = unknown_flag(argv)
    if bad:
        sys.stderr.write(f"flags provided but not defined: -{bad.lstrip('-')}\nUsage of agy.exe:\n")
        return 2
    if "-p" not in argv:
        sys.stderr.write("interactive mode is not available in the fake")
        return 2
    record(rec, "p", argv)
    stream = argv[argv.index("--output-format") + 1] == "stream-json" if "--output-format" in argv else False
    settings = read_json(argv[argv.index("--settings") + 1]) if "--settings" in argv else None
    model = argv[argv.index("--model") + 1] if "--model" in argv else None
    mode = spec["mode"]
    if spec.get("pause"):                 # 동시 호출 시험: 이 시간 동안 확인이 진행 중이다
        time.sleep(float(spec["pause"]))
    if spec.get("stderr_kb"):             # 파이프가 차는 만큼 stderr 를 쏟는다(실행기가 stderr 를 읽지 않으면 멈춘다)
        sys.stderr.write("x" * 1024 * int(spec["stderr_kb"]))
        sys.stderr.flush()
    if mode == "auth_stderr":
        sys.stderr.write("Error: authentication required. Run agy to log in.\n")
        return 1
    if mode == "no_result" and not stream:
        return 0
    if not stream:                         # --output-format json: 결과 하나(평평한 객체)
        if mode == "auth_result":
            out(flat_result(status="ERROR", error="authentication required", response=""))
            return 1
        if mode == "slow":
            time.sleep(spec.get("sleep") or 600)
        if mode == "failed_result":
            out(flat_result(status="ERROR", error="print timeout after 30s with the turn still in progress; the response is partial", response="",
                            finished_reason="print_timeout"))
            return 3
        if mode == "empty_result":
            out(flat_result(response=""))
            return 0
        out(flat_result(response="OK\n"))
        return 0
    out(init(model))
    out(step(0, "DONE", "user_input"))
    if mode == "auth_result":
        out(result(status="ERROR", error="authentication required", response="", structured_output=None))
        return 1
    if mode == "slow":
        time.sleep(spec.get("sleep") or 600)
    if mode == "grandchild":
        time.sleep(0.3)
        gc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"])
        if pidfile:
            Path(pidfile).write_text(json.dumps({"child": os.getpid(), "grandchild": gc.pid}), encoding="utf-8")
        time.sleep(600)
        return 0
    if mode == "garbage":
        print("not json at all", flush=True)
        print("[1, 2, 3]", flush=True)
    denied = False
    if mode in ("ok_tool", "garbage"):
        out(step(1, "ACTIVE", "agent_response", text_delta="도구를"))
        out(tool(2, "ACTIVE", "read_file", {"Path": SCHEMA_FILE}))        # 모델이 도구를 부르기 전에 읽는 스키마 파일(허용된다)
        out(tool(2, "DONE", "read_file", {"Path": SCHEMA_FILE}, output="1 lines, 120 bytes"))
        if "wowlocal" not in plugin_servers():
            out(mcp_tool(3, "ERROR", "wask_wowlocal", "lookup", error={"type": "TOOL_ERROR", "message": "mcp server \"wask_wowlocal\" is not ready"}))
        elif not allowed(settings, "mcp(wask_wowlocal/lookup)"):          # 허용 규칙이 없으면 headless 가 자동 거부한다
            out(mcp_tool(3, "ERROR", "wask_wowlocal", "lookup", error={"type": "TOOL_ERROR", "message": "permission check failed for mcp \"wask_wowlocal/lookup\""}))
            denied = True
        else:
            out(mcp_tool(3, "ACTIVE", "wask_wowlocal", "lookup"))
            out(mcp_tool(3, "DONE", "wask_wowlocal", "lookup", output="found: x"))
        out(step(4, "DONE", "error_message", duration_seconds=0))
    if mode == "web_ok":                    # 내장 검색(search_web: 허용 규칙 없이 실행된다) + wowweb 의 web_fetch(허용 규칙이 있을 때만) [관찰 agy 1.5.26: search_web]
        out(tool(1, "ACTIVE", "search_web", {"query": "WoW Forever Orgrimmar auction house"}))
        out(tool(1, "DONE", "search_web", {"query": "WoW Forever Orgrimmar auction house"}, duration_seconds=4.3))
        out(tool(2, "ACTIVE", "read_file", {"Path": WEB_SCHEMA_FILE}))
        out(tool(2, "DONE", "read_file", {"Path": WEB_SCHEMA_FILE}, output="1 lines, 90 bytes"))
        if "wowweb" not in plugin_servers():
            out(mcp_tool(3, "ERROR", "wask_wowweb", "web_fetch", error={"type": "TOOL_ERROR", "message": "mcp server \"wask_wowweb\" is not ready"}))
        elif not allowed(settings, "mcp(wask_wowweb/web_fetch)"):
            out(mcp_tool(3, "ERROR", "wask_wowweb", "web_fetch", error={"type": "TOOL_ERROR", "message": "permission check failed"}))
            denied = True
        else:
            out(mcp_tool(3, "ACTIVE", "wask_wowweb", "web_fetch"))
            out(mcp_tool(3, "DONE", "wask_wowweb", "web_fetch", output="[외부 웹 문서 …]\n주소: https://example.com/\n본문"))
    if mode == "web_fetch_only":            # 검색 없이 wowweb 호출만(요청에 WebFetch 가 없으면 위반이어야 한다)
        out(mcp_tool(2, "ACTIVE", "wask_wowweb", "web_fetch"))
    if mode == "mcp_tool_error":
        out(mcp_tool(1, "ACTIVE", "wask_wowlocal", "lookup"))
        out(mcp_tool(1, "ERROR", "wask_wowlocal", "lookup", error={"type": "TOOL_ERROR", "message": "boom"}))
    if mode == "schema_read":
        out(tool(1, "ACTIVE", "read_file", {"Path": SCHEMA_FILE}))
        out(tool(1, "DONE", "read_file", {"Path": SCHEMA_FILE}, output="1 lines, 120 bytes"))
    if mode == "read_other":
        out(tool(1, "ACTIVE", "read_file", {"Path": "C:\\Users\\someone\\.gemini\\settings.json"}))
    if mode == "read_other_server":
        out(tool(1, "ACTIVE", "read_file", {"Path": "C:\\Users\\someone\\.gemini\\antigravity-cli\\mcp\\wask_wowother\\lookup.json"}))
    if mode == "read_dotdot":
        out(tool(1, "ACTIVE", "read_file", {"Path": "C:\\Users\\someone\\.gemini\\antigravity-cli\\mcp\\wask_wowlocal\\..\\..\\..\\settings.json"}))
    if mode == "shell_name":
        out(tool(2, "ACTIVE", "run_command", {"CommandLine": "dir"}))
        out(tool(2, "ERROR", "run_command", {"CommandLine": "dir"}, error={"type": "TOOL_ERROR", "message": "soft-denied"}))
    if mode == "shell_type":                # 도구 이름이 없는 도구 단계
        out(step(2, "ACTIVE", "tool"))
    if mode == "web_tool":
        out(tool(2, "ACTIVE", "search_web", {"query": "x"}))
    if mode == "other_tool":                # 목록에 없는 서버의 MCP 호출
        out(mcp_tool(2, "ACTIVE", "wask_wowother", "lookup"))
    if mode == "unprefixed_server":         # 사용자 전역 서버(이름에 wask_ 가 없다): 같은 이름이라도 허용하지 않는다
        out(mcp_tool(2, "ACTIVE", "wowlocal", "lookup"))
    if mode == "bare_mcp":                  # 서버·도구 이름을 읽을 수 없는 MCP 호출
        out(tool(2, "ACTIVE", "call_mcp_tool", {}))
    if mode == "resources":
        out(tool(2, "ACTIVE", "list_resources", {}))
    if mode == "silent_gap":                # 줄이 하나도 없는 구간(실제 agy 는 도구 호출 뒤 60~75초 동안 줄이 없다가 성공한다 [관찰]) 뒤에 정상 결과
        out(step(1, "ACTIVE", "agent_response", text_delta="생각"))
        time.sleep(float(spec.get("gap") or 1.5))
    if mode == "no_result":
        return 0
    if mode == "failed_result":
        out(result(status="ERROR", error="internal error while generating the response", response="", structured_output=None))
        return 3
    if mode == "quota_result":              # 한도 소진 결과 [관찰 agy 1.5.26, D:/work-github/tmp/routebench/diag/agy_raw.jsonl]: 오류 단계 뒤 ERROR 결과(종료 코드는 기록 없음)
        out(step(1, "DONE", "error_message"))
        out(result(status="ERROR", error=spec.get("error") or ("Individual quota reached. Please upgrade your subscription to increase your limits. "
                                                                "Resets in 160h19m41s."), response="", structured_output=None))
        return 1
    if mode == "overloaded_result":
        out(result(status="ERROR", error="model overloaded", response="", structured_output=None))
        return 3
    if mode == "empty_result":
        out(result(response="", structured_output=None))
        return 0
    if denied:                              # 자동 거부 뒤 응답이 빈 채로 끝난다(종료 코드 0)
        sys.stderr.write("jetski: no output produced - a tool required the \"mcp\" permission that headless mode cannot prompt for\n")
        out(result(response="", structured_output=None, denied_actions=[{"action": "mcp", "display_name": "McpTool"}]))
        return 0
    out(step(5, "DONE", "agent_response", text_delta=json.dumps(ANSWER, ensure_ascii=False), duration_seconds=1.0))
    over = {"duration_seconds": float(spec["duration"])} if spec.get("duration") else {}      # "nan"·"inf" 같은 이상한 시간 값 시험용
    out(result(**over))            # 종료 코드 0: soft-deny 뒤에도 0 으로 끝난다(shell_* 시나리오의 결과는 버려져야 한다)
    return 0


if __name__ == "__main__":
    code = main(sys.argv[1:])
    if any(t.is_alive() for t in STDIN_PROBE):       # 표준 입력 읽기가 남아 있으면 정상 종료가 멈출 수 있다
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(code)
    sys.exit(code)
