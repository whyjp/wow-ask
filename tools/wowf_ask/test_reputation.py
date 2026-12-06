"""플레이어 평판 수집 결과(애드온 State.lua reputation 레코드)를 백엔드가 읽어 wowfstate 로 돌려주는 경로. 합성 데이터."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wask.categories as C  # noqa: E402
import wask.local_mcp as LM  # noqa: E402
import wask.profiles as pf  # noqa: E402
import wask.rep_standing as rs  # noqa: E402
import wask.state_mcp as sm  # noqa: E402

PID = "3fa9c2d1"
NEW = ("729,6,1000,12000,서리늑대 부대,우호적,10000,전장,w~76,5,1500,6000,오그리마,약간 우호적,4500,호드,"
       "~21,4,0,3000,빌지워터 무역 회사,중립적,0,호드,i")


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

    def test_worst_case_all_fallback_long_names_fit_with_margin(self):
        """최악 표본: 120개 전부 내장 표 이름(grade_src=fallback)에 이름·머리글이 상한 길이. 응답이 12KB 안에 들고 여유가 남아야 한다."""
        nm, par = "진영 이름이 아주아주 길어서 팔십 바이트 가까이 되는 진영 이름 예시 문자열 {i} 확장판", "머리글 이름도 아주 길어서 육십 바이트 가까이 되는 머리글 이름 예시"
        data = "~".join(f"{2000 + i},{i % 8 + 1},{i},1000,{nm.format(i=i)},,{i + 3000},{par},wif" for i in range(120))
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
        d = json.loads(txt)                                         # 잘림 표지("…[잘림]")로 깨지지 않고 JSON 이 유효
        self.assertTrue(all(r["grade_src"] == "fallback" and r["grade"] for r in d["data"]))
        self.assertLessEqual(len(txt.encode("utf-8")), sm.MAX_TEXT_BYTES - 150)     # 측정 12107B(여유 181B). 더 커지면 grade_src 를 줄인다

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


class TestStandingNames(RepBase):
    """단계 이름 규칙: 응답은 항상 인게임 이름(grade)을 싣고, 숫자만 나가는 경로가 없으며, 내장 표 이름은 fallback 으로 표시한다."""

    def recs(self, data, args=None):
        self.send(data)
        d = json.loads(self.call(args or {"category": "reputation"})[0])
        return d, {r["factionID"]: r for r in d["data"]}

    def test_every_standing_has_ingame_name(self):
        data = "~".join(f"{100 + i},{i},10,100,진영{i},,{i * 10},," for i in range(1, 9))     # grade 비어 있음(구형 애드온)
        d, by = self.recs(data)
        self.assertEqual([by[100 + i]["grade"] for i in range(1, 9)], list(rs.STANDING_KO))
        self.assertTrue(all(r["grade_src"] == "fallback" for r in by.values()))

    def test_old_four_field_records_get_name_from_standing(self):
        d, by = self.recs("76,5,1500,6000~530,4,1200,3000")
        self.assertEqual((by[76]["grade"], by[76]["grade_src"]), ("약간 우호적", "fallback"))
        self.assertEqual((by[530]["grade"], by[530]["grade_src"]), ("중립적", "fallback"))

    def test_client_string_is_kept_without_fallback_mark(self):
        d, by = self.recs(NEW)
        self.assertEqual((by[729]["grade"], by[729]["flags"]), ("우호적", "w"))
        self.assertNotIn("grade_src", by[729])
        self.assertTrue(all("grade_src" not in r for r in by.values()))

    def test_addon_fallback_flag_marks_grade_src_and_hides_the_flag_char(self):
        d, by = self.recs("729,6,1000,12000,서리늑대 부대,우호적,10000,전장,wf~76,5,1500,6000,오그리마,약간 우호적,4500,호드,")
        self.assertEqual((by[729]["grade"], by[729]["grade_src"], by[729]["flags"]), ("우호적", "fallback", "w"))
        self.assertNotIn("grade_src", by[76])
        # 저장된 레코드는 그대로(f 가 남아 있다): 표시는 읽을 때만 붙는다
        stored = self.st._load(PID)["cats"]["reputation"]["data"]
        self.assertEqual(stored[0]["flags"], "wf")

    def test_client_string_wins_over_table_even_when_different(self):
        d, by = self.recs("76,5,1500,6000,오그리마,클라이언트표기,4500,호드,")
        self.assertEqual(by[76]["grade"], "클라이언트표기")

    def test_contains_finds_filled_grade(self):
        d, by = self.recs("76,5,1500,6000~530,6,1200,3000", {"category": "reputation", "contains": "약간 우호적"})
        self.assertEqual([r["factionID"] for r in d["data"]], [76])

    def test_note_says_grade_is_ingame_and_standing_is_internal(self):
        d, _ = self.recs(NEW)
        for frag in ("grade", "게임 안", "standing", "내부 비교용", "grade_src=fallback", rs.LADDER):
            self.assertIn(frag, d["note"], frag)

    def test_changes_and_old_generation_are_annotated(self):
        self.send("76,5,1500,6000~530,4,1200,3000", v=1)
        self.send("76,6,100,12000~530,4,1200,3000", v=2)
        d = json.loads(self.call({"category": "reputation"})[0])
        ch = d["changes"]["changed"][0]
        self.assertEqual((ch["old"]["grade"], ch["new"]["grade"]), ("약간 우호적", "우호적"))
        o = json.loads(self.call({"category": "reputation", "which": "old"})[0])
        self.assertEqual(o["data"][0]["grade"], "약간 우호적")
        self.assertIn("note", o)

    def test_out_of_range_standing_has_no_made_up_name(self):
        d, by = self.recs("76,0,10,100~77,9,10,100")
        self.assertTrue(all(not r["grade"] and "grade_src" not in r for r in by.values()))

    def test_single_source_of_names(self):
        self.assertEqual(len(rs.STANDING_KO), 8)
        self.assertFalse(hasattr(LM, "STANDING_KO"), "local_mcp 에 두 번째 단계 이름표를 두지 않는다(rep_standing 한 곳)")
        self.assertEqual([rs.name0(i) for i in range(8)], list(rs.STANDING_KO))
        self.assertIsNone(rs.name0(8))
        self.assertIsNone(rs.name(0))
        lua = (Path(__file__).resolve().parents[2] / "dev" / "WowfAsk" / "State" / "State.lua").read_text(encoding="utf-8")
        import re
        tbl = re.search(r"local REP_STANDING_KO = \{([^}]*)\}", lua)
        self.assertEqual(tuple(re.findall(r'"([^"]+)"', tbl.group(1))), rs.STANDING_KO)


class TestDashboardLabels(unittest.TestCase):
    def test_numeric_standing_is_labelled_internal_and_grade_is_the_ingame_name(self):
        js = (Path(__file__).resolve().parent / "dashboard" / "app.js").read_text(encoding="utf-8")
        for frag in ("standing: '단계 번호(내부용)'", "grade: '단계 이름(게임 표기)'", "fallback: '내장 표(미검증)'"):
            self.assertIn(frag, js, frag)


class TestHarness(unittest.TestCase):
    def test_reputation_harness_points_at_player_state(self):
        h = C.harness_prompt(["reputation"])
        for frag in ("player_state", "category=reputation", "contains", "grade", "total"):
            self.assertIn(frag, h, frag)
        self.assertLessEqual(len(C.REPUTATION_HARNESS), 400)

    def test_harness_requires_ingame_names_not_numbers_or_classic_terms(self):
        h = C.REPUTATION_HARNESS
        for frag in ("grade 값을 글자 그대로 옮겨 쓰고", "standing 번호는 말하지 않는다", "grade 가 없으면 이름 없이 수치(value/max)만", "현재값/구간최대"):
            self.assertIn(frag, h, frag)
        self.assertNotIn("존경", h)          # 부정 예시도 그 이름을 떠올리게 하므로 넣지 않는다


if __name__ == "__main__":
    unittest.main()
