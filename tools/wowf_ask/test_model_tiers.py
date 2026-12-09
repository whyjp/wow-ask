"""모델 단계(tier)와 제공자 실시간 해석(docs/36e 2.5): 분류 순수 함수, 목록 조회·저장(ModelDirectory), 런타임 연결.

python -X utf8 -m unittest test_model_tiers   (tools/wowf_ask 폴더에서. 실제 codex·agy·claude 를 부르지 않는다: 목록은 주입한 함수나 가짜 스크립트가 준다)
모델 id 는 시험 안에서만 쓰는 표본이다(제공자 목록의 모양을 따른다). 코드 쪽(models.py)에는 모델 id 가 없다.
"""
import os as _os_agy
_os_agy.environ.setdefault("WASK_ENABLE_AGY", "1")   # agy 경로는 기본 꺼짐(routes.OPT_IN). 시험은 켠 상태에서 돈다
import test_support_guard as testguard

testguard.install()       # 실제 벤더 CLI 실행 시도를 막는다(단독 실행에서도)
import inspect
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
import unittest
import unittest.mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import wask.service as sv  # noqa: E402
from wask.connect import codex_auth, cli_locate, errors, model_directory, model_tiers as mt, models, notices, routes, selection  # noqa: E402
from wask.connect.errors import ConnectError  # noqa: E402
from wask.connect.model_directory import ModelDirectory  # noqa: E402
from wask.connect.runtime import ConnectRuntime, RunDefaults  # noqa: E402
from wask.connect.status import BaseAuth, RouteStatus  # noqa: E402
from wask.executors import agy_cli, codex_cli  # noqa: E402
from wask.executors.base import RunRequest  # noqa: E402
from wask.settings_store import SettingsStore  # noqa: E402
import test_connect as tc  # noqa: E402

TMP_ROOT = os.environ.get("WASK_TEST_TMP") or None
CODEX, AGY, CLAUDE, OAUTH = "codex.cli", "gemini.agy", "claude.cli", "claude.oauth"


# ---------------------------------------------------------------- 표본 출력
def codex_json(*items) -> str:
    """`codex debug models` 모양(slug, display_name, visibility 만 쓴다). items: (slug, visibility) 또는 slug(list)."""
    models_ = []
    for it in items:
        slug, vis = (it, "list") if isinstance(it, str) else it
        models_.append({"slug": slug, "display_name": slug.upper(), "visibility": vis, "priority": len(models_) + 1,
                        "base_instructions": "x" * 50, "description": "d"})
    return json.dumps({"models": models_})


CODEX_NOW = codex_json("gpt-6.2-sol", "gpt-6.2-astra", "gpt-6.1-terra", ("gpt-reserve", "hide"), "gpt-6.1-sol", "gpt-6-astra", "gpt-6-sol",
                       "gpt-6-luna", ("gpt-5.6-sol", "hide"), ("gpt-5.6-terra", "hide"), "gpt-5.6-luna", ("codex-auto-review", "hide"))


def oauth_json(*items) -> str:
    """Models API 응답 모양. items: id 또는 (id, created_at)."""
    data = []
    for it in items:
        mid, created = (it, None) if isinstance(it, str) else it
        row = {"type": "model", "id": mid, "display_name": mid.upper()}
        if created is not None:
            row["created_at"] = created
        data.append(row)
    return json.dumps({"data": data, "has_more": False, "first_id": None, "last_id": None})


OAUTH_NOW = oauth_json(("claude-opus-5-1", "2026-10-01T00:00:00Z"), ("claude-sonnet-5-5", "2026-11-01T00:00:00Z"), ("claude-haiku-5-5", "2026-11-01T00:00:00Z"),
                       ("claude-sonnet-5-0", "2026-06-01T00:00:00Z"), ("claude-fable-5-2", "2026-12-01T00:00:00Z"))


def agy_text(*ids, banner=True) -> str:
    return ("Fetching available models...\n" if banner else "") + "".join(f"{i}\t{i.title()}\n" for i in ids)


AGY_NOW = agy_text("gemini-4-hydrogen-high", "gemini-4-hydrogen-xhigh", "gemini-4-hydrogen-medium", "gemini-4-hydrogen-low")


def picks(route, text):
    return {t: e.id for t, e in mt.pick(route, mt.parse_listing(route, text)).items()}


# ---------------------------------------------------------------- 분류 순수 함수
class ClassifyTest(unittest.TestCase):
    def test_codex_picks_the_newest_version_per_family(self):
        self.assertEqual(picks(CODEX, CODEX_NOW), {"light": "gpt-6-luna", "medium": "gpt-6.2-sol", "high": "gpt-6.2-astra"})

    def test_version_numbers_compare_as_numbers(self):
        for order in (("gpt-6-sol", "gpt-6.1-sol", "gpt-6.2-sol"), ("gpt-6.2-sol", "gpt-6-sol", "gpt-6.1-sol"), ("gpt-6.1-sol", "gpt-6.2-sol", "gpt-6-sol")):
            self.assertEqual(picks(CODEX, codex_json(*order))["medium"], "gpt-6.2-sol", order)
        self.assertEqual(picks(CODEX, codex_json("gpt-6.9-sol", "gpt-6.10-sol"))["medium"], "gpt-6.10-sol")      # 문자열이면 6.9 가 이긴다
        self.assertEqual(picks(CODEX, codex_json("gpt-10-sol", "gpt-9.9-sol"))["medium"], "gpt-10-sol")

    def test_a_new_version_is_picked_without_touching_the_table(self):
        newer = codex_json("gpt-7-sol", "gpt-7.1-astra", "gpt-7-luna", "gpt-6.2-sol", "gpt-6.2-astra", "gpt-6-luna")
        self.assertEqual(picks(CODEX, newer), {"light": "gpt-7-luna", "medium": "gpt-7-sol", "high": "gpt-7.1-astra"})

    def test_only_old_models_left_picks_the_newest_of_them(self):
        self.assertEqual(picks(CODEX, codex_json("gpt-5.6-luna", "gpt-5.5-luna", "gpt-6-sol")),
                         {"light": "gpt-5.6-luna", "medium": "gpt-6-sol"})            # 높음은 없다 → 호출자가 fallback

    def test_unknown_families_hidden_and_unparseable_entries_are_ignored(self):
        text = codex_json("gpt-6.3-terra", "gpt-9-nova", ("gpt-9-sol", "hide"), "codex-auto-review", "gpt-reserve", "GPT-6-SOL", "gpt-6-sol", "gpt--sol")
        self.assertEqual(picks(CODEX, text), {"medium": "gpt-6-sol"})       # terra·nova(표에 없는 계열), 숨김, 모양이 다른 slug 는 무시
        self.assertEqual(picks(CODEX, codex_json("gpt-6.3-terra", "gpt-9-nova")), {})

    def test_codex_parse_failures_are_none(self):
        for bad in (None, "", "not json", "[]", '{"models": 3}', '{"models": []}', '{"models": [{"slug": 1}]}', codex_json(("gpt-6-sol", "hide"))):
            self.assertIsNone(mt.parse_listing(CODEX, bad), bad)

    def test_codex_json_after_a_banner_is_still_read(self):
        self.assertEqual(picks(CODEX, "warning: x\n" + CODEX_NOW)["medium"], "gpt-6.2-sol")

    def test_agy_family_is_the_size_and_the_suffix_is_the_depth(self):
        """계열 하나뿐이면 모든 크기가 그 계열(깊이 기본 = 단계별 접미사: 가벼움·보통 low, 높음 high), 깊이를 따로 정하면 접미사가 따른다."""
        self.assertEqual(picks(AGY, AGY_NOW), {"light": "gemini-4-hydrogen-low", "medium": "gemini-4-hydrogen-low", "high": "gemini-4-hydrogen-high"})
        entries = mt.parse_listing(AGY, AGY_NOW)
        for eff, want in (("low", "gemini-4-hydrogen-low"), ("medium", "gemini-4-hydrogen-medium"), ("high", "gemini-4-hydrogen-high"), ("xhigh", "gemini-4-hydrogen-xhigh")):
            self.assertEqual(mt.resolve_pair(AGY, "medium", eff, entries)[0], want, eff)
            self.assertEqual(mt.resolve_pair(AGY, "medium", eff, entries)[3:], (eff, "applied"))
        self.assertEqual(mt.resolve_pair(AGY, "default", "default", entries), ("gemini-4-hydrogen-low", "Gemini-4-Hydrogen-Low", "listed", "low", "default"))   # 기본 단계 = 가벼움
        self.assertEqual(mt.resolve_pair(AGY, "default", "high", entries)[0], "gemini-4-hydrogen-high")                       # 계열이 하나면 크기 기본도 그 계열
        self.assertEqual(mt.resolve_pair(AGY, "light", "default", entries)[:3], ("gemini-4-hydrogen-low", "Gemini-4-Hydrogen-Low", "listed"))

    def test_agy_missing_family_or_depth_falls_back_to_the_light_side(self):
        """단계의 계열(neon)이 목록에 없으면 가벼운 쪽(hydrogen 의 기본 단계 깊이 low)으로 푼다. 계열이 아예 없거나 목록이 없을 때만 모델 인자 없음."""
        text = agy_text("gemini-4-hydrogen-low", "gemini-4-hydrogen-medium", "gemini-4-helium-low", "gemini-4-helium-medium", "gemini-4-helium-high")
        entries = mt.parse_listing(AGY, text)
        for tier in ("default", "light", "medium", "high"):
            self.assertEqual(mt.resolve_pair(AGY, tier, "default", entries)[:3], ("gemini-4-hydrogen-low", "Gemini-4-Hydrogen-Low", "listed"), tier)
        self.assertEqual(mt.resolve_pair(AGY, "high", "medium", entries)[0], "gemini-4-hydrogen-medium")         # 깊이를 정했으면 가벼운 계열의 그 깊이
        self.assertEqual(mt.resolve_pair(AGY, "high", "high", entries)[0], "gemini-4-helium-high")              # 가벼운 계열에 없으면 목록 순서의 다음 계열
        only_neon_low = mt.parse_listing(AGY, agy_text("gemini-4-neon-low", "gemini-4-neon-xhigh", "gemini-4-hydrogen-low"))
        self.assertEqual(mt.resolve_pair(AGY, "high", "default", only_neon_low)[0], "gemini-4-hydrogen-low",
                         "높음의 neon high·medium 이 없으면 xhigh 로 올라가지 않고 가벼운 쪽으로 간다")
        neon_mid = mt.parse_listing(AGY, agy_text("gemini-4-neon-low", "gemini-4-neon-medium", "gemini-4-neon-xhigh", "gemini-4-hydrogen-low"))
        self.assertEqual(mt.resolve_pair(AGY, "high", "default", neon_mid)[0], "gemini-4-neon-medium", "높음은 neon high 가 없으면 medium")
        no_hydrogen = mt.parse_listing(AGY, agy_text("gemini-4-neon-high", "gemini-4-carbon-low", "gemini-4-neon-low"))
        self.assertEqual(mt.resolve_pair(AGY, "default", "default", no_hydrogen)[0], "gemini-4-neon-low")      # 가벼운 계열이 없으면 단계 표 순서의 다음 계열 low
        self.assertEqual(mt.resolve_pair(AGY, "default", "default", mt.parse_listing(AGY, agy_text("gemini-4-x-high")))[:3], (None, None, "fallback"))
        self.assertEqual(mt.resolve_pair(AGY, "default", "default", None)[:3], (None, None, "fallback"))   # 목록이 없으면 모델 인자 없음(실행기가 --effort low)
        rule = mt.RULES[AGY]
        try:
            object.__setattr__(rule, "default_tier", None)
            self.assertEqual(mt.resolve_pair(AGY, "high", "default", entries)[:3], (None, None, "fallback"))     # 기본 단계가 없으면 폴백하지 않는다
        finally:
            object.__setattr__(rule, "default_tier", mt.LIGHT)

    def test_agy_current_three_family_listing_is_monotonic_and_neon_high_only_on_high(self):
        """[관찰 agy 1.5.26] 목록: neon·carbon·hydrogen 세 계열과 버전 없는 Orchestrator 항목. 기본·가벼움 hydrogen-low, 보통 neon-low, 높음 neon-high.
        속도·깊이 순서(기본=가벼움 < 보통 < 높음)가 단조이고 Neon High 는 높음 단계를 고를 때만 쓴다. carbon 은 어느 단계에도 없다."""
        text = agy_text("gemini-4-neon-high", "gemini-4-neon-xhigh", "gemini-4-neon-medium", "gemini-4-neon-low",
                        "gemini-4-carbon-medium", "gemini-4-carbon-high", "gemini-4-carbon-low",
                        "gemini-4-hydrogen-high", "gemini-4-hydrogen-xhigh", "gemini-4-hydrogen-medium", "gemini-4-hydrogen-low",
                        "gemini-pro-orchestrator-neon", "gemini-pro-orchestrator", "claude-sonnet-5-5-low")
        entries = mt.parse_listing(AGY, text)
        self.assertNotIn("gemini-pro-orchestrator-neon", [e.id for e in entries])
        self.assertEqual(mt.RULES[AGY].tier_groups, {mt.LIGHT: ("hydrogen",), mt.MEDIUM: ("neon",), mt.HIGH: ("neon",)})
        got = {t: mt.resolve_pair(AGY, t, "default", entries)[0] for t in ("default", "light", "medium", "high")}
        self.assertEqual(got, {"default": "gemini-4-hydrogen-low", "light": "gemini-4-hydrogen-low", "medium": "gemini-4-neon-low", "high": "gemini-4-neon-high"})
        size = {"hydrogen": 0, "neon": 1}
        depth = {"low": 0, "medium": 1, "high": 2, "xhigh": 3}
        rank = [(size[mt.describe(AGY, got[t])[1]], depth[mt.effort_of(AGY, got[t])]) for t in ("light", "medium", "high")]
        self.assertEqual(rank, sorted(rank), "단계가 올라가면 크기·깊이가 줄지 않는다(보통이 높음보다 무거운 역전 없음)")
        self.assertEqual(len(set(rank)), 3)
        self.assertEqual(picks(AGY, text), {"light": "gemini-4-hydrogen-low", "medium": "gemini-4-neon-low", "high": "gemini-4-neon-high"})
        self.assertEqual(mt.resolve_pair(AGY, "high", "xhigh", entries)[0], "gemini-4-neon-xhigh")
        self.assertEqual(mt.resolve_pair(AGY, "default", "high", entries)[0], "gemini-4-hydrogen-high")     # 크기 기본에 깊이만 고르면 가벼운 계열
        self.assertEqual(mt.resolve_pair(AGY, "medium", "medium", entries)[0], "gemini-4-neon-medium")
        for tier in ("default", "light", "medium", "high"):
            for eff in ("default", "low", "medium", "high", "xhigh"):
                m = mt.resolve_pair(AGY, tier, eff, entries)[0]
                self.assertNotIn("carbon", m, (tier, eff))
                if m == "gemini-4-neon-high":
                    self.assertTrue(tier in ("medium", "high") and (eff == "high" or (tier == "high" and eff == "default")), (tier, eff))
        self.assertEqual([t for t in ("default", "light", "medium", "high") if mt.resolve_pair(AGY, t, "default", entries)[0] == "gemini-4-neon-high"], ["high"])

    def test_agy_newest_version_wins_for_the_same_family_and_depth(self):
        text = agy_text("gemini-4-hydrogen-high", "gemini-5-hydrogen-high", "gemini-4.5-hydrogen-high", "gemini-5-hydrogen-low")
        self.assertEqual(mt.resolve_pair(AGY, "light", "high", mt.parse_listing(AGY, text))[0], "gemini-5-hydrogen-high")
        tie = agy_text("gemini-4-b-high", "gemini-4-a-high")
        self.assertEqual(mt.resolve_pair(AGY, "default", "high", mt.parse_listing(AGY, tie))[0], "gemini-4-b-high")  # 표에 없는 계열뿐이면 목록 순서

    def test_agy_ignores_banner_unparseable_and_blank_lines(self):
        text = "Fetching available models...\n\nnonsense\nnoid\t\n\tonly-label\ngemini-4-hydrogen-low\tLow\n   \nclaude-sonnet-4-6\tx\nmodel with space\ty\n"
        self.assertEqual([e.id for e in mt.parse_listing(AGY, text)], ["gemini-4-hydrogen-low"])
        for bad in (None, "", "Fetching available models...\n", "a b c\n"):
            self.assertIsNone(mt.parse_listing(AGY, bad), bad)

    def test_agy_hyphenated_family_names_parse(self):
        self.assertEqual(mt.describe(AGY, "gemini-4-flash-lite-high"), ((4,), "flash-lite"))
        self.assertEqual(mt.effort_of(AGY, "gemini-4-flash-lite-high"), "high")
        self.assertEqual(mt.describe(AGY, "gemini-4.1-hydrogen-xhigh"), ((4, 1), "hydrogen"))
        self.assertEqual(mt.effort_of(AGY, "gemini-4.1-hydrogen-xhigh"), "xhigh")
        self.assertIsNone(mt.effort_of(AGY, "gemini-4-hydrogen-turbo"))                 # 모르는 접미사는 깊이가 아니다
        self.assertIsNone(mt.describe(AGY, "gemini-hydrogen-high"))
        self.assertIsNone(mt.describe(AGY, None))
        self.assertIsNone(mt.effort_of(CODEX, "gpt-6-sol"))                             # suffix 형이 아니다

    def test_resolve_static_table(self):
        listed = mt.parse_listing(CODEX, CODEX_NOW)
        self.assertEqual(mt.resolve_static(CLAUDE, "default", None, "haiku"), ("haiku", "haiku", "alias"))     # 서비스 --model
        self.assertEqual(mt.resolve_static(CLAUDE, "default", None, None), (None, None, "default"))
        self.assertEqual([mt.resolve_static(CLAUDE, t)[0] for t in ("light", "medium", "high")], ["haiku", "sonnet", "opus"])
        self.assertEqual(mt.resolve_static(CODEX, "default", listed), ("gpt-6-luna", "GPT-6-LUNA", "listed"))      # codex 기본 단계는 라이트(luna)를 따른다
        self.assertEqual(mt.resolve_static(CODEX, "default", listed), mt.resolve_static(CODEX, "light", listed))
        self.assertEqual(mt.resolve_static(CODEX, "high", listed)[::2], ("gpt-6.2-astra", "listed"))
        self.assertEqual(mt.resolve_static(CODEX, "high", None), (None, None, "fallback"))
        self.assertEqual(mt.resolve_static(CODEX, "nope", listed), (None, None, "fallback"))
        self.assertEqual(mt.resolve_static("claude.oauth", "light"), (None, None, "unresolved"))      # 모델이 필수인 Route: 해석 못 하면 unresolved

    def test_legacy_values_move_to_tiers(self):
        rows = [(CLAUDE, "haiku", "light"), (CLAUDE, "sonnet", "medium"), (CLAUDE, "opus", "high"), (CLAUDE, "claude-opus-5-5", "high"),
                (CLAUDE, "high", "high"), (CLAUDE, None, None), (CLAUDE, "gpt", None), (CLAUDE, 3, None),
                (CODEX, None, "default"), (CODEX, "gpt-6-sol", "medium"), (CODEX, "default", "default"),
                (AGY, "gemini-4-hydrogen-low", "default"), (AGY, "gemini-4-hydrogen-high", "default"), (AGY, "light", "light"), (AGY, "high", "high"),
                (AGY, "gemini-4-hydrogen", None), (AGY, None, None), (AGY, "x", None),
                ("claude.oauth", "claude-opus-5-5", "high"), ("claude.oauth", "claude-haiku-5-5", "light"), ("claude.oauth", "claude-sonnet-4-5-20250929", "medium"),
                ("claude.oauth", "haiku", "light"), ("claude.oauth", "high", "high"), ("claude.oauth", None, None), ("claude.oauth", "claude-fable-5-2", None)]
        for rid, old, want in rows:
            self.assertEqual(mt.legacy_tier(rid, old), want, (rid, old))
        self.assertEqual([mt.legacy_effort(AGY, f"gemini-4-hydrogen-{e}") for e in ("low", "medium", "high", "xhigh")], ["low", "medium", "high", "xhigh"])
        self.assertEqual([mt.legacy_effort(r, v) for r, v in ((AGY, "high"), (AGY, None), (CODEX, "gpt-6-sol"), (CLAUDE, "opus"))], [None] * 4)
        self.assertEqual(mt.exact_alias_tier(CLAUDE, "haiku"), "light")
        self.assertIsNone(mt.exact_alias_tier(CLAUDE, "claude-haiku-5-5"))
        self.assertIsNone(mt.exact_alias_tier(CODEX, "haiku"))

    def test_models_table_has_no_hardcoded_tiered_model_ids(self):
        """단계 Route 의 선택지는 모두 단계 id 이고 모델 id 가 없다. 고정 표는 claude.oauth 하나뿐이다."""
        for rid in (CLAUDE, CODEX, AGY, OAUTH):
            self.assertEqual([m.id for m in models.models_for(rid)], ["default", "light", "medium", "high"])
            self.assertEqual([m.label for m in models.models_for(rid)], ["기본", "라이트", "미디엄", "하이"])
            self.assertEqual(models.default_model(rid), "default")
        self.assertFalse(hasattr(models, "FIXED"))
        src = (HERE / "wask/connect/models.py").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"gpt-|gemini-|haiku|sonnet|opus|claude-\d|claude-[a-z]+-\d", src))      # 어느 Route 의 모델 id 도 없다

    def test_view_shape(self):
        for m in models.view(CODEX):
            self.assertEqual(set(m), {"id", "label", "class", "default", "resolved"})
            self.assertEqual(set(m["resolved"]), {"model", "label", "source", "stale"})
        v = models.view(OAUTH)
        self.assertEqual({m["id"]: m["resolved"]["source"] for m in v}, {"default": "unresolved", "light": "unresolved", "medium": "unresolved", "high": "unresolved"})
        self.assertEqual(models.view(CODEX)[0]["resolved"]["source"], "default")
        calls = []
        models.view(CODEX, lambda rid, tier: calls.append((rid, tier)) or mt.Resolution(tier, tier, "live"))
        self.assertEqual(calls, [(CODEX, t) for t in mt.TIERS])


# ---------------------------------------------------------------- 목록 조회·저장
class Clock:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t


class Lister:
    """가짜 목록 명령: 호출을 세고 정해진 출력을 준다(None 은 실패)."""

    def __init__(self, out=None):
        self.out, self.calls = out, []

    def __call__(self, route_id, args):
        self.calls.append((route_id, tuple(args)))
        if isinstance(self.out, Exception):
            raise self.out
        return self.out(route_id) if callable(self.out) else self.out


def directory(lister, clock=None, path=None, **kw):
    """백그라운드 시작을 모아 두었다가 `run()` 으로 실행하는 디렉터리(스레드 없음)."""
    pending = []
    d = ModelDirectory(lister, cache_path=path, clock=clock or Clock(), spawn_thread=pending.append, **kw)
    d.pending = pending

    def run():
        todo, d.pending[:] = list(d.pending), []
        for fn in todo:
            fn()
    d.run = run
    return d


class DirectoryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wowf_models_", dir=TMP_ROOT))
        self.addCleanup(shutil.rmtree, str(self.tmp), True)

    def test_resolve_never_waits_for_the_listing(self):
        lister = Lister(CODEX_NOW)
        d = directory(lister)
        r = d.resolve(CODEX, "medium")
        self.assertEqual((r.model, r.source, lister.calls), (None, "fallback", []))             # 질의 경로는 조회하지 않는다
        self.assertEqual(len(d.pending), 1)                                                       # 백그라운드 갱신만 예약
        d.resolve(CODEX, "high")
        self.assertEqual(len(d.pending), 1)                                                       # 예약은 하나(단일 비행)
        d.run()
        self.assertEqual(len(lister.calls), 1)
        self.assertEqual((d.resolve(CODEX, "medium").model, d.resolve(CODEX, "medium").source), ("gpt-6.2-sol", "live"))
        self.assertEqual(d.pending, [])                                                           # 신선하면 다시 예약하지 않는다

    def test_alias_routes_never_list(self):
        lister = Lister(CODEX_NOW)
        d = directory(lister)
        self.assertEqual(d.resolve(CLAUDE, "high").model, "opus")
        self.assertEqual(d.resolve(CLAUDE, "default", "haiku").model, "haiku")
        self.assertEqual((d.pending, lister.calls), ([], []))

    def test_codex_default_tier_needs_the_listing_and_falls_back_until_it_arrives(self):
        lister = Lister(CODEX_NOW)
        d = directory(lister)
        r = d.resolve(CODEX, "default")
        self.assertEqual((r.model, r.label, r.source), (None, None, "fallback"))                 # 목록 전: 모델 인자 없이(제공자 기본)
        self.assertEqual(len(d.pending), 1)                                                       # 기본 단계도 라이트를 풀려고 목록을 예약한다
        d.run()
        self.assertEqual((d.resolve(CODEX, "default").model, d.resolve(CODEX, "default").source), ("gpt-6-luna", "live"))

    def test_ttl_expiry_serves_the_old_value_as_cache_and_refreshes_in_background(self):
        clk, lister = Clock(), Lister(CODEX_NOW)
        d = directory(lister, clk, ttl_s=100)
        self.assertTrue(d.refresh(CODEX))
        clk.t += 99
        self.assertEqual(d.resolve(CODEX, "high").source, "live")
        self.assertEqual(d.pending, [])
        clk.t += 2
        r = d.resolve(CODEX, "high")
        self.assertEqual((r.model, r.source, r.stale), ("gpt-6.2-astra", "cache", True))        # 낡았지만 마지막 값으로 간다
        self.assertEqual(len(d.pending), 1)
        lister.out = codex_json("gpt-7-astra", "gpt-7-sol", "gpt-7-luna")
        d.run()
        r = d.resolve(CODEX, "high")
        self.assertEqual((r.model, r.source, r.stale), ("gpt-7-astra", "live", False))

    def test_failure_keeps_the_last_value_and_backs_off(self):
        clk, lister = Clock(), Lister(CODEX_NOW)
        d = directory(lister, clk, ttl_s=100, retry_s=60)
        d.refresh(CODEX)
        clk.t += 200
        for bad in (None, "garbage", RuntimeError("boom"), "x" * (model_directory.OUTPUT_MAX + 1)):
            lister.out = bad
            self.assertFalse(d.refresh(CODEX))                                                   # 예외를 내지 않는다
            r = d.resolve(CODEX, "medium")
            self.assertEqual((r.model, r.source, r.stale), ("gpt-6.2-sol", "cache", True), bad if not isinstance(bad, str) else bad[:5])
        n = len(lister.calls)
        d.pending.clear()
        d.resolve(CODEX, "medium")
        self.assertEqual(d.pending, [])                                                           # 실패 직후에는 다시 부르지 않는다
        clk.t += 61
        d.resolve(CODEX, "medium")
        self.assertEqual(len(d.pending), 1)
        d.run()
        self.assertEqual(len(lister.calls), n + 1)

    def test_failure_without_any_value_is_fallback_marked_stale(self):
        d = directory(Lister(None))
        self.assertFalse(d.refresh(CODEX))
        r = d.resolve(CODEX, "light")
        self.assertEqual((r.model, r.label, r.source, r.stale), (None, None, "fallback", True))
        self.assertEqual(d.resolve(AGY, "light").stale, False)                                    # 아직 시도하지 않은 Route 는 낡은 것이 아니다

    def test_a_tier_missing_from_the_list_is_fallback_without_error(self):
        d = directory(Lister(codex_json("gpt-6-sol")))
        d.refresh(CODEX)
        r = d.resolve(CODEX, "high")
        self.assertEqual((r.model, r.source, r.stale), (None, "fallback", False))
        self.assertEqual(d.resolve(CODEX, "medium").model, "gpt-6-sol")

    def test_no_lister_is_inert(self):
        d = directory(None)
        self.assertFalse(d.refresh(CODEX))
        self.assertFalse(d.ensure_fresh(CODEX))
        d.start([CODEX, AGY])
        self.assertEqual((d.resolve(CODEX, "light").source, d.pending), ("fallback", []))

    def test_start_refreshes_every_listing_route_in_the_background(self):
        lister = Lister(lambda rid: {CODEX: CODEX_NOW, AGY: AGY_NOW}.get(rid, OAUTH_NOW))
        d = directory(lister)
        d.start([CLAUDE, CODEX, AGY, OAUTH])
        self.assertEqual(lister.calls, [])
        d.run()
        self.assertEqual(lister.calls, [(CODEX, ("debug", "models")), (AGY, ("models",)), (OAUTH, ("GET", "/v1/models"))])    # 읽기 전용 목록만, 별칭형은 부르지 않는다
        self.assertEqual((d.resolve(AGY, "high", None, "high").model, d.resolve(CODEX, "light").model), ("gemini-4-hydrogen-high", "gpt-6-luna"))

    def test_single_flight_with_real_threads(self):
        gate, started = threading.Event(), threading.Event()
        calls = []

        def slow(route_id, args):
            calls.append(route_id)
            started.set()
            gate.wait(5)
            return CODEX_NOW
        d = ModelDirectory(slow, clock=Clock())
        results = []
        t1 = threading.Thread(target=lambda: results.append(d.refresh(CODEX)))
        t1.start()
        self.assertTrue(started.wait(5))
        t2 = threading.Thread(target=lambda: results.append(d.refresh(CODEX)))
        t2.start()
        time.sleep(0.2)
        t0 = time.monotonic()
        self.assertEqual(d.resolve(CODEX, "light").source, "fallback")                            # 조회 중에도 질의 경로는 바로 돌아온다
        self.assertLess(time.monotonic() - t0, 1.0)
        gate.set()
        t1.join(5)
        t2.join(5)
        self.assertEqual((calls, sorted(results)), ([CODEX], [True, True]))

    def test_cache_file_is_written_atomically_with_only_ids_labels_and_time(self):
        path = self.tmp / "model_cache.json"
        clk = Clock(5000.0)
        d = directory(Lister(CODEX_NOW), clk, path)
        d.refresh(CODEX)
        doc = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(set(doc), {"schema", "routes"})
        rec = doc["routes"][CODEX]
        self.assertEqual(set(rec), {"fetched_at", "models"})
        self.assertEqual(rec["fetched_at"], 5000.0)
        self.assertTrue(all(set(m) == {"id", "label"} for m in rec["models"]))
        self.assertEqual([p.name for p in self.tmp.iterdir()], ["model_cache.json"])              # 임시 파일이 남지 않는다
        self.assertNotIn("base_instructions", path.read_text(encoding="utf-8"))

    def test_supported_depths_survive_the_cache_file_and_unreadable_ones_are_ignored(self):
        path = self.tmp / "model_cache.json"
        clk = Clock(5000.0)
        directory(Lister(CODEX_LV), clk, path).refresh(CODEX)
        doc = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual({m["id"]: m["levels"] for m in doc["routes"][CODEX]["models"]}["gpt-6-luna"], ["low", "medium", "high"])
        d = directory(Lister(None), clk, path)                                                    # 새 프로세스: 파일에서 읽는다
        self.assertEqual(d.resolve_pair(CODEX, "light", "high")[1].value, "high")
        self.assertEqual(d.resolve_pair(CODEX, "light", "xhigh")[1].source, "fallback")           # luna 는 xhigh 를 지원하지 않는다는 사실이 파일에 남았다
        for bad in ("x", 3, [3, None]):
            doc["routes"][CODEX]["models"][0]["levels"] = bad
            path.write_text(json.dumps(doc), encoding="utf-8")
            d2 = directory(Lister(None), clk, path)
            self.assertEqual(d2.resolve_pair(CODEX, "medium", "high")[1].source, "fallback", bad)   # 읽을 수 없는 값은 모르는 것으로 본다

    def test_a_new_process_reads_the_cache_file_as_cache_and_refreshes(self):
        path = self.tmp / "model_cache.json"
        clk = Clock(5000.0)
        directory(Lister(CODEX_NOW), clk, path).refresh(CODEX)
        clk.t = 5050.0
        lister = Lister(codex_json("gpt-7-sol"))
        d = directory(lister, clk, path)
        r = d.resolve(CODEX, "medium")
        self.assertEqual((r.model, r.source, r.stale, lister.calls), ("gpt-6.2-sol", "cache", False, []))   # 새 프로세스는 파일 값이 cache 이고 조회하지 않고 읽었다
        self.assertEqual(d.pending, [])                                                           # 유효 기간 안이라 예약하지 않는다
        d.start([CODEX])                                                                          # 서비스 시작은 늘 갱신한다
        d.run()
        self.assertEqual(d.resolve(CODEX, "medium").source, "live")
        self.assertEqual(d.resolve(CODEX, "medium").model, "gpt-7-sol")

    def test_corrupt_or_foreign_cache_files_are_ignored_and_kept(self):
        path = self.tmp / "model_cache.json"
        good = {"schema": model_directory.CACHE_SCHEMA, "routes": {CODEX: {"fetched_at": 1.0, "models": [{"id": "gpt-6-sol", "label": "x"}]}}}
        cases = ["{not json", "[]", "null", '{"schema": 99, "routes": {}}', json.dumps({**good, "routes": []}),
                 json.dumps({"schema": 1, "routes": {CODEX: {"fetched_at": "x", "models": []}}}),
                 json.dumps({"schema": 1, "routes": {CODEX: {"fetched_at": 1, "models": [{"id": 3}, "x", {"id": "junk"}]}}}),
                 json.dumps({"schema": 1, "routes": {"claude.cli": {"fetched_at": 1, "models": [{"id": "haiku"}]}}})]
        for text in cases:
            path.write_text(text, encoding="utf-8")
            d = directory(Lister(None), path=path)
            self.assertEqual(d.resolve(CODEX, "medium").model, None, text)
            self.assertEqual(path.read_text(encoding="utf-8"), text)                              # 깨진 파일을 지우거나 고치지 않는다
        path.write_text(json.dumps(good), encoding="utf-8")
        self.assertEqual(directory(Lister(None), path=path).resolve(CODEX, "medium").model, "gpt-6-sol")

    def test_entries_that_no_longer_match_the_id_shape_are_dropped_on_load(self):
        path = self.tmp / "model_cache.json"
        path.write_text(json.dumps({"schema": 1, "routes": {AGY: {"fetched_at": 1, "models": [
            {"id": "gemini-4-hydrogen-low", "label": "L"}, {"id": "../../etc", "label": "x"}]}}}), encoding="utf-8")
        d = directory(Lister(None), path=path)
        self.assertEqual([e.id for e in d.entries(AGY)], ["gemini-4-hydrogen-low"])

    def test_a_future_fetch_time_is_clamped_to_now(self):
        path = self.tmp / "model_cache.json"
        path.write_text(json.dumps({"schema": 1, "routes": {CODEX: {"fetched_at": 10 ** 12, "models": [{"id": "gpt-6-sol", "label": "x"}]}}}), encoding="utf-8")
        clk = Clock(100.0)
        d = directory(Lister(None), clk, path, ttl_s=50)
        d.entries(CODEX)                                                                         # 이 시각에 파일을 읽는다
        clk.t = 140.0
        self.assertFalse(d.resolve(CODEX, "medium").stale)
        clk.t = 160.0
        self.assertTrue(d.resolve(CODEX, "medium").stale)

    def test_a_write_failure_is_silent(self):
        blocker = self.tmp / "blocked"
        blocker.write_text("x", encoding="utf-8")
        d = directory(Lister(CODEX_NOW), path=blocker / "model_cache.json")
        self.assertTrue(d.refresh(CODEX))
        self.assertEqual(d.resolve(CODEX, "medium").model, "gpt-6.2-sol")

    def test_view_has_no_model_ids(self):
        d = directory(Lister(CODEX_NOW))
        d.refresh(CODEX)
        v = d.view()
        self.assertEqual(set(v[CODEX]), {"count", "fetched_at", "from_file", "failed_at"})
        self.assertNotIn("gpt", json.dumps(v))


# ---------------------------------------------------------------- 런타임 연결
def store(tmp):
    st = SettingsStore(Path(tmp) / "settings.json", validators={"selection": selection.normalize})
    st.set_ack("transfer", "openai", notices.current("transfer", "openai")["version"])
    st.set_ack("transfer", "google", notices.current("transfer", "google")["version"])
    return st


class LoggedIn(BaseAuth):
    def status(self):
        return RouteStatus("logged_in", version="9.9.9")


class GuardRunner:
    MODEL = "haiku"

    def ask(self, *a, **k):
        raise AssertionError("시험이 claude_runner.ask 까지 갔다(실제 실행 금지)")


class RuntimeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wowf_models_rt_", dir=TMP_ROOT))
        self.addCleanup(shutil.rmtree, str(self.tmp), True)

    def rt(self, lister=None, **kw):
        lister = lister or Lister(lambda rid: CODEX_NOW if rid == CODEX else AGY_NOW)
        self.lister = lister
        d = directory(lister, kw.pop("clock", None))
        self.d = d
        rt = ConnectRuntime(kw.pop("st", store(self.tmp)), None, cache_route=sv.cache_route, environ={}, runner=GuardRunner(), model_dir=d, **kw)
        for rid in (CLAUDE, CODEX, AGY):
            rt._auth[rid] = LoggedIn(rt.ctx)
        return rt

    def test_a_tier_becomes_the_listed_model_in_resolved_signature_and_argv(self):
        rt = self.rt()
        self.d.refresh(CODEX)
        r = rt.resolve(CODEX, "high")
        self.assertEqual((r.tier, r.model, r.resolution["source"]), ("high", "gpt-6.2-astra", "live"))
        self.assertRegex(r.cache_route, r"^codex_cli\.[0-9a-f]{8}\|gpt-6\.2-astra$")
        req = RunRequest(system="S", prompt="P", tools=(), mcp_servers=(), schema=None, model=r.model, tier="deep")
        argv = codex_cli.build_argv(req, workdir="C:/x")
        self.assertEqual(argv[argv.index("-m") + 1], "gpt-6.2-astra")

    def test_the_signature_changes_when_the_provider_ships_a_newer_model(self):
        rt = self.rt()
        self.d.refresh(CODEX)
        before = rt.resolve(CODEX, "medium").cache_route
        self.lister.out = codex_json("gpt-7-sol", "gpt-6.2-sol")
        self.d.refresh(CODEX)
        after = rt.resolve(CODEX, "medium")
        self.assertNotEqual(before, after.cache_route)
        self.assertEqual(after.model, "gpt-7-sol")                                               # 옛 모델의 답 캐시를 재사용하지 않는다

    def test_unresolved_runs_without_a_model_argument_and_has_a_distinct_signature(self):
        rt = self.rt(Lister(None))
        for rid, tier in ((CODEX, "medium"), (CODEX, "default"), (AGY, "high")):
            r = rt.resolve(rid, tier)
            self.assertIsNone(r.model)
            self.assertTrue(r.cache_route.endswith("|~default"), r.cache_route)
            self.assertEqual(r.cache_route.split("|")[1], "~default")                            # 단계 이름(light·high)이 아니라 구분되는 값
        self.assertEqual(rt.resolve(CODEX, "medium").resolution, {"model": None, "label": None, "source": "fallback", "stale": False})
        req = RunRequest(system="S", prompt="P", tools=(), mcp_servers=(), schema=None, model=None, tier="deep")
        self.assertNotIn("-m", codex_cli.build_argv(req, workdir="C:/x"))
        self.assertNotIn("--model", agy_cli.argv_for(req))
        with_model = RunRequest(system="S", prompt="P", tools=(), mcp_servers=(), schema=None, model="gemini-4-hydrogen-high", tier="deep")
        argv = agy_cli.argv_for(with_model)
        self.assertEqual(argv[argv.index("--model") + 1], "gemini-4-hydrogen-high")

    def test_claude_cli_keeps_the_service_model_for_the_default_tier(self):
        rt = self.rt(defaults=RunDefaults(model="sonnet"))
        r = rt.snapshot()
        self.assertEqual((r.route.id, r.model, r.cache_route, r.tier), (CLAUDE, "sonnet", "claude_cli|sonnet", "default"))
        self.assertEqual(rt.resolve(CLAUDE, "light").cache_route, "claude_cli|haiku")             # 단계 별칭은 제공자가 최신으로 푼다
        self.assertEqual(self.lister.calls, [])
        self.assertEqual(self.rt().snapshot().cache_route, "claude_cli|haiku")                    # 선택 없음·기본 --model: 서명이 지금과 같다

    def test_resolve_validates_the_tier_and_accepts_old_claude_aliases(self):
        rt = self.rt()
        self.assertEqual(rt.resolve(CLAUDE, "sonnet").tier, "medium")
        self.assertEqual(rt.resolve(CLAUDE, "opus").model, "opus")
        for rid, bad in ((CLAUDE, "gpt"), (CLAUDE, "claude-haiku-5-5"), (CODEX, "gpt-6-sol"), (AGY, "gemini-4-hydrogen-low"), (CODEX, None), (CODEX, "haiku")):
            with self.assertRaises(ConnectError) as cm:
                rt.resolve(rid, bad)
            self.assertEqual((cm.exception.status, cm.exception.code), (422, "invalid"), (rid, bad))

    def test_selection_stores_the_tier_and_old_values_migrate(self):
        st = store(self.tmp)
        rt = self.rt(st=st)
        out = rt.select(CLAUDE, "opus", rt._doc()["rev"])                                        # 예전 별칭
        self.assertEqual(out["selection"], {"route": CLAUDE, "model": "high", "effort": "default"})
        self.assertEqual(st.snapshot()["selection"]["models"], {CLAUDE: "high"})
        self.assertEqual(rt.snapshot().cache_route, "claude_cli|opus")
        out = rt.select(CLAUDE, None, out["rev"])                                                # 모델 없이 고르면 기억된 단계
        self.assertEqual(out["selection"]["model"], "high")
        legacy = {"route": CLAUDE, "models": {CLAUDE: "sonnet", CODEX: None, AGY: "gemini-4-hydrogen-xhigh"}}
        self.assertEqual(selection.lenient(legacy), {"route": CLAUDE, "models": {CLAUDE: "medium", CODEX: "default", AGY: "default"}, "efforts": {AGY: "xhigh"}})

    def test_providers_view_gives_tiers_with_resolved(self):
        rt = self.rt(defaults=RunDefaults(model="haiku"))
        self.d.refresh(CODEX)
        with tc.route_listed(OAUTH):               # 숨긴 경로의 행도 같은 규칙으로 만들어진다
            rows = {r["id"]: r for r in rt.providers_view()["routes"]}
        for rid in (CLAUDE, CODEX, AGY):
            self.assertEqual([m["id"] for m in rows[rid]["models"]], ["default", "light", "medium", "high"])
            self.assertEqual([m["default"] for m in rows[rid]["models"]], [True, False, False, False])
            self.assertEqual(rows[rid]["model"], "default")
        by = lambda rid: {m["id"]: m["resolved"] for m in rows[rid]["models"]}                   # noqa: E731
        self.assertEqual(by(CLAUDE)["default"], {"model": "haiku", "label": "haiku", "source": "alias", "stale": False, "effort": None})
        self.assertEqual(by(CLAUDE)["high"]["model"], "opus")
        self.assertEqual(by(CODEX)["medium"], {"model": "gpt-6.2-sol", "label": "GPT-6.2-SOL", "source": "live", "stale": False, "effort": None})
        self.assertEqual(by(CODEX)["default"], {"model": "gpt-6-luna", "label": "GPT-6-LUNA", "source": "live", "stale": False, "effort": None})   # 기본 = 라이트. 목록이 깊이를 주지 않아 low 를 걸지 않는다
        self.assertEqual(by(AGY)["high"], {"model": None, "label": "제공자 기본 모델의 낮은 깊이", "source": "fallback", "stale": False, "effort": None})   # 아직 받지 못했다: --effort low 로 돈다
        listed = models.view(AGY, lambda rid, t: mt.Resolution("gemini-4-hydrogen-low", "Gemini 4 Hydrogen (Low)", "live"))
        self.assertEqual({m["resolved"]["label"] for m in listed}, {"Gemini 4 Hydrogen (Low)"})                 # 모델을 풀었으면 폴백 이름을 쓰지 않는다
        self.assertEqual({m["id"]: m["resolved"]["source"] for m in rows[OAUTH]["models"]}["light"], "unresolved")     # 어댑터가 없는 Route: 조회하지 않고 unresolved
        self.assertEqual(self.lister.calls, [(CODEX, ("debug", "models"))])                       # providers_view 는 조회하지 않는다(예약만)

    def test_providers_view_does_not_wait_for_a_slow_listing(self):
        gate = threading.Event()
        rt = self.rt(Lister(lambda rid: (gate.wait(5), CODEX_NOW)[1]))
        rt.model_dir = ModelDirectory(self.lister, clock=Clock())          # 실제 스레드
        t0 = time.monotonic()
        rt.providers_view()
        rt.resolve(CODEX, "high")
        self.assertLess(time.monotonic() - t0, 1.0)
        gate.set()

    def test_explicit_actions_list_once_synchronously_but_selection_does_not_repeat(self):
        rt = self.rt()
        rt.select(CODEX, "medium", rt._doc()["rev"])
        self.assertEqual([c[0] for c in self.lister.calls], [CODEX])
        rt.select(CODEX, "high", rt._doc()["rev"])                                               # 이미 받은 목록은 다시 받지 않는다
        self.assertEqual(len(self.lister.calls), 1)
        rt.check(CODEX)                                                                          # 연결 확인은 새로 받는다
        self.assertEqual(len(self.lister.calls), 2)
        rt.select(AGY, "light", rt._doc()["rev"], "low")
        self.assertEqual([c[0] for c in self.lister.calls], [CODEX, CODEX, AGY])
        self.assertEqual(rt.resolve(AGY).model, "gemini-4-hydrogen-low")                         # 기억된 크기(light)와 깊이(low)를 푼다
        self.assertEqual(rt.resolve(AGY, "high", "high").model, "gemini-4-hydrogen-high")

    def test_a_failed_listing_does_not_fail_selection_or_check(self):
        rt = self.rt(Lister(RuntimeError("boom")))
        out = rt.select(CODEX, "high", rt._doc()["rev"])
        self.assertEqual(out["selection"], {"route": CODEX, "model": "high", "effort": "default"})
        self.assertEqual(rt.check(CODEX).state, "logged_in")
        self.assertIsNone(rt.resolve(CODEX).model)

    def test_start_background_checks_lists_models_for_enabled_routes_only(self):
        rt = self.rt()
        rt.environ = {"WASK_DISABLE_ROUTES": AGY}
        t = rt.start_background_checks()
        t.join(10)
        self.d.run()
        self.assertEqual([c[0] for c in self.lister.calls], [CODEX, "openai.siwc"])               # 차단한 Route(agy)의 CLI 는 부르지 않는다

    def test_unavailable_route_is_never_listed(self):
        rt = self.rt()
        self.assertIsNone(rt._list_models("claude.oauth", ()))

    def test_playground_trace_summary_carries_the_tier_and_source(self):
        rt = self.rt()
        self.d.refresh(CODEX)
        r = rt.resolve(CODEX, "light")
        self.assertEqual((r.tier, (r.resolution or {}).get("source")), ("light", "live"))


# ---------------------------------------------------------------- 실제 실행 경계(가짜 스크립트)
FAKE_LISTER = r'''
import json, sys, time
args = sys.argv[1:]
mode = args[0] if args else ""
if args[-2:] == ["debug", "models"]:
    if mode == "--fail":
        sys.exit(3)
    if mode == "--slow":
        time.sleep(30)
    if mode == "--big":
        sys.stdout.write("x" * (5 * 1024 * 1024))
        sys.exit(0)
    print(json.dumps({"models": [{"slug": "gpt-6.2-sol", "display_name": "Sol", "visibility": "list"},
                                 {"slug": "gpt-6.2-astra", "display_name": "Astra", "visibility": "list"},
                                 {"slug": "gpt-6-luna", "display_name": "Luna", "visibility": "list"}]}))
elif args[-1:] == ["models"]:
    sys.stderr.write("Fetching available models...\n")
    for i in ("gemini-4-hydrogen-high", "gemini-4-hydrogen-low"):
        print(i + "\t" + i)
else:
    sys.exit(9)
'''


# ---------------------------------------------------------------- claude.oauth: Models API 목록 + 단계
import contextlib  # noqa: E402


@contextlib.contextmanager
def oauth_adapter_present():
    """어댑터가 붙은 빌드를 흉내 낸다(routes.ADAPTERS 한 값을 뒤집고, 숨긴 Route 는 목록에 올린다)."""
    old = routes.ADAPTERS.get(OAUTH)
    routes.ADAPTERS[OAUTH] = True
    try:
        with tc.route_listed(OAUTH):
            yield
    finally:
        routes.ADAPTERS[OAUTH] = old


class OauthClassifyTest(unittest.TestCase):
    def test_both_id_shapes_and_dated_snapshots_parse(self):
        rows = [("claude-opus-4-1-20250805", ((4, 1), "opus")), ("claude-sonnet-4-20250514", ((4,), "sonnet")),
                ("claude-3-5-haiku-20241022", ((3, 5), "haiku")), ("claude-3-opus-20240229", ((3,), "opus")),
                ("claude-haiku-5-5", ((5, 5), "haiku")), ("claude-sonnet-4-5-20250929", ((4, 5), "sonnet")), ("claude-fable-5-2", ((5, 2), "fable"))]
        for mid, want in rows:
            self.assertEqual(mt.describe(OAUTH, mid), want, mid)
        for bad in ("gpt-6-sol", "claude", "claude-opus", "claude-opus-x", "claude-opus-4-20250514-x", "opus-4", None, 5):
            self.assertIsNone(mt.describe(OAUTH, bad), bad)

    def test_pick_takes_the_latest_created_per_family_and_ignores_unknown_families(self):
        self.assertEqual(picks(OAUTH, OAUTH_NOW), {"light": "claude-haiku-5-5", "medium": "claude-sonnet-5-5", "high": "claude-opus-5-1"})   # fable 은 단계 밖

    def test_created_at_decides_when_both_have_it_otherwise_the_version_number(self):
        self.assertEqual(picks(OAUTH, oauth_json(("claude-opus-5-1", "2026-01-01T00:00:00Z"), ("claude-opus-4-9", "2026-12-01T00:00:00Z")))["high"],
                         "claude-opus-4-9")                                                       # 출시 시각이 우선
        self.assertEqual(picks(OAUTH, oauth_json("claude-opus-4-9", "claude-opus-5-1", "claude-opus-5-0"))["high"], "claude-opus-5-1")   # 시각이 없으면 버전
        self.assertEqual(picks(OAUTH, oauth_json("claude-opus-5-1", ("claude-opus-4-9", "2026-12-01T00:00:00Z")))["high"], "claude-opus-5-1")  # 한쪽만 있으면 버전
        same = oauth_json(("claude-sonnet-4-5", "2026-03-01T00:00:00Z"), ("claude-sonnet-4-6", "2026-03-01T00:00:00Z"))
        self.assertEqual(picks(OAUTH, same)["medium"], "claude-sonnet-4-6")                         # 시각이 같으면 버전
        tie = oauth_json("claude-haiku-5-5", "claude-haiku-5-5-20261101")
        self.assertEqual(picks(OAUTH, tie)["light"], "claude-haiku-5-5")                            # 완전히 같으면 먼저 나온 것

    def test_default_tier_follows_light_only_for_routes_that_need_a_model(self):
        entries = mt.parse_listing(OAUTH, OAUTH_NOW)
        self.assertEqual(mt.resolve_static(OAUTH, "default", entries)[::2], ("claude-haiku-5-5", "listed"))
        self.assertEqual(mt.resolve_static(OAUTH, "default", None), (None, None, "unresolved"))
        self.assertEqual(mt.resolve_static(OAUTH, "high", None), (None, None, "unresolved"))
        self.assertEqual(mt.resolve_static(OAUTH, "nope", entries), (None, None, "fallback"))
        self.assertEqual(mt.resolve_static(CLAUDE, "default", None, "haiku"), ("haiku", "haiku", "alias"))   # 별칭형은 서비스 --model 그대로

    def test_parse_anthropic_shapes(self):
        e = mt.parse_listing(OAUTH, oauth_json(("claude-haiku-5-5", "2026-11-01T00:00:00Z")))
        self.assertEqual((e[0].id, e[0].label, e[0].created), ("claude-haiku-5-5", "CLAUDE-HAIKU-5-5", 1793491200.0))
        self.assertEqual(mt.parse_anthropic(json.dumps([{"id": "claude-opus-5-1"}]))[0], mt.Entry("claude-opus-5-1", "claude-opus-5-1", None))   # 최상위 배열도
        for bad in (None, "", "not json", "{}", json.dumps({"data": []}), json.dumps({"data": "x"}), json.dumps({"data": [{"id": "a b"}, {"nope": 1}, 3]}), json.dumps(5)):
            self.assertIsNone(mt.parse_anthropic(bad), bad)
        kept = mt.parse_listing(OAUTH, json.dumps({"data": [{"id": "claude-fable-5-2"}, {"id": "other"}]}))
        self.assertEqual([x.id for x in kept], ["claude-fable-5-2"])                                # id 모양이 맞는 항목만 둔다(단계에 안 맞는 계열도 저장, 고르지 않는다)
        self.assertEqual(mt.pick(OAUTH, kept), {})
        for v, want in (("2026-11-01T00:00:00+09:00", 1793458800.0), (1793491200, 1793491200.0), ("garbage", None), (True, None), (0, None), (-5, None), ({}, None)):
            self.assertEqual(mt._created(v), want, v)

    def test_legacy_oauth_values_are_migrated_by_word(self):
        self.assertEqual(selection.lenient({"route": OAUTH, "models": {OAUTH: "claude-haiku-5-5"}}), {"route": OAUTH, "models": {OAUTH: "light"}})
        self.assertEqual(selection.lenient({"route": None, "models": {OAUTH: "claude-opus-5-5"}})["models"], {OAUTH: "high"})
        self.assertEqual(selection.lenient({"route": None, "models": {OAUTH: "weird"}})["models"], {})
        with self.assertRaises(selection.SelectionInvalid):
            selection.normalize({"route": None, "models": {OAUTH: "claude-haiku-5-5"}})           # 쓰기 경로는 단계만
        self.assertEqual(selection.normalize({"route": OAUTH, "models": {OAUTH: "medium"}})["models"], {OAUTH: "medium"})


class OauthDirectoryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wowf_models_oa_", dir=TMP_ROOT))
        self.addCleanup(shutil.rmtree, str(self.tmp), True)

    def test_every_tier_including_default_resolves_from_the_live_list(self):
        d = directory(Lister(OAUTH_NOW))
        self.assertEqual(d.resolve(OAUTH, "high").source, "unresolved")                            # 받기 전: 기다리지 않고 unresolved
        d.run()
        got = {t: d.resolve(OAUTH, t) for t in mt.TIERS}
        self.assertEqual({t: r.model for t, r in got.items()},
                         {"default": "claude-haiku-5-5", "light": "claude-haiku-5-5", "medium": "claude-sonnet-5-5", "high": "claude-opus-5-1"})
        self.assertEqual({r.source for r in got.values()}, {"live"})

    def test_failure_keeps_the_last_list_and_marks_it_stale_a_missing_list_stays_unresolved(self):
        clock = Clock()
        lister = Lister(OAUTH_NOW)
        d = directory(lister, clock)
        d.refresh(OAUTH)
        lister.out = None
        clock.t += model_directory.TTL_S + 1
        r = d.resolve(OAUTH, "high")
        self.assertEqual((r.model, r.source, r.stale), ("claude-opus-5-1", "cache", True))
        d2 = directory(Lister(None))
        d2.resolve(OAUTH, "high")
        d2.run()
        self.assertEqual(d2.resolve(OAUTH, "high").source, "unresolved")

    def test_cache_file_keeps_ids_labels_and_created_only_and_reloads(self):
        path = self.tmp / "model_cache.json"
        d = directory(Lister(OAUTH_NOW), path=path)
        d.refresh(OAUTH)
        doc = json.loads(path.read_text(encoding="utf-8"))
        rows = doc["routes"][OAUTH]["models"]
        self.assertEqual({k for r in rows for k in r}, {"id", "label", "created"})
        self.assertEqual(set(doc["routes"][OAUTH]), {"fetched_at", "models"})
        d2 = directory(Lister(None), path=path)
        r = d2.resolve(OAUTH, "high")
        self.assertEqual((r.model, r.source), ("claude-opus-5-1", "cache"))
        self.assertEqual(d2.entries(OAUTH)[0].created, 1790812800.0)                                # 시각도 되살린다(최신 판정에 쓴다)


class OauthRuntimeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wowf_models_or_", dir=TMP_ROOT))
        self.addCleanup(shutil.rmtree, str(self.tmp), True)

    def rt(self, out=OAUTH_NOW, **kw):
        self.lister = Lister(out)
        self.d = directory(self.lister)
        st = store(self.tmp)
        st.set_ack("notice", OAUTH, "36e-risk-1")
        rt = ConnectRuntime(st, None, cache_route=sv.cache_route, environ={}, runner=GuardRunner(), model_dir=self.d, **kw)
        rt._auth[OAUTH] = LoggedIn(rt.ctx)
        return rt

    def test_resolved_tier_runs_with_the_listed_model_and_signs_it(self):
        rt = self.rt()
        with oauth_adapter_present():
            self.d.refresh(OAUTH)
            rt.select(OAUTH, "default", rt._doc()["rev"])
            r = rt.resolve(OAUTH, "high")
            self.assertEqual((r.gate.passed, r.model, r.tier, r.resolution["source"]), (True, "claude-opus-5-1", "high", "live"))
            self.assertRegex(r.cache_route, r"^claude_oauth\.[0-9a-f]{8}\|claude-opus-5-1$")
            self.assertEqual(rt.resolve(OAUTH).model, "claude-haiku-5-5")                           # 기본 단계는 라이트를 따른다
            self.assertEqual(rt.providers_view()["setup"], {"needed": False, "reason": None})

    def test_unresolved_is_selectable_but_refused_with_model_unresolved(self):
        rt = self.rt(None)
        with oauth_adapter_present():
            doc = rt.select(OAUTH, "high", rt._doc()["rev"])
            self.assertEqual(doc["selection"], {"route": OAUTH, "model": "high", "effort": "default"})   # 선택은 된다
            r = rt.resolve(OAUTH)
            self.assertEqual((r.gate.passed, r.gate.reason, r.model), (False, "model_unresolved", None))
            res = r.ask_fn({})
            self.assertEqual((res["ok"], res["error_kind"]), (False, "model_unresolved"))
            self.assertTrue(r.cache_route.endswith("|~default"))
            self.assertTrue(errors.skip_salvage(res))
            v = rt.providers_view()
            self.assertEqual((v["ready"], v["setup"]["reason"]), (False, "model_unresolved"))
            self.assertEqual(rt.state_summary(), {"route": OAUTH, "ready": False, "reason": "model_unresolved", "rev": rt.settings.snapshot()["rev"]})
            card = next(x for x in v["routes"] if x["id"] == OAUTH)
            self.assertEqual(card["gate"], {"passed": True, "reason": None})                       # 선택 시점 관문은 통과
            self.assertEqual({m["resolved"]["source"] for m in card["models"]}, {"unresolved"})
            row = next(x for x in rt.readiness()["routes"] if x["id"] == OAUTH)
            self.assertEqual((row["ready"], row["reason"]), (False, "model_unresolved"))
            self.lister.out = OAUTH_NOW                                                             # 목록을 받으면 풀린다
            self.d.refresh(OAUTH)
            self.assertTrue(rt.resolve(OAUTH).gate.passed)
            self.assertEqual(rt.providers_view()["setup"]["reason"], None)

    def test_login_problems_are_reported_before_an_unresolved_model(self):
        rt = self.rt(None)
        with oauth_adapter_present():
            rt.select(OAUTH, "light", rt._doc()["rev"])
            rt.status.set(OAUTH, RouteStatus("logged_out", checked_at=1e18))
            self.assertEqual(rt.providers_view()["setup"]["reason"], "logged_out")
            self.assertEqual(rt.resolve(OAUTH).gate.reason, "auth_required")

    def test_without_an_adapter_nothing_is_listed_and_the_route_stays_unresolved(self):
        rt = self.rt()
        self.assertTrue(routes.adapter_missing(OAUTH))
        r = rt.resolve(OAUTH, "light")
        self.assertEqual((r.gate.reason, r.resolution["source"], r.model), ("adapter_missing", "unresolved", None))
        rt.providers_view()
        rt.start_background_checks().join(5)
        self.d.run()
        self.assertNotIn(OAUTH, [c[0] for c in self.lister.calls])                                  # 자격 증명이 없으니 조회를 시도하지 않는다
        self.assertEqual(self.d.pending, [])

    def test_the_credentialed_auth_provider_fetches_and_failures_become_none(self):
        rt = ConnectRuntime(None, None, cache_route=sv.cache_route, environ={}, runner=GuardRunner(), model_dir=ModelDirectory(None))
        seen = []

        class Auth(BaseAuth):
            def list_models(self, timeout):
                seen.append(timeout)
                return OAUTH_NOW
        rt._auth[OAUTH] = Auth(rt.ctx)
        with oauth_adapter_present():
            self.assertEqual(rt._list_models(OAUTH, ("GET", "/v1/models")), OAUTH_NOW)
            self.assertEqual(seen, [model_directory.LIST_TIMEOUT_S])

            class Boom(BaseAuth):
                def list_models(self, timeout):
                    raise RuntimeError("secret-token-123")
            rt._auth[OAUTH] = Boom(rt.ctx)
            self.assertIsNone(rt._list_models(OAUTH, ("GET", "/v1/models")))                        # 예외는 밖으로 나오지 않는다
            rt._auth[OAUTH] = BaseAuth(rt.ctx)
            self.assertIsNone(rt._list_models(OAUTH, ("GET", "/v1/models")))                        # 기본 공급자는 조회하지 않는다
        self.assertIsNone(rt._list_models(OAUTH, ("GET", "/v1/models")))                            # 어댑터 없음

    def test_the_playground_route_error_carries_the_code_and_a_one_line_message(self):
        from wask import playground
        e = playground.PlaygroundError.gate(OAUTH, "model_unresolved")
        self.assertEqual((e.code, e.status, e.as_dict()["route"]), ("model_unresolved", playground.GATE_STATUS, OAUTH))
        self.assertEqual(e.message, errors.MESSAGES["model_unresolved"])
        self.assertNotIn("\n", e.message)

    def test_no_model_id_literal_for_any_route_remains_in_the_connect_code(self):
        for name in ("models.py", "runtime.py", "selection.py", "model_directory.py", "routes.py"):
            src = (HERE / "wask" / "connect" / name).read_text(encoding="utf-8")
            self.assertIsNone(re.search(r"claude-(haiku|sonnet|opus)-\d|gpt-\d|gemini-\d", src), name)


class BoundaryTest(unittest.TestCase):
    """`_list_models` 가 실제로 자식 프로세스를 만든다(가짜 스크립트). 인증 변수는 자식 환경에서 빠지고, 시간 초과·실패·큰 출력은 None 이다."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wowf_models_bd_", dir=TMP_ROOT))
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        self.script = self.tmp / "lister_script.py"
        self.script.write_text(FAKE_LISTER, encoding="utf-8")

    def rt(self, mode=None, env=None):
        env = dict(os.environ if env is None else env)
        from wask.connect import agy_auth, spawn
        argv = [sys.executable, str(self.script)] + ([mode] if mode else [])
        rt = ConnectRuntime(None, None, cache_route=sv.cache_route, environ=env, runner=GuardRunner(), model_dir=ModelDirectory(None))
        cloc = codex_auth.CodexLocator(environ=env, custom=argv)
        rt._auth[CODEX] = codex_auth.CodexAuth(rt.ctx, locator=cloc, spawner=codex_auth.CodexSpawner(cloc, environ=env))
        aloc = agy_auth.AgyLocator(agy_auth.AGY, environ=env, custom=argv)
        rt._auth[AGY] = agy_auth.AgyAuth(rt.ctx, locator=aloc, spawner=spawn.ChildSpawner(aloc, environ=env))
        return rt

    def test_both_listing_commands_run_and_parse(self):
        rt = self.rt()
        d = ModelDirectory(rt._list_models, clock=Clock())
        self.assertTrue(d.refresh(CODEX))
        self.assertTrue(d.refresh(AGY))
        self.assertEqual({t: d.resolve(CODEX, t).model for t in ("light", "medium", "high")},
                         {"light": "gpt-6-luna", "medium": "gpt-6.2-sol", "high": "gpt-6.2-astra"})
        self.assertEqual((d.resolve(AGY, "light", None, "low").model, d.resolve(AGY, "light").model, d.resolve(AGY, "default").model),
                         ("gemini-4-hydrogen-low",) * 3)       # 가벼움·기본 단계의 기본 깊이는 low(tier_efforts)

    def test_failure_exit_timeout_and_oversize_are_none(self):
        self.assertIsNone(self.rt("--fail")._list_models(CODEX, ("debug", "models")))
        big = self.rt("--big")._list_models(CODEX, ("debug", "models"))
        self.assertTrue(big is None or len(big) > model_directory.OUTPUT_MAX)                     # 큰 출력은 디렉터리가 거절한다
        d = ModelDirectory(self.rt("--big")._list_models, clock=Clock())
        self.assertFalse(d.refresh(CODEX))
        old = model_directory.LIST_TIMEOUT_S
        model_directory.LIST_TIMEOUT_S = 0.8
        self.addCleanup(setattr, model_directory, "LIST_TIMEOUT_S", old)
        t0 = time.monotonic()
        self.assertIsNone(self.rt("--slow")._list_models(CODEX, ("debug", "models")))
        self.assertLess(time.monotonic() - t0, 10)

    def test_auth_variables_are_stripped_from_the_child_environment(self):
        script = self.tmp / "env_script.py"
        script.write_text("import os, sys\nsys.stdout.write(','.join(sorted(k for k in os.environ if k.startswith(('ANTHROPIC_', 'OPENAI_', 'CODEX_API')))) + '|' + str('PATH' in os.environ))\n", encoding="utf-8")
        env = {**os.environ, "OPENAI_API_KEY": "sentinel", "ANTHROPIC_API_KEY": "sentinel", "CODEX_API_KEY": "sentinel"}
        patched = unittest.mock.patch.dict(os.environ, {"OPENAI_API_KEY": "sentinel", "ANTHROPIC_API_KEY": "sentinel", "CODEX_API_KEY": "sentinel"})
        patched.start()                                                                              # 상속하는 프로세스 환경에도 둔다(걸러 내지 않으면 자식에 새어 나간다)
        self.addCleanup(patched.stop)
        rt = ConnectRuntime(None, None, cache_route=sv.cache_route, environ=env, runner=GuardRunner(), model_dir=ModelDirectory(None))
        loc = codex_auth.CodexLocator(environ=env, custom=[sys.executable, str(script)])
        rt._auth[CODEX] = codex_auth.CodexAuth(rt.ctx, locator=loc, spawner=codex_auth.CodexSpawner(loc, environ=env))
        self.assertEqual(rt._list_models(CODEX, ("debug", "models")), "|True")

    def test_a_missing_cli_or_unsupported_install_lists_nothing(self):
        env = {"PATH": str(self.tmp)}
        rt = ConnectRuntime(None, None, cache_route=sv.cache_route, environ=env, runner=GuardRunner(), model_dir=ModelDirectory(None))
        loc = codex_auth.CodexLocator(environ=env, custom=[str(self.tmp / "nowhere.exe")])
        rt._auth[CODEX] = codex_auth.CodexAuth(rt.ctx, locator=loc, spawner=codex_auth.CodexSpawner(loc, environ=env))
        self.assertIsNone(rt._list_models(CODEX, ("debug", "models")))
        rt2 = ConnectRuntime(None, None, cache_route=sv.cache_route, environ={}, runner=GuardRunner(), model_dir=ModelDirectory(None), auth_context=None)
        rt2.ctx.locate = None
        self.assertIsNone(rt2._list_models(CODEX, ("debug", "models")))                          # 연결되지 않은 컨텍스트는 아무것도 만들지 않는다


# ---------------------------------------------------------------- 두 번째 축: 추론 깊이
def codex_levels_json(**levels) -> str:
    """slug → 지원 깊이 목록(None 이면 필드 없음)인 `codex debug models` 모양."""
    rows = []
    for slug, lv in levels.items():
        row = {"slug": slug.replace("_", "-").replace("P", "."), "display_name": slug, "visibility": "list", "priority": len(rows) + 1}
        if lv is not None:
            row["supported_reasoning_levels"] = [{"effort": e, "description": "d"} for e in lv]
        rows.append(row)
    return json.dumps({"models": rows})


ALL_LV = ("low", "medium", "high", "xhigh", "max", "ultra")
CODEX_LV = codex_levels_json(gpt_6P2_sol=ALL_LV, gpt_6P2_astra=ALL_LV, gpt_6_luna=("low", "medium", "high"))


class EffortAxisTest(unittest.TestCase):
    """모델 크기(단계)와 추론 깊이는 독립이다. 깊이는 Route 마다 방법이 다르고(codex 인자, agy 모델 id 접미사, claude.oauth 없음), 걸 수 없으면 덮어쓰지 않는다."""

    def test_levels_are_read_from_the_codex_listing_and_unreadable_ones_are_unknown(self):
        es = {e.id: e.levels for e in mt.parse_listing(CODEX, CODEX_LV)}
        self.assertEqual(es["gpt-6-luna"], ("low", "medium", "high"))
        self.assertEqual(es["gpt-6.2-sol"], ALL_LV)
        for bad in (None, "x", {}, 3):
            self.assertIsNone(mt._levels(bad), bad)
        self.assertEqual(mt._levels([]), ())                                                     # 알려 줬는데 비어 있다: 아무 깊이도 지원하지 않는다
        self.assertEqual(mt._levels(["low", {"effort": "high"}, {"effort": 3}, "Bad Name", "low"]), ("low", "high"))
        none = mt.parse_listing(CODEX, codex_levels_json(gpt_6_sol=None))
        self.assertIsNone(none[0].levels)

    def test_codex_depth_is_limited_to_what_the_chosen_model_supports(self):
        es = mt.parse_listing(CODEX, CODEX_LV)
        self.assertEqual(mt.resolve_pair(CODEX, "high", "xhigh", es), ("gpt-6.2-astra", "gpt_6P2_astra", "listed", "xhigh", "applied"))
        self.assertEqual(mt.resolve_pair(CODEX, "light", "high", es)[3:], ("high", "applied"))
        self.assertEqual(mt.resolve_pair(CODEX, "light", "xhigh", es)[3:], (None, "fallback"))       # luna 는 xhigh 를 지원하지 않는다: 덮어쓰지 않는다
        self.assertEqual(mt.resolve_pair(CODEX, "light", "xhigh", es)[0], "gpt-6-luna")               # 모델은 그대로 풀린다
        self.assertEqual(mt.resolve_pair(CODEX, "medium", "default", es)[3:], (None, "default"))
        self.assertEqual(mt.allowed_levels(CODEX, es, "gpt-6-luna"), frozenset({"low", "medium", "high"}))
        self.assertEqual(mt.allowed_levels(CODEX, es, "gpt-6.2-sol"), frozenset({"low", "medium", "high", "xhigh"}))      # max·ultra 는 두 번째 축이 내지 않는다
        self.assertEqual(mt.allowed_levels(CODEX, es, "gpt-nope"), frozenset())

    def test_codex_default_size_uses_only_depths_every_listed_model_supports(self):
        es = mt.parse_listing(CODEX, CODEX_LV)
        self.assertEqual(mt.resolve_pair(CODEX, "default", "medium", es), ("gpt-6-luna", "gpt_6_luna", "listed", "medium", "applied"))   # 기본 단계 = 라이트(luna)
        self.assertEqual(mt.resolve_pair(CODEX, "default", "xhigh", es), ("gpt-6-luna", "gpt_6_luna", "listed", None, "fallback"))      # luna 가 지원하지 않는다: 걸지 않는다
        self.assertEqual(mt.allowed_levels(CODEX, es, None), frozenset({"low", "medium", "high"}))     # 모델을 풀지 못했을 때는 목록 공통 값만

    def test_unknown_levels_do_not_override(self):
        es = mt.parse_listing(CODEX, codex_levels_json(gpt_6_sol=None, gpt_6_luna=None))
        self.assertEqual(mt.resolve_pair(CODEX, "medium", "high", es)[3:], (None, "fallback"))
        self.assertEqual(mt.resolve_pair(CODEX, "medium", "high", None)[3:], (None, "fallback"))       # 목록이 없다

    def test_claude_oauth_and_unknown_routes_have_no_depth_axis(self):
        self.assertEqual(models.efforts_for(OAUTH), ())
        self.assertEqual(models.effort_view(OAUTH), [])
        self.assertTrue(models.valid_effort(OAUTH, "default"))
        self.assertFalse(models.valid_effort(OAUTH, "high"))
        self.assertEqual(mt.resolve_pair(OAUTH, "light", "high", None)[3:], (None, "fallback"))
        self.assertEqual(mt.resolve_pair(CLAUDE, "high", "high"), ("opus", "opus", "alias", "high", "applied"))           # 별칭형은 목록 없이 건다
        self.assertEqual(mt.resolve_pair(CLAUDE, "default", "xhigh", None, "haiku"), ("haiku", "haiku", "alias", "xhigh", "applied"))
        self.assertEqual(mt.resolve_pair(CLAUDE, "high", "max")[3:], (None, "default"))                                    # 두 번째 축에 없는 값은 요청으로 보지 않는다(API 가 먼저 거른다)
        self.assertEqual(mt.resolve_pair("nope.x", "light", "high", None)[3:], (None, "fallback"))

    def test_depth_choices_are_exactly_what_each_route_supports(self):
        ids = lambda rid: [e.id for e in models.efforts_for(rid)]               # noqa: E731
        self.assertEqual(ids(CODEX), ["default", "low", "medium", "high", "xhigh"])
        self.assertEqual(ids(AGY), ["default", "low", "medium", "high", "xhigh"])
        self.assertEqual(ids(CLAUDE), ["default", "low", "medium", "high", "xhigh"])
        self.assertEqual([e.label for e in models.efforts_for(CODEX)], ["기본", "낮음", "중간", "높음", "최고"])
        self.assertEqual([e.default for e in models.efforts_for(CODEX)], [True, False, False, False, False])
        for rid in (CODEX, AGY):
            self.assertFalse(models.valid_effort(rid, "max"))
            self.assertFalse(models.valid_effort(rid, None))
            self.assertFalse(models.valid_effort(rid, 3))

    def test_codex_argv_carries_the_depth_only_when_asked(self):
        req = RunRequest(system="S", prompt="P", tools=(), mcp_servers=(), schema=None, model="gpt-6-sol", tier="deep")
        plain = codex_cli.build_argv(req, workdir="C:/x")
        deep = codex_cli.build_argv(req, workdir="C:/x", effort="xhigh")
        self.assertNotIn("model_reasoning_effort", " ".join(plain))
        i = deep.index("-c", deep.index("-m"))
        self.assertEqual(deep[i:i + 2], ["-c", 'model_reasoning_effort="xhigh"'])
        without = list(deep)
        del without[i:i + 2]
        self.assertEqual(without, plain)                                         # 깊이 인자 둘만 늘어난다
        self.assertEqual(codex_cli.build_argv(req, workdir="C:/x", effort=None), plain)
        self.assertEqual(codex_cli.CodexCliExecutor(effort="high").effort, "high")
        self.assertIn("effort", inspect.signature(codex_cli.CodexCliExecutor.for_runtime).parameters)


class ClaudeEffortTest(unittest.TestCase):
    """claude.cli 의 깊이는 CLI `--effort` 다. 깊이가 없으면 argv 는 이전과 같다(골든이 같은 사실을 본다)."""

    def req(self, **kw):
        from wask.executors.claude_cli import ClaudeCliExecutor  # noqa: F401
        return RunRequest(system="S", prompt="P", tools=("WebSearch", "mcp__wowdb__search"), mcp_servers=(), schema={"type": "object"}, model="haiku",
                          tier="deep", max_turns=5, budget_usd=0.5, **kw)

    def test_effort_is_appended_at_the_end_and_absent_means_identical_argv(self):
        from wask.executors import claude_cli as cc
        for stream in (False, True):
            plain = cc.build_argv(self.req(), stream=stream)
            self.assertEqual(cc.build_argv(self.req(), stream=stream, effort=None), plain)
            self.assertEqual(cc.build_argv(self.req(), stream=stream, effort=""), plain)
            deep = cc.build_argv(self.req(), stream=stream, effort="xhigh")
            self.assertEqual(deep, plain + ["--effort", "xhigh"])
        self.assertEqual(cc.ClaudeCliExecutor().effort, None)
        self.assertEqual(cc.ClaudeCliExecutor(effort="high").effort, "high")

    def test_the_runner_hands_the_depth_to_the_cli_executor_only_when_asked(self):
        import wask.claude_runner as cr
        sig = inspect.signature(cr.ask).parameters
        self.assertIn("effort", sig)
        self.assertIn("effort", inspect.signature(cr.ask_stream).parameters)
        self.assertIsNone(sig["effort"].default)

    def test_a_depth_forces_the_streaming_path_and_reaches_the_executor_only_when_given(self):
        import wask.claude_runner as cr
        seen = []
        with unittest.mock.patch.object(cr, "ask_stream", lambda q, on_event, **kw: seen.append(("stream", sorted(kw))) or {"ok": True}), \
                unittest.mock.patch.object(cr, "validate_query", lambda q: q), unittest.mock.patch.object(cr, "cache_key", lambda q: "k"), \
                unittest.mock.patch.object(cr, "prompt_with_prefetch", lambda *a, **k: ("p", None)), \
                unittest.mock.patch.object(cr, "build_cmd", lambda *a, **k: seen.append("cmd") or ["claude"]):
            cr.ask({"text": "q"}, tier="fast", effort="high")                                   # on_event 없이도 스트리밍 경로(실행기에 깊이)
            self.assertEqual(seen[-1][0], "stream")
            self.assertIn("effort", seen[-1][1])
            seen.clear()
            def no_cli(*a, **k):
                raise FileNotFoundError()
            cr.ask({"text": "q"}, tier="fast", runner=no_cli)                                   # 깊이가 없으면 예전 경로(비스트리밍)
            self.assertEqual(seen, ["cmd"])
            seen.clear()
            cr.ask({"text": "q"}, tier="deep", on_event=lambda e: None)
            self.assertNotIn("effort", seen[-1][1])                                             # 깊이가 없으면 인자가 없다

    def test_runtime_passes_the_depth_to_the_runner_and_signs_it(self):
        class Runner:
            MODEL = "haiku"
            calls = []

            def ask(self, q, *, model, budget=None, timeout=180, on_event=None, state_mcp=None, game_mcp=None, tier="deep", proc_holder=None,
                    local_mcp=None, wowdb=True, wiki_mcp=None, effort=None, **kw):
                Runner.calls.append({"model": model, "effort": effort, "stream": on_event is not None, "tier": tier})
                return {"ok": True, "lines": [], "key": "k"}

        tmp = Path(tempfile.mkdtemp(prefix="wowf_effort_cl_", dir=TMP_ROOT))
        self.addCleanup(shutil.rmtree, str(tmp), True)
        rt = ConnectRuntime(store(tmp), None, cache_route=sv.cache_route, environ={}, runner=Runner(), model_dir=ModelDirectory(None))
        rt._auth[CLAUDE] = LoggedIn(rt.ctx)
        rt.select(CLAUDE, "high", rt._doc()["rev"], "high")
        r = rt.resolve()
        self.assertEqual((r.model, r.effort, r.effort_resolution), ("opus", "high", {"value": "high", "source": "alias", "stale": False}))
        self.assertEqual(r.cache_route, "claude_cli|opus+high")
        r.ask_fn({"text": "q"}, tier="fast")                                                   # 깊이가 있으면 어느 tier 도 스트리밍 경로로 간다
        self.assertEqual(Runner.calls[-1]["effort"], "high")
        plain = rt.resolve(CLAUDE, "high", "default")
        self.assertEqual(plain.cache_route, "claude_cli|opus")                                  # 깊이 기본이면 이전 서명 그대로
        plain.ask_fn({"text": "q"}, tier="fast")
        self.assertEqual(Runner.calls[-1], {"model": "opus", "effort": None, "stream": False, "tier": "fast"})                # 깊이가 없으면 `effort=` 인자 자체가 없다(러너 호출 모양 그대로)
        self.assertEqual(rt.resolve(CLAUDE).cache_route, "claude_cli|opus+high")                # 선택은 기억된 깊이를 따른다
        self.assertEqual(rt.resolve(CLAUDE, "default").cache_route, "claude_cli|haiku+high")   # 기본 단계의 서비스 --model 에도 같은 규칙
        rt2 = ConnectRuntime(store(tmp), None, cache_route=sv.cache_route, environ={}, runner=Runner(), model_dir=ModelDirectory(None))
        rt2._auth[CLAUDE] = LoggedIn(rt2.ctx)
        self.assertEqual(rt2.resolve(CLAUDE, "default", "default").cache_route, "claude_cli|haiku")                     # 선택 없음·기본 깊이: 이전 서명


class CodexDefaultTierTest(unittest.TestCase):
    """codex.cli 기본 단계 = 라이트(luna) + 깊이 low(claude 기본 haiku·agy 기본 hydrogen-low 와 같은 자리). 모델 id 는 목록에서 푼다."""

    def test_resolution_table_for_every_tier_and_depth(self):
        es = mt.parse_listing(CODEX, CODEX_LV)
        luna, sol, astra = ("gpt-6-luna", "gpt_6_luna", "listed"), ("gpt-6.2-sol", "gpt_6P2_sol", "listed"), ("gpt-6.2-astra", "gpt_6P2_astra", "listed")
        want = {
            ("default", "default"): (*luna, "low", "applied"), ("light", "default"): (*luna, "low", "applied"),
            ("medium", "default"): (*sol, None, "default"), ("high", "default"): (*astra, None, "default"),
            ("default", "low"): (*luna, "low", "applied"), ("default", "medium"): (*luna, "medium", "applied"),
            ("default", "high"): (*luna, "high", "applied"), ("default", "xhigh"): (*luna, None, "fallback"),
            ("light", "medium"): (*luna, "medium", "applied"), ("light", "xhigh"): (*luna, None, "fallback"),
            ("medium", "low"): (*sol, "low", "applied"), ("medium", "xhigh"): (*sol, "xhigh", "applied"),
            ("high", "low"): (*astra, "low", "applied"), ("high", "xhigh"): (*astra, "xhigh", "applied"),
        }
        for (tier, eff), w in want.items():
            self.assertEqual(mt.resolve_pair(CODEX, tier, eff, es), w, (tier, eff))

    def test_the_model_comes_from_the_listing_not_a_fixed_id(self):
        es = mt.parse_listing(CODEX, codex_levels_json(gpt_7_luna=("low", "medium"), gpt_6_luna=("low",), gpt_7_sol=ALL_LV))
        self.assertEqual(mt.resolve_pair(CODEX, "default", "default", es)[::3], ("gpt-7-luna", "low"))          # 가장 높은 버전의 luna

    def test_no_low_on_the_light_model_means_no_depth_argument(self):
        es = mt.parse_listing(CODEX, codex_levels_json(gpt_6_luna=("medium", "high"), gpt_6P2_sol=ALL_LV))
        self.assertEqual(mt.resolve_pair(CODEX, "default", "default", es), ("gpt-6-luna", "gpt_6_luna", "listed", None, "fallback"))
        self.assertIsNone(mt.exec_effort(CODEX, mt.EffortResolution("low", mt.SRC_FALLBACK)))                 # 실행기에는 실제로 건 값만 간다
        self.assertIsNone(mt.exec_effort(CODEX, mt.EffortResolution("low", "default")))
        self.assertEqual(mt.exec_effort(CODEX, mt.EffortResolution("low", mt.SRC_LIVE)), "low")

    def test_unknown_levels_or_no_listing_fall_back_to_the_provider_default(self):
        unknown = mt.parse_listing(CODEX, codex_levels_json(gpt_6_luna=None, gpt_6P2_sol=ALL_LV))
        self.assertEqual(mt.resolve_pair(CODEX, "default", "default", unknown), ("gpt-6-luna", "gpt_6_luna", "listed", None, "fallback"))
        self.assertEqual(mt.resolve_pair(CODEX, "default", "default", None), (None, None, "fallback", None, "fallback"))     # 목록 없음: -m 도 깊이도 없다
        no_luna = mt.parse_listing(CODEX, codex_levels_json(gpt_6P2_sol=ALL_LV, gpt_6P2_astra=ALL_LV))
        self.assertEqual(mt.resolve_pair(CODEX, "default", "default", no_luna), (None, None, "fallback", None, "fallback"))  # 공통 값에 low 가 있어도 모델 없이는 걸지 않는다

    def test_siwc_default_tier_is_light(self):
        es = mt.parse_listing("openai.siwc", CODEX_LV)
        self.assertEqual(mt.RULES["openai.siwc"].default_tier, mt.LIGHT)
        self.assertEqual(mt.resolve_pair("openai.siwc", "default", "default", es), ("gpt-6-luna", "gpt_6_luna", "listed", None, "default"))   # 깊이 기본은 정하지 않는다
        self.assertEqual(mt.resolve_pair("openai.siwc", "medium", "default", es), ("gpt-6.2-sol", "gpt_6P2_sol", "listed", None, "default"))
        self.assertEqual(mt.resolve_pair("openai.siwc", "light", "default", es), ("gpt-6-luna", "gpt_6_luna", "listed", None, "default"))

    def test_other_routes_keep_their_default_depth(self):
        self.assertEqual(mt.resolve_pair(CLAUDE, "default", "default", None, "haiku"), ("haiku", "haiku", "alias", None, "default"))
        self.assertEqual(mt.resolve_pair(CLAUDE, "light", "default"), ("haiku", "haiku", "alias", None, "default"))
        agy = mt.parse_listing(AGY, AGY_NOW)
        self.assertEqual(mt.resolve_pair(AGY, "default", "default", agy), ("gemini-4-hydrogen-low", "Gemini-4-Hydrogen-Low", "listed", "low", "default"))
        self.assertIsNone(mt.exec_effort(AGY, mt.EffortResolution("low", "default")))                       # 접미사형은 깊이 인자를 따로 넘기지 않는다

    def test_runtime_passes_luna_and_low_to_the_executor_for_a_default_query(self):
        tmp = Path(tempfile.mkdtemp(prefix="wowf_cxdefault_", dir=TMP_ROOT))
        self.addCleanup(shutil.rmtree, str(tmp), True)
        d = directory(Lister(lambda rid: CODEX_LV))
        rt = ConnectRuntime(store(tmp), None, cache_route=sv.cache_route, environ={}, runner=GuardRunner(), model_dir=d)
        rt._auth[CODEX] = LoggedIn(rt.ctx)
        seen = []
        rt._ask_fn = lambda route, model, *eff: seen.append((model, eff)) or (lambda *a, **k: None)
        before = rt.resolve(CODEX)                                                              # 목록 전: 모델·깊이 인자 없이
        self.assertEqual((before.resolution["source"], before.effort_resolution["source"]), ("fallback", "fallback"))
        self.assertRegex(before.cache_route, r"\|~default$")
        d.refresh(CODEX)
        r = rt.resolve(CODEX)
        self.assertEqual((r.model, r.tier, r.effort, r.effort_resolution["value"]), ("gpt-6-luna", "default", "default", "low"))
        self.assertRegex(r.cache_route, r"^codex_cli\.[0-9a-f]{8}\|gpt-6-luna\+low$")
        self.assertEqual(seen, [(None, ()), ("gpt-6-luna", ("low",))])
        row = {m["id"]: m["resolved"] for m in next(x for x in rt.providers_view()["routes"] if x["id"] == CODEX)["models"]}
        self.assertEqual((row["default"]["label"], row["default"]["effort"]), ("gpt_6_luna", "low"))      # 화면: 기본 = 라이트 Luna · 낮음
        self.assertEqual((row["medium"]["model"], row["medium"]["effort"]), ("gpt-6.2-sol", None))


class EffortRuntimeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wowf_effort_rt_", dir=TMP_ROOT))
        self.addCleanup(shutil.rmtree, str(self.tmp), True)

    def rt(self, lister=None, **kw):
        lister = lister or Lister(lambda rid: CODEX_LV if rid == CODEX else AGY_NOW)
        self.lister = lister
        self.d = directory(lister)
        rt = ConnectRuntime(kw.pop("st", store(self.tmp)), None, cache_route=sv.cache_route, environ={}, runner=GuardRunner(), model_dir=self.d, **kw)
        for rid in (CLAUDE, CODEX, AGY):
            rt._auth[rid] = LoggedIn(rt.ctx)
        self.d.refresh(CODEX)
        self.d.refresh(AGY)
        return rt

    def test_the_selected_depth_is_stored_per_route_and_reaches_the_resolved_route(self):
        st = store(self.tmp)
        rt = self.rt(st=st)
        out = rt.select(CODEX, "high", rt._doc()["rev"], "xhigh")
        self.assertEqual(out["selection"], {"route": CODEX, "model": "high", "effort": "xhigh"})
        self.assertEqual(st.snapshot()["selection"]["efforts"], {CODEX: "xhigh"})
        r = rt.resolve(CODEX)
        self.assertEqual((r.model, r.effort, r.effort_resolution["value"], r.effort_resolution["source"]), ("gpt-6.2-astra", "xhigh", "xhigh", "live"))
        out = rt.select(CODEX, "medium", out["rev"])                                           # 깊이를 주지 않으면 기억된 값 그대로
        self.assertEqual(out["selection"]["effort"], "xhigh")
        out = rt.select(CODEX, None, out["rev"], "default")                                    # default 로 돌리면 기록을 지운다
        self.assertEqual(out["selection"]["effort"], "default")
        self.assertNotIn("efforts", st.snapshot()["selection"])

    def test_invalid_depths_are_rejected_without_changing_the_selection(self):
        rt = self.rt()
        rev = rt._doc()["rev"]
        for rid, bad in ((CODEX, "max"), (CODEX, "nope"), (OAUTH, "high"), (CLAUDE, "max"), (CODEX, 3)):
            with self.assertRaises((ConnectError, selection.GateRejected)) as cm:
                rt.select(rid, "default", rev, bad)
        self.assertEqual(rt._doc()["rev"], rev)
        with self.assertRaises(ConnectError) as cm:
            rt.resolve(CODEX, "high", "max")
        self.assertEqual((cm.exception.status, cm.exception.code, cm.exception.extra), (422, "invalid", {"field": "effort"}))
        with self.assertRaises(ConnectError) as cm:
            rt.resolve(CODEX, "gpt-6-sol")
        self.assertEqual(cm.exception.extra, {"field": "model"})

    def test_signature_is_unchanged_at_default_depth_and_gets_a_plus_suffix_otherwise(self):
        rt = self.rt()
        base = rt.resolve(CODEX, "high").cache_route
        self.assertRegex(base, r"^codex_cli\.[0-9a-f]{8}\|gpt-6\.2-astra$")                    # 예전 서명 그대로(이전 캐시 보존)
        self.assertEqual(rt.resolve(CODEX, "high", "default").cache_route, base)
        deep = rt.resolve(CODEX, "high", "xhigh").cache_route
        self.assertEqual(deep, base + "+xhigh")
        self.assertNotEqual(rt.resolve(CODEX, "high", "high").cache_route, deep)
        luna = rt.resolve(CODEX, "light", "xhigh")                                             # 걸 수 없는 깊이는 덮어쓰지 않으므로 서명에 깊이가 없다
        self.assertEqual((luna.effort_resolution["source"], luna.cache_route), ("fallback", base.replace("gpt-6.2-astra", "gpt-6-luna")))
        self.assertEqual(rt.resolve(CODEX, "light").cache_route, base.replace("gpt-6.2-astra", "gpt-6-luna+low"))     # 라이트는 깊이를 정하지 않으면 low 를 건다
        self.assertEqual(rt.resolve(CODEX, "default").cache_route, rt.resolve(CODEX, "light").cache_route)          # 기본 = 라이트+low
        self.assertEqual(rt.resolve(CODEX, "default", "high").cache_route, base.replace("gpt-6.2-astra", "gpt-6-luna+high"))
        self.assertRegex(rt.resolve(CODEX, "medium").cache_route, r"\|gpt-6\.2-sol$")                              # 미디엄은 덮어쓰지 않는다
        sig = lambda r: r.cache_route.rsplit("|", 1)[1]                                        # noqa: E731
        self.assertEqual(sig(rt.resolve(AGY, "default")), "gemini-4-hydrogen-low")             # agy 기본 단계는 가벼움(low)을 풀어 그 모델 id 가 서명이다
        self.assertEqual(sig(rt.resolve(AGY, "default", "high")), "gemini-4-hydrogen-high+high")

    def test_only_a_real_depth_reaches_the_executor(self):
        rt = self.rt()
        seen = []
        rt._ask_fn = lambda route, model, *eff: seen.append((route.id, model, eff)) or (lambda *a, **k: None)
        rt.resolve(CODEX, "high")
        rt.resolve(CODEX, "high", "xhigh")
        rt.resolve(CODEX, "light", "xhigh")                                                    # 걸 수 없다
        rt.resolve(AGY, "default", "high")                                                     # 접미사형은 모델 id 에 들어 있어 따로 넘기지 않는다
        self.assertEqual(seen, [(CODEX, "gpt-6.2-astra", ()), (CODEX, "gpt-6.2-astra", ("xhigh",)), (CODEX, "gpt-6-luna", ()),
                                (AGY, "gemini-4-hydrogen-high", ())])

    def test_providers_view_lists_only_supported_depths_with_resolved(self):
        rt = self.rt()
        rt.select(CODEX, "light", rt._doc()["rev"], "high")
        with tc.route_listed(OAUTH):
            rows = {r["id"]: r for r in rt.providers_view()["routes"]}
        codex = rows[CODEX]
        self.assertEqual((codex["effort"], [e["id"] for e in codex["efforts"]]), ("high", ["default", "low", "medium", "high", "xhigh"]))
        by = {e["id"]: e for e in codex["efforts"]}
        self.assertEqual(set(by["low"]), {"id", "label", "default", "resolved"})
        self.assertEqual(by["high"]["resolved"], {"value": "high", "source": "live", "stale": False})
        self.assertEqual(by["xhigh"]["resolved"]["source"], "fallback")                       # 고른 모델(luna)이 지원하지 않는다
        self.assertEqual(by["default"]["resolved"], {"value": "low", "source": "live", "stale": False})   # 라이트의 기본 깊이
        self.assertEqual({m["id"]: m["resolved"]["effort"] for m in codex["models"]}, {"default": "high", "light": "high", "medium": "high", "high": "high"})   # 고른 깊이(high)를 모든 단계가 지원
        self.assertEqual((rows[OAUTH]["efforts"], rows[OAUTH]["effort"]), ([], "default"))
        self.assertEqual(rt.providers_view()["selection"], {"route": CODEX, "model": "light", "effort": "high"})      # 활성 경로의 기억된 값

    def test_old_selection_files_read_as_default_depth_and_agy_ids_keep_their_depth(self):
        old = {"route": CODEX, "models": {CODEX: "high"}}
        self.assertEqual(selection.lenient(old), old)
        self.assertEqual(selection.normalize(old), old)
        self.assertNotIn("efforts", selection.normalize({"route": None, "models": {}, "efforts": {}}))
        self.assertEqual(selection.lenient({"route": None, "models": {}, "efforts": {CODEX: "high", OAUTH: "high", "nope.x": "low", CLAUDE: 3}})["efforts"], {CODEX: "high"})
        for bad in ({CODEX: "max"}, {OAUTH: "high"}, {"nope.x": "low"}, [1]):
            with self.assertRaises(selection.SelectionInvalid):
                selection.normalize({"route": None, "models": {}, "efforts": bad})
        self.assertEqual(selection.effort_for({"selection": {"route": None, "models": {}, "efforts": {CODEX: "low"}}}, CODEX), "low")
        self.assertEqual(selection.effort_for({}, CODEX), "default")
        mig = selection.lenient({"route": AGY, "models": {AGY: "gemini-4-hydrogen-high"}, "efforts": {AGY: "low"}})
        self.assertEqual((mig["models"], mig["efforts"]), ({AGY: "default"}, {AGY: "low"}))      # 따로 적은 깊이가 우선

    def test_a_listing_failure_never_raises_and_leaves_the_depth_unapplied(self):
        rt = self.rt(Lister(RuntimeError("boom")))
        rt.select(CODEX, "high", rt._doc()["rev"], "high")
        r = rt.resolve(CODEX)
        self.assertEqual((r.model, r.effort_resolution["value"], r.effort_resolution["source"]), (None, None, "fallback"))
        self.assertRegex(r.cache_route, r"\|~default$")

# ---------------------------------------------------------------- claude.cli 깊이 배선(실행기·러너). 깊이 인자가 없는 판에서는 건너뛴다
def _claude_effort_wired() -> bool:
    import wask.claude_runner as cr
    return "effort" in inspect.signature(cr.ask_stream).parameters


@unittest.skipUnless(_claude_effort_wired(), "claude 추론 깊이 인자가 없는 판")
class ClaudeEffortWiringTest(unittest.TestCase):
    def test_the_cli_executor_builds_its_argv_with_its_own_depth(self):
        from wask.executors import claude_cli as cc
        seen = []

        def spy(req, **kw):
            seen.append(kw)
            return ["claude"]

        def no_popen(*a, **k):
            raise FileNotFoundError()
        req = RunRequest(system="S", prompt="P", tools=(), mcp_servers=(), schema=None, model="haiku", tier="deep")
        with unittest.mock.patch.object(cc, "build_argv", spy):
            for eff in (None, "high"):
                try:
                    cc.ClaudeCliExecutor(popen=no_popen, effort=eff).run(req, lambda e: None, unittest.mock.Mock(is_set=lambda: False, cancelled=False))
                except Exception:
                    pass
        self.assertEqual([kw.get("effort") for kw in seen], [None, "high"])
        self.assertTrue(all(kw.get("stream") is True for kw in seen))

    def test_the_runner_creates_the_cli_executor_with_the_depth(self):
        import wask.claude_runner as cr

        class Stop(Exception):
            pass
        made = []

        def fake_executor(*a, **kw):
            made.append(kw.get("effort", "absent"))
            raise Stop()
        with unittest.mock.patch.object(cr._claude_cli, "ClaudeCliExecutor", fake_executor), \
                unittest.mock.patch.object(cr, "prompt_with_prefetch", lambda *a, **k: ("p", None)), unittest.mock.patch.object(cr, "cache_key", lambda q: "k"):
            for eff in (None, "xhigh"):
                with self.assertRaises(Stop):
                    cr.ask_stream({"text": "q"}, lambda e: None, tier="fast", **({"effort": eff} if eff else {}))
        self.assertEqual(made, [None, "xhigh"])


if __name__ == "__main__":
    unittest.main()
