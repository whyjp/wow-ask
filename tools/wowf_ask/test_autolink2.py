"""autolink 후속: 중복 정보 정리, 지도 지점 토큰 {m:이름@x,y}, 장비·가방 아이템 후보, 로컬 기술 해석."""
import json
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wask.autolink as al  # noqa: E402
import wask.claude_runner as cr  # noqa: E402
import wask.localdb as localdb  # noqa: E402
import wask.service as sv  # noqa: E402
import wask.slots as sl  # noqa: E402
import wask.wowdb as wd  # noqa: E402
from test_service import BASE_Q, Env, LuaRuntime, lua_load  # noqa: E402
from test_wowdb import FakeClient  # noqa: E402

REAL_DB = Path(__file__).resolve().parent.parent.parent / "data" / "db" / "local.sqlite"
E = {"q:5": {"k": "q", "id": 5, "ko": "수사 팩스턴", "lv": 24},
     "g:9": {"k": "g", "id": 9, "ko": "경비병 토마스", "map": 1429, "x": 49.6, "y": 40.4, "zone": "Elwynn Forest"},
     "g:7": {"k": "g", "id": 7, "ko": "티란데 위스퍼윈드", "map": 1457, "x": 39.1, "y": 81.6, "zone": "Darnassus"}}
IDX = {"엘윈숲": {1429}, "스톰윈드": {1453}, "다르나서스": {1457}, "그늘숲": {1431, 9999}}


class CleanupTest(unittest.TestCase):
    def clean(self, ln, conf=None):
        return al.cleanup_line(ln, E, conf)

    def test_screenshot_cases(self):
        self.assertEqual(self.clean("{q:5}(수사 팩스턴)을 받으세요."), "{q:5}을 받으세요.")
        self.assertEqual(self.clean("{g:9} (엘윈 숲 49.6, 40.4) 근처이고, 좌표 약 (49.6, 40.4)입니다."), "{g:9} 근처입니다.")
        conf = []
        self.assertEqual(self.clean("{g:7}(다르나서스 39.1, 81.6)는 스톰윈드(좌표 약 39.1, 81.6)에 있습니다", conf),
                         "{g:7}는 스톰윈드(좌표 약 39.1, 81.6)에 있습니다")
        self.assertEqual(conf, [{"token": "g:7", "place": "스톰윈드"}])     # 다른 지명: 지우지 않고 기록

    def test_level_and_keep_cases(self):
        self.assertEqual(self.clean("{q:5} (Lv 24) 퀘스트"), "{q:5} 퀘스트")
        self.assertEqual(self.clean("{q:5} (레벨 24)"), "{q:5}")
        self.assertEqual(self.clean("{q:5} (Lv 30)"), "{q:5} (Lv 30)")        # 레벨이 다르면 유지
        self.assertEqual(self.clean("{g:9} (50.0, 40.4) 에 있음"), "{g:9} (50.0, 40.4) 에 있음")   # 좌표 다르면 유지
        self.assertEqual(self.clean("{g:9}(경비병 토마스)와 {g:7}(티란데 위스퍼윈드)과 대화"), "{g:9}와 {g:7}과 대화")
        self.assertEqual(self.clean("{g:9}(49.6, 40.4)"), "{g:9}")             # 줄 끝
        self.assertEqual(self.clean("26레벨 신규 기술: Unknown Thing,"), "26레벨 신규 기술: Unknown Thing,")  # 무관한 쉼표 보존
        self.assertEqual(self.clean("{g:9} 근처. 다른 곳 (49.6, 40.4)"), "{g:9} 근처. 다른 곳 (49.6, 40.4)")  # 다른 절은 유지


class SameTokenParenTest(unittest.TestCase):
    def test_repeated_token_in_parens(self):
        ents = {"g:6086": {"k": "g", "id": 6086, "ko": "치안대장 라피즈"}, "q:976": {"k": "q", "id": 976, "ko": "고대의 증표", "lv": 20},
                "g:19199": {"k": "g", "id": 19199}}
        c = lambda ln: al.cleanup_line(ln, ents, [])  # noqa: E731
        self.assertEqual(c("{g:6086}({g:6086})에게 가세요"), "{g:6086}에게 가세요")
        self.assertEqual(c("{q:976} ( {q:976} )를 완료"), "{q:976}를 완료")
        self.assertEqual(c("{g:6086}({q:976})의 의뢰"), "{g:6086}({q:976})의 의뢰")      # 다른 id 괄호 토큰은 유지
        self.assertEqual(c("{g:6086}({g:6086}) (치안대장 라피즈)"), "{g:6086}")
        self.assertEqual(c("{g:19199} 지역 항목이 확인되고"), "{g:19199} 지역 항목이 확인되고")   # 어색해도 손대지 않음
        self.assertEqual(c("끝 {q:976}({q:976}),"), "끝 {q:976},")


class MapTokenTest(unittest.TestCase):
    def test_three_patterns_and_refs(self):
        res = {"lines": ["엘윈 숲(55.3, 16.2)에 가세요", "스톰윈드(좌표 약 39.1, 81.6)에서 만나요", "(엘윈 숲 49.6, 40.4) 근처"],
               "refs": [], "entities_used": {}}
        out = al.apply(res, (), {}, map_index=IDX)
        self.assertEqual(out["lines"], ["{m:엘윈 숲@55.3,16.2}에 가세요", "{m:스톰윈드@39.1,81.6}에서 만나요",
                                        "{m:엘윈 숲@49.6,40.4} 근처"])
        self.assertEqual(out["refs"][0], {"k": "m", "n": "엘윈 숲", "ko": "엘윈 숲", "map": 1429, "x": 55.3, "y": 16.2})
        self.assertEqual(len(out["refs"]), 3)
        self.assertTrue(cr.TOKEN_RE.fullmatch("{m:엘윈 숲@55.3,16.2}"))

    def test_unresolved_ambiguous_and_existing(self):
        res = {"lines": ["모르는곳(10, 10)", "그늘숲(20.1, 30.2)", "{g:9} (엘윈 숲 49.6, 40.4)", "{m:엘윈 숲@1.0,2.0} 이미"],
               "refs": [dict(E["g:9"])], "entities_used": {"g:9": E["g:9"]}}
        out = al.apply(res, (), {}, map_index=IDX)
        self.assertEqual(out["lines"], ["모르는곳(10, 10)", "그늘숲", "{g:9}", "{m:엘윈 숲@1.0,2.0} 이미"])
        self.assertIn("m:엘윈 숲@1.0,2.0", out["entities_used"])              # 모델이 쓴 지도 토큰도 refs
        out = al.apply({"lines": ["그늘숲(20.1, 30.2)"], "refs": []}, (), {}, map_index=IDX, cur_map=1431)
        self.assertEqual(out["lines"], ["{m:그늘숲@20.1,30.2}"])               # 현재 지도로 모호성 해소

    def test_runner_passthrough_and_detokenize(self):
        res = cr.finalize_refs({"lines": ["{m:엘윈 숲@55.3,16.2} 근처의 {s:116}"], "entities": {}}, {})
        self.assertIn("{m:엘윈 숲@55.3,16.2}", res["lines"][0])
        self.assertEqual(cr.collect_name_tokens({"lines": ["{m:엘윈 숲@1.0,2.0}"]}), [])
        self.assertEqual(sv.detokenize("{m:엘윈 숲@55.3,16.2}로", {}), "엘윈 숲 (55.3, 16.2)로")

    def test_slot_24kb(self):
        refs = [{"k": "m", "n": "엘윈 숲", "ko": "엘윈 숲", "map": 1429, "x": float(i), "y": 1.0} for i in range(16)]
        rec = {"status": "ok", "qid": "q", "lines": ["가" * 700] * 16, "refs": refs}
        out = sl.fit_record(1, rec, limit=12000)
        self.assertLessEqual(len(sl.render_data(1, out).encode()), 12000)


def make_db(path):
    c = sqlite3.connect(path)
    c.executescript("""
    CREATE TABLE meta(key TEXT, value TEXT);
    CREATE TABLE quests(id INTEGER, name_ko TEXT, name_en TEXT, level INTEGER, min_level INTEGER, race_mask INTEGER);
    CREATE TABLE npcs(id INTEGER, name_ko TEXT, name_en TEXT, level_min INTEGER, ui_map_id INTEGER);
    CREATE TABLE items(id INTEGER, name_ko TEXT, name_en TEXT, item_level INTEGER, quality INTEGER, icon_file_id INTEGER);
    CREATE TABLE locations(kind TEXT, id INTEGER, role TEXT, area_id INTEGER, ui_map_id INTEGER, x REAL, y REAL,
                           zone_name_ko TEXT, status TEXT);
    CREATE TABLE names_ko(kind TEXT, id INTEGER, name_ko TEXT, name_en TEXT, in_data INTEGER);
    CREATE TABLE spells(id INTEGER, name_ko TEXT, name_en TEXT, icon_file_id INTEGER);
    CREATE TABLE abilities(spell_id INTEGER, name_ko TEXT, name_en TEXT, rank_ko TEXT, learn_level INTEGER,
                           class_mask INTEGER);
    CREATE TABLE classes(token TEXT, class_mask INTEGER);
    CREATE TABLE areas(kind TEXT, id INTEGER, name_ko TEXT, name_en TEXT);
    INSERT INTO meta VALUES ('source_sha', '08d2eaa6f4bc'), ('wago_build', '1.60.1.71139');
    INSERT INTO classes VALUES ('MAGE', 128), ('WARRIOR', 1);
    INSERT INTO spells VALUES (116, '얼음 화살', 'Frostbolt', 135846), (205, '얼음 화살', 'Frostbolt', 135846),
                              (837, '얼음 화살', 'Frostbolt', 135846), (7322, '얼음 화살', 'Frostbolt', 135846),
                              (8406, '얼음 화살', 'Frostbolt', 135846), (78, '영웅의 일격', 'Heroic Strike', 132282);
    INSERT INTO abilities VALUES (116, '얼음 화살', 'Frostbolt', '1 레벨', 4, 128), (205, '얼음 화살', 'Frostbolt', '2 레벨', 8, 128),
                                 (837, '얼음 화살', 'Frostbolt', '3 레벨', 14, 128), (7322, '얼음 화살', 'Frostbolt', '4 레벨', 20, 128),
                                 (8406, '얼음 화살', 'Frostbolt', '5 레벨', 26, 128), (78, '영웅의 일격', 'Heroic Strike', '1 레벨', 1, 1);
    INSERT INTO items VALUES (14115, '원주민 손목띠', 'Aboriginal Bands', 14, 1, 132607),
                             (264908, '고대의 가보', 'Ancient Heirloom', 1, 1, 629694),
                             (7509, '마나매듭 로브', 'Manaweave Robe', 20, 2, 132677),
                             (2589, '리넨 옷감', 'Linen Cloth', 5, 1, 132889),
                             (900, '빛나는 수정', 'Shiny Crystal A', 10, 2, 1), (901, '빛나는 수정', 'Shiny Crystal B', 10, 3, 2);
    INSERT INTO areas VALUES ('uimap', 1429, '엘윈 숲', 'Elwynn Forest');
    """)
    c.commit()
    c.close()


class LocalSkillGearTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wowf_al2_"))
        make_db(self.tmp / "local.sqlite")
        self.db = localdb.LocalDb.open(self.tmp / "local.sqlite")
        self.client = FakeClient()

    def tearDown(self):
        self.db.con.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_local_skill_rank_class_and_no_remote(self):
        r = wd.Resolver(self.client, wd.EntityCache(None), local=self.db)
        s = r.resolve("s", "Frostbolt", 25, cls="MAGE")
        self.assertEqual((s["id"], s["lv"], s["rank"], s["ko"], s["ic"], s["src"]), (7322, 20, 4, "얼음 화살", 135846, "local"))
        self.assertEqual(r.resolve("s", "frostbolt", 26, cls="MAGE")["id"], 8406)
        self.assertEqual(r.resolve("s", "Frostbolt", 1, cls="MAGE")["id"], 116)         # 아직 못 배움 → 가장 낮은 랭크
        self.assertEqual(self.client.calls, [])                                         # 원격 0건
        self.assertEqual(r.resolve("s", "Frostbolt", 25, cls="WARRIOR")["id"], 7322)   # 직업 불일치 → wowdb 폴백
        self.assertEqual([a for t, a in self.client.calls if t == "search"], ["Frostbolt"])
        sm = self.db.summary()
        self.assertEqual((sm["spells"], sm["abilities"], sm["wago_build"]), (6, 6, "1.60.1.71139"))

    def svc(self):
        e = Env()
        e.svc.local = self.db
        e.svc.names = sv.NamesKo(None)
        self.addCleanup(e.close)
        return e

    def test_gear_and_bag_candidates(self):
        e = self.svc()
        gear = [dict(self.db.item_info([14115])[14115], eq=1, slot=9), dict(self.db.item_info([264908])[264908], eq=1, slot=2),
                dict(self.db.item_info([7509])[7509], eq=1, slot=5)]
        bags = [dict(self.db.item_info([2589])[2589], bag=1)]
        res = {"lines": ["원주민 손목띠와 고대의 가보, 마나매듭 로브를 입고 있습니다.",
                         "가방의 리넨 옷감은 팔아도 됩니다. 마나매듭 로브(아이템 레벨 20, 요구 레벨 15, 녹색 등급)"],
               "refs": [], "entities_used": {}}
        out = al.apply(res, (), {}, gear=gear, bags=bags)
        self.assertEqual(out["lines"][0], "{i:14115}와 {i:264908}, {i:7509}를 입고 있습니다.")
        self.assertIn("{i:7509}(아이템 레벨 20, 요구 레벨 15, 녹색 등급)", out["lines"][1])   # 부가 괄호는 유지
        r = {x["id"]: x for x in out["refs"]}
        self.assertEqual((r[14115]["slot"], r[14115]["eq"], r[14115]["q"], r[14115]["ic"]), (9, 1, 1, 132607))
        self.assertEqual((r[7509]["slot"], r[7509]["q"]), (5, 2))
        self.assertEqual(r[2589]["bag"], 1)
        if LuaRuntime:
            e.svc.slots.write(1, {"status": "ok", "qid": "q", "lines": out["lines"],
                                  "refs": [{a: b for a, b in x.items() if a not in ("src",)} for x in out["refs"]]})
            got = lua_load(e.store.root / "WowfAskSlot001" / "Data.lua", "001")
            g = [x for x in got["refs"] if x["id"] == 14115][0]
            self.assertEqual((g["slot"], g["eq"], g["q"], g["ic"]), (9, 1, 1, 132607))

    def test_priority_and_ambiguity(self):
        lookup = lambda ph: self.db.lookup_phrases(ph, "MAGE", 25)  # noqa: E731
        # 같은 이름이 로컬에 여러 ID → 비치환, 장비에 있으면 장비 우선
        out = al.apply({"lines": ["빛나는 수정을 쓰세요"], "refs": []}, (), {}, local_lookup=lookup)
        self.assertEqual(out["lines"], ["빛나는 수정을 쓰세요"])
        gear = [dict(self.db.item_info([901])[901], eq=1, slot=11)]
        out = al.apply({"lines": ["빛나는 수정을 쓰세요"], "refs": []}, (), {}, gear=gear, local_lookup=lookup)
        self.assertEqual(out["lines"], ["{i:901}을 쓰세요"])
        # 로컬 사전의 기술(직업 필터, 레벨 랭크)
        out = al.apply({"lines": ["영웅의 일격 말고 얼음 화살을 쓰세요"], "refs": []}, (), {}, local_lookup=lookup)
        self.assertEqual(out["lines"], ["영웅의 일격 말고 {s:7322}을 쓰세요"])                # 전사 기술은 법사 필터로 제외
        self.assertEqual(out["refs"][0]["rank"], 4)

    def test_no_local_db_fallback(self):
        e = Env()
        try:
            self.assertEqual(e.svc._gear("1a2b3c4d"), ([], []))
            res = {"ok": True, "conf": "mid", "lines": ["원주민 손목띠"], "entities": {}}
            out = e.svc._finalize(res, {**BASE_Q, "level": 12, "locale": "koKR", "meta": {}}, None, remote=False)
            self.assertEqual(out["lines"], ["원주민 손목띠"])
        finally:
            e.close()

    def test_local_mcp_class_arg(self):
        e = self.svc()
        e.svc.local_mcp = {"command": sys.executable, "args": ["local_mcp.py", "--db", "x"]}
        e.svc._local_faction_ok = e.svc._local_race_ok = e.svc._local_class_ok = True
        args = e.svc.local_mcp_for({"faction": "Alliance", "race": "Human", "class": "MAGE"})["args"]
        self.assertEqual(args[3:], ["--faction", "Alliance", "--race", "Human", "--class", "MAGE"])
        e.svc._local_class_ok = False
        self.assertNotIn("--class", e.svc.local_mcp_for({"class": "MAGE"})["args"])

    def test_local_mcp_level_arg(self):
        e = self.svc()
        e.svc.local_mcp = {"command": sys.executable, "args": ["local_mcp.py", "--db", "x"]}
        e.svc._local_level_ok = True
        self.assertEqual(e.svc.local_mcp_for({"level": 27})["args"][-2:], ["--level", "27"])
        self.assertNotIn("--level", e.svc.local_mcp_for({"level": 0})["args"])        # 범위 밖은 붙이지 않는다
        self.assertNotIn("--level", e.svc.local_mcp_for({"level": "27"})["args"])
        e.svc._local_level_ok = False
        self.assertNotIn("--level", e.svc.local_mcp_for({"level": 27})["args"])

    def test_local_mcp_xp_args(self):
        e = self.svc()
        e.svc.local_mcp = {"command": sys.executable, "args": ["local_mcp.py", "--db", "x"]}
        e.svc._local_xp_ok = True
        q = {"meta": {"xpc": 300, "xpm": 1000}}
        self.assertEqual(e.svc.local_mcp_for(q)["args"][-4:], ["--xp-cur", "300", "--xp-max", "1000"])
        self.assertNotIn("--xp-cur", e.svc.local_mcp_for({"meta": {"xp": 30}})["args"])          # 짝이 없으면 붙이지 않는다
        self.assertNotIn("--xp-cur", e.svc.local_mcp_for({"meta": {"xpc": 300}})["args"])
        self.assertNotIn("--xp-cur", e.svc.local_mcp_for({})["args"])
        e.svc._local_xp_ok = False                                                                # 서버가 인자를 모르면 붙이지 않는다
        self.assertNotIn("--xp-cur", e.svc.local_mcp_for(q)["args"])


@unittest.skipUnless(REAL_DB.is_file(), "data/db/local.sqlite 없음")
class RealDbSkillTest(unittest.TestCase):
    def test_frostbolt_mage_25(self):
        db = localdb.LocalDb.open(REAL_DB)
        try:
            s = db.resolve("s", "Frostbolt", 25, cls="MAGE")
            self.assertEqual((s["id"], s["lv"], s["rank"]), (7322, 20, 4))       # 랭크 5(8406)는 26레벨
            self.assertEqual(db.resolve("s", "Frostbolt", 26, cls="MAGE")["id"], 8406)
            self.assertIn(1429, db.map_index().get("엘윈숲", set()))
        finally:
            db.con.close()


if __name__ == "__main__":
    unittest.main()
