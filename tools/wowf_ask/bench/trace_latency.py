"""읽기 전용 지연 추적: 실제 build_cmd 로 claude -p 를 한 번 띄우고 stream-json 이벤트 시각을 잰다.

작성: Fable 지연 검토(2026-12-03). 저장소 소스는 건드리지 않고 결과는 data/ask/bench/ 에만 쓴다(gitignore).
claude -p 를 실제로 실행하므로 구독 사용량과 비용이 든다(실행당 약 $0.01~0.02). 서비스를 재시작하지 않는다.

    python -X utf8 tools/wowf_ask/bench/trace_latency.py --tag base                 # 기본 한 번
    python -X utf8 tools/wowf_ask/bench/trace_latency.py --kill-at-init --no-mcp     # CLI 기동 시간만(init 에서 종료)
    python -X utf8 tools/wowf_ask/bench/trace_latency.py --loose --tag loose         # 스키마 길이/개수 제한을 뺀 비교
옵션: --local-only(웹과 wowdb 뺌), --no-prefetch, --env K=V, --flag --effort=low 같은 CLI 플래그, --text 질문, --sys-add 시스템 프롬프트 덧붙임.
"""
import argparse, json, os, subprocess, sys, time
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
OUT = REPO / "data" / "ask" / "bench"     # 결과 파일(원문 답 포함 가능)은 gitignore 대상 data/ 아래에만 쓴다
OUT.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(REPO / "tools" / "wowf_ask"))
import claude_runner as c  # noqa: E402
import wask.categories as categories  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--kill-at-init", action="store_true")
ap.add_argument("--no-prefetch", action="store_true")
ap.add_argument("--local-only", action="store_true")
ap.add_argument("--no-mcp", action="store_true")
ap.add_argument("--env", action="append", default=[])
ap.add_argument("--flag", action="append", default=[])
ap.add_argument("--text", default="붉은마루 산맥에서 할 퀘스트")
ap.add_argument("--tag", default="")
ap.add_argument("--loose", action="store_true")
ap.add_argument("--sys-add", default="")
a = ap.parse_args()

db = REPO / "data" / "db" / "local.sqlite"
local = None if a.no_mcp else {"command": sys.executable, "args": [str(REPO / "tools" / "wowf_ask" / "local_mcp.py"), "--db", str(db),
                                                                  "--faction", "Alliance", "--race", "Human", "--class", "MAGE"]}
q = c.validate_query({"intent": "ask", "race": "Human", "faction": "Alliance", "class": "MAGE", "level": 26, "locale": "koKR",
                      "text": a.text, "meta": {"zone": "붉은마루 산맥"}})
prompt, pf = c.prompt_with_prefetch(q, "deep", local, None, not a.no_prefetch)
cmd = c.build_cmd(prompt, state_mcp=None, game_mcp=None, tier="deep", local_mcp=local, wowdb=not a.no_mcp, wiki_mcp=None,
                  remote=not a.local_only, harness=categories.harness_for(q))
i = cmd.index("--output-format")
cmd[i + 1] = "stream-json"
cmd[i + 2:i + 2] = ["--verbose", "--include-partial-messages"]
if a.loose:
    def _strip(x):
        if isinstance(x, dict):
            return {k: _strip(v) for k, v in x.items() if k not in ("maxItems", "maxLength", "minItems")}
        if isinstance(x, list):
            return [_strip(v) for v in x]
        return x
    j = cmd.index("--json-schema")
    cmd[j + 1] = json.dumps(_strip(json.loads(cmd[j + 1])), ensure_ascii=False)
if a.sys_add:
    j = cmd.index("--system-prompt")
    cmd[j + 1] = cmd[j + 1] + a.sys_add
for f in a.flag:
    cmd += f.split("=", 1) if "=" in f else [f]
env = c.claude_env()
for e in a.env:
    k, v = e.split("=", 1)
    env[k] = v
cwd = OUT / "sandbox"
cwd.mkdir(exist_ok=True)
t0 = time.perf_counter()
proc = subprocess.Popen(cmd, cwd=str(cwd), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", env=env)
rows, blocks, chars, esc = [], {}, {}, {}
out = {"tag": a.tag, "prefetch": bool(pf), "cmd_chars": sum(len(x) for x in cmd)}


def T():
    return round(time.perf_counter() - t0, 2)


first = True
nso, pfs, raw, fired = 0, None, [], False
for line in proc.stdout:
    line = line.strip()
    if not line:
        continue
    if first:
        first = False
        rows.append((T(), "first_output"))
    try:
        ev = json.loads(line)
    except ValueError:
        continue
    t = ev.get("type")
    if t == "system":
        if ev.get("subtype") == "init":
            rows.append((T(), "init tools=%d mcp=%s model=%s" % (len(ev.get("tools") or []),
                         [(m.get("name"), m.get("status")) for m in ev.get("mcp_servers") or []], ev.get("model"))))
            if a.kill_at_init:
                proc.kill()
                break
        else:
            rows.append((T(), "system:" + str(ev.get("subtype"))))
    elif t == "stream_event":
        se = ev.get("event") or {}
        k = se.get("type")
        if k == "message_start":
            rows.append((T(), "message_start usage=" + json.dumps((se.get("message") or {}).get("usage"))))
        elif k == "content_block_start":
            cb = se.get("content_block") or {}
            blocks[se.get("index")] = cb.get("type") + (":" + cb.get("name", "") if cb.get("type") == "tool_use" else "")
            chars[se.get("index")] = 0
            esc[se.get("index")] = 0
            if cb.get("name") == "StructuredOutput":
                pfs, raw, fired = c.PartialFields(), [], False
            rows.append((T(), "block_start " + blocks[se.get("index")]))
        elif k == "content_block_delta":
            d = se.get("delta") or {}
            pj = d.get("thinking") or d.get("text") or d.get("partial_json") or ""
            if d.get("type") == "input_json_delta" and blocks.get(se.get("index"), "").endswith("StructuredOutput"):
                raw.append(pj)
                try:
                    pfs.feed(pj)
                    if not fired and pfs.lines_ready():
                        fired = True
                        rows.append((T(), "LINES_READY n=%d order=%s" % (len(pfs.value("lines")), pfs.order)))
                except Exception as e:
                    rows.append((T(), "partial_err " + type(e).__name__))
            chars[se.get("index")] = chars.get(se.get("index"), 0) + len(pj)
            esc[se.get("index")] = esc.get(se.get("index"), 0) + pj.count(chr(92) + "u")
        elif k == "content_block_stop":
            if blocks.get(se.get("index"), "").endswith("StructuredOutput"):
                nso = nso + 1
                (OUT / ("raw_%s_%d.txt" % (a.tag or "x", nso))).write_text("".join(raw), encoding="utf-8")
            rows.append((T(), "block_stop %s chars=%d uesc=%d" % (blocks.get(se.get("index")), chars.get(se.get("index"), 0), esc.get(se.get("index"), 0))))
        elif k == "message_delta":
            rows.append((T(), "message_delta stop=%s usage=%s" % ((se.get("delta") or {}).get("stop_reason"), json.dumps(se.get("usage")))))
    elif t == "user":
        for cc in (ev.get("message") or {}).get("content") or []:
            if isinstance(cc, dict) and cc.get("type") == "tool_result":
                body = cc.get("content")
                if isinstance(body, list):
                    body = " ".join(str(x.get("text", "")) for x in body if isinstance(x, dict))
                rows.append((T(), "tool_result err=%s bytes=%d %s" % (cc.get("is_error"), len(str(body or "").encode("utf-8")),
                                                                       str(body)[:300] if cc.get("is_error") else "")))
    elif t == "result":
        rows.append((T(), "result " + json.dumps({k: ev.get(k) for k in ("duration_ms", "duration_api_ms", "num_turns", "total_cost_usd",
                                                                       "is_error", "subtype", "usage")}, ensure_ascii=False)))
        so = ev.get("structured_output") or {}
        if isinstance(so, dict):
            (OUT / ("out_%s.json" % (a.tag or "x"))).write_text(json.dumps(so, ensure_ascii=False, indent=1), encoding="utf-8")
            out["answer"] = {"lines": len(so.get("lines") or []), "lines_chars": sum(len(x) for x in so.get("lines") or []),
                             "report_chars": len(json.dumps(so.get("report") or {}, ensure_ascii=False)), "conf": so.get("conf")}
try:
    proc.wait(timeout=10)
except Exception:
    proc.kill()
out["rows"] = rows
print(json.dumps(out, ensure_ascii=False, indent=0))
