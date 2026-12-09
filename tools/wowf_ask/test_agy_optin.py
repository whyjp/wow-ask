"""agy 경로는 기본 꺼짐이고 환경 변수 WASK_ENABLE_AGY=1 일 때만 켜진다(routes.OPT_IN).

python -X utf8 -W ignore -m unittest test_agy_optin   (tools/wowf_ask 폴더에서. 벤더 CLI 실행 없음)"""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from wask.connect import routes, selection  # noqa: E402

AGY = "gemini.agy"


def env_without():
    return mock.patch.dict(os.environ, {k: v for k, v in os.environ.items() if k != "WASK_ENABLE_AGY"}, clear=True)


class AgyOptInTest(unittest.TestCase):
    def test_off_by_default(self):
        with env_without():
            self.assertTrue(routes.opted_out(AGY))
            self.assertTrue(routes.adapter_missing(AGY))
            self.assertNotIn(AGY, [r.id for r in routes.listed_routes()])

    def test_other_routes_are_unaffected(self):
        with env_without():
            ids = [r.id for r in routes.listed_routes()]
            self.assertEqual(ids, ["claude.cli", "codex.cli", "openai.siwc"])
            for rid in ids:
                self.assertFalse(routes.adapter_missing(rid), rid)

    def test_only_the_value_1_turns_it_on(self):
        for v, on in (("1", True), ("0", False), ("", False), ("true", False)):
            with mock.patch.dict(os.environ, {"WASK_ENABLE_AGY": v}):
                self.assertEqual(not routes.adapter_missing(AGY), on, v)
                self.assertEqual(AGY in [r.id for r in routes.listed_routes()], on, v)

    def test_a_saved_agy_selection_falls_back_to_the_default_route_when_off(self):
        doc = {"selection": {"route": AGY, "models": {}}}
        with env_without():
            self.assertIsNone(selection.current(doc)["route"])
        with mock.patch.dict(os.environ, {"WASK_ENABLE_AGY": "1"}):
            self.assertEqual(selection.current(doc)["route"], AGY)


if __name__ == "__main__":
    unittest.main()
