"""스레드 메모리 정책: 이전 턴의 해석이 새 질문의 해석을 굳히지 않게 한다(확증편향 완화). 표준 라이브러리만 쓴다. 순수 함수, 모델 호출 없음.

`view(thread, question)` → (프롬프트에 쓸 스레드 | None, {"mode", "reason"}). 입력 thread 는 바꾸지 않는다.
이 함수는 사용자 프롬프트(질문 앞 맥락 블록)만 바꾼다. 시스템 프롬프트와 도구 정의(접두 캐시 범위)는 건드리지 않는다.

모드(위에서 아래 순서로 판정)
- requery: 새 질문이 최근 두 턴 중 하나와 거의 같다(고쳐 다시 물음 = 이전 답에 대한 불만 신호). 그 이전 질문만 남기고 이전 답·언급된 대상·요지·미해결은
  숨긴다. 블록에 '다시 물었다' 한 줄을 넣어 이전 답의 해석과 결론을 이어받지 않고 처음부터 다시 검토하게 한다.
- keep: 이어 묻는 질문(지시어·접속어·아주 짧은 질문). 맥락을 그대로 쓴다. 단 이전 답의 '~으로 보고 답합니다' 같은 해석 가정 문장은 걷어낸다.
- fresh: 이어 묻는 표지가 없고 (a) 새 질문에 능력치 낱말(지능 등)이 있는데 이전 답이 그 낱말을 쓰지 않았거나(이전 답은 다른 영역) (b) 이전 대화와
  공통 낱말이 하나도 없다. 맥락 블록을 모두 뺀다.
- 그 밖(이어 묻는 표지는 없지만 이전 대화와 낱말을 공유)은 keep.
`rq`(모델이 쓴 해석 질문)는 스레드에 저장만 되고 프롬프트에 넣지 않는다(thread_blocks 가 출력하지 않는다). 시험이 고정한다.
"""
from __future__ import annotations

import copy
import difflib
import re

import wask.stat_effects as stat_effects

REQUERY_RATIO = 0.8          # 새 질문과 이전 질문(공백·구두점 뺌, 능력치 오타 보정)의 유사도가 이 이상이면 재질문. 틀만 같은 다른 질문(0.67~0.75)은 제외
REQUERY_LOOKBACK = 2         # 최근 몇 턴과 비교하나
MIN_INDEPENDENT_CHARS = 8    # 이보다 짧은 질문은 이어 묻는 것으로 본다('산산조각은?')
REQUERY_NOTE = ("사용자가 같은 질문을 고쳐 다시 물었다(이전 답이 마음에 들지 않았다는 신호). 이전 답과 그 해석은 숨겼으니 이어받지 말고 "
                "이번 질문 원문의 낱말(능력치, 아이템, 퀘스트 이름 등)을 그대로 읽어 처음부터 다시 검토한다.")

# 이어 묻는 표지: 지시어, 접속어, 이전 답을 가리키는 말
_FOLLOW = re.compile(r"거기|그곳|저기|그 ?(?:마을|도시|지역|던전|곳|퀘스트|퀘|임무|NPC|사람|상인|조련사|교관|아이템|템|장비|기술|주문|스킬|특성|직업)|걔"
                     r"|그거|그것|그건|그게|그럼|그러면|그래서|그리고|그 ?다음|아까|방금|위에서|앞서|이전|이거|이건|이게|아니 ?그|근데|그런데|또 ?(?:다른|하나)|다른 ?건")
# 이전 답이 밝힌 해석 가정 문장: '질문의 지능은 특성으로 보고 답합니다.', '당신이 마법사라고 가정하고 답합니다.'. 수치·좌표·결과를 말하는 '~로 추정됩니다'는 가정 문장이 아니다
_ASSUME = re.compile(r"(?:(?:으)?로|(?:이)?라고) ?(?:보고|읽고|(?:가정|해석|이해|간주|추정)(?:하고|해서|해|하여)) ?"
                     r"(?:답변?|설명|안내|말씀)(?:합니다|드립니다|드리겠습니다|하겠습니다|드려요|해요|할게요)")
_SENT = re.compile(r"(?<=[.!?。])\s+")
_WORD = re.compile(r"[가-힣]{2,}|[A-Za-z]{3,}")
_TAIL = re.compile(r"(?:에서|으로|에게|한테|이랑|까지|부터|보다|이나|이란|이다|입니다|인가요|나요|는데|은데|하는|되는|하면|해야|에는|에도|이|가|은|는|을|를|의|에|도|로|과|와|만|랑)$")
_STOP = {"어떤", "어떻게", "얼마", "무엇", "무슨", "알려", "알려줘", "알려주세요", "있나요", "인가요", "차이", "영향", "효과", "질문", "대한", "관련", "그리고",
         "지금", "현재", "이번", "다음", "정도", "좋아", "좋은", "해줘", "해주세요", "궁금", "싶어", "싶은", "참고", "방법", "어디서", "어디에", "어디"}


def _squash(s: str) -> str:
    return re.sub(r"[\s?!.,~\-+()\[\]<>'\"]+", "", stat_effects.normalize_typo(s)).casefold()


def _stems(text: str) -> set[str]:
    out = set()
    for w in _WORD.findall(stat_effects.normalize_typo(text)):
        w = _TAIL.sub("", w) if len(w) > 2 else w
        w = w.casefold()
        if len(w) >= 2 and w not in _STOP:
            out.add(w)
    return out


def _shares_word(a: set[str], b: set[str]) -> bool:
    for x in a:
        for y in b:
            if x == y or (min(len(x), len(y)) >= 3 and (x in y or y in x)):
                return True
    return False


def is_followup(question: str) -> bool:
    q = str(question or "")
    return bool(_FOLLOW.search(q)) or len(_squash(q)) < MIN_INDEPENDENT_CHARS


def strip_assumptions(answer: str) -> str:
    """이전 답에서 해석 가정을 밝힌 문장을 뺀다(다음 턴이 그 가정을 사실처럼 물려받지 않게). 남는 문장이 없으면 원문 그대로."""
    parts = _SENT.split(str(answer or ""))
    kept = [p for p in parts if not _ASSUME.search(p)]
    return " ".join(kept) if kept else str(answer or "")


def _same_question(a: str, b: str) -> bool:
    sa, sb = _squash(a), _squash(b)
    return bool(sa and sb) and difflib.SequenceMatcher(None, sa, sb).ratio() >= REQUERY_RATIO


def view(thread: dict | None, question: str) -> tuple[dict | None, dict]:
    if not thread:
        return None, {"mode": "none"}
    q = str(question or "")
    turns = [t for t in thread.get("turns") or [] if isinstance(t, dict)]
    for t in reversed(turns[-REQUERY_LOOKBACK:]):
        if _same_question(q, t.get("q", "")):
            out = {"turns": [{"q": t["q"], "a": "", "requery": 1}], "requery_note": REQUERY_NOTE}
            return out, {"mode": "requery", "reason": "새 질문이 이전 질문과 거의 같다"}
    kept = copy.deepcopy(thread)
    for t in kept.get("turns") or []:
        if isinstance(t, dict) and t.get("a"):
            t["a"] = strip_assumptions(t["a"])
    info = {"mode": "keep", "reason": "이어 묻는 질문"}
    if is_followup(q):
        return kept, info
    st = stat_effects.find_stat(q)
    answers = " ".join(str(t.get("a", "")) for t in turns)
    if st and st[0] not in answers:
        return None, {"mode": "fresh", "reason": f"새 질문의 능력치 낱말 '{st[0]}'을 이전 답이 쓰지 않았다(다른 영역으로 풀린 답)"}
    prior = set()
    for t in turns:
        prior |= _stems(t.get("q", "")) | _stems(t.get("a", ""))
    for e in (thread.get("entities") or {}).values() if isinstance(thread.get("entities"), dict) else thread.get("entities") or []:
        if isinstance(e, dict):
            prior |= _stems(e.get("n", ""))
    if prior and not _shares_word(_stems(q), prior):
        return None, {"mode": "fresh", "reason": "이전 대화와 겹치는 낱말이 없는 독립 질문"}
    info["reason"] = "이전 대화와 낱말을 공유"
    return kept, info
