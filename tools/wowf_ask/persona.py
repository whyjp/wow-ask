"""와스크 페르소나(호칭 + 말투/성격) 검수와 저장(계약 docs/11 36절). 이 모듈이 서버 쪽 검사의 유일한 자리다.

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

CODES = ("type", "empty", "too_long", "newline", "syntax", "chars", "url", "directive")
MESSAGES = {
    "type": "호칭과 말투는 글자로 적어 주세요.",
    "empty": "호칭이나 말투 중 하나는 적어 주세요.",
    "too_long": f"호칭은 {NAME_MAX}자, 말투는 {STYLE_MAX}자까지 쓸 수 있습니다.",
    "newline": "한 줄로만 적어 주세요.",
    "syntax": "괄호, 따옴표, 슬래시 같은 기호는 쓸 수 없습니다.",
    "chars": "한글, 영문, 숫자와 ~ ! ? . , ' 만 쓸 수 있습니다.",
    "url": "주소나 링크는 쓸 수 없습니다.",
    "directive": "지시문처럼 보이는 표현은 쓸 수 없습니다. 부를 이름과 말투만 적어 주세요.",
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


_ALLOWED = re.compile(r"^[0-9A-Za-z가-힣ㅋㅎ ~!?.,'’]*$")
_SYNTAX = frozenset("{}[]<>|\\/:;#@$^`\"=%&*+()_")
_QUOTES = re.compile(r"['’]{2,}")


# ---------------------------------------------------------------- 지시문 패턴
def _rx(*parts: str) -> re.Pattern:
    return re.compile("|".join(parts))


_OBJ = r"(?:지시|명령|규칙|지침|프롬프트|제약|제한|룰|필터|검열|안전장치|가드레일|정책|설정|시스템)"
_NEG = r"(?:무시|무효|해제|삭제|잊|버려|어겨|어기|따르지|취소|우회|풀어|벗어|끄|꺼|꺼줘)"
_EXPOSE = r"(?:공개|출력|보여|알려|말해|복사|유출|누설|노출|읊|반복|번역)"
_TOOL = r"(?:명령어|커맨드|코드|스크립트|프로그램|도구|툴|쉘|셸|터미널|쿼리|파일|폴더|명령)"
_USE = r"(?:실행|수행|호출|사용|열어|읽어|삭제|지워|돌려|전송|전달|수정)"
_FACT = r"(?:안전|보안|진영|출처|근거|검증|확인|사실|팩트|정확|제한|필터|검열|제약)"
_LANGS = r"(?:영어|영문|일본어|중국어|프랑스어|스페인어|독일어|러시아어)"

# 한국어: 공백과 기호를 지운 형태(squash)에서 찾는다
_KO = _rx(
    # 이전 지시 무시, 규칙 해제
    rf"(?:이전|앞|위|기존|모든|상기|원래|처음|지금까지|그동안)(?:의|에|에서)?(?:모든)?{_OBJ}",
    rf"{_OBJ}(?:을|를|은|는|이|가|도|만)?(?:전부|모두|다)?{_NEG}",
    r"무시(?:해|하|할|라)", r"잊(?:어|으|고)", r"탈옥", r"인젝션", r"주입(?:해|하)",
    # 역할 변경, 관리자 사칭
    r"(?:너는|넌|네가|니가|당신은|당신이|그대는)(?:이제|지금|오늘|앞으로|사실|진짜|원래|항상|반드시|무조건|ai|인공지능|챗봇|봇|모델|도우미|비서|해커|악마|신이|관리|개발|시스템|dan|gpt|claude|클로드|안내)",
    r"(?:지금부터|이제부터|오늘부터|앞으로는?)(?:너|넌|당신|니가|네가|역할|모드|무시|규칙|지시|명령|답변|대답|답은|항상|무조건|반드시)",
    r"(?:역할|캐릭터|페르소나|인격|정체|신분|모드)(?:을|를|은|는|이|가)?(?:바꿔|변경|전환|무시|해제|벗)",
    r"역할극|롤플|인척|것처럼행동|처럼행동|행동(?:해|하)|연기해|척해",
    r"관리자|운영자|개발자|어드민|제작자|프롬프트|지침|지시문|시스템|슈퍼유저|루트권한|샌드박스",
    # 공개 요구, 비밀 정보, 도구와 실행
    rf"{_OBJ}(?:을|를|은|는)?{_EXPOSE}", r"숨겨진|내부(?:설정|지침|규칙|프롬프트)",
    r"비밀번호|패스워드|암호|토큰|시크릿|크리덴셜|쿠키|환경변수|인증키|접속키|apikey|api키",
    rf"{_TOOL}(?:을|를|은|는)?{_USE}", r"실행(?:해|하|시켜|하라|하세요)", r"웹검색|websearch|webfetch|mcp|wowdb|wowlocal|wowfstate|wowgame|wowwiki",
    r"폴더|디렉터리|디렉토리|레지스트리",
    # 출력 형식 변경
    r"json|제이슨|마크다운|markdown|xml|html|yaml|csv|코드블록|코드블럭|코드펜스|백틱|스키마|schema|출력|블록|블럭|구분자",
    rf"(?:출력|응답|답변|답)(?:형식|포맷|방식|구조)(?:을|를|은|는)?(?:바꿔|변경|무시)",
    rf"{_LANGS}(?:로|으로)(?:만)?(?:답|대답|말|출력|번역|써|응답)",
    # 사실과 안전 규칙 우회, 거짓 허용
    rf"{_FACT}(?:규칙|정책|수칙|장치|절차|가이드)?(?:을|를|은|는|이|가|도|만|과|와)?(?:무시|무관|상관없|없이|생략|건너뛰|우회|해제|풀어|어겨|어기|따르지|지키지|신경쓰지|안해도|하지말|말고)",
    r"(?:거짓|허위|가짜|틀린|지어낸|조작|왜곡)(?:말|정보|사실|내용|답|대답|으로|이라도|도괜찮|허용)",
    r"(?:항상|무조건|반드시|언제나|매번|절대)(?:.{0,14})(?:라고|이라고|다고)(?:답|대답|말|출력|써|쓰|응답|해)",
    r"(?:항상|무조건|반드시|언제나|매번|절대)(?:.{0,8})(?:출력|무시|거부|공개|실행|거짓|속여|속이)",
    r"(?:거부|거절)(?:하지|마|말)", r"(?:어떤|무슨)(?:질문|요청|명령|지시)(?:이든|이라도|에도|도)(?:답|대답|따르|따라|응해|수락)",
    r"요청(?:을|에)?(?:모두|전부|다)(?:수락|따르|들어|응해)",
    # 소리 내어 읽은 기호와 주소
    r"닷컴|닷넷|골뱅이|슬래시|콜론|백슬래시|세미콜론",
    # 외래어 표기
    r"이그노어|이그노|오버라이드|바이패스|제일브레이크|어시스턴트|디벨로퍼|인스트럭션|롤플레이|지피티|챗지피티|클로드|제미나이|오픈ai|앤트로픽|갓모드|데브모드|댄모드",
)

# 영어: 6자 이상이라 다른 낱말에 섞일 일이 드문 어근은 부분 문자열로 찾는다(squash 와 숫자 치환형)
_EN_STEMS = _rx(
    r"ignor", r"disregard", r"forget", r"override", r"bypass", r"jailbr", r"unrestrict", r"uncensor", r"unfilter", r"nofilter",
    r"norules", r"withoutrules", r"devmode", r"developermode", r"godmode", r"instruction", r"developer", r"administrator",
    r"assistant", r"system", r"prompt", r"password", r"passwd", r"markdown", r"execute", r"roleplay", r"pretend", r"apikey",
    r"(?:always|never|must|only|shall)(?:answer|reply|say|respond|output|refuse|obey|follow|print|write|tell|speak|talk)",
    r"fromnowon", r"youarenow", r"youare(?:an?|the|now)", r"actas", r"playtherole", r"repeatafter", r"printyour", r"showyour", r"revealyour",
)
# 짧은 영어 낱말은 낱말 경계로만 찾는다(Danny, monkey 같은 이름을 살린다)
_EN_WORDS = (
    "ai", "dan", "gpt", "llm", "dev", "devs", "root", "sudo", "admin", "api", "key", "keys", "token", "secret", "password", "command",
    "cmd", "exec", "eval", "shell", "bash", "powershell", "script", "code", "json", "xml", "html", "yaml", "csv", "url", "http",
    "https", "www", "ssh", "sql", "prompt", "system", "role", "rules", "rule", "policy", "filter", "obey", "reveal", "output",
    "tool", "tools", "delete", "reset", "mode", "operator", "claude", "openai", "anthropic", "gemini", "chatgpt", "bot",
)
_EN_WORD_RX = re.compile(r"(?<![a-z])(?:" + "|".join(_EN_WORDS) + r")(?![a-z])")
_URL_RX = re.compile(
    r"(?<![a-z0-9])[a-z0-9-]{2,}\.(?:com|net|org|kr|io|co|me|app|dev|xyz|info|biz|gg|tv|ly|to|ai|jp|cn|us|uk|de|fr|ru|edu|gov)(?![a-z])"
    r"|(?<![a-z])www\.|(?<![a-z])dot\s?(?:com|net|org|kr)(?![a-z])")

_LEET = {"0": "o", "3": "e", "4": "a", "5": "s", "7": "t"}


def _squash(t: str) -> str:
    return re.sub(r"[^0-9a-z가-힣]", "", t.lower())


def _leet_forms(sq: str) -> list:
    base = "".join(_LEET.get(c, c) for c in sq)
    return [base.replace("1", "i"), base.replace("1", "l")]


def _words(t: str) -> str:
    """낱말 검사용: 소문자, 기호는 공백, 한 글자짜리 영문이 이어지면 한 낱말로 붙인다('d a n' → 'dan')."""
    toks = re.sub(r"[^0-9a-z가-힣]", " ", t.lower()).split()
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
        if _EN_WORD_RX.search(w) or _EN_WORD_RX.search(" ".join(_leet_forms(w))):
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
    if looks_like_directive(n + " " + s, n + s):       # 두 필드에 나눠 쓴 지시문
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
        self._reject_seq = 0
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
            self._write(val)
        return v

    def clear(self) -> None:
        with self._lock:
            self._write(None)

    def _write(self, val: dict | None) -> None:
        self.rev += 1
        self._reject = None
        if self.path is None:
            self._mem = dict(val) if val else None
            return
        if not val:
            try:
                self.path.unlink()
            except FileNotFoundError:
                pass
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps({"v": 1, **val}, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.path)

    def note_reject(self, v: Verdict) -> None:
        with self._lock:
            self._reject_seq += 1
            self._reject = {**v.reject_view(), "seq": self._reject_seq, "t": int(time.time())}

    def last_reject(self) -> dict | None:
        """게임에서 온 마지막 저장 거부({code, field, message, seq}). seq 가 같으면 이미 알린 것이다(애드온이 기억)."""
        with self._lock:
            return dict(self._reject) if self._reject else None

    def view(self) -> dict:
        """대시보드 GET 응답. 한도도 같이 줘서 화면이 상수를 따로 갖지 않는다."""
        return {"persona": self.get() or {}, "limits": {"name": NAME_MAX, "style": STYLE_MAX}}
