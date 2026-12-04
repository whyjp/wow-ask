"""LLM 위키(`wiki/`) 읽기와 검색. 표준 라이브러리만 쓴다.

- 페이지: frontmatter(`---` 사이, 한 줄 스칼라 또는 JSON 흐름 표기, `  - ` 목록) + Markdown 본문 + 선택 ```chain 블록.
  형식 규칙은 `wiki/README.md`.
- 검색: 헤딩 단위 청크 + BM25. 토큰은 영숫자 단어와 한글 2-gram(+ 한글 단어 전체).
  `Retriever` 인터페이스(search(query, filters) -> hits)로 감싸 이후 임베딩/RAG 구현으로 바꿀 수 있다.
- 읽기 전용. `wiki/` 밖은 읽지 않는다(색인한 페이지만 열 수 있다).
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path

MAX_BODY_BYTES = 12 * 1024          # chain 블록을 뺀 본문 상한
MAX_READ_BYTES = 12 * 1024
MAX_EXCERPT = 400
STATUSES = ("verified", "community", "conflict", "unverified")
GIVER_KINDS = ("npc", "object", "item", "none")
BRANCH_KINDS = ("optional", "choice", "parallel")
FACTIONS = ("Alliance", "Horde")
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
CHAIN_RE = re.compile(r"^```chain[ \t]*\n(.*?)\n```[ \t]*$", re.S | re.M)
_HEAD_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_TOKEN_RE = re.compile(r"[가-힣]+|[a-z0-9]+")
TABLE_HEAD = ("순서", "퀘스트", "ID", "지역", "좌표", "등급")
CHAIN_OMITTED = "(chain 블록 생략: 진행 계산은 wowlocal 의 local_chain 을 쓴다)"
FOREVER_RE = re.compile(r"^```forever[ \t]*\n(.*?)\n```[ \t]*$", re.S | re.M)
FOREVER_OMITTED = "(forever 블록 생략: 도구 응답의 forever_note 로 전달된다)"
FOREVER_KINDS = ("quest", "npc")
FOREVER_TEXT_MAX = 300
FOREVER_MAX_REFS = 12       # 타기 교관처럼 같은 사실이 진영·종족별 NPC 여럿에 붙는 메모(탈것 훈련비 9명)


class WikiError(ValueError):
    pass


# ---------------------------------------------------------------- 페이지 파싱
def _scalar(v: str):
    v = v.strip()
    if not v:
        return ""
    if v[0] in "[{\"":
        try:
            return json.loads(v)
        except ValueError:
            if v[0] == "[" and v.endswith("]"):          # YAML 흐름 목록의 따옴표 없는 형태: [a, b]
                return [x.strip() for x in v[1:-1].split(",") if x.strip()]
            raise WikiError(f"frontmatter 값을 읽지 못함: {v[:40]}")
    return v


def parse_frontmatter(text: str) -> tuple[dict, str]:
    """(meta, 본문). frontmatter 가 없으면 ({}, text)."""
    if not text.startswith("---\n") and not text.startswith("---\r\n"):
        return {}, text
    lines = text.splitlines()
    try:
        end = lines.index("---", 1)
    except ValueError:
        raise WikiError("frontmatter 가 닫히지 않음") from None
    meta: dict = {}
    key = None
    for ln in lines[1:end]:
        if not ln.strip() or ln.lstrip().startswith("#"):
            continue
        m = re.match(r"^\s+-\s+(.*)$", ln)
        if m and key is not None:
            if not isinstance(meta.get(key), list):
                meta[key] = []
            meta[key].append(_scalar(m.group(1)))
            continue
        m = re.match(r"^([A-Za-z_][\w]*):\s*(.*)$", ln)
        if not m:
            raise WikiError(f"frontmatter 줄 형식 아님: {ln[:40]}")
        key = m.group(1)
        meta[key] = _scalar(m.group(2)) if m.group(2).strip() else []
    return meta, "\n".join(lines[end + 1:])


def strip_chain(body: str) -> str:
    """기계용 펜스 블록(chain, forever)을 한 줄 안내로 바꾼다(읽기·색인·분량 계산용)."""
    return FOREVER_RE.sub(FOREVER_OMITTED, CHAIN_RE.sub(CHAIN_OMITTED, body))


def chain_blocks(body: str) -> list[dict]:
    out = []
    for m in CHAIN_RE.finditer(body):
        try:
            out.append(json.loads(m.group(1)))
        except ValueError as e:
            raise WikiError(f"chain 블록 JSON 오류: {e}") from None
    return out


def forever_blocks(body: str) -> list:
    """```forever 블록(JSON 목록) → 항목 목록. 블록이 여럿이면 이어 붙인다."""
    out = []
    for m in FOREVER_RE.finditer(body):
        try:
            v = json.loads(m.group(1))
        except ValueError as e:
            raise WikiError(f"forever 블록 JSON 오류: {e}") from None
        if not isinstance(v, list):
            raise WikiError("forever 블록은 JSON 목록이어야 함")
        out += v
    return out


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def order_table(body: str) -> list[dict]:
    """`| 순서 | 퀘스트 | ID | 지역 | 좌표 | 등급 |` 표의 행. 없으면 []."""
    lines = strip_chain(body).splitlines()
    for i, ln in enumerate(lines):
        if ln.lstrip().startswith("|") and tuple(_cells(ln)) == TABLE_HEAD:
            rows = []
            for r in lines[i + 2:]:
                if not r.lstrip().startswith("|"):
                    break
                c = _cells(r)
                if len(c) != len(TABLE_HEAD):
                    raise WikiError(f"진행 순서 표 칸 수가 다름: {r[:40]}")
                rows.append(dict(zip(TABLE_HEAD, c)))
            return rows
    return []


@dataclass
class Page:
    path: Path
    rel: str
    meta: dict
    body: str
    chains: list = field(default_factory=list)
    forever: list = field(default_factory=list)
    errors: list = field(default_factory=list)

    @property
    def slug(self) -> str:
        return str(self.meta.get("slug") or Path(self.rel).stem)

    @property
    def title(self) -> str:
        return str(self.meta.get("title") or self.slug)

    @property
    def factions(self) -> list:
        f = self.meta.get("factions")
        return [x for x in f if isinstance(x, str)] if isinstance(f, list) else []

    @property
    def sources(self) -> list:
        s = self.meta.get("sources")
        return [x for x in s if isinstance(x, dict)] if isinstance(s, list) else []


def load_page(path: Path, root: Path) -> Page | None:
    """frontmatter 가 없는 파일은 None(색인 대상 아님). 형식 오류는 Page.errors."""
    path = Path(path)
    rel = path.resolve().relative_to(Path(root).resolve()).as_posix()
    text = path.read_text(encoding="utf-8")
    try:
        meta, body = parse_frontmatter(text)
    except WikiError as e:
        return Page(path, rel, {}, text, errors=[str(e)])
    if not meta:
        return None
    p = Page(path, rel, meta, body)
    try:
        p.chains = chain_blocks(body)
    except WikiError as e:
        p.errors.append(str(e))
    try:
        p.forever = forever_blocks(body)
    except WikiError as e:
        p.errors.append(str(e))
    p.errors += check_page(p)
    return p


def iter_page_paths(root: Path) -> list[Path]:
    root = Path(root)
    if not root.is_dir():
        return []
    out = []
    for f in sorted(root.rglob("*.md")):
        rel = f.relative_to(root)
        if any(part.startswith("_") or part.startswith(".") for part in rel.parts) or f.name == "README.md":
            continue
        out.append(f)
    return out


def load_pages(root: Path) -> list[Page]:
    out = []
    for f in iter_page_paths(root):
        p = load_page(f, root)
        if p is not None:
            out.append(p)
    return out


# ---------------------------------------------------------------- 검사
def _s(v, cap) -> bool:
    return v is None or (isinstance(v, str) and len(v) <= cap)


def _num(v, lo, hi) -> bool:
    return v is None or (isinstance(v, (int, float)) and not isinstance(v, bool) and lo <= v <= hi)


def validate_chain(c: dict, n_sources: int) -> list[str]:
    """chain 블록 스키마 검사. 오류 문장 목록(빈 목록이면 통과)."""
    e = []
    if not isinstance(c, dict):
        return ["chain 블록이 객체가 아님"]
    if not isinstance(c.get("chain"), str) or not SLUG_RE.match(c["chain"]):
        e.append("chain id 는 영소문자/숫자/- 64자 이하")
    if not isinstance(c.get("name_ko"), str) or not 1 <= len(c["name_ko"]) <= 80:
        e.append("name_ko 는 1~80자")
    if not _s(c.get("name_en"), 80) or not _s(c.get("summary"), 800):
        e.append("name_en(80자)/summary(800자) 길이 초과")
    if c.get("faction") not in FACTIONS:
        e.append("faction 은 Alliance 또는 Horde")
    steps = c.get("steps")
    if not isinstance(steps, list) or not 1 <= len(steps) <= 60:
        return e + ["steps 는 1~60개 목록"]
    seen = set()
    for i, s in enumerate(steps):
        tag = f"steps[{i}]"
        if not isinstance(s, dict):
            e.append(f"{tag} 객체 아님")
            continue
        o = s.get("ordinal")
        if isinstance(o, bool) or not isinstance(o, int) or not 1 <= o <= 999 or o in seen:
            e.append(f"{tag}.ordinal 은 1~999 고유 정수")
        seen.add(o)
        q = s.get("quest_id")
        if q is not None and (isinstance(q, bool) or not isinstance(q, int) or not 1 <= q <= 2147483647):
            e.append(f"{tag}.quest_id 는 양의 정수 또는 null")
        if not s.get("name_ko") and not s.get("name_en"):
            e.append(f"{tag}: name_ko 와 name_en 중 하나는 필요")
        if not _s(s.get("name_ko"), 80) or not _s(s.get("name_en"), 80):
            e.append(f"{tag}: 이름은 80자 이하")
        g = s.get("giver")
        if not isinstance(g, dict) or g.get("kind") not in GIVER_KINDS or not _s(g.get("name"), 120) \
                or not _num(g.get("id"), 1, 2147483647):
            e.append(f"{tag}.giver: kind(npc|object|item|none), id, name(120자)")
        loc = s.get("location")
        if not isinstance(loc, dict) or not isinstance(loc.get("zone"), str) or not loc["zone"] \
                or not _num(loc.get("map_id"), 1, 100000) or not _num(loc.get("x"), 0, 100) \
                or not _num(loc.get("y"), 0, 100) or ((loc.get("x") is None) != (loc.get("y") is None)):
            e.append(f"{tag}.location: zone 필수, map_id, x/y(0~100, 둘 다 있거나 둘 다 없음)")
        for k, cap in (("objective", 400), ("requires", 200), ("rewards", 300), ("notes", 600)):
            if not _s(s.get(k), cap):
                e.append(f"{tag}.{k} 는 {cap}자 이하 문자열")
        if not isinstance(s.get("objective"), str) or not s["objective"]:
            e.append(f"{tag}.objective 필수")
        if s.get("status") not in STATUSES:
            e.append(f"{tag}.status 는 {'|'.join(STATUSES)}")
        si = s.get("source_idx")
        if isinstance(si, bool) or not isinstance(si, int) or not 0 <= si < max(n_sources, 1):
            e.append(f"{tag}.source_idx 는 frontmatter sources 범위의 정수")
        b = s.get("branches")
        if b is not None and (not isinstance(b, dict) or b.get("kind") not in BRANCH_KINDS
                              or not _s(b.get("group"), 40) or not _s(b.get("note"), 200)):
            e.append(f"{tag}.branches: kind(optional|choice|parallel), group?, note?")
        if s.get("segment") not in (None, "faction", "common"):
            e.append(f"{tag}.segment 는 faction|common")
        alt = s.get("alt_locations")
        if alt is not None and (not isinstance(alt, list) or len(alt) > 5 or any(
                not isinstance(a, dict) or not isinstance(a.get("zone"), str) or not _num(a.get("map_id"), 1, 100000)
                or not _num(a.get("x"), 0, 100) or not _num(a.get("y"), 0, 100) for a in alt)):
            e.append(f"{tag}.alt_locations: 최대 5개 {{zone, map_id, x, y, label?}}")
        extra = set(s) - {"ordinal", "quest_id", "name_ko", "name_en", "giver", "location", "objective", "requires",
                          "rewards", "notes", "status", "source_idx", "branches", "segment", "repeatable",
                          "alt_locations"}
        if extra:
            e.append(f"{tag}: 모르는 필드 {sorted(extra)}")
    return e


def validate_forever(items: list, n_sources: int) -> list[str]:
    """forever 블록 항목 검사(포에버 차이 메모, docs/14 35절). 오류 문장 목록(빈 목록이면 통과)."""
    e = []
    if not 1 <= len(items) <= 30:
        return ["forever 블록은 1~30개 항목"]
    seen = set()
    for i, it in enumerate(items):
        tag = f"forever[{i}]"
        if not isinstance(it, dict):
            e.append(f"{tag} 객체 아님")
            continue
        nid = it.get("id")
        if not isinstance(nid, str) or not SLUG_RE.match(nid):
            e.append(f"{tag}.id 는 영소문자/숫자/- 64자 이하")
        elif nid in seen:
            e.append(f"{tag}.id {nid} 중복")
        seen.add(nid)
        refs = it.get("refs")
        if not isinstance(refs, list) or not 1 <= len(refs) <= FOREVER_MAX_REFS:
            e.append(f"{tag}.refs 는 1~{FOREVER_MAX_REFS}개 목록")
        else:
            pairs = set()
            for r in refs:
                ok = (isinstance(r, dict) and set(r) == {"kind", "id"} and r["kind"] in FOREVER_KINDS
                      and isinstance(r["id"], int) and not isinstance(r["id"], bool) and 1 <= r["id"] <= 2147483647)
                if not ok:
                    e.append(f"{tag}.refs 항목은 {{kind: quest|npc, id: 양의 정수}}")
                    break
                if (r["kind"], r["id"]) in pairs:
                    e.append(f"{tag}.refs 중복 {r['kind']} {r['id']}")
                pairs.add((r["kind"], r["id"]))
        t = it.get("text")
        if not isinstance(t, str) or not 1 <= len(t) <= FOREVER_TEXT_MAX:
            e.append(f"{tag}.text 는 1~{FOREVER_TEXT_MAX}자 문자열")
        if it.get("status") not in STATUSES:
            e.append(f"{tag}.status 는 {'|'.join(STATUSES)}")
        si = it.get("source_idx")
        if not isinstance(si, list) or not 1 <= len(si) <= 6 or any(
                isinstance(x, bool) or not isinstance(x, int) or not 0 <= x < n_sources for x in si):
            e.append(f"{tag}.source_idx 는 frontmatter sources 범위의 정수 1~6개 목록")
        extra = set(it) - {"id", "refs", "text", "status", "source_idx"}
        if extra:
            e.append(f"{tag}: 모르는 필드 {sorted(extra)}")
    return e


def _coord(loc: dict) -> str:
    if loc.get("x") is None:
        return "-"
    f = lambda v: (f"{v:g}" if isinstance(v, float) else str(v))  # noqa: E731
    return f"{f(loc['x'])}, {f(loc['y'])}"


def check_page(p: Page) -> list[str]:
    """frontmatter 필수 키, 본문 분량, chain 스키마, 진행 순서 표 ↔ chain 블록 일치."""
    e = []
    m = p.meta
    for k in ("title", "slug", "kind", "status", "updated", "sources"):
        if not m.get(k):
            e.append(f"frontmatter {k} 없음")
    if m.get("slug") and (not SLUG_RE.match(str(m["slug"])) or str(m["slug"]) != Path(p.rel).stem):
        e.append("slug 는 파일 이름과 같아야 함")
    if m.get("status") and m["status"] not in STATUSES:
        e.append("frontmatter status 값이 잘못됨")
    if any(f not in FACTIONS for f in p.factions):
        e.append("factions 는 Alliance/Horde")
    for s in p.sources:
        if not (isinstance(s.get("url"), str) and s.get("title") and s.get("accessed")):
            e.append("sources 항목은 url, title, accessed 필수")
            break
    if len(strip_chain(p.body).encode("utf-8")) > MAX_BODY_BYTES:
        e.append(f"본문(chain 블록 제외)이 {MAX_BODY_BYTES} 바이트를 넘음")
    if len(p.chains) > 1:
        e.append("chain 블록은 페이지당 하나")
    if p.forever:
        e += validate_forever(p.forever, len(p.sources))
    for c in p.chains[:1]:
        e += validate_chain(c, len(p.sources))
        if m.get("chain") and c.get("chain") != m.get("chain"):
            e.append("frontmatter chain 과 블록 chain id 가 다름")
        try:
            rows = order_table(p.body)
        except WikiError as ex:
            e.append(str(ex))
            continue
        steps = c.get("steps") if isinstance(c.get("steps"), list) else []
        if not rows:
            e.append("chain 블록이 있는데 진행 순서 표가 없음")
        elif len(rows) != len(steps):
            e.append(f"진행 순서 표 {len(rows)}행 != chain 단계 {len(steps)}개")
        else:
            for r, s in zip(rows, steps):
                if not isinstance(s, dict):
                    continue
                loc = s.get("location") or {}
                want = {"순서": str(s.get("ordinal")), "ID": str(s.get("quest_id") or "-"),
                        "지역": str(loc.get("zone")), "좌표": _coord(loc), "등급": str(s.get("status"))}
                for k, v in want.items():
                    if r[k] != v:
                        e.append(f"표/chain 불일치: 순서 {s.get('ordinal')} 의 {k} 표={r[k]!r} chain={v!r}")
                nm = s.get("name_ko") or s.get("name_en") or ""
                if nm not in r["퀘스트"]:
                    e.append(f"표/chain 불일치: 순서 {s.get('ordinal')} 의 퀘스트 이름")
    return e


# ---------------------------------------------------------------- 토큰화와 청크
def tokenize(text: str) -> list[str]:
    """소문자 영숫자 단어 + 한글 2-gram(+ 2자 이상 한글 단어 전체, 1자 단어는 그대로)."""
    out = []
    for w in _TOKEN_RE.findall(str(text).lower()):
        if "가" <= w[0] <= "힣":
            if len(w) == 1:
                out.append(w)
                continue
            out.append(w)
            out += [w[i:i + 2] for i in range(len(w) - 1)]
        else:
            out.append(w)
    return out


@dataclass
class Chunk:
    page: Page
    heading: str
    text: str
    tokens: list
    page_tokens: frozenset = frozenset()


def chunks_of(p: Page) -> list[Chunk]:
    """헤딩 단위 청크. 토큰 = 마지막 헤딩(두 번, 가중) + 본문. 페이지 제목/태그 토큰은 page_tokens(가산점용)."""
    page_tokens = frozenset(tokenize(" ".join([p.title] + [t for t in (p.meta.get("tags") or []) if isinstance(t, str)])))
    out, stack, buf = [], [], []
    cur = p.title

    def flush():
        txt = "\n".join(buf).strip()
        if txt or cur != p.title:
            last = cur.split(" > ")[-1]
            out.append(Chunk(p, cur, txt, tokenize(f"{last} {last} {txt}"), page_tokens))

    for ln in strip_chain(p.body).splitlines():
        m = _HEAD_RE.match(ln)
        if m:
            flush()
            lvl = len(m.group(1))
            stack = [s for s in stack if s[0] < lvl] + [(lvl, m.group(2))]
            cur = " > ".join(s[1] for s in stack)
            buf = []
        else:
            buf.append(ln)
    flush()
    return [c for c in out if c.text]


# ---------------------------------------------------------------- 검색기 (교체 지점)
class Retriever:
    """검색기 인터페이스. 이후 임베딩/RAG 구현이 같은 메서드로 들어온다.

    index(chunks) 로 채우고 search(query, filters) -> [{chunk, score}] (점수 내림차순)."""

    def index(self, chunks: list[Chunk]) -> None:   # pragma: no cover - 인터페이스
        raise NotImplementedError

    def search(self, query: str, filters: dict | None = None, limit: int = 5) -> list[dict]:   # pragma: no cover
        raise NotImplementedError


def faction_ok(p: Page, faction: str | None) -> bool:
    return faction not in FACTIONS or not p.factions or faction in p.factions


MIN_COVER = 0.25          # 질의 토큰(2글자 조각 포함) 중 일치한 비율의 하한
MIN_CHUNKS_FOR_GATE = 8   # 청크가 이보다 적으면 df 비율이 의미 없어 거르지 않는다


class Bm25Retriever(Retriever):
    def __init__(self, k1: float = 1.4, b: float = 0.75):
        self.k1, self.b = k1, b
        self.chunks: list[Chunk] = []
        self.df: dict = {}
        self.tf: list = []
        self.avg = 1.0

    def index(self, chunks):
        self.chunks = list(chunks)
        self.tf, self.df = [], {}
        for c in self.chunks:
            tf: dict = {}
            for t in c.tokens:
                tf[t] = tf.get(t, 0) + 1
            self.tf.append(tf)
            for t in tf:
                self.df[t] = self.df.get(t, 0) + 1
        self.avg = (sum(len(c.tokens) for c in self.chunks) / len(self.chunks)) if self.chunks else 1.0

    def search(self, query, filters=None, limit=5):
        filters = filters or {}
        q = list(dict.fromkeys(tokenize(query)))
        n = len(self.chunks)
        hits = []
        for i, c in enumerate(self.chunks):
            if not faction_ok(c.page, filters.get("faction")):
                continue
            tag = filters.get("tag")
            if tag and tag not in (c.page.meta.get("tags") or []):
                continue
            tf, dl, sc = self.tf[i], len(c.tokens), 0.0
            matched = 0
            for t in q:
                f = tf.get(t)
                if not f:
                    continue
                matched += 1
                idf = math.log(1 + (n - self.df[t] + 0.5) / (self.df[t] + 0.5))
                sc += idf * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * dl / self.avg))
            if sc > 0 and (n < MIN_CHUNKS_FOR_GATE or matched / max(len(q), 1) >= MIN_COVER):
                # 질의 토큰 대부분이 겹치지 않는 청크(흔한 낱말 하나만 겹친 경우)는 관련 없는 것으로 본다(작은 위키가 모든 질문에 걸리는 것을 막는다)
                # 페이지 제목/태그에 질의 토큰이 있으면 가산(모든 청크에 같은 낱말이 있어 IDF 가 낮아지는 것을 보완)
                pm = sum(1 for t in q if t in c.page_tokens) / max(len(q), 1)
                hits.append({"chunk": c, "score": sc * (1 + pm)})
        hits.sort(key=lambda h: -h["score"])
        return hits[:limit]


# ---------------------------------------------------------------- 저장소
def _excerpt(text: str, query: str) -> str:
    t = re.sub(r"\s+", " ", text).strip()
    if len(t) <= MAX_EXCERPT:
        return t
    pos = -1
    for w in sorted(_TOKEN_RE.findall(query.lower()), key=len, reverse=True):
        pos = t.lower().find(w)
        if pos >= 0:
            break
    start = max(0, min(pos - 80, len(t) - MAX_EXCERPT)) if pos >= 0 else 0
    return t[start:start + MAX_EXCERPT - 1] + "…"


def _cap_bytes(s: str, cap: int) -> tuple[str, bool]:
    b = s.encode("utf-8")
    if len(b) <= cap:
        return s, False
    return b[:cap - 20].decode("utf-8", "ignore") + "\n…[잘림]", True


class WikiStore:
    """`wiki/` 색인과 읽기. 파일 mtime/크기가 바뀌면 다음 호출에서 다시 색인한다."""

    def __init__(self, root: Path, retriever: Retriever | None = None):
        self.root = Path(root).resolve()
        self.retriever = retriever or Bm25Retriever()
        self._sig = None
        self.pages: dict[str, Page] = {}

    def _signature(self):
        return tuple((f.as_posix(), f.stat().st_mtime_ns, f.stat().st_size) for f in iter_page_paths(self.root))

    def refresh(self) -> None:
        sig = self._signature()
        if sig == self._sig:
            return
        pages = load_pages(self.root)
        self.pages = {p.slug: p for p in pages}
        self.retriever.index([c for p in pages for c in chunks_of(p)])
        self._sig = sig

    def search(self, query: str, faction: str | None = None, limit: int = 5) -> list[dict]:
        self.refresh()
        out = []
        for h in self.retriever.search(query, {"faction": faction}, limit):
            c = h["chunk"]
            out.append({"source_kind": "wiki", "page": c.page.slug, "path": c.page.rel, "title": c.page.title,
                        "heading": c.heading, "score": round(h["score"], 3), "excerpt": _excerpt(c.text, query),
                        "status": c.page.meta.get("status"), "sources": len(c.page.sources),
                        "factions": c.page.factions})
        return out

    def resolve(self, page: str) -> Page:
        """slug 또는 `guides/x.md` 같은 wiki/ 안 상대 경로 → Page. 밖을 가리키면 WikiError."""
        self.refresh()
        if not isinstance(page, str) or not page.strip() or len(page) > 200:
            raise WikiError("page 는 1~200자")
        s = page.strip().replace("\\", "/")
        if s.startswith("/") or ".." in s.split("/") or re.match(r"^[A-Za-z]:", s) or "\x00" in s:
            raise WikiError("wiki/ 밖의 경로는 읽을 수 없습니다.")
        if s in self.pages:
            return self.pages[s]
        target = (self.root / s).resolve()
        try:
            target.relative_to(self.root)
        except ValueError:
            raise WikiError("wiki/ 밖의 경로는 읽을 수 없습니다.") from None
        for p in self.pages.values():
            if p.path.resolve() == target or p.rel == s or p.rel == s + ".md":
                return p
        raise WikiError("그런 위키 페이지가 없습니다. wiki_list 나 wiki_search 로 찾으세요.")

    def read(self, page: str, heading: str | None = None) -> dict:
        p = self.resolve(page)
        body = strip_chain(p.body)
        res = {"source_kind": "wiki", "page": p.slug, "path": p.rel, "title": p.title,
               "status": p.meta.get("status"), "updated": p.meta.get("updated"),
               "game_build": p.meta.get("game_build"), "factions": p.factions, "sources": p.sources}
        if p.meta.get("chain"):
            res["chain"] = p.meta["chain"]
        if heading:
            h = str(heading).strip().lower()
            secs = [c for c in chunks_of(p) if h in c.heading.lower()]
            if not secs:
                raise WikiError("그 헤딩이 페이지에 없습니다.")
            res["heading"] = secs[0].heading
            body = "\n\n".join(f"## {c.heading}\n{c.text}" for c in secs)
        text, cut = _cap_bytes(body.strip(), MAX_READ_BYTES - 2048)
        res["text"] = text
        if cut:
            res["truncated"] = True
        if p.errors:
            res["page_errors"] = p.errors[:5]
        return res

    def list(self, tag: str | None = None) -> list[dict]:
        self.refresh()
        out = []
        for p in sorted(self.pages.values(), key=lambda x: x.rel):
            tags = [t for t in (p.meta.get("tags") or []) if isinstance(t, str)]
            if tag and tag.lower() not in [t.lower() for t in tags]:
                continue
            out.append({"source_kind": "wiki", "page": p.slug, "path": p.rel, "title": p.title,
                        "kind": p.meta.get("kind"), "status": p.meta.get("status"), "factions": p.factions,
                        "tags": tags, "updated": p.meta.get("updated"), "chain": p.meta.get("chain"),
                        "bytes": len(strip_chain(p.body).encode("utf-8"))})
        return out
