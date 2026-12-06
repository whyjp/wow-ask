"""답변 줄 후처리: 모델이 같은 참조 토큰을 두 번 쓴 것을 하나로 줄인다. 표준 라이브러리만 쓴다.

화면에서 `{q:ID}` 토큰은 이름, 레벨, 위치까지 함께 보여 주므로 토큰 바로 뒤에 같은 토큰이나 이름, 레벨을 다시 쓰면 같은 항목이 두 번 보인다.
프롬프트가 이를 금지하지만 모델이 가끔 어긴다. 실제 사례(2026-12-03):
    `{g:344} {g:344}입니다`            -> `{g:344}입니다`
    `{q:19} ({q:19}, 레벨 25)은`      -> `{q:19}은`
뜻이 달라지는 경우는 건드리지 않는다: 서로 다른 토큰, 토큰 뒤 괄호 안의 다른 내용, 줄 안의 다른 위치에 한 번 더 나온 같은 토큰.
"""
import re

_TOK = r"\{[a-z]:[^{}\r\n]{1,60}\}"
# 같은 토큰 바로 뒤(공백만 사이)에 같은 토큰이 이어지거나, 괄호 안에 그 토큰(과 선택적 ', 레벨 N')만 다시 나오는 경우
_DUP = re.compile(
    r"(" + _TOK + r")[ \t]*(?:\([ \t]*\1(?:[ \t]*,[ \t]*(?:레벨|Lv\.?)[ \t]*\d+)?[ \t]*\)|\1)+")


def dedupe_refs(line):
    """줄 안에서 바로 이어 반복된 같은 참조 토큰을 하나로 줄인다. 문자열이 아니면 그대로 돌려준다."""
    if not isinstance(line, str) or "{" not in line:
        return line
    prev = None
    while prev != line:                     # 세 번 이상 이어진 경우까지
        prev = line
        line = _DUP.sub(r"\1", line)
    return line


# ---------------------------------------------------------------------------------------------------------------------
# 들여쓰기(하위 항목) 정규화
#
# 모델이 쓰는 문법(가장 단순): 항목 줄('· ' 또는 '1) ')의 앞에 공백 두 칸을 붙이면 하위 항목(최대 2단계).
# 줄 앞 공백은 sanitize(clean_text 포함)와 finalize_refs 의 strip() 에서 사라지므로 공백에 기대지 않는다.
# 표준형(슬롯으로 나가는 형태)은 줄 머리에 '>' 를 단계 수만큼 붙인다: 1단계 '>· 세부', 2단계 '>>1) 세부'.
# '>' 는 sanitize, strip, 슬롯 인코딩(lua_str), 애드온 CleanLines 를 모두 그대로 통과하고, 옛 애드온에서는 '>' 가 보일 뿐 깨지지 않는다.
# 단계 0(들여쓰기 없음)의 줄 표현은 바뀌지 않는다: 헤딩, 문장, 이미 표준형인 '· ', '1) ' 줄은 그대로다.
# ---------------------------------------------------------------------------------------------------------------------
MAX_LEVEL = 2
_BULLET = re.compile(r"^[·•●○▪◦‣∙*\-–][ \t\u00a0\u3000]+(?=\S)|^[·•●▪](?=[^\s·•●▪])")
_NUMBER = re.compile(r"^\(?(\d{1,2})(?:\)[ \t\u00a0\u3000]*|\.[ \t\u00a0\u3000]+)(?=\S)")
_LEAD_GT = re.compile(r"^(>+)(?=(?:\d{1,2}\)|·))")   # 표준형 접두: 바로 뒤에 표준 표지가 올 때만 단계로 읽는다(">= 10", "> 5" 같은 문장은 원문 유지). 4개 이상은 2단계로 상한
_LEAD_WS = re.compile(r"^[ \t\u00a0\u3000]*")


def _indent_width(ws: str) -> int:
    """앞 공백의 폭: 공백 1, 전각 공백 2, 탭은 다음 4의 배수 칸."""
    w = 0
    for ch in ws:
        if ch == "\t":
            w = (w // 4 + 1) * 4
        elif ch == "\u3000":
            w += 2
        else:
            w += 1
    return w


def _split_marker(body: str):
    """줄 본문 앞의 항목 표지를 표준형('· ' 또는 'N) ')으로 바꿔 (표지, 나머지)로 돌려준다. 표지가 없으면 None."""
    m = _NUMBER.match(body)
    if m:
        return f"{int(m.group(1))}) ", body[m.end():]
    m = _BULLET.match(body)
    if m:
        return "· ", body[m.end():]
    return None


def normalize_indent(lines):
    """줄 목록을 단계가 반영된 표준형으로 바꾼다. 줄 수와 순서는 그대로고 문자열이 아닌 원소는 건드리지 않는다. 같은 입력에 다시 적용해도 같다.

    - 항목 줄(표지가 있는 줄)만 단계를 갖는다. 앞 공백 폭을 답 전체의 항목 줄끼리 오름차순으로 순위를 매겨 0, 1, 2단계로 본다
      (탭, 두 칸, 네 칸, 섞어 쓰기 모두 같은 결과). 가장 얕은 항목 줄이 0단계라 모든 항목이 같은 깊이로 들여쓰였으면 단계는 0이다.
    - 이미 표준형('>' 접두)인 줄은 그 단계를 따른다(캐시된 답, 두 번 정리).
    - 표지 변형('-', '*', '•', '1.', '(1)' 등)은 '· ' 와 'N) ' 로 고친다. 헤딩과 문장 줄은 원문 그대로 둔다('>' 로 시작해도 바로 뒤에 표준 표지가 없으면 단계로 읽지 않는다).
    """
    if not isinstance(lines, list):
        return lines
    parsed = []                                    # (원문 또는 None, 명시 단계 또는 None, 폭, 표지, 본문)
    widths = set()
    for raw in lines:
        if not isinstance(raw, str):
            parsed.append((raw, None, 0, None, None))
            continue
        g = _LEAD_GT.match(raw)
        explicit = min(len(g.group(1)), MAX_LEVEL) if g else None
        rest = raw[g.end():] if g else raw
        ws = _LEAD_WS.match(rest)
        width = _indent_width(ws.group(0))
        body = rest[ws.end():]
        mk = _split_marker(body)
        if mk is None:
            parsed.append((raw, None, 0, None, None))      # 문장, 헤딩: 원문 그대로
            continue
        if explicit is None:
            widths.add(width)
        parsed.append((None, explicit, width, mk[0], mk[1]))
    rank = {w: min(i, MAX_LEVEL) for i, w in enumerate(sorted(widths))}
    out = []
    for raw, explicit, width, marker, body in parsed:
        if marker is None:
            out.append(raw)
            continue
        lv = explicit if explicit is not None else rank.get(width, 0)
        out.append(">" * lv + marker + body)
    return out


_EMPTY_ITEM = re.compile(r"^>*(?:[·•-]|\d{1,2}\))?\s*$")


def is_empty_item(line) -> bool:
    """내용 없이 항목 표지만 남은 줄('·', '>· ', '2)')이거나 빈 줄이면 True. 참조 토큰이 지워진 자리에서 생긴다."""
    return isinstance(line, str) and bool(_EMPTY_ITEM.match(line.strip()))
