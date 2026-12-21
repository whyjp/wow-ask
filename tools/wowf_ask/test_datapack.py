"""데이터 팩 해제·검사(wask/datapack.py)와 `wask` 명령(wask/cli.py)의 시험(docs/36c 4절, 3.3.7, P3b 수용 기준 (5)).

작은 SQLite(meta 표만)를 xz 로 압축한 가짜 읽기 자원을 임시 폴더에 만들어 쓴다(실제 85MB DB 를 풀지 않는다).
해제(처음, 다시 실행, 손상, 잘림, 중간 끊김, 매니페스트 해시 변이), 이전 버전 정리, 스키마 범위, `wask serve` 의 안내와 `--no-local`,
`wask install`, `wask doctor` 를 본다. 실제 wheel 과 설치 환경은 test_wheel.py 가 본다.

python -X utf8 -m unittest tools/wowf_ask/test_datapack.py   (게임·claude 실행 없음)
"""
import contextlib
import hashlib
import io
import json
import lzma
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import wask.cli as cli  # noqa: E402
import wask.datapack as dp  # noqa: E402
import wask.wask_paths as wp  # noqa: E402

REPO = HERE.parent.parent


def make_resource(root: Path, schema: str = "1", rows: int = 50) -> Path:
    """가짜 읽기 자원(`<root>/res/data/{local.sqlite.xz, manifest.json}`)을 만들고 그 폴더를 돌려준다. rows 로 내용(=해시)을 바꾼다."""
    res = root / "res"
    data = res / "data"
    data.mkdir(parents=True, exist_ok=True)
    db = root / f"src-{schema}-{rows}.sqlite"
    if db.exists():
        db.unlink()
    con = sqlite3.connect(str(db))
    con.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
    con.execute("INSERT INTO meta VALUES ('schema', ?)", (schema,))
    con.execute("CREATE TABLE t (i INTEGER)")
    con.executemany("INSERT INTO t VALUES (?)", [(i,) for i in range(rows)])
    con.commit()
    con.close()
    raw = db.read_bytes()
    packed = lzma.compress(raw, format=lzma.FORMAT_XZ, preset=6)
    (data / "local.sqlite.xz").write_bytes(packed)
    man = {"format": dp.MANIFEST_FORMAT, "db": {"file": "local.sqlite", "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)},
           "pack": {"file": "local.sqlite.xz", "sha256": hashlib.sha256(packed).hexdigest(), "bytes": len(packed)},
           "schema": {"meta_schema": schema, "user_version": 0}}
    (data / "manifest.json").write_text(json.dumps(man), encoding="utf-8")
    return res


def manifest(res: Path) -> dict:
    return json.loads((res / "data" / "manifest.json").read_text(encoding="utf-8"))


def write_manifest(res: Path, man: dict) -> None:
    (res / "data" / "manifest.json").write_text(json.dumps(man), encoding="utf-8")


class TmpCase(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="wask_dp_", dir=os.environ.get("WASK_TEST_TMP") or None))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.user = self.root / "user"


class EnsureDbTest(TmpCase):
    def test_first_run_unpacks_and_rerun_is_a_noop(self):
        res = make_resource(self.root)
        man = manifest(res)
        u = dp.ensure_db(res, self.user)
        ver = man["db"]["sha256"][:12]
        self.assertEqual((u.action, u.version), ("unpacked", ver))
        self.assertEqual(u.path, self.user / "db" / ver / "local.sqlite")
        self.assertEqual(hashlib.sha256(u.path.read_bytes()).hexdigest(), man["db"]["sha256"])
        self.assertEqual(u.path, wp.Paths.installed(res, self.user).db_path)        # 서비스가 읽는 위치와 같다
        mtime = u.path.stat().st_mtime_ns
        u2 = dp.ensure_db(res, self.user)
        self.assertEqual(u2.action, "present")
        self.assertEqual(u2.path.stat().st_mtime_ns, mtime)                         # 다시 쓰지 않았다
        self.assertEqual(dp.verify_db(u.path, man), [])
        self.assertEqual([p.name for p in u.path.parent.iterdir()], ["local.sqlite"])   # 임시 파일이 남지 않는다

    def test_wrong_size_unpacked_file_is_replaced(self):
        res = make_resource(self.root)
        u = dp.ensure_db(res, self.user)
        u.path.write_bytes(b"x" * 10)                                                 # 크기가 다른 손상
        self.assertEqual(dp.ensure_db(res, self.user).action, "unpacked")
        self.assertEqual(dp.verify_db(u.path, manifest(res)), [])

    def test_same_size_corruption_is_found_by_verify(self):
        """빠른 경로는 크기만 본다. 바이트 전체 대조는 verify_db(wask doctor)가 한다."""
        res = make_resource(self.root)
        u = dp.ensure_db(res, self.user)
        b = bytearray(u.path.read_bytes())
        b[-1] ^= 0xFF
        u.path.write_bytes(bytes(b))
        self.assertEqual(dp.ensure_db(res, self.user).action, "present")
        self.assertIn("sha256 이 매니페스트와 다릅니다", dp.verify_db(u.path, manifest(res)))

    def _assert_refused(self, res, needle):
        with self.assertRaises(dp.DataPackError) as cm:
            dp.ensure_db(res, self.user)
        self.assertIn(needle, str(cm.exception))
        ver = wp.resource_data_version(res)
        folder = self.user / "db" / ver
        self.assertFalse((folder / "local.sqlite").exists())                          # 대상 파일을 만들지 않는다
        self.assertEqual([p.name for p in folder.iterdir()] if folder.is_dir() else [], [])   # 임시 파일도 남지 않는다

    def test_corrupt_pack_is_refused(self):
        res = make_resource(self.root)
        p = res / "data" / "local.sqlite.xz"
        b = bytearray(p.read_bytes())
        b[len(b) // 2] ^= 0xFF
        p.write_bytes(bytes(b))
        self._assert_refused(res, "압축 데이터가 매니페스트와 다릅니다")

    def test_truncated_pack_with_matching_manifest_is_refused(self):
        """압축본과 매니페스트의 pack 칸이 같이 잘려 있어도(빌드 사고) 풀린 바이트를 db 칸과 대조해 거부한다."""
        res = make_resource(self.root)
        p = res / "data" / "local.sqlite.xz"
        cut = p.read_bytes()[:-40]
        p.write_bytes(cut)
        man = manifest(res)
        man["pack"].update(sha256=hashlib.sha256(cut).hexdigest(), bytes=len(cut))
        write_manifest(res, man)
        with self.assertRaises(dp.DataPackError) as cm:
            dp.ensure_db(res, self.user)
        self.assertRegex(str(cm.exception), "끊겨|풀지 못했습니다")
        self.assertFalse(any((self.user / "db").rglob("*.sqlite")))

    def test_mutated_manifest_db_hash_is_refused(self):
        """변이: 매니페스트의 db.sha256 한 글자를 바꾸면 풀린 바이트와 맞지 않아 거부된다(폴더 이름도 바뀐다)."""
        res = make_resource(self.root)
        man = manifest(res)
        s = man["db"]["sha256"]
        man["db"]["sha256"] = s[:-1] + ("0" if s[-1] != "0" else "1")
        write_manifest(res, man)
        self._assert_refused(res, "풀린 데이터가 매니페스트와 다릅니다")

    def test_mutated_manifest_pack_hash_is_refused(self):
        res = make_resource(self.root)
        man = manifest(res)
        man["pack"]["sha256"] = "0" * 64
        write_manifest(res, man)
        self._assert_refused(res, "압축 데이터가 매니페스트와 다릅니다")

    def test_interrupted_unpack_leaves_no_target_and_rerun_recovers(self):
        """중단 흉내: 쓰다 만 임시 파일만 남은 상태에서 다시 실행하면 임시 파일을 지우고 끝까지 푼다."""
        res = make_resource(self.root)
        ver = wp.resource_data_version(res)
        folder = self.user / "db" / ver
        folder.mkdir(parents=True)
        stale = folder / f"{dp.TMP_PREFIX}12345-deadbeef.tmp"
        stale.write_bytes(b"partial")
        u = dp.ensure_db(res, self.user)
        self.assertEqual(u.action, "unpacked")
        self.assertFalse(stale.exists())
        self.assertEqual(dp.verify_db(u.path, manifest(res)), [])

    def test_failure_in_the_middle_removes_the_temp_file(self):
        res = make_resource(self.root)
        orig = os.replace

        def boom(*a, **k):
            raise OSError("디스크 가득 흉내")
        dp.os.replace = boom
        try:
            with self.assertRaises(dp.DataPackError) as cm:          # OSError 는 안내할 수 있는 DataPackError 로 바뀐다
                dp.ensure_db(res, self.user)
            self.assertIn("디스크 가득 흉내", str(cm.exception))
        finally:
            dp.os.replace = orig
        folder = self.user / "db" / wp.resource_data_version(res)
        self.assertEqual(list(folder.iterdir()), [])

    def test_data_dir_that_is_a_file_becomes_a_datapack_error(self):
        res = make_resource(self.root)
        self.user.write_text("not a folder", encoding="utf-8")
        with self.assertRaises(dp.DataPackError) as cm:
            dp.ensure_db(res, self.user)
        self.assertIn("풀지 못했습니다", str(cm.exception))

    def test_oversized_stream_stops_early(self):
        res = make_resource(self.root)
        man = manifest(res)
        man["db"]["bytes"] = 100                                     # 실제보다 작게: 해제 도중 멈춘다
        write_manifest(res, man)
        self._assert_refused(res, "크기보다 큽니다")

    def test_missing_or_malformed_manifest(self):
        res = make_resource(self.root)
        for bad, needle in (("{", "읽지 못했습니다"), (json.dumps({"format": "x"}), "형식이 맞지 않습니다"),
                            (json.dumps({**manifest(res), "pack": {"file": "../x", "sha256": "0" * 64, "bytes": 1}}), "pack")):
            (res / "data" / "manifest.json").write_text(bad, encoding="utf-8")
            with self.assertRaises(dp.DataPackError) as cm:
                dp.ensure_db(res, self.user)
            self.assertIn(needle, str(cm.exception))
        (res / "data" / "manifest.json").unlink()
        with self.assertRaises(dp.DataPackError) as cm:
            dp.ensure_db(res, self.user)
        self.assertIn("매니페스트가 없습니다", str(cm.exception))

    def test_previous_versions_keep_only_one(self):
        """새 데이터가 오면 이전 버전 하나만 남긴다(롤백용). 데이터 버전 모양이 아닌 폴더는 건드리지 않는다."""
        (self.user / "db" / "current").mkdir(parents=True)
        (self.user / "db" / "notes").mkdir()
        made = []
        for rows in (10, 20, 30):
            res = make_resource(self.root, rows=rows)
            u = dp.ensure_db(res, self.user)
            made.append(u.version)
            os.utime(u.path.parent, (time.time() + rows, time.time() + rows))      # 만든 순서를 수정 시각으로 분명히 한다
        left = sorted(p.name for p in (self.user / "db").iterdir())
        self.assertEqual(left, sorted(["current", "notes", made[1], made[2]]))
        self.assertEqual(u.removed, [made[0]])


class SchemaTest(TmpCase):
    def test_supported_schema_has_no_problem(self):
        res = make_resource(self.root)
        u = dp.ensure_db(res, self.user)
        self.assertEqual(dp.db_schema(u.path), "1")
        self.assertIsNone(dp.schema_problem(u.path))
        self.assertIsNone(dp.schema_problem(self.root / "none.sqlite"))              # 없음은 따로 다룬다

    def test_manifest_schema_out_of_range_is_refused_before_unpacking(self):
        res = make_resource(self.root, schema="999")
        with self.assertRaises(dp.DataPackError) as cm:
            dp.ensure_db(res, self.user)
        self.assertIn("데이터가 프로그램과 맞지 않습니다", str(cm.exception))
        self.assertFalse((self.user / "db").exists())

    def test_db_schema_out_of_range_is_reported(self):
        """매니페스트는 맞는데 DB 의 meta.schema 가 범위 밖(개발 체크아웃의 다른 DB, 손상)."""
        res = make_resource(self.root, schema="999")
        man = manifest(res)
        man["schema"]["meta_schema"] = "1"
        write_manifest(res, man)
        u = dp.ensure_db(res, self.user)
        msg = dp.schema_problem(u.path)
        self.assertIn("데이터가 프로그램과 맞지 않습니다(DB 스키마 999", msg)
        self.assertIn("wask doctor", msg)
        self.assertTrue(any("맞지 않습니다" in x for x in dp.verify_db(u.path, man)))

    def test_repository_datapack_schema_is_supported(self):
        """저장소의 데이터 팩(wheel 에 바이트 그대로 실린다)의 스키마가 이 코드의 범위 안이다(빌드 때 같은 검사)."""
        man = json.loads((REPO / "datapack" / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(man["format"], dp.MANIFEST_FORMAT)
        self.assertIn(man["schema"]["meta_schema"], dp.DB_SCHEMAS)
        self.assertEqual(man["db"]["file"], dp.DB_FILE)


def run_cli(argv, env_extra=None, cwd=None, timeout=120):
    env = {k: v for k, v in os.environ.items() if k not in ("WASK_RESOURCE_DIR", "WASK_DATA_DIR", "PYTHONUTF8", "PYTHONIOENCODING")}
    env.update({"PYTHONDONTWRITEBYTECODE": "1", "PYTHONPATH": str(HERE), **(env_extra or {})})
    return subprocess.run([sys.executable, "-B", "-m", "wask", *argv], cwd=str(cwd or HERE), env=env, capture_output=True,
                          timeout=timeout)


def text(b: bytes) -> str:
    return b.decode("utf-8")      # 명령은 출력을 UTF-8 로 둔다(-X utf8 없이 떠도)


class CliTest(TmpCase):
    def setUp(self):
        super().setUp()
        self.game = self.root / "game"
        (self.game / "Logs").mkdir(parents=True)
        (self.game / "Logs" / "General.log").write_text("", encoding="utf-8")
        (self.game / "Interface" / "AddOns").mkdir(parents=True)
        self.cwd = self.root / "cwd"
        self.cwd.mkdir()

    def serve(self, res, *extra):
        return run_cli(["serve", "--fake", "--fake-delay", "0", "--game-root", str(self.game), "--resource-dir", str(res),
                        "--data-dir", str(self.user), "--no-dashboard", "--no-wowdb", "--max-seconds", "1", *extra], cwd=self.cwd)

    def test_serve_unpacks_and_starts_with_local_db(self):
        res = make_resource(self.root)
        r = self.serve(res)
        out = text(r.stdout) + text(r.stderr)
        self.assertEqual(r.returncode, 0, out[-2000:])
        self.assertIn("데이터 " + wp.resource_data_version(res) + " 를 풀었습니다", out)
        self.assertIn("로컬 DB: 연결", out)
        self.assertNotIn("데이터가 프로그램과 맞지 않습니다", out)
        self.assertTrue(wp.Paths.installed(res, self.user).db_path.is_file())

    def test_serve_with_schema_mismatch_shows_guidance_and_turns_local_off(self):
        """(5) 스키마가 어긋난 데이터: 안내가 뜨고 로컬 DB 를 끈 채 서비스가 시작한다."""
        res = make_resource(self.root, schema="999")
        man = manifest(res)
        man["schema"]["meta_schema"] = "1"                      # 매니페스트는 통과, DB 의 meta.schema 가 범위 밖
        write_manifest(res, man)
        r = self.serve(res)
        out = text(r.stdout) + text(r.stderr)
        self.assertEqual(r.returncode, 0, out[-2000:])
        self.assertIn("데이터가 프로그램과 맞지 않습니다(DB 스키마 999", out)
        self.assertNotIn("로컬 DB: 연결", out)

    def test_serve_with_broken_pack_shows_guidance(self):
        res = make_resource(self.root)
        (res / "data" / "local.sqlite.xz").write_bytes(b"not xz")
        r = self.serve(res)
        out = text(r.stdout) + text(r.stderr)
        self.assertEqual(r.returncode, 0, out[-2000:])
        self.assertIn("압축 데이터가 매니페스트와 다릅니다", out)
        self.assertIn("로컬 DB 기능을 끄고 시작합니다", out)
        self.assertNotIn("로컬 DB: 연결", out)

    def test_serve_with_unwritable_data_dir_falls_back_to_no_local(self):
        """--data-dir 자리에 파일이 있어도 트레이스백 없이 안내 후 --no-local 로 시작한다(36c 4절)."""
        res = make_resource(self.root)
        self.user.write_text("x", encoding="utf-8")
        r = run_cli(["serve", "--fake", "--fake-delay", "0", "--game-root", str(self.game), "--resource-dir", str(res),
                     "--data-dir", str(self.user / "sub"), "--no-dashboard", "--no-wowdb", "--max-seconds", "1",
                     "--no-profiles", "--thread-memory", "off", "--no-query-records"], cwd=self.cwd)
        out = text(r.stdout) + text(r.stderr)
        self.assertIn("풀지 못했습니다", out)
        self.assertIn("로컬 DB 기능을 끄고 시작합니다", out)
        self.assertNotIn("Traceback (most recent call last)", out.split("풀지 못했습니다")[0])

    def test_serve_forget_skips_unpacking(self):
        res = make_resource(self.root)
        r = run_cli(["serve", "--forget", "all", "--resource-dir", str(res), "--data-dir", str(self.user)], cwd=self.cwd)
        out = text(r.stdout) + text(r.stderr)
        self.assertEqual(r.returncode, 0, out[-1500:])
        self.assertNotIn("를 풀었습니다", out)
        self.assertFalse((self.user / "db").exists())

    def test_serve_help_is_the_service_help(self):
        a = run_cli(["serve", "--help"])
        b = subprocess.run([sys.executable, "-B", "-X", "utf8", "-m", "wask.service", "--help"], cwd=str(HERE), capture_output=True)
        self.assertEqual(a.returncode, 0, a.stderr)
        opts = lambda s: sorted(set(re.findall(r"(?<![\w-])--[a-z][\w-]*", text(s))))      # noqa: E731  인자 목록(줄바꿈 위치는 이름 길이에 따라 다르다)
        self.assertGreater(len(opts(b.stdout)), 40)
        self.assertEqual(opts(a.stdout), opts(b.stdout))
        self.assertIn("usage: wask serve", text(a.stdout))
        self.assertIn("--resource-dir", text(a.stdout))

    def need_game_off(self):
        """`wask install` 은 실제 `tasklist` 로 Wow.exe 가 꺼져 있는지 본다. 이 PC 에서 게임이 실행 중이면 이 시험은 의미가 없어 건너뛴다."""
        import wask.addon_link as al
        try:
            running = al.game_running()
        except OSError:
            running = False
        if running:
            self.skipTest("Wow.exe 가 실행 중이라 wask install 시험을 건너뜁니다(게임을 끄고 다시 돌린다)")

    def install_args(self, res, *extra):
        return ["install", "--resource-dir", str(res), "--data-dir", str(self.user), "--game-root", str(self.game), "--no-shortcuts", "--no-start", *extra]

    def test_install_unpacks_and_makes_slots(self):
        self.need_game_off()
        res = make_resource(self.root)
        (res / "addon" / "WowAsk").mkdir(parents=True)
        addons = self.game / "Interface" / "AddOns"
        dry = run_cli(self.install_args(res, "--dry-run"))
        self.assertEqual(dry.returncode, 0, text(dry.stderr))
        self.assertFalse(self.user.exists())                                   # --dry-run 은 아무것도 쓰지 않는다
        self.assertEqual(list(addons.iterdir()), [])
        r = run_cli(self.install_args(res, "--yes"))
        out = text(r.stdout)
        self.assertEqual(r.returncode, 0, out + text(r.stderr))
        self.assertIn("로컬 DB: 풀었습니다", out)
        self.assertTrue(wp.Paths.installed(res, self.user).db_path.is_file())
        self.assertEqual(len(list((self.user / "slots").glob("WowAskSlot*/Data.lua"))), 256)
        self.assertEqual(len(list(addons.iterdir())), 257)                     # 연결 257개(WowAsk 1, 슬롯 256)
        again = run_cli(self.install_args(res, "--yes"))
        self.assertIn("로컬 DB: 이미 있습니다", text(again.stdout))
        self.assertIn("새로 0", text(again.stdout))
        gone = run_cli(["uninstall", "--resource-dir", str(res), "--data-dir", str(self.user), "--yes"])    # 기록의 AddOns 폴더를 쓴다
        self.assertEqual(gone.returncode, 0, text(gone.stdout) + text(gone.stderr))
        self.assertEqual(list(addons.iterdir()), [])
        self.assertEqual(len(list((self.user / "slots").glob("WowAskSlot*/Data.lua"))), 256)    # 데이터와 슬롯은 남는다

    def test_install_without_a_game_folder_stops_before_writing(self):
        self.need_game_off()
        res = make_resource(self.root)
        (res / "addon" / "WowAsk").mkdir(parents=True)
        r = run_cli(["install", "--resource-dir", str(res), "--data-dir", str(self.user), "--game-root", str(self.root / "nowhere"), "--yes", "--no-shortcuts", "--no-start"])
        self.assertEqual(r.returncode, 2, text(r.stdout))
        self.assertIn("AddOns 폴더를 찾지 못했습니다", text(r.stdout))
        self.assertFalse(self.user.exists())

    def test_install_in_dev_checkout_explains_and_does_nothing(self):
        r = run_cli(["install", "--data-dir", str(self.user)])
        self.assertEqual(r.returncode, 2)
        self.assertIn("개발 체크아웃", text(r.stdout))
        self.assertFalse(self.user.exists())

    def doctor(self, res, *extra):
        r = run_cli(["doctor", "--resource-dir", str(res), "--data-dir", str(self.user), "--game-root", str(self.game),
                     "--port", "1", "--json", *extra])
        return r.returncode, {c["name"]: c for c in json.loads(text(r.stdout))}

    def test_doctor_before_and_after_install(self):
        self.need_game_off()
        res = make_resource(self.root)
        (res / "addon" / "WowAsk").mkdir(parents=True)
        code, c = self.doctor(res)
        self.assertEqual(code, 0)                                              # 아직 풀지 않음은 경고(고치는 명령을 보인다)
        self.assertEqual((c["로컬 DB"]["state"], c["로컬 DB"]["fix"]), ("warn", "wask install"))
        self.assertEqual(c["데이터 팩"]["state"], "ok")
        self.assertEqual(c["게임 API 사전"]["state"], "warn")                   # 이 가짜 읽기 자원에는 사전이 없다(없음은 경고)
        r = run_cli(self.install_args(res, "--yes"))
        self.assertEqual(r.returncode, 0, text(r.stdout) + text(r.stderr))
        code, c = self.doctor(res)
        self.assertEqual(code, 0, c)
        self.assertEqual((c["로컬 DB"]["state"], c["슬롯"]["state"]), ("ok", "ok"))
        self.assertEqual(c["애드온 연결"]["state"], "ok")

    def test_doctor_fails_on_corruption_and_schema(self):
        self.need_game_off()
        res = make_resource(self.root)
        (res / "addon" / "WowAsk").mkdir(parents=True)
        r = run_cli(self.install_args(res, "--yes"))
        self.assertEqual(r.returncode, 0, text(r.stdout) + text(r.stderr))
        db = wp.Paths.installed(res, self.user).db_path
        b = bytearray(db.read_bytes())
        b[100] ^= 0xFF
        db.write_bytes(bytes(b))
        code, c = self.doctor(res)
        self.assertEqual((code, c["로컬 DB"]["state"]), (1, "fail"))
        self.assertIn("wask install", c["로컬 DB"]["fix"])
        man = manifest(res)
        man["schema"]["meta_schema"] = "999"
        write_manifest(res, man)
        code, c = self.doctor(res)
        self.assertEqual((code, c["스키마"]["state"]), (1, "fail"))

    def test_doctor_reads_the_addon_link_without_writing(self):
        res = make_resource(self.root)
        addons = self.game / "Interface" / "AddOns"
        code, c = self.doctor(res)
        self.assertEqual(c["애드온 연결"]["state"], "warn")                       # 연결 없음
        target = res / "addon" / "WowAsk"
        target.mkdir(parents=True)
        if sys.platform == "win32":
            made = subprocess.run(["cmd", "/c", "mklink", "/J", str(addons / "WowAsk"), str(target)], capture_output=True)
            self.assertEqual(made.returncode, 0, made.stderr)
        else:
            os.symlink(target, addons / "WowAsk")
        before = sorted(p.name for p in addons.iterdir())
        code, c = self.doctor(res)
        self.assertEqual(c["애드온 연결"]["state"], "warn", c["애드온 연결"])        # WowAsk 하나만 있다: 일부만 있는 경우(슬롯 연결은 wask install)
        self.assertIn("연결 1/257", c["애드온 연결"]["detail"])
        shutil.rmtree(target)                                                 # 대상이 사라진 연결
        code, c = self.doctor(res)
        self.assertEqual((code, c["애드온 연결"]["state"]), (1, "fail"))
        self.assertIn("끊긴 연결", c["애드온 연결"]["detail"])
        self.assertEqual(sorted(p.name for p in addons.iterdir()), before)    # 연결을 지우거나 만들지 않는다

    def test_version_without_utf8_mode(self):
        r = run_cli(["--version"])
        self.assertEqual(text(r.stdout).strip(), f"wask {cli.__version__}")

    def test_bad_arguments_fail_before_unpacking(self):
        """약어·오타 옵션은 서비스 파서가 먼저 거부하고, 데이터 폴더를 만들거나 데이터를 풀지 않는다."""
        res = make_resource(self.root)
        for bad in (["--data", str(self.user)], ["--data-dir", str(self.user), "--no-such-option"]):
            r = run_cli(["serve", "--resource-dir", str(res), *bad, "--fake"], cwd=self.cwd)
            out = text(r.stdout) + text(r.stderr)
            self.assertEqual(r.returncode, 2, out[-1500:])
            self.assertIn("unrecognized arguments", out)
            self.assertNotIn("를 풀었습니다", out)
            self.assertFalse(self.user.exists(), bad)


class DoctorInProcessTest(TmpCase):
    def test_doctor_checks_are_read_only_for_the_data_folder(self):
        res = make_resource(self.root)
        a = SimpleNamespace(resource_dir=str(res), data_dir=str(self.user), game_root=str(self.root / "nogame"), port=1, json=True)
        with contextlib.redirect_stdout(io.StringIO()):
            cli.cmd_doctor(a)
        self.assertFalse(self.user.exists())


if __name__ == "__main__":
    unittest.main()


class ApiCatalogStatusTest(TmpCase):
    """게임 API 사전 점검(wask doctor): 매니페스트가 있으면 sha256·크기를 대조한다(docs/36c 3.3.7)."""

    def make(self, body=b'{"repo": "r/x", "sha": "' + b"a" * 40 + b'", "functions": [1, 2]}'):
        api = self.root / "api"
        api.mkdir(parents=True, exist_ok=True)
        (api / "catalog.json").write_bytes(body)
        man = {"format": dp.API_MANIFEST_FORMAT, "source": {"repo": "r/x", "sha": "a" * 40}, "counts": {"functions": 2},
               "files": [{"file": "catalog.json", "sha256": hashlib.sha256(body).hexdigest(), "bytes": len(body)}]}
        (api / "manifest.json").write_text(json.dumps(man), encoding="utf-8")
        return api / "catalog.json"

    def test_ok_missing_mismatch(self):
        cat = self.make()
        st, detail = dp.api_catalog_status(cat)
        self.assertEqual(st, "ok")
        self.assertIn("r/x@aaaaaaaaaaaa", detail)
        cat.write_bytes(cat.read_bytes().replace(b"[1, 2]", b"[1, 3]"))
        self.assertEqual(dp.api_catalog_status(cat)[0], "mismatch")
        cat.unlink()
        self.assertEqual(dp.api_catalog_status(cat)[0], "missing")

    def test_without_manifest_reads_the_catalog_header(self):
        cat = self.make()
        (cat.parent / "manifest.json").unlink()
        st, detail = dp.api_catalog_status(cat)
        self.assertEqual(st, "ok")
        self.assertIn("함수 2개", detail)

    def test_repository_api_pack_is_ok(self):
        st, detail = dp.api_catalog_status(REPO / "datapack" / "api" / "catalog.json")
        self.assertEqual(st, "ok", detail)
