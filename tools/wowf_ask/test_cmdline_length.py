"""명령줄 길이 계측(docs/36e 4.2, R21): `claude -p` 의 Windows 명령줄(CreateProcess, 상한 32,767자)이 하네스 조합별로 얼마나 되는지 잰다.

python -X utf8 -m unittest test_cmdline_length -v   (tools/wowf_ask 폴더에서. claude 를 부르지 않는다: 인자만 조립한다)

최악 조합: 깊은 답(웹·wowdb·상태·게임·로컬·위키 MCP 전부), 페르소나, 범주 하네스(1~3개 범주, 보조 안내 전부), 대화 맥락(이전 대화 4턴 또는 스레드 블록 상한),
사전 조회 블록 상한(6,000바이트를 영문자로 채움 = 글자 수로는 최대), 개발 배치의 MCP `PYTHONPATH` 환경. 길이는 `subprocess.list2cmdline` 이 만드는 문자열의
글자 수다(Popen 이 CreateProcess 에 주는 값). 80%(26,214자)를 넘는 조합이 있으면 보고서에 올린다(stdin 전달로 바꾸는 일은 argv 골든과 epoch 가
바뀌므로 이 묶음에서 하지 않는다, A-34). 이 시험이 실패하는 것은 상한 자체(32,767자)를 넘었을 때뿐이다.
"""
import itertools
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wask.categories as categories  # noqa: E402
import wask.claude_runner as cr  # noqa: E402
import wask.persona as persona_mod  # noqa: E402
from wask.executors import claude_cli  # noqa: E402

LIMIT = 32767
WARN = int(LIMIT * 0.8)
EXE = "C:\\Users\\verylongusername01\\.local\\bin\\claude.exe"
PY = "C:\\Users\\verylongusername01\\AppData\\Roaming\\uv\\tools\\wask\\Scripts\\python.exe"
CODE = "C:\\Users\\verylongusername01\\AppData\\Roaming\\uv\\tools\\wask\\Lib\\site-packages"
DATA = "C:\\Users\\verylongusername01\\AppData\\Local\\wask\\data\\wask_ask_v1"
PREFETCH_BYTES = 6000
THREAD_BLOCK_CHARS = cr.THREAD_BLOCK_MAX_CHARS


def mcp(name, *args):
    return {"command": PY, "args": ["-m", f"wask.{name}", *args], "env": {"PYTHONPATH": CODE}}


STATE = mcp("state_mcp", "--profile", f"{DATA}\\profiles\\0123456789abcdef.json", "--wants", f"{DATA}\\profiles\\0123456789abcdef.wants.json")
GAME = mcp("game_mcp", "--rpc-dir", f"{DATA}\\rpc\\0123456789abcdef", "--catalog", f"{DATA}\\catalog.json")
LOCAL = mcp("local_mcp", "--db", f"{DATA}\\db\\local.sqlite", "--wowf-io-cache", f"{DATA}\\wowf_io")
WIKI = mcp("wiki_mcp", "--wiki-dir", f"{CODE}\\wask\\resources\\wiki")
KO = "가나다라마바사아자차카타파하"


def query(history_turns: int, state_entries: int, q_chars: int = cr.MAX_TEXT_CHARS):
    q = {"intent": "ask", "race": "Human", "faction": "Alliance", "class": "HUNTER", "level": 60, "locale": "koKR",
         "text": (KO * 20)[:q_chars],
         "state_index": [(KO * 8)[:60]] * state_entries,
         "meta": {"zone": KO[:20], "subzone": KO[:20], "mapid": 1445, "x": 55.5, "y": 66.6, "xp": 50, "xpc": 1000, "xpm": 9000}}
    if history_turns:
        q["history"] = [{"q": (KO * 30)[:120], "a": (KO * 60)[:250]} for _ in range(history_turns)]
    v = cr.validate_query(q)
    v["persona"] = {"name": KO[:persona_mod.NAME_MAX], "style": (KO * 4)[:persona_mod.STYLE_MAX]}
    return v


def harness_of(n_cats: int, tails: str = "") -> str:
    """범주 n_cats 개 조합 중 가장 긴 하네스 + 보조 안내(tails)."""
    best = max((categories.harness_prompt(list(c)) for c in itertools.combinations(categories.CATEGORIES, n_cats)), key=len)
    return best + tails


ALL_TAILS = (categories.ABSENT_NOTICE + categories.SERIES_NOTICE + categories.IN_LOG_NOTICE + categories.ZONE_QUEST_NOTICE
             + categories.MOUNT_COST_NOTICE + categories.STAT_NOTICE + categories.STAT_TYPO_NOTICE + categories.SCOPE_NOTICE)

# 시나리오: 하네스 범주 수와 보조 안내, 대화 4턴·상태 항목 수, 사전 조회 블록의 글자 수(상한은 6,000바이트: 한글 위주면 2,000자, 영문·JSON 위주면 6,000자)
SCENARIOS = {
    "typical": dict(cats=1, tails="", turns=0, state=10, prefetch=3000, thread=0),
    "heavy": dict(cats=3, tails=categories.SCOPE_NOTICE + categories.MOUNT_COST_NOTICE, turns=4, state=20, prefetch=5000, thread=0),
    "upper_bound": dict(cats=3, tails=ALL_TAILS, turns=4, state=40, prefetch=PREFETCH_BYTES, thread=THREAD_BLOCK_CHARS),
}


def argv_len(argv) -> int:
    return len(subprocess.list2cmdline([EXE, *argv[1:]]))


def measure(sc: dict) -> dict:
    """한 시나리오의 등급별 명령줄 글자 수(깊은 답은 웹 켬·로컬만 둘 다)."""
    out = {}
    harness = harness_of(sc["cats"], sc["tails"])
    q = query(sc["turns"], sc["state"])
    prompt = cr.build_prompt(q) + (("\n" + KO[0] * sc["thread"]) if sc["thread"] else "") + "\n" + "a" * sc["prefetch"]
    for remote in (True, False):
        argv = cr.build_cmd(prompt, model="haiku", budget=0.5, state_mcp=STATE, game_mcp=GAME, tier="deep", local_mcp=LOCAL,
                            wowdb=True, wiki_mcp=WIKI, remote=remote, harness=harness, persona=True)
        out["deep/" + ("remote" if remote else "local_only")] = argv_len(argv)
    out["fast"] = argv_len(cr.build_cmd_fast(prompt, model="haiku", budget=0.5, state_mcp=STATE, local_mcp=LOCAL, wiki_mcp=WIKI, persona=True))
    out["salvage"] = argv_len(cr.build_cmd_salvage(prompt + "\n" + "e" * cr.EVIDENCE_MAX_BYTES, model="haiku", persona=True))
    return out


def measure_all() -> dict:
    res = {f"{name}/{tier}": n for name, sc in SCENARIOS.items() for tier, n in measure(sc).items()}
    res["baseline/deep(no harness, no persona, 1-char prompt)"] = argv_len(
        cr.build_cmd("x", model="haiku", state_mcp=STATE, game_mcp=GAME, local_mcp=LOCAL, wiki_mcp=WIKI, wowdb=True))
    return res


class CmdlineLengthTest(unittest.TestCase):
    def test_report_and_limits(self):
        res = measure_all()
        print("\n[R21] 명령줄 길이(글자, 상한 %d, 80%% = %d). typical=범주1·대화없음·조회3000자, heavy=범주3·대화4턴·조회5000자, "
              "upper_bound=보조 안내 전부·스레드 블록·조회 6000자가 한꺼번에" % (LIMIT, WARN))
        for k, v in sorted(res.items(), key=lambda kv: -kv[1]):
            print(f"  {v:6d}  {v / LIMIT * 100:5.1f}%  {k}{'  <-- 80% 초과' if v > WARN else ''}{'  <-- 상한 초과' if v >= LIMIT else ''}")
        typical = {k: v for k, v in res.items() if k.startswith(("typical/", "baseline/"))}
        heavy = {k: v for k, v in res.items() if k.startswith("heavy/")}
        self.assertLess(max(typical.values()), WARN, "보통 조합이 상한의 80% 를 넘는다")
        self.assertLess(max(heavy.values()), LIMIT, "무거운 조합이 Windows 상한을 넘는다")
        # upper_bound 는 도달 가능성이 낮은 겹침의 계측값이다: 보고만 한다(실패시키지 않는다)

    def test_measurement_uses_the_real_argv_builder(self):
        argv = cr.build_cmd("질문", model="haiku")
        self.assertEqual(argv[:2], ["claude", "-p"])
        self.assertEqual(argv, claude_cli.build_argv(cr.build_request("질문", model="haiku")))


if __name__ == "__main__":
    unittest.main()
