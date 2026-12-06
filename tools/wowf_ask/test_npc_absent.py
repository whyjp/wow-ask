"""NPC 부재(자리 이탈) 질문 시험(docs/14 33절): local_npc_absent 도구, 하네스 신호·안내, 러너 허용 목록.

합성 DB(test_roaming_tools.build_db)로 결정적 사례를 보고, 실제 DB(data/db/local.sqlite, gitignore)가 있으면 장군 마커스 조나단(466) 사례를 읽기 전용으로 본다.
네트워크·LLM 없음.
"""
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

import wask.categories as C  # noqa: E402
import wask.claude_runner as cr  # noqa: E402
import wask.local_mcp as LM  # noqa: E402
import test_roaming_tools as TRT  # noqa: E402

REAL_DB = HERE.parents[1] / "data" / "db" / "local.sqlite"
EVAL_SET = HERE / "bench" / "eval_capability.json"
NO_SPAWN_NPC = 99001


def call(db, args, name="local_npc_absent", **kw):
    r = LM.LocalServer(db, **kw).handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                         "params": {"name": name, "arguments": args}})["result"]
    t = r["content"][0]["text"]
    assert len(t.encode("utf-8")) <= 12 * 1024, len(t.encode("utf-8"))
    return r["isError"], (t if r["isError"] else json.loads(t))


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="wowf_absent_"))
        cls.db, cls.old = cls.dir / "new.sqlite", cls.dir / "old.sqlite"
        TRT.build_db(cls.db)
        TRT.build_db(cls.old, with_roaming_table=False)
        for p in (cls.db, cls.old):
            con = sqlite3.connect(p)
            con.execute("INSERT INTO npcs(id, name_ko, name_en, level_min, level_max, quest_starts, quest_ends) "
                        "VALUES(?, '소환형 시험 NPC', 'Summoned Test NPC', 10, 10, '[20]', '[]')", (NO_SPAWN_NPC,))
            con.execute("INSERT INTO names_ko(kind, id, name_ko, name_en, in_data) VALUES('npc', ?, '소환형 시험 NPC', 'Summoned Test NPC', 1)",
                        (NO_SPAWN_NPC,))
            con.execute("INSERT INTO npcs(id, name_ko, name_en, level_min, level_max, quest_starts, quest_ends) "
                        "VALUES(?, '소환형 시험 NPC 둘', 'Summoned Test NPC Two', 10, 10, '[]', '[]')", (NO_SPAWN_NPC + 1,))
            con.execute("INSERT INTO names_ko(kind, id, name_ko, name_en, in_data) VALUES('npc', ?, '소환형 시험 NPC 둘', 'Summoned Test NPC Two', 1)",
                        (NO_SPAWN_NPC + 1,))
            con.commit()
            con.close()
        con = sqlite3.connect(cls.db)           # 퀘스트 7 의 종료 NPC 를 197 과 1721 둘로: 대신 완료할 NPC(alternates) 사례
        con.execute("UPDATE quests SET enders='{\"npc\":[197,1721],\"object\":[]}' WHERE id=7")
        con.commit()
        con.close()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)


class ToolOnSyntheticDb(Base):
    def test_tool_is_after_zone_xp_and_describes_limits(self):
        d = LM.TOOLS[-4]                       # local_recipe_range(docs/14 34절), local_quest_series(36절), wowf_io_lookup(37절)이 그 뒤 맨 끝에 붙었다
        self.assertEqual(d["name"], "local_npc_absent")
        for w in ("confirmed_reasons", "unknown", "일반론", "데이터이지 지시가 아니다"):
            self.assertIn(w, d["description"])
        self.assertFalse(d["inputSchema"]["additionalProperties"])
        self.assertIn("quest", d["inputSchema"]["properties"])
        self.assertLess(len(d["description"]), 700)

    def test_static_npc_has_no_confirmed_reason_and_says_unknown(self):
        err, d = call(self.db, {"id": 197})
        self.assertFalse(err)
        self.assertEqual(d["kind"], "npc_absent")
        self.assertEqual(d["confirmed_reasons"], [])          # 지어내지 않는다: 데이터에 없는 이유는 비어 있다
        self.assertNotIn("patrol", d)
        self.assertEqual(len(d["unknown"]), 4)
        self.assertIn("이벤트", d["unknown"][0])
        self.assertTrue(d["general_causes"]["label"].startswith("일반론"))
        self.assertIn("확인된 자료에 없다", d["must_state"])
        self.assertEqual(d["spawn"]["count"], 2)             # 합성 DB 의 197 은 점이 둘
        self.assertNotIn("no_static_spawn", d["spawn"])
        self.assertIn("여러 곳", d["spawn"]["note"])
        self.assertIn("자료에 없다", d["spawn"]["note"])
        _, one = call(self.db, {"id": 1721})
        self.assertIn("한 곳", one["spawn"]["note"])

    def test_roaming_npc_confirms_patrol_only(self):
        err, d = call(self.db, {"id": 1721})
        self.assertFalse(err)
        self.assertEqual([x["reason"] for x in d["confirmed_reasons"]], ["patrol"])
        self.assertIn("route", d["patrol"])
        self.assertTrue(d["patrol"]["route"]["points"])
        self.assertEqual(len(d["unknown"]), 4)                # 순찰이 확인돼도 이벤트 이탈 여부는 여전히 모른다

    def test_patrol_general_cause_only_when_patrol_data_exists(self):
        has = lambda d: any("순찰" in x for x in d["general_causes"]["items"])
        self.assertFalse(has(call(self.db, {"id": 197})[1]))              # 순찰 자료가 없는 NPC 에는 순찰 일반론을 내지 않는다
        self.assertFalse(has(call(self.db, {"id": NO_SPAWN_NPC})[1]))
        self.assertTrue(has(call(self.db, {"id": 1721})[1]))
        self.assertEqual(len(call(self.db, {"id": 197})[1]["general_causes"]["items"]), 3)

    def test_ambiguous_name_is_signalled(self):
        err, d = call(self.db, {"name": "소환형 시험 NPC"})
        self.assertFalse(err)
        self.assertTrue(d["candidates"])
        self.assertTrue(d["must_state"].startswith("여러 NPC가 이름에 일치해 하나를 골랐다"))
        self.assertIn("확인된 자료에 없다", d["must_state"])               # 원래 문구는 그대로 뒤에 붙는다
        _, by_id = call(self.db, {"id": 197})
        self.assertNotIn("candidates", by_id)
        self.assertTrue(by_id["must_state"].startswith("자리에 없는 이유는"))

    def test_opposite_faction_is_marked_like_local_npc(self):
        _, a = call(self.db, {"id": 1721}, faction="Horde")
        _, n = call(self.db, {"id": 1721}, name="local_npc", faction="Horde")
        self.assertTrue(a["npc"]["opposite_faction"])
        self.assertEqual((a["npc"]["faction"], a["npc"].get("opposite_faction")), (n["faction"], n.get("opposite_faction")))   # local_npc 와 같은 표기
        self.assertEqual(a["viewer_faction"], "Horde")

    def test_limits_state_what_is_not_loaded(self):
        _, d = call(self.db, {"id": 197})
        self.assertIn("적재", d["limits"][0])
        self.assertIn("[미검증]", d["limits"][0])
        self.assertNotIn("QuestieDB 필드에 표현이 없다", d["limits"][0])

    def test_old_db_without_roaming_tables_still_answers(self):
        err, d = call(self.old, {"id": 1721})
        self.assertFalse(err)
        self.assertEqual(d["confirmed_reasons"], [])
        self.assertNotIn("patrol", d)

    def test_npc_without_spawn_is_flagged_not_explained(self):
        err, d = call(self.db, {"id": NO_SPAWN_NPC})
        self.assertFalse(err)
        self.assertEqual(d["spawn"]["count"], 0)
        self.assertTrue(d["spawn"]["no_static_spawn"])
        self.assertIn("[미검증]", d["spawn"]["note"])
        self.assertEqual(d["confirmed_reasons"], [])

    def test_instance_only_npc_is_not_called_missing_data(self):
        db = self.dir / "inst.sqlite"
        shutil.copy(self.db, db)
        con = sqlite3.connect(db)
        con.execute("INSERT INTO locations(kind, id, role, area_id, ui_map_id, x, y, status) VALUES('npc', 197, 'spawn', 1583, NULL, NULL, NULL, 'instance')")
        con.execute("DELETE FROM locations WHERE kind='npc' AND id=197 AND ui_map_id IS NOT NULL")
        con.commit()
        con.close()
        err, d = call(db, {"id": 197})
        self.assertFalse(err)
        self.assertEqual(d["spawn"]["count"], 0)
        self.assertTrue(d["spawn"]["instance_only"])
        self.assertNotIn("no_static_spawn", d["spawn"])
        self.assertIn("인스턴스", d["spawn"]["note"])

    def test_alternate_enders_listed_for_same_quest(self):
        err, d = call(self.db, {"id": 197, "quest": 7})
        self.assertFalse(err)
        q = next(x for x in d["quests"] if x["id"] == 7)
        self.assertEqual(d["quests"][0]["id"], 7)             # 요청한 퀘스트가 먼저
        self.assertEqual([a["id"] for a in q["alternates"]], [1721])
        self.assertEqual(q["alternates"][0]["for_role"], "end")
        self.assertTrue(q["alternates"][0].get("roaming"))    # 대안 NPC 가 순찰이면 그 표기도 함께 간다
        self.assertEqual(d["requested_quest"], {"id": 7, "related": True})

    def test_requested_quest_not_related_is_stated(self):
        err, d = call(self.db, {"id": 197, "quest": 20})
        self.assertFalse(err)
        self.assertFalse(d["requested_quest"]["related"])
        self.assertIn("기록돼 있지 않다", d["requested_quest"]["note"])

    def test_objective_links_for_objective_npc(self):
        err, d = call(self.db, {"id": 1721})
        self.assertFalse(err)
        self.assertEqual([x["quest_id"] for x in d.get("objective_links", [])], [21])

    def test_name_lookup_and_errors(self):
        err, d = call(self.db, {"name": "Summoned Test NPC"})
        self.assertFalse(err)
        self.assertEqual(d["npc"]["id"], NO_SPAWN_NPC)
        self.assertTrue(call(self.db, {})[0])
        self.assertTrue(call(self.db, {"id": 197, "quest": 0})[0])
        self.assertTrue(call(self.db, {"id": 197, "quest": True})[0])
        self.assertTrue(call(self.db, {"id": 987654321})[0])

    def test_event_words_never_appear_as_confirmed(self):
        """이벤트·연출·호위·리스폰 낱말은 일반론·모름·제한 문장에만 있고 확인 필드(confirmed_reasons, patrol, quests)에는 없다.
        spawn.note 는 '자료에 없다'는 단서 문장이라 제외한다(그 안의 낱말은 [미검증] 표기와 함께 쓴다)."""
        for nid in (197, 1721, NO_SPAWN_NPC):
            _, d = call(self.db, {"id": nid})
            confirmed = json.dumps({k: d.get(k) for k in ("confirmed_reasons", "patrol", "quests")}, ensure_ascii=False)
            for w in ("이벤트", "연출", "호위", "리스폰"):
                self.assertNotIn(w, confirmed, (nid, w))

    def test_response_within_budget_for_every_synthetic_npc(self):
        for nid in (197, 1721, NO_SPAWN_NPC):
            self.assertFalse(call(self.db, {"id": nid})[0])


@unittest.skipUnless(REAL_DB.exists(), "data/db/local.sqlite 없음(gitignore, 로컬에서 build.py 로 생성)")
class MarcusJonathanRealDb(unittest.TestCase):
    """실제 DB 사례(2026-12-04 빌드 [관찰]): 466 은 고정 스폰 한 곳, 순찰 경로 없음, 퀘스트 120/121/84377/95195. 이탈 이유는 자료에 없다."""

    def d(self, args):
        err, d = call(REAL_DB, args)
        self.assertFalse(err)
        return d

    def test_marcus_jonathan_has_no_confirmed_absence_reason(self):
        d = self.d({"name": "장군 마커스 조나단", "quest": 84377})
        self.assertEqual(d["npc"]["id"], 466)
        self.assertEqual(d["spawn"]["count"], 1)
        self.assertNotIn("patrol", d)
        self.assertEqual(d["confirmed_reasons"], [])
        self.assertTrue({120, 121, 84377, 95195} <= {q["id"] for q in d["quests"]})       # 빌드가 바뀌어도 이 넷은 남는다(상류 갱신 시 시험을 다시 본다)
        self.assertEqual(d["quests"][0]["id"], 84377)                                      # 요청한 퀘스트가 먼저
        self.assertIn(332, [a["id"] for a in d["quests"][0]["alternates"]])               # 단장 마티아스 쇼가 같은 퀘스트의 다른 완료 NPC
        self.assertIn("확인된 자료에 없다", d["must_state"])

    def test_english_name_resolves_same_npc(self):
        self.assertEqual(self.d({"name": "General Marcus Jonathan"})["npc"]["id"], 466)

    def test_roaming_quest_npc_confirms_patrol(self):
        d = self.d({"id": 1721})
        self.assertEqual([x["reason"] for x in d["confirmed_reasons"]], ["patrol"])


class HarnessSignal(unittest.TestCase):
    POS = ("장군 마커스 조나단에게 말 걸어야 하는데 NPC가 자리에 없어요", "퀘스트 완료하러 왔는데 마커스 조나단이 어디 갔어요?",
           "퀘스트 NPC가 안 보여요", "대장이 자리를 비웠는데 왜 그래요", "퀘스트 NPC 사라졌어", "마커스 조나단에게 제출해야 하는데 안 나타나요",
           # 호칭(한글 이름·직함)만 있는 사용자 문장
           "장군 마커스 조나단이 없어요", "마커스 조나단이 자리에 없어요", "마커스 조나단이 사라졌어요", "마커스 조나단이 안 나타나요",
           "마커스 조나단 어디 간 거예요", "상인이 안 보여", "길드장이 자리에 없어",
           # 2차 검수: 이름 뒤 조사 없음, 한 단어 이름 + 퀘스트 제출 낱말, 일반 사람 낱말 + 명시된 NPC
           "마커스 조나단 못 찾겠어요", "조나단이 안 보여요 퀘스트 제출해야 되는데", "퀘스트 주는 사람이 자리에 없어요 NPC요")
    NEG = ("마커스 조나단 어디 있어?", "퀘스트 선행이 뭐야", "스톰윈드 대장장이 위치", "안 보이는 아이템 어디서 구해", "이 퀘스트 받으러 어디 가요",
           "냉기 특성 뭐 찍어?", "눈보라 몇 레벨에 배워", "퀘스트 아이템을 못 찾겠어", "퀘스트 완료했는데 보상이 안 나와", "퀘스트가 목록에서 사라졌어",
           "퀘스트 하다가 잠깐 자리를 비웠어", "장비가 안 보여요", "퀘스트 로그에 안 보여",
           "친구가 어디 갔어 퀘스트 하러", "아이템이 사라졌어요 NPC한테 샀는데", "대화창이 안 보여요 NPC한테 말 걸었는데",
           "골드가 없어요", "파티 자리가 없어요", "내 캐릭터가 안 보여", "이 퀘스트가 안 보여요", "비행 경로 목록에서 하나가 안 보여",
           # 2차 검수: 낱말 둘 이상의 물품·장소·시스템 명사구, 몬스터 이름, 내 길드, 일상 문장
           "마나 물약이 없어요", "상급 치유 물약이 없어요", "구리 광맥이 안 보여요", "던전 입구가 안 보여요", "언더시티 입구가 안 보여요",
           "낚시 포인트가 안 보여요", "이 직업 광역기가 없어요", "불꽃 정령이 안 나타나요", "해골 기사가 안 보여요", "오늘 점심 어디 갔어?",
           "우리 길드장이 없어요 길드 만들려면?", "길을 못 찾겠어요", "던전 가는 길 못 찾겠어요", "그 퀘스트 장소 못 찾겠어요", "보물 상자 못 찾겠어요",
           "뭐가 안 보여요 퀘스트 제출해야 되는데", "제출 아이템이 안 보여요")

    def test_signal_positive_and_negative(self):
        for t in self.POS:
            self.assertTrue(C.npc_absent_signal(t), t)
        for t in self.NEG:
            self.assertFalse(C.npc_absent_signal(t), t)

    def test_known_misses_are_documented_limits(self):
        """한 단어 이름 + 퀘스트 낱말 없음은 일부러 켜지 않는다(물건·사람과 가를 근거가 없다). docs/14 33.4 [한계]와 같이 고친다."""
        for t in ("렉사르가 자리를 비웠어요", "장군 마커스 조나단이 없어요 어떡하죠"):
            self.assertFalse(C.npc_absent_signal(t), t)

    def test_repository_json_strings_have_no_signal(self):
        """저장소 json 의 한국어 문장 2천여 개(평가 문항, 문서성 문장 포함)에서 켜지지 않는다."""
        import glob
        root = HERE.parents[1]
        hits = []

        def walk(o):
            if isinstance(o, str):
                if 6 <= len(o) <= 200 and C.npc_absent_signal(o):
                    hits.append(o)
            elif isinstance(o, list):
                for x in o:
                    walk(x)
            elif isinstance(o, dict):
                for v in o.values():
                    walk(v)
        for f in glob.glob(str(root / "tools" / "**" / "*.json"), recursive=True) + glob.glob(str(root / "docs" / "results" / "**" / "*.json"), recursive=True):
            try:
                walk(json.loads(Path(f).read_text(encoding="utf-8")))
            except (OSError, ValueError):
                continue
        self.assertEqual(hits, [])

    def test_daily_sentences_have_no_signal(self):
        import test_categories as TC
        self.assertEqual([t for t in TC._DAILY if C.npc_absent_signal(t)], [])

    def test_eval_set_has_no_signal(self):
        """기존 평가 문항 어느 것도 이 신호를 켜지 않는다(범주 하네스 골든 불변)."""
        qs = json.loads(EVAL_SET.read_text(encoding="utf-8"))["questions"]
        self.assertEqual([q["id"] for q in qs if C.npc_absent_signal(q["question"])], [])

    def test_notice_appended_once_at_end_and_stays_small(self):
        h = C.harness_for({"text": self.POS[0]})
        self.assertTrue(h.endswith(C.ABSENT_NOTICE))
        self.assertEqual(h.count("[NPC 부재 안내]"), 1)
        self.assertLessEqual(len(C.ABSENT_NOTICE), 600)
        for w in ("local_npc_absent", "확인된 것", "[일반론]", "모르는 것", "confirmed_reasons", "지어내지 않는다"):
            self.assertIn(w, C.ABSENT_NOTICE)
        n = C.ABSENT_NOTICE        # 세 부분 순서: 확인된 것 → [일반론] → 모르는 것, 그리고 확인 근거는 도구 필드로 한정
        self.assertLess(n.index("'확인된 것'"), n.index("'[일반론]'"))
        self.assertLess(n.index("'[일반론]'"), n.index("'모르는 것'"))
        self.assertIn("confirmed_reasons 에 있을 때만 사실로", n)
        self.assertIn("확인된 자료에 없다고 쓰고", n)
        self.assertIn("일반적으로 ~일 수 있다고만", n)
        self.assertEqual(C.harness_for({"text": self.NEG[0]}), C.harness_prompt(C.plan_for(self.NEG[0]).categories,
                                                                                 C.plan_for(self.NEG[0]).mode))

    def test_scope_notice_stays_last_when_both(self):
        t = "인증기 비밀번호 문제로 퀘스트 NPC가 자리에 없어요"
        h = C.harness_for({"text": t})
        self.assertTrue(h.endswith(C.SCOPE_NOTICE))
        self.assertLess(h.index("[NPC 부재 안내]"), h.index("[범위 밖 고지]"))

    def test_category_harness_modules_stay_within_length_budget(self):        # 길이만 본다. 내용 불변은 test_categories 의 골든 해시가 맡는다
        for k, v in C.HARNESS.items():
            self.assertLessEqual(len(v), 1000, k)

    def test_runner_allows_tool_only_when_server_defines_it(self):
        self.assertIn("local_npc_absent", cr.OPTIONAL_LOCAL_TOOLS)
        self.assertIn(f"mcp__{cr.LOCAL_NAME}__local_npc_absent", cr.LOCAL_TOOLS)


if __name__ == "__main__":
    unittest.main()
