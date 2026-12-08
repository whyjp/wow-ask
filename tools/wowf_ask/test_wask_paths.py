"""경로 계층(wask_paths.py, docs/36c 5절, P2) 단위 시험. 개발 배치는 지금 위치와 같고, 설치 환경 배치는 읽기와 쓰기가 갈라진다."""
import dataclasses
import os
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import wask.wask_paths as wp  # noqa: E402

REPO = HERE.parent.parent
READ_FIELDS = ("code_dir", "dashboard_dir", "css_dir", "wiki_dir", "addon_dir", "api_dir", "catalog", "db_path")
WRITE_FIELDS = ("write_root", "ask_dir", "cache", "costs", "persona", "settings", "audit", "rpc_dir", "rpc_cache", "profiles_dir", "threads_dir",
                "entities_cache", "names_ko", "history", "queries", "icons_dir", "slots_root", "sandbox_dir", "wowf_io_cache")


def under(p: Path, root: Path) -> bool:
    try:
        Path(os.path.abspath(p)).relative_to(Path(os.path.abspath(root)))
        return True
    except ValueError:
        return False


class DevLayoutTest(unittest.TestCase):
    """개발 체크아웃: 지금 코드가 쓰던 위치와 같다(기본값이 바뀌지 않는다)."""

    def test_repo_root_is_this_checkout(self):
        self.assertEqual(wp.DEV_REPO, REPO)

    def test_default_positions_match_current_code(self):
        p = wp.Paths.dev(variant="prod")        # 개발 체크아웃에서 정식 변형(--variant prod)의 위치는 `data/ask` 와 `dev/WowAskSlots` 다. dev 변형은 test_service_variant
        self.assertEqual(p.mode, "dev")
        self.assertEqual(p.base_dir, REPO)
        self.assertEqual(p.code_dir, HERE)
        self.assertEqual(p.dashboard_dir, HERE / "dashboard")
        self.assertEqual(p.css_dir, REPO / "css")
        self.assertEqual(p.wiki_dir, REPO / "wiki")
        self.assertEqual(p.addon_dir, REPO / "dev" / "WowAsk")
        built = REPO / "data" / "ask" / "api" / "catalog.json"       # 로컬에서 만든 사전이 있으면 그것, 없으면 저장소의 사전(datapack/api)
        self.assertEqual(p.catalog, built if built.is_file() else REPO / "datapack" / "api" / "catalog.json")
        self.assertEqual(p.api_dir, REPO / "data" / "ask" / "api")      # api_catalog build 의 출력 폴더는 그대로
        self.assertEqual(p.db_path, REPO / "data" / "db" / "local.sqlite")
        ask = REPO / "data" / "ask"
        self.assertEqual(p.cache, ask / "cache.json")
        self.assertEqual(p.costs, ask / "costs.jsonl")
        self.assertEqual(p.persona, ask / "persona.json")
        self.assertEqual(p.rpc_dir, ask / "rpc")
        self.assertEqual(p.rpc_cache, ask / "rpc_cache.json")
        self.assertEqual(p.profiles_dir, ask / "profiles")
        self.assertEqual(p.threads_dir, ask / "threads")
        self.assertEqual(p.entities_cache, ask / "entities_cache.json")
        self.assertEqual(p.names_ko, ask / "names_ko.json")
        self.assertEqual(p.history, ask / "history.jsonl")
        self.assertEqual(p.queries, ask / "queries.jsonl")
        self.assertEqual(p.icons_dir, ask / "icons")
        self.assertEqual(p.slots_root, REPO / "dev" / "WowAskSlots")
        self.assertEqual(p.collect_dir, ask / "collect")
        self.assertEqual(p.collected_dir, REPO / "data" / "db" / "collected")
        self.assertEqual(p.wowf_io_cache, REPO / "data" / "cache" / "wowf_io")
        self.assertTrue(p.collect_enabled)

    def test_sandbox_keeps_legacy_location(self):
        env = {"LOCALAPPDATA": r"C:\Users\x\AppData\Local"}
        self.assertEqual(wp.legacy_sandbox_dir(env, "win32"), Path(r"C:\Users\x\AppData\Local") / "wowf_ask" / "sandbox")
        self.assertEqual(wp.legacy_sandbox_dir({"TEMP": "T"}, "win32"), Path("T") / "wowf_ask" / "sandbox")
        self.assertEqual(wp.legacy_sandbox_dir({}, "win32"), Path(".") / "wowf_ask" / "sandbox")

    def test_darwin_sandbox_is_under_the_user_temp_folder(self):
        env = {"TMPDIR": "/var/folders/ab/T/", "LOCALAPPDATA": r"C:\L", "TEMP": "T"}
        self.assertEqual(wp.legacy_sandbox_dir(env, "darwin"), Path("/var/folders/ab/T") / "wowf_ask" / "sandbox")
        self.assertEqual(wp.legacy_sandbox_dir({}, "darwin"), Path("/tmp") / "wowf_ask" / "sandbox")
        dev = wp.checkout_sandbox_dir("/Users/u/src/wow-f", "dev", env, "darwin")
        self.assertEqual(dev.parent, Path("/var/folders/ab/T") / "wask-dev")
        self.assertEqual(dev, wp.checkout_sandbox_dir("/Users/u/src/wow-f", "dev", {"TMPDIR": "/var/folders/ab/T/"}, "darwin"))
        self.assertNotEqual(dev, wp.checkout_sandbox_dir("/Users/u/src/other", "dev", env, "darwin"))

    def test_custom_repo_moves_data_but_not_code_resources(self):
        """--repo 는 데이터·위키·슬롯의 기준이고, css·애드온은 코드와 같이 오므로 이 파일 기준이다(지금 동작)."""
        with tempfile.TemporaryDirectory() as d:
            p = wp.Paths.dev(d, variant="prod")
            self.assertEqual(p.cache, Path(d) / "data" / "ask" / "cache.json")
            self.assertEqual(p.wiki_dir, Path(d) / "wiki")
            self.assertEqual(p.slots_root, Path(d) / "dev" / "WowAskSlots")
            self.assertEqual(p.css_dir, REPO / "css")
            self.assertEqual(p.addon_dir, REPO / "dev" / "WowAsk")

    def test_dev_never_asks_for_user_data_root(self):
        """개발 배치는 OS 별 사용자 데이터 폴더 계산을 부르지 않는다(macOS 에서도 막히지 않는다)."""
        orig = wp.user_data_root
        wp.user_data_root = lambda *a, **k: (_ for _ in ()).throw(AssertionError("user_data_root 호출"))
        try:
            wp.Paths.dev()
            wp.Paths.dev(tempfile.gettempdir())
            wp.Paths.dev(tempfile.gettempdir(), data_dir=tempfile.gettempdir())
            wp.Paths.from_options(environ={})
        finally:
            wp.user_data_root = orig

    def test_relative_option_resolves_against_repo(self):
        p = wp.Paths.dev()
        self.assertEqual(p.resolve("data/ask/cache.json"), p.cache)
        self.assertEqual(p.resolve(None, p.cache), p.cache)
        self.assertIsNone(p.resolve(None))
        ab = Path(tempfile.gettempdir()) / "x.json"
        self.assertEqual(p.resolve(str(ab)), ab)

    def test_wowf_io_args_empty_in_dev(self):
        self.assertEqual(wp.Paths.dev().wowf_io_args(), [])


class InstalledLayoutTest(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.pkg = Path(self.td.name) / "pkg"
        self.data = Path(self.td.name) / "udata"
        self.p = wp.Paths.installed(self.pkg, self.data)

    def test_read_under_package_write_under_data(self):
        p = self.p
        self.assertEqual(p.mode, "installed")
        for f in ("dashboard_dir", "css_dir", "wiki_dir", "addon_dir", "api_dir", "catalog"):
            self.assertTrue(under(getattr(p, f), self.pkg), f)
        for f in WRITE_FIELDS:
            v = getattr(p, f)
            self.assertTrue(under(v, self.data), f"{f}={v}")
            self.assertFalse(under(v, self.pkg), f"{f} 가 패키지 안: {v}")

    def test_db_is_unpacked_outside_package(self):
        self.assertEqual(self.p.db_path, self.data / "db" / "current" / "local.sqlite")
        q = wp.Paths.installed(self.pkg, self.data, data_version="2026.12.1")
        self.assertEqual(q.db_path, self.data / "db" / "2026.12.1" / "local.sqlite")

    def test_db_folder_is_the_manifest_data_version(self):
        """매니페스트가 있는 읽기 자원(wheel 의 wask/resources)은 db/<풀린 DB sha256 앞 12자>/ 를 읽는다(36c 3.3.7)."""
        (self.pkg / "data").mkdir(parents=True)
        (self.pkg / "data" / "manifest.json").write_text('{"db": {"sha256": "' + "ab12" * 16 + '"}}', encoding="utf-8")
        self.assertEqual(wp.resource_data_version(self.pkg), "ab12ab12ab12")
        self.assertEqual(wp.Paths.installed(self.pkg, self.data).db_path, self.data / "db" / "ab12ab12ab12" / "local.sqlite")
        for bad in ('{"db": {"sha256": "../x"}}', '{"db": {}}', "not json", '{"db": {"sha256": "AB12"}}'):
            (self.pkg / "data" / "manifest.json").write_text(bad, encoding="utf-8")
            self.assertEqual(wp.resource_data_version(self.pkg), "current", bad)

    def test_collection_is_off(self):
        self.assertIsNone(self.p.collect_dir)
        self.assertIsNone(self.p.collected_dir)
        self.assertFalse(self.p.collect_enabled)

    def test_sandbox_is_single_folder_name(self):
        self.assertEqual(self.p.sandbox_dir, self.data / "sandbox")
        self.assertEqual(self.p.slots_root, self.data / "slots")

    def test_no_read_field_equals_write_field(self):
        reads = {getattr(self.p, f) for f in READ_FIELDS}
        writes = {getattr(self.p, f) for f in WRITE_FIELDS}
        self.assertFalse(reads & writes)

    def test_every_field_is_classified(self):
        """새 경로 필드를 만들면 읽기·쓰기 중 한 곳에 분류해야 한다(이 시험을 고쳐 넣는다)."""
        names = {f.name for f in dataclasses.fields(wp.Paths)}
        known = set(READ_FIELDS) | set(WRITE_FIELDS) | {"mode", "variant", "base_dir", "collect_dir", "collected_dir", "lock"}
        self.assertEqual(names, known)

    def test_wowf_io_args_in_installed(self):
        self.assertEqual(self.p.wowf_io_args(), ["--wowf-io-cache", str(self.data / "cache" / "wowf_io")])

    def test_writable_roots_all_under_data(self):
        for r in self.p.writable_roots():
            self.assertTrue(under(r, self.data), r)

    def test_default_data_dir_comes_from_platform_function(self):
        if sys.platform != "win32":
            self.skipTest("Windows 구현만")
        orig = wp.user_data_root
        wp.user_data_root = lambda *a, **k: self.data
        try:
            self.assertEqual(wp.Paths.installed(self.pkg).cache, self.data / "ask" / "cache.json")
        finally:
            wp.user_data_root = orig


class DevCatalogFallbackTest(unittest.TestCase):
    def test_repo_catalog_is_used_when_nothing_was_built(self):
        """--repo 에 data/ask/api/catalog.json 이 없으면 저장소에 추적하는 사전(datapack/api/catalog.json)을 읽는다."""
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(wp.Paths.dev(d).catalog, REPO / "datapack" / "api" / "catalog.json")
            self.assertTrue(wp.Paths.dev(d).catalog.is_file())
            built = Path(d) / "data" / "ask" / "api" / "catalog.json"
            built.parent.mkdir(parents=True)
            built.write_text("{}", encoding="utf-8")
            self.assertEqual(wp.Paths.dev(d).catalog, built)


class PackagedResourceTest(unittest.TestCase):
    """wheel 안의 읽기 자원 뿌리(wask/resources). 개발 체크아웃에는 없다(pyproject 의 sources 가 빌드 때만 만든다)."""

    def test_dev_checkout_has_no_packaged_resources(self):
        self.assertEqual(wp.RESOURCES_DIR, HERE / "wask" / "resources")
        self.assertFalse(wp.RESOURCES_DIR.exists())
        self.assertIsNone(wp.packaged_resource_dir())

    def test_wowf_db_dir_is_the_repo_folder_in_dev(self):
        self.assertEqual(wp.wowf_db_dir(), REPO / "tools" / "wowf_db")
        self.assertTrue((wp.wowf_db_dir() / "quest_alts.py").is_file())


class FromOptionsTest(unittest.TestCase):
    def test_default_is_dev(self):
        self.assertEqual(wp.Paths.from_options(environ={}), wp.Paths.dev())

    def test_resource_dir_option_selects_installed(self):
        with tempfile.TemporaryDirectory() as d:
            p = wp.Paths.from_options(resource_dir=d, data_dir=Path(d) / "u", environ={})
            self.assertEqual(p.mode, "installed")
            self.assertEqual(p.cache, Path(d) / "u" / "ask" / "cache.json")

    def test_env_vars_override(self):
        with tempfile.TemporaryDirectory() as d:
            p = wp.Paths.from_options(environ={wp.ENV_RESOURCE_DIR: d, wp.ENV_DATA_DIR: str(Path(d) / "u")})
            self.assertEqual(p.mode, "installed")
            self.assertEqual(p.write_root, Path(d) / "u")

    def test_data_dir_alone_moves_writes_keeps_reads(self):
        """개발 읽기 + 다른 쓰기 폴더: 읽기는 저장소 그대로, 쓰기는 data_dir 아래, 수집은 꺼진다."""
        with tempfile.TemporaryDirectory() as d:
            p = wp.Paths.from_options(environ={wp.ENV_DATA_DIR: d})
            self.assertEqual(p.mode, "dev")
            self.assertEqual(p.wiki_dir, REPO / "wiki")
            self.assertEqual(p.cache, Path(d) / "ask" / "cache.json")
            self.assertFalse(p.collect_enabled)

    def test_option_beats_env(self):
        with tempfile.TemporaryDirectory() as d:
            p = wp.Paths.from_options(data_dir=Path(d) / "a", environ={wp.ENV_DATA_DIR: str(Path(d) / "b")})
            self.assertEqual(p.write_root, Path(d) / "a")


class GameRootTest(unittest.TestCase):
    def test_order(self):
        env = {wp.ENV_GAME_ROOT: "E"}
        self.assertEqual(wp.resolve_game_root("X", "S", env), "X")
        self.assertEqual(wp.resolve_game_root(None, "S", env), "S")
        self.assertEqual(wp.resolve_game_root(None, None, env), "E")
        self.assertEqual(wp.resolve_game_root(None, None, {}), wp.DEFAULT_GAME_ROOT)

    def test_blank_values_are_skipped(self):
        self.assertEqual(wp.resolve_game_root("", "  ", {wp.ENV_GAME_ROOT: ""}), wp.DEFAULT_GAME_ROOT)

    def test_default_value(self):
        self.assertEqual(wp.DEFAULT_GAME_ROOT, r"C:\World of Warcraft\_forever_")


class PlatformBoundaryTest(unittest.TestCase):
    def test_windows_user_data_root(self):
        self.assertEqual(wp.user_data_root("win32", {"LOCALAPPDATA": r"C:\L"}), Path(r"C:\L") / "wask")

    def test_windows_without_localappdata_falls_back_to_home(self):
        self.assertEqual(wp.user_data_root("win32", {}), Path.home() / "AppData" / "Local" / "wask")

    def test_darwin_is_application_support(self):
        self.assertEqual(wp.user_data_root("darwin", {"HOME": "/Users/u"}), Path("/Users/u") / "Library" / "Application Support" / "wask")
        self.assertEqual(wp.user_data_root("darwin", {"HOME": "/Users/u"}, "dev"),
                         Path("/Users/u") / "Library" / "Application Support" / "wask-dev")

    def test_other_os_has_no_user_data_root(self):
        with self.assertRaises(NotImplementedError):
            wp.user_data_root("linux", {"HOME": "/home/u"})


class McpCommandTest(unittest.TestCase):
    def test_interpreter_is_sys_executable_exactly(self):
        self.assertEqual(wp.mcp_python(), sys.executable)
        c = wp.mcp_command("state_mcp", "--profile", "P")
        self.assertEqual(c["command"], sys.executable)
        self.assertEqual(c["args"], ["-m", "wask.state_mcp", "--profile", "P"])
        self.assertEqual(c["env"], {"PYTHONPATH": str(HERE)})       # 개발 체크아웃: 자식이 wask 를 찾도록 코드 폴더를 더한다

    def test_every_mcp_module_is_available_and_listed(self):
        self.assertEqual(set(wp.MCP_SERVERS), {"state_mcp", "local_mcp", "game_mcp", "wiki_mcp", "wowdb_proxy_mcp", "wowweb_mcp"})
        for n in wp.MCP_SERVERS:
            self.assertTrue(wp.mcp_available(n), n)
            self.assertTrue((wp.HERE / f"{n}.py").is_file(), n)
        self.assertFalse(wp.mcp_available("no_such_mcp"))

    def test_mcp_source_reads_the_module_text(self):
        self.assertIn('"local_place"', wp.mcp_source("local_mcp"))
        self.assertEqual(wp.mcp_source("no_such_mcp"), "")

    def test_env_is_empty_when_code_dir_is_the_site_packages(self):
        """wheel 설치 환경: 코드 폴더가 이 인터프리터의 site-packages 이면 자식도 wask 를 찾으므로 env 가 없다."""
        import sysconfig
        site_dir = Path(sysconfig.get_paths()["purelib"])
        orig = wp.CODE_DIR
        wp.CODE_DIR = site_dir
        try:
            self.assertEqual(wp.mcp_env(), {})
            self.assertNotIn("env", wp.mcp_command("local_mcp", "--db", "X"))
            self.assertEqual(wp.mcp_command("local_mcp")["args"], ["-m", "wask.local_mcp"])
        finally:
            wp.CODE_DIR = orig
        self.assertEqual(wp.mcp_env(), {"PYTHONPATH": str(orig)})

    def test_pythonw_is_swapped_for_python_when_sibling_exists(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "pythonw.exe").write_text("")
            (Path(d) / "python.exe").write_text("")
            orig = sys.executable
            sys.executable = str(Path(d) / "pythonw.exe")
            try:
                self.assertEqual(wp.mcp_python(), str(Path(d) / "python.exe"))
                (Path(d) / "python.exe").unlink()
                self.assertEqual(wp.mcp_python(), str(Path(d) / "pythonw.exe"))   # 옆에 없으면 그대로
            finally:
                sys.executable = orig

    def test_paths_method_matches_function(self):
        self.assertEqual(wp.Paths.dev().mcp_command("wiki_mcp", "--wiki-dir", "W"), wp.mcp_command("wiki_mcp", "--wiki-dir", "W"))


class ActiveTest(unittest.TestCase):
    def tearDown(self):
        wp.activate(None)

    def test_default_is_the_old_checkout_layout_and_activate_overrides(self):
        """서비스를 시작하지 않은 프로세스(평가·하네스)의 기본은 변형 도입 전과 같다: 정식 슬롯 폴더, 이전 위치의 빈 작업 폴더."""
        a = wp.active()
        self.assertEqual(a.variant, "prod")
        self.assertEqual(a.slots_root, wp.DEV_REPO / "dev" / "WowAskSlots")
        self.assertEqual(a.sandbox_dir, wp.legacy_sandbox_dir())
        self.assertEqual(a.ask_dir, wp.DEV_REPO / "data" / "ask")
        with tempfile.TemporaryDirectory() as d:
            p = wp.Paths.installed(d, Path(d) / "u")
            wp.activate(p)
            self.assertIs(wp.active(), p)
            wp.activate(None)
            self.assertEqual(wp.active().mode, "dev")


if __name__ == "__main__":
    unittest.main()
