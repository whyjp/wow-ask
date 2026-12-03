"""로컬 DB(`data/db/local.sqlite`, docs/14) 조회기: 이름 해석과 한국어 이름·좌표 보강. 표준 라이브러리만.

QuestieDB 파생이라 퀘스트(q)·NPC(g)·아이템(i)만 있다. 기술(s)은 없으므로 wowdb 경로를 그대로 쓴다.
읽기 전용(`mode=ro`, `PRAGMA query_only`), 매개변수화 질의만 쓴다. 네트워크 없음.
"""
from __future__ import annotations

import re
import sqlite3
import threading
from pathlib import Path

KINDS = {"q": "quests", "g": "npcs", "i": "items"}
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
