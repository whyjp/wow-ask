"""용어 '연퀘' 결정적 후처리(docs/14 40절). 표준 라이브러리만 쓰는 순수 함수 모음.

사용자 결정(2026-12-05): 이어지는 퀘스트 묶음은 '연퀘'로 쓴다. 모델이 안내 꼬리를 받지 못한 질문('설명해 줘')에서는
'연작', '체인 퀘스트' 같은 낱말을 쓴다. 프롬프트와 도구 정의는 접두 캐시 해시 때문에 건드리지 않으므로 서비스가 확정 단계에서 바꾼다.

바꾸는 것(조사는 받침에 맞게 고친다)
- `연작`, `퀘스트 연작`, `퀘스트 체인`(받침 있음): 연작이 -> 연퀘가, 연작은 -> 연퀘는, 연작을 -> 연퀘를, 연작과 -> 연퀘와, 연작으로 -> 연퀘로
- `연작 퀘스트`, `체인 퀘스트`, `체인퀘스트`(받침 없음, 조사는 그대로): 체인 퀘스트는 -> 연퀘는
- 새로 생긴 `연퀘(연퀘)`, `연퀘, 연퀘` 중복은 하나로 줄인다(바꾼 문장에서만).
바꾸지 않는 것: 참조 토큰 `{q:..}`(토큰이 가리키는 이름 포함), 백틱 코드, 주소, 질문 속 따옴표 인용 중 이 낱말이 든 것, 낱말 단독 `체인`(체인 갑옷), `시리즈`.
글자 수는 늘지 않는다(줄 700자, 합계 한도에 영향 없음). 같은 함수를 두 번 적용해도 결과가 같다."""
from __future__ import annotations

import re

# 보호 구간: 참조 토큰(닫히지 않은 토큰 포함), 백틱 코드, 주소
_PROTECT = r"\{[a-z]:[^{}\n]*(?:\}|(?=\n)|\Z)|`[^`\n]*`|https?://[^\s<>\"')\]]+"

# 받침 없는 끝('...퀘스트')은 조사를 그대로 두고, 받침 있는 끝(연작, 퀘스트 연작/체인)은 조사를 교정한다
_JOSA = (r"(?P<j>으로|이다(?![가-힣])|이고(?![가-힣])|이며(?![가-힣])|이지만|이지(?![가-힣])|이라|이란|이나(?![가-힣])|이든|"
         r"이에요|이야(?![가-힣])|이랑|이었|이(?![가-힣])|은|을|과)")   # 이므로, 이자 같은 말은 그대로 둔다(연퀘이므로도 어색하지 않다)
_TERM = re.compile(
    r"(?P<vow>연작[ \t]?퀘스트|체인[ \t]?퀘스트)"
    r"|(?P<cons>퀘스트[ \t]?(?:체인|연작)|연작)(?:" + _JOSA + r")?")
_JOSA_MAP = {"으로": "로", "이다": "다", "이고": "고", "이며": "며", "이지만": "지만", "이지": "지", "이라": "라",
             "이란": "란", "이나": "나", "이든": "든", "이에요": "예요", "이야": "야", "이랑": "랑", "이었": "였",
             "이": "가", "은": "는", "을": "를", "과": "와"}
_AFTER = re.compile("연퀘" + _JOSA)                # 중복을 줄이면 '연작(연퀘)은'이 '연퀘은'이 된다: 연퀘는 받침이 없어 항상 교정해도 안전
_DUP = re.compile(r"연퀘(?:[ \t]*\([ \t]*연퀘[ \t]*\)|[ \t]*[,，、/][ \t]*연퀘)")
_QUICK = re.compile(r"연작|체인")
_QUOTE = re.compile(r"'[^'\n]{1,80}'|\"[^\"\n]{1,80}\"|“[^”\n]{1,80}”|‘[^’\n]{1,80}’|「[^」\n]{1,80}」|『[^』\n]{1,80}』")


def _sub_plain(text: str) -> str:
    def rep(m):
        if m.group("vow"):
            return "연퀘"
        j = m.group("j")
        return "연퀘" + (_JOSA_MAP[j] if j else "")
    out = _TERM.sub(rep, text)
    if out == text:
        return text
    prev = None
    while prev != out:                       # 'A, A, A' 처럼 이어진 중복도 끝까지
        prev = out
        out = _DUP.sub("연퀘", out)
    return _AFTER.sub(lambda m: "연퀘" + _JOSA_MAP[m.group("j")], out)


def normalize(text, keep=()):
    """문자열 속 연작·체인 퀘스트 계열 낱말을 '연퀘'로 바꾼다. 문자열이 아니면 그대로 돌려준다.
    keep: 그대로 둘 문장 조각 목록(예: 질문 속 따옴표 인용, quote_keeps)."""
    if not isinstance(text, str) or not text or not _QUICK.search(text):
        return text
    pats = [_PROTECT] + [re.escape(k) for k in sorted({k for k in keep if isinstance(k, str) and k}, key=len, reverse=True)]
    guard = re.compile("|".join(pats))
    out, pos = [], 0
    for m in guard.finditer(text):
        out.append(_sub_plain(text[pos:m.start()]))
        out.append(m.group(0))
        pos = m.end()
    out.append(_sub_plain(text[pos:]))
    return "".join(out)


def quote_keeps(question) -> tuple:
    """질문에서 이 낱말이 든 따옴표 인용 조각(따옴표 포함)을 모은다. 사용자가 직접 쓴 표현은 답이 그대로 되풀이해도 바꾸지 않는다."""
    if not isinstance(question, str) or not question:
        return ()
    return tuple(m.group(0) for m in _QUOTE.finditer(question) if _sub_plain(m.group(0)) != m.group(0))


def _walk(v, keep):
    if isinstance(v, str):
        return normalize(v, keep)
    if isinstance(v, list):
        return [_walk(x, keep) for x in v]
    if isinstance(v, dict):
        return {k: (x if k == "url" else _walk(x, keep)) for k, x in v.items()}
    return v


def normalize_res(res, question=""):
    """답 결과(dict)에서 사용자에게 보이거나 대화 기억으로 들어가는 모델 작성 문장을 제자리에서 바꾼다: lines, src, rq, noted,
    report(headline·sections·table·caveats), answers[].lines. refs·entities·sources 는 건드리지 않는다(이름은 DB 원본). res 를 돌려준다."""
    if not isinstance(res, dict):
        return res
    keep = quote_keeps(question)
    for k in ("lines", "src", "rq", "noted", "report"):
        if k in res:
            res[k] = _walk(res[k], keep)
    if isinstance(res.get("answers"), list):
        normalize_answers(res["answers"], question)
    return res


def normalize_answers(answers, question=""):
    """누적 답 목록(answers[])의 lines 를 제자리에서 바꾼다."""
    keep = quote_keeps(question)
    for a in answers or []:
        if isinstance(a, dict) and "lines" in a:
            a["lines"] = _walk(a["lines"], keep)
    return answers
