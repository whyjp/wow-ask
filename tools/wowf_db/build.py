"""계약 19 (v7.0): 애드온 자체 로컬 DB 생성기.

    python -X utf8 tools/wowf_db/build.py build [--update] [--only sqlite|addon]
    python -X utf8 tools/wowf_db/build.py check
    python -X utf8 tools/wowf_db/build.py stats

- 데이터 원천은 QuestieDB(github.com/Questie/QuestieDB)의 고정 커밋(`SOURCES.lock.json`), wago.tools DB2, 그리고
  OpenMap(github.com/openmap-world/openmap, MIT)의 고정 커밋 파일 4개(지역 레벨대·던전 입구·던전 보스 위치, `openmap.py`),
  wowsims/forever(github.com/wowsims/forever, MIT)의 고정 커밋 파일 4개(아이템 능력치·무기 피해, `wowsims.py`),
  What's Training(github.com/fusionpit/WhatsTraining, MIT)의 고정 커밋 파일 23개(직업 교관 비용·레벨, 전문기술 숙련 단계·제조법 비용, `whatstraining.py`)다.
  라이선스 참고용으로 Questie/Questie 의 LICENSE.md 한 파일을 같이 고정한다(데이터 원천이 아님).
- `--update` 일 때만 HEAD sha 로 잠금 파일을 갱신한다. 그 외에는 잠긴 sha 의 파일만 받는다.
- 다운로드는 `gh api` 를 순차로 부른다. 받은 파일은 신뢰할 수 없는 데이터다: Lua 로 실행하지 않고
  `api_catalog` 의 리터럴 파서(토큰화 + 값 파서)로 한 항목씩 읽는다.
- 산출물: `data/db/local.sqlite`(백엔드), `dev/WowfAskData*/`(애드온 LoD 데이터). 표준 라이브러리만 쓴다.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
ASK_DIR = REPO_ROOT / "tools" / "wowf_ask"
for _p in (ASK_DIR, HERE):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from api_catalog import LuaParseError, _Parser, git_blob_sha  # noqa: E402  (재사용, 수정 금지)
import wago as W  # noqa: E402
import wago_transform as WT  # noqa: E402
import spell_data as SPD  # noqa: E402
import curated as CU  # noqa: E402
import openmap as OM  # noqa: E402
import wowsims as WS  # noqa: E402
import foreverdb as FDB  # noqa: E402
import travel as TR  # noqa: E402
import whatstraining as WTR  # noqa: E402
import leatrix as LX  # noqa: E402
import delta as DL  # noqa: E402
import overrides as OV  # noqa: E402
import reward_links as RL  # noqa: E402
import validate as VD  # noqa: E402
import roaming as RM  # noqa: E402
import questxp as QX  # noqa: E402
import client_wdb as CW  # noqa: E402

LOCK_PATH = HERE / "SOURCES.lock.json"
RAW_DIR = REPO_ROOT / "data" / "db" / "raw"
DB_PATH = REPO_ROOT / "data" / "db" / "local.sqlite"
DEV_DIR = REPO_ROOT / "dev"
ADDON_BASE = "WowfAskData"
DEFAULT_BUILD_INFO = Path(r"C:\World of Warcraft\.build.info")   # 읽기 전용
INTERFACE = "16001"

QDB_REPO = "Questie/QuestieDB"
QUESTIE_REPO = "Questie/Questie"
QDB_FILES = [
    "LICENSE.md", "gpl-3.0.md", "PROVENANCE.md",
    "data/Forever/foreverQuestDB.lua", "data/Forever/foreverNpcDB.lua",
    "data/Forever/foreverItemDB.lua", "data/Forever/foreverObjectDB.lua", "data/Forever/conversion.json",
    "l10n/Forever/lookupQuests/koKR.lua", "l10n/Forever/lookupNpcs/koKR.lua",
    "l10n/Forever/lookupItems/koKR.lua", "l10n/Forever/lookupObjects/koKR.lua",
    "l10n/Forever/lookupOverrides.lua",
    "src/meta/questMeta.lua", "src/meta/npcMeta.lua", "src/meta/itemMeta.lua", "src/meta/objectMeta.lua",
    "support/Forever/Zones/areaIdToUiMapId.lua",
    "support/Forever/Zones/dungeons.lua",          # OpenMap 던전 입구가 어느 존 지도에 속하는지 가르는 참고(openmap.py)
] + QX.QX_FILES + DL.ENUM_FILES + DL.DELTA_FILES                  # 델타 계층(delta.py): 심볼 enum 4개 + legacy 퀘스트 보정 1개 + Base/Traces/Fixes 파일
QUESTIE_FILES = ["LICENSE.md"]

KINDS = ("quest", "npc", "item", "object")
DATA_FILE = {k: f"data/Forever/forever{k.capitalize()}DB.lua" for k in KINDS}
META_FILE = {k: f"src/meta/{k}Meta.lua" for k in KINDS}
L10N_FILE = {"quest": "l10n/Forever/lookupQuests/koKR.lua", "npc": "l10n/Forever/lookupNpcs/koKR.lua",
             "item": "l10n/Forever/lookupItems/koKR.lua", "object": "l10n/Forever/lookupObjects/koKR.lua"}

LICENSE_NOTE = ("QuestieDB: GPLv3 의도이나 Questie 에서 가져온 과거 기여분은 라이선스가 균일하지 않음"
                "(LICENSE.md: when in doubt 'all rights reserved'). Questie 이름/로고 제외.")
LICENSE_SHORT = "GPLv3 intent; mixed historic contributor licensing (see QuestieDB LICENSE.md)"

# 애드온 데이터: 파일 하나(Lua 청크 하나)당 고유 상수 상한(Lua 5.1 한계 약 262k보다 충분히 작게)
MAX_CONSTANTS_PER_FILE = 120_000
MAX_ADDON_BYTES = 24 * 1024 * 1024
KIND_CODE = {"npc": 1, "object": 2, "item": 3}


class BuildError(RuntimeError):
    pass


# ---------------------------------------------------------------- 내려받기 (gh, 순차)

def _gh(args: list[str], raw: bool = False) -> bytes:
    cmd = ["gh", "api"] + (["-H", "Accept: application/vnd.github.raw"] if raw else []) + args
    r = subprocess.run(cmd, capture_output=True, timeout=300)
    if r.returncode != 0:
        raise BuildError(f"gh api {' '.join(args)} 실패: {r.stderr.decode('utf-8', 'replace')[:300]}")
    return r.stdout


def _gh_json(path: str):
    return json.loads(_gh([path]).decode("utf-8"))


def _slug(repo: str) -> str:
    return repo.replace("/", "_")


def raw_path(repo: str, sha: str, path: str, raw_dir: Path = RAW_DIR) -> Path:
    return Path(raw_dir) / _slug(repo) / sha / Path(*path.split("/"))


def resolve_source(repo: str, ref: str, files: list[str], role: str, log=print) -> dict:
    """ref 를 커밋 sha 로 고정하고 파일별 blob sha/크기를 tree 에서 얻는다(파일 내용은 받지 않음)."""
    commit = _gh_json(f"repos/{repo}/commits/{ref}")
    sha = commit["sha"]
    tree = _gh_json(f"repos/{repo}/git/trees/{sha}?recursive=1")
    if tree.get("truncated"):
        log("경고: tree 응답이 잘렸다(truncated)")
    by_path = {t["path"]: t for t in tree.get("tree", []) if t.get("type") == "blob"}
    out = []
    for p in files:
        t = by_path.get(p)
        if not t:
            raise BuildError(f"{repo}@{sha[:7]} 에 {p} 가 없다")
        out.append({"path": p, "blob_sha": t["sha"], "size": t["size"]})
    return {"repo": repo, "ref": ref, "sha": sha, "commit_date": commit["commit"]["committer"]["date"],
            "role": role, "files": out}


def update_lock(lock_path: Path = LOCK_PATH, log=print) -> dict:
    today = time.strftime("%Y-%m-%d")
    q = resolve_source(QDB_REPO, "HEAD", QDB_FILES, "data", log)
    l = resolve_source(QUESTIE_REPO, "HEAD", QUESTIE_FILES, "license-reference", log)
    for s in (q, l):
        s["acquired"] = today
    old = load_lock(lock_path) if Path(lock_path).is_file() else {}
    extra = [x for x in old.get("sources", []) if x.get("repo") in (OM.OM_REPO, WS.WS_REPO, WTR.WT_REPO, FDB.FDB_REPO)]   # --openmap/--wowsims/--training/--foreverdb 로만 갱신
    lock = {"schema": 1, "note": "build.py --update 로만 갱신한다. 빌드는 아래 sha 의 파일만 받는다.",
            "sources": [q, l] + extra, "wago": old.get("wago", WAGO_DEFAULT)}
    if old.get("foreverdb"):
        lock["foreverdb"] = old["foreverdb"]                                    # --foreverdb --update 로만 갱신
    write_json(lock_path, lock)
    return lock


WAGO_DEFAULT = {
    "checked": "2026-12-02", "product": "wowf", "client_build": "1.60.1.71139", "build_listed": True,
    "csv_endpoint": "https://wago.tools/db2/<Table>/csv?build=<build>", "used": False,
    "reason": "빌드는 목록에 있으나 이용 조건(terms)을 확인하지 못해 계약 19.1 에 따라 쓰지 않는다.",
}


def load_lock(lock_path: Path = LOCK_PATH) -> dict:
    p = Path(lock_path)
    if not p.is_file():
        raise BuildError(f"{p} 가 없다. 처음 한 번은 `build --update` 로 sha 를 고정하라.")
    return json.loads(p.read_text(encoding="utf-8"))


def write_json(path: Path, obj) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    tmp.replace(path)


def fetch_sources(lock: dict, raw_dir: Path = RAW_DIR, log=print, fetch=None) -> dict:
    """잠긴 sha 의 파일을 순차로 받는다(캐시에 같은 blob 이 있으면 건너뜀). 모든 파일의 blob sha 를 검증.

    fetch(repo, sha, path) -> bytes 는 테스트용 주입점."""
    fetch = fetch or (lambda repo, sha, path: _gh([f"repos/{repo}/contents/{path}?ref={sha}"], raw=True))
    stats = {"downloaded": 0, "cached": 0, "bytes": 0, "files": 0}
    for src in lock["sources"]:
        for f in src["files"]:
            p = raw_path(src["repo"], src["sha"], f["path"], raw_dir)
            stats["files"] += 1
            if p.is_file() and git_blob_sha(p.read_bytes()) == f["blob_sha"]:
                stats["cached"] += 1
                stats["bytes"] += p.stat().st_size
                continue
            data = fetch(src["repo"], src["sha"], f["path"])
            if git_blob_sha(data) != f["blob_sha"]:
                raise BuildError(f"{src['repo']}:{f['path']} blob sha 불일치(잠금 {f['blob_sha'][:10]})")
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_name(p.name + ".tmp")
            tmp.write_bytes(data)
            tmp.replace(p)
            stats["downloaded"] += 1
            stats["bytes"] += len(data)
            log(f"  받음 {src['repo']}:{f['path']} ({len(data):,} B)")
    return stats


# ---------------------------------------------------------------- Lua 데이터 읽기 (실행하지 않음)

_LONG_ASSIGN_RE = re.compile(r'([A-Za-z_][\w.]*(?:\["\w+"\])?)\s*=\s*(?:loadstring\(\s*)?\[(=*)\[')


def long_strings(src: str) -> dict[str, str]:
    """`이름 = [[...]]` / `이름 = loadstring([[...]])` 의 긴 문자열 본문을 {이름: 본문} 으로."""
    out, pos = {}, 0
    while True:
        m = _LONG_ASSIGN_RE.search(src, pos)
        if not m:
            return out
        close = "]" + m.group(2) + "]"
        end = src.find(close, m.end())
        if end < 0:
            raise LuaParseError(f"닫히지 않은 긴 문자열: {m.group(1)}")
        out[m.group(1)] = src[m.end():end]
        pos = end + len(close)


def _long_string(src: str, suffix: str) -> str:
    for name, body in long_strings(src).items():
        if name.endswith(suffix):
            return body
    raise LuaParseError(f"{suffix} 긴 문자열이 없다")


_ENTRY_RE = re.compile(r"^\s*\[(\d+)\]\s*=\s*")


def _has_nonliteral(v) -> bool:
    if isinstance(v, dict):
        if "$ref" in v or "$expr" in v:
            return True
        return any(_has_nonliteral(x) for x in v.values())
    if isinstance(v, list):
        return any(_has_nonliteral(x) for x in v)
    return False


def parse_value(text: str):
    """리터럴 값 하나(뒤에 `,` 하나 허용). 이름 참조/식이 섞이면 거부."""
    p = _Parser(text)
    v = p.value()
    t = p.peek()
    if t[0] == "op" and t[1] in (",", ";"):
        p.next()
    if p.peek()[0] != "eof":
        raise LuaParseError(f"값 뒤에 남은 토큰: {p.peek()[1]!r}")
    if _has_nonliteral(v):
        raise LuaParseError("리터럴이 아닌 값")
    return v


def parse_entries(body: str) -> tuple[dict[int, object], list[str]]:
    """`return { [id] = 값, ... }` 본문을 줄 단위로 읽는다. 실패한 줄은 건너뛰고 목록으로 돌려준다."""
    out, failed = {}, []
    for ln, line in enumerate(body.splitlines(), 1):
        s = line.strip()
        if not s or s in ("return {", "}", "{") or s.startswith("--"):
            continue
        m = _ENTRY_RE.match(line)
        if not m:
            failed.append(f"{ln}: 형식 아님")
            continue
        try:
            out[int(m.group(1))] = parse_value(line[m.end():])
        except (LuaParseError, RecursionError, ValueError) as ex:
            failed.append(f"{ln}: {str(ex)[:80]}")
    return out, failed


_KEY_RE = re.compile(r"\[\s*'(\w+)'\s*\]\s*=\s*(\d+)")


def key_enum(src: str, block_re: str) -> dict[str, int]:
    """`<block_re> = { ['name'] = 1, ... }` 블록에서 키 이름 → 위치.

    머리말(첫 긴 문자열 앞)만 보고, 주석(`--['creatureStart'] = 1` 같은 하위 설명)을 먼저 지운다."""
    src = re.sub(r"--[^\n]*", "", src.split("[[", 1)[0])
    m = re.search(block_re + r"\s*=\s*\{", src)
    if not m:
        raise LuaParseError(f"키 블록 없음: {block_re}")
    depth, i = 1, m.end()
    while i < len(src) and depth:
        c = src[i]
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
        i += 1
    block = src[m.end():i - 1]
    return {k: int(v) for k, v in _KEY_RE.findall(block)}


def fields_for(kind: str, data_src: str, meta_src: str) -> dict[str, int]:
    """데이터 파일 자체의 키 열거를 기준으로 쓰고, src/meta 와 같은 위치인지 확인한다."""
    data_keys = key_enum(data_src, rf"QuestieDB\.{kind}Keys")
    meta_keys = key_enum(meta_src, r"\bkeys")
    for k, v in data_keys.items():
        if meta_keys.get(k) != v:
            raise BuildError(f"{kind}: 키 {k} 위치가 데이터({v})와 meta({meta_keys.get(k)})에서 다르다")
    return data_keys


def at(row, idx: int):
    """1부터 세는 위치 값. 뒤쪽 nil 이 생략된 행도 안전하게."""
    if isinstance(row, list) and 1 <= idx <= len(row):
        return row[idx - 1]
    if isinstance(row, dict):   # nil 구멍 때문에 키가 섞인 행(드묾)
        if str(idx) in row:
            return row[str(idx)]
        arr = row.get("$array") or []
        return arr[idx - 1] if 1 <= idx <= len(arr) else None
    return None


def _ids(v) -> list[int]:
    if isinstance(v, list):
        return [int(x) for x in v if isinstance(x, (int, float)) and not isinstance(x, bool)]
    return []


def _int(v):
    return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _str(v):
    return v if isinstance(v, str) else None


def parse_overrides(src: str, locale: str = "koKR") -> dict[int, str]:
    m = re.search(rf"\b{locale}\s*=\s*\{{", src)
    if not m:
        return {}
    p = _Parser(src[m.end() - 1:])
    v = p.value()
    if not isinstance(v, dict) or _has_nonliteral(v):
        return {}
    return {int(k): s for k, s in v.items() if k.isdigit() and isinstance(s, str)}


# ---------------------------------------------------------------- 지역(AreaTable) → uiMapId

_ZONE_LINE_RE = re.compile(r"^\s*\[(\d+)\]\s*=\s*(-?\d+)\s*,?\s*(?:--\s*(.*))?$")
LEGACY_MARKERS = ("Referenced dungeon area", "Referenced synthetic dungeon alias")


def parse_zone_map(src: str) -> dict[int, dict]:
    """areaIdToUiMapId.lua 의 override 와 본 표를 합친다. 값: {ui, how, note}.

    how: direct | ancestor(`X -> Y` 주석: 상위 지역 지도를 고른 것, 좌표 재투영 아님) | suppressed(0)
         | legacy(던전 입구용 비표준 지도, 네이티브 아님) | synthetic(대륙/세계 합성 지역)"""
    ls = long_strings(src)
    main = next((b for n, b in ls.items() if n.endswith("areaIdToUiMapId")), "")
    over = next((b for n, b in ls.items() if n.endswith("areaIdToUiMapIdOverride")), "")
    out: dict[int, dict] = {}
    for body, is_over in ((main, False), (over, True)):
        for line in body.splitlines():
            m = _ZONE_LINE_RE.match(line)
            if not m:
                continue
            area, ui, note = int(m.group(1)), int(m.group(2)), (m.group(3) or "").strip()
            if ui == 0:
                how = "suppressed"
            elif is_over and any(k in note for k in LEGACY_MARKERS):
                how = "legacy"
            elif is_over:
                how = "synthetic"
            elif "->" in note:
                how = "ancestor"
            else:
                how = "direct"
            out[area] = {"ui": ui, "how": how, "note": note}   # override 가 나중이므로 우선
    return out


def native_maps(conversion: dict) -> set[int]:
    g = conversion.get("geometry") or {}
    s = {int(t["ui_map_id"]) for t in g.get("transforms", []) if "ui_map_id" in t}
    s |= {int(t["ui_map_id"]) for t in g.get("added_maps", []) if "ui_map_id" in t}
    s |= {int(t["ui_map_id"]) for t in g.get("unsupported", []) if "ui_map_id" in t}
    return s


class ZoneResolver:
    def __init__(self, zone_map: dict[int, dict], native: set[int]):
        self.zone_map, self.native = zone_map, native

    def resolve(self, area) -> tuple[int | None, str]:
        """(ui_map_id 또는 None, 상태). 상태: ok | ancestor | unmapped | suppressed | legacy | non_native"""
        a = _int(area)
        if a is None or a <= 0:
            return None, "unmapped"
        z = self.zone_map.get(a)
        if not z:
            return None, "unmapped"
        if z["how"] in ("suppressed", "legacy"):
            return None, z["how"]
        if self.native and z["ui"] not in self.native:
            return None, "non_native"
        return z["ui"], ("ancestor" if z["how"] == "ancestor" else "ok")


# ---------------------------------------------------------------- 변환

def _spawns(v) -> list[tuple[int, list]]:
    """{[zone]={{x,y,phase?},...}} → [(zone, [[x,y],...])]"""
    out = []
    if isinstance(v, dict):
        for k, pts in v.items():
            if k == "$array" or not str(k).lstrip("-").isdigit():
                continue
            good = [p for p in (pts if isinstance(pts, list) else [])
                    if isinstance(p, list) and len(p) >= 2 and all(isinstance(c, (int, float)) for c in p[:2])]
            out.append((int(k), good))
    return out


ITEM_DROP_MAX = 12     # 퀘스트 아이템 하나를 떨구는 NPC 가 이보다 많으면(리넨 옷감 같은 흔한 재료) 특정 목표 NPC 로 보지 않는다


def objective_npcs(obj, item_drops: dict) -> list[tuple[int, str, int | None]]:
    """QuestieDB questKeys.objectives 에서 목표 NPC. 모양: {creature{{id,text}}, object, item{{id,text}}, reputation, killCredit{{{ids},baseId,text}}}.
    creature = 처치·말 걸기 대상, killcredit = 이 NPC 들을 처치하면 인정, item_drop = 퀘스트 아이템(item 목표)을 떨구는 NPC.
    반환 (npc_id, kind, 근거 item_id) 중복 없이 순서대로."""
    out: dict[tuple[int, str], int | None] = {}

    def ent(group):
        return [e for e in (group if isinstance(group, list) else []) if isinstance(e, list)]

    for e in ent(at(obj, 1)):
        if e and isinstance(e[0], (int, float)) and not isinstance(e[0], bool):
            out.setdefault((int(e[0]), "creature"), None)
    for e in ent(at(obj, 5)):
        for n in _ids(e[0] if e else None):
            out.setdefault((n, "killcredit"), None)
    for e in ent(at(obj, 3)):
        if e and isinstance(e[0], (int, float)) and not isinstance(e[0], bool):
            src = item_drops.get(int(e[0]), [])
            for n in (src if len(src) <= ITEM_DROP_MAX else []):
                out.setdefault((n, "item_drop"), int(e[0]))
    return [(n, k, v) for (n, k), v in out.items()]


def transform(raw: dict, log=print) -> dict:
    """raw: {path: str(내용)} → 표 행들과 보고서. 네트워크/파일 접근 없음(테스트 대상)."""
    report: dict = {"parse_failures": {}}
    conv = json.loads(raw["data/Forever/conversion.json"]) if "data/Forever/conversion.json" in raw else {}
    zr = ZoneResolver(parse_zone_map(raw.get("support/Forever/Zones/areaIdToUiMapId.lua", "")), native_maps(conv))
    report["native_maps"] = len(zr.native)
    data, fields, ko = {}, {}, {}
    for k in KINDS:
        src = raw[DATA_FILE[k]]
        fields[k] = fields_for(k, src, raw[META_FILE[k]])
        data[k], fail = parse_entries(_long_string(src, f"{k}Data"))
        ko[k], fail_ko = parse_entries(_long_string(raw[L10N_FILE[k]], f'Lookup["koKR"]'))
        if fail or fail_ko:
            report["parse_failures"][k] = {"data": fail[:20], "data_count": len(fail),
                                           "ko": fail_ko[:20], "ko_count": len(fail_ko)}
    overrides = parse_overrides(raw.get("l10n/Forever/lookupOverrides.lua", ""))
    l10n_over = []                                            # 정정 파일이 기존 l10n 이름을 바꾼 것(감사용, override_policy.json)
    for iid, name in overrides.items():
        if ko["item"].get(iid) and ko["item"][iid] != name:
            l10n_over.append(("item", iid, "name_ko", "l10n_override", ko["item"][iid], name))
        ko["item"][iid] = name
    report["item_overrides_ko"] = len(overrides)
    base_ids = {k: set(data[k]) for k in KINDS}
    delta = DL.apply_layers(raw, data, fields, log)          # 델타 파일이 raw 에 없으면 빈 결과(기존 동작 그대로)
    report["delta"] = delta["report"]
    origin_of, layers_of = delta["origin"], delta["layers"]

    def prov(kind, eid):
        k = (kind, eid)
        return {"origin": origin_of.get(k, "base"), "layers": ",".join(layers_of.get(k, ["base"]))}

    rows = {k: [] for k in KINDS}
    locations, names = [], []
    loc_stats: dict[str, int] = {}

    def add_loc(kind, eid, area, pt, role="spawn"):
        x = y = None
        if pt is not None and not (pt[0] == -1 and pt[1] == -1):
            x, y = round(float(pt[0]), 2), round(float(pt[1]), 2)
        ui, st = zr.resolve(area)
        if pt is not None and x is None:
            st, ui = "instance", None                      # {-1,-1}: 인스턴스 안에 있다는 표시일 뿐 좌표 아님
        loc_stats[st] = loc_stats.get(st, 0) + 1
        locations.append((kind, eid, role, area, ui, x, y, None, st))

    waypoints, roam_rows = [], []

    def add_waypoints(kind, eid, wp_raw):
        """순찰 경로 필드 → waypoints 행과(로밍으로 판정되면) roaming 요약 행. 위치가 아닌 별도 표(locations 소비 코드 영향 없음)."""
        pi = 0
        for area, paths in RM.parse_paths(wp_raw):
            ui, st = zr.resolve(area)
            cleaned = [c for c in (RM.clean(p) for p in paths) if c]
            for pts in cleaned:
                for seq, (x, y) in enumerate(pts):
                    waypoints.append((kind, eid, area, ui, pi, seq, x, y, st))
                if RM.is_roaming([pts]):
                    sm = RM.summarize(pts)
                    roam_rows.append((kind, eid, area, ui, st, pi, sm["points"], sm["x_min"], sm["x_max"], sm["y_min"], sm["y_max"],
                                      sm["length"], int(sm["closed"]),
                                      json.dumps([list(p) for p in RM.representative(pts)], separators=(",", ":"))))
                pi += 1

    # 아이템 → 보상 퀘스트 역색인 (퀘스트 데이터에는 보상 아이템 필드가 없다)
    fi = fields["item"]
    quest_rewards: dict[int, list[int]] = {}
    for iid, r in data["item"].items():
        for qid in _ids(at(r, fi["questRewards"])):
            quest_rewards.setdefault(qid, []).append(iid)

    item_drops = {iid: _ids(at(r, fi["npcDrops"])) for iid, r in data["item"].items()}
    quest_obj_npcs: list[tuple] = []
    fq = fields["quest"]
    for qid, r in sorted(data["quest"].items()):
        if "objectives" in fq:
            # npcs 표에 없는 id(예: 퀘스트 7786 의 230949)는 이름·위치를 못 찾는 고아 행이라 싣지 않는다
            quest_obj_npcs += [(qid, n, k, it) for n, k, it in objective_npcs(at(r, fq["objectives"]), item_drops)
                               if n in data["npc"]]
        kq = ko["quest"].get(qid)
        name_ko = _str(at(kq, 1)) if isinstance(kq, list) else _str(kq)
        obj_ko = at(kq, 2) if isinstance(kq, list) else None
        sb, fb = at(r, fq["startedBy"]), at(r, fq["finishedBy"])
        starters = {"npc": _ids(at(sb, 1)), "object": _ids(at(sb, 2)), "item": _ids(at(sb, 3))}
        enders = {"npc": _ids(at(fb, 1)), "object": _ids(at(fb, 2))}
        sk = next(((kk, v[0]) for kk, v in starters.items() if v), (None, None))
        ek = next(((kk, v[0]) for kk, v in enders.items() if v), (None, None))
        zone = _int(at(r, fq["zoneOrSort"]))
        ui = zr.resolve(zone)[0] if zone and zone > 0 else None
        trig = at(r, fq["triggerEnd"])
        if isinstance(trig, list):
            for area, pts in _spawns(at(trig, 2)):
                for pt in pts or [None]:
                    add_loc("quest", qid, area, pt, "trigger")
        rows["quest"].append({
            **prov("quest", qid),
            "id": qid, "name_ko": name_ko, "name_en": _str(at(r, fq["name"])),
            "level": _int(at(r, fq["questLevel"])), "min_level": _int(at(r, fq["requiredLevel"])),
            "max_level": _int(at(r, fq["requiredMaxLevel"])) if "requiredMaxLevel" in fq else None,
            "race_mask": _int(at(r, fq["requiredRaces"])), "class_mask": _int(at(r, fq["requiredClasses"])),
            "zone_id": zone, "ui_map_id": ui,
            "starter_kind": sk[0], "starter_id": sk[1], "ender_kind": ek[0], "ender_id": ek[1],
            "starters": json.dumps(starters), "enders": json.dumps(enders),
            "objectives_ko": json.dumps(obj_ko, ensure_ascii=False) if isinstance(obj_ko, list) else None,
            "objectives_en": json.dumps(at(r, fq["objectivesText"]), ensure_ascii=False)
            if isinstance(at(r, fq["objectivesText"]), list) else None,
            "pre_quest_group": json.dumps(_ids(at(r, fq["preQuestGroup"]))),
            "pre_quest_single": json.dumps(_ids(at(r, fq["preQuestSingle"]))),
            "next_quest": _int(at(r, fq["nextQuestInChain"])),
            "source_item_id": _int(at(r, fq["sourceItemId"])),
            "reward_items": json.dumps(sorted(quest_rewards.get(qid, []))),
            # QuestieDB specialFlags 비트 1 = 반복 가능(포에버 fixes 가 183개를 REPEATABLE 로 정정). 일일/주간 여부는 원천에 없다
            "repeatable": repeatable(r, fq),
            "exclusive_to": _ids(at(r, fq["exclusiveTo"])) if "exclusiveTo" in fq else [],
            **breadcrumb_cols(r, fq),
        })
    symmetrize_exclusive(rows["quest"])

    fn = fields["npc"]
    for nid, r in sorted(data["npc"].items()):
        kn = ko["npc"].get(nid)
        zone = _int(at(r, fn["zoneID"]))
        for area, pts in _spawns(at(r, fn["spawns"])):
            for pt in pts or [None]:
                add_loc("npc", nid, area, pt)
        if "waypoints" in fn:
            add_waypoints("npc", nid, at(r, fn["waypoints"]))
        rows["npc"].append({
            **prov("npc", nid),
            "id": nid, "name_ko": _str(at(kn, 1)) if isinstance(kn, list) else _str(kn),
            "name_en": _str(at(r, fn["name"])),
            "subname_ko": _str(at(kn, 2)) if isinstance(kn, list) else None,
            "subname_en": _str(at(r, fn["subName"])),
            "level_min": _int(at(r, fn["minLevel"])), "level_max": _int(at(r, fn["maxLevel"])),
            "rank": _int(at(r, fn["rank"])), "zone_id": zone, "ui_map_id": zr.resolve(zone)[0],
            "friendly_to": _str(at(r, fn["friendlyToFaction"])), "npc_flags": _int(at(r, fn["npcFlags"])),
            # FactionTemplate ID(QuestieDB factionID). 평판 할인 대상 진영을 찾는 데 쓴다(faction_templates.faction_id)
            "faction_template": _int(at(r, fn["factionID"])) if "factionID" in fn else None,
            "quest_starts": json.dumps(_ids(at(r, fn["questStarts"]))),
            "quest_ends": json.dumps(_ids(at(r, fn["questEnds"]))),
        })

    for iid, r in sorted(data["item"].items()):
        rows["item"].append({
            **prov("item", iid),
            "id": iid, "name_ko": _str(ko["item"].get(iid)), "name_en": _str(at(r, fi["name"])),
            "quality": None, "icon_file_id": None,     # QuestieDB 에 없음(wago 미사용)
            "item_level": _int(at(r, fi["itemLevel"])), "required_level": _int(at(r, fi["requiredLevel"])),
            "class_id": _int(at(r, fi["class"])), "subclass_id": _int(at(r, fi["subClass"])),
            "start_quest": _int(at(r, fi["startQuest"])),
            "npc_drops": json.dumps(_ids(at(r, fi["npcDrops"]))),
            "object_drops": json.dumps(_ids(at(r, fi["objectDrops"]))),
            "item_drops": json.dumps(_ids(at(r, fi["itemDrops"]))),
            "vendors": json.dumps(_ids(at(r, fi["vendors"]))),
            "quest_rewards": json.dumps(_ids(at(r, fi["questRewards"]))),
            "teaches_spell": _int(at(r, fi["teachesSpell"])) if "teachesSpell" in fi else None,
        })

    fo = fields["object"]
    for oid, r in sorted(data["object"].items()):
        zone = _int(at(r, fo["zoneID"]))
        for area, pts in _spawns(at(r, fo["spawns"])):
            for pt in pts or [None]:
                add_loc("object", oid, area, pt)
        if "waypoints" in fo:
            add_waypoints("object", oid, at(r, fo["waypoints"]))
        rows["object"].append({
            **prov("object", oid),
            "id": oid, "name_ko": _str(ko["object"].get(oid)), "name_en": _str(at(r, fo["name"])),
            "zone_id": zone, "ui_map_id": zr.resolve(zone)[0],
            "quest_starts": json.dumps(_ids(at(r, fo["questStarts"]))),
            "quest_ends": json.dumps(_ids(at(r, fo["questEnds"]))),
        })

    # 이름 색인: 데이터 행 + 한국어 표에만 있는 ID(in_data=0, 엔티티 표에는 넣지 않음)
    lookup_only = {}
    for k in KINDS:
        have = set()
        for row in rows[k]:
            have.add(row["id"])
            names.append((k, row["id"], row["name_ko"], row["name_en"], 1))
        extra = 0
        for eid, v in ko[k].items():
            if eid in have:
                continue
            nm = _str(at(v, 1)) if isinstance(v, list) else _str(v)
            if nm:
                names.append((k, eid, nm, None, 0))
                extra += 1
        lookup_only[k] = extra
    report["lookup_only_ko"] = lookup_only
    report["rows"] = {k: len(rows[k]) for k in KINDS}
    report["ko_coverage"] = {k: (sum(1 for r in rows[k] if r["name_ko"]), len(rows[k])) for k in KINDS}
    report["new_by_origin"] = {k: {o: sum(1 for r in rows[k] if r["origin"] == o)
                                   for o in ("base", "delta", "traces", "fixes")} for k in KINDS}
    report["delta_overrides"] = len(delta["overrides"])
    report["locations"] = len(locations)
    report["waypoints"] = {"points": len(waypoints), "entities": len({(w[0], w[1]) for w in waypoints}),
                           "roaming_entities": len({(w[0], w[1]) for w in roam_rows})}
    report["location_status"] = dict(sorted(loc_stats.items()))
    report["conversion_sha256_check"] = conversion_check(raw, conv)
    return {"rows": rows, "locations": locations, "quest_objective_npcs": quest_obj_npcs, "waypoints": waypoints, "roaming": roam_rows, "names": names, "report": report,
            "overrides": delta["overrides"] + l10n_over}


def symmetrize_exclusive(qrows: list[dict]) -> None:
    """QuestieDB exclusiveTo 는 한쪽에만 적힌 경우가 있다(324 -> 526 은 양쪽, 일부는 한쪽). 상호 배타 관계라 대칭으로 만들고
    없는 퀘스트 ID/자기 자신은 뺀 뒤 JSON 배열 문자열로 저장한다. 행은 제자리에서 바꾼다."""
    ids = {r["id"] for r in qrows}
    ex = {r["id"]: {x for x in r["exclusive_to"] if x in ids and x != r["id"]} for r in qrows}
    for a, bs in list(ex.items()):
        for b in bs:
            ex[b].add(a)
    for r in qrows:
        r["exclusive_to"] = json.dumps(sorted(ex[r["id"]]))


def breadcrumb_cols(r, fq: dict) -> dict:
    """선택적 브레드크럼(건너뛰어도 되는 소개 퀘스트) 열. breadcrumb_for: 이 퀘스트가 이어지는 퀘스트 ID.
    breadcrumbs: 이 퀘스트로 이어지는 브레드크럼 ID 목록(JSON). 값이 없으면 둘 다 NULL(`pre_quest_single` 의 "[]" 와 다르다)."""
    bf = _int(at(r, fq["breadcrumbForQuestId"])) if "breadcrumbForQuestId" in fq else None
    bs = _ids(at(r, fq["breadcrumbs"])) if "breadcrumbs" in fq else []
    return {"breadcrumb_for": bf or None, "breadcrumbs": json.dumps(bs) if bs else None}


def repeatable(r, fq: dict) -> int | None:
    """QuestieDB specialFlags 비트 1(REPEATABLE) → 1, 아니면 NULL. 필드 순서에 specialFlags 가 없으면 NULL."""
    return 1 if "specialFlags" in fq and (_int(at(r, fq["specialFlags"])) or 0) & 1 else None


def conversion_check(raw: dict, conv: dict) -> dict:
    """conversion.json 이 기록한 출력 sha256 과 받은 데이터 파일이 같은지(좌표는 이미 변환된 결과)."""
    out = {}
    for path, info in (conv.get("files") or {}).items():
        if path in raw and isinstance(info, dict) and info.get("output_sha256"):
            got = hashlib.sha256(raw[path].encode("utf-8")).hexdigest()
            out[path] = "match" if got == info["output_sha256"] else "differs"
    return out


# ---------------------------------------------------------------- SQLite

SCHEMA = """
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE quests(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, level INTEGER, min_level INTEGER,
  max_level INTEGER, race_mask INTEGER, class_mask INTEGER, zone_id INTEGER, ui_map_id INTEGER,
  starter_kind TEXT, starter_id INTEGER, ender_kind TEXT, ender_id INTEGER, starters TEXT, enders TEXT,
  objectives_ko TEXT, objectives_en TEXT, pre_quest_group TEXT, pre_quest_single TEXT, next_quest INTEGER,
  source_item_id INTEGER, reward_items TEXT, origin TEXT, layers TEXT, repeatable INTEGER,
  exclusive_to TEXT, breadcrumb_for INTEGER, breadcrumbs TEXT);
CREATE TABLE npcs(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, subname_ko TEXT, subname_en TEXT,
  level_min INTEGER, level_max INTEGER, rank INTEGER, zone_id INTEGER, ui_map_id INTEGER, friendly_to TEXT,
  npc_flags INTEGER, quest_starts TEXT, quest_ends TEXT, origin TEXT, layers TEXT, faction_template INTEGER);
CREATE TABLE items(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, quality INTEGER, icon_file_id INTEGER,
  item_level INTEGER, required_level INTEGER, class_id INTEGER, subclass_id INTEGER, start_quest INTEGER,
  npc_drops TEXT, object_drops TEXT, item_drops TEXT, vendors TEXT, quest_rewards TEXT, teaches_spell INTEGER,
  origin TEXT, layers TEXT);
CREATE TABLE objects(id INTEGER PRIMARY KEY, name_ko TEXT, name_en TEXT, zone_id INTEGER, ui_map_id INTEGER,
  quest_starts TEXT, quest_ends TEXT, origin TEXT, layers TEXT);
CREATE TABLE names_ko(kind TEXT NOT NULL, id INTEGER NOT NULL, name_ko TEXT, name_en TEXT, in_data INTEGER,
  PRIMARY KEY(kind, id));
CREATE TABLE locations(kind TEXT NOT NULL, id INTEGER NOT NULL, role TEXT, area_id INTEGER, ui_map_id INTEGER,
  x REAL, y REAL, zone_name_ko TEXT, status TEXT, origin TEXT);
CREATE TABLE sources(entity_kind TEXT NOT NULL, entity_id INTEGER NOT NULL, source TEXT, sha TEXT, license TEXT,
  PRIMARY KEY(entity_kind, entity_id));
CREATE TABLE delta_overrides(kind TEXT NOT NULL, id INTEGER NOT NULL, field TEXT, layer TEXT, old_value TEXT, new_value TEXT);
CREATE INDEX delta_overrides_kid ON delta_overrides(kind, id);
CREATE INDEX quests_zone ON quests(zone_id);
CREATE INDEX names_ko_ko ON names_ko(name_ko);
CREATE INDEX names_ko_en ON names_ko(name_en COLLATE NOCASE);
CREATE INDEX locations_kid ON locations(kind, id);
CREATE TABLE waypoints(kind TEXT NOT NULL, id INTEGER NOT NULL, area_id INTEGER, ui_map_id INTEGER, path INTEGER NOT NULL,
  seq INTEGER NOT NULL, x REAL, y REAL, status TEXT);
CREATE INDEX waypoints_kid ON waypoints(kind, id);
CREATE TABLE roaming(kind TEXT NOT NULL, id INTEGER NOT NULL, area_id INTEGER, ui_map_id INTEGER, status TEXT, path INTEGER NOT NULL,
  points INTEGER, x_min REAL, x_max REAL, y_min REAL, y_max REAL, length REAL, closed INTEGER, rep TEXT, diag_yd REAL, length_yd REAL,
  path_kind TEXT, start_x REAL, start_y REAL, far_x REAL, far_y REAL, far_yd REAL, far_bearing TEXT, legs TEXT, retrace_share REAL);
CREATE INDEX roaming_kid ON roaming(kind, id);
CREATE TABLE quest_objective_npcs(quest_id INTEGER NOT NULL, npc_id INTEGER NOT NULL, kind TEXT NOT NULL, item_id INTEGER);
CREATE INDEX qon_npc ON quest_objective_npcs(npc_id);
CREATE INDEX qon_quest ON quest_objective_npcs(quest_id);
"""
TABLE_OF = {"quest": "quests", "npc": "npcs", "item": "items", "object": "objects"}


def write_sqlite(t: dict, meta: dict, path: Path = DB_PATH) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    if tmp.exists():
        tmp.unlink()
    con = sqlite3.connect(str(tmp))
    try:
        con.executescript(SCHEMA)
        sha = meta.get("source_sha", "")
        for k in KINDS:
            rs = t["rows"][k]
            if not rs:
                continue
            cols = list(rs[0].keys())
            con.executemany(f"INSERT INTO {TABLE_OF[k]}({','.join(cols)}) VALUES({','.join('?' * len(cols))})",
                            [tuple(r[c] for c in cols) for r in rs])
            src = f"{QDB_REPO}:{DATA_FILE[k]} + {L10N_FILE[k]}"
            dsrc = f"{QDB_REPO}:{DL.CORR}(delta layers; Wowhead-derived annotations, see NOTICE.md)"
            con.executemany("INSERT INTO sources VALUES(?,?,?,?,?)",
                            [(k, r["id"], src if r["origin"] == "base" else dsrc, sha, LICENSE_SHORT) for r in rs])
        con.executemany("INSERT INTO delta_overrides VALUES(?,?,?,?,?,?)", t.get("overrides", []))
        con.executemany("INSERT INTO names_ko VALUES(?,?,?,?,?)", t["names"])
        org = {(k, r["id"]): r["origin"] for k in KINDS for r in t["rows"][k]}
        con.executemany("INSERT INTO locations VALUES(?,?,?,?,?,?,?,?,?,?)",
                        [(*loc, org.get((loc[0], loc[1]), "base")) for loc in t["locations"]])
        con.executemany("INSERT INTO quest_objective_npcs VALUES(?,?,?,?)", t.get("quest_objective_npcs", []))
        con.executemany("INSERT INTO waypoints VALUES(?,?,?,?,?,?,?,?,?)", t.get("waypoints", []))
        con.executemany("INSERT INTO roaming(kind, id, area_id, ui_map_id, status, path, points, x_min, x_max, y_min, y_max, length, closed, rep) "
                        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)", t.get("roaming", []))
        con.executemany("INSERT INTO meta VALUES(?,?)", [(k, str(v)) for k, v in meta.items()])
        con.commit()
    finally:
        con.close()
    try:
        tmp.replace(path)
    except PermissionError:
        # Windows: 다른 프로세스(실행 중인 wowlocal MCP 등)가 파일을 열고 있으면 교체가 안 된다.
        # SQLite 온라인 백업으로 기존 파일 내용을 통째로 바꾼다(읽는 쪽은 트랜잭션 단위로 새 내용을 본다).
        src, dst = sqlite3.connect(str(tmp)), sqlite3.connect(str(path), timeout=30)
        try:
            src.backup(dst)
        finally:
            src.close()
            dst.close()
        tmp.unlink()


# ---------------------------------------------------------------- 애드온 데이터

def lua_str(s: str) -> str:
    out = ['"']
    for ch in s:
        o = ord(ch)
        if ch == '"':
            out.append('\\"')
        elif ch == "\\":
            out.append("\\\\")
        elif ch == "\n":
            out.append("\\n")
        elif o < 32 or o == 127:
            out.append(f"\\{o:03d}")
        else:
            out.append(ch)
    out.append('"')
    return "".join(out)


def lua_val(v) -> str:
    if v is None:
        return "nil"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        return str(int(v)) if v.is_integer() else repr(round(v, 2))
    if isinstance(v, str):
        return lua_str(v)
    if isinstance(v, (list, tuple)):          # 정수 목록(예: 택일 퀘스트 ID)
        return "{" + ",".join(lua_val(x) for x in v) + "}"
    raise TypeError(type(v))


def lua_row(vals: list) -> str:
    while vals and vals[-1] is None:     # 뒤쪽 nil 생략
        vals = vals[:-1]
    return "{" + ",".join(lua_val(v) for v in vals) + "}"


# 애드온 필드 순서(문서 docs/14-local-db.md 와 함께 바꾼다)
ADDON_FIELDS = {
    "q": ["name_ko", "level", "min_level", "starter_kind", "starter_id", "ender_kind", "ender_id", "alt_quests"],
    "n": ["name_ko", "level_min", "level_max", "ui_map_id", "x", "y"],
    "o": ["name_ko", "ui_map_id", "x", "y"],
    "i": ["name_ko", "quality", "icon_file_id"],
    "s": ["name_ko", "icon_file_id", "rank_ko", "learn_level"],
}
ADDON_KEYS = ("q", "n", "o", "i", "s")


def best_points(locations) -> dict[tuple[str, int], tuple]:
    """엔티티별 대표 좌표 1개: 상태 ok 를 ancestor 보다 먼저, 같은 상태면 원본 순서의 첫 점."""
    best: dict[tuple[str, int], tuple] = {}
    rank = {"ok": 0, "ancestor": 1}
    for (kind, eid, role, _a, ui, x, y, _z, st) in locations:
        if role != "spawn" or ui is None or x is None or st not in rank:
            continue
        cur = best.get((kind, eid))
        if cur is None or rank[st] < cur[0]:
            best[(kind, eid)] = (rank[st], ui, x, y)
    return {k: v[1:] for k, v in best.items()}


def _has_table(con, name: str) -> bool:
    return con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def _has_col(con, table: str, col: str) -> bool:
    return any(r[1] == col for r in con.execute(f"PRAGMA table_info({table})"))


def _goal_key(text) -> str | None:
    """목표 문장 비교용: JSON 배열이면 이어 붙이고, 글자와 숫자만 남겨 대소문자를 무시한다."""
    if not text:
        return None
    try:
        v = json.loads(text)
        text = "".join(x for x in v if isinstance(x, str)) if isinstance(v, list) else text
    except ValueError:
        pass
    k = re.sub(r"[\W_]+", "", text).casefold()
    return k or None


GOAL_MIN_LEN = 20      # 목표 문장(글자·숫자만 남긴 길이) 하한: 'Speak to Dendrite.' 같은 짧은 문구는 목표로 보지 않는다
GOAL_MAX_SHARE = 2     # 같은 목표 문장을 가진 퀘스트 수 상한(전체 퀘스트 기준): 흔한 문구는 같은 목표의 증거가 못 된다


def same_goal_exclusive(con) -> dict[int, list[int]]:
    """택일(exclusive_to) 퀘스트 중 같은 목표인 쌍만 {id: [상대 id...]}. 애드온 링크 칩이 로그에 있는 쪽 퀘스트의 진행을 대신
    보여 주는 데 쓴다. 같은 목표 = (가) 충분히 구체적인 목표 문장이 같다(길이 GOAL_MIN_LEN 이상이고 그 문장을 가진 퀘스트가
    GOAL_MAX_SHARE 개 이하) 또는 (나) 이름·완료 NPC/오브젝트·한국어 목표 문장이 모두 같다(길이·공유 수 제한 없음). 이름만 같은 종족·직업 변형(대지의 부름 1516/1519/92466)과
    목표가 다른 택일(994 무력 탈출 / 995 은밀한 탈출)은 뺀다."""
    allq = {r[0]: r[1:] for r in con.execute(
        "SELECT id, name_ko, name_en, objectives_ko, objectives_en, ender_kind, ender_id FROM quests")}
    share: dict[tuple[int, str], int] = {}
    keys: dict[int, list[tuple[int, str]]] = {}
    for qid, r in allq.items():
        ks = []
        for col in (2, 3):
            k = _goal_key(r[col])
            if k and len(k) >= GOAL_MIN_LEN:
                ks.append((col, k))
                share[(col, k)] = share.get((col, k), 0) + 1
        keys[qid] = ks

    def same(a, b) -> bool:
        if any(share[k] <= GOAL_MAX_SHARE and k in set(keys[b]) for k in keys[a]):
            return True
        na, nb = allq[a], allq[b]
        named = (na[0] and na[0] == nb[0]) or (na[1] and nb[1] and na[1].casefold() == nb[1].casefold())
        ko = _goal_key(na[2])
        return bool(named and na[5] and (na[4], na[5]) == (nb[4], nb[5]) and ko and ko == _goal_key(nb[2]))

    out = {}
    for a, ex in con.execute("SELECT id, exclusive_to FROM quests WHERE exclusive_to NOT IN ('[]','')"):
        ids = sorted(b for b in json.loads(ex) if b in allq and same(a, b))
        if ids:
            out[a] = ids
    return out


def addon_rows_db(db_path: Path = DB_PATH) -> dict[str, list[tuple[int, list]]]:
    """애드온 행을 SQLite(QuestieDB 단계 + 있으면 wago 단계)에서 만든다."""
    con = sqlite3.connect(f"file:{Path(db_path).resolve().as_posix()}?mode=ro", uri=True)
    try:
        pts = best_points(con.execute("SELECT kind, id, role, area_id, ui_map_id, x, y, zone_name_ko, status "
                                      "FROM locations ORDER BY rowid"))
        out: dict[str, list] = {k: [] for k in ADDON_KEYS}
        alts = same_goal_exclusive(con) if _has_col(con, "quests", "exclusive_to") else {}
        for (qid, nk, lv, ml, sk, sid, ek, eid) in con.execute(
                "SELECT id, name_ko, level, min_level, starter_kind, starter_id, ender_kind, ender_id FROM quests"):
            out["q"].append((qid, [nk, lv, ml, KIND_CODE.get(sk), sid, KIND_CODE.get(ek), eid, alts.get(qid)]))
        for (nid, nk, lo, hi) in con.execute("SELECT id, name_ko, level_min, level_max FROM npcs"):
            ui, x, y = pts.get(("npc", nid), (None, None, None))
            if nk is not None or ui is not None:
                out["n"].append((nid, [nk, lo, hi, ui, x, y]))
        for (oid, nk) in con.execute("SELECT id, name_ko FROM objects"):
            ui, x, y = pts.get(("object", oid), (None, None, None))
            if nk is not None or ui is not None:
                out["o"].append((oid, [nk, ui, x, y]))
        for (iid, nk, q, ic) in con.execute("SELECT id, name_ko, quality, icon_file_id FROM items"):
            if nk or ic:
                out["i"].append((iid, [nk, q, ic]))
        short = {"quest": "q", "npc": "n", "object": "o", "item": "i"}
        have = {k: {e for e, _ in v} for k, v in out.items()}
        for (kind, eid, nk) in con.execute(
                "SELECT kind, id, name_ko FROM names_ko WHERE in_data=0 AND name_ko IS NOT NULL"):
            k = short.get(kind)
            if k and eid not in have[k]:          # 한국어 표에만 있는 ID: 이름만
                out[k].append((eid, [nk]))
        if _has_table(con, "spells"):             # wago: 직업/종족 기술과 특성 주문만(소형)
            for (sid, nk, ic, rk, lv) in con.execute(
                    "SELECT s.id, s.name_ko, s.icon_file_id, s.rank_ko, s.base_level FROM spells s WHERE s.id IN "
                    "(SELECT spell_id FROM abilities UNION SELECT value FROM talents, json_each(talents.ranks))"):
                out["s"].append((sid, [nk, ic, rk, lv]))
    finally:
        con.close()
    for k in out:
        out[k].sort(key=lambda e: e[0])
    return out


def _header(meta: dict) -> str:
    return (f"-- 생성 파일(직접 수정 금지): tools/wowf_db/build.py\n"
            f"-- 출처: QuestieDB https://github.com/{QDB_REPO} @ {meta['source_sha']} (취득 {meta['acquired']})\n"
            f"-- 변경: 필드 선택, 한 줄 압축, 한국어 이름 병합, 지역 ID→uiMapId 대표 좌표. Licenses/CHANGES.txt 참고\n"
            f"-- 라이선스: GPLv3 의도이나 과거 기여분 라이선스가 균일하지 않음. Licenses/THIRD_PARTY.txt 참고\n"
            + (f"-- 출처2: Blizzard 게임 데이터, wago.tools DB2 공개 CSV(제품 wowf, 빌드 {meta['wago_build']}, "
               f"취득 {meta['wago_acquired']}). 오픈소스 라이선스 주장 없음. Licenses/Blizzard-WagoDB2.txt\n"
               if meta.get("wago_build") else ""))


def addon_chunks(rows: dict, meta: dict) -> list[tuple[str, str]]:
    """[(파일 이름, 내용)]. 파일 하나 = Lua 청크 하나, 고유 상수 수로 나눈다."""
    files = []
    for key in ADDON_KEYS:
        part, consts, body = 1, set(), []

        def flush():
            nonlocal part, consts, body
            if body:
                txt = _header(meta) + "local _, T = ...\n" + f"T.{key}{part} = {{\n" + ",\n".join(body) + "\n}\n"
                files.append((f"Data_{key}{part}.lua", txt))
                part += 1
            consts, body = set(), []

        for eid, vals in rows.get(key, []):
            new = {eid, *(x for v in vals if v is not None for x in (v if isinstance(v, (list, tuple)) else (v,)))}
            if len(consts) + len(new - consts) > MAX_CONSTANTS_PER_FILE:
                flush()
            consts |= new
            body.append(f"[{eid}]={lua_row(vals)}")
        flush()
    meta_txt = (_header(meta) + "local _, T = ...\nT.meta = {" +
                ",".join(f"{k}={lua_val(meta[k])}" for k in
                         ("source", "source_sha", "acquired", "license", "schema", "wago_build", "wago_acquired")
                         if meta.get(k) is not None) + "}\n")
    return [("Data_meta.lua", meta_txt)] + files


LOADER = """-- WowfAskData 로더(정적, 커밋 대상). 데이터 파일(Data_*.lua)이 채운 애드온 표 T 를 전역 WowfAskData 에 합친다.
-- 데이터 파일은 리터럴 표 하나씩만 담는다. 필드 순서는 docs/14-local-db.md 참고.
local _, T = ...
local D = WowfAskData or { q = {}, n = {}, o = {}, i = {}, s = {}, parts = {} }
D.s = D.s or {}
WowfAskData = D
for name, part in pairs(T) do
  local kind = type(part) == "table" and string.match(name, "^([qnois])%d+$")
  if kind then
    local dst = D[kind]
    for id, row in pairs(part) do dst[id] = row end
    T[name] = nil
  end
end
if T.meta then D.parts[#D.parts + 1] = T.meta; D.meta = D.meta or T.meta end
"""


def toc_text(name: str, files: list[str], meta: dict) -> str:
    lines = [f"## Interface: {INTERFACE}", f"## Title: {name}",
             f"## Notes: 자료: QuestieDB@{meta['source_sha'][:7]} (GPLv3 의도, 과거 기여분 라이선스 불균일). Licenses/ 참고",
             "## Author: wow-f (생성기 tools/wowf_db/build.py)", f"## Version: {meta['acquired']}",
             "## LoadOnDemand: 1", ""]
    return "\n".join(lines + files + ["Data.lua", ""])


def write_addons(rows: dict, meta: dict, licenses: dict[str, str], dev_dir: Path = DEV_DIR) -> dict:
    chunks = addon_chunks(rows, meta)
    groups: list[list[tuple[str, str]]] = [[]]
    size = 0
    for name, txt in chunks:
        b = len(txt.encode("utf-8"))
        if groups[-1] and size + b > MAX_ADDON_BYTES:
            groups.append([])
            size = 0
        groups[-1].append((name, txt))
        size += b
    dev_dir = Path(dev_dir)
    # 이전 빌드의 남은 데이터 파일/분할 애드온 정리(생성 파일만)
    for d in sorted(dev_dir.glob(ADDON_BASE + "*")):
        if d.is_dir() and re.fullmatch(ADDON_BASE + r"\d*", d.name):
            for f in d.glob("Data_*.lua"):
                f.unlink()
    out = {"addons": [], "bytes": 0}
    for gi, group in enumerate(groups):
        name = ADDON_BASE if gi == 0 else f"{ADDON_BASE}{gi + 1}"
        d = dev_dir / name
        d.mkdir(parents=True, exist_ok=True)
        for fname, txt in group:
            (d / fname).write_text(txt, encoding="utf-8", newline="\n")
        (d / "Data.lua").write_text(LOADER, encoding="utf-8", newline="\n")
        (d / f"{name}.toc").write_text(toc_text(name, [f for f, _ in group], meta), encoding="utf-8", newline="\n")
        lic = d / "Licenses"
        lic.mkdir(exist_ok=True)
        for fname, txt in licenses.items():
            (lic / fname).write_text(txt, encoding="utf-8", newline="\n")
        b = sum(f.stat().st_size for f in d.rglob("*") if f.is_file())
        out["addons"].append({"name": name, "files": len(group), "bytes": b})
        out["bytes"] += b
    for d in sorted(dev_dir.glob(ADDON_BASE + "*")):     # 줄어든 분할 애드온은 TOC/로더도 지움
        m = re.fullmatch(ADDON_BASE + r"(\d+)", d.name)
        if d.is_dir() and m and int(m.group(1)) > len(groups):
            for f in ("Data.lua", f"{d.name}.toc"):
                if (d / f).exists():
                    (d / f).unlink()
    return out


# ---------------------------------------------------------------- 라이선스 문서

def _quote_lines(text: str, starts: list[str]) -> list[str]:
    out = []
    for line in text.splitlines():
        q = "> " + line.strip()
        if any(line.startswith(s) for s in starts) and q not in out:
            out.append(q)
    return out


def license_files(raw: dict, questie_license: str, lock: dict, wago: dict) -> dict[str, str]:
    q = lock["sources"][0]
    l = lock["sources"][1]
    lic = raw["LICENSE.md"]
    quoted = _quote_lines(lic, ["QuestieDB's initial data", "Because QuestieDB", "That being said",
                                "Hence the Questie team", "This does NOT extend"])
    prov = raw["PROVENANCE.md"]
    prov_ref = re.search(r"\*\*\[`([0-9a-f]{40})`\]", prov)
    files_tbl = "\n".join(f"  {f['path']}  blob {f['blob_sha'][:12]}  {f['size']:,} B" for f in q["files"])
    third = f"""WowfAskData 제3자 데이터 고지 (THIRD_PARTY.txt)
========================================================
이 애드온의 데이터 파일(Data_*.lua)과 백엔드 data/db/local.sqlite 는 아래 원천에서 생성되었다.

[1] QuestieDB  https://github.com/{q['repo']}
    커밋: {q['sha']} ({q['commit_date']})
    취득일: {q['acquired']}
    쓰는 파일:
{files_tbl}
    라이선스: QuestieDB LICENSE.md (사본: QuestieDB-LICENSE.md). GPLv3 전문: GPL-3.0.md
    단서(원문 인용):
{chr(10).join('    ' + x for x in quoted)}
    요약: QuestieDB 의 데이터/스키마는 Questie 에서 가져왔고, 그 부분은 Questie 의 라이선스(사본:
    Questie-LICENSE.md, {l['repo']}@{l['sha'][:12]})를 따른다. 두 저장소 모두 과거 기여자 100여 명의
    라이선스 동의를 다 받지 못해 "의심스러우면 all rights reserved" 로 보라고 적고 있으며, Questie 팀은
    GPLv3 조건의 포크/복사를 용인하지만 모든 기여자를 대신해 약속할 수는 없다고 밝힌다.
    따라서 이 데이터는 "GPLv3 로 확정된 데이터" 가 아니다. Questie 이름/로고는 쓰지 않는다.
    포에버 델타(src/corrections/Forever 의 generated, traces, forever*Fixes)에는 Wowhead 유래 주석과 플레이어 트레이스
    집계가 섞여 있고, 그 재배포 권리는 QuestieDB 고지로 정리되지 않았다(미검증).

{wago_section(wago)}
{wowsims_section(lock)}{other_sources_section(lock)}위 목록 밖의 원천은 쓰지 않는다.
와스크는 이 데이터에 대한 소유권이나 독점 권리를 주장하지 않는다. 권리는 위 각 원천의 권리자에게 있다.
"""
    changes = f"""변경 고지 (CHANGES.txt) - GPLv3 5(a) 취지의 수정 사실 고지
========================================================
날짜: {q['acquired']}  원본: {q['repo']}@{q['sha']}
생성기: tools/wowf_db/build.py (wow-f 저장소)

원본에 가한 변환:
1. 필드 선택: 퀘스트(한국어 이름, 레벨, 최소 레벨, 시작/종료 주체 종류와 ID), NPC(한국어 이름, 레벨 범위,
   대표 좌표), 오브젝트(한국어 이름, 대표 좌표), 아이템(한국어 이름)만 남겼다. 나머지 필드는 버렸다.
2. 압축: 엔티티 하나를 한 줄 Lua 위치 표 `[id]={{...}}` 로 다시 썼다(뒤쪽 nil 생략, 좌표 소수 둘째 자리).
3. 한국어 이름 병합: l10n/Forever/lookup*/koKR.lua 와 lookupOverrides.lua(koKR) 의 이름을 같은 행에 합쳤다.
   한국어 이름이 없으면 비워 두었다(영어로 대체하지 않음).
4. 좌표: 원본 spawn 의 지역(AreaTable) ID 를 support/Forever/Zones/areaIdToUiMapId.lua 로 uiMapId 로 바꾸고,
   엔티티마다 대표 좌표 1개를 골랐다. 좌표 값 자체는 재투영하지 않았다(원본이 이미 Forever 변환본).
5. 원본의 보정 중 포에버 델타 계층(src/corrections/Forever 의 generated 델타 베이스, 트레이스, forever*Fixes)과
   legacy/classicQuestFixes.lua(클래식 퀘스트 보정, 선택적 브레드크럼 포함)만 적용했다. 나머지 클래식 보정(legacy/ 의 다른 파일)과
   진영별 동적 보정(LoadDynamic)은 적용하지 않았다(동적 트레이스의 시작/종료 주체는 양 진영 합집합으로 더했다). 델타에는 Wowhead 유래 주석과 플레이어 트레이스 집계가 섞여 있다(NOTICE.md).
원본 Lua 는 실행하지 않고 리터럴 파서로 읽었다.
{wago_changes(wago)}"""
    prov_sum = f"""PROVENANCE 요약 (QuestieDB PROVENANCE.md @ {q['sha'][:12]})
========================================================
- QuestieDB 의 초기 데이터와 스키마는 Questie/Questie 에서 왔다. 마지막 이관 기준 커밋:
  {prov_ref.group(1) if prov_ref else '(원문 참조)'} (PROVENANCE.md 기재).
- 원문: "This is historical provenance, not a build input or a pin to advance."
- data/<Expansion>/ 는 Questie 의 Database/<Expansion>/ 원시 엔티티 표, l10n/ 은 Questie 의
  Localization/lookups/, support/ 는 Questie Database/ 의 지역 자료에서 왔다.
- 참고(2026-12-02 조회): 위 이관 기준 커밋의 Questie 저장소 루트에는 라이선스 파일이 없었고,
  LICENSE.md 는 2026-10-21 커밋 023895b("Added licensing information")에서 처음 추가되었다.
  여기 사본은 {l['repo']}@{l['sha'][:12]} 의 것이다.
"""
    out = {"GPL-3.0.md": raw["gpl-3.0.md"], "QuestieDB-LICENSE.md": lic, "Questie-LICENSE.md": questie_license,
           "PROVENANCE-summary.txt": prov_sum, "CHANGES.txt": changes, "THIRD_PARTY.txt": third}
    if wago.get("used") and wago.get("files"):
        out["Blizzard-WagoDB2.txt"] = blizzard_notice(wago)
    if wowsims_source(lock) and WS_LICENSE_COPY.is_file():           # 아이템 품질 일부가 wowsims 값이다(MIT 고지 동봉)
        out["wowsims-forever-MIT.txt"] = WS_LICENSE_COPY.read_text(encoding="utf-8")
    for fname, src in other_license_copies(lock).items():           # [4] 이후 원천의 고지 사본(THIRD_PARTY.txt 가 가리킨다)
        out[fname] = src.read_text(encoding="utf-8")
    out["THIRD_PARTY.txt"] = third + "이 폴더(Licenses/)의 고지 파일: " + ", ".join(sorted(out)) + "\n"   # 동봉 목록(시험이 폴더와 대조)
    return out


WS_LICENSE_COPY = HERE / "licenses" / "wowsims-forever-MIT.txt"
LEATRIX_NOTICE = HERE / "vendor" / "leatrix" / "NOTICE.txt"
FDB_LICENSE_REPO = "foreverfraddons/forever-db"
OPENMAP_REPO = "openmap-world/openmap"
TRAINING_REPO = "fusionpit/WhatsTraining"


def _lock_source(lock: dict, repo: str) -> dict | None:
    return next((s for s in lock.get("sources", []) if s.get("repo") == repo), None)


def other_license_copies(lock: dict) -> dict[str, Path]:
    """THIRD_PARTY.txt 의 [4] 이후 원천 고지 사본(잠금에 원천이 있고 저장소에 사본이 있을 때만). 데이터·스키마와 무관한 고지 파일이다."""
    lic = HERE / "licenses"
    out: dict[str, Path] = {}
    if lock.get("foreverdb"):
        for p in sorted(lic.glob("ForeverDB-LICENSE-*.txt")):
            out[p.name] = p
    if _lock_source(lock, OPENMAP_REPO) and (lic / "OpenMap-MIT.txt").is_file():
        out["OpenMap-MIT.txt"] = lic / "OpenMap-MIT.txt"
    if _lock_source(lock, TRAINING_REPO) and (lic / "WhatsTraining-MIT.txt").is_file():
        out["WhatsTraining-MIT.txt"] = lic / "WhatsTraining-MIT.txt"
    if LEATRIX_NOTICE.is_file():
        out["Leatrix-NOTICE.txt"] = LEATRIX_NOTICE
    return out


def other_sources_section(lock: dict) -> str:
    """[1]~[3] 밖의 원천. 애드온 Data_*.lua 와 백엔드 local.sqlite(데이터 팩) 중 어디에 들어가는지 함께 적는다."""
    parts: list[str] = []
    n = 4
    fdb = lock.get("foreverdb")
    if fdb:
        parts.append(
            f"[{n}] forever-db (ForeverDB 병합 DB)  https://github.com/{fdb.get('repo', FDB_LICENSE_REPO)}\n"
            f"    릴리스 {fdb.get('version', '')} (커밋 {fdb.get('commit', '')}), 자산 {fdb.get('asset', '')} sha256 {fdb.get('sha256', '')[:16]},"
            f" 취득일 {fdb.get('acquired', '')}\n"
            "    쓰는 값: 드롭 확률, 처치당 골드, 판매처와 관측 가격, 이동망, 비행 조련사(local.sqlite), 우리 DB 에 없던\n"
            "    npc/object/item/quest 행(local.sqlite 와 이 애드온의 Data_*.lua).\n"
            "    라이선스: forever-db 는 병합 데이터 전체를 GPL-3.0 으로 배포한다고 표기한다. QuestieDB 유래분의 혼재 단서는 [1] 과 같고,\n"
            "    Drop Tables 자료는 CC BY-SA 4.0 을 유지한다. 원천별 고지 사본: ForeverDB-LICENSE-DATA.txt, ForeverDB-LICENSE-AllTheThings.txt(MIT),\n"
            "    ForeverDB-LICENSE-pfQuest.txt(MIT), ForeverDB-LICENSE-DropTables.txt(CC BY-SA 4.0). 원천 목록(QuestieDB, VMaNGOS, cMaNGOS 등)은\n"
            "    ForeverDB-LICENSE-DATA.txt 에 있고, 그 파일이 가리키는 LICENSE-GPL.txt 는 이 폴더의 GPL-3.0.md 다.\n"
            "    Drop Tables 표기: \"Forever Drop Tables contributors, https://github.com/valcheffnet/DropTables\"\n"
            "    (권리자가 ForeverDB-LICENSE-DropTables.txt 에 정한 형식. ForeverDB-LICENSE-DATA.txt 의 \"Drop Tables contributors\" 는 상류의 짧은 표기 오류).\n")
        n += 1
    om = _lock_source(lock, OPENMAP_REPO)
    if om:
        parts.append(
            f"[{n}] OpenMap  https://github.com/{om['repo']}\n"
            f"    커밋: {om['sha']} ({om.get('commit_date', '')}), 취득일 {om.get('acquired', '')}\n"
            "    쓰는 값: 지역 레벨대, 던전 입구, 던전 보스 위치(local.sqlite 만).\n"
            "    라이선스: MIT, Copyright (c) 2026 OpenMap contributors. Blizzard 아트로 만든 텍스처와 지도 아트는 라이선스\n"
            "    범위 밖이며 쓰지 않는다(사본: OpenMap-MIT.txt).\n")
        n += 1
    tr = _lock_source(lock, TRAINING_REPO)
    if tr:
        parts.append(
            f"[{n}] What's Training  https://github.com/{tr['repo']}\n"
            f"    커밋: {tr['sha']} ({tr.get('commit_date', '')}), 취득일 {tr.get('acquired', '')}\n"
            "    쓰는 값: 직업 교관 주문의 배우는 레벨·훈련 비용, 퀘스트로 배우는 직업 주문, 전문기술 숙련 단계와 제조법(local.sqlite 만).\n"
            "    라이선스: MIT, Copyright (c) 2019 (사본: WhatsTraining-MIT.txt)\n")
        n += 1
    if LEATRIX_NOTICE.is_file():
        parts.append(
            f"[{n}] Leatrix Maps (작성자 Leatrix)  https://www.curseforge.com/wow/addons/leatrix-maps\n"
            "    쓰는 값: 지역 레벨, 던전/레이드 입구, 영혼의 치유사, 포털, 이동 수단 지점의 값만(local.sqlite 만, 행 출처 leatrix@<버전>).\n"
            "    코드, 주석, 번역, 그림은 없다.\n"
            "    라이선스: All Rights Reserved(CurseForge 표기). 저작자 허락은 확인하지 못했다. 저작자나 권리자가 요청하면 제거한다.\n"
            "    고지: Leatrix-NOTICE.txt\n")
        n += 1
    parts.append(
        f"[{n}] 게임 클라이언트에서 얻은 한국어 이름(Blizzard 게임 데이터)\n"
        "    쓰는 값(그 기록이 있는 빌드): 원천 표에 한국어가 비어 있던 NPC 이름과 퀘스트 제목 일부. 로컬 UI 에서 확인한 값의\n"
        "    수기 기록으로 취급한다(사용자 결정 2026-12-05). local.sqlite 와 이 애드온의 Data_*.lua 에 들어간다.\n"
        "    값의 권리는 Blizzard Entertainment 에 있다.\n")
    n += 1
    parts.append(
        f"[{n}] 교차 검증 기록과 저장소 위키 메모(local.sqlite 만)\n"
        "    value_conflicts 표: 원천끼리 값이 다른 항목의 비교 기록. 빌드한 PC 에 갓존슨 통합 애드온이 설치돼 있으면\n"
        "    그 ItemCatalogData(wago DB2 변환본, Blizzard 게임 데이터) 값 중 우리 값과 다른 것이 비교 값으로 남는다.\n"
        "    갓존슨이 직접 쓴 안내와 좌표는 남기지 않는다.\n"
        "    chains, forever_notes 표: 이 저장소 wiki/ 의 연퀘·포에버 차이 메모(GPL-3.0, 페이지마다 출처 URL. 인용한 사실의\n"
        "    출처 글은 원 작성자의 권리다).\n")
    return "\n".join(parts) + "\n"


def wowsims_section(lock: dict) -> str:
    ws = wowsims_source(lock)
    if not ws:
        return ""
    return (f"[3] wowsims/forever  https://github.com/{ws['repo']}\n"
            f"    커밋: {ws['sha']} ({ws.get('commit_date', '')}), 취득일 {ws.get('acquired', '')}\n"
            "    쓰는 값: 아이템 품질(wago ItemSparse 에 없는 아이템만). 능력치·무기 피해는 백엔드 DB 에만 둔다.\n"
            "    라이선스: MIT, Copyright (c) 2022 wowsims team (사본: wowsims-forever-MIT.txt)\n\n")


def _wago_used(w: dict) -> bool:
    return bool(w.get("used") and w.get("files"))


def wago_section(w: dict) -> str:
    if not _wago_used(w):
        return (f"[2] wago.tools DB2 공개 내보내기: 사용하지 않음.\n    확인일 {w.get('checked')}, 제품 {w.get('product')}, "
                f"빌드 {w.get('client_build')}.\n    사유: {w.get('reason')}\n")
    tables = sorted({f['table'] for f in w['files']})
    rows = "\n".join(f"  {f['table']}.{f['locale']}  sha256 {f['sha256'][:16]}  {f['size']:,} B" for f in w["files"])
    return (f"[2] Blizzard 게임 데이터 / wago.tools DB2 공개 CSV 내보내기 (계약 19.6 예외)\n"
            f"    제품 {w['product']}, 빌드 {w['build']}, 로케일 koKR/enUS, 취득일 {w['acquired']}\n"
            f"    URL 형식: https://wago.tools/db2/<Table>/csv?build={w['build']}[&locale=koKR]\n"
            f"    사용 테이블: {', '.join(tables)}\n{rows}\n"
            "    게임의 이름·텍스트·데이터에 대한 권리는 Blizzard Entertainment 에 있다. wago.tools 의 웹 UI·코드는\n"
            "    쓰지 않았고 공개 CSV 의 사실 값만 변환했다. 이 데이터에 오픈소스 라이선스가 부여됐다고 주장하지 않는다.\n"
            "    클라이언트에 등록된 항목이라고 해서 현재 서버에서 개방되었거나 획득 가능하다는 뜻은 아니다.\n"
            "    고지 전문: Blizzard-WagoDB2.txt\n")


def wago_changes(w: dict) -> str:
    if not _wago_used(w):
        return ""
    return (f"\n[wago.tools DB2, 빌드 {w['build']}, 취득 {w['acquired']}] 변환:\n"
            "1. 필드 선택: 주문(이름, 랭크 표기, 설명 원문, 아이콘 fileID, 레벨), 직업/종족 기술, 특성(Talent/TalentTab,\n"
            "   Trait 계열은 원본 행 그대로), 제작법(재료, 결과 아이템, 도안), 마법부여, 업적, 평판, 종족, 직업, 던전,\n"
            "   지역 이름, 아이템 품질/아이콘/레벨, 주문 수치(재사용 대기시간, 지속시간, 사거리, 비용, 시전 시간, 효과 값)를\n"
            "   남겼다. 설명의 $ 변수는 같은 빌드 DB2 값으로 푼 사본을 따로 둔다(풀 수 없는 변수는 원문 유지). 원문도 남긴다.\n"
            "2. 걸러내기: OLD/TEST/DND 등 개발용 이름, 주문 이름이 없는 기술 행, ExpansionID<0 아이템, 시험용 전문기술.\n"
            "3. 병합: QuestieDB 아이템 행은 값을 보존하고 비어 있는 칸(품질, 아이콘, 레벨, 한국어 이름)만 채웠다.\n"
            "4. 애드온에는 직업/종족 기술과 특성 주문의 이름·아이콘·랭크·습득 레벨과 아이템 품질·아이콘만 싣는다.\n")


def blizzard_notice(w: dict) -> str:
    return (f"Blizzard Entertainment 게임 데이터. wago.tools DB2 공개 내보내기(빌드 {w['build']}, 취득일 {w['acquired']}).\n"
            "오픈소스 라이선스를 주장하지 않으며 권리는 각 권리자에게 있다. 개인 사용 목적.\n\n"
            f"- 제품: {w['product']} (World of Warcraft Forever 클라이언트 DB2)\n"
            f"- 받은 방법: https://wago.tools/db2/<Table>/csv?build={w['build']}[&locale=koKR] (CSV 경로만, 순차, "
            f"UA '{w.get('user_agent', '')}')\n"
            "- 파일별 SHA-256: tools/wowf_db/SOURCES.lock.json 의 wago.files\n"
            "- 사용 테이블: " + ", ".join(sorted({f['table'] for f in w['files']})) + "\n"
            "- World of Warcraft 및 관련 이름은 Blizzard Entertainment, Inc. 의 상표 또는 등록 상표다.\n")


# ---------------------------------------------------------------- 명령

def read_client_build(path: Path = DEFAULT_BUILD_INFO) -> str:
    """Battle.net .build.info(읽기 전용)에서 wowf 제품의 Version. 없으면 빈 문자열."""
    try:
        lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    if not lines:
        return ""
    head = [h.split("!")[0] for h in lines[0].split("|")]
    for line in lines[1:]:
        row = dict(zip(head, line.split("|")))
        if row.get("Product") == "wowf" and row.get("Version"):
            return row["Version"]
    return ""


def openmap_source(lock: dict) -> dict | None:
    return next((s for s in lock["sources"] if s.get("repo") == OM.OM_REPO), None)


def pin_openmap(lock: dict, lock_path: Path, update: bool = False, log=print) -> dict:
    """잠금에 OpenMap 항목이 없으면 OM_PIN 으로, update 이면 HEAD 로 고정한다(파일 내용은 받지 않음)."""
    cur = openmap_source(lock)
    if cur and not update and [f["path"] for f in cur["files"]] == OM.OM_FILES:
        return cur
    # 파일 목록이 늘었으면(보스 위치 파일 추가) 같은 고정 커밋에서 파일만 다시 고정한다
    src = resolve_source(OM.OM_REPO, "HEAD" if update else (cur["sha"] if cur else OM.OM_PIN), OM.OM_FILES, "data", log)
    same_pin = bool(cur) and cur.get("sha") == src["sha"] and bool(cur.get("acquired"))
    src["acquired"] = cur["acquired"] if same_pin else time.strftime("%Y-%m-%d")     # 같은 커밋이면 취득일을 바꾸지 않는다(애드온 고지 날짜 유지)
    if cur:                                          # 자리를 지켜 잠금 diff 를 줄인다
        lock["sources"] = [src if s.get("repo") == OM.OM_REPO else s for s in lock["sources"]]
    else:
        lock["sources"] = lock["sources"] + [src]
    write_json(lock_path, lock)
    return src


def apply_openmap(lock: dict, raw_dir: Path, db_path: Path, log=print) -> dict:
    """OpenMap 단계: 캐시된 파일(+QuestieDB areaIdToUiMapId, wago UiMapAssignment 캐시)로 두 표를 만든다. 캐시가 없으면 건너뜀."""
    src = openmap_source(lock)
    if not src:
        return {"skipped": "잠금에 OpenMap 없음(build --openmap)"}
    try:
        txt = {f["path"]: raw_path(src["repo"], src["sha"], f["path"], raw_dir).read_bytes().decode("utf-8")
               for f in src["files"] if f["path"] in (OM.OM_LEVELS, OM.OM_PLACES)}
        q = lock["sources"][0]
        zsrc = raw_path(q["repo"], q["sha"], "support/Forever/Zones/areaIdToUiMapId.lua", raw_dir).read_text("utf-8")
        refs = OM.parse_questie_entrances(
            raw_path(q["repo"], q["sha"], "support/Forever/Zones/dungeons.lua", raw_dir).read_text("utf-8"))
    except OSError:
        return {"skipped": "OpenMap/QuestieDB 원본 캐시 없음(build --openmap)"}
    regions: list[dict] = []
    w = lock.get("wago") or {}
    build = w.get("build", W.WAGO_BUILD)
    try:
        regions = OM.zone_regions(W.read_csv(raw_dir, "UiMapAssignment", "enUS",
                                             ["UiMapID", "MapID", "Region_0", "Region_1", "Region_3", "Region_4"], build),
                                  W.read_csv(raw_dir, "UiMap", "enUS", ["ID", "Type"], build))
    except W.WagoError:
        log("  openmap: wago UiMapAssignment 캐시가 없어 대륙 야드 입구는 지도 좌표 없이 저장한다")
    res = OM.apply(db_path, txt[OM.OM_LEVELS], txt[OM.OM_PLACES], parse_zone_map(zsrc), regions, src["sha"], log, refs)
    if "skipped" in res or OM.OM_BOSSES not in [f["path"] for f in src["files"]]:
        return res
    try:                                                    # 보스 위치 파일만 캐시에 없어도 위 두 표는 그대로 둔다(`build --openmap` 한 번이면 받는다)
        bosses = raw_path(src["repo"], src["sha"], OM.OM_BOSSES, raw_dir).read_bytes().decode("utf-8")
    except OSError:
        res["boss_places"] = {"skipped": "보스 위치 원본 캐시 없음(build --openmap)"}
        return res
    res["boss_places"] = OM.apply_boss_places(db_path, bosses, src["sha"], log)       # 파싱 실패는 예외
    return res


def wowsims_source(lock: dict) -> dict | None:
    return next((s for s in lock["sources"] if s.get("repo") == WS.WS_REPO), None)


def pin_wowsims(lock: dict, lock_path: Path, update: bool = False, log=print) -> dict:
    """잠금에 wowsims 항목이 없으면 WS_PIN 으로, update 이면 HEAD 로 고정한다(파일 내용은 받지 않음)."""
    cur = wowsims_source(lock)
    if cur and not update:
        return cur
    src = resolve_source(WS.WS_REPO, "HEAD" if update else WS.WS_PIN, WS.WS_FILES, "data", log)
    src["acquired"] = time.strftime("%Y-%m-%d")
    lock["sources"] = [s for s in lock["sources"] if s.get("repo") != WS.WS_REPO] + [src]
    write_json(lock_path, lock)
    return src


def apply_wowsims(lock: dict, raw_dir: Path, db_path: Path, log=print) -> dict:
    """wowsims 단계(F2b): 캐시된 고정 sha 파일로 items 의 능력치·무기 피해 열을 채운다. 잠금·캐시가 없으면 건너뜀."""
    src = wowsims_source(lock)
    if not src:
        return {"skipped": "잠금에 wowsims 없음(build --wowsims)"}
    try:
        txt = {f["path"]: raw_path(src["repo"], src["sha"], f["path"], raw_dir).read_bytes().decode("utf-8")
               for f in src["files"] if f["path"] in (WS.WS_DB, WS.WS_LEFTOVER, WS.WS_PROTO)}
    except OSError:
        return {"skipped": "wowsims 원본 캐시 없음(build --wowsims)"}
    ref = None
    try:                                                              # 판본 확인용 기준: 같은 아이템의 클라이언트 값
        ref = {WT._i(r["ID"]): (WT._i(r["OverallQualityID"]), WT._i(r["ItemLevel"]), WT._i(r["RequiredLevel"]))
               for r in W.read_csv(raw_dir, "ItemSparse", "enUS", ["ID", "OverallQualityID", "ItemLevel", "RequiredLevel"],
                                   (lock.get("wago") or {}).get("build", W.WAGO_BUILD))}
    except W.WagoError:
        log("  wowsims: wago ItemSparse 캐시가 없어 판본 비교(report.agree)를 건너뛴다")
    t0 = time.time()
    rep = WS.apply(db_path, txt[WS.WS_DB], txt.get(WS.WS_LEFTOVER), txt[WS.WS_PROTO], src["sha"], log, ref)
    rep["seconds"] = round(time.time() - t0, 1)
    return rep


def apply_questxp(lock: dict, raw_dir: Path, db_path: Path, log=print) -> dict:
    """퀘스트 경험치 단계(questxp.py): 잠긴 QuestieDB sha 의 XP 파일 둘로 `quest_xp` 표를 만든다. 잠금·캐시에 없으면 건너뜀."""
    q = lock["sources"][0]
    have = {f["path"] for f in q["files"]}
    if not all(p in have for p in QX.QX_FILES):
        return {"skipped": "잠금에 QuestXP 파일 없음(SOURCES.lock.json 에 support/Forever/QuestXP 두 파일)"}
    try:
        txt = [raw_path(q["repo"], q["sha"], p, raw_dir).read_bytes().decode("utf-8") for p in QX.QX_FILES]
    except OSError:
        return {"skipped": "QuestXP 원본 캐시 없음(build --questxp)"}
    rep = QX.apply(db_path, txt[0], txt[1], q["sha"])
    log(f"  quest_xp: {rep['rows']}행, 퀘스트 {rep.get('quests_with_xp')}/{rep.get('quests_total')} 연결")
    return rep


def pin_foreverdb(lock: dict, lock_path: Path, update: bool = False, log=print) -> dict:
    """잠금에 forever-db 릴리스가 없거나 update 이면 지금 latest 릴리스(버전, 커밋, sha256)로 고정하고,
    같은 커밋의 라이선스 파일 4개를 sources 에 고정한다."""
    cur = lock.get("foreverdb")
    if cur and not update:
        return cur
    pin = FDB.release_info()
    if not pin.get("sha256") or not pin.get("commit"):
        raise BuildError("forever-db 릴리스의 sha256 이나 커밋을 얻지 못했다")
    pin["acquired"] = time.strftime("%Y-%m-%d")
    lock["foreverdb"] = pin
    src = resolve_source(FDB.FDB_REPO, pin["commit"], FDB.FDB_LICENSE_FILES, "license-reference", log)
    src["acquired"] = pin["acquired"]
    lock["sources"] = [s for s in lock["sources"] if s.get("repo") != FDB.FDB_REPO] + [src]
    write_json(lock_path, lock)
    return pin


def apply_foreverdb(lock: dict, raw_dir: Path, db_path: Path, log=print, network: bool = True) -> dict:
    """forever-db 단계: 잠긴 릴리스 파일(캐시, 없으면 network 일 때 받음)로 fdb_* 표와 포에버 전용 행을 다시 만든다."""
    pin = lock.get("foreverdb")
    if not pin:
        return {"skipped": "잠금에 forever-db 없음(build --foreverdb)"}
    p = FDB.cache_path(raw_dir, pin["version"])
    if not p.is_file() and not network:
        return {"skipped": "forever-db 캐시 없음(build --foreverdb)"}
    t0 = time.time()
    try:
        p = FDB.fetch(pin, raw_dir, log=log)
    except FDB.ForeverDbError as ex:
        raise BuildError(str(ex)) from None
    t1 = time.time()
    data = FDB.load(p)
    rep = FDB.apply(db_path, data, pin, log)
    rep["client_filled"] = client_fill_foreverdb(lock, raw_dir, db_path)
    rep["ko_filled"] = FDB.fill_korean(db_path, data, pin)                # 포에버 델타 전용 id 의 빈 한국어만(docs/27 7절)
    rep["fetch_seconds"], rep["seconds"] = round(t1 - t0, 1), round(time.time() - t0, 1)
    return rep


def apply_travel(lock: dict, raw_dir: Path, db_path: Path, log=print) -> dict:
    """이동망 단계(travel.py): 클라이언트 TaxiNodes/TaxiPath + forever-db 이동망. zone_levels 가 있어야 한다(openmap 다음)."""
    w = lock.get("wago") or {}
    build = w.get("build", W.WAGO_BUILD)
    try:
        en = W.read_csv(raw_dir, "TaxiNodes", "enUS", WT.REQ["TaxiNodes"], build)
        ko = W.read_csv(raw_dir, "TaxiNodes", "koKR", ["ID", "Name_lang"], build)
        paths = W.read_csv(raw_dir, "TaxiPath", "enUS", WT.REQ["TaxiPath"], build)
    except W.WagoError:
        return {"skipped": "wago TaxiNodes/TaxiPath 캐시 없음(build --wago)"}
    fdb, src = None, f"wago:TaxiNodes/TaxiPath@{build.rsplit('.', 1)[-1]}"
    pin = lock.get("foreverdb")
    if pin and FDB.cache_path(raw_dir, pin["version"]).is_file():
        fdb = FDB.load(FDB.cache_path(raw_dir, pin["version"]))
        src += f" + foreverdb@{pin['version']}(agrid, TaxiPaths.seconds, Routes, Docks, Portals)"
    con = sqlite3.connect(str(db_path))
    try:
        if not _has_table(con, "zone_levels"):
            return {"skipped": "zone_levels 없음(OpenMap 단계 전)"}
        zones = [tuple(r) for r in con.execute(
            "SELECT DISTINCT area_id, ui_map_id, name_en FROM zone_levels WHERE area_id IS NOT NULL")]
        parent = {r[0]: r[1] for r in con.execute("SELECT id, parent_id FROM areas WHERE kind='area'")}             if _has_table(con, "areas") else {}
    finally:
        con.close()
    t0 = time.time()
    res = TR.build(en, ko, paths, zones, fdb, parent)
    try:                                                              # 지도 좌표 → 월드 야드 경계(거리·경로 도구, docs/29)
        res["bounds"] = TR.bounds(W.read_csv(raw_dir, "UiMapAssignment", "enUS", WT.REQ["UiMapAssignment"], build),
                                  W.read_csv(raw_dir, "UiMap", "enUS", WT.REQ["UiMap"], build))
    except W.WagoError:
        res["bounds"] = []
    rep = TR.write(db_path, res, src)
    rep["ui_map_bounds"] = len(res["bounds"])
    rep["roaming_yards"] = RM.apply_yards(db_path)                # 순찰 후보를 야드 기준으로 거른다(roaming.py)
    rep["seconds"] = round(time.time() - t0, 1)
    if rep["nodes_unmatched"]:
        log(f"  travel: 지역을 못 정한 비행 지점 {len(rep['nodes_unmatched'])}개")
    return rep


def client_fill_foreverdb(lock: dict, raw_dir: Path, db_path: Path) -> dict:
    """포에버 전용으로 들어온 아이템 행(origin='foreverdb')도 클라이언트 표 값이 있으면 그 값으로 둔다(override 정책 원칙).
    ItemSparse: 품질, 템렙, 요구 레벨, 착용 부위. Item: 분류, 착용 부위(ItemSparse 없을 때), 아이콘."""
    wbuild = (lock.get("wago") or {}).get("build", W.WAGO_BUILD)
    try:
        isp = W.read_csv(raw_dir, "ItemSparse", "enUS", ["ID", "OverallQualityID", "ItemLevel", "RequiredLevel", "InventoryType"],
                         wbuild)
        it = W.read_csv(raw_dir, "Item", "enUS", ["ID", "ClassID", "SubclassID", "InventoryType", "IconFileDataID"], wbuild)
    except W.WagoError:
        return {"skipped": "wago 캐시 없음"}
    con = sqlite3.connect(str(db_path))
    try:
        with con:
            n1 = sum(con.execute("UPDATE items SET class_id=?, subclass_id=?, inventory_type=coalesce(?, inventory_type), "
                                 "icon_file_id=coalesce(?, icon_file_id) WHERE id=? AND origin='foreverdb'",
                                 (WT._i(r["ClassID"]), WT._i(r["SubclassID"]), WT._i(r["InventoryType"]),
                                  WT._nz(r["IconFileDataID"]), WT._i(r["ID"]))).rowcount for r in it)
            n2 = sum(con.execute("UPDATE items SET quality=?, item_level=?, required_level=?, inventory_type=? "
                                 "WHERE id=? AND origin='foreverdb'",
                                 (WT._i(r["OverallQualityID"]), WT._i(r["ItemLevel"]), WT._i(r["RequiredLevel"]),
                                  WT._i(r["InventoryType"]), WT._i(r["ID"]))).rowcount for r in isp)
    finally:
        con.close()
    return {"item_table_rows": n1, "itemsparse_rows": n2}


def training_source(lock: dict) -> dict | None:
    return next((s for s in lock["sources"] if s.get("repo") == WTR.WT_REPO), None)


def pin_training(lock: dict, lock_path: Path, update: bool = False, log=print) -> dict:
    """잠금에 What's Training 항목이 없으면 WT_PIN 으로, update 이면 HEAD 로 고정한다(파일 내용은 받지 않음)."""
    cur = training_source(lock)
    if cur and not update and [f["path"] for f in cur["files"]] == WTR.WT_FILES:
        return cur
    # 파일 목록이 늘었으면(전문기술 파일 추가 등) 같은 고정 커밋에서 파일만 다시 고정한다
    src = resolve_source(WTR.WT_REPO, "HEAD" if update else (cur["sha"] if cur else WTR.WT_PIN), WTR.WT_FILES, "data", log)
    src["acquired"] = time.strftime("%Y-%m-%d")
    if cur:                                          # 자리를 지켜 잠금 diff 를 줄인다
        lock["sources"] = [src if s.get("repo") == WTR.WT_REPO else s for s in lock["sources"]]
    else:
        lock["sources"] = lock["sources"] + [src]
    write_json(lock_path, lock)
    return src


def apply_training(lock: dict, raw_dir: Path, db_path: Path, log=print) -> dict:
    """What's Training 단계: 캐시된 고정 sha 파일로 trainer_spells/quest_spells 를 다시 만든다. 잠금·캐시가 없으면 건너뜀."""
    src = training_source(lock)
    if not src:
        return {"skipped": "잠금에 What's Training 없음(build --training)"}
    try:
        txt = {f["path"]: raw_path(src["repo"], src["sha"], f["path"], raw_dir).read_bytes().decode("utf-8")
               for f in src["files"] if f["path"] != WTR.WT_LICENSE}
    except OSError:
        return {"skipped": "What's Training 원본 캐시 없음(build --training)"}
    t0 = time.time()
    rep = WTR.apply(db_path, txt, src["sha"], log)
    rep["seconds"] = round(time.time() - t0, 1)
    return rep


def apply_leatrix(db_path: Path, update: bool = False, game_root=None, enabled: bool = True, log=print) -> dict:
    """Leatrix 단계(leatrix.py). update 이면(명시 `--leatrix --update`) 설치본을 읽어 repo 추출 파일을 먼저 다시 쓴다.
    그 뒤 repo 추출 파일을 DB 에 넣는다. 파일이 없거나 enabled=False 면 Leatrix 행 없이 건너뛴다."""
    out = {}
    if update and enabled:
        out["extract"] = LX.update_extract(game_root, log=log)
    r = LX.apply(db_path, LX.EXTRACT_PATH, enabled, log)
    rep = r.pop("_report", None)
    out.update(r)
    p = os.environ.get("WOWF_LEATRIX_REPORT")
    if rep is not None and p:
        Path(p).write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    return out


def load_raw(lock: dict, raw_dir: Path = RAW_DIR) -> tuple[dict, str]:
    q, l = lock["sources"][0], lock["sources"][1]
    raw = {f["path"]: raw_path(q["repo"], q["sha"], f["path"], raw_dir).read_bytes().decode("utf-8")
           for f in q["files"]}
    ql = raw_path(l["repo"], l["sha"], "LICENSE.md", raw_dir).read_bytes().decode("utf-8")
    return raw, ql


def _addon_meta(db_path: Path) -> dict:
    con = sqlite3.connect(f"file:{Path(db_path).resolve().as_posix()}?mode=ro", uri=True)
    try:
        m = dict(con.execute("SELECT key, value FROM meta"))
    finally:
        con.close()
    m["schema"] = int(m.get("schema", 1))
    return m


def apply_wago(lock: dict, raw_dir: Path, db_path: Path, update: bool = False, fetch=None, log=print,
               network: bool = True) -> dict:
    """wago 단계: 잠금에 맞춰 캐시를 채우고(network=False 면 캐시만) SQLite 에 표를 만든다."""
    w = lock.get("wago") or {}
    if not network:
        missing = [f for f in w.get("files", []) if not W.cache_path(raw_dir, f["table"], f["locale"],
                                                                     w.get("build", W.WAGO_BUILD)).is_file()]
        if not w.get("files") or missing:
            return {"skipped": "wago 캐시 없음(build --wago 로 받기)"}
    t0 = time.time()
    res = W.fetch_tables(w if w.get("files") else {"build": W.WAGO_BUILD}, raw_dir, update, fetch, log)
    lock["wago"] = res["lock"]
    t1 = time.time()
    tr = WT.transform(raw_dir, res["lock"]["build"])
    stats = WT.write(db_path, tr, res["lock"])
    spells = SPD.apply(raw_dir, db_path, res["lock"]["build"], log)       # 주문 수치·설명 변수 풀이(spell_data.py)
    return {"fetch": res["stats"], "fetch_seconds": round(t1 - t0, 1), "report": tr["report"], "merge": stats,
            "spell_data": spells, "seconds": round(time.time() - t0, 1)}


def apply_npc_names(db_path: Path, log=print) -> dict:
    """배포 경로의 사이드카 적용(41절). 사이드카·DB 입력 문제(WdbError, sqlite3.Error, OSError, ValueError)로는 build 전체가
    멈추지 않게 오류를 기록하고 넘어간다. TypeError·KeyError 같은 프로그래밍 오류는 잡지 않아 트레이스백과 종료 코드 1로 드러난다
    (apply 는 한 트랜잭션이라 어느 쪽이든 DB 는 그 단계 전 상태다)."""
    try:
        return CW.apply(db_path, None, log)
    except (CW.WdbError, sqlite3.Error, OSError, ValueError) as ex:
        log(f"  client-wdb: 적용 실패, 건너뜀: {type(ex).__name__}: {str(ex)[:120]}")
        return {"error": f"{type(ex).__name__}: {str(ex)[:120]}"}


def cmd_build(update: bool, only: str | None, raw_dir: Path = RAW_DIR, db_path: Path = DB_PATH,
              dev_dir: Path = DEV_DIR, lock_path: Path = LOCK_PATH, log=print, fetch=None,
              wago: bool = False, wago_fetch=None, wiki_dir: Path = CU.WIKI_DIR, curated: bool = False, openmap: bool = False,
              leatrix: bool = False, game_root=None, no_leatrix: bool = False, titles: bool = False,
              titles_path: Path | None = None, wowsims: bool = False, training: bool = False,
              foreverdb: bool = False, questxp: bool = False, npc_names: bool = False,
              npc_names_apply: bool = False) -> dict:
    """build: QuestieDB 단계(+ wago 캐시가 잠금대로 있으면 오프라인으로 wago 재적용 + 위키 chain 재적용) → 애드온.
    build --wago: wago 단계만(기존 SQLite 에 추가, 필요한 CSV 만 받음) → 애드온.
    build --curated: 위키 chain 블록만 기존 SQLite 에 다시 적용(네트워크·애드온 없음).
    build --wowsims: wowsims/forever(MIT) 고정 sha 의 파일 4개를 받아 items 의 능력치·무기 피해만 다시 채운다(--update 면 HEAD 로 재고정).
      전체 build 와 build --wago 도 wago 다음에 캐시된 파일로 이 단계를 다시 한다(wago 가 items 를 다시 쓰므로).
    build --questxp: QuestieDB 고정 sha 의 QuestXP 파일 둘을 받아(대개 캐시) quest_xp 표만 기존 SQLite 에 다시 만든다(전체 build 도 한다).
    build --training: What's Training(MIT) 고정 sha 의 파일 23개를 받아 trainer_spells/quest_spells/profession_spells 만 다시 만든다(--update 면 HEAD).
    build --openmap: OpenMap 고정 sha 의 파일 4개를 받아 zone_levels/dungeon_entrances/dungeon_boss_places 만 다시 만든다(--update 면 HEAD 로 재고정).
      전체 build 와 build --wago 도 끝에서 캐시된 OpenMap 파일로 이 표를 다시 만든다(areas/dungeons 가 바뀌므로).
    build --titles: 한국어 퀘스트 제목 사이드카(data/db/collected/quest_titles_ko.json)만 기존 SQLite 에 병합(전체 build 도 끝에서 한다).
    build --npc-names: 개발자 PC 의 학습 단계. 클라이언트 캐시(WDB) koKR 크리처 이름을 사이드카(data/db/collected/npc_names_ko.json)에
      누적하고 npcs.name_ko 에 채운다(게임 폴더는 읽기만, 네트워크 없음). 캐시를 읽는 경로는 이것뿐이다.
      전체 build, build --wago, build --foreverdb 는 캐시를 읽지 않고 사이드카만 적용한다(docs/14 41절).
    build --npc-names-apply: 사이드카(캐시 학습분과 애드온 툴팁 수집분, docs/14 43절)만 기존 SQLite 에 적용한다. 캐시를 읽지 않는다
      (배포 후에도 쓰는 경로). 사이드카가 깨졌으면 짧은 오류와 종료 코드 2.
    build --only addon: 기존 SQLite 에서 애드온만 다시 만든다."""
    t0 = time.time()
    out: dict = {}
    if curated:
        out["curated"] = CU.apply(db_path, wiki_dir, log)
        out["seconds"] = round(time.time() - t0, 1)
        return out
    if titles:
        out["titles"] = DL.apply_titles(db_path, titles_path, log)
        out["overrides"] = OV.apply_sync(db_path)                  # 제목이 바꾼 이름을 감사 표에 다시 옮김
        out["seconds"] = round(time.time() - t0, 1)
        return out
    if npc_names:
        side = CW.sidecar_path_for(db_path)
        out["harvest"] = CW.harvest(side, game_root, log=log)
        out["npc_names"] = CW.apply(db_path, side, log, strict=True)
        out["seconds"] = round(time.time() - t0, 1)
        return out
    if npc_names_apply:
        ver = CW.verify(db_path)                                   # 반영 전 검증(읽기 전용, docs/14 43.6). 건수만 낸다
        out["verify"] = {k: v for k, v in ver.items() if not k.endswith("_list")}
        out["npc_names"] = CW.apply(db_path, CW.sidecar_path_for(db_path), log, strict=True)
        out["seconds"] = round(time.time() - t0, 1)
        return out
    if openmap:
        lock = load_lock(lock_path)
        pin_openmap(lock, lock_path, update, log)
        lock = load_lock(lock_path)
        out["fetch"] = fetch_sources(lock, raw_dir, log, fetch)         # 대부분 캐시. OpenMap 3개 + QuestieDB 참고 파일
        out["openmap"] = apply_openmap(lock, raw_dir, db_path, log)
        out["leatrix"] = apply_leatrix(db_path, False, None, not no_leatrix, log)
        out["travel"] = apply_travel(lock, raw_dir, db_path, log)      # 지역 레벨대가 바뀌므로 이동망 지역도 다시
        out["seconds"] = round(time.time() - t0, 1)
        return out
    if foreverdb:
        lock = load_lock(lock_path)
        pin_foreverdb(lock, lock_path, update, log)
        lock = load_lock(lock_path)
        out["fetch"] = fetch_sources(lock, raw_dir, log, fetch)         # 대부분 캐시. forever-db 라이선스 4개
        out["npc_names_reset"] = CW.reset(db_path)                      # 전체 build 와 같은 순서가 되게 사이드카 채움을 먼저 되돌림
        out["foreverdb"] = apply_foreverdb(lock, raw_dir, db_path, log)
        out["npc_names"] = apply_npc_names(db_path, log)            # forever-db 채움 다음(41절, 사이드카만)
        out["travel"] = apply_travel(lock, raw_dir, db_path, log)
        out["reward_links"] = RL.apply(db_path, log=log)
        out["overrides"] = OV.apply_sync(db_path)
        out["validate"] = apply_validate(lock, raw_dir, db_path, log, game_root)
        out["seconds"] = round(time.time() - t0, 1)
        return out
    if questxp:
        lock = load_lock(lock_path)
        out["fetch"] = fetch_sources(lock, raw_dir, log, fetch)         # 대부분 캐시. QuestXP 파일 둘이 잠금에 있어야 한다
        out["questxp"] = apply_questxp(lock, raw_dir, db_path, log)
        out["seconds"] = round(time.time() - t0, 1)
        return out
    if training:
        lock = load_lock(lock_path)
        pin_training(lock, lock_path, update, log)
        lock = load_lock(lock_path)
        out["fetch"] = fetch_sources(lock, raw_dir, log, fetch)         # 대부분 캐시. What's Training 23개
        out["training"] = apply_training(lock, raw_dir, db_path, log)
        out["seconds"] = round(time.time() - t0, 1)
        return out
    if wowsims:
        lock = load_lock(lock_path)
        pin_wowsims(lock, lock_path, update, log)
        lock = load_lock(lock_path)
        out["fetch"] = fetch_sources(lock, raw_dir, log, fetch)         # 대부분 캐시. wowsims 4개
        out["wowsims"] = apply_wowsims(lock, raw_dir, db_path, log)
        out["seconds"] = round(time.time() - t0, 1)
        return out
    if leatrix:
        out["leatrix"] = apply_leatrix(db_path, update, game_root, not no_leatrix, log)
        out["seconds"] = round(time.time() - t0, 1)
        return out
    if wago:
        lock = load_lock(lock_path)
        if not Path(db_path).is_file():
            raise BuildError("local.sqlite 가 없다. 먼저 QuestieDB 단계(build)를 실행하라")
        out["npc_names_reset"] = CW.reset(db_path)                      # 전체 build 와 같은 순서가 되게 사이드카 채움을 먼저 되돌림
        out["wago"] = apply_wago(lock, raw_dir, db_path, update, wago_fetch, log, network=True)
        write_json(lock_path, lock)
        out["wowsims"] = apply_wowsims(lock, raw_dir, db_path, log)
        out["foreverdb"] = apply_foreverdb(lock, raw_dir, db_path, log)
        out["npc_names"] = apply_npc_names(db_path, log)            # wago·forever-db 채움 다음(41절, 사이드카만)
        out["training"] = apply_training(lock, raw_dir, db_path, log)
        out["openmap"] = apply_openmap(lock, raw_dir, db_path, log)
        out["leatrix"] = apply_leatrix(db_path, False, None, not no_leatrix, log)
        out["travel"] = apply_travel(lock, raw_dir, db_path, log)
        out["reward_links"] = RL.apply(db_path, log=log)           # wago 가 items 를 다시 썼으므로 보상 연결을 다시 적용
        out["validate"] = apply_validate(lock, raw_dir, db_path, log, game_root)
    elif only != "addon":
        lock = update_lock(lock_path, log) if update else load_lock(lock_path)
        fs = fetch_sources(lock, raw_dir, log, fetch)
        t1 = time.time()
        raw, _ql = load_raw(lock, raw_dir)
        t = transform(raw, log)
        q = lock["sources"][0]
        conv = json.loads(raw.get("data/Forever/conversion.json", "{}"))
        meta = {"source": "QuestieDB", "source_repo": q["repo"], "source_sha": q["sha"], "acquired": q["acquired"],
                "license": LICENSE_SHORT, "schema": 1, "build": read_client_build(),
                "data_target_build": (conv.get("geometry") or {}).get("target_build", ""),
                "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S")}
        out.update({"fetch": fs, "fetch_seconds": round(t1 - t0, 1), "report": t["report"]})
        write_sqlite(t, dict(meta, report=json.dumps(t["report"], ensure_ascii=False)), db_path)
        out["questxp"] = apply_questxp(lock, raw_dir, db_path, log)    # 퀘스트 경험치(quests 가 만들어진 직후)
        out["wago"] = apply_wago(lock, raw_dir, db_path, False, None, log, network=False)
        out["wowsims"] = apply_wowsims(lock, raw_dir, db_path, log)
        out["foreverdb"] = apply_foreverdb(lock, raw_dir, db_path, log)
        out["training"] = apply_training(lock, raw_dir, db_path, log)
        out["openmap"] = apply_openmap(lock, raw_dir, db_path, log)
        out["leatrix"] = apply_leatrix(db_path, False, None, not no_leatrix, log)
        out["travel"] = apply_travel(lock, raw_dir, db_path, log)   # 이동망(zone_levels 다음, travel.py)
        out["curated"] = CU.apply(db_path, wiki_dir, log)          # 위키 chain 블록(docs/14 13절)
        out["titles"] = DL.apply_titles(db_path, titles_path, log)   # 한국어 제목 사이드카(있으면)
        out["npc_names"] = apply_npc_names(db_path, log)            # NPC 이름 사이드카(있으면, 41절). 캐시는 읽지 않는다
        out["reward_links"] = RL.apply(db_path, log=log)           # 수동 보상 연결(사용자 승인 목록, items 를 다시 쓴 뒤여야 한다)
        out["overrides"] = OV.apply_sync(db_path)                  # delta_overrides(계층, 제목, l10n 정정) → value_overrides
        out["validate"] = apply_validate(lock, raw_dir, db_path, log, game_root)   # 교차 검증(docs/26 5절)
        out["sqlite_bytes"] = Path(db_path).stat().st_size
    else:
        lock = load_lock(lock_path)
    if only != "sqlite":
        if not Path(db_path).is_file():
            raise BuildError("local.sqlite 가 없다. 먼저 build 를 실행하라")
        fetch_sources(lock, raw_dir, log, fetch)                      # 라이선스 원문(대개 캐시)
        raw, questie_lic = load_raw(lock, raw_dir)
        w = lock.get("wago") or WAGO_DEFAULT
        meta = _addon_meta(db_path)
        lic = license_files(raw, questie_lic, lock, w)
        out["addon"] = write_addons(addon_rows_db(db_path), meta, lic, dev_dir)
    out["sqlite_bytes"] = Path(db_path).stat().st_size if Path(db_path).is_file() else None
    out["seconds"] = round(time.time() - t0, 1)
    return out


def cmd_check(raw_dir: Path = RAW_DIR, db_path: Path = DB_PATH, dev_dir: Path = DEV_DIR,
              lock_path: Path = LOCK_PATH) -> tuple[bool, list[str]]:
    lock = load_lock(lock_path)
    sha = lock["sources"][0]["sha"]
    msgs, ok = [], True
    for src in lock["sources"]:
        for f in src["files"]:
            p = raw_path(src["repo"], src["sha"], f["path"], raw_dir)
            if not p.is_file() or git_blob_sha(p.read_bytes()) != f["blob_sha"]:
                msgs.append(f"원본 캐시 없음/불일치: {src['repo']}:{f['path']}")
                ok = False
    w = lock.get("wago") or {}
    meta: dict = {}
    if Path(db_path).is_file():
        con = sqlite3.connect(f"file:{Path(db_path).as_posix()}?mode=ro", uri=True)
        try:
            meta = dict(con.execute("SELECT key, value FROM meta").fetchall())
        finally:
            con.close()
    if w.get("files"):                                              # wago: 캐시 SHA-256 과 SQLite 빌드
        bad = [f"{f['table']}.{f['locale']}" for f in w["files"]
               if not W.cache_path(raw_dir, f["table"], f["locale"], w["build"]).is_file()
               or W.sha256(W.cache_path(raw_dir, f["table"], f["locale"], w["build"]).read_bytes()) != f["sha256"]]
        if bad:
            msgs.append(f"wago 캐시 없음/불일치: {', '.join(bad[:5])}{' …' if len(bad) > 5 else ''}")
            ok = False
        elif meta and meta.get("wago_build") != w["build"]:
            msgs.append(f"SQLite wago_build {meta.get('wago_build')} != 잠금 {w['build']}")
            ok = False
        else:
            msgs.append(f"wago 일치 ({w['build']}, {len(w['files'])}개 파일)")
    if Path(db_path).is_file():
        got = meta.get("source_sha")
        if got != sha:
            msgs.append(f"SQLite source_sha {got} != 잠금 {sha}")
            ok = False
        else:
            msgs.append(f"SQLite 일치 ({sha[:7]})")
        con = sqlite3.connect(f"file:{Path(db_path).as_posix()}?mode=ro", uri=True)
        try:
            cn = CU.counts(con)
        finally:
            con.close()
        msgs.append(f"큐레이션 체인 {cn['chains']}개, 단계 {cn['chain_steps']}개")
        om = openmap_source(lock)
        if om:
            con = sqlite3.connect(f"file:{Path(db_path).as_posix()}?mode=ro", uri=True)
            try:
                oc = OM.counts(con)
            finally:
                con.close()
            if meta.get("openmap_sha") != om["sha"]:
                msgs.append(f"SQLite openmap_sha {meta.get('openmap_sha')} != 잠금 {om['sha']}(build --openmap)")
                ok = False
            else:
                msgs.append(f"OpenMap 일치 ({om['sha'][:7]}): 지역 레벨대 {oc['zone_levels']}개, 던전 입구 {oc['dungeon_entrances']}개")
                if OM.OM_BOSSES in [f["path"] for f in om["files"]] and meta.get("openmap_boss_places_sha") != om["sha"]:
                    msgs.append(f"SQLite openmap_boss_places_sha {meta.get('openmap_boss_places_sha')} != 잠금 {om['sha']}(build --openmap)")
                    ok = False
        ws = wowsims_source(lock)
        if ws:
            if meta.get("wowsims_sha") != ws["sha"]:
                msgs.append(f"SQLite wowsims_sha {meta.get('wowsims_sha')} != 잠금 {ws['sha']}(build --wowsims)")
                ok = False
            else:
                msgs.append(f"wowsims 일치 ({ws['sha'][:7]})")
        fp = lock.get("foreverdb")
        if fp:
            if meta.get("foreverdb_sha256") != fp["sha256"]:
                msgs.append(f"SQLite foreverdb_sha256 {str(meta.get('foreverdb_sha256'))[:12]} != 잠금 {fp['sha256'][:12]}(build --foreverdb)")
                ok = False
            else:
                msgs.append(f"forever-db 일치 ({fp['version']})")
        tr = training_source(lock)
        if tr:
            if meta.get("whatstraining_sha") != tr["sha"]:
                msgs.append(f"SQLite whatstraining_sha {meta.get('whatstraining_sha')} != 잠금 {tr['sha']}(build --training)")
                ok = False
            else:
                msgs.append(f"What's Training 일치 ({tr['sha'][:7]})")
            if any(f["path"] in WTR.WT_RECIPE_FILES for f in tr["files"]):    # sha 가 같아도 예전 DB 는 전문기술 표가 없다
                con = sqlite3.connect(f"file:{Path(db_path).as_posix()}?mode=ro", uri=True)
                try:
                    has_prof = _has_table(con, "profession_spells")
                finally:
                    con.close()
                if not has_prof:
                    msgs.append("SQLite 에 profession_spells 없음(build --training)")
                    ok = False
    else:
        msgs.append("SQLite 없음")
        ok = False
    mp = Path(dev_dir) / ADDON_BASE / "Data_meta.lua"
    if mp.is_file():
        m = re.search(r'source_sha="([0-9a-f]{40})"', mp.read_text(encoding="utf-8"))
        if not m or m.group(1) != sha:
            msgs.append(f"애드온 source_sha {m.group(1) if m else '?'} != 잠금 {sha}")
            ok = False
        else:
            msgs.append(f"애드온 일치 ({sha[:7]})")
    else:
        msgs.append("애드온 데이터 없음")
        ok = False
    if Path(db_path).is_file():
        ook, omsgs, _ = check_overrides(raw_dir, db_path, lock_path)
        vok, vmsgs, _ = check_validation(raw_dir, db_path, lock_path)
        ok = ok and ook and vok
        msgs += omsgs + vmsgs
    return ok, msgs


def apply_validate(lock: dict, raw_dir: Path, db_path: Path, log=print, game_root=None) -> dict:
    """교차 검증 단계: value_conflicts 와 meta.validation_report 를 다시 쓴다(저장값은 바꾸지 않음)."""
    try:
        policy = OV.load_policy()
    except OV.PolicyError as ex:
        return {"skipped": f"정책 파일 오류: {ex}"}
    return VD.write(db_path, lambda con: VD.load_ctx(con, raw_dir, lock, raw_path, game_root), policy, log)


def check_validation(raw_dir: Path = RAW_DIR, db_path: Path = DB_PATH, lock_path: Path = LOCK_PATH,
                     game_root=None) -> tuple[bool, list[str], list[dict]]:
    """check 단계의 교차 검증(validate.check). DB 를 쓰지 않는다."""
    try:
        policy = OV.load_policy()
    except OV.PolicyError as ex:
        return False, [f"정책 파일 오류: {ex}"], []
    lock = load_lock(lock_path)
    con = sqlite3.connect(f"file:{Path(db_path).resolve().as_posix()}?mode=ro", uri=True)
    try:
        if not _has_table(con, "items"):
            return True, ["교차 검증: items 표 없음(건너뜀)"], []
        return VD.check(con, VD.load_ctx(con, raw_dir, lock, raw_path, game_root), policy)
    finally:
        con.close()


def check_overrides(raw_dir: Path = RAW_DIR, db_path: Path = DB_PATH, lock_path: Path = LOCK_PATH,
                    log=lambda *a: None) -> tuple[bool, list[str], dict]:
    """override_policy.json 규칙대로 감사 표가 완전하고 최종 값이 우선순위를 따르는지 검사한다(overrides.check).
    원본 비교값은 잠긴 QuestieDB 원본을 다시 변환해 얻는다(DB 를 쓰지 않음). 원본 캐시가 없으면 그 부분만 건너뛴다."""
    try:
        policy = OV.load_policy()
    except OV.PolicyError as ex:
        return False, [f"override 정책 파일 오류: {ex}"], {}
    lock = load_lock(lock_path)
    client = None
    wbuild = (lock.get("wago") or {}).get("build", W.WAGO_BUILD)
    try:                                                              # 클라이언트 값: ItemSparse(레벨) + Item(분류)
        client = {WT._i(r["ID"]): {"item_level": WT._i(r["ItemLevel"]), "required_level": WT._i(r["RequiredLevel"])}
                  for r in W.read_csv(raw_dir, "ItemSparse", "enUS", ["ID", "ItemLevel", "RequiredLevel"], wbuild)}
        for r in W.read_csv(raw_dir, "Item", "enUS", ["ID", "ClassID", "SubclassID"], wbuild):
            client.setdefault(WT._i(r["ID"]), {}).update(class_id=WT._i(r["ClassID"]), subclass_id=WT._i(r["SubclassID"]))
    except W.WagoError:
        client = None
    q_items = q_quest = None
    try:
        raw, _ = load_raw(lock, raw_dir)
        t = transform(raw, log)
        q_items = {r["id"]: {k: r[k] for k in OV.ITEM_CLIENT_FIELDS} for r in t["rows"]["item"]}
        q_quest = {r["id"]: r["name_ko"] for r in t["rows"]["quest"]}
    except (OSError, KeyError, BuildError):
        pass
    con = sqlite3.connect(f"file:{Path(db_path).resolve().as_posix()}?mode=ro", uri=True)
    try:
        return OV.check(con, policy, client, q_items, q_quest)
    finally:
        con.close()


def cmd_overrides(db_path: Path = DB_PATH, raw_dir: Path = RAW_DIR, top: int = 20) -> dict:
    """감사 표 요약과 의심 목록(suspect_client_value) 상위 예시. 검사 결과 포함."""
    ok, msgs, det = check_overrides(raw_dir, db_path)
    con = sqlite3.connect(f"file:{Path(db_path).resolve().as_posix()}?mode=ro", uri=True)
    try:
        has = _has_table(con, "value_overrides")
        by = dict(con.execute("SELECT policy_id || ' ' || field, COUNT(*) FROM value_overrides GROUP BY 1")) if has else {}
        sus = [dict(zip(("id", "name_ko", "name_en", "field", "questie", "client"), r)) for r in con.execute(
            "SELECT v.row_id, i.name_ko, i.name_en, v.field, v.source_value, v.final_value FROM value_overrides v "
            "JOIN items i ON i.id=v.row_id WHERE v.note=? ORDER BY CAST(v.source_value AS INTEGER) DESC, v.row_id LIMIT ?",
            (OV.SUSPECT, top))] if has else []
    finally:
        con.close()
    return {"ok": ok, "messages": msgs, "detail": det, "rows_by_policy_field": by, "suspect_examples": sus}


def cmd_stats(db_path: Path = DB_PATH, dev_dir: Path = DEV_DIR) -> dict:
    con = sqlite3.connect(f"file:{Path(db_path).as_posix()}?mode=ro", uri=True)
    try:
        st = {"meta": {k: v for k, v in con.execute("SELECT key, value FROM meta") if k != "report"}}
        for tb in ("quests", "npcs", "items", "objects", "names_ko", "locations", "sources"):
            st[tb] = con.execute(f"SELECT COUNT(*) FROM {tb}").fetchone()[0]
        for tb in ("quests", "npcs", "items", "objects"):
            st[tb + "_ko"] = con.execute(f"SELECT COUNT(*) FROM {tb} WHERE name_ko IS NOT NULL").fetchone()[0]
        st.update(CU.counts(con))
        st["by_origin"] = {tb: dict(con.execute(f"SELECT origin, COUNT(*) FROM {tb} GROUP BY origin"))
                           for tb in ("quests", "npcs", "items", "objects")} if _has_col(con, "quests", "origin") else {}
        if _has_table(con, "quest_titles_ko"):
            st["quest_titles_ko"] = con.execute("SELECT COUNT(*) FROM quest_titles_ko").fetchone()[0]
        st["location_status"] = dict(con.execute("SELECT status, COUNT(*) FROM locations GROUP BY status"))
        if _has_table(con, "roaming"):
            st["waypoint_points"] = con.execute("SELECT COUNT(*) FROM waypoints").fetchone()[0]
            st["roaming_entities"] = con.execute("SELECT COUNT(DISTINCT kind || id) FROM roaming").fetchone()[0]
        st["meta"].pop("wago_report", None)
        for tb, col in (("spells", "name_ko"), ("abilities", "name_ko"), ("recipes", "name_ko"), ("talents", "name_ko"),
                        ("enchants", "name_ko"), ("achievements", "title_ko"), ("factions", "name_ko"),
                        ("races", "name_ko"), ("classes", "name_ko"), ("dungeons", "name_ko"), ("areas", "name_ko")):
            if _has_table(con, tb):
                st[tb] = [con.execute(f"SELECT COUNT({col}) FROM {tb}").fetchone()[0],
                          con.execute(f"SELECT COUNT(*) FROM {tb}").fetchone()[0]]
    finally:
        con.close()
    st["sqlite_bytes"] = Path(db_path).stat().st_size
    st["addons"] = {d.name: sum(f.stat().st_size for f in d.rglob("*") if f.is_file())
                    for d in sorted(Path(dev_dir).glob(ADDON_BASE + "*")) if d.is_dir()}
    return st


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="wowf 로컬 DB 생성기 (QuestieDB 고정 sha)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--update", action="store_true", help="QuestieDB HEAD 로 잠금 sha 갱신")
    b.add_argument("--only", choices=["sqlite", "addon"])
    b.add_argument("--wago", action="store_true", help="wago.tools DB2 단계만 실행(계약 19.6). --update 와 함께면 CSV 를 다시 받음")
    b.add_argument("--curated", action="store_true", help="wiki/ 의 chain 블록만 기존 SQLite 에 다시 적용")
    b.add_argument("--leatrix", action="store_true", help="repo 의 Leatrix 추출 파일(vendor/leatrix)을 DB 에 넣음. --update 와 함께면 설치본을 읽어 그 파일을 다시 씀")
    b.add_argument("--no-leatrix", action="store_true", help="Leatrix 행 없이 빌드(추출 파일은 그대로, 나머지 정상)")
    b.add_argument("--game-root", help="게임 폴더(기본 WOWF_GAME_ROOT 또는 C:/World of Warcraft/_forever_)")
    b.add_argument("--titles", action="store_true", help="한국어 퀘스트 제목 사이드카(data/db/collected/quest_titles_ko.json)만 병합")
    b.add_argument("--npc-names", action="store_true", help="개발자 PC 학습 단계: 클라이언트 캐시(WDB) koKR NPC 이름을 사이드카(data/db/collected/npc_names_ko.json)에 누적하고 npcs.name_ko 에 채움(게임 폴더 읽기 전용, 배포 빌드는 캐시를 읽지 않음)")
    b.add_argument("--npc-names-apply", action="store_true", help="NPC 이름 사이드카(data/db/collected/npc_names_ko.json: 캐시 학습분 + 애드온 툴팁 수집분)만 npcs.name_ko 에 적용(캐시를 읽지 않음, docs/14 43절)")
    b.add_argument("--foreverdb", action="store_true", help="forever-db(GPL-3.0) 릴리스로 드롭 확률·판매처·이동망·포에버 전용 행만 적용(--update: latest 로 재고정)")
    b.add_argument("--training", action="store_true", help="What's Training(MIT) 포에버 교관 주문·전문기술 비용·레벨만 받아 기존 SQLite 에 적용(--update: HEAD 로 재고정)")
    b.add_argument("--wowsims", action="store_true", help="wowsims/forever(MIT) 아이템 능력치·무기 피해만 받아 기존 SQLite 에 적용(--update: HEAD 로 재고정)")
    b.add_argument("--questxp", action="store_true", help="QuestieDB 고정 sha 의 QuestXP 파일 둘로 quest_xp 표만 기존 SQLite 에 다시 만듦")
    b.add_argument("--openmap", action="store_true", help="OpenMap(MIT) 지역 레벨대·던전 입구만 받아 기존 SQLite 에 적용(--update: HEAD 로 재고정)")
    sub.add_parser("check")
    sub.add_parser("validate", help="교차 검증(value_conflicts) 다시 계산해 규칙별 상태와 예시 출력(DB 를 쓰지 않음)")
    sub.add_parser("overrides", help="override 감사 표 요약, 정책 검사, 의심 목록(suspect_client_value) 상위 20")
    sub.add_parser("stats")
    sub.add_parser("npc-names-verify", help="NPC 이름 사이드카 → DB 반영 전 검증 보고(읽기 전용: 없는 id, 이름 규칙, l10n·wago 충돌, 같은 id 충돌, docs/14 43.6)")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "build":
            print(json.dumps(cmd_build(a.update, a.only, wago=a.wago, curated=a.curated, openmap=a.openmap, leatrix=a.leatrix, game_root=a.game_root, no_leatrix=a.no_leatrix, titles=a.titles, wowsims=a.wowsims, training=a.training, foreverdb=a.foreverdb, questxp=a.questxp, npc_names=a.npc_names, npc_names_apply=a.npc_names_apply), ensure_ascii=False, indent=1))
        elif a.cmd == "validate":
            vok, vmsgs, rep_ = check_validation()
            print("\n".join(vmsgs))
            print(json.dumps(rep_, ensure_ascii=False, indent=1))
            return 0 if vok else 1
        elif a.cmd == "overrides":
            r = cmd_overrides()
            print(json.dumps(r, ensure_ascii=False, indent=1))
            return 0 if r["ok"] else 1
        elif a.cmd == "npc-names-verify":
            r = CW.verify(DB_PATH)
            print(json.dumps(r, ensure_ascii=False, indent=1))
            return 2 if "error" in r else 0
        elif a.cmd == "check":
            ok, msgs = cmd_check()
            print("\n".join(msgs))
            return 0 if ok else 1
        else:
            print(json.dumps(cmd_stats(), ensure_ascii=False, indent=1))
    except (BuildError, W.WagoError, CW.WdbError) as ex:
        print(f"오류: {ex}", file=sys.stderr)
        return 2
    except json.JSONDecodeError as ex:
        print(f"오류: JSON 을 읽지 못함: {ex}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
