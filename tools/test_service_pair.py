"""정식·dev 서비스 동시 실행 시험(docs/36c 14.6). 임시 폴더와 OS 가 고른 임시 포트만 쓴다(:8777 은 쓰지 않는다).

    python -X utf8 -m unittest tools.test_service_pair
    (임시 루트는 환경 변수 WASK_TEST_TMP 가 있으면 그 아래)

같은 게임 로그(General.log) 하나에 정식 애드온 프레임(WFA|1|)과 dev 애드온 프레임(WFD|1|)이 섞여 있고,
서비스 두 개(--fake)가 각자의 저장소 루트·슬롯·쓰기 폴더·대시보드 포트로 동시에 돈다. 단언:
- 두 인스턴스 모두 0 으로 끝나고, 각자 허용한 폴더 밖에 쓰기 계열 호출이 0건(감사 훅, 상대 폴더 포함)
- 대시보드 포트가 서로 다르고 8777 이 아니다
- 게임 폴더(로그)는 바뀌지 않는다
- 서비스 진입은 `python -m wask.service`(코드 폴더 tools/wowf_ask, test_installed_layout.run_service)
- 정식 짝 서비스(--variant prod)는 정식 애드온의 질의(WFA)만 처리하고 dev 애드온의 질의(WFD)는 처리하지 않는다
- dev 짝 서비스(개발 체크아웃의 기본 변형)는 반대로 WFD 만 처리하고 dev 슬롯(WowAskDevSlot)에만 쓴다
서비스 쪽의 더 넓은 시험(락, 경로 분리, 설정 해석)은 tools/wowf_ask/test_service_variant.py 다.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tempfile
import threading
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
WOWF = HERE / "wowf_ask"
sys.path.insert(0, str(WOWF))
import test_installed_layout as til  # noqa: E402
import wask.service as sv  # noqa: E402
import wask.slots as sl  # noqa: E402

PROD_QC, DEV_QC = "PRODQA", "DEVQAB"
BASE_Q = til.BASE_Q


def write_mixed_log(log: Path) -> None:
    """정식(WFA)·dev(WFD) 애드온이 같은 로그에 번갈아 쓴 모양."""
    seq = {"p": 0, "d": 0}

    def line(who, kind, **f):
        seq[who] += 1
        fr = sv.encode_frame("ProdSid1" if who == "p" else "DevSid01", seq[who], kind, f)
        if who == "d":
            fr = "WFD|1|" + fr[len("WFA|1|"):]
        return f"{til.ts()}  [N][Lua] {fr}\n"
    lines = [line("p", "HELLO", build="71139", slots="64", ver="1"), line("d", "HELLO", build="71139", slots="64", ver="1")]
    lines += [line("p", "PUMP", n=1, pad="x" * 3900), line("d", "PUMP", n=1, pad="x" * 3900)]
    lines += [line("p", "Q", **BASE_Q, intent="hunt", qid=f"{PROD_QC}-001", slot="1"),
              line("d", "Q", **BASE_Q, intent="growth", qid=f"{DEV_QC}-001", slot="1"),
              line("p", "Q", **BASE_Q, intent="growth", qid=f"{PROD_QC}-002", slot="13"),
              line("d", "Q", **BASE_Q, intent="hunt", qid=f"{DEV_QC}-002", slot="13"),
              line("p", "PUMP", n=2, pad="x" * 3900), line("d", "PUMP", n=2, pad="x" * 3900)]
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text("".join(lines), encoding="utf-8")


def qids(costs: Path) -> list[str]:
    if not costs.is_file():
        return []
    return sorted(json.loads(x)["qid"] for x in costs.read_text(encoding="utf-8").splitlines() if x.strip())


class ServicePairTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.td = tempfile.mkdtemp(prefix="wask_pair_", dir=os.environ.get("WASK_TEST_TMP") or None)
        root = Path(cls.td)
        cls.game = root / "game"
        write_mixed_log(cls.game / "Logs" / "General.log")
        before_game = til.snapshot(cls.game)
        cls.inst = {}
        for name in ("prod", "dev"):
            r = root / name
            repo = r / "repo"
            repo.mkdir(parents=True)
            if name == "dev":
                sl.SlotStore(repo / "dev" / "WowAskDevSlots", variant="dev").init()
            else:
                sl.SlotStore(repo / "dev" / "WowAskSlots").init()
            cls.inst[name] = {"root": r, "repo": repo}
        results = {}

        def run(name):
            i = cls.inst[name]
            variant = ["--variant", "prod"] if name == "prod" else []     # 개발 체크아웃의 기본 변형은 dev
            results[name] = til.run_service(
                i["root"], WOWF,
                ["--fake", "--fake-delay", "0", "--from-start", "--game-root", str(cls.game), "--repo", str(i["repo"]),
                 "--dashboard-port", "0", "--no-wowdb", "--no-local", "--no-collect", "--max-seconds", "8", *variant],
                allowed=[i["repo"]])
        ts = [threading.Thread(target=run, args=(n,)) for n in cls.inst]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        cls.res = results
        cls.game_same = til.snapshot(cls.game) == before_game

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.td, onerror=til._rm_readonly)

    def test_both_ran_and_wrote_only_their_own_folders(self):
        for name, r in self.res.items():
            self.assertEqual(r.code, 0, (name, r.out[-2000:]))
            self.assertEqual(r.violations, [], f"{name}: 허용 폴더 밖 쓰기(상대 인스턴스 폴더 포함)")
            other = self.inst["dev" if name == "prod" else "prod"]["root"]
            self.assertNotIn(str(other), "\n".join(r.violations))
        self.assertTrue(self.game_same, "게임 폴더(로그)가 바뀌었다")

    def test_ports_distinct_and_not_live(self):
        ports = {}
        for name, r in self.res.items():
            m = re.search(r"대시보드: http://127\.0\.0\.1:(\d+)/", r.out)
            self.assertIsNotNone(m, (name, r.out[-1500:]))
            ports[name] = int(m.group(1))
        self.assertNotEqual(ports["prod"], ports["dev"])
        self.assertNotIn(8777, ports.values())

    def test_prod_service_handles_only_prod_addon(self):
        got = qids(self.inst["prod"]["repo"] / "data" / "ask" / "costs.jsonl")
        self.assertEqual(got, [f"{PROD_QC}-001", f"{PROD_QC}-002"])
        data = (self.inst["prod"]["repo"] / "dev" / "WowAskSlots" / "WowAskSlot001" / "Data.lua").read_text(encoding="utf-8")
        self.assertIn(f'qid = "{PROD_QC}-001"', data)
        self.assertNotIn(DEV_QC, data)

    def test_dev_service_handles_only_dev_addon(self):
        got = qids(self.inst["dev"]["repo"] / "data" / "ask" / "costs.jsonl")
        self.assertEqual(got, [f"{DEV_QC}-001", f"{DEV_QC}-002"])
        data = (self.inst["dev"]["repo"] / "dev" / "WowAskDevSlots" / "WowAskDevSlot001" / "Data.lua").read_text(encoding="utf-8")
        self.assertIn(f'qid = "{DEV_QC}-001"', data)
        self.assertIn("WowAskDevSlotData", data)
        self.assertNotIn(PROD_QC, data)


if __name__ == "__main__":
    unittest.main()
