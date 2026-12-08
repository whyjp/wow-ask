"""답 정리: 문자열 정리, 구조화 답의 줄·보고서·출처 정리, 구조화 출력의 부분 필드 추적, 확정과 강등 규칙(하네스 쪽).

실행기가 준 정규 `final` 이벤트(또는 비스트리밍 봉투)를 결과 dict 로 바꾸는 규칙이 여기 있다. 프롬프트도 CLI 형식도 모른다.
`claude_runner` 가 이름을 다시 내보낸다.
"""
from __future__ import annotations

import json
import re

from wask.lines_clean import dedupe_refs, is_empty_item, normalize_indent

MAX_LINES = 16
MAX_BYTES = 8000
MAX_LINE_CHARS = 700
FAST_MAX_LINES = 6

_CTRL_ALL = re.compile(r"[\x00-\x1f\x7f\u2028\u2029]")
_NAME_OK = re.compile(r"[^\w\s'’\-·.,:()가-힣]", re.UNICODE)


def clean_text(s, n: int) -> str:
    """사용자·게임이 준 문자열 정리: 제어문자 제거, 공백 정리, 프롬프트 구분자 제거, 길이 제한."""
    s = _CTRL_ALL.sub(" ", str(s))
    s = s.replace("<<<", " ").replace(">>>", " ").replace("|", " ")
    s = re.sub(r"\s+", " ", s).strip()
    return s[:n]


def clean_name(s, n: int = 40) -> str:
    return re.sub(r"\s+", " ", _NAME_OK.sub(" ", clean_text(s, n))).strip()


def _num(v, lo, hi, default=None, cast=float):
    try:
        x = cast(v)
    except (TypeError, ValueError):
        return default
    return x if lo <= x <= hi else default


_CTRL = re.compile(r"[\x00-\x1f\x7f|]")


def sanitize(text: str) -> str:
    return _CTRL.sub(" ", text).strip()


_EN_GLOSS = re.compile(r"(?<=[가-힣])\s?\((?=[^()]*[a-z])[A-Z][A-Za-z0-9 '\-:,.!]{4,60}\)")


def strip_en_gloss(text: str) -> str:
    """한글 바로 뒤에 붙은 영어 원문 병기 '(Elwynn Forest)'를 제거한다. PvP, NPC 같은 짧은 약어(4자 이하)는 남긴다."""
    return _EN_GLOSS.sub("", text)


def _as_list(v) -> list:
    """스키마가 타입을 강제하지 않는 값: 리스트가 아니면 빈 리스트(문자열을 글자 단위로 돌지 않게)."""
    return v if isinstance(v, list) else []


def flat_text(v) -> str:
    """객체·배열 항목을 한 줄 문자열로 펼친다(값만, ' · '로 잇는다). 파이썬 repr 이 나가지 않게 한다."""
    if v is None or isinstance(v, bool):
        return ""
    if isinstance(v, (str, int, float)):
        return str(v)
    if isinstance(v, dict):
        v = list(v.values())
    if isinstance(v, list):
        return " · ".join(s for s in (flat_text(x) for x in v[:12]) if s.strip())
    return ""


def _cut_safe(s: str, cut: str) -> str:
    """s 를 잘라 cut 이 됐을 때 닫히지 않은 참조 토큰('… {q:1')이 끝에 남으면 그 '{' 앞에서 자른다."""
    if len(cut) >= len(s):
        return s
    i = cut.rfind("{")
    if i >= 0 and "}" not in cut[i:]:
        cut = cut[:i]
    return cut.rstrip()


def clamp_lines_n(lines: list) -> tuple[list[str], int]:
    """clamp_lines 와 같고, 잘린 줄 수(길이·바이트로 잘린 줄 + 16줄·바이트 한도로 버린 줄)를 함께 돌려준다."""
    src = normalize_indent(_as_list(lines))     # 하위 항목 들여쓰기를 '>' 접두 표준형으로(sanitize 가 앞 공백을 지우기 전에)
    out, total, cut_n = [], 0, max(0, len(src) - MAX_LINES)
    for k, raw in enumerate(src[:MAX_LINES]):
        if not isinstance(raw, str):
            raw = flat_text(raw)
        full = dedupe_refs(sanitize(str(raw)))     # 같은 참조 토큰 반복 정리(lines_clean.py)
        s = _cut_safe(full, full[:MAX_LINE_CHARS])
        was_cut = s != full
        cut_n += was_cut
        if not s or is_empty_item(s):
            continue
        b = s.encode("utf-8")
        if total + len(b) > MAX_BYTES:
            room = MAX_BYTES - total
            s = _cut_safe(s, b[:max(room, 0)].decode("utf-8", "ignore"))
            if s:
                out.append(s)
            cut_n += (not was_cut) + (min(len(src), MAX_LINES) - k - 1)
            break
        out.append(s)
        total += len(b)
    return out, cut_n


def clamp_lines(lines: list) -> list[str]:
    return clamp_lines_n(lines)[0]


def clean_report(rep) -> dict:
    """대시보드용 확장 정리. 게임으로는 전달하지 않는다. 모든 문자열은 정리하고 구조를 제한한다."""
    if not isinstance(rep, dict):
        return {}
    out = {}
    title = clean_text(flat_text(rep.get("title")), 60)
    if title:
        out["title"] = title
    head = clean_text(flat_text(rep.get("headline")), 140)
    if head:
        out["headline"] = head
    secs = []
    for sec in _as_list(rep.get("sections"))[:20]:
        if len(secs) >= 6:
            break
        if not isinstance(sec, dict):
            continue
        raw_items = sec.get("items")
        if isinstance(raw_items, str):
            raw_items = [raw_items]
        items = [clean_text(flat_text(x), 220) for x in _as_list(raw_items)[:8]]
        items = [x for x in items if x]
        heading = clean_text(flat_text(sec.get("heading")), 40)
        if heading and items:
            secs.append({"heading": heading, "items": items})
    if secs:
        out["sections"] = secs
    tb = _table(rep.get("table"))
    if tb:
        out["table"] = tb
    cav = [clean_text(flat_text(x), 160) for x in _as_list(rep.get("caveats"))[:4]]
    cav = [x for x in cav if x]
    if cav:
        out["caveats"] = cav
    return out


_LABEL = re.compile(r"^\[([^\[\]{}]{1,40})\]\s*")
_ITEM_MARK = re.compile(r"^>*(?:·|\d{1,2}\))\s*")


def _cut(s: str, n: int) -> str:
    return _cut_safe(s, s[:n])


def fill_report(rep: dict, lines: list) -> dict:
    """정리된 report 의 빈 headline·sections 를 정리된 lines 에서 결정적으로 채운다(모델이 report 를 비워도 같은 모양이 되게).
    headline: 첫 줄(앞의 '[소제목]'·항목 표지를 뗀 문장). sections: '[소제목] 요점' 줄마다 한 섹션(heading=소제목,
    items=요점과 다음 소제목 전까지의 줄, 항목 표지는 뗀다). 첫 줄과 첫 소제목 앞의 줄은 섹션에 넣지 않는다.
    모델이 채운 값은 그대로 두고 caveats·table·title 은 만들지 않는다. 한도는 clean_report 와 같다."""
    out = dict(rep or {})
    ls = [x for x in lines if isinstance(x, str) and x.strip()]
    if not ls:
        return out
    if not out.get("headline"):
        head = _ITEM_MARK.sub("", _LABEL.sub("", ls[0].strip()))
        if head:
            out["headline"] = _cut(head, 140)
    if not out.get("sections"):
        secs: list = []
        for x in ls[1:]:
            m = _LABEL.match(x)
            if m:
                if len(secs) >= 6:
                    break
                secs.append({"heading": _cut(m.group(1).strip(), 40), "items": []})
                x = x[m.end():]
            elif not secs:
                continue
            body = _ITEM_MARK.sub("", x.strip())
            if body and len(secs[-1]["items"]) < 8:
                secs[-1]["items"].append(_cut(body, 220))
        secs = [s for s in secs if s["heading"] and s["items"]]
        if secs:
            out["sections"] = secs
    return out


_SHAPE_LABEL = re.compile(r"^\[([^\[\]]{1,80})\]\s*")
_REF_TOKEN = re.compile(r"\{[a-z]:[^{}\r\n]{1,60}\}")


def _label_key(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().rstrip(":：").strip()


def _canon(text: str, shape) -> str:
    labels, aliases = shape
    return text if text in labels else aliases.get(text, text)


def normalize_shape_lines(lines: list, shape) -> list:
    """골격 소제목 정규화(퀘스트 답 골격이 붙은 질문의 깊은 답, shape=(정식 소제목 목록, 별칭 사전)).
    '[별칭] 본문' 은 '[정식] 본문' 으로(사전에 정확히 있을 때만, 없는 소제목은 그대로), 소제목 안 참조 토큰은 본문 앞으로 내린다
    ('[{i:1}] 본문' → 앞 소제목의 항목 '· {i:1}: 본문', '[보상 {i:1}] 본문' → '[보상] {i:1}: 본문'). 같은 소제목이 다시 나오면
    그 소제목 줄의 본문과 뒤따르는 줄을 처음 나온 소제목 묶음 끝으로 옮긴다(소제목 접두만 뗀다). 줄은 늘지 않고 두 번 돌려도 같다."""
    blocks: list = []      # [소제목 또는 None, [줄]]
    by_name: dict = {}
    cur = None
    for x in lines:
        m = _SHAPE_LABEL.match(x) if isinstance(x, str) else None
        if not m:
            if cur is None:
                cur = [None, []]
                blocks.append(cur)
            cur[1].append(x)
            continue
        inner, body = m.group(1), x[m.end():]
        toks = _REF_TOKEN.findall(inner)
        text = _label_key(_REF_TOKEN.sub(" ", inner)) if toks else _label_key(inner)
        if toks:
            body = " ".join(toks) + (": " + body if body else "")
        if not text:                               # 토큰만 든 소제목: 앞 묶음의 항목으로
            line = _cut("· " + body if cur is not None else body, MAX_LINE_CHARS)
            if cur is None:
                cur = [None, []]
                blocks.append(cur)
            cur[1].append(line)
            continue
        name = _canon(text, shape)
        if name in by_name:                        # 중복 소제목: 처음 묶음에 본문을 잇는다
            cur = by_name[name]
            if body:
                cur[1].append(body)
            continue
        line = x if (name == inner and not toks) else _cut(f"[{name}] {body}".rstrip(), MAX_LINE_CHARS)
        cur = [name, [line]]
        by_name[name] = cur
        blocks.append(cur)
    return [x for _, ls in blocks for x in ls]


def normalize_shape_report(rep: dict, shape) -> dict:
    """report sections 의 소제목을 lines 와 같은 사전으로 바꾼다(감싼 '[ ]' 와 토큰을 떼고 정확히 일치할 때만). 같은 이름의 섹션은
    항목을 이어 합친다(8개 한도). 항목은 버리지 않고 lines 에서 다시 만들지도 않는다."""
    secs = (rep or {}).get("sections")
    if not secs:
        return rep
    out, merged = dict(rep), {}
    new: list = []
    for s in secs:
        raw = s.get("heading") or ""
        text = _label_key(_REF_TOKEN.sub(" ", raw.strip().removeprefix("[").removesuffix("]")))
        name = _canon(text, shape) if text else raw
        if name in merged:
            merged[name]["items"] = (merged[name]["items"] + list(s.get("items") or []))[:8]
            continue
        merged[name] = {**s, "heading": name, "items": list(s.get("items") or [])}
        new.append(merged[name])
    out["sections"] = new
    return out


def _line_labels(lines: list) -> list:
    """fill_report 가 섹션으로 만드는 소제목 순서(첫 줄 제외, 처음 6개)."""
    out = []
    for x in lines[1:]:
        m = _LABEL.match(x) if isinstance(x, str) else None
        if m and len(out) < 6:
            out.append(_cut(m.group(1).strip(), 40))
    return out


def align_shape_sections(rep: dict, lines: list) -> dict:
    """골격 답에서 report sections 의 이름·순서가 lines 소제목과 다르면 sections 를 비운다(이어서 fill_report 가 lines 에서
    다시 채운다). lines 에 소제목이 없거나 이미 같으면 그대로 둔다. 모델 sections 에만 있던 항목은 이때 빠진다."""
    secs = (rep or {}).get("sections")
    want = _line_labels(lines)
    if not secs or not want or [s.get("heading") for s in secs] == want:
        return rep
    out = dict(rep)
    out.pop("sections")
    return out


def _table(tb) -> dict:
    """report.table 정리. 객체가 아니면 레코드 배열([{열: 값}])만 표로 바꾸고 나머지 모양은 버린다."""
    if isinstance(tb, list) and tb and all(isinstance(r, dict) for r in tb):
        keys = [k for k in tb[0]][:5]
        tb = {"columns": keys, "rows": [[r.get(k) for k in keys] for r in tb]}
    if not isinstance(tb, dict):
        return {}
    cols = [clean_text(flat_text(c), 20) for c in _as_list(tb.get("columns"))[:5]]
    cols = [c for c in cols if c]
    rows = []
    for r in _as_list(tb.get("rows"))[:10]:
        if isinstance(r, dict):
            r = list(r.values())
        if isinstance(r, list):
            rows.append([clean_text(flat_text(x), 60) for x in r[:len(cols)]])
    if not (cols and rows):
        return {}
    return {"title": clean_text(flat_text(tb.get("title")), 40), "columns": cols, "rows": rows}


_URL_RE = re.compile(r"^https?://[^\s<>\"']{3,200}$")


def clean_sources(items) -> list[dict]:
    """url 이 http(s) 주소인 항목만 남긴다(url 없는 항목은 버린다). 주소 문자열만 온 항목은 title 없이 받는다."""
    out = []
    for it in _as_list(items)[:8]:
        if isinstance(it, str):
            it = {"url": it}
        if not isinstance(it, dict):
            continue
        url = str(it.get("url") or "").strip()
        if not _URL_RE.match(url):
            continue
        out.append({"title": clean_text(flat_text(it.get("title")), 80), "url": url})
    return out


def parse_final(final: dict, tier: str = "deep", shape=None) -> dict:
    """정규 `final` 이벤트(is_error, subtype, data, text, cost_usd, ms, turns)를 결과 dict 로. meta 는 서비스가 읽는 키 이름으로 만든다.
    shape: 답 골격(categories.answer_shape). 있으면 깊은 답의 소제목을 정규화한 뒤 report 를 채운다."""
    meta = {"total_cost_usd": final.get("cost_usd"), "duration_ms": final.get("ms"), "num_turns": final.get("turns"),
            "is_error": final.get("is_error"), "subtype": final.get("subtype")}
    if final.get("is_error"):
        return {"ok": False, "error": str(final.get("subtype") or "error"), "meta": meta}
    data = final.get("data")
    if data is None:
        result = final.get("text")
        try:
            data = json.loads(result) if isinstance(result, str) else result
        except (TypeError, ValueError):
            data = {"lines": [str(result or "")], "conf": "low"}
    if not isinstance(data, dict):
        return {"ok": False, "error": "unexpected output", "meta": meta}
    lines, cut_n = clamp_lines_n([strip_en_gloss(x) if isinstance(x, str) else x for x in _as_list(data.get("lines"))])
    if tier == "fast" and len(lines) > FAST_MAX_LINES:
        cut_n += len(lines) - FAST_MAX_LINES
        lines = lines[:FAST_MAX_LINES]
    if not lines:
        return {"ok": False, "error": "empty answer", "meta": meta}
    conf = data.get("conf") if data.get("conf") in ("high", "mid", "low") else "low"
    rq = sanitize(clean_text(data.get("rq") or "", 120)) if isinstance(data.get("rq"), str) else ""
    report = clean_report(data.get("report"))
    if tier == "deep":       # 깊은 답만 report 가 있다(빠른 답·salvage 스키마에는 없다)
        if shape:
            lines = normalize_shape_lines(lines, shape)
            report = align_shape_sections(normalize_shape_report(report, shape), lines)
        report = fill_report(report, lines)
    out = {"ok": True, "lines": lines, "src": sanitize(flat_text(data.get("src")))[:60], "conf": conf, "rq": rq,
           "report": report, "sources": clean_sources(data.get("sources")), "meta": meta}
    if cut_n:
        out["lines_truncated"] = cut_n   # ask_stream 이 timing 으로 옮긴다
    return out


def accept_rejected(inp, partial) -> dict | None:
    """거부된 시도에서 확정에 쓸 데이터. 도구 입력 전체(dict)를 먼저, 없거나 깨졌으면 부분 필드를 쓴다.
    lines 가 정리 뒤 비지 않은 문자열 배열이고 conf 가 enum 일 때만 돌려준다(아니면 None: CLI 재시도를 기다린다)."""
    cands = []
    if isinstance(inp, dict):
        cands.append(inp)
    if partial is not None and isinstance(getattr(partial, "values", None), dict):
        cands.append(dict(partial.values))
    for d in cands:
        ls = d.get("lines")
        if isinstance(ls, list) and ls and all(isinstance(x, str) for x in ls) and clamp_lines(ls) \
                and d.get("conf") in ("high", "mid", "low"):
            return d
    return None


class PartialFields:
    """StructuredOutput 의 부분 입력(input_json_delta 조각)에서 최상위 필드가 닫히는 순간을 잡는다(계약 23 lines 선전달).
    문자열·이스케이프·중첩 깊이만 추적하는 증분 스캐너다. done(key) 면 value(key) 로 파싱된 값을 준다."""

    def __init__(self):
        self.buf = []
        self.pos = 0
        self.depth = 0
        self.in_str = False
        self.esc = False
        self.key = None          # 깊이 1의 마지막 키
        self.expect_key = True
        self.str_start = None
        self.val_start = None
        self.values: dict = {}
        self.order: list = []    # 시작된 최상위 키 순서

    def feed(self, chunk: str) -> None:
        text = "".join(self.buf) + chunk
        self.buf = [text]
        for k in range(self.pos, len(text)):
            ch = text[k]
            if self.in_str:
                if self.esc:
                    self.esc = False
                elif ch == "\\":
                    self.esc = True
                elif ch == '"':
                    self.in_str = False
                    if self.depth == 1 and self.expect_key:
                        self.key = json.loads(text[self.str_start:k + 1])
                    elif self.depth == 1 and self.val_start is not None:
                        self._close(text, k + 1)
                continue
            if ch == '"':
                self.in_str = True
                self.str_start = k
                if self.depth == 1 and not self.expect_key and self.val_start is None:
                    self.val_start = k
            elif ch in "[{":
                if self.depth == 1 and not self.expect_key and self.val_start is None:
                    self.val_start = k
                self.depth += 1
            elif ch in "]}":
                self.depth -= 1
                if self.depth == 1 and self.val_start is not None:
                    self._close(text, k + 1)
            elif self.depth == 1:
                if ch == ":":
                    self.expect_key = False
                    if self.key is not None and self.key not in self.order:
                        self.order.append(self.key)
                elif ch == ",":
                    if self.val_start is not None:   # 숫자·불리언 값
                        self._close(text, k)
                    self.expect_key, self.val_start = True, None
                elif self.val_start is None and not self.expect_key and not ch.isspace():
                    self.val_start = k
        self.pos = len(text)

    def _close(self, text: str, end: int) -> None:
        try:
            self.values[self.key] = json.loads(text[self.val_start:end])
        except ValueError:
            pass
        self.val_start = None
        self.expect_key = True

    def done(self, key: str) -> bool:
        return key in self.values

    def value(self, key: str):
        return self.values.get(key)

    def lines_ready(self) -> bool:
        """lines 가 닫혔고 conf·src 를 다 받았거나 그 뒤 필드(report/sources)가 시작됐을 때."""
        if not isinstance(self.values.get("lines"), list):
            return False
        if self.done("conf") and self.done("src"):
            return True
        return any(k in self.order for k in ("report", "sources"))


DEMOTABLE_CONF = ("mid", "high")


_EMPTY_BODIES = ("", "[]", "{}", "null", '""')


def has_body(ev) -> bool:
    """근거로 세는 도구 결과(G2): 성공(ok)이고 본문이 비어 있지 않다. 빈 결과('[]', '{}', 'null')·오류·빈 본문은 근거가 아니다.
    agy 가 파일로 넘긴 결과(spill)는 어댑터가 본문을 채우므로 본문 있음이다."""
    if not isinstance(ev, dict) or not ev.get("ok"):
        return False
    body = ev.get("body")
    if body is not None and not isinstance(body, str):
        try:
            body = json.dumps(body, ensure_ascii=False)
        except (TypeError, ValueError):
            return False
    return (body or "").strip() not in _EMPTY_BODIES


def evidence_count(tool_results) -> int:
    """본문 있는 도구 결과 수(사전 조회 포함)."""
    return sum(1 for e in (tool_results or []) if has_body(e))


def lacks_evidence(conf, tool_calls: int, prefetch_ok: int = 0) -> bool:
    """계약 22 안전장치의 규칙 하나: 근거(본문 있는 도구 결과)가 하나도 없는데 conf 가 mid/high 면 근거 없는 단정이다.
    입력을 어떻게 세는지는 호출하는 쪽의 몫이다(러너는 tool_events 의 evidence_count, 서비스는 진행 기록의 evidence_count)."""
    return conf in DEMOTABLE_CONF and not tool_calls and not prefetch_ok


def demote_conf(res: dict) -> dict:
    """근거 없는 답의 conf 를 low 로 강등하고 conf_demoted=True 를 단다. 근거는 본문 있는 도구 결과 수다(tool_events, 사전 조회 포함).
    tool_events 가 없으면 모델 도구 호출 수와 사전 조회 성공 수로 센다. tool_counts 가 없으면(비스트리밍 경로) 판단하지 않는다."""
    if not (res.get("ok") and isinstance(res.get("tool_counts"), dict)):
        return res
    if isinstance(res.get("tool_events"), list):
        lacks = lacks_evidence(res.get("conf"), evidence_count(res["tool_events"]))
    else:
        lacks = lacks_evidence(res.get("conf"), sum(res["tool_counts"].values()), (res.get("prefetch") or {}).get("n_ok") or 0)
    if lacks:
        res["conf_from"], res["conf"], res["conf_demoted"] = res["conf"], "low", True
    return res
