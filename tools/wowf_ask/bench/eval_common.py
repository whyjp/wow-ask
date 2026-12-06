"""역량 질문 평가(eval_*.py) 공통: 경로, 문항 세트 어댑터, dev/holdout 분할, 쓰기 경로 보호, 실행 메타. 표준 라이브러리만.

쓰기는 평가 루트(`--eval-root` > 환경변수 WOWF_EVAL_ROOT > 본 저장소 data/ask/eval)와 `docs/results/eval/` 아래뿐이다.
`_common.guard_write`는 data/ 전체를 막으므로 여기서는 평가 루트만 허용하는 별도 보호를 쓴다.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

BENCH = Path(__file__).resolve().parent
ASK = BENCH.parent
REPO = ASK.parent.parent
if str(ASK) not in sys.path:
    sys.path.insert(0, str(ASK))

import wask.wask_paths as wask_paths  # noqa: E402
SET_DEFAULT = BENCH / "eval_capability.json"
SET_SAMPLE = BENCH / "eval_capability.sample.json"
DOCS_EVAL = REPO / "docs" / "results" / "eval"
SCORER_VERSION = "3"     # 3: 체크 설명 속 부정·대비 문맥의 도구 이름('~는 ~를 빼므로' 등)을 필수 호출로 읽지 않음. 2: needs 의 player_state:quests_done 대안에 local_level_route 추가. 판이 다르면 점수 비교 불가
GAME_ROOT = Path(wask_paths.resolve_game_root())      # 명시 → WOWF_GAME_ROOT → 기본 경로(36c 5.3)


class EvalWriteError(RuntimeError):
    pass


def main_repo() -> Path:
    """워크트리면 본 저장소(git 공통 디렉터리의 부모), 아니면 REPO."""
    try:
        out = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--git-common-dir"], capture_output=True,
                             text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return REPO
    if not out:
        return REPO
    p = Path(out)
    p = p if p.is_absolute() else (REPO / p)
    return p.resolve().parent


def default_db() -> Path:
    """로컬 DB(읽기 전용). 워크트리에는 data/ 가 없으므로 본 저장소 것을 쓴다."""
    env = os.environ.get("WOWF_EVAL_DB")
    if env:
        return Path(env)
    own = REPO / "data" / "db" / "local.sqlite"
    return own if own.is_file() else main_repo() / "data" / "db" / "local.sqlite"


def eval_root(arg: str | None = None) -> Path:
    """평가 루트. 결과 폴더(<tag>/)에는 답 원문이 들어가므로 저장소 안이면 gitignore 대상인 data/ 아래만 허용한다."""
    if arg:
        root = Path(arg).resolve()
    elif os.environ.get("WOWF_EVAL_ROOT"):
        root = Path(os.environ["WOWF_EVAL_ROOT"]).resolve()
    else:
        root = (main_repo() / "data" / "ask" / "eval").resolve()
    for repo in {REPO.resolve(), main_repo().resolve()}:
        try:
            root.relative_to(repo)
        except ValueError:
            continue
        try:
            root.relative_to(repo / "data")
        except ValueError:
            raise EvalWriteError("평가 루트가 저장소 안이면 data/ 아래여야 한다(답 원문이 커밋되지 않게)")
    return root


def guard_eval_write(path, root: Path) -> Path:
    """평가 루트나 docs/results/eval 아래만 쓴다. 게임 폴더와 플레이어 데이터(data/ask/profiles 등)는 거부."""
    p = Path(path).resolve()
    for bad in (GAME_ROOT,):
        try:
            p.relative_to(bad.resolve())
            raise EvalWriteError(f"쓰기 금지 경로: {p.name}")
        except ValueError:
            pass
    for ok in (Path(root).resolve(), DOCS_EVAL.resolve()):
        try:
            p.relative_to(ok)
            return p
        except ValueError:
            continue
    raise EvalWriteError(f"평가 루트 밖 쓰기 거부: {p.name}")


def write_json(path, obj, root: Path) -> Path:
    p = guard_eval_write(path, root)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)
    return p


@contextmanager
def file_lock(path: Path, timeout: float = 30.0, stale: float = 120.0):
    """여러 프로세스(에이전트)가 같은 평가 루트에 동시에 쓸 때의 잠금. <파일>.lock 을 O_EXCL 로 만든다.
    stale 초보다 오래된 잠금은 죽은 프로세스의 것으로 보고 지운다."""
    lock = Path(str(path) + ".lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.monotonic()
    while True:
        try:
            fd = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except (FileExistsError, PermissionError):   # Windows: 지우는 중인 파일은 PermissionError
            try:
                if time.time() - lock.stat().st_mtime > stale:
                    lock.unlink()
                    continue
            except OSError:
                pass
            if time.monotonic() - t0 > timeout:
                raise TimeoutError(f"잠금 대기 시간 초과: {lock.name}")
            time.sleep(0.05)
    try:
        yield
    finally:
        os.close(fd)
        for _ in range(50):
            try:
                lock.unlink()
                break
            except FileNotFoundError:
                break
            except PermissionError:   # 백신 검사 등이 잠깐 잡고 있을 때
                time.sleep(0.02)


def append_jsonl(path, obj, root: Path) -> Path:
    """한 줄 추가(잠금 안에서). 기존 줄은 다시 쓰지 않는다."""
    p = guard_eval_write(path, root)
    p.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(obj, ensure_ascii=False) + "\n"
    with file_lock(p):
        with p.open("a", encoding="utf-8") as f:
            f.write(line)
            f.flush()
            os.fsync(f.fileno())
    return p


# ---------------------------------------------------------------- 인프라 오류
INFRA_INVALID_RATIO = 0.10   # 인프라 오류로 뺀 문항이 이 비율을 넘으면 그 실행은 무효


def is_infra_error(row: dict) -> bool:
    """답 품질이 아니라 환경(CLI 기동 지연 등) 때문에 실패한 실행인가.
    조건: 실패, 모델 단계 멈춤(stalled.phase == "model"), 첫 출력(first_output 마크) 없음, 비용 없음.
    도구 단계 멈춤이나 답을 쓰기 시작한 뒤(first_output 있음) 멈춘 것은 인프라 오류가 아니다."""
    if row.get("ok") or row.get("skipped"):
        return False
    st = row.get("stalled") if isinstance(row.get("stalled"), dict) else {}
    if row.get("error") != "stalled" or st.get("phase") != "model":
        return False
    if any(isinstance(m, dict) and m.get("name") == "first_output" for m in row.get("marks") or []):
        return False
    return row.get("cost_usd") is None


# ---------------------------------------------------------------- 문항 세트 어댑터
def _first(d: dict, *keys, default=None):
    for k in keys:
        if k in d and d[k] not in (None, ""):
            return d[k]
    return default


def _norm_checks(raw) -> list[dict]:
    out = []
    for i, c in enumerate(raw or [], 1):
        if isinstance(c, str):
            c = {"desc": c}
        if not isinstance(c, dict):
            continue
        desc = str(_first(c, "desc", "text", "check", default="")).strip()
        if not desc:
            continue
        out.append({"id": str(_first(c, "id", default=f"c{i}")), "type": str(_first(c, "type", "kind", default="semantic")),
                    "desc": desc})
    return out


def _norm_needs(raw) -> list[str]:
    if isinstance(raw, str):
        raw = [raw]
    return [str(x).strip() for x in raw or [] if str(x).strip()]


def normalize_question(q: dict, profiles: dict) -> dict:
    """세트 파일의 문항 하나를 러너·채점기가 쓰는 형태로. 필드 이름 차이는 여기서 흡수한다."""
    qid = str(_first(q, "id", "qid"))
    prof = _first(q, "profile_data")
    pname = _first(q, "profile")
    if isinstance(pname, dict):
        prof, pname = pname, None
    if prof is None and pname is not None:
        prof = profiles.get(pname)
    if prof is None:
        raise ValueError(f"{qid}: 프로필 없음")
    try:
        diff = int(_first(q, "difficulty", "diff", "level_of_difficulty", default=2))
    except (TypeError, ValueError):
        diff = 2
    return {"id": qid, "category": str(_first(q, "category", "cat", default="other")),
            "difficulty": diff, "question": str(_first(q, "question", "q", "text")),
            "profile_name": pname, "profile": prof, "state": dict(_first(q, "state", default={}) or {}),
            "needs": _norm_needs(_first(q, "needs", "needs_tools", default=[])),
            "checks": _norm_checks(_first(q, "checks", "must", default=[])),
            "source": _first(q, "source"), "expected_gap": _first(q, "expected_gap"),
            "thread": _first(q, "thread")}      # 선택: 스레드 메모리 주입(이전 턴 해석이 새 질문을 굳히는지 보는 문항). 서비스의 assemble() 결과와 같은 형식


def load_set(path=None) -> dict:
    """{path, hash, meta, questions:[정규화 문항]}. 경로가 없으면 eval_capability.json, 그것도 없으면 합성 샘플."""
    p = Path(path) if path else (SET_DEFAULT if SET_DEFAULT.is_file() else SET_SAMPLE)
    raw_bytes = p.read_bytes()
    doc = json.loads(raw_bytes.decode("utf-8"))
    if isinstance(doc, list):
        doc = {"questions": doc}
    profiles = doc.get("profiles") or {}
    qs = [normalize_question(q, profiles) for q in doc.get("questions") or []]
    ids = [q["id"] for q in qs]
    if len(ids) != len(set(ids)):
        raise ValueError("문항 id 중복")
    prefix = set_prefix(p)
    for q in qs:
        q["split"] = split_of(q["id"])
        q["key"] = f"{prefix}:{q['id']}"     # 다른 문항 체계(온톨로지 CQ-001~198)와 id 가 겹치지 않게
    return {"path": p, "prefix": prefix, "hash": hashlib.sha256(raw_bytes).hexdigest()[:12],
            "meta": {k: v for k, v in doc.items() if k not in ("questions", "profiles")}, "questions": qs}


def set_prefix(path) -> str:
    """결과·이력 키 접두: eval_capability.json → cap, eval_capability.sample.json → cap-sample, 그 밖은 파일 이름."""
    name = Path(path).name
    if name == "eval_capability.json":
        return "cap"
    if name == "eval_capability.sample.json":
        return "cap-sample"
    return re.sub(r"[^A-Za-z0-9_-]", "-", Path(path).stem)[:32]


def split_of(qid: str) -> str:
    """문항 id 해시로 고정 분할: 약 70% dev, 30% holdout. 세트가 바뀌어도 같은 id 는 같은 쪽."""
    h = int(hashlib.sha256(("wowf-eval-split:" + qid).encode("utf-8")).hexdigest()[:8], 16)
    return "dev" if h % 100 < 70 else "holdout"


def select(questions: list, ids=None, category=None, split="all") -> list:
    out = list(questions)
    if ids:
        want = {x.strip() for x in (ids.split(",") if isinstance(ids, str) else ids) if x.strip()}
        out = [q for q in out if q["id"] in want or q.get("key") in want]
    if category:
        cats = {x.strip() for x in category.split(",") if x.strip()}
        out = [q for q in out if q["category"] in cats or q["category"].split(":")[0] in cats]
    if split in ("dev", "holdout"):
        out = [q for q in out if q["split"] == split]
    return out


def git_info() -> dict:
    def run(*a):
        try:
            return subprocess.run(["git", "-C", str(REPO), *a], capture_output=True, text=True, timeout=10).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            return ""
    st = run("status", "--porcelain", "--untracked-files=no")
    return {"commit": run("rev-parse", "--short=10", "HEAD") or None, "branch": run("rev-parse", "--abbrev-ref", "HEAD") or None,
            "dirty": bool(st)}


_TAG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,63}$")


def valid_tag(tag: str) -> str:
    if not isinstance(tag, str) or not _TAG_RE.match(tag):
        raise ValueError("tag 는 영문, 숫자, _.- 로 64자 이하")
    return tag
