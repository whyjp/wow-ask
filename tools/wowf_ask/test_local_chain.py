"""wowlocal local_chain(위키 chain 블록 → chains/chain_steps, 프로필 진행 대조) 테스트. 네트워크 없음."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
DB_TOOLS = HERE.parent / "wowf_db"
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(DB_TOOLS))

import build as B  # noqa: E402
import curated as CU  # noqa: E402
import wask.local_mcp as LM  # noqa: E402
import test_build as TB  # noqa: E402
import test_curated as TC  # noqa: E402

SERVER = ["-m", "wask.local_mcp"]          # 자식은 모듈로 실행한다(작업 폴더가 코드 폴더이면 wask 를 찾는다)


def profile(done=(), log=()):
    return {"pid": "abcd1234", "created": 1, "updated": 1, "notes": [], "wants": [],
            "cats": {"quests_done": {"v": 1, "t": 1, "n": len(done), "received": 1, "data": list(done)},
                     "quests": {"v": 1, "t": 1, "n": len(log), "received": 1,
                                "data": [dict({"lv": 30, "done": 0, "zone": "", "obj": ""}, **q) for q in log]}}}


class TestLocalChain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="wowf_chain_"))
        cls.db = cls.dir / "local.sqlite"
        t = B.transform(dict(TB.RAW), log=lambda *a: None)
        B.write_sqlite(t, {"source": "QuestieDB", "source_sha": TB.SHA, "schema": 1}, cls.db)
        res = CU.apply(cls.db, TC.good_wiki(cls.dir / "wiki"), log=lambda *a: None)
        assert res["chain_steps"] == 10, res

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def chain(self, prof=None, faction="Alliance", args=None, raw=None):
        path = None
        if prof is not None or raw is not None:
            path = self.dir / "p.json"
            path.write_text(raw if raw is not None else json.dumps(prof, ensure_ascii=False), encoding="utf-8")
        srv = LM.LocalServer(self.db, faction, profile=path)
        a = {"name": "표본"} if args is None else args
        srv._begin(a)
        try:
            return json.loads(srv.local_chain(a))
        finally:
            if srv.db._con is not None:
                srv.db._con.close()

    def test_done_null_optional_in_log(self):
        """done, null(필수), null(선택), in_log, todo → 현재 단계는 로그의 4단계, 2단계는 implied."""
        d = self.chain(profile(done=[100], log=[{"id": 300, "title": "조각상 찾기"}]))
        a = d["factions"]["Alliance"]
        self.assertEqual(list(d["factions"]), ["Alliance"])
        self.assertEqual([s["progress"] for s in a["steps"]], ["done", "unknown", "unknown", "in_log", "todo"])
        self.assertTrue(a["steps"][1].get("implied_done"))
        self.assertNotIn("implied_done", a["steps"][2])                    # 선택 단계는 추정하지 않는다
        self.assertEqual(a["current_step"]["ordinal"], 4)
        self.assertEqual([s["ordinal"] for s in a["next_steps"]], [5])
        self.assertEqual((a["done_count"], a["implied_done_count"], a["total"], a["total_with_optional"]), (1, 1, 4, 5))
        self.assertEqual([(s["ordinal"], s["basis"]) for s in a["completed_in_order"]], [(1, "quest_id"), (2, "implied")])
        self.assertEqual(a["steps"][3]["status"], "conflict")
        self.assertEqual(a["steps"][0]["source"], TC.SOURCES[0]["url"])
        self.assertIn("community", d["status_legend"])

    def test_title_match_and_complete_flag(self):
        d = self.chain(profile(done=[100], log=[{"id": 777, "title": "Scramble", "done": 1}]))
        a = d["factions"]["Alliance"]
        self.assertEqual((a["steps"][1]["progress"], a["steps"][1]["progress_basis"]), ("in_log_complete", "title"))
        self.assertEqual(a["current_step"]["ordinal"], 2)
        nxt = a["next_steps"]
        self.assertEqual(nxt[0], {"ordinal": 3, "name_en": "Rekindle", "progress": "unknown", "status": "community",
                                  "optional": True})

    def test_fresh_and_complete(self):
        a = self.chain(profile())["factions"]["Alliance"]
        self.assertEqual(a["current_step"]["ordinal"], 1)
        self.assertEqual(a["done_count"], 0)
        a = self.chain(profile(done=[100, 300, 400]))["factions"]["Alliance"]
        self.assertTrue(a["chain_complete"])
        self.assertIsNone(a["current_step"])
        self.assertEqual(len(a["completed_in_order"]), 4)

    def test_no_or_bad_profile(self):
        d = self.chain()
        self.assertFalse(d["factions"]["Alliance"]["progress_available"])
        self.assertIn("프로필이 없어", d["progress_note"])
        d = self.chain(raw="{not json")
        self.assertFalse(d["factions"]["Alliance"]["progress_available"])
        self.assertIn("읽지 못해", d["progress_note"])
        self.assertNotIn("progress", d["factions"]["Alliance"]["steps"][0])

    def test_faction_server_wins_and_both(self):
        d = self.chain(profile(), faction="Alliance", args={"name": "표본", "faction": "Horde"})
        self.assertEqual(list(d["factions"]), ["Alliance"])
        d = self.chain(profile(), faction=None, args={"name": "표본", "faction": "Horde"})
        self.assertEqual(list(d["factions"]), ["Horde"])
        d = self.chain(profile(), faction=None, args={"name": "Sample Chain"})
        self.assertEqual(sorted(d["factions"]), ["Alliance", "Horde"])

    def test_list_and_step_name_lookup(self):
        d = self.chain(args={})
        self.assertEqual(d["chains"], [{"id": "test-chain", "name_ko": "표본 체인", "name_en": "Sample Chain",
                                        "updated": "2026-12-03", "steps": {"Alliance": 5}}])
        d = self.chain(args={"name": "조각상"})
        self.assertEqual(d["chain"]["id"], "test-chain")
        with self.assertRaises(LM.ToolError):
            self.chain(args={"name": "없는체인"})

    def test_no_personal_fields(self):
        prof = profile(done=[100], log=[{"id": 300, "title": "조각상 찾기"}])
        prof["cats"]["group"] = {"data": [{"key": "name", "value": "비밀캐릭터"}]}
        txt = json.dumps(self.chain(prof), ensure_ascii=False)
        self.assertNotIn("비밀캐릭터", txt)
        self.assertNotIn("abcd1234", txt)

    def test_subprocess_profile_arg(self):
        p = self.dir / "sp.json"
        p.write_text(json.dumps(profile(done=[100], log=[{"id": 300, "title": "조각상 찾기"}])), encoding="utf-8")
        msgs = [{"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {}},
                {"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                 "params": {"name": "local_chain", "arguments": {"name": "표본"}}}]
        r = subprocess.run([sys.executable, "-X", "utf8", *SERVER, "--db", str(self.db), "--faction", "Alliance",
                            "--profile", str(p)], input="".join(json.dumps(m) + "\n" for m in msgs).encode("utf-8"),
                           capture_output=True, timeout=30, cwd=str(HERE))
        out = {x["id"]: x for x in map(json.loads, r.stdout.decode("utf-8").splitlines())}
        self.assertIn("local_chain", {t["name"] for t in out[1]["result"]["tools"]})
        d = json.loads(out[2]["result"]["content"][0]["text"])
        self.assertEqual(d["factions"]["Alliance"]["current_step"]["ordinal"], 4)

    def test_missing_tables(self):
        db = self.dir / "plain.sqlite"
        t = B.transform(dict(TB.RAW), log=lambda *a: None)
        B.write_sqlite(t, {"source": "QuestieDB", "source_sha": TB.SHA, "schema": 1}, db)
        srv = LM.LocalServer(db, "Alliance")
        srv._begin({})
        with self.assertRaises(LM.ToolError):
            srv.local_chain({"name": "x"})


if __name__ == "__main__":
    unittest.main()
