"""프롬프트 접두 캐시 안전망: 모델에 나가는 바이트를 만드는 상수의 해시를 고정한다(docs/36a 9절).

대상: 프롬프트 문자열 상수 전부, 구조화 출력 스키마 4종(직렬화한 문자열), 범주 하네스와 조건부 꼬리,
MCP 서버 도구 정의(wowlocal, wowwiki, wowfstate, wowgame, wowdb 프록시), 도구 이름 목록, 시스템 프롬프트 조합.
값이 바뀌면 접두 캐시가 깨진다. 의도한 변경이면 `WASK_PRINT_HASHES=1 python -X utf8 test_prompt_hashes.py` 로 새 값을 찍어
EXPECTED 를 고치고, 변경 이유를 커밋 메시지에 적는다.
"""
import hashlib
import json
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wask.categories as cat  # noqa: E402
import wask.claude_runner as cr  # noqa: E402
import wask.game_mcp as game_mcp  # noqa: E402
import wask.local_mcp as local_mcp  # noqa: E402
import wask.state_mcp as state_mcp  # noqa: E402
import wask.wiki_mcp as wiki_mcp  # noqa: E402

HERE = Path(__file__).resolve().parent

PROMPT_NAMES = ("SYSTEM_PROMPT", "DEEP_POLICY_PROMPT", "EVIDENCE_PROMPT", "MEMORY_PROMPT", "PREFETCH_PROMPT", "WIKI_PROMPT",
                "LOCAL_PROMPT", "CHAIN_PROMPT", "STATE_PROMPT", "GAME_PROMPT", "TONE_PROMPT", "PERSONA_PROMPT",
                "FAST_PROMPT", "FAST_STATE_PROMPT", "FAST_LOCAL_PROMPT", "FAST_WIKI_PROMPT", "SALVAGE_PROMPT",
                "VERIFY_PROMPT", "WOWDB_DOWN_PROMPT", "LOCAL_ONLY_PROMPT", "CONF_DESC", "WEB_OFF_PROMPT")
SCHEMA_NAMES = ("SCHEMA", "FAST_SCHEMA", "SALVAGE_SCHEMA", "VERIFY_SCHEMA")
TOOL_LIST_NAMES = ("MCP_TOOLS", "STATE_TOOLS", "LOCAL_TOOLS", "NET_LOCAL_TOOLS", "WIKI_TOOLS", "GAME_TOOLS", "FAST_STATE_TOOLS")
NOTICE_NAMES = ("STAT_NOTICE", "STAT_TYPO_NOTICE", "SCOPE_NOTICE", "ABSENT_NOTICE", "MOUNT_COST_NOTICE", "SERIES_NOTICE",
                "IN_LOG_NOTICE", "ZONE_QUEST_NOTICE")
SYSTEM_COMBOS = {
    "deep_all": dict(state_mcp=True, game_mcp=True, local_mcp=True, wowdb=True, wiki_mcp=True),
    "deep_local_wiki_wowdb": dict(local_mcp=True, wowdb=True, wiki_mcp=True),
    "deep_bare": dict(),
    "deep_wowdb_down": dict(wowdb=False, local_mcp=True),
    "deep_local_only": dict(local_mcp=True, wiki_mcp=True, local_only=True),
    "deep_persona": dict(local_mcp=True, wowdb=True, wiki_mcp=True, persona=True),
}


def h12(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def h64(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def jdump(o, **kw) -> str:
    return json.dumps(o, ensure_ascii=False, **kw)


def observed() -> dict:
    out = {}
    for n in PROMPT_NAMES:
        s = getattr(cr, n)
        out[f"prompt.{n}"] = f"{len(s)}:{h64(s)}"
    for n in SCHEMA_NAMES:
        s = jdump(getattr(cr, n))
        out[f"schema.{n}"] = f"{len(s)}:{h64(s)}"
    for n in TOOL_LIST_NAMES:
        s = jdump(getattr(cr, n))
        out[f"toollist.{n}"] = f"{len(getattr(cr, n))}:{h64(s)}"
    for k, v in cat.HARNESS.items():
        out[f"harness.{k}"] = f"{len(v)}:{h64(v)}"
    for n in NOTICE_NAMES:
        s = getattr(cat, n)
        out[f"notice.{n}"] = f"{len(s)}:{h64(s)}"
    for label, cats in (("all", list(cat.HARNESS)), ("quest_location", ["quest", "location"]), ("none", [])):
        s = cat.harness_prompt(cats)
        out[f"harness_prompt.{label}"] = f"{len(s)}:{h64(s)}"
    for name, mod in (("local", local_mcp), ("wiki", wiki_mcp), ("state", state_mcp), ("game", game_mcp)):
        out[f"tools.{name}.count"] = str(len(mod.TOOLS))
        out[f"tools.{name}.unsorted"] = h64(jdump(mod.TOOLS))
        out[f"tools.{name}.sorted"] = h64(jdump(mod.TOOLS, sort_keys=True))
    raw = (HERE / "wask" / "wowdb_tools.json").read_bytes()    # 줄바꿈 변환에 흔들리지 않게 파싱한 값을 해시한다
    out["tools.wowdb.parsed"] = h64(jdump(json.loads(raw.decode("utf-8")), sort_keys=True))
    out["tools.wowdb.unsorted"] = h64(jdump(json.loads(raw.decode("utf-8"))))
    for name, kw in SYSTEM_COMBOS.items():
        s = cr.deep_system_prompt(**kw)
        out[f"system.{name}"] = f"{len(s)}:{h64(s)}"
    for name, kw in (("fast_all", dict(state_mcp=True, local_mcp=True, wiki_mcp=True)),
                     ("fast_bare", dict()), ("fast_persona", dict(local_mcp=True, persona=True))):
        s = cr.fast_system_prompt(**kw)
        out[f"system.{name}"] = f"{len(s)}:{h64(s)}"
    for p in (False, True):
        s = cr.salvage_system_prompt(p)
        out[f"system.salvage_persona{int(p)}"] = f"{len(s)}:{h64(s)}"
    return out


EXPECTED_JSON = """
{
 "harness.gear": "152:05a572e3511d25887aa61d1882d002226cdbff6e357f04e5153cb7669e78f355",
 "harness.growth": "339:e196660a3d615773533961eb2ddc4ea7185e970b17a29f2657f7ab4450d37040",
 "harness.location": "772:56e8cb7c305271b368761f1d3e20b4d53143c14352942d90111398137441ce9f",
 "harness.profession": "372:a8c011af6888d271e713332da1569f83f096d390a3359e1fa6f2cbe0393b150a",
 "harness.quest": "994:62b668e90190a74b895d26219ef1fa3d803882e4db58057b31680a670e6ba0ee",
 "harness.reputation": "397:a27c44e7a9f196a4055dc3ad1706160313f4e21700babc74d992893d86d8034f",
 "harness.situation": "277:37408cd3605d897e1af1ea29a449b17872e0aed17b8bc0382b10308fb39b2986",
 "harness_prompt.all": "3462:f9eee35ece3ec98bb43897a84dc01f6f9b156030edb9e2cea311c78b89c53076",
 "harness_prompt.none": "0:e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
 "harness_prompt.quest_location": "1862:7fad0d00af795bff6e873675f915eee5d4cee5e482a0807dcb57e8cea6d1d62b",
 "notice.ABSENT_NOTICE": "298:9a7f1927c4d2c68a27807a558c0b6779aa651721acf316c7ce1f02d2e255e654",
 "notice.IN_LOG_NOTICE": "244:20685b5a321b3e14a7f6d12b7dcb28903596f14b07c88614c3704a7bdc3068b8",
 "notice.MOUNT_COST_NOTICE": "438:1f6515e50b5ee82d64540e5c3089015fe583d9a354edc27a6e314c2e10b898bf",
 "notice.SCOPE_NOTICE": "205:541a2add8a6262b5c1be9f8147162adcf587c3e765eed56690b92473cceaac2e",
 "notice.SERIES_NOTICE": "189:c67f085cd42d8a0006b0a5f3fe53cf91d51599492095da606beb3d8308167cc7",
 "notice.STAT_NOTICE": "311:ad43dfae5ab9a23b13f540c337053b3fd08d3d1cb0ceb141d69cda90a5385f45",
 "notice.STAT_TYPO_NOTICE": "53:c0e192d25117676534499cdd66c65b8b164c3c8522d3be5e68f9de86bc736f98",
 "notice.ZONE_QUEST_NOTICE": "220:821a8fadd44065f5e789efd0396b7ee606f63e56a51d90f1440d1b8668ea6700",
 "prompt.CHAIN_PROMPT": "1020:44db7dacc4da1b8503d55cbda71ba21c3f81482f52e0c099f68f3076458fc6ed",
 "prompt.CONF_DESC": "66:0d335984ceaeb5da3ea8b83cd3e9df89e88f71ccfd1a3b266052858d2177c129",
 "prompt.DEEP_POLICY_PROMPT": "1751:2d29a09d297e1d74bd790263262a480c18b8bcee665e442529292408120be2f7",
 "prompt.EVIDENCE_PROMPT": "352:8acf195d3c1dcda269f1eb767ea5a1be1b297c1c20fee465c2a291c75f90b784",
 "prompt.FAST_LOCAL_PROMPT": "1481:58517459cc3df4030982aedc38a25f7069212a815e6773dd9666df6791619ce5",
 "prompt.FAST_PROMPT": "2399:36f2c7c63e8cbbedb13a2b059a5fb80ab65a0dd18c9f37d064f28e1ec0d95a88",
 "prompt.FAST_STATE_PROMPT": "142:3058d5e18a29d5d5dbf4bfaefff98db66bd9d4319d5b4b2a692b230a559dc775",
 "prompt.FAST_WIKI_PROMPT": "540:36680457033947ded9ec4908c7295cf923057305fcfca599a77c77849b1d0a26",
 "prompt.GAME_PROMPT": "1561:3e7480173f0b951157b4a566d202bf8023df82c3be0084bc413e9c3786a2cb9f",
 "prompt.LOCAL_ONLY_PROMPT": "183:78c6b9215808ba92e1738ede59b92962b47169a7099987fa98a20c65156cb8c4",
 "prompt.LOCAL_PROMPT": "3695:7a6164d6e94b4c681d00e3ca3b1ded9a97da8678f80dc3f1a2773dc7311746db",
 "prompt.MEMORY_PROMPT": "290:231cb27bd67dfabf52d7aa952cebe6a1f125a566b47fc025a8fd4625663ca903",
 "prompt.PERSONA_PROMPT": "258:d87da2ff362942f670b4ec447cbc819ad3997aec520617cf6e0238dac1d2fd05",
 "prompt.PREFETCH_PROMPT": "257:113c2499fdf0c632b38803cb05f0a1324861a5cf620fca325c1fe8457d1655e5",
 "prompt.SALVAGE_PROMPT": "634:2577a0bae5957efa329a086ed6ae7b10be8e9c9784f911b51dd2abb88551c97b",
 "prompt.STATE_PROMPT": "637:2be54546b62d2d148be7fe46f2c6edd1c3657de66a8a22182f59cf3fc7af71c2",
 "prompt.SYSTEM_PROMPT": "3347:62daab77228786f55008ce483f4629e8f857b22d592bd480cba418fbeaf3994b",
 "prompt.TONE_PROMPT": "124:48a8b1d7f70344b2f3d6a61ec3d7d8567324c6d113e5e766b3fdc9473ecc7bd0",
 "prompt.VERIFY_PROMPT": "400:5ea965b6d0d81fc79fbce58119079c4d7191477854d7662e60619969905c0b1f",
 "prompt.WIKI_PROMPT": "504:38f7bbc84cdcb62b0b1c03d08541823769ec95eeb5e0992c049c7f6ec808eb37",
 "prompt.WEB_OFF_PROMPT": "159:b0e508eb0edc80127511084ea9b4cb336ac80fa0c603a9a42239bd64180ec6dc",
 "prompt.WOWDB_DOWN_PROMPT": "160:6f0f58339af1c2757cc78194e87ebc657ef5501656a477b92d43ec98d0f252ba",
 "schema.FAST_SCHEMA": "367:302ca1bcedbb55691b425fa7710205d830b4bea1f8089409aa2282e6e5dec1ff",
 "schema.SALVAGE_SCHEMA": "315:4bbf1962ed731bd0bea515075eef6cf5c9aab859d383509db067677a23ed2aa7",
 "schema.SCHEMA": "949:a6f84c2b84a56bee45dd3ea5dbf6bacb4f87e7c56991da4e6d46950c6d958d0d",
 "schema.VERIFY_SCHEMA": "216:b8bd41439388a579d393347588cf38da0536f858e1acfed461c6e09073007e23",
 "system.deep_all": "12518:3f446dd5929dc7c67a55f918c4693fc1de1a5796dfc6c2e0c4a4c09c587cdeee",
 "system.deep_bare": "6121:9294a307a3cd7924a82ec0a78e9c562fd43d923cbc144a4fa5ebd399dc505fc9",
 "system.deep_local_only": "10503:c09fe558dbbf911bbbb908404a710fd2a9bdebb733268662aa0770b85d6530d5",
 "system.deep_local_wiki_wowdb": "10320:6ac8026f31a0aebca8f463fb379635be7629ee42549de1645821a6a9f38ce81c",
 "system.deep_persona": "10578:4229102716ef4fd7e85bdc98e0d39e766cc0b2c250e00ce554e05c05f9abeb14",
 "system.deep_wowdb_down": "9976:7c7f7370a1edc380d37c5e4b9a8e7c81d1f83202beec67b9db49539856de542b",
 "system.fast_all": "4686:c95da43939bf36cbe65a933779057f1b240487b51e4efe05dc83aca6dbcea8f5",
 "system.fast_bare": "2523:c7ad615e2e35e3654fa1258c9f093cce52e1e5521867c94b7a8d5a294ab55648",
 "system.fast_persona": "4262:6fae706ff6d13046bcb459e66990ebcffd2dc4715a3e70c5479ccc3d5fdbf261",
 "system.salvage_persona0": "758:9a505289e69479ac05350f9c18ab460ccdb04d28cb141478f590a82fcf525a3c",
 "system.salvage_persona1": "1016:6620ed828f6e4d8a865bc5b74ec97579e7feb74413e9a35a6c591c95b20503ec",
 "toollist.FAST_STATE_TOOLS": "3:5c1e8dcaf91fbedd317346c8dacc9f0218c689cabb480491e1ad7b1218491469",
 "toollist.GAME_TOOLS": "4:14c0a2c1bddbab09e3b745920c53d7813eaa8fc6871f299a2c2b08d8e322935a",
 "toollist.LOCAL_TOOLS": "28:a3119600996e5b2442238bd2e4357bab71951ccb195613548f16fa813032908d",
 "toollist.MCP_TOOLS": "3:e530e69631247d59360b9466a212eaed4c2fd229b94f44e965b470c6ae92e968",
 "toollist.NET_LOCAL_TOOLS": "1:73e83581b612b6080e7d9c46690b8ffa793f61bed1e1696068281e05478a1cf4",
 "toollist.STATE_TOOLS": "6:ff5bfc0ee43d00228e909737e7888e9f276db35fb38c88fec2d1563d7a45303a",
 "toollist.WIKI_TOOLS": "3:df34982cfecbe771e728a78418cc0251621bbc5c2678863dfc37378238e9d9fd",
 "tools.game.count": "4",
 "tools.game.sorted": "46f4b133f8ef010d143e610b57db859bdbc6bbd4aa846da7c2a6b21e0f7e37c4",
 "tools.game.unsorted": "56a1eb5391c49b10854afbbbe6a5cec7ba48c722bab66f7ef0516c7e8e87fdfa",
 "tools.local.count": "29",
 "tools.local.sorted": "33037393562d66f77fa7f70a79f8263897d090ca62477ec02b75bc5154355606",
 "tools.local.unsorted": "296982fdca96634a2ebe9209af3261e0fe2f745890ca3f2f50b5df79d5c643c6",
 "tools.state.count": "6",
 "tools.state.sorted": "ddfd1ac29da148d14f993d5d31c501a27a7c16dde05ddd1cc46aa67eaa90f37c",
 "tools.state.unsorted": "f7fe9d094ad704d8613172b74af7f28dca5355bb32511eed5e3a100f0e158f16",
 "tools.wiki.count": "3",
 "tools.wiki.sorted": "bffae6763ca8df0d8ae27844d554ee2f72ac45b0cd2807d3600e264d95d4fd0c",
 "tools.wiki.unsorted": "95e3050a4557036eb901a03aac19013b3e33d1121d73833c38a16238ebc4f2d6",
 "tools.wowdb.parsed": "4d8c610128181e913989997306320e84fe2b7fb3f2b29a864ef80a19e22c142e",
 "tools.wowdb.unsorted": "8a5e85ec7045b679694fbc71df4482913755856f3d963f8711d056bb12912d17"
}
"""
EXPECTED = json.loads(EXPECTED_JSON)


class PromptHashesTest(unittest.TestCase):
    def test_all_pinned(self):
        got = observed()
        self.assertEqual(sorted(got), sorted(EXPECTED), "고정 대상 목록이 달라졌다")
        bad = {k: (EXPECTED[k], got[k]) for k in EXPECTED if EXPECTED[k] != got[k]}
        self.assertEqual(bad, {}, "프롬프트 접두 캐시 바이트가 바뀌었다(의도한 변경이 아니면 되돌린다)")

    def test_documented_anchor_values(self):
        """docs/36 1.4절과 9.3절이 적은 값."""
        self.assertEqual(h12(cr.SYSTEM_PROMPT), "62daab772287")
        self.assertEqual(len(local_mcp.TOOLS), 29)
        self.assertEqual(hashlib.sha256(jdump(local_mcp.TOOLS).encode()).hexdigest()[:8], "296982fd")
        self.assertEqual(hashlib.sha256(jdump(local_mcp.TOOLS, sort_keys=True).encode()).hexdigest()[:8], "33037393")
        self.assertEqual(len(cat.QUEST_HARNESS), 994)
        self.assertEqual(len(cat.ZONE_QUEST_NOTICE), 220)
        self.assertEqual(len(cr.deep_system_prompt(local_mcp=True, wiki_mcp=True, wowdb=True)), 10320)

    def test_harness_kinds_are_seven(self):
        self.assertEqual(sorted(cat.HARNESS), ["gear", "growth", "location", "profession", "quest", "reputation", "situation"])


if __name__ == "__main__":
    if os.environ.get("WASK_PRINT_HASHES"):
        print(json.dumps(observed(), ensure_ascii=False, indent=1, sort_keys=True))
    else:
        unittest.main()
