"""'(한국어 이름 미확인)' 병기 정리(autolink.drop_ko_missing, docs/11 15.3).
질의 9JE2HE-001: 도구 결과에는 NPC 한국어 이름이 없어(로컬 DB name_ko NULL) 모델이 문구를 붙였지만, 서비스는 게임이 알려 준 이름 사전으로
ref 의 ko 를 채워 링크가 한국어로 보였다. 개인 정보 없는 줄과 ref 만 픽스처로 쓴다."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wask.autolink as al  # noqa: E402
import wask.service as sv  # noqa: E402
from test_service import BASE_Q, QC, Env, read_slot  # noqa: E402

PAL = {"k": "g", "id": 221471, "src": "local", "n": "Field Captain Palandar", "ko": "야전 지휘관 팔란다르", "lv": 25}
NOKO = {"k": "g", "id": 777, "src": "local", "n": "Nameless Guard"}
QKO = {"k": "q", "id": 81730, "src": "local", "n": "Mission I: Wolf Hunt", "ko": "임무 I: 늑대인간 처치"}
ITM = {"k": "i", "id": 5947, "src": "local", "n": "Defias Schedule", "ko": "데피아즈단의 일정표"}

# 9JE2HE-001 의 답 줄(관련 줄만)과 refs
REC_LINES = [
    "현재 그늘숲에서는 진행 중인 퀘스트를 먼저 끝내고, 그다음 Field Captain Palandar의 그늘숲 임무 연작을 받는 순서가 좋습니다.",
    "· {q:173}: 시작 NPC {g:663}가 현재 위치에서 가장 가깝습니다.",
    "[지금 받을 수 있는 퀘스트] 그늘숲 임무 I~XI 연작을 {g:221471}(한국어 이름 미확인)에게서 받을 수 있습니다.",
    "· 시작 {m:그늘숲@45.4,51.2}이며 시작과 완료 NPC가 같습니다.",
    "· 첫 단계는 {q:81730} 임무 I: 늑대인간 처치입니다.",
]


def res_of(lines, *ents, report=None):
    d = {"ok": True, "lines": list(lines), "refs": [dict(e) for e in ents],
         "entities_used": {f"{e['k']}:{e['id']}": dict(e) for e in ents}}
    if report is not None:
        d["report"] = report
    return d


class DropKoMissingTest(unittest.TestCase):
    def fix(self, line, *ents):
        return al.drop_ko_missing(res_of([line], *ents))["lines"][0]

    def test_token_variants(self):
        want = "{g:221471}에게서 받습니다."
        for tail in ("(한국어 이름 미확인)", " (한국어 이름 미확인)", "（한국어 이름 미확인）", "[한국어 이름 미확인]",
                     "( 한국어  이름 미확인 )", "(한글 이름 미확인)", "［한국어 이름 미확인］"):
            self.assertEqual(self.fix("{g:221471}" + tail + "에게서 받습니다.", PAL), want, tail)

    def test_bare_phrase_only_at_clause_end(self):
        self.assertEqual(self.fix("받는 곳은 {g:221471} 한국어 이름 미확인.", PAL), "받는 곳은 {g:221471}.")
        self.assertEqual(self.fix("받는 곳은 {g:221471} 한국어 이름 미확인, 그늘숲입니다.", PAL), "받는 곳은 {g:221471}, 그늘숲입니다.")
        self.assertEqual(self.fix("받는 곳은 {g:221471} 한국어 이름 미확인", PAL), "받는 곳은 {g:221471}")
        keep = "{g:221471} 한국어 이름 미확인이라 영문으로 씁니다."          # 문장의 일부(조사가 붙음)이면 그대로
        self.assertEqual(self.fix(keep, PAL), keep)

    def test_ref_without_ko_is_kept(self):
        line = "{g:777}(한국어 이름 미확인)에게 가세요."
        self.assertEqual(self.fix(line, NOKO), line)
        self.assertEqual(self.fix(line, NOKO, PAL), line)             # 다른 ref 에 ko 가 있어도 이 ref 는 그대로
        self.assertEqual(self.fix("{g:9}(한국어 이름 미확인)", PAL), "{g:9}(한국어 이름 미확인)")     # refs 에 없는 토큰
        self.assertEqual(self.fix(line, {**NOKO, "ko": ""}), line)

    def test_sentence_positions_and_multiple(self):
        self.assertEqual(self.fix("먼저 {g:221471}(한국어 이름 미확인)를 찾고 {q:81730}(한국어 이름 미확인)를 받으세요.", PAL, QKO),
                         "먼저 {g:221471}를 찾고 {q:81730}를 받으세요.")
        self.assertEqual(self.fix("{g:221471}(한국어 이름 미확인)", PAL), "{g:221471}")
        self.assertEqual(self.fix("{g:777}(한국어 이름 미확인)과 {g:221471}(한국어 이름 미확인)", PAL, NOKO),
                         "{g:777}(한국어 이름 미확인)과 {g:221471}")        # 한 줄에 ko 있는 ref 와 없는 ref
        self.assertEqual(self.fix("{i:5947}(한국어 이름 미확인)", ITM), "{i:5947}")

    def test_plain_english_name_with_known_ko(self):
        self.assertEqual(self.fix("Field Captain Palandar(한국어 이름 미확인)에게서 받습니다.", PAL), "야전 지휘관 팔란다르에게서 받습니다.")
        self.assertEqual(self.fix("field captain palandar (한국어 이름 미확인)", PAL), "야전 지휘관 팔란다르")
        self.assertEqual(self.fix("야전 지휘관 팔란다르(한국어 이름 미확인)에게", PAL), "야전 지휘관 팔란다르에게")   # 토큰이 이름 글자로 바뀐 자리
        self.assertEqual(self.fix("Nameless Guard(한국어 이름 미확인)", NOKO, PAL), "Nameless Guard(한국어 이름 미확인)")   # ko 없음
        self.assertEqual(self.fix("Elder Palandar(한국어 이름 미확인)", PAL), "Elder Palandar(한국어 이름 미확인)")     # 다른 이름(ref 에 없음)
        self.assertEqual(self.fix("SuperField Captain Palandar(한국어 이름 미확인)", PAL),
                         "SuperField Captain Palandar(한국어 이름 미확인)")                                           # 이름 중간부터는 안 맞춘다

    def test_ambiguous_name_is_kept(self):
        a = {"k": "g", "id": 1, "n": "Guard", "ko": "경비병"}
        b = {"k": "q", "id": 2, "n": "Guard", "ko": "경비"}
        line = "Guard(한국어 이름 미확인)"
        self.assertEqual(self.fix(line, a, b), line)                    # 같은 영어 이름에 한국어가 둘
        self.assertEqual(self.fix(line, a, {**b, "ko": "경비병"}), "경비병")

    def test_ko_less_ref_with_same_name_blocks_replacement(self):
        a = {"k": "g", "id": 1, "n": "Guard", "ko": "경비병"}
        b = {"k": "g", "id": 2, "n": "Guard"}                           # 같은 영어 이름, 한국어 없음
        line = "Guard(한국어 이름 미확인)"
        self.assertEqual(self.fix(line, a, b), line)
        self.assertEqual(self.fix(line, a), "경비병")

    def test_partial_longer_english_name_is_not_replaced(self):
        short = {"k": "g", "id": 1, "n": "Captain Palandar", "ko": "팔란다르 대장"}
        long_ = {"k": "g", "id": 2, "n": "Field Captain Palandar", "ko": "야전 지휘관 팔란다르"}
        line = "Field Captain Palandar(한국어 이름 미확인)"
        self.assertEqual(self.fix(line, short), line)                   # 더 긴 이름의 뒷부분이라 맞추지 않는다
        self.assertEqual(self.fix("에게 Field Captain Palandar(한국어 이름 미확인)", short), "에게 Field Captain Palandar(한국어 이름 미확인)")
        self.assertEqual(self.fix(line, short, long_), "야전 지휘관 팔란다르")  # 긴 이름이 refs 에 있으면 긴 이름이 이긴다
        self.assertEqual(self.fix(line, long_, short), "야전 지휘관 팔란다르")
        self.assertEqual(self.fix("Captain Palandar(한국어 이름 미확인)", short, long_), "팔란다르 대장")
        self.assertEqual(self.fix("받는 곳: Captain Palandar(한국어 이름 미확인)", short), "받는 곳: 팔란다르 대장")  # 앞이 한글·문장 부호면 적용
        self.assertEqual(self.fix("(Captain Palandar(한국어 이름 미확인)", short), "(팔란다르 대장")

    def test_latin_word_before_boundaries(self):
        e = {"k": "g", "id": 1, "n": "Hogger", "ko": "호거"}
        miss = "(한국어 이름 미확인)"
        nl, tab = chr(10), chr(9)
        self.assertEqual(self.fix("Hogger" + miss, e), "호거")                           # 줄 맨 앞
        self.assertEqual(self.fix("가 Hogger" + miss, e), "가 호거")                     # 앞이 한글
        self.assertEqual(self.fix("a Hogger" + miss, e), "a Hogger" + miss)             # 앞이 영문 단어(공백 하나)
        self.assertEqual(self.fix("a" + tab + " " + tab + "Hogger" + miss, e), "a" + tab + " " + tab + "Hogger" + miss)  # 탭·공백 여러 개
        self.assertEqual(self.fix("7 Hogger" + miss, e), "7 Hogger" + miss)             # 앞이 숫자
        self.assertEqual(self.fix("x." + " Hogger" + miss, e), "x. 호거")               # 앞이 문장 부호
        self.assertEqual(self.fix("a" + nl + "Hogger" + miss, e), "a" + nl + "호거")      # 개행은 건너뛰지 않는다
        self.assertEqual(self.fix("a " + nl + " Hogger" + miss, e), "a " + nl + " 호거")

    def test_many_matches_run_in_linear_time(self):
        import time
        e = {"k": "g", "id": 1, "n": "Hogger", "ko": "호거"}
        for unit in ("Hogger(한국어 이름 미확인) ", "x" * 20 + " Hogger(한국어 이름 미확인)"):
            line = unit * 3000
            t0 = time.perf_counter()
            self.fix(line, e)
            self.assertLess(time.perf_counter() - t0, 0.5, unit[:12])           # 슬라이스 복사 방식은 1.6~4.4초

    def test_unicode_casefold_mismatch_does_not_raise(self):
        e = {"k": "g", "id": 1, "n": "Sentinel", "ko": "파수꾼"}
        line = "ſentinel(한국어 이름 미확인)"                              # lower() 가 'sentinel' 이 아닌 문자
        self.assertEqual(self.fix(line, e), line)

    def test_newline_is_not_crossed(self):
        nl, tab = chr(10), chr(9)
        s = "{g:221471}" + nl + "한국어 이름 미확인"
        self.assertEqual(self.fix(s, PAL), s)
        s2 = "{g:221471}" + nl + "(한국어 이름 미확인)"
        self.assertEqual(self.fix(s2, PAL), s2)
        self.assertEqual(self.fix("{g:221471}" + tab + "(한국어 이름 미확인)에게", PAL), "{g:221471}에게")

    def test_unrelated_text_untouched(self):
        for s in ("이름이 없으면 '(한국어 이름 미확인)'이라고 표시합니다.",           # 설명 속 인용(앞에 토큰도 이름도 없다)
                  "`{g:221471}` 코드 `(한국어 이름 미확인)`",                      # 토큰과 문구 사이에 코드 구분자
                  "{g:221471}에게 가세요. (한국어 이름 미확인)",                   # 토큰 바로 뒤가 아님
                  "{m:그늘숲@45.4,51.2}(한국어 이름 미확인)",
                  "{g:221471}(영문 이름만 있음)"):
            self.assertEqual(self.fix(s, PAL), s)
        self.assertEqual(self.fix("{g:221471}\\(한국어 이름 미확인\\)", PAL), "{g:221471}\\(한국어 이름 미확인\\)")   # 이스케이프된 괄호

    def test_tokens_and_other_chars_preserved(self):
        s = "· {q:81730}(한국어 이름 미확인): {g:221471}(한국어 이름 미확인)|{m:그늘숲@45.4,51.2} 100% (45.4, 51.2) \\n"
        self.assertEqual(self.fix(s, PAL, QKO), "· {q:81730}: {g:221471}|{m:그늘숲@45.4,51.2} 100% (45.4, 51.2) \\n")

    def test_report_strings(self):
        rep = {"title": "t", "headline": "{g:221471}(한국어 이름 미확인)가 시작", "sections": [
            {"heading": "받기", "items": ["{g:221471}(한국어 이름 미확인)에게서", "{g:777}(한국어 이름 미확인)"]}],
            "caveats": ["Field Captain Palandar(한국어 이름 미확인)"]}
        out = al.drop_ko_missing(res_of(["x"], PAL, NOKO, report=rep))["report"]
        self.assertEqual(out["headline"], "{g:221471}가 시작")
        self.assertEqual(out["sections"][0]["items"], ["{g:221471}에게서", "{g:777}(한국어 이름 미확인)"])
        self.assertEqual(out["caveats"], ["야전 지휘관 팔란다르"])
        self.assertEqual(rep["headline"], "{g:221471}(한국어 이름 미확인)가 시작")      # 입력 report 객체는 바꾸지 않는다

    def test_noop_cases(self):
        self.assertEqual(al.drop_ko_missing({"ok": True, "lines": ["{g:1}(한국어 이름 미확인)"]})["lines"],
                         ["{g:1}(한국어 이름 미확인)"])
        self.assertEqual(al.drop_ko_missing({"ok": True})["ok"], True)
        r = res_of(["평범한 줄입니다."], PAL)
        self.assertEqual(al.drop_ko_missing(r)["lines"], ["평범한 줄입니다."])
        self.assertEqual(al.drop_ko_missing(res_of(["{g:221471}(한국어 이름 미확인)"], PAL))["refs"], [PAL])   # refs 는 그대로


class Replay9JE2HETest(unittest.TestCase):
    def test_record_replay(self):
        out = al.drop_ko_missing(res_of(REC_LINES, PAL, {"k": "g", "id": 663, "ko": "칼로"}, {"k": "q", "id": 173, "ko": "숲 속의 늑대인간"}, QKO))
        self.assertEqual(out["lines"][2], "[지금 받을 수 있는 퀘스트] 그늘숲 임무 I~XI 연작을 {g:221471}에게서 받을 수 있습니다.")
        self.assertEqual([x for i, x in enumerate(out["lines"]) if i != 2], [x for i, x in enumerate(REC_LINES) if i != 2])
        self.assertFalse(any("미확인" in x for x in out["lines"]))

    def test_through_service_finalize(self):
        """모델이 본 도구 결과에는 한국어 이름이 없다(entities 에 n 만). 서비스가 이름 사전으로 ko 를 채운 뒤 문구가 사라진다."""
        e = Env()
        try:
            e.svc.names = sv.NamesKo(None)
            e.svc.names.update({"g:221471": "야전 지휘관 팔란다르"})
            ents = {"g:221471": {"k": "g", "id": 221471, "n": "Field Captain Palandar"},
                    "g:777": {"k": "g", "id": 777, "n": "Nameless Guard"}}
            lines = ["연퀘를 {g:221471}(한국어 이름 미확인)에게서 받습니다.", "{g:777}(한국어 이름 미확인)도 있습니다."]
            res = {"ok": True, "conf": "mid", "lines": list(lines), "entities": json.loads(json.dumps(ents)),
                   "report": {"title": "t", "headline": "h", "sections": [
                       {"heading": "받기", "items": ["{g:221471}(한국어 이름 미확인)에게서"]}]}}
            q = {**BASE_Q, "level": 28, "locale": "koKR", "meta": {}}
            out = e.svc._finalize(json.loads(json.dumps(res)), q, None, remote=False)
            self.assertEqual(out["lines"], ["연퀘를 {g:221471}에게서 받습니다.", "{g:777}(한국어 이름 미확인)도 있습니다."])
            self.assertEqual({r["id"]: r.get("ko") for r in out["refs"]}, {221471: "야전 지휘관 팔란다르", 777: None})
            self.assertEqual(out["report"]["sections"][0]["items"], ["{g:221471}에게서"])
            # 이름 사전에 없으면(ko 없음) 문구를 둔다
            e.svc.names = sv.NamesKo(None)
            out2 = e.svc._finalize(json.loads(json.dumps(res)), q, None, remote=False)
            self.assertEqual(out2["lines"][0], "연퀘를 {g:221471}(한국어 이름 미확인)에게서 받습니다.")
            # enUS 는 ko 를 싣지 않으므로 손대지 않는다
            en = e.svc._finalize(json.loads(json.dumps(res)), {**q, "locale": "enUS"}, None, remote=False)
            self.assertEqual(en["lines"][0], "연퀘를 {g:221471}(한국어 이름 미확인)에게서 받습니다.")
        finally:
            e.close()

    def test_enus_with_ko_in_tool_entities_is_unchanged(self):
        """enUS 는 strip_ko 로 ko 가 없다: 도구 entities 에 ko 가 있어도 문구를 지우면 안 된다(koKR 가드 시험)."""
        e = Env()
        try:
            e.svc.names = sv.NamesKo(None)
            ents = {"g:221471": dict(PAL)}
            res = {"ok": True, "conf": "mid", "lines": ["{g:221471}(한국어 이름 미확인)에게서 받습니다."],
                   "entities": ents}
            en = e.svc._finalize(json.loads(json.dumps(res)), {**BASE_Q, "level": 28, "locale": "enUS", "meta": {}},
                                 None, remote=False)
            self.assertEqual(en["lines"], ["{g:221471}(한국어 이름 미확인)에게서 받습니다."])
            self.assertTrue(all("ko" not in r for r in en["refs"]))
            ko = e.svc._finalize(json.loads(json.dumps(res)), {**BASE_Q, "level": 28, "locale": "koKR", "meta": {}},
                                 None, remote=False)
            self.assertEqual(ko["lines"], ["{g:221471}에게서 받습니다."])
        finally:
            e.close()

    def test_failure_in_postprocess_keeps_answer(self):
        e = Env()
        try:
            e.svc.names = sv.NamesKo(None)
            e.svc.names.update({"g:221471": "야전 지휘관 팔란다르"})
            res = {"ok": True, "conf": "mid", "lines": ["{g:221471}(한국어 이름 미확인)에게서 받습니다."],
                   "entities": {"g:221471": {"k": "g", "id": 221471, "n": "Field Captain Palandar"}}}
            orig = sv.autolink.drop_ko_missing

            def boom(r):
                raise ValueError("x")
            sv.autolink.drop_ko_missing = boom
            try:
                out = e.svc._finalize(json.loads(json.dumps(res)), {**BASE_Q, "level": 28, "locale": "koKR", "meta": {}},
                                      None, remote=False)
            finally:
                sv.autolink.drop_ko_missing = orig
            self.assertEqual(out["lines"], ["{g:221471}(한국어 이름 미확인)에게서 받습니다."])     # 토큰과 refs 유지
            self.assertEqual([r["id"] for r in out["refs"]], [221471])
            self.assertTrue(any("정리 실패" in x for x in e.out))
        finally:
            e.close()

    def test_cache_hit_path(self):
        """첫 질의에는 이름 사전이 비어 문구가 남고, 그 뒤 게임이 이름을 알려 주면 캐시 적중 때 문구가 지워진다."""
        e = Env()
        try:
            calls = []

            def ask_fn(q, on_event=None, tier="deep", proc_holder=None, timeout=None, **_):
                calls.append(1)
                return {"ok": True, "tier": tier, "conf": "mid", "src": "fake",
                        "lines": ["연퀘를 {g:221471}(한국어 이름 미확인)에게서 받습니다."],
                        "entities": {"g:221471": {"k": "g", "id": 221471, "n": "Field Captain Palandar"}}}
            e.svc.ask_fn = ask_fn
            e.svc.names = sv.NamesKo(None)
            e.frame("HELLO", build="71139", slots="64", ver="1")
            e.pump()
            e.frame("Q", **BASE_Q, qid=f"{QC}-001", slot="1")
            e.pump()
            e.settle()
            self.assertEqual(len(calls), 1)
            self.assertIn("(한국어 이름 미확인)", read_slot(e.store.root, 12))
            e.svc.names.update({"g:221471": "야전 지휘관 팔란다르"})
            e.frame("Q", **BASE_Q, qid=f"{QC}-002", slot="13")
            e.settle()
            self.assertEqual(len(calls), 1)                              # 캐시 적중
            txt = read_slot(e.store.root, 24)
            self.assertIn("cached = true", txt)
            self.assertIn("연퀘를 {g:221471}에게서 받습니다.", txt)
            self.assertNotIn("미확인", txt)
        finally:
            e.close()


if __name__ == "__main__":
    unittest.main()
