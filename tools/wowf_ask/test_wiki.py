"""wiki.py(위키 파싱·검색)와 wiki_mcp.py(wowwiki MCP) 테스트. 네트워크 없음."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_WIKI = HERE.parent.parent / "wiki"
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "wowf_db"))

import test_curated as TC  # noqa: E402
import wask.wiki as W  # noqa: E402
import wask.wiki_mcp as WM  # noqa: E402

SERVER = ["-m", "wask.wiki_mcp"]          # 자식은 모듈로 실행한다(작업 폴더가 코드 폴더이면 wask 를 찾는다)


class TestParse(unittest.TestCase):
    def test_frontmatter_forms(self):
        meta, body = W.parse_frontmatter('---\ntitle: 제목\nfactions: [Alliance, Horde]\ntags: ["a b", "c"]\n'
                                         'sources:\n  - {"url": "u", "title": "t", "accessed": "d"}\n'
                                         'status: community\n---\n# 본문\n')
        self.assertEqual(meta["factions"], ["Alliance", "Horde"])
        self.assertEqual(meta["tags"], ["a b", "c"])
        self.assertEqual(meta["sources"][0]["url"], "u")
        self.assertEqual(body.strip(), "# 본문")
        self.assertEqual(W.parse_frontmatter("# 없음\n"), ({}, "# 없음\n"))
        with self.assertRaises(W.WikiError):
            W.parse_frontmatter("---\ntitle: x\n")

    def test_tokenize_korean_bigrams(self):
        t = W.tokenize("아늑한 침낭 Stepping-Stones 1단계")
        for x in ("침낭", "아늑", "늑한", "아늑한", "stepping", "stones", "1", "단계"):
            self.assertIn(x, t)

    def test_chain_block_stripped_from_chunks(self):
        root = TC.good_wiki(Path(tempfile.mkdtemp(prefix="wowf_wp_")))
        try:
            p = W.load_page(root / "guides" / "test-chain-alliance.md", root)
            self.assertEqual(p.errors, [])
            self.assertEqual(len(p.chains), 1)
            joined = " ".join(c.text for c in W.chunks_of(p))
            self.assertNotIn('"ordinal"', joined)
            self.assertIn("진행 순서 표", " ".join(c.heading for c in W.chunks_of(p)))
            self.assertIsNone(W.load_page(root / "README.md", root))
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_mismatch_and_frontmatter_errors(self):
        steps = TC.sample_steps()
        txt = TC.page_text("m1", steps=steps, chain="m1").replace("| 1 | 첫 기록 | 100 |", "| 1 | 첫 기록 | 101 |")
        txt = txt.replace("slug: m1", "slug: other")
        root = TC.make_wiki(Path(tempfile.mkdtemp(prefix="wowf_wm_")), {"guides/m1.md": txt})
        try:
            p = W.load_page(root / "guides" / "m1.md", root)
            e = " | ".join(p.errors)
            self.assertIn("순서 1 의 ID", e)
            self.assertIn("slug 는 파일 이름과 같아야 함", e)
        finally:
            shutil.rmtree(root, ignore_errors=True)


class TestRepoWiki(unittest.TestCase):
    """저장소 wiki/ 의 실제 페이지: 형식 오류 없음, 표와 chain 일치, 개인 정보 없음."""

    def test_pages_valid(self):
        pages = W.load_pages(REPO_WIKI)
        self.assertGreaterEqual(len(pages), 3)
        for p in pages:
            self.assertEqual(p.errors, [], p.rel)
            self.assertLessEqual(len(W.strip_chain(p.body).encode("utf-8")), W.MAX_BODY_BYTES, p.rel)
            for s in p.sources:
                self.assertTrue(s.get("url") and s.get("accessed"), p.rel)
        chains = [c for p in pages for c in p.chains]
        self.assertEqual(sorted(c["faction"] for c in chains if c["chain"] == "cozy-bedroll"), ["Alliance", "Horde"])

    def test_no_personal_data(self):
        prof_dir = HERE.parent.parent / "data" / "ask" / "profiles"     # 있으면 이 PC 의 pid 들이 위키에 없는지
        pids = [p.stem for p in prof_dir.glob("*.json")] if prof_dir.is_dir() else []
        for f in REPO_WIKI.rglob("*.md"):
            t = f.read_text(encoding="utf-8")
            self.assertNotRegex(t, r"Player-\d+-[0-9A-F]{8}", f.name)       # GUID
            for pid in pids:
                self.assertNotIn(pid, t, f.name)

    def test_read_repo_pages(self):
        srv = WM.WikiServer(REPO_WIKI)
        for p in W.load_pages(REPO_WIKI):
            d = json.loads(srv.wiki_read({"page": p.slug}))
            self.assertNotIn("truncated", d, p.slug)
            self.assertEqual(len(d["sources"]), len(p.sources), p.slug)
            self.assertNotIn('"ordinal"', d["text"])

    def test_search_repo(self):
        s = W.WikiStore(REPO_WIKI)
        hits = s.search("디딤돌", limit=5)
        self.assertTrue(hits)
        self.assertTrue(any("디딤돌" in h["heading"] for h in hits))
        self.assertTrue(all(h["source_kind"] == "wiki" and len(h["excerpt"]) <= W.MAX_EXCERPT for h in hits))
        self.assertTrue(all(h["page"].startswith("cozy-bedroll") for h in s.search("침낭", limit=5)))
        horde = s.search("디딤돌", faction="Horde", limit=10)
        self.assertFalse(any(h["page"] == "cozy-bedroll-alliance" for h in horde))
        self.assertTrue(any(h["page"] == "cozy-bedroll-horde" for h in horde))


class TestStore(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="wowf_ws_"))
        self.root = TC.good_wiki(self.dir / "wiki")
        (self.dir / "secret.md").write_text("---\ntitle: 밖\nslug: secret\n---\n비밀\n", encoding="utf-8")
        self.store = W.WikiStore(self.root)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_path_escape_rejected(self):
        for bad in ("../secret.md", "../secret", "..\\secret.md", "/etc/passwd", "C:/Windows/win.ini",
                    str(self.dir / "secret.md"), "guides/../../secret.md", "README.md", "_plan"):
            with self.assertRaises(W.WikiError, msg=bad):
                self.store.read(bad)
        self.assertEqual(self.store.read("test-chain-alliance")["page"], "test-chain-alliance")
        self.assertEqual(self.store.read("guides/test-chain-alliance.md")["page"], "test-chain-alliance")

    def test_read_omits_chain_and_section(self):
        r = self.store.read("test-chain-alliance")
        self.assertIn(W.CHAIN_OMITTED, r["text"])
        self.assertNotIn('"ordinal"', r["text"])
        self.assertEqual(r["status"], "conflict")
        self.assertEqual(r["sources"][0]["url"], TC.SOURCES[0]["url"])
        sec = self.store.read("test-chain-alliance", "디딤돌")
        self.assertIn("돌발톱", sec["text"])
        self.assertNotIn("진행 순서 표", sec["text"])
        with self.assertRaises(W.WikiError):
            self.store.read("test-chain-alliance", "없는 헤딩")

    def test_list_and_reindex_on_change(self):
        self.assertEqual([p["page"] for p in self.store.list()], ["test-chain-alliance", "test-chain-horde"])
        self.assertEqual(len(self.store.list("침낭")), 2)
        self.assertEqual(self.store.list("없는태그"), [])
        self.assertEqual(self.store.search("새벽구름"), [])
        f = self.root / "guides" / "test-chain-horde.md"
        f.write_text(f.read_text(encoding="utf-8").replace("표본 체인 요약 문장.", "새벽구름 요약."), encoding="utf-8")
        st = f.stat()
        os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns + 10_000_000))
        self.assertEqual(self.store.search("새벽구름")[0]["page"], "test-chain-horde")

    def test_retriever_is_replaceable(self):
        class Fake(W.Retriever):
            def index(self, chunks):
                self.chunks = chunks

            def search(self, query, filters=None, limit=5):
                return [{"chunk": self.chunks[0], "score": 1.0}]

        s = W.WikiStore(self.root, Fake())
        h = s.search("아무거나")
        self.assertEqual((len(h), h[0]["score"], h[0]["source_kind"]), (1, 1.0, "wiki"))


class TestMcp(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="wowf_wmcp_"))
        self.root = TC.good_wiki(self.dir / "wiki")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def run_server(self, msgs):
        msgs = [{"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {}}] + msgs
        r = subprocess.run([sys.executable, "-X", "utf8", *SERVER, "--wiki-dir", str(self.root)],
                           input="".join((m if isinstance(m, str) else json.dumps(m, ensure_ascii=False)) + "\n"
                                         for m in msgs).encode("utf-8"), capture_output=True, timeout=30, cwd=str(HERE))
        return {x.get("id"): x for x in map(json.loads, r.stdout.decode("utf-8").splitlines())}

    def call(self, i, name, args):
        return {"jsonrpc": "2.0", "id": i, "method": "tools/call", "params": {"name": name, "arguments": args}}

    def test_tools(self):
        out = self.run_server([
            {"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
            self.call(2, "wiki_search", {"query": "디딤돌", "faction": "Horde"}),
            self.call(3, "wiki_read", {"page": "../secret.md"}),
            self.call(4, "wiki_list", {}),
            self.call(5, "wiki_read", {"page": "test-chain-horde", "heading": "요약"}),
            self.call(6, "wiki_search", {"query": ""}),
            self.call(7, "remember", {"note": "x"}),
            "not json"])
        self.assertEqual(out[0]["result"]["serverInfo"]["name"], "wowwiki")
        self.assertEqual({t["name"] for t in out[1]["result"]["tools"]}, {"wiki_search", "wiki_read", "wiki_list"})
        s = json.loads(out[2]["result"]["content"][0]["text"])
        self.assertEqual(s["source_kind"], "wiki")
        self.assertTrue(s["results"] and all(h["page"] == "test-chain-horde" for h in s["results"]))
        self.assertTrue(out[3]["result"]["isError"])
        self.assertEqual(json.loads(out[4]["result"]["content"][0]["text"])["count"], 2)
        self.assertIn("요약", json.loads(out[5]["result"]["content"][0]["text"])["heading"])
        self.assertTrue(out[6]["result"]["isError"])
        self.assertTrue(out[7]["result"]["isError"])
        self.assertEqual(out[None]["error"]["code"], -32700)
        for r in out.values():
            if "result" in r and "content" in r["result"]:
                self.assertLessEqual(len(r["result"]["content"][0]["text"].encode("utf-8")), WM.MAX_TEXT_BYTES)


if __name__ == "__main__":
    unittest.main()
