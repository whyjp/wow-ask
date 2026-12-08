"""가짜 Codex CLI(docs/36e 8.1, B5). 실제 `codex` 를 부르지 않고 상태·실행기·격리 위반 폐기를 시험한다.

사용: python fake_codex.py --scenario <이름> [--record <파일>] [--pidfile <파일>] <실제 CLI 인자…>
  `--version` | `login status` | `login`(웹 OAuth 흉내: 주소 출력 뒤 `login_after`) | `logout` | `exec --json … -` (프롬프트는 stdin)
시나리오는 같은 폴더의 scenarios_codex.json(`default` 위에 덮어쓴다). 시험은 CodexLocator 의 사용자 지정 경로로
`[sys.executable, fake_codex.py, --scenario, 이름]` 를 가리킨다.

- `--record`: 받은 환경 변수의 **이름**, 인자 전체, stdin 바이트, `model_instructions_file`·`--output-schema` 파일의 내용, 작업 폴더를 JSON 으로 쓴다.
- 상태 출력과 금지 항목에는 일부러 이메일 모양 문자열과 사용자 폴더 경로를 넣는다(연결 계층·실행기가 읽지도 남기지도 않아야 한다).
- `--output-schema` 파일은 실제 Codex(OpenAI 엄격 구조화 출력)처럼 검사한다: 모든 object 에 `additionalProperties:false`, `required` 가 `properties` 키 전부, 모든 노드에 `type`.
  어기면 실제 Codex 와 같은 모양의 `turn.failed`(`invalid_json_schema`)를 내고 종료 코드 1 로 끝난다(시나리오에 `"strict_check": false` 이면 건너뛴다).
- `exec` 시나리오는 `events`(JSONL 줄 목록)를 차례로 내고, `after` 로 끝을 정한다: `exit`(종료 코드 `exit_code`), `hang`(끝나지 않는다), `grandchild`(손자를 띄우고 멈춘다).
"""
import json
import os
import subprocess
import sys
import time
import threading
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCEN = json.loads((HERE / "scenarios_codex.json").read_text(encoding="utf-8"))
DECOY = "someone@example.com C:\\Users\\SECRETNAME\\secret.txt"


def take(argv, flag):
    if flag in argv:
        i = argv.index(flag)
        val = argv[i + 1]
        del argv[i:i + 2]
        return val
    return None


def values_of(argv, flag):
    return [argv[i + 1] for i, a in enumerate(argv[:-1]) if a == flag]


def instructions_path(argv):
    for v in values_of(argv, "-c"):
        if v.startswith("model_instructions_file="):
            return tomllib.loads(v)["model_instructions_file"]
    return None


def read_file(path):
    try:
        return Path(path).read_bytes().decode("utf-8")      # 줄바꿈 변환 없이 바이트 그대로
    except OSError:
        return None


def stdin_is_empty() -> bool:
    """stdin 이 바로 EOF 인가(DEVNULL 이면 참, 끝나지 않는 파이프나 콘솔이면 1초 뒤 거짓)."""
    box = []
    th = threading.Thread(target=lambda: box.append(sys.stdin.read(1)), daemon=True)
    th.start()
    th.join(1.0)
    return bool(box) and box[0] == ""


def login_flow(spec, record, pidfile):
    """`codex login`(웹 OAuth 흉내): 인증 주소를 출력하고 `login_after` 로 끝을 정한다. 브라우저는 열지 않는다.
    login_after: wait_ok(잠시 뒤 성공 종료 0), wait_fail(종료 1), hang(끝나지 않는다). login_lines 는 주소 앞뒤에 낼 줄."""
    if record:
        Path(record).write_text(json.dumps({"login": True, "stdin_empty": stdin_is_empty(), "env_has_auth": any(
            k.upper() in ("OPENAI_API_KEY", "CODEX_API_KEY") for k in os.environ), "pid": os.getpid(), "stdout_tty": sys.stdout.isatty()}), encoding="utf-8")
    for ln in spec.get("login_lines", []):
        print(ln, flush=True)
    if spec.get("login_url"):
        print("Open this URL to sign in: " + spec["login_url"], flush=True)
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


def strict_violation(node, path="schema"):
    """엄격 규칙을 어긴 첫 노드의 사유(없으면 None)."""
    if not isinstance(node, dict) or "type" not in node:
        return f"'{path}.type' is required"
    types = node["type"] if isinstance(node["type"], list) else [node["type"]]
    if "object" in types:
        props = node.get("properties")
        if node.get("additionalProperties") is not False:
            return f"'{path}.additionalProperties' is required to be supplied and to be false when strict is true."
        if not isinstance(props, dict) or sorted(node.get("required") or []) != sorted(props):
            return f"'{path}.required' is required to be supplied and to be an array including every key in properties."
        for k, v in props.items():
            bad = strict_violation(v, f"{path}.properties.{k}")
            if bad:
                return bad
    if "array" in types:
        bad = strict_violation(node.get("items"), f"{path}.items")
        if bad:
            return bad
    return None


def main(argv):
    name = take(argv, "--scenario") or "default"
    record = take(argv, "--record")
    pidfile = take(argv, "--pidfile")
    spec = {**SCEN["default"], **SCEN.get(name, {})}
    env_has_auth = any(k.upper() in ("OPENAI_API_KEY", "CODEX_API_KEY") for k in os.environ)
    if argv[:1] == ["--version"]:
        print(f"codex-cli {spec['version']}")
        return 0
    if argv[:2] == ["login", "status"]:
        if spec.get("status_sleep"):
            time.sleep(spec["status_sleep"])
        text = spec["status_text"]
        if spec.get("auth_from_env") and env_has_auth:
            text = "Logged in using an API key"
        out = sys.stderr if spec.get("status_stream") == "stderr" else sys.stdout
        out.write(text + "\n" + (DECOY + "\n" if spec.get("status_decoy", True) else ""))
        out.flush()
        return spec["status_exit"]
    if argv[:1] == ["login"]:
        return login_flow(spec, record, pidfile)
    if argv[:1] == ["logout"]:
        print("fake logout")
        return 0
    if argv[:1] == ["exec"]:
        stdin = sys.stdin.buffer.read()
        if record:
            ipath = instructions_path(argv)
            spath = (values_of(argv, "--output-schema") or [None])[0]
            Path(record).write_text(json.dumps({
                "env_names": sorted(os.environ), "env_has_auth": env_has_auth, "argv": argv, "stdin": stdin.decode("utf-8", "replace"),
                "stdin_hex_has_cr": b"\r" in stdin, "instructions": read_file(ipath) if ipath else None,
                "instructions_exists_at_run": bool(ipath and Path(ipath).exists()), "schema": read_file(spath) if spath else None,
                "cwd": os.getcwd(), "cwd_listing": sorted(os.listdir(os.getcwd()))}), encoding="utf-8")
        schema_arg = (values_of(argv, "--output-schema") or [None])[0]
        if schema_arg and spec.get("strict_check", True):
            bad = strict_violation(json.loads(read_file(schema_arg)))
            if bad:
                msg = json.dumps({"error": {"message": "Invalid schema for response_format 'codex_output_schema': " + bad,
                                            "type": "invalid_request_error", "param": "text.format.schema", "code": "invalid_json_schema"}, "status": 400})
                print(json.dumps({"type": "thread.started", "thread_id": "t1"}), flush=True)
                print(json.dumps({"type": "turn.started"}), flush=True)
                print(json.dumps({"type": "turn.failed", "error": {"message": msg}}), flush=True)
                return 1
        if spec.get("stderr"):
            sys.stderr.write(spec["stderr"] + "\n")
            sys.stderr.flush()
        if spec.get("stderr_flood"):
            sys.stderr.write("x" * int(spec["stderr_flood"]))
            sys.stderr.flush()
        for ev in spec.get("events", []):
            if isinstance(ev, str):
                print(ev, flush=True)          # 깨진 줄도 그대로 낸다
            else:
                print(json.dumps(ev), flush=True)
            if spec.get("event_delay"):
                time.sleep(spec["event_delay"])
        after = spec.get("after", "exit")
        if after == "hang":
            time.sleep(600)
        if after == "grandchild":
            gc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"])
            if pidfile:
                Path(pidfile).write_text(json.dumps({"child": os.getpid(), "grandchild": gc.pid}), encoding="utf-8")
            time.sleep(600)
        return spec.get("exit_code", 0)
    sys.stderr.write("unknown command")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
