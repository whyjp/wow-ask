"""curated.py(위키 chain 블록 → chains/chain_steps) 테스트. 네트워크 없음. 표본 위키는 임시 폴더에 만든다."""
import json
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import build as B  # noqa: E402
import curated as CU  # noqa: E402
import test_build as TB  # noqa: E402

SOURCES = [{"url": "https://example.invalid/guide", "title": "표본 공략", "accessed": "2026-12-03"}]


def step(o, qid, name_ko, name_en=None, zone="모단 호수", map_id=1432, x=49.5, y=12.8, status="community", **kw):
    s = {"ordinal": o, "quest_id": qid, "name_ko": name_ko, "name_en": name_en,
         "giver": {"kind": "object", "id": None, "name": "표본 오브젝트"},
         "location": {"zone": zone, "map_id": map_id, "x": x, "y": y},
         "objective": f"{o}단계 할 일", "requires": "", "rewards": "", "notes": "", "status": status, "source_idx": 0}
    s.update(kw)
    return s


def sample_steps():
    return [step(1, 100, "첫 기록", "First"),
            step(2, None, None, "Scramble", x=None, y=None),
            step(3, None, None, "Rekindle", branches={"kind": "optional", "note": "선택"}),
            step(4, 300, "조각상 찾기", "Statue", status="conflict"),
            step(5, 400, "마지막 방", "Last", zone="아라시 고원", map_id=1417, x=22.5, y=24.2)]


def _coord(s):
    loc = s["location"]
    return "-" if loc["x"] is None else f"{loc['x']:g}, {loc['y']:g}"


def page_text(slug="test-chain-alliance", faction="Alliance", steps=None, chain="test-chain", table_override=None,
              extra_body=""):
    steps = sample_steps() if steps is None else steps
    fm = ["---", f"title: 표본 체인 ({faction})", f"slug: {slug}", "kind: guide", f"factions: [{faction}]",
          "tags: [표본, 침낭]", "sources:", *("  - " + json.dumps(s, ensure_ascii=False) for s in SOURCES),
          "status: conflict", "updated: 2026-12-03", "game_build: 1.60.1.71139", f"chain: {chain}", "---", ""]
    rows = table_override or [
        f"| {s['ordinal']} | {s['name_ko'] or '(' + str(s['name_en']) + ')'} | {s['quest_id'] or '-'} | "
        f"{s['location']['zone']} | {_coord(s)} | {s['status']} |" for s in steps]
    body = ["# 표본 체인", "", "## 요약", "", "표본 체인 요약 문장.", "", "## 진행 순서 표", "",
            "| 순서 | 퀘스트 | ID | 지역 | 좌표 | 등급 |", "|---|---|---|---|---|---|", *rows, "",
            "## 디딤돌 메모", "", "디딤돌은 돌발톱 산맥에서 한다.", extra_body, "",
            "```chain", json.dumps({"chain": chain, "name_ko": "표본 체인", "name_en": "Sample Chain",
                                    "faction": faction, "steps": steps}, ensure_ascii=False, indent=1), "```", ""]
    return "\n".join(fm + body)


def make_wiki(root: Path, pages: dict) -> Path:
    for rel, txt in pages.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(txt, encoding="utf-8", newline="\n")
    return root


def good_wiki(root: Path) -> Path:
    return make_wiki(root, {
        "guides/test-chain-alliance.md": page_text(),
        "guides/test-chain-horde.md": page_text("test-chain-horde", "Horde"),
        "README.md": "# 규칙 문서(색인 안 함)\n",
        "_plan.md": "# 계획(색인 안 함)\n"})


class TestCurated(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="wowf_cur_"))
        self.wiki = good_wiki(self.dir / "wiki")
        self.db = self.dir / "local.sqlite"
        sqlite3.connect(self.db).close()

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_sources_json_never_carries_author(self):
        """위키 frontmatter 에 author 가 있어도 chains.sources_json 에는 허용 키(url, title, date, accessed)만 들어간다."""
        src = [{"url": "https://example.invalid/a", "title": "글", "author": "닉네임표본", "date": "2026-11-01", "accessed": "2026-12-03",
                "extra": "x"}]
        text = (self.wiki / "guides" / "test-chain-alliance.md").read_text(encoding="utf-8")
        old = "  - " + json.dumps(SOURCES[0], ensure_ascii=False)
        self.assertIn(old, text)
        (self.wiki / "guides" / "test-chain-alliance.md").write_text(
            text.replace(old, "  - " + json.dumps(src[0], ensure_ascii=False)), encoding="utf-8")
        CU.apply(self.db, self.wiki, log=lambda *a: None)
        con = sqlite3.connect(self.db)
        raw = con.execute("SELECT sources_json FROM chains").fetchone()[0]
        con.close()
        self.assertNotIn("author", raw)
        self.assertNotIn("닉네임표본", raw)
        got = json.loads(raw)["Alliance"][0]
        self.assertEqual(got, {"url": "https://example.invalid/a", "title": "글", "date": "2026-11-01", "accessed": "2026-12-03"})
        self.assertEqual(CU.SOURCE_KEYS, ("url", "title", "date", "accessed"))

    def test_committed_wiki_front_matter_has_no_author(self):
        """저장소 위키의 frontmatter sources 에 author 키가 없다(공개 글 작성자 닉네임은 쓰지 않는다)."""
        wiki = Path(__file__).resolve().parents[2] / "wiki"
        pages = list(wiki.rglob("*.md"))
        self.assertTrue(pages)
        for p in pages:
            text = p.read_text(encoding="utf-8")
            if text.startswith("---\n"):
                fm = text[4:text.index("\n---\n", 3)]
                self.assertNotIn('"author"', fm, p.name)

    def test_apply_and_rows(self):
        res = CU.apply(self.db, self.wiki, log=lambda *a: None)
        self.assertEqual((res["chains"], res["chain_steps"], res["pages_skipped"]), (1, 10, 0))
        con = sqlite3.connect(self.db)
        r = con.execute("SELECT name_ko, name_en, summary, pages_json, sources_json FROM chains").fetchone()
        self.assertEqual(r[0:3], ("표본 체인", "Sample Chain", "표본 체인 요약 문장."))
        self.assertEqual(len(json.loads(r[3])), 2)
        self.assertEqual(json.loads(r[4])["Alliance"][0]["url"], SOURCES[0]["url"])
        st = con.execute("SELECT ordinal, quest_id, name_ko, name_en, x, status, branches_json FROM chain_steps "
                         "WHERE faction='Alliance' ORDER BY ordinal").fetchall()
        self.assertEqual(st[0][:3], (1, 100, "첫 기록"))
        self.assertEqual(st[1][1:5], (None, None, "Scramble", None))
        self.assertEqual(json.loads(st[2][6])["kind"], "optional")
        self.assertEqual(st[3][5], "conflict")
        self.assertEqual(CU.counts(con), {"chains": 1, "chain_steps": 10})
        con.close()
        CU.apply(self.db, self.wiki, log=lambda *a: None)          # 다시 적용해도 중복 없음
        con = sqlite3.connect(self.db)
        self.assertEqual(CU.counts(con), {"chains": 1, "chain_steps": 10})
        con.close()

    def test_check_ok(self):
        ok, msgs = CU.check(self.wiki)
        self.assertTrue(ok, msgs)
        self.assertIn("Alliance 5단계", msgs[0])

    def test_rejects_bad_pages(self):
        bad = {
            "enum": page_text("bad-enum", steps=[step(1, 1, "a", status="maybe")], chain="c-enum"),
            "kind": page_text("bad-kind", steps=[dict(step(1, 1, "a"), giver={"kind": "ghost", "name": "x"})],
                              chain="c-kind"),
            "noname": page_text("bad-noname", steps=[step(1, 1, None, None)], chain="c-noname"),
            "long": page_text("bad-long", steps=[dict(step(1, 1, "a"), notes="가" * 601)], chain="c-long"),
            "coord": page_text("bad-coord", steps=[step(1, 1, "a", x=120.0)], chain="c-coord"),
            "src": page_text("bad-src", steps=[dict(step(1, 1, "a"), source_idx=3)], chain="c-src"),
            "dup": page_text("bad-dup", steps=[step(1, 1, "a"), step(1, 2, "b")], chain="c-dup"),
            "extra": page_text("bad-extra", steps=[dict(step(1, 1, "a"), secret="x")], chain="c-extra"),
            "table": page_text("bad-table", chain="c-table", table_override=[
                "| 1 | 첫 기록 | 999 | 모단 호수 | 49.5, 12.8 | community |"]),
            "body": page_text("bad-body", chain="c-body", extra_body="가" * 5000),
        }
        root = make_wiki(self.dir / "bad", {f"guides/bad-{k}.md": v for k, v in bad.items()})
        chains, errors = CU.collect(root)
        self.assertEqual(chains, {})
        self.assertEqual(len(errors), len(bad), errors.keys())
        joined = json.dumps(errors, ensure_ascii=False)
        for frag in ("status", "giver", "name_ko 와 name_en", "600자", "x/y", "source_idx", "고유", "모르는 필드",
                     "표 1행 != chain 단계 5개", "12288"):
            self.assertIn(frag, joined)
        res = CU.apply(self.db, root, log=lambda *a: None)
        self.assertEqual((res["chains"], res["pages_skipped"]), (0, len(bad)))

    def test_table_mismatch_detected(self):
        steps = sample_steps()
        rows = [f"| {s['ordinal']} | {s['name_ko'] or '(' + str(s['name_en']) + ')'} | {s['quest_id'] or '-'} | "
                f"{s['location']['zone']} | {_coord(s)} | {s['status']} |" for s in steps]
        rows[3] = rows[3].replace("conflict", "community")
        rows[4] = rows[4].replace("22.5, 24.2", "22, 24")
        root = make_wiki(self.dir / "mm", {"guides/mm.md": page_text("mm", steps=steps, chain="mm", table_override=rows)})
        _c, errors = CU.collect(root)
        e = " | ".join(errors["guides/mm.md"])
        self.assertIn("순서 4 의 등급", e)
        self.assertIn("순서 5 의 좌표", e)

    def test_duplicate_faction_block(self):
        root = make_wiki(self.dir / "dup", {"guides/a1.md": page_text("a1"), "guides/a2.md": page_text("a2")})
        chains, errors = CU.collect(root)
        self.assertEqual(len(chains["test-chain"]["factions"]), 1)
        self.assertEqual(len(errors), 1)

    def test_missing_db_skips(self):
        self.assertIn("skipped", CU.apply(self.dir / "none.sqlite", self.wiki))


class TestRebuildKeepsCurated(unittest.TestCase):
    """build 가 SQLite 를 새로 만들어도 마지막 단계에서 위키 chain 을 다시 넣는다."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="wowf_cur_b_"))
        self.lock = self.dir / "SOURCES.lock.json"
        B.write_json(self.lock, TB.make_lock())
        self.raw, self.db, self.lic = self.dir / "raw", self.dir / "local.sqlite", self.dir / "licenses"
        self.wiki = good_wiki(self.dir / "wiki")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_build_reapplies(self):
        calls = []
        kw = dict(log=lambda *a: None, fetch=TB.fake_fetch(calls), wiki_dir=self.wiki)
        out = B.cmd_build(False, "sqlite", self.raw, self.db, self.lic, self.lock, **kw)
        self.assertEqual(out["curated"]["chain_steps"], 10)
        out = B.cmd_build(False, "sqlite", self.raw, self.db, self.lic, self.lock, **kw)   # 새로 만들어도 유지
        con = sqlite3.connect(self.db)
        self.assertEqual(CU.counts(con), {"chains": 1, "chain_steps": 10})
        self.assertEqual(con.execute("SELECT COUNT(*) FROM quests").fetchone()[0], 2)
        con.close()
        st = B.cmd_stats(self.db)
        self.assertEqual((st["chains"], st["chain_steps"]), (1, 10))
        out = B.cmd_build(False, None, self.raw, self.db, self.lic, self.lock, curated=True, **kw)
        self.assertEqual(out["curated"]["chains"], 1)


if __name__ == "__main__":
    unittest.main()
