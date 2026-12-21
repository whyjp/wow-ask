"""서비스 변형(정식 WowAskService / dev WowAskService-dev) 시험 (docs/36c 14.6, 14.8).

정식 서비스와 dev 서비스는 같은 PC·같은 General.log 에서 동시에 떠도 서로 충돌하지 않는다. 이 시험이 보는 것:
- 변형 표(표지, 포트, 이름, 슬롯 폴더)가 애드온 쪽 값(`wask.slots.VARIANTS`, `tools/addon_deploy.py`, Core.lua)과 같다
- `parse_frame` 은 자기 변형의 표지만 받고 상대 표지는 무시한다
- 서비스(AskService)는 슬롯 저장소의 변형으로 표지·이름이 정해지고 자기 변형의 프레임만 처리한다
- 변형별 경로(슬롯, 쓰기 위치, 락, sandbox, 포트)가 서로 겹치지 않는다
- 단일 실행 락: 같은 위치의 이중 실행은 거부, 정식과 dev 는 동시 허용, 죽은 프로세스의 낡은 락은 회수된다
- 실제 서비스 프로세스 둘(정식, dev)이 한 General.log 로 동시에 돌고 각자의 질의만 각자의 슬롯·비용 기록에 남긴다

모든 경로·포트(`--dashboard-port 0`)·환경 변수(Windows LOCALAPPDATA, TEMP. macOS HOME, TMPDIR)를 임시로 돌린다. 떠 있는 실제 서비스, 메인 `data/`, 게임 폴더는 건드리지 않는다.
임시 루트는 환경 변수 WASK_TEST_TMP 가 있으면 그 아래다.

    python -X utf8 -m unittest test_service_variant      (tools/wowf_ask 폴더에서)
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
TOOLS = HERE.parent
REPO = TOOLS.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(TOOLS))
import test_installed_layout as til  # noqa: E402
import wask.ports as wports  # noqa: E402
import wask.service as sv  # noqa: E402
import wask.service_info as service_info  # noqa: E402
import wask.single_instance as si  # noqa: E402
import wask.slots as sl  # noqa: E402
import wask.wask_paths as wp  # noqa: E402

PROD_QC, DEV_QC = "PRODQA", "DEVQAB"
BASE_Q = til.BASE_Q


def tmp_root(prefix: str) -> str:
    return tempfile.mkdtemp(prefix=prefix, dir=os.environ.get("WASK_TEST_TMP") or None)


def host_roots_env(d) -> dict:
    """사용자 데이터 폴더와 빈 작업 폴더의 뿌리를 d 로 돌리는 환경 변수(wask.host: Windows 는 LOCALAPPDATA, macOS 는 HOME·TMPDIR 을 읽는다)."""
    return {"LOCALAPPDATA": str(d), "HOME": str(d), "TMPDIR": str(d)}


def costs_qids(costs: Path) -> list:
    if not costs.is_file():
        return []
    return sorted(json.loads(x)["qid"] for x in costs.read_text(encoding="utf-8").splitlines() if x.strip())


def mixed_log(log: Path) -> None:
    """정식(WFA)·dev(WFD) 애드온이 같은 General.log 에 번갈아 쓴 모양."""
    seq = {"prod": 0, "dev": 0}

    def line(who, kind, **f):
        seq[who] += 1
        sid = "ProdSid1" if who == "prod" else "DevSid01"
        return f"{til.ts()}  [N][Lua] {sv.encode_frame(sid, seq[who], kind, f, variant=who)}\n"
    lines = [line("prod", "HELLO", build="71139", slots="64", ver="1"), line("dev", "HELLO", build="71139", slots="64", ver="1")]
    lines += [line("prod", "PUMP", n=1, pad="x" * 3900), line("dev", "PUMP", n=1, pad="x" * 3900)]
    lines += [line("prod", "Q", **BASE_Q, intent="hunt", qid=f"{PROD_QC}-001", slot="1"),
              line("dev", "Q", **BASE_Q, intent="growth", qid=f"{DEV_QC}-001", slot="1"),
              line("prod", "Q", **BASE_Q, intent="growth", qid=f"{PROD_QC}-002", slot="13"),
              line("dev", "Q", **BASE_Q, intent="hunt", qid=f"{DEV_QC}-002", slot="13"),
              line("prod", "PUMP", n=2, pad="x" * 3900), line("dev", "PUMP", n=2, pad="x" * 3900)]
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text("".join(lines), encoding="utf-8")


# ---------------------------------------------------------------- 표
class VariantTableTest(unittest.TestCase):
    def test_keys_match_addon_side_tables(self):
        import addon_deploy
        self.assertEqual(set(wp.VARIANTS), set(sl.VARIANTS))
        self.assertEqual(set(wp.VARIANTS), set(addon_deploy.VARIANTS))
        self.assertEqual(wp.PROD, "prod")
        self.assertEqual(wp.DEV, "dev")

    def test_markers_match_addon_core_lua(self):
        """애드온 Core.lua 의 `A.MARKER = DEV and "WFD|1|" or "WFA|1|"` 와 같은 값이다."""
        src = (REPO / "dev" / "WowAsk" / "Core" / "Core.lua").read_text(encoding="utf-8")
        m = re.search(r'A\.MARKER\s*=\s*DEV and "([^"]+)" or "([^"]+)"', src)
        self.assertIsNotNone(m)
        self.assertEqual(wp.marker("dev"), m.group(1))
        self.assertEqual(wp.marker("prod"), m.group(2))
        self.assertEqual((wp.marker("prod"), wp.marker("dev")), ("WFA|1|", "WFD|1|"))
        self.assertEqual(sv.MARKER, wp.marker("prod"))

    def test_service_names_and_no_fixed_port(self):
        self.assertEqual(wp.service_name("prod"), "WowAskService")
        self.assertEqual(wp.service_name("dev"), "WowAskService-dev")
        with self.assertRaises(ValueError):
            wp.service_name("beta")
        for v in wp.VARIANTS.values():          # 변형별 고정 포트 번호는 없다(대시보드 포트는 wask.ports 가 비어 있는 첫 포트를 고른다)
            self.assertNotIn("port", v)
        self.assertFalse(hasattr(wp, "default_port") or hasattr(wp, "DEFAULT_DASHBOARD_PORT"))

    def test_dev_slots_folder_matches_addon_deploy(self):
        import addon_deploy
        for v in ("prod", "dev"):
            p = wp.Paths.dev(REPO, variant=v)
            self.assertEqual(p.slots_root.name, addon_deploy.VARIANTS[v]["slots_dir"])
            self.assertEqual(p.slots_root.parent, REPO / "dev")
            self.assertEqual(sl.slot_name(1, v), addon_deploy.names(v)["slot_prefix"] + "001")

    def test_names_are_all_different(self):
        vals = [(i["service"], i["marker"], i["app_dir"]) for i in wp.VARIANTS.values()]
        for k in range(3):
            self.assertEqual(len({v[k] for v in vals}), len(vals), k)


class ResolveVariantTest(unittest.TestCase):
    def test_default_follows_layout(self):
        self.assertEqual(wp.resolve_variant(None, "installed", {}), "prod")
        self.assertEqual(wp.resolve_variant(None, "dev", {}), "dev")

    def test_explicit_then_env_then_layout(self):
        self.assertEqual(wp.resolve_variant("prod", "dev", {"WASK_VARIANT": "dev"}), "prod")
        self.assertEqual(wp.resolve_variant(None, "installed", {"WASK_VARIANT": "dev"}), "dev")
        self.assertEqual(wp.resolve_variant("", "dev", {"WASK_VARIANT": " "}), "dev")
        self.assertEqual(wp.resolve_variant("DEV", "installed", {}), "dev")

    def test_unknown_is_error(self):
        with self.assertRaises(ValueError):
            wp.resolve_variant("beta", "dev", {})
        with self.assertRaises(ValueError):
            wp.resolve_variant(None, "dev", {"WASK_VARIANT": "x"})

    def test_from_options(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(wp.Paths.from_options(repo=d, environ={}).variant, "dev")
            self.assertEqual(wp.Paths.from_options(repo=d, environ={}, variant="prod").variant, "prod")
            self.assertEqual(wp.Paths.from_options(resource_dir=d, data_dir=d, environ={}).variant, "prod")
            self.assertEqual(wp.Paths.from_options(resource_dir=d, data_dir=d, environ={}, variant="dev").variant, "dev")
            self.assertEqual(wp.Paths.from_options(repo=d, environ={"WASK_VARIANT": "prod"}).variant, "prod")


# ---------------------------------------------------------------- 프레임
class FrameMarkerTest(unittest.TestCase):
    def line(self, variant):
        return f"{til.ts()}  [N][Lua] " + sv.encode_frame("AbCd1234", 5, "Q", {"qid": f"{PROD_QC}-001", "text": "a|b"}, variant=variant)

    def test_each_variant_reads_only_its_marker(self):
        wfa, wfd = self.line("prod"), self.line("dev")
        self.assertIn("WFA|1|", wfa)
        self.assertIn("WFD|1|", wfd)
        for variant, mine, other in (("prod", wfa, wfd), ("dev", wfd, wfa)):
            fr = sv.parse_frame(mine, variant)
            self.assertEqual((fr.sid, fr.seq, fr.kind, fr.payload["text"]), ("AbCd1234", 5, "Q", "a|b"))
            self.assertIsNone(sv.parse_frame(other, variant), f"{variant} 서비스가 상대 표지를 읽었다")

    def test_default_variant_is_prod(self):
        self.assertIsNotNone(sv.parse_frame(self.line("prod")))
        self.assertIsNone(sv.parse_frame(self.line("dev")))
        self.assertEqual(sv.encode_frame("S", 1, "PUMP", {"n": 1}), sv.encode_frame("S", 1, "PUMP", {"n": 1}, variant="prod"))

    def test_raw_len_counts_this_markers_length(self):
        fr = sv.parse_frame(self.line("dev"), "dev")
        self.assertEqual(fr.raw_len, len(sv.encode_frame("AbCd1234", 5, "Q", {"qid": f"{PROD_QC}-001", "text": "a|b"}, variant="dev")))

    def test_unknown_variant_is_an_error(self):
        with self.assertRaises(KeyError):
            sv.parse_frame(self.line("prod"), "beta")


class ServiceHandlesOnlyItsVariantTest(unittest.TestCase):
    """프로세스 없이 AskService 를 직접 돈다: 슬롯 저장소의 변형이 곧 서비스의 변형이다."""

    def setUp(self):
        self.td = Path(tmp_root("wask_var_"))
        self.addCleanup(lambda: shutil.rmtree(self.td, onerror=til._rm_readonly))

    def run_variant(self, variant: str):
        game = self.td / variant / "game"
        log = game / "Logs" / "General.log"
        mixed_log(log)
        store = sl.SlotStore(self.td / variant / "slots", variant=variant)
        store.init()
        costs = self.td / variant / "costs.jsonl"
        svc = sv.AskService(game, store, sv.Cache(self.td / variant / "cache.json"), sv.CostLog(costs),
                            ask_fn=sv.make_fake_ask(delay=0.0), from_start=True, log=lambda *_: None)
        self.assertEqual(svc.variant, variant)
        svc.start()
        try:
            svc.poll_once()
            svc.jobs.join()
            svc.poll_once()
            svc.jobs.join()
        finally:
            svc.stop()
        return svc, store, costs

    def test_prod_service(self):
        svc, store, costs = self.run_variant("prod")
        self.assertEqual(svc.service_name, "WowAskService")
        self.assertEqual(svc.state()["service"], "WowAskService")
        self.assertEqual(costs_qids(costs), [f"{PROD_QC}-001", f"{PROD_QC}-002"])
        data = (store.dir(1) / "Data.lua").read_text(encoding="utf-8")
        self.assertIn(f'qid = "{PROD_QC}-001"', data)
        self.assertIn("WowAskSlotData", data)
        self.assertNotIn(DEV_QC, data)
        self.assertEqual(svc.stats["frames"], 5)             # HELLO, PUMP, Q, Q, PUMP 만 센다(WFD 프레임 5개는 줄로만 지나간다)

    def test_dev_service(self):
        svc, store, costs = self.run_variant("dev")
        self.assertEqual(svc.service_name, "WowAskService-dev")
        self.assertEqual(svc.state()["variant"], "dev")
        self.assertEqual(costs_qids(costs), [f"{DEV_QC}-001", f"{DEV_QC}-002"])
        self.assertEqual(store.dir(1).name, "WowAskDevSlot001")
        data = (store.dir(1) / "Data.lua").read_text(encoding="utf-8")
        self.assertIn(f'qid = "{DEV_QC}-001"', data)
        self.assertIn("WowAskDevSlotData", data)
        self.assertNotIn(PROD_QC, data)
        self.assertEqual(svc.stats["frames"], 5)

    def test_start_message_names_the_service(self):
        out = []
        game = self.td / "g"
        mixed_log(game / "Logs" / "General.log")
        store = sl.SlotStore(self.td / "s", variant="dev")
        store.init()
        svc = sv.AskService(game, store, sv.Cache(self.td / "c.json"), sv.CostLog(self.td / "k.jsonl"),
                            ask_fn=sv.make_fake_ask(delay=0.0), log=out.append)
        svc.run(max_seconds=0.2)
        self.assertTrue(any("서비스 시작: WowAskService-dev" in x and "WFD|1|" in x for x in out), out)


# ---------------------------------------------------------------- 경로
class VariantPathsTest(unittest.TestCase):
    def test_dev_checkout_variants_have_different_slots_and_sandbox(self):
        with tempfile.TemporaryDirectory() as d:
            prod, dev = wp.Paths.dev(d, variant="prod"), wp.Paths.dev(d, variant="dev")
            self.assertEqual(prod.slots_root, Path(d) / "dev" / "WowAskSlots")
            self.assertEqual(dev.slots_root, Path(d) / "dev" / "WowAskDevSlots")
            self.assertNotEqual(prod.sandbox_dir, dev.sandbox_dir)
            self.assertEqual(prod.sandbox_dir, wp.checkout_sandbox_dir(d, "prod"))
            self.assertEqual(prod.sandbox_dir.parent.name, "wowf_ask")        # 정식은 이전 폴더 이름 아래, 쓰기 루트 해시가 붙는다
            self.assertEqual(dev.sandbox_dir.parent.name, "wask-dev")
            self.assertEqual(prod.service_name, "WowAskService")
            self.assertEqual(dev.service_name, "WowAskService-dev")
            self.assertEqual((prod.marker, dev.marker), ("WFA|1|", "WFD|1|"))

    def test_dev_default_is_the_dev_variant(self):
        self.assertEqual(wp.Paths.dev().variant, "dev")
        self.assertEqual(wp.Paths.installed("X", "Y").variant, "prod")

    def test_checkout_sandbox_is_outside_the_repo_and_per_write_root(self):
        """저장소 안의 폴더는 CLAUDE.md 를 상위에서 읽으므로 쓰지 않는다. 쓰기 루트마다 폴더가 다르다(정식·dev 모두. 워크트리 둘이 같은 폴더를 쓰지 않는다)."""
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b, tempfile.TemporaryDirectory() as la:
            with mock.patch.dict(os.environ, host_roots_env(la)):
                pa, pb = wp.Paths.dev(a), wp.Paths.dev(b)
                pd = wp.Paths.dev(a, data_dir=b)
            for p, root in ((pa, a), (pb, b), (pd, b)):
                self.assertTrue(str(p.sandbox_dir).startswith(la), p.sandbox_dir)
                self.assertFalse(str(p.sandbox_dir).startswith(root))
                self.assertEqual(p.sandbox_dir.parent, Path(la) / "wask-dev")
            self.assertNotEqual(pa.sandbox_dir, pb.sandbox_dir)
            self.assertEqual(pb.sandbox_dir, pd.sandbox_dir)      # 같은 쓰기 루트는 같은 폴더(재시작해도 같은 곳)
            self.assertEqual(wp.checkout_sandbox_dir(a, environ=host_roots_env(la)), pa.sandbox_dir)
            with mock.patch.dict(os.environ, host_roots_env(la)):
                qa, qb = wp.Paths.dev(a, variant="prod"), wp.Paths.dev(b, variant="prod")
            self.assertEqual(qa.sandbox_dir.parent, Path(la) / "wowf_ask")
            self.assertNotEqual(qa.sandbox_dir, qb.sandbox_dir)
            self.assertNotEqual(qa.sandbox_dir, pa.sandbox_dir)
            self.assertFalse(str(qa.sandbox_dir).startswith(a))

    def test_installed_variants_use_separate_user_data_folders(self):
        with tempfile.TemporaryDirectory() as la:
            with mock.patch.dict(os.environ, host_roots_env(la)):
                prod, dev = wp.Paths.installed("R"), wp.Paths.installed("R", variant="dev")
            base = wp.user_data_root(environ=host_roots_env(la)).parent      # Windows 는 la, macOS 는 la/Library/Application Support
            self.assertTrue(base == Path(la) or Path(la) in base.parents, base)
            self.assertEqual(prod.write_root, base / "wask")
            self.assertEqual(dev.write_root, base / "wask-dev")
            self.assertEqual(prod.lock, base / "wask" / "service.lock")
            self.assertEqual(dev.lock, base / "wask-dev" / "service.lock")
            self.assertEqual(dev.sandbox_dir, base / "wask-dev" / "sandbox")

    def test_prod_installed_and_dev_checkout_share_no_write_location(self):
        """실제 짝: 정식 = 설치 환경 배치, dev = 개발 체크아웃 배치. 쓰기 위치·락·슬롯·sandbox 가 서로 안에 들어가지 않는다."""
        with tempfile.TemporaryDirectory() as la, tempfile.TemporaryDirectory() as repo:
            with mock.patch.dict(os.environ, host_roots_env(la)):
                prod = wp.Paths.installed(Path(la) / "pkg")
                dev = wp.Paths.dev(repo)
            fields = ("write_root", "ask_dir", "cache", "costs", "rpc_dir", "slots_root", "sandbox_dir", "lock", "wowf_io_cache", "queries", "icons_dir")

            def nested(x, y):
                x, y = os.path.normcase(os.path.abspath(x)), os.path.normcase(os.path.abspath(y))
                return x == y or x.startswith(y + os.sep) or y.startswith(x + os.sep)
            for fp in fields:
                for fd in fields:
                    self.assertFalse(nested(getattr(prod, fp), getattr(dev, fd)), (fp, fd, getattr(prod, fp), getattr(dev, fd)))

    def test_same_checkout_variants_share_the_lock_on_purpose(self):
        """같은 저장소의 정식·dev 변형은 같은 data/ask 를 쓰므로 같은 락이다(둘이 같은 cache.json 에 쓰지 않게 막는다)."""
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(wp.Paths.dev(d, variant="prod").lock, wp.Paths.dev(d, variant="dev").lock)
            self.assertEqual(wp.Paths.dev(d).lock, Path(d) / "data" / "ask" / "service.lock")


# ---------------------------------------------------------------- 락
class InstanceLockTest(unittest.TestCase):
    def setUp(self):
        self.td = Path(tmp_root("wask_lock_"))
        self.addCleanup(lambda: shutil.rmtree(self.td, onerror=til._rm_readonly))

    def test_second_acquire_of_same_lock_is_refused(self):
        a = si.InstanceLock(self.td / "x" / "service.lock", "WowAskService", "prod").acquire()
        try:
            with self.assertRaises(si.AlreadyRunning) as cm:
                si.InstanceLock(self.td / "x" / "service.lock", "WowAskService", "prod").acquire()
            self.assertEqual(cm.exception.info.get("pid"), os.getpid())
            self.assertIn("이미 실행 중", str(cm.exception))
            self.assertIn("WowAskService", str(cm.exception))
        finally:
            a.release()

    def test_different_locks_do_not_block_each_other(self):
        a = si.InstanceLock(self.td / "prod" / "service.lock", "WowAskService", "prod").acquire()
        b = si.InstanceLock(self.td / "dev" / "service.lock", "WowAskService-dev", "dev").acquire()
        self.assertEqual(si.read_info(self.td / "prod" / "service.lock")["name"], "WowAskService")
        self.assertEqual(si.read_info(self.td / "dev" / "service.lock")["variant"], "dev")
        a.release()
        b.release()

    def test_release_frees_it_and_clears_the_pid(self):
        p = self.td / "service.lock"
        a = si.InstanceLock(p, "WowAskService", "prod").acquire()
        a.release()
        a.release()                                          # 두 번 놓아도 된다
        self.assertIsNone(si.read_info(p).get("pid"))
        self.assertTrue(p.is_file(), "락 파일은 지우지 않는다")
        with si.InstanceLock(p, "WowAskService", "prod"):
            self.assertEqual(si.read_info(p)["pid"], os.getpid())

    def test_leftover_file_with_dead_pid_is_reclaimed(self):
        p = self.td / "service.lock"
        p.write_bytes(b"L" + json.dumps({"pid": 99999999, "name": "WowAskService", "variant": "prod", "started": 1}).encode())
        self.assertFalse(si.pid_alive(99999999))
        with si.InstanceLock(p, "WowAskService", "prod"):
            self.assertEqual(si.read_info(p)["pid"], os.getpid())

    def test_corrupt_lock_file_is_reclaimed(self):
        p = self.td / "service.lock"
        p.write_bytes(b"\xff\xfe not json at all")
        self.assertEqual(si.read_info(p), {})
        with si.InstanceLock(p, "WowAskService-dev", "dev"):
            self.assertEqual(si.read_info(p)["variant"], "dev")

    def test_pid_alive_is_real_and_does_not_kill(self):
        self.assertTrue(si.pid_alive(os.getpid()))
        self.assertFalse(si.pid_alive(None))
        self.assertFalse(si.pid_alive(0))
        self.assertFalse(si.pid_alive(-3))
        self.assertFalse(si.pid_alive(True))
        proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        try:
            self.assertTrue(si.pid_alive(proc.pid))
            self.assertTrue(si.pid_alive(proc.pid))          # 두 번 물어도 살아 있다(신호 0 이 프로세스를 끝내지 않는다)
            self.assertIsNone(proc.poll())
        finally:
            proc.kill()
            proc.wait()
        self.assertFalse(si.pid_alive(proc.pid))

    def test_lock_of_a_killed_process_is_recovered(self):
        """다른 프로세스가 쥔 락은 막고, 그 프로세스가 죽으면(강제 종료) 바로 얻는다. 낡은 락 파일을 따로 지우지 않는다."""
        p = self.td / "service.lock"
        code = ("import sys, time; sys.path.insert(0, sys.argv[1]); from wask.single_instance import InstanceLock; "
                "InstanceLock(sys.argv[2], 'WowAskService-dev', 'dev').acquire(); print('held', flush=True); time.sleep(60)")
        proc = subprocess.Popen([sys.executable, "-B", "-c", code, str(HERE), str(p)], stdout=subprocess.PIPE, text=True)
        try:
            self.assertEqual(proc.stdout.readline().strip(), "held")
            info = si.read_info(p)
            self.assertEqual((info["pid"], info["variant"]), (proc.pid, "dev"))
            self.assertTrue(si.pid_alive(info["pid"]))
            with self.assertRaises(si.AlreadyRunning) as cm:
                si.InstanceLock(p, "WowAskService-dev", "dev").acquire()
            self.assertEqual(cm.exception.info["pid"], proc.pid)
        finally:
            proc.kill()
            proc.wait()
            proc.stdout.close()
        self.assertFalse(si.pid_alive(proc.pid))
        with si.InstanceLock(p, "WowAskService-dev", "dev"):
            self.assertEqual(si.read_info(p)["pid"], os.getpid())


# ---------------------------------------------------------------- 서비스 프로세스
def service_env(root: Path) -> dict:
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1",
           "PYTHONPATH": str(HERE), "LOCALAPPDATA": str(root / "fake_local"), "HOME": str(root / "fake_local"),
           "TEMP": str(root / "fake_temp"), "TMP": str(root / "fake_temp"), "TMPDIR": str(root / "fake_temp")}
    for k in ("WASK_RESOURCE_DIR", "WASK_DATA_DIR", "WASK_VARIANT", "WOWF_GAME_ROOT", "SSLKEYLOGFILE"):
        env.pop(k, None)
    (root / "fake_temp").mkdir(parents=True, exist_ok=True)
    (root / "fake_local").mkdir(parents=True, exist_ok=True)
    return env


class LiveProc:
    """`python -m wask.service --fake ...` 를 띄우고 출력 줄을 모은다."""

    def __init__(self, root: Path, game: Path, repo: Path, extra: list, max_seconds: float = 40, env_extra: dict | None = None):
        self.root = root
        self.lines: list = []
        args = [sys.executable, "-B", "-X", "utf8", "-m", "wask.service", "--fake", "--fake-delay", "0", "--game-root", str(game),
                "--repo", str(repo), "--dashboard-port", "0", "--no-wowdb", "--no-local", "--no-collect", "--max-seconds", str(max_seconds), *extra]
        (root / "cwd").mkdir(parents=True, exist_ok=True)
        self.proc = subprocess.Popen(args, cwd=str(root / "cwd"), env={**service_env(root), **(env_extra or {})}, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     text=True, encoding="utf-8", errors="replace")
        self._t = threading.Thread(target=self._read, daemon=True)
        self._t.start()

    def _read(self):
        for x in self.proc.stdout:
            self.lines.append(x)

    def text(self) -> str:
        return "".join(self.lines)

    def wait_for(self, needle: str, timeout: float = 60) -> bool:
        end = time.time() + timeout
        while time.time() < end:
            if needle in self.text():
                return True
            if self.proc.poll() is not None:
                self._t.join(5)
                return needle in self.text()
            time.sleep(0.05)
        return False

    def stop(self, kill: bool = True) -> int:
        if self.proc.poll() is None:
            (self.proc.kill if kill else self.proc.terminate)()
        code = self.proc.wait(timeout=30)
        self._t.join(5)
        try:
            self.proc.stdout.close()
        except OSError:
            pass
        return code


class SingleInstanceServiceTest(unittest.TestCase):
    """실제 서비스 프로세스: 같은 쓰기 위치의 이중 실행은 거부, 정식과 dev 는 동시에 뜬다, 죽은 서비스의 락은 회수된다."""

    def setUp(self):
        self.td = Path(tmp_root("wask_single_"))
        self.addCleanup(lambda: shutil.rmtree(self.td, onerror=til._rm_readonly))
        self.game = self.td / "game"
        (self.game / "Logs").mkdir(parents=True)
        (self.game / "Logs" / "General.log").write_text(f"{til.ts()}  [N][Console] old\n", encoding="utf-8")
        self.procs: list = []
        self.addCleanup(self._stop_all)

    def _stop_all(self):
        for p in self.procs:
            p.stop()

    def start(self, name: str, extra: list, repo: Path | None = None, root: Path | None = None, env_extra: dict | None = None) -> LiveProc:
        repo = repo or (self.td / name / "repo")
        repo.mkdir(parents=True, exist_ok=True)
        p = LiveProc(root or (self.td / name), self.game, repo, extra, env_extra=env_extra)
        self.procs.append(p)
        return p

    def test_same_variant_twice_is_refused_but_prod_and_dev_run_together(self):
        a = self.start("dev_a", [])                                   # 개발 체크아웃 기본 변형 = dev
        self.assertTrue(a.wait_for("서비스 시작: WowAskService-dev"), a.text()[-1500:])
        self.assertIn("WowAskService-dev: 변형 dev, 프레임 WFD|1|", a.text())
        # 같은 쓰기 위치(같은 --repo)에서 같은 변형을 또 띄우면 거부
        b = self.start("dev_b", [], repo=self.td / "dev_a" / "repo", root=self.td / "dev_b")
        self.assertEqual(b.proc.wait(timeout=60), 3, b.text()[-1500:])
        self.assertIn("WowAskService-dev 가 이미 실행 중입니다", b.text())
        self.assertIn(f"pid {a.proc.pid}", b.text())
        # 같은 저장소에서 변형만 바꿔도(같은 data/ask) 거부
        c = self.start("prod_same_repo", ["--variant", "prod"], repo=self.td / "dev_a" / "repo", root=self.td / "prod_same_repo")
        self.assertEqual(c.proc.wait(timeout=60), 3, c.text()[-1500:])
        self.assertIn("WowAskService-dev 가 이미 실행 중입니다", c.text())          # 락을 쥔 쪽(dev)의 이름이다. 요청한 정식의 이름이 아니다
        self.assertNotIn("WowAskService 가 이미", c.text())
        # 다른 쓰기 위치의 정식 서비스는 dev 가 떠 있어도 뜬다
        d = self.start("prod", ["--variant", "prod"])
        self.assertTrue(d.wait_for("서비스 시작: WowAskService,"), d.text()[-1500:])
        self.assertIn("WowAskService: 변형 prod, 프레임 WFA|1|", d.text())
        self.assertIsNone(a.proc.poll(), "dev 서비스가 정식 서비스 때문에 멈췄다")
        self.assertIsNone(d.proc.poll())
        # 다른 쓰기 위치의 dev 서비스를 하나 더 띄워도 된다(락은 쓰기 위치별)
        e = self.start("dev_other", [])
        self.assertTrue(e.wait_for("서비스 시작: WowAskService-dev"), e.text()[-1500:])
        self.assertTrue((self.td / "dev_a" / "repo" / "data" / "ask" / "service.lock").is_file())
        self.assertTrue((self.td / "prod" / "repo" / "data" / "ask" / "service.lock").is_file())

    def test_lock_of_a_killed_service_is_recovered(self):
        a = self.start("dev_a", [])
        self.assertTrue(a.wait_for("서비스 시작: WowAskService-dev"), a.text()[-1500:])
        a.stop(kill=True)                                             # 강제 종료: 정리 코드가 돌지 않는다
        b = self.start("dev_b", ["--max-seconds", "1"], repo=self.td / "dev_a" / "repo", root=self.td / "dev_b")
        self.assertEqual(b.proc.wait(timeout=60), 0, b.text()[-1500:])
        self.assertIn("서비스 종료", b.text())

    def test_clean_exit_releases_the_lock(self):
        a = self.start("dev_a", ["--max-seconds", "1"])
        self.assertEqual(a.proc.wait(timeout=60), 0, a.text()[-1500:])
        lock = self.td / "dev_a" / "repo" / "data" / "ask" / "service.lock"
        self.assertIsNone(si.read_info(lock).get("pid"))
        b = self.start("dev_b", ["--max-seconds", "1"], repo=self.td / "dev_a" / "repo", root=self.td / "dev_b")
        self.assertEqual(b.proc.wait(timeout=60), 0, b.text()[-1500:])

    def test_forget_is_refused_while_the_service_runs_and_works_after(self):
        """삭제 실행도 같은 락을 잡는다: 실행 중인 서비스가 지운 것을 되살리지 못하게 거부(종료 코드 4)하고, 서비스를 끄면 된다."""
        a = self.start("dev_a", [])
        self.assertTrue(a.wait_for("서비스 시작: WowAskService-dev"), a.text()[-1500:])
        for opt in (["--forget", "all"], ["--forget-thread", "default"]):
            b = self.start("dev_f", opt, repo=self.td / "dev_a" / "repo", root=self.td / "dev_f")
            self.assertEqual(b.proc.wait(timeout=60), sv.EXIT_FORGET_BUSY, b.text()[-1500:])
            self.assertIn("서비스를 끈 뒤", b.text())
            self.assertIn(f"pid {a.proc.pid}", b.text())
            self.assertIn("WowAskService-dev 가 실행 중입니다", b.text())
            self.assertNotIn("삭제:", b.text())
        p = self.start("dev_pf", ["--variant", "prod", "--forget", "all"], repo=self.td / "dev_a" / "repo", root=self.td / "dev_pf")    # 정식으로 지우려는데 dev 가 쥐고 있다
        self.assertEqual(p.proc.wait(timeout=60), sv.EXIT_FORGET_BUSY, p.text()[-1500:])
        self.assertIn("WowAskService-dev 가 실행 중입니다", p.text())
        self.assertNotIn("WowAskService 가 실행 중", p.text())
        a.stop()
        c = self.start("dev_f2", ["--forget", "all"], repo=self.td / "dev_a" / "repo", root=self.td / "dev_f2")
        self.assertEqual(c.proc.wait(timeout=60), 0, c.text()[-1500:])
        self.assertIn("삭제:", c.text())
        self.assertIsNone(si.read_info(self.td / "dev_a" / "repo" / "data" / "ask" / "service.lock").get("pid"))   # 삭제 실행이 끝나면 락을 푼다

    def test_variant_from_the_environment_is_shown_when_it_overrides_the_default(self):
        a = self.start("env_a", [], env_extra={"WASK_VARIANT": "prod"})
        self.assertTrue(a.wait_for("서비스 시작: WowAskService,"), a.text()[-1500:])
        self.assertIn("[변형: 환경 변수 WASK_VARIANT, 이 배치의 기본 dev 와 다름]", a.text())
        b = self.start("env_b", ["--variant", "prod"], env_extra={"WASK_VARIANT": "dev"})        # 옵션이 환경 변수보다 먼저다. 출처 표시는 환경 변수에서 온 것만
        self.assertTrue(b.wait_for("서비스 시작: WowAskService,"), b.text()[-1500:])
        self.assertNotIn("[변형:", b.text())
        c = self.start("env_c", [], env_extra={"WASK_VARIANT": "dev"})                              # 환경 변수가 배치 기본과 같으면 조용하다
        self.assertTrue(c.wait_for("서비스 시작: WowAskService-dev"), c.text()[-1500:])
        self.assertNotIn("[변형:", c.text())

    def test_warns_when_the_installed_service_of_the_same_variant_runs(self):
        """체크아웃 서비스가 같은 변형의 설치 환경 서비스(사용자 데이터 폴더의 wask\\service.lock)와 함께 뜨면 경고하고 시작 줄도 보인다(거부하지 않는다)."""
        root = self.td / "co"
        installed_lock = wp.user_data_root(environ=service_env(root)) / "service.lock"
        self.assertIn(root / "fake_local", installed_lock.parents)
        with si.InstanceLock(installed_lock, "WowAskService", "prod"):
            a = self.start("co", ["--variant", "prod"])
            self.assertTrue(a.wait_for("서비스 시작: WowAskService,"), a.text()[-1500:])
            self.assertIn("경고: 같은 변형(prod)의 설치 환경 WowAskService 가 실행 중입니다", a.text())
            self.assertIn(f"pid {os.getpid()}", a.text())
            self.assertIsNone(a.proc.poll())
            d = self.start("co_dev", [], root=root, repo=self.td / "co_dev" / "repo")             # 다른 변형(dev)은 설치 환경 정식과 상관없다
            self.assertTrue(d.wait_for("서비스 시작: WowAskService-dev"), d.text()[-1500:])
            self.assertNotIn("설치 환경 WowAskService", d.text())
        e = self.start("co_free", ["--variant", "prod"], root=root, repo=self.td / "co_free" / "repo")      # 설치 환경 서비스가 없으면 조용하다
        self.assertTrue(e.wait_for("서비스 시작: WowAskService,"), e.text()[-1500:])
        self.assertNotIn("설치 환경 WowAskService", e.text())

    def test_default_port_is_auto_and_the_state_file_follows_the_service(self):
        """기본 포트는 18000 부터(18000번대가 모두 점유되면 19000번대) 비어 있는 첫 포트. 정식·dev 는 서로 다른 포트를 얻고, service.json·`/api/state`·시작 로그가 같은 포트를 말한다."""
        import urllib.request
        a = self.start("auto_a", ["--dashboard-port", "auto", "--max-seconds", "30"])
        b = self.start("auto_b", ["--variant", "prod", "--dashboard-port", "auto", "--max-seconds", "30"])
        for p in (a, b):
            self.assertTrue(p.wait_for("[ask] 대시보드: http://127.0.0.1:"), p.text()[-1500:])
        ports_ = []
        for name, p, variant in (("auto_a", a, "dev"), ("auto_b", b, "prod")):
            m = re.search(r"대시보드: http://127\.0\.0\.1:(\d+)/", p.text())
            port = int(m.group(1))
            self.assertTrue(18000 <= port <= 19999, port)
            ports_.append(port)
            self.assertIn("FE 전용", p.text())
            paths = wp.Paths.dev(self.td / name / "repo", variant=variant)
            end = time.time() + 30
            info = None
            while info is None and time.time() < end:                 # 상태 파일은 서비스가 준비된 뒤 쓴다
                info = service_info.read(paths)
                time.sleep(0.2)
            self.assertIsNotNone(info, p.text()[-1500:])
            self.assertEqual((info["port"], info["variant"], info["pid"]), (port, variant, p.proc.pid))
            self.assertEqual(info["url"], f"http://127.0.0.1:{port}/")
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/state", timeout=5) as r:
                self.assertEqual(json.loads(r.read().decode("utf-8"))["dashboard_port"], port)
        self.assertEqual(len(set(ports_)), 2)          # 정식·dev 가 같은 규칙으로 서로 다른 포트를 얻는다(동시에 시작하므로 순서는 단언하지 않는다)

    def test_state_file_is_removed_on_clean_exit_and_stale_after_a_kill(self):
        a = self.start("exit_a", ["--max-seconds", "2"])
        repo = self.td / "exit_a" / "repo"
        paths = wp.Paths.dev(repo, variant="dev")
        self.assertTrue(a.wait_for("서비스 시작: WowAskService-dev"), a.text()[-1500:])
        self.assertEqual(a.proc.wait(timeout=60), 0, a.text()[-1500:])
        self.assertFalse(service_info.info_path(paths).exists())              # 정상 종료하면 지운다
        k = self.start("kill_a", [], repo=repo, root=self.td / "kill_a")
        end = time.time() + 30
        while service_info.read(paths) is None and time.time() < end:
            time.sleep(0.2)
        self.assertIsNotNone(service_info.read(paths), k.text()[-1500:])
        k.stop(kill=True)                                                      # 강제 종료: 파일은 남지만
        self.assertTrue(service_info.info_path(paths).is_file())
        self.assertIsNone(service_info.read(paths))                           # 락이 풀려 있어 낡은 파일로 본다

    def test_fixed_port_in_use_is_an_error_and_no_dashboard_has_no_port(self):
        busy = socket.socket()
        busy.bind(("127.0.0.1", 0))
        try:
            b = self.start("busy", ["--dashboard-port", str(busy.getsockname()[1])])
            self.assertEqual(b.proc.wait(timeout=60), sv.EXIT_PORT_UNAVAILABLE, b.text()[-1500:])
            self.assertIn("를 쓸 수 없습니다", b.text())
            self.assertNotIn("Traceback", b.text())
        finally:
            busy.close()
        n = self.start("nodash", ["--no-dashboard"])
        paths = wp.Paths.dev(self.td / "nodash" / "repo", variant="dev")
        end = time.time() + 30
        while service_info.read(paths) is None and time.time() < end:
            time.sleep(0.2)
        self.assertIsNone(service_info.read(paths)["port"])

    def test_piped_run_never_loads_ctypes(self):
        """파이프로 돌리는 서비스는 콘솔 제목을 바꾸려고 네이티브 DLL(ctypes)을 로드하지 않는다(쓰기 감사 훅의 ctypes.dlopen 위반 방지)."""
        hook = self.td / "hook"
        hook.mkdir()
        log = self.td / "audit.log"
        code = ["import sys",
                f"_log = {str(log)!r}",
                "def _h(event, args):",
                "    if event.startswith('ctypes.'):",
                "        with open(_log, 'a', encoding='utf-8') as f:",
                "            f.write(event + chr(9) + repr(args[:1]) + chr(10))",
                "sys.addaudithook(_h)", ""]
        (hook / "sitecustomize.py").write_text(chr(10).join(code), encoding="utf-8")
        p = self.start("noctypes", ["--max-seconds", "3"], env_extra={"PYTHONPATH": f"{hook}{os.pathsep}{HERE}"})
        self.assertEqual(p.proc.wait(timeout=90), 0, p.text()[-1500:])
        self.assertEqual(log.read_text(encoding="utf-8") if log.exists() else "", "", "ctypes 를 로드했다")

    def test_unwritable_lock_location_is_a_clean_error(self):
        """락 파일을 열 수 없으면 traceback 대신 한 줄 오류와 종료 코드 5."""
        repo = self.td / "ro" / "repo"
        (repo / "data" / "ask" / "service.lock").mkdir(parents=True)          # 락 파일 자리에 폴더가 있어 열 수 없다(읽기 전용 위치와 같은 OSError)
        b = self.start("ro", [], repo=repo)
        self.assertEqual(b.proc.wait(timeout=60), sv.EXIT_LOCK_UNAVAILABLE, b.text()[-1500:])
        self.assertIn("락 파일을 열 수 없습니다", b.text())
        self.assertIn(str(repo), b.text())
        self.assertNotIn("Traceback", b.text())


class ServicePairRunTest(unittest.TestCase):
    """서비스 둘(정식, dev)이 한 General.log 로 동시에 돈다. 각자 허용한 폴더 밖에는 쓰지 않는다(감사 훅)."""

    @classmethod
    def setUpClass(cls):
        cls.td = tmp_root("wask_varpair_")
        root = Path(cls.td)
        cls.game = root / "game"
        mixed_log(cls.game / "Logs" / "General.log")
        before_game = til.snapshot(cls.game)
        cls.inst = {}
        for name, variant in (("prod", "prod"), ("dev", "dev")):
            r = root / name
            repo = r / "repo"
            repo.mkdir(parents=True)
            slots_root = repo / "dev" / ("WowAskDevSlots" if variant == "dev" else "WowAskSlots")
            sl.SlotStore(slots_root, variant=variant).init()
            cls.inst[name] = {"root": r, "repo": repo, "variant": variant, "slots": slots_root}
        results = {}

        def run(name):
            i = cls.inst[name]
            extra = ["--variant", "prod"] if name == "prod" else []         # dev 는 개발 체크아웃의 기본 변형
            results[name] = til.run_service(
                i["root"], HERE,
                ["--fake", "--fake-delay", "0", "--from-start", "--game-root", str(cls.game), "--repo", str(i["repo"]),
                 "--dashboard-port", "0", "--no-wowdb", "--no-local", "--no-collect", "--max-seconds", "8", *extra],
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
        self.assertTrue(self.game_same, "게임 폴더(로그)가 바뀌었다")

    def test_service_names_in_output(self):
        self.assertIn("WowAskService: 변형 prod, 프레임 WFA|1|", self.res["prod"].out)
        self.assertIn("WowAskService-dev: 변형 dev, 프레임 WFD|1|", self.res["dev"].out)
        self.assertIn("서비스 시작: WowAskService,", self.res["prod"].out)
        self.assertIn("서비스 시작: WowAskService-dev,", self.res["dev"].out)

    def test_ports_distinct_and_not_live(self):
        ports = {}
        for name, r in self.res.items():
            m = re.search(r"대시보드: http://127\.0\.0\.1:(\d+)/", r.out)
            self.assertIsNotNone(m, (name, r.out[-1500:]))
            ports[name] = int(m.group(1))
        self.assertNotEqual(ports["prod"], ports["dev"])

    def test_each_service_handles_only_its_own_addon(self):
        for name, qc, other in (("prod", PROD_QC, DEV_QC), ("dev", DEV_QC, PROD_QC)):
            i = self.inst[name]
            self.assertEqual(costs_qids(i["repo"] / "data" / "ask" / "costs.jsonl"), [f"{qc}-001", f"{qc}-002"], name)
            data = (i["slots"] / sl.slot_name(1, i["variant"]) / "Data.lua").read_text(encoding="utf-8")
            self.assertIn(f'qid = "{qc}-001"', data)
            self.assertNotIn(other, data)

    def test_slots_stay_in_each_variants_own_folder(self):
        prod, dev = self.inst["prod"], self.inst["dev"]
        self.assertTrue((prod["slots"] / "WowAskSlot001").is_dir())
        self.assertFalse((prod["slots"].parent / "WowAskDevSlots").exists())
        self.assertTrue((dev["slots"] / "WowAskDevSlot001").is_dir())
        self.assertFalse((dev["slots"].parent / "WowAskSlots").exists())
        # 상대 변형의 슬롯 이름이 이쪽 폴더에 생기지 않는다
        self.assertEqual(sorted(p.name for p in prod["slots"].iterdir() if not p.name.startswith("WowAskSlot")), [])
        self.assertEqual(sorted(p.name for p in dev["slots"].iterdir() if not p.name.startswith("WowAskDevSlot")), [])

    def test_each_instance_has_its_own_lock_file(self):
        for name in ("prod", "dev"):
            self.assertTrue((self.inst[name]["repo"] / "data" / "ask" / "service.lock").is_file(), name)


@unittest.skipUnless(os.name == "nt" and shutil.which("powershell"), "Windows PowerShell 이 있어야 한다")
class InstallScriptsTest(unittest.TestCase):
    """install.ps1 / uninstall.ps1: 임시 저장소 사본과 임시 게임 폴더(`Interface/AddOns`)에서만 돈다. 실제 게임 폴더와 이 저장소의 슬롯은 건드리지 않는다."""

    def setUp(self):
        self.td = Path(tmp_root("wask_ps_"))
        self.addCleanup(lambda: shutil.rmtree(self.td, onerror=til._rm_readonly))
        self.repo = self.td / "repo"
        (self.repo / "tools" / "wowf_ask").mkdir(parents=True)
        for f in ("install.ps1", "uninstall.ps1"):
            self.copy_script(f, "WowAskTestNoSuchProcess")
        deploy = (TOOLS / "addon_deploy.py").read_bytes().decode("utf-8")
        self.assertEqual(deploy.count('"IMAGENAME eq Wow.exe"'), 1)
        self.assertEqual(deploy.count('b"Wow.exe" in'), 1)
        (self.repo / "tools" / "addon_deploy.py").write_bytes(      # 게임 프로세스 이름만 바꾼 사본(이 PC 의 실제 Wow.exe 와 무관하게 같은 결과)
            deploy.replace('"IMAGENAME eq Wow.exe"', '"IMAGENAME eq WowAskTestNoSuchProcess.exe"').replace('b"Wow.exe" in', 'b"WowAskTestNoSuchProcess.exe" in').encode("utf-8"))
        (self.repo / "tools" / "wowf_ask" / "wask").mkdir()
        for f in ("__init__.py", "slots.py", "wask_paths.py", "host.py"):
            shutil.copy2(HERE / "wask" / f, self.repo / "tools" / "wowf_ask" / "wask" / f)
        shutil.copytree(REPO / "dev" / "WowAsk", self.repo / "dev" / "WowAsk", ignore=shutil.ignore_patterns("tests", "__pycache__"))
        self.game = self.td / "game"
        self.addons = self.game / "Interface" / "AddOns"
        self.addons.mkdir(parents=True)

    def copy_script(self, name, process):
        """스크립트 사본의 게임 프로세스 이름만 바꾼다(PC 에서 실제 Wow.exe 가 켜져 있어도 시험이 같은 결과를 내도록). 나머지는 그대로다."""
        src = (HERE / name).read_bytes().decode("utf-8")
        self.assertEqual(src.count("Get-Process -Name 'Wow' "), 1, name)
        dst = self.repo / "tools" / "wowf_ask" / name
        dst.write_bytes(src.replace("Get-Process -Name 'Wow' ", f"Get-Process -Name '{process}' ").encode("utf-8"))

    def test_scripts_stop_when_the_game_process_exists(self):
        """게임 프로세스가 있으면 두 스크립트 모두 멈춘다(실행 중인 powershell 을 게임으로 본다)."""
        for name in ("install.ps1", "uninstall.ps1"):
            self.copy_script(name, "powershell")
            r = self.ps(name)
            self.assertNotEqual(r.returncode, 0, name)
            self.assertIn("Wow.exe", r.stdout + r.stderr)
        self.assertEqual(sorted(p.name for p in self.addons.iterdir()), [])

    def ps(self, script, *args):
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(self.repo / "tools" / "wowf_ask" / script),
                            "-GameRoot", str(self.game), *args], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
        return r

    def test_default_installs_the_dev_variant_and_uninstall_removes_only_ours(self):
        r = self.ps("install.ps1")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue((self.addons / "WowAsk-dev" / "WowAsk-dev.toc").is_file())
        self.assertFalse((self.addons / "WowAsk").exists())
        self.assertEqual(len([p for p in self.addons.iterdir() if p.name.startswith("WowAskDevSlot")]), 256)
        self.assertTrue((self.repo / "dev" / "WowAskDevSlots" / "WowAskDevSlot001" / "Data.lua").is_file())
        self.assertFalse((self.repo / "dev" / "WowAskSlots").exists())
        self.assertIn("python -X utf8 -m wask serve", r.stdout)
        self.assertNotIn("--variant prod", r.stdout)
        # 남의 것: 저장소 밖을 가리키는 연결과 표시 없는 폴더
        foreign = self.td / "foreign"
        foreign.mkdir()
        shutil.rmtree(self.addons / "WowAskDevSlot200") if not (self.addons / "WowAskDevSlot200").is_symlink() and not os.path.isjunction(self.addons / "WowAskDevSlot200") else os.rmdir(self.addons / "WowAskDevSlot200")
        import _winapi
        _winapi.CreateJunction(str(foreign), str(self.addons / "WowAskDevSlot200"))
        (self.addons / "WowfAsk").mkdir()
        (self.addons / "WowfAsk" / "keep.txt").write_text("x", encoding="utf-8")
        # 저장소 경로를 접두로 갖는 형제 폴더(`repo2`)와 저장소 안이지만 dev·data 밖(`tools`)을 가리키는 연결도 지우지 않는다
        sibling = self.td / "repo2" / "x"
        sibling.mkdir(parents=True)
        dev2 = self.repo / "dev2" / "x"                     # 접두만 같은 형제(`dev2`)
        dev2.mkdir(parents=True)
        for name, target in (("WowAskDevSlot201", sibling), ("WowAskDevSlot202", self.repo / "tools" / "wowf_ask"), ("WowAskDevSlot203", dev2)):
            for old in (self.addons / name,):
                if os.path.isjunction(old):
                    os.rmdir(old)
                elif old.exists():
                    shutil.rmtree(old)
            _winapi.CreateJunction(str(target), str(self.addons / name))
        u = self.ps("uninstall.ps1")
        self.assertEqual(u.returncode, 0, u.stdout + u.stderr)
        left = sorted(p.name for p in self.addons.iterdir())
        self.assertEqual(left, ["WowAskDevSlot200", "WowAskDevSlot201", "WowAskDevSlot202", "WowAskDevSlot203", "WowfAsk"])
        self.assertTrue(foreign.is_dir() and sibling.is_dir())
        self.assertTrue((self.repo / "tools" / "wowf_ask" / "uninstall.ps1").is_file())
        self.assertTrue((self.addons / "WowfAsk" / "keep.txt").is_file())
        self.assertTrue((self.repo / "dev" / "WowAsk" / "WowAsk.toc").is_file())            # 원본은 그대로
        self.assertTrue((self.repo / "dev" / "WowAskDevSlots" / "WowAskDevSlot001" / "Data.lua").is_file())

    def test_prod_variant_links_the_checkout_as_WowAsk(self):
        r = self.ps("install.ps1", "-Variant", "prod")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue((self.addons / "WowAsk" / "WowAsk.toc").is_file())
        self.assertTrue((self.addons / "WowAskSlot001").exists())
        self.assertFalse((self.addons / "WowAsk-dev").exists())
        self.assertIn("--variant prod", r.stdout)
        u = self.ps("uninstall.ps1")
        self.assertEqual(u.returncode, 0, u.stdout + u.stderr)
        self.assertEqual(list(self.addons.iterdir()), [])

    def test_install_warns_but_does_not_block_when_the_old_release_links_remain(self):
        import _winapi
        _winapi.CreateJunction(str(self.repo / "dev" / "WowAsk"), str(self.addons / "WowAsk"))
        r = self.ps("install.ps1")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("uninstall.ps1", r.stdout + r.stderr)                     # 경고가 uninstall.ps1 을 가리킨다(콘솔 인코딩 때문에 한글 대신 이름으로 확인)
        self.assertTrue((self.addons / "WowAsk-dev" / "WowAsk-dev.toc").is_file())
        u = self.ps("uninstall.ps1")
        self.assertEqual(u.returncode, 0, u.stdout + u.stderr)
        self.assertEqual(list(self.addons.iterdir()), [])

    def test_whatif_writes_nothing(self):
        r = self.ps("install.ps1", "-WhatIf")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(list(self.addons.iterdir()), [])
        self.assertFalse((self.repo / "dev" / "WowAskDevSlots").exists())

    def test_existing_foreign_folder_is_not_overwritten(self):
        (self.addons / "WowAsk-dev").mkdir()
        (self.addons / "WowAsk-dev" / "mine.txt").write_text("x", encoding="utf-8")
        r = self.ps("install.ps1")
        self.assertNotEqual(r.returncode, 0)
        self.assertTrue((self.addons / "WowAsk-dev" / "mine.txt").is_file())


class ServerHeaderTest(unittest.TestCase):
    def test_server_header_is_the_service_name(self):
        import types
        from wask import dashboard_server as ds
        for name in ("WowAskService", "WowAskService-dev"):
            h = object.__new__(ds.Handler)
            h.server = types.SimpleNamespace(svc=types.SimpleNamespace(service_name=name))
            self.assertEqual(h.version_string(), name)
        h = object.__new__(ds.Handler)
        h.server = types.SimpleNamespace(svc=object())
        self.assertEqual(h.version_string(), "WowAskService")


class SlotsDefaultRootTest(unittest.TestCase):
    """슬롯 기본 폴더와 슬롯 이름 접두가 항상 같은 변형이다(`SlotStore()`, `wask.slots` 명령)."""

    def test_default_root_and_name_prefix_agree_for_both_variants(self):
        import addon_deploy
        for v in ("prod", "dev"):
            store = sl.SlotStore(variant=v)
            self.assertEqual(store.root, sl.default_root(v))
            self.assertEqual(store.root.name, addon_deploy.names(v)["slots_dir"])
            self.assertTrue(store.dir(1).name.startswith(addon_deploy.names(v)["slot_prefix"]), store.dir(1))
        self.assertEqual(sl.SlotStore().root, sl.DEFAULT_ROOT)
        self.assertEqual(sl.DEFAULT_ROOT.name, "WowAskSlots")
        self.assertEqual(sl.SlotStore().dir(1).name, "WowAskSlot001")

    def test_cli_default_root_follows_the_variant(self):
        with tempfile.TemporaryDirectory() as d:
            for v, folder, first in (("dev", "WowAskDevSlots", "WowAskDevSlot001"), ("prod", "WowAskSlots", "WowAskSlot001")):
                fake = lambda variant, d=d: Path(d) / ("WowAskDevSlots" if variant == "dev" else "WowAskSlots")     # noqa: E731
                with mock.patch.object(sl, "default_root", fake), contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(sl.main(["init", "--variant", v]), 0)
                self.assertTrue((Path(d) / folder / first / "Data.lua").is_file(), (v, list(Path(d).iterdir())))
            self.assertEqual(sorted(p.name for p in Path(d).iterdir()), ["WowAskDevSlots", "WowAskSlots"])
            self.assertFalse((Path(d) / "WowAskDevSlots" / "WowAskSlot001").exists())      # dev 폴더에 정식 이름 슬롯이 생기지 않는다
            self.assertFalse((Path(d) / "WowAskSlots" / "WowAskDevSlot001").exists())

    def test_cli_default_variant_is_prod_and_root_is_not_forced(self):
        with mock.patch.object(sl, "SlotStore") as store, contextlib.redirect_stdout(io.StringIO()):
            sl.main(["init"])
        store.assert_called_once_with(None, variant="prod")


class VariantSourceTest(unittest.TestCase):
    def test_source_of_the_variant(self):
        self.assertEqual(wp.variant_source("prod", "dev", {"WASK_VARIANT": "dev"}), ("prod", "option"))
        self.assertEqual(wp.variant_source(None, "dev", {"WASK_VARIANT": "prod"}), ("prod", "env"))
        self.assertEqual(wp.variant_source(None, "dev", {}), ("dev", "default"))
        self.assertEqual(wp.variant_source("", "installed", {"WASK_VARIANT": " "}), ("prod", "default"))
        with self.assertRaises(ValueError):
            wp.variant_source("beta", "dev", {})


class HeldByTest(unittest.TestCase):
    def test_probe_is_read_only_and_sees_the_holder(self):
        with tempfile.TemporaryDirectory() as d:
            lock = Path(d) / "x" / "service.lock"
            self.assertIsNone(si.held_by(lock))
            self.assertFalse(lock.parent.exists())                    # 만들지 않는다
            with si.InstanceLock(lock, "WowAskService", "prod"):
                info = si.held_by(lock)
                self.assertEqual((info["name"], info["variant"], info["pid"]), ("WowAskService", "prod", os.getpid()))
            self.assertIsNone(si.held_by(lock))                       # 푼 뒤에는 없다
            before = lock.read_bytes()
            si.held_by(lock)
            self.assertEqual(lock.read_bytes(), before)               # 파일 내용을 바꾸지 않는다

    def test_probe_does_not_take_the_lock_on_windows(self):
        """Windows 의 확인은 잠금을 잡지 않는다(잡으면 그 순간 시작하는 서비스가 거짓으로 충돌한다)."""
        if os.name != "nt":
            self.skipTest("Windows 전용 방식")
        with tempfile.TemporaryDirectory() as d:
            lock = Path(d) / "service.lock"
            with si.InstanceLock(lock, "WowAskService", "prod"):
                with mock.patch.object(si, "_try_lock", side_effect=AssertionError("확인이 잠금을 잡았다")):
                    self.assertEqual(si.held_by(lock)["pid"], os.getpid())
            with mock.patch.object(si, "_try_lock", side_effect=AssertionError("확인이 잠금을 잡았다")):
                self.assertIsNone(si.held_by(lock))

    def test_acquire_retries_a_short_conflict_but_a_real_second_start_still_fails(self):
        calls = []

        def flaky(n_fail):
            def fn(fd):
                calls.append(1)
                return len(calls) > n_fail
            return fn
        with tempfile.TemporaryDirectory() as d, mock.patch.object(si, "ACQUIRE_RETRIES", 3), mock.patch.object(si.time, "sleep"):
            lock = Path(d) / "service.lock"
            with mock.patch.object(si, "_try_lock", flaky(3)):                       # 읽는 쪽이 잠깐 잡은 경우: 3번째 재시도에서 얻는다
                l = si.InstanceLock(lock, "WowAskService", "prod").acquire()
            l.release()
            self.assertEqual(len(calls), 4)
            calls.clear()
            with mock.patch.object(si, "_try_lock", flaky(99)):                      # 진짜 이중 시작: 재시도 뒤에도 AlreadyRunning
                with self.assertRaises(si.AlreadyRunning):
                    si.InstanceLock(lock, "WowAskService", "prod").acquire()
            self.assertEqual(len(calls), 4)                                           # 첫 시도 + 재시도 3회, 그 이상 기다리지 않는다

    def test_parallel_probes_never_make_a_start_fail(self):
        """한 프로세스가 held_by 를 반복하는 동안 다른 프로세스가 acquire/release 를 반복해도 AlreadyRunning 이 한 번도 나지 않는다."""
        with tempfile.TemporaryDirectory() as d:
            lock = Path(d) / "service.lock"
            head = "import sys, time; sys.path.insert(0, sys.argv[1]); import wask.single_instance as si"
            code_probe = chr(10).join([head, "end = time.time() + float(sys.argv[3]); n = 0",
                                       "while time.time() < end:", "    si.held_by(sys.argv[2]); n += 1", "print(n)"])
            code_start = chr(10).join([head, "end = time.time() + float(sys.argv[3]); ok = bad = 0",
                                       "while time.time() < end:", "    try:",
                                       "        l = si.InstanceLock(sys.argv[2], 'WowAskService', 'prod').acquire(); l.release(); ok += 1",
                                       "    except si.AlreadyRunning:", "        bad += 1", "print(ok, bad)"])
            env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
            lock.write_bytes(b"L")                                                    # 파일이 있어야 확인이 판정한다
            a = subprocess.Popen([sys.executable, "-c", code_probe, str(HERE), str(lock), "2.5"], stdout=subprocess.PIPE, text=True, env=env)
            b = subprocess.Popen([sys.executable, "-c", code_start, str(HERE), str(lock), "2.5"], stdout=subprocess.PIPE, text=True, env=env)
            probes = int(a.communicate(timeout=60)[0])
            ok, bad = map(int, b.communicate(timeout=60)[0].split())
            self.assertGreater(probes, 50)
            self.assertGreater(ok, 20)
            self.assertEqual(bad, 0, f"확인 {probes}회 중 시작 {ok + bad}회에서 거짓 충돌 {bad}회")

    def test_unopenable_location_raises_lock_unavailable(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "service.lock").mkdir()
            with self.assertRaises(si.LockUnavailable) as cm:
                si.InstanceLock(Path(d) / "service.lock", "WowAskService", "prod").acquire()
            self.assertIn("service.lock", str(cm.exception))


class ForeignMarkerWarningTest(unittest.TestCase):
    """상대 변형의 프레임만 보이는 서비스는 한 번 경고한다. 양쪽 애드온이 함께 떠 있으면(자기 프레임도 온다) 경고하지 않는다."""

    def make(self, variant):
        td = Path(tmp_root("wask_foreign_"))
        self.addCleanup(lambda: shutil.rmtree(td, onerror=til._rm_readonly))
        game = td / "game"
        (game / "Logs").mkdir(parents=True)
        (game / "Logs" / "General.log").write_text("", encoding="utf-8")
        store = sl.SlotStore(td / "s", variant=variant)
        store.init()
        out: list = []
        svc = sv.AskService(game, store, sv.Cache(td / "c.json"), sv.CostLog(td / "k.jsonl"), ask_fn=sv.make_fake_ask(delay=0.0), log=out.append)
        self.addCleanup(svc.stop)
        return svc, out

    @staticmethod
    def frame(variant, n=1, kind="PUMP"):
        return f"{til.ts()}  [N][Lua] {sv.encode_frame('Sid00001', n, kind, {'n': n} if kind == 'PUMP' else {}, variant=variant)}"

    def test_warns_once_when_only_the_other_variants_frames_appear(self):
        svc, out = self.make("prod")
        svc.handle_line(self.frame("dev"))
        svc._check_foreign_marker()
        self.assertEqual([x for x in out if "경고" in x], [])        # 유예 시간 안에는 경고하지 않는다
        svc._first_foreign_t -= sv.FOREIGN_GRACE_S + 1
        svc._check_foreign_marker()
        svc._check_foreign_marker()
        warns = [x for x in out if "경고" in x]
        self.assertEqual(len(warns), 1, out)
        self.assertIn("WFD 프레임만 보이고 WFA 프레임은 없습니다", warns[0])
        self.assertIn("WowAskService 라서", warns[0])
        self.assertIn("--variant dev", warns[0])
        self.assertEqual(svc.stats["frames"], 0)                      # 상대 프레임은 처리하지 않는다

    def test_dev_service_warns_about_wfa_frames_too(self):
        svc, out = self.make("dev")
        svc.handle_line(self.frame("prod"))
        svc._first_foreign_t -= sv.FOREIGN_GRACE_S + 1
        svc._check_foreign_marker()
        self.assertTrue(any("WFA 프레임만 보이고 WFD 프레임은 없습니다" in x for x in out), out)

    def test_no_warning_when_own_frames_arrive(self):
        svc, out = self.make("prod")
        svc.handle_line(self.frame("dev"))
        svc.handle_line(self.frame("prod", 1))
        svc._first_foreign_t = (svc._first_foreign_t or time.time()) - sv.FOREIGN_GRACE_S - 1
        svc._check_foreign_marker()
        self.assertEqual([x for x in out if "경고" in x], [])
        self.assertEqual(svc.stats["frames"], 1)

    def test_a_line_with_both_markers_is_not_foreign(self):
        svc, out = self.make("prod")
        svc.handle_line(self.frame("dev") + " " + self.frame("prod", 2))
        self.assertIsNone(svc._first_foreign_t)


def _free_run(n: int) -> int:
    """연속한 빈 포트 n 개의 시작 번호(시험용 범위)."""
    for _ in range(50):
        probe = socket.socket()
        probe.bind(("127.0.0.1", 0))
        base = probe.getsockname()[1]
        probe.close()
        held = []
        try:
            for k in range(n):
                s = socket.socket()
                s.bind(("127.0.0.1", base + k))
                held.append(s)
        except OSError:
            continue
        finally:
            for s in held:
                s.close()
        return base
    raise unittest.SkipTest("연속한 빈 포트를 찾지 못했다")


class PortsTest(unittest.TestCase):
    """대시보드(FE 전용) 포트: 18000 부터 비어 있는 첫 포트, bind 한 소켓을 그대로 넘긴다."""

    def test_range_constants(self):
        self.assertEqual((wports.FIRST_PORT, wports.LAST_PORT), (18000, 19999))

    def _scripted_bind(self, free_from):
        """_bind 를 흉내 낸다: free_from 이상의 포트만 bind 에 성공한다. 이 PC 의 실제 18000번대 점유와 무관하게 탐색 순서를 단언한다."""
        tried = []

        def fake(port, host):
            tried.append(port)
            if port < free_from:
                raise OSError("busy")
            return mock.Mock(name=f"sock{port}")
        return tried, fake

    def test_search_goes_18000_then_19000_range_in_order(self):
        tried, fake = self._scripted_bind(18000)
        with mock.patch.object(wports, "_bind", fake):
            wports.acquire()
        self.assertEqual(tried, [18000])                                           # 비어 있으면 18000
        tried, fake = self._scripted_bind(18003)
        with mock.patch.object(wports, "_bind", fake):
            wports.acquire()
        self.assertEqual(tried, [18000, 18001, 18002, 18003])
        tried, fake = self._scripted_bind(19000)                                  # 18000번대가 모두 점유되면 19000 으로 이어진다
        with mock.patch.object(wports, "_bind", fake):
            wports.acquire()
        self.assertEqual(tried, list(range(18000, 19001)))
        tried, fake = self._scripted_bind(19999)
        with mock.patch.object(wports, "_bind", fake):
            wports.acquire()
        self.assertEqual(tried[-1], 19999)
        self.assertEqual(tried, list(range(18000, 20000)))

    def test_exhausting_both_ranges_errors_after_trying_every_port(self):
        tried, fake = self._scripted_bind(20000)
        with mock.patch.object(wports, "_bind", fake), self.assertRaises(wports.PortUnavailable) as cm:
            wports.acquire()
        self.assertEqual(tried, list(range(18000, 20000)))                         # 20000 은 시도하지 않는다
        self.assertIn("18000~19999", str(cm.exception))

    def test_real_auto_port_is_in_the_search_range(self):
        s = wports.acquire()
        try:
            self.assertTrue(18000 <= s.getsockname()[1] <= 19999)
        finally:
            s.close()

    def test_auto_skips_occupied_ports_in_order(self):
        base = _free_run(4)
        a = wports.acquire("auto", first=base, last=base + 3)
        b = wports.acquire("auto", first=base, last=base + 3)
        try:
            self.assertEqual((a.getsockname()[1], b.getsockname()[1]), (base, base + 1))      # 앞 포트가 점유되어 있으면 다음 포트
            c = wports.acquire("auto", first=base, last=base + 3)
            self.assertEqual(c.getsockname()[1], base + 2)
            c.close()
            a.close()                                                                          # 비워지면 다시 가장 낮은 포트
            d = wports.acquire("auto", first=base, last=base + 3)
            self.assertEqual(d.getsockname()[1], base)
            d.close()
        finally:
            a.close()
            b.close()

    def test_the_returned_socket_holds_the_port(self):
        """검사 뒤 bind 하는 경합이 없다: 받은 소켓이 포트를 쥐고 있어 다른 시도가 그 포트를 얻지 못한다."""
        base = _free_run(2)
        s = wports.acquire("auto", first=base, last=base)
        try:
            with self.assertRaises(wports.PortUnavailable):
                wports.acquire(base)
            with self.assertRaises(wports.PortUnavailable) as cm:
                wports.acquire("auto", first=base, last=base)
            self.assertIn("모두 사용 중", str(cm.exception))        # 상한까지 모두 점유면 명확한 오류
        finally:
            s.close()

    def test_fixed_port_errors_when_busy_and_zero_is_ephemeral(self):
        busy = socket.socket()
        busy.bind(("127.0.0.1", 0))
        try:
            with self.assertRaises(wports.PortUnavailable) as cm:
                wports.acquire(busy.getsockname()[1])
            self.assertIn(str(busy.getsockname()[1]), str(cm.exception))
        finally:
            busy.close()
        s = wports.acquire(0)
        try:
            self.assertGreater(s.getsockname()[1], 0)
        finally:
            s.close()

    def test_parse(self):
        self.assertEqual(wports.parse_port_arg("auto"), "auto")
        self.assertEqual(wports.parse_port_arg(" AUTO "), "auto")
        self.assertEqual((wports.parse_port_arg("0"), wports.parse_port_arg("18500"), wports.parse_port_arg(7)), (0, 18500, 7))
        for bad in ("abc", "-1", "65536", "", "1.5"):
            with self.assertRaises(ValueError):
                wports.parse_port_arg(bad)

    def test_dashboard_server_takes_the_bound_socket(self):
        import types
        import urllib.request
        import wask.dashboard_server as ds
        sock = wports.acquire(0)
        port = sock.getsockname()[1]
        svc = types.SimpleNamespace(state=lambda: {"ok": 1}, service_name="WowAskService")
        srv = ds.start(svc, sock=sock)
        try:
            self.assertEqual(srv.server_address[1], port)
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/state", timeout=5) as r:
                self.assertEqual(json.loads(r.read().decode("utf-8")), {"ok": 1})
                self.assertEqual(r.headers["Server"], "WowAskService")
        finally:
            ds.stop(srv)

    def test_exhausted_range_is_a_clean_exit_code(self):
        base = _free_run(1)
        held = wports.acquire("auto", first=base, last=base)
        try:
            with tempfile.TemporaryDirectory() as d, mock.patch.object(wports, "FIRST_PORT", base), mock.patch.object(wports, "LAST_PORT", base), \
                    contextlib.redirect_stdout(io.StringIO()) as out:
                code = sv.main(["--fake", "--repo", d, "--game-root", d, "--no-wowdb", "--no-local", "--no-collect"])
            self.assertEqual(code, sv.EXIT_PORT_UNAVAILABLE)
            self.assertIn("모두 사용 중", out.getvalue())
        finally:
            held.close()


class ServiceInfoTest(unittest.TestCase):
    """service.json: FE 가 실행마다 바뀌는 포트를 아는 계약. 락을 쥔 동안만 유효하다."""

    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.paths = wp.Paths.dev(self.td.name, variant="dev")
        self.paths.lock.parent.mkdir(parents=True)

    def test_location_is_next_to_the_lock(self):
        self.assertEqual(service_info.info_path(self.paths), self.paths.lock.with_name("service.json"))
        self.assertEqual(self.paths.info_file, service_info.info_path(self.paths))
        inst = wp.Paths.installed("R", Path(self.td.name) / "u")
        self.assertEqual(inst.info_file, Path(self.td.name) / "u" / "service.json")

    def test_write_read_remove(self):
        self.assertIsNone(service_info.read(self.paths))
        with si.InstanceLock(self.paths.lock, "WowAskService-dev", "dev") as lock:
            self.assertIsNone(service_info.read(self.paths))                   # 아직 쓰기 전
            service_info.write(self.paths, started=lock.started, port=18007, version="1.2")
            d = service_info.read(self.paths)
            self.assertEqual((d["service"], d["variant"], d["port"], d["url"], d["pid"], d["version"]),
                             ("WowAskService-dev", "dev", 18007, "http://127.0.0.1:18007/", os.getpid(), "1.2"))
            self.assertEqual(d["started"], lock.started)
            self.assertEqual(sorted(p.name for p in self.paths.lock.parent.iterdir() if p.name != "service.lock"), ["service.json"])   # 임시 파일이 남지 않는다
            service_info.remove(self.paths, started=lock.started + 1)           # 다른 실행의 파일은 지우지 않는다
            self.assertIsNotNone(service_info.read(self.paths))
            service_info.remove(self.paths, lock.started)
            self.assertIsNone(service_info.read(self.paths))
            self.assertFalse(service_info.info_path(self.paths).exists())

    def test_stale_file_is_invalid_by_lock_not_by_pid(self):
        with si.InstanceLock(self.paths.lock, "WowAskService-dev", "dev") as lock:
            service_info.write(self.paths, started=lock.started, port=18007, version="1")
        # 서비스가 강제 종료되어 파일이 남았다: 락이 풀려 있으면 무효
        self.assertTrue(service_info.info_path(self.paths).is_file())
        self.assertIsNone(service_info.read(self.paths))
        # 새 서비스가 락을 쥐었지만 아직 쓰기 전이면 이전 실행의 파일은 무효(started 가 다르다)
        # macOS 에서는 같은 밀리초 안에 다시 락을 쥘 수 있다.
        with mock.patch.object(si.time, "time", return_value=lock.started):
            for _ in range(3):
                with si.InstanceLock(self.paths.lock, "WowAskService-dev", "dev") as lock2:
                    self.assertNotEqual(lock2.started, json.loads(service_info.info_path(self.paths).read_text(encoding="utf-8"))["started"])
                    self.assertIsNone(service_info.read(self.paths))
                    service_info.write(self.paths, started=lock2.started, port=18007, version="1")

    def test_dashboard_off_has_no_port(self):
        with si.InstanceLock(self.paths.lock, "WowAskService-dev", "dev") as lock:
            service_info.write(self.paths, started=lock.started, port=None, version="1")
            d = service_info.read(self.paths)
            self.assertIsNone(d["port"])
            self.assertIsNone(d["url"])

    def test_write_is_atomic(self):
        with si.InstanceLock(self.paths.lock, "WowAskService-dev", "dev") as lock:
            service_info.write(self.paths, started=lock.started, port=18001, version="1")
            with mock.patch.object(service_info.os, "replace", side_effect=OSError("disk")):
                with self.assertRaises(OSError):
                    service_info.write(self.paths, started=lock.started, port=18002, version="1")
            self.assertEqual(service_info.read(self.paths)["port"], 18001)       # 쓰다 실패해도 이전 파일은 온전하다
            self.assertEqual(sorted(p.name for p in self.paths.lock.parent.iterdir() if p.name != "service.lock"), ["service.json"])


class ConsoleTitleTest(unittest.TestCase):
    """콘솔 제목은 콘솔(tty)에 붙어 있을 때만 바꾼다."""

    class _Stream:
        def __init__(self, tty):
            self.tty = tty

        def isatty(self):
            return self.tty

    def _run(self, out_tty, err_tty, serving=True):
        import types
        fake = types.SimpleNamespace(windll=types.SimpleNamespace(kernel32=types.SimpleNamespace(SetConsoleTitleW=mock.Mock())))
        with mock.patch.dict(sys.modules, {"ctypes": fake}), mock.patch.object(sv.os, "name", "nt"),                 mock.patch.object(sys, "stdout", self._Stream(out_tty)), mock.patch.object(sys, "stderr", self._Stream(err_tty)):
            sv._set_console_title("WowAskService-dev", serving)
        return fake.windll.kernel32.SetConsoleTitleW

    def test_title_is_set_only_on_a_console(self):
        self.assertEqual(self._run(True, False).call_args_list, [mock.call("WowAskService-dev")])
        self.assertEqual(self._run(False, True).call_args_list, [mock.call("WowAskService-dev")])
        self.assertFalse(self._run(False, False).called)                       # 파이프·파일: ctypes 를 건드리지 않는다
        self.assertFalse(self._run(True, True, serving=False).called)         # 서비스를 돌리지 않는 실행(forget 등)

    def test_streams_without_isatty_are_not_a_console(self):
        with mock.patch.object(sys, "stdout", None), mock.patch.object(sys, "stderr", object()):
            self.assertFalse(sv._attached_to_console())


class CliVariantTest(unittest.TestCase):
    """wask doctor / install 의 변형 표기(프로세스 없이)."""

    def test_doctor_reports_service_name_and_default_port(self):
        import wask.cli as cli
        import argparse
        with tempfile.TemporaryDirectory() as d:
            a = argparse.Namespace(resource_dir=None, data_dir=d, variant=None, game_root=str(Path(d) / "nogame"), port=None, json=False)
            out = {c["name"]: c for c in cli.doctor_checks(a)}
            self.assertIn("WowAskService-dev", out["서비스"]["detail"])
            self.assertIn("18000", out["대시보드 포트"]["detail"])        # 서비스가 없으면 자동 범위를 안내한다
            self.assertIn("--variant dev", out["슬롯"]["fix"])
            a.variant = "prod"
            out = {c["name"]: c for c in cli.doctor_checks(a)}
            self.assertIn("WowAskService(", out["서비스"]["detail"])
            self.assertIn("18000", out["대시보드 포트"]["detail"])
            a.variant = "beta"
            self.assertEqual([c["state"] for c in cli.doctor_checks(a)], ["fail"])

    def test_doctor_service_line_uses_the_lock_and_shows_the_holder(self):
        import wask.cli as cli
        import argparse
        with tempfile.TemporaryDirectory() as d:
            a = argparse.Namespace(resource_dir=None, data_dir=d, variant=None, game_root=str(Path(d) / "nogame"), port=None, json=False)
            self.assertIn("실행 중 아님", {c["name"]: c for c in cli.doctor_checks(a)}["서비스"]["detail"])
            with si.InstanceLock(Path(d) / "service.lock", "WowAskService", "prod"):          # 같은 쓰기 위치를 정식이 쥐고 있다
                detail = {c["name"]: c for c in cli.doctor_checks(a)}["서비스"]["detail"]
            self.assertIn("실행 중(WowAskService, 변형 prod", detail)
            self.assertIn(f"pid {os.getpid()}", detail)
            self.assertIn("점검의 변형(dev)과 다릅니다", detail)
            a.variant = "prod"
            with si.InstanceLock(Path(d) / "service.lock", "WowAskService", "prod"):
                detail = {c["name"]: c for c in cli.doctor_checks(a)}["서비스"]["detail"]
            self.assertNotIn("다릅니다", detail)

    def test_install_hint_in_a_checkout_names_the_variants_slots(self):
        import wask.cli as cli
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()) as out:
            a = cli.build_parser().parse_args(["install", "--data-dir", d])
            with mock.patch.object(cli.wask_paths, "packaged_resource_dir", return_value=None), mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop(wp.ENV_RESOURCE_DIR, None)
                self.assertEqual(cli.cmd_install(a), 2)
        text = out.getvalue()
        self.assertIn("WowAskService-dev", text)
        self.assertIn("--variant dev", text)
        self.assertIn(str(Path(d) / "slots"), text)

    def test_report_has_no_fixed_port_and_finds_the_running_service(self):
        import wask.report as report
        self.assertFalse(hasattr(report, "DEFAULT_PORT"))
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(report.running_port("dev", d))                    # 서비스가 없다
            paths = wp.Paths.dev(d, variant="dev")
            with si.InstanceLock(paths.lock, paths.service_name, "dev") as lock:
                self.assertIsNone(report.running_port("dev", d))                # 락만 있고 상태 파일은 아직 없다
                service_info.write(paths, started=lock.started, port=18123, version="x")
                self.assertEqual(report.running_port("dev", d), 18123)
            self.assertIsNone(report.running_port("dev", d))                    # 서비스가 끝나면(락이 풀리면) 남은 파일은 낡은 것이다
        self.assertIn("<대시보드 포트>", " ".join(report.repro({"qid": "AAAAAA-001"})))

    def test_serve_parser_has_variant_and_port_defaults(self):
        a = sv.build_parser().parse_args([])
        self.assertIsNone(a.variant)
        self.assertEqual(a.dashboard_port, "auto")
        self.assertEqual(sv.build_parser().parse_args(["--variant", "prod", "--dashboard-port", "0"]).dashboard_port, 0)
        self.assertEqual(sv.build_parser().parse_args(["--dashboard-port", "18500"]).dashboard_port, 18500)
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            sv.build_parser().parse_args(["--dashboard-port", "abc"])
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            sv.build_parser().parse_args(["--variant", "beta"])
        self.assertIn("WowAskService-dev", sv.build_parser().format_help())


if __name__ == "__main__":
    unittest.main()
