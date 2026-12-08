"""바탕화면·시작 메뉴 바로가기와 아이콘(`.ico`)의 계획, 만들기, 제거, 점검(docs/36c 8절). `wask install`, `wask uninstall`, `wask doctor` 가 쓴다.
Windows 는 바탕화면과 시작 메뉴의 `.lnk`, macOS 는 바탕화면의 `와스크.command` 하나다(`launcher` 가 OS 로 한 번 고른다. 기록 모양과 제거 규칙은 같다).

이 모듈은 계산과 파일 동작만 하고 출력하지 않는다(문구는 cli.py). **서비스 실행 경로(`wask serve`, 감사 훅이 걸리는 경로)는 이 모듈을 가져오지 않는다.**
자식 프로세스(PowerShell)는 이 모듈의 `_ps` 한 곳에서만, 설치·제거 명령이 부를 때만 띄운다(`subprocess` 는 그 안에서 늦게 가져온다). macOS 쪽은 자식 프로세스 없이 파일만 읽고 쓴다.

규칙 `[설계 판단]`(Windows `.lnk`. macOS `.command` 는 `CommandLauncher` 에 적는다):
- `.lnk` 는 PowerShell `WScript.Shell` COM 으로 만든다(새 의존 없음). 바탕화면과 시작 메뉴 프로그램 폴더는 셸 API(`[Environment]::GetFolderPath`)로 얻는다
  (OneDrive 로 옮겨진 바탕화면 대비). 대상은 `waskw.exe`(`wask.exe` 와 같은 폴더), 작업 폴더는 사용자 데이터 폴더, 아이콘은 사용자 데이터 폴더로 복사한 `.ico` 다.
- 만들 때는 덮어쓰지 않는다. 같은 이름의 것이 있으면 (1) 같은 대상이면 건너뛰고(같음), (2) 연결 기록에 있는 우리 바로가기이고 대상이 기록과 같으면(건드린 적 없음) 다시 만들고,
  (3) 그 밖에는 남의 것으로 보고 그 바로가기만 건드리지 않는다.
- 제거는 연결 기록에 있는 것만, 이름이 `와스크.lnk` 이고 위치가 기록한 폴더 바로 아래이며 지금도 연결이 아닌 보통 파일이고 지금 대상이 기록한 대상과 같을 때 `os.remove` 로 파일 하나만 지운다.
  폴더, 연결, 남의 바로가기, 기록에 없는 것은 건드리지 않는다. `.ico` 는 기록에 있고 이 설치의 사용자 데이터 폴더 `wask.ico` 이며 남은 바로가기가 없을 때만 지운다.
"""
from __future__ import annotations

import base64
import os
import shlex
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

from wask.addon_link import is_link, same_path
from wask.host import DARWIN, host_for

LNK_NAME = "와스크.lnk"                     # 만드는 바로가기의 파일 이름(정식 변형만)
COMMAND_NAME = "와스크.command"             # macOS: 바탕화면에 두는 시작 파일(Finder 에서 두 번 누르면 터미널이 bash 로 연다)
ICO_NAME = "wask.ico"                       # 원본(대시보드 폴더)과 사용자 데이터 폴더 안 사본의 이름
WINDOW_EXE = "waskw.exe"                    # 창 시작 파일(`wask.exe` 와 같은 폴더)
MAC_WINDOW_EXE = "waskw"                    # macOS 의 창 시작 파일(`wask` 와 같은 `bin` 폴더)
DESCRIPTION = "와스크(Wask): WoW Forever 질문 도우미"
KINDS = ("desktop", "programs")             # 바탕화면, 시작 메뉴 프로그램 폴더
KIND_LABEL = {"desktop": "바탕화면", "programs": "시작 메뉴"}
PS_TIMEOUT = 30                             # 초
_CREATE_NO_WINDOW = 0x08000000
COMMAND_HEAD = "#!/bin/bash\n"
COMMAND_MAX_BYTES = 4096                    # 이보다 큰 `.command` 는 우리가 쓴 것이 아니다


class ShortcutError(RuntimeError):
    """사용자에게 그대로 보일 수 있는 오류(PowerShell 없음·실패, 위치를 얻지 못함 등)."""


# ---------------------------------------------------------------- OS 별 바로가기의 모양
class LnkLauncher:
    """Windows: 바탕화면과 시작 메뉴의 `.lnk`. 위치·읽기·만들기는 아래 PowerShell 함수를 부를 때마다 이름으로 찾는다(시험이 그 함수들을 바꿔 끼운다)."""
    file_name, exe_name, kinds = LNK_NAME, WINDOW_EXE, KINDS

    def folders(self) -> dict:
        return known_folders()

    def read(self, paths_) -> list:
        return read_targets(paths_)

    def create(self, paths_, target, cwd, icon) -> None:
        create_lnks(paths_, target, cwd, icon)


class CommandLauncher:
    """macOS: 바탕화면의 `와스크.command` 하나(시작 메뉴에 해당하는 것은 만들지 않는다). 내용은 `#!/bin/bash` 와 창 시작 파일을 `exec` 하는 한 줄이고
    경로는 `shlex.quote` 로 감싸 셸이 아무것도 펼치지 않는다. 실행 권한(0755)을 준다. 대상은 이 모양 그대로인 파일에서만 읽는다(그 밖은 남의 파일).
    작업 폴더와 아이콘은 파일에 넣지 않는다(`.ico` 는 기록 모양을 Windows 와 같게 두려고 복사만 한다). `desktop` 은 시험이 주입하는 자리다(기본 `~/Desktop`)."""
    file_name, exe_name, kinds = COMMAND_NAME, MAC_WINDOW_EXE, ("desktop",)

    def __init__(self, desktop=None):
        self.desktop = desktop

    def folders(self) -> dict:
        p = Path(self.desktop) if self.desktop is not None else Path.home() / "Desktop"
        if not p.is_absolute() or not p.is_dir():
            raise ShortcutError(f"바탕화면 폴더를 찾지 못했습니다({p})")
        return {"desktop": p}

    def read(self, paths_) -> list:
        return [command_target(p) for p in paths_]

    def create(self, paths_, target, cwd, icon) -> None:
        for p in paths_:
            write_command(p, target)


LNK = LnkLauncher()


def launcher(host=None):
    """이 OS 의 바로가기 모양. OS 로 가르는 곳은 여기 하나다(macOS 밖은 Windows 모양이고, Windows 도 아니면 PowerShell 단계가 ShortcutError 로 멈춘다)."""
    return CommandLauncher() if (host or host_for()).id == DARWIN else LNK


# ---------------------------------------------------------------- 대상, 아이콘 원본
def window_exe(executable=None, host=None) -> Path | None:
    """창 시작 파일(Windows `waskw.exe`, macOS `waskw`): 실행 중인 인터프리터와 같은 폴더(uv 도구 환경의 `Scripts`·`bin`, `wask` 가 있는 곳). 없으면 None.
    시험이 위치를 주입하는 자리다(`sys.executable` 대신 `executable`)."""
    exe = Path(executable or sys.executable).parent / launcher(host).exe_name
    return exe if exe.is_file() else None


def folders(host=None) -> dict:
    """{종류: 폴더}: 이 OS 에서 바로가기를 둘 곳(읽기만 한다). 얻지 못하면 ShortcutError."""
    return launcher(host).folders()


def icon_source(paths) -> Path:
    """패키지에 실린 `.ico`(대시보드 폴더에 같이 있다. wheel 은 `wask/resources/dashboard/`)."""
    return Path(paths.dashboard_dir) / ICO_NAME


def icon_dest(paths) -> Path:
    """바로가기가 쓰는 아이콘 경로: 사용자 데이터 폴더 안(패키지 폴더의 파일은 갱신 때 교체된다)."""
    return Path(paths.write_root) / ICO_NAME


# ---------------------------------------------------------------- PowerShell (이 모듈의 유일한 자식 프로세스)
# 값은 환경 변수로 받고 결과는 줄마다 `=` + UTF-8 의 base64 로 낸다(콘솔 코드 페이지와 따옴표·한글 경로 문제를 피한다). 스크립트는 한 줄이고 작은따옴표만 쓴다.
_SCRIPT = (
    "$ErrorActionPreference='Stop';"
    "function Out-B64([string]$s){[Console]::Out.WriteLine('='+[Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($s)))};"
    "$m=$env:WASK_PS_MODE;"
    "if($m -eq 'folders'){Out-B64([Environment]::GetFolderPath('Desktop'));Out-B64([Environment]::GetFolderPath('Programs'))}"
    "elseif($m -eq 'read'){$sh=New-Object -ComObject WScript.Shell;"
    "foreach($p in $env:WASK_LNK_PATHS.Split('|')){$t='';"
    "try{if(Test-Path -LiteralPath $p -PathType Leaf){$t=[string]$sh.CreateShortcut($p).TargetPath}}catch{$t=''};Out-B64 $t}}"
    "elseif($m -eq 'create'){$sh=New-Object -ComObject WScript.Shell;"
    "foreach($p in $env:WASK_LNK_PATHS.Split('|')){$l=$sh.CreateShortcut($p);"
    "$l.TargetPath=$env:WASK_LNK_TARGET;$l.WorkingDirectory=$env:WASK_LNK_CWD;$l.IconLocation=$env:WASK_LNK_ICON+',0';"
    "$l.Description=$env:WASK_LNK_DESC;$l.Save();Out-B64 'ok'}}"
)


def powershell_exe() -> str:
    """Windows PowerShell 5.1(모든 Windows 에 있다). PATH 에서 찾지 않고 시스템 폴더(`SystemRoot`)의 것만 쓴다. 없으면 ShortcutError(바로가기 단계가 사실 문장과 함께 건너뛴다)."""
    root = os.environ.get("SystemRoot") or os.environ.get("windir")
    p = Path(root) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe" if root else None
    if p is None or not p.is_file():
        raise ShortcutError("시스템 폴더에서 Windows PowerShell 을 찾지 못했습니다(SystemRoot 환경 변수와 System32\\WindowsPowerShell 확인)")
    return str(p)


def _ps(mode: str, extra: dict | None = None, run=None) -> list:
    """PowerShell 한 번 실행하고 `=` 줄의 값을 디코드해 돌려준다. 실패하면 ShortcutError. 실행 정책 우회 옵션이나 인코드한 명령은 쓰지 않는다(-Command 에 한 줄)."""
    if os.name != "nt":
        raise ShortcutError("바로가기는 Windows 에서만 만듭니다")
    import subprocess
    run = run or subprocess.run
    env = dict(os.environ)
    env.update(extra or {})
    env["WASK_PS_MODE"] = mode
    exe = powershell_exe()
    try:
        r = run([exe, "-NoProfile", "-NonInteractive", "-NoLogo", "-Command", _SCRIPT],
                capture_output=True, timeout=PS_TIMEOUT, env=env, stdin=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", _CREATE_NO_WINDOW))
    except subprocess.TimeoutExpired as ex:
        raise ShortcutError(f"PowerShell 이 {PS_TIMEOUT}초 안에 끝나지 않았습니다") from ex
    except OSError as ex:
        raise ShortcutError(f"PowerShell 을 실행하지 못했습니다: {ex}") from ex
    if r.returncode != 0:
        err = (r.stderr or b"").decode("utf-8", "replace").strip().splitlines()
        raise ShortcutError(f"PowerShell 종료 코드 {r.returncode}" + (f": {err[0][:160]}" if err else ""))
    try:
        return [base64.b64decode(x[1:]).decode("utf-8") for x in (r.stdout or b"").decode("ascii", "replace").splitlines() if x.startswith("=")]
    except ValueError as ex:
        raise ShortcutError(f"PowerShell 출력을 읽지 못했습니다: {ex}") from ex


def known_folders() -> dict:
    """{'desktop': Path, 'programs': Path}: 셸 API 가 알려 주는 현재 사용자의 바탕화면과 시작 메뉴 프로그램 폴더(읽기만 한다). 폴더가 없거나 비면 ShortcutError."""
    vals = _ps("folders")
    if len(vals) != len(KINDS):
        raise ShortcutError("바탕화면과 시작 메뉴 위치를 얻지 못했습니다")
    out = {}
    for kind, v in zip(KINDS, vals):
        p = Path(v)
        if not v or not p.is_absolute() or not p.is_dir():
            raise ShortcutError(f"{KIND_LABEL[kind]} 폴더를 찾지 못했습니다({v or '빈 값'})")
        out[kind] = p
    return out


def read_targets(paths_) -> list:
    """각 `.lnk` 의 대상 경로(읽기만 한다). 파일이 없거나 바로가기가 아니면 None. 확인하지 못하면 ShortcutError."""
    paths_ = [str(p) for p in paths_]
    if not paths_:
        return []
    vals = _ps("read", {"WASK_LNK_PATHS": "|".join(paths_)})
    if len(vals) != len(paths_):
        raise ShortcutError("바로가기의 대상을 읽지 못했습니다")
    return [v or None for v in vals]


def create_lnks(paths_, target, cwd, icon) -> None:
    """`.lnk` 를 만든다(같은 이름이 있으면 덮어쓰므로 호출하는 쪽이 계획에서 거른다). 실패하면 ShortcutError."""
    paths_ = [str(p) for p in paths_]
    if not paths_:
        return
    vals = _ps("create", {"WASK_LNK_PATHS": "|".join(paths_), "WASK_LNK_TARGET": str(target), "WASK_LNK_CWD": str(cwd),
                          "WASK_LNK_ICON": str(icon), "WASK_LNK_DESC": DESCRIPTION})
    if len(vals) != len(paths_):
        raise ShortcutError("바로가기를 모두 만들지 못했습니다")


# ---------------------------------------------------------------- macOS `.command` (자식 프로세스 없음)
def command_text(target) -> str:
    return f"{COMMAND_HEAD}exec {shlex.quote(str(target))}\n"


def command_target(path) -> str | None:
    """`command_text` 모양 그대로인 파일이면 그 대상, 아니면 None(없음, 읽지 못함, 남의 파일)."""
    try:
        with open(path, "rb") as fh:
            raw = fh.read(COMMAND_MAX_BYTES + 1)
        text = raw.decode("utf-8")
        args = shlex.split(text[len(COMMAND_HEAD) + len("exec "):]) if text.startswith(COMMAND_HEAD + "exec ") else []
    except (OSError, UnicodeDecodeError, ValueError):
        return None
    return args[0] if len(raw) <= COMMAND_MAX_BYTES and len(args) == 1 and command_text(args[0]) == text else None


def write_command(path, target) -> None:
    """`.command` 를 임시 파일에 쓰고 실행 권한을 준 뒤 교체한다(같은 이름이 있으면 덮어쓰므로 호출하는 쪽이 계획에서 거른다)."""
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(command_text(target), encoding="utf-8", newline="\n")
    os.chmod(tmp, 0o755)
    os.replace(tmp, path)


# ---------------------------------------------------------------- 아이콘 복사
def copy_icon(src, dst) -> bool:
    """`.ico` 를 사용자 데이터 폴더로 복사한다(임시 파일에 쓴 뒤 교체). 이미 같은 내용이면 쓰지 않고 False. 연결이나 폴더가 이름을 차지하면 ShortcutError."""
    src, dst = Path(src), Path(dst)
    if not src.is_file():
        raise ShortcutError(f"아이콘 원본이 없습니다: {src}")
    if os.path.lexists(dst):
        if is_link(dst) or not dst.is_file():
            raise ShortcutError(f"아이콘 자리에 연결이나 폴더가 있어 복사하지 않습니다: {dst}")
        if dst.read_bytes() == src.read_bytes():
            return False
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + ".tmp")
    shutil.copyfile(src, tmp)
    os.replace(tmp, dst)
    return True


# ---------------------------------------------------------------- 연결 기록의 `shortcuts` 항목
# {"icon": "<.ico 경로>", "files": [{"kind": "desktop|programs", "path": "<.lnk>", "folder": "<기록한 폴더>", "target": "<waskw.exe>"}]}
def record_files(sc: dict | None) -> list:
    return list(sc["files"]) if sc else []


def make_record(icon, files) -> dict | None:
    """기록할 항목. 바로가기가 하나도 없으면 None(`.ico` 만 남기지 않는다)."""
    files = sorted(files, key=lambda x: (x["kind"], x["path"]))
    return {"icon": str(icon), "files": files} if files else None


def _entry(kind, path, folder, target) -> dict:
    return {"kind": kind, "path": str(path), "folder": str(folder), "target": str(target)}


# ---------------------------------------------------------------- 설치 계획
@dataclass(frozen=True)
class LnkItem:
    kind: str
    path: Path
    folder: Path
    state: str          # new | same | stale | conflict
    detail: str = ""


def plan_install(folders: dict, exe, sc: dict | None, host=None) -> list:
    """각 위치의 현재 상태(읽기만 한다). new: 없음. same: 이미 같은 대상. stale: 기록에 있는 우리 것인데 대상이 옮겨졌고 건드린 적이 없어 다시 만든다.
    conflict: 남의 것(연결·폴더, 다른 대상, 기록에 없는 다른 대상)이라 건드리지 않는다."""
    lk = launcher(host)
    rec = {os.path.normcase(os.path.abspath(x["path"])): x for x in record_files(sc)}
    items, existing = [], []
    for kind in lk.kinds:
        folder = Path(folders[kind])
        p = folder / lk.file_name
        if not os.path.lexists(p):
            items.append(LnkItem(kind, p, folder, "new"))
        elif is_link(p) or not p.is_file():
            items.append(LnkItem(kind, p, folder, "conflict", f"연결이나 폴더가 이미 있습니다: {p}"))
        else:
            items.append(None)
            existing.append((len(items) - 1, kind, p, folder))
    if existing:
        targets = lk.read([p for _, _, p, _ in existing])
        for (i, kind, p, folder), t in zip(existing, targets):
            r = rec.get(os.path.normcase(os.path.abspath(p)))
            if t is not None and same_path(t, exe):
                items[i] = LnkItem(kind, p, folder, "same")
            elif r is not None and t is not None and same_path(t, r["target"]):
                items[i] = LnkItem(kind, p, folder, "stale", f"{p} -> {t}")
            else:
                items[i] = LnkItem(kind, p, folder, "conflict", f"이미 다른 바로가기나 파일이 있습니다: {p}" + (f" -> {t}" if t else ""))
    return items


def apply_install(items, exe, src_icon, dst_icon, cwd, prior: dict | None, save, host=None) -> dict | None:
    """계획대로 만든다. 만들기 전에 기록부터 쓰고(`save(record_or_None)`) 만든 뒤 확인한 것만 남긴 기록을 다시 쓴다(중간에 멈춰도 만든 것이 기록에 있다).
    돌려주는 값은 최종 기록. 아이콘 복사와 바로가기 만들기가 실패하면 ShortcutError(그때까지의 기록은 이미 쓰였다)."""
    lk = launcher(host)
    todo = [it for it in items if it.state in ("new", "stale")]
    same = [it for it in items if it.state == "same"]
    if not todo and not same:
        return prior
    norm = lambda p: os.path.normcase(os.path.abspath(str(p)))
    mine = {norm(it.path) for it in items}
    old = {norm(x["path"]): x for x in record_files(prior)}
    keep = [x for x in record_files(prior) if norm(x["path"]) not in mine]       # 이번 계획 밖의 이전 기록(바탕화면이 옮겨진 경우 등)
    base = keep + [_entry(it.kind, it.path, it.folder, exe) for it in same]
    intent = list(base)
    for it in todo:
        r = old.get(norm(it.path))
        # 다시 만들기 전에는 이전 기록을 둔다(파일의 대상이 아직 이전 것이다). 새로 만드는 것은 만들다 멈춰도 지울 수 있게 먼저 적는다
        intent.append(r if it.state == "stale" and r is not None else _entry(it.kind, it.path, it.folder, exe))
    save(make_record(dst_icon, intent))
    copy_icon(src_icon, dst_icon)
    err = None
    if todo:
        try:
            lk.create([it.path for it in todo], exe, cwd, dst_icon)
        except (ShortcutError, OSError) as ex:
            err = ex
    final, made = list(base), 0
    try:
        got = lk.read([it.path for it in todo]) if todo else []
    except ShortcutError:
        got = [None] * len(todo)
    for it, t in zip(todo, got):
        r = old.get(norm(it.path))
        if t is not None and same_path(t, exe):
            made += 1
            final.append(_entry(it.kind, it.path, it.folder, exe))
        elif it.state == "stale" and r is not None:
            final.append(r)
        elif it.state == "new" and os.path.isfile(it.path) and not is_link(it.path):
            final.append(_entry(it.kind, it.path, it.folder, exe))     # 방금 만들어 파일은 있는데 대상을 읽어 확인하지 못했다: 기록에 둔다(제거 때 대상을 다시 확인한다)
    rec = make_record(dst_icon, final)
    save(rec)
    if err is not None:
        raise err
    if made != len(todo):
        raise ShortcutError("만든 바로가기를 확인하지 못한 것이 있습니다")
    return rec


# ---------------------------------------------------------------- 제거 계획
@dataclass(frozen=True)
class RemoveItem:
    path: Path
    state: str          # remove | absent | skip
    detail: str = ""


def plan_uninstall(sc: dict | None, host=None) -> list:
    """기록에 있는 바로가기만 본다. remove: 지운다. absent: 이미 없다(기록에서 뺀다). skip: 건드리지 않는다(이유를 단다, 기록에 남긴다).
    지우는 조건: 이름이 이 OS 의 바로가기 이름(`와스크.lnk`, macOS `와스크.command`)이고, 위치가 기록한 폴더 바로 아래이고, 지금 연결이 아닌 보통 파일이고,
    지금 대상이 기록한 대상과 같다. 대상을 읽지 못하면(PowerShell 오류) 모두 건드리지 않는다."""
    lk = launcher(host)
    items, cand = [], []
    for x in record_files(sc):
        p = Path(x["path"])
        if x["kind"] not in lk.kinds or p.name != lk.file_name:
            items.append(RemoveItem(p, "skip", "이 도구가 만드는 이름이나 종류가 아니라 건드리지 않습니다"))
        elif not x["folder"] or not same_path(p.parent, x["folder"]):
            items.append(RemoveItem(p, "skip", "기록한 바탕화면·시작 메뉴 폴더 안이 아니라 건드리지 않습니다"))
        elif not os.path.lexists(p):
            items.append(RemoveItem(p, "absent"))
        elif is_link(p) or not p.is_file():
            items.append(RemoveItem(p, "skip", "연결이나 폴더라 건드리지 않습니다"))
        else:
            items.append(None)
            cand.append((len(items) - 1, p, x))
    if cand:
        try:
            targets = lk.read([p for _, p, _ in cand])
        except ShortcutError as ex:
            targets = None
            why = f"바로가기의 대상을 확인하지 못해 건드리지 않습니다({ex})"
        for k, (i, p, x) in enumerate(cand):
            if targets is None:
                items[i] = RemoveItem(p, "skip", why)
            elif targets[k] is None or not same_path(targets[k], x["target"]):
                items[i] = RemoveItem(p, "skip", f"기록한 대상과 달라(남의 바로가기) 건드리지 않습니다: {p}" + (f" -> {targets[k]}" if targets[k] else ""))
            else:
                items[i] = RemoveItem(p, "remove")
    return items


def apply_uninstall(items) -> tuple:
    """remove 항목의 파일 하나씩만 지운다(`os.remove`). 지우기 직전에 연결이 아닌 보통 파일인지 다시 확인한다. 하나가 실패해도(읽기 전용 속성 등.
    속성을 풀어서 지우지 않는다) 나머지를 계속 지운다. (지운 개수, [(경로, OSError)])."""
    n, failed = 0, []
    for it in items:
        if it.state == "remove" and os.path.isfile(it.path) and not is_link(it.path):
            try:
                os.remove(it.path)
                n += 1
            except OSError as ex:
                failed.append((str(it.path), ex))
    return n, failed


def done_paths(items) -> set:
    """제거를 마친 것: 이미 없던 것, 지금 사라진 것."""
    return {os.path.normcase(os.path.abspath(it.path)) for it in items if it.state == "absent" or (it.state == "remove" and not os.path.lexists(it.path))}


def plan_icon(sc: dict | None, paths) -> tuple:
    """(상태, 설명): `.ico` 를 지울지. 기록에 있고 이 설치의 사용자 데이터 폴더 `wask.ico` 이며 연결이 아닌 보통 파일이면 remove, 없으면 absent, 그 밖에는 skip."""
    if not sc or not sc.get("icon"):
        return "absent", ""
    p = Path(sc["icon"])
    if not same_path(p, icon_dest(paths)):
        return "skip", "기록한 아이콘이 이 설치의 사용자 데이터 폴더의 wask.ico 가 아니라 건드리지 않습니다"
    if not os.path.lexists(p):
        return "absent", ""
    if is_link(p) or not p.is_file():
        return "skip", "아이콘 자리가 연결이나 폴더라 건드리지 않습니다"
    return "remove", ""


def remove_icon(sc: dict | None, paths) -> bool:
    """`.ico` 를 지운다(`plan_icon` 이 remove 일 때만, 파일 하나만 `os.remove`). 지웠으면 True."""
    if plan_icon(sc, paths)[0] != "remove":
        return False
    os.remove(sc["icon"])
    return True


def remaining(sc: dict | None, done: set) -> dict | None:
    """제거 뒤의 기록: 마친 바로가기는 빼고 남은 것은 둔다. 남은 바로가기가 없으면 None(아이콘만 기록에 남기지 않는다)."""
    left = [x for x in record_files(sc) if os.path.normcase(os.path.abspath(x["path"])) not in done]
    return make_record(sc["icon"], left) if left else None


# ---------------------------------------------------------------- 점검(wask doctor, 읽기만, 자식 프로세스 없음)
def inspect(sc: dict | None, paths) -> tuple:
    """(상태, 설명): ok | warn. 바로가기가 기록에 없으면 ok(선택 기능). 기록에 있으면 각 파일, 대상 창 시작 파일, 아이콘이 있는지만 본다(대상 내용은 읽지 않는다)."""
    files = record_files(sc)
    if not files:
        return "ok", "만들지 않았습니다"
    miss = [x["path"] for x in files if not os.path.isfile(x["path"])]
    targets = sorted({x["target"] for x in files})
    gone = [t for t in targets if not os.path.isfile(t)]
    ico = Path(sc["icon"])
    problems = []
    if miss:
        problems.append(f"바로가기 파일이 없음 {len(miss)}개(예: {miss[0]})")
    if gone:
        problems.append(f"대상 시작 파일이 없음({gone[0]})")
    if not ico.is_file():
        problems.append(f"아이콘이 없음({ico})")
    if problems:
        return "warn", f"기록한 바로가기 {len(files)}개 중 문제: " + ", ".join(problems)
    return "ok", f"바로가기 {len(files)}개({', '.join(KIND_LABEL[k] for k in KINDS if any(x['kind'] == k for x in files))})와 아이콘({ico})이 있습니다"
