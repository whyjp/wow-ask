"""같은 목표의 택일(exclusive_to) 퀘스트 판정. 표준 라이브러리만.

build.py(애드온 데이터 q[id][8])와 백엔드(tools/wowf_ask/localdb.py, refs 의 alt 필드)가 같은 판정을 쓰도록 한 곳에 둔다.
백엔드는 build.py 를 가져오지 않고(무거운 의존) 이 파일만 경로로 읽는다.
"""
from __future__ import annotations

import json
import re

GOAL_MIN_LEN = 20      # 목표 문장(글자·숫자만 남긴 길이) 하한: 'Speak to Dendrite.' 같은 짧은 문구는 목표로 보지 않는다
GOAL_MAX_SHARE = 2     # 같은 목표 문장을 가진 퀘스트 수 상한(전체 퀘스트 기준): 흔한 문구는 같은 목표의 증거가 못 된다


def _goal_key(text) -> str | None:
    """목표 문장 비교용: JSON 배열이면 이어 붙이고, 글자와 숫자만 남겨 대소문자를 무시한다."""
    if not text:
        return None
    try:
        v = json.loads(text)
        text = "".join(x for x in v if isinstance(x, str)) if isinstance(v, list) else text
    except ValueError:
        pass
    k = re.sub(r"[\W_]+", "", text).casefold()
    return k or None


def same_goal_exclusive(con) -> dict[int, list[int]]:
    """택일(exclusive_to) 퀘스트 중 같은 목표인 쌍만 {id: [상대 id...]}. 애드온 링크 버튼이 로그에 있는 쪽 퀘스트의 진행을 대신
    보여 주는 데 쓴다. 같은 목표 = (가) 충분히 구체적인 목표 문장이 같다(길이 GOAL_MIN_LEN 이상이고 그 문장을 가진 퀘스트가
    GOAL_MAX_SHARE 개 이하) 또는 (나) 이름·완료 NPC/오브젝트·한국어 목표 문장이 모두 같다(길이·공유 수 제한 없음). 이름만 같은 종족·직업 변형(대지의 부름 1516/1519/92466)과
    목표가 다른 택일(994 무력 탈출 / 995 은밀한 탈출)은 뺀다."""
    allq = {r[0]: r[1:] for r in con.execute(
        "SELECT id, name_ko, name_en, objectives_ko, objectives_en, ender_kind, ender_id FROM quests")}
    share: dict[tuple[int, str], int] = {}
    keys: dict[int, list[tuple[int, str]]] = {}
    for qid, r in allq.items():
        ks = []
        for col in (2, 3):
            k = _goal_key(r[col])
            if k and len(k) >= GOAL_MIN_LEN:
                ks.append((col, k))
                share[(col, k)] = share.get((col, k), 0) + 1
        keys[qid] = ks

    def same(a, b) -> bool:
        if any(share[k] <= GOAL_MAX_SHARE and k in set(keys[b]) for k in keys[a]):
            return True
        na, nb = allq[a], allq[b]
        named = (na[0] and na[0] == nb[0]) or (na[1] and nb[1] and na[1].casefold() == nb[1].casefold())
        ko = _goal_key(na[2])
        return bool(named and na[5] and (na[4], na[5]) == (nb[4], nb[5]) and ko and ko == _goal_key(nb[2]))

    out = {}
    for a, ex in con.execute("SELECT id, exclusive_to FROM quests WHERE exclusive_to NOT IN ('[]','')"):
        ids = sorted(b for b in json.loads(ex) if b in allq and same(a, b))
        if ids:
            out[a] = ids
    return out
