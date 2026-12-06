"""`claude` 로 나가는 argv 골든(docs/36a 11절 2). 옵션 조합마다 인자 전체를 비교한다.

- 인자는 순서까지 그대로 비교한다(플래그 순서, `--system-prompt` 전체, `--mcp-config` JSON, `--json-schema` 문자열, `--allowedTools` 목록).
- 200자를 넘는 인자는 길이와 sha256 전체로 저장한다(인자마다 따로).
- `--mcp-config` 에 들어가는 인터프리터와 스크립트의 절대 경로는 자리 표시(<PY>, <TOOLS>)로 바꾼 뒤 비교한다.
- 골든 갱신: `WASK_UPDATE_GOLDEN=1 python -X utf8 test_argv_golden.py` (의도한 argv 변경일 때만, 이유를 커밋 메시지에 적는다).
"""
import hashlib
import itertools
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wask.categories as cat  # noqa: E402
import wask.claude_runner as cr  # noqa: E402

HERE = Path(__file__).resolve().parent
GOLDEN = HERE / "testdata" / "argv_golden.json"
INLINE_MAX = 200
SERVERS = {"state": {"command": "PYX", "args": ["state_srv.py", "--p", "1"]},
           "game": {"command": "PYX", "args": ["game_srv.py"]},
           "local": {"command": "PYX", "args": ["local_srv.py", "--db", "DB"]},
           "wiki": {"command": "PYX", "args": ["wiki_srv.py"]}}


def _subs():
    pairs = []
    for raw, tag in ((sys.executable, "<PY>"), (str(HERE), "<TOOLS>")):
        pairs.append((json.dumps(raw)[1:-1], tag))
        pairs.append((raw, tag))
    return pairs


def norm(arg: str) -> str:
    for raw, tag in _subs():
        arg = arg.replace(raw, tag)
    return arg


def enc(arg):
    arg = norm(str(arg))
    if len(arg) <= INLINE_MAX:
        return arg
    return {"len": len(arg), "sha256": hashlib.sha256(arg.encode("utf-8")).hexdigest()}


def cases() -> dict:
    out = {}

    def put(name, cmd):
        assert name not in out, name
        out[name] = [enc(a) for a in cmd]

    keys = ("state", "game", "local", "wiki")
    for remote, wowdb, persona in itertools.product((True, False), (True, False), (False, True)):
        for combo in itertools.product((False, True), repeat=4):
            kw = {f"{k}_mcp": SERVERS[k] for k, on in zip(keys, combo) if on}
            name = f"deep|remote={int(remote)}|wowdb={int(wowdb)}|persona={int(persona)}|" + "".join(str(int(c)) for c in combo)
            put(name, cr.build_cmd("PROMPT", remote=remote, wowdb=wowdb, persona=persona, **kw))
    full = {f"{k}_mcp": SERVERS[k] for k in keys}
    harnesses = {f"harness:{k}": v for k, v in cat.HARNESS.items()}
    harnesses["harness:quest+location"] = cat.harness_prompt(["quest", "location"])
    harnesses["harness:all"] = cat.harness_prompt(list(cat.HARNESS))
    for n in ("STAT_NOTICE", "STAT_TYPO_NOTICE", "SCOPE_NOTICE", "ABSENT_NOTICE", "MOUNT_COST_NOTICE", "SERIES_NOTICE",
              "IN_LOG_NOTICE", "ZONE_QUEST_NOTICE"):
        harnesses[f"notice:{n}"] = cat.harness_prompt(["quest"]) + getattr(cat, n)
    for hname, h in harnesses.items():
        for remote, persona in itertools.product((True, False), (False, True)):
            put(f"deep|{hname}|remote={int(remote)}|persona={int(persona)}",
                cr.build_cmd("PROMPT", harness=h, remote=remote, persona=persona, **full))
    for mt, budget, model in itertools.product((-1, None, 5), (None, 0.5), ("haiku", "sonnet")):
        put(f"deep|turns={mt}|budget={budget}|model={model}", cr.build_cmd("P", model=model, max_turns=mt, budget=budget, **full))
    with mock.patch.object(cr, "DEEP_MAX_TURNS", 4):
        put("deep|DEEP_MAX_TURNS=4|default", cr.build_cmd("P", **full))
        put("deep|DEEP_MAX_TURNS=4|none", cr.build_cmd("P", max_turns=None, **full))
    with mock.patch.object(cr, "WOWDB_PROXY", False):
        put("deep|wowdb_http", cr.build_cmd("P", **full))
    for combo in itertools.product((False, True), repeat=3):
        kw = {f"{k}_mcp": SERVERS[k] for k, on in zip(("state", "local", "wiki"), combo) if on}
        for persona, budget in itertools.product((False, True), (None, 0.25)):
            name = f"fast|persona={int(persona)}|budget={budget}|" + "".join(str(int(c)) for c in combo)
            put(name, cr.build_cmd("P", tier="fast", persona=persona, budget=budget, **kw))
            put(name + "|direct", cr.build_cmd_fast("P", persona=persona, budget=budget, **kw))
    for persona, model in itertools.product((False, True), ("haiku", "sonnet")):
        put(f"salvage|persona={int(persona)}|model={model}", cr.build_cmd("P", tier="salvage", persona=persona, model=model))
        put(f"salvage|persona={int(persona)}|model={model}|direct", cr.build_cmd_salvage("P", persona=persona, model=model))
    put("verify|haiku", cr.build_verify_cmd("P"))
    put("verify|sonnet", cr.build_verify_cmd("P", model="sonnet"))
    put("mcp_config|wowdb", [cr.mcp_config()])
    put("mcp_config|none", [cr.mcp_config(wowdb=False)])
    put("mcp_config|all", [cr.mcp_config(SERVERS["state"], SERVERS["game"], SERVERS["local"], True, SERVERS["wiki"])])
    return out


class ArgvGoldenTest(unittest.TestCase):
    def test_golden(self):
        got = cases()
        want = json.loads(GOLDEN.read_text(encoding="utf-8"))
        self.assertEqual(sorted(got), sorted(want), "골든 조합 목록이 달라졌다")
        bad = [k for k in want if got[k] != want[k]]
        self.assertEqual(bad[:5], [], f"argv 가 골든과 다르다({len(bad)}건)")

    def test_golden_is_broad(self):
        want = json.loads(GOLDEN.read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(want), 250)
        flags = {a for argv in want.values() for a in argv if isinstance(a, str) and a.startswith("--")}
        for f in ("--system-prompt", "--mcp-config", "--json-schema", "--allowedTools", "--tools", "--max-turns",
                  "--max-budget-usd", "--strict-mcp-config", "--output-format"):
            self.assertIn(f, flags)


if __name__ == "__main__":
    if os.environ.get("WASK_UPDATE_GOLDEN"):
        GOLDEN.parent.mkdir(exist_ok=True)
        GOLDEN.write_text(json.dumps(cases(), ensure_ascii=False, indent=0, sort_keys=True) + "\n", encoding="utf-8")
        print("wrote", GOLDEN, len(cases()))
    else:
        unittest.main()
