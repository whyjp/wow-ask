"""Claude CLI 어댑터: `claude -p` 의 stream-json 원시 이벤트를 정규 이벤트로 바꾼다.

하네스 모듈을 import 하지 않는다. 도구 이름과 이벤트 형식 같은 Claude 종속 지식은 이 파일 안에서 끝난다.
"""
from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

from wask.executors.base import CANCEL_ANSWERED, CANCEL_STALL_REASONS, Capabilities, ErrorInfo, RunResult

ANSWER_TOOL = "StructuredOutput"      # CLI 가 구조화 답(--json-schema)을 받는 가상 도구


# ---------------------------------------------------------------- 구조화 출력 거부 오류의 분류(내용 없이 종류와 경로만)
_REJECT_KINDS = (("parse", ("json", "parse", "unexpected token", "unterminated")),
                 ("max_items", ("maxitems", "more than", "too many", "too_big")),
                 ("max_length", ("maxlength", "longer than", "too long")),
                 ("min_items", ("minitems", "fewer than", "too_small")),
                 ("required", ("required",)),
                 ("additional", ("additional",)),
                 ("type", ("must be", "expected", "type")))
_REJECT_PATH = re.compile(r"(?:^|[\s'\"`(])((?:/[A-Za-z_][\w]*|/\d+){1,8}|(?:[A-Za-z_]\w*)(?:\.(?:[A-Za-z_]\w*|\d+)|\[\d+\]){1,8})")


def _kind_of(low: str) -> str:
    return next((k for k, keys in _REJECT_KINDS if any(s in low for s in keys)), "other")


def reject_kind(body) -> str:
    """구조화 출력 거부 오류를 종류와 경로만으로 줄인다(예: 'max_items /lines, type /report/table'). 200자 이하.
    JSON 파싱 실패 문구는 모델 출력 앞 200바이트를 인용하므로 'parse'만 남긴다. 모르는 형식도 종류만 남긴다(원문 저장 안 함)."""
    text = str(body or "")[:4000]
    low = text.lower()
    if "could not be parsed as json" in low or "you sent" in low:
        return "parse"
    if "required schema:" in low:       # 'Output does not match required schema: /a: msg, /b: msg' (경로와 개수만 담긴다)
        out = []
        for p in re.split(r",\s*(?=/)", text[low.index("required schema:") + len("required schema:"):]):
            m = _REJECT_PATH.search(" " + p.strip())
            out.append(_kind_of(p.lower()) + (" " + m.group(1) if m else ""))
        return ", ".join(dict.fromkeys(out))[:200]
    return _kind_of(low)


def body_text(body) -> str:
    """tool_result 의 content(문자열 또는 블록 목록)를 본문 문자열 하나로."""
    if isinstance(body, list):
        body = " ".join(str(x.get("text", "")) for x in body if isinstance(x, dict))
    return body if isinstance(body, str) else str(body or "")


def final_fields(outer: dict) -> dict:
    """`result` 봉투(raw dict)를 정규 `final` 이벤트로. 키가 없으면 None."""
    return {"type": "final", "is_error": outer.get("is_error"), "subtype": outer.get("subtype"),
            "data": outer.get("structured_output"), "text": outer.get("result"),
            "cost_usd": outer.get("total_cost_usd"), "ms": outer.get("duration_ms"), "turns": outer.get("num_turns")}


class RawEventParser:
    """원시 줄(dict) 하나를 정규 이벤트 목록으로 바꾼다. 줄마다 정규 이벤트가 하나 이상 나온다(없으면 heartbeat).

    상태: tool_use id → 이름, 묶음 번호(같은 message.id 의 도구는 한 묶음), 구조화 답 블록의 번호, 구조화 답 도구의 입력.
    trace=True 이면 줄의 첫 이벤트에 `trace`(원시 이벤트 종류, 블록 종류, message.id)를 붙인다(진단용, 내용 없음).
    """

    def __init__(self, trace: bool = False):
        self.trace = bool(trace)
        self.tool_names: dict = {}        # tool_use id(str) → 도구 이름
        self.so_inputs: dict = {}         # 구조화 답 도구의 tool_use id(str) → 모델이 쓴 입력 전체
        self._answer_open = False
        self._answer_index = None
        self._nb = 0
        self._mid_batch: dict = {}

    def feed(self, ev) -> list:
        if not isinstance(ev, dict):
            return [{"type": "heartbeat"}]
        out: list = []
        t = ev.get("type")
        msg = ev.get("message") or {}
        mid = msg.get("id") if isinstance(msg.get("id"), str) else None
        if t == "system" and ev.get("subtype") == "init":
            out.append({"type": "session", "model": ev.get("model"), "n_tools": len(ev.get("tools") or [])})
        elif t == "stream_event":
            out.extend(self._stream_event(ev))
        elif t in ("assistant", "user"):
            out.extend(self._message(t, msg, mid))
        elif t == "result":
            out.append(final_fields(ev))
        if not out:
            out.append({"type": "heartbeat"})
        if self.trace:
            content = msg.get("content") if isinstance(msg.get("content"), list) else []
            out[0]["trace"] = {"type": str(t), "blocks": [str(c.get("type")) for c in content if isinstance(c, dict)],
                               "message_id": mid}
        return out

    def _stream_event(self, ev: dict) -> list:
        se = ev.get("event") or {}
        cb = se.get("content_block") or {}
        if se.get("type") == "content_block_start" and cb.get("type") == "tool_use" and cb.get("name") == ANSWER_TOOL:
            self._answer_open, self._answer_index = True, se.get("index")
            return [{"type": "mark", "name": "compose_start"}]      # 새 구조화 답 시도의 시작: 하네스가 부분 필드를 새로 잡는다
        if se.get("type") == "content_block_delta" and self._answer_open and se.get("index") == self._answer_index:
            d = se.get("delta") or {}
            if d.get("type") == "input_json_delta":
                return [{"type": "partial", "delta": d.get("partial_json") or ""}]
        return []

    def _message(self, t: str, msg: dict, mid) -> list:
        content = msg.get("content")
        if not isinstance(content, list):
            return []
        out: list = []
        batch = self._mid_batch.get(mid) if mid else None
        for c in content:
            if not isinstance(c, dict):
                continue
            k = c.get("type")
            if k == "tool_use":
                name = str(c.get("name") or "")
                tid = c.get("id")
                answer = name == ANSWER_TOOL
                bt = None
                if t == "assistant" and tid:
                    self.tool_names[str(tid)] = name
                    if answer:
                        self.so_inputs[str(tid)] = c.get("input")
                    else:
                        if batch is None:           # 같은 message.id 의 도구는 이벤트가 쪼개져 와도 한 묶음
                            self._nb += 1
                            batch = self._nb
                            if mid:
                                self._mid_batch[mid] = batch
                        bt = batch
                out.append({"type": "tool_start", "id": tid, "name": name, "input": c.get("input"), "batch": bt,
                            "answer": answer})
            elif k == "tool_result":
                tid = c.get("tool_use_id")
                name = self.tool_names.get(str(tid), "")
                body = body_text(c.get("content"))
                if name == ANSWER_TOOL and c.get("is_error"):
                    out.append({"type": "schema_reject", "id": tid, "kind": reject_kind(body),
                                "input": self.so_inputs.get(str(tid))})
                out.append({"type": "tool_end", "id": tid, "name": name, "ok": not c.get("is_error"), "body": body,
                            "body_kind": "full", "answer": name == ANSWER_TOOL})
            elif k == "text" and t == "assistant":
                out.append({"type": "text", "text": c.get("text", "")})
            elif k == "thinking":
                out.append({"type": "thinking"})
        return out


# ---------------------------------------------------------------- 결과 즉시 반환과 기동 계측 (docs/32 2.5, 3.3, 7.1)
EARLY_RETURN = True      # result 이벤트를 받으면 프로세스 종료를 기다리지 않고 반환한다(환경변수 WOWF_RESULT_RETURN=0 이면 끔)
REAP_GRACE_S = 5.0       # 반환 뒤 프로세스가 스스로 끝나기를 기다리는 한도. 넘으면 자식 트리까지 강제 종료(WOWF_REAP_GRACE_S)
_MAX_MSG_MARKS = 16      # timing.msg_start_ms 상한(질의 기록 한 줄 32KB 한도, qhistory 가 timing 은 줄이지 않는다)
_MAX_MCP = 8
_REAPERS: list = []      # 살아 있는 정리 스레드(시험이 join_reapers 로 끝을 기다린다)
_REAPERS_LOCK = threading.Lock()


def early_return_enabled() -> bool:
    v = os.environ.get("WOWF_RESULT_RETURN")
    if v is not None and v.strip():
        return v.strip().lower() not in ("0", "off", "false", "no")
    return bool(EARLY_RETURN)


def reap_grace_s() -> float:
    try:
        v = float(os.environ.get("WOWF_REAP_GRACE_S", ""))
        return v if v > 0 else REAP_GRACE_S
    except ValueError:
        return REAP_GRACE_S


def _int(v, default=0) -> int:
    return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else default


def _cpu_times():
    """(유휴, 전체) 시스템 CPU 시간(100ns). Windows 의 GetSystemTimes 만 쓴다(프로세스를 띄우지 않음). 불가하면 None."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes
        a, b, c = wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME()
        if not ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(a), ctypes.byref(b), ctypes.byref(c)):
            return None
        v = [(x.dwHighDateTime << 32) | x.dwLowDateTime for x in (a, b, c)]
        return v[0], v[1] + v[2]       # 커널 시간에 유휴가 들어 있다
    except Exception:
        return None


def _cpu_pct(t0, t1):
    if not t0 or not t1 or t1[1] <= t0[1]:
        return None
    busy = 1.0 - (t1[0] - t0[0]) / (t1[1] - t0[1])
    return max(0, min(100, int(round(busy * 100))))


def _result_usage(ev: dict):
    """result 이벤트의 usage(질의 전체 합). 정수 필드만, 1시간/5분 캐시 구분이 있으면 함께."""
    u = ev.get("usage")
    if not isinstance(u, dict):
        return None
    out = {k: _int(u.get(k)) for k in UsageTally.KEYS}
    cc = u.get("cache_creation")
    if isinstance(cc, dict):
        out["cache_1h_tokens"] = _int(cc.get("ephemeral_1h_input_tokens"))
        out["cache_5m_tokens"] = _int(cc.get("ephemeral_5m_input_tokens"))
    return out


class RunInstr:
    """한 번의 claude 실행에서 계측값을 모은다. 내용(질문, 답, 도구 입출력)은 보지 않는다. 시각은 실행 시작 기준 ms."""

    def __init__(self):
        self.first_out_ms = None
        self.init_ms = None
        self.result_ms = None
        self.msg_start_ms: list = []
        self.msgs = 0
        self.mcp: list = []
        self.mcp_failed = 0
        self.usage = None
        self.cpu0 = _cpu_times()
        self.cpu_pct = None

    def first_out(self, ms: int) -> None:
        if self.first_out_ms is None:
            self.first_out_ms = ms

    def feed(self, ev: dict, ms: int) -> None:
        t = ev.get("type")
        if t == "system" and ev.get("subtype") == "init" and self.init_ms is None:
            self.init_ms = ms
            self.cpu_pct = _cpu_pct(self.cpu0, _cpu_times())
            servers = ev.get("mcp_servers")
            for sv in (servers if isinstance(servers, list) else [])[:_MAX_MCP]:
                if isinstance(sv, dict):
                    st = str(sv.get("status") or "?")[:16]
                    self.mcp.append({"name": str(sv.get("name") or "?")[:24], "status": st})
                    if st != "connected":
                        self.mcp_failed += 1
        elif t == "stream_event":
            if (ev.get("event") or {}).get("type") == "message_start":
                self.msgs += 1
                if len(self.msg_start_ms) < _MAX_MSG_MARKS:
                    self.msg_start_ms.append(ms)
        elif t == "result" and self.result_ms is None:
            self.result_ms = ms
            self.usage = _result_usage(ev)

    def timing(self, exit_info=None, boot_stalled: bool = False, tally: "UsageTally | None" = None, boot_extra=None) -> dict:
        """timing 에 끝에 덧붙일 키. 모두 선택 키라 모르는 소비자는 무시한다."""
        out = {"init_ms": self.init_ms, "result_ms": self.result_ms, "first_out_ms": self.first_out_ms,
               "msg_start_ms": list(self.msg_start_ms), "msgs": self.msgs, "mcp": list(self.mcp),
               "mcp_failed": self.mcp_failed, "boot_stalled": bool(boot_stalled)}
        usage = self.usage
        if usage is None and tally is not None and tally.msgs:
            usage = tally.totals()
        if usage is not None:
            out["usage"] = usage
        if self.cpu_pct is not None:
            out["host_cpu_pct"] = self.cpu_pct
        if boot_extra:
            out.update(boot_extra)
        if exit_info is not None:
            out["exit"] = exit_info
        return out


def new_exit_info(mode: str) -> dict:
    """result 수신부터 프로세스 종료까지의 기록. 키를 처음에 모두 만들어 두고 값만 바꾼다(반환 뒤 정리 스레드가 채우는 동안
    다른 스레드가 json 으로 직렬화해도 안전하도록). mode: early(반환 뒤 뒤쪽에서 정리) | wait(종료까지 기다림)."""
    return {"mode": mode, "eof_ms": None, "wait_ms": None, "code": None, "killed": False, "post_events": 0,
            "post_types": [], "post_stderr_bytes": 0, "pipe_open": False, "error": None, "done": False}


def kill_tree(proc) -> None:
    """claude 와 그 자식(MCP stdio 서버)을 끝낸다. Windows 는 taskkill /T /F, POSIX 는 독립 프로세스 그룹을 종료한다.
    이미 끝난 프로세스(poll() 이 값을 줌)는 건드리지 않는다(pid 재사용 때문에 엉뚱한 프로세스를 끝내지 않도록)."""
    poll = getattr(proc, "poll", None)
    if callable(poll):
        try:
            if poll() is not None:
                return
        except Exception:
            pass
    pid = getattr(proc, "pid", None)
    if sys.platform == "win32" and isinstance(pid, int) and pid > 0:
        try:
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, timeout=5,
                           creationflags=0x08000000)      # CREATE_NO_WINDOW
        except Exception:
            pass
    elif os.name == "posix" and isinstance(proc, subprocess.Popen) and isinstance(pid, int) and pid > 0:
        try:
            # 독립 세션으로 시작한 그룹만 종료한다(호스트의 그룹을 죽이지 않는다).
            if os.getpgid(pid) == pid:
                os.killpg(pid, signal.SIGKILL)
                return
        except OSError:
            pass
    try:
        proc.kill()
    except Exception:
        pass


def _wait(proc, timeout: float):
    try:
        return proc.wait(timeout=timeout)
    except TypeError:       # timeout 을 받지 않는 가짜 프로세스
        return proc.wait()


def _reap(proc, info: dict, t_res: float, grace: float) -> None:
    """result 를 받아 반환한 뒤 프로세스를 정리한다(뒤 스레드). 예외는 밖으로 내지 않는다.
    1) stdout 과 stderr 를 끝까지 읽어 버린다(안 읽으면 자식이 파이프가 차서 멈출 수 있다). result 뒤 이벤트는 개수와 종류만 센다.
    2) grace 안에 스스로 끝나기를 기다린다. 못 끝나면 kill_tree 로 자식까지 종료한다."""
    import threading
    import time as _time

    def since() -> int:
        return int((_time.monotonic() - t_res) * 1000)

    def drain_out():
        try:
            for line in iter(proc.stdout):
                line = line.strip()
                if not line:
                    continue
                info["post_events"] += 1
                try:
                    t = str(json.loads(line).get("type") or "?")[:24]
                except (ValueError, AttributeError):
                    t = "?"
                if t not in info["post_types"] and len(info["post_types"]) < 4:
                    info["post_types"].append(t)
        except Exception:
            pass
        finally:
            info["eof_ms"] = since()

    def drain_err():
        try:
            while True:
                chunk = proc.stderr.read(4096)
                if not chunk:
                    break
                info["post_stderr_bytes"] += len(chunk)
        except Exception:
            pass

    t_out = threading.Thread(target=drain_out, daemon=True, name="wowf-drain-out")
    t_err = threading.Thread(target=drain_err, daemon=True, name="wowf-drain-err")
    try:
        t_out.start()
        t_err.start()
        try:
            rc = _wait(proc, max(0.0, grace - (_time.monotonic() - t_res)))
        except subprocess.TimeoutExpired:
            info["killed"] = True
            kill_tree(proc)
            try:
                rc = _wait(proc, 5.0)
            except subprocess.TimeoutExpired:
                rc = None
        info["wait_ms"] = since()
        info["code"] = rc if isinstance(rc, int) else None
        t_out.join(2.0)
        t_err.join(2.0)
        info["pipe_open"] = t_out.is_alive() or t_err.is_alive()
        if not info["pipe_open"]:      # 읽기가 끝났으니 핸들을 닫는다(읽는 중에 닫으면 막힐 수 있어 끝난 뒤에만)
            for st in (proc.stdout, proc.stderr):
                try:
                    st.close()
                except Exception:
                    pass
    except Exception as e:      # 정리 실패가 질의 결과에 영향을 주지 않는다
        info["error"] = type(e).__name__
        try:
            kill_tree(proc)
        except Exception:
            pass
    finally:
        info["done"] = True


def start_reaper(proc, info: dict, t_res: float, grace: float):
    th = threading.Thread(target=_reap, args=(proc, info, t_res, grace), daemon=True, name="wowf-reaper")
    with _REAPERS_LOCK:
        _REAPERS[:] = [t for t in _REAPERS if t.is_alive()]
        _REAPERS.append(th)
    th.start()
    return th


def join_reapers(timeout: float = 10.0) -> bool:
    """(시험용) 정리 스레드가 모두 끝나기를 기다린다. 모두 끝났으면 True."""
    import time as _time
    end = _time.monotonic() + timeout
    for th in list(_REAPERS):
        th.join(max(0.0, end - _time.monotonic()))
    return not any(t.is_alive() for t in _REAPERS)


def _stderr_len(proc, wait_s: float = 1.0):
    """기동 멈춤 진단용 stderr 길이(내용 없음). 자식이 파이프를 쥐고 있어도 막히지 않게 별도 스레드에서 읽고 wait_s 만 기다린다."""
    import threading
    box = [None]

    def rd():
        try:
            box[0] = len(proc.stderr.read() or "")
        except Exception:
            pass
    th = threading.Thread(target=rd, daemon=True, name="wowf-stderr-len")
    th.start()
    th.join(wait_s)
    return box[0]


# result 이벤트 전에 끝낸 실행의 비용 추정용 USD/백만 토큰(입력, 출력). 캐시 쓰기는 입력의 1.25배, 캐시 읽기는 0.1배.
# 출처: Anthropic 1차 API 가격(2026-11 기준, claude-api 스킬 캐시). 모르는 모델이면 추정하지 않는다(cost_unknown).
PRICE_PER_MTOK = {"claude-haiku-5-5": (0.10, 0.50), "claude-sonnet-5-5": (2.00, 10.00), "claude-opus-5-5": (4.00, 20.00),
                  "claude-haiku-4-5": (1.00, 5.00), "claude-sonnet-4-6": (3.00, 15.00)}


class UsageTally:
    """stream-json 의 message_start/message_delta usage 를 메시지별로 모아 턴 수와 추정 비용을 낸다."""

    KEYS = ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")

    def __init__(self):
        self.msgs: list = []
        self.model = ""

    def feed(self, ev: dict) -> None:
        if ev.get("type") == "system" and ev.get("subtype") == "init" and ev.get("model"):
            self.model = str(ev["model"])
        if ev.get("type") != "stream_event":
            return
        se = ev.get("event") or {}
        if se.get("type") == "message_start":
            msg = se.get("message") or {}
            self.model = str(msg.get("model") or self.model)
            self.msgs.append({k: int((msg.get("usage") or {}).get(k) or 0) for k in self.KEYS})
        elif se.get("type") == "message_delta" and self.msgs:
            for k, v in (se.get("usage") or {}).items():   # 누적값이 온다(같은 메시지 안에서 덮어쓴다)
                if k in self.KEYS and isinstance(v, int):
                    self.msgs[-1][k] = v

    def totals(self) -> dict:
        return {k: sum(m[k] for m in self.msgs) for k in self.KEYS}

    def cost(self) -> float | None:
        price = next((p for name, p in PRICE_PER_MTOK.items() if self.model.startswith(name)), None)
        if price is None or not self.msgs:
            return None
        t, (pin, pout) = self.totals(), price
        usd = (t["input_tokens"] * pin + t["cache_creation_input_tokens"] * pin * 1.25
               + t["cache_read_input_tokens"] * pin * 0.1 + t["output_tokens"] * pout) / 1e6
        return round(usd, 6)


MCP_TOOL_TIMEOUT_MS = 18000  # 계약 25: 워치독 wowdb 멈춤 한도(20초)보다 먼저 CLI 가 도구 오류로 끊게(모델이 계속 일한다). wowgame 호출당 15초보다 길다


def claude_env() -> dict:
    """claude 프로세스 환경: MCP 도구 호출 한도(MCP_TOOL_TIMEOUT, ms). 이미 설정돼 있으면 그 값을 쓴다.
    wowgame 은 호출당 15초 한도(18.1)라 20초면 게임 왕복을 끊지 않는다."""
    env = dict(os.environ)
    env.setdefault("MCP_TOOL_TIMEOUT", str(MCP_TOOL_TIMEOUT_MS))
    return env


# ---------------------------------------------------------------- 실행 인자 조립(RunRequest → `claude -p` argv)
SINGLE_SHOT_TIERS = ("salvage", "verify", "judge")     # 도구 없는 단발 호출: --max-turns 가 --json-schema 앞에 온다(인자 순서 고정)


def mcp_config_json(servers) -> str:
    """McpServer 목록 → `--mcp-config` JSON 문자열(서버 순서 유지)."""
    out = {}
    for s in servers:
        if s.url and not s.command:
            out[s.name] = {"type": "http", "url": s.url}
        else:
            out[s.name] = {"type": "stdio", "command": str(s.command), "args": [str(a) for a in s.args]}
            if s.env:
                out[s.name]["env"] = {str(k): str(v) for k, v in s.env}
    return json.dumps({"mcpServers": out})


def build_argv(req, *, stream: bool = False, effort: str | None = None) -> list:
    """RunRequest → argv. `--tools` 는 허용 목록 중 내장 도구(mcp__ 로 시작하지 않는 것)이고 `--allowedTools` 는 허용 목록 전부다.
    stream=True 이면 stream-json 출력에 `--verbose --include-partial-messages` 를 더한다(부분 메시지: 긴 최종 생성 중에도 이벤트가 온다).
    effort(추론 깊이)가 있으면 맨 끝에 `--effort <값>` 을 더한다. None 이면 argv 는 이전과 바이트까지 같다."""
    builtin = [t for t in req.tools if not t.startswith("mcp__")]
    cmd = ["claude", "-p", req.prompt, "--model", req.model, "--system-prompt", req.system,
           "--tools", ",".join(builtin), *(["--allowedTools", *req.tools] if req.tools else []),
           "--mcp-config", mcp_config_json(req.mcp_servers),
           "--strict-mcp-config", "--disable-slash-commands", "--setting-sources", "",
           "--no-chrome", "--exclude-dynamic-system-prompt-sections",
           "--output-format", "stream-json" if stream else "json",
           *(["--verbose", "--include-partial-messages"] if stream else []),
           "--no-session-persistence"]
    single = req.tier in SINGLE_SHOT_TIERS
    if single and req.max_turns:
        cmd += ["--max-turns", str(int(req.max_turns))]
    if req.schema is not None:
        cmd += ["--json-schema", json.dumps(req.schema, ensure_ascii=False)]
    if not single and req.max_turns:
        cmd += ["--max-turns", str(int(req.max_turns))]
    if req.budget_usd is not None:
        cmd += ["--max-budget-usd", f"{req.budget_usd:.2f}"]
    if effort:
        cmd += ["--effort", str(effort)]
    return cmd


def sandbox_dir() -> Path:
    """claude 프로세스의 작업 폴더(프로젝트 파일이 없는 빈 폴더)."""
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("TEMP") or "."
    d = Path(base) / "wowf_ask" / "sandbox"
    d.mkdir(parents=True, exist_ok=True)
    return d


# ---------------------------------------------------------------- 실행기
class ClaudeCliExecutor:
    """`claude -p --output-format stream-json` 을 띄워 원시 줄을 정규 이벤트로 내보낸다. 도구 루프는 CLI 가 돈다.

    하네스가 정하는 것은 RunRequest 와 emit, CancelToken 뿐이다. 프로세스 생성, 줄 읽기, 기동 계측, 사용량 집계, 반환 뒤 정리는 여기서 끝난다.
    `final` 정규 이벤트를 받으면 early_return 일 때 프로세스 종료를 기다리지 않고 돌아온다. 취소 요청이 오면 프로세스를 끊고 그 줄의 이벤트까지 내보낸 뒤 돌아온다.
    RunResult.extras: timing(RunInstr.timing 결과), estimate(result 이벤트 없이 끝낸 실행의 비용·턴·사용량 추정), exit_code, stderr(없으면 생략).
    """
    route_id = "claude_cli"
    caps = Capabilities(owns_tool_loop=True, structured="schema", partial=True, tool_events=True, web="client",
                        hard_isolation=True, cost="usd")

    def __init__(self, popen=subprocess.Popen, clock=None, early_return: bool | None = None, reap_grace: float | None = None,
                 proc_holder: list | None = None, trace: bool = False, effort: str | None = None):
        self.popen = popen
        self.effort = effort                  # 추론 깊이(`--effort`). None 이면 CLI 기본
        self.clock = clock or time.monotonic
        self.early_return = early_return
        self.reap_grace = reap_grace
        self.proc_holder = proc_holder        # 호출자가 다른 경로가 먼저 끝났을 때 프로세스를 직접 끝낼 수 있게 넘긴다
        self.trace = bool(trace)

    def run(self, req, emit, cancel) -> RunResult:
        clock = self.clock
        cmd = build_argv(req, stream=True, effort=self.effort)
        t_run0 = clock()
        usage, instr = UsageTally(), RunInstr()
        do_early = early_return_enabled() if self.early_return is None else bool(self.early_return)
        try:
            proc = self.popen(cmd, cwd=str(req.workdir or sandbox_dir()), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              text=True, encoding="utf-8", env=claude_env(),
                              **({"start_new_session": True} if os.name == "posix" else {}))
        except FileNotFoundError:
            return RunResult("error", ErrorInfo("not_found", "claude CLI not found"))
        if self.proc_holder is not None:
            self.proc_holder.append(proc)

        def _kill(_reason):
            if os.name == "posix":
                kill_tree(proc)
            else:
                try:
                    proc.kill()
                except Exception:
                    pass
        cancel.on_cancel(_kill)
        parser = RawEventParser(trace=self.trace)
        emit({"type": "mark", "name": "spawn"})
        first_out = False
        t_res_real = None         # result 를 받은 실제 시각(time.monotonic). 종료 대기 계측용(주입 시계와 무관)
        got_result = False
        for line in proc.stdout:
            line = line.strip()
            if not line:
                continue
            if not first_out:
                first_out = True
                emit({"type": "mark", "name": "first_output"})
                instr.first_out(int((clock() - t_run0) * 1000))
            try:
                ev = json.loads(line)
            except ValueError:
                for cev in parser.feed({}):     # 깨진 줄도 출력이 왔다는 사실(멈춤 판정 시계)은 남긴다
                    emit(cev)
                continue
            usage.feed(ev)
            instr.feed(ev, int((clock() - t_run0) * 1000))
            evs = parser.feed(ev)
            for cev in evs:
                emit(cev)
            if cancel.cancelled:
                break
            if any(c["type"] == "final" for c in evs):
                got_result = True
                t_res_real = time.monotonic()
                if do_early:
                    break   # result 가 마지막 이벤트다: 종료를 기다리지 않는다(남은 줄과 프로세스 정리는 뒤 스레드, 아래)
        t_eof_real = time.monotonic()
        answered = cancel.reason == CANCEL_ANSWERED
        if not (do_early and t_res_real is not None and not answered):
            proc.wait()
        exit_info = None
        if t_res_real is not None and not answered:
            if do_early:    # 반환 뒤 정리: 프로세스가 스스로 끝나기를 grace 만큼 기다리고, 못 끝나면 트리 종료
                exit_info = new_exit_info("early")
                start_reaper(proc, exit_info, t_res_real, self.reap_grace if self.reap_grace else reap_grace_s())
            else:           # 종료까지 기다린 경로: 위에서 proc.wait() 로 끝까지 기다렸다
                exit_info = new_exit_info("wait")
                rc = getattr(proc, "returncode", None)
                exit_info.update(eof_ms=int((t_eof_real - t_res_real) * 1000),
                                 wait_ms=int((time.monotonic() - t_res_real) * 1000),
                                 code=rc if isinstance(rc, int) else None, done=True)
        boot_stalled = bool(cancel.reason in CANCEL_STALL_REASONS and instr.init_ms is None)
        boot_extra = None
        if boot_stalled:    # 첫 출력(init) 전에 끊겼다: 종료 코드와 stderr 길이만(내용 없음)
            rc = getattr(proc, "returncode", None)
            boot_extra = {"boot_exit_code": rc if isinstance(rc, int) else None, "boot_stderr_len": _stderr_len(proc)}
        extras = {"timing": instr.timing(exit_info, boot_stalled, usage, boot_extra),
                  "estimate": {"cost_usd": usage.cost(), "turns": len(usage.msgs), "usage": usage.totals()},
                  "exit_code": proc.returncode}
        if got_result or cancel.cancelled:
            return RunResult("completed" if got_result else "cancelled", None, extras)
        err = ""
        try:
            err = (proc.stderr.read() or "").strip()[:200]
        except Exception:
            pass
        return RunResult("error", ErrorInfo("no_result", f"no result (exit {proc.returncode}) {err}".strip()), extras)
