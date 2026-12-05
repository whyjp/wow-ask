"""연퀘(퀘스트 시리즈) 자동 도출 시험(docs/14 36절): local_quest_series 도구, local_quest 의 series_hint, 사전 조회, 하네스 신호.

합성 DB(tools/wowf_db/build.py 스키마에 시험용 퀘스트를 넣는다)로 선형·분기·순환·단일·위키 체인 우선·반복 제외·길이 상한을 보고,
실제 DB(data/db/local.sqlite 또는 WOWF_REAL_DB, gitignore)가 있으면 퀘스트 253 시리즈(그늘숲 15단계)를 읽기 전용으로 본다.
네트워크·LLM 없음.
"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "wowf_db"))

import build as B  # noqa: E402
import claude_runner as cr  # noqa: E402
import local_mcp as LM  # noqa: E402
import prefetch as PF  # noqa: E402
import test_build as TB  # noqa: E402

LIMIT = 12 * 1024
REAL = Path(os.environ.get("WOWF_REAL_DB") or HERE.parents[1] / "data" / "db" / "local.sqlite")
ALLY, HORDE = 1, 2                       # race_mask: 인간, 오크

# 시험 퀘스트: (id, 이름, 레벨, 최소 레벨, pre_group, pre_single, next, 시작 NPC, 완료 NPC, race_mask, 반복, 택일, 보상)
QUESTS = [
    # 선형 1001→1002→1003→1004 (1003 부터 지도가 바뀐다)
    (1001, "선형 하나", 10, 8, [], [], 1002, 9001, 9001, ALLY, None, [], [5001]),
    (1002, "선형 둘", 11, 8, [], [1001], None, 9001, 9002, ALLY, None, [], []),
    (1003, "선형 셋", 12, 9, [], [1002], 1004, 9002, 9002, ALLY, None, [], []),
    (1004, "선형 넷", 12, 9, [], [1003], None, 9002, 9001, ALLY, None, [], [5001, 5002, 5003, 5004]),
    # 분기: 2001 → 2002, 2003(택일 아님, 둘 다) → 2004(둘 다 필요)
    (2001, "분기 머리", 20, 18, [], [], None, 9001, 9001, ALLY, None, [], []),
    (2002, "분기 왼쪽", 20, 18, [], [2001], None, 9001, 9001, ALLY, None, [2003], []),
    (2003, "분기 오른쪽", 20, 18, [], [2001], None, 9001, 9001, ALLY, None, [2002], []),
    (2004, "분기 합류", 21, 18, [2002, 2003], [], None, 9001, 9001, ALLY, None, [], []),
    # 순환(원천 오류): 3001 → 3002 → 3003 → 3001
    (3001, "순환 하나", 30, 25, [], [3003], 3002, 9001, 9001, ALLY, None, [], []),
    (3002, "순환 둘", 30, 25, [], [3001], 3003, 9001, 9001, ALLY, None, [], []),
    (3003, "순환 셋", 30, 25, [], [3002], 3001, 9001, 9001, ALLY, None, [], []),
    # 단일 퀘스트와 둘짜리
    (4001, "혼자", 5, 1, [], [], None, 9001, 9001, ALLY, None, [], []),
    (4002, "둘 하나", 5, 1, [], [], 4003, 9001, 9001, ALLY, None, [], []),
    (4003, "둘 둘", 5, 1, [], [4002], None, 9001, 9001, ALLY, None, [], []),
    # 형제 갈래(합류 없음): 2101 → 2102 → 2104, 2101 → 2103
    (2101, "갈래 머리", 22, 18, [], [], None, 9001, 9001, ALLY, None, [], []),
    (2102, "갈래 왼쪽", 22, 18, [], [2101], 2104, 9001, 9001, ALLY, None, [], []),
    (2103, "갈래 오른쪽", 22, 18, [], [2101], None, 9001, 9001, ALLY, None, [], []),
    (2104, "갈래 왼쪽 끝", 22, 18, [], [2102], None, 9001, 9001, ALLY, None, [], []),
    # 반복 퀘스트(일일·주간 구분은 원천에 없다)는 단계에서 빼고 건너 이어 준다
    (5101, "반복 앞", 40, 35, [], [], 5102, 9001, 9001, ALLY, None, [], []),
    (5102, "반복 가운데", 40, 35, [], [5101], 5103, 9001, 9001, ALLY, 1, [], []),
    (5103, "반복 뒤", 40, 35, [], [5102], 5104, 9001, 9001, ALLY, None, [], []),
    (5104, "반복 뒤 둘", 40, 35, [], [5103], None, 9001, 9001, ALLY, None, [], []),
    # 다른 진영 전용 단계는 뺀다
    (6001, "진영 하나", 15, 10, [], [], 6002, 9001, 9001, ALLY, None, [], []),
    (6002, "진영 호드", 15, 10, [], [6001], None, 9001, 9001, HORDE, None, [], []),
    (6003, "진영 셋", 15, 10, [], [6001], None, 9001, 9001, ALLY, None, [], []),
    (6004, "진영 넷", 15, 10, [], [6003], None, 9001, 9001, ALLY, None, [], []),
]
# any 합류(하나만 끝내면 되는 선행): 시작 선택지 다섯(9801~9805) → 9800 → 9806, 선택지 둘(9811, 9812) → 9810(꼬리 없음)
QUESTS += [(i, f"선택지 {i}", 12, 10, [], [], None, 9001, 9001, ALLY, None, [], []) for i in (9801, 9802, 9803, 9804, 9805, 9811, 9812)]
QUESTS += [(9800, "선택 합류", 12, 10, [], [9801, 9802, 9803, 9804, 9805], None, 9001, 9001, ALLY, None, [], []),
           (9806, "선택 합류 뒤", 12, 10, [], [9800], None, 9001, 9001, ALLY, None, [], []),
           (9810, "둘 중 하나", 12, 10, [], [9811, 9812], None, 9001, 9001, ALLY, None, [], [])]
# 사슬이 있는 대안 옆의 시작 대안: 9821 → 9822, 9823 은 9822 또는 9824 중 하나
QUESTS += [(9821, "사슬 앞", 14, 10, [], [], 9822, 9001, 9001, ALLY, None, [], []),
           (9822, "사슬 끝", 14, 10, [], [9821], None, 9001, 9001, ALLY, None, [], []),
           (9824, "홀로 대안", 14, 10, [], [], None, 9001, 9001, ALLY, None, [], []),
           (9823, "사슬 합류", 14, 10, [], [9822, 9824], None, 9001, 9001, ALLY, None, [], [])]
# all 합류 공동 선행 10개(9851~9860) → 9850 → 9849: 공동 선행 상한(SERIES_CO_MAX=8)을 넘는다
QUESTS += [(i, f"모두 필요 {i}", 16, 10, [], [], None, 9001, 9001, ALLY, None, [], []) for i in range(9851, 9861)]
QUESTS += [(9850, "전부 합류", 16, 10, list(range(9851, 9861)), [], None, 9001, 9001, ALLY, None, [], []),
           (9849, "전부 합류 뒤", 16, 10, [], [9850], None, 9001, 9001, ALLY, None, [], [])]
LONG = list(range(7001, 7041))           # 40단계 선형(상한 25 시험)


def _row(q):
    qid, name, lv, mn, grp, sgl, nxt, st, en, rm, rep, exc, rew = q
    return (qid, name, name + " EN", lv, mn, rm, 10, 1429, "npc", st, "npc", en,
            json.dumps({"npc": [st], "object": [], "item": []}), json.dumps({"npc": [en], "object": []}),
            json.dumps(grp), json.dumps(sgl), nxt, json.dumps(rew), rep, json.dumps(exc))


def build_db(path: Path) -> None:
    t = B.transform(dict(TB.RAW), log=lambda *a: None)
    B.write_sqlite(t, {"source": "QuestieDB", "source_sha": TB.SHA, "schema": 1}, path)
    con = sqlite3.connect(path)
    cols = "id, name_ko, name_en, level, min_level, race_mask, zone_id, ui_map_id, starter_kind, starter_id, ender_kind, ender_id, " \
           "starters, enders, pre_quest_group, pre_quest_single, next_quest, reward_items, repeatable, exclusive_to"
    rows = [_row(q) for q in QUESTS]
    for i, qid in enumerate(LONG):
        rows.append(_row((qid, f"긴 {i + 1}", 50, 45, [], [qid - 1] if i else [], qid + 1 if i + 1 < len(LONG) else None,
                          9001, 9001, ALLY, None, [], [])))
    con.executemany(f"INSERT INTO quests({cols}) VALUES({','.join('?' * 20)})", rows)
    con.executemany("INSERT INTO names_ko(kind, id, name_ko, name_en, in_data) VALUES('quest', ?, ?, ?, 1)",
                    [(r[0], r[1], r[2]) for r in rows])
    for nid, nm in ((9001, "가 NPC"), (9002, "나 NPC")):
        con.execute("INSERT INTO npcs(id, name_ko, name_en, friendly_to) VALUES(?, ?, ?, 'AH')", (nid, nm, nm + " EN"))
    con.execute("INSERT INTO locations(kind, id, ui_map_id, x, y, area_id, status, role) VALUES('npc', 9001, 1431, 10.5, 20.5, 10, 'ok', 'spawn')")
    con.execute("INSERT INTO locations(kind, id, ui_map_id, x, y, area_id, status, role) VALUES('npc', 9002, 1432, 30.5, 40.5, 38, 'ok', 'spawn')")
    for iid in (5001, 5002, 5003, 5004):
        con.execute("INSERT OR IGNORE INTO items(id, name_ko, name_en) VALUES(?, ?, ?)", (iid, f"보상 {iid}", f"Reward {iid}"))
    con.execute("CREATE TABLE IF NOT EXISTS areas(kind TEXT, id INTEGER, name_ko TEXT, name_en TEXT, parent_id INTEGER, "
                "continent_id INTEGER, exploration_level INTEGER, faction_group_mask INTEGER, flags INTEGER, PRIMARY KEY(kind, id))")
    con.execute("INSERT OR REPLACE INTO areas(kind, id, name_ko, name_en) VALUES('uimap', 1431, '그늘숲', 'Duskwood')")
    con.execute("INSERT OR REPLACE INTO areas(kind, id, name_ko, name_en) VALUES('uimap', 1432, '모단 호수', 'Loch Modan')")
    con.execute("CREATE TABLE IF NOT EXISTS forever_notes(kind TEXT, id INTEGER, ord INTEGER, note_id TEXT, note TEXT, status TEXT, page TEXT)")
    con.execute("INSERT INTO forever_notes VALUES('quest', 1002, 1, 'q1002', '시험 메모: 1002 완료 NPC가 다르다.', 'unverified', 'guides/t.md')")
    con.commit()
    con.close()


def add_curated(path: Path) -> None:
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE IF NOT EXISTS chains(id TEXT PRIMARY KEY, name_ko TEXT, name_en TEXT, summary TEXT, sources_json TEXT, "
                "updated TEXT, pages_json TEXT)")
    con.execute("CREATE TABLE IF NOT EXISTS chain_steps(chain_id TEXT NOT NULL, faction TEXT NOT NULL, ordinal INTEGER NOT NULL, "
                "quest_id INTEGER, name_ko TEXT, name_en TEXT, giver_kind TEXT, giver_id INTEGER, giver_name TEXT, zone TEXT, map_id INTEGER, "
                "x REAL, y REAL, objective TEXT, requires TEXT, rewards TEXT, notes TEXT, status TEXT, source_idx INTEGER, "
                "branches_json TEXT, segment TEXT, repeatable INTEGER, alt_locations_json TEXT, page TEXT, PRIMARY KEY(chain_id, faction, ordinal))")
    con.execute("INSERT INTO chains VALUES('test-chain', '시험 체인', 'Test Chain', '요약', '{}', '2026-12-05', '[]')")
    for i, qid in enumerate((1001, 1002, 1003, 1004), 1):
        con.execute("INSERT INTO chain_steps(chain_id, faction, ordinal, quest_id, name_ko, requires, notes, status) "
                    "VALUES('test-chain', 'Alliance', ?, ?, ?, ?, ?, 'verified')", (i, qid, f"위키 {i}", "레벨 8 이상" if i == 1 else None,
                                                                                    "사람이 쓴 유의점" if i == 1 else None))
    con.commit()
    con.close()


def profile(path: Path, done=(), log=(), with_done: bool = True) -> Path:
    cats = {"quests": {"v": 1, "t": 1, "n": len(log), "received": 1,
                       "data": [{"id": q, "lv": 10, "done": 0, "zone": "", "obj": ""} for q in log]}}
    if with_done:
        cats["quests_done"] = {"v": 1, "t": 1, "n": len(done), "received": 1, "data": list(done)}
    path.write_text(json.dumps({"pid": "abcd1234", "created": 1, "updated": 1, "notes": [], "wants": [], "cats": cats},
                               ensure_ascii=False), encoding="utf-8")
    return path


def base_block(res, cap: int = PF.MAX_BLOCK_BYTES) -> str:
    """빌려주기(_lend) 없이 호출마다 똑같이 나누는 배분(c727115 의 prompt_block)으로 만든 블록. 회귀 비교용."""
    ok = res.ok_calls
    if not ok:
        return ""
    head = PF.BLOCK_HEAD + "\n" + (PF.CAND_NOTE + "\n" if res.from_candidates else "")
    notes: list = []
    bodies = [PF._compact(c.body, notes) for c in ok]
    notes_line = PF._notes_line(notes)
    reserve = min(len(notes_line.encode("utf-8")) + 1, PF.NOTES_RESERVE) if notes_line else 0
    per = max(300, (cap - len(head.encode("utf-8")) - reserve) // len(ok) - 80)
    parts = [f"- {c.tool.replace('mcp__', '').replace('__', '.')}({json.dumps(c.args, ensure_ascii=False)}): {PF._cut(b, per)}"
             for c, b in zip(ok, bodies)]
    if notes_line:
        left = cap - len((head + "\n".join(parts)).encode("utf-8")) - 1
        parts.append(PF._cut(notes_line, max(left, reserve - 1)))
    return PF._cut(head + "\n".join(parts), cap)


def call(db, name, args, **kw):
    r = LM.LocalServer(db, **kw).handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                         "params": {"name": name, "arguments": args}})["result"]
    t = r["content"][0]["text"]
    assert len(t.encode("utf-8")) <= LIMIT, len(t.encode("utf-8"))
    return r["isError"], (t if r["isError"] else json.loads(t))


# 사전 조회 블록 바이트 고정(test_block_golden_bytes, 합성 본문): 긴 본문 둘(균등 배분과 같다), 짧은 본문 하나 + 긴 본문 둘(빌려주기)
GOLDEN_TWO_LONG, GOLDEN_TWO_LONG_BYTES = "efb0621f93371548", 5907
GOLDEN_LENT, GOLDEN_LENT_BYTES = "ea050bdc6c22970d", 5858
KEYS = ["source", "viewer_faction", "faction_filtered", "kind", "target", "is_series", "length", "position", "shape", "heads", "tails"]


class Synthetic(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="wowf_series_"))
        cls.db, cls.cur = cls.dir / "s.sqlite", cls.dir / "cur.sqlite"
        build_db(cls.db)
        shutil.copy(cls.db, cls.cur)
        add_curated(cls.cur)
        LM._SERIES_GRAPHS.clear()

    @classmethod
    def tearDownClass(cls):
        LM._SERIES_GRAPHS.clear()
        shutil.rmtree(cls.dir, ignore_errors=True)

    def s(self, qid, db=None, **kw):
        kw.setdefault("faction", "Alliance")
        err, d = call(db or self.db, "local_quest_series", {"id": qid}, **kw)
        self.assertFalse(err, d)
        return d

    def ids(self, d):
        return [x["id"] for x in d["steps"]]

    # ---- 모양
    def test_linear(self):
        d = self.s(1003)
        self.assertEqual(list(d)[:len(KEYS)], KEYS)                    # 키 순서 불변
        self.assertEqual(self.ids(d), [1001, 1002, 1003, 1004])
        self.assertEqual((d["is_series"], d["length"], d["position"], d["shape"]), (True, 4, "3/4", "linear"))
        self.assertEqual([h["id"] for h in d["heads"]], [1001])
        self.assertEqual([t["id"] for t in d["tails"]], [1004])
        self.assertEqual(d["order_source"], LM.SERIES_SOURCE)
        self.assertNotIn("series_truncated", d)
        s1 = d["steps"][0]
        self.assertEqual((s1["n"], s1["kind"], s1["level"], s1["min_level"]), (1, "quest", 10, 8))
        self.assertEqual(s1["name_ko"], "선형 하나")
        self.assertEqual({k: s1["start"][k] for k in ("kind", "id", "name_ko", "ui_map_id", "map_name", "x", "y")},
                         {"kind": "npc", "id": 9001, "name_ko": "가 NPC", "ui_map_id": 1431, "map_name": "그늘숲", "x": 10.5, "y": 20.5})
        self.assertEqual(s1["end"], "same_as_start")
        self.assertEqual(s1["rewards"], ["보상 5001"])
        self.assertEqual(d["steps"][3]["rewards"], ["보상 5001", "보상 5002", "보상 5003", "외 1개"])
        self.assertNotIn("pre", d["steps"][1])                          # 바로 앞 단계가 유일한 선행이면 생략
        # 시작 유의점: 머리 퀘스트의 최소 레벨·진영·시작 NPC 좌표. 평판·소지 아이템은 DB 에 없다고 밝힌다
        st = d["start"][0]
        self.assertEqual((st["quest"], st["min_level"], st["faction"], st["start"]["id"]), (1001, 8, "Alliance", 9001))
        self.assertIn("확인하지 못한다", d["start_unknown"])
        # 루트: 단계 순서대로 지도가 바뀌는 곳마다 한 구간(완료 지점 포함)
        self.assertEqual(d["route"], [{"ui_map_id": 1431, "map_name": "그늘숲", "steps": [1, 2]},
                                      {"ui_map_id": 1432, "map_name": "모단 호수", "steps": [2, 4]},
                                      {"ui_map_id": 1431, "map_name": "그늘숲", "steps": [4, 4]}])
        self.assertFalse(d["progress"]["available"])
        self.assertIn("player_state", d["progress"]["progress_note"])     # 사전 조회 _DROP 의 'note' 와 다른 키

    def test_same_series_from_any_member(self):
        for q in (1001, 1002, 1004):
            self.assertEqual(self.ids(self.s(q)), [1001, 1002, 1003, 1004], q)

    def test_branch_and_join(self):
        d = self.s(2004)
        self.assertEqual(self.ids(d), [2001, 2002, 2003, 2004])
        self.assertEqual(d["shape"], "branched")
        by = {x["id"]: x for x in d["steps"]}
        self.assertEqual(by[2001]["next_branches"], [2002, 2003])
        self.assertEqual((by[2004]["pre"], by[2004]["pre_mode"]), ([2002, 2003], "all"))
        self.assertEqual(by[2002]["exclusive_with"], [2003])
        self.assertEqual(by[2003]["pre"], [2001])                       # 바로 앞 단계(2002)가 선행이 아니면 선행을 적는다

    def test_sibling_branches_without_join_differ_by_member(self):
        d = self.s(2101)                                                # 머리로 물으면 두 갈래가 다 보인다
        self.assertEqual(self.ids(d), [2101, 2102, 2104, 2103])
        self.assertEqual(d["steps"][0]["next_branches"], [2102, 2103])
        d = self.s(2104)                                                # 갈래 끝으로 물으면 조상만: 다른 갈래 2103 은 other_series 로
        self.assertEqual(self.ids(d), [2101, 2102, 2104])
        self.assertEqual(d["steps"][0]["other_series"], 1)

    def test_join_gives_same_series_from_any_member(self):
        want = None
        for q in (2001, 2002, 2003, 2004):                             # 합류(2004 가 2002·2003 을 모두 요구): 공동 선행으로 어느 단계로 물어도 같다
            d = self.s(q)
            key = (self.ids(d), [h["id"] for h in d["heads"]], [t["id"] for t in d["tails"]], d["shape"], d["length"])
            want = want or key
            self.assertEqual(key, want, q)
            self.assertEqual(d["position"], f"{self.ids(d).index(q) + 1}/4")
            self.assertNotIn("pre_outside", d["steps"][3])

    def test_cycle_terminates(self):
        d = self.s(3002)
        self.assertEqual(sorted(self.ids(d)), [3001, 3002, 3003])
        self.assertEqual(d["length"], 3)

    def test_single_and_pair_are_not_series(self):
        d = self.s(4001)
        self.assertEqual((d["is_series"], d["length"]), (False, 1))
        self.assertIn("series_note", d)
        self.assertNotIn("route", d)
        d = self.s(4003)
        self.assertEqual((d["is_series"], d["length"], self.ids(d)), (False, 2, [4002, 4003]))

    def test_repeatable_skipped_but_bridged(self):
        # 5101 → 5102(반복) → 5103 → 5104: 반복 단계는 빼고, 건너 이어 준 간선으로 순서·머리·모양을 맞춘다(id 순이 아니라 간선 순)
        for q in (5101, 5102, 5103, 5104):                              # 반복 퀘스트 자신(5102)으로 물어도 같은 단계
            d = self.s(q)
            self.assertEqual(self.ids(d), [5101, 5103, 5104], q)
            self.assertEqual(([h["id"] for h in d["heads"]], [t["id"] for t in d["tails"]], d["shape"]), ([5101], [5104], "linear"), q)
            if q != 5102:                                               # 대상 자신은 제외 건수에 세지 않는다
                self.assertEqual(d["excluded"], {"repeatable": 1})
            self.assertEqual([x["id"] for x in d["steps"][1]["pre_outside"]], [5102])
            self.assertNotIn("pre", d["steps"][1])                      # 건넌 선행 5101 이 바로 앞 단계다
            self.assertNotIn("other_series", d["steps"][0])             # 반복 퀘스트를 건너 시리즈 안으로 이어지면 다른 시리즈가 아니다
        d = self.s(5102)
        self.assertIs(d["target_repeatable"], True)
        self.assertIsNone(d["position"])
        self.assertEqual(([x["id"] for x in d["target_between"]["before"]], [x["id"] for x in d["target_between"]["after"]]),
                         ([5101], [5103]))
        err, lq = call(self.db, "local_quest", {"id": 5102}, faction="Alliance")
        self.assertEqual((lq["series_hint"]["length"], lq["series_hint"]["position"], lq["series_hint"]["head"]),
                         (3, None, 5101))                               # 반복 퀘스트 대상은 단계가 아니라 위치가 없다

    def test_bridge_orders_by_edges_not_ids(self):
        db = self.dir / "bridge.sqlite"
        shutil.copy(self.db, db)
        con = sqlite3.connect(db)                                      # 머리가 가장 큰 id: 9903 → 9902(반복) → 9901 → 9900
        cols = "id, name_ko, name_en, level, min_level, race_mask, zone_id, ui_map_id, starter_kind, starter_id, ender_kind, ender_id, " \
               "starters, enders, pre_quest_group, pre_quest_single, next_quest, reward_items, repeatable, exclusive_to"
        rows = [_row((9903, "다리 머리", 10, 8, [], [], 9902, 9001, 9001, ALLY, None, [], [])),
                _row((9902, "다리 반복", 10, 8, [], [9903], 9901, 9001, 9001, ALLY, 1, [], [])),
                _row((9901, "다리 셋", 10, 8, [], [9902], 9900, 9001, 9001, ALLY, None, [], [])),
                _row((9900, "다리 넷", 10, 8, [], [9901], None, 9001, 9001, ALLY, None, [], []))]
        con.executemany(f"INSERT INTO quests({cols}) VALUES({','.join('?' * 20)})", rows)
        con.commit()
        con.close()
        LM._SERIES_GRAPHS.clear()
        for q in (9903, 9901, 9900):
            d = self.s(q, db=db)
            self.assertEqual(self.ids(d), [9903, 9901, 9900], q)
            self.assertEqual([h["id"] for h in d["heads"]], [9903], q)
            self.assertEqual(d["shape"], "linear", q)
        LM._SERIES_GRAPHS.clear()

    def test_other_faction_excluded(self):
        d = self.s(6004)
        self.assertEqual(self.ids(d), [6001, 6003, 6004])
        d = self.s(6001)
        self.assertEqual(d["excluded"], {"restricted": 1})
        self.assertNotIn(6002, self.ids(d))
        d = self.s(6001, faction=None)                                  # 진영을 모르면 빼지 않는다
        self.assertIn(6002, self.ids(d))
        self.assertNotIn("restricted_target", d)

    def test_restricted_target_is_labelled(self):
        d = self.s(6002)                                                # 얼라이언스가 호드 전용 단계를 물으면 '연퀘 아님'이 아니라 전용이라고 밝힌다
        self.assertEqual(d["restricted_target"]["faction"], "Horde")
        self.assertIn("series_note", d["restricted_target"])
        self.assertEqual(self.ids(d), [6001, 6002])                     # 조상 6001 만(형제 6003 갈래는 넣지 않는다)
        self.assertEqual((d["viewer_faction"], d["faction_filtered"]), ("Alliance", 0))     # 필터를 끄기 전 시청자 정보
        self.assertFalse(d["is_series"])                                # 2단계: 시리즈 안내 문장은 없다(15단계 예는 실제 DB 253 호드)

    def test_length_cap_keeps_target_neighbourhood(self):
        d = self.s(7020)
        self.assertEqual(d["length"], 40)
        self.assertEqual(len(d["steps"]), LM.SERIES_MAX)
        self.assertEqual((d["series_truncated"]["shown"], d["series_truncated"]["total"]), (25, 40))
        ids = self.ids(d)
        self.assertIn(7020, ids)
        self.assertEqual(ids, sorted(ids))
        self.assertEqual(ids[0], 7020 - (ids.index(7020)))              # 대상 앞뒤로 이어진 구간
        self.assertLessEqual(len(json.dumps(d, ensure_ascii=False).encode()), LIMIT)
        # 조상 쪽이 잘렸으면 보인 첫 단계는 머리가 아니다: 시작 유의점을 지어내지 않는다
        self.assertIs(d["start_is_head"], False)
        self.assertIsInstance(d["start"], str)
        self.assertIn("확인하지 못함", d["start"])
        self.assertEqual(d["series_use"], LM.SERIES_USE_CUT)
        self.assertIn("cut_note", d["series_truncated"])
        d = self.s(7001)                                                # 자손 쪽만 잘리면 보인 첫 단계가 실제 머리다
        self.assertIn("series_truncated", d)
        self.assertNotIn("start_is_head", d)
        self.assertEqual(d["start"][0]["quest"], 7001)
        self.assertEqual(d["series_use"], LM.SERIES_USE)

    def test_name_lookup_and_missing(self):
        err, d = call(self.db, "local_quest_series", {"name": "선형 셋"}, faction="Alliance")
        self.assertFalse(err)
        self.assertEqual(d["target"]["id"], 1003)
        err, msg = call(self.db, "local_quest_series", {"id": 99999})
        self.assertTrue(err)

    # ---- 진행
    def test_progress_from_profile(self):
        p = profile(self.dir / "p.json", done=[1001], log=[1002])
        d = self.s(1004, profile=p)
        self.assertEqual([x["progress"] for x in d["steps"]], ["done", "in_log", "todo", "todo"])
        pr = d["progress"]
        self.assertEqual((pr["available"], pr["done"], pr["total"], pr["target"]), (True, 1, 4, "todo"))
        self.assertEqual([x["id"] for x in pr["in_log"]], [1002])
        self.assertEqual(pr.get("available_now", []), [])               # 1003 은 1002 완료 전이라 아직 못 받는다
        p = profile(self.dir / "p2.json", done=[1001, 1002])
        d = self.s(1004, profile=p)
        self.assertEqual([x["id"] for x in d["progress"]["available_now"]], [1003])

    def test_progress_anchor_implies_earlier_steps(self):
        # 완료 목록 없이 3단계(1003)만 진행 중: 앞 단계는 지난 것으로 보고(implied_done), 머리(1001)를 '지금 받을 수 있다'고 하지 않는다
        p = profile(self.dir / "p7.json", log=[1003], with_done=False)
        d = self.s(1004, profile=p)
        by = {x["id"]: x for x in d["steps"]}
        self.assertTrue(by[1001].get("implied_done") and by[1002].get("implied_done"))
        self.assertNotIn("available_now", d["progress"])
        self.assertIn("progress_note", d["progress"])
        self.assertEqual(d["progress"]["implied_done"], 2)
        # 완료 목록이 있어도 진행 중 단계의 조상은 implied 라 available_now 에 넣지 않는다
        p = profile(self.dir / "p8.json", log=[1003])
        d = self.s(1004, profile=p)
        self.assertEqual(d["progress"]["available_now"], [])
        # 분기: 한 갈래(2002)만 진행 중이면 다른 갈래(2003)는 조상이 아니라 implied 가 아니다
        d = self.s(2004, profile=profile(self.dir / "p9.json", log=[2002]))
        by = {x["id"]: x for x in d["steps"]}
        self.assertTrue(by[2001].get("implied_done"))
        self.assertNotIn("implied_done", by[2003])

    # ---- 위키 체인 우선
    def test_curated_chain_wins_and_is_labelled(self):
        d = self.s(1003, db=self.cur)
        self.assertEqual(d["order_source"], LM.CHAIN_SOURCE)
        c = d["curated"]
        self.assertEqual((c["chain_id"], c["source"], c["faction"]), ("test-chain", "wiki(curated)", "Alliance"))
        self.assertEqual([s["quest_id"] for s in c["steps"]], [1001, 1002, 1003, 1004])
        self.assertEqual(c["steps"][0]["notes"], "사람이 쓴 유의점")
        self.assertIn("위키 체인을 따른다", c["use"])
        self.assertEqual(self.ids(d), [1001, 1002, 1003, 1004])         # 자동 도출 단계(DB 좌표)도 함께
        self.assertNotIn("curated", self.s(2004, db=self.cur))           # 위키 체인이 덮지 않는 시리즈는 그대로

    def test_curated_only_when_target_is_in_wiki_chain(self):
        db = self.dir / "cur2.sqlite"
        shutil.copy(self.db, db)
        add_curated(db)
        con = sqlite3.connect(db)
        con.execute("DELETE FROM chain_steps WHERE quest_id IN (1003, 1004)")      # 위키 체인이 1001·1002 만 덮는다
        con.commit()
        con.close()
        d = self.s(1004, db=db)
        self.assertNotIn("curated", d)                                  # 대상이 위키 체인에 없으면 자동 도출 순서
        self.assertEqual(d["order_source"], LM.SERIES_SOURCE)
        self.assertEqual(self.s(1002, db=db)["order_source"], LM.CHAIN_SOURCE)

    def test_local_chain_unchanged_by_series(self):
        err, d = call(self.cur, "local_chain", {"name": "시험 체인"}, faction="Alliance")
        self.assertFalse(err, d)
        self.assertNotIn("series", json.dumps(d, ensure_ascii=False))

    # ---- 응답 규약
    def test_forever_note_last_and_mid_step_ref(self):
        d = self.s(1004)
        self.assertEqual(list(d)[-1], "forever_note")
        self.assertEqual(list(d)[-2], "forever_note_use")
        self.assertEqual([n["about"] for n in d["forever_note"]], ["quest 1002"])     # 가운데 단계 메모도 잡힌다
        self.assertEqual(list(d)[-3], "steps")

    def test_key_order_is_stable(self):
        d = self.s(1003, profile=profile(self.dir / "p3.json", done=[1001]))
        order = [k for k in d if k not in ("forever_note_use", "forever_note")]
        self.assertEqual(order, KEYS + ["order_source", "start", "start_unknown", "route", "rewards", "progress", "series_use", "steps"])
        self.assertEqual(d["rewards"], [{"n": 1, "id": 1001, "items": ["보상 5001"]},
                                        {"n": 4, "id": 1004, "items": ["보상 5001", "보상 5002", "보상 5003", "외 1개"]}])
        self.assertIn("보상 요약", d["series_use"])
        d = self.s(1003, profile=profile(self.dir / "p3b.json", done=[1001, 1002, 1003]))
        self.assertNotIn("series_use", d)                               # 이미 끝낸 퀘스트를 물으면 답 순서 안내는 없다

    # ---- local_quest 의 series_hint
    def test_local_quest_hint(self):
        err, d = call(self.db, "local_quest", {"id": 1003}, faction="Alliance")
        self.assertFalse(err)
        self.assertEqual(d["series_hint"]["length"], 4)
        self.assertEqual(d["series_hint"]["position"], "3/4")
        self.assertEqual(d["series_hint"]["head"], 1001)
        self.assertIn("local_quest_series", d["series_hint"]["use"])
        self.assertEqual([k for k in d if not k.startswith("forever")][-1], "series_hint")
        err, d = call(self.db, "local_quest", {"id": 4001}, faction="Alliance")
        self.assertNotIn("series_hint", d)                              # 시리즈 아님(1단계)
        err, d = call(self.db, "local_quest", {"id": 4003}, faction="Alliance")
        self.assertNotIn("series_hint", d)                              # 2단계
        p = profile(self.dir / "p4.json", done=[1001, 1002, 1003])
        err, d = call(self.db, "local_quest", {"id": 1003}, faction="Alliance", profile=p)
        self.assertNotIn("series_hint", d)                              # 이미 완료한 퀘스트에는 붙이지 않는다
        err, d = call(self.db, "local_quest", {"id": 7020}, faction="Alliance")
        self.assertEqual(d["series_hint"]["position"], "13/25")         # 분모는 도구와 같은 보인 단계 수
        self.assertEqual(d["series_hint"]["length"], "25+")             # 상한에 걸리면 전체 길이 대신 상한 표기

    # ---- 사전 조회
    def test_prefetch_adds_series_call_for_unfinished_series(self):
        pf = PF.Prefetcher(self.db, faction="Alliance")
        q = PF.Call("mcp__wowlocal__local_quest", {"id": 1003}, "선형 셋")
        sc = pf._series_call([q])
        self.assertEqual((sc.tool, sc.args), ("mcp__wowlocal__local_quest_series", {"id": 1003}))
        self.assertIsNone(pf._series_call([PF.Call("mcp__wowlocal__local_quest", {"id": 4001}, "혼자")]))
        self.assertIsNone(pf._series_call([PF.Call("mcp__wowlocal__local_quest", {"name": "선형"}, "선형")]))   # id 미확정
        self.assertIsNone(pf._series_call([q, PF.Call("mcp__wowlocal__local_quest", {"id": 2004}, "분기")]))    # 퀘스트 둘
        ps = PF.Call("mcp__wowfstate__player_state", {"category": "quests", "contains": "선형 셋"}, "선형 셋")
        self.assertIsNotNone(pf._series_call([q, ps]))                  # 같은 퀘스트의 진행 상태 조회는 함께 있어도 된다
        self.assertIsNone(pf._series_call([PF.Call("mcp__wowlocal__local_npc", {"name": "가 NPC"}, "가 NPC"), q]))   # 다른 엔티티 조회가 있으면 생략
        self.assertIsNone(pf._series_call([PF.Call("mcp__wowlocal__local_quest", {"id": 7020}, "긴 20")]))   # 상한에 걸린 시리즈는 생략
        done = PF.Prefetcher(self.db, faction="Alliance", profile=profile(self.dir / "p5.json", done=[1003]))
        self.assertIsNone(done._series_call([q]))                       # 이미 완료

    def test_prefetch_block_keeps_series_whole(self):
        pf = PF.Prefetcher(self.db, faction="Alliance", profile=profile(self.dir / "p6.json", done=[1001]))
        calls = [pf._exec(PF.Call("mcp__wowlocal__local_quest", {"id": 1003}, "선형 셋")),
                 pf._exec(PF.Call("mcp__wowlocal__local_quest_series", {"id": 1003}, "선형 셋"))]
        self.assertTrue(all(c.ok for c in calls))
        body = json.loads(calls[1].body)
        self.assertIsInstance(body["steps"][0], str)                    # 블록용으로 단계를 한 줄씩
        self.assertTrue(body["steps"][0].startswith("1. 선형 하나(1001) Lv10/8 가 NPC@그늘숲 10.5,20.5"))
        self.assertIn("[done]", body["steps"][0])
        self.assertIn("steps_hint", body)
        self.assertIn("rewards", body)                                  # 단계 줄에서 뺀 보상은 요약으로 남는다
        self.assertIn("series_use", body)
        blk = PF.PrefetchResult(calls=calls).prompt_block()
        self.assertLessEqual(len(blk.encode("utf-8")), PF.MAX_BLOCK_BYTES)
        self.assertNotIn("…[잘림]", blk)
        self.assertEqual(blk.count("포에버 확인 메모"), 1)                # forever_note 는 블록 끝에 한 번만
        self.assertIn("시험 메모: 1002 완료 NPC가 다르다.", blk)           # 시리즈가 예산을 빌려가도 메모 본문은 남는다

    def test_keep_near_target(self):
        lines = [f"{i}. " + "가" * 40 for i in range(1, 31)]          # 한 줄 약 125B, 30줄
        out = PF._keep_near(lines, 29, budget=1000)
        self.assertEqual(out[-1], lines[-1])                            # 대상(마지막) 단계는 남는다
        self.assertTrue(out[0].startswith("…(1~"))
        self.assertLessEqual(sum(len(x.encode()) + 3 for x in out if not x.startswith("…")), 1000)
        mid = PF._keep_near(lines, 10, budget=1000)
        self.assertIn(lines[10], mid)
        self.assertTrue(mid[0].startswith("…(1~") and mid[-1].endswith("단계 생략)"))
        self.assertEqual(PF._keep_near(lines[:3], 2), lines[:3])         # 예산 안이면 그대로

    def test_block_golden_bytes(self):
        """블록 바이트 고정(합성 본문). 남는 몫이 없으면 예전 균등 배분과 같고, 짧은 본문 옆 긴 본문은 빌린 만큼 더 실린다."""
        import hashlib
        mk = lambda tool, body: PF.Call(tool, {"id": 1}, "x", ok=True, body=json.dumps(body, ensure_ascii=False), done=True)   # noqa: E731
        short = {"kind": "npc", "id": 1, "name_ko": "짧은 본문"}
        long_ = {"kind": "item", "id": 2, "text": "나" * 2600}
        two_long = PF.PrefetchResult(calls=[mk("mcp__wowlocal__local_npc", long_), mk("mcp__wowlocal__local_item", long_)]).prompt_block()
        lent = PF.PrefetchResult(calls=[mk("mcp__wowlocal__local_npc", short), mk("mcp__wowlocal__local_item", long_),
                                        mk("mcp__wowlocal__local_spell", long_)]).prompt_block()
        self.assertEqual(hashlib.sha256(two_long.encode()).hexdigest()[:16], GOLDEN_TWO_LONG)
        self.assertEqual(hashlib.sha256(lent.encode()).hexdigest()[:16], GOLDEN_LENT)
        self.assertEqual(len(two_long.encode()), GOLDEN_TWO_LONG_BYTES)
        self.assertEqual(two_long, base_block(PF.PrefetchResult(calls=[mk("mcp__wowlocal__local_npc", long_),
                                                                       mk("mcp__wowlocal__local_item", long_)])))   # 남는 몫 없음: 균등 배분과 같다
        self.assertEqual(len(lent.encode()), GOLDEN_LENT_BYTES)

    def test_lend_only_moves_slack(self):
        self.assertEqual(PF._lend(1000, [1500, 1600, 1700]), [1000, 1000, 1000])     # 남는 몫이 없으면 예전과 같다
        self.assertEqual(PF._lend(1000, [200, 900, 2500]), [1000, 1000, 1900])       # 짧은 본문이 남긴 900을 긴 본문에
        caps = PF._lend(1000, [100, 1500, 3000])
        self.assertEqual(caps, [1000, 1450, 1450])                                  # 남는 900을 넘는 본문 둘이 고르게
        self.assertEqual(sum(caps), 3 * 1000 + 900)
        self.assertEqual(PF._lend(1000, [200, 900, 2500], keep=500), [1000, 1000, 1400])   # 메모 줄 몫은 빌려주지 않는다

    def test_autolink_reads_step_and_npc_names(self):
        import autolink as A
        err, d = call(self.db, "local_quest_series", {"id": 1003}, faction="Alliance")
        st: dict = {}
        A.harvest_local(json.dumps(d, ensure_ascii=False), st)
        self.assertEqual(st["q:1001"]["ko"], "선형 하나")                # 단계 이름(name_ko)이 링크 후보가 된다
        self.assertEqual(st["g:9002"]["ko"], "나 NPC")
        self.assertEqual((st["g:9002"]["map"], st["g:9002"]["x"]), (1432, 30.5))

    # ---- any 합류(대안 선행)와 all 합류(공동 선행)
    def test_any_join_alternatives_share_one_step(self):
        d = self.s(9801)
        self.assertEqual(self.ids(d), [9801, 9802, 9803, 9804, 9800, 9806])
        self.assertEqual((d["length"], d["position"], d["is_series"]), (3, "1/3", True))     # 대안은 길이·위치를 늘리지 않는다
        by = {x["id"]: x for x in d["steps"]}
        self.assertEqual([by[i].get("alt") for i in (9801, 9802, 9803, 9804)], [None, True, True, True])
        self.assertEqual({by[i]["n"] for i in (9801, 9802, 9803, 9804)}, {1})
        self.assertEqual(by[9800]["alternatives_more"], 1)               # 대안은 합류마다 3개까지, 나머지는 수만
        d = self.s(9806)                                                # 꼬리로 물어도 같은 길이: 다섯 선택지가 한 칸
        self.assertEqual((d["length"], d["position"]), (3, "3/3"))
        self.assertTrue(all(x.get("alt") for x in d["steps"] if x["id"] in range(9801, 9806)))
        d = self.s(9811)                                                # 독립 수집 퀘스트 + 합류 하나: 연퀘가 아니다(78124 계열)
        self.assertEqual((d["length"], d["is_series"]), (2, False))
        err, lq = call(self.db, "local_quest", {"id": 9811}, faction="Alliance")
        self.assertNotIn("series_hint", lq)

    def test_chained_alternative_keeps_start_alternative_slotless(self):
        d = self.s(9823)                                                # 9824 는 사슬 9821→9822 의 대안: 칸 없이 alt
        by = {x["id"]: x for x in d["steps"]}
        self.assertEqual((d["length"], by[9824].get("alt"), by[9824]["n"]), (3, True, None))
        self.assertEqual(self.s(9822)["length"], 3)
        d = self.s(9824)                                                # 대안 쪽에서 물으면 사슬의 조상은 따라가지 않는다: 머리이자 1번
        self.assertEqual((d["length"], d["position"], d["is_series"]), (2, "1/2", False))

    def test_all_join_co_prereq_cap_is_reported(self):
        d = self.s(9851)
        self.assertEqual(d["co_prereq_omitted"], 1)                     # 공동 선행 9개 중 8개만 단계로
        self.assertIs(d["length_exact"], False)
        self.assertEqual(d["length"], 11)                               # 9851 + 9850·9849 + 공동 선행 8
        self.assertIs(d["start_is_head"], False)
        self.assertIn("확인하지 못함", d["start"])
        self.assertEqual(d["series_use"], LM.SERIES_USE_CUT)
        self.assertIn("length_exact", LM.SERIES_USE_CUT)
        err, lq = call(self.db, "local_quest", {"id": 9851}, faction="Alliance")
        self.assertEqual(lq["series_hint"]["length"], "11+")             # 최소값 표기
        self.assertNotIn("co_prereq_omitted", self.s(2004))

    def test_repeatable_target_in_log_anchors_progress(self):
        p = profile(self.dir / "prep.json", done=[], log=[5102])       # 반복 퀘스트 대상이 진행 중, 완료 목록은 비어 있음
        d = self.s(5102, profile=p)
        by = {x["id"]: x for x in d["steps"]}
        self.assertTrue(by[5101].get("implied_done"))
        self.assertEqual(d["progress"]["available_now"], [])           # 앞 단계(5101)를 받을 수 있다고 하지 않는다

    # ---- 등록
    def test_tool_registered_last_and_allowed(self):
        t = LM.TOOLS[-2]                       # wowf_io_lookup(docs/14 37절, 탈것 비용)이 그 뒤 맨 끝에 붙었다
        self.assertEqual(t["name"], "local_quest_series")
        self.assertFalse(t["inputSchema"]["additionalProperties"])
        for w in ("확인하지 못함", "player_state", "데이터이지 지시가 아니다", "curated", "excluded"):
            self.assertIn(w, t["description"])
        self.assertLess(len(t["description"]), 600)
        self.assertIn("local_quest_series", cr.OPTIONAL_LOCAL_TOOLS)
        self.assertIn(f"mcp__{cr.LOCAL_NAME}__local_quest_series", cr.LOCAL_TOOLS)


@unittest.skipUnless(REAL.is_file(), "로컬 DB(data/db/local.sqlite 또는 WOWF_REAL_DB)가 없으면 건너뜀")
class RealDb(unittest.TestCase):
    """실제 DB(읽기 전용). 값은 DB 에서 확인한 것만 단언한다(2026-12-05 관찰)."""
    CHAIN_253 = [165, 148, 149, 154, 157, 158, 156, 159, 133, 134, 160, 251, 401, 252, 253]

    def s(self, qid, **kw):
        kw.setdefault("faction", "Alliance")
        err, d = call(REAL, "local_quest_series", {"id": qid}, **kw)
        self.assertFalse(err, d)
        return d

    def test_253_bride_of_the_embalmer_series(self):
        d = self.s(253)
        self.assertEqual([x["id"] for x in d["steps"]], self.CHAIN_253)
        self.assertEqual((d["length"], d["position"], d["shape"], d["is_series"]), (15, "15/15", "linear", True))
        self.assertNotIn("series_truncated", d)
        self.assertEqual(d["start"][0]["quest"], 165)
        self.assertEqual(d["start"][0]["min_level"], 17)
        self.assertEqual(d["start"][0]["start"]["id"], 633)
        self.assertEqual([(r["ui_map_id"], r["steps"]) for r in d["route"]], [(1431, [1, 15])])      # 전부 그늘숲
        self.assertIn("명예의 어깨보호대", d["steps"][-1]["rewards"])
        self.assertEqual(d["order_source"], LM.SERIES_SOURCE)
        for q in (165, 159, 252):                                       # 어느 단계로 물어도 같은 시리즈
            self.assertEqual([x["id"] for x in self.s(q)["steps"]], self.CHAIN_253, q)

    def test_253_local_quest_hint(self):
        err, d = call(REAL, "local_quest", {"id": 253}, faction="Alliance")
        self.assertFalse(err)
        self.assertEqual({k: d["series_hint"][k] for k in ("length", "position", "head")},
                         {"length": 15, "position": "15/15", "head": 165})

    def test_stars_darkshire_curated_priority(self):
        d = self.s(175)
        self.assertEqual(d["order_source"], LM.CHAIN_SOURCE)
        self.assertEqual(d["curated"]["chain_id"], "stars-darkshire")
        self.assertEqual([s["quest_id"] for s in d["curated"]["steps"]], [174, 175, 177, 181])

    def test_hub_quest_truncated_within_limit(self):
        d = self.s(783)
        self.assertEqual(len(d["steps"]), LM.SERIES_MAX)
        self.assertEqual(d["tails"][-1], {"more": 10})
        with tempfile.TemporaryDirectory() as t:              # 프로필·종족·직업 필터로 단계 필드가 늘어도 단계 수는 줄지 않는다(fit 반 자르기 없음)
            p = profile(Path(t) / "p.json", done=[783, 7])
            d = self.s(783, race="Human", klass="MAGE", profile=p)
            self.assertEqual(len(d["steps"]), LM.SERIES_MAX)
            self.assertNotIn("truncated", d)
            self.assertIn("compact", d)
        self.assertIn("series_truncated", d)
        self.assertEqual(d["shape"], "branched")

    def test_396_forever_notes_survive_series_prefetch(self):
        """396(국왕 알현)은 12단계 연퀘라 시리즈도 사전 조회된다. 포에버 메모 두 항목이 블록에서 잘리지 않는다(docs/14 35절)."""
        pf = PF.Prefetcher(REAL, faction="Alliance")
        q = PF.Call("mcp__wowlocal__local_quest", {"id": 396}, "국왕 알현")
        sc = pf._series_call([q])
        self.assertIsNotNone(sc)
        blk = PF.PrefetchResult(calls=[pf._exec(q), pf._exec(sc)]).prompt_block()
        self.assertNotIn("…[잘림]", blk)
        self.assertEqual(blk.count("포에버 확인 메모"), 1)
        self.assertEqual(blk.count('"about":"quest 396"'), 2)
        self.assertIn("카트라나", blk)

    def test_8985_ancestors_cut_start_not_head(self):
        d = self.s(8985)
        self.assertEqual((d["length"], d["position"]), (59, "13/25"))         # 길이는 상한 밖까지 같은 칸 규칙으로 센 값
        self.assertEqual((d["series_truncated"]["shown"], d["series_truncated"]["total"]), (25, 59))
        self.assertIs(d["start_is_head"], False)
        self.assertIsInstance(d["start"], str)                          # 보인 첫 단계(8951)를 머리처럼 시작 유의점으로 내지 않는다
        self.assertEqual(d["series_use"], LM.SERIES_USE_CUT)

    def test_repeatable_bridges_same_series_from_every_member(self):
        """반복 퀘스트 뒤에 비반복 후속이 이어지는 곳(1641→1642, 1645→1646, 5122→5125; 3629, 8314 는 legacy 보정으로 반복이 아니다).
        갈래가 갈라지지 않는 시리즈(선형·합류)는 반복 퀘스트 자신을 포함한 모든 멤버로 물어도 순서·머리·꼬리·모양·길이가 같다.
        형제 갈래가 있으면 그 갈래는 대상에 따라 빠질 수 있어, 반복 퀘스트와 그 앞뒤 이웃끼리만 같음을 본다."""
        for fac in ("Alliance", "Horde"):
            srv = LM.LocalServer(REAL, faction=fac)
            srv._begin({})
            for rq in (1641, 1645, 5122):
                if srv._quiet_excluded(rq):
                    continue
                d0 = self.s(rq, faction=fac)
                key0 = lambda d: ([x["id"] for x in d["steps"]], [h.get("id") for h in d["heads"]],          # noqa: E731
                                  [t.get("id") for t in d["tails"]], d["shape"], d["length"])
                self.assertIs(d0.get("target_repeatable"), True, (fac, rq))
                branched = any("next_branches" in x for x in d0["steps"])
                tb = d0["target_between"]
                mem = [x["id"] for x in tb["before"] + tb["after"]] if branched else [x["id"] for x in d0["steps"]]
                for q in mem:
                    if srv._quiet_excluded(q):
                        continue
                    d = self.s(q, faction=fac)
                    self.assertEqual(key0(d), key0(d0), (fac, rq, q))
                    ids = [x["id"] for x in d["steps"]]
                    nq = next(x["n"] for x in d["steps"] if x["id"] == q)
                    self.assertEqual(d["position"], f"{nq}/{max(x['n'] or 0 for x in d['steps'])}", (fac, rq, q))
                    if d["length"] >= LM.SERIES_MIN:
                        err, lq = call(REAL, "local_quest", {"id": q}, faction=fac)
                        self.assertEqual((lq["series_hint"]["position"], lq["series_hint"]["head"]), (d["position"], ids[0]), (fac, rq, q))
        d = self.s(1643)                                               # 실제 머리 2998·3681 이 앞
        self.assertEqual([x["id"] for x in d["steps"]][:3], [2998, 3681, 1642])
        for q in (1641, 2998, 3681, 1642):
            self.assertEqual([x["id"] for x in self.s(q)["steps"]], [x["id"] for x in d["steps"]], q)
        d = self.s(8315, faction="Horde")                              # 8315 는 8314(반복)를 건넌 후속이라 따로 머리가 아니다
        self.assertEqual([h["id"] for h in d["heads"]], [8304])

    def test_regressions_keep_own_series(self):
        """연결 성분으로 합치지 않는다: 허브·형제 갈래가 섞여 불어나지 않는다."""
        want = {9034: [9121, 9122, 9123, 9033],      # 9034 는 반복 퀘스트(legacy 보정)라 선행 4단계까지만
                805: [792, 1470, 1485, 1499, 794, 805], 234: [179, 233, 234],     # 1470: legacy 보정이 1499 의 선행에 1485 와 택일로 더한다
                92463: [92460, 92462, 92463], 2852: [2847, 2848, 2849, 2850, 2851, 2852, 2853, 5143]}   # 2853 은 2848~2852 를 요구(합류), legacy 보정 뒤 2853 -> 5143
        for q, ids in want.items():
            d = self.s(q)
            self.assertEqual([x["id"] for x in d["steps"]], ids, q)
            self.assertNotIn("series_truncated", d, q)
        d = self.s(9033)                                               # legacy 보정 뒤: 9033 을 선행으로 하는 72개가 반복 퀘스트라 허브가 아니다(허브 잘림은 783 시험이 본다)
        self.assertEqual([x["id"] for x in d["steps"]][:5], [9121, 9122, 9123, 9033, 9229])   # legacy 보정이 9033 뒤에 9229 를 잇는다
        self.assertNotIn("series_truncated", d)
        d = self.s(8577)                                               # 실제 머리 8286 이 남는 완전한 24단계(legacy 보정 뒤 8742 는 30단계로 잘려 8577 로 바꿨다)
        ids = [x["id"] for x in d["steps"]]
        self.assertEqual((len(ids), ids[0], d["length"]), (24, 8286, 24))
        self.assertNotIn("series_truncated", d)
        pf = PF.Prefetcher(REAL, faction="Alliance")
        self.assertIsNotNone(pf._series_call([PF.Call("mcp__wowlocal__local_quest", {"id": 8577}, "x")]))   # 사전 조회 대상

    def test_members_are_target_line_only_and_truncation_stable(self):
        """전수(양 진영): 멤버는 대상의 조상, 자손, 자손(과 대상)의 조상(공동 선행)뿐이다. 형제 갈래·허브의 다른 후속은 없다.
        상한에 걸리는 퀘스트 수는 얼라이언스 133, 호드 150 이다(2026-12-05 DB, legacy 퀘스트 보정 적용 뒤, 공동 선행·대안은 상한 판정에 넣지 않는다)."""
        pred, succ, _rep = LM.LocalServer(REAL)._series_graph()

        def clos(starts, adj):
            seen, st = set(starts), list(starts)
            while st:
                for y in adj.get(st.pop(), ()):
                    if y not in seen:
                        seen.add(y)
                        st.append(y)
            return seen
        trunc = {}
        for fac in ("Alliance", "Horde"):
            srv = LM.LocalServer(REAL, faction=fac)
            srv._begin({})
            ids = [r[0] for r in srv.db.q("SELECT id FROM quests")]
            n = 0
            for q in ids:
                if srv._quiet_excluded(q):
                    continue
                m = srv._series_members(q)
                n += m["truncated"]
                if len(m["members"]) < 2:
                    continue
                desc = clos([q], succ)
                allowed = desc | clos(desc, pred)
                self.assertLessEqual(m["members"], allowed, (fac, q))
            trunc[fac] = n
        self.assertEqual(trunc, {"Alliance": 133, "Horde": 150})

    def test_any_join_collection_quests_are_not_series(self):
        """97286 은 수집 퀘스트 40개 중 하나만 끝내면 된다(pre_quest_single). 그 40개는 각각 연퀘가 아니다."""
        import sqlite3
        con = sqlite3.connect(f"file:{REAL.resolve().as_posix()}?mode=ro", uri=True)
        ids = json.loads(con.execute("SELECT pre_quest_single FROM quests WHERE id=97286").fetchone()[0])
        con.close()
        self.assertEqual(len(ids), 40)
        for q in ids:
            d = self.s(q)
            self.assertFalse(d["is_series"], q)
        pf = PF.Prefetcher(REAL, faction="Alliance", race="Human", klass="MAGE", budget=10)
        r = pf.run("나르탈라스 연감 퀘스트", {"level": 28})
        self.assertNotIn("local_quest_series", [c.tool.split("__")[-1] for c in r.calls])
        self.assertNotIn("series_hint", r.prompt_block())
        d = self.s(4023)                                                # 선행 없는 4023: 대안 4022 의 사슬이 앞에 붙지 않는다
        self.assertEqual(d["position"], "1/2")
        self.assertIn(4023, [h["id"] for h in d["heads"]])
        self.assertEqual([x["id"] for x in d["steps"]], [4022, 4023, 4024])          # 4022 는 대안(사슬 3441~ 없이)

    def test_any_join_counts_match_in_97286(self):
        """97286: 수집 퀘스트 40개 중 하나 + 97286. 상한 때문에 선택지 일부만 실어도 길이·위치·전체 칸 수는 칸 기준으로 같다."""
        d = self.s(97286)
        self.assertEqual((d["length"], d["position"], d["is_series"]), (2, "2/2", False))
        self.assertNotIn("series_truncated", d)
        by = {x["id"]: x for x in d["steps"]}
        self.assertEqual(by[97286]["alternatives_more"] + sum(1 for x in d["steps"] if x["id"] != 97286), 40)
        err, lq = call(REAL, "local_quest", {"id": 97286}, faction="Alliance")
        self.assertNotIn("series_hint", lq)

    def test_prefetch_block_marks_alternatives(self):
        """사전 조회 블록: 칸 없는 대안은 번호 대신 '대안.', 같은 칸 대안은 '[대안]'. 'None.' 줄은 없다."""
        pf = PF.Prefetcher(REAL, faction="Alliance")
        for q, want in ((3441, "대안. 화염의 맛(4023)"), (1643, "1. 신앙의 고서(3681) [대안]")):
            calls = [pf._exec(PF.Call("mcp__wowlocal__local_quest", {"id": q}, "x"))]
            sc = pf._series_call(calls)
            self.assertIsNotNone(sc, q)
            blk = PF.PrefetchResult(calls=calls + [pf._exec(sc)]).prompt_block()
            self.assertNotIn("None", blk, q)
            self.assertIn(want, blk, q)
        line = PF._series_line({"n": 2, "id": 1, "name_ko": "합류", "alternatives_more": 4})
        self.assertIn("[외 4개 대안]", line)

    def test_done_alternative_removes_other_from_available_now(self):
        with tempfile.TemporaryDirectory() as t:                      # 2998 을 끝냈으면 같은 칸의 3681 은 지금 받을 단계로 권하지 않는다
            d = self.s(1643, profile=profile(Path(t) / "p.json", done=[2998]))
        ids = [x["id"] for x in d["progress"]["available_now"]]
        self.assertNotIn(3681, ids)

    def test_co_prereq_omitted_on_real_db(self):
        for q, omitted, length in ((8733, 7, 23), (8575, 5, 25)):
            d = self.s(q)
            self.assertEqual((d["co_prereq_omitted"], d["length"], d["length_exact"], d["start_is_head"]), (omitted, length, False, False), q)

    def test_repeatable_targets_in_log_imply_previous_steps(self):
        """반복 퀘스트 대상이 퀘스트 로그에 있으면(완료 목록 비어 있음) 그 앞 단계는 implied_done 이고 available_now 에 없다. 양 진영 전수."""
        n = 0
        with tempfile.TemporaryDirectory() as t:
            for fac in ("Alliance", "Horde"):
                srv = LM.LocalServer(REAL, faction=fac)
                srv._begin({})
                _p, _s, rep = srv._series_graph()
                for q in sorted(rep):
                    if srv._quiet_excluded(q):
                        continue
                    m, _ep, _es, _o = srv._series_layout(q)
                    if m["length"] < LM.SERIES_MIN:
                        continue
                    d = self.s(q, faction=fac, profile=profile(Path(t) / f"{q}.json", done=[], log=[q]))
                    before = {x["id"] for x in d["target_between"]["before"]}
                    by = {x["id"]: x for x in d["steps"]}
                    for b in before:
                        self.assertTrue(by[b].get("implied_done"), (fac, q, b))
                    self.assertFalse(before & {x["id"] for x in d["progress"].get("available_now", [])}, (fac, q))
                    n += 1
        self.assertGreater(n, 50)

    def test_253_as_horde_is_restricted_series(self):
        d = self.s(253, faction="Horde")
        self.assertEqual(d["restricted_target"]["faction"], "Alliance")
        self.assertEqual(d["length"], 15)
        self.assertEqual(d["viewer_faction"], "Horde")
        self.assertEqual(d["series_use"], LM.SERIES_USE_RESTRICTED)

    def test_reviewer_questions_keep_base_blocks(self):
        """검수 재현 질문: 다른 엔티티가 있거나 허브(783)면 시리즈를 싣지 않고, 기존 조회는 c727115 배분보다 짧아지지 않는다."""
        pf = PF.Prefetcher(REAL, faction="Alliance", race="Human", klass="MAGE", budget=10)
        for q in ("치안대장 맥브라이드 코볼트 소탕", "바로스 알렉스턴 국왕 알현 퀘스트", "린의 인장 국왕 알현", "내부의 위협 퀘스트"):
            r = pf.run(q, {"level": 28})
            self.assertTrue(r.calls, q)
            self.assertNotIn("local_quest_series", [c.tool.split("__")[-1] for c in r.calls], q)
            new, base = r.prompt_block(), base_block(r)
            for ln, lb in zip(new.split("\n"), base.split("\n")):
                self.assertTrue(ln.startswith(lb.replace(" …[잘림]", "")), (q, lb[:80]))
            if q.startswith("내부의 위협"):
                self.assertEqual(new, base)                              # 783 블록은 균등 배분 블록과 같다
        r = pf.run("국왕 알현 퀘스트", {"level": 28})                    # 퀘스트 하나만: 12단계 시리즈를 싣고 대상 단계가 남는다
        self.assertIn("local_quest_series", [c.tool.split("__")[-1] for c in r.calls])
        blk = r.prompt_block()
        self.assertIn("12. 국왕 알현(396)", blk)
        self.assertNotIn("…[잘림]", blk)

    def test_prefetch_series_for_253(self):
        pf = PF.Prefetcher(REAL, faction="Alliance")
        sc = pf._series_call([PF.Call("mcp__wowlocal__local_quest", {"id": 253}, "장의사의 신부")])
        self.assertEqual(sc.args, {"id": 253})
        calls = [pf._exec(PF.Call("mcp__wowlocal__local_quest", {"id": 253}, "장의사의 신부")), pf._exec(sc)]
        blk = PF.PrefetchResult(calls=calls).prompt_block()
        self.assertNotIn("…[잘림]", blk)
        self.assertIn("15. 장의사의 신부(253)", blk)


if __name__ == "__main__":
    unittest.main()
