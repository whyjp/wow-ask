"""용어 '연퀘' 결정적 후처리 시험(docs/14 40절). 모델이 안내 꼬리 없이 '연작', '체인 퀘스트'를 써도 서비스가 확정 단계에서 바꾼다.

순수 함수(term_yeonque), 실제 답 재현, 서비스의 각 경로(최종, 줄 먼저 쓰기, 빠른 답, 살린 답, 확인된 사실 폴백, 캐시 적중, 대화 기억)를 본다.
실제 DB(WOWF_REAL_DB 또는 data/db/local.sqlite, 읽기 전용)가 있으면 이름 열에 이 낱말이 없는지도 본다. 네트워크·모델 호출 없음.
python -X utf8 -m unittest tools/wowf_ask/test_term_yeonque_post.py"""
import json
import os
import re
import sqlite3
import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import wask.claude_runner as cr  # noqa: E402
import wask.service as sv  # noqa: E402
import wask.term_yeonque as ty  # noqa: E402
from test_service import BASE_Q, SID, QC, Env, read_slot  # noqa: E402

ASK = {**BASE_Q, "intent": "ask"}
REAL = Path(os.environ.get("WOWF_REAL_DB") or HERE.parents[1] / "data" / "db" / "local.sqlite")
BANNED = re.compile(r"연작|체인 ?퀘스트|퀘스트 ?체인|퀘스트 ?연작")

# 사용자가 지적한 실제 답(D4A66Y-001)의 두 문장과 한 줄 요약
REAL_L1 = ("데파이즈단 전령({g:550})은 퀘스트 {q:142}의 목표 몹이며, 이 퀘스트는 8단계로 이어지는 '데피아즈단' 연작의 5단계입니다. "
           "기록상 8단계가 모두 완료되어 있어 지금 새로 받을 수 있는 퀘스트는 없습니다.")
REAL_L2 = "[연작 순서] 시작은 서부 몰락지대의 {g:234}이며, 분기 전까지 단계별로 같은 NPC에게 돌아오는 구조입니다."
REAL_HEAD = "데파이즈단 전령은 '데피아즈단' 8단계 연작(퀘스트 142는 5단계)의 목표 몹이며, 기록상 전 단계 완료입니다."


class NormalizeTest(unittest.TestCase):
    def test_real_answer_reproduction(self):
        self.assertIn("'데피아즈단' 연퀘의 5단계입니다", ty.normalize(REAL_L1))
        self.assertTrue(ty.normalize(REAL_L2).startswith("[연퀘 순서] 시작은"))
        self.assertIn("8단계 연퀘(퀘스트 142는", ty.normalize(REAL_HEAD))
        for s in (REAL_L1, REAL_L2, REAL_HEAD):
            self.assertNotIn("연작", ty.normalize(s))
            self.assertEqual(len(ty.normalize(s)), len(s))                 # 연작 -> 연퀘 는 글자 수가 같다

    def test_josa_correction(self):
        cases = {
            "연작이 시작": "연퀘가 시작", "연작은 길다": "연퀘는 길다", "연작을 받는다": "연퀘를 받는다", "연작과 별개": "연퀘와 별개",
            "연작으로 이어짐": "연퀘로 이어짐", "연작의 5단계": "연퀘의 5단계", "연작에서 본다": "연퀘에서 본다",
            "연작도 있다": "연퀘도 있다", "연작입니다": "연퀘입니다", "연작이다.": "연퀘다.", "연작이라고 부른다": "연퀘라고 부른다",
            "연작이나 후속": "연퀘나 후속", "연작이 아니다": "연퀘가 아니다", "[연작 순서]": "[연퀘 순서]", "연작": "연퀘",
        }
        for src, want in cases.items():
            self.assertEqual(ty.normalize(src), want, src)

    def test_josa_after_duplicate_collapse(self):
        """중복을 줄인 뒤에도 조사가 맞는다(연퀘는 받침이 없다)."""
        cases = {"이 연작(연퀘)은 길다": "이 연퀘는 길다", "퀘스트 체인(연퀘)이 있다": "연퀘가 있다", "연작(연퀘)을 받는다": "연퀘를 받는다",
                 "연작(연퀘)과 같다": "연퀘와 같다", "연작(연퀘)으로 이어짐": "연퀘로 이어짐", "연퀘, 연퀘와 연작": "연퀘와 연퀘"}
        for src, want in cases.items():
            self.assertEqual(ty.normalize(src), want, src)

    def test_informal_copula_and_boundaries(self):
        cases = {"연작이에요": "연퀘예요", "연작이야": "연퀘야", "연작이랑 같다": "연퀘랑 같다", "연작이었다": "연퀘였다",
                 "연작이었던 퀘스트": "연퀘였던 퀘스트",
                 # 허용 범위인 것은 그대로 둔다(이 뒤에 한글이 이어지면 조사 '이'가 아니다)
                 "연작이므로 순서대로": "연퀘이므로 순서대로", "연작이자 시작점": "연퀘이자 시작점", "연작이야기": "연퀘이야기",
                 "연작이름": "연퀘이름"}
        for src, want in cases.items():
            self.assertEqual(ty.normalize(src), want, src)

    def test_chain_quest_words(self):
        cases = {
            "체인 퀘스트는 길다": "연퀘는 길다", "체인퀘스트가 있다": "연퀘가 있다", "이 체인 퀘스트를 받아": "이 연퀘를 받아",
            "연작 퀘스트로 이어짐": "연퀘로 이어짐", "연작 퀘스트": "연퀘",
            "퀘스트 체인이 있다": "연퀘가 있다", "퀘스트 체인을 따라": "연퀘를 따라", "퀘스트 체인은 3단계": "연퀘는 3단계",
            "퀘스트 연작과 같다": "연퀘와 같다", "퀘스트 연작이다": "연퀘다", "퀘스트 체인": "연퀘", "체인 퀘스트": "연퀘",
        }
        for src, want in cases.items():
            self.assertEqual(ty.normalize(src), want, src)

    def test_duplicates_created_by_the_swap_collapse(self):
        self.assertEqual(ty.normalize("연퀘(퀘스트 체인)"), "연퀘")
        self.assertEqual(ty.normalize("연퀘, 퀘스트 체인"), "연퀘")
        self.assertEqual(ty.normalize("연작(연퀘)와 체인 퀘스트"), "연퀘와 연퀘")     # 이어진 중복만 줄인다
        self.assertEqual(ty.normalize("연퀘, 연퀘"), "연퀘, 연퀘")                   # 바꾼 게 없으면 손대지 않는다

    def test_unchanged_words(self):
        for s in ("체인 갑옷을 입는다", "체인", "체인 힐 사용", "쇠사슬 갑옷", "그늘숲 임무 시리즈입니다", "은둔자 체인과 시리즈",
                  "연퀘가 있다", "", "퀘스트 목록", "체인라이트닝", "체인 라이트닝"):
            self.assertEqual(ty.normalize(s), s, s)

    def test_tokens_codes_and_urls_are_protected(self):
        s = "{q:체인 퀘스트 입문}은 연작이다. {q:12} 연작 {g:9}"
        self.assertEqual(ty.normalize(s), "{q:체인 퀘스트 입문}은 연퀘다. {q:12} 연퀘 {g:9}")
        self.assertEqual(ty.normalize("{i:연작의 검}을 얻는다"), "{i:연작의 검}을 얻는다")
        self.assertEqual(ty.normalize("앞 연작 {s:연작} 뒤 연작이"), "앞 연퀘 {s:연작} 뒤 연퀘가")   # 토큰 사이 글은 바뀐다
        self.assertEqual(ty.normalize("{q:연작 이름"), "{q:연작 이름")                           # 닫히지 않은 토큰도 그대로
        self.assertEqual(ty.normalize("`chain 연작` 은 연작"), "`chain 연작` 은 연퀘")
        self.assertEqual(ty.normalize("https://x.kr/연작 연작"), "https://x.kr/연작 연퀘")
        self.assertEqual(ty.normalize("{q:1}\n연작\n{q:연작}"), "{q:1}\n연퀘\n{q:연작}")

    def test_idempotent(self):
        samples = [REAL_L1, REAL_L2, REAL_HEAD, "체인 퀘스트(퀘스트 체인)이 연작이다", "{q:연작}연작", "연퀘, 연작, 체인퀘스트", "x" * 50]
        for s in samples:
            once = ty.normalize(s)
            self.assertEqual(ty.normalize(once), once, s)

    def test_random_property_idempotent_never_longer_tokens_kept(self):
        import random
        rnd = random.Random(20261205)
        frag = ["연작", "연작이", "연작은", "연작을", "연작과", "연작으로", "연작이에요", "연작이었다", "연작이므로", "체인 퀘스트", "체인퀘스트는",
                "퀘스트 체인이", "퀘스트 연작을", "연작 퀘스트", "연퀘", "연퀘(연퀘)", "연작(연퀘)은", "체인 갑옷", "체인", "시리즈", " ", ", ",
                "{q:12}", "{g:체인 퀘스트}", "{i:연작의 검", "`연작`", "https://x/연작", "한글 문장입니다.", "\n", "(", ")", "[연작 순서]"]
        tok = re.compile(r"\{[a-z]:[^{}\n]*\}")
        for _ in range(400):
            text = "".join(rnd.choice(frag) for _ in range(rnd.randint(1, 14)))
            out = ty.normalize(text)
            self.assertLessEqual(len(out), len(text), text)
            self.assertEqual(ty.normalize(out), out, text)
            self.assertEqual(tok.findall(out), tok.findall(text), text)         # 닫힌 토큰은 그대로

    def test_never_longer_and_edge_values(self):
        for v in (None, 0, 3.5, [], {}, b"x"):
            self.assertIs(ty.normalize(v), v)
        self.assertEqual(ty.normalize(""), "")
        line = ("연작이 체인 퀘스트는 퀘스트 체인을 연작 퀘스트로 " * 40)[:700]
        out = ty.normalize(line)
        self.assertLessEqual(len(out), len(line))
        self.assertNotRegex(out, BANNED)
        big = ("연작은 " * 300)
        self.assertEqual(len(ty.normalize(big)), len(big))
        # 줄·합계 한도를 따르는 정리(clamp_lines)를 먼저 거친 답도 바뀐 뒤 한도 안
        lines = cr.clamp_lines(["연작이 " * 400] * 40)
        out_lines = ty.normalize_res({"lines": list(lines)})["lines"]
        self.assertLessEqual(sum(len(x.encode("utf-8")) for x in out_lines), sum(len(x.encode("utf-8")) for x in lines))
        self.assertTrue(all(len(a) <= len(b) for a, b in zip(out_lines, lines)))

    def test_question_quotes_are_kept(self):
        q = "'연작'이 뭐야? \"체인 퀘스트\"는 또 뭐고 연작 아닌 것은?"
        keep = ty.quote_keeps(q)
        self.assertEqual(set(keep), {"'연작'", '"체인 퀘스트"'})
        self.assertEqual(ty.normalize("'연작'은 같은 말이고 연작이 길다", keep), "'연작'은 같은 말이고 연퀘가 길다")
        self.assertEqual(ty.normalize('"체인 퀘스트"와 체인 퀘스트', keep), '"체인 퀘스트"와 연퀘')
        self.assertEqual(ty.quote_keeps("그냥 질문"), ())
        self.assertEqual(ty.quote_keeps("'일반' 질문"), ())             # 낱말이 없는 인용은 보호할 것이 없다
        self.assertEqual(ty.quote_keeps(None), ())

    def test_normalize_res_fields(self):
        res = {"ok": True, "lines": [REAL_L1, REAL_L2, 5], "src": "연작 자료", "rq": "연작 순서가 뭐야", "noted": ["연작 기억"],
               "report": {"headline": REAL_HEAD, "sections": [{"heading": "연작", "items": ["연작이 시작", "다음"]}],
                          "table": {"title": "t", "columns": ["연작"], "rows": [["체인 퀘스트"]]}, "caveats": ["퀘스트 체인은"]},
               "refs": [{"k": "q", "id": 1, "ko": "연작 이름 퀘스트"}], "entities_used": {"q:1": {"ko": "체인 퀘스트의 시작"}},
               "sources": [{"title": "퀘스트 체인", "url": "https://x/연작"}],
               "answers": [{"n": 1, "tier": "fast", "lines": ["연작이"]}]}
        out = ty.normalize_res(res, "")
        self.assertIs(out, res)
        self.assertEqual(res["lines"][2], 5)
        blob = json.dumps({k: res[k] for k in ("lines", "src", "rq", "noted", "report", "answers")}, ensure_ascii=False)
        self.assertNotRegex(blob, BANNED)
        self.assertEqual(res["report"]["headline"], ty.normalize(REAL_HEAD))
        self.assertEqual(res["report"]["table"]["rows"], [["연퀘"]])
        # 이름 원본(refs, entities_used)과 출처 제목·주소는 그대로
        self.assertEqual(res["refs"][0]["ko"], "연작 이름 퀘스트")
        self.assertEqual(res["entities_used"]["q:1"]["ko"], "체인 퀘스트의 시작")
        self.assertEqual(res["sources"][0], {"title": "퀘스트 체인", "url": "https://x/연작"})
        self.assertEqual(ty.normalize_res(None), None)
        self.assertEqual(ty.normalize_res({"ok": False, "error": "x"}), {"ok": False, "error": "x"})
        before = json.dumps(res, ensure_ascii=False)
        ty.normalize_res(res)
        self.assertEqual(json.dumps(res, ensure_ascii=False), before)       # 멱등


@unittest.skipUnless(REAL.exists(), "실제 DB 없음")
class RealDbNamesTest(unittest.TestCase):
    """이름(퀘스트·NPC·아이템·사물·지역)에 바뀌는 낱말이 있으면 토큰 밖 평문으로 나올 때 바뀌어 버린다. 지금은 없어야 한다."""

    def test_no_name_or_text_cell_contains_the_words(self):
        db = sqlite3.connect(f"file:{REAL.as_posix()}?mode=ro", uri=True)
        try:
            hits = []
            for (t,) in db.execute("select name from sqlite_master where type='table'").fetchall():
                for _cid, c, ty_, *_ in db.execute(f'pragma table_info("{t}")').fetchall():
                    if ty_.upper() in ("INTEGER", "REAL", "INT"):
                        continue
                    for (v,) in db.execute(f'select "{c}" from "{t}"'):
                        if isinstance(v, str) and BANNED.search(v):
                            hits.append((t, c, v[:40]))
            self.assertEqual(hits, [])
        finally:
            db.close()


# ---------------------------------------------------------------------------------------------------------------- 서비스 경로
def wait(pred, timeout=6.0):
    end = time.time() + timeout
    while time.time() < end:
        v = pred()
        if v:
            return v
        time.sleep(0.02)
    return None


def slot_text(e, n=1):
    for _ in range(50):
        try:
            return read_slot(e.store.root, n)
        except PermissionError:
            time.sleep(0.02)
    return ""


def good(testcase, txt):
    """슬롯 본문에 바뀐 문장은 있고 옛 낱말은 없다."""
    testcase.assertIn("[연퀘 순서] 시작은", txt)
    testcase.assertIn("'데피아즈단' 연퀘의 5단계입니다", txt)
    testcase.assertNotRegex(txt, BANNED)


class ServicePathTest(unittest.TestCase):
    def setUp(self):
        self.e = Env()
        self.e.svc._pass_events = True
        self.addCleanup(self.e.close)

    def q(self, n=1, slot=1, text="데피아즈단 전령 관련 퀘스트에 대해 설명 해줘"):
        self.e.frame("Q", **ASK, text=text, qid=f"{QC}-{n:03d}", slot=str(slot))

    def test_final_answer_slot_report_and_memory(self):
        res = {"ok": True, "lines": [REAL_L1, REAL_L2], "conf": "mid", "src": "로컬 DB", "rq": "연작 순서",
               "report": {"headline": REAL_HEAD, "sections": []}}
        self.e.svc.ask_fn = lambda q, on_event=None, **kw: dict(res, report=dict(res["report"]))
        self.q()
        self.e.settle()
        good(self, slot_text(self.e))
        d = self.e.svc.get_query(f"{QC}-001")
        self.assertNotRegex(json.dumps(d["lines"], ensure_ascii=False), BANNED)
        self.assertEqual(d["headline"], ty.normalize(REAL_HEAD))
        self.assertIn("8단계 연퀘(퀘스트 142는 5단계)", d["headline"])
        self.assertNotRegex(json.dumps(d["report"], ensure_ascii=False), BANNED)
        hist = self.e.svc.history_for(SID)                      # 다음 질문에 들어가는 '이전 답 요약' 재료
        self.assertTrue(hist)
        self.assertNotRegex(json.dumps(hist, ensure_ascii=False), BANNED)
        self.assertIn("연퀘의 5단계", hist[-1]["a"])
        cached = [v for k, v in self.e.cache.data.items() if k.startswith("ask|")]
        self.assertEqual(len(cached), 1)
        self.assertNotRegex(json.dumps(cached[0]["lines"], ensure_ascii=False), BANNED)   # 캐시에도 바뀐 값

    def test_user_quote_is_kept_everywhere(self):
        self.e.svc.ask_fn = lambda q, on_event=None, **kw: {"ok": True, "lines": ["'연작'은 그 말입니다. 연작이 길다"], "conf": "low"}
        self.q(text="'연작' 이라는 말이 뭐야")
        self.e.settle()
        txt = slot_text(self.e)
        self.assertIn("'연작'은 그 말입니다. 연퀘가 길다", txt)

    def test_finalize_itself(self):
        """슬롯 쓰기 전 단계(_finalize)가 직접 바꾼다: 줄 먼저 쓰기, 빠른 답, 자세한 답이 모두 지나는 지점."""
        res = {"ok": True, "lines": [REAL_L1, REAL_L2], "conf": "mid", "src": "", "refs": [], "entities": {}}
        out = self.e.svc._finalize(res, {**cr.validate_query({**ASK, "text": "설명 해줘"})}, None, remote=False)
        good(self, "\n".join(out["lines"]))

    def test_early_lines_path(self):
        def ask_fn(q, on_event=None, on_lines=None, **_kw):
            on_lines([REAL_L1, REAL_L2], "high", "로컬 DB")
            self.early_slot = slot_text(self.e)
            time.sleep(0.05)
            return {"ok": False, "error": "timeout"}          # 줄은 이미 나갔다: 먼저 쓴 답이 최종
        self.e.svc.ask_fn = ask_fn
        self.q()
        self.e.settle()
        good(self, self.early_slot)
        good(self, slot_text(self.e))

    def test_early_then_final_same_text_not_rewritten(self):
        def ask_fn(q, on_event=None, on_lines=None, **_kw):
            on_lines([REAL_L1, REAL_L2], "high", "로컬 DB")
            self.mt = (self.e.store.root / "WowfAskSlot001" / "Data.lua").stat().st_mtime_ns
            time.sleep(0.05)
            return {"ok": True, "lines": [REAL_L1, REAL_L2], "conf": "high", "src": "로컬 DB"}
        self.e.svc.ask_fn = ask_fn
        self.q()
        self.e.settle()
        good(self, slot_text(self.e))
        self.assertEqual((self.e.store.root / "WowfAskSlot001" / "Data.lua").stat().st_mtime_ns, self.mt)

    def test_cache_hit_path_cleans_old_cache_entries(self):
        self.e.svc.ask_fn = lambda q, on_event=None, **kw: {"ok": True, "lines": ["처음 답"], "conf": "mid", "src": "x"}
        self.q(1, 1)
        self.e.settle()
        key = next(k for k in self.e.cache.data if k.startswith("ask|"))
        self.e.cache.data[key]["lines"] = [REAL_L1, REAL_L2]          # 옛 캐시: 낱말이 그대로 든 항목
        self.e.cache.data[key]["report"] = {"headline": REAL_HEAD}
        # 같은 대화에서 이어 묻는 ask 는 대화 이력 때문에 캐시를 쓰지 않는다: 다른 세션으로 같은 질문을 한다
        self.e.frame("Q", sid="OtherSid", seq=1, **ASK, text="데피아즈단 전령 관련 퀘스트에 대해 설명 해줘", qid=f"{QC}-002", slot="49")
        self.e.settle()
        txt = slot_text(self.e, 49)
        self.assertIn("cached = true", txt)
        good(self, txt)
        self.assertEqual(self.e.svc.get_query(f"{QC}-002")["headline"], ty.normalize(REAL_HEAD))

    def test_salvage_path(self):
        calls = []

        def ask_fn(q, on_event=None, tier="deep", evidence=None, **_kw):
            calls.append(tier)
            if tier == "salvage":
                return {"ok": True, "lines": [REAL_L1, REAL_L2], "conf": "high", "src": "x"}
            on_event({"type": "tool_use", "id": "t1", "name": "mcp__wowlocal__local_place", "input": "x"})
            on_event({"type": "tool_result", "id": "t1", "name": "mcp__wowlocal__local_place", "ok": True, "body": "{}"})
            return {"ok": False, "error": "stalled", "stalled": {"tool": "mcp__wowdb__search", "phase": "tool", "waited_s": 22.4}}
        self.e.svc.ask_fn = ask_fn
        self.e.svc.hb_interval = 0.2
        self.q()
        self.e.settle()
        self.assertEqual(calls, ["deep", "salvage"])
        txt = slot_text(self.e)
        self.assertIn("salvaged = true", txt)
        good(self, txt)

    def test_fact_fallback_path_goes_through_finish(self):
        """확인된 사실 폴백은 _finalize 를 거치지 않는다. 슬롯에 쓰기 전 _finish 가 거른다."""
        orig = sv.facts_from_tool_result
        sv.facts_from_tool_result = lambda n, b, c: [{"text": "[연작 순서] 데피아즈단 연작의 5단계입니다 (자료: 로컬 DB)",
                                                       "kind": "quest", "src": "local"}]
        self.addCleanup(setattr, sv, "facts_from_tool_result", orig)

        def ask_fn(q, on_event=None, **_kw):
            on_event({"type": "tool_use", "id": "t1", "name": "mcp__wowlocal__local_quest", "input": "x"})
            on_event({"type": "tool_result", "id": "t1", "name": "mcp__wowlocal__local_quest", "ok": True, "body": "{}"})
            return {"ok": False, "error": "timeout"}
        self.e.svc.ask_fn = ask_fn
        self.q()
        self.e.settle()
        txt = slot_text(self.e)
        self.assertIn(sv.FALLBACK_HEAD, txt)
        self.assertIn("[연퀘 순서] 데피아즈단 연퀘의 5단계입니다", txt)
        self.assertNotRegex(txt, BANNED)

    def test_normalizer_failure_leaves_the_answer_untouched_and_logs_warnings(self):
        """후처리가 예외를 내도 답은 원문 그대로 나가고(_finalize, _finish 가 각각 한 번씩 경고), 서비스는 멈추지 않는다."""
        def boom(res, question=""):
            raise RuntimeError("주입한 오류")
        orig = ty.normalize_res
        ty.normalize_res = boom
        self.addCleanup(setattr, ty, "normalize_res", orig)
        self.e.svc.ask_fn = lambda q, on_event=None, **kw: {"ok": True, "lines": [REAL_L1, REAL_L2], "conf": "mid", "src": "x"}
        self.q()
        self.e.settle()
        txt = slot_text(self.e)
        self.assertIn('status = "ok"', txt)
        self.assertIn("[연작 순서] 시작은", txt)                                    # 원문 그대로
        warns = [x for x in self.e.out if "용어 후처리 실패 (RuntimeError)" in x]
        self.assertGreaterEqual(len(warns), 2)
        self.assertEqual(len(warns), 2)

    def test_finish_cleans_answers_when_finalize_failed_for_the_fast_tier(self):
        """빠른 답의 _finalize 가 예외를 내면 토큰만 지운 원문이 answers 로 들어간다. 최종 기록(_finish)이 answers 도 바꾼다."""
        fast = {"ok": True, "tier": "fast", "lines": ["[연작 순서] 빠른 답, 연작이 5단계"], "conf": "low", "src": "f"}
        deep = {"ok": True, "tier": "deep", "lines": [REAL_L1, REAL_L2], "conf": "mid", "src": "d"}

        def ask_fn(q, on_event=None, tier="deep", proc_holder=None, timeout=None, **_kw):
            if tier == "fast":
                return dict(fast)
            time.sleep(0.8)
            return dict(deep)
        self.e.svc.ask_fn = ask_fn
        self.e.svc.fast_enabled = True
        self.e.svc.fast_timeout, self.e.svc.deep_timeout = 2.0, 3.0
        orig, calls = self.e.svc._finalize, []

        def flaky(res, q, rec, **kw):
            calls.append(1)
            if len(calls) == 1:                      # 먼저 도착하는 빠른 답
                raise RuntimeError("주입한 오류")
            return orig(res, q, rec, **kw)
        self.e.svc._finalize = flaky
        self.q()
        self.e.svc.poll_once()
        self.e.svc.jobs.join()
        fin = slot_text(self.e)
        good(self, fin)
        self.assertIn("빠른 답, 연퀘가 5단계", fin)        # answers[0] 은 _finalize 가 못 바꾼 원문이었다
        self.assertNotRegex(fin, BANNED)

    def test_fast_then_deep_answers(self):
        fast = {"ok": True, "tier": "fast", "lines": ["[연작 순서] 빠른 답, 연작이 5단계"], "conf": "low", "src": "f"}
        deep = {"ok": True, "tier": "deep", "lines": [REAL_L1, REAL_L2], "conf": "mid", "src": "d"}

        def ask_fn(q, on_event=None, tier="deep", proc_holder=None, timeout=None, **_kw):
            if tier == "fast":
                return dict(fast)
            time.sleep(0.8)
            return dict(deep)
        self.e.svc.ask_fn = ask_fn
        self.e.svc.fast_enabled = True
        self.e.svc.fast_timeout, self.e.svc.deep_timeout = 2.0, 3.0
        self.q()
        self.e.svc.poll_once()
        part = wait(lambda: (lambda t: t if 'status = "part"' in t and "빠른 답" in t else None)(slot_text(self.e)))
        self.assertIsNotNone(part)
        self.assertIn("[연퀘 순서] 빠른 답, 연퀘가 5단계", part)             # 빠른 답이 슬롯에 먼저 쓰일 때 이미 바뀌어 있다
        self.assertNotRegex(part, BANNED)
        self.e.svc.jobs.join()
        fin = slot_text(self.e)
        good(self, fin)
        d = self.e.svc.get_query(f"{QC}-001")
        self.assertNotRegex(json.dumps(d["answers"], ensure_ascii=False), BANNED)


class WiringTest(unittest.TestCase):
    """호출 지점이 service.py 에 있는지(변이 시험이 잡는 자리)와 불변 조건."""

    SRC = (HERE / "wask" / "service.py").read_text(encoding="utf-8")

    def test_call_sites_exist(self):
        s = self.SRC
        self.assertIn("import wask.term_yeonque as term_yeonque", s)
        self.assertEqual(s.count("self._term_yeonque("), 3)            # _finalize 1곳, _finish 의 res 와 answers
        self.assertIn("term_yeonque.normalize_res(res, question)", s)

    def test_prompt_modules_untouched_by_this_feature(self):
        for name in ("wask/claude_runner.py", "wask/local_mcp.py"):
            self.assertNotIn("term_yeonque", (HERE / name).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
