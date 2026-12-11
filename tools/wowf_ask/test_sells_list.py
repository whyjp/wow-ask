"""판매 목록·부제 검색(부제 검색, 정렬·바이트 예산, 평판 단계 공백 고지) 결정적 시험. 합성 DB, 네트워크·LLM 없음."""
from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import wask.local_mcp as LM  # noqa: E402

# local_mcp.TOOLS 바이트 해시(도구 설명·스키마·순서). 바꾸면 도구 정의 캐시 접두가 깨진다(docs/28). master fdf3c33 에서 계산한 값.
TOOLS_SHA256 = "a85d2c3caaf749385eb32c5d3378aec47f2c95c648c2688590a841a5824b19f7"
# local_zone_xp 를 맨 끝에 하나 더한 전체 해시(2026-12-04, feat/zone-quest-xp). 앞의 기존 도구 정의 바이트는 위 값 그대로다.
# 새 도구는 끝에만 붙인다: 앞 도구들의 접두 캐시가 유지되고, 도구 정의 한 번 바뀌는 비용은 첫 질의에서만 낸다(docs/28 캐시 원칙).
TOOLS_SHA256_WITH_ZONE_XP = "1eb5e818f60a408059843d919e7fffba7c2f4830552f20ca449c35be641fa220"
# local_npc_absent 를 그 뒤 맨 끝에 하나 더한 전체 해시(2026-12-04, feat/npc-absent). 앞의 두 해시는 그대로다.
TOOLS_SHA256_WITH_NPC_ABSENT = "6c2b712a87352bc64b146ba77d3d21af4df3f6a8070be4e16362029d633e471b"
# local_recipe_range 를 그 뒤 맨 끝에 하나 더한 전체 해시(feat/profession-tiers, cursor 인자 포함 정의). 앞의 세 해시는 그대로다.
TOOLS_SHA256_WITH_RECIPE_RANGE = "f3c894e4d89d6d252d994d08ca5b0ad8f2dfcfc396f2b0b4186eca4c213dfc28"
# local_quest_series(연퀘 자동 도출, docs/14 36절)를 그 뒤 맨 끝에 하나 더한 전체 해시(feat/quest-series). 앞의 네 해시는 그대로다.
TOOLS_SHA256_WITH_QUEST_SERIES = "7a8f98c540b1cce187c3d7e01fbb224e603f19c5e3ef6c003f81bf7a0ffc21ab"
# wowf_io_lookup(wowf.io 질문별 소량 조회, docs/14 37절)을 local_quest_series 뒤 맨 끝에 하나 더한 전체 해시(fix/mount-cost-harness). 앞의 다섯 해시는 그대로다.
TOOLS_SHA256_WITH_WOWF_IO = "ba121ed2ee161a1096119299383a99c17fd61b46d2599a2a14865522f8331e82"

SCHEMA = """
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT); INSERT INTO meta VALUES('source_sha','abcdef0');
CREATE TABLE names_ko(kind TEXT NOT NULL, id INTEGER NOT NULL, name_ko TEXT, name_en TEXT, in_data INTEGER, PRIMARY KEY(kind, id));
CREATE TABLE npcs(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, subname_ko TEXT, subname_en TEXT, level_min INTEGER,
  level_max INTEGER, rank INTEGER, zone_id INTEGER, ui_map_id INTEGER, friendly_to TEXT, npc_flags INTEGER, quest_starts TEXT,
  quest_ends TEXT, origin TEXT, layers TEXT, faction_template INTEGER);
CREATE TABLE items(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, quality INTEGER, required_level INTEGER, class_id INTEGER,
  subclass_id INTEGER, npc_drops TEXT, vendors TEXT, buy_price INTEGER, inventory_type INTEGER, min_faction_id INTEGER,
  min_reputation INTEGER, required_pvp_rank INTEGER);
CREATE TABLE locations(kind TEXT, id INTEGER, role TEXT, area_id INTEGER, ui_map_id INTEGER, x REAL, y REAL, status TEXT);
CREATE TABLE fdb_vendor_items(item_id INTEGER, npc_id INTEGER, price INTEGER, stack INTEGER, requirements TEXT, in_local INTEGER);
CREATE TABLE factions(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, reputation_index INTEGER);
CREATE TABLE faction_templates(id INTEGER PRIMARY KEY, faction_id INTEGER, faction_group INTEGER, friend_group INTEGER,
  enemy_group INTEGER);
CREATE TABLE pvp_ranks(item_rank_value INTEGER, rank INTEGER, alliance_ko TEXT, horde_ko TEXT, alliance_en TEXT, horde_en TEXT);
INSERT INTO pvp_ranks VALUES(5, 1, '병사', '정찰병', 'Private', 'Scout'), (6, 2, '하사', '보병', 'Corporal', 'Grunt'),
  (7, 3, '병장', '상사', 'Sergeant', 'Sergeant'), (8, 4, '상사', '특무상사', 'Master Sergeant', 'Senior Sergeant'),
  (9, 5, '중사', '일등상사', 'Sergeant Major', 'First Sergeant'), (10, 6, '기사', '석공', 'Knight', 'Stone Guard');
INSERT INTO factions VALUES(730, '스톰파이크 경비대', 'Stormpike Guard', 5), (31, '아군', 'Friendly', -1);
INSERT INTO faction_templates VALUES(1217, 730, 3, 2, 12), (35, 31, 0, 0, 0);
"""

NB = "\xa0"


def build(path: Path) -> None:
    con = sqlite3.connect(path)
    con.executescript(SCHEMA)
    npcs, names, items = [], [], []

    def npc(i, name, en, sub=None, subEn=None, ft=35, f="A"):
        npcs.append((i, name, en, sub, subEn, ft, f))
        names.append(("npc", i, name, en, 1))

    # 12096 형: 이름만 '스톰파이크 병참장교'(부제 없음), 소모품 상인. 13216·13217 은 부제가 같은 평판 보상 상인(부제에 NBSP)
    npc(100, "스톰파이크 병참장교", "Stormpike Quartermaster", None, None, 1217)
    npc(101, "가엘덴", "Gaelden", f"스톰파이크{NB}병참장교", "Stormpike Supply Officer", 1217)
    npc(102, "산살디스", "Thanthaldis", f"스톰파이크{NB}병참장교", "Stormpike Supply Officer", 1217)
    npc(103, "병참 담당 없는 사람", "Nobody", f"스톰파이크{NB}병참장교", "Stormpike Supply Officer", 1217)   # 판매 행 없음 → same_role 제외
    # 일반 직함 '여관주인': 판매 행 없는 NPC 다수 + 판매 행 있는 NPC 8명(상한 확인)
    for i in range(300, 330):
        npc(i, f"여관 {i}", f"Inn {i}", "여관주인", "Innkeeper")
    for i in range(330, 338):
        npc(i, f"상점 {i}", f"Shop {i}", "여관주인", "Innkeeper")
        for k in range(2):
            items.append((i * 10 + k, f"물건 {i}-{k}", f"Thing {i}-{k}", 1, 0, 0, 0, None, f"[{i}]", 10, 0, None, None, None))
    npc(400, "부제 검색 대상", "Target", "무기제작자", "Weaponsmith")
    npc(401, "무기제작자", "Weaponsmith", None, None)                       # 이름이 정확히 같은 NPC
    npc(402, "동명 부제 NPC", "Namesake", "무기제작자", "Weaponsmith")
    for i in (400, 401, 402):
        items.append((i * 10, f"무기 {i}", f"Weapon {i}", 1, 0, 2, 0, None, f"[{i}]", 10, 13, None, None, None))
    # 100: 소모품 25 + 비소모 잡화 5(품질 1) + 무기 1
    for k in range(25):
        items.append((1000 + k, f"음식 {k}", f"Food {k}", 1, 40, 0, 5, None, "[100]", 50, 0, None, None, None))
    for k in range(5):
        items.append((1100 + k, f"잡화 {k}", f"Misc {k}", 1, 0, 15, 0, None, "[100]", 50, 0, None, None, None))
    items.append((1200, "칼", "Knife", 1, 5, 2, 15, None, "[100]", 50, 13, None, None, None))
    # 101: 평판 보상형(품질 4, MinFaction 없음) 6개 + 소모품 20 → 26행(긴 목록), 102 도 같은 목록
    for n in (101, 102):
        for k in range(6):
            items.append((2000 + (n - 101) * 100 + k, f"보상 {n}-{k}", f"Reward {n}-{k}", 4, 55, 4, 0, None, f"[{n}]", 5000, 11,
                          None, None, None))
        for k in range(20):
            items.append((2500 + (n - 101) * 100 + k, f"약 {n}-{k}", f"Potion {n}-{k}", 1, 0, 0, 1, None, f"[{n}]", 100, 0, None, None, None))
    # 200: 장비 150행(품질 NULL 다수 + 계급 보상 12행) → 12KB 를 넘는다
    npc(200, "계급 병참장교", "Rank QM", "방어구 병참장교", "Armor Quartermaster", 35, "AH")
    for k in range(150):
        rank = (k % 6) + 5 if k < 12 else None
        items.append((5000 + k, f"긴 이름의 계급 장비 아이템 이름이 길다 {k}", f"Long Named Rank Gear Item Name {k}",
                      3 if rank else None, 58 if rank else 60, 4, 4, None, "[200]", 40000 + k, 7, None, None, rank))
    # 240: 평판 진영 NPC, 품질 3 계급 장비만(required_pvp_rank) / 241: 평판 진영 NPC, 품질 4 탈것(class 15)만
    npc(240, "계급만 파는 평판 NPC", "Rank only", None, None, 1217)
    npc(241, "탈것 상인", "Mount seller", None, None, 1217)
    items.append((7000, "계급 장비", "Rank gear", 3, 58, 4, 4, None, "[240]", 100, 7, None, None, 7))
    items.append((7500, "탈것", "Mount", 4, 40, 15, 5, None, "[241]", 100, 0, None, None, None))
    # 210: 소모품만 30행(고품질 없음) / 220: 20행 이하 짧은 목록
    npc(210, "소모품 상인", "Consumables", None, None, 35)
    for k in range(30):
        items.append((6000 + k, f"빵 {k}", f"Bread {k}", 1, 0, 0, 0, None, "[210]", 10, 0, None, None, None))
    npc(220, "짧은 상인", "Short", None, None, 35)
    for k in range(5):
        items.append((6500 + k, f"짧은 물건 {k}", f"Short {k}", 1 + (k % 2), k * 10, 0, 0, None, "[220]", 10, 0, None, None, None))
    con.executemany("INSERT INTO npcs(id, name_ko, name_en, subname_ko, subname_en, faction_template, friendly_to) "
                    "VALUES (?,?,?,?,?,?,?)", npcs)
    con.executemany("INSERT INTO names_ko VALUES (?,?,?,?,?)", names)
    con.executemany("INSERT INTO items(id, name_ko, name_en, quality, required_level, class_id, subclass_id, npc_drops, vendors, "
                    "buy_price, inventory_type, min_faction_id, min_reputation, required_pvp_rank) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    items)
    con.commit()
    con.close()


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="wowf_sells_"))
        cls.db = cls.dir / "a.sqlite"
        build(cls.db)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def call(self, name, args, **kw):
        r = LM.LocalServer(self.db, **kw).handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                                  "params": {"name": name, "arguments": args}})["result"]
        t = r["content"][0]["text"]
        self.assertLessEqual(len(t.encode("utf-8")), 12 * 1024)
        return r["isError"], (t if r["isError"] else json.loads(t))


class ToolsUnchanged(unittest.TestCase):
    def test_tools_definition_bytes_identical_to_master(self):
        def sha(tools):
            return hashlib.sha256(json.dumps(tools, ensure_ascii=False, sort_keys=False).encode()).hexdigest()
        self.assertEqual([t["name"] for t in LM.TOOLS[-5:]],
                         ["local_zone_xp", "local_npc_absent", "local_recipe_range", "local_quest_series", "wowf_io_lookup"])
        self.assertEqual(sha(LM.TOOLS[:-5]), TOOLS_SHA256, "기존 TOOLS 설명·스키마·순서를 바꾸면 안 된다(docs/28 캐시 원칙)")
        self.assertEqual(sha(LM.TOOLS[:-4]), TOOLS_SHA256_WITH_ZONE_XP, "local_zone_xp 정의가 바뀌었다: 의도했다면 해시와 docs/14 를 함께 갱신")
        self.assertEqual(sha(LM.TOOLS[:-3]), TOOLS_SHA256_WITH_NPC_ABSENT, "local_npc_absent 정의가 바뀌었다: 의도했다면 해시와 docs/14 33절을 함께 갱신")
        self.assertEqual(sha(LM.TOOLS[:-2]), TOOLS_SHA256_WITH_RECIPE_RANGE, "local_recipe_range 정의가 바뀌었다: 의도했다면 해시와 docs/14 34절을 함께 갱신")
        self.assertEqual(sha(LM.TOOLS[:-1]), TOOLS_SHA256_WITH_QUEST_SERIES, "local_quest_series 정의가 바뀌었다: 의도했다면 해시와 docs/14 36절을 함께 갱신")
        self.assertEqual(sha(LM.TOOLS), TOOLS_SHA256_WITH_WOWF_IO, "wowf_io_lookup 정의가 바뀌었다: 의도했다면 해시와 docs/14 37절을 함께 갱신")


class SubnameSearch(Base):
    def test_subname_hits_follow_name_hits(self):
        err, d = self.call("local_search", {"query": "스톰파이크 병참장교", "kind": "npc"})
        self.assertFalse(err)
        ids = [x["id"] for x in d["results"]]
        self.assertEqual(ids[0], 100)                                   # 이름 일치가 먼저
        self.assertEqual(d["results"][0]["match"], "exact")
        self.assertTrue({101, 102}.issubset(ids))
        self.assertEqual({x["match"] for x in d["results"][1:] if x["id"] in (101, 102)}, {"subname"})
        self.assertEqual(ids[1:3], [101, 102])                          # 판매 행 수 같으면 id 순

    def test_english_subname_case_insensitive(self):
        err, d = self.call("local_search", {"query": "stormpike supply officer", "kind": "npc"})
        self.assertTrue({101, 102}.issubset({x["id"] for x in d["results"]}))

    def test_name_resolution_ignores_subnames(self):
        """부제 확장은 local_search 전용. local_npc{name} 이름 해석은 master 와 같다(부제만 맞으면 '없음' 오류, candidates 에 부제 NPC 안 섞임)."""
        err, d = self.call("local_npc", {"name": "방어구 병참장교"})
        self.assertTrue(err)
        self.assertIn("없습니다", d)
        err, d = self.call("local_npc", {"name": "스톰파이크 병참장교"})
        self.assertEqual(d["id"], 100)
        self.assertNotIn("candidates", d)

    def test_only_exact_subname_and_other_kinds_untouched(self):
        err, d = self.call("local_search", {"query": "스톰파이크", "kind": "npc"})
        self.assertEqual([x["id"] for x in d["results"] if x["match"] == "subname"], [])    # 부분 일치는 부제를 보지 않는다
        err, d = self.call("local_search", {"query": "스톰파이크 병참장교"})                  # kind 없음: 부제 검색 안 함
        self.assertEqual([x["id"] for x in d["results"]], [100])

    def test_name_match_precedes_and_subname_capped(self):
        err, d = self.call("local_search", {"query": "여관주인", "kind": "npc"})
        sub = [x for x in d["results"] if x["match"] == "subname"]
        self.assertLessEqual(len(sub), LM.LocalServer.SUBNAME_MAX)
        self.assertEqual(len(sub), LM.LocalServer.SUBNAME_MAX)
        self.assertTrue(all(330 <= x["id"] < 338 for x in sub))        # 상한을 넘으면 판매 행 있는 NPC 우선
        err, d = self.call("local_search", {"query": "무기제작자", "kind": "npc"})
        self.assertEqual(d["results"][0]["id"], 401)                   # 이름이 정확히 같은 NPC 가 부제 일치(400·402)보다 앞
        self.assertEqual([x["id"] for x in d["results"][1:]], [400, 402])

    def test_short_or_empty_subname_never_matches(self):
        self.assertEqual(LM._norm_sub(f" 스톰파이크{NB}  병참장교 "), "스톰파이크 병참장교")
        err, d = self.call("local_search", {"query": "상", "kind": "npc"})
        self.assertEqual([x for x in d["results"] if x["match"] == "subname"], [])


class SameRoleAndSummary(Base):
    def test_same_role_lists_only_sellers_and_tail_keys(self):
        err, d = self.call("local_npc", {"id": 101})
        self.assertEqual([x["id"] for x in d["same_role"]], [102])      # 103 은 판매 행이 없어 제외, 자기 자신 제외
        self.assertEqual(d["same_role"][0]["sells_count"], 26)
        self.assertEqual(d["sells_summary"], {"quality_ge3": 6, "consumable": 20, "total": 26})
        keys = list(d)
        self.assertLess(keys.index("sells_note"), keys.index("sells_summary"))
        self.assertLess(keys.index("sells_summary"), keys.index("same_role"))
        self.assertEqual(keys[-1], "same_role")                          # 새 키는 맨 끝

    def test_no_subname_no_same_role(self):
        err, d = self.call("local_npc", {"id": 100})
        self.assertNotIn("same_role", d)
        self.assertEqual(d["sells_summary"]["quality_ge3"], 0)
        self.assertEqual(d["sells_summary"]["total"], 31)

    def test_generic_title_same_role_capped_to_sellers(self):
        err, d = self.call("local_npc", {"id": 330})
        ids = [x["id"] for x in d["same_role"]]
        self.assertEqual(len(ids), LM.LocalServer.SAME_ROLE_MAX)
        self.assertTrue(all(330 < i < 338 for i in ids))               # 판매 행 없는 여관주인 30명은 들어오지 않는다
        self.assertEqual(d["same_role_total"], 7)
        err, d = self.call("local_npc", {"id": 300})                   # 판매 행 없는 NPC 도 같은 부제 판매 NPC 를 본다
        self.assertEqual(len(d["same_role"]), LM.LocalServer.SAME_ROLE_MAX)
        self.assertNotIn("sells", d)


class SellsOrderAndBudget(Base):
    def test_consumables_not_first_in_long_list(self):
        err, d = self.call("local_npc", {"id": 100})
        first = d["sells"][:6]
        self.assertEqual(first[0]["id"], 1200)                          # 무기(장비 묶음)가 맨 앞
        self.assertEqual({x["id"] // 100 for x in first[1:]}, {11})     # 그다음은 소모품 아닌 잡화
        self.assertIn("높은 순", d["sells_note"])
        self.assertIn("고품질(품질 3 이상) 판매 행 없음", d["sells_note"])
        self.assertNotIn("sells_omitted", d)                            # 31행은 12KB 안에 다 들어간다

    def test_reward_gear_before_potions(self):
        err, d = self.call("local_npc", {"id": 101})
        self.assertEqual([x["quality"] for x in d["sells"][:6]], [4] * 6)
        self.assertIn("평판 요구 단계는 로컬 데이터에 없음", d["sells_note"])          # 평판 상점 + 고품질 행에 단계 없음

    def test_consumable_only_note(self):
        err, d = self.call("local_npc", {"id": 210})
        self.assertEqual(d["sells_summary"], {"quality_ge3": 0, "consumable": 30, "total": 30})
        self.assertIn("고품질(품질 3 이상) 판매 행 없음", d["sells_note"])
        self.assertNotIn("평판 요구 단계", d["sells_note"])                              # 평판 진영 NPC 가 아니다

    def test_short_list_unchanged(self):
        err, d = self.call("local_npc", {"id": 220})
        self.assertEqual([x["required_level"] for x in d["sells"]], [0, 10, 20, 30, 40])   # 요구 레벨 낮은 순 그대로
        self.assertNotIn("높은 순", d["sells_note"])
        self.assertNotIn("sells_omitted", d)
        self.assertNotIn("고품질", d["sells_note"])

    def test_byte_budget_fill_and_omitted_summary(self):
        err, d = self.call("local_npc", {"id": 200})
        self.assertFalse(err)
        n = len(d["sells"])
        self.assertEqual(d["sells_count"], 150)
        self.assertNotIn("truncated", d)
        self.assertGreater(n, 30)                                       # 절반 자르기(=75 의 절반 아래)가 아니라 예산까지 채운다
        om = d["sells_omitted"]
        self.assertEqual(om["count"] + n, 150)
        self.assertEqual(sum(om["by_quality"].values()), om["count"])
        self.assertIn("미상", om["by_quality"])
        self.assertEqual(list(d)[-1], "sells_omitted")
        self.assertIn("sells_omitted", d["sells_note"])
        # 계급 보상(12행)이 앞쪽에 모두 있다
        self.assertEqual(sorted(x["id"] for x in d["sells"][:12]), list(range(5000, 5012)))
        self.assertTrue(all(x.get("required_pvp_rank") for x in d["sells"][:12]))
        # 한 번 더 넣으면 예산을 넘는다(채움이 한계까지 갔다): 같은 요청에서 n+1 행은 12KB 초과
        text = json.dumps(d, ensure_ascii=False, separators=(",", ":"))
        self.assertLessEqual(len(text.encode("utf-8")), 12 * 1024)
        self.assertGreater(len(text.encode("utf-8")), 12 * 1024 - 400)

    def test_rank_info_only_on_first_row_of_rank(self):
        err, d = self.call("local_npc", {"id": 200})
        ranks = [x["required_pvp_rank"] for x in d["sells"] if x.get("required_pvp_rank")]
        infos = [x["required_pvp_rank"] for x in d["sells"] if x.get("required_pvp_rank_info")]
        self.assertEqual(sorted(set(ranks)), sorted(infos))
        self.assertIn("첫 행에만", d["sells_note"])


class StandingGap(Base):
    def test_gap_note_not_for_pvp_rank_or_mount_rows(self):
        for nid in (240, 241):           # 240: 평판 진영 NPC 인데 계급 장비만, 241: 탈것만
            err, d = self.call("local_npc", {"id": nid})
            self.assertNotIn("평판 요구 단계", d["sells_note"], nid)
        for iid in (7000, 7500):
            err, d = self.call("local_item", {"id": iid})
            self.assertNotIn("standing_note", d, iid)


    def test_local_item_notes_missing_standing(self):
        err, d = self.call("local_item", {"id": 2000})
        self.assertIn("평판 요구 단계는 로컬 데이터에 없음", d["standing_note"])
        err, d = self.call("local_item", {"id": 2500})                  # 소모품(품질 1)은 해당 없음
        self.assertNotIn("standing_note", d)
        err, d = self.call("local_item", {"id": 4000})
        self.assertNotIn("standing_note", d)


class RealDb(unittest.TestCase):
    """이 PC 의 local.sqlite(읽기 전용)로 계획서 완료 기준을 확인한다. DB 가 없으면 건너뛴다."""

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(HERE / "bench"))
        import eval_common as C
        cls.db = C.default_db()
        if not cls.db.is_file():
            raise unittest.SkipTest(f"local.sqlite 없음: {cls.db}")

    def call(self, name, args):
        r = LM.LocalServer(self.db).handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                            "params": {"name": name, "arguments": args}})["result"]
        t = r["content"][0]["text"]
        return r["isError"], t

    def test_12096_first_rows_have_no_consumables(self):
        err, t = self.call("local_npc", {"id": 12096})
        d = json.loads(t)
        ids = [x["id"] for x in d["sells"][:6]]
        con = sqlite3.connect(f"file:{self.db.as_posix()}?mode=ro", uri=True)
        try:
            classes = [con.execute("SELECT class_id FROM items WHERE id=?", (i,)).fetchone()[0] for i in ids]
        finally:
            con.close()
        self.assertNotIn(0, classes)

    def test_name_resolution_matches_master_for_subname_strings(self):
        for nm in ("식료품 상인", "일용품 상인", "상급 사냥꾼"):
            err, t = self.call("local_npc", {"name": nm})
            self.assertTrue(err, nm)
            self.assertIn("없습니다", t, nm)
        err, t = self.call("local_npc", {"name": "땅다람쥐"})
        self.assertNotIn(12383, [c["id"] for c in json.loads(t).get("candidates", [])])

    def test_standing_gap_note_is_narrow(self):
        srv = LM.LocalServer(self.db)
        got = set()
        for n in srv._vendor_index():
            if not srv.db.q("SELECT 1 FROM npcs WHERE id=?", (n,)):
                continue
            if "평판 요구 단계는" in json.loads(LM.LocalServer(self.db).local_npc({"id": n}))["sells_note"]:
                got.add(n)
        # 평판 상점인데 단계가 없는 고품질 행이 있는 상인만이다. 빌드 71346 의 아이템 핫픽스가 품질 빈 칸을 채워서(은빛 병참장교 셋, 메일로쉬 등)
        # 평판 보상 행으로 인식되는 상인이 일곱 늘었다. 그래도 전체 상인 가운데 열다섯 명뿐이다.
        self.assertEqual(got, {10856, 10857, 11036, 11536, 11557, 13216, 13217, 13218, 13219, 14753, 14754, 14828, 14846, 15734, 15736})
        err, t = self.call("local_item", {"id": 19030})
        self.assertIn("standing_note", json.loads(t))
        err, t = self.call("local_item", {"id": 5655})            # 적토마 마구(종족 탈것 장비): 평판 단계와 무관
        self.assertNotIn("standing_note", json.loads(t))

    def test_every_npc_with_more_than_20_sells_fits_12kb(self):
        srv = LM.LocalServer(self.db)
        npcs = [n for n, v in srv._vendor_index().items() if len(v) > 20 and srv.db.q("SELECT 1 FROM npcs WHERE id=?", (n,))]
        self.assertGreaterEqual(len(npcs), 200)
        for n in npcs:
            err, t = self.call("local_npc", {"id": n})
            self.assertFalse(err, n)
            self.assertLessEqual(len(t.encode("utf-8")), 12 * 1024, n)
            d = json.loads(t)
            omitted = d.get("sells_omitted", {}).get("count", 0)
            self.assertEqual(len(d["sells"]) + omitted, d["sells_count"], n)
            self.assertNotIn("truncated", d, n)


if __name__ == "__main__":
    unittest.main()
