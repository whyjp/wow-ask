"""순찰(로밍) NPC 경로 적재 시험: NPC 1721(니코바 라스콜) 사례를 결정적으로 고정한다.

    python -X utf8 -m unittest discover -s tools/wowf_db -p "test_roaming.py"
"""
import re
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import build as B  # noqa: E402
import roaming as R  # noqa: E402
import test_build as TB  # noqa: E402

# 원본 foreverNpcDB.lua [1721] 줄(경로 27점, 연속 중복 4쌍 포함). spawns 는 경로 밖 한 점(73.78,54.65)
N1721 = ('[1721] = {"Nikova Raskol",102,102,5,5,0,{[1519]={{73.78,54.65}}},{[1519]={{{74.04,55.62},{74.56,56.24},{74.98,56.93},'
         '{75.52,57.75},{75.92,58.28},{76.17,59.07},{76.38,59.67},{76.33,60.19},{76.6,60.44},{76.6,60.44},{76.04,60.66},'
         '{75.75,62.31},{75.75,62.91},{76.42,63.67},{76.42,63.67},{76.42,63.67},{75.83,63.05},{74.81,62.88},{72.92,62.09},'
         '{71.23,59.18},{70.5,57.92},{71.18,56.68},{72.37,55.29},{72.88,54.95},{73.26,55.51},{73.26,55.51},{73.68,55.04}}}},'
         '1519,{388},{388},12,"A",nil,2},\n')
# 제자리 서성임(범위 < ROAM_MIN_EXTENT) 과 점 2개짜리
N_PACE = '[1800] = {"Pacer",1,1,5,5,0,{[12]={{10,10}}},{[12]={{{10,10},{10.2,10.1},{10.1,10.3},{10,10}}}},12,nil,nil,12,"A",nil,0},\n'
N_TWO = '[1801] = {"Two",1,1,5,5,0,{[12]={{10,10}}},{[12]={{{10,10},{40,40}}}},12,nil,nil,12,"A",nil,0},\n'

RAW2 = dict(TB.RAW)
RAW2["data/Forever/foreverNpcDB.lua"] = TB.NPC_DB.replace("}]]\n", N1721 + N_PACE + N_TWO + "}]]\n")
RAW2["support/Forever/Zones/areaIdToUiMapId.lua"] = TB.ZONES.replace("    [12] = 1429, -- Elwynn Forest\n",
                                                                     "    [12] = 1429, -- Elwynn Forest\n    [1519] = 1429,\n")
OBS = (73.4, 62.3)    # 사용자 관찰 위치(와스크 답변 A3FvFc-5)


N_FIXED = '[1802] = {"Fixed",1,1,5,5,0,{[12]={{10,10}}},{[12]={{{10,10},{20,10},{20,20},{10,20}}}},12,nil,nil,12,"A",nil,0},\n'
FIXES_NPC = """function ForeverNPCFixes:Load()
    local npcKeys = QuestieDB.npcKeys
    return {
        [1802] = { -- 포에버 보정: 순찰 경로를 비운다(정적 위치만 유효)
            [npcKeys.waypoints] = {},
        },
    }
end
"""


class TestRoamingUnit(unittest.TestCase):
    def test_clean_dedup_keeps_order(self):
        pts = [(1, 1), (1, 1), (2, 2), (2.001, 2.0), (1, 1)]
        self.assertEqual(R.clean(pts), [(1.0, 1.0), (2.0, 2.0), (1.0, 1.0)])      # 연속 중복만 제거, 되돌아오는 점은 유지

    def test_cap_keeps_ends(self):
        pts = [(float(i), 0.0) for i in range(300)]
        c = R.clean(pts, 100)
        self.assertEqual(len(c), 100)
        self.assertEqual((c[0], c[-1]), (pts[0], pts[-1]))

    def test_parse_paths_skips_junk(self):
        v = {"1519": [[[1, 2], [3, 4]], [], [["x", 1]]], "$array": [], "7": [[[-1, -1]]]}
        self.assertEqual(R.parse_paths(v), [(1519, [[(1.0, 2.0), (3.0, 4.0)]])])

    def test_is_roaming_threshold(self):
        self.assertFalse(R.is_roaming([[(10, 10), (10.2, 10.1), (10.1, 10.3)]]))
        self.assertFalse(R.is_roaming([[(10, 10), (40, 40)]]))                       # 점 2개
        self.assertTrue(R.is_roaming([[(10, 10), (12, 10), (12, 12)]]))               # 후보 판정(지도 %)

    def test_yard_threshold_boundary(self):
        """임계(야드) 정확히 30 은 로밍, 그 아래는 아니다. 지도 가로·세로 100야드(1% = 1야드)로 환산."""
        at = [(0.0, 0.0), (18.0, 24.0), (18.0, 24.0)]                                 # 대각선 정확히 30야드
        self.assertEqual(R.yard_extent(at, 100, 100), 30.0)
        self.assertTrue(R.is_roaming_yards(at, 100, 100))
        self.assertFalse(R.is_roaming_yards([(0.0, 0.0), (17.99, 24.0), (17.99, 24.0)], 100, 100))
        self.assertFalse(R.is_roaming_yards([(0.0, 0.0), (30.0, 0.0)], 100, 100))     # 점 2개
        # 같은 지도 % 도 지도 크기에 따라 판정이 갈린다(도시 16야드 대 야외 131야드 사례)
        big = [(0.0, 0.0), (5.0, 0.0), (5.0, 0.0)]
        self.assertTrue(R.is_roaming_yards(big, 1000, 1000))                          # 50야드
        self.assertFalse(R.is_roaming_yards(big, 200, 200))                           # 10야드

    def test_cap_boundary_100(self):
        for n, want in ((99, 99), (100, 100), (101, 100)):
            pts = [(float(i), 0.0) for i in range(n)]
            c = R.clean(pts)
            self.assertEqual(len(c), want, n)
            self.assertEqual((c[0], c[-1]), (pts[0], pts[-1]))
        self.assertEqual(R.clean([(float(i), 0.0) for i in range(100)]), [(float(i), 0.0) for i in range(100)])   # 100점은 그대로

    def test_apply_yards_filters_by_map_size(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "y.sqlite"
            con = sqlite3.connect(p)
            con.executescript("""
CREATE TABLE waypoints(kind TEXT, id INTEGER, area_id INTEGER, ui_map_id INTEGER, path INTEGER, seq INTEGER, x REAL, y REAL, status TEXT);
CREATE TABLE roaming(kind TEXT, id INTEGER, area_id INTEGER, ui_map_id INTEGER, status TEXT, path INTEGER, points INTEGER,
  x_min REAL, x_max REAL, y_min REAL, y_max REAL, length REAL, closed INTEGER, rep TEXT, diag_yd REAL, length_yd REAL);
CREATE TABLE ui_map_bounds(ui_map_id INTEGER PRIMARY KEY, continent_id INTEGER, x0 REAL, x1 REAL, y0 REAL, y1 REAL, map_type INTEGER);
INSERT INTO ui_map_bounds VALUES (1, 0, 0, 1000, 0, 1000, 3), (2, 0, 0, 200, 0, 200, 3);""")
            for nid, ui, ex in ((1, 1, 5.0), (2, 2, 5.0), (3, 99, 3.0), (4, 99, 1.0)):   # 1: 50야드, 2: 10야드, 3·4: 경계 없는 지도
                for k, (x, y) in enumerate([(10.0, 10.0), (10.0 + ex, 10.0), (10.0 + ex, 10.0)]):
                    con.execute("INSERT INTO waypoints VALUES('npc',?,1,?,0,?,?,?,'ok')", (nid, ui, k, x, y))
                con.execute("INSERT INTO roaming VALUES('npc',?,1,?,'ok',0,3,0,0,0,0,0,0,'[]',NULL,NULL)", (nid, ui))
            con.commit()
            con.close()
            res = R.apply_yards(p)
            con = sqlite3.connect(p)
            self.assertEqual({r[0] for r in con.execute("SELECT id FROM roaming")}, {1, 3})
            self.assertEqual(con.execute("SELECT diag_yd FROM roaming WHERE id=1").fetchone()[0], 50.0)
            con.close()
            self.assertEqual((res["kept"], res["dropped"], res["no_bounds"]), (2, 2, 2))
            self.assertEqual(R.apply_yards(p)["dropped"], 0)                           # 다시 실행해도 같다

    def test_representative_points(self):
        pts = [(float(i), 0.0) for i in range(41)]
        rep = R.representative(pts)
        self.assertEqual(rep[0], (0.0, 0.0))
        self.assertEqual(len(rep), R.REP_POINTS)
        self.assertEqual(R.representative(pts[:3]), pts[:3])

    def test_check_observation(self):
        path = [(0.0, 0.0), (10.0, 0.0)]
        self.assertTrue(R.check_observation([path], 5, 0.3)["on_path"])
        far = R.check_observation([path], 5, 3)
        self.assertFalse(far["on_path"])
        self.assertEqual(far["distance"], 3.0)


class TestRoamingBuild(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.t = B.transform(dict(RAW2), log=lambda *a: None)
        cls.wp = [w for w in cls.t["waypoints"] if w[:2] == ("npc", 1721)]

    def test_1721_deduped_points(self):
        self.assertEqual(len(self.wp), 23)                                           # 27점 → 연속 중복 4개 제거
        self.assertEqual(self.wp[0][5:8], (0, 74.04, 55.62))
        self.assertEqual({w[3] for w in self.wp}, {1429})                           # 지도 해석은 locations 와 같은 규칙

    def test_1721_spawn_untouched(self):
        sp = [l for l in self.t["locations"] if l[:2] == ("npc", 1721)]
        self.assertEqual([(l[2], l[5], l[6]) for l in sp], [("spawn", 73.78, 54.65)])     # 덮어쓰기 없음

    def test_1721_roaming_summary(self):
        rows = [r for r in self.t["roaming"] if r[:2] == ("npc", 1721)]
        self.assertEqual(len(rows), 1)
        r = rows[0]
        self.assertEqual((r[6], r[7], r[8], r[9], r[10]), (23, 70.5, 76.6, 54.95, 63.67))
        self.assertEqual(r[12], 1)                                                   # 순환 경로
        self.assertEqual(len(__import__("json").loads(r[13])), R.REP_POINTS)

    def test_pace_and_two_point_not_roaming(self):
        self.assertEqual({r[1] for r in self.t["roaming"]}, {1721})
        self.assertTrue(any(w[1] == 1800 for w in self.t["waypoints"]))              # 점은 적재, 로밍 표시만 안 함

    def test_1721_observation_on_path(self):
        pts = [(w[6], w[7]) for w in self.wp]
        res = R.check_observation([pts], *OBS)
        self.assertTrue(res["on_path"])
        self.assertLess(res["distance"], 0.05)
        self.assertGreater(R.dist_to_path([(73.78, 54.65)], *OBS), 7)                # 정적 spawn 점은 7.6% 떨어져 있다

    def test_forever_fix_clears_waypoints(self):
        import delta as D
        base = dict(RAW2)
        base["data/Forever/foreverNpcDB.lua"] = RAW2["data/Forever/foreverNpcDB.lua"].replace(
            "}]]\n", N_FIXED + "}]]\n")
        self.assertTrue(any(w[1] == 1802 for w in B.transform(dict(base), log=lambda *a: None)["waypoints"]))
        base[D.CORR + "foreverNPCFixes.lua"] = FIXES_NPC
        t = B.transform(dict(base), log=lambda *a: None)
        self.assertFalse(any(w[1] == 1802 for w in t["waypoints"]))                  # fixes 계층이 waypoints 를 비우면 적재도 비운다
        self.assertEqual(len([w for w in t["waypoints"] if w[1] == 1721]), 23)

    def test_sqlite_tables(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.sqlite"
            B.write_sqlite(self.t, {"schema": 5}, p)
            con = sqlite3.connect(p)
            self.assertEqual(con.execute("SELECT COUNT(*) FROM waypoints WHERE id=1721").fetchone()[0], 23)
            self.assertEqual(con.execute("SELECT closed, points FROM roaming WHERE id=1721").fetchone(), (1, 23))
            con.close()


if __name__ == "__main__":
    unittest.main()
