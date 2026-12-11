"""local_talent(Trait 특성 트리 + 플레이어 프로필 대조) 오프라인 점검과 질문 평가.
tools/wowf_db/test_wago.py 의 합성 표본으로 DB 를 만들고(네트워크, 모델 호출 없음), 합성 프로필로 도구 결과를 확인한다.
프로필 값은 모두 합성이다(실제 플레이어 데이터 아님).

    python -X utf8 -m unittest tools/wowf_ask/test_talent.py
"""
import json
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "wowf_db"))

import wask.local_mcp as LM  # noqa: E402
import test_wago as TW  # noqa: E402

SERVER = ["-m", "wask.local_mcp"]          # 자식은 모듈로 실행한다(작업 폴더가 코드 폴더이면 wask 를 찾는다)

# 합성 배분: (노드 ID → 랭크). 6001 냉기의 수호 2/2, 6002 얼음 화살 연마 3/5, 6003 얼음 파편 0.
def prof(nodes, unused=0, state=None, extra=None):
    cat = {"v": 1, "t": 1, "n": len(nodes), "received": 1, "meta": {"tree": "합성", "unused": unused},
           "data": [{"nodeID": n, "rank": r} for n, r in nodes.items()]}
    cat.update(extra or {})
    cats = {} if state == "missing" else {"talents": cat}
    return {"pid": "abcd1234", "created": 1, "updated": 1, "notes": [], "wants": [], "cats": cats}


class TestTalentTool(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="wowf_talent_"))
        cls.db = TW.make_wago_db(cls.dir)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def tool(self, args, profile=None, klass=None, raw=None):
        path = None
        if profile is not None or raw is not None:
            path = self.dir / "p.json"
            path.write_text(raw if raw is not None else json.dumps(profile, ensure_ascii=False), encoding="utf-8")
        srv = LM.LocalServer(self.db, klass=klass, profile=path)
        try:
            srv._begin(args)
            return json.loads(srv.local_talent(args))
        finally:
            if srv.db._con is not None:
                srv.db._con.close()

    def err(self, args, **kw):
        with self.assertRaises(LM.ToolError) as cm:
            self.tool(args, **kw)
        return str(cm.exception)

    @staticmethod
    def nodes(d):
        return {n["id"]: n for s in d["specs"] for n in s["nodes"]}

    # ---- 평가 1: 클래스별 1포인트 질문(마법사 냉기, 전사). 이름을 읽어 찍을 수 있는 노드를 준다.
    def test_q1_mage_frost_one_point(self):
        d = self.tool({"class": "마법사", "spec": "냉기", "level": 15}, prof({6001: 2, 6002: 3}))
        self.assertEqual((d["class"], d["status"], d["source"]), ("MAGE", "verified", "wago.tools DB2@71346"))
        n = self.nodes(d)
        self.assertEqual((n[6001]["name"], n[6001]["rank"], n[6001]["st"]), ("냉기의 수호", 2, "maxed"))
        self.assertEqual((n[6002]["rank"], n[6002]["st"]), (3, "partial"))
        self.assertEqual(n[6003]["st"], "open")                                   # 윗줄 5포인트 충족
        self.assertEqual(n[6004]["st"], "need_points")                            # 10포인트 필요, 5 보유
        self.assertEqual(d["specs"][0]["points_spent"], 5)
        self.assertEqual({a["id"] for a in d["available"]}, {6002, 6003, 6008})   # 6008 은 좌표 보정 노드(얼음 구역)
        self.assertEqual(d["player"]["points_spent_total"], 5)
        self.assertEqual(d["player"]["unspent_estimate"], 1)                       # 레벨 15 → 총 6, 5 사용

    def test_q1_warrior_other_class_tree(self):
        d = self.tool({"class": "WARRIOR"}, prof({6201: 2}))
        self.assertEqual([s["spec"] for s in d["specs"]], ["무기"])
        self.assertEqual({a["id"] for a in d["available"]}, {6203})               # 6202 는 윗줄 포인트 부족 → 2 사용이라 아직 5 미만
        n = self.nodes(d)
        self.assertEqual((n[6202]["st"], n[6201]["st"]), ("need_points", "maxed"))
        self.assertEqual(n[6203]["choice"], ["필살의 일격 A", "Mortal Strike Rank B"])   # 선택지: 한국어 없으면 영어 그대로

    # ---- 평가 2: 선행 관계 질문
    def test_q2_prerequisite_chain(self):
        full = {6001: 2, 6002: 5, 6003: 5, 6008: 3}                                # 윗줄 15 → 6004 가능
        d = self.tool({"class": "MAGE", "spec": "냉기"}, prof(full))
        n = self.nodes(d)
        self.assertEqual(n[6004]["st"], "open")
        self.assertEqual(n[6005]["st"], "need_prereq")                             # 얼음창을 먼저 올려야 한다
        self.assertEqual(n[6005]["pre"], ["얼음창"])
        a = {x["id"]: x for x in d["available"]}
        self.assertEqual(a[6004]["leads_to"], ["서리의 손가락"])                    # 추천 근거: 선행 관계상 열리는 노드
        d = self.tool({"class": "MAGE", "spec": "냉기"}, prof({**full, 6004: 1}))
        self.assertEqual(self.nodes(d)[6005]["st"], "open")

    # ---- 평가 3: 미구매 노드 질문(name). 설명과 상태가 붙고, 그 노드만 준다.
    def test_q3_unpurchased_node_by_name(self):
        d = self.tool({"class": "MAGE", "name": "얼음창"}, prof({6001: 2}))
        n = self.nodes(d)
        self.assertEqual(list(n), [6004])
        self.assertEqual((n[6004]["rank"], n[6004]["st"], n[6004]["need"]), (0, "need_points", 10))
        self.assertEqual((n[6004]["desc"], n[6004]["unlocks"]), ("얼음창 설명 7", ["서리의 손가락"]))   # $s1 풀림(spell_data)
        self.assertEqual(self.nodes(self.tool({"class": "MAGE", "name": "ice lance"}))[6004]["name"], "얼음창")   # 영어 이름

    # ---- 평가 4: 이름을 모르는 노드는 지어내지 않는다(DB 에 없는 프로필 노드, 이름 없는 노드).
    def test_q4_unknown_names_not_invented(self):
        d = self.tool({"class": "MAGE"}, prof({6001: 2, 999999: 1}))
        self.assertEqual(d["player"]["unknown_nodes"], [999999])
        self.assertNotIn("999999", json.dumps(self.nodes(d)))
        unnamed = self.nodes(d)[6009]                                              # 항목 없는 노드
        self.assertNotIn("name", unnamed)
        self.assertIn("그 이름의 특성이 없습니다", self.err({"class": "MAGE", "name": "없는특성"}))

    # ---- 평가 5: 프로필 상태별 안전한 응답(알 수 없음 ≠ 0랭크)
    def test_q5_profile_states(self):
        for state, kw in (("none", {}), ("missing", {"profile": prof({}, state="missing")}),
                          ("disabled", {"profile": prof({6001: 2}, extra={"disabled": True})}),
                          ("trimmed", {"profile": prof({6001: 2}, extra={"trimmed": True})}),
                          ("unreadable", {"raw": "{깨짐"})):
            d = self.tool({"class": "MAGE", "spec": "냉기"}, **kw)
            self.assertEqual(d["player"]["state"], state, state)
            self.assertNotIn("available", d)
            self.assertTrue(all("rank" not in n for n in self.nodes(d).values()), state)

    # ---- 평가 6: 직업 없이 spec/이름만: 한 직업이면 해석, 아니면 후보. 프로필 노드로 직업 추정.
    def test_q6_class_resolution(self):
        d = self.tool({"spec": "화염"})
        self.assertEqual((d["class"], [s["spec"] for s in d["specs"]]), ("MAGE", ["화염"]))
        d = self.tool({"name": "회피"})
        self.assertEqual(d["class"], "WARRIOR")
        d = self.tool({}, prof({6201: 1}))                                         # 프로필 노드만으로 직업 추정
        self.assertEqual(d["class"], "WARRIOR")
        self.assertIn("class", self.err({}))
        self.assertIn("전문화가 없습니다", self.err({"class": "MAGE", "spec": "없는전문화"}))

    def test_q7_server_class_wins_and_tree_alias(self):
        d = self.tool({"class": "MAGE", "tree": "무기"}, klass="WARRIOR")
        self.assertEqual((d["viewer_class"], d["specs"][0]["spec"]), ("WARRIOR", "무기"))

    # ---- 평가 8: 응답 크기와 비직업 트리
    def test_q8_size_and_layout(self):
        srv = LM.LocalServer(self.db)
        srv._begin({"class": "MAGE"})
        text = srv.local_talent({"class": "MAGE"})
        self.assertLessEqual(len(text.encode("utf-8")), LM.MAX_TEXT_BYTES)
        d = json.loads(text)
        self.assertNotIn("truncated", d)
        self.assertEqual({s["spec"] for s in d["specs"]}, {"냉기", "화염"})
        self.assertEqual([n["row"] for n in d["specs"][0]["nodes"]], sorted(n["row"] for n in d["specs"][0]["nodes"]))

    def test_tool_description_and_subprocess(self):
        t = {x["name"]: x for x in LM.TOOLS}["local_talent"]
        self.assertIn("local_ability 대신 이 도구를 먼저", t["description"])
        self.assertTrue({"spec", "tree", "name", "level", "class"} <= set(t["inputSchema"]["properties"]))
        import wask.claude_runner as CR
        self.assertIn("local_talent", CR.LOCAL_PROMPT)                      # 러너 프롬프트의 특성 질문 안내
        self.assertIn("mcp__wowlocal__local_talent", CR.LOCAL_TOOLS)
        p = self.dir / "sp.json"
        p.write_text(json.dumps(prof({6001: 2})), encoding="utf-8")
        msgs = [{"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                 "params": {"name": "local_talent", "arguments": {"class": "MAGE", "spec": "냉기"}}}]
        r = subprocess.run([sys.executable, "-X", "utf8", *SERVER, "--db", str(self.db), "--profile", str(p)],
                           input="".join(json.dumps(m) + "\n" for m in msgs).encode("utf-8"), capture_output=True, timeout=20, cwd=str(HERE))
        res = json.loads(r.stdout.decode("utf-8").splitlines()[0])["result"]
        self.assertFalse(res["isError"])
        self.assertEqual(json.loads(res["content"][0]["text"])["player"]["points_spent_total"], 2)

    def test_classic_fallback_without_trait_tables(self):
        db = self.dir / "classic.sqlite"
        shutil.copy(self.db, db)
        con = sqlite3.connect(db)
        con.execute("DELETE FROM talent_nodes")
        con.commit()
        con.close()
        srv = LM.LocalServer(db)
        a = {"class": "MAGE"}
        srv._begin(a)
        d = json.loads(srv.local_talent(a))
        srv.db._con.close()
        self.assertIn("trees", d)
        self.assertIn("Trait 특성 트리 표가 없어", d["note"])


if __name__ == "__main__":
    unittest.main()
