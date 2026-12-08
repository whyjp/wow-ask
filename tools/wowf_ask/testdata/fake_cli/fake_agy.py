"""가짜 agy(docs/36e 8.1). 실제 `agy`·`gemini` 를 부르지 않고 어댑터·상태·격리 판정을 시험한다. [미검증] 이벤트 모양은 docs/36b 6.3 의 이름(init, step_update, result,
status, response, error, structured_output, duration_seconds, num_turns, usage)을 따른 가정이고 실제 agy 의 출력이 아니다.

사용: python fake_agy.py --scenario <이름> [--record <파일>] [--pidfile <파일>] <실제 agy 인자…>
  `--version` | `-p <프롬프트> --output-format json|stream-json …` | `auth login`(웹 로그인: 주소를 출력하고 `--login-gate <파일>` 이 생길 때까지 기다린 뒤 종료)
  대화형 실행(인자 없음)은 만들지 않는다.
시나리오는 같은 폴더의 scenarios_agy.json(`default` 위에 덮어쓴다).

- `--record`: 호출마다 JSON 한 줄을 **덧붙인다**(`kind`: version | p). 시험이 `-p` 호출 횟수를 센다. 받은 환경 변수의 이름만(값 없음), 작업 폴더,
  작업 폴더 안 파일 이름, 앞쪽 플래그 이름, `--settings` 파일의 내용(거부 규칙), `--mcp-config` 의 서버 이름을 적는다.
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
USAGE = {"input_tokens": 11, "output_tokens": 7}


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


def record(path, kind, argv):
    if not path:
        return
    settings = read_json(argv[argv.index("--settings") + 1]) if "--settings" in argv else None
    mcp = read_json(argv[argv.index("--mcp-config") + 1]) if "--mcp-config" in argv else None
    row = {"kind": kind, "env_names": sorted(os.environ), "cwd": os.getcwd(), "cwd_files": sorted(os.listdir(os.getcwd())),
           "flags": [a for a in argv if a.startswith("--")], "settings": settings,
           "mcp_servers": sorted((mcp or {}).get("mcpServers", {})), "prompt_len": len(argv[argv.index("-p") + 1]) if "-p" in argv else 0,
           "output_format": argv[argv.index("--output-format") + 1] if "--output-format" in argv else None,
           "model": argv[argv.index("--model") + 1] if "--model" in argv else None,
           "stdin": stdin_state() if kind in ("p", "login") else None}
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")


def result(**over):
    doc = {"type": "result", "conversation_id": "c-1", "status": "success", "response": json.dumps(ANSWER, ensure_ascii=False),
           "structured_output": ANSWER, "duration_seconds": 1.5, "num_turns": 2, "usage": USAGE}
    doc.update(over)
    return doc


def out(doc):
    print(json.dumps(doc, ensure_ascii=False), flush=True)


def step(sid, status, **kw):
    return {"type": "step_update", "step": {"id": sid, "status": status, **kw}}


LOGIN_URL = "https://accounts.example.test/o/oauth2/auth?client_id=fake&state=s1"
LOGIN_LINES = {
    "default": [f"\x1b[1mSign in:\x1b[0m open {LOGIN_URL}."],
    "bad_urls": ["http://accounts.example.test/o/oauth2/auth?x=1", "https://user:pw@accounts.example.test/x", "https://127.0.0.1/x",
                 "https://localhost/x", "javascript:alert(1)", "https://accounts.example.test:8443/x"],
    "none": ["waiting for browser sign-in"],
    "docs_first": ["Docs: https://antigravity.google/docs/help", f"Sign in: {LOGIN_URL}"],
    "docs_only": ["Docs: https://antigravity.google/docs/help"],
    "two_auth": [f"Sign in: {LOGIN_URL}", "Or: https://accounts.example.test/o/oauth2/auth?client_id=fake&state=s2"],
}


def spawn_login_child(spec, pidfile):
    """`login_child` 시나리오: 로그인 프로세스가 띄운 자손(브라우저 대역). browser: 표준 입출력을 잇지 않는다. holds_stdout: 표준 출력을 물려받는다(파이프를 붙든다)."""
    kind = spec.get("login_child")
    if not kind:
        return
    quiet = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) if kind == "browser" else {}
    gc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], **quiet)
    if pidfile:
        Path(pidfile).write_text(json.dumps({"grandchild": gc.pid}), encoding="utf-8")


def login(spec, rec, argv, gate, pidfile=None):
    """웹 로그인: 주소 줄을 출력하고(시나리오 `login_lines`, 출력 통로 `login_stream`: stdout | stderr) 게이트 파일이 생길 때까지 기다린 뒤 `login` 값(ok | fail)으로 끝낸다.
    게이트가 없으면 끝나지 않는다. `login_child` 가 있으면 먼저 자손을 띄운다(`--pidfile` 에 pid)."""
    record(rec, "login", argv)
    spawn_login_child(spec, pidfile)
    stream = sys.stderr if spec.get("login_stream") == "stderr" else sys.stdout
    for line in LOGIN_LINES[spec.get("login_lines", "default")]:
        print(line, file=stream, flush=True)
    end = time.time() + 600
    while time.time() < end and not (gate and os.path.exists(gate)):
        time.sleep(0.05)
    return 0 if spec.get("login", "ok") == "ok" else 1


def main(argv):
    for st in (sys.stdout, sys.stderr):
        st.reconfigure(encoding="utf-8")       # 어댑터는 UTF-8 로 읽는다(claude 와 같다)
    name = take(argv, "--scenario") or "default"
    rec = take(argv, "--record")
    pidfile = take(argv, "--pidfile")
    gate = take(argv, "--login-gate")
    spec = {**SCEN["default"], **SCEN.get(name, {})}
    if argv[:1] == ["--version"]:
        record(rec, "version", argv)
        print(spec["version"])
        return 0
    if argv[:2] == ["auth", "login"]:
        return login(spec, rec, argv, gate, pidfile)
    if "-p" not in argv:
        sys.stderr.write("interactive mode is not available in the fake")
        return 2
    record(rec, "p", argv)
    stream = argv[argv.index("--output-format") + 1] == "stream-json" if "--output-format" in argv else False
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
    if not stream:                         # --output-format json: 결과 하나
        if mode == "auth_result":
            out(result(status="error", error="authentication required", response=None, structured_output=None))
            return 1
        if mode == "slow":
            time.sleep(spec.get("sleep") or 600)
        if mode == "failed_result":
            out(result(status="failed", error="model overloaded", response=None, structured_output=None))
            return 1
        if mode == "empty_result":
            out(result(response="", structured_output=None))
            return 0
        out(result(response="OK", structured_output=None))
        return 0
    out({"type": "init", "conversation_id": "c-1", "model": "fake-model"})
    out(step("t0", "running", type="thinking"))
    if mode == "auth_result":
        out(result(status="error", error="authentication required", response=None, structured_output=None))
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
    if mode in ("ok_tool", "garbage"):
        out(step("t1", "running", tool="mcp__wowlocal__lookup", input={"q": "x"}))
        out(step("t1", "completed", tool="mcp__wowlocal__lookup", output="found: x"))
    if mode == "shell_name":
        out(step("t2", "running", tool="run_command", input={"command": "dir"}))
        out(step("t2", "denied", tool="run_command", output="soft-denied"))
    if mode == "shell_type":
        out(step("t2", "running", type="run_command"))
    if mode == "web_tool":
        out(step("t2", "running", tool="search_web", input={"q": "x"}))
    if mode == "other_tool":
        out(step("t2", "running", tool="wowlocal.not_in_the_list"))
    if mode == "no_result":
        return 0
    if mode == "failed_result":
        out(result(status="failed", error="model overloaded", response=None, structured_output=None))
        return 1
    if mode == "empty_result":
        out(result(response="", structured_output=None))
        return 0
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
