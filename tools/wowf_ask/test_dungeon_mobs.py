"""local_dungeon 의 보스 사실(레벨·등급·던전 지도 위 위치), 던전 몬스터 목록, 몬스터 기술 없음 안내 시험. 합성 DB, 네트워크 없음.

몬스터 기술(NPC→주문)은 허용된 원천에 없다(docs/14 32절). 이 시험은 그 사실을 응답이 지어내지 않고 밝히는지, 12KB 안에 드는지를 본다."""
from __future__ import annotations

import json
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "wowf_db"))

import wask.categories as K  # noqa: E402
import wask.local_mcp as LM  # noqa: E402
import openmap as OM  # noqa: E402
import wask.prefetch as PF  # noqa: E402

ENC = [{"id": 1, "name_ko": "보스 갑", "name_en": "Boss A", "order": 0},
       {"id": 2, "name_ko": "보스 을", "name_en": "The Boss B's", "order": 1},
       {"id": 3, "name_ko": "없는 보스", "name_en": "Nobody", "order": 2}]


def _schema() -> str:
    return f"""
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT); INSERT INTO meta VALUES('source_sha','abcdef0');
CREATE TABLE dungeons(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, faction TEXT, instance_kind TEXT, max_players INTEGER,
  level_min INTEGER, level_max INTEGER, encounters TEXT, map_id INTEGER, map_area_id INTEGER);
CREATE TABLE npcs(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, level_min INTEGER, level_max INTEGER, rank INTEGER, zone_id INTEGER);
INSERT INTO npcs VALUES(10, '보스 갑', 'Boss A', 25, 25, 1, 500), (11, NULL, 'Boss A', 9999, 9999, 3, NULL),
  (20, '보스 을', 'The Boss B''s', 27, 28, 3, 500), (30, '쫄 갑', 'Grunt', 21, 22, 1, 500), (31, '쫄 갑', 'Grunt', 23, 23, 1, 500),
  (32, '약한 쫄', 'Weakling', 20, 20, 0, 500), (33, NULL, 'Mystery Brute', 24, 24, 1, 500), (34, '[PH] 시험용', '[PH] Dummy', 1, 1, 0, 500),
  (35, '시각 효과', 'Boss Spell Visual', 1, 1, 0, 500), (36, '레벨 없음', 'No Level', NULL, NULL, 1, 500),
  (40, '밖의 몹', 'Outsider', 25, 25, 1, 600);
CREATE TABLE locations(kind TEXT, id INTEGER, role TEXT, area_id INTEGER, ui_map_id INTEGER, x REAL, y REAL, zone_name_ko TEXT, status TEXT);
INSERT INTO locations(kind, id, area_id, status) VALUES('npc',10,500,'instance'),('npc',20,500,'instance'),('npc',30,500,'instance'),
  ('npc',31,500,'instance'),('npc',32,500,'instance'),('npc',33,500,'instance'),('npc',34,500,'instance'),('npc',35,500,'instance'),
  ('npc',36,500,'instance'),('npc',40,600,'instance');
CREATE TABLE items(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, quality INTEGER, item_level INTEGER, npc_drops TEXT);
CREATE TABLE dungeon_boss_places(instance_map_id INTEGER NOT NULL, boss_en TEXT NOT NULL, boss_key TEXT NOT NULL, floor INTEGER NOT NULL,
  x REAL NOT NULL, y REAL NOT NULL, source TEXT NOT NULL, PRIMARY KEY(instance_map_id, boss_key));
INSERT INTO dungeon_boss_places VALUES(99, 'Boss A', 'boss a', 2, 0.25, 0.75, 'openmap@0c8c812'),
  (99, 'The Boss B''s', 'boss bs', 1, 0.5, 0.125, 'openmap@0c8c812'), (98, 'Boss A', 'boss a', 1, 0.1, 0.1, 'openmap@0c8c812');
"""


def _dungeons(con: sqlite3.Connection, enc=ENC, map_area: int | None = 500) -> None:
    con.execute("INSERT INTO dungeons VALUES(1, '시험 던전', 'Test Dungeon', 'both', 'dungeon', 5, 20, 30, ?, 99, ?)",
                (json.dumps(enc, ensure_ascii=False), map_area))
    con.execute("INSERT INTO dungeons VALUES(2, '빈 던전', 'Empty Dungeon', 'both', 'dungeon', 5, 20, 30, NULL, 98, NULL)")


def call(name: str, args: dict) -> dict:
    return {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}}


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="wowf_dmobs_"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def make(self, name: str, sql: str, enc=ENC, map_area: int | None = 500, dungeons: bool = True) -> LM.LocalServer:
        p = self.dir / f"{name}.sqlite"
        con = sqlite3.connect(p)
        con.executescript(sql)
        if dungeons:
            _dungeons(con, enc, map_area)
        con.commit()
        con.close()
        return LM.LocalServer(p)

    def dungeon(self, srv: LM.LocalServer, **args) -> dict:
        r = srv.handle(call("local_dungeon", args))["result"]
        self.assertFalse(r["isError"], r["content"][0]["text"])
        text = r["content"][0]["text"]
        self.assertLessEqual(len(text.encode("utf-8")), LM.MAX_TEXT_BYTES)
        return json.loads(text)


class BossFacts(Base):
    def test_level_rank_and_place_per_boss(self):
        d = self.dungeon(self.make("a", _schema()), id=1)
        enc = {e["name_en"]: e for e in d["encounters"]}
        a = enc["Boss A"]
        self.assertEqual((a["level"], a["rank_ko"]), ("25", "정예"))              # 9999 자리표시 행(11)은 레벨로 쓰지 않는다
        self.assertEqual(a["place"], {"floor": 2, "x": 0.25, "y": 0.75})
        b = enc["The Boss B's"]
        self.assertEqual((b["level"], b["rank_ko"]), ("27-28", "보스"))
        self.assertEqual(b["place"]["floor"], 1)                                  # "The ... 's" 정규화로 OpenMap 이름과 맞는다
        self.assertNotIn("level", enc["Nobody"])                                  # NPC 를 못 맞춘 보스는 키를 넣지 않는다
        self.assertNotIn("place", enc["Nobody"])
        self.assertIn("OpenMap", d["place_note"])
        self.assertIn("{m:}", d["place_note"])
        self.assertIn("포에버에서 확인되기 전", d["place_note"])                       # 위치는 포에버 확인 전 값이라고 답에 밝히게 한다
        self.assertIn("층 번호", d["place_note"])

    def test_place_is_per_instance_map(self):
        d = self.dungeon(self.make("b", _schema()), id=1)
        self.assertEqual([e["place"]["floor"] for e in d["encounters"] if "place" in e], [2, 1])   # map 98 의 같은 이름 보스는 섞이지 않는다

    def test_without_places_table_or_level_columns(self):
        old = _schema().replace("CREATE TABLE dungeon_boss_places", "CREATE TABLE unused_places")
        d = self.dungeon(self.make("c", old.replace("INSERT INTO dungeon_boss_places", "INSERT INTO unused_places")), id=1)
        self.assertTrue(all("place" not in e for e in d["encounters"]))
        self.assertNotIn("place_note", d)
        self.assertTrue(any("level" in e for e in d["encounters"]))
        slim = """
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT); INSERT INTO meta VALUES('source_sha','abcdef0');
CREATE TABLE dungeons(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, faction TEXT, instance_kind TEXT, max_players INTEGER,
  level_min INTEGER, level_max INTEGER, encounters TEXT, map_id INTEGER);
INSERT INTO dungeons VALUES(1, '예전 DB 던전', 'Old Dungeon', 'both', 'dungeon', 5, 20, 30, '[{"id": 1, "name_ko": "갑", "name_en": "A", "order": 0}]', 9);
CREATE TABLE npcs(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT);
INSERT INTO npcs VALUES(1, '갑', 'A');
CREATE TABLE items(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, quality INTEGER, item_level INTEGER, npc_drops TEXT);
"""
        d2 = self.dungeon(self.make("slim", slim, dungeons=False), id=1)                          # 열·표가 없는 예전 DB 도 오류 없이 예전 모양으로 답한다
        self.assertNotIn("level", d2["encounters"][0])
        self.assertNotIn("mobs", d2)
        self.assertIn("monster_spells", d2)

    def test_boss_key_matches_build_normalizer(self):
        for name in ("Boss A", "The Boss B's", "Rhahk'Zor", "Taragaman the Hungerer", "Lord Cobrahn", "Mr. Smite", "The Prophet Skeram",
                     "Doctor Theolen Krastinov", "", None, "Ssh'a’s Wrath"):
            self.assertEqual(LM.LocalServer._boss_key(name), OM.norm_name(name), name)


class Mobs(Base):
    def test_mobs_exclude_bosses_and_junk_and_group_by_name(self):
        d = self.dungeon(self.make("m", _schema()), id=1)
        names = [m.get("name_ko") or m["name_en"] for m in d["mobs"]]
        self.assertEqual(names, ["Mystery Brute", "쫄 갑", "약한 쫄"])               # 정예(레벨 높은 순) 먼저, 같은 이름 NPC 는 하나로
        self.assertEqual(d["mobs"][0], {"name_en": "Mystery Brute", "level": "24", "rank_ko": "정예"})
        self.assertEqual(d["mobs"][1], {"name_ko": "쫄 갑", "level": "21-23", "rank_ko": "정예"})   # 한국어 이름이 없으면 영어만
        self.assertEqual(d["mobs_total"], 3)
        for banned in ("보스 갑", "보스 을", "밖의 몹", "[PH]", "Spell Visual", "레벨 없음"):
            self.assertNotIn(banned, json.dumps(d["mobs"], ensure_ascii=False))
        self.assertIn("기술 정보는 없다", d["mobs_note"])

    def test_bosses_with_spelling_differences_and_transform_npcs_are_not_mobs(self):
        # 인카운터 이름 Ras Frostwhisperer 와 NPC 이름 Ras Frostwhisper(철자 차이), 변신 전 보스 NPC(id 10812), 레벨대에서 벗어난 행
        enc = ENC + [{"id": 4, "name_ko": "라스", "name_en": "Ras Frostwhisperer", "order": 3}]
        sql = _schema() + """
INSERT INTO npcs VALUES(50, '라스 프로스트위스퍼', 'Ras Frostwhisper', 28, 28, 1, 500), (10812, '십자군사령관', 'Grand Crusader Dathrohan', 28, 28, 1, 500),
  (60, NULL, 'Grunt', 41, 41, 1, 500), (61, '레벨 넘친 몹', 'Overlevel', 41, 41, 1, 500),
  (62, '낮은 몹', 'Lowbie', 3, 3, 0, 500);
INSERT INTO locations(kind, id, area_id, status) VALUES('npc',50,500,'instance'),('npc',10812,500,'instance'),('npc',60,500,'instance'),
  ('npc',61,500,'instance'),('npc',62,500,'instance');
"""
        d = self.dungeon(self.make("t", sql, enc=enc), id=1)
        names = {m.get("name_ko") or m["name_en"] for m in d["mobs"]}
        self.assertFalse({"라스 프로스트위스퍼", "Ras Frostwhisper", "십자군사령관", "레벨 넘친 몹", "낮은 몹"} & names, names)
        grunt = next(m for m in d["mobs"] if m.get("name_ko") == "쫄 갑")
        self.assertEqual(grunt["level"], "21-23")                                   # 델타 행(41)은 합산하지 않는다
        self.assertIn("보스·변신 NPC", d["mobs_note"])
        self.assertIn("레벨대", d["mobs_note"])

    def test_same_boss_name_tolerates_small_spelling_differences(self):
        same = LM.LocalServer._same_boss_name
        self.assertTrue(same("ras frostwhisper", {"ras frostwhisperer"}))
        self.assertTrue(same("lord cobrahn", {"lord cobrahn"}))
        self.assertFalse(same("grunt", {"boss a"}))
        self.assertFalse(same("scarlet monk", {"scarlet commander mograine"}))
        self.assertFalse(same("rat", {"rattlegore"}))                              # 짧은 이름은 앞부분 일치를 보지 않는다

    def test_area_from_bosses_when_map_area_missing(self):
        d = self.dungeon(self.make("n", _schema(), map_area=None), id=1)           # dungeons.map_area_id 가 NULL 이어도 보스 NPC 의 지역으로 잇는다
        self.assertEqual(d["mobs_total"], 3)

    def test_no_instance_rows_says_so(self):
        sql = _schema().replace("status) VALUES('npc',10,500,'instance')", "status) VALUES('npc',10,500,'world')")
        sql = sql.replace("'instance'", "'world'")
        d = self.dungeon(self.make("o", sql), id=1)
        self.assertNotIn("mobs", d)
        self.assertIn("잇지 못했다", d["mobs_note"])
        self.assertIn("지어내지 않는다", d["mobs_note"])

    def test_mob_cap_and_response_budget(self):
        many = ",".join(f"({100 + i}, '긴 이름 몬스터 {i}', 'Long Named Monster {i}', {20 + i % 5}, {21 + i % 5}, 1, 500)" for i in range(60))
        loc = ",".join(f"('npc', {100 + i}, 500, 'instance')" for i in range(60))
        sql = _schema() + f"INSERT INTO npcs VALUES{many};INSERT INTO locations(kind, id, area_id, status) VALUES{loc};"
        d = self.dungeon(self.make("p", sql), id=1)
        self.assertEqual(len(d["mobs"]), LM.LocalServer.MOBS_MAX)
        self.assertEqual(d["mobs_total"], 63)
        self.assertIn("63종 중", d["mobs_note"])
        self.assertNotIn("truncated", d)

    def _crowded(self, name: str, n_boss: int) -> dict:
        """긴 이름의 보스 n_boss 명 + 몬스터 60종: 원래 키(encounters)만으로 12KB 에 가까운 던전."""
        enc = [{"id": i, "name_ko": f"보스 {i} " + "가" * 40, "name_en": f"Boss Number {i} " + "x" * 40, "order": i} for i in range(1, n_boss + 1)]
        sql = _schema() + "".join(f"INSERT INTO npcs VALUES({1000 + i}, '보스 {i}', 'Boss Number {i} {'x' * 40}', 30, 30, 3, 500);"
                                  for i in range(1, n_boss + 1))
        sql += ("INSERT INTO npcs VALUES" + ",".join(f"({100 + i}, '긴 이름 몬스터 {i}', 'Long Named Monster {i}', {20 + i % 5}, {21 + i % 5}, 1, 500)"
                                                     for i in range(60)) + ";"
                "INSERT INTO locations(kind, id, area_id, status) VALUES" + ",".join(f"('npc', {100 + i}, 500, 'instance')" for i in range(60)) + ";")
        return self.dungeon(self.make(name, sql, enc=enc), id=1)

    def test_extras_shrink_before_trimming_original_keys(self):
        # 보스가 많은 던전: 기존 encounters 를 fit() 이 자르지 않도록 몬스터 수부터 줄인다(몬스터 12 → 일부)
        d = self._crowded("q", 26)
        self.assertEqual(len(d["encounters"]), 26)
        self.assertNotIn("truncated", d)
        self.assertTrue(0 < len(d["mobs"]) < LM.LocalServer.MOBS_MAX)
        self.assertEqual(d["mobs_total"], 65)         # 일부러 만든 60종 + 시험 DB 의 기본 몬스터 5종
        self.assertIn(f"65종 중 정예·레벨 순 {len(d['mobs'])}종", d["mobs_note"])      # 노트의 개수는 실제 보인 수

    def test_extras_dropped_entirely_when_no_room(self):
        d = self._crowded("r", 32)
        self.assertEqual(len(d["encounters"]), 32)
        self.assertNotIn("truncated", d)
        self.assertNotIn("mobs", d)
        self.assertIn("65종 중 0종", d["mobs_note"])
        self.assertIn("monster_spells", d)                                          # 기술 없음 안내는 마지막까지 남는다


class Gating(Base):
    def test_battleground_rows_get_no_dungeon_extras(self):
        sql = _schema()
        srv = self.make("g", sql)
        con = sqlite3.connect(self.dir / "g.sqlite")
        con.execute("INSERT INTO dungeons VALUES(3, '시험 전장', 'Test Battleground', 'both', 'battleground', 40, NULL, NULL, NULL, 97, NULL)")
        con.commit()
        con.close()
        d = self.dungeon(srv, id=3)
        for k in ("monster_spells", "mobs", "mobs_note", "mobs_total", "place_note"):
            self.assertNotIn(k, d)

    def test_monster_spells_note_comes_first_and_is_scoped_to_ability_questions(self):
        d = self.dungeon(self.make("h", _schema()), id=1)
        keys = list(d)
        self.assertEqual(keys[:3], ["source", "kind", "monster_spells"])           # 사전 조회 블록이 뒤를 잘라도 남는 자리
        self.assertIn("기술을 직접 묻는 질문일 때만", d["monster_spells"])             # 레벨·입구 질문마다 원격을 부르게 하지 않는다
        self.assertIn("레벨·입구·위치", d["monster_spells"])

    def test_prefetch_block_drops_extras_but_keeps_note_and_bosses(self):
        d = self.dungeon(self.make("i", _schema()), id=1)
        body = PF._trim_for_block("mcp__wowlocal__local_dungeon", json.dumps(d, ensure_ascii=False))
        t = json.loads(body)
        for k in ("mobs", "mobs_note", "mobs_total", "place_note"):
            self.assertNotIn(k, t)
        self.assertTrue(all("place" not in e for e in t["encounters"]))
        self.assertTrue(any("level" in e for e in t["encounters"]))               # 레벨·등급은 작아서 남긴다
        self.assertIn("monster_spells", t)
        self.assertIn("local_dungeon", t["extras_hint"])


class MonsterSpells(Base):
    def test_always_states_no_confirmed_spell_data(self):
        srv = self.make("s", _schema())
        for args in ({"id": 1}, {"id": 2}):
            d = self.dungeon(srv, **args)
            self.assertIn("확인된 기술 데이터가 없다", d["monster_spells"])
            self.assertIn("get_entity", d["monster_spells"])
            self.assertIn("지어내지 않는다", d["monster_spells"])
            self.assertNotIn("spells", d)                                          # 지어낸 기술 목록 키가 없다
            for e in d.get("encounters") or []:
                self.assertFalse({"spells", "abilities"} & set(e))
        self.assertNotIn("칩", json.dumps(d, ensure_ascii=False))                  # 사용자 노출 문구 규칙

    def test_tool_description_unchanged_in_size(self):
        t = next(x for x in LM.TOOLS if x["name"] == "local_dungeon")
        self.assertLess(len(t["description"]), 600)


class Routing(unittest.TestCase):
    def test_monster_ability_questions_go_to_location_harness(self):
        for q in ("폐광 보스 기술 뭐야", "성난불길 협곡 몬스터 스킬 알려줘", "던전에 나오는 몹들이 쓰는 주문", "검은바위 나락 몹 기술"):
            self.assertEqual(K.top_categories(q), ["location"], q)
            h = K.harness_for({"text": q})
            self.assertIn("monster_spells", h, q)
            self.assertNotIn("성장 하네스", h, q)                                       # 플레이어 직업 기술 하네스가 같이 붙지 않는다

    def test_location_harness_stays_short_and_tells_boss_place_is_unconfirmed(self):
        self.assertLessEqual(len(K.LOCATION_HARNESS), 1000)
        self.assertIn("포에버 확인 전", K.LOCATION_MONSTER_NOTE)
        self.assertIn("직접 묻는 질문에서만", K.LOCATION_MONSTER_NOTE)              # 레벨·입구 질문이 원격 wowdb 호출을 부르지 않는다
        self.assertIn(K.LOCATION_MONSTER_NOTE, K.LOCATION_HARNESS)

    def test_player_ability_questions_unchanged(self):
        for q in ("어떤 기술 배워?", "힐 스킬 뭐 써", "냉기 특성 뭐 찍어?", "법사 새로 배울 기술", "몹 잡는 스킬 뭐가 좋아", "광역 기술로 몹 몰이",
                  "보스전 스킬 순서", "보스 잡기 좋은 스킬", "몹 잡을 때 쓰는 기술 알려줘"):
            self.assertEqual(K.top_categories(q)[0], "growth", q)
            self.assertIsNone(K.MONSTER_SPELL_RE.search(q), q)

    def test_player_advice_and_stat_sentences_are_not_monster_spells(self):
        # 몬스터 낱말과 기술 낱말이 같이 있어도 플레이어 직업 기술 조언이나 능력치 질문은 몬스터 기술이 아니다(검수 지적)
        for q in ("쫄 사용 스킬 추천", "몹 스킬 뭐가 좋아", "사냥꾼 몹 기술 뭐 써", "보스 스킬 로테이션 알려줘",
                  "정예 능력치", "몬스터 능력치", "보스 능력치", "전사 보스 스킬 순서", "몹 기술 추천해줘"):
            self.assertIsNone(K.MONSTER_SPELL_RE.search(q), q)
            self.assertNotIn("monster_spells", K.harness_for({"text": q}), q)
        for q in ("쫄 사용 스킬 추천", "몹 스킬 뭐가 좋아", "사냥꾼 몹 기술 뭐 써", "보스 스킬 로테이션 알려줘"):
            self.assertEqual(K.top_categories(q)[0], "growth", q)                    # 직업 기술 쪽으로 간다

    def test_monster_side_sentences_still_match(self):
        for q in ("보스 기술", "폐광 보스 기술 뭐야", "보스가 쓰는 기술", "몹이 쓰는 주문", "정예 능력 알려줘", "막보스 패턴이 뭐야"):
            self.assertIsNotNone(K.MONSTER_SPELL_RE.search(q), q)

    def test_prefetch_skips_player_ability_list_for_monster_questions(self):
        src = Path(PF.__file__).read_text(encoding="utf-8")
        self.assertIn("MONSTER_SPELL_RE.search(text)", src)
        self.assertIsNotNone(K.MONSTER_SPELL_RE.search("폐광 보스 어떤 기술 써"))
        self.assertIn("ability_list", K.tool_intents("폐광 보스 어떤 기술 써"))   # 이 의도만으로는 직업 기술 조회가 되므로 위 가드가 필요하다


if __name__ == "__main__":
    unittest.main()
