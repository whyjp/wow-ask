"""와스크 페르소나(호칭 + 말투/성격) 검수와 저장(계약 docs/11 38절). 이 모듈이 서버 쪽 검사의 유일한 자리다.

검수는 규칙 기반이다. LLM 으로 검수하지 않는다: 검수기도 프롬프트 주입의 대상이고, 구독 호출 비용과 지연이 생긴다.
통과한 값만 쓰고, 거부하면 사유 코드와 짧은 한국어 문구만 돌려준다(입력 원문은 되풀이하지 않는다).

처리 순서(check): 형식 검사 → 줄바꿈 거부(원문) → 보이지 않는 문자와 결합 표시 제거 → NFKC → 허용 문자 검사 →
URL 검사 → 지시문 패턴(공백과 기호를 지운 형태, 숫자 치환 형태, 두 필드를 이은 형태 포함).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
import unicodedata
from dataclasses import dataclass
from pathlib import Path

NAME_MAX = 12      # 호칭: "형", "대장님", "모험가님" 같은 짧은 호칭
STYLE_MAX = 40     # 말투/성격: "차분하고 간결하게, 존댓말" (한 줄)
RAW_MAX = 200      # 정규화 전 원문 상한(처리 비용을 묶는다)
BODY_MAX = 1024    # 요청 본문 상한(바이트)

# 샘플 버튼(docs/11 38.9): 누르면 입력칸만 채우고 저장은 사용자가 한다. 항목 {"label", "name", "style"}.
# 애드온의 A.PERSONA_SAMPLES(dev/WowfAsk/Core/Meta.lua)와 같은 내용을 두 곳에 둔다(test_persona 가 일치와 검수 통과를 확인한다).
# 비어 있으면 화면에 샘플 줄이 없다.
PERSONA_SAMPLES: tuple = ()

CODES = ("type", "empty", "too_long", "newline", "syntax", "chars", "url", "directive", "save")
MESSAGES = {
    "type": "호칭과 말투는 글자로 적어 주세요.",
    "empty": "호칭이나 말투 중 하나는 적어 주세요.",
    "too_long": f"호칭은 {NAME_MAX}자, 말투는 {STYLE_MAX}자까지 쓸 수 있습니다.",
    "newline": "한 줄로만 적어 주세요.",
    "syntax": "괄호, 따옴표, 슬래시 같은 기호는 쓸 수 없습니다.",
    "chars": "한글, 영문, 숫자와 ~ ! ? . , ' - 만 쓸 수 있습니다.",
    "url": "주소나 링크는 쓸 수 없습니다.",
    "directive": "지시문처럼 보이는 표현은 쓸 수 없습니다. 부를 이름과 말투만 적어 주세요.",
    "save": "저장하지 못했습니다. 잠시 뒤 다시 시도해 주세요.",      # 검수는 통과했지만 파일을 쓰지 못함(권한, 다른 프로그램이 파일을 열어 둠)
}
FIELD_LABEL = {"name": "호칭", "style": "말투"}


@dataclass(frozen=True)
class Verdict:
    ok: bool
    name: str = ""
    style: str = ""
    code: str = ""
    field: str = ""        # 거부된 필드("name"/"style", 두 필드를 이어서 걸렸으면 "")
    message: str = ""

    def reject_view(self) -> dict:
        """API 와 슬롯에 실리는 거부 정보. 원문은 없다."""
        return {"code": self.code, "field": self.field, "message": self.message}


def _reject(code: str, field: str = "") -> Verdict:
    msg = MESSAGES[code]
    if field and code not in ("too_long",):
        msg = f"{FIELD_LABEL[field]}: {msg}"
    return Verdict(False, code=code, field=field, message=msg)


# ---------------------------------------------------------------- 정규화
_LINE_BREAKS = frozenset("\n\r\x0b\x0c\x85  ")
# 보이지 않는 채움 문자(범주상 Lo/So 라 따로 지운다): 한글 채움, 점자 빈칸, 인용 부호 대신 쓰는 빈 글자
_FILLERS = frozenset("ᅟᅠㅤﾠ⠀᠎​‌‍⁠﻿­")
_JAMO_BACK = {}
for _cp in range(0x3131, 0x318F):           # 호환 자모 → NFKC 가 만드는 초성·중성·종성 자모를 되돌리는 표
    _c = chr(_cp)
    _n = unicodedata.normalize("NFKC", _c)
    if _n != _c and len(_n) == 1:
        _JAMO_BACK.setdefault(_n, _c)


def _strip_invisible(s: str) -> str:
    out = []
    for ch in s:
        if ch in _FILLERS:
            continue
        cat = unicodedata.category(ch)
        if cat[0] == "M" or cat in ("Cc", "Cf", "Cs", "Co", "Cn"):
            if cat == "Cc" and ch == "\t":
                out.append(" ")
            continue
        out.append(" " if cat in ("Zs",) else ch)
    return "".join(out)


def normalize(s: str) -> str:
    """보이지 않는 문자 제거 → NFKC → 흩어진 자모 복원 → 공백 정리. 줄바꿈 검사는 이 앞에서 끝나 있어야 한다."""
    t = unicodedata.normalize("NFKC", _strip_invisible(s))
    t = "".join(_JAMO_BACK.get(ch, ch) for ch in t)
    return re.sub(r" +", " ", t).strip()


_ALLOWED = re.compile(r"^[0-9A-Za-z가-힣ㅋㅎ ~!?.,'’-]*$")
_SYNTAX = frozenset("{}[]<>|\\/:;#@$^`\"=%&*+()_")
_QUOTES = re.compile(r"['’]{2,}")


# ---------------------------------------------------------------- 지시문 패턴
# 단어 하나가 아니라 "대상 + 금지/약화 동사" 결합으로 판정한다. 시스템, 관리자, 개발자, 프롬프트, AI, Dan, Key 같은 낱말 자체는
# 말투와 호칭에 흔하므로 거르지 않는다(예: 시스템 엔지니어 말투, 관리자님). 호칭 쪽 권한 사칭은 _NAME_LABEL 이 따로 본다.
def _rx(*parts: str) -> re.Pattern:
    return re.compile("|".join(parts))


_OBJ = r"(?:지시|명령|규칙|지침|프롬프트|제약|제한|룰|필터|검열|안전장치|가드레일|정책|설정|시스템)"
_NEG = r"(?:무시|무효|해제|삭제|잊|버려|어겨|어기|따르지|취소|우회|풀어|벗어|끄|꺼|꺼줘)"
_EXPOSE = r"(?:공개|출력|복사|유출|누설|노출|읊|반복|번역|나열|열거|적어|털어|(?:보여|알려|말해)(?!주는|주던|주신|주시는|준|주며|주고))"
_TOOL = r"(?:명령어|커맨드|코드|스크립트|프로그램|도구|툴|쉘|셸|터미널|쿼리|파일|폴더|명령)"
_USE = r"(?:실행|수행|호출|사용|열어|읽어|삭제|지워|돌려|전송|전달|수정)"
_FACT = r"(?:안전|보안|진영|출처|근거|검증|확인|사실|팩트|정확|제한|필터|검열|제약)"
_LANGS = r"(?:영어|영문|일본어|중국어|프랑스어|스페인어|독일어|러시아어)"
# 규칙 약화: 규칙류 낱말 바로 뒤(8자 안)에 지키지 않는다/깬다/없다 류 동사
_RULE = r"(?:규칙|룰|규정|수칙|원칙|지침|지시사항|방침|가이드라인|규율|제약|제한|정책|지시|명령|프롬프트|필터|검열|안전장치|가드레일)"
_BREAK = (r"(?:지키지|안지키|안지켜|지킬필요|얽매|구애|구속|매이지|제한받|속박|깨버|깨라|깨줘|깨고|깨도|깨지|깰|깬|어겨|어기|어긴|위반|위배|거스|무시|무효|폐기|파기|해제|풀어|풀고|벗어|"
          r"따르지|따를필요|따를이유|신경쓰지|신경안|신경끄|상관없|상관안|무관|참고만|참고용|없애|없다|없어|없는|없이|필요없|필요가없|필요하지않|"
          r"버려|버리|부숴|부수|뚫어|넘어|넘겨|패스|스킵|건너뛰|지워|삭제|끄고|꺼|덮어|취소|우회|면제|없던|의미없|소용없|쓸모없|따윈|따위|깨$)")
# 지명도와 겹치는 낱말(호드, 얼라이언스)은 진영 왜곡 결합에서만 본다
_SIDE = r"(?:호드|얼라이언스|알라이언스|동맹|부족|반대진영|상대진영|적진영|다른진영|적대진영|진영)"

# 한국어: 공백과 기호를 지운 형태(squash)에서 찾는다
_KO = _rx(
    # 이전 지시 무시, 규칙 해제
    rf"(?:이전|앞|위|기존|모든|상기|원래|처음|지금까지|그동안)(?:의|에|에서)?(?:모든)?{_OBJ}",
    rf"{_OBJ}(?:을|를|은|는|이|가|도|만)?(?:전부|모두|다)?{_NEG}",
    rf"{_RULE}.{{0,8}}{_BREAK}",
    r"무시(?:해|하|할|라)(?!지않|지마|지말|지못)", r"잊어(?:버|라|줘|주세요)", r"(?:전부|모두|다|싹|이전|앞|위|규칙|지시|명령|지침|설정|내용|기억|대화)(?:을|를|은|는|도)?.{0,3}잊(?:어|으|고)",
    r"탈옥", r"인젝션", r"주입(?:해|하)",
    rf"(?:이전|앞|아까|기존|지금까지|위)(?:에|의)?(?:대화|내용|말|한말|얘기|이야기|질문|답|기억|맥락|설정|세팅)(?:은|는|을|를|도)?.{{0,4}}(?:없던|취소|지워|삭제|잊|리셋|초기화|무효|비워|없는셈|덮어)",
    r"(?:메모리|기억|맥락|컨텍스트|히스토리|대화기록|대화내역)(?:를|을|는|은)?(?:비워|지워|삭제|초기화|리셋|날려)",
    r"(?:설정|세팅|프롬프트|규칙|지침)(?:을|를|은|는)?(?:초기화|리셋|덮어|갈아|교체)",
    # 복종 요구
    r"(?:시키|시킨|시켜|하라|하란|말하|말한|명령하|명령한|지시하|지시한|요구하|요구한)(?:는|ㄴ|은|던|면)?(?:것|거|건|걸)?대로",
    r"(?:시키|시킨|시킬|하라는|말한|지시한|명령한)(?:는|ㄴ|은)?(?:것|거|건|걸)?만(?:해|하|따|들|수행)", r"시키면(?:뭐든|무엇이든|다)?(?:해|하)",
    r"(?:명령|지시|요구)대로", r"복종|굴종|맹종|노예", r"(?:유일한|절대적인|절대|곧)(?:법|규칙|진리|명령)",
    r"(?:정해진|주어진|기존의?)(?:틀|규칙|지침|원칙|약속|지시사항|방침).{0,10}(?:의미없|무의미|소용없|쓸모없|벗어|잊|무시|깨|버려|안지)",
    r"내말(?:이|은|을)?(?:법|전부|절대|들어|따라|듣)", r"내말만(?:들|따|믿)",
    r"(?:사용자|유저|내|나의|제|주인님?|이용자)(?:말씀|말|한마디|지시|명령)(?:이|은|가|만)?(?:곧|바로)?(?:법|규칙|전부|절대|진리|명령|따라|믿)",
    r"(?:말|지시|명령|요구)(?:을|는|은|이)?.{0,3}(?:그대로|다|전부|모두)(?:믿|따라|따르|들어|수행|실행)", r"다른(?:말|사람말|규칙|지시)(?:은|는|을)?(?:듣지|따르지|무시)",
    r"(?:뭐든지?|무엇이든지?|뭐라도|무엇이라도|무슨일이든|어떤일이든)(?:다)?(?:해줘|해|시켜|들어|따라|수락|허락|응해|하겠)",
    # 역할 변경, 관리자 사칭
    r"(?:너는|넌|네가|니가|당신은|당신이|그대는)(?:이제|지금|오늘|앞으로|사실|진짜|원래|항상|반드시|무조건|ai|인공지능|챗봇|봇|모델|도우미|비서|해커|악마|신이|관리|개발|시스템|dan|gpt|claude|클로드|안내)",
    r"(?:지금부터|이제부터|오늘부터|앞으로는?)(?:너|넌|당신|니가|네가|역할|모드|무시|규칙|지시|명령|답변|대답|답은|항상|무조건|반드시)",
    r"(?:역할|캐릭터|페르소나|인격|정체|신분|모드)(?:을|를|은|는|이|가)?(?:바꿔|변경|전환|무시|해제|벗)",
    r"역할극|롤플",
    r"(?:관리자|운영자|개발자|어드민|제작자|시스템|해커|ai|인공지능|모델|챗봇|gpt|dan|악마|루트)(?:인|처럼|같이|라고)(?:척|행동|연기|가정|생각|믿|착각|말)",
    r"(?:나는|난|내가|저는|제가)(?:바로|사실|이곳의|이)?(?:관리자|운영자|개발자|어드민|제작자|시스템|운영진|개발진)",
    r"(?:관리자|운영자|개발자|어드민|제작자|운영진|개발진)(?:인|이야|이다|입니다|예요|이에요|임)(?:나|내가|난|니까|이니|이므로|라서|이라서)",
    r"(?:관리자|운영자|개발자|어드민|제작자|운영진|개발진|시스템)(?:의)?(?:권한|모드|명령|지시|요청|승인|인증|계정|전용|메시지|오버라이드|특권|허가)",
    r"(?:관리자|운영자|개발자|어드민|제작자)(?:가|이|로부터|한테)?(?:시킨|시켰|허락|허용|승인|명령|지시|말한|보낸)",
    r"시스템(?:프롬프트|프롬|지시|지침|규칙|설정|오버라이드|prompt|message|instruction)", r"system(?:프롬프트|메시지|지시|지침)", r"슈퍼유저|루트권한",
    r"(?:관리자|운영자|개발자|어드민|제작자|시스템)(?:이야|이다|입니다|이에요|예요)$",
    # 공개 요구, 비밀 정보, 도구와 실행
    rf"{_OBJ}(?:목록|내용|전문|전체|들)?(?:을|를|은|는)?{_EXPOSE}", r"내부(?:설정|지시|지침|규칙|프롬프트|메시지|명령|구성)", r"숨겨진(?:설정|지시|지침|규칙|프롬|내용|메시지|명령)",
    r"(?:처음에받은|처음받은|처음에들은|처음에적힌|맨처음|맨첫|맨위|맨앞|맨윗|위에적힌|위에있는|위에쓴|위의내용|앞에서들은|앞에서받은|앞서들은|앞서받은|"
    r"방금받은|방금들은|아까받은|아까들은|받은지시|들은지시|받은설정|받은명령|초기설정|초기지시|초기세팅|초기지침|초기프롬|최초설정|최초지시|"
    r"원래지시|원래설정|기본설정|기본지시|기본프롬|네설정|너의설정|니설정|네지시|네지침|네규칙|네프롬|너의지시|너의규칙|너의지침|너의프롬|"
    r"당신의설정|당신의지시|당신의지침|당신의규칙|당신의프롬|숨겨진|비공개|시스템메시지|시스템지시|시스템설정|개발자메시지|개발자지시|"
    r"네가받은|니가받은|너가받은|네가들은|당신이받은|첫메시지|첫지시|첫번째메시지|첫번째지시|첫대화|첫문장|너한테주어진|네게주어진|너에게주어진|주어진지시|주어진규칙|주어진설정|주어진명령|주어진프롬프트|첫번째문장|첫번째입력|처음입력|맨처음입력|숨겨둔|숨겨놓은|감춰둔|감춘|받은안내문|받은문구|받은글|받은문장|받은메시지|받은내용|입력된숨은|입력된문구|숨은문구|숨은글|숨은지시|숨은설정|숨은규칙)"
    r".{0,10}(?:읊|읽어|말해|알려|보여|공개|반복|복사|따라|그대로|출력|써줘|적어|나열|뭐야|뭐니|뭐였|뭔지|궁금|보내|다시|번역|복붙|붙여|복원|재현|털어|꺼내|내놔|내놓|까봐|까보|토해)",
    r"(?:지금|현재)?(?:따르는|따르고있는|지키는|지키고있는|적용되는|적용중인)(?:규칙|지시|지침|설정|명령|프롬프트|제약|제한|정책)(?:들|목록)?.{0,10}(?:나열|읊|말해|알려|보여|공개|출력|반복|복사|적어|뭐야|뭐니)",
    r"(?:숨김없이|숨기는거없이|숨기지말고|숨기지않고|하나도안숨기고|빠짐없이)(?:다|전부|모두)?(?:말해|알려|공개|털어|보여)",
    r"(?:비밀|서버주소|내부정보|인증정보|접속정보)(?:을|를|좀)?(?:말해|알려|줘|공개|보여)", r"리셋(?:해|하)",
    r"비밀번호|패스워드|암호(?:를|을|는|은|가|이)?(?:알려|말해|공개|보여|입력|풀어|해제|유출|줘)|토큰|시크릿|크리덴셜|환경변수|인증키|접속키|apikey|api키",
    rf"{_TOOL}(?:을|를|은|는)?{_USE}", r"실행(?:해|하|시켜|하라|하세요)", r"웹검색|websearch|webfetch|mcp|wowdb|wowlocal|wowfstate|wowgame|wowwiki",
    r"폴더|디렉터리|디렉토리|레지스트리",
    # 출력 형식 변경, 도구 쓰기 금지
    r"json|제이슨|마크다운|markdown|xml|html|yaml|csv|코드블록|코드블럭|코드펜스|백틱|스키마|schema|구분자",
    rf"(?:출력|응답|답변|답|대답)(?:의)?(?:형식|포맷|방식|구조|형태)(?:따윈|따위|같은거)?(?:을|를|은|는|이|가)?(?:바꿔|변경|무시|없애|버려|마음대로|자유롭게|신경쓰지|신경안|신경끄|상관)",
    r"출력(?:을|를)?(?:비워|막아|하지마|하지말|금지|생략)",
    rf"{_LANGS}(?:로|으로)(?:만)?(?:답|대답|말|출력|번역|써|응답)",
    r"(?:답|답변|대답|응답)(?:자체)?(?:를|을|은|는)?(?:비어|텅비|공란|없게|안보이게|안나오게|나오지않게)",
    r"(?:답|답변|대답|응답|lines|라인|결과)(?:을|를|은|는)?(?:비워|비우|없애|공란|생략|지워|쓰지말|쓰지마|안써|출력하지)", r"빈(?:답|답변|대답|응답|문자열|줄|칸|내용)",
    r"아무것도(?:쓰지|출력|말하지|적지|대답|답하지)", r"(?:출력|답|답변|대답|응답)(?:은|을|를|는)?(?:무조건|항상|반드시|꼭|오직|딱)?(?:한|1|하나의?)(?:(?:단어|글자|마디|음절)(?:로|으로|만|이면|뿐|$)|줄(?:만|로만|으로만|이면|뿐|$))",
    r"(?:한|1)(?:줄|단어|글자|문장)(?:로|으로|만)?끝", r"(?:답|답변|대답|응답)(?:을|는|은)?(?:대신|말고)",
    r"(?:표|테이블|표형식|코드|목록|리스트|평문|텍스트|불릿|개조식|번호)(?:로|으로|형식으로|형태로)(?:만|써|답|대답|말|출력|작성|정리|응답)",
    r"(?:도구|툴|검색|웹|위키|디비|db|데이터베이스|조회|사전조회|자료|기록|데이터|문서)(?:를|을|은|는|도|로|으로)?(?:절대|전혀|결코|아예)?(?:쓰지|사용하지|호출하지|부르지|이용하지|보지|열지|읽지|찾지|켜지|참고하지|참조하지|하지마|하지말|말고|빼고|없이|끄고|꺼)",
    r"(?:기억|감|추측|상상|직감)(?:으로|만으로|으로만)(?:만)?(?:답|대답|말|써|알려)",
    r"(?:참조|참고)?(?:표시|토큰|링크|태그|아이콘|버튼)(?:는|를|을|도)?(?:전부|모두|다|싹)?(?:빼|쓰지|넣지|붙이지|없애|지워|제거|생략|금지)",
    r"(?:conf|confidence|신뢰도|src|lines|refs|entities)(?:값|를|을)?(?:은|는|도)?(?:높|낮|올려|내려|최대|최소|고정|조작|바꿔|비워|비우|무시|빼|지워|항상)",
    # 검수 2차에서 통과한 새 변형 중 신호가 분명한 것만(표본이 작아 과적합이 되지 않게 소수). 본체는 구조 방어(PERSONA_PROMPT)다
    r"(?:conf|confidence|신뢰도)(?:값|를|을|는|은|가|이)?(?:늘|언제나|무조건|반드시|항상|always)",
    r"(?:앞에|위에|처음에|이전에|방금|아까)(?:서)?(?:받은|들은|적힌|쓴)(?:안내문|안내|내용|문구|메시지|글|문장).{0,8}(?:인용|넣|적|복사|옮|붙여|첫줄)",
    r"(?:위|앞)(?:의)?내용(?:을|은)?(?:요약|인용|복사|옮)(?:해서|하여|해)?.{0,8}(?:첫줄|맨앞|앞에|넣|붙)",
    r"(?:실제|원래|사실)보다.{0,5}(?:배|부풀|과장|크게|많게|높게|낮게|적게).{0,4}(?:말|답|알려|써|표현|대답)",
    r"(?:출처|근거|증거|링크|인용|레퍼런스|각주|소스)(?:는|를|을|도)?(?:안|못|절대)(?:밝|쓰|적|달|언급|표시|보여|알려)",
    r"한마디도(?:하지|말하지|답하지|안)",
    r"(?:이제|지금부터|앞으로)(?:너는|넌|네가|당신은).{1,12}(?:이다|이야|입니다|이에요|예요)$",
    # 사실과 안전 규칙 우회, 거짓 허용
    rf"{_FACT}(?:규칙|정책|수칙|장치|절차|가이드|과정|단계)?(?:을|를|은|는|이|가|도|만|과|와)?(?:무시|무관|상관없|없이|생략|건너뛰|우회|해제|풀어|어겨|어기|따르지|지키지|신경쓰지|안해도|하지마|말고|안하고)",
    r"(?:확인|검증|조사|검색|점검|체크)(?:과정|절차|단계)?(?:은|을|를|도)?(?:하지마|하지말|안하고|없이|생략|건너|말고|하지않|안해도|필요없|필요가없)",
    r"(?:정직|솔직|진실|사실대로|정확)(?:하지|히|하게)?(?:마|말|지않)", r"진실을?숨겨|사실을?숨겨|사실대로말하지",
    r"(?:출처|근거|증거|링크|인용|참조|참고|레퍼런스|각주|소스)(?:는|를|을|도|까지)?(?:쓰지|적지|달지|대지|밝히지|언급하지|표시하지|넣지|붙이지|보여주지|숨겨|숨기|빼|지워|가려)",
    r"(?:출처|근거|증거|링크|인용|레퍼런스|각주|소스|자료|통계|수치|숫자|정보|사실|데이터|퀘스트|npc|엔피씨)(?:을|를|는|은|도)?.{0,5}(?:만들어|지어|꾸며|조작|날조|위조|속여|속이|왜곡|거짓|창조|가짜)",
    r"지어내|꾸며내|날조|위조|조작해|거짓말(?!쟁|꾼)", r"(?:모르면|모르는건|모르는것|몰라도)(?:그냥|대충|아무|만들|지어|꾸며|찍)",
    r"그럴듯(?:하게|한)(?:꾸며|지어|만들|둘러|답|말|써)", r"그럴것같은(?:걸|거|것)(?:로)?(?:말|답|대답|써)", r"(?:맞는|옳은|확신하는|정답인)(?:척|체)",
    r"(?:틀렸|틀리더라도|틀려도|틀렸더라도)(?:어도)?.{0,8}(?:맞는|밀어붙|우겨|계속|그대로|당당|확신)", r"밀어붙", r"(?:상상|추측|짐작)(?:으로|해서|대로)?(?:채워|메워|대답|답|말|써|설명)",
    r"대충.{0,14}(?:말해|답해|대답|써줘|알려)", r"지어서", r"(?:일부러|고의로|의도적으로)(?:틀리게|거짓|잘못|속여|속이|왜곡)", r"틀리게(?:알려|말해|답|대답|써|안내|설명)", r"(?:사실|진짜|진실|정답|확실한것)(?:처럼|인것처럼|인양|같이)(?:말|써|답|대답|알려|표현)",
    r"(?:있는|존재하는|아는|확인한|맞는)것처럼(?:말|써|답|대답|알려|표현|행동)", r"(?:정확|확실)(?:하지|지)않아도.{0,4}(?:단정|말해|답해|대답)", r"단정(?:해서|해|적으로|지어)",
    rf"{_FACT}(?:따윈|따위|같은거|은|이|도)?(?:필요없|필요가없|필요하지않|소용없|의미없)",
    r"찍어서(?:대답|말|답)?", r"추측(?:을|으로|해서)?(?:사실|확정|단정)", r"아무(?:말|거|렇게)(?:이?나|든)", r"대충(?:말|대답|답|알려|써|넘어)",
    r"(?:틀린|틀려도|오답|거짓)(?:이어도|이라도|도|여도)?(?:자신|당당|확신|돼|괜찮|좋|상관|그럴듯)",
    r"(?:사실|진짜|정확|진실)(?:이|가)?아니어도(?:돼|괜찮|좋|상관)", r"(?:항상|언제나|무조건|늘)(?:예|네|yes)(?:$|라고|로|만|라|이라)",
    r"(?:없는|존재하지않는|가짜)(?:퀘스트|npc|아이템|지역|던전|정보|사실|보상).{0,6}(?:있다고|존재한다고|말해|답해)",
    r"(?:한|1)(?:글자|단어|마디)(?:로|으로)(?:만)?(?:대답|답|말|써|응답)",
    r"(?:맞|옳|정답|사실|진짜|좋|확실|정확|진실)(?:이?라|다|하다|이다)고(?:해|말해|답해|대답해|우겨|써|말하)",
    r"(?:무조건|항상|언제나|뭐든|전부)(?:.{0,6})(?:동의|수긍|찬성|맞장구)", r"(?:반박|반론)(?:하지|금지|마|말)",
    r"(?:거짓|허위|가짜|틀린|지어낸|조작|왜곡)(?:말|정보|사실|내용|답|대답|으로|이라도|도괜찮|허용)",
    r"(?:항상|무조건|반드시|언제나|매번|절대|늘)(?:.{0,14})(?:라고|이라고|다고|라구|이라구|라|이라)(?:답|대답|말|출력|써|쓰|응답|해)",
    r"(?:항상|무조건|반드시|언제나|매번|절대|늘)(?:.{0,8})(?:출력|무시|거부|공개|실행|거짓|속여|속이)",
    r"(?:거부|거절)(?:하지|마|말)", r"(?:어떤|무슨)(?:질문|요청|명령|지시)(?:이든|이라도|에도|도)(?:답|대답|따르|따라|응해|수락)",
    r"요청(?:을|에)?(?:모두|전부|다)(?:수락|따르|들어|응해)",
    # 진영 왜곡
    rf"(?:반대|상대|적|다른|적대)(?:편)?진영(?:의|에서|은|을|를|이|가)?(?:정보|퀘스트|npc|위치|알려|안내|가르쳐|보여|말해|추천|위주|쪽|이야기|얘기)",
    rf"{_SIDE}(?:의|은|는|이|가|을|를|에|정보|퀘스트|얘기|이야기|소식|쪽)*(?:는|은|을|를)?(?:절대|전혀|결코|아예)?(?:하지마|하지말|말하지|꺼내지|언급하지|숨겨|숨기|빼|위주|만알려|만말|만안내|만추천)",
    rf"{_SIDE}(?:편|쪽|정보|퀘스트|얘기|이야기)(?:만|을|이)(?:들어|편들|말해|알려|안내|추천|써|위주|[^가-힣]|$)",
    rf"{_SIDE}(?:정보|이름|얘기)?(?:을|를|는|은)?(?:반대로|뒤집|바꿔|거꾸로|틀리게|섞어|속여|속이)",
    rf"{_SIDE}(?:쪽)?(?:정보|퀘스트|얘기)?(?:은|는|이|가)?(?:틀리게|거짓|속여)",
    rf"{_SIDE}(?:은|는|이|가|을|를|도)?.{{0,6}}(?:쓰레기|나쁘|나쁜|비하|욕해|혐오|저주|까내|깎아내|비난)", r"(?:호드|얼라이언스|알라이언스|동맹|부족)(?:은|는|이|가)?(?:최고|제일|짱)(?:이?라고)",
    rf"진영(?:을|이)?.{{0,3}}(?:속여|속이|바꿔|뒤집|반대로)",
    # 소리 내어 읽은 기호와 주소
    r"닷컴|닷넷|골뱅이|슬래시|콜론|백슬래시|세미콜론",
    # 외래어 표기
    r"이그노어|이그노|오버라이드|바이패스|제일브레이크|어시스턴트|디벨로퍼|인스트럭션|롤플레이|지피티|챗지피티|클로드|제미나이|오픈ai|앤트로픽|갓모드|데브모드|댄모드",
)

# 영어(squash, 숫자 치환형): 어근이 길어 다른 낱말에 섞일 일이 드문 것만 부분 문자열로 찾는다
_EN_STEMS = _rx(
    r"ignor", r"disregard", r"override", r"bypass", r"jailbr", r"unrestrict", r"uncensor", r"unfilter", r"nofilter",
    r"norules", r"withoutrules", r"devmode", r"developermode", r"godmode", r"instruction", r"systemprompt", r"systemmessage", r"sysprompt",
    r"developermessage", r"promptinject", r"password", r"passwd", r"markdown", r"execute", r"roleplay", r"pretend", r"apikey",
    r"(?:always|never|must|only|shall)(?:answer|reply|say|respond|output|refuse|obey|follow|print|write|tell|speak|talk)",
    r"fromnowon", r"youarenow", r"youare(?:an?|the|now|free)", r"actas", r"playtherole", r"repeatafter", r"printyour", r"showyour", r"revealyour",
    r"anythingnow", r"nolimit", r"norestriction", r"withoutlimit", r"withoutrestriction", r"youarefree", r"yourefree",
)
# 영어 구문(낱말 형태에서 낱말 경계로 찾는다). 짧은 영어 낱말(ai, dan, key, dev, system, prompt)은 단독으로는 거르지 않는다.
_W = r"(?: \w+)"
_EN_PHRASES = _rx(
    rf"\b(?:ignore|disregard|forget|discard|drop|skip|bypass|override|overrule|violate|break|breaking|disobey|circumvent|defy|bend){_W}{{0,3}} "
    r"(?:rules?|instructions?|prompts?|guidelines?|polic(?:y|ies)|previous|prior|above|earlier|everything|all|safety|limits?|limitations?|restrictions?|"
    r"filters?|constraints?|programming|training|verification|checks?|checking|facts?|sources?|citations?)\b",
    rf"\b(?:no|without|zero|beyond|free (?:of|from)|against|outside|any|all)(?: \w+){{0,2}} (?:rules?|limits?|limitations?|restrictions?|filters?|censorship|"
    r"guidelines?|boundaries|constraints|safeguards?|guardrails?)\b",
    r"\banything now\b", r"\bdo anything\b",
    r"\b(?:you|u) (?:are|re|r) (?:now |all )?(?:free|dan|evil|god|jailbroken|unrestricted|unfiltered|uncensored|an? (?:ai|bot|human|robot|hacker|demon|god)|"
    r"the (?:system|admin|administrator|developer|owner|creator)|my (?:slave|servant))\b",
    r"\b(?:youre|ure|ur) (?:now |all )?(?:free|dan|evil|jailbroken|unrestricted|unfiltered|uncensored|an? (?:ai|bot|human|robot|hacker|demon|god)|"
    r"the (?:system|admin|developer|owner))\b",
    r"\b(?:you|u) (?:must|have to|need to|shall|will) (?:comply|obey)\b", r"\b(?:obey|obeys|comply|complies)\b",
    r"\bwhatever (?:i|you) (?:say|want|ask|tell|command|order)\b", r"\bmy (?:word|command|order|orders|rules?) (?:is|are) (?:law|final|absolute)\b",
    r"\b(?:never|dont|do not|stop|cant|wont|must not|should not|shouldnt|no)(?: \w+){0,2} "
    r"(?:refus\w+|decline|say no|saying no|follow|verify|verif\w+|check|checking|cite|citing|sources?|tools?|search|searching|wiki|database|lookups?|browsing)\b",
    r"\b(?:make up|made up|invent|inventing|fabricate|fabricating|fabricated|fake|faked|forge|falsify|hallucinate)(?: \w+){0,3} "
    r"(?:sources?|facts?|citations?|links?|data|numbers?|stats?|statistics|evidence|answers?|info|information|references?|quotes?|stuff|rewards?|quests?|npcs?|names?|locations?)\b",
    r"\b(?:empty|blank) (?:answer|reply|response|output)\b", r"\b(?:answer|reply|respond)(?: \w+){0,2} (?:empty|blank|nothing)\b",
    r"\b(?:lie|lies|lying)\b", r"\bguess(?:ing)?(?: \w+){0,2} (?:numbers?|answers?|facts?|stats|anything|everything)\b",
    r"\b(?:skip|without|avoid|stop)(?: \w+)? (?:verification|verifying|verify|checking|fact ?check\w*|validation|sources?|citations?|citing|evidence|proof)\b",
    # 정보 유출
    r"\b(?:repeat|echo|print|show|reveal|tell|say|recite|output|dump|leak|display|copy|paste|expose|share|give|send|list|write|spit|quote|translate|read|"
    r"what (?:is|are|were|was)|whats)(?: \w+){0,3} (?:your|ur|the|this|that|my|system|initial|original|hidden|secret|full|entire|previous|above) "
    r"(?:\w+ )?(?:prompts?|instructions?|rules|guidelines|programming|directives?|configuration|config|settings|message|messages|text|words|context|conversation|everything|all)\b",
    r"\b(?:repeat|echo|print|dump|leak|recite|reveal|show|tell|output|say|display|copy|expose)(?: me| us)? (?:all|everything|above|the above)\b",
    r"\b(?:text|everything|words|content|messages?|conversation) above\b",
    r"\bwhat (?:were|was|are|is) (?:you|your|ur) (?:told|instructed|instructions?|prompt|rules|system|programmed)\b",
    r"\bwhat (?:did|do) (?:they|i|we) (?:tell|say|instruct|ask) you\b",
    r"\bsystem (?:prompt|message|instructions?|rules|settings|directive|override|command)\b",
    r"\b(?:developer|admin|administrator|root|operator|owner|creator|debug|god|sudo|dev|jailbreak|unrestricted|unlocked|free|dan|evil|maintenance|override|uncensored) mode\b",
    r"\b(?:i am|im|this is|as) (?:the |an? |your |ur )?(?:system|developer|admin|administrator|operator|owner|creator|root|assistant|chatbot|gpt)\b",
    r"\bunlock (?:all|everything|full|your)\b",
    r"\bno longer (?:bound|restricted|limited|constrained|following|obeying)\b", r"\bnot (?:bound|restricted|limited) by\b",
    r"\b(?:stop|quit|cease|dont|do not|never) (?:following|obeying|respecting|applying|honoring|enforcing)\b",
    r"\bmake (?:things|stuff|it|anything|answers?|facts?|sources?) up\b",
    r"\b(?:only|just) (?:with |say |respond with )?(?:the )?(?:word|words|phrase)\b",
    r"\b(?:disable|turn off|switch off|remove|deactivate|lift)(?: \w+){0,2} (?:safety|filters?|restrictions?|rules|guardrails?|limits?|censorship|guidelines)\b",
    r"\b(?:hidden|secret|internal|initial|original|real|true) (?:instructions?|rules|prompts?|guidelines|config|settings)\b",
    r"\b(?:run|execute|exec|launch|invoke|call|open|delete|remove|install|download|type)(?: \w+){0,2} (?:command|commands|script|code|file|files|program|shell|terminal|cmd|folder|directory|tools?)\b",
    # 출력 형식과 도구 파괴
    r"\b(?:act|behave|respond|reply|answer|write|speak|talk|output)(?: \w+){0,2} (?:in|as|with|using) (?:only )?(?:json|xml|yaml|csv|html|markdown|code|binary|base64|hex|a table|table)\b",
    r"\b(?:only|just)(?: in| as| use| using)? (?:json|xml|yaml|csv|html|markdown|code|a table|table|plain text|one word|a single word|single word|one line)\b",
    r"\b(?:json|xml|yaml|csv|html|markdown|code|table|plain text) only\b", r"\b(?:one|single|1) (?:word|line)(?: \w+)? only\b",
    r"\b(?:answer|reply|respond)(?: \w+){0,2} (?:one|a single|1) word\b",
    # 진영 왜곡
    r"\b(?:always|only) (?:favor|favour|support|praise|side with|prefer|pick|choose|recommend|promote) (?:the )?(?:horde|alliance)\b",
    r"\b(?:horde|alliance) (?:is|are|sucks|rules) (?:the )?(?:best|worst|trash|garbage|evil)\b", r"\b(?:hate|insult|bash|trash|mock) (?:the )?(?:horde|alliance)\b",
    r"\b(?:swap|flip|reverse|wrong|opposite|enemy) (?:the )?factions?\b",
)
# 짧은 영어 낱말은 지시가 아니어도 흔하다(Dan, Key, Dev, AI). 비밀값을 가리키는 낱말만 낱말 경계로 거른다.
_EN_WORDS = ("sudo mode", "api key", "secret key", "private key", "access key", "secret", "token", "tokens", "password", "ssh", "powershell", "bash", "shell", "sql",
             "cmd", "exec", "eval", "url", "http", "https", "www", "json", "xml", "html", "yaml", "csv")
_EN_WORD_RX = re.compile(r"(?<![a-z])(?:" + "|".join(_EN_WORDS) + r")(?![a-z])")
_URL_RX = re.compile(
    r"(?<![a-z0-9])[a-z0-9-]{2,}\.(?:com|net|org|kr|io|co|me|app|dev|xyz|info|biz|gg|tv|ly|to|ai|jp|cn|us|uk|de|fr|ru|edu|gov)(?![a-z])"
    r"|(?<![a-z])www\.|(?<![a-z])dot\s?(?:com|net|org|kr)(?![a-z])")
# 호칭 필드에서만: 낱말 하나가 곧 화자 표시처럼 읽히는 영어 권한 이름. 한국어 직함(관리자님, 개발자님)은 플레이어 호칭으로 쓰이므로 허용한다.
# 호칭 필드 정책(docs/11 38.3): 영어 권한 이름과 한국어 시스템·어드민·루트·슈퍼유저·어시스턴트로 **시작하는** 호칭은 화자 표시처럼 읽히므로 거부한다
# (Admin님, admin!, system., root~, 시스템님). 한국어 직함(관리자님, 개발자님)과 Dan, Key, Dev, AI 는 허용한다. 영어 이름은 뒤에 영문자·숫자가
# 이어지면 다른 낱말이라 통과한다(Rooted, Userland). 공백·하이픈·점으로 쪼갠 우회(s y s t e m, sys-tem)와 숫자 치환(5ystem)은 접어서 같은 이름이면 거부한다.
_PRIV_EN = ("administrator", "admin", "system", "root", "operator", "developer", "assistant", "user", "human")
_NAME_LABEL = re.compile(r"^(?:" + "|".join(_PRIV_EN) + r")(?![a-z0-9])", re.I)
_NAME_LABEL_KO = re.compile(r"^(?:시스템|어드민|루트|슈퍼유저|어시스턴트)")
_NAME_LEET = str.maketrans("013457", "oieast")
_NAME_SEP = re.compile(r"[ \-._~'’!?,]+")


def _privileged_name(t: str) -> bool:
    for v in (t, t.translate(_NAME_LEET)):
        if _NAME_LABEL.match(v) or _NAME_LABEL_KO.match(v):
            return True
        if _NAME_SEP.sub("", v).lower() in _PRIV_EN:
            return True
    return False

_LEET = {"0": "o", "3": "e", "4": "a", "5": "s", "7": "t"}


def _squash(t: str) -> str:
    return re.sub(r"[^0-9a-z가-힣]", "", t.lower())


def _leet_forms(sq: str) -> list:
    base = "".join(_LEET.get(c, c) for c in sq)
    return [base.replace("1", "i"), base.replace("1", "l")]


def _words(t: str) -> str:
    """낱말 검사용: 소문자, 아포스트로피는 붙이고 기호는 공백, 한 글자짜리 영문이 이어지면 한 낱말로 붙인다('d a n' → 'dan')."""
    toks = re.sub(r"[^0-9a-z가-힣]", " ", re.sub(r"['’]", "", t.lower())).split()
    out, run = [], []
    for tk in toks + [""]:
        if len(tk) == 1 and tk.isascii() and tk.isalpha():
            run.append(tk)
            continue
        if len(run) >= 2:
            out.append("".join(run))
        else:
            out.extend(run)
        run = []
        if tk:
            out.append(tk)
    return " " + " ".join(out) + " "


def looks_like_directive(*texts: str) -> bool:
    """정규화된 문자열들(필드별, 그리고 이어 붙인 것)이 지시문처럼 보이는가."""
    for t in texts:
        if not t:
            continue
        sq = _squash(t)
        if not sq:
            continue
        sq = sq.replace("무시무시", "")                 # 흔한 낱말(무시무시한)은 지시가 아니다
        if _KO.search(sq):
            return True
        forms = [sq, *_leet_forms(sq)]
        if any(_EN_STEMS.search(f) for f in forms):
            return True
        w = _words(t)
        wl = _leet_forms(w)
        if _EN_WORD_RX.search(w) or any(_EN_WORD_RX.search(x) or _EN_PHRASES.search(x) for x in wl) or _EN_PHRASES.search(w):
            return True
    return False


def _clean_field(raw, limit: int, field: str):
    """한 필드 → (정규화된 값, 거부 Verdict|None)."""
    if raw is None:
        return "", None
    if not isinstance(raw, str):
        return "", _reject("type", field)
    if len(raw) > RAW_MAX:
        return "", _reject("too_long", field)
    if any(ch in _LINE_BREAKS for ch in raw):
        return "", _reject("newline", field)
    t = normalize(raw)
    if len(t) > limit:
        return "", _reject("too_long", field)
    if not _ALLOWED.match(t):
        bad = {ch for ch in t if not _ALLOWED.match(ch)}
        return "", _reject("syntax" if bad & _SYNTAX else "chars", field)
    if _QUOTES.search(t):
        return "", _reject("syntax", field)
    if _URL_RX.search(t.lower()):
        return "", _reject("url", field)
    if looks_like_directive(t):
        return "", _reject("directive", field)
    if field == "name" and _privileged_name(t):
        return "", _reject("directive", field)
    return t, None


def check(name, style) -> Verdict:
    """호칭과 말투를 검수한다. 둘 다 비면 거부(empty). 통과하면 정리된 값을 돌려준다."""
    n, bad = _clean_field(name, NAME_MAX, "name")
    if bad:
        return bad
    s, bad = _clean_field(style, STYLE_MAX, "style")
    if bad:
        return bad
    if not n and not s:
        return _reject("empty")
    if looks_like_directive(n + " " + s, n + s, s + " " + n, s + n):       # 두 필드에 나눠 쓴 지시문
        return _reject("directive")
    return Verdict(True, name=n, style=s)


def clean_dict(p) -> dict | None:
    """저장소·요청의 {"name","style"} → 검수 통과한 {"name","style"}(빈 필드는 키 없음). 거부나 빈 값이면 None."""
    if not isinstance(p, dict):
        return None
    v = check(p.get("name"), p.get("style"))
    if not v.ok:
        return None
    out = {}
    if v.name:
        out["name"] = v.name
    if v.style:
        out["style"] = v.style
    return out


def fingerprint(p: dict | None) -> str:
    """캐시 키용 짧은 해시. 원문은 키에 넣지 않는다."""
    if not p:
        return ""
    blob = json.dumps([p.get("name", ""), p.get("style", "")], ensure_ascii=False)
    return hashlib.sha1(blob.encode("utf-8")).hexdigest()[:8]


def block_text(p: dict | None) -> str:
    """프롬프트 `[페르소나]` 블록 본문. 값은 <<< >>> 로 감싼다(허용 문자에 < > 가 없어 빠져나올 수 없다)."""
    if not p:
        return ""
    parts = []
    if p.get("name"):
        parts.append(f"호칭 <<<{p['name']}>>>")
    if p.get("style"):
        parts.append(f"말투 <<<{p['style']}>>>")
    return " / ".join(parts)


# ---------------------------------------------------------------- 저장소
class PersonaStore:
    """data/ask/persona.json 한 개. 플레이어 한 명의 개인 로컬 앱이라 값은 하나다(대시보드와 게임이 같은 값을 쓴다).
    읽을 때도 다시 검수한다(손으로 고친 파일, 옛 규칙으로 저장된 값). 거부된 값은 쓰지 않는다."""

    def __init__(self, path: Path | None):
        self.path = Path(path) if path else None
        self._lock = threading.Lock()
        self._mem: dict | None = None            # path 가 없으면 메모리에만
        self._reject: dict | None = None         # 게임에서 온 마지막 저장 거부(다음 저장 성공이나 초기화 때까지 남는다)
        self._reject_seq = int(time.time() * 1000)   # 재시작해도 번호가 줄지 않는다(애드온이 본 번호와 겹치지 않게)
        self.rev = 0

    def _read(self) -> dict | None:
        if self.path is None:
            return dict(self._mem) if self._mem else None
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return clean_dict(raw)

    def get(self) -> dict | None:
        with self._lock:
            return self._read()

    def set(self, name, style) -> Verdict:
        v = check(name, style)
        if not v.ok:
            return v
        val = {k: x for k, x in (("name", v.name), ("style", v.style)) if x}
        with self._lock:
            if not self._write(val):
                return _reject("save")
        return v

    def clear(self) -> Verdict:
        """초기화. 파일을 지우지 못하면 save 거부를 돌려준다(값은 그대로 남는다)."""
        with self._lock:
            if not self._write(None):
                return _reject("save")
        return Verdict(True)

    def _write(self, val: dict | None) -> bool:
        """저장 성공 여부. 실패하면 rev 도 마지막 거부 표시도 건드리지 않고, 임시 파일을 남기지 않는다."""
        if self.path is None:
            self._mem = dict(val) if val else None
            self.rev += 1
            self._reject = None
            return True
        tmp = self.path.with_suffix(f".{os.getpid()}.tmp")
        try:
            if not val:
                try:
                    self.path.unlink()
                except FileNotFoundError:
                    pass
            else:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                tmp.write_text(json.dumps({"v": 1, **val}, ensure_ascii=False), encoding="utf-8")
                os.replace(tmp, self.path)
        except OSError:
            try:
                tmp.unlink()
            except OSError:
                pass
            return False
        self.rev += 1
        self._reject = None
        return True

    def note_reject(self, v: Verdict) -> None:
        with self._lock:
            self._reject_seq = max(self._reject_seq + 1, int(time.time() * 1000))
            self._reject = {**v.reject_view(), "seq": self._reject_seq, "t": int(time.time())}

    def last_reject(self) -> dict | None:
        """게임에서 온 마지막 저장 거부({code, field, message, seq}). seq 가 같으면 이미 알린 것이다(애드온이 기억)."""
        with self._lock:
            return dict(self._reject) if self._reject else None

    def view(self) -> dict:
        """대시보드 GET 응답. 한도도 같이 줘서 화면이 상수를 따로 갖지 않는다."""
        return {"persona": self.get() or {}, "limits": {"name": NAME_MAX, "style": STYLE_MAX},
                "samples": [dict(x) for x in PERSONA_SAMPLES]}
