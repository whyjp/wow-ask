"""로컬 DB 에 없는 퀘스트 ID 토큰 보존(로그·위키 체인), 빈 괄호 정리, 체인 이름 자동 링크."""
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wask.localdb as localdb  # noqa: E402
import wask.service as sv  # noqa: E402
from test_service import BASE_Q, Env  # noqa: E402

REAL_DB = Path(__file__).resolve().parent.parent.parent / "data" / "db" / "local.sqlite"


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
    CREATE TABLE chain_steps(chain_id TEXT, faction TEXT, ordinal INTEGER, quest_id INTEGER, name_ko TEXT, name_en TEXT,
                             map_id INTEGER, x REAL, y REAL);
    INSERT INTO meta VALUES ('source_sha', '08d2eaa');
    INSERT INTO chain_steps VALUES ('cozy-bedroll', 'Alliance', 1, 79008, '...그때 찾은 그 기록', '...and that note you found', 1413, 46.4, 73.9),
        ('cozy-bedroll', 'Alliance', 2, 79192, '디딤돌', 'Stepping Stones', 1442, 40.8, 52.6),
        ('cozy-bedroll', 'Horde', 2, 79192, '디딤돌', 'Stepping Stones', 1442, 40.8, 52.6),
        ('cozy-bedroll', 'Alliance', 5, 79974, '손 더럽히는 일', 'Wet Job', 1432, 49.5, 12.8),
        ('cozy-bedroll', 'Alliance', 3, NULL, NULL, 'Scramble', 1442, 39.6, 49.8);
    """)
    c.commit()
    c.close()


class ChainIdTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wowf_chain_"))
        make_db(self.tmp / "local.sqlite")
        self.db = localdb.LocalDb.open(self.tmp / "local.sqlite")
        self.e = Env()
        self.e.svc.local = self.db
        self.e.svc.names = sv.NamesKo(None)

    def tearDown(self):
        self.e.close()
        self.db.con.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def fin(self, lines, meta=None):
        res = {"ok": True, "conf": "mid", "lines": list(lines), "entities": {}}
        return self.e.svc._finalize(res, {**BASE_Q, "level": 30, "locale": "koKR", "meta": meta or {}}, None,
                                    remote=False)

    def test_log_quest_id_kept_without_local_db_row(self):
        out = self.fin(["진행 중인 {q:88888}부터 끝내세요"], meta={"quests": [{"id": 88888, "title": "로그에만 있는 퀘스트", "lv": 30}]})
        self.assertEqual(out["lines"], ["진행 중인 {q:88888}부터 끝내세요"])
        self.assertEqual((out["refs"][0]["id"], out["refs"][0]["ko"], out["refs"][0]["lv"]), (88888, "로그에만 있는 퀘스트", 30))

    def test_chain_step_ids_resolved_with_coords(self):
        out = self.fin(["다음은 {q:79192}, 그다음 {q:79974}입니다."])
        self.assertEqual(out["lines"], ["다음은 {q:79192}, 그다음 {q:79974}입니다."])
        r = {x["id"]: x for x in out["refs"]}
        self.assertEqual((r[79192]["ko"], r[79192]["map"], r[79192]["x"]), ("디딤돌", 1442, 40.8))
        self.assertEqual(r[79974]["n"], "Wet Job")

    def test_log_title_beats_chain_name(self):
        out = self.fin(["{q:79192} 진행"], meta={"quests": [{"id": 79192, "title": "게임 속 디딤돌", "lv": 24}]})
        self.assertEqual((out["refs"][0]["ko"], out["refs"][0]["map"]), ("게임 속 디딤돌", 1442))

    def test_unresolved_id_drops_empty_parens(self):
        out = self.fin(["수수께끼 쪽지({q:55555}) 퀘스트는 돌발톱 산맥에서 끝납니다.", "알 수 없는 ({q:55555}) .", "쉼표는 그대로,"])
        self.assertEqual(out["lines"], ["수수께끼 쪽지 퀘스트는 돌발톱 산맥에서 끝납니다.", "알 수 없는.", "쉼표는 그대로,"])

    def test_chain_names_autolink(self):
        out = self.fin(["'디딤돌'을 마치면 손 더럽히는 일로 이어집니다"])
        self.assertEqual(out["lines"], ["{q:79192}을 마치면 {q:79974}로 이어집니다"])
        self.assertEqual([x["id"] for x in out["refs"]], [79192, 79974])
        # 진행 중 퀘스트 제목이 체인 이름보다 우선
        out = self.fin(["디딤돌을 하세요"], meta={"quests": [{"id": 12345, "title": "디딤돌"}]})
        self.assertEqual(out["lines"], ["{q:12345}을 하세요"])


@unittest.skipUnless(REAL_DB.is_file(), "data/db/local.sqlite 없음")
class RealChainTest(unittest.TestCase):
    def test_real_chain(self):
        db = localdb.LocalDb.open(REAL_DB)
        try:
            if not db._has("chain_steps"):
                self.skipTest("chain_steps 없음")
            e = db.chain_quest(79192, "Alliance")
            self.assertEqual((e["ko"], e["map"]), ("디딤돌", 1442))
            ent = db.entity("q", 79192)                                 # 기본 DB 에는 없었고 델타(docs/14 16절)로 들어왔다
            # 한국어 이름은 처음엔 DB 에 없어 체인 표가 줬다. 클라이언트 API 로 수집한 제목이 병합되면(2026-12-03) 같은 이름이 DB 에도 있다.
            # 어느 쪽이든 체인 표의 이름과 어긋나면 안 된다.
            self.assertTrue(ent is None or not ent.get("ko") or ent["ko"] == e["ko"])
        finally:
            db.con.close()


if __name__ == "__main__":
    unittest.main()
