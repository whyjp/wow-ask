"""계약 13(참조 토큰, NAMES, 아이콘 프록시) 테스트. 게임·claude·네트워크 없음."""
import http.client
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wask.dashboard_server as ds  # noqa: E402
import wask.service as sv  # noqa: E402
from test_service import BASE_Q, SID, QC, Env, LuaRuntime, lua_load, read_slot  # noqa: E402

WEBP = b"RIFF\x10\x00\x00\x00WEBPVP8 " + b"\x00" * 20
ICON = "/assets/forever/icons/135846-1a2b3c4d5e6f.webp"


class TokenSlotTest(unittest.TestCase):
    def setUp(self):
        self.e = Env()
        self.e.svc.names = sv.NamesKo(self.e.tmp / "names_ko.json")
        self.sub = self.e.svc.bus.subscribe()

    def tearDown(self):
        self.e.svc.bus.unsubscribe(self.sub)
        self.e.close()

    def q(self, n, slot, **kw):
        self.e.frame("Q", **{**BASE_Q, **kw}, qid=f"{QC}-{n:03d}", slot=str(slot))
        self.e.settle()

    def test_tokens_validated_and_refs_written(self):
        self.q(1, 1, quests="7777,24,0,디딤돌~8888,20,1,다른 퀘스트")
        txt = read_slot(self.e.store.root, 1)
        self.assertNotIn("99999999", txt)            # 지어낸 토큰은 지워짐
        self.assertIn("{s:116}, {i:2589}", txt)      # 확인된 토큰은 lines에 그대로
        self.assertIn("refs = {", txt)
        self.assertNotIn("ip =", txt)                # 게임용 refs에는 아이콘 경로 없음
        if LuaRuntime:
            got = lua_load(self.e.store.root / "WowfAskSlot001" / "Data.lua", "001")
            refs = got["refs"]
            self.assertEqual([(r["k"], r["id"]) for r in refs], [("s", 116), ("i", 2589), ("q", 7777)])
            self.assertEqual((refs[0]["n"], refs[0]["lv"], refs[0]["ic"], refs[0]["rk"]), ("Frostbolt", 4, 135846, 1))
            self.assertEqual(refs[2]["ko"], "디딤돌")   # 플레이어 퀘스트 로그 제목
            self.assertNotIn("ko", refs[0])
        d = self.e.svc.get_query("K7R4XQ-001")
        keys = {(x["k"], x["id"]) for x in d["entities"].values()}
        self.assertTrue({("s", 116), ("s", 120), ("i", 2589), ("q", 7777)} <= keys)  # report 토큰 포함
        self.assertTrue(all("ip" in x for x in d["entities"].values() if x["k"] == "s"))
        self.assertNotIn("424242", json.dumps(d["report"], ensure_ascii=False))

    def test_names_frame_and_cache_refill(self):
        self.q(1, 1)
        self.e.frame("NAMES", s116="서리 화살", i2589="리넨 천", x1="버림", s0="버림", q12="")
        self.e.settle()
        self.assertEqual(json.loads((self.e.tmp / "names_ko.json").read_text(encoding="utf-8")),
                         {"s:116": "서리 화살", "i:2589": "리넨 천"})
        self.q(2, 13)                    # 같은 구간 → 캐시 적중, ko는 최신 사전으로
        self.assertIn("cached = true", read_slot(self.e.store.root, 13))
        self.assertIn('ko = "서리 화살"', read_slot(self.e.store.root, 13))
        ents = {(x["k"], x["id"]): x for x in self.e.svc.get_query("K7R4XQ-002")["entities"].values()}
        self.assertEqual(ents[("i", 2589)]["ko"], "리넨 천")
        cache = (self.e.tmp / "cache.json").read_text(encoding="utf-8")
        self.assertIn('"refs"', cache)
        self.assertIn('"entities_used"', cache)
        logs = "\n".join(self.e.out) + json.dumps([d for k, d in self.sub.get_all(0.01) if k == "log"],
                                                  ensure_ascii=False)
        for leak in ("서리 화살", "리넨 천"):
            self.assertNotIn(leak, logs)
        self.assertIn("이름 사전 갱신 2/2개", logs)

    def test_history_detokenized(self):
        self.e.svc.names.update({"s:116": "서리 화살"})
        self.q(1, 1)                                  # 프리셋 턴
        self.e.frame("Q", **{**BASE_Q, "intent": "ask"}, text="후속", qid=f"{QC}-002", slot="13")
        self.e.settle()
        a = self.e.qs[-1]["history"][0]["a"]
        self.assertIn("서리 화살", a)                  # ko 우선
        self.assertIn("Linen Cloth", a)              # 없으면 영어 n
        self.assertNotIn("{", a)


class NamesTest(unittest.TestCase):
    def test_parse_and_cap(self):
        p = {f"s{i}": f"이름{i}" for i in range(1, 12)}
        p.update({"z5": "x", "s123456789": "너무 긴 ID", "q5": "가" * 50})
        out = sv.parse_names(p)
        self.assertEqual(len(out), 8)
        self.assertTrue(all(k.startswith("s:") for k in out))
        self.assertEqual(sv.parse_names({"q5": "가" * 50})["q:5"], "가" * 30)
        tmp = Path(tempfile.mkdtemp())
        try:
            n = sv.NamesKo(tmp / "names_ko.json", cap=3)
            n.update({"s:1": "a", "s:2": "b", "s:3": "c"})
            n.update({"s:4": "d", "s:1": "a2"})      # s:2 가 가장 오래됨 → 삭제
            data = json.loads((tmp / "names_ko.json").read_text(encoding="utf-8"))
            self.assertEqual(data, {"s:3": "c", "s:4": "d", "s:1": "a2"})
            self.assertEqual(sv.NamesKo(tmp / "names_ko.json").snapshot(), data)
            self.assertEqual(n.update({"s:4": "d"}), 0)
            self.assertFalse(list(tmp.glob("*.tmp")))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class IconProxyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wowf_icon_"))
        self.calls = []
        self.reply = WEBP

        def fetcher(url):
            self.calls.append(url)
            return self.reply

        class Svc:
            bus = sv.EventBus()
        self.srv = ds.start(Svc(), 0, static_dir=self.tmp / "none", icons_dir=self.tmp / "icons", fetcher=fetcher)

    def tearDown(self):
        ds.stop(self.srv)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def get(self, path):
        c = http.client.HTTPConnection("127.0.0.1", self.srv.port, timeout=5)
        c.request("GET", path, headers={"Host": f"127.0.0.1:{self.srv.port}"})
        r = c.getresponse()
        b = r.read()
        c.close()
        return r, b

    def test_fetch_cache_and_reject(self):
        r, b = self.get(f"/api/icon?p={ICON}")
        self.assertEqual((r.status, r.getheader("Content-Type"), b), (200, "image/webp", WEBP))
        self.assertEqual(self.calls, ["https://azeroth.wiki" + ICON])
        self.assertTrue((self.tmp / "icons" / "135846-1a2b3c4d5e6f.webp").is_file())
        self.assertEqual(r.getheader("Content-Security-Policy"), ds.CSP)
        r, b = self.get(f"/api/icon?p={ICON}")       # 캐시 적중: 네트워크 미사용
        self.assertEqual((r.status, len(self.calls)), (200, 1))
        for bad in ("/assets/forever/icons/../../etc/x.webp", "../secret", "https://evil.example/a.webp",
                    "/assets/forever/icons/1-zzzzzz.webp", "/assets/forever/icons/1-abcdef.png",
                    "%2Fassets%2Fforever%2Ficons%2F..%2Fx.webp", "", "/assets/forever/icons/1-abcdef.webp/x"):
            self.assertEqual(self.get(f"/api/icon?p={bad}")[0].status, 404, bad)
        self.assertEqual(len(self.calls), 1)          # 거부된 경로는 받지 않는다

    def test_bad_upstream(self):
        for reply in (None, b"<html>403</html>", b"RIFF" + b"\x00" * (ds.ICON_MAX_BYTES + 10)):
            self.reply = reply
            p = "/assets/forever/icons/1-abcdef12.webp"
            self.assertEqual(self.get(f"/api/icon?p={p}")[0].status, 404)
        self.assertFalse(list((self.tmp / "icons").glob("*")) if (self.tmp / "icons").exists() else [])

    def test_default_fetcher_ua(self):
        self.assertNotIn("python", ds.ICON_UA.lower())
        self.assertEqual(ds.ICON_TIMEOUT, 10)
        self.assertEqual(ds.ICON_MAX_BYTES, 1024 * 1024)


class EntitiesShapeTest(unittest.TestCase):
    """계약 16: 대시보드 entities 는 키 객체, NPC(g) 참조, 한도 상향, caps, m<map> 이름."""

    def setUp(self):
        self.e = Env()
        self.e.svc.ask_fn = sv.make_fake_ask(delay=0.0, long=True)
        self.e.svc._pass_events = True
        self.e.svc.names = sv.NamesKo(None)

    def tearDown(self):
        self.e.close()

    def q(self, n, slot, **kw):
        self.e.frame("Q", **{**BASE_Q, **kw}, qid=f"{QC}-{n:03d}", slot=str(slot))
        self.e.settle()

    def test_entities_is_keyed_object(self):
        """대시보드 화면은 entities 를 {"s:116": {...}} 객체로 읽는다(목록이면 아이콘과 이름을 못 찾는다)."""
        self.q(1, 1)
        ents = self.e.svc.get_query("K7R4XQ-001")["entities"]
        self.assertIsInstance(ents, dict)
        for k, v in ents.items():
            self.assertEqual(k, f"{v['k']}:{v['id']}")
        r, = [s for s in self.e.svc.list_queries(5)]
        self.assertNotIn("entities", r)  # 요약에는 상세 필드 없음
        self.assertEqual(json.loads(json.dumps(ents)), ents)  # JSON 그대로 직렬화

    def test_long_answer_npc_ref_and_zone_ko(self):
        self.e.frame("NAMES", m1429="엘윈 숲", s116="서리 화살")
        self.e.svc.poll_once()
        self.q(1, 1)
        txt = read_slot(self.e.store.root, 1)
        if LuaRuntime:
            got = lua_load(self.e.store.root / "WowfAskSlot001" / "Data.lua", "001")
            self.assertEqual(len(got["lines"]), 13)               # 3줄 한도 해제(최대 16)
            g = [r for r in got["refs"] if r["k"] == "g"][0]
            self.assertEqual((g["id"], g["map"], g["x"], g["y"], g["zone"]), (246, 1429, 34.5, 84.2, "Elwynn Forest"))
            self.assertNotIn("hp", g)
            self.assertLessEqual(len(got["refs"]), 16)
        self.assertIn("{g:246}", txt)
        self.assertIn("Made Up Spell", txt)                        # 해석 실패 이름은 글자만
        self.assertNotIn("hp =", txt)
        self.assertNotIn("zone_ko", txt)
        ents = self.e.svc.get_query("K7R4XQ-001")["entities"]
        self.assertEqual(ents["g:246"]["zone_ko"], "엘윈 숲")      # koKR + names m:1429
        self.assertEqual(ents["g:246"]["hp"], "/forever/quests/givers/auntie-bernice-stonefield")
        self.q(2, 13, locale="enUS", **{"class": "MAGE"})
        ents = self.e.svc.get_query("K7R4XQ-002")["entities"]
        self.assertNotIn("zone_ko", ents["g:246"])                 # enUS 에는 넣지 않음

    def test_slot_24kb_trim(self):
        from wask.slots import DATA_MAX_BYTES, fit_record, render_data
        rec = {"status": "ok", "qid": "q-1", "lines": ["가" * 700] * 16,
               "refs": [{"k": "s", "id": i, "n": "N" * 60} for i in range(16)]}
        small = fit_record(1, rec, limit=12000)
        self.assertLessEqual(len(render_data(1, small).encode()), 12000)
        self.assertNotIn("refs", small)                            # refs 먼저 줄인다
        self.assertLess(len(small["lines"]), 16)                   # 그다음 뒤쪽 lines
        self.assertEqual(small["lines"][0], rec["lines"][0])
        mid = fit_record(1, rec, limit=len(render_data(1, {**rec, "refs": rec["refs"][:4]}).encode()))
        self.assertEqual((len(mid["refs"]), len(mid["lines"])), (4, 16))
        self.assertEqual(fit_record(1, rec), rec) if len(render_data(1, rec).encode()) <= DATA_MAX_BYTES else None
        self.e.store.write(5, {**rec, "lines": ["가" * 700] * 16 * 2})
        self.assertLessEqual((self.e.store.root / "WowfAskSlot005" / "Data.lua").stat().st_size, DATA_MAX_BYTES)

    def test_hello_addon_build(self):
        """HELLO 의 bld(애드온 빌드 리비전, 7자 16진)가 /api/state 의 game.addon_build 로 보인다. 형식이 아니면 None."""
        self.e.frame("HELLO", build="71139", slots="64", caps="wp1;owm1;sq1;un1", bld="ea365fe")
        self.e.svc.poll_once()
        self.assertEqual(self.e.svc.state()["game"]["addon_build"], "ea365fe")
        self.e.frame("HELLO", build="71139", slots="64", caps="wp1", bld="<bad>")
        self.e.svc.poll_once()
        self.assertIsNone(self.e.svc.state()["game"]["addon_build"])

    def test_hello_caps_and_map_names(self):
        self.e.frame("HELLO", build="71139", slots="64", caps="wp1;owm1;sq0;un1")   # 값 안 ; 는 %3B
        self.e.svc.poll_once()
        self.assertEqual(self.e.svc.state()["game"]["caps"], {"wp": 1, "owm": 1, "sq": 0, "un": 1})
        with open(self.e.log_path, "ab") as f:                  # 이스케이프 안 된 형태도 수용
            f.write(f"x [N][Lua] WFA|1|Other123|1|HELLO|build=1;caps=wp0;owm1;sq1;un0\n".encode())
        self.e.svc.poll_once()
        self.assertEqual(self.e.svc.state()["game"]["caps"], {"wp": 0, "owm": 1, "sq": 1, "un": 0})
        self.assertTrue(any("caps wp0 owm1 sq1 un0" in x for x in self.e.out))
        self.assertEqual(sv.parse_names({"m1429": "붉은마루 산맥", "m0": "x", "mx": "y"}), {"m:1429": "붉은마루 산맥"})

if __name__ == "__main__":
    unittest.main()
