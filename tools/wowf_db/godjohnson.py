"""갓존슨 통합 애드온 설치본 읽기(교차 검증 전용, 로컬 전용). 표준 라이브러리만 쓴다. docs/26.

- 읽기 전용. Lua 를 실행하지 않고, 한 줄 한 행 리터럴(`[id]={["key"]=값,...}`)에서 필요한 숫자 키만 정규식으로 읽는다.
- 파일 내용을 repo 나 data/ 에 저장하지 않는다. 결과는 메모리에서 검증(validate.py)에만 쓴다.
- 라이선스 분류(docs/26 2.4): `ItemCatalogData315` 는 A(wago DB2 71037 변환본, Blizzard 게임 데이터) → 비교 값 기록 가능.
  `CookingDirections205` 는 D(갓존슨 작성 안내 + 좌표) → 비교 결과만 남기고 갓존슨 값은 DB 에 넣지 않는다.
- 설치본이 없으면 None(검증은 건너뜀, 실패 아님).
"""
from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path

DEFAULT_GAME_ROOT = Path(r"C:\World of Warcraft\_forever_")
BIS_DIR, PROF_DIR, MAIN_DIR = "GodJohnsonBiSData", "GodJohnsonProfessionData", "GodJohnsonGoldBorder"
ITEM_CATALOG = (BIS_DIR, "ItemCatalogData315.lua")
COOKING = (PROF_DIR, "CookingDirections205.lua")
ITEM_KEYS = {"quality": "quality", "itemLevel": "item_level", "requiredLevel": "required_level",
             "inventoryType": "inventory_type", "classID": "class_id", "subClassID": "subclass_id"}
LICENSE_CLASS = {"ItemCatalogData315.lua": "A", "CookingDirections205.lua": "D"}

_ROW_RE = re.compile(r'^\[(\d+)\]=\{(\["id"\]=.*)\},?\s*$', re.M)
_KEY_RE = re.compile(r'\["(\w+)"\]=(-?\d+)')
_COOK_RE = re.compile(r"^\s*\{(\d+),'[^']*','\w+','[^']*',(\d+),([\d.]+),([\d.]+),", re.M)
_cache: dict = {}


def find_addons(game_root: str | Path | None = None) -> Path | None:
    """인자 > WOWF_GAME_ROOT > 기본 경로. 본체 TOC 가 있는 AddOns 폴더를 돌려준다."""
    roots = (game_root,) if game_root else (os.environ.get("WOWF_GAME_ROOT"), DEFAULT_GAME_ROOT)
    for root in roots:
        if root:
            d = Path(root) / "Interface" / "AddOns"
            if (d / MAIN_DIR / f"{MAIN_DIR}.toc").is_file():
                return d
    return None


def _read(addons: Path, rel: tuple[str, str]) -> tuple[str, dict] | None:
    p = addons / rel[0] / rel[1]
    if not p.is_file():
        return None
    st = p.stat()
    key = (str(p), st.st_mtime_ns, st.st_size)
    if key not in _cache:
        b = p.read_bytes()
        _cache.clear() if len(_cache) > 8 else None
        _cache[key] = (b.decode("utf-8", "replace"), {"file": "/".join(rel), "sha256": hashlib.sha256(b).hexdigest(),
                                                      "bytes": len(b), "license_class": LICENSE_CLASS.get(rel[1])})
    return _cache[key]


def version(addons: Path) -> str | None:
    t = (addons / MAIN_DIR / f"{MAIN_DIR}.toc").read_text(encoding="utf-8", errors="replace")
    m = re.search(r"^## Version:\s*(\S+)", t, re.M)
    return m.group(1) if m else None


def item_catalog(addons: Path) -> tuple[dict[int, dict], dict] | None:
    """{item_id: {quality, item_level, required_level, inventory_type, class_id, subclass_id}}(있는 키만), 파일 정보."""
    got = _read(addons, ITEM_CATALOG)
    if got is None:
        return None
    src, info = got
    out: dict[int, dict] = {}
    for m in _ROW_RE.finditer(src):
        kv = dict(_KEY_RE.findall(m.group(2)))
        out[int(m.group(1))] = {ITEM_KEYS[k]: int(v) for k, v in kv.items() if k in ITEM_KEYS}
    info["rows"] = len(out)
    return out, info


def cooking_trainers(addons: Path) -> tuple[list[tuple[int, int, float, float]], dict] | None:
    """[(npc_id, ui_map_id, x, y)](지도 백분율). D 분류: 검증에만 쓰고 저장하지 않는다."""
    got = _read(addons, COOKING)
    if got is None:
        return None
    src, info = got
    rows = [(int(a), int(b), float(c), float(d)) for a, b, c, d in _COOK_RE.findall(src)]
    info["rows"] = len(rows)
    return rows, info
