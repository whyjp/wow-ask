"""저장소와 데이터 팩에 넣지 않기로 한 문자열(제3자 공개 글의 작성자 닉네임, 글 제목, 주소)을 값 없이 점검한다(docs/14 44절).

    python -X utf8 tools/wowf_db/forbidden.py add 값 [값 ...]       # 목록에 해시를 더한다(값은 저장소에 쓰지 않는다)
    python -X utf8 tools/wowf_db/forbidden.py scan [파일 ...]       # 추적 파일(또는 지정 파일)에 금지 값이 있는지

- `forbidden_sources.json` 에는 정규화한 값의 글자 수와 sha256, 앞 두 글자의 crc32(미리 거르기용)만 있다. 값 자체가 저장소에 없다.
- 이 해시는 비밀 보호 장치가 아니다. 짧은 값(4글자 닉네임, 계정 식별자, 숫자 경로)은 글자 수와 앞 두 글자의 crc32 가 후보를 크게 줄여 주어
  목록만으로 되살릴 수 있다고 보아야 한다. 목적은 저장소 검색에 값이 걸리지 않으면서 재발(위키, 문서, DB, 데이터 팩에 값이 다시 들어감)을
  시험이 잡게 하는 것이다.
- 정규화: NFC, 소문자(casefold), 연속 공백을 한 칸으로. 글에서는 "낱말이 시작되는 자리"(앞 글자가 글자·숫자가 아님)에서
  저장된 글자 수만큼 잘라 해시를 비교한다. 낱말 앞에 다른 글자가 붙어 있으면(`가노움…`) 찾지 못한다.
- 표준 라이브러리만 쓴다.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
import unicodedata
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
LIST_PATH = HERE / "forbidden_sources.json"
FORMAT = "wowf-forbidden-sources/1"
_WS = re.compile(r"\s+")
_START = re.compile(r"(?<!\w)\S")      # 낱말이 시작되는 자리: 앞 글자가 글자·숫자·밑줄이 아님


def normalize(s: str) -> str:
    return _WS.sub(" ", unicodedata.normalize("NFC", s)).strip().casefold()


def _sha(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def _head(s: str) -> int:
    return zlib.crc32(s[:2].encode("utf-8"))


def entry_for(value: str) -> dict:
    n = normalize(value)
    if len(n) < 4:
        raise ValueError("4글자 미만은 일반 낱말과 구분되지 않아 목록에 넣지 않는다")
    return {"len": len(n), "head": _head(n), "sha256": _sha(n)}


class Forbidden:
    """정규화한 값의 (글자 수, 해시) 목록으로 글에서 금지 값을 찾는다."""

    def __init__(self, entries: list[dict]):
        self.by_len: dict[int, set[str]] = {}
        self.heads: set[int] = set()
        for e in entries:
            self.by_len.setdefault(int(e["len"]), set()).add(e["sha256"])
            self.heads.add(int(e["head"]))
        self.lengths = sorted(self.by_len)

    def __bool__(self) -> bool:
        return bool(self.by_len)

    def count(self, text: str) -> int:
        """text 안의 금지 값 개수(겹치는 것은 따로 센다)."""
        if not self.by_len or not text:
            return 0
        t = normalize(text)
        n, hits = len(t), 0
        for m in _START.finditer(t):
            i = m.start()
            if zlib.crc32(t[i:i + 2].encode("utf-8")) not in self.heads:
                continue
            for ln in self.lengths:
                if i + ln <= n and _sha(t[i:i + ln]) in self.by_len[ln]:
                    hits += 1
        return hits


def load(path: Path = LIST_PATH) -> Forbidden:
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    if d.get("format") != FORMAT:
        raise ValueError("forbidden_sources.json 형식이 맞지 않는다")
    return Forbidden(d["entries"])


def add(values: list[str], path: Path = LIST_PATH) -> int:
    d = json.loads(Path(path).read_text(encoding="utf-8")) if Path(path).is_file() else {"format": FORMAT, "entries": []}
    have = {e["sha256"] for e in d["entries"]}
    new = [entry_for(v) for v in values if v]
    for e in new:
        if e["sha256"] not in have:
            d["entries"].append(e)
            have.add(e["sha256"])
    d["entries"].sort(key=lambda e: (e["len"], e["sha256"]))
    Path(path).write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    return len(d["entries"])


def tracked_text_files(root: Path) -> list[Path]:
    import subprocess
    out = subprocess.run(["git", "ls-files", "-z"], cwd=root, capture_output=True, check=True).stdout
    return [root / p.decode("utf-8") for p in out.split(b"\0") if p]


def scan_files(files: list[Path], fb: Forbidden) -> list[tuple[str, int]]:
    """[(파일, 개수)]. 해석할 수 없는 바이너리(UTF-8 이 아님, NUL 포함)는 건너뛴다."""
    hits = []
    for p in files:
        try:
            b = p.read_bytes()
        except OSError:
            continue
        if b"\0" in b[:4096]:
            continue
        try:
            t = b.decode("utf-8")
        except UnicodeDecodeError:
            continue
        n = fb.count(t)
        if n:
            hits.append((p.as_posix(), n))
    return hits


def main(argv: list[str]) -> int:
    if len(argv) >= 2 and argv[0] == "add":
        print("항목", add(argv[1:]))
        return 0
    if argv and argv[0] == "scan":
        fb = load()
        root = HERE.parent.parent
        files = [Path(a) for a in argv[1:]] or tracked_text_files(root)
        hits = scan_files(files, fb)
        for f, n in hits:
            print(f"{f}: {n}곳")
        print("금지 값이 있는 파일", len(hits))
        return 1 if hits else 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
