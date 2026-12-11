"""단일 wheel(`wow-ask`)의 구성과 설치 환경 시험(docs/36c 3.3.7, P3b 수용 기준 (1)(2)(3)(6)(6a)).

- WheelContentsTest: `uv build --wheel` 로 임시 폴더에 wheel 을 만들어
  (2) 파일 목록이 골든(testdata/wheel_files.txt)과 같다(시험, 평가·개발 도구, dev/WowAskDevTools 없음),
  (3) 글 파일에 개인정보 패턴(사용자 홈 경로, 게임 계정 폴더 이름, 이메일, 이 PC 의 사용자 이름, 저장소 금지 값 목록)이 0건,
  데이터 팩이 저장소 datapack/ 와 바이트가 같다, 라이선스 메타데이터.
- WheelInstallTest: 그 wheel 을 임시 가상환경에 색인 없이 설치하고
  (1) `wask --version`, `wask install`, `wask doctor`, `wask serve --fake` 와 대시보드 응답,
  (6) 우리 모듈 이름이 설치한 파일로 풀린다, (6a) MCP 자식 5개가 env 없이 `python -m wask.<이름>` 으로 떠 도구 수·정의 해시가 개발 배치와 같다.
uv 가 없으면 건너뛴다. 임시 폴더는 WASK_TEST_TMP 아래이고, 없으면 저장소의 gitignore 폴더 `local/test-tmp/`(저장소가 C: 가 아닐 때)다.
저장소가 C: 에 있고 WASK_TEST_TMP 도 없으면 C: 에 85MB 를 풀지 않으려고 설치 환경 시험을 건너뛰고 그 이유를 skip 메시지로 남긴다.
uv 캐시 위치는 UV_CACHE_DIR 로 정한다. 실제 게임 폴더와 떠 있는 서비스의 포트는 쓰지 않는다.

골든 갱신(파일을 더하거나 뺀 커밋에서):  python -X utf8 tools/wowf_ask/test_wheel.py --update-golden
"""
import hashlib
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
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import wask  # noqa: E402
import wask.wask_paths as wp  # noqa: E402

REPO = HERE.parent.parent
GOLDEN = HERE / "testdata" / "wheel_files.txt"
UV = shutil.which("uv")
DIST = f"wow_ask-{wask.__version__}"

# 개인정보 패턴(36c 13절 게시 전 검사). 자리 표시(`<이름>`, `{..}`, `%..%`, `$..`, `*`)로 시작하는 값은 실제 값이 아니다.
PRIVACY = {
    "윈도 사용자 폴더": re.compile(r"(?i)\b[A-Z]:[\\/]+Users[\\/]+(?![<{%$*])(?!Public\b)(?!Default\b)[^\\/\s\"'`<>|]+"),
    "유닉스 홈": re.compile(r"(?<![\w.~])/(?:Users|home)/(?![<{%$*])[a-z][\w.-]*"),
    "게임 계정 폴더": re.compile(r"(?i)\bWTF[\\/]+Account[\\/]+(?![<{%$*])[A-Z0-9#]{3,}"),
    "이메일": re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)*\.(?:com|net|org|kr|io|dev)\b", re.I),
}
# 일부러 공개한 값. (wheel 안 파일 이름, 값의 sha256 앞 16자) 쌍으로만 허용한다(값은 이 파일에 쓰지 않는다).
PRIVACY_ALLOW = {
    ("wask/resources/addon/WowAsk/Core/Info.lua", "6848cfbb6d778a67"),   # 애드온 정보 탭의 개발자 연락처(A.INFO.developer)
    ("wask/resources/dashboard/app.js", "6848cfbb6d778a67"),   # 대시보드 하단 줄의 문의 메일(사용자가 직접 지정한 공개 연락처, CONTACT_EMAIL)
}
BINARY_SUFFIXES = {".xz", ".ttf", ".tga", ".woff2", ".woff", ".png", ".ico", ".blp"}


# GitHub 호스티드 러너의 로그인. 사람 이름이 아니고, 소스의 매개변수 이름 `runner=` 와 단어 경계가 같다.
HOSTED_RUNNER_LOGIN = "runner"


def machine_login(environ=None) -> str:
    """이 기계의 로그인(Windows `USERNAME`, 그 밖 `USER`). 3자 미만은 쓰지 않는다.
    `GITHUB_ACTIONS` 가 있고 로그인이 `runner` 이면 빈 문자열이다. 그 값은 개인 경로가 아니라 러너 계정이다."""
    env = os.environ if environ is None else environ
    user = str(env.get("USERNAME") or env.get("USER") or "")
    if len(user) < 3:
        return ""
    if env.get("GITHUB_ACTIONS") and user.lower() == HOSTED_RUNNER_LOGIN:
        return ""
    return user


def scan_text(name: str, data: bytes, extra_terms=()) -> list:
    """글 하나에서 걸린 것 [(이유, 줄 번호)]. 값 자체는 돌려주지 않는다(보고서·로그에 개인 값을 옮기지 않는다)."""
    t = data.decode("utf-8", "replace")
    hits = []
    for why, rx in PRIVACY.items():
        for m in rx.finditer(t):
            if (name, hashlib.sha256(m.group(0).encode("utf-8")).hexdigest()[:16]) in PRIVACY_ALLOW:
                continue
            hits.append((why, t.count("\n", 0, m.start()) + 1))
    for i, term in enumerate(x for x in extra_terms if x):
        for m in re.finditer(r"(?<![\w])" + re.escape(term) + r"(?![\w])", t, re.I):
            hits.append((f"지정 값 #{i + 1}", t.count("\n", 0, m.start()) + 1))
    return hits


def forbidden_values():
    """저장소에 해시로만 둔 금지 값 목록(tools/wowf_db/forbidden.py). 값은 저장소에 없다."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("wowf_db_forbidden_for_wheel", REPO / "tools" / "wowf_db" / "forbidden.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.load()


_built: dict = {}


def pyproject() -> dict:
    import tomllib
    return tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))


def read_golden() -> tuple:
    """골든 파일: `@folder <접두> min=<최소 개수> ext=<확장자,…> must=<꼭 있는 파일,…>` 줄(폴더 규칙)과 나머지 정확한 파일 목록."""
    exact, rules = [], {}
    for line in GOLDEN.read_text(encoding="utf-8").splitlines():
        if line.startswith("@folder "):
            parts = line.split()
            kv = dict(x.split("=", 1) for x in parts[2:])
            rules[parts[1]] = {"min": int(kv["min"]), "ext": set(kv["ext"].split(",")), "must": [x for x in kv["must"].split(",") if x]}
        elif line.strip():
            exact.append(line.strip())
    return exact, rules


def folder_rule(name: str, rules: dict) -> bool:
    return any(name.startswith(p) for p in rules)


def tmp_root() -> Path:
    base = tmp_base()
    if base is not None:
        base.mkdir(parents=True, exist_ok=True)
    return Path(tempfile.mkdtemp(prefix="wask_wheel_", dir=str(base) if base is not None else None))


def tmp_base():
    """시험 임시 폴더의 뿌리: WASK_TEST_TMP → 저장소가 C: 가 아니면 저장소의 gitignore 폴더 local/test-tmp → 없음(None)."""
    env = os.environ.get("WASK_TEST_TMP")
    if env:
        return Path(env)
    if os.path.splitdrive(str(REPO))[0].upper() != "C:":
        return REPO / "local" / "test-tmp"
    return None


def build_wheel() -> Path:
    """저장소에서 sdist 와 wheel 을 한 번 만든다(시험 모듈 안에서 공유). 옵션 없는 `uv build` 는 sdist 를 먼저 만들고
    그 sdist 에서 wheel 을 만들므로, 아래 wheel 시험은 sdist 만으로 같은 wheel 이 나오는지도 함께 본다.
    uv 가 없으면 이 시험을 건너뛴다(없으면 subprocess 가 None 으로 죽어 오류가 된다)."""
    if not UV:
        raise unittest.SkipTest("uv 가 없다")
    if "path" in _built:
        return _built["path"]
    root = tmp_root()
    _built["root"] = root
    out = root / "dist"
    r = subprocess.run([UV, "build", "--no-progress", "-o", str(out)], cwd=str(REPO), capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=600)
    if r.returncode != 0:
        raise AssertionError("uv build 실패: " + r.stderr[-2000:])
    whl = sorted(out.glob("*.whl"))
    sdist = sorted(out.glob("*.tar.gz"))
    assert len(whl) == 1 and len(sdist) == 1, (whl, sdist)
    _built["path"] = whl[0]
    _built["sdist"] = sdist[0]
    return whl[0]


def tearDownModule():
    if "root" in _built:
        shutil.rmtree(_built["root"], ignore_errors=True)


def wheel_names(whl: Path) -> list:
    with zipfile.ZipFile(whl) as z:
        return sorted(n for n in z.namelist() if not n.endswith("/"))


@unittest.skipUnless(UV, "uv 가 없어 wheel 을 만들지 못한다")
class MachineLoginTest(unittest.TestCase):
    def test_hosted_runner_login_is_not_scanned(self):
        self.assertEqual(machine_login({"GITHUB_ACTIONS": "true", "USER": "runner"}), "")
        self.assertEqual(machine_login({"GITHUB_ACTIONS": "true", "USER": "Runner"}), "")

    def test_a_real_login_is_still_scanned(self):
        self.assertEqual(machine_login({"USER": "runner"}), "runner")
        self.assertEqual(machine_login({"GITHUB_ACTIONS": "true", "USER": "alice"}), "alice")
        self.assertEqual(machine_login({"USERNAME": "ab"}), "")


class WheelContentsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.whl = build_wheel()
        cls.names = wheel_names(cls.whl)

    def test_file_list_matches_golden(self):
        """(2) 목록에 없는 파일이 들어가거나 있던 파일이 빠지면 실패한다(갱신은 --update-golden).
        대시보드 정적 파일과 애드온 폴더는 파일 이름이 아니라 폴더 규칙(확장자, 최소 개수, 꼭 있어야 할 파일)으로 본다
        (번역 파일 같은 것이 더해져도 깨지지 않게). 개발 전용 파일이 없는지는 test_nothing_dev_only 가 따로 본다."""
        exact, rules = read_golden()
        got = [n.replace(DIST, "wow_ask-<버전>") for n in self.names]
        self.assertEqual([n for n in got if not folder_rule(n, rules)], exact)
        for prefix, r in rules.items():
            with self.subTest(prefix):
                inside = [n[len(prefix):] for n in got if n.startswith(prefix)]
                self.assertGreaterEqual(len(inside), r["min"])
                self.assertEqual(sorted({Path(n).suffix.lower() for n in inside} - r["ext"]), [], "허용하지 않은 확장자")
                self.assertEqual(sorted(set(r["must"]) - set(inside)), [], "꼭 있어야 할 파일이 없다")

    def test_every_input_is_a_tracked_file(self):
        """깨끗한 클론에서도 같은 wheel 이 나온다: wheel 의 파일마다 저장소 원본(pyproject 의 sources 를 거꾸로 따라간 경로)이
        git 추적 파일이다. gitignore 대상(data/, wiki/_user 등)이 빌드에 섞이면 실패한다."""
        r = subprocess.run(["git", "-C", str(REPO), "ls-files", "-z"], capture_output=True)
        if r.returncode != 0:
            self.skipTest("git 저장소가 아니다")
        tracked = set(r.stdout.decode("utf-8").split(chr(0)))
        src_map = sorted(pyproject()["tool"]["hatch"]["build"]["targets"]["wheel"]["sources"].items(), key=lambda kv: -len(kv[1]))
        lic = f"{DIST}.dist-info/licenses/"
        bad = []
        for n in self.names:
            if n.startswith(f"{DIST}.dist-info/") and not n.startswith(lic):
                continue                                                      # 빌드가 만드는 메타데이터
            if n.startswith(lic):
                src = n[len(lic):]
            else:
                src = next((k + n[len(v):] for k, v in src_map if n == v or n.startswith(v + "/")), None)
            if src not in tracked:
                bad.append((n, src))
        self.assertEqual(bad, [])

    def test_nothing_dev_only(self):
        bad = [n for n in self.names if re.search(r"(^|/)(test_[^/]*\.py|tests/|testdata/|bench/|eval_[^/]*|__pycache__/|[^/]*\.pyc)$|"
                                                   r"WowAskDevTools|wask_dev|wowf_ask_dev|npc_names|warm_names|"
                                                   r"dev_mock\.py|check_layout_stability\.py|gen_rpc_deny\.py|"
                                                   r"persona_cases\.py|install\.ps1|uninstall\.ps1|/_user/", n)]
        self.assertEqual(bad, [])
        tops = {n.split("/")[0] for n in self.names}
        self.assertEqual(tops, {"wask", f"{DIST}.dist-info"})           # site-packages 에 놓이는 최상위 이름은 wask 하나

    def test_no_dev_tools_package_in_the_wheel(self):
        """개발 도구 패키지(`wask_dev`, NPC 이름 수집·한국어 이름 워머·개발 실행기)의 파일이 없고, 코드 파일(py·js·json·lua·toc)에 그 이름과 환경 변수도 없다.
        제품 패키지 `wask` 가 개발 패키지를 가져오지 않는다는 것의 wheel 쪽 증거다(소스 쪽은 test_wask_package.DevSeparationTest)."""
        words = ("wask_dev", "wowf_ask_dev", "warm_names", "npc_names", "WASK_DEV", "WarmCollector", "NpcNameCollector")
        self.assertEqual([n for n in self.names if re.search(r"wask_dev|wowf_ask_dev|npc_names|warm_names|WowAskDevTools", n)], [])
        hits = []
        with zipfile.ZipFile(self.whl) as z:
            for n in self.names:
                if Path(n).suffix.lower() in {".py", ".js", ".json", ".lua", ".toc"}:
                    text = z.read(n).decode("utf-8", "replace")
                    hits += [(n, w) for w in words if w in text]
        self.assertEqual(hits, [])

    def test_no_personal_data_in_text_files(self):
        """(3) 글 파일 전부에서 개인정보 패턴 0건. 이 PC 의 사용자 이름(환경 변수)과 저장소 금지 값 목록도 본다(값은 출력하지 않는다)."""
        extra = [machine_login()]
        fb = forbidden_values()
        hits = []
        with zipfile.ZipFile(self.whl) as z:
            for n in self.names:
                if Path(n).suffix.lower() in BINARY_SUFFIXES:
                    continue
                data = z.read(n)
                hits += [(n, why, line) for why, line in scan_text(n, data, extra)]
                if fb and fb.count(data.decode("utf-8", "replace")):
                    hits.append((n, "금지 값(저장소 해시 목록)", 0))
        self.assertEqual(hits, [])

    def test_scanner_catches_planted_values(self):
        """변이: 심어 둔 사용자 폴더·계정 폴더·이메일·지정 값을 찾는다(자리 표시는 통과)."""
        sample = ("a = r'C:\\Users\\someone\\AppData'\nb = 'WTF/Account/ABCD1234#1/SavedVariables'\nc = 'x.y@example.com'\n"
                  "d = '/home/alice/x'\ne = 'C:\\Users\\<이름>\\x %LOCALAPPDATA%'\nf = 'hello plantedname!'\n").encode("utf-8")
        hits = scan_text("x.py", sample, ["plantedname"])
        self.assertEqual(sorted(w for w, _ in hits), sorted(["윈도 사용자 폴더", "게임 계정 폴더", "이메일", "유닉스 홈", "지정 값 #1"]))

    def test_datapack_bytes_and_manifest(self):
        """데이터 팩은 저장소 datapack/ 와 바이트가 같다(팩을 만들 때 개인정보 감사를 거친 것, docs/14)."""
        with zipfile.ZipFile(self.whl) as z:
            for name in ("local.sqlite.xz", "manifest.json"):
                self.assertEqual(hashlib.sha256(z.read(f"wask/resources/data/{name}")).hexdigest(),
                                 hashlib.sha256((REPO / "datapack" / name).read_bytes()).hexdigest(), name)
            man = json.loads(z.read("wask/resources/data/manifest.json"))
            self.assertEqual(hashlib.sha256(z.read("wask/resources/data/local.sqlite.xz")).hexdigest(), man["pack"]["sha256"])
            for lic in man["licenses"]:                                      # 매니페스트가 적은 고지 사본이 데이터 폴더에 있다
                self.assertEqual(hashlib.sha256(z.read(f"wask/resources/data/licenses/{lic['file']}")).hexdigest(), lic["sha256"])

    def test_license_metadata(self):
        with zipfile.ZipFile(self.whl) as z:
            meta = z.read(f"{DIST}.dist-info/METADATA").decode("utf-8")
            ep = z.read(f"{DIST}.dist-info/entry_points.txt").decode("utf-8")
        self.assertIn("License-Expression: GPL-3.0-only AND LicenseRef-wask-mixed-data", meta)
        for f in ("LICENSE", "LICENSE-LGPL-3.0", "NOTICE.md", "licenses/THIRD_PARTY.txt", "licenses/Leatrix-NOTICE.txt", "licenses/Blizzard-WagoDB2.txt"):
            self.assertIn(f"License-File: {f}", meta)
            self.assertIn(f"{DIST}.dist-info/licenses/{f}", self.names)
        self.assertIn("wask = wask.cli:main", ep)
        self.assertIn("[gui_scripts]", ep)
        self.assertIn("waskw = wask.cli:main_gui", ep)                       # 콘솔 창 없는 시작 파일(docs/36c 10절)

    def test_dependency_metadata(self):
        """의존은 pywebview(하한 6.2.1)와 pystray(하한 0.19.5)이고 둘 다 Windows·macOS 조건이며, Python 은 3.11 이상이다."""
        with zipfile.ZipFile(self.whl) as z:
            meta = z.read(f"{DIST}.dist-info/METADATA").decode("utf-8")
        reqs = [ln for ln in meta.splitlines() if ln.startswith("Requires-Dist:") and "extra ==" not in ln]      # 선택 의존(dev)은 뺀다
        self.assertEqual(sorted(reqs), ["Requires-Dist: pystray>=0.19.5; sys_platform == 'win32' or sys_platform == 'darwin'",
                                        "Requires-Dist: pywebview>=6.2.1; sys_platform == 'win32' or sys_platform == 'darwin'"])
        self.assertIn("Requires-Python: >=3.11", meta)

    def test_every_package_module_is_in_the_wheel(self):
        pkg = {p.relative_to(HERE).as_posix() for p in (HERE / "wask").rglob("*") if p.is_file() and "__pycache__" not in p.parts}
        self.assertEqual(pkg - set(self.names), set())


@unittest.skipUnless(UV, "uv 가 없어 sdist 를 만들지 못한다")
class SdistTest(unittest.TestCase):
    """소스 배포(docs/36d 3절): pyproject 의 sdist only-include 로 고른 git 추적 파일만 담는다."""

    @classmethod
    def setUpClass(cls):
        build_wheel()
        import tarfile
        with tarfile.open(_built["sdist"]) as t:
            names = [m.name for m in t.getmembers() if m.isfile()]
        top = f"{DIST}/"
        assert all(n.startswith(top) for n in names), names[:3]
        cls.files = sorted(n[len(top):] for n in names)

    def test_only_tracked_files_and_the_generator(self):
        r = subprocess.run(["git", "-C", str(REPO), "ls-files", "-z"], capture_output=True)
        if r.returncode != 0:
            self.skipTest("git 저장소가 아니다")
        tracked = set(r.stdout.decode("utf-8").split(chr(0)))
        self.assertEqual([n for n in self.files if n not in tracked and n != "PKG-INFO"], [])     # 추적하지 않는 파일(.curseforge/ 등)이 없다
        for must in ("pyproject.toml", "LICENSE", "NOTICE.md", "datapack/local.sqlite.xz", "datapack/manifest.json",
                     "datapack/api/catalog.json", "tools/wowf_db/build.py", "tools/wowf_db/packer.py", "tools/wowf_db/SOURCES.lock.json"):
            self.assertIn(must, self.files)
        self.assertFalse([n for n in self.files if n.startswith(("data/", "docs/", "site/", "dev/WowAskDevTools/", "tools/wowf_ask_dev/")) or "/_user/" in n
                          or n.endswith(".sqlite")])


SMOKE = r'''
import importlib.util, json, pkgutil, sys, sysconfig
from pathlib import Path
import wask, wask.wask_paths as wp
site = Path(sysconfig.get_paths()["purelib"]).resolve()
names = sorted(m.name for m in pkgutil.walk_packages(wask.__path__, "wask."))
origins = {n: str(Path(importlib.util.find_spec(n).origin).resolve()) for n in names}
args = json.loads(sys.argv[1])
print(json.dumps({"site": str(site), "wask": str(Path(wask.__file__).resolve()), "code_dir": str(wp.CODE_DIR.resolve()),
                  "res": str(wp.packaged_resource_dir()), "origins": origins,
                  "cmds": {n: wp.mcp_command(n, *args[n]) for n in wp.MCP_SERVERS},
                  "wowf_db": str(wp.wowf_db_dir()),
                  "catalog": str(wp.Paths.installed(wp.packaged_resource_dir(), site / "_unused").catalog)}))
'''

# 개발 배치의 도구 수와 정의 해시(36c 3.3.4 표)
TOOLS_WANT = {"local_mcp": (29, "82a823f1f5ad"), "wiki_mcp": (3, "255b9895ae9c"), "state_mcp": (6, "4d926fc57dd4"),
              "game_mcp": (4, "c65b4159584b"), "wowdb_proxy_mcp": (3, "4d8c61012818"), "wowweb_mcp": (1, "d1d2fea570a2")}


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@unittest.skipUnless(UV, "uv 가 없어 wheel 을 만들지 못한다")
@unittest.skipUnless(sys.platform == "win32", "설치 환경 시험은 Windows 만(36 의 Q9)")
@unittest.skipUnless(tmp_base() is not None, "설치 환경 시험(수용 기준 (1)(6)(6a))을 건너뛴다: 가상환경과 풀린 DB(약 85MB)를 만드는데 "
                     "저장소가 C: 에 있고 WASK_TEST_TMP 가 없다. C: 가 아닌 폴더를 WASK_TEST_TMP 로 주고 다시 돌린다")
class WheelInstallTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        whl = build_wheel()
        cls.root = tmp_root()
        cls.venv = cls.root / "venv"
        env = cls.clean_env()
        r = subprocess.run([UV, "venv", "--no-progress", "--python", sys.executable, str(cls.venv)], env=env, capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=300)
        assert r.returncode == 0, r.stderr
        cls.py = cls.venv / "Scripts" / "python.exe"
        # 색인 없이 설치하므로 의존(pywebview, pystray)은 설치하지 않는다(--no-deps). 의존 선언은 test_dependency_metadata 가 보고, pywebview·pystray 없이도 명령이 도는 것이 곧
        # 지연 import 의 검증이다(창은 폴백으로 가고 트레이는 없이 창만 연다).
        r = subprocess.run([UV, "pip", "install", "--no-progress", "--offline", "--no-index", "--no-deps", "--python", str(cls.py), str(whl)], env=env,
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
        assert r.returncode == 0, r.stderr
        cls.wask = cls.venv / "Scripts" / "wask.exe"
        cls.user = cls.root / "user"
        cls.game = cls.root / "game"
        (cls.game / "Interface" / "AddOns").mkdir(parents=True)
        cls.cwd = cls.root / "cwd"
        cls.cwd.mkdir()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.root, ignore_errors=True)

    @staticmethod
    def clean_env(**extra) -> dict:
        """개발 체크아웃 쪽 설정이 새지 않는 환경: 모듈 경로·utf8 모드·와스크 위치 변수 없음."""
        drop = ("PYTHONPATH", "PYTHONUTF8", "PYTHONIOENCODING", "PYTHONHOME", "VIRTUAL_ENV", "WASK_RESOURCE_DIR", "WASK_DATA_DIR",
                "WOWF_GAME_ROOT")
        env = {k: v for k, v in os.environ.items() if k not in drop}
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env.update(extra)
        return env

    def run_wask(self, *args, timeout=300):
        r = subprocess.run([str(self.wask), *args], cwd=str(self.cwd), env=self.clean_env(), capture_output=True, timeout=timeout)
        return r.returncode, r.stdout.decode("utf-8"), r.stderr.decode("utf-8", "replace")

    def run_wask_game(self, *args, timeout=300):
        """`wask install`·`uninstall`(게임이 꺼져 있어야 하는 명령). 이 PC 에서 Wow.exe 가 실행 중이면 실제 `wask.exe` 대신 같은 진입점(`wask.cli.main`)을
        설치 환경 인터프리터로 부르되 프로세스 확인(`addon_link.game_running`)만 꺼진 것으로 바꾼다. 나머지 경로(패키지 안 애드온 폴더로의 junction)는 같다."""
        import wask.addon_link as al
        try:
            running = al.game_running()
        except OSError:
            running = False
        if not running:
            return self.run_wask(*args, timeout=timeout)
        code = ("import sys, wask.addon_link as al, wask.cli as cli; al.game_running = lambda run=None: False; sys.exit(cli.main(sys.argv[1:]))")
        r = subprocess.run([str(self.py), "-I", "-c", code, *args], cwd=str(self.cwd), env=self.clean_env(), capture_output=True, timeout=timeout)
        return r.returncode, r.stdout.decode("utf-8"), r.stderr.decode("utf-8", "replace")

    def test_1_version_install_doctor_serve(self):
        """(1) 콘솔 명령 `wask`(utf8 모드 없이): --version, install(데이터 해제·슬롯), doctor, serve --fake 와 대시보드."""
        code, out, err = self.run_wask("--version")
        self.assertEqual((code, out.strip()), (0, f"wask {wask.__version__}"), err)
        port = free_port()
        common = ["--data-dir", str(self.user)]
        import wask.addon_link as al
        addons = self.game / "Interface" / "AddOns"
        code, out, err = self.run_wask_game("install", *common, "--game-root", str(self.game), "--dry-run", "--no-shortcuts")
        self.assertEqual((code, list(addons.iterdir())), (0, []), out + err)                 # --dry-run 은 게임 폴더에 쓰지 않는다
        # 이 PC 의 실제 바탕화면·시작 메뉴를 읽지도 쓰지도 않는다(설치 환경에 waskw.exe 가 있어도 --dry-run 은 위치를 읽고 --yes 는 바로가기를 만든다).
        # 바로가기는 test_shortcuts.py 가 임시 위치로 본다
        code, out, err = self.run_wask_game("install", *common, "--game-root", str(self.game), "--yes", "--no-shortcuts", "--no-start")
        self.assertEqual(code, 0, out + err)
        self.assertIn("로컬 DB: 풀었습니다", out)
        self.assertEqual(len(list(addons.iterdir())), 257)                                    # WowAsk 1, 슬롯 256: junction
        pkg = al.link_target(addons / "WowAsk")
        self.assertTrue((pkg / "WowAsk.toc").is_file())
        self.assertTrue(al.same_path(pkg, self.venv / "Lib" / "site-packages" / "wask" / "resources" / "addon" / "WowAsk"))
        self.assertTrue((addons / "WowAskSlot256" / "Data.lua").is_file())
        man = json.loads((REPO / "datapack" / "manifest.json").read_text(encoding="utf-8"))
        db = self.user / "db" / man["db"]["sha256"][:12] / "local.sqlite"
        self.assertEqual(db.stat().st_size, man["db"]["bytes"])
        code, out, err = self.run_wask("doctor", *common, "--game-root", str(self.game), "--port", str(port), "--json")
        checks = {c["name"]: c for c in json.loads(out)}
        self.assertEqual(code, 0, out + err)
        self.assertEqual({k: checks[k]["state"] for k in ("프로그램", "데이터 팩", "로컬 DB", "슬롯")},
                         {"프로그램": "ok", "데이터 팩": "ok", "로컬 DB": "ok", "슬롯": "ok"})
        self.assertIn("설치 환경", checks["프로그램"]["detail"])
        api_man = json.loads((REPO / "datapack" / "api" / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(checks["게임 API 사전"]["state"], "ok", checks["게임 API 사전"])     # 사전이 wheel 에 실려 게임 API 호출이 켜진다
        self.assertIn(api_man["source"]["sha"][:12], checks["게임 API 사전"]["detail"])
        self.assertEqual(checks["애드온 연결"]["state"], "ok", checks["애드온 연결"])
        self.assertEqual(checks["연결 기록"]["state"], "ok", checks["연결 기록"])
        self.assertEqual(checks["대시보드 포트"]["state"], "ok")
        # serve --fake: 게임 로그에 질의 3건, 대시보드는 임의 포트
        sys.path.insert(0, str(HERE))
        import test_installed_layout as til
        til.write_frames(self.game / "Logs" / "General.log")
        proc = subprocess.Popen([str(self.wask), "serve", "--fake", "--fake-delay", "0", "--from-start", "--game-root", str(self.game),
                                 *common, "--dashboard-port", str(port), "--no-wowdb", "--max-seconds", "8"],
                                cwd=str(self.cwd), env=self.clean_env(PYTHONUNBUFFERED="1"), stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT)
        buf, http = [], {}

        def reader():
            for raw in proc.stdout:
                x = raw.decode("utf-8")
                buf.append(x)
                m = re.search(r"대시보드: (http://127\.0\.0\.1:\d+)/", x)
                if m and not http:
                    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                    for path in ("/", "/static/wow.css", "/static/app.js"):
                        try:
                            with opener.open(m.group(1) + path, timeout=10) as r:
                                http[path] = (r.status, len(r.read()))
                        except Exception as e:      # noqa: BLE001
                            http[path] = (type(e).__name__, 0)
        t = threading.Thread(target=reader, daemon=True)
        t.start()
        code = proc.wait(timeout=240)
        t.join(30)
        proc.stdout.close()
        out = "".join(buf)
        self.assertEqual(code, 0, out[-3000:])
        self.assertIn("로컬 DB: 연결, wowlocal MCP", out)
        self.assertIn("제목 수집: 끔", out)
        self.assertIn(f":{port}/", out)
        for path in ("/", "/static/wow.css", "/static/app.js"):
            self.assertEqual(http.get(path, (None, 0))[0], 200, (path, http))
            self.assertGreater(http[path][1], 100)
        costs = [json.loads(x) for x in (self.user / "ask" / "costs.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(costs), 3)
        # wask uninstall: 연결만 지우고 패키지 애드온 폴더와 슬롯·데이터는 남는다
        code, out, err = self.run_wask_game("uninstall", *common, "--yes")
        self.assertEqual(code, 0, out + err)
        self.assertEqual(list(addons.iterdir()), [])
        self.assertTrue((pkg / "WowAsk.toc").is_file())
        self.assertEqual(len(list((self.user / "slots").glob("WowAskSlot*/Data.lua"))), 256)

    def smoke(self, args: dict) -> dict:
        r = subprocess.run([str(self.py), "-I", "-c", SMOKE, json.dumps(args)], cwd=str(self.cwd), env=self.clean_env(),
                           capture_output=True, text=True, encoding="utf-8", timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        return json.loads(r.stdout)

    def child_args(self) -> dict:
        import test_installed_layout as til
        db = self.root / "small.sqlite"
        if not db.exists():
            real = REPO / "data" / "db" / "local.sqlite"
            til.make_small_db(real, db) if real.is_file() else __import__("sqlite3").connect(str(db)).close()
        return {"local_mcp": ["--db", str(db)], "wiki_mcp": ["--wiki-dir", str(REPO / "wiki")],
                "state_mcp": ["--profile", str(self.root / "p.json")],
                "game_mcp": ["--rpc-dir", str(self.root / "rpc"), "--catalog", str(self.root / "catalog.json")],
                "wowdb_proxy_mcp": ["--url", "http://127.0.0.1:9/mcp"], "wowweb_mcp": []}

    def test_2_module_names_resolve_to_installed_files(self):
        """(6) 설치 환경에서 `wask` 와 모든 하위 모듈이 그 환경의 site-packages 안 파일로 풀린다(저장소의 파일이 아니다)."""
        got = self.smoke(self.child_args())
        site = Path(got["site"])
        self.assertEqual(Path(got["wask"]), site / "wask" / "__init__.py")
        self.assertEqual(Path(got["code_dir"]), site)
        self.assertEqual(Path(got["res"]), site / "wask" / "resources")
        self.assertEqual(Path(got["wowf_db"]), site / "wask" / "resources" / "wowf_db")
        cat = Path(got["catalog"])                                            # 서비스(Paths.installed)가 읽는 사전 위치 = wheel 에 실린 사전
        self.assertEqual(cat, site / "wask" / "resources" / "data" / "api" / "catalog.json")
        self.assertEqual(hashlib.sha256(cat.read_bytes()).hexdigest(),
                         hashlib.sha256((REPO / "datapack" / "api" / "catalog.json").read_bytes()).hexdigest())
        want = {"wask." + p.relative_to(HERE / "wask").with_suffix("").as_posix().replace("/", ".")
                for p in (HERE / "wask").rglob("*.py") if p.name != "__init__.py" and "__pycache__" not in p.parts}
        want |= {"wask." + p.parent.relative_to(HERE / "wask").as_posix().replace("/", ".")      # 하위 패키지(executors, connect, connect.oauth)
                 for p in (HERE / "wask").rglob("__init__.py") if p.parent != HERE / "wask" and "__pycache__" not in p.parts}
        self.assertEqual(set(got["origins"]), want)
        for name, origin in got["origins"].items():
            self.assertTrue(Path(origin).is_relative_to(site / "wask"), (name, origin))

    def test_3_mcp_children_without_env(self):
        """(6a) 설치 환경의 MCP 자식 명령에는 env 가 없고, 빈 작업 폴더에서 `python -m wask.<이름>` 으로 떠
        tools/list 의 도구 수·정의 해시가 개발 배치(36c 3.3.4 의 표)와 같다."""
        import test_installed_layout as til
        args = self.child_args()
        got = self.smoke(args)
        base = self.clean_env()
        for name, (n, h) in TOOLS_WANT.items():
            with self.subTest(name):
                cfg = got["cmds"][name]
                self.assertNotIn("env", cfg)
                self.assertEqual(Path(cfg["command"]).resolve(), self.py.resolve())
                self.assertEqual(cfg["args"], ["-m", f"wask.{name}", *args[name]])
                installed = til.tools_list(cfg, self.cwd, base)
                dev = til.tools_list(wp.mcp_command(name, *args[name]), self.cwd, base)
                self.assertEqual(installed, (n, h))
                self.assertEqual(installed, dev)


    def test_4_gui_launcher_and_app_command(self):
        """(P4b) `waskw.exe` 는 콘솔 창이 없는 GUI 시작 파일이고(PE 하위 시스템 2, `wask.exe` 는 3) 설치 환경에서 `--no-window` 로
        서비스를 창 없는 분리 프로세스로 띄워 주소를 얻고, 다시 실행하면 같은 서비스를 쓴다. pywebview 는 설치하지 않았다(--no-deps)."""
        scripts = self.venv / "Scripts"

        def subsystem(exe: Path) -> int:
            b = exe.read_bytes()
            pe = int.from_bytes(b[0x3C:0x40], "little")
            return int.from_bytes(b[pe + 24 + 68:pe + 24 + 70], "little")
        self.assertEqual(subsystem(scripts / "waskw.exe"), 2)                 # IMAGE_SUBSYSTEM_WINDOWS_GUI
        self.assertEqual(subsystem(self.wask), 3)                             # IMAGE_SUBSYSTEM_WINDOWS_CUI
        data = self.root / "user_app"
        game = self.root / "game_app"
        (game / "Logs").mkdir(parents=True)
        sys.path.insert(0, str(HERE))
        import test_installed_layout as til
        til.write_frames(game / "Logs" / "General.log")
        args = [str(scripts / "waskw.exe"), "--no-window", "--data-dir", str(data), "--wait", "120", "--",
                "--fake", "--fake-delay", "0", "--from-start", "--no-local", "--no-wowdb", "--no-collect", "--game-root", str(game),
                "--dashboard-port", "0", "--max-seconds", "90"]
        pid = None
        env = {**self.clean_env(), "WASK_NO_DIALOG": "1"}             # 서비스가 안 떠서 실패해도 사용자 화면에 메시지 상자를 띄우지 않는다
        try:
            r = subprocess.run(args, cwd=str(self.cwd), env=env, capture_output=True, timeout=240)
            out = r.stdout.decode("utf-8", "replace")
            self.assertEqual(r.returncode, 0, out + r.stderr.decode("utf-8", "replace"))
            info = json.loads((data / "service.json").read_text(encoding="utf-8"))
            pid = info["pid"]
            self.assertIn(info["url"], out)
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(info["url"], timeout=15) as resp:
                self.assertEqual(resp.status, 200)
            r2 = subprocess.run(args, cwd=str(self.cwd), env=env, capture_output=True, timeout=240)
            self.assertEqual(r2.returncode, 0, r2.stdout.decode("utf-8", "replace"))
            self.assertEqual(json.loads((data / "service.json").read_text(encoding="utf-8"))["pid"], pid)      # 둘째 실행은 같은 서비스
            self.assertTrue((data / "logs" / "service.log").is_file())             # 설치 환경의 앱 폴더는 쓰기 루트 바로 아래
            costs = data / "ask" / "costs.jsonl"                                   # 창 없는 시작 파일이 띄운 분리 서비스가 질의 3건을 끝까지 처리한다(가짜 실행기)
            deadline = time.time() + 90
            while time.time() < deadline and not (costs.is_file() and len(costs.read_text(encoding="utf-8").splitlines()) >= 3):
                time.sleep(0.5)
            self.assertEqual(len(costs.read_text(encoding="utf-8").splitlines()), 3)
        finally:
            if pid:
                subprocess.run(["taskkill", "/PID", str(pid), "/F", "/T"], capture_output=True)


def update_golden() -> None:
    whl = build_wheel()
    try:
        names = [n.replace(DIST, "wow_ask-<버전>") for n in wheel_names(whl)]
        _exact, rules = read_golden()            # 폴더 규칙(`@folder` 줄)의 확장자·꼭 있는 파일은 손으로 정하고, 최소 개수만 지금 개수로 맞춘다
        head = []
        for prefix, r in rules.items():
            r["min"] = sum(1 for n in names if n.startswith(prefix))
            head.append(f"@folder {prefix} min={r['min']} ext={','.join(sorted(r['ext']))} must={','.join(r['must'])}")
        body = [n for n in names if not folder_rule(n, rules)]
        GOLDEN.write_bytes(("\n".join(head + body) + "\n").encode("utf-8"))
        print(f"{GOLDEN.relative_to(REPO)}: 정확한 목록 {len(body)}개, 폴더 규칙 {len(rules)}개, 전체 {len(names)}개, "
              f"wheel {whl.stat().st_size} 바이트")
    finally:
        tearDownModule()


if __name__ == "__main__":
    if "--update-golden" in sys.argv:
        update_golden()
    else:
        unittest.main()
