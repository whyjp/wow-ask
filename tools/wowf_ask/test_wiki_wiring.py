"""wowwiki/local_chain 연결: 러너 도구·프롬프트, 서비스 인자(--profile, --wiki-dir), 대시보드 건수."""
import json
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import wask.claude_runner as cr  # noqa: E402
import wask.service as sv  # noqa: E402

LOCAL = {"command": "py", "args": ["local_mcp.py"]}
WIKI = {"command": "py", "args": ["wiki_mcp.py", "--wiki-dir", "wiki"]}


def allowed(cmd):
    i = cmd.index("--allowedTools")
    out = []
    for x in cmd[i + 1:]:
        if x.startswith("--"):
            break
        out.append(x)
    return out


def sysprompt(cmd):
    return cmd[cmd.index("--system-prompt") + 1]


class TestRunner(unittest.TestCase):
    def test_local_chain_tool_and_prompt(self):
        self.assertIn("mcp__wowlocal__local_chain", cr.LOCAL_TOOLS)
        for frag in ("인기 퀘스트 체인(예: 아늑한 침낭)은 local_chain 을 먼저 쓴다", "progress, current_step",
                     "`공략 글 기준(포에버 확인 필요)`", "{m:지역@x,y}"):
            self.assertIn(frag, cr.LOCAL_PROMPT)
            self.assertIn(frag, cr.FAST_LOCAL_PROMPT)

    def test_deep_with_wiki(self):
        c = cr.build_cmd("p", local_mcp=LOCAL, wiki_mcp=WIKI)
        for t in cr.WIKI_TOOLS:
            self.assertIn(t, allowed(c))
        servers = json.loads(c[c.index("--mcp-config") + 1])["mcpServers"]
        self.assertEqual(servers["wowwiki"]["args"], WIKI["args"])
        p = sysprompt(c)
        self.assertIn("wiki_search/wiki_read 를 로컬 DB 보다 먼저 쓴다", p)
        self.assertIn("플레이어 진행 상태와 대조는 local_chain(progress)로", p)
        self.assertLess(p.index("wowwiki"), p.index("이 PC의 로컬 DB 도구"))
        c = cr.build_cmd("p", local_mcp=LOCAL)                    # 위키 없으면 도구·안내 없음
        self.assertFalse(set(cr.WIKI_TOOLS) & set(allowed(c)))
        self.assertNotIn("wowwiki", sysprompt(c))

    def test_fast_with_wiki(self):
        c = cr.build_cmd("p", tier="fast", local_mcp=LOCAL, wiki_mcp=WIKI)
        for t in cr.WIKI_TOOLS + ["mcp__wowlocal__local_chain"]:
            self.assertIn(t, allowed(c))
        p = sysprompt(c)
        self.assertIn("최대 2번", p)
        self.assertNotIn("wowdb", p)
        self.assertNotIn("WebSearch", allowed(c))
        servers = json.loads(c[c.index("--mcp-config") + 1])["mcpServers"]
        self.assertEqual(set(servers), {"wowlocal", "wowwiki"})

    def test_ask_passes_wiki(self):
        seen = {}

        def runner(cmd, **kw):
            seen["cmd"] = cmd
            raise sv.claude_runner.subprocess.TimeoutExpired(cmd, 1)

        cr.ask({"intent": "ask", "text": "침낭", "level": 30, "race": "Human", "faction": "Alliance", "class": "MAGE"},
               runner=runner, wiki_mcp=WIKI)
        self.assertIn("mcp__wowwiki__wiki_search", allowed(seen["cmd"]))


class TestService(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="wowf_wire_"))

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def fake_self(self, exists=True):
        prof = self.dir / "abcd1234.json"
        if exists:
            prof.write_text("{}", encoding="utf-8")
        profiles = SimpleNamespace(exists=lambda pid: (self.dir / f"{pid}.json").exists(),
                                   profile_path=lambda pid: self.dir / f"{pid}.json")
        return SimpleNamespace(local_mcp=LOCAL, _local_faction_ok=True, _local_race_ok=True, _local_class_ok=True,
                               _local_profile_ok=True, profiles=profiles)

    def test_profile_arg(self):
        q = {"faction": "Alliance", "race": "Human", "class": "MAGE"}
        args = sv.AskService.local_mcp_for(self.fake_self(), q, "abcd1234")["args"]
        self.assertEqual(args[-2:], ["--profile", str(self.dir / "abcd1234.json")])
        self.assertIn("--faction", args)
        self.assertNotIn("--profile", sv.AskService.local_mcp_for(self.fake_self(False), q, "abcd9999")["args"])
        self.assertNotIn("--profile", sv.AskService.local_mcp_for(self.fake_self(), q, None)["args"])
        self.assertNotIn("--profile", sv.AskService.local_mcp_for(self.fake_self(), q, "../x")["args"])
        s = self.fake_self()
        s._local_profile_ok = False
        self.assertNotIn("--profile", sv.AskService.local_mcp_for(s, q, "abcd1234")["args"])
        self.assertIn("--profile", (HERE / "wask" / "local_mcp.py").read_text(encoding="utf-8"))

    def test_wiki_config(self):
        self.assertIsNone(sv.wiki_mcp_config(self.dir))
        (self.dir / "wiki").mkdir()
        cfg = sv.wiki_mcp_config(self.dir)
        self.assertEqual(cfg["args"][2:], ["--wiki-dir", str(self.dir / "wiki")])
        self.assertEqual(cfg["args"][:2], ["-m", "wask.wiki_mcp"])

    def test_chain_counts(self):
        self.assertEqual(sv.chain_counts(self.dir / "none.sqlite"), {"chains": 0, "chain_steps": 0})
        db = self.dir / "c.sqlite"
        con = sqlite3.connect(db)
        con.execute("CREATE TABLE chains(id TEXT)")
        con.execute("CREATE TABLE chain_steps(chain_id TEXT)")
        con.executemany("INSERT INTO chain_steps VALUES(?)", [("a",)] * 3)
        con.execute("INSERT INTO chains VALUES('a')")
        con.commit()
        con.close()
        self.assertEqual(sv.chain_counts(db), {"chains": 1, "chain_steps": 3})


if __name__ == "__main__":
    unittest.main()
