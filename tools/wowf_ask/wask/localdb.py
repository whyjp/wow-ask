"""로컬 DB(`data/db/local.sqlite`, docs/14) 조회기: 이름 해석과 한국어 이름·좌표 보강. 표준 라이브러리만.

QuestieDB 파생이라 퀘스트(q)·NPC(g)·아이템(i)만 있다. 기술(s)은 없으므로 wowdb 경로를 그대로 쓴다.
읽기 전용(`mode=ro`, `PRAGMA query_only`), 매개변수화 질의만 쓴다. 네트워크 없음.
"""
from __future__ import annotations

import importlib.util
import json
import re
import sqlite3
import threading
from pathlib import Path

import wask.wask_paths as wask_paths

KINDS = {"q": "quests", "g": "npcs", "i": "items"}
# NPC 역할 아이콘 종류와 npc_flags 비트(QuestieDB 값, local_mcp.PLACE_FLAGS 와 같다. test_npc_kind 가 어긋남을 잡는다).
# 위에서부터 먼저 맞는 것: 여관주인은 상인 비트(4)도 갖고 있어 inn 이 vendor 보다 앞이다.
NPC_FLAG_KINDS = (("flight", 8), ("inn", 128), ("bank", 256), ("trainer", 16), ("vendor", 4))
# UnitClass 토큰 → class_mask(1 << (ClassID-1)). classes 표가 없을 때만 쓰는 추정 [미검증]
CLASS_BITS = {"WARRIOR": 1, "PALADIN": 2, "HUNTER": 4, "ROGUE": 8, "PRIEST": 16, "DEATHKNIGHT": 32, "SHAMAN": 64,
              "MAGE": 128, "WARLOCK": 256, "MONK": 512, "DRUID": 1024}


def _pick_rank_rows(rows, level):
    """[(spell_id, learn_level)] → 레벨 이하 최고 learn_level, 없으면 가장 낮은 것."""
    rows = [r for r in rows if r[0]]
    if not rows:
        return None
    with_lv = [r for r in rows if isinstance(r[1], int)]
    if level is not None:
        ok = [r for r in with_lv if r[1] <= level]
        if ok:
            return max(ok, key=lambda r: r[1])[0]
    pool = with_lv or rows
    return min(pool, key=lambda r: r[1] if isinstance(r[1], int) else 0)[0]
# QuestieDB race_mask 하위 32비트의 종족 비트 (상위 비트는 Questie 표식) [관찰: 4294967373 → 77, 8589934770 → 178]
SIDE_BITS = {"Alliance": 1 | 4 | 8 | 64, "Horde": 2 | 16 | 32 | 128}
# UnitRace 영문 토큰 → race_mask 비트(종족 ID - 1). 포에버 추가 종족은 [미검증]
RACE_BITS = {"Human": 1, "Orc": 2, "Dwarf": 4, "NightElf": 8, "Scourge": 16, "Undead": 16, "Tauren": 32,
             "Gnome": 64, "Troll": 128, "Goblin": 256, "BloodElf": 512, "Draenei": 1024}


class LocalDb:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        self.lock = threading.Lock()
        self.con = sqlite3.connect(f"file:{self.path.as_posix()}?mode=ro", uri=True, check_same_thread=False)
        self.con.execute("PRAGMA query_only = ON")
        self.stats = {"hits": 0, "misses": 0}
        self._tables_cache: dict = {}
        self._class_cache: dict = {}
        self._map_cache = None
        self._alts = None

    @classmethod
    def open(cls, path) -> "LocalDb | None":
        p = Path(path)
        if not p.is_file():
            return None
        try:
            return cls(p)
        except sqlite3.Error:
            return None

    def _q(self, sql, args=()):
        with self.lock:
            return self.con.execute(sql, args).fetchall()

    def _has(self, table: str) -> bool:
        if table not in self._tables_cache:
            try:
                self._tables_cache[table] = bool(self._q("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                                                         (table,)))
            except sqlite3.Error:
                self._tables_cache[table] = False
        return self._tables_cache[table]

    def summary(self) -> dict:
        try:
            meta = dict(self._q("SELECT key, value FROM meta WHERE key IN ('source_sha', 'schema', 'acquired', "
                                "'wago_build')"))
            n = {t: self._q(f"SELECT count(*) FROM {t}")[0][0] for t in ("quests", "npcs", "items")}
            for t in ("spells", "abilities", "talents", "recipes"):  # wago 확장(docs/14 11절)이 있을 때만
                if self._has(t):
                    n[t] = self._q(f"SELECT count(*) FROM {t}")[0][0]
        except sqlite3.Error:
            return {"present": False}
        return {"present": True, "source_sha7": (meta.get("source_sha") or "")[:7], "acquired": meta.get("acquired"),
                "wago_build": meta.get("wago_build"), **n}

    # ---------- 직업 / 지도 / 아이템 ----------
    def class_mask(self, token: str | None) -> int | None:
        """UnitClass 토큰(MAGE) → class_mask. 표가 없으면 Blizzard ID 순서 추정."""
        if not token:
            return None
        if token in self._class_cache:
            return self._class_cache[token]
        m = None
        if self._has("classes"):
            try:
                r = self._q("SELECT class_mask FROM classes WHERE token = ? COLLATE NOCASE", (token,))
                m = r[0][0] if r else None
            except sqlite3.Error:
                m = None
        if m is None:
            m = CLASS_BITS.get(token.upper())
        self._class_cache[token] = m
        return m

    def map_index(self) -> dict:
        """{공백 없앤 한국어 지도 이름: {uiMapID, ...}} (areas 표의 kind='uimap')."""
        if self._map_cache is None:
            idx: dict = {}
            if self._has("areas"):
                try:
                    for name, mid in self._q("SELECT name_ko, id FROM areas WHERE kind = 'uimap' AND name_ko IS NOT NULL"):
                        idx.setdefault(re.sub(r"\s+", "", name).casefold(), set()).add(mid)
                except sqlite3.Error:
                    pass
            self._map_cache = idx
        return self._map_cache

    def item_info(self, ids) -> dict:
        """{id: {k:'i', id, n, ko?, q?, ic?, lv?, src:'local'}} (장비·가방 후보용)."""
        ids = [int(i) for i in ids if isinstance(i, int) and i > 0][:500]
        out = {}
        if not ids:
            return out
        try:
            q = ",".join("?" * len(ids))
            try:
                rows = self._q(f"SELECT id, name_en, name_ko, quality, icon_file_id, item_level FROM items "
                               f"WHERE id IN ({q})", ids)
            except sqlite3.OperationalError:  # 품질·아이콘 열 없는 스키마
                rows = [(i, en, ko, None, None, lv) for i, en, ko, lv in
                        self._q(f"SELECT id, name_en, name_ko, item_level FROM items WHERE id IN ({q})", ids)]
            for i, en, ko, qual, ic, lv in rows:
                e = {"k": "i", "id": i, "n": en or "", "src": "local"}
                for f, v in (("ko", ko), ("q", qual), ("ic", ic), ("lv", lv)):
                    if v is not None:
                        e[f] = v
                out[i] = e
        except sqlite3.Error:
            pass
        return out

    def _chain_rows(self, sql_where: str, args=()):
        if not self._has("chain_steps"):
            return []
        try:
            return self._q("SELECT quest_id, name_ko, name_en, map_id, x, y, faction FROM chain_steps "
                           f"WHERE quest_id IS NOT NULL {sql_where}", args)
        except sqlite3.Error:
            return []

    @staticmethod
    def _chain_ent(row) -> dict:
        qid, ko, en, mid, x, y, _fac = row
        e = {"k": "q", "id": int(qid), "src": "wiki"}
        if en:
            e["n"] = en
        if ko:
            e["ko"] = ko
        if mid and x is not None and y is not None:
            e.update(map=int(mid), x=round(float(x), 1), y=round(float(y), 1))
        return e

    def chain_quest(self, qid: int, faction: str | None = None) -> dict | None:
        """위키 체인 단계(chain_steps)의 퀘스트 ID → {k:'q', id, ko, n, map?, x?, y?, src:'wiki'} (플레이어 진영 행 우선)."""
        rows = self._chain_rows("AND quest_id = ?", (int(qid),))
        if not rows:
            return None
        rows.sort(key=lambda r: 0 if r[6] == faction else 1)
        return self._chain_ent(rows[0])

    def chain_names(self, faction: str | None = None) -> list:
        """autolink 후보: [(한국어 이름, key, ent)] (플레이어 진영 행, 이름이 여러 ID 면 호출자가 모호 판정)."""
        out = []
        seen = set()
        for r in self._chain_rows("AND name_ko IS NOT NULL"):
            if faction and r[6] not in (faction, None, "", "both") and any(
                    x[0] == r[0] and x[6] == faction for x in self._chain_rows("AND quest_id = ?", (r[0],))):
                continue
            if (r[0], r[1]) in seen:
                continue
            seen.add((r[0], r[1]))
            out.append((r[1], f"q:{r[0]}", self._chain_ent(r)))
        return out

    def lookup_phrases(self, phrases, cls: str | None = None, level: int | None = None) -> list:
        """답 속 한글 구절 → 로컬 사전 후보 [(이름, key, ent)]: 아이템(name_ko 일치, 여러 ID 면 모두 돌려줘 호출자가
        모호 판정), 기술(abilities name_ko 일치, 직업 필터, 같은 기술의 랭크는 레벨로 하나)."""
        ph = sorted({p for p in phrases if isinstance(p, str) and 2 <= len(p) <= 40})[:400]
        out = []
        if not ph:
            return out
        qm = ",".join("?" * len(ph))
        try:
            for i, ko in self._q(f"SELECT id, name_ko FROM items WHERE name_ko IN ({qm}) LIMIT 400", ph):
                e = self.entity("i", i)
                if e:
                    out.append((ko, f"i:{i}", e))
            if self._has("abilities"):
                cm = self.class_mask(cls)
                by_name: dict = {}
                for sid, ko, lv, cmask in self._q(f"SELECT spell_id, name_ko, learn_level, class_mask FROM abilities "
                                                   f"WHERE name_ko IN ({qm}) LIMIT 400", ph):
                    if cm and cmask and not (cmask & cm):
                        continue
                    by_name.setdefault(ko, []).append((sid, lv))
                for ko, rows in by_name.items():
                    sid = _pick_rank_rows(rows, level)
                    e = self.entity("s", sid) if sid else None
                    if e:
                        out.append((ko, f"s:{sid}", e))
        except sqlite3.Error:
            pass
        return out

    def lookup_english(self, phrases) -> list:
        """답 속 영어 구절 → [(영어 이름, key, ent)]. 아이템과 기술(name_en 대소문자 무시 일치)에서, 한국어 이름이 있고
        같은 영어 이름이 하나의 ID 로만 매핑될 때만 돌려준다(모호하면 제외)."""
        ph = sorted({p.lower() for p in phrases if isinstance(p, str) and 5 <= len(p) <= 60})[:300]
        out = []
        if not ph:
            return out
        qm = ",".join("?" * len(ph))
        try:
            by: dict = {}
            for i, en in self._q(f"SELECT id, name_en FROM items WHERE name_ko IS NOT NULL AND lower(name_en) IN ({qm}) "
                                 f"LIMIT 400", ph):
                by.setdefault(en.lower(), []).append(("i", i))
            if self._has("abilities"):
                seen: dict = {}
                for sid, en, ko in self._q(f"SELECT spell_id, name_en, name_ko FROM abilities WHERE name_ko IS NOT NULL "
                                           f"AND lower(name_en) IN ({qm}) LIMIT 400", ph):
                    seen.setdefault(en.lower(), {})[ko] = sid
                for en, kos in seen.items():
                    if len(kos) == 1:                       # 같은 기술의 랭크는 이름이 같다
                        by.setdefault(en, []).append(("s", next(iter(kos.values()))))
            for en, ids in by.items():
                if len(ids) != 1:
                    continue
                k, i = ids[0]
                e = self.entity(k, i)
                if e and e.get("ko"):
                    out.append((en, f"{k}:{i}", e))
        except sqlite3.Error:
            pass
        return out

    def _loc(self, kind: str, ident: int):
        rows = self._q("SELECT ui_map_id, x, y FROM locations WHERE kind = ? AND id = ? AND status = 'ok' "
                       "AND ui_map_id IS NOT NULL AND x IS NOT NULL ORDER BY rowid LIMIT 1", (kind, ident))
        return rows[0] if rows else None

    def entity(self, k: str, ident: int) -> dict | None:
        """ID → 엔티티 {k, id, n, ko?, lv?, min?, map?, x?, y?, src:"local"}."""
        try:
            if k == "g":
                r = self._q("SELECT id, name_en, name_ko, level_min, ui_map_id FROM npcs WHERE id = ?", (ident,))
                if not r:
                    return None
                i, en, ko, lv, zmap = r[0]
                e = {"k": "g", "id": i, "n": en or ""}
                loc = self._loc("npc", i)
                if loc:
                    e.update(map=loc[0], x=round(loc[1], 1), y=round(loc[2], 1))
                elif zmap:
                    e["map"] = zmap
            elif k == "q":
                r = self._q("SELECT id, name_en, name_ko, level, min_level FROM quests WHERE id = ?", (ident,))
                if not r:
                    return None
                i, en, ko, lv, mn = r[0]
                e = {"k": "q", "id": i, "n": en or ""}
                if lv is not None:
                    e["lv"] = lv
                if mn is not None:
                    e["min"] = mn
            elif k == "i":
                try:
                    r = self._q("SELECT id, name_en, name_ko, item_level, quality, icon_file_id FROM items WHERE id = ?",
                                (ident,))
                except sqlite3.OperationalError:  # wago 확장 전 스키마(품질·아이콘 열 없음)
                    r = [row + (None, None) for row in
                         self._q("SELECT id, name_en, name_ko, item_level FROM items WHERE id = ?", (ident,))]
                if not r:
                    return None
                i, en, ko, lv, qual, ic = r[0]
                e = {"k": "i", "id": i, "n": en or ""}
                for f, v in (("lv", lv), ("q", qual), ("ic", ic)):
                    if v is not None:
                        e[f] = v
            elif k == "s":
                if not self._has("spells"):
                    return None
                r = self._q("SELECT id, name_en, name_ko, icon_file_id FROM spells WHERE id = ?", (ident,))
                if not r:
                    return None
                i, en, ko, ic = r[0]
                e = {"k": "s", "id": i, "n": en or ""}
                if ic is not None:
                    e["ic"] = ic
                if self._has("abilities"):
                    a = self._q("SELECT learn_level, rank_ko FROM abilities WHERE spell_id = ? LIMIT 1", (i,))
                    if a:
                        if a[0][0] is not None:
                            e["lv"] = a[0][0]
                        rk = re.search(r"\d+", a[0][1] or "")
                        if rk:
                            e["rank"] = int(rk.group(0))
            else:
                return None
        except sqlite3.Error:
            return None
        if ko:
            e["ko"] = ko
        e["src"] = "local"
        return e

    def _pick_quest(self, name: str, level: int | None, faction: str | None, race: str | None = None):
        """동명 퀘스트: 진영(race_mask)과 수락 레벨(min_level <= level)로 거른 뒤, 남은 것이 여럿이면 퀘스트 레벨이
        플레이어 레벨에 가장 가까운 것이 하나로 정해질 때만 고른다. 확신이 낮으면 None(기존 경로로 넘김)."""
        rows = self._q("SELECT id, level, min_level, race_mask FROM quests WHERE name_en = ? COLLATE NOCASE "
                       "ORDER BY id LIMIT 50", (name.strip(),))
        # 종족 비트를 알면 종족으로(같은 진영의 다른 종족 전용도 제외), 모르면 진영으로 거른다. 0 = 공용.
        allow = RACE_BITS.get(race or "") or SIDE_BITS.get(faction or "")
        if allow:  # 남는 것이 없으면 None → wowdb 폴백
            rows = [r for r in rows if not ((r[3] or 0) & 0xFFFFFFFF) or ((r[3] & 0xFFFFFFFF) & allow)]
        if len(rows) <= 1:
            return rows[0][0] if rows else None
        if level is not None:
            rows = [r for r in rows if r[2] is None or r[2] <= level]
        if len(rows) == 1:
            return rows[0][0]
        if not rows or level is None:
            return None

        def dist(r):
            return abs((r[1] if r[1] is not None else 999) - level)
        ranked = sorted(rows, key=dist)
        return ranked[0][0] if dist(ranked[0]) < dist(ranked[1]) else None

    def _pick_spell(self, name: str, level: int | None, cls: str | None):
        """기술 영어 이름 → 랭크 spell_id. 직업 필터 후 레벨 이하 최고 learn_level, 없으면 가장 낮은 랭크.
        직업을 모르는데 여러 직업 기술이 섞이면 None(폴백)."""
        if not self._has("abilities"):
            return None
        rows = self._q("SELECT spell_id, learn_level, class_mask FROM abilities WHERE name_en = ? COLLATE NOCASE "
                       "LIMIT 60", (name.strip(),))
        cm = self.class_mask(cls)
        if cm:
            rows = [r for r in rows if not r[2] or (r[2] & cm)]
        elif len({r[2] for r in rows if r[2]}) > 1:
            return None
        return _pick_rank_rows([(r[0], r[1]) for r in rows], level)

    def resolve(self, k: str, name: str, level: int | None = None, faction: str | None = None,
                race: str | None = None, cls: str | None = None) -> dict | None:
        """영어 이름(대소문자 무시, 정확히 같음) → 엔티티. 확신이 낮으면 None 을 돌려 기존 경로(wowdb)로 넘긴다.
        퀘스트는 _pick_quest 규칙, NPC 는 좌표가 있는 후보가 하나일 때만, 아이템은 하나일 때만."""
        if k == "s":
            try:
                sid = self._pick_spell(name, level, cls) if name.strip() else None
            except sqlite3.Error:
                sid = None
            if not sid:
                self.stats["misses"] += 1
                return None
            self.stats["hits"] += 1
            return self.entity("s", sid)
        t = KINDS.get(k)
        if not t or not name.strip():
            return None
        try:
            if k == "q":
                qid = self._pick_quest(name, level, faction, race)
                ids = [qid] if qid is not None else []
            else:
                ids = [r[0] for r in self._q(f"SELECT id FROM {t} WHERE name_en = ? COLLATE NOCASE ORDER BY id LIMIT 20",
                                             (name.strip(),))]
                if k == "g" and len(ids) > 1:
                    ids = [i for i in ids if self._loc("npc", i)]
                if len(ids) > 1:
                    ids = []
        except sqlite3.Error:
            return None
        if not ids:
            self.stats["misses"] += 1
            return None
        self.stats["hits"] += 1
        return self.entity(k, ids[0])

    NAME_MAX_IDS = 100

    def resolve_names(self, want: dict) -> dict:
        """대시보드용 이름 일괄 조회. want = {"q": [questID…], "s": [spellID…], "i": [itemID…], "m": [uiMapID…]}(종류별 최대 100개).
        반환 {"q": {"<id>": {"ko": 이름|None, "en": 이름|None}}, …}. 한국어는 수집한 제목(quest_titles_ko, 클라이언트 API 우선), names_ko, 해당 표의 name_ko 순.
        표가 없거나 읽지 못하면 그 종류는 빈 사전."""
        spec = {"q": ("quests", "id", "name_ko", "name_en", ""), "s": ("spells", "id", "name_ko", "name_en", ""),
                "i": ("items", "id", "name_ko", "name_en", ""),
                "m": ("areas", "id", "name_ko", "name_en", " AND kind = 'uimap'")}
        out: dict = {}
        for k, ids in want.items():
            if k not in spec:
                continue
            ids = [int(x) for x in ids if isinstance(x, int) and not isinstance(x, bool) and x > 0][: self.NAME_MAX_IDS]
            res: dict = {}
            out[k] = res
            if not ids or not self._has(spec[k][0]):
                continue
            table, idc, koc, enc, extra = spec[k]
            marks = ",".join("?" * len(ids))
            try:
                for ident, ko, en in self._q(f"SELECT {idc}, {koc}, {enc} FROM {table} WHERE {idc} IN ({marks}){extra}", ids):
                    res[str(ident)] = {"ko": ko or None, "en": en or None}
                if k == "q":
                    for ident, ko in self._q(f"SELECT id, name_ko FROM names_ko WHERE kind = 'quest' AND id IN ({marks}) "
                                             "AND name_ko IS NOT NULL", ids) if self._has("names_ko") else []:
                        e = res.setdefault(str(ident), {"ko": None, "en": None})
                        e["ko"] = e["ko"] or ko
                    if self._has("quest_titles_ko"):
                        for ident, ko in self._q(f"SELECT quest_id, title_ko FROM quest_titles_ko WHERE quest_id IN ({marks})", ids):
                            e = res.setdefault(str(ident), {"ko": None, "en": None})
                            e["ko"] = ko                      # 클라이언트 API 제목이 우선(사용자 결정 2026-12-03)
            except sqlite3.Error:
                continue
        return out

    # ---------- NPC 종류·툴팁 필드 (docs/11 33절) ----------
    NPC_INFO_MAX = 64
    NPC_SUB_MAX = 24
    NPC_DG_MAX = 24

    def _cols(self, table: str) -> frozenset:
        """표의 실제 열(옛 스키마·시험용 최소 스키마에서 없는 열을 건너뛰기 위해). 표가 없으면 빈 집합."""
        key = "cols:" + table
        if key not in self._tables_cache:
            try:
                self._tables_cache[key] = frozenset(r[1] for r in self._q(f"PRAGMA table_info({table})"))
            except sqlite3.Error:
                self._tables_cache[key] = frozenset()
        return self._tables_cache[key]

    def _encounter_index(self) -> dict:
        """{영어 이름 소문자: [(던전 id, 이름, 지도 id, 지도 이름, 'dungeon'|'raid')]} — dungeons.encounters 의 보스.
        local_mcp._boss_npcs 와 같은 근사(DungeonEncounter 에 NPC id 가 없어 영어 이름으로 맞춘다). 던전/레이드 행만."""
        if "enc_index" in self._tables_cache:
            return self._tables_cache["enc_index"]
        idx: dict = {}
        cols = self._cols("dungeons")
        if {"id", "name_ko", "instance_kind", "encounters"} <= cols:
            sel = "id, name_ko, instance_kind, encounters, " + ("map_id" if "map_id" in cols else "NULL") + ", " + \
                  ("map_ko" if "map_ko" in cols else "NULL")
            try:
                for did, ko, kind, enc, mid, mko in self._q(
                        f"SELECT {sel} FROM dungeons WHERE instance_kind IN ('dungeon', 'raid')"):
                    try:
                        bosses = json.loads(enc or "[]")
                    except ValueError:
                        continue
                    for b in bosses if isinstance(bosses, list) else []:
                        en = b.get("name_en") if isinstance(b, dict) else None
                        if isinstance(en, str) and en.strip():
                            idx.setdefault(en.strip().lower(), []).append((did, ko, mid, mko, kind))
            except sqlite3.Error:
                idx = {}
        self._tables_cache["enc_index"] = idx
        return idx

    @staticmethod
    def _dungeon_of(cands: list):
        """보스가 속한 던전 하나. 후보가 하나면 그 던전, 같은 지도를 공유하는 날개(검은바위 첨탑 하층/상층)면 지도 이름,
        그 밖에 모호하면 None(던전 이름을 지어내지 않는다)."""
        if not cands:
            return None
        dids = {c[0] for c in cands}
        if len(dids) == 1:
            _did, ko, mid, _mko, kind = cands[0]
            return {"ids": dids, "maps": {mid} - {None}, "name": ko, "kind": kind}
        maps = {c[2] for c in cands}
        mko = {c[3] for c in cands}
        if len(maps) == 1 and None not in maps and len(mko) == 1 and next(iter(mko)):
            return {"ids": dids, "maps": maps, "name": next(iter(mko)), "kind": cands[0][4]}
        return None

    def _entrance(self, dg: dict):
        """던전 입구 (ui_map_id, x, y): dungeon_entrances 에서 이 던전(또는 같은 인스턴스 지도) 행 하나. 없으면 None."""
        if not {"id", "dungeon_id", "instance_map_id", "ui_map_id", "x", "y"} <= self._cols("dungeon_entrances"):
            return None
        ids, maps = sorted(dg["ids"]), sorted(dg["maps"])
        where = " OR ".join([f"dungeon_id IN ({','.join('?' * len(ids))})"] +
                            ([f"instance_map_id IN ({','.join('?' * len(maps))})"] if maps else []))
        try:
            r = self._q(f"SELECT ui_map_id, x, y FROM dungeon_entrances WHERE ({where}) AND ui_map_id IS NOT NULL "
                        f"AND x IS NOT NULL AND y IS NOT NULL ORDER BY (dungeon_id IN ({','.join('?' * len(ids))})) DESC, id "
                        f"LIMIT 1", ids + maps + ids)
        except sqlite3.Error:
            return None
        return (int(r[0][0]), round(float(r[0][1]), 1), round(float(r[0][2]), 1)) if r else None

    def npc_info(self, ids) -> dict:
        """NPC id → 툴팁·아이콘용 선택 필드 {id: {nk?, cl?, lv?, lx?, sub?, dg?, dk?, entr?}} (없는 값은 키 자체가 없다).
        nk 종류: boss(던전 보스 목록과 영어 이름이 맞는 rank 1~3 은 friendly_to 가 있어도, 또는 던전 목록에 없는 적대 rank 3) > flight > inn > bank > trainer > vendor, 그 밖의 일반 NPC 는 nk 없음.
        cl = rank(1 엘리트, 2 희귀 엘리트, 3 보스, 4 희귀, 0 은 생략). lv/lx = 레벨 범위(1~100 만; 9999 같은 자리표시는 버림).
        dg/dk = 소속 던전 이름과 종류(레이드면 'raid'), entr = 던전 입구 (ui_map_id, x, y). 필요한 열이 없는 DB 는 있는 열로만."""
        want = sorted({i for i in ids if isinstance(i, int) and not isinstance(i, bool) and i > 0})[: self.NPC_INFO_MAX]
        cols = self._cols("npcs")
        if not want or "id" not in cols:
            return {}
        pick = ["id"] + [c for c in ("name_en", "name_ko", "level_min", "level_max", "rank", "subname_ko", "npc_flags", "friendly_to")
                         if c in cols]
        try:
            rows = self._q(f"SELECT {', '.join(pick)} FROM npcs WHERE id IN ({','.join('?' * len(want))})", want)
        except sqlite3.Error:
            return {}
        enc = self._encounter_index() if "name_en" in pick else {}
        out: dict = {}
        for row in rows:
            d = dict(zip(pick, row))
            rank, flags = d.get("rank"), d.get("npc_flags")
            # rank 3 만으로 보스라 하지 않는다: 진영 지도자(스랄, 제이나), 시험용 더미도 rank 3 이다 [관찰]. 던전 보스 목록에 없는 rank 3 은
            # 적대(friendly_to 없음)이고 한국어 이름이 있을 때만 월드·레이드 보스로 본다. 우호 NPC 의 rank 3 은 등급 글자도 싣지 않는다.
            lone_boss = rank == 3 and not d.get("friendly_to") and bool(d.get("name_ko"))
            friendly_leader = rank == 3 and bool(d.get("friendly_to")) and not enc.get((d.get("name_en") or "").strip().lower())
            info: dict = {}
            lo, hi = d.get("level_min"), d.get("level_max")
            # 한국어 이름이 없고 레벨이 없거나 9999 인 사본은 자리표시(예: 라그나로스 228438, "[NOT USED] ...")라 보스, 던전, 등급을 싣지 않는다
            placeholder = "name_ko" in pick and not d.get("name_ko") and not (isinstance(lo, int) and 1 <= lo <= 100)
            if isinstance(lo, int) and 1 <= lo <= 100:
                info["lv"] = lo
                if isinstance(hi, int) and lo < hi <= 100:
                    info["lx"] = hi
            if isinstance(rank, int) and 1 <= rank <= 4 and not friendly_leader and not placeholder:
                info["cl"] = rank
            sub = re.sub(r"\s+", " ", (d.get("subname_ko") or "").replace("\xa0", " ")).strip()
            if sub:
                info["sub"] = sub[: self.NPC_SUB_MAX]
            cands = enc.get((d.get("name_en") or "").strip().lower(), []) if rank in (1, 2, 3) and not placeholder else []
            if cands or lone_boss:
                info["nk"] = "boss"
            elif isinstance(flags, int):
                kind = next((k for k, bit in NPC_FLAG_KINDS if flags & bit), None)
                if kind:
                    info["nk"] = kind
            dg = self._dungeon_of(cands)
            if dg:
                if dg["name"]:
                    info["dg"] = dg["name"][: self.NPC_DG_MAX]
                    if dg["kind"] == "raid":
                        info["dk"] = "raid"
                entr = self._entrance(dg)
                if entr:
                    info["entr"] = entr
            if info:
                out[d["id"]] = info
        return out

    def ko(self, k: str, ident: int) -> str | None:
        """한국어 이름(names_ko 표 우선). 기술(s)과 지도(m)는 없다."""
        kind = {"q": "quest", "g": "npc", "i": "item"}.get(k)
        if not kind:
            return None
        try:
            r = self._q("SELECT name_ko FROM names_ko WHERE kind = ? AND id = ? AND name_ko IS NOT NULL LIMIT 1",
                        (kind, ident))
        except sqlite3.Error:
            return None
        return r[0][0] if r else None

    # ---------- 애드온 표시 보강(서비스가 refs 에 채우는 값, docs/11 19.4) ----------
    _ALT_COLS = ("exclusive_to", "objectives_ko", "objectives_en", "ender_kind", "ender_id", "name_en")

    def quest_alts(self, qid: int) -> list[int]:
        """같은 목표의 택일 퀘스트 id 목록(판정 원천 tools/wowf_db/quest_alts.py). 처음 한 번 전체를
        계산해 둔다(퀘스트 약 6천 건). 필요한 열이 없는 DB(열이 적은 스키마, 시험용 최소 스키마)는 빈 목록."""
        if self._alts is None:
            alts: dict = {}
            if all(c in self._cols("quests") for c in self._ALT_COLS):
                try:
                    with self.lock:
                        alts = _quest_alts_module().same_goal_exclusive(self.con)
                except (sqlite3.Error, ValueError, OSError, ImportError):
                    alts = {}
            self._alts = alts
        return list(self._alts.get(qid) or [])

    def quest_starter(self, qid: int) -> dict | None:
        """퀘스트 시작 NPC 엔티티 {id, n, ko?, map?, x?, y?} (시작이 NPC 가 아니거나 모르면 None)."""
        if not {"starter_kind", "starter_id"} <= self._cols("quests"):
            return None
        try:
            r = self._q("SELECT starter_kind, starter_id FROM quests WHERE id = ?", (int(qid),))
        except sqlite3.Error:
            return None
        if not r or r[0][0] != "npc" or not isinstance(r[0][1], int):
            return None
        e = self.entity("g", r[0][1]) or {"id": r[0][1]}
        st = {f: e[f] for f in ("id", "n", "ko", "map", "x", "y") if e.get(f) not in (None, "")}
        if not st.get("ko"):
            ko = self.ko("g", r[0][1])
            if ko:
                st["ko"] = ko
        return st

    # ---------- 자료 출처(애드온 '자료:' 줄). 값은 DB 필드에서만 온다(docs/11 19.4 표) ----------
    QUESTIE_ORIGINS = ("base", "delta", "traces", "fixes")   # QuestieDB 계층(NOTICE: origin 열)
    CLIENT_PREFIXES = ("client-wdb@", "addon-tooltip@", "client-cache@", "addon-api@")       # 게임 클라이언트에서 얻은 한국어 이름(NOTICE 와 같은 표현)
    SOURCE_LABEL_MAX = 30

    def _source_meta(self) -> dict:
        if "meta:src" not in self._tables_cache:
            try:
                m = dict(self._q("SELECT key, value FROM meta WHERE key IN ('source', 'source_sha', 'wago_source', "
                                 "'foreverdb_version', 'titles_ko_build')"))
            except sqlite3.Error:
                m = {}
            self._tables_cache["meta:src"] = m
        return self._tables_cache["meta:src"]

    def base_source(self) -> str | None:
        """기본 원천 표기 `<meta.source>@<meta.source_sha 앞 7자>` (예 QuestieDB@e185058). meta 가 없으면 None."""
        m = self._source_meta()
        if not m.get("source"):
            return None
        sha = (m.get("source_sha") or "")[:7]
        return f"{m['source']}@{sha}" if sha else m["source"]

    def source_label(self, raw) -> str | None:
        """DB 출처 값(ko_source, locations.origin) → 표시 표기. None/QuestieDB 계층 → base_source(),
        `foreverdb` 계층 → `foreverdb@<meta.foreverdb_version>`, `wago` 계층과 `wago:<표>@빌드` → meta.wago_source,
        클라이언트 값(`client-wdb@…`, `addon-tooltip@…`, `client-cache@…`, `addon-api@…`) → `게임 클라이언트@<@ 뒤 값>`, 그 밖은 값 그대로(30자)."""
        if raw is None or raw in self.QUESTIE_ORIGINS:
            return self.base_source()
        raw = str(raw)
        m = self._source_meta()
        if raw == "foreverdb":
            v = m.get("foreverdb_version")
            return f"foreverdb@{v}" if v else "foreverdb"
        if (raw == "wago" or raw.startswith("wago:")) and m.get("wago_source"):
            return m["wago_source"][: self.SOURCE_LABEL_MAX]
        for pre in self.CLIENT_PREFIXES:
            if raw.startswith(pre):
                return ("게임 클라이언트@" + raw[len(pre):])[: self.SOURCE_LABEL_MAX]
        return raw[: self.SOURCE_LABEL_MAX]

    def name_source(self, k: str, ident: int) -> str | None:
        """한국어 이름의 출처 표기(엔티티 표의 행 값으로):
        - npcs·items·objects 의 `ko_source` 가 있으면 그 값(이름을 채운 원천: forever-db, wago, 게임 클라이언트).
        - quests 의 `ko_source` 는 목표 문장(objectives_ko)을 채운 표시라 이름 출처로 쓰지 않는다(tools/wowf_db/foreverdb.py).
        - quests 의 제목이 `quest_titles_ko`(게임 클라이언트 제목 사이드카) 값과 같으면 `게임 클라이언트@<meta.titles_ko_build>`.
        - 그 밖에는 행의 `origin`: `foreverdb`(forever-db 가 더한 행), `wago`(wago 가 더한 행), 나머지는 QuestieDB 계층(기본 원천).
        - 엔티티 표에 한국어 이름이 없고 names_ko 표에만 있으면 기본 원천."""
        table = KINDS.get(k)
        if not table:
            return None
        cols = self._cols(table)
        if "name_ko" not in cols:
            return self.base_source()
        pick = ["name_ko"] + [c for c in ("ko_source", "origin") if c in cols]
        try:
            r = self._q(f"SELECT {', '.join(pick)} FROM {table} WHERE id = ?", (int(ident),))
        except sqlite3.Error:
            r = []
        if not r or not r[0][0]:
            return self.base_source()
        row = dict(zip(pick, r[0]))
        if table == "quests" and self._has("quest_titles_ko"):
            # 퀘스트 제목 사이드카(게임 클라이언트 제목)가 quests.name_ko 를 쓴다(tools/wowf_db/delta.py apply_titles)
            try:
                t = self._q("SELECT title_ko FROM quest_titles_ko WHERE quest_id = ?", (int(ident),))
            except sqlite3.Error:
                t = []
            if t and t[0][0] == row["name_ko"]:
                b = self._source_meta().get("titles_ko_build")
                return "게임 클라이언트" + (f"@{b}" if b else "")
        if row.get("ko_source") and table != "quests":
            return self.source_label(row["ko_source"])
        return self.source_label(row.get("origin"))

    def coord_source(self, k: str, ident: int) -> str | None:
        """NPC 좌표의 출처 표기: entity() 가 고르는 locations 행(같은 순서)의 origin 열."""
        if k != "g" or "origin" not in self._cols("locations"):
            return self.base_source()
        try:
            r = self._q("SELECT origin FROM locations WHERE kind = 'npc' AND id = ? AND status = 'ok' "
                        "AND ui_map_id IS NOT NULL AND x IS NOT NULL ORDER BY rowid LIMIT 1", (int(ident),))
        except sqlite3.Error:
            r = []
        return self.source_label(r[0][0] if r else None)


def _quest_alts_module():
    """tools/wowf_db/quest_alts.py 를 sys.path 를 바꾸지 않고 읽는다."""
    name = "wowf_db_quest_alts"
    spec = importlib.util.spec_from_file_location(name, wask_paths.wowf_db_dir() / "quest_alts.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod
