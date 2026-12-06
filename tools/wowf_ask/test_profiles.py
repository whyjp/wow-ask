import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wask.profiles as pf  # noqa: E402

PID = "3fa9c2d1"


class Clock:
    def __init__(self, t=1_000_000.0):
        self.t = t

    def __call__(self):
        return self.t


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="wowf_prof_"))
        self.clock = Clock()
        self.st = pf.ProfileStore(self.dir, now=self.clock)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def send(self, cat, data, v=1, t=100, pid=PID):
        """레코드 경계에서 2800자 조각으로 나눠 보낸다(애드온과 같은 방식)."""
        chunks, cur = [], ""
        for r in data.split("~"):
            cand = r if not cur else cur + "~" + r
            if len(cand) > 2800 and cur:
                chunks.append(cur)
                cur = r
            else:
                cur = cand
        chunks.append(cur)
        res = None
        for i, c in enumerate(chunks, 1):
            res = self.st.apply_part(pid, cat, v, t, i, len(chunks), c)
        return res


class TestCatalog(unittest.TestCase):
    def test_categories(self):
        tier1 = [k for k, v in pf.CATEGORIES.items() if v["tier"] == 1]
        self.assertEqual(len(tier1), 12)
        self.assertEqual(pf.CATEGORIES["quest_pois"], {"tier": 1, "fields": ["questID", "mapID", "x", "y", "text", "src"],
                                                       "max": 100, "ttl": 600, "label": "퀘스트 위치"})
        for k in ("bags", "money", "currency", "recipes", "instances", "mounts", "pets", "achievements",
                  "explored", "bind"):
            self.assertEqual(pf.CATEGORIES[k]["tier"], 2)
        self.assertEqual(pf.CATEGORIES["quests"]["fields"], ["id", "lv", "done", "zone", "title", "obj"])
        self.assertEqual(pf.CATEGORIES["taxi"]["fields"], ["nodeID", "name", "map"])
        self.assertEqual(pf.CATEGORIES["skills"]["fields"], ["name", "rank", "max", "kind"])
        self.assertEqual(pf.CATEGORIES["quests"]["ttl"], 600)
        self.assertEqual(pf.CATEGORIES["skills"]["ttl"], 1800)
        self.assertIsNone(pf.CATEGORIES["taxi"]["ttl"])
        for v in pf.CATEGORIES.values():
            self.assertTrue(set(v) >= {"tier", "fields", "max", "ttl", "label"})


class TestAssembly(Base):
    def test_out_of_order_and_duplicates(self):
        st = self.st
        self.assertIsNone(st.apply_part(PID, "quests", 3, 100, 3, 3, "3,1,0,z,c,o"))
        self.assertIsNone(st.apply_part(PID, "quests", 3, 100, 1, 3, "1,1,0,z,a,o"))
        self.assertIsNone(st.apply_part(PID, "quests", 3, 100, 1, 3, "1,1,0,z,a,o"))   # 중복
        r = st.apply_part(PID, "quests", 3, 100, 2, 3, "2,1,1,z,b,o")
        self.assertEqual(r, {"cat": "quests", "n": 3, "v": 3})
        self.assertEqual([x["id"] for x in st.get_category(PID, "quests")["data"]], [1, 2, 3])

    def test_lower_version_dropped_and_newer_replaces(self):
        st = self.st
        st.apply_part(PID, "quests", 5, 100, 1, 2, "1")
        self.assertIsNone(st.apply_part(PID, "quests", 4, 100, 2, 2, "2"))   # 낮은 v 폐기
        st.apply_part(PID, "quests", 6, 100, 1, 2, "10")                     # 새 v: 이전 모음 폐기
        self.assertIsNone(st.apply_part(PID, "quests", 5, 100, 2, 2, "2"))
        r = st.apply_part(PID, "quests", 6, 100, 2, 2, "11")
        self.assertEqual(r["n"], 2)
        self.assertEqual([x["id"] for x in st.get_category(PID, "quests")["data"]], [10, 11])

    def test_incomplete_and_ttl(self):
        st = self.st
        self.assertIsNone(st.apply_part(PID, "taxi", 1, 100, 1, 2, "1,a,1"))
        self.assertFalse((self.dir / f"{PID}.json").exists())
        self.clock.t += pf.PART_TTL + 1
        self.assertIsNone(st.apply_part(PID, "taxi", 1, 100, 2, 2, "2,b,1"))   # 이전 조각 만료 → 다시 미완
        self.assertEqual(st.get_category(PID, "taxi")["n"], 0)

    def test_invalid_inputs(self):
        st = self.st
        self.assertIsNone(st.apply_part(PID, "nope", 1, 1, 1, 1, "x"))
        self.assertIsNone(st.apply_part("../../x", "quests", 1, 1, 1, 1, "1"))
        self.assertIsNone(st.apply_part(PID, "quests", "a", 1, 1, 1, "1"))
        self.assertIsNone(st.apply_part(PID, "quests", 1, 1, 2, 1, "1"))
        self.assertIsNone(st.apply_part(PID, "quests", 1, 1, 1, 41, "1"))
        self.assertIsNone(st.apply_part(PID, "quests", 1, 1, 1, 1, "x" * (pf.MAX_PART_CHARS + 1)))
        self.assertEqual(list(self.dir.iterdir()), [])

    def test_new_transmission_resets_buffer(self):
        st = self.st
        st.apply_part(PID, "taxi", 2, 100, 1, 2, "1,old,1")
        self.assertIsNone(st.apply_part(PID, "taxi", 2, 200, 2, 2, "2,new,1"))   # 같은 v, 다른 전송(t)
        r = st.apply_part(PID, "taxi", 2, 200, 1, 2, "3,new,1")
        self.assertEqual(r["n"], 2)
        self.assertEqual([x["nodeID"] for x in st.get_category(PID, "taxi")["data"]], [3, 2])

    def test_older_snapshot_ignored_but_reset_accepted(self):
        self.send("quests", "1", v=5, t=200)
        self.assertIsNone(self.send("quests", "2", v=4, t=150))           # 늦게 온 옛 스냅숏
        self.assertEqual(self.st.get_category(PID, "quests")["data"][0]["id"], 1)
        self.assertIsNotNone(self.send("quests", "3", v=0, t=300))        # 애드온 DB 초기화(v 리셋, 더 새 t)
        self.assertEqual(self.st.get_category(PID, "quests")["data"][0]["id"], 3)


class TestParsing(Base):
    def test_quests_fields_and_bad_records(self):
        self.send("quests", "101,12,1,엘윈 숲,멀록 소탕,처치 3/8~abc,1,0,z,t,o~102,,,,,~~103,5,0,z,t,o,extra")
        d = self.st.get_category(PID, "quests")["data"]
        self.assertEqual(d[0], {"id": 101, "lv": 12, "done": 1, "zone": "엘윈 숲", "title": "멀록 소탕", "obj": "처치 3/8"})
        self.assertEqual([x["id"] for x in d], [101, 102, 103])               # abc 버림, 빈 선택 필드=0, 초과 필드 무시
        self.assertEqual(d[1]["lv"], 0)

    def test_record_cap(self):
        r = self.send("equipment", "~".join(f"{i},{100 + i},," for i in range(1, 25)))
        self.assertEqual(r["n"], pf.CATEGORIES["equipment"]["max"])
        r = self.send("spells", "~".join(str(i) for i in range(1, 3500)))
        self.assertEqual(r["n"], 3000)

    def test_addon_wire_formats(self):
        self.send("talents", "t,무기,3~n,1001,2~n,1002,1~bad,1,1")
        c = self.st.get_category(PID, "talents")
        self.assertEqual(c["meta"], {"tree": "무기", "unused": 3})
        self.assertEqual(c["data"], [{"nodeID": 1001, "rank": 2}, {"nodeID": 1002, "rank": 1}])
        self.send("equipment", "1,2589,15,401 402~5,3000,,~ilvl,57,,")
        c = self.st.get_category(PID, "equipment")
        self.assertEqual(c["meta"], {"ilvl": 57})
        self.assertEqual(c["data"][0], {"slot": 1, "itemID": 2589, "ench": 15, "gem1": 401, "gem2": 402, "gem3": 0, "gem4": 0})
        self.assertEqual(c["data"][1]["ench"], 0)
        self.send("stats", "str,31~agi,58~hpmax,520")
        self.assertEqual(self.st.get_category(PID, "stats")["data"][2], {"name": "hpmax", "value": 520})
        self.send("group", "n,3~raid,0~class,WARRIOR")
        self.assertEqual(self.st.get_category(PID, "group")["data"][2], {"key": "class", "value": "WARRIOR"})
        self.send("buffs", "1243,b~768,d")
        self.assertEqual(self.st.get_category(PID, "buffs")["data"][1], {"id": 768, "kind": "d"})
        self.send("taxi", "0,호수마을,1433~2,스톰윈드,1453")
        self.assertEqual(self.st.get_category(PID, "taxi")["n"], 2)
        self.send("currency", "1,20,명예")
        self.assertEqual(self.st.get_category(PID, "currency")["data"][0], {"id": 1, "quantity": 20, "name": "명예"})
        self.send("pets", "12,4")
        self.assertEqual(self.st.get_category(PID, "pets")["data"][0], {"total": 12, "owned": 4})
        self.send("money", "123456")
        self.assertEqual(self.st.get_category(PID, "money")["data"][0], {"copper": 123456})

    def test_quest_pois(self):
        r = self.send("quest_pois", "101,1429,45.55,62.1,멀록 야영지 근처~102,1429,0,100,~x,1,1,1,a~103,,5,5,a"
                                    "~104,1,101,5,a~105,1,-1,5,a~106,1,abc,5,a~107,1453,50,50," + "가" * 300)
        self.assertEqual(r["n"], 3)
        d = self.st.get_category(PID, "quest_pois")["data"]
        self.assertEqual(d[0], {"questID": 101, "mapID": 1429, "x": 45.5, "y": 62.1, "text": "멀록 야영지 근처"})
        self.assertEqual(d[1]["text"], "")
        self.assertEqual(len(d[2]["text"]), 120)
        self.assertEqual([x["questID"] for x in self.st.get_category(PID, "quest_pois", contains="107")["data"]], [107])
        self.assertEqual(self.st.index_strings(PID), ["quest_pois 3건(방금)"])
        self.assertEqual(self.st.summary(PID)["cats"]["quest_pois"]["label"], "퀘스트 위치")
        self.clock.t += 601
        self.assertEqual(self.st.summary(PID)["cats"]["quest_pois"]["status"], "stale")

    def test_quest_pois_src(self):
        r = self.send("quest_pois", "101,1429,30,62,근처,wp~102,1429,45.5,10,,wpm~103,1,5,5,,poi"
                                    "~104,1,5,5,,evil~105,1,5,5,~106,1,101,5,,wp")
        self.assertEqual(r["n"], 5)
        d = self.st.get_category(PID, "quest_pois")["data"]
        self.assertEqual(d[0], {"questID": 101, "mapID": 1429, "x": 30.0, "y": 62.0, "text": "근처", "src": "wp"})
        self.assertEqual([x.get("src") for x in d], ["wp", "wpm", "poi", None, None])
        self.assertNotIn("src", d[3])                                         # 열거형 밖 → 생략, 레코드 유지
        self.assertEqual(self.st.index_strings(PID), ["quest_pois 5건(방금, wp1 wpm1 poi1)"])
        self.assertEqual(self.st.summary(PID)["cats"]["quest_pois"]["src"], {"wp": 1, "wpm": 1, "poi": 1})
        self.send("quests", "1")
        self.assertNotIn("src", self.st.summary(PID)["cats"]["quests"])

    def test_control_chars_removed(self):
        self.send("skills", "재봉\x01술,75,150,prof")
        self.assertEqual(self.st.get_category(PID, "skills")["data"][0]["name"], "재봉 술")

    def test_quests_done_roundtrip(self):
        self.assertEqual(pf.expand_ranges("100-103~150~bad~5-3"), [100, 101, 102, 103, 150])
        self.assertEqual(pf.compress_ranges([100, 101, 102, 103, 150]), "100-103~150")
        ids = sorted(set(range(1, 200, 3)) | set(range(500, 900)))
        text = pf.compress_ranges(ids)
        self.assertEqual(pf.expand_ranges(text), ids)
        self.assertEqual(len(pf.expand_ranges("1-100000")), 6000)
        self.st.apply_part(PID, "quests_done", 1, 1, 1, 2, "100-103")
        r = self.st.apply_part(PID, "quests_done", 1, 1, 2, 2, "150~104")
        self.assertEqual(r["n"], 6)
        c = self.st.get_category(PID, "quests_done")
        self.assertEqual(c["data"], [{"ranges": "100-104~150"}])
        c = self.st.get_category(PID, "quests_done", contains="101, 149")
        self.assertEqual(c["data"], [{"id": 101, "done": True}, {"id": 149, "done": False}])

    def test_contains_and_limit(self):
        self.send("quests", "~".join(f"{i},1,0,엘윈 숲,Murloc {i},o" for i in range(1, 80)) + "~200,1,0,그늘숲,늑대,o")
        c = self.st.get_category(PID, "quests", contains="MURLOC", limit=5)
        self.assertEqual((c["n"], c["matched"], len(c["data"])), (80, 79, 5))
        c = self.st.get_category(PID, "quests", contains="그늘")
        self.assertEqual([x["id"] for x in c["data"]], [200])
        self.assertEqual(self.st.get_category(PID, "quests")["status"], "fresh")
        with self.assertRaises(ValueError):
            self.st.get_category(PID, "nope")


class TestWant(Base):
    SV = {"quests": 1, "taxi": 1, "skills": 1, "spells": 1, "talents": 1, "equipment": 1, "stats": 1,
          "reputation": 1, "group": 1, "buffs": 1, "quests_done": 1}

    def fill_all(self, v=1):
        for cat in self.SV:
            self.send(cat, "", v=v)

    def test_never_stored_first_then_cooldown(self):
        w = self.st.stale_categories(PID, self.SV)
        self.assertEqual(w, ["quests", "quests_done", "taxi", "skills"])
        self.st.mark_wanted(PID, w)
        self.assertEqual(self.st.stale_categories(PID, self.SV), ["spells", "talents", "equipment", "stats"])
        self.assertEqual(self.st.stale_categories(PID, self.SV, limit=0), [])

    def test_version_ttl_and_agent_priority(self):
        self.fill_all()
        self.assertEqual(self.st.stale_categories(PID, self.SV), [])
        self.clock.t += 601                                 # quests, equipment, stats TTL 경과
        self.assertEqual(self.st.stale_categories(PID, self.SV), ["quests", "equipment", "stats"])
        sv = dict(self.SV, reputation=2)                    # 버전 뒤처짐이 TTL 보다 앞
        self.assertEqual(self.st.stale_categories(PID, sv), ["reputation", "quests", "equipment", "stats"])
        self.st.add_wants(PID, ["taxi", "nope"])            # 에이전트 요청이 최우선
        self.assertEqual(self.st.stale_categories(PID, sv), ["taxi", "reputation", "quests", "equipment"])
        self.st.mark_wanted(PID, ["taxi", "reputation"])
        self.assertEqual(self.st.pop_wants(PID), [])        # mark_wanted 가 대기열에서 뺌
        self.assertEqual(self.st.stale_categories(PID, sv), ["quests", "equipment", "stats"])
        self.clock.t += 31
        self.assertIn("reputation", self.st.stale_categories(PID, sv))

    def test_disabled_excluded_and_backoff(self):
        self.fill_all()
        self.assertTrue(self.st.mark_off(PID, "quests"))
        self.st.add_wants(PID, ["quests"])
        self.clock.t += 601
        sv_off = {k: x for k, x in self.SV.items() if k != "quests"}     # sv 에는 켜진 카테고리만
        self.assertNotIn("quests", self.st.stale_categories(PID, sv_off))
        self.assertIn("quests", self.st.stale_categories(PID, self.SV))  # sv 에 다시 나오면 다시 켜진 것
        self.assertEqual(self.st.summary(PID)["cats"]["quests"]["status"], "off")
        self.assertIn("quests 꺼짐", self.st.index_strings(PID))
        # 응답 없는 반복 요청은 간격이 늘어난다
        self.st.mark_wanted(PID, ["equipment"])
        self.clock.t += 31
        self.st.mark_wanted(PID, ["equipment"])
        self.clock.t += 31
        self.assertNotIn("equipment", self.st.stale_categories(PID, self.SV))
        self.clock.t += 30
        self.assertIn("equipment", self.st.stale_categories(PID, self.SV))
        self.send("equipment", "1,2,,", v=2)                # 응답이 오면 초기화
        self.st.mark_wanted(PID, ["equipment"])
        self.clock.t += 601
        self.assertIn("equipment", self.st.stale_categories(PID, self.SV))

    def test_quest_pois_only_agent_or_ttl_and_min_gap(self):
        sv = dict(self.SV, quest_pois=1)
        self.fill_all()
        self.assertNotIn("quest_pois", self.st.stale_categories(PID, sv))      # 저장된 적 없어도 자동 요청 안 함
        self.st.add_wants(PID, ["quest_pois"])
        self.assertEqual(self.st.stale_categories(PID, sv)[0], "quest_pois")    # 에이전트 요청은 받음
        self.st.mark_wanted(PID, ["quest_pois"])
        self.st.add_wants(PID, ["quest_pois"])
        self.clock.t += 31
        self.assertNotIn("quest_pois", self.st.stale_categories(PID, sv))      # 최소 60초
        self.clock.t += 30
        self.assertIn("quest_pois", self.st.stale_categories(PID, sv))
        self.st.pop_wants(PID)
        self.send("quest_pois", "101,1429,45.5,62.1,", v=1)
        self.assertNotIn("quest_pois", self.st.stale_categories(PID, dict(sv, quest_pois=7)))   # sv 증가만으로는 안 함
        self.clock.t += 601
        self.assertIn("quest_pois", self.st.stale_categories(PID, dict(sv, quest_pois=7), limit=20))   # TTL 경과

    def test_pop_wants(self):
        self.assertEqual(self.st.add_wants(PID, ["taxi", "bags", "taxi"]), ["taxi", "bags"])
        self.assertEqual(self.st.pop_wants(PID), ["taxi", "bags"])
        self.assertEqual(self.st.pop_wants(PID), [])


class TestNotesIndexSummary(Base):
    def test_notes(self):
        st = self.st
        self.assertTrue(st.add_note(PID, "  사냥꾼 펫은\n늑대를 선호  "))
        self.assertEqual(st.notes(PID)[0]["text"], "사냥꾼 펫은 늑대를 선호")
        self.assertFalse(st.add_note(PID, "사냥꾼  펫은 늑대를 선호"))     # 정규화 중복
        self.assertFalse(st.add_note(PID, "\x00\x01 "))
        self.assertTrue(st.add_note(PID, "가" * 500))
        self.assertEqual(len(st.notes(PID)[1]["text"]), 200)
        for i in range(60):
            st.add_note(PID, f"메모 {i}")
        self.assertEqual(len(st.notes(PID)), pf.MAX_NOTES)
        self.assertTrue(st.forget_note(PID, 0))
        self.assertFalse(st.forget_note(PID, 99))
        self.assertEqual(len(st.notes(PID)), pf.MAX_NOTES - 1)

    def test_index_strings(self):
        self.assertEqual(self.st.index_strings(PID), [])
        self.send("quests", "~".join(str(i) for i in range(1, 16)))
        self.assertEqual(self.st.index_strings(PID), ["quests 15건(방금)"])
        self.clock.t += 120
        self.send("taxi", "1,a,1")
        self.clock.t += 3600
        self.assertEqual(self.st.index_strings(PID), ["quests 15건(1시간 전)", "taxi 1건(1시간 전)"])
        self.clock.t += 86400 * 2
        self.assertEqual(self.st.index_strings(PID)[0], "quests 15건(2일 전)")
        self.assertEqual(pf.ago_ko(125), "2분 전")

    def test_summary_and_list(self):
        self.assertIsNone(self.st.summary(PID))
        self.send("quests", "1~2", v=4, t=99)
        self.st.add_note(PID, "메모")
        self.st.add_wants(PID, ["taxi"])
        s = self.st.summary(PID)
        self.assertEqual(s["pid4"], "3fa9")
        self.assertEqual(s["cats"]["quests"], {"v": 4, "t": 99, "n": 2, "received": int(self.clock.t),
                                               "status": "fresh", "label": "진행 중 퀘스트", "has_old": False})
        self.assertNotIn("data", s["cats"]["quests"])
        self.assertEqual(s["wants"], ["taxi"])
        self.assertEqual(s["notes"][0]["text"], "메모")
        self.clock.t += 601
        self.assertEqual(self.st.summary(PID)["cats"]["quests"]["status"], "stale")
        self.send("taxi", "1", pid="00000001")
        (self.dir / "junk.json").write_text("{}", encoding="utf-8")
        lst = self.st.list_profiles()
        self.assertEqual([x["pid"] for x in lst], ["00000001", PID])
        self.assertEqual(lst[1], {"pid": PID, "pid4": "3fa9", "updated": s["updated"], "cats": 1})

    def test_forget(self):
        self.send("quests", "1")
        self.send("quests", "1", pid="00000001")
        pf.add_wants_file(self.dir / f"{PID}.wants.json", ["taxi"])
        self.assertEqual(self.st.forget(PID), 1)
        self.assertFalse((self.dir / f"{PID}.wants.json").exists())
        self.assertEqual(self.st.forget(None), 1)
        self.assertEqual(self.st.list_profiles(), [])


class TestSafety(Base):
    def test_pid_validation(self):
        for bad in ("../../etc", "3fa9c2d", "3fa9c2d1x", "zzzzzzzz", "3fa9/c2d", "", None, 12345678):
            self.assertIsNone(pf.valid_pid(bad))
            with self.assertRaises(ValueError):
                self.st.notes(bad)
            with self.assertRaises(ValueError):
                self.st.add_note(bad, "x")
            self.assertFalse(self.st.mark_off(bad, "quests"))
        self.assertEqual(pf.valid_pid("3FA9C2D1"), PID)
        self.assertEqual(list(self.dir.iterdir()), [])

    def test_size_cap(self):
        rec = lambda i: f"{i},1,0,{'z' * 70},{'t' * 110},{'o' * 110}"    # noqa: E731
        # 큰 카테고리 여러 개를 채운 뒤 상한을 낮춰 초과시킨다
        self.assertEqual(self.send("spells", "~".join(str(100000 + i) for i in range(3000)))["n"], 3000)
        self.send("quests", "~".join(rec(i) for i in range(100)))
        self.send("recipes", "~".join(str(100000 + i) for i in range(3000)))
        old = pf.MAX_PROFILE_BYTES
        pf.MAX_PROFILE_BYTES = 40_000
        try:
            self.st.add_note(PID, "작은 쓰기")
        finally:
            pf.MAX_PROFILE_BYTES = old
        size = (self.dir / f"{PID}.json").stat().st_size
        self.assertLessEqual(size, 40_000)
        prof = json.loads((self.dir / f"{PID}.json").read_text(encoding="utf-8"))
        self.assertTrue(prof["cats"]["spells"].get("trimmed") or prof["cats"]["recipes"].get("trimmed"))
        self.assertEqual(prof["cats"]["spells"]["data"][0]["id"], 100000)     # 뒤쪽부터 잘림
        self.assertEqual(prof["notes"][0]["text"], "작은 쓰기")

    def test_real_cap_value(self):
        self.assertEqual(pf.MAX_PROFILE_BYTES, 2 * 1024 * 1024)

    def test_merge_write_keeps_other_keys(self):
        self.send("quests", "1,1,0,z,t,o")
        f = pf.ProfileFile(self.dir / f"{PID}.json")
        self.assertEqual(f.add_note_status("메모"), "ok")
        f.add_wants(["taxi"])
        self.send("taxi", "2,a,1")                               # 서비스 쓰기가 notes/wants 를 지우지 않음
        prof = json.loads((self.dir / f"{PID}.json").read_text(encoding="utf-8"))
        self.assertEqual(prof["notes"][0]["text"], "메모")
        self.assertEqual(prof["wants"], ["taxi"])
        self.assertEqual(set(prof["cats"]), {"quests", "taxi"})
        self.assertFalse([p for p in self.dir.iterdir() if p.name.endswith(".tmp")])

    def test_unreadable_profile_not_overwritten(self):
        p = self.dir / f"{PID}.json"
        p.write_text("{깨진", encoding="utf-8")
        with self.assertRaises(pf.ProfileUnreadable):
            self.st.add_note(PID, "x")
        self.assertEqual(p.read_text(encoding="utf-8"), "{깨진")
        self.assertEqual(self.st.index_strings(PID), [])

    def test_wants_file(self):
        w = self.dir / f"{PID}.wants.json"
        self.assertEqual(pf.take_wants_file(w), [])
        pf.add_wants_file(w, ["quests", "nope"])
        pf.add_wants_file(w, ["taxi", "quests"])
        d = json.loads(w.read_text(encoding="utf-8"))
        self.assertEqual(d["wants"], ["quests", "taxi"])
        self.assertIsInstance(d["t"], int)
        self.assertEqual(pf.take_wants_file(w), ["quests", "taxi"])
        self.assertEqual(pf.take_wants_file(w), [])


if __name__ == "__main__":
    unittest.main()
