"""data/ask/api/deny_extra.json -> dev/WowfAsk/Query/RpcDeny.lua (애드온 정적 상수, 계약 18.2 R10 대체).

애드온은 카탈로그가 없으므로 R10(GUID 반환, 이름/GUID/PlayerLocation 인자)에만 걸리는 함수 이름 목록을
해시 테이블 상수로 넣어 `guid_or_player`로 거부한다(API_RULES.md). 카탈로그를 다시 빌드하면 이 스크립트도 다시 돌린다.
표준 라이브러리만 쓴다. 입력 파일은 읽기만 한다.

사용: python -X utf8 tools/wowf_ask/gen_rpc_deny.py [--src data/ask/api/deny_extra.json] [--out dev/WowfAsk/Query/RpcDeny.lua] [--check]
  --check: 파일을 쓰지 않고 현재 Query/RpcDeny.lua 가 입력과 같은지만 확인(다르면 종료 코드 1).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(REPO, "data", "ask", "api", "deny_extra.json")
OUT = os.path.join(REPO, "dev", "WowfAsk", "Query", "RpcDeny.lua")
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


def render(names: list[str], src_rel: str) -> str:
    lines = [
        "-- WowfAsk RpcDeny: 생성 파일. 직접 고치지 말 것.",
        f"-- 생성: python -X utf8 tools/wowf_ask/gen_rpc_deny.py (입력 {src_rel}, {len(names)}개)",
        "-- 계약 18.2 R10 대체: 카탈로그 없이 이 이름(full)들은 guid_or_player 로 거부한다(API_RULES.md).",
        "WowfAsk = WowfAsk or {}",
        "WowfAsk.RPC_DENY = {",
    ]
    for n in names:
        lines.append(f'  ["{n}"] = true,')
    lines.append("}")
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=SRC)
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    names = load_names(a.src)
    try:
        rel = os.path.relpath(a.src, REPO).replace("\\", "/")
    except ValueError:
        rel = os.path.basename(a.src)
    text = render(names, rel)
    if a.check:
        cur = open(a.out, encoding="utf-8").read() if os.path.exists(a.out) else ""
        if cur != text:
            print(f"다름: {a.out} 를 다시 생성해야 함 ({len(names)}개)")
            sys.exit(1)
        print(f"같음: {len(names)}개")
        return
    tmp = a.out + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    os.replace(tmp, a.out)
    print(f"{a.out}: {len(names)}개")


if __name__ == "__main__":
    main()
