"""은어 별칭표(`wiki/aliases/slang_aliases.json`)와 은어 위키 페이지 시험. 네트워크, DB 없음."""
import json
import re
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
REPO_WIKI = REPO / "wiki"
ALIASES = REPO_WIKI / "aliases" / "slang_aliases.json"
EVAL = HERE / "bench" / "eval_capability.json"
sys.path.insert(0, str(HERE))

import wask.wiki as W  # noqa: E402

KINDS = {"quest", "npc", "item", "zone", "dungeon", "spell", "faction", "spec", "chain", "profession",
         "system", "concept"}
REF_TYPES = {"quest", "npc", "item", "zone", "dungeon", "spell", "faction", "talent_tab", "chain"}
EDITIONS = {"classic", "forever", "unknown"}
FIELDS = {"alias", "canonical", "kind", "ref", "candidates", "status", "edition", "wiki", "note"}
SLANG_PAGES = ("korean-slang", "korean-slang-specs", "korean-slang-places", "korean-slang-systems",
               "korean-slang-party")


def _norm(s: str) -> str:
    return re.sub(r"\s+", "", s)


def _ref_ok(r) -> bool:
    if not isinstance(r, dict) or r.get("type") not in REF_TYPES:
        return False
    i = r.get("id")
    if r["type"] == "chain":
        return isinstance(i, str) and bool(W.SLUG_RE.match(i))
    return isinstance(i, int) and not isinstance(i, bool) and i > 0


class TestAliasFile(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads(ALIASES.read_text(encoding="utf-8"))
        cls.entries = cls.data["entries"]

    def test_schema(self):
        self.assertEqual(self.data.get("version"), 1)
        self.assertGreaterEqual(len(self.entries), 20)
        for i, e in enumerate(self.entries):
            tag = f"entries[{i}] {e.get('alias')}"
            self.assertEqual(set(e), FIELDS, tag)
            self.assertTrue(isinstance(e["alias"], list) and e["alias"], tag)
            self.assertTrue(all(isinstance(a, str) and a.strip() and len(a) <= 20 for a in e["alias"]), tag)
            self.assertIn(e["kind"], KINDS, tag)
            self.assertIn(e["status"], W.STATUSES, tag)
            self.assertIn(e["edition"], EDITIONS, tag)
            self.assertTrue(e["canonical"] is None or (isinstance(e["canonical"], str) and e["canonical"]), tag)
            self.assertTrue(e["note"] is None or isinstance(e["note"], str), tag)
            self.assertTrue(e["ref"] is None or _ref_ok(e["ref"]), tag)
            c = e["candidates"]
            self.assertTrue(c is None or (isinstance(c, list) and len(c) >= 2 and all(_ref_ok(x) for x in c)), tag)
            self.assertFalse(e["ref"] is not None and c is not None, f"{tag}: ref 와 candidates 는 하나만")

    def test_alias_unique(self):
        """한 표기(공백 무시)는 한 항목에만 있다."""
        seen = {}
        for i, e in enumerate(self.entries):
            for a in e["alias"]:
                k = _norm(a)
                self.assertNotIn(k, seen, f"'{a}' 가 entries[{seen.get(k)}] 와 entries[{i}] 에 중복")
                seen[k] = i

    def test_unresolved_rules(self):
        """canonical 이 없으면 unverified/conflict 이거나 후보가 있다. 확정 등급은 지어낸 뜻이 없게."""
        for e in self.entries:
            if e["canonical"] is None:
                self.assertTrue(e["status"] in ("unverified", "conflict") or e["candidates"], e["alias"])
            if e["status"] == "conflict":
                # 후보 개체를 모두 적거나(나락), DB 개체가 없으면 양쪽 값을 note 에 적는다(천골마)
                self.assertTrue(e["candidates"] or ("A:" in (e["note"] or "") and "B:" in (e["note"] or "")),
                                f"{e['alias']}: conflict 는 양쪽 값을 모두 적는다")

    def test_wiki_pages_exist_and_mention_alias(self):
        pages = {p.slug: p for p in W.load_pages(REPO_WIKI)}
        for e in self.entries:
            p = pages.get(e["wiki"])
            self.assertIsNotNone(p, f"{e['alias']}: 위키 페이지 {e['wiki']} 없음")
            body = _norm(W.strip_chain(p.body))
            for a in e["alias"]:
                self.assertIn(_norm(a), body, f"'{a}' 가 {e['wiki']} 본문에 없음(검색에 걸리지 않는다)")

    def test_user_asked_six(self):
        """사용자가 물은 여섯 개는 모두 표에 있고, 확인된 구조(DB 참조)가 기록과 같다.
        등급은 이후 확인으로 오를 수 있으므로 미확인 항목은 '뜻을 지어내지 않았다'(ref 없음)만 고정한다."""
        by = {a: e for e in self.entries for a in e["alias"]}
        for a in ("확고", "천골마", "딜야드", "주특입", "나락", "강물터"):
            self.assertIn(a, by, a)
        self.assertEqual(by["강물터"]["ref"], {"type": "zone", "id": 16591, "ui_map_id": 2548})
        self.assertEqual(by["강물터"]["status"], "verified")
        self.assertEqual(sorted(c["id"] for c in by["나락"]["candidates"]), [9, 29])
        self.assertEqual(by["딜야드"]["ref"]["id"], 281)
        self.assertEqual(by["확고"]["canonical"], "확고한 동맹")
        self.assertIsNone(by["천골마"]["ref"])     # 충돌 상태: 특정 아이템으로 단정하지 않는다
        for a in ("천골마", "주특입"):
            if by[a]["status"] == "unverified":
                self.assertIsNone(by[a]["ref"], a)
                self.assertIsNone(by[a]["canonical"], a)


class TestSlangPages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.store = W.WikiStore(REPO_WIKI)
        cls.pages = {p.slug: p for p in W.load_pages(REPO_WIKI)}

    def test_pages_valid(self):
        for s in SLANG_PAGES:
            p = self.pages.get(s)
            self.assertIsNotNone(p, s)
            self.assertEqual(p.errors, [], s)
            self.assertEqual(p.meta.get("kind"), "glossary", s)
            for src in p.sources:
                self.assertNotIn("author", src, f"{s}: 작성자 닉네임을 적지 않는다")

    def _top_pages(self, q, n=3):
        return [h["page"] for h in self.store.search(q, limit=n)]

    def test_search_slang_words(self):
        for q, page in (("주특입", "korean-slang-specs"), ("천골마", "korean-slang-systems"),
                        ("딜야드", "korean-slang-specs"), ("강물터", "korean-slang-places"),
                        ("나락", "korean-slang-places"), ("확고", "korean-slang-systems")):
            top = self._top_pages(q)
            self.assertTrue(set(top) & {page, "korean-slang"}, f"{q}: {top}")

    def test_search_eval_questions(self):
        """eval_capability.json 의 실제 문항 문구로 은어 페이지가 상위 3위 안에 걸린다."""
        qs = {q["id"]: q["question"] for q in json.loads(EVAL.read_text(encoding="utf-8"))["questions"]}
        for qid in ("CQ-009", "CQ-017", "CQ-019", "CQ-028", "CQ-029", "CQ-031", "CQ-041", "CQ-044", "CQ-046"):
            top = self._top_pages(qs[qid])
            self.assertTrue(any(p.startswith("korean-slang") for p in top), f"{qid} {qs[qid]!r}: {top}")

    # 문장 전체로는 못 찾는 문항(알려진 공백). 은어에 조사가 붙거나(와린이인데) 다른 낱말이 많아
    # BM25 의 질의 토큰 일치 비율 하한(MIN_COVER)을 넘지 못한다. 은어만 뽑아 찾으면 걸린다.
    # 후속: 별칭표로 질의에서 은어를 먼저 뽑아 검색/조회하면 고쳐진다(korean-slang.md '별칭표 사용 방법').
    KNOWN_SENTENCE_MISSES = {"CQ-007": "와린이", "CQ-012": "구체자 정원", "CQ-026": "악흑", "CQ-038": "방전"}

    def test_known_misses_found_by_alias(self):
        qs = {q["id"]: q["question"] for q in json.loads(EVAL.read_text(encoding="utf-8"))["questions"]}
        for qid, alias in self.KNOWN_SENTENCE_MISSES.items():
            self.assertIn(alias, qs[qid], qid)
            top = self._top_pages(alias)
            self.assertTrue(any(p.startswith("korean-slang") for p in top), f"{qid} '{alias}': {top}")

    def test_slang_page_does_not_outrank_guide(self):
        """'침낭'처럼 공략 페이지가 있는 말은 공략 페이지가 먼저다."""
        self.assertTrue(self._top_pages("침낭", n=1)[0].startswith("cozy-bedroll"))


if __name__ == "__main__":
    unittest.main()
