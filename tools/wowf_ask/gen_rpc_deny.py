"""data/ask/api/deny_extra.json + catalog.json -> dev/WowfAsk/Query/RpcDeny.lua, tools/wowf_ask/wask/api_deny_ident.json
(애드온 정적 상수와 백엔드 목록, 계약 18.2 R10/R10b 대체).

애드온은 카탈로그가 없으므로 두 목록을 해시 테이블 상수로 넣는다(API_RULES.md).
- RPC_DENY: R10(GUID 반환, 이름/GUID/PlayerLocation 인자)에만 걸리는 함수 -> `guid_or_player`.
- RPC_DENY_IDENT: R10b(카탈로그 반환 구조에 이름·길드·렐름·파티장·소유자·파티원·설명·작성자·보낸 사람·플레이어·대상
  계열 필드, `api_catalog.deny_ident`) -> `identity_field`. 같은 목록을 api_deny_ident.json 으로 써서 백엔드 `is_allowed`도 쓴다.
카탈로그를 다시 빌드하면 이 스크립트도 다시 돌린다. 표준 라이브러리만 쓴다. 입력 파일은 읽기만 한다.

사용: python -X utf8 tools/wowf_ask/gen_rpc_deny.py [--src data/ask/api/deny_extra.json] [--catalog data/ask/api/catalog.json]
        [--out dev/WowfAsk/Query/RpcDeny.lua] [--ident-out tools/wowf_ask/wask/api_deny_ident.json] [--check]
  --check: 파일을 쓰지 않고 현재 출력이 입력과 같은지만 확인(다르면 종료 코드 1).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
SRC = os.path.join(REPO, "data", "ask", "api", "deny_extra.json")
CATALOG = os.path.join(REPO, "data", "ask", "api", "catalog.json")
PACKED = os.path.join(REPO, "datapack", "api")      # 저장소에 추적하는 사전(build.py pack-api). data/ask/api 가 없는 깨끗한 클론에서 읽는다
OUT = os.path.join(REPO, "dev", "WowfAsk", "Query", "RpcDeny.lua")
IDENT_OUT = os.path.join(HERE, "wask", "api_deny_ident.json")
FORMAT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)?$")


def load_names(path: str) -> list[str]:
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, list):
        raise SystemExit(f"{path}: 배열이 아님")
    names = []
    for n in data:
        if not isinstance(n, str) or not FORMAT_RE.match(n):
            raise SystemExit(f"{path}: 잘못된 이름 {n!r}")
        names.append(n)
    return sorted(set(names))


def load_ident(catalog_path: str) -> list[str]:
    sys.path.insert(0, HERE)
    import wask.api_catalog as api_catalog
    with open(catalog_path, encoding="utf-8") as f:
        cat = json.load(f)
    return api_catalog.deny_ident(cat)


def render(names: list[str], src_rel: str, ident: list[str] | None = None) -> str:
    ident = ident or []
    lines = [
        "-- WowfAsk RpcDeny: 생성 파일. 직접 고치지 말 것.",
        f"-- 생성: python -X utf8 tools/wowf_ask/gen_rpc_deny.py (입력 {src_rel} {len(names)}개, 카탈로그 반환 필드 {len(ident)}개)",
        "-- 계약 18.2 R10 대체: 카탈로그 없이 이 이름(full)들은 guid_or_player 로 거부한다(API_RULES.md).",
        "WowfAsk = WowfAsk or {}",
        "WowfAsk.RPC_DENY = {",
    ]
    lines += [f'  ["{n}"] = true,' for n in names]
    lines.append("}")
    lines.append("-- R10b: 반환 필드가 식별 계통(이름·길드·렐름·파티장·소유자·파티원·설명 등)인 함수 -> identity_field")
    lines.append("WowfAsk.RPC_DENY_IDENT = {")
    lines += [f'  ["{n}"] = true,' for n in ident]
    lines.append("}")
    return "\n".join(lines) + "\n"


def render_ident_json(ident: list[str]) -> str:
    return json.dumps(ident, ensure_ascii=False, indent=0) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=SRC)
    ap.add_argument("--catalog", default=CATALOG)
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--ident-out", default=IDENT_OUT)
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    for attr, default in (("src", SRC), ("catalog", CATALOG)):
        if getattr(a, attr) == default and not os.path.exists(default):
            packed = os.path.join(PACKED, os.path.basename(default))
            print(f"data/ask/api 에 {os.path.basename(default)} 이 없어 추적본 datapack/api/{os.path.basename(default)} 를 읽는다")
            setattr(a, attr, packed)
    names = load_names(a.src)
    ident = load_ident(a.catalog)
    try:
        rel = os.path.relpath(a.src, REPO).replace("\\", "/")
        if rel.startswith("..") or rel.startswith("datapack/"):
            raise ValueError
    except ValueError:
        rel = "data/ask/api/" + os.path.basename(a.src)   # 다른 체크아웃의 data 를 읽어도 머리글은 같게
    outs = [(a.out, render(names, rel, ident)), (a.ident_out, render_ident_json(ident))]
    if a.check:
        bad = [p for p, text in outs if (open(p, encoding="utf-8").read() if os.path.exists(p) else "") != text]
        if bad:
            print(f"다름: {', '.join(bad)} 를 다시 생성해야 함 (R10 {len(names)}개, R10b {len(ident)}개)")
            sys.exit(1)
        print(f"같음: R10 {len(names)}개, R10b {len(ident)}개")
        return
    for p, text in outs:
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        os.replace(tmp, p)
    print(f"{a.out}: R10 {len(names)}개, R10b {len(ident)}개 / {a.ident_out}")


if __name__ == "__main__":
    main()
