"""플레이어 평판 수집 결과(애드온 State.lua reputation 레코드)를 백엔드가 읽어 wowfstate 로 돌려주는 경로. 합성 데이터."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import categories as C  # noqa: E402
import profiles as pf  # noqa: E402
import state_mcp as sm  # noqa: E402

PID = "3fa9c2d1"
NEW = ("729,6,1000,12000,서리늑대 부대,우호적,10000,전장,w~76,5,1500,6000,오그리마,약간 우호적,4500,호드,"
       "~21,4,0,3000,빌지워터 무역 회사,중립,0,호드,i")


class RepBase(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="wowf_rep_"))
        self.st = pf.ProfileStore(self.dir, now=lambda: 1_000_000.0)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def send(self, data, v=1):
        return self.st.apply_part(PID, "reputation", v, 100, 1, 1, data)

    def call(self, args):
        srv = sm.StateServer(self.st.path(PID), now=lambda: 1_000_000.0)
        r = srv.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                        "params": {"name": "player_state", "arguments": args}})["result"]
        return r["content"][0]["text"], r["isError"]


class TestParse(unittest.TestCase):
    def test_new_format(self):
        recs, meta = pf.parse_records("reputation", NEW)
        self.assertEqual(len(recs), 3)
        self.assertEqual(recs[0], {"factionID": 729, "standing": 6, "value": 1000, "max": 12000, "name": "서리늑대 부대",
                                   "grade": "우호적", "total": 10000, "parent": "전장", "flags": "w"})
        self.assertEqual(recs[1]["flags"], "")
        self.assertEqual(recs[2]["flags"], "i")
        self.assertEqual(meta, {})

    def test_old_four_field_records_still_parse(self):
        recs, _ = pf.parse_records("reputation", "76,5,1500,6000~530,4,1200,3000")
        self.assertEqual(recs[0]["factionID"], 76)
        self.assertEqual((recs[0]["name"], recs[0]["grade"], recs[0]["total"], recs[0]["parent"], recs[0]["flags"]), ("", "", 0, "", ""))

    def test_cut_marker_goes_to_meta(self):
        recs, meta = pf.parse_records("reputation", NEW + "~x,150,120")
        self.assertEqual(len(recs), 3)
        self.assertEqual(meta, {"total": 150, "shown": 120})

    def test_bad_faction_id_dropped(self):
        recs, _ = pf.parse_records("reputation", "abc,5,1,2,이름,우호적,3,,~76,5,1,2,오그리마,약간 우호적,3,,")
        self.assertEqual([r["factionID"] for r in recs], [76])


class TestTool(RepBase):
    def test_player_state_returns_names_and_numbers(self):
        self.send(NEW)
        txt, err = self.call({"category": "reputation", "contains": "서리늑대"})
        d = json.loads(txt)
        self.assertFalse(err)
        self.assertEqual(d["matched"], 1)
        r = d["data"][0]
        self.assertEqual((r["name"], r["grade"], r["value"], r["max"], r["total"], r["flags"]), ("서리늑대 부대", "우호적", 1000, 12000, 10000, "w"))
        self.assertIn("grade", d["fields"])

    def test_contains_matches_grade_and_parent(self):
        self.send(NEW)
        d = json.loads(self.call({"category": "reputation", "contains": "호드"})[0])
        self.assertEqual(sorted(r["factionID"] for r in d["data"]), [21, 76])

    def test_cut_marker_reaches_the_model(self):
        self.send(NEW + "~x,150,120")
        d = json.loads(self.call({"category": "reputation"})[0])
        self.assertEqual(d["meta"], {"total": 150, "shown": 120})

    def test_response_fits_12kb_with_120_records(self):
        data = "~".join(f"{2000 + i},{i % 8 + 1},{i},1000,아주 긴 진영 이름 {i} 연합 군단 원정대,약간 우호적,{i + 3000},전쟁 세력 머리글,wi"
                        for i in range(120))
        # 애드온처럼 조각으로 나눠 보낸다(2800자)
        chunks, cur = [], ""
        for r in data.split("~"):
            cand = r if not cur else cur + "~" + r
            if len(cand) > 2800 and cur:
                chunks.append(cur)
                cur = r
            else:
                cur = cand
        chunks.append(cur)
        for i, c in enumerate(chunks, 1):
            self.st.apply_part(PID, "reputation", 1, 100, i, len(chunks), c)
        txt, err = self.call({"category": "reputation"})
        self.assertFalse(err)
        self.assertLessEqual(len(txt.encode("utf-8")), sm.MAX_TEXT_BYTES)
        self.assertEqual(json.loads(txt)["n"], 120)

    def test_missing_category_says_missing(self):
        d = json.loads(self.call({"category": "reputation"})[0])
        self.assertEqual((d["status"], d["data"]), ("missing", []))

    def test_changes_between_generations(self):
        self.send(NEW, v=1)
        self.send(NEW.replace("1000,12000", "2000,12000"), v=2)
        d = json.loads(self.call({"category": "reputation"})[0])
        self.assertEqual(d["changes"]["n_changed"], 1)

    def test_tool_definitions_unchanged_by_reputation(self):
        # 도구 정의 바이트 불변(docs/28): 설명에는 카테고리 이름과 라벨만 들어간다
        desc = next(t for t in sm.TOOLS if t["name"] == "player_state")["description"]
        self.assertIn("reputation(평판)", desc)
        self.assertEqual([t["name"] for t in sm.TOOLS],
                         ["player_state_index", "player_state", "player_notes", "remember", "forget_note", "request_state"])


class TestHarness(unittest.TestCase):
    def test_reputation_harness_points_at_player_state(self):
        h = C.harness_prompt(["reputation"])
        for frag in ("player_state", "category=reputation", "contains", "grade", "total"):
            self.assertIn(frag, h, frag)
        self.assertLessEqual(len(C.REPUTATION_HARNESS), 400)


if __name__ == "__main__":
    unittest.main()
