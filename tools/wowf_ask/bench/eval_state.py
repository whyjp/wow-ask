"""합성 플레이어 상태 → 격리된 임시 프로필과 질의(q), MCP 구성. 표준 라이브러리만.

서비스와 같은 경로로 상태를 넣는다:
- 프로필 파일: `profiles.ProfileStore(<임시 폴더>).apply_part(...)`(애드온 STATE 조각과 같은 형식) → `<임시>/<pid>.json`.
  pid 는 문항 id와 반복 번호의 해시(8자리 16진). 실제 data/ask/profiles 는 읽지도 쓰지도 않는다.
- 질의: `meta`(현재 위치, 진행 중 퀘스트, 미사용 특성 포인트, 특성 트리, 전문기술)와 `state_index`(index_strings).
- MCP: wowfstate(--profile, --wants 모두 임시), wowlocal(--db 읽기 전용, --faction/--race/--class/--profile), wowwiki.
문항·반복마다 새 임시 폴더를 쓴다(remember, request_state 가 프로필에 쓰므로 실행끼리 섞이지 않게).

`<...러너가 채움>` 자리표시는 로컬 DB에서 고정 순서로 고른다. 채우지 못하면 skip 사유를 돌려준다(빈 상태로 돌리지 않는다).
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
import shutil
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

BENCH = Path(__file__).resolve().parent
ASK = BENCH.parent
REPO = ASK.parent.parent
for _p in (str(ASK), str(BENCH)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import wask.profiles as P  # noqa: E402

SLOT_IDS = {"HEAD": 1, "NECK": 2, "SHOULDER": 3, "SHIRT": 4, "CHEST": 5, "WAIST": 6, "LEGS": 7, "FEET": 8,
            "WRIST": 9, "HANDS": 10, "FINGER1": 11, "FINGER2": 12, "TRINKET1": 13, "TRINKET2": 14, "BACK": 15,
            "MAINHAND": 16, "OFFHAND": 17, "SECONDARYHAND": 17, "RANGED": 18, "TABARD": 19}
PROFESSIONS = ("요리", "응급치료", "낚시", "채광", "약초채집", "무두질", "대장기술", "가죽세공", "재봉술", "연금술",
               "기계공학", "마법부여")
STRING_META = ("note",)        # 세트 작성자용 설명. 상태로 넣지 않는다


class StateError(ValueError):
    """채우지 못한 자리표시 등: 이 문항을 건너뛴다."""


def is_placeholder(v) -> bool:
    return isinstance(v, str) and ("<" in v or "러너가 채움" in v)


def pid_for(qid: str, rep: int = 0) -> str:
    return hashlib.sha256(f"wowf-eval:{qid}:{rep}".encode("utf-8")).hexdigest()[:8]


def _field(v) -> str:
    return str(v).replace(",", " ").replace("~", " ").strip()


class Resolver:
    """로컬 DB(읽기 전용) 조회. LocalServer 를 프로세스 안에서 써서 MCP 와 같은 결과를 얻는다."""

    def __init__(self, db: Path):
        self.db = Path(db)
        self._servers: dict = {}

    def server(self, ctx: dict, profile: Path | None = None):
        import local_mcp as L
        return L.LocalServer(self.db, ctx.get("faction") if ctx.get("faction") in L.FACTIONS else None, ctx.get("race"),
                             ctx.get("class"), profile, ctx.get("level"))

    def call(self, ctx: dict, tool: str, args: dict, profile: Path | None = None) -> dict:
        s = self.server(ctx, profile)
        return json.loads(getattr(s, tool)(args))

    def quest_name(self, ctx: dict, qid: int) -> tuple[str, int | None]:
        try:
            r = self.call(ctx, "local_quest", {"id": qid})
        except Exception:
            return "", None
        return str(r.get("name_ko") or r.get("name_en") or ""), r.get("level")

    def zone_quests(self, ctx: dict, n: int, exclude: set) -> list[dict]:
        zone = (ctx.get("meta") or {}).get("zone")
        if not zone:
            return []
        r = self.call(ctx, "local_zone_quests", {"zone": zone, "level": ctx.get("level"), "limit": 30})
        out = []
        for x in r.get("key_quests") or []:
            if x.get("available") is False or x.get("id") in exclude:
                continue
            out.append({"id": x["id"], "title": x.get("name_ko") or x.get("display_name") or "", "lv": x.get("level")})
            if len(out) >= n:
                break
        return out

    def talent_nodes(self, ctx: dict, spec: str) -> tuple[str, list]:
        r = self.call(ctx, "local_talent", {"spec": spec, "class": ctx.get("class")})
        for s in r.get("specs") or []:
            if spec in (s.get("spec"), s.get("spec_en")) or spec in str(s.get("spec")):
                return str(s.get("spec")), list(s.get("nodes") or [])
        raise StateError(f"talent_spec_not_found:{spec}")

    def item_for(self, desc: str) -> dict | None:
        """'요구 레벨 10대 무기' 같은 자리표시를 고정 순서(id 오름차순)로 채운다."""
        m = re.search(r"요구 레벨\s*(\d+)\s*대", desc)
        lo = int(m.group(1)) if m else 1
        hi = lo + 9 if m else 60
        cls = 2 if "무기" in desc else 4 if "방어구" in desc else None
        con = sqlite3.connect(f"file:{self.db.resolve().as_posix()}?mode=ro", uri=True)
        try:
            sql = ("SELECT id, name_ko, required_level FROM items WHERE name_ko IS NOT NULL AND name_ko != '' "
                   "AND required_level BETWEEN ? AND ? AND quality >= 1" + (" AND class_id = ?" if cls is not None else "")
                   + " ORDER BY id LIMIT 1")
            row = con.execute(sql, (lo, hi, cls) if cls is not None else (lo, hi)).fetchone()
        finally:
            con.close()
        return {"id": row[0], "name": row[1], "req": row[2]} if row else None


def allocate_talents(nodes: list, spent: int) -> list[tuple[int, int]]:
    """쓴 포인트를 위 줄부터(row, col 순) 선행·필요 포인트를 지키며 채운다. [(nodeID, rank)]."""
    names = {n.get("name"): n for n in nodes}
    ranks: dict = {}
    used = 0
    for n in sorted(nodes, key=lambda x: (x.get("row", 0), x.get("col", 0), x.get("id", 0))):
        if used >= spent:
            break
        if (n.get("need") or 0) > used:
            continue
        pre = n.get("pre") or []
        if any(ranks.get((names.get(p) or {}).get("id"), 0) < (names.get(p) or {}).get("max", 1) for p in pre):
            continue
        take = min(int(n.get("max") or 1), spent - used)
        ranks[n["id"]] = take
        used += take
    if used < spent:
        raise StateError(f"talent_alloc_short:{used}/{spent}")
    return list(ranks.items())


class Built:
    def __init__(self, q, state_mcp, local_mcp, wiki_mcp, resolved, tmpdir, pid, verify):
        self.q, self.state_mcp, self.local_mcp, self.wiki_mcp = q, state_mcp, local_mcp, wiki_mcp
        self.resolved, self.tmpdir, self.pid, self.verify = resolved, tmpdir, pid, verify

    def cleanup(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)


def _parts(records: list[str], cap: int = 3500) -> list[str]:
    chunks, cur = [], ""
    for r in records:
        if cur and len(cur) + 1 + len(r) > cap:
            chunks.append(cur)
            cur = r
        else:
            cur = f"{cur}~{r}" if cur else r
    if cur or not chunks:
        chunks.append(cur)
    return chunks


def _put(store, pid: str, cat: str, records: list[str]) -> None:
    chunks = _parts(records)
    t = int(time.time())
    for i, c in enumerate(chunks, 1):
        store.apply_part(pid, cat, 1, t, i, len(chunks), c)


def resolve_state(item: dict, res: Resolver | None) -> tuple[dict, dict, dict]:
    """(ctx: 질의 프로필, cats: {cat: [레코드 문자열]}, resolved: 사람이 읽는 상태 요약). 자리표시는 여기서 채운다."""
    ctx = copy.deepcopy(item["profile"])
    meta = ctx.setdefault("meta", {})
    st = item.get("state") or {}
    cats: dict = {}
    resolved: dict = {"profile": {k: ctx.get(k) for k in ("race", "faction", "class", "level")}, "zone": meta.get("zone")}
    done_ids = [int(x) for x in st.get("quests_done") or [] if not is_placeholder(x)]
    if any(is_placeholder(x) for x in st.get("quests_done") or []):
        raise StateError("unresolved:quests_done")
    if done_ids:
        cats["quests_done"] = [P.compress_ranges(done_ids)]
        resolved["quests_done"] = done_ids
    if st.get("quests"):
        log = []
        for x in st["quests"]:
            x = x if isinstance(x, dict) else {"id": x}
            if is_placeholder(x.get("id")):
                if res is None:
                    raise StateError("unresolved:quests")
                m = re.search(r"(\d+)\s*~\s*(\d+)\s*개", str(x["id"]))
                n = int(m.group(2)) if m else 1
                got = res.zone_quests(ctx, n, set(done_ids) | {q["id"] for q in log})
                if not got:
                    raise StateError("unresolved:quests")
                for g in got:
                    log.append({"id": g["id"], "title": g["title"], "lv": g.get("lv"), "done": 0, "filled": True})
                continue
            qid = int(x["id"])
            title, lv = (x.get("title"), x.get("lv"))
            if res is not None and not title:
                title, lv2 = res.quest_name(ctx, qid)
                lv = lv if lv is not None else lv2
            log.append({"id": qid, "title": title or "", "lv": lv, "done": int(bool(x.get("done")))})
        cats["quests"] = [",".join(_field(v) for v in (q["id"], q.get("lv") or "", q["done"], meta.get("zone", ""),
                                                        q["title"], "")) for q in log]
        meta["quests"] = [{k: v for k, v in (("id", q["id"]), ("title", q["title"]), ("lv", q.get("lv")),
                                             ("done", q["done"] or None)) if v not in (None, "")} for q in log]
        resolved["quests"] = [{k: q[k] for k in ("id", "title", "lv", "done", "filled") if k in q} for q in log]
    if st.get("talents"):
        tal = st["talents"]
        spent_map = tal.get("spent") or {}
        unused = int(tal.get("unused") or 0)
        recs, main_spec, main_pts, alloc_sum = [], "", -1, {}
        for spec, pts in spent_map.items():
            if res is None:
                raise StateError("unresolved:talents")
            spec_name, nodes = res.talent_nodes(ctx, spec)
            for nid, rk in allocate_talents(nodes, int(pts)):
                recs.append(f"n,{nid},{rk}")
            alloc_sum[spec_name] = int(pts)
            if int(pts) > main_pts:
                main_spec, main_pts = spec_name, int(pts)
        cats["talents"] = [f"t,{_field(main_spec)},{unused}"] + recs
        meta["talents"] = unused
        if main_spec:
            meta["spec"] = main_spec
        resolved["talents"] = {"spent": alloc_sum, "unused": unused, "nodes": len(recs)}
    if st.get("equipment"):
        recs, shown = [], []
        for e in st["equipment"]:
            slot = e.get("slot")
            slot = SLOT_IDS.get(str(slot).upper().replace(" ", ""), slot) if not isinstance(slot, int) else slot
            if not isinstance(slot, int):
                raise StateError(f"unresolved:equipment_slot:{slot}")
            iid = e.get("itemID")
            if is_placeholder(iid):
                it = res.item_for(str(iid)) if res is not None else None
                if not it:
                    raise StateError("unresolved:equipment")
                iid = it["id"]
                shown.append({"slot": slot, "itemID": iid, "name": it["name"], "req": it["req"], "filled": True})
            else:
                shown.append({"slot": slot, "itemID": int(iid)})
            recs.append(f"{slot},{int(iid)},0,")
        cats["equipment"] = recs
        resolved["equipment"] = shown
    if st.get("skills"):
        recs, profs = [], []
        for s in st["skills"]:
            recs.append(",".join(_field(v) for v in (s["name"], s.get("rank", 0), s.get("max", 0), s.get("kind", ""))))
            if s["name"] in PROFESSIONS:
                profs.append([s["name"], int(s.get("rank") or 0)])
        cats["skills"] = recs
        if profs:
            meta["profs"] = profs[:6]
        resolved["skills"] = st["skills"]
    if "money" in st:
        cats["money"] = [str(int(st["money"]))]
        resolved["money_copper"] = int(st["money"])
    for cat, val in st.items():           # 나머지 범주: 레코드 사전을 스키마 필드 순서로
        if cat in cats or cat in STRING_META or cat in ("quests", "quests_done", "talents", "equipment", "skills", "money"):
            continue
        if cat not in P.CATEGORIES:
            raise StateError(f"unknown_category:{cat}")
        fields = P.CATEGORIES[cat]["fields"]
        recs = []
        for r in val if isinstance(val, list) else [val]:
            if isinstance(r, dict):
                if any(is_placeholder(v) for v in r.values()):
                    raise StateError(f"unresolved:{cat}")
                recs.append(",".join(_field(r.get(f, "")) for f in fields))
            else:
                recs.append(_field(r))
        cats[cat] = recs
        resolved[cat] = val
    return ctx, cats, resolved


def build(item: dict, *, rep: int = 0, db: Path, wiki_dir: Path | None, res: Resolver | None = None,
          tmp_base: Path | None = None, verify: bool = True) -> Built:
    """문항 하나의 질의와 격리 MCP 구성. 실패하면 StateError."""
    res = res or Resolver(db)
    ctx, cats, resolved = resolve_state(item, res)
    tmp = Path(tempfile.mkdtemp(prefix="wowf_eval_", dir=str(tmp_base) if tmp_base else None))
    pid = pid_for(item["id"], rep)
    store = P.ProfileStore(tmp)
    for cat, recs in cats.items():
        _put(store, pid, cat, recs)
    prof_path = store.path(pid)
    q = {"intent": "ask", "text": item["question"], "race": ctx["race"], "faction": ctx["faction"],
         "class": ctx["class"], "level": ctx["level"], "locale": ctx.get("locale", "koKR"), "meta": ctx.get("meta") or {}}
    if isinstance(item.get("thread"), dict):      # 합성 스레드 메모리(문항의 thread). 러너가 검증·거른다(thread_policy)
        q["thread"] = item["thread"]
    idx = store.index_strings(pid) if cats else []
    if idx:
        q["state_index"] = idx
    state_mcp = None
    if cats:   # 서비스도 프로필 파일이 있을 때만 wowfstate 를 붙인다
        state_mcp = {"command": sys.executable, "args": [str(ASK / "state_mcp.py"), "--profile", str(prof_path),
                                                         "--wants", str(tmp / f"{pid}.wants.json")]}
    largs = [str(ASK / "local_mcp.py"), "--db", str(db), "--faction", ctx["faction"], "--race", ctx["race"],
             "--class", ctx["class"]]
    if isinstance(ctx.get("level"), int) and 1 <= ctx["level"] <= 100:
        largs += ["--level", str(ctx["level"])]       # 서버가 플레이어 레벨을 알아야 랭크·지역 퀘스트 요약이 켜진다
    m = ctx.get("meta") or {}
    xpc, xpm = m.get("xpc"), m.get("xpm")             # 서비스 local_mcp_for 와 같게: 짝이 맞는 정수일 때만
    if all(isinstance(v, int) and not isinstance(v, bool) for v in (xpc, xpm)) and 0 <= xpc <= xpm and xpm > 0:
        largs += ["--xp-cur", str(xpc), "--xp-max", str(xpm)]
    if cats:
        largs += ["--profile", str(prof_path)]
    local_mcp = {"command": sys.executable, "args": largs}
    wiki_mcp = None
    if wiki_dir is not None and Path(wiki_dir).is_dir() and (ASK / "wiki_mcp.py").is_file():
        wiki_mcp = {"command": sys.executable, "args": [str(ASK / "wiki_mcp.py"), "--wiki-dir", str(wiki_dir)]}
    vr = {}
    if verify:
        try:
            vr = verify_injection(item, ctx, resolved, res, prof_path if cats else None)
        except Exception as e:   # 확인 실패는 기록만 하고 실행은 막지 않는다
            vr = {"error": f"{type(e).__name__}: {e}"[:160]}
    return Built(q, state_mcp, local_mcp, wiki_mcp, resolved, tmp, pid, vr)


def verify_injection(item: dict, ctx: dict, resolved: dict, res: Resolver, prof: Path | None) -> dict:
    """claude 없이 같은 프로필로 wowlocal 을 불러 상태가 읽히는지 확인한다(비용 0)."""
    out: dict = {}
    if prof is None:
        return out
    if "talents" in resolved:
        spec = next(iter(resolved["talents"]["spent"]), None)
        r = res.call(ctx, "local_talent", {"spec": spec, "class": ctx.get("class")}, prof) if spec else {}
        pl = r.get("player") or {}
        want = sum(resolved["talents"]["spent"].values())
        got = pl.get("points_spent_total")
        out["talents"] = {"ok": pl.get("state") == "ok" and got == want, "spent": got, "want": want,
                          "unused": pl.get("unspent_reported")}
    if "quests_done" in resolved or "quests" in resolved:
        s = res.server(ctx, prof)
        pp = s._player_progress()
        out["progress"] = {"ok": pp is not None, "done": len(pp["done"]) if pp else 0, "log": len(pp["log"]) if pp else 0}
    return out
