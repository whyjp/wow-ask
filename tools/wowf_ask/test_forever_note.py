"""포에버 차이 메모(위키 forever 블록 → forever_notes → 도구 응답 맨 끝 forever_note, docs/14 35절) 테스트. 네트워크 없음."""
import json
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
DB_TOOLS = HERE.parent / "wowf_db"
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(DB_TOOLS))

import build as B  # noqa: E402
import curated as CU  # noqa: E402
import forever_notes as FN  # noqa: E402
import wask.local_mcp as LM  # noqa: E402
import wask.prefetch as PF  # noqa: E402
import test_build as TB  # noqa: E402
import wask.wiki as W  # noqa: E402

REPO = HERE.parent.parent
REPO_WIKI = REPO / "wiki"
REAL_DB = REPO / "data" / "db" / "local.sqlite"
SRC = [{"url": "local:test", "title": "표본 관찰", "accessed": "2026-12-05"},
       {"url": "local:test2", "title": "표본 DB", "accessed": "2026-12-05"}]


def item(nid="note-a", refs=None, text="표본 메모 문장.", status="community", source_idx=(0,)):
    return {"id": nid, "refs": refs if refs is not None else [{"kind": "quest", "id": 7}, {"kind": "npc", "id": 197}],
            "text": text, "status": status, "source_idx": list(source_idx)}


def page(slug="forever-test", items=None, raw_block=None):
    items = [item()] if items is None else items
    block = raw_block if raw_block is not None else json.dumps(items, ensure_ascii=False, indent=1)
    fm = ["---", "title: 표본 포에버 차이", f"slug: {slug}", "kind: guide", "tags: [표본]", "sources:",
          *("  - " + json.dumps(s, ensure_ascii=False) for s in SRC), "status: unverified", "updated: 2026-12-05", "---", ""]
    return "\n".join(fm + ["# 표본", "", "## 요약", "", "표본 요약.", "", "```forever", block, "```", ""])


def wiki_dir(root: Path, pages: dict) -> Path:
    for rel, txt in pages.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(txt, encoding="utf-8", newline="\n")
    return root


class TestValidate(unittest.TestCase):
    def errs(self, items):
        return W.validate_forever(items, len(SRC))

    def test_good(self):
        self.assertEqual(self.errs([item(), item("note-b", [{"kind": "npc", "id": 5}], status="verified", source_idx=(0, 1))]), [])

    def test_bad_fields(self):
        cases = {
            "id": item(nid="Bad Id"), "status": item(status="maybe"), "text_empty": item(text=""),
            "text_long": item(text="가" * 301), "refs_empty": item(refs=[]), "refs_kind": item(refs=[{"kind": "item", "id": 1}]),
            "refs_id": item(refs=[{"kind": "quest", "id": 0}]), "refs_bool": item(refs=[{"kind": "quest", "id": True}]),
            "refs_extra": item(refs=[{"kind": "quest", "id": 1, "x": 2}]),
            "refs_dup": item(refs=[{"kind": "quest", "id": 1}, {"kind": "quest", "id": 1}]),
            "src_range": item(source_idx=(5,)), "src_empty": item(source_idx=()), "src_type": item(source_idx=("0",)),
        }
        for name, it in cases.items():
            self.assertTrue(self.errs([it]), name)
        self.assertTrue(self.errs([dict(item(), extra=1)]))
        self.assertTrue(self.errs([item(), item()]))             # 같은 id 중복
        self.assertTrue(self.errs([]))
        self.assertTrue(self.errs(["문자열"]))

    def test_exactly_300_chars_ok(self):
        self.assertEqual(self.errs([item(text="가" * 300)]), [])


class TestParse(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="wowf_fnote_"))

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_page_parses_and_block_is_stripped_from_reads(self):
        w = wiki_dir(self.dir / "wiki", {"guides/forever-test.md": page()})
        p = W.load_pages(w)[0]
        self.assertEqual(p.errors, [])
        self.assertEqual(len(p.forever), 1)
        self.assertNotIn("source_idx", W.strip_chain(p.body))
        self.assertIn(W.FOREVER_OMITTED, W.strip_chain(p.body))
        self.assertNotIn("source_idx", W.WikiStore(w).read("forever-test")["text"])

    def test_bad_json_and_non_list_make_page_errors(self):
        for raw in ("{not json", '{"a": 1}'):
            w = wiki_dir(self.dir / "w" / str(len(raw)), {"guides/forever-test.md": page(raw_block=raw)})
            self.assertTrue(W.load_pages(w)[0].errors, raw)

    def test_collect_rows_per_ref_and_source_text(self):
        w = wiki_dir(self.dir / "wiki", {"guides/forever-test.md": page(items=[item(source_idx=(0, 1))])})
        rows, errors = FN.collect(w)
        self.assertEqual(errors, {})
        self.assertEqual([(r[0], r[1], r[2]) for r in rows], [("note-a", "quest", 7), ("note-a", "npc", 197)])
        self.assertEqual(rows[0][5], "community")
        self.assertEqual(rows[0][6], "표본 관찰 (2026-12-05); 표본 DB (2026-12-05)")
        self.assertEqual(rows[0][7], "guides/forever-test.md")

    def test_invalid_page_is_skipped_whole_and_duplicate_id_across_pages_rejected(self):
        w = wiki_dir(self.dir / "wiki", {
            "guides/a-first.md": page("a-first"), "guides/b-bad.md": page("b-bad", [item(status="nope")]),
            "guides/c-dup.md": page("c-dup")})
        rows, errors = FN.collect(w)
        self.assertEqual({r[7] for r in rows}, {"guides/a-first.md"})
        self.assertEqual(set(errors), {"guides/b-bad.md", "guides/c-dup.md"})

    def test_repo_wiki_is_valid_and_has_396(self):
        ok, msgs = FN.check(REPO_WIKI)
        self.assertTrue(ok, msgs)
        rows, _ = FN.collect(REPO_WIKI)
        pairs = {(r[1], r[2]) for r in rows}
        self.assertIn(("quest", 396), pairs)
        self.assertIn(("npc", 1749), pairs)
        statuses = {r[0]: r[5] for r in rows}
        self.assertEqual(statuses["quest-396-turn-in"], "verified")
        self.assertEqual(statuses["quest-396-other-player"], "unverified")
        self.assertEqual(statuses["npc-221471-not-spawned"], "community")
        self.assertEqual({(r[1], r[2]) for r in rows if r[0] == "npc-221471-not-spawned"}, {("npc", 221471), ("quest", 81730)})
        for r in rows:
            self.assertLessEqual(len(r[4]), 300)


class DbCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="wowf_fnote_db_"))
        cls.db = cls.dir / "local.sqlite"
        t = B.transform(dict(TB.RAW), log=lambda *a: None)
        B.write_sqlite(t, {"source": "QuestieDB", "source_sha": TB.SHA, "schema": 1}, cls.db)
        cls.wiki = wiki_dir(cls.dir / "wiki", {"guides/forever-test.md": page()})

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def srv(self, db=None):
        s = LM.LocalServer(db or self.db)
        self.addCleanup(lambda: s.db._con and s.db._con.close())
        return s

    @staticmethod
    def call(s, name, args):
        r = s.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}})
        return r["result"]["content"][0]["text"]


class TestApply(DbCase):
    def test_curated_apply_writes_table_in_same_pass_and_is_idempotent(self):
        db = self.dir / "apply.sqlite"
        shutil.copy(self.db, db)
        res = CU.apply(db, self.wiki, log=lambda *a: None)
        self.assertEqual(res["forever_notes"], 2)
        res = CU.apply(db, self.wiki, log=lambda *a: None)
        con = sqlite3.connect(db)
        try:
            self.assertEqual(con.execute("SELECT kind, id, status, page FROM forever_notes ORDER BY ord").fetchall(),
                             [("quest", 7, "community", "guides/forever-test.md"), ("npc", 197, "community", "guides/forever-test.md")])
            self.assertEqual(FN.count(con), 2)
            self.assertEqual(CU.counts(con), {"chains": 0, "chain_steps": 0})
        finally:
            con.close()
        empty = wiki_dir(self.dir / "empty-wiki", {"README.md": "# 규칙\n"})
        CU.apply(db, empty, log=lambda *a: None)
        con = sqlite3.connect(db)
        try:
            self.assertEqual(FN.count(con), 0)                  # 위키에서 지우면 다음 적용에서 표도 비워진다
        finally:
            con.close()

    def test_standalone_apply_and_missing_db(self):
        db = self.dir / "alone.sqlite"
        shutil.copy(self.db, db)
        self.assertEqual(FN.apply(db, self.wiki)["forever_notes"], 2)
        self.assertEqual(FN.apply(self.dir / "none.sqlite", self.wiki), {"skipped": "local.sqlite 없음"})

    def test_curated_check_lists_notes(self):
        ok, msgs = CU.check(self.wiki)
        self.assertTrue(ok)
        self.assertTrue(any(m.startswith("포에버 메모 note-a") for m in msgs))

    def test_bad_page_does_not_break_other_tables(self):
        w = wiki_dir(self.dir / "w-bad", {"guides/forever-test.md": page(items=[item(status="nope")])})
        db = self.dir / "bad.sqlite"
        shutil.copy(self.db, db)
        res = CU.apply(db, w, log=lambda *a: None)
        self.assertEqual((res["forever_notes"], res["pages_skipped"]), (0, 1))


class TestToolResponses(DbCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.with_notes = cls.dir / "with.sqlite"
        cls.without = cls.dir / "without.sqlite"
        for p in (cls.with_notes, cls.without):
            shutil.copy(cls.db, p)
        CU.apply(cls.with_notes, cls.wiki, log=lambda *a: None)

    def test_quest_and_npc_responses_end_with_forever_note(self):
        s = self.srv(self.with_notes)
        for name, args in (("local_quest", {"id": 7}), ("local_npc", {"id": 197}), ("local_get", {"kind": "quest", "id": 7}),
                           ("local_search", {"query": "Kobold Camp"}), ("local_search", {"query": "McBride", "kind": "npc"})):
            d = json.loads(self.call(s, name, args))
            keys = list(d)
            self.assertEqual(keys[-2:], ["forever_note_use", "forever_note"], (name, keys[-3:]))
            it = d["forever_note"][0]
            self.assertEqual(set(it), {"about", "status", "text", "page"})
            self.assertEqual((it["status"], it["text"], it["page"]), ("community", "표본 메모 문장.", "guides/forever-test.md"))

    def test_unrelated_response_is_byte_identical_and_old_db_works(self):
        a, b = self.srv(self.with_notes), self.srv(self.without)
        ta, tb = self.call(a, "local_search", {"query": "Rogue"}), self.call(b, "local_search", {"query": "Rogue"})
        self.assertEqual(ta, tb)                                    # 대상이 없는 응답은 한 바이트도 다르지 않다
        self.assertNotIn("forever_note", ta)
        d8 = json.loads(self.call(a, "local_quest", {"id": 8}))     # 8 은 선행 퀘스트 7 을 참조하므로 7 의 메모가 따라온다
        self.assertEqual(d8["forever_note"][0]["about"], "quest 7")
        for name, args in (("local_quest", {"id": 7}), ("local_npc", {"id": 197})):
            self.assertNotIn("forever_note", self.call(b, name, args))                # 표 없는 옛 DB: 오류 없이 기존 응답
        self.assertIn("forever_note", self.call(a, "local_quest", {"id": 7}))

    def test_error_responses_are_untouched(self):
        s = self.srv(self.with_notes)
        r = s.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "local_quest", "arguments": {"id": 99999}}})
        self.assertTrue(r["result"]["isError"])
        self.assertNotIn("forever_note", r["result"]["content"][0]["text"])

    def test_max_three_notes_in_stable_order(self):
        items = [item(f"note-{i}", [{"kind": "quest", "id": 7}], text=f"메모 {i}") for i in range(5)]
        w = wiki_dir(self.dir / "w-many", {"guides/forever-test.md": page(items=items)})
        db = self.dir / "many.sqlite"
        shutil.copy(self.db, db)
        CU.apply(db, w, log=lambda *a: None)
        d = json.loads(self.call(self.srv(db), "local_quest", {"id": 7}))
        self.assertEqual([x["text"] for x in d["forever_note"]], ["메모 0", "메모 1", "메모 2"])

    def test_same_note_with_two_refs_in_one_response_is_listed_once(self):
        d = json.loads(self.call(self.srv(self.with_notes), "local_npc", {"id": 197}))     # npc 197 + 퀘스트 7 참조가 한 응답에 같이 나온다
        self.assertEqual(len(d["forever_note"]), 1)

    def test_twelve_kb_budget_holds_by_shrinking_the_body(self):
        s = self.srv(self.with_notes)
        base = self.call(s, "local_quest", {"id": 7})
        big = json.loads(base)
        big.pop("forever_note", None)
        orig_max = LM.MAX_TEXT_BYTES
        LM.MAX_TEXT_BYTES = len(base.encode("utf-8")) - 40            # 메모가 붙으면 예산을 넘는 크기로 줄인다
        try:
            text = self.call(s, "local_quest", {"id": 7})
        finally:
            LM.MAX_TEXT_BYTES = orig_max
        d = json.loads(text)
        self.assertLessEqual(len(text.encode("utf-8")), len(base.encode("utf-8")) - 40 + 0)
        self.assertEqual(list(d)[-1], "forever_note")

    def test_tool_definitions_unchanged(self):
        self.assertNotIn("forever_note", json.dumps(LM.TOOLS, ensure_ascii=False))
        self.assertEqual(LM.TOOLS[-2]["name"], "local_quest_series")          # docs/14 36절. 연퀘 도구 설명에도 메모 문구는 없다
        self.assertEqual(LM.TOOLS[-1]["name"], "wowf_io_lookup")              # docs/14 37절(탈것 비용)이 그 뒤 맨 끝

    def test_table_is_read_once_and_cached(self):
        s = self.srv(self.with_notes)
        self.call(s, "local_quest", {"id": 7})
        self.assertIsNotNone(s._forever_cache)


class TestPrefetch(unittest.TestCase):
    NOTE = [{"about": "quest 396", "status": "verified", "text": "표본 메모 문장. " + "가" * 250, "page": "guides/forever-test.md"},
            {"about": "quest 396", "status": "unverified", "text": "표본 관찰 문장. " + "나" * 250, "page": "guides/forever-test.md"}]

    def body(self, qid, n_bytes=0, with_note=True):
        d = {"source": "QuestieDB@x", "kind": "quest", "id": qid, "name_ko": f"표본{qid}",
             "objectives_ko": [f"목표문{qid} " + "가" * n_bytes], "enders": [{"kind": "npc", "id": 1749, "name_ko": "완료NPC"}],
             "pre_quests": [{"kind": "quest", "id": qid - 1, "name_ko": "선행"}]}
        if with_note:
            d.update({"forever_note_use": LM.FOREVER_USE, "forever_note": self.NOTE})
        return json.dumps(d, ensure_ascii=False)

    def test_compact_without_notes_arg_keeps_everything(self):
        c = json.loads(PF._compact(self.body(396)))
        self.assertEqual(len(c["forever_note"]), 2)

    def test_compact_with_notes_arg_moves_them_out(self):
        notes = []
        c = json.loads(PF._compact(self.body(396), notes))
        self.assertNotIn("forever_note", c)
        self.assertNotIn("forever_note_use", c)
        self.assertEqual(len(notes), 2)

    def test_five_calls_show_note_once_and_keep_every_body(self):
        calls = [PF.Call("mcp__wowlocal__local_quest", {"id": i}, f"e{i}", ok=True, body=self.body(i, 60), done=True) for i in (395, 396, 397)]
        calls += [PF.Call("mcp__wowlocal__local_npc", {"id": i}, f"e{i}", ok=True, body=self.body(i, 60), done=True) for i in (1646, 1749)]
        blk = PF.PrefetchResult(calls=calls).prompt_block()
        self.assertEqual(blk.count("표본 메모 문장."), 1)               # 같은 메모는 한 번만
        self.assertEqual(blk.count("표본 관찰 문장."), 1)
        self.assertEqual(blk.count(PF.NOTES_HEAD), 1)
        self.assertNotIn("…[잘림]", blk)                                # 본문(목표문, 완료 NPC, 선행)이 잘리지 않는다
        for i in (395, 396, 397, 1646, 1749):
            self.assertIn(f"목표문{i}", blk)
        self.assertEqual(blk.count("완료NPC"), 5)
        self.assertEqual(blk.count("선행"), 5)
        self.assertLessEqual(len(blk.encode("utf-8")), PF.MAX_BLOCK_BYTES)

    def test_body_comes_first_when_budget_is_tight(self):
        calls = [PF.Call("mcp__wowlocal__local_quest", {"id": i}, f"e{i}", ok=True, body=self.body(i, 1400), done=True) for i in range(390, 396)]
        blk = PF.PrefetchResult(calls=calls).prompt_block()
        self.assertLessEqual(len(blk.encode("utf-8")), PF.MAX_BLOCK_BYTES)
        self.assertIn("표본 메모 문장.", blk)                           # 메모는 따로 떼어 둔 몫 안에서 한 번 들어간다
        self.assertEqual(blk.count("표본 메모 문장."), 1)
        self.assertLess(blk.index("목표문390"), blk.index("표본 메모 문장."))   # 본문이 앞

    def test_block_without_notes_is_unchanged(self):
        calls = [PF.Call("mcp__wowlocal__local_quest", {"id": i}, f"e{i}", ok=True, body=self.body(i, 300, False), done=True) for i in (395, 396)]
        blk = PF.PrefetchResult(calls=calls).prompt_block()
        self.assertNotIn("포에버 확인 메모", blk)


class TestWikiSearch(unittest.TestCase):
    QUERIES = ["국왕 알현", "바리안 린", "카트라나", "카트리나", "An Audience with the King", "다른 사람이 진행 중", "여군주 카트라나 프레스톨 보고서",
               "국왕 알현 보고서 누구에게", "Lady Katrana Prestor"]
    QUERIES_SPAWNS = ["팔란다르", "야전 지휘관 팔란다르 없음", "Field Captain Palandar", "Palandar", "팔란다르가 없어요"]

    def test_queries_find_the_page_first(self):
        store = W.WikiStore(REPO_WIKI)
        for q in self.QUERIES:
            hits = store.search(q, limit=3)
            self.assertTrue(hits, q)
            self.assertEqual(hits[0]["page"], "forever-differences", (q, [h["page"] for h in hits]))

    def test_spawn_queries_find_the_spawns_page_first(self):
        store = W.WikiStore(REPO_WIKI)
        for q in self.QUERIES_SPAWNS:
            hits = store.search(q, limit=3)
            self.assertTrue(hits, q)
            self.assertEqual(hits[0]["page"], "forever-npc-spawns", (q, [h["page"] for h in hits]))

    def test_page_within_budget(self):
        for slug in ("forever-differences", "forever-npc-spawns"):
            p = [x for x in W.load_pages(REPO_WIKI) if x.slug == slug][0]
            self.assertEqual(p.errors, [])
            self.assertLessEqual(len(W.strip_chain(p.body).encode("utf-8")), W.MAX_BODY_BYTES)


@unittest.skipUnless(REAL_DB.is_file(), "로컬 DB 없음")
class TestRealDb(unittest.TestCase):
    """실제 DB 복사본에 적용한 뒤 읽는다(원본은 건드리지 않는다)."""

    def test_396_note_on_copy(self):
        d = Path(tempfile.mkdtemp(prefix="wowf_fnote_real_"))
        try:
            db = d / "local.sqlite"
            shutil.copy(REAL_DB, db)
            CU.apply(db, REPO_WIKI, log=lambda *a: None)
            s = LM.LocalServer(db)
            try:
                for name, args in (("local_quest", {"id": 396}), ("local_npc", {"id": 1749})):
                    r = s.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}})
                    text = r["result"]["content"][0]["text"]
                    res = json.loads(text)
                    self.assertEqual(list(res)[-1], "forever_note")
                    self.assertLessEqual(len(text.encode("utf-8")), LM.MAX_TEXT_BYTES)
                    self.assertEqual([x["status"] for x in res["forever_note"]], ["verified", "unverified"])
                q = json.loads(s.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                         "params": {"name": "local_quest", "arguments": {"id": 396}}})["result"]["content"][0]["text"])
                self.assertEqual([e["id"] for e in q["enders"]], [1749])          # 원천 값은 고치지 않았다
                self.assertIn("국왕 바리안 린", json.dumps(q["objectives_ko"], ensure_ascii=False))
                self._prefetch_five_calls(s)
            finally:
                if s.db._con is not None:
                    s.db._con.close()
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_palandar_note_on_copy(self):
        """NPC 221471 부재 메모: 세 도구 응답 맨 끝에 붙고 원천 값(시작·완료 NPC)은 그대로다."""
        d = Path(tempfile.mkdtemp(prefix="wowf_fnote_real_"))
        try:
            db = d / "local.sqlite"
            shutil.copy(REAL_DB, db)
            CU.apply(db, REPO_WIKI, log=lambda *a: None)
            s = LM.LocalServer(db)
            try:
                for name, args in (("local_npc_absent", {"id": 221471}), ("local_quest", {"id": 81730}), ("local_npc", {"id": 221471})):
                    r = s.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}})
                    text = r["result"]["content"][0]["text"]
                    res = json.loads(text)
                    self.assertEqual(list(res)[-2:], ["forever_note_use", "forever_note"], name)
                    self.assertLessEqual(len(text.encode("utf-8")), LM.MAX_TEXT_BYTES)
                    self.assertEqual([x["status"] for x in res["forever_note"]], ["community"], name)
                    self.assertIn("팔란다르", res["forever_note"][0]["text"])
                q = json.loads(s.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                         "params": {"name": "local_quest", "arguments": {"id": 81747}}})["result"]["content"][0]["text"])
                self.assertEqual(q["forever_note"][0]["about"], "npc 221471")        # 퀘스트 18개를 다 넣지 않아도 NPC 참조로 붙는다
            finally:
                if s.db._con is not None:
                    s.db._con.close()
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def _prefetch_five_calls(self, s):
        """실제 DB: local_quest 395·396, local_npc 1646·1749, local_npc_absent 를 prefetch 블록에 넣어도 본문이 남고 메모는 한 번이다."""
        specs = [("local_quest", {"id": 395}), ("local_quest", {"id": 396}), ("local_npc", {"id": 1646}), ("local_npc", {"id": 1749}),
                 ("local_npc_absent", {"id": 1749, "quest": 396})]
        calls = []
        for name, args in specs:
            r = s.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}})
            calls.append(PF.Call("mcp__wowlocal__" + name, args, name, ok=True, body=r["result"]["content"][0]["text"], done=True))
        blk = PF.PrefetchResult(calls=calls).prompt_block()
        self.assertEqual(blk.count(PF.NOTES_HEAD), 1)
        self.assertEqual(blk.count("스톰윈드 왕궁의 카트라나에게"), 1)               # 같은 메모는 한 번만
        self.assertEqual(blk.count("다른 플레이어가 이 퀘스트를 진행 중이라"), 1)
        line396 = [x for x in blk.split(chr(10)) if x.startswith('- wowlocal.local_quest({"id": 396})')][0]
        for must in ("국왕 바리안 린", '"enders":[{"kind":"npc","id":1749', '"pre_quests":[{"kind":"quest","id":395'):
            self.assertIn(must, line396)                                 # 목표문, 완료 NPC, 선행이 잘리지 않는다
        self.assertLessEqual(len(blk.encode("utf-8")), PF.MAX_BLOCK_BYTES)


if __name__ == "__main__":
    unittest.main()
