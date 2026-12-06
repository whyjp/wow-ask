"""계약 15(이름 토큰 → wowdb ID 확정) 테스트. 가짜 wowdb 클라이언트만 쓴다(네트워크 없음)."""
import json
import shutil
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wask.service as sv  # noqa: E402
import wask.wowdb as wd  # noqa: E402
from test_service import BASE_Q, SID, QC, Env, LuaRuntime, lua_load, read_slot  # noqa: E402


def ability(name, ranks, icon="/assets/forever/icons/135846-deb65f180e2e.webp"):
    return {"kind": "ability", "name": name, "data": {"name": name, "icon": icon,
                                                      "ranks": [{"spell": s, "level": lv, "rank": i + 1}
                                                                for i, (s, lv) in enumerate(ranks)]}}


DB = {
    ("ability", "Frostbolt"): ability("Frostbolt", [(116, 4), (205, 8), (837, 14), (7322, 20)]),
    ("ability", "Frostbolt Volley"): ability("Frostbolt Volley", [(8398, 40)]),
    ("ability", "Made Up Spell"): ability("Made Up Spell", [(9999, 10)]),
    ("item", "Linen Cloth"): {"kind": "item", "name": "Linen Cloth",
                              "data": {"id": 2589, "itemLevel": 5, "icon": "/assets/forever/icons/132889-3afada81e35e.webp"}},
    ("quest", "Stepping Stones"): {"kind": "quest", "name": "Stepping Stones",
                                   "data": [{"id": 79192, "level": 24, "minimumLevel": 14, "name": "Stepping Stones"}]},
    ("ability", "Vague Match Only"): None,
    ("giver", "Auntie Bernice Stonefield"): {
        "kind": "giver", "name": "Auntie Bernice Stonefield", "path": "/forever/quests/givers/auntie-bernice-stonefield",
        "data": {"id": 246, "name": "Auntie Bernice Stonefield",
                 "locations": [{"uiMapId": 1429, "coordinates": [34.53, 84.21], "zoneName": "Elwynn Forest"}]}},
}


class FakeClient:
    def __init__(self, db=DB, delay=0.0, fail=False, gate=None):
        self.db, self.delay, self.fail, self.gate = db, delay, fail, gate
        self.calls = []
        self.lock = threading.Lock()

    def call(self, tool, args):
        with self.lock:
            self.calls.append((tool, args.get("query") or args.get("path")))
        if self.gate is not None:
            self.gate.wait(5)
        if self.delay:
            time.sleep(self.delay)
        if self.fail:
            raise wd.WowdbError("URLError")
        if tool == "search":
            q, kind = args["query"].lower(), args["kind"]
            entries = [{"name": n, "kind": k, "path": f"/forever/{k}/{n}"} for (k, n) in self.db
                       if k == kind and q in n.lower() and self.db[(k, n)] is not None]
            if q == "vague":
                entries = [{"name": "Vague Match Only", "kind": kind, "path": "/x"}]
            return json.dumps({"entries": entries})
        _, k, n = args["path"].split("/", 3)[1:]
        return json.dumps(self.db[(k, n)])


class Clock:
    def __init__(self, t=1_000_000.0):
        self.t = t

    def __call__(self):
        return self.t


class ResolverTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wowdb_test_"))
        self.clock = Clock()
        self.client = FakeClient()
        self.cache = wd.EntityCache(self.tmp / "entities_cache.json", clock=self.clock)
        self.r = wd.Resolver(self.client, self.cache)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_exact_name_and_kinds(self):
        e = self.r.resolve("s", "frostbolt", 60)
        self.assertEqual((e["k"], e["id"], e["n"], e["lv"], e["rk"], e["ic"]), ("s", 7322, "Frostbolt", 20, 4, 135846))
        self.assertEqual(self.r.resolve("i", "Linen Cloth")["id"], 2589)
        q = self.r.resolve("q", "stepping stones")      # data 배열 형식
        self.assertEqual((q["id"], q["lv"], q["min"]), (79192, 24, 14))
        self.assertIsNone(self.r.resolve("s", "vague"))   # 정확히 같은 이름만
        self.assertIsNone(self.r.resolve("s", "Nothing Here"))
        self.assertIsNone(self.r.resolve("x", "Frostbolt"))

    def test_giver_kind_and_cache_fields(self):
        g = self.r.resolve("g", "auntie bernice stonefield")
        self.assertEqual((g["k"], g["id"], g["map"], g["x"], g["y"], g["zone"], g["hp"]),
                         ("g", 246, 1429, 34.5, 84.2, "Elwynn Forest", "/forever/quests/givers/auntie-bernice-stonefield"))
        self.assertEqual([a for t, a in self.client.calls if t == "search"], ["auntie bernice stonefield"])
        cached = json.loads((self.tmp / "entities_cache.json").read_text(encoding="utf-8"))["g:auntie bernice stonefield"]
        for f in ("map", "x", "y", "zone", "hp"):
            self.assertIn(f, cached["ents"][0])
        self.assertEqual(wd.KIND_MAP["g"], "giver")

    def test_rank_selection(self):
        self.assertEqual(self.r.resolve("s", "Frostbolt", 15)["id"], 837)   # 15 이하 최고 lv14
        self.assertEqual(self.r.resolve("s", "Frostbolt", 2)["id"], 116)    # 없으면 가장 낮은 랭크
        self.assertEqual(self.r.resolve("s", "Frostbolt", None)["id"], 116)
        self.assertEqual(wd.pick_rank([], 10), None)

    def test_cache_hit_ttl_and_persist(self):
        self.r.resolve("s", "Frostbolt", 10)
        n = len(self.client.calls)
        self.assertEqual(n, 2)                            # search + get_entity
        self.assertEqual(self.r.resolve("s", "FROSTBOLT", 30)["id"], 7322)  # 캐시(랭크는 레벨로 다시 선택)
        self.assertEqual(len(self.client.calls), n)
        c2 = wd.EntityCache(self.tmp / "entities_cache.json", clock=self.clock)
        self.assertTrue(c2.get("s", "frostbolt")[0])     # 파일에 영구 저장
        self.clock.t += 30 * 86400 + 1                    # 30일 TTL
        self.r.resolve("s", "Frostbolt", 10)
        self.assertEqual(len(self.client.calls), n + 2)
        self.assertFalse(list(self.tmp.glob("*.tmp")))

    def test_failure_cache_10min(self):
        self.client.fail = True
        self.assertIsNone(self.r.resolve("s", "Frostbolt"))
        self.client.fail = False
        self.assertIsNone(self.r.resolve("s", "Frostbolt"))   # 실패 캐시: 네트워크 안 씀
        self.assertEqual(len(self.client.calls), 1)
        self.clock.t += 601
        self.assertEqual(self.r.resolve("s", "Frostbolt", 5)["id"], 116)
        self.assertIsNone(self.r.resolve("s", "Nothing Here"))  # 못 찾음도 실패 캐시
        n = len(self.client.calls)
        self.r.resolve("s", "Nothing Here")
        self.assertEqual(len(self.client.calls), n)

    def test_cap(self):
        c = wd.EntityCache(self.tmp / "c.json", cap=3, clock=self.clock)
        for i in range(5):
            c.put("s", f"n{i}", [{"k": "s", "id": i}])
        self.assertEqual(list(json.loads((self.tmp / "c.json").read_text(encoding="utf-8"))), ["s:n2", "s:n3", "s:n4"])

    def test_parallel_and_budget(self):
        names = [("s", "Frostbolt"), ("i", "Linen Cloth"), ("q", "Stepping Stones"), ("s", "Made Up Spell"),
                 ("s", "Frostbolt Volley"), ("s", "Nothing Here")]
        r = wd.Resolver(FakeClient(delay=0.2), wd.EntityCache(None))
        t0 = time.monotonic()
        out = r.resolve_many(names, level=20)
        self.assertLess(time.monotonic() - t0, 1.2)      # 순차면 6×(0.2~0.4)초
        self.assertEqual(out[("s", "frostbolt")]["id"], 7322)
        self.assertIsNone(out[("s", "nothing here")])
        self.assertEqual(len(out), 6)
        # 12초 한도: 시간 주입(시계를 13초 앞으로) → 끝나지 않은 이름은 결과에서 빠짐(호출자 폴백)
        gate = threading.Event()
        slow = wd.Resolver(FakeClient(gate=gate), wd.EntityCache(None))
        clk = Clock(0.0)
        threading.Timer(0.15, lambda: setattr(clk, "t", 13.0)).start()
        t0 = time.monotonic()
        out = slow.resolve_many(names, budget=12.0, clock=clk, tick=0.02)
        gate.set()
        self.assertEqual(out, {})
        self.assertLess(time.monotonic() - t0, 1.0)


class ServiceResolveTest(unittest.TestCase):
    def make(self, client):
        e = Env()
        e.svc.resolver = wd.Resolver(client, wd.EntityCache(None))
        e.svc.names = sv.NamesKo(None)
        sub = e.svc.bus.subscribe()
        return e, sub

    def test_resolved_name_token_and_logs(self):
        e, sub = self.make(FakeClient())
        try:
            e.frame("Q", **BASE_Q, qid=f"{QC}-001", slot="1")
            e.settle()
            d = e.svc.get_query("K7R4XQ-001")
            rep = json.dumps(d["report"], ensure_ascii=False)
            self.assertIn("{s:9999}", rep)                # 이름 → wowdb 로 ID 확정
            self.assertIn("{s:120}", rep)                 # 수집된 엔티티 이름(Cone of Cold)
            self.assertIn("{i:2589}", rep)                # 대소문자 무시(linen cloth)
            self.assertTrue(any(x["id"] == 9999 for x in d["entities"].values()))
            logs = "\n".join(e.out) + json.dumps([x for k, x in sub.get_all(0.01) if k == "log"], ensure_ascii=False)
            self.assertIn("이름 확정 1/1건", logs)
            for leak in ("Made Up Spell", "Cone of Cold", "Frostbolt"):
                self.assertNotIn(leak, logs)
            searched = [a for t, a in e.svc.resolver.client.calls if t == "search"]
            self.assertEqual(searched, ["Made Up Spell"])  # 이미 아는 이름은 조회하지 않음
        finally:
            e.close()

    def test_unresolved_fallback_text(self):
        e, sub = self.make(FakeClient(fail=True))
        try:
            res = {"ok": True, "lines": ["26레벨 신규 기술: {s:Unknown Thing}, {s:116}"], "conf": "mid",
                   "report": {"headline": "{q:Nope Quest} 진행", "sections": []}, "entities": {}}
            out = e.svc._finalize(res, {**BASE_Q, "level": 26, "meta": {}}, None)
            self.assertEqual(out["lines"], ["26레벨 신규 기술: Unknown Thing,"])  # 이름 글자 보존, 미확인 숫자 제거
            self.assertEqual(out["report"]["headline"], "Nope Quest 진행")
            self.assertEqual(out["refs"], [])
        finally:
            e.close()

    def test_locale_rule(self):
        e, sub = self.make(FakeClient())
        try:
            e.svc.names.update({"s:116": "서리 화살", "i:2589": "리넨 천"})
            e.frame("Q", **{**BASE_Q, "locale": "enUS"}, quests="7777,24,0,Stepping Stones", qid=f"{QC}-001", slot="1")
            e.settle()
            txt = read_slot(e.store.root, 1)
            self.assertIn("refs = {", txt)
            self.assertNotIn("ko =", txt)                 # enUS: ko 없음
            self.assertTrue(all("ko" not in x for x in e.svc.get_query("K7R4XQ-001")["entities"].values()))
            e.frame("Q", **BASE_Q, quests="7777,24,0,디딤돌", qid=f"{QC}-002", slot="13")  # koKR (캐시 적중)
            e.settle()
            txt = read_slot(e.store.root, 13)
            self.assertIn("cached = true", txt)
            self.assertIn('ko = "서리 화살"', txt)
            self.assertIn('ko = "디딤돌"', txt)
            if LuaRuntime:
                refs = lua_load(e.store.root / "WowfAskSlot013" / "Data.lua", "013")["refs"]
                self.assertEqual(refs[0]["ko"], "서리 화살")
            e.frame("Q", **{**BASE_Q, "locale": "enUS", "level": "13"}, qid=f"{QC}-003", slot="25")  # enUS 캐시 적중
            e.settle()
            self.assertNotIn("ko =", read_slot(e.store.root, 25))
        finally:
            e.close()


if __name__ == "__main__":
    unittest.main()
