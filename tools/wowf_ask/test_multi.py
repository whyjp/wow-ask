"""계약 20(1Q-N답, fast/deep 병렬) 서비스 테스트. 가짜 runner 의 tier 별 지연·실패만 쓴다(claude 실행 없음)."""
import json
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wask.service as sv  # noqa: E402
import wask.slots as sl  # noqa: E402
from test_service import BASE_Q, SID, QC, Env, LuaRuntime, lua_load, read_slot  # noqa: E402

ASK = {**BASE_Q, "intent": "ask"}


def slot_rec(e, n=1):
    for _ in range(50):  # 서비스가 같은 파일을 os.replace 하는 순간에는 Windows 에서 읽기가 거부될 수 있다
        try:
            return _slot_rec(e, n)
        except PermissionError:
            time.sleep(0.02)
    return _slot_rec(e, n)


def _slot_rec(e, n=1):
    if LuaRuntime:
        return lua_load(e.store.root / f"WowfAskSlot{n:03d}" / "Data.lua", f"{n:03d}")
    txt = read_slot(e.store.root, n)
    st = txt.split('status = "', 1)[1].split('"', 1)[0]
    return {"status": st, "_raw": txt}


def wait(pred, timeout=6.0):
    end = time.time() + timeout
    while time.time() < end:
        v = pred()
        if v:
            return v
        time.sleep(0.02)
    return None


class MultiTest(unittest.TestCase):
    def make(self, **fake):
        e = Env()
        e.svc.ask_fn = sv.make_fake_ask(**{"delay": 0.8, "fast_delay": 0.1, **fake})
        e.svc._pass_events = True
        e.svc.fast_enabled = True
        e.svc.fast_timeout, e.svc.deep_timeout = 2.0, 3.0
        e.sub = e.svc.bus.subscribe()
        self.addCleanup(e.close)
        return e

    def ask(self, e, n=1, slot=1, text="질문", **kw):
        e.frame("Q", **{**ASK, **kw}, text=text, qid=f"{QC}-{n:03d}", slot=str(slot))
        e.svc.poll_once()

    def logs(self, e):
        return "\n".join(e.out)

    def costs(self, e):
        return [json.loads(x) for x in e.costs_path.read_text(encoding="utf-8").splitlines()]

    def test_fast_then_deep(self):
        e = self.make()
        self.ask(e)
        # 계약 22: 첫 레코드는 진행(plan) 레코드라 answers 가 없다. 빠른 답이 실린 part 를 기다린다
        part = wait(lambda: (lambda r: r if r["status"] == "part" and (r.get("answers") or not LuaRuntime) and
                             "answers" in r.get("_raw", "answers") else None)(slot_rec(e, 1)))
        self.assertIsNotNone(part, "part 레코드가 써지지 않음")
        if LuaRuntime:
            self.assertEqual([(a["n"], a["tier"]) for a in part["answers"]], [(1, "fast")])
            self.assertEqual(part["tiers_pending"], ["deep"])
            self.assertEqual(part["lines"], part["answers"][0]["lines"])
            self.assertIn("total_ms", part)
            self.assertTrue(wait(lambda: slot_rec(e, sv.WINDOW_MULTI)["status"] in ("part", "ok")))   # 멀티 앤서 윈도우 전체
            self.assertEqual(slot_rec(e, sv.WINDOW_MULTI + 1)["status"], "empty")
        e.svc.jobs.join()
        fin = slot_rec(e, 1)
        self.assertEqual(fin["status"], "ok")
        self.assertEqual(slot_rec(e, sv.WINDOW_MULTI)["status"], "ok")   # 최종도 같은 윈도우
        if LuaRuntime:
            self.assertEqual([(a["n"], a["tier"]) for a in fin["answers"]], [(1, "fast"), (2, "deep")])
            self.assertEqual(fin["lines"], fin["answers"][1]["lines"])  # 최상위 = 최신 답
            self.assertEqual(fin.get("tiers_pending", {}), {})
            self.assertNotIn("err", fin)
        lg = self.logs(e)
        self.assertIn("빠른 답 도착 (", lg)
        self.assertIn("자세한 답 도착 (", lg)
        rows = self.costs(e)
        self.assertEqual(sorted(r["tier"] for r in rows), ["deep", "fast"])
        self.assertTrue(all("text" not in r for r in rows))
        d = e.svc.get_query("K7R4XQ-001")
        self.assertEqual([(a["n"], a["tier"]) for a in d["answers"]], [(1, "fast"), (2, "deep")])
        self.assertEqual(set(d["answers"][0]), {"n", "tier", "ms", "lines", "cost_usd", "conf"})
        self.assertLess(d["answers"][0]["ms"], d["answers"][1]["ms"])
        self.assertEqual((d["status"], d["tiers_pending"], d["lines"]), ("done", [], d["answers"][1]["lines"]))
        self.assertEqual(d["ttfa_ms"], d["answers"][0]["ms"])
        self.assertEqual([(a["tier"], a["ok"]) for a in d["tier_runs"]], [("fast", True), ("deep", True)])
        evs = e.sub.get_all(0.01)
        parts = [x for k, x in evs if k == "part"]
        self.assertEqual([(p["n"], p["tier"], p["final"], p["tiers_pending"]) for p in parts],
                         [(1, "fast", False, ["deep"]), (2, "deep", True, [])])
        self.assertEqual(set(parts[0]), {"qid", "n", "tier", "ms", "conf", "cost_usd", "lines", "nlines", "final",
                                         "tiers_pending", "t"})
        qs = [x for k, x in evs if k == "query" and x["qid"] == "K7R4XQ-001"]
        self.assertIn("part", [x["status"] for x in qs])
        pq = [x for x in qs if x["status"] == "part"][0]
        self.assertEqual((pq["tiers_pending"], [a["tier"] for a in pq["answers"]]), (["deep"], ["fast"]))
        self.assertNotIn("lines", pq["answers"][0])               # 요약 answers 는 본문 없음
        self.assertEqual(pq["answers"][0]["nlines"], len(d["answers"][0]["lines"]))
        self.assertEqual(qs[-1]["status"], "done")
        self.assertIn("answer", [k for k, _ in evs])
        keys = [k for k in e.cache.data if k.startswith("ask|")]
        self.assertEqual(len(keys), 1)
        self.assertEqual(e.cache.data[keys[0]]["lines"], d["lines"])  # 캐시에는 deep 답만
        st = e.svc.state()["tiers"]
        self.assertEqual((st["fast"]["n"], st["deep"]["n"], st["ttfa"]["n"]), (1, 1, 1))
        self.assertLess(st["ttfa"]["p50"], st["deep"]["p50"])

    def test_deep_first_kills_fast(self):
        e = self.make(delay=0.1, fast_delay=1.5)
        t0 = time.time()
        self.ask(e)
        e.svc.jobs.join()
        self.assertLess(time.time() - t0, 1.2)                      # fast 를 기다리지 않음
        fin = slot_rec(e, 1)
        self.assertEqual(fin["status"], "ok")
        if LuaRuntime:
            self.assertEqual([a["tier"] for a in fin["answers"]], ["deep"])
        time.sleep(0.1)
        self.assertEqual([r["tier"] for r in self.costs(e)], ["deep"])  # 중단된 fast 는 비용 행 없음
        self.assertNotIn("빠른 답 도착", self.logs(e))

    def test_fast_fail_deep_only(self):
        e = self.make(fast_fail="error")
        self.ask(e)
        e.svc.jobs.join()
        fin = slot_rec(e, 1)
        self.assertEqual(fin["status"], "ok")
        if LuaRuntime:
            self.assertEqual([a["tier"] for a in fin["answers"]], ["deep"])
        d = e.svc.get_query("K7R4XQ-001")
        self.assertEqual([(a["tier"], a["ok"]) for a in d["tier_runs"]], [("fast", False), ("deep", True)])
        self.assertEqual([a["tier"] for a in d["answers"]], ["deep"])

    def test_deep_timeout_keeps_fast(self):
        e = self.make(delay=5.0)
        e.svc.deep_timeout = 0.5
        self.ask(e)
        e.svc.jobs.join()
        fin = slot_rec(e, 1)
        self.assertEqual(fin["status"], "ok")
        if LuaRuntime:
            self.assertEqual(fin["err"], "deep_timeout")
            self.assertEqual([a["tier"] for a in fin["answers"]], ["fast"])
            self.assertEqual(fin["lines"], fin["answers"][0]["lines"])
        self.assertIn("자세한 답 시간 초과(빠른 답 유지)", self.logs(e))
        d = e.svc.get_query("K7R4XQ-001")
        self.assertEqual((d["status"], d["err"], [a["tier"] for a in d["answers"]]), ("done", "deep_timeout", ["fast"]))
        self.assertFalse([k for k in e.cache.data if k.startswith("ask|")])   # fast 답은 캐시하지 않음

    def test_deep_fail_before_fast(self):
        e = self.make(delay=0.05, fail="boom", fast_delay=0.4)
        self.ask(e)
        e.svc.jobs.join()
        fin = slot_rec(e, 1)
        self.assertEqual(fin["status"], "ok")
        if LuaRuntime:
            self.assertEqual((fin["err"], [a["tier"] for a in fin["answers"]]), ("deep_fail", ["fast"]))

    def test_both_fail(self):
        e = self.make(fail="boom", fast_fail="error", delay=0.2)
        self.ask(e)
        e.svc.jobs.join()
        fin = slot_rec(e, 1)
        self.assertEqual(fin["status"], "error")
        self.assertIn('err = "boom"', read_slot(e.store.root, 1))
        self.assertNotIn("answers", read_slot(e.store.root, 1))

    def test_preset_and_cache_hit_single(self):
        e = self.make(delay=0.1)
        e.frame("Q", **BASE_Q, qid=f"{QC}-001", slot="1")
        e.settle()
        txt = read_slot(e.store.root, 1)
        self.assertIn('status = "ok"', txt)
        self.assertNotIn("answers", txt)                             # 프리셋은 단일 답
        e.frame("RESET")                                             # 대화 이력이 있으면 캐시를 쓰지 않으므로
        e.svc.poll_once()
        self.ask(e, n=2, slot=13, text="같은 질문")
        e.settle()
        self.assertIn("answers", read_slot(e.store.root, 13))       # 첫 자유 질문은 병렬(캐시 저장은 deep 답)
        e.frame("RESET")
        e.svc.poll_once()
        self.ask(e, n=3, slot=25, text="같은 질문")
        e.settle()
        txt = read_slot(e.store.root, 25)
        self.assertIn("cached = true", txt)
        self.assertNotIn("answers", txt)                             # 캐시 적중도 단일 답

    def test_giveup_kills_and_skips(self):
        e = self.make(delay=1.0, fast_delay=1.0)
        self.ask(e)
        time.sleep(0.2)
        e.frame("GIVEUP", qid=f"{QC}-001", reason="cancel")
        e.svc.poll_once()
        e.svc.jobs.join()
        txt = read_slot(e.store.root, 1)
        self.assertNotIn('status = "ok"', txt)                       # 취소 후에는 답을 쓰지 않는다
        self.assertNotIn("answers", txt)                              # (질의 시작 때의 진행 레코드만 남음)
        self.assertNotIn("fast", [r["tier"] for r in self.costs(e)])    # fast 프로세스 종료됨
        self.assertTrue(e.svc._active == {})

    def test_no_fast_single(self):
        e = self.make(delay=0.1)
        e.svc.fast_enabled = False
        self.ask(e)
        e.svc.jobs.join()
        txt = read_slot(e.store.root, 1)
        self.assertIn('status = "ok"', txt)
        self.assertNotIn("answers", txt)

    def test_window_estimate(self):
        e = self.make()
        self.assertEqual(sv.WINDOW_MULTI, 48)   # 계약 25.4
        self.assertEqual(sv.PART_POLL_SEC, 4)
        self.assertEqual(e.svc._window_used(8, 8), 2)        # 2, 12 → 12초 폴링에서 첫 답을 봄
        self.assertEqual(e.svc._window_used(8, 41), 2 + 7)   # 이후 4초 간격
        self.assertLess(e.svc._window_used(8, 60), sv.WINDOW_MULTI)    # 60초 안에서는 칸이 남는다
        self.assertGreaterEqual(e.svc._window_used(8, 200), sv.WINDOW_MULTI)

    def test_preset_window_stays_12(self):
        e = self.make(delay=0.05)
        e.frame("Q", **BASE_Q, qid=f"{QC}-001", slot="1")
        e.settle()
        self.assertEqual(slot_rec(e, 12)["status"], "ok")
        self.assertEqual(slot_rec(e, 13)["status"], "empty")

    def test_multi_window_slots_error(self):
        e = self.make(delay=0.6)
        orig = e.svc._window_used
        e.svc._window_used = lambda *a, **k: 99               # 윈도우 소진 추정
        try:
            self.ask(e)
            e.svc.jobs.join()
        finally:
            e.svc._window_used = orig
        if LuaRuntime:
            fin = slot_rec(e, 1)
            self.assertEqual((fin["status"], fin["err"]), ("ok", "slots"))


class TrimTest(unittest.TestCase):
    def test_answers_24kb_trim_older_first(self):
        old = {"n": 1, "tier": "fast", "lines": ["가" * 700] * 6, "conf": "low", "ms": 1,
               "refs": [{"k": "s", "id": i, "n": "N" * 60} for i in range(16)]}
        new = {"n": 2, "tier": "deep", "lines": ["나" * 700] * 6, "conf": "mid", "ms": 2,
               "refs": [{"k": "i", "id": i, "n": "M" * 60} for i in range(16)]}
        rec = {"status": "ok", "qid": "q-1", "answers": [old, new], "lines": new["lines"], "refs": new["refs"]}
        lim = len(sl.render_data(1, rec).encode()) - 500
        out = sl.fit_record(1, rec, limit=lim)
        self.assertLessEqual(len(sl.render_data(1, out).encode()), lim)
        self.assertNotIn("refs", out["answers"][0])                  # 앞선 답 refs 먼저
        self.assertEqual(out["answers"][0]["lines"], old["lines"])
        self.assertEqual(out["answers"][1], new)                     # 최신 답은 그대로
        lim2 = len(sl.render_data(1, {**rec, "answers": [{**old, "refs": [], "lines": old["lines"][:2]}, new]}).encode())
        out = sl.fit_record(1, rec, limit=lim2)
        self.assertLess(len(out["answers"][0]["lines"]), 6)          # 그다음 앞선 답 줄
        self.assertEqual(out["answers"][1], new)
        if LuaRuntime:
            tmp = Path(__import__("tempfile").mkdtemp())
            st = sl.SlotStore(tmp)
            st.init()
            st.write(1, rec)
            got = lua_load(tmp / "WowfAskSlot001" / "Data.lua", "001")
            self.assertEqual(got["answers"][1]["lines"], new["lines"])
            self.assertLessEqual((tmp / "WowfAskSlot001" / "Data.lua").stat().st_size, sl.DATA_MAX_BYTES)
            __import__("shutil").rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
