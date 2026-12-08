"""설치 환경 배치(wask_paths.Paths.installed)와 개발 배치의 실제 서비스 실행 시험(docs/36c 5.7, P2).

서비스(`python -m wask.service --fake`)를 별도 프로세스로 돌린다(모델 호출 없음, 대시보드는 임시 포트).
- 설치 환경 배치: 코드와 읽기 자원을 임시 "패키지 사본"에 복사하고 파일을 읽기 전용으로 만든 뒤 그 사본의 `wask.service` 를 돈다.
  프로세스 안에서 쓰기 계열 호출을 감사 훅으로 전부 기록해 사용자 데이터 폴더 밖의 쓰기가 0건인지 본다. 기록하는 호출: 파일 열기(쓰기 모드),
  mkdir, rename, remove, rmdir, truncate, chmod, utime, symlink, link, shutil 의 복사·이동·삭제, sqlite3.connect(읽기 전용 URI 가 아니면 위치와 무관하게).
  실행 전후 패키지 사본과 임시 루트의 (경로, 크기, 수정 시각) 목록도 같아야 한다.
  작업 폴더는 빈 폴더다(상대 경로 기본값에 기대는 코드가 있으면 드러난다).
- 개발 배치: 임시 저장소 루트(--repo)를 주고, 쓰기가 지금 위치(data/ask/…, dev/WowAskSlots)에 생기는지 본다.
"""
import json
import os
import re
import shutil
import sqlite3
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import wask.service as sv  # noqa: E402
import wask.slots as sl  # noqa: E402
import wask.wask_paths as wp  # noqa: E402

REPO = HERE.parent.parent
SID = "AbCd1234"
QC = "K7R4XQ"
BASE_Q = {"race": "Human", "faction": "Alliance", "class": "HUNTER", "level": "12", "locale": "koKR"}

# 감사 훅을 걸고 서비스 모듈(wask.service)을 돌리는 래퍼. 허용한 폴더 밖의 쓰기 계열 호출을 로그 파일에 한 줄씩 남긴다.
WRAPPER = r'''
import json, os, runpy, sys, threading
cfg = json.loads(os.environ["WASK_AUDIT_CFG"])
norm = lambda p: os.path.normcase(os.path.abspath(p))
allowed = [norm(p) for p in cfg["allowed"]]
fd = os.open(cfg["log"], os.O_WRONLY | os.O_CREAT | os.O_APPEND)
busy = threading.local()
WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_TRUNC

def inside(p):
    return any(p == a or p.startswith(a + os.sep) for a in allowed)

def note(ev, p):
    try:
        if isinstance(p, bytes):
            p = os.fsdecode(p)
        if not isinstance(p, (str, os.PathLike)):
            return
        q = norm(p)
        if not inside(q):
            os.write(fd, (ev + "\t" + q + "\n").encode("utf-8"))
    except Exception:
        pass

def note_sqlite(db):
    """sqlite3.connect: 읽기 전용(mode=ro) URI 가 아니면 위치와 상관없이 기록한다(로컬 DB 는 실행 중에 쓰지 않는다. 36c 4절)."""
    try:
        if isinstance(db, bytes):
            db = os.fsdecode(db)
        db = str(db)
        if db == ":memory:" or (db.startswith("file:") and "mode=ro" in db) or "mode=memory" in db:
            return
        os.write(fd, ("sqlite3.connect\t" + db + "\n").encode("utf-8"))
    except Exception:
        pass

def hook(ev, args):
    if getattr(busy, "on", False):
        return
    busy.on = True
    try:
        if ev == "open":
            path, mode, flags = args
            if isinstance(path, int):
                return
            w = any(c in (mode or "") for c in "wax+") or (isinstance(flags, int) and flags & WRITE_FLAGS)
            if w:
                note(ev, path)
        elif ev == "sqlite3.connect":
            note_sqlite(args[0])
        elif ev in ("os.mkdir", "os.remove", "os.rmdir", "os.truncate", "shutil.rmtree", "os.chmod", "os.utime"):
            note(ev, args[0])
        elif ev == "os.rename":
            note(ev, args[0]); note(ev, args[1])
        elif ev in ("os.symlink", "os.link"):          # 만들어지는 쪽(두 번째 인자)
            note(ev, args[1])
        elif ev in ("shutil.copyfile", "shutil.copy2", "shutil.copymode", "shutil.move"):
            note(ev, args[1])
        elif ev in ("subprocess.Popen", "os.system", "os.startfile", "os.posix_spawn", "os.spawn", "os.exec", "ctypes.dlopen"):
            # 감사 훅은 같은 프로세스 안 Python 호출만 본다. 자식 프로세스나 네이티브 코드로 쓰면 우회되므로 띄우는 것 자체를 기록한다
            os.write(fd, (ev + "\t" + repr(args[0])[:200] + "\n").encode("utf-8"))
    finally:
        busy.on = False

sys.addaudithook(hook)
sys.argv = ["wask.service"] + cfg["args"]
sys.path.insert(0, cfg["code"])           # 코드 폴더(그 아래 wask/). `python -m wask.service` 와 같다
runpy.run_module("wask.service", run_name="__main__", alter_sys=True)
'''


def ts():
    t = time.time()
    lt = time.localtime(t)
    return f"{lt.tm_mon}/{lt.tm_mday} {time.strftime('%H:%M:%S', lt)}.{int(t * 1000) % 1000:03d}"


def snapshot(root: Path) -> dict:
    out = {}
    for dp, dns, fns in os.walk(root):
        for n in dns + fns:
            p = Path(dp) / n
            try:
                st = p.stat()
            except OSError:
                continue
            out[p.relative_to(root).as_posix()] = (st.st_size if p.is_file() else -1, st.st_mtime_ns)
    return out


def _rm_readonly(func, path, exc):
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except OSError:
        pass


def make_small_db(src: Path, dst: Path) -> None:
    """실제 DB 의 스키마(표·인덱스)와 meta 표만 담은 작은 DB 를 만든다(85MB 사본을 임시 폴더에 복사하지 않는다).
    서비스가 DB 를 읽기 전용으로 여는 경로를 그대로 지나가게 하는 용도이고, 값이 필요한 질의는 이 시험의 대상이 아니다."""
    ro = sqlite3.connect(f"file:{src.as_posix()}?mode=ro", uri=True)
    try:
        out = sqlite3.connect(str(dst))
        try:
            for (sql,) in ro.execute("SELECT sql FROM sqlite_master WHERE sql IS NOT NULL AND name NOT LIKE 'sqlite_%' "
                                     "ORDER BY CASE type WHEN 'table' THEN 0 ELSE 1 END, rowid"):
                out.execute(sql)
            rows = ro.execute("SELECT * FROM meta").fetchall()
            if rows:
                out.executemany(f"INSERT INTO meta VALUES ({','.join('?' * len(rows[0]))})", rows)
            out.commit()
        finally:
            out.close()
    finally:
        ro.close()


def write_frames(log: Path):
    seq = [0]

    def line(kind, **f):
        seq[0] += 1
        return f"{ts()}  [N][Lua] {sv.encode_frame(SID, seq[0], kind, f)}\n"
    lines = [f"{ts()}  [N][Console] old session\n", line("HELLO", build="71139", slots="64", ver="1")]
    lines += [line("PUMP", n=i, pad="x" * 3900) for i in (1, 2, 3)]
    lines += [line("Q", **BASE_Q, intent="hunt", qid=f"{QC}-001", slot="1"),
              line("Q", **BASE_Q, intent="hunt", qid=f"{QC}-002", slot="13"),          # 같은 상태 → 답 캐시 적중
              line("Q", **BASE_Q, intent="ask", qid=f"{QC}-003", slot="25", text="검은 늑대는 어디서 사냥하나요", zone="엘윈 숲"),
              line("PUMP", n=4, pad="x" * 3900)]
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text("".join(lines), encoding="utf-8")


class RunResult:
    def __init__(self, code, out, violations, http=None):
        self.code, self.out, self.violations, self.http = code, out, violations, http or {}


def run_service(root: Path, code: Path, args: list, allowed: list, env_extra: dict | None = None, timeout=240) -> RunResult:
    """code(그 아래 wask/ 패키지가 있는 폴더)의 wask.service 를 감사 훅 아래에서 돌린다."""
    scripts = root / "scripts"
    scripts.mkdir(exist_ok=True)
    wrapper = scripts / "audit_run.py"
    wrapper.write_text(WRAPPER, encoding="utf-8")
    log = scripts / "violations.log"
    cwd = root / "cwd"
    cwd.mkdir(exist_ok=True)
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1",
           "LOCALAPPDATA": str(root / "fake_local"), "TEMP": str(root / "fake_temp"), "TMP": str(root / "fake_temp"),
           "WASK_AUDIT_CFG": json.dumps({"allowed": [str(p) for p in allowed] + [str(scripts), str(root / "fake_temp")],
                                         "log": str(log), "code": str(code), "args": args}),
           **(env_extra or {})}
    for k in ("WASK_RESOURCE_DIR", "WASK_DATA_DIR", "WOWF_GAME_ROOT", "SSLKEYLOGFILE"):   # SSLKEYLOGFILE: ssl 모듈이 키 로그를 여는 환경 변수
        env.pop(k, None)
    (root / "fake_temp").mkdir(exist_ok=True)
    proc = subprocess.Popen([sys.executable, "-B", "-X", "utf8", str(wrapper)], cwd=str(cwd), env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    buf, http = [], {}

    def probe(base):
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))     # 환경의 프록시를 타지 않는다
        for path in ("/", "/static/wow.css", "/static/app.js"):
            try:
                with opener.open(base + path, timeout=10) as r:
                    http[path] = (r.status, len(r.read()))
            except Exception as e:      # noqa: BLE001
                http[path] = (type(e).__name__, 0)

    def reader():
        """서비스 출력을 모으고, 대시보드 주소가 나오면 화면과 CSS 를 한 번씩 받아 본다(읽기 자원이 닿는지)."""
        for x in proc.stdout:
            buf.append(x)
            m = re.search(r"대시보드: (http://127\.0\.0\.1:\d+)/", x)
            if m and not http:
                threading.Thread(target=probe, args=(m.group(1),), daemon=True).start()

    t = threading.Thread(target=reader, daemon=True)
    t.start()
    try:
        code = proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        code = -9
    t.join(5)
    proc.stdout.close()
    viol = [x for x in (log.read_text(encoding="utf-8").splitlines() if log.exists() else []) if x]
    return RunResult(code, "".join(buf), viol, http)


class LayoutRunBase(unittest.TestCase):
    def setUp(self):
        # 임시 루트는 환경 변수 WASK_TEST_TMP 가 있으면 그 아래(C: 용량이 모자랄 때 다른 드라이브로 옮긴다), 없으면 시스템 임시 폴더다
        self.td = tempfile.mkdtemp(prefix="wask_layout_", dir=os.environ.get("WASK_TEST_TMP") or None)
        self.root = Path(self.td)
        self.addCleanup(lambda: shutil.rmtree(self.td, onerror=_rm_readonly))
        self.game = self.root / "game"
        write_frames(self.game / "Logs" / "General.log")


class InstalledRunTest(LayoutRunBase):
    """설치 환경 배치의 --fake 실행: 읽기 전용 패키지 사본 아래 쓰기 0건, 쓰기는 사용자 데이터 폴더에만."""

    def make_package(self) -> Path:
        pkg = self.root / "pkg"
        code = pkg / "code"
        shutil.copytree(HERE, code, ignore=shutil.ignore_patterns(
            "test_*", "__pycache__", "bench", "eval_*", "testdata", "*.md", "*.ps1", "dashboard"))
        shutil.copytree(HERE / "dashboard", pkg / "dashboard", ignore=shutil.ignore_patterns(    # wheel 과 같이 읽기 자원 아래(wask/resources/dashboard)
            "__pycache__", "*.md", "dev_mock.py", "check_layout_stability.py"))
        shutil.copytree(REPO / "css", pkg / "css")
        shutil.copytree(REPO / "wiki", pkg / "data" / "wiki")
        cat = REPO / "data" / "ask" / "api" / "catalog.json"
        if cat.is_file():
            (pkg / "data" / "api").mkdir(parents=True)
            shutil.copyfile(cat, pkg / "data" / "api" / "catalog.json")
        for dp, _dn, fns in os.walk(pkg):
            for n in fns:
                os.chmod(Path(dp) / n, stat.S_IREAD)       # 파일은 읽기 전용(쓰기 시도는 PermissionError)
        return pkg

    def test_fake_service_writes_only_user_data(self):
        """로컬 DB 를 켠 채로 돈다. 이 저장소의 DB(data/db/local.sqlite, 로컬에서 만든다)가 없으면 이 시험만 건너뛴다(조용히 넘어가지 않는다)."""
        real_db = REPO / "data" / "db" / "local.sqlite"
        if not real_db.is_file():
            self.skipTest("data/db/local.sqlite 가 없어 로컬 DB 를 켠 설치 환경 실행을 건너뛴다(--no-local 실행은 test_fake_service_without_local_db)")
        self._run_installed(real_db)

    def test_fake_service_without_local_db(self):
        """로컬 DB 없이(--no-local) 도는 설치 환경 실행. DB 유무와 상관없이 항상 돈다."""
        self._run_installed(None)

    def _run_installed(self, real_db):
        pkg = self.make_package()
        udata = self.root / "udata"
        sl.SlotStore(udata / "slots").init()
        local_args = []
        if real_db is not None:
            (udata / "db" / "current").mkdir(parents=True)
            make_small_db(real_db, udata / "db" / "current" / "local.sqlite")       # 스키마만(전체 사본은 85MB)
        else:
            local_args = ["--no-local"]
        before_pkg, before_game = snapshot(pkg), snapshot(self.game)
        before_root = {k for k in snapshot(self.root) if k.split("/")[0] in ("pkg", "game")}
        res = run_service(self.root, pkg / "code",
                          ["--fake", "--fake-delay", "0", "--from-start", "--game-root", str(self.game),
                           "--resource-dir", str(pkg), "--data-dir", str(udata), "--dashboard-port", "0",
                           "--no-wowdb", "--max-seconds", "6", *local_args],
                          allowed=[udata])
        self.assertEqual(res.code, 0, res.out[-3000:])
        self.assertEqual(res.violations, [], "사용자 데이터 폴더 밖에 쓰기 계열 호출이 있다")
        self.assertEqual(snapshot(pkg), before_pkg, "패키지 사본이 바뀌었다")
        self.assertEqual(snapshot(self.game), before_game, "게임 폴더(읽기 전용)가 바뀌었다")
        self.assertEqual({k for k in snapshot(self.root) if k.split("/")[0] in ("pkg", "game")}, before_root)
        for stray in ("data", "dev", "fake_local"):
            self.assertFalse((self.root / stray).exists(), f"임시 루트 아래 {stray}/ 가 생겼다(개발 위치로 썼다)")
        # 쓰기 데이터는 사용자 데이터 폴더 아래에 생겼다(시험이 아무것도 안 하고 통과하는 것을 막는다)
        ask = udata / "ask"
        for name in ("cache.json", "costs.jsonl", "queries.jsonl"):
            self.assertTrue((ask / name).is_file(), name)
        costs = [json.loads(x) for x in (ask / "costs.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual(sorted(c["qid"] for c in costs), [f"{QC}-00{i}" for i in (1, 2, 3)])    # 세 질의가 모두 처리돼 비용 기록이 남았다
        self.assertIn(f'qid = "{QC}-001"', (udata / "slots" / "WowAskSlot001" / "Data.lua").read_text(encoding="utf-8"))
        self.assertIn("제목 수집: 끔", res.out)
        if real_db is not None:
            self.assertIn("로컬 DB: 연결, wowlocal MCP", res.out)         # 스키마만 있는 DB 로도 읽기 전용 연결 경로를 지난다
        for path in ("/", "/static/wow.css", "/static/app.js"):       # 대시보드가 패키지 사본의 정적 파일과 CSS 를 읽는다
            self.assertEqual(res.http.get(path, (None, 0))[0], 200, (path, res.http))
            self.assertGreater(res.http[path][1], 100)
        self.assertFalse((ask / "collect").exists())
        self.assertFalse((udata / "ask" / "icons").exists() and any((udata / "ask" / "icons").iterdir()))

    def test_default_options_without_data_dir_would_use_platform_function(self):
        """--data-dir 없이 설치 환경 배치를 고르면 쓰기 루트는 OS 함수(user_data_root)가 정한다. 이 시험은 계산만 본다."""
        p = wp.Paths.installed(self.root / "pkg", self.root / "u")
        self.assertEqual(p.write_root, self.root / "u")


class DevRunTest(LayoutRunBase):
    """개발 배치: 쓰기가 지금 위치(<repo>/data/ask/…, 정식 변형은 <repo>/dev/WowAskSlots)에 생긴다. 읽기 자원은 이 저장소의 것이다.
    이 시험은 정식 변형(--variant prod, 프레임 WFA)으로 돈다. dev 변형(기본)은 test_service_variant 가 본다."""

    def test_dev_layout_keeps_current_positions(self):
        repo = self.root / "repo"
        repo.mkdir()
        sl.SlotStore(repo / "dev" / "WowAskSlots").init()
        res = run_service(self.root, HERE,
                          ["--fake", "--fake-delay", "0", "--from-start", "--game-root", str(self.game),
                           "--repo", str(repo), "--variant", "prod", "--dashboard-port", "0", "--no-wowdb", "--no-local", "--max-seconds", "6"],
                          allowed=[repo])
        self.assertEqual(res.code, 0, res.out[-3000:])
        self.assertEqual(res.violations, [], "저장소 루트(--repo) 밖에 쓰기 계열 호출이 있다")
        ask = repo / "data" / "ask"
        for name in ("cache.json", "costs.jsonl", "queries.jsonl"):
            self.assertTrue((ask / name).is_file(), name)
        self.assertIn(f'qid = "{QC}-001"', (repo / "dev" / "WowAskSlots" / "WowAskSlot001" / "Data.lua").read_text(encoding="utf-8"))
        self.assertIn("요청 파일 감시", res.out)                     # 개발 배치는 수집을 그대로 켠다
        self.assertTrue((ask / "collect").exists() or "제목 수집" in res.out)

    def test_data_dir_option_moves_only_writes(self):
        udata = self.root / "udata"
        sl.SlotStore(udata / "slots").init()
        res = run_service(self.root, HERE,
                          ["--fake", "--fake-delay", "0", "--from-start", "--game-root", str(self.game),
                           "--data-dir", str(udata), "--variant", "prod", "--dashboard-port", "0", "--no-wowdb", "--no-local", "--max-seconds", "6"],
                          allowed=[udata])
        self.assertEqual(res.code, 0, res.out[-3000:])
        self.assertEqual(res.violations, [])
        self.assertTrue((udata / "ask" / "cache.json").is_file())
        self.assertIn("제목 수집: 끔", res.out)


SITE_PROBE = r'''
import json, sys
import wask.wask_paths as wp
import wask.prompts as pr
a = json.loads(sys.argv[1])
out = {"code_dir": str(wp.CODE_DIR), "wask_file": wp.HERE.as_posix(),
       "cmds": {n: wp.mcp_command(n, *a[n]) for n in wp.MCP_SERVERS},
       "available": {n: wp.mcp_available(n) for n in wp.MCP_SERVERS},
       "local_tools": len(pr.LOCAL_TOOLS), "has_place": "mcp__wowlocal__local_place" in pr.LOCAL_TOOLS,
       "net_tools": len(pr.NET_LOCAL_TOOLS)}
print(json.dumps(out))
'''

INIT_MSGS = [{"jsonrpc": "2.0", "id": 1, "method": "initialize",
              "params": {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}}},
             {"jsonrpc": "2.0", "method": "notifications/initialized"},
             {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}]


def tools_list(cfg: dict, cwd: Path, base_env: dict) -> tuple:
    """MCP 설정(command, args, env)으로 자식을 띄워 tools/list 를 받는다. (도구 수, 정의 해시). 클로드가 하는 것과 같이 env 는 설정의 값만 더한다."""
    env = {**base_env, **cfg.get("env", {})}
    p = subprocess.run([cfg["command"], *cfg["args"]], input="".join(json.dumps(m) + "\n" for m in INIT_MSGS), cwd=str(cwd), env=env,
                       capture_output=True, text=True, encoding="utf-8", timeout=60)
    rows = [json.loads(x) for x in p.stdout.splitlines() if x.strip()]
    res = next((r["result"] for r in rows if r.get("id") == 2), None)
    assert res is not None, (cfg["args"][:2], p.stderr[-800:])
    tools = res["tools"]
    import hashlib
    return len(tools), hashlib.sha256(json.dumps(tools, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:12]


class ModuleRunTest(LayoutRunBase):
    """MCP 자식을 `python -m wask.<모듈>` 로 띄우는 경로(36c 3.3 K3): wheel 처럼 `wask/` 패키지만 있는 폴더(site)에서도 같은 도구 목록이 나온다.
    site 에는 `local_mcp.py` 같은 스크립트가 코드 폴더에 없고, 작업 폴더는 빈 폴더이며, 모듈 경로는 site 뿐이다."""

    def make_site(self) -> Path:
        site = self.root / "site"
        shutil.copytree(HERE / "wask", site / "wask", ignore=shutil.ignore_patterns("__pycache__"))
        return site

    def child_args(self) -> dict:
        db = self.root / "local.sqlite"
        if not db.exists():
            make_small_db(REPO / "data" / "db" / "local.sqlite", db) if (REPO / "data" / "db" / "local.sqlite").is_file() else sqlite3.connect(str(db)).close()
        return {"local_mcp": ["--db", str(db)], "wiki_mcp": ["--wiki-dir", str(REPO / "wiki")],
                "state_mcp": ["--profile", str(self.root / "p.json")],
                "game_mcp": ["--rpc-dir", str(self.root / "rpc"), "--catalog", str(self.root / "catalog.json")],
                "wowdb_proxy_mcp": ["--url", "http://127.0.0.1:9/mcp"], "wowweb_mcp": []}

    def test_children_start_as_modules_from_a_package_only_folder(self):
        site = self.make_site()
        self.assertFalse(any((site / f"{n}.py").exists() for n in wp.MCP_SERVERS))        # 코드 폴더에 스크립트가 없다
        args = self.child_args()
        base = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        probe = subprocess.run([sys.executable, "-B", "-X", "utf8", "-c", SITE_PROBE, json.dumps(args)], cwd=str(self.root / "game"),
                               env={**base, "PYTHONPATH": str(site)}, capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(probe.returncode, 0, probe.stderr[-1500:])
        got = json.loads(probe.stdout)
        self.assertEqual(Path(got["code_dir"]).resolve(), Path(site).resolve())        # macOS 는 /var 와 /private/var 가 같은 곳이다
        self.assertTrue(all(got["available"].values()), got["available"])
        # 선택 도구 확인이 `CODE_DIR/local_mcp.py` 없이도 개발 배치와 같은 값을 낸다(없으면 선택 도구가 프롬프트에서 조용히 빠진다)
        import wask.prompts as pr
        self.assertEqual((got["local_tools"], got["has_place"], got["net_tools"]),
                         (len(pr.LOCAL_TOOLS), "mcp__wowlocal__local_place" in pr.LOCAL_TOOLS, len(pr.NET_LOCAL_TOOLS)))
        self.assertTrue(got["has_place"])
        cwd = self.root / "cwd"
        cwd.mkdir()
        want = {"local_mcp": 29, "wiki_mcp": 3, "state_mcp": 6, "game_mcp": 4, "wowdb_proxy_mcp": 3, "wowweb_mcp": 1}
        for name, n in want.items():
            with self.subTest(name):
                cfg = got["cmds"][name]
                self.assertEqual(cfg["args"][:2], ["-m", f"wask.{name}"])
                dev = wp.mcp_command(name, *args[name])
                self.assertEqual(cfg["args"][2:], dev["args"][2:])
                site_res = tools_list(cfg, cwd, base)                                    # site 의 wask 로
                dev_res = tools_list(dev, cwd, base)                                     # 개발 체크아웃의 wask 로
                self.assertEqual(site_res[0], n)
                self.assertEqual(site_res, dev_res)


class LocalMcpConfigTest(unittest.TestCase):
    def test_dev_argv_unchanged_and_installed_adds_cache(self):
        db = Path("X") / "local.sqlite"
        dev = sv.local_mcp_config(wp.Paths.dev(), db)
        self.assertEqual(dev["args"], ["-m", "wask.local_mcp", "--db", str(db)])
        self.assertEqual(dev["command"], sys.executable)
        with tempfile.TemporaryDirectory() as d:
            ins = sv.local_mcp_config(wp.Paths.installed(Path(d) / "pkg", Path(d) / "u"), db)
            self.assertEqual(ins["args"][-2:], ["--wowf-io-cache", str(Path(d) / "u" / "cache" / "wowf_io")])

    def test_dev_layout_with_other_repo_or_data_dir_passes_cache_option(self):
        """개발 배치도 쓰기 위치가 기본과 다르면(--repo 가 이 체크아웃과 다르거나 --data-dir 를 주면) 캐시 인자를 붙인다."""
        db = Path("X") / "local.sqlite"
        with tempfile.TemporaryDirectory() as d:
            other = sv.local_mcp_config(wp.Paths.dev(Path(d) / "repo"), db)
            self.assertEqual(other["args"][-2:], ["--wowf-io-cache", str(Path(d) / "repo" / "data" / "cache" / "wowf_io")])
            moved = sv.local_mcp_config(wp.Paths.dev(None, Path(d) / "u"), db)
            self.assertEqual(moved["args"][-2:], ["--wowf-io-cache", str(Path(d) / "u" / "cache" / "wowf_io")])
        self.assertEqual(wp.Paths.dev().wowf_io_args(), [])

    def test_wiki_and_rpc_follow_paths(self):
        with tempfile.TemporaryDirectory() as d:
            p = wp.Paths.installed(Path(d) / "pkg", Path(d) / "u")
            self.assertIsNone(sv.wiki_mcp_config(p))                       # 읽기 폴더가 없으면 끈다
            p.wiki_dir.mkdir(parents=True)
            self.assertEqual(sv.wiki_mcp_config(p)["args"][2:], ["--wiki-dir", str(p.wiki_dir)])
            rpc = sv.make_rpc(p)
            self.assertEqual(Path(rpc.dir), p.rpc_dir) if hasattr(rpc, "dir") else None

    def test_main_does_not_leak_active_paths(self):
        """main 은 도는 동안만 현재 배치를 정한다(끝나면 개발 배치로 돌아간다). --forget 은 서비스를 띄우지 않고 끝난다."""
        with tempfile.TemporaryDirectory() as d:
            rc = sv.main(["--forget", "all", "--resource-dir", str(Path(d) / "pkg"), "--data-dir", str(Path(d) / "u"),
                          "--no-local", "--no-wowdb", "--fake"])
            self.assertEqual(rc, 0)
            self.assertEqual(wp.active().mode, "dev")
            self.assertFalse((Path(d) / "pkg").exists())          # 읽기 폴더에는 아무것도 만들지 않는다

    def test_local_mcp_accepts_wowf_io_cache_option(self):
        """local_mcp 는 --wowf-io-cache 를 받고 그 위치를 쓴다(자식 프로세스는 환경 변수가 닿는다고 가정하지 않는다)."""
        import wask.local_mcp as lm
        old = lm.LocalServer.WOWF_IO_CACHE
        try:
            with tempfile.TemporaryDirectory() as d:
                orig_serve = lm.serve
                lm.serve = lambda srv: None
                try:
                    lm.main(["--db", str(Path(d) / "x.sqlite"), "--wowf-io-cache", str(Path(d) / "wi")])
                finally:
                    lm.serve = orig_serve
                self.assertEqual(lm.LocalServer.WOWF_IO_CACHE, Path(d) / "wi")
        finally:
            lm.LocalServer.WOWF_IO_CACHE = old


if __name__ == "__main__":
    unittest.main()
