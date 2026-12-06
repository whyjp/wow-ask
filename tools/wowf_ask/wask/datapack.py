"""데이터 팩 해제와 검사(docs/36c 4절, 3.3.7). 표준 라이브러리만.

wheel 은 로컬 DB 를 압축본(`wask/resources/data/local.sqlite.xz`)과 매니페스트(`manifest.json`, 저장소 `datapack/` 와 바이트가 같다)로 싣는다.
`wask install` 과 `wask serve` 가 처음 쓸 때 사용자 데이터 폴더의 `db/<데이터 버전>/local.sqlite` 로 푼다.

- 데이터 버전은 풀린 DB 의 sha256 앞 12자다(`wask_paths.resource_data_version`). 같은 데이터면 같은 폴더라 다시 풀지 않는다.
- 풀기는 같은 폴더의 임시 파일에 쓰고 sha256·크기를 확인한 뒤 `os.replace` 로 놓는다. 중간에 끊기거나 압축본·매니페스트가
  맞지 않으면 대상 파일을 만들지 않는다(남은 임시 파일은 다음 실행이 지운다).
- 이미 풀린 파일은 크기가 매니페스트와 같으면 그대로 쓴다(빠른 경로). 바이트 전체 확인은 `verify_db`(`wask doctor`)가 한다.
- 이전 버전은 하나만 남긴다(롤백용). 지우는 것은 `db/` 아래 데이터 버전 모양(16진 12자) 폴더뿐이다.
- 스키마: 이 코드가 읽는 DB 스키마 번호(`DB_SCHEMAS`) 밖이면 DB 기능을 켜지 않고 안내한다(`schema_problem`).

서비스는 DB 를 읽기 전용(`mode=ro`)으로만 연다. 이 모듈도 DB 를 읽기 전용으로만 연다.
"""
from __future__ import annotations

import hashlib
import json
import lzma
import os
import re
import shutil
import sqlite3
import uuid
from dataclasses import dataclass, field
from pathlib import Path

import wask.wask_paths as wask_paths

MANIFEST_FORMAT = "wowf-datapack/1"       # tools/wowf_db/packer.py 의 MANIFEST_FORMAT
DB_FILE = "local.sqlite"                  # 풀린 DB 파일 이름(wask_paths.Paths.installed 의 db_path)
DB_SCHEMAS = ("1",)                       # 이 코드가 읽는 DB meta.schema 값(docs/14). 새 스키마를 읽게 되면 더한다
CHUNK = 1 << 20
TMP_PREFIX = ".unpack-"
VERSION_RE = re.compile(r"^[0-9a-f]{%d}$" % wask_paths.DATA_VERSION_LEN)
KEEP_PREVIOUS = 1                         # 지금 버전 말고 남기는 이전 버전 수


class DataPackError(RuntimeError):
    """데이터 팩을 쓸 수 없다(매니페스트 없음·형식 틀림, 압축본 손상, 해시 불일치, 스키마 범위 밖)."""


@dataclass
class Unpacked:
    path: Path                            # 풀린 DB
    version: str                          # 데이터 버전(폴더 이름)
    action: str                           # "present"(이미 있음) | "unpacked"(이번에 풂)
    removed: list = field(default_factory=list)   # 지운 이전 버전 폴더 이름


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(CHUNK), b""):
            h.update(chunk)
    return h.hexdigest()


def data_dir(resource_dir) -> Path:
    return Path(resource_dir) / wask_paths.MANIFEST_REL.parent


def load_manifest(resource_dir) -> dict:
    """읽기 자원의 매니페스트를 읽고 이 모듈이 쓰는 칸을 확인한다. 쓸 수 없으면 DataPackError."""
    p = Path(resource_dir) / wask_paths.MANIFEST_REL
    try:
        man = json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise DataPackError(f"데이터 팩 매니페스트가 없습니다: {p}") from None
    except (OSError, ValueError) as ex:
        raise DataPackError(f"데이터 팩 매니페스트를 읽지 못했습니다({type(ex).__name__})") from None
    bad = []
    if not isinstance(man, dict) or man.get("format") != MANIFEST_FORMAT:
        bad.append("format")
        man = man if isinstance(man, dict) else {}
    for top in ("db", "pack"):
        v = man.get(top)
        if not (isinstance(v, dict) and isinstance(v.get("file"), str) and "/" not in v["file"] and "\\" not in v["file"]
                and v["file"] not in ("", ".", "..")
                and isinstance(v.get("sha256"), str) and re.fullmatch(r"[0-9a-f]{64}", v["sha256"])
                and isinstance(v.get("bytes"), int) and not isinstance(v.get("bytes"), bool) and v["bytes"] > 0):
            bad.append(top)
    if not (isinstance(man.get("schema"), dict) and isinstance(man["schema"].get("meta_schema"), str)):
        bad.append("schema")
    if bad:
        raise DataPackError("데이터 팩 매니페스트의 형식이 맞지 않습니다: " + ", ".join(bad))
    return man


def db_schema(db_path) -> str | None:
    """DB 의 meta.schema 값. 파일이 없거나 읽지 못하면 None(읽기 전용으로 연다)."""
    p = Path(db_path)
    if not p.is_file():
        return None
    try:
        con = sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True)
        try:
            row = con.execute("SELECT value FROM meta WHERE key = 'schema'").fetchone()
        finally:
            con.close()
    except sqlite3.Error:
        return None
    return str(row[0]) if row and row[0] is not None else None


def schema_message(found: str | None) -> str:
    return (f"데이터가 프로그램과 맞지 않습니다(DB 스키마 {found or '읽지 못함'}, 이 버전이 읽는 스키마 {', '.join(DB_SCHEMAS)}). "
            "로컬 DB 기능을 끄고 시작합니다. `wask doctor` 를 실행해 고칠 방법을 보세요")


def schema_problem(db_path) -> str | None:
    """풀린(또는 개발 체크아웃의) DB 의 스키마가 이 코드의 범위 밖이면 안내 문장, 맞으면 None. DB 가 없으면 None(없음은 따로 다룬다)."""
    if not Path(db_path).is_file():
        return None
    s = db_schema(db_path)
    return None if s in DB_SCHEMAS else schema_message(s)


def _remove_stale_tmp(folder: Path) -> None:
    if not folder.is_dir():
        return
    for p in folder.iterdir():
        if p.name.startswith(TMP_PREFIX) and p.is_file():
            try:
                p.unlink()
            except OSError:
                pass                     # 다른 프로세스가 푸는 중일 수 있다. 다음 실행이 지운다


def _unpack(pack: Path, man: dict, dst: Path) -> None:
    """pack 을 dst 로 푼다(임시 파일 → 확인 → os.replace). 실패하면 dst 를 만들지 않고 DataPackError."""
    want = man["pack"]
    if not pack.is_file():
        raise DataPackError(f"압축 데이터가 없습니다: {pack.name}")
    if pack.stat().st_size != want["bytes"] or sha256_file(pack) != want["sha256"]:
        raise DataPackError("압축 데이터가 매니페스트와 다릅니다(손상되었거나 다른 버전). 프로그램을 다시 설치하세요")
    tmp = dst.parent / f"{TMP_PREFIX}{os.getpid()}-{uuid.uuid4().hex[:8]}.tmp"
    dec = lzma.LZMADecompressor(format=lzma.FORMAT_XZ)
    h, n = hashlib.sha256(), 0
    try:
        with open(pack, "rb") as fi, open(tmp, "wb") as fo:
            for chunk in iter(lambda: fi.read(CHUNK), b""):
                out = dec.decompress(chunk)
                h.update(out)
                n += len(out)
                if n > man["db"]["bytes"]:          # 매니페스트보다 커지면 바로 멈춘다(디스크를 채우지 않는다)
                    raise DataPackError("풀린 데이터가 매니페스트의 크기보다 큽니다")
                fo.write(out)
        if not dec.eof:
            raise DataPackError("압축 데이터가 중간에 끊겨 있습니다")
        if n != man["db"]["bytes"] or h.hexdigest() != man["db"]["sha256"]:
            raise DataPackError("풀린 데이터가 매니페스트와 다릅니다(sha256 또는 크기)")
        os.replace(tmp, dst)
    except lzma.LZMAError as ex:
        raise DataPackError(f"압축 데이터를 풀지 못했습니다: {ex}") from None
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def prune_versions(db_root: Path, keep: str, keep_previous: int = KEEP_PREVIOUS) -> list:
    """db_root 아래 데이터 버전 폴더 중 keep 과 가장 최근 이전 버전 keep_previous 개만 남기고 지운다. 지운 폴더 이름 목록."""
    if not db_root.is_dir():
        return []
    others = [p for p in db_root.iterdir() if p.is_dir() and VERSION_RE.match(p.name) and p.name != keep]
    others.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    removed = []
    for p in others[keep_previous:]:
        try:
            shutil.rmtree(p)
            removed.append(p.name)
        except OSError:
            pass                         # 다른 프로세스가 열고 있으면 다음 실행에서 다시 본다
    return removed


def ensure_db(resource_dir, write_root) -> Unpacked:
    """읽기 자원의 데이터 팩을 `<write_root>/db/<데이터 버전>/local.sqlite` 로 풀어 둔다(이미 있으면 그대로). 실패하면 DataPackError."""
    man = load_manifest(resource_dir)
    if man["schema"]["meta_schema"] not in DB_SCHEMAS:
        raise DataPackError(schema_message(man["schema"]["meta_schema"]))
    ver = wask_paths.resource_data_version(resource_dir)
    if not VERSION_RE.match(ver):
        raise DataPackError("데이터 버전을 정하지 못했습니다(매니페스트의 db.sha256)")
    db_root = Path(write_root) / "db"
    folder = db_root / ver
    dst = folder / DB_FILE
    try:
        folder.mkdir(parents=True, exist_ok=True)
        _remove_stale_tmp(folder)
        if dst.is_file() and dst.stat().st_size == man["db"]["bytes"]:
            action = "present"
        else:
            _unpack(data_dir(resource_dir) / man["pack"]["file"], man, dst)
            action = "unpacked"
        os.utime(folder)                 # 최근에 쓴 버전 표시(이전 버전 정리의 순서)
        removed = prune_versions(db_root, ver)
    except OSError as ex:                # 디스크 가득, 폴더 자리에 파일이 있음, 교체 실패(다른 프로세스가 연 파일) 등
        raise DataPackError(f"데이터 폴더({folder})에 풀지 못했습니다({type(ex).__name__}: {ex})") from None
    return Unpacked(dst, ver, action, removed)


def verify_db(db_path, man: dict) -> list:
    """풀린 DB 를 매니페스트와 바이트 전체로 대조한다(`wask doctor`). 문제 목록(없으면 빈 목록)."""
    p = Path(db_path)
    if not p.is_file():
        return ["풀린 DB 가 없습니다"]
    out = []
    if p.stat().st_size != man["db"]["bytes"]:
        out.append(f"크기가 다릅니다({p.stat().st_size} != {man['db']['bytes']})")
    elif sha256_file(p) != man["db"]["sha256"]:
        out.append("sha256 이 매니페스트와 다릅니다")
    prob = schema_problem(p)
    if prob:
        out.append(prob)
    return out


# ---------------------------------------------------------------- 게임 API 사전(<resource>/data/api, 36c 3.3.7)
API_MANIFEST_FORMAT = "wowf-apipack/1"     # tools/wowf_db/packer.py 의 API_MANIFEST_FORMAT
CATALOG_FILE = "catalog.json"


def api_catalog_status(catalog: Path) -> tuple:
    """게임 API 사전 상태 ("ok"|"missing"|"mismatch", 설명). 같은 폴더에 매니페스트(wheel 의 data/api/manifest.json)가 있으면
    사전 파일의 sha256·크기를 대조하고 원천 커밋과 함수 수를 보인다. 없으면(개발 체크아웃) 사전 머리의 원천 칸을 보인다."""
    catalog = Path(catalog)
    if not catalog.is_file():
        return "missing", f"없음({catalog}): 게임 API 호출(wowgame)이 꺼집니다"
    sha = sha256_file(catalog)
    man_path = catalog.parent / "manifest.json"
    if man_path.is_file():
        try:
            man = json.loads(man_path.read_text(encoding="utf-8"))
            want = next(f for f in man["files"] if f["file"] == CATALOG_FILE)
            src, counts = man["source"], man["counts"]
            if man.get("format") != API_MANIFEST_FORMAT:
                raise ValueError("format")
        except (OSError, ValueError, KeyError, TypeError, StopIteration):
            return "mismatch", "사전 매니페스트를 읽지 못했습니다"
        if catalog.stat().st_size != want["bytes"] or sha != want["sha256"]:
            return "mismatch", f"사전이 매니페스트와 다릅니다(sha256 {sha[:12]} != {str(want['sha256'])[:12]})"
        return "ok", f"원천 {src.get('repo')}@{str(src.get('sha'))[:12]}, 함수 {counts.get('functions')}개, sha256 {sha[:12]}"
    try:
        cat = json.loads(catalog.read_text(encoding="utf-8"))
        src = f"{cat.get('repo')}@{str(cat.get('sha'))[:12]}, 함수 {len(cat.get('functions', []))}개"
    except (OSError, ValueError):
        return "mismatch", "사전을 읽지 못했습니다"
    return "ok", f"원천 {src}, sha256 {sha[:12]}"
