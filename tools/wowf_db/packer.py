"""압축 데이터 팩 생성기와 검사(docs/14 "데이터 팩" 절).

    python -X utf8 tools/wowf_db/build.py pack [--forbid 문자열 ...]   # data/db/local.sqlite -> datapack/local.sqlite.xz + manifest.json
    python -X utf8 tools/wowf_db/build.py pack --check                 # 팩과 manifest 가 현재 DB·licenses/·잠금 파일과 맞는지

- 입력은 이미 만들어 둔 `data/db/local.sqlite` 한 파일이다(이 모듈은 DB 를 새로 만들지도 고치지도 않는다).
- 출력 `datapack/local.sqlite.xz` 는 xz(LZMA2, 프리셋 6, CRC64) 한 스트림이다. 파일 이름·수정 시각이 들어가지 않고
  스레드를 쓰지 않아, 같은 입력과 같은 liblzma 이면 같은 바이트가 나온다(liblzma 버전이 다르면 압축본 바이트와 해시가 달라질 수 있고,
  이때도 압축 해제본은 같으므로 원본 sha256 이 진짜 식별자다).
- `datapack/manifest.json` 에는 생성 시각을 넣지 않는다(재현성). 개인 정보가 될 만한 값(경로, 계정, 캐릭터)을 넣지 않는다:
  해시, 크기, 스키마 번호, 원천 sha, 파일 이름만 적는다.
- 표준 라이브러리만 쓴다.
"""
from __future__ import annotations

import hashlib
import json
import lzma
import re
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import forbidden as FB          # noqa: E402  (저장소에 쓰지 않기로 한 문자열의 해시 목록)

REPO_ROOT = HERE.parent.parent
DATAPACK_DIR = REPO_ROOT / "datapack"
PACK_NAME = "local.sqlite.xz"
MANIFEST_NAME = "manifest.json"
DB_NAME = "local.sqlite"

GENERATOR = "tools/wowf_db/packer.py"
GENERATOR_VERSION = 1
MANIFEST_FORMAT = "wowf-datapack/1"
XZ_PRESET = 6                      # docs/36c 4절의 약 11MB 수치가 이 값이다
XZ_CHECK = lzma.CHECK_CRC64
CHUNK = 1 << 20

# DB meta 표에서 manifest 로 옮기는 키(원천 식별용 값만. 시각·보고 JSON 은 옮기지 않는다)
META_KEYS = ("schema", "source_sha", "build", "wago_build", "foreverdb_version")

REQUIRED_FIELDS = ("format", "generator", "generator_version", "compression", "db", "pack",
                   "schema", "sources_lock_sha256", "meta", "licenses")

# 개인 정보 방어선: DB 의 어떤 문자열 칸에도 이런 것이 있으면 팩을 만들지 않는다.
PRIVACY_PATTERNS = {
    "윈도 경로": re.compile(r"(?<![A-Za-z])[A-Za-z]:\\"),
    "사용자 폴더": re.compile(r"(?i)[\\/](?:Users|home)[\\/]"),
    "게임 설정 경로": re.compile(r"(?i)SavedVariables|\bWTF[\\/]|Interface[\\/]AddOns|[\\/]Account[\\/]"),
    "이메일": re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)*\.(?:com|net|org|kr|io|dev)\b", re.I),
}


class PackError(RuntimeError):
    pass


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(CHUNK), b""):
            h.update(chunk)
    return h.hexdigest()


def compress_file(src: Path, dst: Path) -> None:
    """src 를 xz 한 스트림으로 dst 에 쓴다(헤더에 이름·시각 없음)."""
    comp = lzma.LZMACompressor(format=lzma.FORMAT_XZ, check=XZ_CHECK, preset=XZ_PRESET)
    with open(src, "rb") as fi, open(dst, "wb") as fo:
        for chunk in iter(lambda: fi.read(CHUNK), b""):
            fo.write(comp.compress(chunk))
        fo.write(comp.flush())


def decompressed_sha256(pack: Path) -> tuple[str, int]:
    """압축 해제본의 (sha256, 바이트 수). 스트림이 깨졌으면 PackError."""
    dec = lzma.LZMADecompressor(format=lzma.FORMAT_XZ)
    h, n = hashlib.sha256(), 0
    try:
        with open(pack, "rb") as f:
            for chunk in iter(lambda: f.read(CHUNK), b""):
                out = dec.decompress(chunk)
                h.update(out)
                n += len(out)
        if not dec.eof:
            raise PackError("xz 스트림이 끝나지 않음(잘림)")
    except lzma.LZMAError as ex:
        raise PackError(f"xz 해제 실패: {ex}") from ex
    return h.hexdigest(), n


def license_hashes(licenses_dir: Path) -> list[dict]:
    d = Path(licenses_dir)
    return [{"file": p.name, "sha256": sha256_file(p)} for p in sorted(d.iterdir(), key=lambda p: p.name) if p.is_file()]


def read_meta(db_path: Path) -> dict:
    con = sqlite3.connect(f"file:{Path(db_path).as_posix()}?mode=ro", uri=True)
    try:
        meta = dict(con.execute("SELECT key, value FROM meta").fetchall())
        uv = con.execute("PRAGMA user_version").fetchone()[0]
    finally:
        con.close()
    meta["_user_version"] = uv
    return meta


def audit_privacy(db_path: Path, forbid: tuple[str, ...] | list[str] = (), forbidden: "FB.Forbidden | None" = None) -> list[str]:
    """DB 의 모든 TEXT/BLOB 칸을 읽기 전용으로 훑어 개인 정보 의심 문자열을 찾는다. 찾은 곳의 목록(표.열: 이유)을 돌려준다.
    forbid: 호출자가 아는 개인 문자열(캐릭터 이름 등. 저장소에 쓰지 않고 명령줄로만 받는다).
    forbidden: 저장소에 해시로만 둔 금지 값 목록(`forbidden_sources.json`, 제3자 공개 글 식별 값). 없으면 저장소 것을 쓴다."""
    fb = FB.load() if forbidden is None else forbidden
    pats = dict(PRIVACY_PATTERNS)
    for i, term in enumerate(t for t in forbid if t):
        pats[f"금지 문자열 #{i + 1}"] = re.compile(re.escape(term))
    found: dict[str, int] = {}
    con = sqlite3.connect(f"file:{Path(db_path).as_posix()}?mode=ro", uri=True)
    try:
        tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        for t in tables:
            for _cid, c, _ty, *_ in con.execute(f'PRAGMA table_info("{t}")').fetchall():
                for (v,) in con.execute(f'SELECT "{c}" FROM "{t}" WHERE typeof("{c}") IN (\'text\', \'blob\')'):
                    if isinstance(v, bytes):
                        try:
                            v = v.decode("utf-8")
                        except UnicodeDecodeError:
                            found[f"{t}.{c}: 해석할 수 없는 BLOB"] = found.get(f"{t}.{c}: 해석할 수 없는 BLOB", 0) + 1
                            continue
                    for why, rx in pats.items():
                        if rx.search(v):
                            k = f"{t}.{c}: {why}"
                            found[k] = found.get(k, 0) + 1
                    if fb and fb.count(v):
                        k = f"{t}.{c}: 금지 값(저장소 해시 목록)"
                        found[k] = found.get(k, 0) + 1
    finally:
        con.close()
    return [f"{k} ({n}곳)" for k, n in sorted(found.items())]


def audit_file_bytes(db_path: Path, forbidden: "FB.Forbidden | None" = None, forbid: tuple[str, ...] | list[str] = ()) -> dict[str, int]:
    """DB 파일 바이트 전체(지운 행이 남은 빈 쪽 포함)에서 개인 정보 패턴, 지정 문자열, 금지 값을 찾는다({이유: 개수}, 없으면 빈 dict).
    `audit_privacy` 는 살아 있는 칸만 읽으므로 이것이 따로 필요하다. SQLite 는 지운 내용을 파일에 남길 수 있다
    (`curated.apply` 는 `secure_delete` 로 덮어쓴다). 8MiB 씩 읽고 1KiB 겹쳐 본다(UTF-8 기준, 겹친 곳은 두 번 셀 수 있다)."""
    fb = FB.load() if forbidden is None else forbidden
    pats = dict(PRIVACY_PATTERNS)
    for i, term in enumerate(t for t in forbid if t):
        pats[f"금지 문자열 #{i + 1}"] = re.compile(re.escape(term))
    found: dict[str, int] = {}
    size, chunk, overlap = Path(db_path).stat().st_size, 8 << 20, 1024
    with open(db_path, "rb") as f:
        pos = 0
        while pos < size:
            f.seek(pos)
            seg = f.read(chunk + overlap).decode("utf-8", "replace")
            for why, rx in pats.items():
                n = len(rx.findall(seg))
                if n:
                    found[why] = found.get(why, 0) + n
            if fb:
                n = fb.count(seg)
                if n:
                    found["금지 값(저장소 해시 목록)"] = found.get("금지 값(저장소 해시 목록)", 0) + n
            pos += chunk
    return found


def build_manifest(db_path: Path, pack_path: Path, db_sha: str, db_bytes: int, licenses_dir: Path, lock_path: Path) -> dict:
    meta = read_meta(db_path)
    return {
        "format": MANIFEST_FORMAT,
        "generator": GENERATOR,
        "generator_version": GENERATOR_VERSION,
        "compression": {"format": "xz", "filter": "lzma2", "preset": XZ_PRESET, "check": "crc64"},
        "db": {"file": DB_NAME, "sha256": db_sha, "bytes": db_bytes},
        "pack": {"file": PACK_NAME, "sha256": sha256_file(pack_path), "bytes": Path(pack_path).stat().st_size},
        "schema": {"meta_schema": meta.get("schema"), "user_version": meta["_user_version"]},
        "sources_lock_sha256": sha256_file(lock_path),
        "meta": {k: meta[k] for k in META_KEYS if k in meta},
        "licenses": license_hashes(licenses_dir),
    }


def write_manifest(path: Path, manifest: dict) -> None:
    # 줄바꿈 LF, 키 순서 고정(재현성)
    Path(path).write_bytes((json.dumps(manifest, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))


def cmd_pack(db_path: Path, pack_dir: Path, licenses_dir: Path, lock_path: Path,
             forbid: tuple[str, ...] | list[str] = (), log=print) -> dict:
    db_path, pack_dir = Path(db_path), Path(pack_dir)
    if not db_path.is_file():
        raise PackError(f"입력 DB 가 없다: {db_path.name}")
    with open(db_path, "rb") as f:
        if f.read(16) != b"SQLite format 3\x00":
            raise PackError("입력이 SQLite 파일이 아니다")
    hits = audit_privacy(db_path, forbid)
    if hits:
        raise PackError("개인 정보 의심 문자열이 있어 팩을 만들지 않는다: " + "; ".join(hits))
    raw = audit_file_bytes(db_path, forbid=forbid)
    if raw:
        raise PackError("DB 파일 바이트(지운 행이 남은 쪽 포함)에 걸린 것이 있어 팩을 만들지 않는다: "
                        + "; ".join(f"{k} ({n}곳)" for k, n in sorted(raw.items()))
                        + ". `build --curated` 로 다시 적용하거나 VACUUM 으로 파일을 다시 쓴 뒤 만든다")
    pack_dir.mkdir(parents=True, exist_ok=True)
    pack_path = pack_dir / PACK_NAME
    tmp = pack_dir / (PACK_NAME + ".tmp")
    compress_file(db_path, tmp)
    db_sha, db_bytes = decompressed_sha256(tmp)
    if db_sha != sha256_file(db_path):                       # 원본을 압축하는 사이 바뀌었거나 압축이 어긋남
        tmp.unlink()
        raise PackError("압축 해제본이 원본과 다르다(입력이 쓰는 중이었는지 확인)")
    tmp.replace(pack_path)
    manifest = build_manifest(db_path, pack_path, db_sha, db_bytes, licenses_dir, lock_path)
    write_manifest(pack_dir / MANIFEST_NAME, manifest)
    log(f"팩 {manifest['pack']['bytes']} 바이트 (원본 {db_bytes}), sha256 {manifest['pack']['sha256'][:12]}")
    return manifest


def manifest_problems(man) -> list[str]:
    """manifest 의 필수 항목(하위 키 포함)이 없거나 형식이 틀린 곳의 이름 목록. 비어 있으면 검사에 쓸 수 있다."""
    if not isinstance(man, dict):
        return ["(최상위가 객체가 아님)"]
    bad = [k for k in REQUIRED_FIELDS if k not in man]
    for top, subs in (("db", ("file", "sha256", "bytes")), ("pack", ("file", "sha256", "bytes"))):
        v = man.get(top)
        if top in bad:
            continue
        if not isinstance(v, dict):
            bad.append(top)
            continue
        for k in subs:
            ok_type = isinstance(v.get(k), int) if k == "bytes" else isinstance(v.get(k), str)
            if not ok_type or (k == "bytes" and isinstance(v.get(k), bool)):
                bad.append(f"{top}.{k}")
    if "sources_lock_sha256" in man and not isinstance(man["sources_lock_sha256"], str):
        bad.append("sources_lock_sha256")
    lic = man.get("licenses")
    if "licenses" not in bad and not (isinstance(lic, list) and all(
            isinstance(x, dict) and isinstance(x.get("file"), str) and isinstance(x.get("sha256"), str) for x in lic)):
        bad.append("licenses")
    return bad


def check_pack(pack_dir: Path, licenses_dir: Path, lock_path: Path, db_path: Path | None = None) -> tuple[bool, list[str]]:
    """팩 일관성 검사. DB 가 있으면 팩이 그 DB 와 같은지도 본다(DB 가 팩 이후 바뀌었으면 실패: 기존 check 의 불일치 처리와 같다)."""
    pack_dir = Path(pack_dir)
    msgs: list[str] = []
    mpath, ppath = pack_dir / MANIFEST_NAME, pack_dir / PACK_NAME
    if not mpath.is_file():
        return False, [f"데이터 팩 manifest 없음(pack 으로 만든다): {MANIFEST_NAME}"]
    try:
        man = json.loads(mpath.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as ex:
        return False, [f"데이터 팩 manifest 를 읽지 못함: {ex}"]
    missing = manifest_problems(man)
    if missing:
        return False, [f"데이터 팩 manifest 필수 항목 없음 또는 형식 오류: {', '.join(missing)}"]
    ok = True
    if not ppath.is_file():
        return False, [f"데이터 팩 파일 없음: {PACK_NAME}"]
    if ppath.stat().st_size != man["pack"]["bytes"] or sha256_file(ppath) != man["pack"]["sha256"]:
        ok = False
        msgs.append("데이터 팩 압축본이 manifest 와 다름(크기 또는 sha256, pack 으로 다시 만든다)")
    else:
        try:
            got, n = decompressed_sha256(ppath)
        except PackError as ex:
            ok = False
            msgs.append(f"데이터 팩 해제 실패: {ex}")
        else:
            if got != man["db"]["sha256"] or n != man["db"]["bytes"]:
                ok = False
                msgs.append("데이터 팩 압축 해제본이 manifest 의 원본 sha256 과 다름")
            else:
                msgs.append(f"데이터 팩 해제 일치 ({got[:12]}, {n} 바이트)")
    if sha256_file(lock_path) != man["sources_lock_sha256"]:
        ok = False
        msgs.append("데이터 팩 manifest 의 원천 잠금 해시 != 현재 SOURCES.lock.json(pack 으로 다시 만든다)")
    cur = {x["file"]: x["sha256"] for x in license_hashes(licenses_dir)}
    old = {x["file"]: x["sha256"] for x in man["licenses"]}
    diff = sorted({f for f in cur.keys() | old.keys() if cur.get(f) != old.get(f)})
    if diff:
        ok = False
        msgs.append(f"데이터 팩 manifest 의 licenses 해시 != 현재 licenses/: {', '.join(diff[:5])}{' …' if len(diff) > 5 else ''}(pack 으로 다시 만든다)")
    else:
        msgs.append(f"데이터 팩 licenses 일치 ({len(cur)}개 파일)")
    if db_path is not None and Path(db_path).is_file():
        if sha256_file(Path(db_path)) != man["db"]["sha256"]:
            ok = False
            msgs.append("데이터 팩이 현재 local.sqlite 와 다름(DB 가 팩 이후 바뀜, pack 으로 다시 만든다)")
        else:
            msgs.append("데이터 팩이 현재 local.sqlite 와 일치")
    return ok, msgs


# ---------------------------------------------------------------- 게임 API 사전 팩(datapack/api/, docs/36c 3.3.7)
# 사전(`catalog.json`)과 애드온·서비스 거부 목록 생성 입력(`deny_extra.json`)을 평문 그대로 추적 파일로 둔다. 원본 Lua(raw/)는 넣지 않는다.
# wheel 은 catalog.json 과 manifest.json, NOTICE.txt 만 싣는다(pyproject). 평문인 이유: wheel 의 zip 압축과 xz 의 차이가 작고
# 설치 뒤 풀기 단계가 없어 서비스가 읽는 위치(<resource>/data/api/catalog.json)가 그대로다.
API_SRC_DIR = REPO_ROOT / "data" / "ask" / "api"          # 개발 체크아웃에서 `python -X utf8 -m wask.api_catalog build` 가 만드는 곳
API_PACK_DIR = DATAPACK_DIR / "api"
API_FILES = ("catalog.json", "deny_extra.json")     # deny_extra.json 은 CRLF 줄바꿈이고 .gitattributes 의 `datapack/api/*.json -text` 가 바이트를 지킨다
API_MANIFEST_FORMAT = "wowf-apipack/1"


def _api_audit(text: str, fb) -> list[str]:
    hits = [why for why, rx in PRIVACY_PATTERNS.items() if rx.search(text)]
    if fb and fb.count(text):
        hits.append("금지 값(저장소 해시 목록)")
    return hits


def build_api_manifest(pack_dir: Path) -> dict:
    pack_dir = Path(pack_dir)
    cat = json.loads((pack_dir / "catalog.json").read_text(encoding="utf-8"))
    return {
        "format": API_MANIFEST_FORMAT,
        "generator": GENERATOR,
        "source": {k: cat.get(k) for k in ("repo", "ref", "sha", "version")},
        "counts": {"functions": len(cat.get("functions", [])), "events": len(cat.get("events", [])), "tables": len(cat.get("tables", {}))},
        "files": [{"file": n, "sha256": sha256_file(pack_dir / n), "bytes": (pack_dir / n).stat().st_size} for n in API_FILES],
    }


def cmd_pack_api(src_dir: Path = API_SRC_DIR, pack_dir: Path = API_PACK_DIR, log=print) -> dict:
    """src_dir 의 사전 파일을 바이트 그대로 pack_dir 로 복사하고 manifest.json 을 쓴다. 개인 정보 의심 문자열이 있으면 만들지 않는다."""
    src_dir, pack_dir = Path(src_dir), Path(pack_dir)
    missing = [n for n in API_FILES if not (src_dir / n).is_file()]
    if missing:
        raise PackError(f"사전 파일이 없다: {', '.join(missing)} (`python -X utf8 -m wask.api_catalog build`, tools/wowf_ask 폴더에서)")
    fb = FB.load()
    for n in API_FILES:
        hits = _api_audit((src_dir / n).read_text(encoding="utf-8"), fb)
        if hits:
            raise PackError(f"{n} 에 개인 정보 의심 문자열이 있어 팩을 만들지 않는다: {', '.join(hits)}")
    pack_dir.mkdir(parents=True, exist_ok=True)
    for n in API_FILES:
        (pack_dir / n).write_bytes((src_dir / n).read_bytes())
    man = build_api_manifest(pack_dir)
    write_manifest(pack_dir / MANIFEST_NAME, man)
    log(f"API 사전 팩: {man['source']['repo']}@{(man['source']['sha'] or '')[:12]}, 함수 {man['counts']['functions']}개")
    return man


def check_api_pack(pack_dir: Path = API_PACK_DIR, src_dir: Path | None = API_SRC_DIR) -> tuple[bool, list[str]]:
    """사전 팩 일관성: manifest 와 파일 해시, 개인 정보 검사, 원천 칸. src_dir 에 사전이 있으면 그것과 같은지도 본다."""
    pack_dir = Path(pack_dir)
    mpath = pack_dir / MANIFEST_NAME
    if not mpath.is_file():
        return False, ["API 사전 팩 manifest 없음(pack-api 로 만든다)"]
    try:
        man = json.loads(mpath.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as ex:
        return False, [f"API 사전 팩 manifest 를 읽지 못함: {ex}"]
    if man.get("format") != API_MANIFEST_FORMAT:
        return False, ["API 사전 팩 manifest 형식이 다름"]
    ok, msgs = True, []
    try:
        cur = build_api_manifest(pack_dir)
    except (OSError, ValueError) as ex:
        return False, [f"API 사전 팩 파일을 읽지 못함: {ex}"]
    if cur != man:
        ok = False
        msgs.append("API 사전 팩 파일이 manifest 와 다름(pack-api 로 다시 만든다)")
    else:
        msgs.append(f"API 사전 팩 manifest 일치({man['source']['sha'][:12]}, 함수 {man['counts']['functions']}개)")
    fb = FB.load()
    for n in API_FILES:
        hits = _api_audit((pack_dir / n).read_text(encoding="utf-8"), fb)
        if hits:
            ok = False
            msgs.append(f"{n}: 개인 정보 의심 문자열({', '.join(hits)})")
    if src_dir is not None and all((Path(src_dir) / n).is_file() for n in API_FILES):
        diff = [n for n in API_FILES if sha256_file(Path(src_dir) / n) != sha256_file(pack_dir / n)]
        if diff:
            ok = False
            msgs.append(f"API 사전 팩이 data/ask/api 와 다름: {', '.join(diff)}(pack-api 로 다시 만든다)")
        else:
            msgs.append("API 사전 팩이 data/ask/api 와 일치")
    elif src_dir is not None:
        msgs.append("data/ask/api 에 사전이 없어 그것과의 대조는 건너뛴다(추적본 manifest 만 검증했다)")
    return ok, msgs
