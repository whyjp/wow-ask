"""CurseForge 업로드(docs/37 3절). 워크플로가 부르고, `--dry-run` 은 네트워크 없이 요청 내용만 보인다.

    python -X utf8 tools/curseforge_upload.py --zip dist/WowAsk-0.0.1.zip [--tag v0.0.1-beta] [--changelog-file f] --dry-run
    CF_API_KEY=... python -X utf8 tools/curseforge_upload.py --zip ... --tag ...      # 실제 업로드

- 토큰은 환경 변수 `CF_API_KEY` 에서만 읽고 출력하지 않는다.
- 태그는 `v<TOC Version>` 에 단계 꼬리 `-alpha`, `-alpha.N`, `-beta`, `-beta.N` 을 붙일 수 있다. 버전 부분이 TOC 와 다르면 실패한다.
- `releaseType`: 꼬리가 없는 태그(`v0.0.2`)는 release, `-beta` 는 beta, `-alpha` 는 alpha. 태그가 없으면 alpha(정식 공개는 꼬리 없는 태그로만).
- 표준 라이브러리만 쓴다.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_addon_zip as bz  # noqa: E402

API = "https://wow.curseforge.com/api/projects/{pid}/upload-file"
TAG_RE = re.compile(r"^v(\d+\.\d+\.\d+)(?:-(alpha|beta)(?:\.\d+)?)?$")
DEFAULT_CHANGELOG = "See the commit history on GitHub."


class UploadError(RuntimeError):
    pass


def check_tag(tag: str, version: str) -> None:
    m = TAG_RE.match(tag or "")
    if not m:
        raise UploadError(f"태그 형식이 아닙니다(v<x.y.z>[-alpha|-beta[.N]]): {tag!r}")
    if m.group(1) != version:
        raise UploadError(f"태그 버전 {m.group(1)} 과 TOC Version {version} 이 다릅니다")


def release_type(tag: str | None) -> str:
    """꼬리 없는 태그 vX.Y.Z 는 release, -beta 는 beta, -alpha 는 alpha. 태그가 없으면 alpha(release 는 태그를 명시했을 때만)."""
    m = TAG_RE.match(tag or "")
    if not m:
        return "alpha"
    return m.group(2) or "release"


def metadata(meta: dict, tag: str | None, changelog: str) -> dict:
    label = tag[1:] if tag else meta["version"]
    return {"changelog": changelog.strip() or DEFAULT_CHANGELOG, "changelogType": "markdown",
            "displayName": f"WowAsk {label}", "releaseType": release_type(tag), "gameVersions": [meta["game_version"]]}


def multipart(meta_json: str, zip_name: str, zip_bytes: bytes) -> tuple[bytes, str]:
    b = uuid.uuid4().hex
    parts = [
        f'--{b}\r\nContent-Disposition: form-data; name="metadata"\r\nContent-Type: application/json\r\n\r\n'.encode()
        + meta_json.encode("utf-8") + b"\r\n",
        f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="{zip_name}"\r\nContent-Type: application/zip\r\n\r\n'.encode()
        + zip_bytes + b"\r\n",
        f"--{b}--\r\n".encode(),
    ]
    return b"".join(parts), f"multipart/form-data; boundary={b}"


def plan(zip_path: Path, tag: str | None, changelog: str, addon: Path = bz.ADDON) -> dict:
    """올릴 요청을 만든다(네트워크 없음). 태그가 있으면 TOC 버전과 대조한다."""
    meta = bz.meta(addon)
    if tag:
        check_tag(tag, meta["version"])
    if not zip_path.name == f"{bz.NAME}-{meta['version']}.zip":
        raise UploadError(f"zip 이름이 TOC 버전과 맞지 않습니다: {zip_path.name}")
    data = zip_path.read_bytes()
    return {"url": API.format(pid=meta["project_id"]), "metadata": metadata(meta, tag, changelog),
            "zip": zip_path.name, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def upload(p: dict, zip_path: Path, token: str) -> int:
    import urllib.error
    import urllib.request
    body, ctype = multipart(json.dumps(p["metadata"]), p["zip"], zip_path.read_bytes())
    req = urllib.request.Request(p["url"], data=body, method="POST",
                                 headers={"X-Api-Token": token, "Content-Type": ctype, "User-Agent": "wowask-release"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            res = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise UploadError(f"업로드 실패: HTTP {e.code} {e.read()[:500].decode('utf-8', 'replace')}") from None
    if not isinstance(res, dict) or "id" not in res:
        raise UploadError(f"응답에 파일 id 가 없습니다: {str(res)[:200]}")
    return int(res["id"])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="CurseForge 업로드(WowAsk)")
    ap.add_argument("--zip", required=True)
    ap.add_argument("--tag", default=None)
    ap.add_argument("--changelog-file", default=None)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    changelog = Path(a.changelog_file).read_text(encoding="utf-8") if a.changelog_file else ""
    try:
        p = plan(Path(a.zip), a.tag, changelog)
        print(json.dumps({k: v for k, v in p.items()}, ensure_ascii=False, indent=2))
        if a.dry_run:
            print("[upload] dry-run: 올리지 않았다")
            return 0
        token = os.environ.get("CF_API_KEY", "")
        if not token:
            raise UploadError("환경 변수 CF_API_KEY 가 없습니다")
        print(f"[upload] 올림: 파일 id {upload(p, Path(a.zip), token)}")
    except (UploadError, bz.BuildError) as e:
        print(f"[upload] {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
