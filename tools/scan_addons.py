#!/usr/bin/env python3
"""Read-only scanner for the local WoW Forever install.

Usage:  python -X utf8 tools/scan_addons.py
Writes: data/addons.json, docs/generated/inventory.md

Never writes outside this repo. Never copies addon files. Never emits account IDs,
character names, chat history or SavedVariables *values* (structure/key names only).
"""
import json, os, re, sys, datetime, hashlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "wowf_ask"))
import wask.wask_paths as wask_paths  # 게임 폴더 기본값과 환경 변수 WOWF_GAME_ROOT 를 한 곳에서 계산한다(docs/36c 5.3)

GAME = Path(wask_paths.resolve_game_root())
LAUNCHER_ROOT = GAME.parent
CF_INSTANCES = Path(os.environ.get("APPDATA", "")) / "CurseForge" / "agent" / "GameInstances" / "AddonGameInstance.json"
ADDONS = GAME / "Interface" / "AddOns"
REPO = Path(__file__).resolve().parent.parent


def read(p):
    return Path(p).read_text(encoding="utf-8-sig", errors="replace")


def dir_stats(p):
    n = b = 0
    for dp, _, fs in os.walk(p):
        for f in fs:
            n += 1
            b += os.path.getsize(os.path.join(dp, f))
    return n, b


def parse_toc(folder):
    toc = folder / f"{folder.name}.toc"
    if not toc.exists():
        tocs = sorted(folder.glob("*.toc"))
        if not tocs:
            return None
        toc = tocs[0]
    meta, files = {}, []
    for line in read(toc).splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("##"):
            k, _, v = line[2:].partition(":")
            meta[k.strip()] = v.strip()
        elif not line.startswith("#"):
            files.append(line.replace("\\", "/"))
    missing = [f for f in files if not (folder / f).exists()]
    on_disk = {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()}
    return {
        "toc": toc.name, "meta": meta, "files": files,
        "missing_files": missing,
        "unlisted_lua_xml": sorted(f for f in on_disk
                                   if f.lower().endswith((".lua", ".xml")) and f not in files and "/" not in f),
    }


def parse_features(folder):
    p = folder / "FeatureDirectory500.lua"
    if not p.exists():
        return {"categories": [], "features": []}
    s = read(p)
    cats = re.findall(r"\{id='(\w+)',title='([^']*)',description='([^']*)'\}", s)
    feats = re.findall(r"Define\('([^']+)','(\w+)','([^']*)'", s)
    return {"categories": [dict(id=a, title=b, description=c) for a, b, c in cats],
            "features": [dict(id=a, category=b, title=c) for a, b, c in feats]}


def parse_slash(folder):
    out = {}
    for p in folder.glob("*.lua"):
        for m in re.finditer(r"SLASH_(\w+?)\d*\s*=\s*['\"]([^'\"]+)['\"]", read(p)):
            out.setdefault(m.group(1), set()).add(m.group(2))
    return {k: sorted(v) for k, v in sorted(out.items())}


def curseforge():
    if not CF_INSTANCES.exists():
        return {"found": False}
    inst = json.loads(read(CF_INSTANCES))
    for g in inst:
        if Path(g["installPath"]).resolve() == GAME.resolve():
            res = {"found": True, "instance_name": g["name"], "instance_guid": g["guid"],
                   "game_version": g.get("gameVersion"), "install_date": g.get("installDate"),
                   "auto_install_updates": g.get("preferenceAutoInstallUpdates"),
                   "curseclient_marker_matches": None, "addons": []}
            marker = GAME / ".curseclient"
            if marker.exists():
                res["curseclient_marker_matches"] = read(marker).strip() == g["guid"]
            for a in g["installedAddons"]:
                f = a.get("installedFile") or {}
                res["addons"].append({
                    "name": a["name"], "project_id": a["addonID"], "url": a.get("webSiteURL"),
                    "file_id": f.get("id"), "file_name": f.get("fileName"), "file_date": f.get("fileDate"),
                    "file_length": f.get("fileLength"), "game_version": f.get("gameVersion"),
                    "is_compatible_with_client_flag": f.get("isCompatibleWithClient"),
                    "dependencies": f.get("dependencies"), "date_installed": a.get("dateInstalled"),
                    "is_modified": a.get("isModified"), "latest_file": a.get("latestFile"),
                    "inclusion_pattern": (a.get("categorySection") or {}).get("initialInclusionPattern"),
                    "modules": [m["foldername"] for m in f.get("modules", [])],
                })
            return res
    return {"found": False}


def wtf_structure():
    wtf = GAME / "WTF"
    out = {"config_wtf_keys": 0, "accounts": []}
    cfg = wtf / "Config.wtf"
    if cfg.exists():
        out["config_wtf_keys"] = len(re.findall(r"^SET ", read(cfg), re.M))
    for acc in sorted((wtf / "Account").iterdir()) if (wtf / "Account").exists() else []:
        if not acc.is_dir():
            continue
        if acc.name == "SavedVariables":
            continue
        info = {"account_sv_files": sorted(p.name for p in (acc / "SavedVariables").glob("*.lua")) if (acc / "SavedVariables").exists() else [],
                "realms": []}
        for realm in sorted(p for p in acc.iterdir() if p.is_dir() and p.name != "SavedVariables"):
            chars = []
            for ch in sorted(p for p in realm.iterdir() if p.is_dir()):
                addons_txt = ch / "AddOns.txt"
                explicit = {}
                if addons_txt.exists():
                    for line in read(addons_txt).splitlines():
                        k, _, v = line.partition(":")
                        if v.strip():
                            explicit[k.strip()] = v.strip()
                sv = sorted(p.name for p in (ch / "SavedVariables").glob("*.lua")) if (ch / "SavedVariables").exists() else []
                chars.append({"label": hashlib.sha1(ch.name.encode()).hexdigest()[:6],
                              "addons_txt_entries": len(explicit),
                              "addons_txt_godjohnson_enabled": sum(1 for k, v in explicit.items() if k.startswith("GodJohnson") and v == "enabled"),
                              "has_godjohnson_sv": any(f.startswith("GodJohnson") and f.endswith(".lua") for f in sv),
                              "sv_files": [f for f in sv if not f.endswith(".bak")]})
            info["realms"].append({"folder": realm.name, "characters": chars})
        out["accounts"].append(info)
    return out


def main():
    snap = {"snapshot": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
            "paths": {"game": str(GAME), "addons": str(ADDONS)}}
    flavor = GAME / ".flavor.info"
    snap["flavor"] = read(flavor).split()[-1] if flavor.exists() else None
    bi = LAUNCHER_ROOT / ".build.info"
    if bi.exists():
        lines = read(bi).splitlines()
        hdr = [h.split("!")[0] for h in lines[0].split("|")]
        row = dict(zip(hdr, lines[1].split("|")))
        snap["build_info"] = {k: row.get(k) for k in ("Branch", "Version", "Product", "Tags")}
    snap["curseforge"] = curseforge()
    cf_folders = {m: a for a in snap["curseforge"].get("addons", []) for m in a["modules"]}

    addons = []
    for d in sorted(p for p in ADDONS.iterdir() if p.is_dir()):
        t = parse_toc(d)
        n, b = dir_stats(d)
        rec = {"folder": d.name, "files": n, "bytes": b,
               "curseforge_project": cf_folders.get(d.name, {}).get("project_id"), "toc": t}
        addons.append(rec)
    snap["addons"] = addons
    gb = ADDONS / "GodJohnsonGoldBorder"
    if gb.exists():
        snap["godjohnson"] = {"features": parse_features(gb), "slash_commands": parse_slash(gb),
                              "media_dirs": {p.name: dir_stats(p) for p in sorted((gb / "Media").iterdir()) if p.is_dir()}}
    snap["wtf"] = wtf_structure()
    snap["error_logs"] = sorted(p.name for p in (GAME / "Errors").glob("*.txt")) if (GAME / "Errors").exists() else []

    (REPO / "data").mkdir(exist_ok=True)
    (REPO / "data" / "addons.json").write_text(json.dumps(snap, ensure_ascii=False, indent=1), encoding="utf-8")
    write_inventory(snap)
    print(f"addons={len(addons)} cf_managed={sum(1 for a in addons if a['curseforge_project'])} "
          f"missing_toc_files={sum(len(a['toc']['missing_files']) for a in addons if a['toc'])}")


def mb(b):
    return f"{b/1048576:.1f} MB"


def write_inventory(s):
    L = []
    L.append("# 애드온 인벤토리 (자동 생성 — 수정 금지)\n")
    L.append(f"- 스냅샷: `{s['snapshot']}`  \n- 생성: `python -X utf8 tools/scan_addons.py`  \n- 클라이언트 flavor: `{s['flavor']}` / .build.info: `{s.get('build_info')}`\n")
    cf = s["curseforge"]
    L.append("## CurseForge 매핑\n")
    if cf.get("found"):
        L.append(f"- 인스턴스: **{cf['instance_name']}** (`{cf['instance_guid']}`), 게임버전 `{cf['game_version']}`, 자동업데이트 `{cf['auto_install_updates']}`, `.curseclient` 일치: `{cf['curseclient_marker_matches']}`")
        for a in cf["addons"]:
            L.append(f"- 프로젝트 **{a['name']}** #{a['project_id']} — {a['url']}  \n  파일 `{a['file_name']}` (id {a['file_id']}, {a['file_date']}, {mb(a['file_length'] or 0)}), 설치 {a['date_installed']}, modified={a['is_modified']}, compatible플래그={a['is_compatible_with_client_flag']}, deps={a['dependencies']}, 모듈 {len(a['modules'])}개")
    else:
        L.append("- CurseForge 인스턴스를 찾지 못함")
    L.append("\n## 폴더별 (TOC 기준)\n")
    L.append("| 폴더 | 버전 | 파일수 | 크기 | LoD | 의존 | SavedVariables | 기본상태 | CF | TOC 누락 |")
    L.append("|---|---|---:|---:|:-:|---|---|---|:-:|---:|")
    for a in s["addons"]:
        t = a["toc"] or {"meta": {}, "missing_files": []}
        m = t["meta"]
        sv = ", ".join(x for x in (m.get("SavedVariables"), m.get("SavedVariablesPerCharacter") and "(char) " + m["SavedVariablesPerCharacter"]) if x) or "-"
        L.append(f"| {a['folder']} | {m.get('Version','-')} | {a['files']} | {mb(a['bytes'])} | {m.get('LoadOnDemand','-')} | {m.get('Dependencies','-')} | {sv} | {m.get('DefaultState','-')} | {a['curseforge_project'] or '-'} | {len(t['missing_files'])} |")
    gj = s.get("godjohnson")
    if gj:
        L.append("\n## 갓존슨 기능 디렉터리 (FeatureDirectory500.lua)\n")
        by = {}
        for f in gj["features"]["features"]:
            by.setdefault(f["category"], []).append(f["title"])
        for c in gj["features"]["categories"]:
            L.append(f"### {c['title']} (`{c['id']}`)\n{c['description']}\n")
            for t in by.get(c["id"], []):
                L.append(f"- {t}")
            L.append("")
        L.append("## 슬래시 명령\n")
        for k, v in gj["slash_commands"].items():
            L.append(f"- `{k}`: {' '.join(v)}")
        L.append("\n## Media 하위 폴더 (파일수, 크기)\n")
        for k, (n, b) in sorted(gj["media_dirs"].items(), key=lambda kv: -kv[1][1]):
            L.append(f"- {k}: {n} files, {mb(b)}")
    w = s["wtf"]
    L.append("\n## WTF 구조 (값·계정ID·캐릭터명 제외)\n")
    L.append(f"- Config.wtf CVar 수: {w['config_wtf_keys']}")
    for acc in w["accounts"]:
        L.append(f"- 계정 SavedVariables: {', '.join(acc['account_sv_files'])}")
        for r in acc["realms"]:
            L.append(f"- 서버폴더 `{r['folder']}`: 캐릭터 {len(r['characters'])}명")
            for c in r["characters"]:
                L.append(f"  - 캐릭터 {c['label']}: AddOns.txt 명시 {c['addons_txt_entries']}건 / GodJohnson enabled 명시 {c['addons_txt_godjohnson_enabled']}건 / GodJohnson SV 파일 {'있음' if c['has_godjohnson_sv'] else '없음'}")
    out = REPO / "docs" / "generated"
    out.mkdir(parents=True, exist_ok=True)
    (out / "inventory.md").write_text("\n".join(L) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
