"""가짜 벤더 CLI(docs/36e 8.1). 실제 `claude` 를 부르지 않고 연결 계층의 상태·환경·프로세스 정리를 시험한다.

사용: python fake_cli.py --scenario <이름> [--record <파일>] [--pidfile <파일>] <실제 CLI 인자…>
  `--version` | `auth status` | `auth login [--claudeai]`(웹 OAuth 흉내: 주소 출력 뒤 `login_after`) | `auth logout`(`logout_exit`) | `-p <프롬프트> --output-format json|stream-json …`
시나리오는 같은 폴더의 scenarios.json(`default` 위에 덮어쓴다). 시험은 CliLocator 의 사용자 지정 경로로
`[sys.executable, fake_cli.py, --scenario, 이름, …]` 를 가리킨다.

- `--record`: 받은 환경 변수의 **이름**과 MCP_TOOL_TIMEOUT 값, 앞쪽 인자를 JSON 으로 쓴다(인증 변수가 자식 환경에 없는지 확인한다). `auth login` 은 `<파일>.login` 에 따로 쓴다(뒤따르는 상태 명령이 덮지 않게).
- 상태 명령은 환경에 인증 변수가 있으면 실제 CLI 처럼 `authMethod: api_key` 로 답한다(`auth_from_env`).
- 상태 출력에는 일부러 이메일 모양 문자열과 사용자 폴더 경로를 넣는다(연결 계층이 읽지도 남기지도 않아야 한다).
"""
import json
import os
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCEN = json.loads((HERE / "scenarios.json").read_text(encoding="utf-8"))


def take(argv, flag):
    if flag in argv:
        i = argv.index(flag)
        val = argv[i + 1]
        del argv[i:i + 2]
        return val
    return None


def expiry(spec):
    days, fmt = spec.get("expires_days"), spec.get("expires_format", "iso")
    if days is None:
        return None
    t = datetime.now(timezone.utc) + timedelta(days=days)
    if fmt == "epoch_s":
        return int(t.timestamp())
    if fmt == "epoch_ms":
        return int(t.timestamp() * 1000)
    return t.isoformat().replace("+00:00", "Z")


def stdin_is_empty() -> bool:
    """stdin 이 바로 EOF 인가(DEVNULL 이면 참, 끝나지 않는 파이프나 콘솔이면 1초 뒤 거짓)."""
    box = []
    th = threading.Thread(target=lambda: box.append(sys.stdin.read(1)), daemon=True)
    th.start()
    th.join(1.0)
    return bool(box) and box[0] == ""


def login_flow(spec, record, pidfile, argv):  # noqa: E302
    """`auth login`(웹 OAuth 흉내): 인증 주소를 출력하고 `login_after` 로 끝을 정한다. 브라우저는 열지 않는다.
    login_after: wait_ok(잠시 뒤 성공 종료 0), wait_fail(종료 1), hang(끝나지 않는다), grandchild(손자를 띄우고 멈춘다).
    login_lines 는 주소 앞에, login_lines_after 는 뒤에 낼 줄, login_flood 는 긴 한 줄."""
    if record:
        Path(str(record) + ".login").write_text(json.dumps({"login": True, "args": argv, "stdin_empty": stdin_is_empty(), "pid": os.getpid(), "stdout_tty": sys.stdout.isatty(),
                                            "env_has_auth": any(k in os.environ for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"))}), encoding="utf-8")
    for ln in spec.get("login_lines", []):
        print(ln, flush=True)
    if spec.get("login_url"):
        print("If your browser did not open, visit: " + spec["login_url"], flush=True)
    for ln in spec.get("login_lines_after", []):
        print(ln, flush=True)
    if spec.get("login_flood"):
        sys.stdout.write("y" * int(spec["login_flood"]) + chr(10))
        sys.stdout.flush()
    if spec.get("login_after") == "grandchild":
        gc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"])
        if pidfile:
            Path(pidfile).write_text(json.dumps({"child": os.getpid(), "grandchild": gc.pid}), encoding="utf-8")
    after = spec.get("login_after", "wait_ok")
    if after in ("hang", "grandchild"):
        time.sleep(600)
    time.sleep(float(spec.get("login_sleep", 0.3)))
    return 0 if after == "wait_ok" else 1


def main(argv):
    name = take(argv, "--scenario") or "default"
    record = take(argv, "--record")
    pidfile = take(argv, "--pidfile")
    spec = {**SCEN["default"], **SCEN.get(name, {})}
    if record:
        env_names = sorted(os.environ)
        Path(record).write_text(json.dumps({"env_names": env_names, "mcp_tool_timeout": os.environ.get("MCP_TOOL_TIMEOUT"),
                                            "args": argv[:4], "cwd_set": bool(os.getcwd())}), encoding="utf-8")
    if argv[:1] == ["--version"]:
        print(f"{spec['version']} (Claude Code)")
        return 0
    if argv[:2] == ["auth", "status"]:
        if spec.get("status_sleep"):
            time.sleep(spec["status_sleep"])
        if spec.get("status_stderr"):
            sys.stderr.write(spec["status_stderr"] + chr(10))
        if spec.get("status_raw") is not None:
            print(spec["status_raw"])
            return spec.get("status_exit", 0)
        method = spec["auth_method"]
        if spec.get("auth_from_env") and any(k in os.environ for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")):
            method = "api_key"
        out = {"authMethod": method, "loggedIn": method != "none",
               "email": "someone@example.com", "configDirectory": "C:\\Users\\SECRETNAME\\.claude"}
        exp = expiry(spec)
        if exp is not None and method == "claude.ai":
            out["loginExpiresAt"] = exp
        print(json.dumps(out))
        return 1 if method == "none" else spec.get("status_exit", 0)
    if argv[:2] == ["auth", "login"]:
        return login_flow(spec, record, pidfile, argv)
    if argv[:2] == ["auth", "logout"]:
        print("fake logout")
        return spec.get("logout_exit", 0)
    if "-p" in argv:
        stream = argv[argv.index("--output-format") + 1] == "stream-json" if "--output-format" in argv else False
        mode = spec.get("query", "ok")
        if mode == "fail":
            sys.stderr.write(spec.get("query_stderr", "failed"))
            return 1
        if stream:
            print(json.dumps({"type": "system", "subtype": "init", "model": "fake", "tools": []}), flush=True)
        if mode == "grandchild":
            time.sleep(0.3)         # 실제 claude 가 MCP 서버를 시작 뒤에 띄우는 것을 흉내 낸다
            gc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"])
            if pidfile:
                Path(pidfile).write_text(json.dumps({"child": os.getpid(), "grandchild": gc.pid}), encoding="utf-8")
            time.sleep(600)
            return 0
        if mode == "limit":                  # 사용 한도: rejected 이벤트 뒤 오류 결과(문구 모양은 다른 도구의 기록 형식 근거 [미검증])
            reset = int(time.time()) + int(spec.get("reset_in", 3600))
            print(json.dumps({"type": "rate_limit_event", "rate_limit_info": {"status": "rejected", "rateLimitType": "five_hour", "resetsAt": reset}}), flush=True)
            print(json.dumps({"type": "result", "subtype": "success", "is_error": True, "num_turns": 1, "duration_ms": 1,
                              "result": f"Claude AI usage limit reached|{reset}"}), flush=True)
            return 1
        result = {"type": "result", "subtype": "success", "is_error": False, "total_cost_usd": 0.0, "num_turns": 1,
                  "duration_ms": 1, "result": "", "structured_output": {"lines": ["fake answer"], "conf": "high"}}
        print(json.dumps(result), flush=True)
        return 0
    sys.stderr.write("unknown command")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
