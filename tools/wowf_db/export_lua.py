"""정적 데이터 → Lua 데이터 패키지 내보내기와 측정 (docs/25-addon-data-pack.md).

산출물은 data/addon_pack/(gitignore)에만 만든다. 게임 AddOns 에는 연결하지 않고, 애드온은 데이터 패키지를 읽지 않는다(docs/11 19.4).

    python -X utf8 tools/wowf_db/export_lua.py pack    [--db PATH] [--out data/addon_pack] [--pack zones]
    python -X utf8 tools/wowf_db/export_lua.py measure [--db PATH] [--out data/addon_pack] [--runs 5]

- 입력은 로컬 SQLite(`data/db/local.sqlite`)뿐이고 읽기 전용(`mode=ro`)으로 연다. 네트워크를 쓰지 않는다.
- 출력은 `--out`(기본 `data/addon_pack/`, gitignore) 아래에만 쓴다. `dev/`와 게임 폴더에는 쓰지 않는다.
- `pack`: 데이터 패키지(LoD 애드온 폴더)를 만든다. 지금은 프로토타입 1종 `zones`(OpenMap 지역 레벨대)만 있다.
- `measure`: 데이터 집합마다 후보 필드로 전체를 Lua로 내보내 크기를 재고, lupa(Lua 5.1)가 있으면 WoW 와 같은
  꼴(`loadstring(src)(addonName, T)`)로 컴파일/실행 시간과 메모리 증가를 잰다. 결과는 `<out>/_measure/report.json`.
- Lua 값 직렬화와 청크 상한은 `build.py`의 것을 그대로 쓴다(수정하지 않고 import).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sqlite3
import statistics
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import build as B  # noqa: E402  (lua_val, lua_row, lua_str, MAX_CONSTANTS_PER_FILE, INTERFACE 재사용)

DEFAULT_DB = REPO_ROOT / "data" / "db" / "local.sqlite"
DEFAULT_OUT = REPO_ROOT / "data" / "addon_pack"
LOCK_PATH = HERE / "SOURCES.lock.json"
PACK_SCHEMA = 1            # 데이터 패키지 형식 버전(필드 순서·로더 규약이 바뀌면 올린다)
GLOBAL = "WowfAskData"     # 기존 코어 패키지와 같은 전역 표에 합친다(docs/14 5절)


class ExportError(RuntimeError):
    pass


# ---------------------------------------------------------------- 직렬화

def lua_value(v) -> str:
    """build.lua_val 에 목록(JSON 배열)과 중첩 목록을 더한다."""
    if isinstance(v, (list, tuple)):
        return "{" + ",".join(lua_value(x) for x in v) + "}"
    if isinstance(v, dict):
        return "{" + ",".join(f"{lua_key(k)}={lua_value(x)}" for k, x in v.items()) + "}"
    return B.lua_val(v)


def lua_row(vals: list) -> str:
    vals = list(vals)
    while vals and vals[-1] is None:     # build.lua_row 와 같은 규칙: 뒤쪽 nil 생략
        vals.pop()
    return "{" + ",".join(lua_value(v) for v in vals) + "}"


def lua_key(k) -> str:
    return f"[{k}]" if isinstance(k, int) else f"[{B.lua_str(str(k))}]"


def _consts(key, vals) -> set:
    out = {key}
    stack = list(vals)
    while stack:
        v = stack.pop()
        if isinstance(v, (list, tuple)):
            stack.extend(v)
        elif isinstance(v, dict):
            stack.extend(v.keys())
            stack.extend(v.values())
        elif v is not None:
            out.add(v)
    return out


def chunk_rows(key: str, rows: list[tuple], header: str) -> list[tuple[str, str]]:
    """[(파일 이름, 내용)]. 파일 하나 = Lua 청크 하나. 고유 상수 수 상한(build.MAX_CONSTANTS_PER_FILE)으로 나눈다."""
    files, part, consts, body = [], 1, set(), []

    def flush():
        nonlocal part, consts, body
        if body:
            txt = header + "local _, T = ...\n" + f"T.{key}{part} = {{\n" + ",\n".join(body) + "\n}\n"
            files.append((f"Data_{key}{part}.lua", txt))
            part += 1
        consts, body = set(), []

    for k, vals in rows:
        new = _consts(k, vals)
        if body and len(consts) + len(new - consts) > B.MAX_CONSTANTS_PER_FILE:
            flush()
        consts |= new
        body.append(f"{lua_key(k)}={lua_row(vals)}")
    flush()
    return files


# ---------------------------------------------------------------- 데이터 집합 명세

@dataclass(frozen=True)
class Spec:
    name: str            # 측정 표의 이름
    key: str             # 전역 표 아래 키(Lua 식별자, 소문자)
    sql: str             # 첫 열 = 키, 나머지 = 필드(순서 고정)
    license: str         # 원천과 라이선스 요약(데이터 파일 머리말과 측정 표)
    json_cols: tuple = ()        # JSON 배열 문자열 → Lua 목록으로 풀 열 번호(0 = 첫 필드)
    group: bool = False          # 같은 키의 여러 행을 하나의 평탄 목록으로 합친다(좌표 등)
    requires: tuple = ()         # 이 표/열이 없으면 건너뛴다 ("table" 또는 "table.col")
    note: str = ""


QDB = "QuestieDB(GPLv3 의도, 과거 기여분 불균일)"
WAGO = "Blizzard 게임 데이터(wago.tools DB2), 오픈소스 라이선스 없음"
OPENMAP = "OpenMap(MIT)"

# 측정 후보: docs/25 2절 분류표와 같은 순서. 필드는 "애드온이 로컬에서 답할 때 필요한 최소"로 잡았다.
MEASURE_SPECS: list[Spec] = [
    Spec("quests_link", "ql", "SELECT id, pre_quest_single, pre_quest_group, next_quest, race_mask, class_mask, "
         "ui_map_id, source_item_id, reward_items FROM quests", QDB, json_cols=(0, 1, 7),
         note="선행/후속, 진영·직업 마스크, 지역 지도, 보상 아이템"),
    Spec("quest_objectives_ko", "qo", "SELECT id, objectives_ko FROM quests WHERE objectives_ko IS NOT NULL "
         "AND objectives_ko <> ''", QDB, note="한국어 목표 문장"),
    Spec("npcs_ext", "nx", "SELECT id, subname_ko, rank, friendly_to, npc_flags FROM npcs "
         "WHERE subname_ko IS NOT NULL OR rank IS NOT NULL OR friendly_to IS NOT NULL OR npc_flags IS NOT NULL",
         QDB, note="부제, 등급, 우호 진영, 시설 플래그"),
    Spec("npc_spawns_all", "ns", "SELECT id, ui_map_id, x, y FROM locations WHERE kind='npc' AND role='spawn' "
         "AND ui_map_id IS NOT NULL ORDER BY id, rowid", QDB, group=True,
         note="NPC 전체 출현 좌표(코어 n 은 대표 1점)"),
    Spec("object_spawns_all", "os", "SELECT id, ui_map_id, x, y FROM locations WHERE kind='object' AND role='spawn' "
         "AND ui_map_id IS NOT NULL ORDER BY id, rowid", QDB, group=True, note="오브젝트 전체 좌표"),
    Spec("items_source", "is", "SELECT id, item_level, required_level, class_id, subclass_id, npc_drops, "
         "object_drops, vendors, quest_rewards, start_quest FROM items WHERE npc_drops IS NOT NULL OR vendors IS NOT "
         "NULL OR quest_rewards IS NOT NULL OR object_drops IS NOT NULL", QDB + " + " + WAGO, json_cols=(4, 5, 6, 7),
         note="획득처(드롭 NPC/오브젝트, 상인, 보상 퀘스트)"),
    Spec("item_text_ko", "it", "SELECT id, effect_ko, description_ko FROM items WHERE effect_ko IS NOT NULL "
         "OR description_ko IS NOT NULL", WAGO, requires=("items.effect_ko",), note="사용 효과·설명 문장"),
    Spec("spells_all", "sa", "SELECT id, name_ko, rank_ko, icon_file_id FROM spells", WAGO, requires=("spells",),
         note="주문 30k 이름/랭크/아이콘(코어 s 는 기술·특성 3.5k)"),
    Spec("spell_desc_ko", "sd", "SELECT id, description_ko FROM spells WHERE description_ko IS NOT NULL",
         WAGO, requires=("spells",), note="주문 설명(변수 미해석)"),
    Spec("abilities", "ab", "SELECT spell_id, learn_level, skill_line, class_mask, race_mask, supersedes_spell, "
         "is_talent FROM abilities", WAGO, requires=("abilities",), note="직업·종족 기술 습득 레벨"),
    Spec("recipes", "rc", "SELECT spell_id, skill_line, product_item_id, product_count, trivial_low, trivial_high, "
         "learn_skill_rank, reagents, taught_by_items FROM recipes", WAGO, json_cols=(6, 7), requires=("recipes",),
         note="제작법 재료·결과·숙련"),
    Spec("enchants", "en", "SELECT id, name_ko, required_skill_rank, source_spells FROM enchants", WAGO,
         json_cols=(2,), requires=("enchants",)),
    Spec("talents", "tn", "SELECT node_id, tree_id, row, col, max_rank, required_points, name_ko FROM talent_nodes",
         WAGO, requires=("talent_nodes",), note="특성 노드(간선·트리 표는 별도, 작음)"),
    Spec("achievements", "ac", "SELECT id, title_ko, description_ko, reward_ko, points FROM achievements",
         WAGO, requires=("achievements",)),
    Spec("factions", "fa", "SELECT id, name_ko, parent_id, side FROM factions", WAGO, requires=("factions",)),
    Spec("races_classes", "rk", "SELECT id, token, name_ko, race_mask, faction FROM races", WAGO,
         requires=("races",)),
    Spec("dungeons", "dg", "SELECT id, name_ko, map_id, max_players, encounters FROM dungeons", WAGO,
         json_cols=(3,), requires=("dungeons",)),
    Spec("dungeon_entrances", "de", "SELECT id, dungeon_id, level_min, level_max, ui_map_id, x, y FROM "
         "dungeon_entrances WHERE source LIKE 'openmap@%'", OPENMAP + " + " + WAGO, requires=("dungeon_entrances",)),
    Spec("zone_levels", "zl", "SELECT ui_map_id, level_min, level_max FROM zone_levels WHERE source LIKE 'openmap@%' "
         "ORDER BY ui_map_id", OPENMAP, requires=("zone_levels",)),
    Spec("areas", "ar", "SELECT id, name_ko, parent_id, faction_group_mask FROM areas WHERE kind='area'", WAGO,
         requires=("areas",), note="지역 이름·상위·진영(uiMap 이름은 C_Map 로 대체 가능)"),
    Spec("names_index_ko", "nk", "SELECT name_ko, kind, id FROM names_ko WHERE name_ko IS NOT NULL "
         "ORDER BY name_ko, kind, id", QDB + " + " + WAGO, group=True,
         note="한국어 이름 → [kind, id, ...] 역색인(애드온이 이름으로 찾을 때)"),
]

# 측정만 하고 배포 후보에서 빼는 것(라이선스): Leatrix 지점. 수치만 비교용으로 잰다.
EXCLUDED_SPECS: list[Spec] = [
    Spec("map_pois_leatrix", "lp", "SELECT id, ui_map_id, kind, x, y, level_min, level_max FROM map_pois",
         "Leatrix Maps(All Rights Reserved) - 배포 금지", requires=("map_pois",)),
]


@dataclass
class Pack:
    name: str                  # 애드온 폴더 이름
    title: str
    specs: list[Spec]
    license_files: dict[str, Path] = field(default_factory=dict)
    notes: str = ""


PACKS: dict[str, Pack] = {
    # 프로토타입: 가장 작고 라이선스가 단일(MIT)한 집합. 이름은 C_Map.GetMapInfo(uiMapId).name 으로 얻으므로 넣지 않는다.
    "zones": Pack("WowfAskDataZones", "WowfAskData 지역 레벨대",
                  [next(s for s in MEASURE_SPECS if s.name == "zone_levels")],
                  {"OpenMap-MIT.txt": HERE / "licenses" / "OpenMap-MIT.txt"},
                  notes="자료: OpenMap Data/Forever/Levels.lua (MIT)"),
}


# ---------------------------------------------------------------- 읽기

def open_ro(db_path: Path) -> sqlite3.Connection:
    p = Path(db_path).resolve()
    if not p.is_file():
        raise ExportError(f"DB 파일이 없습니다: {p}")
    con = sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True)
    con.execute("PRAGMA query_only = 1")
    return con


def _available(con, spec: Spec) -> bool:
    for req in spec.requires:
        t, _, c = req.partition(".")
        if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (t,)).fetchone():
            return False
        if c and not any(r[1] == c for r in con.execute(f"PRAGMA table_info({t})")):
            return False
    return True


def _decode(v):
    if isinstance(v, str) and v[:1] == "[":
        try:
            return json.loads(v)
        except ValueError:
            return v
    return v


def fetch_rows(con, spec: Spec) -> list[tuple]:
    rows: list[tuple] = []
    cur = con.execute(spec.sql)
    if spec.group:
        last, acc = object(), []
        for r in cur:
            if r[0] != last:
                if acc:
                    rows.append((last, acc))
                last, acc = r[0], []
            acc.extend(r[1:])
        if acc:
            rows.append((last, acc))
        return rows
    for r in cur:
        vals = [(_decode(v) if i in spec.json_cols else v) for i, v in enumerate(r[1:])]
        rows.append((r[0], vals))
    return rows


def db_meta(con) -> dict:
    try:
        return dict(con.execute("SELECT key, value FROM meta"))
    except sqlite3.Error:
        return {}


# ---------------------------------------------------------------- 버전(build_id)

def rows_digest(rows: list[tuple]) -> str:
    h = hashlib.sha256()
    for k, vals in rows:
        h.update(f"{lua_key(k)}={lua_row(vals)}\n".encode("utf-8"))
    return h.hexdigest()


def build_id(digests: dict[str, str], lock_path: Path = LOCK_PATH) -> str:
    """내용에서만 나오는 ID: 잠금 파일 + 패키지 형식 + 데이터 집합별 내용 해시. 시각을 넣지 않아 같은 입력이면 같다."""
    h = hashlib.sha256()
    lock = Path(lock_path)
    h.update(hashlib.sha256(lock.read_bytes()).hexdigest().encode() if lock.is_file() else b"no-lock")
    h.update(f"schema={PACK_SCHEMA}".encode())
    for name in sorted(digests):
        h.update(f"{name}={digests[name]}".encode())
    return h.hexdigest()[:12]


# ---------------------------------------------------------------- 패키지 쓰기

def _safe_out(out: Path) -> Path:
    out = Path(out).resolve()
    dev = (REPO_ROOT / "dev").resolve()
    if out == dev or dev in out.parents:
        raise ExportError(f"dev/ 아래에는 쓰지 않습니다: {out}")
    if "World of Warcraft" in out.as_posix():
        raise ExportError(f"게임 폴더에는 쓰지 않습니다: {out}")
    return out


def _header(spec_licenses: list[str], bid: str, meta: dict) -> str:
    lines = ["-- 생성 파일(직접 수정 금지): tools/wowf_db/export_lua.py (docs/25-addon-data-pack.md)",
             f"-- build_id {bid}, schema {PACK_SCHEMA}, 클라이언트 빌드 {meta.get('wago_build') or meta.get('build') or '?'}"]
    lines += [f"-- 출처: {s}" for s in dict.fromkeys(spec_licenses)]
    return "\n".join(lines) + "\n"


LOADER = """-- WowfAskData 확장 패키지 로더(생성). 데이터 파일이 채운 애드온 표 T 의 조각을 전역 WowfAskData 에 합친다.
-- 규약: 데이터 파일은 `T.<키><번호> = { ... }` 리터럴 하나뿐이다. 코어 패키지(WowfAskData)와 같은 전역을 쓴다.
local addonName, T = ...
local D = WowfAskData or { parts = {} }
WowfAskData = D
D.packs = D.packs or {}
for name, part in pairs(T) do
  local key = type(part) == "table" and string.match(name, "^(%l+)%d+$")
  if key and key ~= "meta" then
    local dst = D[key] or {}
    D[key] = dst
    for id, row in pairs(part) do dst[id] = row end
    T[name] = nil
  end
end
if T.meta then D.packs[addonName] = T.meta end
"""


def write_pack(con, pack: Pack, out_dir: Path, meta: dict) -> dict:
    out_dir = _safe_out(out_dir)
    rows = {s.key: fetch_rows(con, s) for s in pack.specs if _available(con, s)}
    digests = {k: rows_digest(v) for k, v in rows.items()}
    bid = build_id(digests)
    header = _header([s.license for s in pack.specs], bid, meta)
    files: list[tuple[str, str]] = []
    for key, r in rows.items():
        files += chunk_rows(key, r, header)
    pmeta = {"pack": pack.name, "build_id": bid, "schema": PACK_SCHEMA,
             "client_build": meta.get("wago_build") or meta.get("build"),
             "keys": ",".join(sorted(rows)), "rows": sum(len(v) for v in rows.values())}
    meta_txt = header + "local _, T = ...\nT.meta = {" + ",".join(
        f"{k}={B.lua_val(v)}" for k, v in pmeta.items() if v is not None) + "}\n"
    files = [("Data_meta.lua", meta_txt)] + files
    d = out_dir / pack.name
    if d.exists():
        shutil.rmtree(d)                 # out_dir 아래의 이 패키지 폴더만(생성물)
    (d / "Licenses").mkdir(parents=True)
    for fname, txt in files:
        (d / fname).write_text(txt, encoding="utf-8", newline="\n")
    (d / "Data.lua").write_text(LOADER, encoding="utf-8", newline="\n")
    toc = [f"## Interface: {B.INTERFACE}", f"## Title: {pack.title}", f"## Notes: {pack.notes}. Licenses/ 참고",
           "## Author: wow-f (생성기 tools/wowf_db/export_lua.py)", f"## Version: {bid}",
           f"## X-WowfAsk-BuildId: {bid}", f"## X-WowfAsk-Schema: {PACK_SCHEMA}", "## LoadOnDemand: 1", ""]
    (d / f"{pack.name}.toc").write_text("\n".join(toc + [f for f, _ in files] + ["Data.lua", ""]),
                                       encoding="utf-8", newline="\n")
    for fname, src in pack.license_files.items():
        shutil.copyfile(src, d / "Licenses" / fname)
    size = sum(f.stat().st_size for f in d.rglob("*") if f.is_file())
    return {"pack": pack.name, "dir": str(d), "build_id": bid, "files": [f for f, _ in files] + ["Data.lua"],
            "rows": {k: len(v) for k, v in rows.items()}, "bytes": size, "digests": digests}


# ---------------------------------------------------------------- 측정

def lua_loader():
    """lupa(Lua 5.1)가 있으면 (src, name) → (compile_s, exec_s, mem_kb) 함수. 없으면 None."""
    try:
        import lupa.lua51 as lua51  # type: ignore
    except ImportError:
        return None
    lua = lua51.LuaRuntime(unpack_returned_tuples=True)
    fn = lua.eval("""function(src, name)
      collectgarbage('collect'); collectgarbage('collect')
      local m0 = collectgarbage('count')
      local t0 = os.clock()
      local f, err = loadstring(src, name)
      if not f then error(err) end
      local t1 = os.clock()
      local T = {}
      f(name, T)
      local t2 = os.clock()
      collectgarbage('collect'); collectgarbage('collect')
      local m1 = collectgarbage('count')
      local n = 0
      for _, part in pairs(T) do if type(part) == 'table' then for _ in pairs(part) do n = n + 1 end end end
      T = nil
      return t1 - t0, t2 - t1, m1 - m0, n
    end""")
    return fn


def measure_files(files: list[tuple[str, str]], fn, runs: int) -> dict:
    out = {"bytes": sum(len(t.encode("utf-8")) for _, t in files), "files": len(files)}
    if fn is None:
        return out
    comp, exe, mem = [], [], []
    loaded = 0
    for _ in range(runs):
        c = e = m = 0.0
        loaded = 0
        for name, txt in files:
            ci, ei, mi, n = fn(txt, name)
            c, e, m, loaded = c + ci, e + ei, m + mi, loaded + n
        comp.append(c)
        exe.append(e)
        mem.append(m)
    out.update({"compile_ms": round(statistics.median(comp) * 1000, 1),
                "exec_ms": round(statistics.median(exe) * 1000, 1),
                "load_ms": round(statistics.median([a + b for a, b in zip(comp, exe)]) * 1000, 1),
                "mem_kb": round(statistics.median(mem)), "entries_loaded": loaded})
    return out


def cmd_measure(db: Path, out: Path, runs: int, log=print) -> dict:
    out = _safe_out(out)
    con = open_ro(db)
    meta = db_meta(con)
    fn = lua_loader()
    mdir = out / "_measure"
    mdir.mkdir(parents=True, exist_ok=True)
    report = {"db": str(Path(db).resolve()), "db_mtime": time.strftime("%Y-%m-%dT%H:%M:%S",
                                                                         time.localtime(Path(db).stat().st_mtime)),
              "db_generated_at": meta.get("generated_at"), "lupa": fn is not None, "runs": runs, "sets": []}
    # 1) 현재 코어 패키지(WowfAskData q/n/o/i/s)를 build.py 와 똑같이 만들어 잰다(dev/ 에는 쓰지 않는다).
    try:
        core = B.addon_chunks(B.addon_rows_db(Path(db)), {**meta, "source_sha": meta.get("source_sha", "?"),
                                                           "acquired": meta.get("acquired", "?")})
        for name, txt in core:
            (mdir / f"core_{name}").write_text(txt, encoding="utf-8", newline="\n")
        r = measure_files(core, fn, runs)
        r.update({"name": "core_current(q,n,o,i,s)", "rows": None, "license": QDB + " + " + WAGO, "excluded": False})
        report["sets"].append(r)
        log(f"core_current: {r}")
    except Exception as e:  # 코어 측정 실패는 나머지 측정을 막지 않는다
        report["core_error"] = repr(e)
    # 2) 후보 데이터 집합
    for spec, excluded in [(s, False) for s in MEASURE_SPECS] + [(s, True) for s in EXCLUDED_SPECS]:
        if not _available(con, spec):
            report["sets"].append({"name": spec.name, "skipped": "표/열 없음"})
            continue
        t0 = time.perf_counter()
        try:
            rows = fetch_rows(con, spec)
        except sqlite3.Error as e:          # 예전 DB 에 표/열이 없으면 그 집합만 건너뛴다
            report["sets"].append({"name": spec.name, "skipped": f"SQL 오류: {e}"})
            continue
        files = chunk_rows(spec.key, rows, f"-- 측정용 {spec.name}\n")
        for name, txt in files:
            (mdir / f"{spec.name}_{name}").write_text(txt, encoding="utf-8", newline="\n")
        r = measure_files(files, fn, runs)
        r.update({"name": spec.name, "rows": len(rows), "license": spec.license, "excluded": excluded,
                  "note": spec.note, "export_s": round(time.perf_counter() - t0, 2)})
        report["sets"].append(r)
        log(f"{spec.name}: {r}")
    con.close()
    (mdir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    return report


def cmd_pack(db: Path, out: Path, names: list[str], log=print) -> list[dict]:
    con = open_ro(db)
    try:
        meta = db_meta(con)
        res = []
        for n in names:
            if n not in PACKS:
                raise ExportError(f"모르는 패키지: {n} (가능: {', '.join(PACKS)})")
            r = write_pack(con, PACKS[n], out, meta)
            log(json.dumps({k: v for k, v in r.items() if k != "digests"}, ensure_ascii=False))
            res.append(r)
        return res
    finally:
        con.close()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for c in ("pack", "measure"):
        p = sub.add_parser(c)
        p.add_argument("--db", type=Path, default=DEFAULT_DB)
        p.add_argument("--out", type=Path, default=DEFAULT_OUT)
        if c == "pack":
            p.add_argument("--pack", action="append", default=None, help="패키지 이름(반복 가능, 기본 zones)")
        else:
            p.add_argument("--runs", type=int, default=5)
    a = ap.parse_args(argv)
    try:
        if a.cmd == "pack":
            cmd_pack(a.db, a.out, a.pack or ["zones"])
        else:
            cmd_measure(a.db, a.out, a.runs)
    except ExportError as e:
        print(f"오류: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
