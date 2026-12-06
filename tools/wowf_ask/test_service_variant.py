"""서비스 변형(정식 WowAskService / dev WowAskService-dev) 시험 (docs/36c 14.6, 14.8).

정식 서비스와 dev 서비스는 같은 PC·같은 General.log 에서 동시에 떠도 서로 충돌하지 않는다. 이 시험이 보는 것:
- 변형 표(표지, 포트, 이름, 슬롯 폴더)가 애드온 쪽 값(`wask.slots.VARIANTS`, `tools/addon_deploy.py`, Core.lua)과 같다
- `parse_frame` 은 자기 변형의 표지만 받고 상대 표지는 무시한다
- 서비스(AskService)는 슬롯 저장소의 변형으로 표지·이름이 정해지고 자기 변형의 프레임만 처리한다
- 변형별 경로(슬롯, 쓰기 위치, 락, sandbox, 포트)가 서로 겹치지 않는다
- 단일 실행 락: 같은 위치의 이중 실행은 거부, 정식과 dev 는 동시 허용, 죽은 프로세스의 낡은 락은 회수된다
- 실제 서비스 프로세스 둘(정식, dev)이 한 General.log 로 동시에 돌고 각자의 질의만 각자의 슬롯·비용 기록에 남긴다

모든 경로·포트(`--dashboard-port 0`)·환경 변수(LOCALAPPDATA, TEMP)를 임시로 돌린다. 실제 :8777/:8778 서비스, 메인 `data/`, 게임 폴더는 건드리지 않는다.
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
import wask.service as sv  # noqa: E402
import wask.single_instance as si  # noqa: E402
import wask.slots as sl  # noqa: E402
import wask.wask_paths as wp  # noqa: E402

PROD_QC, DEV_QC = "PRODQA", "DEVQAB"
BASE_Q = til.BASE_Q


def tmp_root(prefix: str) -> str:
    return tempfile.mkdtemp(prefix=prefix, dir=os.environ.get("WASK_TEST_TMP") or None)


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

    def test_service_names_and_ports(self):
        self.assertEqual(wp.service_name("prod"), "WowAskService")
        self.assertEqual(wp.service_name("dev"), "WowAskService-dev")
        self.assertEqual((wp.default_port("prod"), wp.default_port("dev")), (8777, 8778))
        self.assertEqual(wp.DEFAULT_DASHBOARD_PORT, 8777)
        with self.assertRaises(ValueError):
            wp.default_port("beta")

    def test_dev_slots_folder_matches_addon_deploy(self):
        import addon_deploy
        for v in ("prod", "dev"):
            p = wp.Paths.dev(REPO, variant=v)
            self.assertEqual(p.slots_root.name, addon_deploy.VARIANTS[v]["slots_dir"])
            self.assertEqual(p.slots_root.parent, REPO / "dev")
            self.assertEqual(sl.slot_name(1, v), addon_deploy.names(v)["slot_prefix"] + "001")

    def test_names_are_all_different(self):
        vals = [(i["service"], i["marker"], i["port"], i["app_dir"]) for i in wp.VARIANTS.values()]
        for k in range(4):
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
            self.assertEqual(prod.sandbox_dir, wp.legacy_sandbox_dir())
            self.assertEqual(prod.service_name, "WowAskService")
            self.assertEqual(dev.service_name, "WowAskService-dev")
            self.assertEqual((prod.marker, dev.marker), ("WFA|1|", "WFD|1|"))
            self.assertEqual((prod.default_port, dev.default_port), (8777, 8778))

    def test_dev_default_is_the_dev_variant(self):
        self.assertEqual(wp.Paths.dev().variant, "dev")
        self.assertEqual(wp.Paths.installed("X", "Y").variant, "prod")

    def test_dev_sandbox_is_outside_the_repo_and_per_write_root(self):
        """저장소 안의 폴더는 CLAUDE.md 를 상위에서 읽으므로 쓰지 않는다. 쓰기 루트마다 폴더가 다르다."""
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b, tempfile.TemporaryDirectory() as la:
            with mock.patch.dict(os.environ, {"LOCALAPPDATA": la}):
                pa, pb = wp.Paths.dev(a), wp.Paths.dev(b)
                pd = wp.Paths.dev(a, data_dir=b)
            for p, root in ((pa, a), (pb, b), (pd, b)):
                self.assertTrue(str(p.sandbox_dir).startswith(la), p.sandbox_dir)
                self.assertFalse(str(p.sandbox_dir).startswith(root))
                self.assertEqual(p.sandbox_dir.parent, Path(la) / "wask-dev")
            self.assertNotEqual(pa.sandbox_dir, pb.sandbox_dir)
            self.assertEqual(pb.sandbox_dir, pd.sandbox_dir)      # 같은 쓰기 루트는 같은 폴더(재시작해도 같은 곳)
            self.assertEqual(wp.dev_sandbox_dir(a, environ={"LOCALAPPDATA": la}), pa.sandbox_dir)

    def test_installed_variants_use_separate_user_data_folders(self):
        with tempfile.TemporaryDirectory() as la:
            with mock.patch.dict(os.environ, {"LOCALAPPDATA": la}):
                prod, dev = wp.Paths.installed("R"), wp.Paths.installed("R", variant="dev")
            self.assertEqual(prod.write_root, Path(la) / "wask")
            self.assertEqual(dev.write_root, Path(la) / "wask-dev")
            self.assertEqual(prod.lock, Path(la) / "wask" / "service.lock")
            self.assertEqual(dev.lock, Path(la) / "wask-dev" / "service.lock")
            self.assertEqual(dev.sandbox_dir, Path(la) / "wask-dev" / "sandbox")

    def test_prod_installed_and_dev_checkout_share_no_write_location(self):
        """실제 짝: 정식 = 설치 환경 배치, dev = 개발 체크아웃 배치. 쓰기 위치·락·슬롯·sandbox 가 서로 안에 들어가지 않는다."""
        with tempfile.TemporaryDirectory() as la, tempfile.TemporaryDirectory() as repo:
            with mock.patch.dict(os.environ, {"LOCALAPPDATA": la}):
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
           "PYTHONPATH": str(HERE), "LOCALAPPDATA": str(root / "fake_local"), "TEMP": str(root / "fake_temp"), "TMP": str(root / "fake_temp")}
    for k in ("WASK_RESOURCE_DIR", "WASK_DATA_DIR", "WASK_VARIANT", "WOWF_GAME_ROOT", "SSLKEYLOGFILE"):
        env.pop(k, None)
    (root / "fake_temp").mkdir(parents=True, exist_ok=True)
    (root / "fake_local").mkdir(parents=True, exist_ok=True)
    return env


class LiveProc:
    """`python -m wask.service --fake ...` 를 띄우고 출력 줄을 모은다."""

    def __init__(self, root: Path, game: Path, repo: Path, extra: list, max_seconds: float = 40):
        self.root = root
        self.lines: list = []
        args = [sys.executable, "-B", "-X", "utf8", "-m", "wask.service", "--fake", "--fake-delay", "0", "--game-root", str(game),
                "--repo", str(repo), "--dashboard-port", "0", "--no-wowdb", "--no-local", "--no-collect", "--max-seconds", str(max_seconds), *extra]
        (root / "cwd").mkdir(parents=True, exist_ok=True)
        self.proc = subprocess.Popen(args, cwd=str(root / "cwd"), env=service_env(root), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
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

    def start(self, name: str, extra: list, repo: Path | None = None, root: Path | None = None) -> LiveProc:
        repo = repo or (self.td / name / "repo")
        repo.mkdir(parents=True, exist_ok=True)
        p = LiveProc(root or (self.td / name), self.game, repo, extra)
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

    def test_forget_does_not_take_the_lock(self):
        """삭제만 하는 실행은 서비스가 아니라서 실행 중인 서비스와 함께 돌 수 있다."""
        a = self.start("dev_a", [])
        self.assertTrue(a.wait_for("서비스 시작: WowAskService-dev"), a.text()[-1500:])
        b = self.start("dev_f", ["--forget", "all"], repo=self.td / "dev_a" / "repo", root=self.td / "dev_f")
        self.assertEqual(b.proc.wait(timeout=60), 0, b.text()[-1500:])
        self.assertNotIn("이미 실행 중", b.text())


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
        self.assertTrue(set(ports.values()).isdisjoint({8777, 8778}))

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
            shutil.copy2(HERE / f, self.repo / "tools" / "wowf_ask" / f)
        shutil.copy2(TOOLS / "addon_deploy.py", self.repo / "tools" / "addon_deploy.py")
        (self.repo / "tools" / "wowf_ask" / "wask").mkdir()
        for f in ("__init__.py", "slots.py", "wask_paths.py"):
            shutil.copy2(HERE / "wask" / f, self.repo / "tools" / "wowf_ask" / "wask" / f)
        shutil.copytree(REPO / "dev" / "WowAsk", self.repo / "dev" / "WowAsk", ignore=shutil.ignore_patterns("tests", "__pycache__"))
        self.game = self.td / "game"
        self.addons = self.game / "Interface" / "AddOns"
        self.addons.mkdir(parents=True)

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
        u = self.ps("uninstall.ps1")
        self.assertEqual(u.returncode, 0, u.stdout + u.stderr)
        left = sorted(p.name for p in self.addons.iterdir())
        self.assertEqual(left, ["WowAskDevSlot200", "WowfAsk"])
        self.assertTrue(foreign.is_dir())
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


class CliVariantTest(unittest.TestCase):
    """wask doctor / install 의 변형 표기(프로세스 없이)."""

    def test_doctor_reports_service_name_and_default_port(self):
        import wask.cli as cli
        import argparse
        with tempfile.TemporaryDirectory() as d:
            a = argparse.Namespace(resource_dir=None, data_dir=d, variant=None, game_root=str(Path(d) / "nogame"), port=None, json=False)
            out = {c["name"]: c for c in cli.doctor_checks(a)}
            self.assertIn("WowAskService-dev", out["서비스"]["detail"])
            self.assertIn("8778", out["대시보드 포트"]["detail"])
            self.assertIn("--variant dev", out["슬롯"]["fix"])
            a.variant = "prod"
            out = {c["name"]: c for c in cli.doctor_checks(a)}
            self.assertIn("WowAskService(", out["서비스"]["detail"])
            self.assertIn("8777", out["대시보드 포트"]["detail"])
            a.variant = "beta"
            self.assertEqual([c["state"] for c in cli.doctor_checks(a)], ["fail"])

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

    def test_report_default_port_follows_variant(self):
        import wask.report as report
        self.assertEqual(report.DEFAULT_PORT, 8777)
        self.assertEqual(wp.default_port("dev"), 8778)

    def test_serve_parser_has_variant_and_port_defaults(self):
        a = sv.build_parser().parse_args([])
        self.assertIsNone(a.variant)
        self.assertIsNone(a.dashboard_port)
        self.assertEqual(sv.build_parser().parse_args(["--variant", "prod", "--dashboard-port", "0"]).dashboard_port, 0)
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            sv.build_parser().parse_args(["--variant", "beta"])
        self.assertIn("WowAskService-dev", sv.build_parser().format_help())


if __name__ == "__main__":
    unittest.main()
