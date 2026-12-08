"""질문 범주 분류와 범주별 하네스. 표준 라이브러리만 쓴다.

질문-답변은 보통 범주별로 오간다. 질문이 어느 범주인지 분류하고(`classify`), 범주가 둘 이상이면 연관성을 보고 한 번에 답할지 쪼갤지 계획한다(`plan_for`).
범주마다 프롬프트 모듈(하네스)을 따로 관리하고(`HARNESS`), 해당 범주의 모듈만 깊은 답 프롬프트에 붙인다(`harness_for`).

- 분류는 키워드 점수로 한다(모델 호출 없음, 수 ms). 질문 전체와 절(문장, 접속어 단위)마다 분류한다.
- 연관성은 두 범주가 `RELATED` 에 있거나 두 절이 같은 낱말(고유명사 후보)을 공유하면 있다고 본다. 연관 없는 절 묶음이 둘 이상이면 `split`,
  아니면 `single`(합쳐 답한다). 지금은 계획과 범주별 하네스까지 쓰고, `split` 을 실제로 나눠 돌리는 것은 `Plan.groups` 를 보고 서비스가 정한다.
- 프리셋(hunt, growth)은 범주 묶음이 정해져 있다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import wask.stat_effects as stat_effects

CATEGORIES = ("quest", "growth", "gear", "location", "profession", "reputation", "situation")
LABEL = {"quest": "퀘스트", "growth": "성장(기술, 특성, 레벨업)", "gear": "장비와 아이템", "location": "위치와 지역(사냥터, 던전, 길찾기)",
         "profession": "전문기술과 제작", "reputation": "평판과 진영", "situation": "상황(다음 목표, 레벨업 동선)", "general": "일반"}
SHORT = {"quest": "퀘스트", "growth": "성장", "gear": "장비", "location": "위치", "profession": "전문기술", "reputation": "평판",
         "situation": "상황", "general": "일반"}

# 던전 보스·몬스터가 쓰는 기술 질문(플레이어 직업 기술이 아님). 위치 범주(던전 하네스)로 보내고 직업 기술 사전 조회는 하지 않는다.
# 몬스터 쪽이 분명한 문장만 남긴다: 직업명이나 플레이어 조언 신호('추천', '로테이션', '순서', '좋아', '뭐 써')가 한 문장에 있으면 제외하고,
# '능력치'는 기술이 아니다. 문장 전체를 한 번에 보는 패턴이라 이 조각을 키워드 목록에 그대로 넣어도 같은 판정이 된다.
_MONSTER_SPELL_PLAYER = (
    r"전사|사냥꾼|냥꾼|도적|사제|주술사|주술|마법사|법사|흑마법사|흑마|드루이드|드루|성기사|성기|죽음의 ?기사|죽기|탱커|딜러|힐러|내 ?직업"
    r"|추천|로테이션|로테|순서|우선 ?순위|좋아|좋은|좋을|좋나|뭐 ?(?:써|쓰|쓸|찍)|배워|배울|특성|빌드|찍")
MONSTER_SPELL = (r"(?s)\A(?!.*(?:" + _MONSTER_SPELL_PLAYER + r")).*?"
                 r"(보스|막보스|막넴|몬스터|몹|정예|쫄)(들)?(의|이|가|은|는)? ?(어떤|무슨|뭔)? ?(쓰는|쓰|쓸|사용하는|사용)? ?(기술|스킬|주문|스펠|능력(?!치)|패턴)")
MONSTER_SPELL_RE = re.compile(MONSTER_SPELL)

# 범주별 키워드(정규식 조각). 길고 구체적인 낱말일수록 점수가 높다. 한국어 조사는 붙어 있어도 되도록 접두 일치로 쓴다.
_KEYS: dict[str, list[tuple[str, int]]] = {
    "quest": [("퀘스트|퀘", 3), ("선행|후속|연계|체인|연퀘", 3), ("받을 수|받는|받아|보상|완료|수락|포기", 1), ("의뢰|임무", 2), ("현상 ?수배", 2),
              ("일일|반복", 1)],
    "growth": [("특성|트리|포인트", 3), ("(?<!전문)(?<!전문 )(?<!대장)(?<!응급)(?<!연금)(?<!재봉)(?<!채광)(?<!요리)(?<!낚시)(?<!가죽)(?<!약초)기술|주문|스킬|랭크|배우|배워|배울|습득", 2),
               ("레벨업|렙업|다음 레벨|성장|키우|육성", 2), ("몇 레벨|레벨에|레벨이", 1), ("몇 ?(렙|레벨)부터", 2), ("직업|전문화|딜|탱|힐", 1),
               # 상황 질문(다음에 뭘 할지)과 역할·직업 선택은 성장 쪽 근거(기술, 특성, 레벨대 목표)로 답한다
               ("다음 목표|처음에 뭐부터|지금부터 뭐|뭘 해야|뭐 해둬야|이제 뭐|부캐 키|어떤 (힐|기술|주문|스킬)|직업 선택|뭐 키울|딜러|탱커|힐러|약하", 2)],
    "gear": [("장비|무기|방어구|갑옷|투구|장화|장갑|목걸이|반지|망토", 3), ("아이템|템|드랍|드롭|가방|보석|마부|인챈|세트", 2), ("경매|상인", 1),
             ("물약|비약|영약|음식|고리|허리띠|지팡이|귀속", 2)],
    "location": [("어디|위치|좌표|지도|가는 ?길|찾아가|동선", 3), ("사냥터|던전|지하감옥|입구|공격대|지역|마을|도시|항구|(?<![가-힣])배(?![가-힣])|비행", 2), ("근처|주변|동쪽|서쪽|남쪽|북쪽", 1),
                 # 이동 질문('저습지 가려면 최단거리는?', '가장 가까운 그리폰'): 위치 낱말이 없어 범주가 비던 문장
                 # '가려면' 단독은 '마법사로 가려면 특성', '길드 가려면' 같은 비위치 문장에도 있어 약하게(1)만 센다. 위치 낱말과 함께일 때만 범주가 된다
                 ("최단 ?거리|가장 가까운|제일 가까운", 2), ("가려면", 1),
                 # 던전·레이드 질문: 적정 레벨, 입장, 보스, 정예, 혼자 돌기
                 ("적정 ?레벨|몇 ?(렙|레벨)부터 (가|들어|입장|돌)|들어갈|못 ?들어|입장|막보스|막넴|혼자 (가|돌|잡을)|혼자서 (가|돌|잡을)|돌아도|돌 만", 2),
                 ("보스|정예|레이드|공대|공략", 1), (MONSTER_SPELL, 3),
                 # 지역 적합 질문('강물터 가도 될까'): 지명만 있고 위치 낱말이 없어 범주가 비던 문장
                 ("(?<!들어)가도 ?(될|돼|되)|갈 ?만|가볼 ?만", 2)],
    "profession": [("전문 ?기술|제작|채광|약초|가죽|재봉|대장|연금|요리|낚시|응급|분해|광석", 3), ("레시피|도안|재료", 2)],
    "reputation": [("평판|호감|우호|존경|숭배|진영 ?보상", 3), ("명성", 2), ("알방|확고|처치 ?관여", 2)],
    # 상황 모호형: 지역이나 대상 없이 "지금 뭐 해야 함", "어디서 렙업", "다 했는데 다음은"처럼 상태를 읽고 동선을 짜야 하는 질문
    "situation": [("뭐 ?해야|뭘 ?해야|뭐 ?하지|뭐 ?함|뭐 ?하냐|뭐 ?하면|할 ?게 없|할 ?거 없|이제 뭐|다음 ?목표|뭐부터", 3),
                  ("렙업|레벨업|동선|어디 ?가서|어디로 가|다음 ?어디|어디서 (?:렙|레벨|올리|올려)", 3), (r"다 했(?:는데|어)|다 끝냈|거의 끝|다 밀었|돌아(?:와|올|가)|돌면|돌고|소진|\d+ ?(?:렙|레벨)(?:인데|인|이면)", 2)],
}
_KEY_RE = {c: [(re.compile(p), w) for p, w in lst] for c, lst in _KEYS.items()}

# 질문이 요구하는 도구 의도(키워드, 모델 호출 없음). 사전 조회가 이름 없이도 무엇을 먼저 부를지 정하는 데 쓴다.
# 순서가 우선순위다. 도구 정의와 허용 목록은 의도와 무관하게 고정이고, 의도는 사전 조회 계획과 안내 문구만 바꾼다.
_INTENT_KEYS: list[tuple[str, str]] = [
    ("talent", r"특성|트리|포인트|빌드"),                 # '찍' 단독은 "50 찍었고", "확고 찍으려는데" 같은 오탐이 많다
    ("rank", r"랭크|몇 ?랭|업글|상위 기술"),
    ("spell_stats", r"쿨다운|쿨타임|재사용|시전 ?시간|사거리|지속 ?시간|마나|피해량|회복량"),
    ("ability_list", r"(어떤|무슨|뭐|뭘).{0,8}(힐|기술|주문|스킬|딜기)|(기술|주문|스킬|딜기).{0,6}(뭐|뭘|목록|정리|종류)|배울 ?수|배울 ?것|새로 ?배우|습득"),
    ("quest_gate", r"선행|받을 ?수|연퀘|체인|이어지|다음 퀘"),
    ("dungeon", r"던전|레이드|공대|보스|막보스|막넴|정예|적정 ?레벨|몇 ?렙부터|몇 ?레벨부터|입구"),
    ("place", r"어디|위치|좌표|가는 ?길|찾아가"),
    ("recipe", r"제작|레시피|도안|재료|올리는 ?법|올려"),
    ("vendor_drop", r"어디서 (팔|사|떨어|드랍|드롭)|드랍|드롭|판매|파는"),
    ("compare", r"클래식|판본|패치|핫픽스|달라|바뀌|뭐 달라"),
    ("slang", r"무슨 ?말|뭔 ?뜻|무슨 ?뜻|뜻이"),
]
_INTENT_RE = [(n, re.compile(p)) for n, p in _INTENT_KEYS]


def tool_intents(text: str) -> list[str]:
    """질문에 나타난 도구 의도들(우선순위 순서). 없으면 빈 목록. '지능 1포인트'의 '포인트'는 특성 포인트(talent)가 아니다."""
    s = stat_effects.strip_stat_points(text)
    return [n for n, rx in _INTENT_RE if rx.search(s)]


# 범주 사이 연관성(순서 없음). 연관된 범주는 한 답에서 서로 근거가 되므로 쪼개지 않고 합쳐 답한다.
RELATED = {frozenset(p) for p in (
    ("quest", "location"),        # 퀘스트를 어디서 받고 어디서 하는가
    ("quest", "gear"),            # 퀘스트 보상 아이템
    ("quest", "reputation"),      # 평판을 주는 퀘스트
    ("gear", "profession"),       # 제작과 재료
    ("gear", "location"),         # 드롭과 상인 위치
    ("location", "profession"),   # 채집 위치
    ("location", "reputation"),   # 평판 진영의 위치
    ("situation", "quest"),       # 다음 목표 = 지금 할 수 있는 퀘스트
    ("situation", "location"),    # 레벨업 동선 = 갈 지역
    ("situation", "growth"),      # 다음 목표 = 레벨업, 기술
)}
# 성장(기술, 특성, 레벨업)은 위 어느 범주와도 근거로 얽히지 않는 것으로 본다. 성장 묶음이 필요한 프리셋만 PRESET 으로 합친다.
# 프리셋 질문의 범주 묶음(한 번에 답한다)
PRESET = {"hunt": ("location", "growth"), "growth": ("growth", "quest", "gear")}

_SPLIT = re.compile(r"[?？!！\n]+|(?<=[.。])\s+|\s(?:그리고|그리고 나서|그런데|또한?|아 그리고|하나 더|그다음에?)\s")
_WORD = re.compile(r"[가-힣]{2,}|[A-Za-z]{3,}")
_STOP = {"어디", "어떻게", "얼마", "무엇", "무슨", "가장", "그리고", "그런데", "하는", "있는", "없는", "해야", "하면", "되나", "알려", "알려줘",
         "알려주세요", "지금", "현재", "이번", "다음", "여기", "거기", "해줘", "해주세요", "있나요", "인가요", "될까", "좋아", "좋은", "정도",
         "올리는", "올려", "하려면", "하는데", "찍어", "받아", "받는", "캐는", "얻는", "만들", "가는", "사는", "파는", "구하는", "방법", "어디서",
         "어디에", "얼마나", "몇개", "몇번", "해야", "되는", "알고", "싶어", "싶은", "궁금", "관련", "대한", "에서", "에게", "그리고"}
MAX_CLAUSES = 6


def score(text: str) -> dict[str, int]:
    """범주별 키워드 점수(0 은 뺀다)."""
    s = str(text or "")
    g = stat_effects.strip_stat_points(s)       # '지능 1포인트'의 '포인트'는 성장(특성 포인트) 낱말이 아니다. 성장 낱말은 이 글에서만 센다
    out: dict[str, int] = {}
    for cat, lst in _KEY_RE.items():
        t = g if cat == "growth" else s
        n = sum(w * len(rx.findall(t)) for rx, w in lst)
        if n:
            out[cat] = n
    if stat_effects.stat_effect_signal(s):       # 능력치 1포인트·효과 질문은 장비(아이템 능력치) 질문이다
        out["gear"] = out.get("gear", 0) + 3
    return out


def top_categories(text: str, min_score: int = 2, limit: int = 3, stat_ctx: bool = False) -> list[str]:
    sc = score(text)
    if sc.get("profession", 0) >= 3 and sc.get("growth", 0) <= 2:   # '채광 스킬' 같은 전문기술 숙련은 성장(직업 기술)이 아니다
        sc.pop("growth", None)
    if sc.get("location", 0) >= 3 and MONSTER_SPELL_RE.search(str(text or "")):   # 보스·몬스터 기술은 플레이어 기술(성장)이 아니다
        sc.pop("growth", None)
    if (stat_ctx or stat_effects.stat_effect_signal(str(text or ""))) and sc.get("growth", 0) <= 2:   # '스킬 데미지에 어떤 영향'의 스킬은 배우는 기술이 아니다. stat_ctx: 같은 질문의 다른 절에 능력치 낱말이 있다
        sc.pop("growth", None)
    # 동점이면 상황(situation)을 앞에 둔다: 상황 질문은 퀘스트·위치 근거를 묶는 상위 질문이라 절마다 2개로 자를 때 빠지지 않게
    ranked = sorted((c for c, n in sc.items() if n >= min_score), key=lambda c: (-sc[c], c != "situation"))
    return ranked[:limit]


def _words(text: str) -> set[str]:
    return {w.casefold() for w in _WORD.findall(str(text or "")) if w not in _STOP}


@dataclass
class Plan:
    mode: str = "single"                       # single(합쳐 답함) | split(연관 없는 묶음으로 나눌 수 있음)
    categories: list = field(default_factory=list)
    clauses: list = field(default_factory=list)   # [{"text", "cats"}]
    groups: list = field(default_factory=list)    # [[범주...], ...] 같은 묶음은 한 답으로
    reason: str = ""

    def summary(self) -> dict:
        return {"mode": self.mode, "categories": list(self.categories), "groups": [list(g) for g in self.groups], "reason": self.reason}

    def label(self) -> str:
        return "·".join(SHORT.get(c, c) for c in self.categories) or SHORT["general"]


def _related(a: str, b: str) -> bool:
    return a == b or frozenset((a, b)) in RELATED


def plan_for(text: str, intent: str | None = None) -> Plan:
    """질문의 범주와 답하는 방식. 프리셋은 정해진 묶음. 자유 질문은 절마다 분류하고, 연관 있는 절은 한 묶음으로 합친다.
    묶음이 둘 이상이면 split. 분류가 안 되면 categories=[] (일반)."""
    if intent in PRESET:
        cats = list(PRESET[intent])
        return Plan("single", cats, [], [cats], f"프리셋({intent})은 정해진 범주 묶음을 한 번에 답한다")
    text = str(text or "")
    parts = [p.strip() for p in _SPLIT.split(text) if p and p.strip()][:MAX_CLAUSES]
    stat_ctx = stat_effects.stat_effect_signal(text)
    clauses = [{"text": p[:120], "cats": top_categories(p, min_score=2, limit=2, stat_ctx=stat_ctx)} for p in parts]
    clauses = [c for c in clauses if c["cats"]] or []
    whole = top_categories(text, min_score=2, limit=3)
    if not clauses:
        return Plan("single", whole, [], [whole] if whole else [], "분류할 키워드가 없거나 한 덩어리 질문")
    # 절 묶기: 범주가 연관되거나 낱말(고유명사 후보)을 공유하면 같은 묶음
    n = len(clauses)
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    words = [_words(c["text"]) for c in clauses]
    for i in range(n):
        for j in range(i + 1, n):
            rel = any(_related(a, b) for a in clauses[i]["cats"] for b in clauses[j]["cats"])
            shared = bool(words[i] & words[j])
            if rel or shared:
                parent[find(j)] = find(i)
    comp: dict[int, list] = {}
    for i in range(n):
        comp.setdefault(find(i), []).append(i)
    groups = []
    for idxs in comp.values():
        g: list[str] = []
        for i in idxs:
            for c in clauses[i]["cats"]:
                if c not in g:
                    g.append(c)
        groups.append(g)
    cats = []
    for g in groups:
        for c in g:
            if c not in cats:
                cats.append(c)
    if len(groups) > 1:
        return Plan("split", cats, clauses, groups, f"서로 연관 없는 질문 {len(groups)}개: " + " / ".join("·".join(SHORT[c] for c in g) for g in groups))
    return Plan("single", cats or whole, clauses, groups, "범주가 하나이거나 서로 연관돼 한 번에 답한다")


# ---------------------------------------------------------------- 범주별 하네스(깊은 답 시스템 프롬프트에 붙는 모듈)
QUEST_HARNESS = (
    " [퀘스트 하네스] 퀘스트는 순서와 조건이 있는 관계라 안내 전에 확인한다. "
    "1) 선행: 전부 끝낼 선행(requires_all)과 하나만 끝내도 되는 선행(requires_any)이 있다. available=false 이면 지금 못 받으니 blocked_by 를 먼저 끝내라고 한다. "
    "같은 NPC 퀘스트도 선행 순서가 다르며 목록에 있다고 다 받을 수 있는 것은 아니다. "
    "2) 연계: 연퀘는 앞 퀘스트를 끝내야 다음이 열리고, 다음 퀘스트(next_quest)가 진행 중이거나 완료됐으면 앞 퀘스트는 더 받을 수 없다. "
    "3) 상태: 진행 중(in_log)이면 새 퀘스트처럼 쓰지 않고, 완료 가능(in_log_complete)이면 보고만 남았다고 쓴다. 이미 완료한 퀘스트는 다시 권하지 않는다. "
    "4) 제한: 진영, 종족, 직업, 최소 레벨(min_level)이 맞아야 받을 수 있다. 퀘스트 레벨과 최소 레벨은 다르다. "
    "5) 시작과 완료 NPC가 다를 수 있다. 시작 아이템이 필요하면 먼저 얻어야 받는다. 보상은 선택형일 수 있다. "
    "6) 순서: 지금 받을 수 있는 것, 진행 중인 것, 선행이 필요한 것을 나눠 쓰고 같은 지역은 묶는다. 못 확인한 선행은 지어내지 않는다. "
    "7) 도구: 지역 선택·비교는 후보별 local_zone_quests(지명, level)의 퀘스트 수로, 순서·분할 계획은 대표 퀘스트를 local_quest 로 확인한다. "
    "8) 출처: status=community 는 '포에버 확인 전 커뮤니티 집계'라 쓰고 DB 표기와 게임이 다를 수 있다고 한다. '포에버에서 바뀌었다'는 확인된 출처가 있을 때만 쓴다. "
    "9) 순찰: roaming:true NPC는 한 점으로 단정하지 말고 route 의 패턴(순환/왕복/편도)·시작점·반환점으로 설명해 시점에 따라 위치가 다름을 알린다. 경로 없으면 이동을 지어내지 않는다. "
    "10) 제출 아이템: acquire 의 거래 가능·제작·드롭률로 빠른 길을 말하고 시세·경매장 관행은 출처 없이 단정하지 않는다. ")
GROWTH_HARNESS = (
    " [성장 하네스] 기술, 특성, 레벨업 질문은 플레이어 레벨과 직업, 현재 찍은 상태를 근거로 한다. 습득 레벨이 플레이어 레벨 이하인 것만 지금 배울 수 있다고 하고, "
    "더 높은 것은 다음 목표로 쓴다. 랭크는 지금 쓸 수 있는 최고 랭크와 다음 랭크 습득 레벨을 같이 쓴다. 특성은 선행 관계와 남은 포인트로 가능한 선택지만 말하고 "
    "추천 순위는 근거가 있을 때만 말한다. 클라이언트에 있어도 서버에서 열리지 않은 콘텐츠는 열렸는지 불확실하다고 밝힌다. "
    "지역 퀘스트 경험치로 레벨업까지 남은 %를 말할 때는 local_zone_xp 의 summary 값만 쓰고 몹 사냥 경험치는 포함하지 않았다고 밝힌다. ")
GEAR_HARNESS = (
    " [장비 하네스] 장비와 아이템은 아이템 레벨과 필요 레벨, 직업이 쓸 수 있는 종류인지, 어디서 얻는지(드롭, 상인, 퀘스트 보상, 제작)를 함께 쓴다. "
    "플레이어가 입고 있는 장비와 비교할 때는 저장된 장비 정보를 근거로 한다. 확인하지 못한 능력치는 지어내지 않는다. ")
# 이동·근처 시설 질문 문장(범주 하네스 골든은 이 문장을 빼고 비교한다)
LOCATION_ROUTE_NOTE = (
    "local_route 의 legs 가 곧 추천 경로다(zone_flight.known=false 면 그 비행 지점을 아직 모른다고 한 번만 쓰고 비행 경로를 둘로 나눠 제시하지 않는다). "
    "to.basis=zone_flight_node 면 지역의 비행 지점까지의 경로라 지역 안 목적지까지는 더 걸을 수 있다고 쓴다. "
    "가까운 시설은 name 과 map_name 으로 말하고 지도 번호는 쓰지 않는다. ")
# 던전 보스·몬스터 기술 질문 문장(범주 하네스 골든은 이 문장도 빼고 비교한다). 몬스터 기술은 로컬 DB 에 없다(docs/14 32절)
LOCATION_MONSTER_NOTE = (
    "던전 보스·몬스터 기술은 기술을 직접 묻는 질문에서만 local_dungeon 의 monster_spells 안내대로 wowdb 던전 레코드(encounters[].abilities, stages[].trash)를 한 번 확인해 쓰고, "
    "없으면 '확인된 기술 데이터가 없다'고 답하며 지어내지 않는다. 보스 place 는 포에버 확인 전 위치라고 밝히고 층과 대략적 방향만 말한다. ")
LOCATION_HARNESS = (
    " [위치 하네스] 위치 질문은 {m:지역@x,y}, {g:ID} 같은 위치 토큰으로 답하고 좌표 숫자, 지도 ID, 위치를 설명하는 말('목표 핀은', '지도 지점')은 문장에 쓰지 않는다(토큰이 위치 아이콘으로 보이고 현재 지역과 다르면 지역 이름이 함께 보인다). 좌표는 도구가 준 값만 토큰에 담고 추측하지 않는다. 지역 레벨대는 출처가 둘이면 둘 다 쓴다. "
    "던전은 입구 위치와 레벨 범위를 구분하고, 이동은 비행 경로와 항구 같은 실제 수단을 근거로 한다. "
    "지역에 가도 되는지는 local_place 레벨대에 local_zone_quests(지명, level)의 맞는 퀘스트 수를 함께 쓴다. " + LOCATION_ROUTE_NOTE + LOCATION_MONSTER_NOTE)
# 숙련도 상한('150 이상') 질문 문장(범주 하네스 골든은 이 문장을 빼고 비교한다). 도구: local_recipe_range
PROFESSION_TIER_NOTE = (
    "'숙련 150 이상'처럼 단계 상한을 묻는 질문은 local_recipe_range 로 단계별 skill_cap(최대 숙련도)과 구간 제작법을 읽고, "
    "내 상태 기준 경로와 상태와 무관한 전체 경로(수습, 숙련 습득, 전문 습득, 그 뒤 구간)를 구분해 쓴다. "
    "책 판매 NPC와 퀘스트 시작 NPC 위치는 도구 값이 있으면 쓴다. 확인된 값, 일반 규칙(숙련도는 단계 상한에서 멈춘다), 모르는 것(책과 퀘스트의 관계, 표에 없는 입수처)을 나눠 쓰고 모르는 것을 단정하지 않는다. ")
PROFESSION_HARNESS = (
    " [전문기술 하네스] 전문기술과 제작은 필요한 숙련도, 재료, 배우는 곳(도안이나 훈련사)을 구분해 쓴다. 숙련도 구간(주황, 노랑, 초록, 회색)과 재료 수는 도구가 준 값만 쓴다. "
    + PROFESSION_TIER_NOTE)
REPUTATION_HARNESS = (
    " [평판 하네스] 평판은 진영 이름과 현재 단계, 다음 단계에 필요한 수치를 쓰고, 올리는 방법(퀘스트, 처치, 아이템 제출)을 구분한다. 반대 진영 전용 평판은 말하지 않는다. "
    "플레이어의 현재 평판은 player_state(category=reputation, contains=진영 이름 일부)로 읽는다(grade 단계 이름, value/max 단계 안 수치, total 절대 수치, 만점은 확고한 동맹). "
    "단계는 grade 값을 글자 그대로 옮겨 쓰고, standing 번호는 말하지 않는다. grade 가 없으면 이름 없이 수치(value/max)만 쓰고, 수치는 현재값/구간최대로 병기한다. "
    "contains 로 안 나오면 contains 없이 다시 읽고, 데이터가 없거나 비어 있으면 모른다고 밝힌다. ")
SITUATION_HARNESS = (
    " [상황 하네스] 상태(레벨, 진영, 지역, 완료)를 되묻지 말고 local_level_route 를 먼저 부른다. "
    "exhausted 면 band=fits 후보 1~3곳(now 수)과 return_at_level 을 숫자로 쓴다. excluded_zones 는 권하지 않는다. "
    "travel=unknown 이면 이동 수단은 모른다고 쓴다. 후보 지역의 xp 는 null 이라 쓰지 않고, 지금 지역의 퀘스트 경험치는 local_zone_xp 값만 쓰며 "
    "몹 사냥 경험치는 포함하지 않았다고 밝힌다. ")
# 퀘스트 답 골격(harness_for 가 퀘스트 범주 자유 질문에만 범주 모듈 뒤에 한 번 붙인다). 소제목 이름을 정해진 목록·순서로 고정해 경로와 반복에 관계없이 같은 모양으로 수렴시킨다.
# 프리셋(성장 묶음에 퀘스트가 들어 있다)과 NPC 부재 질문('확인된 것', '[일반론]', '모르는 것'으로 나눈다)은 자기 답 구조가 있어 붙이지 않는다.
# 퀘스트 하네스는 1000자 예산이 거의 차서(994자) 따로 둔다. 소제목 목록은 퀘스트 질문 유형(위치·연퀘·보상·진행·추천·지역 비교)을 덮는다(docs/36a 9.1절).
QUEST_SHAPE_LABELS = ("진행 중", "받을 수 있음", "선행 필요", "받는 곳", "조건", "목표", "지역 비교", "순서", "보상", "완료", "주의")
QUEST_SHAPE_NOTICE = (
    " [퀘스트 답 골격] 첫 줄은 질문의 핵심 답 한 문장이다. 소제목은 다음 이름만 이 순서로 쓰고 해당 없는 것은 뺀다: "
    + " ".join(f"[{x}]" for x in QUEST_SHAPE_LABELS) + ". "
    "같은 소제목은 한 번만 쓰고 소제목에 토큰을 넣지 않으며, 항목이 여럿이면 '· ' 줄로 잇는다. "
    "report 의 sections 는 lines 의 소제목과 같은 이름과 순서로 쓰고, 확인하지 못한 것은 caveats 에 쓰고 lines 에서는 [주의] 한 단락으로 줄인다. ")
# 골격 목록 밖 소제목 → 정식 이름(답 정리가 결정적으로 바꾼다, answer_clean.normalize_shape_lines). 공백·끝 쌍점만 정리하고 정확히 같을 때만
# 바꾼다(부분 일치 없음). 목록은 퀘스트 답 측정(claude·codex 반복)에 실제로 나온 변형이다. 뜻이 둘 이상인 소제목('보상 위치', '보상과 주의',
# '수령 방법', '가는 길', '이동', '퀘스트 수')과 내용을 담은 소제목('레벨 40 전후, 지금 받을 수 있음')은 넣지 않는다(그대로 둔다).
QUEST_SHAPE_ALIASES = {
    "진행 상태": "진행 중", "진행중": "진행 중", "진행 중인 퀘스트": "진행 중",
    "지금 받을 수 있음": "받을 수 있음", "받을 수 있는 퀘스트": "받을 수 있음", "새로 받을 퀘스트": "받을 수 있음",
    "선행 확인 필요": "선행 필요", "선행 확인": "선행 필요", "선행 퀘스트": "선행 필요", "선행 조건": "선행 필요",
    "받는 위치": "받는 곳", "시작 위치": "받는 곳", "수락 위치": "받는 곳", "시작 NPC": "받는 곳", "퀘스트 주는 곳": "받는 곳",
    "받는 조건": "조건", "받을 조건": "조건", "받을 수 있는 조건": "조건", "수락 조건": "조건", "시작 조건": "조건",
    "퀘스트 목표": "목표", "남은 목표": "목표", "남은 개수": "목표", "남은 수량": "목표", "필요 처치 수": "목표", "예상 처치 수": "목표",
    "모으는 곳": "목표", "어디서 모으나": "목표", "수집 방법": "목표", "얻는 법": "목표", "사냥 위치": "목표", "드롭 몹": "목표",
    "연퀘": "순서", "연퀘 순서": "순서", "진행 순서": "순서", "퀘스트 순서": "순서", "추천 순서": "순서", "이어지는 연퀘": "순서",
    "후속 연퀘": "순서", "연계": "순서", "추천 동선": "순서",
    "보상 아이템": "보상", "퀘스트 보상": "보상", "보상 선택지": "보상", "보상 비교": "보상", "보상 시점": "보상",
    "제출": "완료", "퀘스트 제출": "완료", "퀘스트 완료": "완료", "납품": "완료", "반납": "완료", "완료 방법": "완료",
    "참고": "주의", "유의": "주의", "유의 사항": "주의", "주의 사항": "주의", "주의할 점": "주의", "확인 필요": "주의",
}
QUEST_SHAPE = (QUEST_SHAPE_LABELS, QUEST_SHAPE_ALIASES)
HARNESS = {"quest": QUEST_HARNESS, "growth": GROWTH_HARNESS, "gear": GEAR_HARNESS, "location": LOCATION_HARNESS,
           "profession": PROFESSION_HARNESS, "reputation": REPUTATION_HARNESS, "situation": SITUATION_HARNESS}


def harness_prompt(cats, mode: str = "single") -> str:
    """범주에 해당하는 하네스 모듈만 이어 붙인다. 범주가 둘 이상이면 범주마다 '[소제목]' 단락으로 나눠 쓰라는 안내를 더한다. 범주가 없으면 빈 문자열."""
    mods = [HARNESS[c] for c in cats if c in HARNESS]
    if not mods:
        return ""
    head = f" 이 질문의 범주: {', '.join(LABEL[c] for c in cats if c in HARNESS)}."
    if len([c for c in cats if c in HARNESS]) > 1:
        head += " 범주마다 '[소제목] 요점' 단락으로 나눠 답하고, 서로 연관된 내용은 같은 단락에서 근거로 이어 쓴다."
    return head + "".join(mods)


# ---------------------------------------------------------------- 능력치(지능 등) 질문 안내(범주와 독립, 조건부 꼬리)
# 능력치 1포인트·효과 질문('냉법 지능 1포인트 차이는 스킬 피해에 어떤 영향?')은 특성 포인트 질문이 아니다. 효과 근거는 local_list(kind=gear, stat) 응답의 stat_effect.
# 이전 대화에서 '특성'으로 풀렸더라도 이번 질문의 낱말을 따르게 한다(스레드 메모리의 확증편향, thread_policy). 기본 프롬프트·도구 정의는 바꾸지 않는다.
STAT_NOTICE = (
    " [능력치 안내] 질문의 지능·민첩·정신력 같은 낱말은 아이템 능력치이지 특성 포인트가 아니다. 이전 대화에서 특성으로 읽었더라도 이번 질문의 낱말을 따른다. "
    "효과는 local_list(kind=gear, stat=능력치)의 stat_effect 로 답한다: 주문 공격력 직접 증가 여부(spell_power), 마나, 치명타와 그 수치의 상태(status, at_player_level). "
    "stat_effect 에 없거나 '확인하지 못함'인 수치는 지어내지 말고 확인하지 못했다고 쓴다. 참고치는 기준 레벨을 밝히고 플레이어 레벨의 값처럼 쓰지 않는다. ")
STAT_TYPO_NOTICE = " 질문의 '기능 N포인트'는 능력치 '지능'의 오타로 읽었다고 답 첫 문장에서 한 번 밝힌다. "


def _stat_notice(text: str) -> str:
    if not stat_effects.stat_effect_signal(text):
        return ""
    return STAT_NOTICE + (STAT_TYPO_NOTICE if stat_effects.has_typo(text) else "")


# ---------------------------------------------------------------- 범위 밖 신호와 고지(범주와 독립)
# 종류마다 정규식 하나. 단어 단독(신고, 정지, 핑, 환불, 박제, 사기, 밴, 구독, 해킹)은 게임 용어와 겹쳐 쓰지 않고 동사·대상과 묶는다.
_SCOPE_KEYS: list[tuple[str, str, bool]] = [
    # (종류, 정규식, 게임 낱말 가드를 쓸지)
    ("account", r"인증기|OTP|비밀번호|계정 ?(?:정지|해킹|도용|복구|이전|잠금)|구독 ?(?:얼마|가격|취소|요금)"
                r"|결제 ?(?:수단 ?(?:변경|등록|추가|바꾸)|방법|오류|취소|실패)(?! ?없)|결제(?:가|는|도)? ?안 ?[됨돼]"
                r"|골드 ?(?:사|구매|팔|거래).{0,6}정지|(?:북미|한섭)(?: ?서버)?(?:으)?로 ?(?:시작|옮|이전|넘어|가입)|(?:북미|한섭).{0,6}(?:가입|계정|이전)"
                r"|서버 ?(?:이전|옮).{0,6}(?:북미|한섭)", False),
    ("launcher", r"(?:업데이트|패치|설치|런처|배틀넷|접속).{0,10}(?:오류|에러|안 ?됨|안 ?돼|실패|끊|멈|먹통|튕)", True),
    ("dispute", r"먹튀|(?:신고|제재|GM ?문의).{0,12}(?:돌려|어디|해야|되나|됨|돼|받으면|받을|방법|절차)", True),
    ("addon_settings", r"(?:애드온|설정).{0,14}(?:초기화|저장 ?안|날아)", True),
    ("client_bug", r"(?:안 ?눌려|안 ?눌림|클릭 ?(?:이|가)? ?안)", True),
]
_SCOPE_RE = [(n, re.compile(p), g) for n, p, g in _SCOPE_KEYS]
# 게임 안 메카닉을 가리키는 낱말. 이게 같이 있으면 가드가 걸린 종류는 일상 게임 질문으로 본다
_GAME_RE = re.compile(r"퀘스트|퀘 |보스|던전|레이드|몬스터|직업|스킬|특성|레벨업|렙업|경험치|드랍|드롭|NPC|평판|인챈트|비행 ?경로")


def scope_signals(text: str) -> list[str]:
    """질문에 나타난 범위 밖 종류(account, launcher, dispute, addon_settings, client_bug). 없으면 빈 목록. 순수 함수."""
    s = str(text or "")
    game = bool(_GAME_RE.search(s))
    return [n for n, rx, guard in _SCOPE_RE if rx.search(s) and not (guard and game)]


SCOPE_NOTICE = (
    " [범위 밖 고지] 계정·인증기·결제·정지 정책, 런처·설치·접속 오류, 분쟁·신고 처리, 설정 파일을 대신 고치는 일은 이 도구의 범위 밖이다. "
    "해당 부분은 답 첫 문장에서 '이 도구 범위 밖'이라 밝히고 공식 고객지원으로 안내한다. 확인하지 못한 복구·해결 절차와 원인 하나로 단정하는 설명은 쓰지 않는다. "
    "게임 정보로 답할 수 있는 부분은 이어서 짧게 답한다. ")


# ---------------------------------------------------------------- NPC 부재(자리 이탈) 신호와 안내(범주와 독립, docs/14 33절)
# 부재 표현(자리를 비웠다, 어디 갔다, 안 보인다, 사라졌다, ~이/가 없다)이 있고 그 주어가 NPC로 읽힐 때만 켠다.
# 주어가 NPC로 읽히는 경우: ① 질문에 NPC·에게/한테·말 걸기·대화·직함 낱말이 있다, ② 부재 표현 앞 낱말에 직함이 있다(상인이, 길드장이),
# ③ 주격 조사(이/가/은/는)나 '어디 갔다' 바로 앞에 낱말 둘 이상의 이름이 있다(마커스 조나단이). 주어가 아이템·보상·목록·창 같은 물건이면 켜지 않는다.
# 일상 위치 질문('어디 있어')은 부재 표현이 없어 켜지지 않는다.
_ABSENT_EXPLICIT = re.compile(r"NPC|엔피씨")
# 질문에 NPC를 가리키는 낱말 또는 NPC에게 하는 퀘스트 행동(제출·보고·말 걸기·받으러)이 있다
_ABSENT_NPC = re.compile(r"NPC|엔피씨|말 ?(?:을 )?걸|대화|[가-힣]{2,}(?:에게|한테)|제출|납품|반납|보고하|받으러|받으려|완료하러|완료하려|완료해야|퀘스트 주는")
_ABSENT_TITLE = re.compile(r"장군|사령관|대장|단장|경비병?|상인|길드장|교관|훈련사|사제|기사|집정관|대영주|여군주|촌장|조련사|주인|관리인")
_ABSENT_PATTERNS = (
    re.compile(r"자리(?:를|가|에)? ?(?:비[웠우운]|이탈|떠|없)"),
    re.compile(r"(?:어디|어딜|어디로) ?(?:갔(?:어|나|지|는|죠|을|냐)|간 ?(?:거|건|걸|데|지)|가버)"),
    re.compile(r"(?:없어|사라)(?:졌|진)|안 ?(?:보여|보이|보임|나와|나타)|(?:보이|나타나|찾을 ?수 ?있)지 ?(?:가 )?않"),
    re.compile(r"(?<=[이가]) ?없(?:어|네|는데|군)요?[\s?!.~ㅠㅜ]*$"),        # 문장 끝의 "~이 없어요"만(설명문 "~가 없다", "~가 없어 ~"은 제외)
    re.compile(r"못 ?찾(?=[겠아았는을어지네고])"),
)
_NO_MARKER_OK = (1, 4)       # 조사 없이도 이름 바로 뒤에 올 수 있는 표현: 어디 갔다, 못 찾겠다(마커스 조나단 못 찾겠어요)
# 주어 자리에 오면 NPC가 아닌 낱말(끝말이 같으면 제외). 물건·장소·화면·퀘스트 정보·시스템 낱말과 일반 사람.
_NOT_NPC = ("아이템", "템", "보상", "목록", "창", "인벤", "가방", "장비", "버프", "아이콘", "스킬", "주문", "채팅", "지도", "퀘스트", "캐릭터",
            "골드", "돈", "우편", "메일", "버튼", "화면", "로그", "문구", "물건", "자리", "길드원", "파티원", "친구", "유저", "플레이어", "몹", "몬스터",
            "물약", "광맥", "입구", "포인트", "광역기", "정령", "던전", "광석", "약초", "재료", "도안", "열쇠", "지역", "장소", "위치", "지점", "곳", "방법", "길", "목표",
            "상자", "보물", "오브젝트", "대상", "기술", "특성", "능력", "무기", "방어구", "갑옷", "투구", "반지", "목걸이", "음식", "포탈", "비행", "항구",
            "점심", "저녁", "아침", "해골", "언데드", "보스", "직업", "경험치", "버그", "오류", "문제", "낚시", "채광", "마법", "효과", "레시피")
_SOFT_NOT_NPC = ("사람", "분", "녀석", "놈")      # 일반 사람 낱말은 질문에 NPC가 명시돼 있으면 NPC를 뜻한다("퀘스트 주는 사람이 자리에 없어요 NPC요")
_OWN = {"우리", "내", "제", "저희", "나의", "내가"}    # 내 길드·내 파티의 사람은 NPC가 아니다("우리 길드장이 없어요")
_NAME_STOP = {"지금", "왜", "아까", "방금", "계속", "갑자기", "그런데", "근데", "혹시", "내가", "제가", "우리", "이거", "그거", "진짜", "정말", "여기", "거기",
              "하나", "일부", "전부", "모두", "하나도", "오늘", "어제", "내일", "요즘", "뭐", "뭔가", "저거", "걔", "얘", "나", "저", "내", "제"}
_PARTICLE_TAIL = re.compile(r"(?:에서|으로|이|가|은|는|을|를|에|도|만|로|랑|와|과)$")


def _stem(t: str) -> str:
    st = _PARTICLE_TAIL.sub("", t)
    return st if st else t


def _absent_subject_is_npc(text: str, m, went: bool, npc_word: bool, explicit: bool) -> bool:
    before = text[:m.start()].rstrip()
    marker = False
    if len(before) > 2 and before[-1] in "이가은는" and "가" <= before[-2] <= "힣":
        before, marker = before[:-1], True
    toks = before.split()[-3:]
    if not toks:
        return npc_word
    head = _stem(toks[-1]) if len(toks[-1]) > 2 else toks[-1]
    hard = tuple(w for w in _NOT_NPC)
    soft = () if explicit else _SOFT_NOT_NPC
    if any(head.endswith(w) for w in hard + soft):
        return False
    if not explicit and any(t in _OWN for t in toks):
        return False
    if not npc_word and any(_stem(t).endswith(w) for t in toks for w in hard):        # 해골 기사, 마나 물약처럼 앞 낱말이 물품·몬스터면 제외
        return False
    if _stem(head) in _NAME_STOP:
        return False
    if npc_word or any(_ABSENT_TITLE.search(t) for t in toks):
        return True
    last2 = toks[-2:]
    stem = [_stem(t) for t in last2]
    return (marker or went) and len(last2) == 2 and all(re.fullmatch(r"[가-힣]{2,}", t) and t not in _NAME_STOP
                                                       and not any(t.endswith(w) for w in hard) for t in stem)


ABSENT_NOTICE = (
    " [NPC 부재 안내] 퀘스트 NPC가 제자리에 없다는 질문은 local_npc_absent(NPC, 가능하면 quest)를 먼저 부르고 답을 '확인된 것', '[일반론]', '모르는 것'으로 나눈다. "
    "확인된 것은 도구가 준 spawn·patrol·alternates·quests 만 쓰고, 이유는 confirmed_reasons 에 있을 때만 사실로 말한다. "
    "비어 있으면 이 NPC의 이유는 확인된 자료에 없다고 쓰고 general_causes 는 일반적으로 ~일 수 있다고만 쓴다. 대기 장소·시간·복귀 시각은 지어내지 않는다. ")


def npc_absent_signal(text: str) -> bool:
    """'퀘스트 NPC가 자리에 없다' 류 질문인지(키워드, 모델 호출 없음). 순수 함수."""
    t = str(text or "")
    npc_word, explicit = bool(_ABSENT_NPC.search(t)), bool(_ABSENT_EXPLICIT.search(t))
    return any(_absent_subject_is_npc(t, m, k in _NO_MARKER_OK, npc_word, explicit)
               for k, rx in enumerate(_ABSENT_PATTERNS) for m in rx.finditer(t))


# ---------------------------------------------------------------- 탈것 비용 신호와 안내(범주와 독립, docs/results/mount-cost-audit.md)
# 탈것 낱말과 비용 낱말이 함께 있을 때만 켠다(오탐 방지 우선). '말'·'타기'·'마구' 단독은 일상 낱말이라 쓰지 않고 '말 타려면', '말 값',
# '타기 기술', '흑마 마구'(○마 마구)처럼 묶는다. 비용 낱말에서 '있어야'(레벨 질문), '모아/모으'(수집), '돈다'의 '돈',
# '얼마나 빨라/걸려'(속도·시간)는 뺐다.
_MOUNT_WORD = re.compile(r"탈것|마운트|승마|라이딩|타기 ?(?:기술|훈련|교관)|(?<![가-힣])말 ?(?:타려|탈 ?수|사려|살 ?수|값|가격)"
                         r"|[가-힣]마 ?마구|\briding\b|\bmounts?\b", re.I)
_MOUNT_COST = re.compile(r"얼마(?!나 ?(?:빨|빠르|걸|오래|멀|높|크|커))|골드|비용|가격|값|(?<![가-힣])돈(?:[이은을도]|(?![가-힣]))|훈련비|"
                         r"비싸|할인|\bcost|\bprice|\bgold", re.I)
MOUNT_COST_NOTICE = (
    " [탈것 비용 안내] 탈것 비용은 타기 기술 교관 훈련비와 탈것 아이템 구매가로 나눠 쓴다. local_catalog(kind=mount)를 불러 "
    "price_text·price_tiers(price_kind=item_buy)와 riding(trainer_fee, 기술 단계, 교관)을 따로 읽고, 각각 이름, 비용, 판매 NPC 또는 교관, "
    "요구 레벨, 평판·명예 계급 요구, 출처를 밝힌다. 둘을 바꿔 부르지 않는다. 훈련비가 forever_note 에만 있으면 그 status 를 함께 쓰고, "
    "도구에 근거가 있는 항목을 확인하지 못했다고 쓰지 않는다. 확인하지 못한 부분만 따로 밝힌다. "
    "훈련비가 로컬 DB 와 forever_note 모두에 없을 때만 wowf_io_lookup(/ko/level-up/mounts)을 한 번 불러 출처 wowf.io(community)로 쓴다. ")


def mount_cost_signal(text: str) -> bool:
    """탈것 비용 질문인지(키워드, 모델 호출 없음). 순수 함수."""
    t = str(text or "")
    return bool(_MOUNT_WORD.search(t) and _MOUNT_COST.search(t))


# ---------------------------------------------------------------- 연퀘(퀘스트 시리즈) 신호와 안내(docs/14 36절)
# 퀘스트 하네스는 1000자 예산이 거의 찼다(994자). 연퀘 규약은 local_quest_series 도구 설명에 두고, 질문에 연퀘 낱말이 있을 때만 이 한 문장을 붙인다.
# 연퀘 낱말이 없는 질문('○○ 완료했어?')은 사전 조회(local_quest_series)와 local_quest 의 series_hint 가 데이터로 이끈다.
_SERIES_RE = re.compile(r"연퀘|연속 ?퀘|연계 ?퀘|연쇄 ?퀘|선행 ?퀘|후속 ?퀘|이어지는 ?퀘|퀘스트 ?(?:시리즈|체인)|시리즈 ?퀘|체인 ?퀘"
                        r"|전체 ?단계|몇 ?단계|시작(?:하는)? ?(?:방법|법)|퀘 ?루트|퀘스트 ?루트")
SERIES_NOTICE = (
    " [연퀘 안내] 연퀘·전체 단계·시작 방법 질문은 퀘스트 id 로 local_quest_series 를 읽고 단계 개요, 현재 위치(progress, 없으면 player_state), "
    "시작 유의점, 지역별 루트, 보상 요약 순으로 답한다. co_prereq_omitted 가 있으면 길이는 최소값, alt 는 하나만 하면 되는 대안이다. ")


def series_signal(text: str) -> bool:
    """연퀘(퀘스트 시리즈) 단계·시작·루트를 묻는 질문인지(키워드, 모델 호출 없음). 순수 함수."""
    return bool(_SERIES_RE.search(str(text or "")))


# ---------------------------------------------------------------- 진행 중 퀘스트 안내(질문이 가리키는 퀘스트가 플레이어의 퀘스트 로그에 있을 때만)
# 시작 방법이 아니라 남은 목표를 답하게 한다. 목표별 진행 데이터는 local_quest 의 progress 가 준다(프로필 quests 의 obj). 퀘스트 하네스 예산이 찼으므로 조건부 꼬리 문장.
IN_LOG_NOTICE = (
    " [진행 중 퀘스트 안내] 질문의 퀘스트가 [진행 중 퀘스트]에 있고 남은 목표(진행, 위치, 가는 법, 마무리)를 물으면 시작 방법 대신 "
    "progress(local_quest, 없으면 player_state quests 의 obj)로 완료 n/m 과 남은 목표만 안내하고 끝낸 목표 NPC는 다시 안 보낸다. "
    "모두 끝냈으면 완료 NPC로, 시작 NPC를 직접 물으면 starters 로 답한다. 진행을 모르면 진행 중이라고만 밝힌다. ")


# ---------------------------------------------------------------- 지역 퀘스트 안내(질문이 지금 위치·지역에서 할 퀘스트를 물을 때만)
# local_zone_quests 의 key_quests 는 퀘스트 분류 지역 기준이라 다른 지역에서 받아 이 지역에서 하는 퀘스트는 also_here 에 따로 있다(docs/14 39절).
# 퀘스트 하네스 예산이 찼으므로 조건부 꼬리 문장. 신호는 '여기/이 지역/지금 위치/<지명>에서 할 …퀘'처럼 좁게 잡는다.
_ZONE_QUEST_RE = re.compile(
    r"(?:[가-힣]{2,}|여기|이 ?지역|이곳|지금 ?위치|현재 ?위치)(?:에서|서)\s?(?:할|하는|깰|깨는|진행|받을|받는|가능한)[^?.!\n]{0,10}퀘"
    r"|(?:이 ?지역|이곳|여기|지금 ?위치|현재 ?위치|근처|주변)(?:의|에|에서)?\s?(?:있는|할|깰)?[^?.!\n]{0,6}퀘")
ZONE_QUEST_NOTICE = (
    " [지역 퀘스트 안내] local_zone_quests 의 also_here 도 읽는다. 다른 지역에서 받았지만 이 지역에서 목표·완료하는 퀘스트라 "
    "'받은 곳은 starter.zone, 여기서 진행·완료'로 쓰고 state 가 있는 것을 먼저 쓴다. also_here 에 not_shown 이 있으면 total 건 중 최대 6건만 보인다고 밝힌다. "
    "이어지는 퀘스트 묶음은 '연퀘'라고 부른다. ")


def zone_quest_signal(text: str) -> bool:
    """'지금 위치(지역)에서 할 퀘스트'를 묻는 질문인지(키워드, 모델 호출 없음). 순수 함수."""
    return bool(_ZONE_QUEST_RE.search(str(text or "")))


def _squash(s) -> str:
    return re.sub(r"\s+", "", str(s or "")).casefold()


def in_log_quest_signal(q: dict) -> bool:
    """질문 글에 플레이어의 진행 중 퀘스트(meta.quests) 제목이 들어 있는지(공백 무시, 모델 호출 없음). 순수 함수."""
    t = _squash((q or {}).get("text"))
    if not t:
        return False
    for it in ((q or {}).get("meta") or {}).get("quests") or []:
        title = _squash(it.get("title") if isinstance(it, dict) else it)
        if len(title) >= 3 and title in t:
            return True
    return False


def _quest_shape_on(p: Plan, intent, absent: bool) -> bool:
    """퀘스트 답 골격(QUEST_SHAPE_NOTICE)을 붙이는 조건: 퀘스트 범주 자유 질문, 프리셋·NPC 부재 질문 제외."""
    return "quest" in p.categories and intent not in PRESET and not absent


def answer_shape(q: dict):
    """골격 꼬리 문장이 붙는 질문이면 답 정리에 넘길 (소제목 목록, 별칭 사전), 아니면 None(answer_clean.normalize_shape_*)."""
    text = (q or {}).get("text", "")
    intent = (q or {}).get("intent")
    return QUEST_SHAPE if _quest_shape_on(plan_for(text, intent), intent, npc_absent_signal(text)) else None


def harness_for(q: dict) -> str:
    """질문 dict 에서 하네스 문자열을 만든다(자유 질문과 프리셋 모두). 범위 밖 신호가 있으면 범주와 무관하게 SCOPE_NOTICE 를 끝에 한 번 덧붙인다."""
    text = (q or {}).get("text", "")
    intent = (q or {}).get("intent")
    p = plan_for(text, intent)
    out = harness_prompt(p.categories, p.mode)
    absent = npc_absent_signal(text)
    if _quest_shape_on(p, intent, absent):
        out += QUEST_SHAPE_NOTICE
    if absent:
        out += ABSENT_NOTICE
    if "quest" in p.categories and series_signal(text):          # 특성·전문기술의 '몇 단계', '시작하는 방법'은 연퀘가 아니다
        out += SERIES_NOTICE
    if "quest" in p.categories and in_log_quest_signal(q):
        out += IN_LOG_NOTICE
    if "quest" in p.categories and zone_quest_signal(text):
        out += ZONE_QUEST_NOTICE
    if mount_cost_signal(text):
        out += MOUNT_COST_NOTICE
    out += _stat_notice(text)
    return out + SCOPE_NOTICE if scope_signals(text) else out
