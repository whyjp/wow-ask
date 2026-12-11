"""WowAskService(정식) / WowAskService-dev(dev) 백엔드 서비스 (docs/11 7절). 표준 라이브러리만.

    wask serve --game-root "C:\\World of Warcraft\\_forever_"                 # 설치 환경(기본 변형 prod)
    python -X utf8 -m wask serve --game-root "C:\\World of Warcraft\\_forever_"  # 개발 체크아웃(tools/wowf_ask 폴더에서, 기본 변형 dev)
    python -X utf8 -m wask serve --no-claude --fake-delay 3                   # 가짜 runner
    python -X utf8 -m wask serve --variant prod ...                           # 개발 체크아웃에서 정식 이름(WowAsk, WFA)으로 돌리기

General.log tail → 이 변형의 프레임(정식 WFA, dev WFD) → HELLO(슬롯 리셋) / Q(검증→캐시→claude_runner.ask, 작업 스레드 1개) / GIVEUP.
응답은 이 변형의 슬롯 윈도우 12개(`start..min(start+11, 256)`)에 원자적으로 쓴다. 정식과 dev 는 표지·슬롯·쓰기 위치·락·포트가 달라 같은 PC 에서
함께 떠도 서로의 프레임을 읽지 않고 서로의 폴더에 쓰지 않는다(docs/36c 14.6).
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import inspect
import json
import os
import queue
import re
import signal
import sys
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from wask import __version__  # noqa: E402  (제품 버전의 단일 원천. VERSION 이 이 값이다)
import wask.wask_paths as wask_paths  # noqa: E402  (경로 계층: 읽기 자원과 쓰기 데이터의 위치는 여기서만 계산한다, docs/36c 5절)
import wask.claude_runner as claude_runner  # noqa: E402  (완성본, 수정 금지)
from wask.slots import WINDOW, SlotStore, N_SLOTS  # noqa: E402
import wask.circuit as circuit  # noqa: E402
import wask.single_instance as single_instance  # noqa: E402  (변형별 단일 실행 락, docs/36c 14.6)
import wask.ports as ports  # noqa: E402  (대시보드 포트: 18000 부터 비어 있는 첫 포트, docs/36c 14.8)
import wask.service_info as service_info  # noqa: E402  (FE 가 포트를 아는 상태 파일 service.json)
import wask.service_control as service_control  # noqa: E402  (트레이가 멈춤·다시 시작·종료를 전하는 제어 파일 control.json, docs/36c 11.4)
import wask.rpc_bridge as rpc_bridge  # noqa: E402
import wask.autolink as autolink  # noqa: E402
import wask.term_yeonque as term_yeonque  # noqa: E402  (용어 '연퀘' 결정적 후처리, docs/14 40절)
import wask.attribution as attribution  # noqa: E402  (출처 하단 표시: 도구 결과에 Leatrix 값이 있을 때만)
import wask.memory as memory  # noqa: E402  (계약 26 L1 스레드 메모리)
import wask.retention as retention_mod  # noqa: E402  (계약 26.4 보관 정리)
import wask.collect as collect_mod  # noqa: E402  (계약 27 퀘스트 제목 수집)
import wask.extensions as extensions  # noqa: E402  (바깥 실행기가 붙이는 프레임 처리기·상태 보기·주기 작업. 어떤 확장도 모른다)
import wask.qhistory as qhistory  # noqa: E402  (질의 ID: 영구 기록, 로그 링, ID 해석)
import wask.persona as persona_mod  # noqa: E402  (페르소나 검수·저장, docs/11 38절)
from wask.executors.claude_cli import ClaudeCliExecutor  # noqa: E402  (답 캐시 서명의 경로 id)
import wask.connect.errors as connect_errors  # noqa: E402  (질의 오류 분류: salvage 를 건너뛰는 분류, docs/36e 2.3)
import wask.connect.limit_hold as limit_hold  # noqa: E402  (한도 도달: 신호 올리기·사용자 문구, docs/36e 2.3)
from wask.connect.runtime import Resolved  # noqa: E402  (질의별 경로 스냅샷, docs/36e 2.7)

try:  # 진행 단계·확인된 사실 (계약 22, Q 소유 progress.py). 없으면 같은 시그니처의 최소 스텁
    from wask.progress import StageTracker, facts_from_tool_result  # noqa: E402
except ImportError:  # pragma: no cover
    _STUB_MAP = (("mcp__wowlocal", "lookup", "로컬 DB 조회"), ("wowlocal", "lookup", "로컬 DB 조회"),
                 ("mcp__wowdb", "lookup", "wowdb에서 확인"), ("wowdb", "lookup", "wowdb에서 확인"),
                 ("WebSearch", "web", "웹에서 검색"), ("WebFetch", "web", "웹 페이지 확인"),
                 ("mcp__wowgame", "game", "게임에서 직접 확인"), ("wow_", "game", "게임에서 직접 확인"),
                 ("mcp__wowfstate", "state", "저장된 내 정보 확인"), ("player_", "state", "저장된 내 정보 확인"),
                 ("mcp__wowwiki", "wiki", "위키 확인"), ("StructuredOutput", "compose", "답변을 정리하는 중"))

    class StageTracker:
        def __init__(self, *_a, **_k):
            self.stage, self.label, self.n, self.steps = "plan", "질문을 분석하는 중", 0, []

        def on_event(self, ev) -> bool:
            if not isinstance(ev, dict) or ev.get("type") != "tool_use":
                return False
            name = str(ev.get("name") or "")
            for pre, st, lb in _STUB_MAP:
                if name.startswith(pre):
                    break
            else:
                st, lb = "lookup", "자료 확인"
            self.n += 1
            if (st, lb) == (self.stage, self.label):
                return True
            if self.label and self.label not in self.steps:
                self.steps = (self.steps + [self.label])[-6:]
            self.stage, self.label = st, lb
            return True

    def facts_from_tool_result(tool_name, body_text, ctx):
        return []

REPO = wask_paths.DEV_REPO                       # 개발 체크아웃의 저장소 루트(호환 이름. 경로 계산은 wask_paths.Paths)
DEFAULT_GAME_ROOT = wask_paths.DEFAULT_GAME_ROOT
MARKERS = {v: info["marker"] for v, info in wask_paths.VARIANTS.items()}   # 변형별 프레임 표지(정식 WFA, dev WFD). 서비스는 자기 변형의 표지만 읽는다(docs/36c 14.6)
FOREIGN_GRACE_S = 30          # 상대 변형의 표지만 이만큼 보이면 경고(양쪽 애드온이 함께 떠 있으면 자기 표지가 그 안에 온다)
EXIT_ALREADY_RUNNING = 3      # 같은 쓰기 위치에서 같은 서비스가 이미 실행 중
EXIT_FORGET_BUSY = 4          # --forget / --forget-thread 인데 서비스가 실행 중(서비스를 끈 뒤 실행)
EXIT_LOCK_UNAVAILABLE = 5     # 락 파일을 열 수 없다(읽기 전용 위치, 권한)
EXIT_PORT_UNAVAILABLE = 6     # 대시보드 포트를 얻지 못했다(고정 포트 사용 중, 자동 범위 소진)
ADDON_NAMES = {"prod": "WowAsk", "dev": "WowAsk-dev"}   # 변형별 짝 애드온 폴더 이름(대시보드의 애드온 연결 표시)
MARKER = MARKERS["prod"]                         # 정식 변형의 표지(호환 이름)
KINDS = ("HELLO", "Q", "GIVEUP", "PUMP", "RESET", "NAMES", "STATE", "RPC", "THREAD", "CP", "QT", "QS", "PERSONA", "SEL")   # CP/QT/QS: 계약 27, SEL: 계약 47
# 시작 훅 목록(wask.extensions). 서비스를 띄우는 바깥 실행기가 서비스를 시작하기 전에 넣고, _serve 가 서비스 객체·경로·수집 채널·로컬 DB 경로를 준비한 뒤
# hook(svc, paths, channel, db_path) 로 차례로 부른다(수집 채널이 없는 배치에서는 channel 이 None). 기본은 빈 목록이고 제품 서비스는 비어 있는 채로 뜬다.
EXTENSIONS: list = []
PID_RE = re.compile(r"^[0-9a-f]{8}$")      # 계약 17.2: UnitGUID 의 8자리 16진 해시
CAT_RE = re.compile(r"^[a-z_]{1,20}$")
WANT_MAX = 4
STATE_PARTS_MAX = 40
NAMES_MAX = 5000          # 계약 13.4: names_ko.json 상한
NAMES_PER_FRAME = 8
_NAME_KEY_RE = re.compile(r"^([siqgm])(\d{1,8})$")  # m<map> = 지역 이름 (16.3)
_CAP_RE = re.compile(r"^(wp|owm|sq|un)([01])$")
REFS_MAX = 16
HISTORY_TURNS = 4        # 계약 12.3: sid별 최근 4턴
HISTORY_A_CHARS = 400
PRESET_NAMES = {"hunt": "추천 사냥터", "growth": "다음 레벨 성장"}
FAST_TIMEOUT = 25        # 계약 20.1
DEEP_TIMEOUT = 180       # 계약 25: 전체 시간 한도 대신 하드 상한(단계별 멈춤은 러너 watchdog)
PART_POLL_SEC = 4        # 20.3: 첫 답 뒤 애드온 폴링 간격(4초, 약 10~11회)
LOCAL_FACTIONS = ("Alliance", "Horde", "Neutral")
_RACE_RE = re.compile(r"^[A-Za-z_]{2,20}$")
WINDOW_MULTI = 48        # 계약 25.4: ask 윈도우(진행·하트비트 갱신용). 프리셋/캐시 적중 단일은 WINDOW(12)
HB_SEC = 3.0             # 계약 25.3: 하트비트 최소 간격
HARD_CAP = 180           # 계약 25.1: 깊은 답 전체 하드 상한(단계별 멈춤은 러너 watchdog)
SALVAGE_TIMEOUT = 20
EVIDENCE_DIGEST_MAX = 12 * 1024
# 계약 25.1 단계별 멈춤 한도(초): 진행 중 도구 이름 접두 → (출처 라벨, 한도). 진행 도구가 없으면 모델 생성 25초
STALL_LIMITS = (("mcp__wowlocal", "로컬 DB", 8), ("mcp__wowwiki", "위키", 8), ("mcp__wowfstate", "저장된 내 정보", 8),
                ("mcp__wowdb", "wowdb", 20), ("WebSearch", "웹 검색", 25), ("WebFetch", "웹 페이지", 25),
                ("mcp__wowgame", "게임", 25))
GEN_STALL_SEC = 25
ASK_POLL_FAST_UNTIL, ASK_POLL_FAST, ASK_POLL_SLOW = 60, 4, 8   # 계약 25.4 애드온 폴링
EVIDENCE_ITEM_MAX = 64 * 1024     # 근거 검증 증거: 건당
EVIDENCE_TOTAL_MAX = 512 * 1024   # 질의당
PROGRESS_MIN_SEC = 1.5    # 계약 22: 진행 레코드 재기록 최소 간격(합침)
FACTS_MAX = 6
FALLBACK_HEAD = "시간이 걸려 답을 완성하지 못했습니다. 확인된 사실만 알려 드립니다."
BASE_POLL_SCHEDULE = (2, 12, 16, 20, 24, 28, 32, 36, 42, 50, 60)   # 4절 폴링 스케줄
POLL_SEC = 0.02
HEAD_LEN = 64
VERSION = __version__    # 제품 버전의 단일 원천은 wask.__version__ 한 곳이다(별도 값을 두지 않는다. tools/bump_version.py)
GAME_CONNECTED_SEC = 120
TTL_SEC = 7 * 86400      # 프리셋(hunt/growth)
TTL_ASK_SEC = 86400      # 자유 질문(ask)
TTL_LOW_SEC = 3600       # conf=low

# ---------------------------------------------------------------- 프레임
_UNESC = {"%25": "%", "%3B": ";", "%3D": "=", "%7C": "|", "%0A": "\n"}
_UNESC_RE = re.compile(r"%(25|3B|3D|7C|0A)", re.IGNORECASE)
_ESC = (("%", "%25"), (";", "%3B"), ("=", "%3D"), ("|", "%7C"), ("\n", "%0A"))
_QID_RE = qhistory.MSG_ID_RE   # 질의 ID `<스레드 코드>-<일련번호>` (계약 28절) 하나만 받는다


def escape_value(s: str) -> str:
    for a, b in _ESC:
        s = s.replace(a, b)
    return s


def unescape_value(s: str) -> str:
    return _UNESC_RE.sub(lambda m: _UNESC["%" + m.group(1).upper()], s)


def encode_frame(sid: str, seq: int, kind: str, fields: dict, variant: str = "prod") -> str:
    pl = ";".join(f"{escape_value(str(k))}={escape_value(str(v))}" for k, v in fields.items())
    return f"{MARKERS[variant]}{sid}|{seq}|{kind}|{pl}"


@dataclass
class Frame:
    sid: str
    seq: int
    kind: str
    payload: dict = field(default_factory=dict)
    raw_len: int = 0


def parse_frame(line: str, variant: str = "prod") -> Frame | None:
    """줄 안의 이 변형의 표지(정식 `WFA|1|`, dev `WFD|1|`)를 find로 찾아 파싱(로그 접두 무시). 상대 변형의 표지는 찾지 않는다. 형식이 틀리면 None."""
    marker = MARKERS[variant]
    i = line.find(marker)
    if i < 0:
        return None
    rest = line[i + len(marker):].rstrip("\r\n")
    parts = rest.split("|", 3)
    if len(parts) < 3:
        return None
    sid, seq_s, kind = parts[0], parts[1], parts[2]
    if kind not in KINDS or not sid:
        return None
    try:
        seq = int(seq_s)
    except ValueError:
        return None
    payload = {}
    if kind != "PUMP" and len(parts) > 3:
        for part in parts[3].split(";"):
            if "=" in part:
                k, v = part.split("=", 1)
                payload[unescape_value(k)] = unescape_value(v)
            elif part:
                payload.setdefault("_bare", []).append(unescape_value(part))
    return Frame(sid, seq, kind, payload, len(marker) + len(rest))


META_KEYS = ("zone", "subzone", "mapid", "x", "y", "xp", "xpc", "xpm", "talents", "group", "combat", "spec")


def query_input(p: dict) -> dict:
    """Q payload → claude_runner.validate_query 입력 dict (계약 9.4). 메타 검증은 validate_meta가 한다."""
    q = {k: p[k] for k in ("intent", "race", "faction", "class", "level", "locale", "text") if k in p}
    meta = {k: p[k] for k in META_KEYS if k in p and p[k] != ""}
    profs = []
    for item in (p.get("profs") or "").split(","):
        if ":" in item:
            name, skill = item.rsplit(":", 1)
            profs.append([name.strip(), skill.strip()])
    if profs:
        meta["profs"] = profs
    quests = []
    for item in (p.get("quests") or "").split("~"):
        if not item.strip():
            continue
        parts = item.split(",", 3)
        if len(parts) == 4:  # 계약 11.1: id,lv,done,title
            quests.append({"id": parts[0].strip(), "lv": parts[1].strip(), "done": parts[2].strip(),
                           "title": parts[3]})
        else:                # 제목만 있는 형식
            quests.append(item)
    if quests:
        meta["quests"] = quests
    gear = {}
    if p.get("ilvl", "") != "":
        gear["ilvl"] = p["ilvl"]
    items = [x.strip() for x in (p.get("items") or "").split(",") if x.strip()]
    if items:
        gear["items"] = items
    if gear:
        meta["gear"] = gear
    q["meta"] = meta
    return q


def key_hash(key: str | None) -> str | None:
    """캐시 키에는 지역 이름 등 메타가 들어가므로 기록에는 해시만 남긴다."""
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:10] if key else None


# ---------------------------------------------------------------- tail
class FileTail:
    """핸들을 쥐지 않는 tail. 매 poll: stat → 열기 → 읽기 → 닫기.
    재생성/절단: 파일 ID 변경, 크기 < offset, 머리 64바이트 불일치 → offset 0."""

    def __init__(self, path: Path, start_at_end: bool = True):
        self.path = Path(path)
        self.start_at_end = start_at_end
        self.offset = 0
        self.head = b""
        self.ino = None
        self.buf = b""
        self.initialized = False
        self.resets = 0

    def _reset(self):
        self.offset, self.head, self.buf = 0, b"", b""
        self.resets += 1

    def poll(self) -> list[bytes]:
        try:
            st = os.stat(self.path)
        except FileNotFoundError:
            if self.initialized and self.offset:
                self._reset()
            self.initialized = True
            return []
        except OSError:
            return []
        try:
            with open(self.path, "rb") as f:
                head = f.read(HEAD_LEN)
                if not self.initialized:
                    self.initialized, self.ino, self.head = True, st.st_ino, head
                    if self.start_at_end:
                        self.offset = st.st_size
                        return []
                if (self.ino is not None and st.st_ino and st.st_ino != self.ino) \
                        or st.st_size < self.offset or head[:len(self.head)] != self.head:
                    self._reset()
                self.ino = st.st_ino
                if len(self.head) < HEAD_LEN:
                    self.head = head
                if st.st_size <= self.offset:
                    return []
                f.seek(self.offset)
                data = f.read()
        except OSError:
            return []
        self.offset += len(data)
        self.buf += data
        if b"\n" not in self.buf:
            return []
        *lines, self.buf = self.buf.split(b"\n")
        return lines


# ---------------------------------------------------------------- 캐시 / 비용
def _atomic_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


# 답 캐시 형식 번호. 조회·저장 서명의 모양이나, 저장 전 답을 조립하는 호출 순서(_work, _tier_thread, _on_tier 가
# _attribute·_finalize 를 부르는 순서와 그 사이 조립)가 바뀌면 올린다. 후처리 함수 본문은 EPOCH_SERVICE_NAMES 로 해시된다.
# 서명은 `경로|모델|` 로 시작하고 epoch 재료는 EPOCH_FILES·EPOCH_SERVICE_NAMES 로 명시한다(docs/36a 8절).
CACHE_SCHEMA = 3

# 답 재료 목록(epoch 재료, docs/36a 8절, HN 6.5). 기준: 같은 캐시 키에서 새로 만든 답이 **저장되는 모양**을 바꿀 수 있는 파일.
# 이 파일들의 이름과 바이트가 epoch 에 들어가므로 하나라도 바뀌면 이전 지문으로 저장된 답 캐시 항목을 쓰지 않는다.
# 새 모듈을 만들면 이 목록이나 EPOCH_EXCLUDED 중 한 곳에 넣어야 한다(test_cache_route.EpochMaterialTest 가 검사).
# 패키지 밖 tools/wowf_db/quest_alts.py(localdb.quest_alts)는 재료가 아니다: 그 값(refs 의 alt)은 _addon_fields 가
# 슬롯에 쓰기 직전 사본에만 붙이고(저장본에 없다) 캐시 적중 때도 다시 계산한다. st/dx/lk/ds 도 같다.
EPOCH_FILES = (
    # 프롬프트와 질의 해석
    "wask/claude_runner.py",    # 사용자 프롬프트 조립, 질의 검증, 참조 확정(finalize_refs), 파사드
    "wask/prompts.py",               # 시스템 프롬프트·스키마 상수
    "wask/categories.py",            # 범주 하네스 문구와 범주 판정
    "wask/persona.py",               # 페르소나 블록 문구와 검수(통과한 값만 프롬프트에 들어간다)
    "wask/prefetch.py",         # 사전 조회: 결과가 프롬프트에 들어간다
    "wask/grounding.py",             # 사전 조회 계획(prefetch.plan)이 쓰는 이름 사전·일치 규칙
    # 실행기와 결과 조립
    "wask/executors/claude_cli.py",  # 인자 조립(모델·시스템 프롬프트·스키마·허용 도구)과 최종 결과 해석
    "wask/harness_run.py",      # 결과 조립(줄 자르기, 거부된 답 채택)
    "wask/harness_events.py",        # 도구 결과 이벤트의 이름 변환: 출처 표시와 참조 수집이 읽는다
    "wask/answer_clean.py",          # 답 정리
    "wask/entities.py",              # 참조 수집과 확정
    "wask/lines_clean.py",           # 줄 정리, 참조 중복 제거
    "wask/progress.py",         # 확인된 사실의 참조(facts_from_tool_result → DeepProgress.factrefs): 줄 먼저 쓰기(_on_lines)가
                                # 엔티티로 넣어 finalize_refs 뒤 refs 에 남고, deep 실패 시 그 답이 최종으로 캐시된다
    # 도구(MCP 서버와 그 계산 모듈): 도구 정의와 결과 문장이 답을 바꾼다
    "wask/local_mcp.py", "wask/rep_standing.py", "wask/stat_effects.py", "wask/xp_estimate.py", "wask/zone_xp.py", "wask/routing_geo.py",
    "wask/leveling_route.py", "wask/wowf_io.py", "wask/profiles.py",
    "wask/wiki_mcp.py", "wask/wiki.py",
    "wask/state_mcp.py",
    "wask/game_mcp.py",              # 도구 정의가 요청에 붙는다(게임 값을 실제로 쓴 답은 캐시하지 않는다)
    "wask/wowdb_proxy_mcp.py", "wask/wowdb_tools.json",
    # 저장 전 결정적 후처리가 부르는 모듈(저장본에 그대로 남는다)
    "wask/wowdb.py",            # 이름 토큰 해석(_finalize 의 resolver)
    "wask/localdb.py",               # 로컬 DB 조회: _apply_local(빈 칸 채움), _keep_quest_ids, _link_sources 의 입력
    "wask/autolink.py",              # 자동 링크(저장 때는 도구 결과에서 모은 이름을 쓴다. 꺼낼 때 다시 돌리는 것과 입력이 다르다)
    "wask/term_yeonque.py",          # 용어 '연퀘' 후처리
    "wask/attribution.py",           # 출처 표시
)

# service.py 안에서 저장 전 답을 바꾸는 이름(함수, 클래스 메서드 `클래스.메서드`, 모듈 상수). 이 원문만 epoch 에 들어간다.
# 기준: cache.put 두 곳(_work 의 단일 답, _on_tier 의 deep 답)에 이르는 경로에서 res 의 lines/refs/entities_used/src/conf/report 를
# 만들거나 바꾸는 것. 꺼낼 때 다시 적용되는 것(apply_locale·refill_ko, _addon_fields, _finish)은 넣지 않는다.
EPOCH_SERVICE_NAMES = (
    "detokenize", "_drop_empty_parens", "strip_ko", "KO_ONLY_FIELDS", "REFS_MAX",
    "FACTS_MAX",                                   # 확인된 사실 수 상한(_add_facts): factrefs 개수
    "EVIDENCE_ITEM_MAX", "EVIDENCE_TOTAL_MAX",     # 증거 보관 상한(_keep_evidence): _attribute 가 읽는 도구 결과
    "DeepProgress.feed", "DeepProgress._harvest", "DeepProgress._keep_evidence", "DeepProgress._add_facts",
    "AskService._attribute", "AskService._on_lines", "AskService._finalize", "AskService._keep_quest_ids",
    "AskService._log_quests", "AskService._link_sources", "AskService._gear", "AskService._map_index",
    "AskService._apply_local", "AskService._drop_ko_missing", "AskService._term_yeonque", "AskService.enrich_fact_ref",
)

# 재료가 아닌 모듈과 이유. 답 저장본을 바꾸지 않거나, 캐시하지 않는 경로에만 쓰이거나, 꺼낼 때 다시 적용된다.
EPOCH_EXCLUDED = {
    "wask/service.py": "파일 전체는 넣지 않는다(접수·큐·슬롯·대시보드처럼 답과 무관한 변경이 잦다). 저장 전 후처리 함수 본문은 "
                  "EPOCH_SERVICE_NAMES 로 해시되고, 호출 순서·조립이 바뀌면 CACHE_SCHEMA 를 올린다",
    "wask/executors/__init__.py": "빈 패키지 표시",
    "wask/executors/base.py": "요청·결과 형식 정의. 값은 claude_runner 가 채운다",
    "wask/watchdog.py": "멈춤 판정. 멈춘 답은 salvage 로 가고 캐시하지 않는다",
    "wask/thread_policy.py": "스레드 맥락 정책. 스레드·이력이 있는 질의는 캐시하지 않는다",
    "wask/memory.py": "스레드 메모리 저장소. 맥락 의존 질의는 캐시하지 않는다",
    "wask/api_catalog.py": "게임 API 목록. 게임 호출을 쓴 답은 캐시하지 않는다",
    "wask/api_deny_ident.json": "게임 API 거부 이름 데이터(api_catalog 가 읽는다). 게임 호출을 쓴 답은 캐시하지 않는다",
    "wask/rpc_bridge.py": "게임 호출 통로. 게임 호출을 쓴 답은 캐시하지 않는다",
    "gen_rpc_deny.py": "게임 API 거부 목록 생성 도구(개발용)",
    "wask/circuit.py": "wowdb 차단 상태 판정(시간·실패 수)",
    "wask/__init__.py": "패키지 표시와 버전 문자열(다른 우리 모듈을 import 하지 않는다)",
    "wask/__main__.py": "`python -m wask` 진입점(답 경로가 import 하지 않는다)",
    "wask/cli.py": "`wask` 명령 진입점(doctor, install, uninstall, serve). 답 경로가 import 하지 않는다",
    "wask/addon_select.py": "게임 안 구독·모델 선택(docs/36i): SEL 프레임 처리와 응답 레코드. 선택 상태를 읽고 쓸 뿐 답을 만들지 않고, 선택이 바뀌어도 서명의 경로·모델 자리(cache_route)로 구분된다",
    "wask/addon_link.py": "게임 AddOns 연결 만들기·제거·점검(`wask install`·`uninstall`·`doctor`)과 연결 기록. 서비스 실행 경로와 답 경로가 import 하지 않는다",
    "wask/shortcuts.py": "바탕화면·시작 메뉴 바로가기와 아이콘 만들기·제거·점검(`wask install`·`uninstall`·`doctor`). PowerShell 자식 프로세스를 쓰므로 서비스 실행 경로와 답 경로가 import 하지 않는다",
    "wask/datapack.py": "데이터 팩 해제와 스키마 검사. 풀린 DB 의 바이트는 DB 재료(크기·수정 시각)로 따로 들어간다",
    "wask/wask_paths.py": "경로 계산(Paths). 어느 파일을 읽고 쓰는지만 정하고 답의 내용을 만들지 않는다",
    "wask/host.py": "OS 에 묶인 동작(사용자 데이터 폴더, 앱 창, 자식 프로세스 인자, 게임 실행 확인). 답의 내용을 만들지 않는다",
    "wask/slots.py": "슬롯 파일 쓰기",
    "wask/usage.py": "구독 사용량(docs/36h): 한도 표시 데이터(창·퍼센트·리셋)와 저장소. 답을 만들지 않고 답 캐시에 들어가지 않는다",
    "wask/usage_sources.py": "구독 사용량(docs/36h) 제공자별 파서와 수집기. 질의 출력은 그대로 두고 한도 줄만 읽는다",
    "wask/usage_api.py": "`GET /api/usage`(대시보드 확장 모듈, 읽기 전용). 답 경로가 쓰지 않는다",
    "wask/single_instance.py": "단일 실행 락(같은 쓰기 위치의 서비스 하나만 실행)",
    "wask/ports.py": "대시보드 포트 선택(18000 부터 비어 있는 첫 포트)",
    "wask/service_info.py": "서비스 상태 파일 service.json(FE 가 포트를 아는 계약)",
    "wask/proc_identity.py": "프로세스 정체(생성 시각, 실행 파일 경로) 읽기. 창 정보 파일과 트레이의 종료가 쓴다. 서비스 실행 경로와 답 경로가 import 하지 않는다",
    "wask/service_control.py": "서비스 제어 파일 control.json(트레이가 멈춤·다시 시작·종료를 전한다). 멈춤 중에는 새 질의를 받지 않을 뿐 이미 접수한 질의의 답 조립은 바꾸지 않는다",
    "wask/tray.py": "트레이 아이콘(pystray 를 가두는 모듈, 지연 import). 서비스 실행 경로와 답 경로가 import 하지 않는다",
    "wask/tray_app.py": "트레이 프로세스의 동작(메뉴, 상태 줄, 창 프로세스 띄우기, 종료 순서, 첫 실행 안내). 서비스 실행 경로와 답 경로가 import 하지 않는다",
    "wask/app.py": "앱 셸(`waskw`, `wask app`): 서비스 확인·시작과 창 열기. 서비스 실행 경로와 답 경로가 import 하지 않는다",
    "wask/app_lock.py": "창 단일 인스턴스(이름 있는 뮤텍스, 열린 창 정보). 서비스 실행 경로와 답 경로가 import 하지 않는다",
    "wask/app_window.py": "pywebview 창(지연 import). 서비스 실행 경로와 답 경로가 import 하지 않는다",
    "wask/file_log.py": "파일 로그와 창 없는 프로세스의 표준 입출력 대체. 서비스 실행 경로와 답 경로가 import 하지 않는다",
    "wask/webview2.py": "WebView2 런타임 확인과 msedge 위치 찾기. 서비스 실행 경로와 답 경로가 import 하지 않는다",
    "wask/window_state.py": "창 크기·위치 저장(window.json). 서비스 실행 경로와 답 경로가 import 하지 않는다",
    "wask/qhistory.py": "질의 기록",
    "wask/retention.py": "보관 기간 정리",
    "wask/collect.py": "퀘스트 제목 수집",
    "wask/extensions.py": "서비스 확장 지점(바깥 실행기가 붙이는 프레임 처리기·상태 보기·주기 작업). 확장이 없으면 아무것도 하지 않고, 답을 만들지 않는다",
    "wask/report.py": "디버깅 리포트",
    "wask/dashboard_server.py": "대시보드",
    "wask/write_guard.py": "대시보드 쓰기 요청의 보안 판정(W1~W7, docs/22 5.2). 답 경로가 import 하지 않는다",
    "wask/settings_store.py": "설정 파일 settings.json 저장소(docs/22 4.2). 질의 경로는 연결 계층을 거쳐 selection(경로·모델)만 읽고, 그 값은 답 캐시 서명 앞부분으로 들어간다",
    "wask/audit_log.py": "쓰기 API 감사 로그 audit.jsonl(docs/22 4.7). 답 경로가 import 하지 않는다",
    "wask/connect/__init__.py": "연결 계층 패키지 표시",
    "wask/connect/routes.py": "연결 계층(docs/36e) Route 매니페스트. 경로 id 는 답 캐시 서명의 경로 자리로 들어간다(파일 바이트는 재료가 아니다)",
    "wask/connect/models.py": "연결 계층(docs/36e) 모델 단계 표. 단계를 푼 모델 id 는 답 캐시 서명에 들어간다(파일 바이트는 재료가 아니다)",
    "wask/connect/model_tiers.py": "연결 계층(docs/36e) 모델 단계와 제공자별 해석 규칙(순수 함수·표). 해석한 모델 id 는 답 캐시 서명에 들어간다(파일 바이트는 재료가 아니다)",
    "wask/connect/model_directory.py": "연결 계층(docs/36e) 제공자 모델 목록 조회·저장(model_cache.json). 질의 경로는 기다리지 않는다. 해석한 모델 id 는 서명에 들어간다(파일 바이트는 재료가 아니다)",
    "wask/connect/gate.py": "연결 계층(docs/36e) Policy Gate. 질의를 실행할지만 정하고 답의 내용을 만들지 않는다",
    "wask/connect/errors.py": "연결 계층(docs/36e) 오류 분류. 실패 결과에만 붙고 실패는 캐시하지 않는다",
    "wask/connect/limit_hold.py": "연결 계층(docs/36e 2.3) 한도 도달 처리: 신호 올리기·안내 문구·차단. 안내 답은 캐시하지 않는다",
    "wask/connect/status.py": "연결 계층(docs/36e) 로그인 상태와 인증 공급자 계약. 답의 내용을 만들지 않는다",
    "wask/connect/selection.py": "연결 계층(docs/36e) 선택 검증·적용. 고른 경로·모델은 답 캐시 서명의 앞부분으로 들어간다",
    "wask/connect/notices.py": "연결 계층(docs/36e) 고지 문안. 화면에만 쓰인다",
    "wask/connect/runtime.py": "연결 계층(docs/36e) 질의별 경로 스냅샷. 경로·모델은 서명 앞부분으로 들어가고, 하네스 호출(claude_runner.ask)은 그대로다",
    "wask/connect/api.py": "연결 계층(docs/36e) /api/providers* 처리(대시보드). 답 경로가 import 하지 않는다",
    "wask/connect/auth_url.py": "연결 계층(docs/36e) CLI 가 출력한 인증 주소의 검증·선택(claude·codex 웹 로그인 공용). 로그인 응답의 표시용 주소만 다루고 답의 내용을 만들지 않는다",
    "wask/connect/cli_locate.py": "연결 계층(docs/36e) CLI 찾기·버전. 실행 여부만 정한다",
    "wask/connect/claude_fetch.py": "연결 계층(docs/36g 5.3) 공식 claude 받기·검증·설치. 실행 파일 위치만 정하고 답의 내용을 만들지 않는다",
    "wask/connect/install_api.py": "연결 계층(docs/36g 5.3) /api/providers/claude.cli/install* 처리(대시보드). 답 경로가 import 하지 않는다",
    "wask/connect/child_env.py": "연결 계층(docs/36e) 자식 프로세스 환경(인증 변수 제거). 답의 내용을 만들지 않는다",
    "wask/connect/jobobj.py": "연결 계층(docs/36e) Job Object(프로세스 정리)",
    "wask/connect/spawn.py": "연결 계층(docs/36e) 프로세스 생성 래퍼(환경·Job Object). argv 와 출력 해석은 바꾸지 않는다",
    "wask/connect/terminal.py": "연결 계층(docs/36e) 로그인용 터미널 열기. 답 경로가 import 하지 않는다",
    "wask/connect/web_login.py": "연결 계층(docs/36e) CLI 웹 로그인 공용 흐름(claude.cli·codex.cli). 창 없는 로그인 명령과 인증 주소만 다루고 답의 내용을 만들지 않는다",
    "wask/connect/claude_cli_auth.py": "연결 계층(docs/36e) claude.cli 상태·웹 로그인·로그아웃 명령. 답의 내용을 만들지 않는다",
    "wask/connect/claude_oauth_auth.py": "연결 계층(docs/36e) claude.oauth 인증 공급자. 답의 내용을 만들지 않는다",
    "wask/connect/codex_auth.py": "연결 계층(docs/36e) codex.cli 상태·로그인 명령. 답의 내용을 만들지 않는다",
    "wask/connect/siwc_auth.py": "연결 계층(docs/36g) openai.siwc 인증 공급자(SIWC 로그인·갱신·로그아웃·모델 목록). 답의 내용을 만들지 않는다",
    "wask/connect/agy_auth.py": "연결 계층(docs/36e) gemini.agy 상태·창 없는 로그인(ACP 자동, 승인 코드 보조). 답의 내용을 만들지 않는다",
    "wask/connect/acp_login.py": "연결 계층(docs/36e 4.3) agy acp 의 ACP initialize·authenticate 한 번(로그인 흐름만). 답의 내용을 만들지 않는다",
    "wask/connect/oauth/__init__.py": "연결 계층(docs/36e) OAuth 엔진 패키지 표시",
    "wask/connect/oauth/pkce.py": "연결 계층(docs/36e·36g) PKCE 엔진. 로그인 흐름만",
    "wask/connect/oauth/receive.py": "연결 계층(docs/36e) OAuth 코드 받기. 로그인 흐름만",
    "wask/connect/oauth/vault.py": "연결 계층(docs/36e) 토큰 보관소(DPAPI). 로그인 상태만",
    "wask/connect/oauth/refresh.py": "연결 계층(docs/36e) 토큰 갱신 조정. 로그인 상태만",
    "wask/connect/oauth/adapters.py": "연결 계층(docs/36e) OAuth 어댑터. 경로 서명 재료(ROUTE_SIG_FILES): 바이트가 그 경로의 답 캐시 서명 경로 id 에 들어간다(전역 epoch 가 아니다)",
    "wask/executors/anthropic_messages.py": "Messages 전송 계층(claude.oauth). 경로 서명 재료(ROUTE_SIG_FILES): 바이트가 그 경로의 답 캐시 서명 경로 id 에 들어간다(전역 epoch 가 아니다)",
    "wask/executors/loop.py": "ToolLoop·LoopExecutor(claude.oauth·openai.siwc). 경로 서명 재료(ROUTE_SIG_FILES): 바이트가 그 경로의 답 캐시 서명 경로 id 에 들어간다(전역 epoch 가 아니다)",
    "wask/executors/openai_responses.py": "Responses 전송 계층·SIWC 실행기(openai.siwc). 경로 서명 재료(ROUTE_SIG_FILES): 바이트가 그 경로의 답 캐시 서명 경로 id 에 들어간다(전역 epoch 가 아니다)",
    "wask/executors/codex_cli.py": "Codex 실행기(codex.cli). 경로 서명 재료(ROUTE_SIG_FILES): 바이트가 그 경로의 답 캐시 서명 경로 id 에 들어간다(전역 epoch 가 아니다)",
    "wask/executors/limits.py": "한도 신호의 공통 구조와 제공자별 정규화(docs/36a 4.4절). 실패 결과에만 쓰이고 실패는 캐시하지 않는다",
    "wask/executors/codex_appserver.py": "Codex app-server 실행기(codex.cli 의 appserver 전송). 경로 서명 재료(ROUTE_SIG_FILES): 바이트가 그 경로의 답 캐시 서명 경로 id 에 들어간다(전역 epoch 가 아니다)",
    "wask/executors/agy_cli.py": "agy 실행기(gemini.agy). 경로 서명 재료(ROUTE_SIG_FILES): 바이트가 그 경로의 답 캐시 서명 경로 id 에 들어간다(전역 epoch 가 아니다)",
    "wask/wowweb_mcp.py": "웹 문서 읽기 MCP 서버(wowweb). codex.cli·gemini.agy 어댑터와 openai.siwc 실행기만 붙인다(claude.cli 는 Claude 의 WebFetch). 경로 서명 재료(ROUTE_SIG_FILES): 바이트가 그 세 경로의 답 캐시 서명 경로 id 에 들어간다(전역 epoch 가 아니다)",
    "wask/tool_host.py": "도구 호스트(claude.oauth·openai.siwc). 경로 서명 재료(ROUTE_SIG_FILES): 바이트가 그 경로의 답 캐시 서명 경로 id 에 들어간다(전역 epoch 가 아니다)",
    "wask/playground.py": "playground 입구(질의를 큐에 넣고 슬롯 쓰기를 막는다). 답 조립 순서를 바꾸지 않는다",
    "wask/playground_api.py": "playground HTTP 처리(대시보드 확장 모듈). 입구를 부를 뿐 답 조립 순서를 바꾸지 않는다",
    "wask/secret_mask.py": "비밀 값 가리기 정규식(파일 로그와 playground 트레이스가 함께 쓴다). 답을 만드는 경로가 아니다",
    "wask/playground_trace.py": "playground 트레이스(실행기 이벤트 사본·마스킹·프롬프트 요약). 읽기만 하고 답 조립 순서를 바꾸지 않는다",
    "wask/iconstore.py": "아이콘 저장소(대시보드)",
    "wask/iconstore_blp.py": "아이콘 변환(대시보드)",
    "persona_cases.py": "시험 자료",
    "eval_grounding.py": "평가 도구",
    "eval_place_knowledge.py": "평가 도구",
    "eval_quest_location.py": "평가 도구",
}


def service_name_sources(src_text: str, names=EPOCH_SERVICE_NAMES) -> dict:
    """service.py 원문에서 이름별 소스 구간(함수·메서드는 def 전체, 상수는 대입문). 없는 이름은 None."""
    import ast
    tree = ast.parse(src_text)
    found: dict = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            found[node.name] = node
        elif isinstance(node, ast.ClassDef):
            for sub in node.body:
                if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    found[f"{node.name}.{sub.name}"] = sub
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            for t in (node.targets if isinstance(node, ast.Assign) else [node.target]):
                if isinstance(t, ast.Name):
                    found[t.id] = node
    return {n: (ast.get_source_segment(src_text, found[n]) if n in found else None) for n in names}


def compute_cache_epoch(repo: Path, db_path: Path | None = None, src_dir: Path | None = None,
                        wiki_dir: Path | None = None) -> str:
    """캐시 지문. 답을 만드는 재료가 바뀌면 달라져서 이전 지문으로 저장된 항목은 적중하지 않는다.
    재료: CACHE_SCHEMA, EPOCH_FILES 의 이름과 바이트, service.py 의 EPOCH_SERVICE_NAMES 원문(src_dir 기준, 기본은 코드 폴더. 이 파일은 그 아래 wask/service.py),
    DB 파일 크기와 수정 시각, 위키 페이지 최신 수정 시각(wiki_dir 기본은 repo/wiki)."""
    import hashlib
    src = Path(src_dir) if src_dir is not None else wask_paths.CODE_DIR     # 재료 이름은 코드 폴더(wask 의 부모) 기준
    h = hashlib.sha1(f"schema{CACHE_SCHEMA}".encode())
    for name in sorted(EPOCH_FILES):     # 목록 순서를 바꿔도 지문은 같다
        h.update(name.encode("utf-8") + b"\0")
        try:
            h.update((src / name).read_bytes())
        except OSError:
            h.update(b"-")
        h.update(b"\0")
    try:
        parts = service_name_sources((src / "wask" / "service.py").read_bytes().decode("utf-8"))
    except (OSError, SyntaxError, UnicodeDecodeError):
        parts = {}
    for name in sorted(EPOCH_SERVICE_NAMES):
        h.update(f"service:{name}".encode("utf-8") + b"\0" + (parts.get(name) or "-").encode("utf-8") + b"\0")
    try:
        st = Path(db_path).stat() if db_path else None
        h.update(f"db{st.st_size}:{st.st_mtime_ns}".encode() if st else b"db-")
    except OSError:
        h.update(b"db-")
    try:
        wiki = max((f.stat().st_mtime_ns for f in (Path(wiki_dir) if wiki_dir is not None else wask_paths.Paths.dev(repo).wiki_dir).rglob("*.md")),
                   default=0)
    except OSError:
        wiki = 0
    h.update(f"wiki{wiki}".encode())
    return h.hexdigest()[:12]


FAKE_ROUTE_ID = "fake"   # --fake 가짜 runner 의 경로 id(실제 경로와 캐시를 나눈다)
ROUTE_UNSET = "-"      # 경로나 모델을 지정하지 않음(None, 빈 문자열)


def cache_route(route_id: str | None, model: str | None) -> str:
    """답 캐시 조회·저장 서명의 앞부분 `경로|모델`.
    None 과 빈 문자열만 '-' 로 모은다. 값은 자르지 않는다(`--model` 인자를 자르지 않고 넘기므로 " haiku " 와 "haiku" 는 다른 호출이다).
    빈 모델을 기본 모델 이름으로 바꾸지 않는다(`--model ""` 호출과 `--model haiku` 호출은 다르다).
    '|' 가 든 값은 서명 구분이 모호해지므로 받지 않는다(ValueError)."""
    out = []
    for what, v in (("route_id", route_id), ("model", model)):
        s = "" if v is None else str(v)
        if "|" in s:
            raise ValueError(f"{what} 에 '|' 를 쓸 수 없다")
        out.append(s or ROUTE_UNSET)
    return "|".join(out)


def answer_sig(route: str, q: dict) -> str:
    """답 캐시 서명: `경로|모델|` + 개인 상태 서명(claude_runner.cache_sig). cache_key() 의 반환값은 그대로 두고 여기서 더한다."""
    return f"{route}|{claude_runner.cache_sig(q)}"


class Cache:
    """key → {t, intent, lines, src, conf, ms, cost_usd}. TTL: 프리셋 7일, ask 1일, conf=low 1시간."""

    def __init__(self, path: Path | None, ttl: float = TTL_SEC, ttl_low: float = TTL_LOW_SEC,
                 ttl_ask: float = TTL_ASK_SEC):
        self.path = Path(path) if path else None
        self.ttl, self.ttl_low, self.ttl_ask = ttl, ttl_low, ttl_ask
        self.lock = threading.Lock()
        self.stale = 0                      # 서명/지문이 달라 버린 적중 수(대시보드 표시용)
        self.data: dict = {}
        if self.path and self.path.exists():
            try:
                self.data = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                self.data = {}

    def get(self, key: str, now: float | None = None, sig: str | None = None, epoch: str | None = None) -> dict | None:
        """sig/epoch 를 주면 항목에 저장된 값과 같을 때만 돌려준다. 다르면 오래된 답이므로 미스(저장된 항목은 다음 put 이 덮는다).
        sig: 개인 상태(레벨, 경험치 구간, 특성, 지역), epoch: 데이터/프롬프트/코드 지문."""
        now = time.time() if now is None else now
        with self.lock:
            e = self.data.get(key)
        if not e:
            return None
        if (sig is not None and e.get("sig") != sig) or (epoch is not None and e.get("epoch") != epoch):
            self.stale += 1
            return None
        if e.get("conf") == "low":
            ttl = self.ttl_low
        elif (e.get("intent") or key.split("|", 1)[0]) == "ask":
            ttl = self.ttl_ask
        else:
            ttl = self.ttl
        return e if now - e.get("t", 0) < ttl else None

    def __len__(self):
        with self.lock:
            return len(self.data)

    def prune(self, now: float | None = None) -> int:
        """만료 항목 삭제(계약 26.4 retention). 지운 건수."""
        now = time.time() if now is None else now
        with self.lock:
            keys = list(self.data)
        dead = [k for k in keys if self.get(k, now) is None]
        if dead:
            with self.lock:
                for k in dead:
                    self.data.pop(k, None)
                if self.path:
                    _atomic_json(self.path, self.data)
        return len(dead)

    def put(self, key: str, res: dict, ms: int, now: float | None = None, sig: str | None = None,
            epoch: str | None = None) -> None:
        # report/sources는 게임 슬롯에는 안 가지만 캐시에는 저장(캐시 적중 때 대시보드에 보이게)
        e = {"t": time.time() if now is None else now, "intent": key.split("|", 1)[0], "lines": res["lines"],
             "src": res.get("src", ""), "conf": res.get("conf", "low"), "ms": ms,
             "cost_usd": (res.get("meta") or {}).get("total_cost_usd"),
             "report": res.get("report") or {}, "sources": res.get("sources") or [],
             # 검증된 참조(계약 13.5). ko는 꺼낼 때 최신 이름 사전으로 다시 채운다
             "refs": res.get("refs") or [], "entities_used": res.get("entities_used") or {}}
        if sig is not None:
            e["sig"] = sig
        if epoch is not None:
            e["epoch"] = epoch
        with self.lock:
            self.data[key] = e
            if self.path:
                _atomic_json(self.path, self.data)


def sid_hash(sid: str) -> str:
    return qhistory.sid_hash(sid)


class CostLog:
    def __init__(self, path: Path | None):
        self.path = Path(path) if path else None
        self.lock = threading.Lock()
        self.today = datetime.now().date()
        self.spent = 0.0
        self.total = 0.0
        self.count = 0
        self.unknown = 0      # 비용을 모르는 행(cost_unknown): 합계에 넣지 않고 따로 센다
        if self.path and self.path.exists():
            for ln in self.path.read_text(encoding="utf-8", errors="replace").splitlines():
                try:
                    r = json.loads(ln)
                except ValueError:
                    continue
                self.total += r.get("cost_usd") or 0.0
                self.count += 1
                self.unknown += bool(r.get("cost_unknown"))
                if datetime.fromtimestamp(r.get("t", 0)).date() == self.today:
                    self.spent += r.get("cost_usd") or 0.0

    def spent_today(self) -> float:
        with self.lock:
            if datetime.now().date() != self.today:
                self.today, self.spent = datetime.now().date(), 0.0
            return self.spent

    def add(self, rec: dict) -> None:
        with self.lock:
            if datetime.now().date() != self.today:
                self.today, self.spent = datetime.now().date(), 0.0
            self.spent += rec.get("cost_usd") or 0.0
            self.total += rec.get("cost_usd") or 0.0
            self.count += 1
            self.unknown += bool(rec.get("cost_unknown"))
            if self.path:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with open(self.path, "a", encoding="utf-8") as f:
                    f.write(json.dumps(rec, ensure_ascii=False) + "\n")


# ---------------------------------------------------------------- 한글 이름 사전 / 참조 토큰 (계약 13)
class NamesKo:
    """게임 클라이언트가 알려 준 한글 이름 {"s:116": "서리 화살"}. 원자적 저장, 5000개 상한(오래된 것부터 삭제)."""

    def __init__(self, path: Path | None, cap: int = NAMES_MAX):
        self.path = Path(path) if path else None
        self.cap = cap
        self.lock = threading.Lock()
        self.data: dict = {}
        if self.path and self.path.exists():
            try:
                d = json.loads(self.path.read_text(encoding="utf-8"))
                self.data = {k: v for k, v in d.items() if isinstance(v, str)} if isinstance(d, dict) else {}
            except (OSError, ValueError):
                self.data = {}

    def __len__(self):
        with self.lock:
            return len(self.data)

    def snapshot(self) -> dict:
        with self.lock:
            return dict(self.data)

    def update(self, pairs: dict) -> int:
        """바뀐 항목 수 반환. 갱신된 항목은 최신으로 이동."""
        n = 0
        with self.lock:
            for k, v in pairs.items():
                if self.data.get(k) != v:
                    n += 1
                self.data.pop(k, None)
                self.data[k] = v
            while len(self.data) > self.cap:
                self.data.pop(next(iter(self.data)))
            if n and self.path:
                _atomic_json(self.path, self.data)
        return n


def parse_names(payload: dict) -> dict:
    """NAMES payload `s116=서리 화살;q7777=디딤돌` → {"s:116": "서리 화살"}. 잘못된 키·빈 이름은 버림, 최대 8개."""
    out = {}
    for k, v in payload.items():
        m = _NAME_KEY_RE.match(k)
        name = claude_runner.clean_name(v, 30) if isinstance(v, str) else ""
        if m and name and int(m.group(2)) > 0:
            out[f"{m.group(1)}:{int(m.group(2))}"] = name
        if len(out) >= NAMES_PER_FRAME:
            break
    return out


def parse_caps(payload: dict) -> dict:
    """HELLO.caps `wp1;owm1;sq1;un1` → {"wp": 1, ...}. 값 안의 `;`가 이스케이프됐든(%3B) 안 됐든 받는다."""
    toks = re.split(r"[;,\s]+", str(payload.get("caps") or "")) + list(payload.get("_bare") or [])
    out = {}
    for t in toks:
        m = _CAP_RE.match(t.strip())
        if m:
            out[m.group(1)] = int(m.group(2))
    return out


def add_zone_ko(ents: dict, names: dict, koKR: bool) -> dict:
    """대시보드 entities: NPC 지역 한글 이름(names 의 m:<map>)을 zone_ko 로. koKR 일 때만 (16.4)."""
    out = {}
    for k, e in (ents or {}).items():
        e = {a: b for a, b in e.items() if a != "zone_ko"}
        if koKR and e.get("map") is not None and names.get(f"m:{e['map']}"):
            e["zone_ko"] = names[f"m:{e['map']}"]
        out[k] = e
    return out


def refill_ko(res: dict, names: dict, meta: dict | None = None) -> dict:
    """캐시에서 꺼낸 refs/entities_used 의 ko 를 최신 이름 사전(+현재 퀘스트 로그 제목)으로 다시 채운다."""
    qtitles = {f"q:{x['id']}": x["title"] for x in (meta or {}).get("quests") or [] if x.get("id") and x.get("title")}
    src = {**names, **qtitles}

    def fill(e):
        e = dict(e)
        ko = src.get(f"{e.get('k')}:{e.get('id')}")
        if ko:
            e["ko"] = ko
        return e
    res["refs"] = [fill(e) for e in res.get("refs") or []]
    res["entities_used"] = {k: fill(e) for k, e in (res.get("entities_used") or {}).items()}
    return res


def _evidence_meta(ev: dict) -> dict:
    """증거 항목 메타(본문 없음): 도구 이름, 바이트, 결과 건수(count 또는 결과 목록 길이, 없으면 1)."""
    body = ev.get("body") or ""
    n = 1
    try:
        o = json.loads(body)
        if isinstance(o, dict):
            if isinstance(o.get("count"), int):
                n = o["count"]
            else:
                for k in ("results", "entries", "data", "records", "steps"):
                    if isinstance(o.get(k), list):
                        n = len(o[k])
                        break
        elif isinstance(o, list):
            n = len(o)
    except (TypeError, ValueError):
        pass
    return {"tool": ev.get("name") or "", "bytes": len(body.encode("utf-8")), "n": n, "ok": ev.get("ok", True) is not False}


def _drop_empty_parens(s: str) -> str:
    """해석하지 못해 지운 토큰이 남긴 빈 괄호 '()', '( )' 와 그 앞뒤 어색한 공백만 정리한다(다른 문장 부호는 보존)."""
    if not isinstance(s, str) or not re.search(r"\(\s*\)", s):
        return s
    s = re.sub(r"\s*\(\s*\)", "", s)
    s = re.sub(r"[ \t]{2,}", " ", s)
    s = re.sub(r"\s+([,.!?])", r"\1", s)
    return s.strip()


def detokenize(text: str, ents: dict) -> str:
    """토큰을 이름(ko, 없으면 n)으로. 모르는 숫자 토큰은 지우고, 이름 토큰은 이름 글자만 남긴다."""
    def sub(m):
        val = m.group(2).strip()
        if m.group(1) == "m":  # 지도 지점 {m:이름@x,y} → '이름 (x, y)'
            name, _, xy = val.partition("@")
            return f"{name} ({xy.replace(',', ', ')})" if xy else name
        if not val.isdigit():
            return claude_runner.clean_name(val, 60)
        e = ents.get(f"{m.group(1)}:{int(val)}") or {}
        return e.get("ko") or e.get("n") or ""
    return re.sub(r"[ \t]{2,}", " ", claude_runner.TOKEN_RE.sub(sub, text)).strip()


KO_ONLY_FIELDS = ("ko", "sub", "dg")   # 한국어 문자열 필드: koKR 이 아니면 싣지 않는다(sub = NPC 직책, dg = 소속 던전)


def strip_ko(res: dict) -> dict:
    """계약 15.3: koKR 이 아니면 refs/entities 에 ko 를 넣지 않는다(단일 언어 표기)."""
    res["refs"] = [{a: b for a, b in e.items() if a not in KO_ONLY_FIELDS} for e in res.get("refs") or []]
    res["entities_used"] = {k: {a: b for a, b in e.items() if a not in KO_ONLY_FIELDS}
                            for k, e in (res.get("entities_used") or {}).items()}
    return res


def apply_locale(res: dict, locale: str, names: dict, meta: dict | None) -> dict:
    return refill_ko(res, names, meta) if locale == "koKR" else strip_ko(res)


def refs_summary(refs: list, qid=None) -> str:
    """슬롯 refs 진단 한 줄(WASK_REFS_LOG=1): 질의 ID, 개수, 직렬화 바이트, ref 마다 종류·id 와 필드 유무(값 길이).
    이름·좌표 값과 대화 원문은 싣지 않는다. 예: refs q=K7R4XQ-001 n=2 bytes=310 | g197 ko lk- ds17 dx17 st- | q7 ko ds17 st(ds,dx) alt0"""
    def ln(v):
        return str(len(str(v))) if v not in (None, "") else "-"
    parts = []
    for r in refs or []:
        if not isinstance(r, dict):
            continue
        st = r.get("st") if isinstance(r.get("st"), dict) else None
        f = [f"{r.get('k')}{r.get('id')}", "ko" if r.get("ko") else "ko-", f"lk{ln(r.get('lk'))}", f"ds{ln(r.get('ds'))}",
             f"dx{ln(r.get('dx'))}", "xy" if r.get("x") is not None else "xy-"]
        if r.get("k") == "q":
            f.append("st(" + ",".join(k for k in ("lk", "ds", "dx") if st and st.get(k)) + ")" if st else "st-")
            f.append(f"alt{len(r.get('alt') or [])}")
        parts.append(" ".join(f))
    size = len(json.dumps(refs or [], ensure_ascii=False).encode("utf-8"))
    return f"refs q={qid} n={len(parts)} bytes={size} | " + " | ".join(parts)


def _same_point(r: dict, le: dict) -> bool:
    """ref 좌표가 로컬 엔티티 좌표와 같은가(지도 같고 x, y 가 소수 첫째 자리까지 같음)."""
    try:
        return (r.get("map") == le.get("map") and round(float(r["x"]), 1) == round(float(le["x"]), 1)
                and round(float(r["y"]), 1) == round(float(le["y"]), 1))
    except (KeyError, TypeError, ValueError):
        return False


def ref_map(res: dict) -> dict:
    m = {f"{e['k']}:{e['id']}": e for e in res.get("refs") or [] if "k" in e and "id" in e}
    m.update(res.get("entities_used") or {})
    return m


FAKE_ENTITIES = {
    "s:116": {"k": "s", "id": 116, "n": "Frostbolt", "lv": 4, "ic": 135846, "rk": 1,
              "ip": "/assets/forever/icons/135846-1a2b3c4d5e6f.webp"},
    "s:120": {"k": "s", "id": 120, "n": "Cone of Cold", "lv": 26, "ic": 135852, "rk": 1,
              "ip": "/assets/forever/icons/135852-0f1e2d3c4b5a.webp"},
    "i:2589": {"k": "i", "id": 2589, "n": "Linen Cloth", "lv": 5, "ic": 132889,
               "ip": "/assets/forever/icons/132889-a1b2c3d4e5f6.webp"},
    "q:7777": {"k": "q", "id": 7777, "n": "Stepping Stones", "lv": 24, "min": 14,
               "hp": "/forever/quests/stepping-stones"},
    "g:246": {"k": "g", "id": 246, "n": "Auntie Bernice Stonefield", "map": 1429, "x": 34.5, "y": 84.2,
              "zone": "Elwynn Forest", "hp": "/forever/quests/givers/auntie-bernice-stonefield"},
}

# 긴 답변 샘플(16.1 한도 시험·대시보드 개발용)
FAKE_LONG_LINES = [
    "1. 먼저 {g:Auntie Bernice Stonefield}에게 가서 퀘스트를 받습니다.",
    "2. 근처 늑대를 사냥하며 {i:Linen Cloth}를 모읍니다(재봉 재료).",
    "3. 레벨 {s:Frostbolt} 랭크를 확인하고 훈련사에게 새 랭크를 배웁니다.",
    "4. 마나가 부족하면 앉아서 회복한 뒤 다음 무리로 이동합니다.",
    "5. 경험치가 80%를 넘으면 마을로 돌아가 퀘스트를 완료합니다.",
    "6. 다음 레벨에는 {s:Cone of Cold}를 배울 수 있습니다.",
    "7. 장비는 녹색 등급 천 방어구를 우선 갱신합니다.",
    "8. 파티를 구하면 서부 몰락지대 북쪽이 더 효율적입니다.",
    "9. 위험: 붉은마루 산맥 쪽은 몹 레벨이 높아 피합니다.",
    "10. 확인 못 한 이름 {s:Made Up Spell}은 글자만 남습니다.",
]


# ---------------------------------------------------------------- 플레이어 상태 기억 (계약 17)
def parse_sv(s: str) -> dict:
    """`quests:12,taxi:3` → {"quests": 12, "taxi": 3}. 잘못된 항목은 버림."""
    out = {}
    for part in str(s or "")[:300].split(","):
        if ":" in part:
            c, v = part.split(":", 1)
            c = c.strip()
            if CAT_RE.match(c) and v.strip().isdigit():
                out[c] = int(v.strip())
    return out


def parse_part(s: str):
    try:
        i, n = (int(x) for x in str(s or "1/1").split("/", 1))
    except ValueError:
        return None
    return (i, n) if 1 <= i <= n <= STATE_PARTS_MAX else None


class ProfileLink:
    """E 의 profiles.ProfileStore 를 서비스가 쓰는 한 곳 (계약 17.7).
    사용하는 메서드: apply_part(pid, cat, v, t, part, n, data) -> {"cat","n","v"}|None, mark_off(pid, cat),
    index_strings(pid), stale_categories(pid, sv, limit=4)(에이전트 요청 포함), mark_wanted(pid, cats),
    add_wants(pid, cats), summary(pid), list_profiles(), get_category(pid, cat, contains=None, limit=50),
    path(pid), forget(pid|None). 에이전트 request_state 는 요청 파일(<pid>.wants.json)로 들어오고
    다음 질의 때 profiles.take_wants_file → add_wants 로 옮긴다."""

    def __init__(self, store, root: Path | None = None, module=None):
        self.store = store
        self.root = Path(root) if root else Path(getattr(store, "root", "."))
        self.mod = module

    def _call(self, name, *a, default=None, **kw):
        fn = getattr(self.store, name, None)
        return fn(*a, **kw) if callable(fn) else default

    def receive(self, pid, cat, payload) -> tuple[str, int | None]:
        if payload.get("off") == "1":
            ok = self._call("mark_off", pid, cat)
            return ("off", None) if ok is not False else ("bad", None)
        part = parse_part(payload.get("part", "1/1"))
        if part is None:
            return "bad", None
        r = self._call("apply_part", pid, cat, payload.get("v", "0"), payload.get("t", "0"), part[0], part[1],
                       payload.get("data", ""))
        if isinstance(r, dict):
            return "done", r.get("n")
        return "partial", None

    def wants(self, pid, sv) -> list:
        take = getattr(self.mod, "take_wants_file", None)
        if callable(take):  # 에이전트 request_state → 프로필 wants 로 이동
            w = take(self.wants_path(pid))
            if w:
                self._call("add_wants", pid, w)
        cats = [c for c in (self._call("stale_categories", pid, sv, default=[]) or [])
                if isinstance(c, str) and CAT_RE.match(c)][:WANT_MAX]
        if cats:
            self._call("mark_wanted", pid, cats)
        return cats

    def index(self, pid) -> list:
        return [x for x in (self._call("index_strings", pid, default=[]) or []) if isinstance(x, str)][:40]

    def exists(self, pid) -> bool:
        return self.profile_path(pid).exists()

    def profile_path(self, pid) -> Path:
        p = self._call("path", pid)
        return Path(p) if p else self.root / f"{pid}.json"

    def wants_path(self, pid) -> Path:
        return self.root / f"{pid}.wants.json"

    def state_mcp(self, pid) -> dict:
        return wask_paths.mcp_command("state_mcp", "--profile", str(self.profile_path(pid)),
                                      "--wants", str(self.wants_path(pid)))


def _drop_keys(o, keys: set):
    if isinstance(o, dict):
        return {k: _drop_keys(v, keys) for k, v in o.items() if k not in keys}
    if isinstance(o, list):
        return [_drop_keys(x, keys) for x in o]
    return o


def _accepts(fn, name: str) -> bool:
    try:
        ps = inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return False
    return name in ps or any(p.kind == p.VAR_KEYWORD for p in ps.values())


# ---------------------------------------------------------------- 가짜 runner
def fake_report(q: dict, conf: str) -> tuple[dict, list]:
    """대시보드 화면 개발용 샘플 report/sources (의도별로 다른 모양)."""
    zone = (q.get("meta") or {}).get("zone") or "엘윈 숲"
    lv = q["level"]
    if q["intent"] == "hunt":
        rep = {"title": "[가짜] 추천 사냥터",
               "headline": f"{lv}레벨이면 {zone} 남쪽과 서부 몰락지대 북쪽이 효율이 좋습니다",
               "sections": [{"heading": "1순위", "items": [f"{zone} 남쪽 늑대 지대: 이동이 짧고 퀘스트와 겹칩니다",
                                                         "몹 밀도 높음, 원거리 직업에 유리"]},
                            {"heading": "2순위", "items": ["서부 몰락지대 북쪽 농장: 레벨이 1~2 높아 경험치가 많습니다"]}],
               "table": {"title": "지역 비교", "columns": ["지역", "몹 레벨", "이동", "비고"],
                         "rows": [[f"{zone} 남쪽", f"{lv - 1}-{lv + 1}", "짧음", "퀘스트 연계"],
                                  ["서부 몰락지대 북쪽", f"{lv + 1}-{lv + 3}", "보통", "경험치 많음"],
                                  ["붉은마루 산맥", f"{lv + 2}-{lv + 4}", "김", "<script>alert(1)</script> 표시 검증"]]},
               "caveats": ["포에버 몹 레벨은 클래식과 다를 수 있습니다"]}
    elif q["intent"] == "growth":
        rep = {"title": "[가짜] 다음 레벨 성장",
               "headline": f"{lv + 1}레벨에 새 기술과 특성 포인트 1개를 얻습니다",
               "sections": [{"heading": "새 기술", "items": ["직업 훈련사에게서 새 등급 기술 2개", "탈것 숙련은 아직 아님"]},
                            {"heading": "특성", "items": ["특성 포인트 1개: 주력 계열 2단계 추천"]},
                            {"heading": "장비", "items": ["녹색 장비 갱신 구간", "무기 기술 확인"]}]}
    else:
        rep = {"title": "[가짜] 질문 답변",
               "headline": f"질문({len(q.get('text', ''))}자)에 대한 가짜 답입니다",
               "sections": [{"heading": "답", "items": ["첫 항목", "둘째 항목: 따옴표 \" 와 백슬래시 \\ 포함"]}],
               "caveats": ["가짜 runner 응답입니다", "실제 claude 결과가 아닙니다"]}
    if conf == "low":
        rep.setdefault("caveats", []).append("근거 자료를 충분히 찾지 못했습니다")
    sources = [{"title": "wowdb guide", "url": "https://wowdb.wiki/guide/example"},
               {"title": "WoW Forever 가이드", "url": "https://example.com/forever/guide?a=1&b=2"}]
    return claude_runner.clean_report(rep), claude_runner.clean_sources(sources)


FAKE_STEPS = [("init", None), ("tool_use", "wowdb.search"), ("tool_result", None), ("tool_use", "wowdb.search"),
              ("tool_result", None), ("tool_use", "wowdb.get_entity"), ("tool_result", None),
              ("tool_use", "WebSearch"), ("tool_result", None), ("tool_use", "WebFetch"), ("tool_result", None),
              ("thinking", None), ("tool_use", "StructuredOutput"), ("result", None)]


class _FakeProc:
    """가짜 runner 의 proc_holder 항목: kill() 하면 대기 중인 가짜 호출이 즉시 끝난다."""

    def __init__(self):
        self.ev = threading.Event()

    def kill(self):
        self.ev.set()


def make_fake_ask(delay: float = 3.0, conf: str = "mid", fail: str | None = None, cost: float = 0.0,
                  mix: bool = False, long: bool = False, fast_delay: float | None = None,
                  fast_fail: str | None = None, fast_cost: float = 0.0):
    """claude를 실행하지 않는 ask 대체. claude_runner.ask와 같은 반환 모양과 on_event 진행 이벤트.
    mix=True면 호출마다 conf/오류를 돌려가며 낸다(화면 개발용: 4번째마다 low, 5번째마다 timeout)."""
    n_calls = [0]

    def fake_ask(query: dict, on_event=None, tier: str = "deep", proc_holder=None, timeout=None, **_kw) -> dict:
        q = claude_runner.validate_query(query)
        if tier == "fast":  # 20.1: 저장된 상태만 쓰는 짧은 즉답(가짜)
            d = delay / 3 if fast_delay is None else fast_delay
            pr = _FakeProc()
            if proc_holder is not None:
                proc_holder.append(pr)
            limit = d if timeout is None else min(d, timeout)
            if pr.ev.wait(limit):
                return {"ok": False, "error": "killed", "tier": "fast", "meta": {"total_cost_usd": fast_cost}}
            if timeout is not None and d > timeout:
                return {"ok": False, "error": "timeout", "tier": "fast", "meta": {"total_cost_usd": fast_cost}}
            if fast_fail:
                return {"ok": False, "error": fast_fail, "tier": "fast", "meta": {"total_cost_usd": fast_cost}}
            return {"ok": True, "tier": "fast", "src": "fake", "conf": "low",
                    "lines": claude_runner.clamp_lines([f"[가짜 빠른 답] {q['class']} {q['level']}레벨, 질문 {len(q.get('text', ''))}자",
                                                        "기억한 정보로 먼저 답합니다 {s:116}", "자세한 답을 확인하는 중입니다"]),
                    "meta": {"total_cost_usd": fast_cost, "duration_ms": int(d * 1000)},
                    "key": claude_runner.cache_key(q), "entities": {"s:116": dict(FAKE_ENTITIES["s:116"])}}
        if timeout is not None and delay > timeout:  # deep 시간 초과 흉내
            time.sleep(timeout)
            return {"ok": False, "error": "timeout", "tier": "deep", "meta": {"total_cost_usd": cost}}
        n_calls[0] += 1
        c, f = conf, fail
        if mix:
            c = "low" if n_calls[0] % 4 == 0 else ("high" if n_calls[0] % 2 else "mid")
            f = "timeout" if n_calls[0] % 5 == 0 else fail
        step = delay / len(FAKE_STEPS)
        for kind, name in FAKE_STEPS:
            if step:
                time.sleep(step)
            if on_event is None:
                continue
            ev = {"type": kind}
            if kind == "tool_use":
                ev.update(name=name, input="(가짜)")
            elif kind == "tool_result":
                ev.update(ok=True, bytes=1234)
            elif kind == "result":
                ev.update(ok=not f, cost_usd=cost, ms=int(delay * 1000))
            on_event(ev)
        key = claude_runner.cache_key(q)
        meta = {"total_cost_usd": cost, "duration_ms": int(delay * 1000), "num_turns": 6}
        if f:
            return {"ok": False, "error": f, "key": key, "meta": meta}
        what = PRESET_NAMES.get(q["intent"], f"질문({len(q.get('text', ''))}자) 답")
        qtok = "".join(f" {{q:{x['id']}}}" for x in (q.get("meta") or {}).get("quests", [])[:1] if x.get("id"))
        lines = claude_runner.clamp_lines([f"[가짜] {q['class']} {q['level']}레벨 {what} 1",
                                           "[가짜] 두 번째 줄 \"따옴표\" \\ 백슬래시",
                                           f"[가짜] 세 번째 줄 {{s:116}}, {{i:2589}}, {{s:99999999}}{qtok}"]
                                          + (FAKE_LONG_LINES if long else []))
        rep, src = fake_report(q, c)
        rep.setdefault("sections", []).append(
            {"heading": "참조", "items": ["새 기술 {s:120} (지어낸 토큰 {s:424242}은 지워짐)", "재료 {i:2589}, 퀘스트 {q:7777}",
                                         "이름 토큰: {s:Cone of Cold}, {i:linen cloth}, 확인 못 한 이름 {s:Made Up Spell}"]})
        return {"ok": True, "lines": lines, "src": "fake", "conf": c, "report": rep, "sources": src, "tier": tier,
                "meta": meta, "key": key, "entities": {k: dict(v) for k, v in FAKE_ENTITIES.items()}}
    return fake_ask


# ---------------------------------------------------------------- 대시보드: 이벤트 버스 / 질의 저장소
SUB_QUEUE_MAX = 200
HISTORY_MAX = 200


class Subscriber:
    """클라이언트별 큐. 넘치면 가장 오래된 것을 버린다(느린 클라이언트가 서버를 막지 않게)."""

    def __init__(self, maxlen: int = SUB_QUEUE_MAX):
        self.q: collections.deque = collections.deque(maxlen=maxlen)
        self.cond = threading.Condition()
        self.dropped = 0

    def put(self, item):
        with self.cond:
            if len(self.q) == self.q.maxlen:
                self.dropped += 1
            self.q.append(item)
            self.cond.notify()

    def get_all(self, timeout: float) -> list:
        with self.cond:
            if not self.q:
                self.cond.wait(timeout)
            items = list(self.q)
            self.q.clear()
            return items


class EventBus:
    def __init__(self):
        self.subs: set = set()
        self.lock = threading.Lock()

    def subscribe(self, maxlen: int = SUB_QUEUE_MAX) -> Subscriber:
        s = Subscriber(maxlen)
        with self.lock:
            self.subs.add(s)
        return s

    def unsubscribe(self, s: Subscriber):
        with self.lock:
            self.subs.discard(s)

    def publish(self, event: str, data: dict):
        with self.lock:
            subs = list(self.subs)
        for s in subs:
            s.put((event, data))


SUMMARY_KEYS = ("qid", "n", "intent", "status", "cached", "conf", "t_recv", "t_done", "ms", "cost_usd",
                "lines", "headline", "zone", "level", "class", "has_text", "err", "answers", "tiers_pending", "ttfa_ms",
                "progress", "ttff_ms", "demoted", "gr", "stall", "salvaged", "heartbeat",
                "limit")      # 한도 도달 답: {reason, resets_at, scope, source, route, held?}(사유 코드·시각뿐, 원문·계정 없음)
DETAIL_KEYS = SUMMARY_KEYS + ("question", "context", "report", "sources", "tools", "stages", "slots", "key_hash",
                              "turn", "history_turns", "entities", "rpc", "tier_runs", "link_conflict",
                              "progress_log", "steps", "facts", "grounding", "evidence_index", "stage_limits",
                              "stall_events", "timing", "calls", "local_only", "plan", "marks")
DETAIL_KEYS += ("race", "faction", "restored", "log", "rpc_n")   # 질의 ID 리포트(docs/12 2.4)
DETAIL_KEYS += ("profile",)     # playground 의 사용자 정보 선택: {"used": true, "id6": pid 앞 6자리}(상태 값은 없다)


def _hb_view(rec: dict):
    hb = rec.get("heartbeat")
    if isinstance(hb, dict) and hb.get("last_hb_t"):
        return {"hb": hb.get("hb"), "last_hb_age_s": round(time.time() - hb["last_hb_t"], 1)}
    return None


def cost_fields(cost, res) -> dict:
    """비용 기록 행의 비용 필드. 러너가 비용을 모른다고 표시한 실행(cost_unknown)은 0.0 이 아니라 None 과 표시로 남겨
    합계에서 0원으로 섞이지 않게 한다. 사용량으로 추정한 비용은 cost_estimated 를 붙인다."""
    meta = (res or {}).get("meta") if isinstance(res, dict) else None
    meta = meta if isinstance(meta, dict) else {}
    if meta.get("cost_unknown") and cost is None:
        return {"cost_usd": None, "cost_unknown": True}
    out = {"cost_usd": cost if cost is not None else 0.0}
    if meta.get("cost_estimated"):
        out["cost_estimated"] = True
    return out


def schema_stats(res) -> dict:
    """러너 결과의 구조화 출력 거부 기록(timing.schema_rejects 등)을 답 단계 구간에 붙일 모양으로.
    0회도 {"schema_rejects": 0}으로 남긴다(대시보드에서 정상과 미기록을 구분). 러너가 기록하지 않았으면 빈 dict."""
    t = res.get("timing") if isinstance(res, dict) else None
    if not isinstance(t, dict) or not isinstance(t.get("schema_rejects"), int):
        return {}
    if not t["schema_rejects"]:
        return {"schema_rejects": 0}
    return {"schema_rejects": int(t["schema_rejects"]), "schema_errors": [str(x)[:200] for x in (t.get("schema_errors") or [])[:3]],
            "schema_accepted": bool(t.get("schema_accepted"))}


def summary(rec: dict) -> dict:
    """요약: answers 는 본문 없이 {n, tier, ms, cost_usd, conf, nlines} (계약 20, 대시보드 모양)."""
    out = {k: rec.get(k) for k in SUMMARY_KEYS}
    out["heartbeat"] = _hb_view(rec)
    out["answers"] = [{k: a.get(k) for k in ("n", "tier", "ms", "cost_usd", "conf")} | {"nlines": len(a.get("lines") or [])}
                      for a in rec.get("answers") or []]
    return out


def detail(rec: dict) -> dict:
    d = {k: rec.get(k) for k in DETAIL_KEYS}
    d["heartbeat"] = _hb_view(rec)
    return d


def stage_list(rec: dict, running: bool = False) -> list:
    """progress_log → stage_limits [{label, tool, ms(소요), limit_ms(null=한도 없음), stalled, running, start_ms}]
    (계약 25.5, 대시보드 모양). 한도는 라벨의 출처로 추정하고, 모델 생성 단계는 정상일 때 null."""
    out = []
    stalls = {e.get("source") for e in rec.get("stall_events") or []}
    log = rec.get("progress_log") or []
    now_ms = int((time.time() - (rec.get("t_recv") or time.time())) * 1000)
    end_ms = rec.get("ms") if not running and rec.get("ms") is not None else now_ms
    for i, x in enumerate(log):
        label = str(x.get("label") or "")
        tool, lim = None, None
        for _pre, src, l in STALL_LIMITS:
            if src in label:
                tool, lim = src, l
                break
        st = any(s and s in label for s in stalls)
        start = x.get("ms") or 0
        nxt = log[i + 1].get("ms") if i + 1 < len(log) else end_ms
        is_running = running and i == len(log) - 1
        if lim is None and st:
            lim = GEN_STALL_SEC
        out.append({"label": label, "tool": tool, "ms": max(0, (nxt or start) - start),
                    "limit_ms": lim * 1000 if lim else None, "stalled": st, "running": is_running,
                    "start_ms": start})
    return out


def context_line(q: dict) -> str:
    who = f"종족 {q['race']}, 진영 {q['faction']}, 직업 {q['class']}, 레벨 {q['level']}"
    ctx = claude_runner.meta_lines(q)
    return who + (f"; {ctx}" if ctx else "")


class QueryStore:
    """질의 레코드 링 버퍼(최근 200건). file(qhistory.RecordFile)이 있으면 끝난 질의를 남기고 시작할 때 다시 읽는다."""

    def __init__(self, maxlen: int = HISTORY_MAX, file: "qhistory.RecordFile | None" = None):
        self.maxlen = maxlen
        self.data: collections.OrderedDict = collections.OrderedDict()
        self.lock = threading.Lock()
        self.file = file
        if file is not None:
            for r in file.load():   # 질의 ID 모양이 아닌 줄은 RecordFile.load 가 건너뛴다
                r["restored"] = True        # 재시작 전 기록(질문 원문은 있으면 복원, 보고서 본문 없음)
                self.data[r["qid"]] = r
            while len(self.data) > self.maxlen:
                self.data.popitem(last=False)

    def add(self, rec: dict):
        with self.lock:
            self.data[rec["qid"]] = rec
            self.data.move_to_end(rec["qid"])
            while len(self.data) > self.maxlen:
                self.data.popitem(last=False)

    def persist(self, rec: dict) -> None:
        if self.file is not None:
            self.file.append(rec)

    def resolve(self, key: str) -> dict | None:
        """질의 ID(대소문자 무시) → 레코드 원본."""
        with self.lock:
            return self.data.get(qhistory.norm_id(key))

    def get(self, qid: str) -> dict | None:
        r = self.resolve(qid)
        return detail(r) if r else None

    def latest(self, limit: int = 50) -> list[dict]:
        with self.lock:
            recs = list(self.data.values())[-limit:] if limit > 0 else []
        return [summary(r) for r in reversed(recs)]


def _declares(fn, name: str) -> bool:
    """fn 이 name 을 명시 인자로 선언했는지. **kw 로 받는 경우는 해당하지 않는다(모르는 러너에는 넘기지 않는다)."""
    try:
        return name in inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return False


# ---------------------------------------------------------------- 서비스
def stall_source(tool: str) -> tuple[str, int]:
    for pre, label, lim in STALL_LIMITS:
        if str(tool or "").startswith(pre):
            return label, lim
    return (str(tool or "도구")[:20] or "도구"), 25


def ask_polls(el: float) -> int:
    """애드온(25.4)이 el 초 동안 읽었을 슬롯 수: 2초, 이후 60초까지 4초 간격, 그 뒤 8초 간격."""
    if el < 2:
        return 0
    n = 1 + int((min(el, ASK_POLL_FAST_UNTIL) - 2) // ASK_POLL_FAST)
    if el > ASK_POLL_FAST_UNTIL:
        n += int((el - ASK_POLL_FAST_UNTIL) // ASK_POLL_SLOW)
    return n


class HeartBeat:
    """질의가 활성인 동안 최소 HB_SEC 마다 진행 레코드를 윈도우 전체에 다시 쓴다(hb 증가, el, progress, stall).
    진행 갱신(DeepProgress)도 이 객체로만 써서 두 쓰기가 서로 덮지 않게 직렬화한다."""

    def __init__(self, svc, qid, intent, slot, t_recv, rec=None):
        self.svc, self.qid, self.intent, self.slot, self.t_recv, self.rec = svc, qid, intent, slot, t_recv, rec
        self.fields = {"progress": {"stage": "plan", "label": "질문을 분석하는 중", "n": 0},
                       "steps": [], "facts": [], "factrefs": []}
        self.hb = 0
        self.lock = threading.RLock()
        self.stopped = False
        self.stop_ev = threading.Event()
        self.stall_fn = None
        self.write()
        self.thread = threading.Thread(target=self._loop, name="wowf-ask-hb", daemon=True)
        self.thread.start()

    def _alive(self) -> bool:
        w = getattr(self.svc, "worker", None)
        return not self.svc.stop_event.is_set() and (w is None or w.is_alive())

    def _loop(self):
        while not self.stop_ev.wait(self.svc.hb_interval):
            if not self._alive():   # 작업 스레드가 죽거나 서비스가 멈추면 hb 도 멈춘다(백엔드 사망 감지 근거)
                break
            self.write()

    def write(self, **fields) -> None:
        with self.lock:
            if self.stopped:
                return
            self.fields.update({k: v for k, v in fields.items() if v is not None})
            self.hb += 1
            stall = None
            if self.stall_fn is not None:
                try:
                    stall = self.stall_fn()
                except Exception:
                    stall = None
            el = round(time.time() - self.t_recv, 1)
            f = self.fields
            self.svc._write_progress_record(self.qid, self.intent, self.slot, self.t_recv, f["progress"], f["steps"],
                                            f["facts"], f["factrefs"], hb=self.hb, el=el, stall=stall)
            if self.rec is not None:
                self.rec["heartbeat"] = {"hb": self.hb, "last_hb_t": time.time()}
                src = getattr(self.stall_fn, "__self__", None)
                self.rec["stall"] = getattr(src, "stall_tool", None) if stall else None   # 요약: 도구(출처) 이름
                self.svc.bus.publish("query", summary(self.rec))   # 진행 중에는 하트비트마다 요약 재전송

    def stop(self) -> None:
        with self.lock:
            self.stopped = True
            self.stop_ev.set()


class DeepProgress:
    """깊은 답 실행 중 스트림 이벤트 → 단계(StageTracker)·확인된 사실 → 슬롯 part 레코드(1.5초 이상 간격으로 합침),
    대시보드 이력, SSE progress 이벤트, 로그 `단계: <라벨>`(라벨에 질문 원문 없음)."""

    def __init__(self, svc, job, rec):
        self.svc, self.job, self.rec = svc, job, rec
        try:
            self.tracker = StageTracker()
        except TypeError:
            self.tracker = StageTracker(None)
        q = job.q
        self.ctx = {k: q.get(k) for k in ("faction", "race", "class", "level", "locale")}
        self.facts: list = []
        self.factrefs: list = []
        self.harvested: dict = {}         # 도구 결과에서 모은 참조 엔티티(러너와 같은 규칙): 줄 먼저 쓰기가 최종 답과 같은 토큰을 남기게
        self.tool_names: dict = {}
        self.lock = threading.Lock()
        self.last_write = 0.0
        self.timer = None
        self.dirty = False
        self.last_label = None
        self.stopped = False
        self.evidence: list = []          # 근거 검증용 도구 결과(메모리 전용)
        self.inflight: dict = {}          # tool_use id → (이름, 시작 monotonic)  (멈춤 후보 라벨용)
        self.last_event = time.monotonic()
        self.stall_hint = None            # 러너 watchdog 이 보낸 멈춤 경고(있으면)
        self.stall_tool = None
        self.beat = svc._beats.get(job.qid)
        if self.beat is not None:
            self.beat.stall_fn = self.stall_label
        self.evidence_bytes = 0
        self.evidence_truncated = False
        self._logged = 0                  # tracker.history 중 진행 기록에 옮긴 항목 수

    def stall_label(self):
        """멈춤 후보: 진행 중 도구가 한도의 절반을 넘겨 기다리면 '<출처> 응답 대기 N초', 도구 없이 모델이 오래 조용하면
        '답 생성 대기 N초'. (계약 25.1)"""
        now = time.monotonic()
        if self.stall_hint:
            return self.stall_hint
        best = None
        for _id, (name, t0) in list(self.inflight.items()):
            label, lim = stall_source(name)
            waited = now - t0
            if waited >= lim / 2 and (best is None or waited > best[1]):
                best = (label, waited)
        if best:
            self.stall_tool = best[0]
            return f"{best[0]} 응답 대기 {int(best[1])}초"
        if not self.inflight and now - self.last_event >= GEN_STALL_SEC / 2:
            self.stall_tool = "모델"
            return f"답 생성 대기 {int(now - self.last_event)}초"
        self.stall_tool = None
        return None

    def feed(self, ev: dict) -> None:
        self.last_event = time.monotonic()
        if isinstance(ev, dict):
            t = ev.get("type")
            if t == "tool_use" and ev.get("id"):
                self.inflight[str(ev["id"])] = (str(ev.get("name") or ""), time.monotonic())
                src, _ = stall_source(ev.get("name") or "")
                self.svc.tool_calls[src] = self.svc.tool_calls.get(src, 0) + 1
            elif t == "tool_result":
                self.inflight.pop(str(ev.get("id")), None)
            elif t in ("stall", "stall_warn", "watchdog"):   # 러너 watchdog 경고(있으면 그대로 표시)
                label, _ = stall_source(ev.get("tool") or "")
                self.stall_hint = f"{label} 응답 대기 {int(ev.get('waited_s') or 0)}초"
                self.stall_tool = label
        try:
            changed = bool(self.tracker.on_event(ev))
        except Exception:
            changed = False
        if isinstance(ev, dict) and ev.get("type") == "tool_use" and ev.get("id"):
            self.tool_names[str(ev["id"])] = str(ev.get("name") or "")
        if isinstance(ev, dict) and ev.get("type") == "tool_result" and ev.get("body") is not None:
            self._keep_evidence(ev)
            self._harvest(ev)
        if isinstance(ev, dict) and ev.get("type") == "tool_result":
            body = ev.get("body") if ev.get("body") is not None else ev.get("text")
            if body:
                try:
                    new = facts_from_tool_result(self.tool_names.get(str(ev.get("id")), ev.get("name", "")), body,
                                                 self.ctx) or []
                except Exception:
                    new = []
                changed = self._add_facts(new) or changed
        if changed:
            self._mark()

    def _harvest(self, ev: dict) -> None:
        """도구 결과의 참조 엔티티(NPC, 아이템, 기술, 퀘스트)를 모은다. 러너가 최종 답에 쓰는 것과 같은 규칙(claude_runner.harvest_result)."""
        body = ev.get("body")
        if not isinstance(body, str) or ev.get("ok") is False:
            return
        name = ev.get("name") or self.tool_names.get(str(ev.get("id")), "")
        try:
            claude_runner.harvest_result(name, body, self.harvested)
        except Exception:
            pass                          # 엔티티 수집 실패가 진행 표시를 막지 않는다

    def _keep_evidence(self, ev: dict) -> None:
        """근거 검증용 도구 결과(서버 메모리 전용). 건당 64KB, 질의당 512KB."""
        body = ev.get("body")
        if not isinstance(body, str):
            try:
                body = json.dumps(body, ensure_ascii=False)
            except (TypeError, ValueError):
                return
        name = ev.get("name") or self.tool_names.get(str(ev.get("id")), "")
        raw = body.encode("utf-8")
        if len(raw) > EVIDENCE_ITEM_MAX:
            body = raw[:EVIDENCE_ITEM_MAX].decode("utf-8", "ignore")
            self.evidence_truncated = True
        size = len(body.encode("utf-8"))
        if self.evidence_bytes + size > EVIDENCE_TOTAL_MAX:
            self.evidence_truncated = True
            return
        self.evidence_bytes += size
        self.evidence.append({"type": "tool_result", "name": name, "body": body, "ok": ev.get("ok", True)})

    def _add_facts(self, new) -> bool:
        added = False
        with self.lock:
            for f in new:
                if not isinstance(f, dict) or not f.get("text") or len(self.facts) >= FACTS_MAX:
                    continue
                text = str(f["text"])[:160]
                if any(x["text"] == text for x in self.facts):
                    continue
                self.facts.append({"text": text, "kind": f.get("kind", ""), "src": f.get("src", "")})
                for r in (f.get("refs") or ([f["ref"]] if isinstance(f.get("ref"), dict) else [])):
                    r = self.svc.enrich_fact_ref(r) if isinstance(r, dict) else r
                    if isinstance(r, dict) and len(self.factrefs) < REFS_MAX and r not in self.factrefs:
                        self.factrefs.append(r)
                added = True
        if added and not getattr(self, "_ttff_done", False):  # 첫 확인된 사실까지 시간(TTFF)
            self._ttff_done = True
            ms = int((time.time() - self.job.t_recv) * 1000)
            self.svc.ttff_ms.append(ms)
            if self.rec is not None:
                self.rec["ttff_ms"] = ms
        return added

    def _mark(self):
        with self.lock:
            if self.stopped:
                return
            self.dirty = True
            wait = PROGRESS_MIN_SEC - (time.monotonic() - self.last_write)
            if wait <= 0:
                self._flush_locked()
            elif self.timer is None:
                self.timer = threading.Timer(wait, self._flush)
                self.timer.daemon = True
                self.timer.start()

    def _flush(self):
        with self.lock:
            self.timer = None
            if not self.stopped:
                self._flush_locked()

    def _flush_locked(self):
        if not self.dirty:
            return
        self.dirty = False
        self.last_write = time.monotonic()
        t = self.tracker
        prog = {"stage": getattr(t, "stage", "plan"), "label": str(getattr(t, "label", ""))[:60],
                "n": int(getattr(t, "n", 0) or 0)}
        steps = [str(x)[:60] for x in (getattr(t, "steps", None) or [])][-6:]
        job, svc = self.job, self.svc
        if self.beat is not None:   # 하트비트와 같은 경로로만 쓴다(직렬화)
            self.beat.write(progress=prog, steps=steps, facts=[dict(f) for f in self.facts],
                            factrefs=list(self.factrefs))
        else:
            svc._write_progress_record(job.qid, job.q["intent"], job.slot, job.t_recv, prog, steps, self.facts,
                                       self.factrefs)
        ms = int((time.time() - job.t_recv) * 1000)
        if self.rec is not None:
            r = self.rec
            r["progress"] = {**prog, "ms": ms}
            r["steps"] = steps
            r["facts"] = [dict(f) for f in self.facts]
            if r.get("status") in ("queued", "running", None):
                r["status"] = "part"   # 대시보드: 진행 중(최종은 done)
            ents = dict(r.get("entities") or {})
            for ref in self.factrefs:  # 사실 속 엔티티도 배지가 그려지게
                k = autolink._rkey(ref)
                if k:
                    ents.setdefault(k, dict(ref))
            r["entities"] = ents
            log = r.setdefault("progress_log", [])
            hist = getattr(t, "history", None)
            if isinstance(hist, list):
                # 단계 전환 시각을 그대로 옮긴다(쓰는 시점이 아니라 전환 시점). 짧게 지나간 중간 단계도 빠지지 않는다.
                try:
                    base = ms - int(round((t.clock() - t.t0) * 1000))
                except Exception:
                    base = 0
                for hr in hist[self._logged:]:
                    if not log or log[-1]["stage"] != hr["stage"] or log[-1]["label"] != str(hr["label"])[:60]:
                        log.append({"stage": hr["stage"], "label": str(hr["label"])[:60], "n": len(log) + 1,
                                    "ms": max(0, base + int(hr["ms"]))})
                self._logged = len(hist)
            elif not log or log[-1]["stage"] != prog["stage"] or log[-1]["label"] != prog["label"]:
                log.append({"stage": prog["stage"], "label": prog["label"], "n": len(log) + 1, "ms": ms})
            r["stage_limits"] = stage_list(r, running=True)
            svc.bus.publish("progress", {"qid": r["qid"], **prog, "ms": ms, "facts": [dict(f) for f in self.facts],
                                         "steps": list(steps), "stall": self.stall_label(),
                                         "stage_limits": r["stage_limits"]})
            svc.bus.publish("query", summary(r))
        if prog["label"] != self.last_label:
            self.last_label = prog["label"]
            svc._say(f"단계: {prog['label']}")

    def stop(self):
        with self.lock:
            self.stopped = True
            if self.timer is not None:
                self.timer.cancel()
                self.timer = None


class MultiState:
    """qid 하나의 병렬 실행 상태 (pending → part → final)."""

    def __init__(self, sid: str):
        self.sid = sid
        self.lock = threading.RLock()
        self.procs = {"fast": [], "deep": []}
        self.done: dict = {}
        self.answers: list = []
        self.final = False
        self.final_ev = threading.Event()
        self.phase = "pending"
        self.first_rel = None
        self.last_ok = None
        self.killed: set = set()

    def kill(self, tier: str) -> None:
        """그 tier 의 claude 프로세스를 끝낸다(proc_holder 에 들어온 Popen/가짜)."""
        self.killed.add(tier)
        for p in list(self.procs.get(tier) or []):
            try:
                p.kill()
            except Exception:
                pass


@dataclass
class Job:
    qid: str
    sid: str
    q: dict
    key: str
    slot: int
    t_recv: float
    route: "Resolved | None" = None     # 접수 때 잡은 경로 스냅샷(docs/36e 2.7). 조회·저장 서명과 실행을 끝까지 이것으로 한다


class AskService:
    def __init__(self, game_root: Path | str, slots: SlotStore, cache: Cache, costs: CostLog,
                 ask_fn=None, daily_usd: float | None = None, from_start: bool = False, log=print,
                 history_path: Path | None = None, names: "NamesKo | None" = None, resolver=None,
                 profiles: "ProfileLink | None" = None, rpc: "rpc_bridge.RpcBridge | None" = None,
                 catalog_path: Path | None = None, fast: bool = False, fast_timeout: float = FAST_TIMEOUT,
                 deep_timeout: float = DEEP_TIMEOUT, local=None, local_mcp: dict | None = None,
                 wiki_mcp: dict | None = None, lexicon=None, grounding_slot: bool = False,
                 threads: "memory.ThreadStore | None" = None, retention: "retention_mod.Retention | None" = None,
                 collect: "collect_mod.CollectManager | None" = None, cache_epoch: str | None = None,
                 records: "qhistory.RecordFile | None" = None, persona: "persona_mod.PersonaStore | None" = None,
                 route_id: str | None = None, model: str | None = None, router=None):
        # 페르소나(docs/11 38절): 백엔드 저장소 하나가 유일한 원천이다. 대시보드 API 와 게임의 PERSONA 프레임이 같은 setter 를 쓴다
        self.persona = persona if persona is not None else persona_mod.PersonaStore(None)
        slots.decorate = self._decorate
        # 변형(docs/36c 14.6): 슬롯 이름의 변형이 곧 프레임 표지의 변형이다. 서비스는 자기 변형의 프레임만 읽고 자기 변형의 슬롯에만 쓴다
        self.variant = getattr(slots, "variant", "prod")
        self.service_name = wask_paths.service_name(self.variant)
        self._foreign_marker_warned = False
        self.dashboard_port: int | None = None      # 대시보드를 연 포트(서비스를 시작할 때 정해진다). 없으면 None
        self._first_foreign_t: float | None = None
        self._foreign_seen: dict = {}         # 상대 변형 → 그 표지가 마지막으로 보인 시각(대시보드의 '짝이 아닌 애드온' 표시용, 초당 한 번만 갱신)
        self._foreign_variant = ""
        self.cache_epoch = cache_epoch      # None 이면 지문 검사를 하지 않는다(시험, 구버전 호환)
        # 답 캐시 서명의 앞부분(경로|모델, docs/36a 8절). 다른 경로·모델이 만든 답을 돌려주지 않는다. 빈 값은 '-'
        self.cache_route = cache_route(route_id, model)
        # 연결 계층(docs/36e 2.7): 있으면 질의마다 활성 선택의 스냅샷(경로·모델·서명·ask 함수)을 잡는다. 없으면 위의 고정 값과 ask_fn
        self.router = router
        # 계약 27: 퀘스트 제목 수집(없으면 CP/QT/QS 프레임을 무시)
        self.collect = collect
        # 계약 47: 게임 안 구독·모델 선택 처리기(없으면 SEL 프레임을 무시). addon_select.attach 가 붙인다
        self.addon_select = None
        # 확장 지점(wask.extensions): 바깥 실행기가 add_extension 으로 붙인다. 없으면 모든 프레임을 이 서비스의 처리기가 처리한다
        self.extensions = extensions.ExtensionHost([k for k in KINDS if k != "PUMP"], self._extension_error)     # PUMP 는 여기서 끝낸다(확장이 받지 않는다)
        # 계약 26: L1 스레드 메모리(없으면 sid 대화 이력 4턴 경로)와 보관 정리
        self.threads = threads
        self.retention = retention
        self._thread_by_qid: dict = {}    # qid → {tid, tn, nomem, pid}
        self.mem_stats = {"turns": 0, "unresolved": 0, "nomem": 0, "errors": 0}
        self._early: dict = {}            # qid → {res, lines, written}: on_lines 로 먼저 쓴 최종 ok (계약 26.7/23)
        self._early_lock = threading.Lock()
        self.tail = FileTail(Path(game_root) / "Logs" / "General.log", start_at_end=not from_start)
        self.slots = slots
        self.cache = cache
        self.costs = costs
        self.ask_fn = ask_fn or claude_runner.ask
        self.daily_usd = daily_usd
        self.log = log
        self.seen: set = set()
        self.sid = None            # 마지막 HELLO의 sid
        self.sessions: dict = {}   # sid → {"n_q": int}
        self.giveups: set = set()  # 결과를 슬롯에 쓰지 않을 qid
        self.jobs: queue.Queue = queue.Queue()
        self.current: Job | None = None
        self.lock = threading.Lock()
        self._jobs_cv = threading.Condition(self.lock)   # 작업이 들어오면 작업 스레드를 깨운다(유휴 때 0.1초마다만 깸)
        self._idle_wakes = 0                             # 빈 큐에서 깬 횟수(시험용)
        self.stop_event = threading.Event()
        self.paused = False        # 트레이의 "질문 처리 멈춤": 켜져 있으면 새 질의(Q 프레임)를 받지 않는다. 이미 접수한 질의는 끝까지 처리한다
        self.control_error_said = False
        self.control = None        # service_control.Receiver: 트레이가 쓴 제어 파일을 읽는다(없으면 제어 없음)
        self.paused_drops = 0      # 멈춤 중에 받지 않은 질의 수
        self.stats = {"lines": 0, "frames": 0, "pump": 0, "dup": 0, "hello": 0, "q": 0, "giveup": 0,
                      "cache_hit": 0, "calls": 0, "errors": 0, "decode_errors": 0, "slot_errors": 0}
        self.worker = threading.Thread(target=self._work, name="wowf-ask-worker", daemon=True)
        # 대시보드 (계약 12)
        self.bus = EventBus()
        self.store = QueryStore(file=records)   # records 가 있으면 끝난 질의를 남기고 재시작 후에도 ID 로 연다
        self.logring = qhistory.LogRing()        # 질의 ID 리포트용 최근 로그 줄(메모리)
        self.history_path = Path(history_path) if history_path else None  # --keep-history 일 때만
        self.started_at = time.time()
        self.last_frame_t: float | None = None
        self.session = {"sid6": None, "build": None, "slots_total": N_SLOTS, "last_hello_t": None}
        self.cache_misses = 0
        self._recs: dict = {}  # 원래 qid → 레코드 (내부용)
        self._pass_events = _accepts(self.ask_fn, "on_event")
        self.histories: dict = {}  # sid → deque[{q, a}] (메모리 전용, 계약 12.3)
        self.names = names if names is not None else NamesKo(None)
        self.resolver = resolver  # wowdb.Resolver (없으면 이름 토큰은 수집된 엔티티로만 확정)
        self.profiles = profiles  # ProfileLink (없으면 상태 기억 기능 끔)
        self.sid_pid: dict = {}   # sid → pid
        self._want_by_qid: dict = {}
        self._mcp_by_qid: dict = {}
        self._nocache: set = set()  # 캐시 저장하지 않을 qid (맥락 의존)
        self._pass_state = _accepts(self.ask_fn, "state_mcp")
        # 게임 API 프록시 (계약 18). 카탈로그와 wask/game_mcp.py 가 있을 때만 wowgame MCP 를 붙인다
        self.rpc = rpc
        self.catalog_path = Path(catalog_path) if catalog_path else None
        self._game_by_qid: dict = {}
        self._pass_game = _accepts(self.ask_fn, "game_mcp")
        # 1Q-N답 (계약 20): 자유 질문만 fast/deep 병렬. ask_fn 이 tier 를 받을 때만
        self.fast_enabled = fast
        self.fast_timeout, self.deep_timeout = fast_timeout, deep_timeout
        self._active: dict = {}   # qid → MultiState (진행 중 병렬 실행)
        self._rpc_on: set = set()  # rpc=1 질의(폴링 스케줄 추정용)
        self._win_by_qid: dict = {}  # qid → 윈도우 크기(멀티 앤서 20)
        self.tier_ms = {"fast": [], "deep": []}
        # 로컬 DB (docs/14): 이름 해석·한국어 이름·좌표 1순위, wowlocal MCP 는 두 tier 모두
        self.local = local
        self.local_mcp = local_mcp
        self._pass_local = _accepts(self.ask_fn, "local_mcp")
        # wask/local_mcp.py 가 각 인자를 아는지(모르는 인자를 붙이면 서버 시작이 실패한다)
        src = wask_paths.mcp_source("local_mcp")
        self._local_faction_ok = "--faction" in src
        self._local_race_ok = "--race" in src
        self._local_class_ok = "--class" in src
        self._local_level_ok = "--level" in src
        self._local_profile_ok = "--profile" in src      # local_chain 진행 대조(프로필 읽기 전용)
        self._local_xp_ok = "--xp-max" in src            # local_zone_xp 현재 경험치
        self.local_summary = local.summary() if local is not None else {"present": False}
        if local is not None:
            self.local_summary.update(chain_counts(getattr(local, "path", None)))
        # LLM 위키 MCP(wowwiki, 읽기 전용): 두 tier 모두
        self.wiki_mcp = wiki_mcp
        self._pass_wiki = _accepts(self.ask_fn, "wiki_mcp")
        self.ttfa_ms: list = []
        self.ttff_ms: list = []          # 첫 확인된 사실까지(계약 22)
        # 근거 검증(docs/16) 관찰 모드: 대시보드에만 기록, 슬롯은 --grounding-slot 일 때만
        self.lexicon = lexicon
        self.grounding_slot = grounding_slot
        self._beats: dict = {}            # qid → HeartBeat (계약 25.3)
        self.hb_interval = HB_SEC
        self.salvage_enabled = True
        self.stall_stats: dict = {}        # 출처 → 멈춤 횟수
        self.tool_calls: dict = {}         # 출처 → 도구 호출 수
        self.stall_queries = 0
        self.salvage_stats = {"n": 0, "ok": 0, "ms_sum": 0}
        self.gr_stats = {"n": 0, "ratio_sum": 0.0, "ratio_n": 0, "contradicted": 0, "ms_sum": 0.0, "errors": 0}
        self.deep_runs = {"n": 0, "timeout": 0, "fail": 0}
        # wowdb 서킷 브레이커 (계약 21.5): 연속 실패면 깊은 답에서 wowdb 도구를 뺀다. ask_fn 이 wowdb 인자를 받을 때만
        self.wowdb_cb = circuit.CircuitBreaker()
        self._pass_wowdb = _accepts(self.ask_fn, "wowdb")
        self._wowdb_logged = "closed"
        if self.rpc is not None:
            self.rpc.write_calls = self._write_calls
            self.rpc.publish = self.bus.publish

    # ---------- 로그 ----------
    def _say(self, msg: str, level: str = "info", pub: str | None = None):
        """콘솔 한 줄 + 대시보드 log 이벤트. pub이 있으면 대시보드에는 그 문장을 보낸다
        (질문·지역·퀘스트·캐릭터 정보 금지: 글자 수, 의도, 상태만)."""
        self.log(f"[{datetime.now():%H:%M:%S}] {msg}")
        t = time.time()
        self.logring.add(t, level, msg, pub)
        self.bus.publish("log", {"t": t, "level": level, "msg": pub if pub is not None else msg})

    def _note_slot_errors(self, errs) -> None:
        """슬롯 쓰기 실패를 세고 로그에 남긴다."""
        for e in errs:
            self.stats["slot_errors"] += 1
            self._say(f"오류: 슬롯 쓰기 실패 {e}", level="error")

    # ---------- wowdb 서킷 브레이커 (계약 21.5) ----------
    def _wowdb_acquire(self) -> tuple[bool, bool]:
        """깊은 답을 띄우기 전: (wowdb 를 붙일지, 반열림 시험 질의인지). 열림으로 바뀐 뒤 첫 제외 때만 한 줄 로그."""
        if not self._pass_wowdb:
            return True, False
        use, probe = self.wowdb_cb.acquire()
        if not use and self._wowdb_logged != "open":
            self._wowdb_logged = "open"
            self._say("wowdb 응답 없음: 이번 질의에서는 제외", level="warn")
        return use, probe

    def _wowdb_report(self, res: dict, used: bool, probe: bool) -> None:
        """깊은 답의 wowdb 호출 기록(성공 여부·지연만)을 브레이커에 반영. 복구될 때 한 줄 로그."""
        if not (self._pass_wowdb and used):
            return
        changed = self.wowdb_cb.report(res.get("wowdb") or [], probe)
        if changed == "closed" and self._wowdb_logged != "closed":
            self._wowdb_logged = "closed"
            self._say("wowdb 응답 복구: 다시 사용")

    # ---------- 경로 스냅샷 (docs/36e 2.7) ----------
    def _snapshot_route(self) -> Resolved:
        """질의 접수 때의 경로. 연결 계층이 있으면 활성 선택, 없으면 지금의 고정 서명과 ask_fn(시험·연결 계층 없는 실행)."""
        if self.router is not None:
            return self.router.snapshot()
        return Resolved(route=None, model=None, cache_route=self.cache_route, ask_fn=self.ask_fn, gate=None)

    def _job_route(self, job) -> Resolved:
        r = getattr(job, "route", None)
        return r if r is not None else self._snapshot_route()

    # ---------- 대시보드 조회 ----------
    def addon_link_state(self, now: float | None = None) -> dict:
        """게임 애드온과의 연결 상태(대시보드 표시용). state: `linked`(이 서비스가 게임 세션을 알고 있다: HELLO 를 받았거나 SEL 로 합류) |
        `waiting`(아직 게임 신호가 없다). 애드온은 이벤트가 있을 때만 신호를 보내므로 신호 간격으로 끊김을 판정하지 않고 나이만 알린다.
        foreign: 짝이 아닌 변형(정식 서비스에 dev 애드온 등)의 표지만 보이는 경우 그 변형 이름(짝이 맞는 프레임이 이미 있어도 알린다)."""
        now = time.time() if now is None else now
        sess = self.session
        hello_t, late_t = sess.get("last_hello_t"), sess.get("late_join_t")
        age = None if self.last_frame_t is None else round(now - self.last_frame_t, 1)
        if hello_t is not None:
            via = "hello"
        elif late_t is not None:
            via = "late_join"
        else:
            via = None
        since = hello_t if hello_t is not None else late_t
        return {"state": "linked" if via else "waiting", "via": via, "variant": self.variant, "marker": MARKERS[self.variant].split("|")[0],
                "pair": ADDON_NAMES[self.variant],
                "since_s": None if since is None else round(now - since, 1), "last_frame_age_s": age,
                "frames": self.stats["frames"], "version": sess.get("addon_version"), "build": sess.get("addon_build"),
                "foreign": {ADDON_NAMES[v]: round(now - t, 1) for v, t in self._foreign_seen.items()} or None}

    def state(self) -> dict:
        now = time.time()
        with self.lock:
            running = 1 if self.current else 0
        age = None if self.last_frame_t is None else round(now - self.last_frame_t, 1)
        return {"version": VERSION, "service": self.service_name, "variant": self.variant, "dashboard_port": self.dashboard_port, "started_at": self.started_at, "uptime_s": round(now - self.started_at, 1),
                "session": dict(self.session),
                "addon": self.addon_link_state(now),
                "queue": {"running": running, "pending": self.jobs.qsize()},
                "cost": {"today_usd": round(self.costs.spent_today(), 6), "total_usd": round(self.costs.total, 6),
                         "count": self.costs.count, "unknown": self.costs.unknown},
                "cache": {"entries": len(self.cache), "hits": self.stats["cache_hit"], "misses": self.cache_misses,
                          "stale_rejected": self.cache.stale},
                "log": {"frames": self.stats["frames"], "pump_frames": self.stats["pump"], "last_frame_age_s": age},
                "tiers": self.tier_stats(),
                "grounding": self.grounding_stats(),
                "stall": self.stall_summary(),
                "salvage": self.salvage_summary(),
                "wowdb": self.wowdb_cb.snapshot(),
                "local_db": dict(self.local_summary),
                "memory": {"enabled": self.threads is not None,
                           "mode": getattr(self.threads, "mode", None), **self.mem_stats},
                "retention": self.retention_state(),
                "paused": self.paused,
                "game": {"connected": age is not None and age <= GAME_CONNECTED_SEC,
                         "caps": dict(self.session.get("caps") or {}),
                         "addon_build": self.session.get("addon_build")},   # 게임에 올라온 애드온 빌드 리비전(HELLO bld)
                **({"connect": self.router.state_summary()} if self.router is not None else {})}

    # ---------- 스레드 메모리·보관 (계약 26, 대시보드 읽기 전용) ----------
    def retention_state(self) -> dict:
        if self.retention is None:
            return {"last_run": None, "enabled": False, "size_bytes": 0,
                    "deleted": {c: 0 for c in retention_mod.CATS}}
        try:
            return self.retention.state()
        except Exception:
            return {"last_run": self.retention.last_run, "enabled": self.retention.enabled, "size_bytes": None,
                    "deleted": dict(self.retention.deleted)}

    def list_threads(self) -> list[dict]:
        if self.threads is None:
            return []
        days = self.retention.days if self.retention is not None and self.retention.enabled else None
        return self.threads.listing(days)

    def get_thread(self, tid: str) -> dict | None:
        if self.threads is None or not memory.valid_tid(tid):
            return None
        return self.threads.detail(tid)

    def thread_preview(self, tid: str) -> dict | None:
        """다음 질의에 붙을 블록 미리보기. pid 는 마지막 세션의 것(다른 캐릭터 턴 표지 계산용)."""
        if self.threads is None or not memory.valid_tid(tid) or not self.threads.exists(tid):
            return None
        return memory.prompt_preview(self.threads, tid, self.sid_pid.get(self.sid or "", ""))

    def busy_tids(self) -> set:
        """진행 중 질의의 스레드(LRU 정리에서 제외)."""
        return {m["tid"] for m in list(self._thread_by_qid.values())}

    def retention_tick(self) -> None:
        if self.retention is None or not self.retention.due():
            return
        got = self.retention.run("all")
        n = sum(got.values())
        if n:
            self._say("보관 정리: " + ", ".join(f"{k} {v}" for k, v in got.items() if v))

    def _record_stall(self, rec, stalled: dict, wowdb_used: bool, probe: bool) -> None:
        """러너 watchdog 멈춤: 대시보드 기록, 출처별 통계, wowdb 면 서킷 브레이커 실패로 반영."""
        tool = str(stalled.get("tool") or "")
        label, lim = stall_source(tool)
        ev = {"tool": tool, "phase": stalled.get("phase"), "waited_s": stalled.get("waited_s"), "source": label,
              "limit_s": lim}
        self.stall_stats[label] = self.stall_stats.get(label, 0) + 1
        self.stall_queries += 1
        if rec is not None:
            rec.setdefault("stall_events", []).append(ev)
            rec["stall"] = label
        if "wowdb" in tool and self._pass_wowdb and wowdb_used:
            self.wowdb_cb.report([{"ok": False, "pending": True, "tool": tool}], probe)
        self._say(f"멈춤 감지: {label} {stalled.get('waited_s')}초", level="warn")

    def _limit_answer(self, job, rec, res, partial: bool = False) -> dict | None:
        """실패 결과가 한도 신호(사용 한도·서버 혼잡, limit_hold.lift)이면 salvage·확인된 사실 대신 낼 안내 답(사유와 다시 쓸 수 있는 때, 다른 경로 고르는 법).
        캐시·대화 이력에 넣지 않는다. 질의 기록에 `limit`(사유 코드·범위·리셋 시각·경로)을 남긴다. 한도가 아니면 None."""
        if not isinstance(res, dict) or res.get("ok"):
            return None
        lim = limit_hold.lift(res)
        if lim is None:
            return None
        route = getattr(self._job_route(job), "route", None)
        view = {**lim.view(), "route": getattr(route, "id", None)}
        if isinstance(res.get("limit"), dict) and res["limit"].get("held"):
            view["held"] = True
        if partial:                  # 빠른 답은 이미 나갔다: 자세한 답만 한도에 걸렸다(답은 빠른 답을 유지한다)
            view["partial"] = True
        if rec is not None:
            rec["limit"] = view
        self._nocache.add(job.qid)
        self._say(f"{'서버 혼잡' if lim.reason == 'overloaded' else '사용 한도 도달'}({lim.reason}{', 차단 중' if view.get('held') else ''}): "
                  f"{'빠른 답 유지' if partial else '안내로 답함'}",
                  level="warn")
        return {"ok": True, "lines": limit_hold.notice_lines(getattr(route, "label", ""), lim, time.time()), "conf": "low",
                "src": "서버 혼잡" if lim.reason == "overloaded" else "사용 한도", "refs": [], "entities_used": {},
                "meta": res.get("meta"), "fallback": True, "limit": view}

    @staticmethod
    def _limit_err(res) -> str:
        return "overloaded" if (res.get("limit") or {}).get("reason") == "overloaded" else "rate_limited"

    def _salvage(self, job, rec, res: dict, prog) -> dict | None:
        """깊은 답이 끝나지 못했을 때 이미 모은 도구 결과만으로 짧은 답을 만든다(계약 25.2). 실패하면 None."""
        if connect_errors.skip_salvage(res):      # 로그인·한도·차단·CLI 없음: 같은 경로로 다시 불러도 실패한다(docs/36e A-29)
            return None
        events = res.get("tool_events") or list(getattr(prog, "evidence", []) or [])
        events = [e for e in events if isinstance(e, dict) and e.get("body")]
        if not events or not _accepts(self.ask_fn, "tier"):
            return None
        try:
            digest = claude_runner.build_evidence_digest(events, EVIDENCE_DIGEST_MAX)
        except Exception:
            return None
        kw = {"tier": "salvage"}
        for k, v in (("evidence", digest), ("timeout", SALVAGE_TIMEOUT)):
            if _accepts(self.ask_fn, k):
                kw[k] = v
        t0 = time.time()
        self.salvage_stats["n"] += 1
        self._say("수집된 자료로 정리 중(salvage)")
        try:
            out = self._job_route(job).ask_fn(job.q, **kw)
        except Exception:
            out = {"ok": False}
        ms = int((time.time() - t0) * 1000)
        if rec is not None:        # 세 번째 LLM 호출도 파이프라인에 보이게 구간을 남긴다
            t1 = round(time.time() - job.t_recv, 2)
            rec.setdefault("tier_runs", []).append({"tier": "salvage", "ms": ms, "ok": bool(out.get("ok") and out.get("lines")),
                                                    "t0": max(0.0, round(t1 - ms / 1000.0, 2)), "t1": t1, **schema_stats(out)})
        if not out.get("ok") or not out.get("lines"):
            self._say("salvage 실패 - 폴백", level="warn")
            return None
        self.salvage_stats["ok"] += 1
        self.salvage_stats["ms_sum"] += ms
        out = dict(out)
        out["salvaged"] = True
        out.setdefault("entities", {e_key: e for e_key, e in (res.get("entities") or {}).items()})
        return out

    def stall_summary(self) -> dict:
        """대시보드 모양: {tools:[{tool, calls, stalls, rate}], queries(멈춤 난 질의), total(깊은 답 수)}."""
        names = sorted(set(self.tool_calls) | set(self.stall_stats))
        tools = []
        for t in names:
            calls, stalls = self.tool_calls.get(t, 0), self.stall_stats.get(t, 0)
            tools.append({"tool": t, "calls": calls, "stalls": stalls,
                          "rate": round(stalls / calls, 3) if calls else None})
        return {"tools": tools, "queries": self.stall_queries, "total": self.deep_runs["n"] or 0}

    def salvage_summary(self) -> dict:
        st = self.salvage_stats
        return {"count": st["ok"], "attempts": st["n"], "avg_ms": round(st["ms_sum"] / st["ok"], 1) if st["ok"] else None,
                "rate": round(st["ok"] / st["n"], 3) if st["n"] else None}

    def grounding_stats(self) -> dict:
        g = self.gr_stats
        return {"enabled": self.lexicon is not None, "n": g["n"],
                "ratio_avg": round(g["ratio_sum"] / g["ratio_n"], 3) if g["ratio_n"] else None,
                "contradicted": g["contradicted"], "ms_avg": round(g["ms_sum"] / g["n"], 1) if g["n"] else None,
                "errors": g["errors"]}

    def _ground(self, job, rec, res, prog) -> None:
        """관찰 모드 검증: 최종 lines 를 이번 질의 도구 결과(prog.evidence)로 판정해 대시보드 레코드에만 남긴다.
        예외는 건수와 로그만 남기고 답에는 영향을 주지 않는다. 슬롯·costs 에는 증거 본문을 넣지 않는다."""
        if self.lexicon is None or prog is None or not res.get("ok") or res.get("fallback"):
            return
        t0 = time.perf_counter()
        try:
            import wask.grounding as grounding
            ctx = {k: v for k, v in job.q.items() if k not in ("thread", "history")}   # 26.7: 이전 대화는 증거 아님
            g = grounding.grade(res.get("lines") or [], list(prog.evidence), self.lexicon, ctx=ctx,
                                question=job.q.get("text"))
        except Exception as e:
            self.gr_stats["errors"] += 1
            self._say(f"근거 검증 실패({type(e).__name__}) - 답은 그대로", level="warn")
            return
        ms = round((time.perf_counter() - t0) * 1000, 1)
        sm = g.get("summary") or {}
        st = self.gr_stats
        st["n"] += 1
        st["ms_sum"] += ms
        st["contradicted"] += int(sm.get("n_contradicted") or 0)
        # 대시보드 모양: 비율 분모 = 지지+미지지+모순 주장 수(= grounding.summarize 의 claim_ratio)
        ratio = sm.get("claim_ratio")
        if ratio is not None:
            st["ratio_sum"] += ratio
            st["ratio_n"] += 1
        if rec is not None:
            rec["grounding"] = {
                "ratio": ratio, "sentence_ratio": sm.get("ratio"), "n_claims": sm.get("n_claims"), "n_supported": sm.get("n_supported"),
                "n_unsupported": sm.get("n_unsupported"), "n_contradicted": sm.get("n_contradicted"), "ms": ms,
                "lines": sm.get("lines"),
                "verdicts": [{"line": v.get("line"), "claim": v.get("sentence"), "kind": v.get("kind"),
                              "verdict": v.get("verdict"), "basis": v.get("basis"), "reason": v.get("reason"),
                              "evidence_ref": v.get("evidence")} for v in g.get("verdicts") or []][:100]}
            rec["evidence_index"] = [_evidence_meta(x) for x in prog.evidence] + \
                ([{"truncated": True}] if prog.evidence_truncated else [])
            rec["gr"] = {"ratio": ratio, "c": sm.get("n_contradicted"), "ms": ms}
        if self.grounding_slot:  # 3.4 슬롯 필드(기본 꺼짐): 비율·줄 상태 코드만, 증거·이유 문구는 넣지 않는다
            code = {"supported": "s", "ref_only": "r", "unsupported": "u", "contradicted": "c", "opinion": "o",
                    "general": "g"}
            res["gr"] = {"r": sm.get("ratio"), "n": sm.get("n_checkable"), "u": sm.get("n_sent_unsupported"),
                         "c": sm.get("n_sent_contradicted")}
            res["ls"] = "".join(code.get(x.get("status"), "g") for x in sm.get("lines") or [])

    def tier_stats(self) -> dict:
        """tier 별 응답 시간 중앙값/p90 과 첫 답까지 시간(TTFA) 중앙값 (20.4/20.5)."""
        def st(xs):
            xs = sorted(xs[-200:])
            if not xs:
                return {"n": 0, "p50": None, "p90": None}
            return {"n": len(xs), "p50": xs[len(xs) // 2], "p90": xs[min(len(xs) - 1, int(len(xs) * 0.9))]}
        dr = self.deep_runs
        return {"fast": st(self.tier_ms["fast"]), "deep": st(self.tier_ms["deep"]), "ttfa": st(self.ttfa_ms),
                "ttff": st(self.ttff_ms),
                "deep_timeout_rate": round(dr["timeout"] / dr["n"], 3) if dr["n"] else None, "deep_runs": dict(dr)}

    def list_queries(self, limit: int = 50) -> list[dict]:
        return self.store.latest(limit)

    def get_query(self, qid: str) -> dict | None:
        return self.store.get(qid)

    # ---------- 대시보드: 플레이어 메모리 (17.7, 읽기 전용) ----------
    def list_profiles(self) -> list[dict]:
        if self.profiles is None:
            return []
        out = []
        for it in self.profiles._call("list_profiles", default=[]) or []:
            pid = str((it or {}).get("pid", "")).lower()
            if PID_RE.match(pid):
                cats = it.get("cats")
                out.append({"pid": pid, "pid4": pid[:4], "updated": it.get("updated"),
                            "cats": len(cats) if isinstance(cats, (dict, list)) else cats})
        return out

    def get_profile(self, pid: str) -> dict | None:
        if self.profiles is None or not PID_RE.match(pid):
            return None
        try:
            sm = self.profiles._call("summary", pid)
        except ValueError:
            return None
        if not isinstance(sm, dict) or (sm.get("updated") is None and not sm.get("cats")):
            return None
        # 화면(D, dev_mock) 모양: cats.<cat> = {v, t, n, received, status: fresh|stale|off}, 데이터 본문 없음
        cats = {}
        for cat, c in (sm.get("cats") or {}).items():
            if not isinstance(c, dict):
                continue
            st = c.get("status") or {"disabled": "off"}.get(c.get("state"), c.get("state"))
            cats[cat] = {"v": c.get("v"), "t": c.get("t"), "n": c.get("n"),
                         "received": c.get("received", c.get("t")),
                         "status": st if st in ("fresh", "stale", "off") else None, "label": c.get("label")}
        wants = sm.get("wants")
        if wants is None:
            try:
                wants = (json.loads(self.profiles.profile_path(pid).read_text(encoding="utf-8")) or {}).get("wants")
            except (OSError, ValueError, AttributeError):
                wants = []
        return {"pid": pid, "pid4": pid[:4], "updated": sm.get("updated"), "cats": cats,
                "notes": _drop_keys(list(sm.get("notes") or []), {"data"}),
                "wants": [w for w in (wants or []) if isinstance(w, str)]}

    def get_profile_cat(self, pid: str, cat: str, limit: int = 50) -> dict | None:
        if self.profiles is None or not (PID_RE.match(pid) and CAT_RE.match(cat)):
            return None
        try:
            r = self.profiles._call("get_category", pid, cat, limit=max(1, min(int(limit), 200)))
        except ValueError:  # 알 수 없는 카테고리
            return None
        st = r.get("status") or {"disabled": "off"}.get(r.get("state"), r.get("state")) if isinstance(r, dict) else None
        if not isinstance(r, dict) or st == "missing":
            return None
        data = r.get("data") if isinstance(r.get("data"), list) else r.get("records")
        return {"cat": cat, "n": r.get("n"), "t": r.get("t"), "received": r.get("received"),
                "data": list(data or []), "fields": r.get("fields"), "status": st}

    def query_report(self, key: str, port: int | None = None) -> dict | None:
        """`/api/query/<ID>/report`: ID 하나로 레코드·비용 기록·로그 줄을 묶은 리포트(report.build_report)."""
        import wask.report as report
        rec = self.store.resolve(key)
        if rec is None:
            return None
        live = self.logring.find((rec.get("qid"),), since=rec.get("t_recv"))
        costs = report.cost_rows(self.costs.path, rec.get("qid"), rec.get("t_recv"), rec.get("t_done"))
        return report.build_report(rec, costs, live or rec.get("log") or [],
                                   service={"stale_rejected": self.cache.stale}, port=port or self.dashboard_port)

    def _new_record(self, qid, sid, p, q, key, slot, t_recv) -> dict:
        n = qid.rsplit("-", 1)[-1]   # 대화 안 일련번호
        q = q or {}
        intent = q.get("intent") or (p.get("intent") if p.get("intent") in claude_runner.INTENTS else "")
        rec = {"qid": qid,
               "race": q.get("race"), "faction": q.get("faction"),
               "n": int(n) if n.isdigit() else None, "intent": intent,
               "status": "queued", "cached": False, "conf": None, "t_recv": t_recv, "t_done": None, "ms": None,
               "cost_usd": None, "lines": [], "headline": "", "zone": (q.get("meta") or {}).get("zone", ""),
               "level": q.get("level"), "class": q.get("class"), "has_text": bool(q.get("text")),
               "err": "", "question": q.get("text", ""), "context": context_line(q) if q else "",
               "report": {}, "sources": [], "tools": {}, "stages": [{"name": "queued", "t": 0.0}],
               "slots": None, "key_hash": key_hash(key),
               "turn": int(p["turn"]) if str(p.get("turn", "")).isdigit() else None,
               "history_turns": len(q.get("history") or []), "locale": q.get("locale"), "entities": {},
               "rpc": [], "answers": [], "tiers_pending": [], "ttfa_ms": None, "tier_runs": [],
               "progress": None, "progress_log": [], "steps": [], "facts": [], "demoted": False, "ttff_ms": None,
               "gr": None, "grounding": None, "evidence_index": [], "stall": None, "salvaged": False,
               "heartbeat": None, "stage_limits": [], "stall_events": [], "calls": [], "marks": {}}
        self._recs.pop(qid, None)   # 같은 ID 를 다시 받으면 맨 뒤로(아래 정리에서 진행 중 레코드를 지우지 않게)
        self._recs[qid] = rec
        if len(self._recs) > HISTORY_MAX * 2:
            for k in list(self._recs)[:HISTORY_MAX]:
                del self._recs[k]
        self.store.add(rec)
        self.bus.publish("query", summary(rec))
        return rec

    def _stage(self, rec: dict, name: str):
        if rec["stages"][-1]["name"] != name:
            rec["stages"].append({"name": name, "t": round(time.time() - rec["t_recv"], 3)})

    CALLS_MAX = 60

    def _record_call(self, rec: dict, ev: dict, tier: str = "deep") -> None:
        """대시보드 파이프라인용 도구 호출 구간. 시작/끝은 질문 접수 시각 기준 초. 내용(입력, 결과 본문)은 저장하지 않는다.
        사전 조회(prefetch)는 병렬로 돌고 끝난 뒤 한꺼번에 이벤트가 오므로 pf_ms 로 시작 시각을 거꾸로 계산한다."""
        calls = rec.setdefault("calls", [])
        off = round(time.time() - rec["t_recv"], 2)
        if ev.get("type") == "tool_use":
            if len(calls) >= self.CALLS_MAX:
                return
            name = str(ev.get("name") or "?")[:48]
            c = {"id": str(ev.get("id") or len(calls))[:40], "name": name, "tier": tier, "t0": off, "t1": None, "ok": None}
            if ev.get("prefetch"):
                ms = ev.get("ms") if isinstance(ev.get("ms"), (int, float)) else 0
                pf = ev.get("pf_ms") if isinstance(ev.get("pf_ms"), (int, float)) else ms
                p0 = max(0.0, off - pf / 1000.0)
                c.update(pf=True, tier="prefetch", t0=round(p0, 2), t1=round(p0 + ms / 1000.0, 2))
            calls.append(c)
        elif ev.get("type") == "tool_result":
            tid = str(ev.get("id") or "")[:40]
            for c in reversed(calls):
                if c["id"] == tid:
                    if not c.get("pf"):
                        c["t1"] = off
                    c["ok"] = bool(ev.get("ok"))
                    if isinstance(ev.get("bytes"), int):
                        c["bytes"] = ev["bytes"]
                    break

    def _on_event(self, rec: dict, ev: dict, tier: str = "deep"):
        """claude_runner 진행 이벤트 → 단계/도구 횟수. tool_result/text/thinking 내용은 쓰지 않는다."""
        if ev.get("type") == "mark":      # 실행 시작, 첫 출력: 파이프라인 화면이 LLM 구간을 나누는 데 쓴다
            name = str(ev.get("name") or "")[:20]
            if name:
                rec.setdefault("marks", {}).setdefault(name, round(time.time() - rec["t_recv"], 2))
            return
        if ev.get("type") in ("tool_use", "tool_result") and not (ev.get("type") == "tool_use" and ev.get("name") == "StructuredOutput"):
            self._record_call(rec, ev, tier)
        if ev.get("type") == "tool_use" and ev.get("name") == "StructuredOutput":
            rec.setdefault("marks", {}).setdefault("compose", round(time.time() - rec["t_recv"], 2))   # 최종 답 작성 시작
        if ev.get("type") != "tool_use":
            return
        name = str(ev.get("name") or "?")[:40]
        if name == "StructuredOutput":
            self._stage(rec, "compose")
        else:
            rec["tools"][name] = rec["tools"].get(name, 0) + 1
            if rec["stages"][-1]["name"] == "queued":
                self._stage(rec, "research")
        self.bus.publish("stage", {"qid": rec["qid"], "stage": rec["stages"][-1]["name"],
                                   "tools": dict(rec["tools"]), "t": time.time()})

    # ---------- 입력 ----------
    def poll_once(self) -> int:
        n = 0
        for raw in self.tail.poll():
            raw = raw.rstrip(b"\r")
            try:
                line = raw.decode("utf-8")
            except UnicodeDecodeError:
                line = raw.decode("utf-8", errors="replace")
                self.stats["decode_errors"] += 1
            self.stats["lines"] += 1
            try:
                if self.handle_line(line):
                    n += 1
            except Exception as e:  # 한 줄 오류로 서비스가 죽지 않게
                self.stats["errors"] += 1
                self._say(f"오류: 줄 처리 실패 {type(e).__name__}: {e}")
        self._check_foreign_marker()
        return n

    def handle_line(self, line: str) -> bool:
        fr = parse_frame(line, self.variant)
        if fr is None:
            self._note_foreign_marker(line)
            return False
        if (fr.sid, fr.seq) in self.seen:
            self.stats["dup"] += 1
            return False
        self.seen.add((fr.sid, fr.seq))
        self.stats["frames"] += 1
        self.last_frame_t = time.time()
        if fr.kind == "PUMP":
            self.stats["pump"] += 1
            return True
        if self.extensions.handle_frame(fr):      # 붙은 확장이 먹은 프레임(HELLO 는 먹을 수 없다)
            return True
        {"HELLO": self.on_hello, "Q": self.on_q, "GIVEUP": self.on_giveup, "RESET": self.on_reset,
         "NAMES": self.on_names, "STATE": self.on_state,
         "RPC": self.on_rpc, "THREAD": self.on_thread,
         "CP": self.on_cp, "QT": self.on_qt, "QS": self.on_qs, "PERSONA": self.on_persona, "SEL": self.on_sel}[fr.kind](fr)
        return True

    def _note_foreign_marker(self, line: str) -> None:
        """상대 변형의 표지만 보이는 줄이 처음 나온 때를 적는다(`_check_foreign_marker` 가 쓴다). 프레임은 처리하지 않는다."""
        mine0 = MARKERS[self.variant]
        for v, m in MARKERS.items():
            if v != self.variant and m in line and mine0 not in line:
                now = time.time()
                if now - self._foreign_seen.get(v, 0) >= 1.0:
                    self._foreign_seen[v] = now
                break
        if self._first_foreign_t is not None or self.stats["frames"] > 0:
            return
        mine = MARKERS[self.variant]
        for v, m in MARKERS.items():
            if v != self.variant and m in line and mine not in line:
                self._first_foreign_t, self._foreign_variant = time.time(), v
                return

    def _check_foreign_marker(self) -> None:
        """이 서비스의 프레임을 한 번도 못 받은 채 상대 변형의 표지만 FOREIGN_GRACE_S 초 넘게 보였으면 한 번만 경고한다(변형이 어긋난 서비스는
        답을 조용히 놓친다). 정식·dev 애드온이 둘 다 떠 있으면 자기 표지가 그 안에 오므로 경고하지 않는다."""
        if self._first_foreign_t is None or self._foreign_marker_warned or self.stats["frames"] > 0:
            return
        if time.time() - self._first_foreign_t < FOREIGN_GRACE_S:
            return
        self._foreign_marker_warned = True
        v, mine = self._foreign_variant, MARKERS[self.variant]
        self._say(f"경고: {MARKERS[v].split('|')[0]} 프레임만 보이고 {mine.split('|')[0]} 프레임은 없습니다. 이 서비스는 {self.service_name} 라서 "
                  f"{wask_paths.VARIANTS[v]['service']} 짝의 프레임은 처리하지 않습니다. 짝이 맞는 서비스(--variant {v})를 쓰세요", level="warn",
                  pub=f"경고: {v} 변형의 프레임만 보입니다(처리하지 않음)")

    def on_hello(self, fr: Frame):
        self.stats["hello"] += 1
        with self.lock:
            # 이전 세션의 대기·진행 작업은 슬롯에 쓰지 않는다(캐시는 저장)
            for j in list(self.jobs.queue) + ([self.current] if self.current else []):
                if j and j.sid != fr.sid:
                    self.giveups.add(j.qid)
            self.sid = fr.sid
            self.sessions[fr.sid] = {"n_q": 0}
            bld = str(fr.payload.get("bld") or "")
            self.session.update(sid6=fr.sid[:6], build=fr.payload.get("build"), last_hello_t=time.time(),
                                caps=parse_caps(fr.payload), addon_build=bld if re.fullmatch(r"[0-9a-f]{7}", bld) else None,
                                addon_version=str(fr.payload.get("ver") or "")[:16] or None, late_join_t=None)
            self.histories.clear()  # 리로드·재접속: 대화 이력 삭제(한 번에 한 게임 세션)
            if PID_RE.match(str(fr.payload.get("pid", "")).lower()):
                self.sid_pid[fr.sid] = fr.payload["pid"].lower()
        n = self.slots.reset()
        if self.collect is not None:
            self.collect.on_hello(fr.sid, {"col": 1 if str(fr.payload.get("col", "")) == "1" else 0}, str(fr.payload.get("build", "")))
        self._say(f"HELLO 수신 (세션 {sid_hash(fr.sid)}, build {fr.payload.get('build', '?')}, "
                  f"slots_loaded {fr.payload.get('slots_loaded', '?')}, "
                  f"caps {' '.join(f'{k}{v}' for k, v in self.session['caps'].items()) or '없음'}) "
                  f"→ 슬롯 {N_SLOTS}개 리셋 ({n}개 변경)")

    # ---------- 페르소나 (docs/11 38절) ----------
    def on_persona(self, fr: Frame):
        """게임에서 온 페르소나 저장/초기화(op=set|clear, n=호칭, s=말투). 같은 검수를 거치고, 값은 로그에 쓰지 않는다."""
        p = fr.payload
        op = str(p.get("op", ""))
        if op == "clear":
            v = self.persona.clear()
            if v.ok:
                self._say("PERSONA 초기화(게임)")
            else:
                self.persona.note_reject(v)
                self._say(f"PERSONA 초기화 실패(게임) 사유 {v.code}", level="warn")
        elif op == "set":
            v = self.persona.set(p.get("n", ""), p.get("s", ""))
            if v.ok:
                self._say(f"PERSONA 저장(게임) 호칭 {len(v.name)}자 말투 {len(v.style)}자")
            else:
                self.persona.note_reject(v)
                self._say(f"PERSONA 저장 거부(게임) 사유 {v.code}", level="warn")
        else:
            self._say("오류: PERSONA 형식이 잘못된 프레임을 버림", level="warn")

    def persona_view(self) -> dict:
        return self.persona.view()

    def persona_put(self, name, style) -> tuple[int, dict]:
        """대시보드 PUT. (HTTP 코드, 본문). 거부하면 저장하지 않고 사유만 돌려준다(입력 원문 없음)."""
        v = self.persona.set(name, style)
        if not v.ok:
            if v.code == "save":     # 검수는 통과했지만 파일을 쓰지 못함: 서버 쪽 사정이라 500 계열
                self._say("PERSONA 저장 실패(대시보드): 파일을 쓰지 못함", level="warn")
                return 500, {"error": "persona_save_failed", **v.reject_view()}
            return 400, {"error": "persona_rejected", **v.reject_view()}
        self._say(f"PERSONA 저장(대시보드) 호칭 {len(v.name)}자 말투 {len(v.style)}자")
        return 200, self.persona.view()

    def persona_delete(self) -> tuple[int, dict]:
        v = self.persona.clear()
        if not v.ok:
            self._say("PERSONA 초기화 실패(대시보드): 파일을 지우지 못함", level="warn")
            return 500, {"error": "persona_save_failed", **v.reject_view()}
        self._say("PERSONA 초기화(대시보드)")
        return 200, self.persona.view()

    def _decorate(self, record: dict) -> dict:
        # 슬롯 레코드에는 설치 경로나 DB 경로를 싣지 않는다(경로에 Windows 사용자 이름이 들어갈 수 있다, docs/11 42.3절)
        return self._persona_echo(record)

    def _persona_echo(self, record: dict) -> dict:
        """끝난 레코드(ok/error)에 현재 페르소나 값과 마지막 거부 사유를 싣는다(애드온이 거울로 쓴다). 슬롯 파일에만 간다."""
        if record.get("status") not in ("ok", "error"):
            return record
        out = dict(record)
        cur = self.persona.get() or {}
        if cur.get("name"):
            out["pn"] = cur["name"]
        if cur.get("style"):
            out["ps"] = cur["style"]
        rj = self.persona.last_reject()
        if rj:
            out["pe"], out["pr"], out["pm"] = rj["code"], rj["seq"], rj["message"]
        return out

    def on_state(self, fr: Frame):
        """STATE 조각 → 프로필 저장소. 로그에는 카테고리 이름과 건수만(레코드 내용 금지)."""
        p = fr.payload
        pid, cat = str(p.get("pid", "")).lower(), str(p.get("cat", ""))
        if not (PID_RE.match(pid) and CAT_RE.match(cat)):
            self._say("오류: STATE 형식이 잘못된 프레임을 버림", level="warn")
            return
        self.sid_pid[fr.sid] = pid
        if self.profiles is None:
            return
        try:
            status, n = self.profiles.receive(pid, cat, p)
        except Exception as e:
            self._say(f"오류: STATE {cat} 저장 실패 ({type(e).__name__})", level="error")
            return
        if status == "done":
            self._say(f"STATE {cat} {n}건 수신")
        elif status == "off":
            self._say(f"STATE {cat} 꺼짐 수신")
        elif status == "bad":
            self._say(f"오류: STATE {cat} 조각 정보가 잘못됨", level="warn")

    def on_rpc(self, fr: Frame):
        """게임 API 호출 결과 조각 (18.1). 로그는 남기지 않는다(완료 때 건수만)."""
        if self.rpc is not None:
            self.rpc.on_frame(fr.sid, fr.payload)

    def _write_calls(self, session, record: dict):
        """call 레코드를 질의 윈도우 슬롯에 쓴다. 이미 로드된 슬롯을 덮어도 애드온은 다시 읽지 않으므로
        결과적으로 '아직 로드되지 않은 윈도우 슬롯'에 실린다."""
        written, errs = self.slots.write_window(session.slot, self._win_by_qid.get(session.qid, WINDOW), record)
        self._note_slot_errors(errs)
        if not written:
            raise OSError("no slot written")
        if record.get("calls"):
            self._say(f"게임 호출 {len(record['calls'])}건 요청 → 슬롯 {written[0]}~{written[-1]}")

    # ---------- 퀘스트 제목 수집 (계약 27) ----------
    def on_cp(self, fr: Frame):
        """애드온의 수집 확인. 질문 처리 중이면 보류 응답(질문이 우선). 로그에는 건수만. 붙은 확장이 먼저 답할 수 있고(handle_line), 그다음이 제목 수집 관리자다."""
        if self.collect is not None:
            self.collect.on_cp(fr.sid, fr.payload)

    def on_sel(self, fr: Frame):
        """게임 안 구독·모델 선택(계약 47, docs/36i). 처리기(wask.addon_select)가 없으면 무시한다."""
        if self.addon_select is not None:
            self._join_late_session(fr)
            self.addon_select.on_sel(fr.sid, fr.payload, self.sid)

    def _join_late_session(self, fr: Frame) -> bool:
        """서비스가 게임 세션 시작(HELLO) 뒤에 켜졌으면 HELLO 를 못 받아 self.sid 가 비어 있다. 질문(Q)은 sid 와 무관하게 처리되지만 SEL 은 현재 세션의
        것만 응답하므로, 이 경우 애드온의 시작 확인(Core/Onboard.lua)이 영영 응답을 못 받아 서비스가 떠 있는데도 '연결 안 됨' 안내가 뜬다.
        HELLO 를 한 번도 못 받은 서비스가 SEL 을 받으면 그 프레임의 세션에 합류한다(슬롯은 리셋하지 않는다: 애드온이 자기 슬롯 번호를 정해 보낸다).
        이미 HELLO 를 받은 서비스는 건드리지 않는다(다른 sid 의 SEL 은 옛 세션의 것이라 계속 버린다). 합류했으면 True."""
        with self.lock:
            if self.sid is not None:
                return False
            self.sid = fr.sid
            self.sessions.setdefault(fr.sid, {"n_q": 0})
            self.session.update(sid6=fr.sid[:6], late_join_t=time.time())
        self._say(f"게임 세션 {sid_hash(fr.sid)} 에 합류: HELLO 없이 SEL 을 받았습니다(서비스가 게임보다 늦게 켜짐). 슬롯은 리셋하지 않습니다")
        return True

    def on_qt(self, fr: Frame):
        if self.collect is not None:
            self.collect.on_qt(fr.sid, fr.payload)

    def on_qs(self, fr: Frame):
        if self.collect is not None:
            self.collect.on_qs(fr.sid, fr.payload)

    def add_extension(self, ext) -> None:
        """확장을 붙인다(wask.extensions: frame_handlers, status, tick, close 를 선택적으로 가진 객체). 서비스를 시작하기 전에 부른다."""
        self.extensions.add(ext)

    def _extension_error(self, ext, where: str, exc: Exception) -> None:
        """확장의 예외를 서비스가 센다(줄 처리 오류와 같은 집계, stats["errors"]). 확장의 오류가 서비스를 멈추지 않는다."""
        self.stats["errors"] += 1
        self._say(f"오류: 확장 {getattr(ext, 'name', type(ext).__name__)} {where} 처리 실패 {type(exc).__name__}: {exc}")

    def collect_busy(self) -> bool:
        """질문이 진행 중이거나 대기 중인가(수집은 이때 슬롯을 쓰지 않는다)."""
        return self.current is not None or not self.jobs.empty()

    def collect_status(self) -> dict:
        st = self.collect.status_view() if self.collect is not None else {"state": "off", "enabled": False}
        extra = self.extensions.status()      # 붙은 확장의 상태 보기(없으면 빈 dict)
        return dict(st, **extra) if extra else st

    def on_names(self, fr: Frame):
        """게임이 확인한 한글 이름 학습. 로그에는 건수만(이름 내용 금지). 붙은 확장이 먹은 프레임은 여기까지 오지 않는다(handle_line)."""
        pairs = parse_names(fr.payload)
        n = self.names.update(pairs) if pairs else 0
        self._say(f"이름 사전 갱신 {n}/{len(pairs)}개 (총 {len(self.names)})")

    def on_reset(self, fr: Frame):
        """대화 지우기: 그 sid의 대화 이력 삭제."""
        for aq, st in list(self._active.items()):  # 진행 중 병렬 실행 정리
            if st.sid == fr.sid:
                with self.lock:
                    self.giveups.add(aq)
                self._kill_active(aq)
        with self.lock:
            n = len(self.histories.pop(fr.sid, ()))
        if self.threads is not None:  # 26.2: RESET tid = 그 스레드 비우기(tid 없거나 빈 값이면 default)
            tid = memory.norm_tid(fr.payload.get("tid"))
            if tid:
                try:
                    n += self.threads.clear(tid)
                except Exception as e:
                    self.mem_stats["errors"] += 1
                    self._say(f"오류: 스레드 비우기 실패 ({type(e).__name__})", level="error")
        self._say(f"대화 이력 초기화 (세션 {sid_hash(fr.sid)}, {n}턴 삭제)",
                  pub=f"대화 이력 초기화 (세션 {fr.sid[:6]}, {n}턴 삭제)")

    def on_thread(self, fr: Frame):
        """THREAD op=new|del|ren (계약 24.3, 26.2). 로그에는 op 와 tid 만(제목 내용 금지)."""
        p = fr.payload
        op, tid = str(p.get("op", "")), memory.norm_tid(p.get("tid")) if p.get("tid") else None
        if op not in ("new", "del", "ren") or not tid:
            self._say("오류: THREAD 형식이 잘못된 프레임을 버림", level="warn")
            return
        if self.threads is None:
            return
        try:
            if op == "new":
                self.threads.ensure(tid)
            elif op == "del":
                self.threads.delete(tid)
            else:
                self.threads.rename(tid, str(p.get("title", "")))
        except Exception as e:
            self.mem_stats["errors"] += 1
            self._say(f"오류: THREAD {op} 실패 ({type(e).__name__})", level="error")
            return
        self._say(f"스레드 {op} {tid}")

    def history_for(self, sid: str) -> list:
        with self.lock:
            return list(self.histories.get(sid, ()))

    def _add_turn(self, sid: str, q: dict, lines: list, ents: dict | None = None):
        a = " ".join(detokenize(str(x), ents or {}) for x in lines)[:HISTORY_A_CHARS]
        qq = q.get("text") or PRESET_NAMES.get(q.get("intent"), "")
        if not (qq and a):
            return
        with self.lock:
            h = self.histories.setdefault(sid, collections.deque(maxlen=HISTORY_TURNS))
            h.append({"q": qq, "a": a})

    def _thread_turn(self, mem: dict, qid: str, dash: dict, res: dict, rec: dict, ok: bool) -> None:
        """L1 기록(docs/19 5.4): 정상 답은 턴, 오류·시간 초과 폴백은 미해결. 실패해도 답에는 영향 없음.
        로그에는 tid 와 건수만(질문·답 본문 금지)."""
        if self.threads is None:
            return
        err = rec.get("err") or None
        if err in ("bad_query", "daily_budget"):
            return
        q = dash.get("question") or PRESET_NAMES.get(dash.get("intent"), "")
        if not q:
            return
        try:
            a = " ".join(detokenize(str(x), ref_map(res)) for x in rec.get("lines") or [])
            ents = memory.entities_from_result(res if ok else {}, q, a if ok else "", self.lexicon)
            self.threads.record(mem["tid"], q=q, a=a, ok=ok, err=err if (not ok or err) else None,
                                conf=rec.get("conf"), qid=dash.get("qid") or "", pid=mem.get("pid") or "",
                                tn=mem.get("tn"), rq=str(res.get("rq") or ""),
                                gr=res.get("gr") if isinstance(res.get("gr"), (int, float)) else None, ents=ents,
                                title_hint=q)
            self.mem_stats["unresolved" if (not ok or err) else "turns"] += 1
            if self.retention is not None:
                got = self.retention.run("threads")
                if got.get("threads"):
                    self._say(f"보관 정리: 스레드 {got['threads']}개 삭제")
        except Exception as e:
            self.mem_stats["errors"] += 1
            self._say(f"오류: 스레드 기록 실패 ({type(e).__name__})", level="error")

    def on_giveup(self, fr: Frame):
        self.stats["giveup"] += 1
        qid = fr.payload.get("qid", "")
        if not _QID_RE.match(qid):   # 질의 ID 모양만 받는다(Q 와 같은 정규식)
            self._say("오류: qid 형식이 잘못된 GIVEUP 을 버림")
            return
        with self.lock:
            self.giveups.add(qid)
        self._kill_active(qid)
        b = self._beats.pop(qid, None)
        if b is not None:
            b.stop()
        self._say(f"GIVEUP 수신 ({qid}, {fr.payload.get('reason', '')}) → 결과는 캐시만, 슬롯 쓰기 생략")

    def on_q(self, fr: Frame):
        self.stats["q"] += 1
        if self.paused:                # 트레이의 "질문 처리 멈춤": 질의를 접수하지 않는다(애드온은 시간 초과로 안내한다). HELLO·상태 프레임은 계속 읽는다
            self.paused_drops += 1
            self._say("질문 처리가 멈춰 있어 질의를 받지 않았습니다", pub="질문 처리가 멈춰 있어 질의를 받지 않았습니다")
            return
        t_recv = time.time()
        p = fr.payload
        qid = p.get("qid", "")
        if not _QID_RE.match(qid):
            self._say("오류: qid 형식이 잘못된 질의를 버림")
            return
        # 같은 질의 ID 가 다시 오는 경우(계약 28.4): 비정상 종료로 SavedVariables 가 되감겨 애드온이 번호를 다시 낸 때.
        # 그 ID 의 작업이 아직 대기·실행 중이면 버린다(이전 답이 새 질문의 슬롯에 들어가지 않게, 애드온은 시간 초과 뒤
        # 다시 시도하면 다음 번호를 받는다). 끝난 작업뿐이면 새 질의로 받고 기록은 새 것으로 바뀐다.
        with self.lock:
            busy = any(getattr(j, "qid", None) == qid for j in list(self.jobs.queue) + [self.current])
            if not busy:
                self.giveups.discard(qid)
                self._rpc_on.discard(qid)
        if busy:
            self._say(f"오류: 같은 질의 ID 가 아직 처리 중이라 버림 ({qid})", level="error")
            return
        try:
            slot = int(p.get("slot", ""))
            if not 1 <= slot <= N_SLOTS:
                raise ValueError
        except ValueError:
            self._say(f"오류: 슬롯 번호가 잘못된 질의를 버림 ({qid})")
            return
        self.sessions.setdefault(fr.sid, {"n_q": 0})["n_q"] += 1
        if p.get("rpc") == "1":
            self._rpc_on.add(qid)
        intent = p.get("intent", "")
        qi = query_input(p)
        pers = self.persona.get()          # 저장소가 유일한 원천. 프레임의 값은 읽지 않는다. validate_query 가 한 번 더 검수한다
        if pers:
            qi["persona"] = pers
        pid = str(p.get("pid", "")).lower()
        pid = pid if PID_RE.match(pid) else self.sid_pid.get(fr.sid, "")
        if pid:
            self.sid_pid[fr.sid] = pid
        nomem = str(p.get("nomem", "")) == "1"
        if nomem:
            self.mem_stats["nomem"] += 1
        if self.threads is not None:   # 26.2: L1 스레드 메모리에서 맥락 조립(애드온은 이전 대화를 보내지 않는다)
            tid = memory.norm_tid(p.get("tid"))
            try:
                tn = int(p.get("tn", ""))
            except ValueError:
                tn = None
            if tid and not nomem:
                self._thread_by_qid[qid] = {"tid": tid, "tn": tn, "pid": pid}
                try:
                    self.threads.touch(tid)    # 처음 보는 tid 면 생성, 사용했으니 LRU 순위 올림(24.2)
                    th = self.threads.assemble(tid, pid) if qi.get("intent") == "ask" else None
                except Exception as e:
                    th = None
                    self.mem_stats["errors"] += 1
                    self._say(f"오류: 스레드 읽기 실패 ({type(e).__name__})", level="error")
                if th:
                    qi["thread"] = th
        elif qi.get("intent") == "ask" and not nomem:  # 메모리 끔: 이 세션의 최근 턴(계약 12.3)
            hist = self.history_for(fr.sid)
            if hist:
                qi["history"] = hist
        if pid and self.profiles is not None:  # 계약 17.5/17.7: 오래된 카테고리 요청, 저장 상태 색인
            try:
                self.bind_profile(qid, pid, qi, sv=parse_sv(p.get("sv", "")))
            except Exception as e:
                self._say(f"오류: 프로필 조회 실패 ({type(e).__name__})", level="error")
        try:
            q = claude_runner.validate_query(qi)
        except claude_runner.QueryError as e:
            self._new_record(qid, fr.sid, p, None, None, slot, t_recv)
            self._finish(qid, fr.sid, intent if intent in claude_runner.INTENTS else "", None, slot, t_recv,
                         {"ok": False, "error": "bad_query"}, False, has_text=bool(p.get("text")))
            self._say(f"오류: 질의 검증 실패 ({str(e).split(' ', 1)[0]})")
            return
        key = claude_runner.cache_key(q)
        rec = self._new_record(qid, fr.sid, p, q, key, slot, t_recv)
        # 콘솔에는 질문 글자 수와 메타 항목 수만 (내용 금지, 계약 9.4)
        txt = f" 질문 {len(q['text'])}자" if q.get("text") else ""
        if q.get("history"):
            txt += f" 이력 {len(q['history'])}턴"
        if q.get("thread"):
            txt += f" 스레드 {len(q['thread'].get('turns') or [])}턴"
        self._say(f"질의 수신 {qid} {q['intent']} {q['class']} {q['level']}{txt} "
                  f"메타 {len(q['meta'])}항목 → 슬롯 {slot}~{min(slot + WINDOW - 1, N_SLOTS)}",
                  pub=f"질의 수신 {rec['qid']} {q['intent']}{txt} → 슬롯 {slot}~{min(slot + WINDOW - 1, N_SLOTS)}")
        # 맥락 의존 질의(대화 이력, 저장 상태가 있는 ask)는 캐시 생략
        ctx_dep = bool(q.get("history")) or bool(q.get("thread")) or \
            (q["intent"] == "ask" and bool(q.get("state_index")))
        if ctx_dep:
            self._nocache.add(qid)
        route = self._snapshot_route()     # 접수 시점의 경로 스냅샷(이후 선택이 바뀌어도 이 질의는 이 경로·서명)
        hit = None if ctx_dep else self.cache.get(key, sig=answer_sig(route.cache_route, q), epoch=self.cache_epoch)
        if hit:
            self.stats["cache_hit"] += 1
            res = apply_locale({"ok": True, "lines": hit["lines"], "src": hit.get("src", ""),
                                "conf": hit.get("conf", "low"), "report": hit.get("report") or {},
                                "sources": hit.get("sources") or [], "refs": hit.get("refs") or [],
                                "entities_used": hit.get("entities_used") or {}},
                               q["locale"], self.names.snapshot(), q.get("meta"))
            res = self._apply_local(res, q["locale"] == "koKR", q.get("meta"))  # 빈 값만 로컬로 채움
            if q["locale"] == "koKR":
                res = autolink.apply(res, self._log_quests(pid, q), {}, limit=REFS_MAX, **self._link_sources(pid, q))
                res = self._drop_ko_missing(res)     # 캐시 뒤 이름 사전이 채워졌을 수 있다
            self._finish(qid, fr.sid, q["intent"], key, slot, t_recv, res, True, has_text="text" in q)
            return
        self.cache_misses += 1
        if self.daily_usd is not None and self.costs.spent_today() >= self.daily_usd:
            self._finish(qid, fr.sid, q["intent"], key, slot, t_recv, {"ok": False, "error": "daily_budget"}, False,
                         has_text="text" in q)
            return
        if self.rpc is not None and self.catalog_path and self.catalog_path.is_file() \
                and wask_paths.mcp_available("game_mcp"):
            d = self.rpc.open(qid, fr.sid, pid, slot, rpc_on=p.get("rpc") == "1")
            self._game_by_qid[qid] = wask_paths.mcp_command("game_mcp", "--rpc-dir", str(d), "--catalog", str(self.catalog_path))
        if q["intent"] == "ask":  # 계약 22: 질의 시작 즉시(첫 폴링 전) '질문 분석' 진행 레코드, 윈도우 WINDOW_MULTI칸
            self._win_by_qid[qid] = WINDOW_MULTI
            self._beats[qid] = HeartBeat(self, qid, q["intent"], slot, t_recv, rec)   # 즉시 plan 레코드 + 3초 하트비트
        with self._jobs_cv:
            self.jobs.put(Job(qid, fr.sid, q, key, slot, t_recv, route=route))
            self._jobs_cv.notify()

    def bind_profile(self, qid: str, pid: str, qi: dict, *, sv: dict | None = None, mcp_link: "ProfileLink | None" = None) -> None:
        """질의 하나에 플레이어 프로필을 싣는다(계약 17.5/17.7). 애드온 질의(`on_q`)와 playground 의 사용자 정보 선택이 같이 쓴다.
        - `sv` 가 있으면(애드온 질의) 오래된 카테고리 요청(want)을 계산해 답에 얹는다. 없으면 계산하지 않는다(요청 계산은 프로필에 표시를 남긴다).
        - 저장 상태 목차를 `qi["state_index"]` 에 넣는다(`validate_query` 전에 불러야 한다).
        - 프로필 파일이 있으면 wowfstate 설정을 이 질의에 둔다. `mcp_link` 를 주면 그 저장소의 같은 pid 파일로 띄운다(playground 의 사본).
        호출자가 `sid_pid` 를 정해 둬야 wowlocal `--profile`·답 후처리(퀘스트 로그, 장비)도 같은 프로필을 본다. 예외는 호출자가 처리한다."""
        if sv is not None:
            want = self.profiles.wants(pid, sv)
            if want:
                self._want_by_qid[qid] = want
        idx = self.profiles.index(pid)
        if idx:
            qi["state_index"] = idx
        if self.profiles.exists(pid):
            self._mcp_by_qid[qid] = (mcp_link or self.profiles).state_mcp(pid)

    # ---------- 작업 스레드 ----------
    def _work(self):
        while not self.stop_event.is_set():
            # 큐에서 꺼내는 것과 진행 중 표시(current)를 한 잠금 안에서 한다: on_q 의 같은 질의 ID 판정(28.4)에 빈틈이 없게.
            # 큐가 비었으면 조건 변수로 기다린다(넣을 때 깨우고, 못 받은 알림에 대비해 0.1초마다 한 번 확인)
            with self._jobs_cv:
                if self.jobs.empty():
                    self._jobs_cv.wait(0.1)
                    self._idle_wakes += 1
                try:
                    job = self.jobs.get_nowait()
                except queue.Empty:
                    job = None
                else:
                    self.current = job
            if job is None:
                continue
            try:
                with self.lock:
                    if job.qid in self.giveups:  # 시작 전 취소: 호출하지 않는다(비용 0)
                        rec = self._recs.get(job.qid)
                        self._say(f"취소된 질의 건너뜀 {job.qid}",
                                  pub=f"취소된 질의 건너뜀 {rec['qid'] if rec else '?'}")
                        self._game_by_qid.pop(job.qid, None)
                        if self.rpc is not None:
                            self.rpc.close(job.qid)
                        if rec:
                            rec.update(status="error", err="giveup", t_done=time.time())
                            self._stage(rec, "error")
                            self.bus.publish("query", summary(rec))
                        continue
                self.stats["calls"] += 1
                rec = self._recs.get(job.qid)
                if rec:
                    rec["status"] = "running"
                    self.bus.publish("query", summary(rec))
                self._say(f"호출 시작 {job.qid} (키 {key_hash(job.key)})",
                          pub=f"호출 시작 {rec['qid'] if rec else '?'}")
                if self.fast_enabled and _accepts(self.ask_fn, "tier") and job.q["intent"] == "ask":
                    self._run_multi(job, rec)
                    continue
                t0 = time.time()
                kw, wd_probe = {}, False
                prog = DeepProgress(self, job, rec) if job.q["intent"] == "ask" else None
                try:
                    if self._pass_events and rec:
                        if prog is not None:
                            kw["on_event"] = lambda ev, r=rec: (self._on_event(r, ev), prog.feed(ev))
                        else:
                            kw["on_event"] = lambda ev, r=rec: self._on_event(r, ev)
                    smcp = self._mcp_by_qid.pop(job.qid, None)
                    if smcp and self._pass_state:
                        kw["state_mcp"] = smcp
                    gmcp = self._game_by_qid.pop(job.qid, None)
                    if gmcp and self._pass_game:
                        kw["game_mcp"] = gmcp
                    if self.local_mcp and self._pass_local:
                        kw["local_mcp"] = self.local_mcp_for(job.q, self.sid_pid.get(job.sid))
                    if self.wiki_mcp and self._pass_wiki:
                        kw["wiki_mcp"] = dict(self.wiki_mcp)
                    wd_use, wd_probe = self._wowdb_acquire()
                    if self._pass_wowdb:
                        kw["wowdb"] = wd_use
                    if _accepts(self.ask_fn, "timeout"):
                        kw["timeout"] = self.deep_timeout   # 계약 25: 하드 상한(단계 멈춤은 watchdog)
                    if prog is not None and _accepts(self.ask_fn, "on_lines"):
                        kw["on_lines"] = lambda ls, conf, src, j=job, r=rec, p=prog: self._on_lines(j, r, p, ls, conf, src)
                    if job.q.get("thread") and _declares(self.ask_fn, "thread"):
                        kw["thread"] = job.q["thread"]      # 26.2: 러너는 q["thread"] 를 읽는다. 명시 인자가 있을 때만 함께
                    res = self._job_route(job).ask_fn(job.q, **kw)
                except Exception as e:
                    res = {"ok": False, "error": f"{type(e).__name__}: {e}"[:80]}
                self._wowdb_report(res, kw.get("wowdb", True), wd_probe)
                ms = int((time.time() - t0) * 1000)
                if rec is not None and not rec.get("tier_runs"):     # 단일 실행 경로도 답 단계(LLM) 구간을 남긴다
                    t1 = round(time.time() - job.t_recv, 2)
                    rec["tier_runs"] = [{"tier": "deep", "ms": ms, "ok": bool(res.get("ok")), "single": True,
                                         "t0": max(0.0, round(t0 - job.t_recv, 2)), "t1": t1, **schema_stats(res)}]
                fallback_err = None
                with self._early_lock:
                    early = self._early.get(job.qid)
                if rec is not None and isinstance(res.get("timing"), dict):
                    rec["timing"] = dict(res["timing"])
                if rec is not None and res.get("local_only"):
                    rec["local_only"] = True
                if rec is not None and isinstance(res.get("plan"), dict):
                    rec["plan"] = dict(res["plan"])
                from_early = False
                if early is not None and not res.get("ok"):   # 줄은 이미 나갔다: 그 답을 최종으로(오류로 덮지 않음)
                    res = {**early["res"], "meta": res.get("meta")}
                    from_early = True
                limited = None if from_early else self._limit_answer(job, rec, res)
                if limited is not None:      # 한도: salvage·확인된 사실 폴백 없이 사유 안내로 답한다(같은 경로를 다시 부르지 않는다)
                    if prog is not None:
                        prog.stop()
                        self.deep_runs["n"] += 1
                        self.deep_runs["fail"] += 1
                    fallback_err = self._limit_err(limited)
                    res = limited
                if prog is not None and not from_early and limited is None:
                    prog.stop()
                    self.deep_runs["n"] += 1
                    stalled = res.get("stalled") if isinstance(res.get("stalled"), dict) else None
                    if stalled:
                        self._record_stall(rec, stalled, kw.get("wowdb", True), wd_probe)
                    if not res.get("ok"):
                        self.deep_runs["timeout" if res.get("error") == "timeout" else "fail"] += 1
                        sal = self._salvage(job, rec, res, prog) if self.salvage_enabled else None
                        if sal is not None:   # 25.2: 이미 모은 증거만으로 답(이후 autolink·grounding 을 거침)
                            res = sal
                        elif prog.facts:  # 22.1: 확인된 사실만으로 최종 답
                            fallback_err = "deep_timeout" if res.get("error") == "timeout" else "deep_fail"
                            res = {"ok": True, "lines": [FALLBACK_HEAD] + [f["text"] for f in prog.facts],
                                   "conf": "low", "src": "확인된 사실", "refs": list(prog.factrefs),
                                   "entities_used": {f"{r['k']}:{r['id']}": r for r in prog.factrefs
                                                     if isinstance(r, dict) and r.get("k") and r.get("id") is not None},
                                   "meta": res.get("meta"), "fallback": True}
                            self._nocache.add(job.qid)
                            self._say("자세한 답 시간 초과(확인된 사실로 답함)" if fallback_err == "deep_timeout"
                                      else "자세한 답 실패(확인된 사실로 답함)", level="warn")
                        elif stalled:  # 증거도 사실도 없으면 어느 단계에서 멈췄는지 명시한 오류
                            label, _ = stall_source(stalled.get("tool") or "")
                            res = {"ok": False, "error": "stall", "msg": f"{label} 응답이 없어 중단했습니다",
                                   "meta": res.get("meta")}
                if not from_early and limited is None:
                    self._attribute(res, prog)
                if res.get("ok") and not res.get("fallback") and not from_early:  # 참조 토큰 검증 (계약 13.5)
                    try:
                        res = self._finalize(res, job.q, rec, remote=kw.get("wowdb", True), pid=self.sid_pid.get(job.sid))
                    except Exception as e:  # 검증 실패 시 토큰을 모두 지운다
                        self._say(f"오류: 참조 검증 실패 {type(e).__name__}", level="warn")
                        res["lines"] = [detokenize(x, {}) for x in res.get("lines") or []]
                        res["refs"], res["entities_used"] = [], {}
                    if not res.get("lines"):
                        res = {"ok": False, "error": "empty answer", "meta": res.get("meta")}
                if not from_early and limited is None and not (early is not None and res.get("lines") == early["lines"]):
                    self._ground(job, rec, res, prog)   # 근거 검증(관찰 모드): 답·신뢰도는 바꾸지 않는다. 줄을 먼저 쓸 때 검증했으면 다시 하지 않는다
                sess = self.rpc.get(job.qid) if self.rpc is not None else None
                if sess is not None and sess.n_calls:  # 실시간 게임 값을 쓴 답은 캐시하지 않는다
                    self._nocache.add(job.qid)
                if res.get("salvaged"):
                    self._nocache.add(job.qid)
                if res.get("ok") and not res.get("fallback") and not res.get("salvaged"):
                    # 22 안전장치: 도구를 한 번도 쓰지 않은 답이 mid/high 를 주장하면 low 로 강등. 캐시 저장 전에 해서 적중 답도 같은 conf 다
                    # 근거는 본문 있는 도구 결과 수(G2: 빈 결과·오류는 세지 않는다). 진행 기록이 없으면 도구 호출 수로 센다
                    if prog is not None:
                        tools_used = claude_runner.evidence_count(prog.evidence)
                    else:
                        tools_used = sum((rec or {}).get("tools", {}).values()) if rec else 0
                    if claude_runner.lacks_evidence(res.get("conf"), tools_used):
                        res["conf"] = "low"
                        if rec is not None:
                            rec["demoted"] = True
                if res.get("ok") and job.qid not in self._nocache:
                    self.cache.put(job.key, res, ms, sig=answer_sig(self._job_route(job).cache_route, job.q), epoch=self.cache_epoch)
                if res.get("salvaged"):  # 구조 답은 conf 최대 mid, 캐시하지 않음
                    if res.get("conf") == "high":
                        res["conf"] = "mid"
                    self._nocache.add(job.qid)
                    if rec is not None:
                        rec["salvaged"] = True
                if res.get("ok") and not res.get("fallback") and not res.get("salvaged"):
                    self.tier_ms["deep"].append(ms)
                    self.ttfa_ms.append(int((time.time() - job.t_recv) * 1000))
                self._finish(job.qid, job.sid, job.q["intent"], job.key, job.slot, job.t_recv, res, False,
                             gen_ms=ms, cost=(res.get("meta") or {}).get("total_cost_usd"), has_text="text" in job.q,
                             final_err=fallback_err)
            finally:
                with self.lock:
                    self.current = None
                self.jobs.task_done()

    def _attribute(self, res: dict, prog=None) -> None:
        """wowlocal 도구 결과(사전 조회 포함)에 출처 표시 대상 값이 실제로 있으면 res 의 src 와 sources 에 라벨을 붙인다."""
        if not isinstance(res, dict) or not res.get("ok"):
            return
        try:
            events = [e for e in list(res.get("tool_events") or []) + list(getattr(prog, "evidence", []) or [])
                      if isinstance(e, dict) and "wowlocal" in str(e.get("name") or "")]
            attribution.apply(res, events)
        except Exception as e:  # 출처 표시 실패가 답을 막지 않는다
            self._say(f"오류: 출처 표시 실패 ({type(e).__name__})", level="warn")

    # ---------- 줄 먼저 쓰기 (러너 on_lines, 계약 23/26.7) ----------
    def _on_lines(self, job, rec, prog, lines, conf, src) -> None:
        """러너 스트림 스레드에서 질의당 최대 1회. 토큰 확정(원격 조회 없이)·autolink·강등·근거 검증을 거쳐
        최종 ok 레코드를 먼저 쓴다. 최종 결과의 lines 가 같으면 _finish 는 슬롯을 다시 쓰지 않는다."""
        qid = job.qid
        t_ready = time.time()    # 스트림에서 lines 가 닫힌 시각(파이프라인 화면의 본문 흐름 선의 출발점)
        try:
            with self.lock:
                if qid in self.giveups:
                    return
            with self._early_lock:
                if qid in self._early:
                    return
            # 도구 결과에서 모은 엔티티가 먼저(최종 답과 같은 값), 확인된 사실의 참조는 빈 자리만 채운다. 이것이 없으면 먼저 쓴 답에서
            # 숫자 토큰({g:ID} 등)이 모두 지워져 이름이 빈 채 나가고, 게임은 먼저 쓴 답만 보여 준다.
            ents = {k: dict(v) for k, v in dict(getattr(prog, "harvested", {}) or {}).items() if isinstance(v, dict)}
            for r in getattr(prog, "factrefs", []) or []:
                if isinstance(r, dict) and r.get("k") and r.get("id") is not None:
                    ents.setdefault(f"{r['k']}:{r['id']}", dict(r))
            res = {"ok": True, "lines": [str(x) for x in lines or []], "conf": conf if conf in ("high", "mid", "low")
                   else "low", "src": str(src or "")[:60], "refs": [], "entities": ents}
            self._attribute(res, prog)
            res = self._finalize(res, job.q, rec, remote=False, pid=self.sid_pid.get(job.sid))
            if not res.get("lines"):
                return
            if prog is not None:      # 근거는 본문 있는 도구 결과 수(G2)
                tools_used = claude_runner.evidence_count(getattr(prog, "evidence", None))
            else:
                tools_used = sum((rec or {}).get("tools", {}).values()) if rec else 0
            if tools_used == 0 and res.get("conf") in ("mid", "high"):
                res["conf"] = "low"
            self._ground(job, rec, res, prog)
            b = self._beats.pop(qid, None)   # 하트비트가 최종 레코드를 덮지 않게
            if b is not None:
                b.stop()
            ms = int((time.time() - job.t_recv) * 1000)
            out = {"status": "ok", "qid": qid, "intent": job.q["intent"], "cached": False, "t": int(time.time()),
                   "ms": ms, "lines": list(res["lines"]), "src": res.get("src", ""), "conf": res.get("conf", "low")}
            if res.get("refs"):
                out["refs"] = self._slot_refs(res["refs"], qid)
            with self._early_lock:
                self._early[qid] = {"res": res, "lines": list(out["lines"]), "written": []}
            written, errs = self.slots.write_window(job.slot, self._win_by_qid.get(qid, WINDOW_MULTI), out)
            self._note_slot_errors(errs)
            with self._early_lock:
                if qid in self._early:
                    self._early[qid]["written"] = written
            if rec is not None:
                # 시점 표시(접수 기준 초): lines_ready 는 스트림에서 lines 가 닫힌 시각, lines_written 은 슬롯 파일에 쓴 시각이다.
                # 게임이 그 파일을 읽은 시각은 서비스가 모른다. timing.lines_ms 는 접수 기준이지만 최종 결과가 오면 러너의 값(실행 시작 기준)으로 바뀐다.
                mk = rec.setdefault("marks", {})
                mk.setdefault("lines_ready", round(t_ready - job.t_recv, 2))
                if written:
                    mk.setdefault("lines_written", round(time.time() - job.t_recv, 2))
                rec["lines_ms"] = ms
                rec.setdefault("timing", {})["lines_ms"] = ms
                rec["lines"], rec["conf"] = list(out["lines"]), out["conf"]
                self.bus.publish("query", summary(rec))
            self._say(f"답 줄 먼저 씀 {qid} {ms}ms ({len(out['lines'])}줄)")
        except Exception as e:
            self._say(f"오류: 답 줄 먼저 쓰기 실패 ({type(e).__name__})", level="warn")

    # ---------- 진행 단계·확인된 사실 (계약 22) ----------
    def _write_progress_record(self, qid, intent, slot, t_recv, progress: dict, steps, facts, factrefs,
                               hb: int | None = None, el: float | None = None, stall: str | None = None):
        with self.lock:
            if qid in self.giveups:
                return
        if qid in self._early:   # 이미 최종 ok 를 썼다: 진행 레코드로 덮지 않는다
            return
        ms = int((time.time() - t_recv) * 1000)
        rec = {"status": "part", "qid": qid, "intent": intent, "t": int(time.time()), "ms": ms,
               "progress": {**progress, "ms": ms}, "steps": list(steps)[-6:],
               "facts": [{k: f[k] for k in ("text", "kind", "src") if k in f} for f in facts][:FACTS_MAX]}
        if factrefs:
            rec["factrefs"] = self._slot_refs(factrefs, qid)
        if hb is not None:   # 계약 25.3 하트비트
            rec["hb"], rec["el"] = hb, el
        if stall:
            rec["stall"] = stall
        written, errs = self.slots.write_window(slot, self._win_by_qid.get(qid, WINDOW_MULTI), rec)
        self._note_slot_errors(errs)

    # ---------- 1Q-N답 (계약 20) ----------
    def _window_used(self, first_rel: float, now_rel: float, slot_rpc: bool = False) -> int:
        """애드온이 지금까지 읽었을 슬롯 수 추정: 첫 답을 본 폴링까지는 기본(또는 RPC) 스케줄, 그 뒤 3초 간격."""
        sched = rpc_bridge.RPC_POLL_SCHEDULE if slot_rpc else BASE_POLL_SCHEDULE
        seen = next((x for x in sched if x >= first_rel), sched[-1])
        before = sum(1 for x in sched if x <= seen)
        return before + max(0, int((now_rel - seen) // PART_POLL_SEC))

    def _kill_active(self, qid) -> None:
        st = self._active.get(qid)
        if st is None:
            return
        for tier in ("fast", "deep"):
            st.kill(tier)

    def _tier_cost_row(self, job, tier, res, ms):
        self.costs.add({"t": time.time(), "qid": job.qid, "intent": job.q["intent"],
                        "has_text": "text" in job.q, "key_hash": key_hash(job.key), "cached": False,
                        "ok": bool(res.get("ok")), "tier": tier,
                        **cost_fields((res.get("meta") or {}).get("total_cost_usd"), res), "ms": ms,
                        "err": None if res.get("ok") else str(res.get("error") or "error")[:60]})

    def _run_multi(self, job: "Job", rec: dict | None) -> None:
        """fast/deep 를 동시에 시작하고 완료 순서대로 슬롯에 쓴다. 상태: pending → part → final."""
        st = MultiState(job.sid)
        self._active[job.qid] = st
        self._win_by_qid[job.qid] = WINDOW_MULTI  # part·최종·호출 레코드 모두 같은 윈도우
        smcp = self._mcp_by_qid.pop(job.qid, None)
        gmcp = self._game_by_qid.pop(job.qid, None)
        base_fast = {"tier": "fast", "proc_holder": st.procs["fast"]}
        base_deep = {"tier": "deep", "proc_holder": st.procs["deep"]}
        if _accepts(self.ask_fn, "timeout"):
            base_fast["timeout"], base_deep["timeout"] = self.fast_timeout, self.deep_timeout
        if smcp and self._pass_state:  # 같은 프로필, 쓰기 도구는 러너가 fast 에서 뺀다
            base_fast["state_mcp"] = base_deep["state_mcp"] = smcp
        if self.local_mcp and self._pass_local:  # wowlocal 은 fast 도 쓴다(웹 없이 좌표·퀘스트 조회)
            base_fast["local_mcp"] = base_deep["local_mcp"] = self.local_mcp_for(job.q, self.sid_pid.get(job.sid))
        if self.wiki_mcp and self._pass_wiki:   # 위키(읽기 전용)도 두 tier 모두
            base_fast["wiki_mcp"] = base_deep["wiki_mcp"] = dict(self.wiki_mcp)
        if gmcp and self._pass_game:   # 게임 API 는 deep 전용
            base_deep["game_mcp"] = gmcp
        wd_use, st.wowdb_probe = self._wowdb_acquire()  # wowdb 는 deep 만 쓴다(fast 는 원래 없음)
        if self._pass_wowdb:
            base_deep["wowdb"] = wd_use
        if self._pass_events and rec:
            base_deep["on_event"] = lambda ev, r=rec: self._on_event(r, ev)
        threads = [threading.Thread(target=self._tier_thread, args=(job, rec, st, t, kw), daemon=True,
                                    name=f"wowf-ask-{t}") for t, kw in (("fast", base_fast), ("deep", base_deep))]
        for th in threads:
            th.start()
        st.final_ev.wait(max(self.fast_timeout, self.deep_timeout) + 30)
        if not st.final_ev.is_set():  # 러너가 멈춘 경우의 안전판
            for t in ("fast", "deep"):
                st.kill(t)
            with st.lock:
                if not st.final:
                    self._multi_final(job, st, {"ok": False, "error": "timeout"}, None)
        self._active.pop(job.qid, None)

    def _tier_thread(self, job, rec, st, tier, kw):
        t0 = time.time()
        try:
            res = self._job_route(job).ask_fn(job.q, **kw)
        except Exception as e:
            res = {"ok": False, "error": f"{type(e).__name__}: {e}"[:80]}
        if tier == "deep":
            self._wowdb_report(res, kw.get("wowdb", True), getattr(st, "wowdb_probe", False))
        ms = int((time.time() - t0) * 1000)
        if res.get("ok"):
            try:  # fast 는 이름 해석에서 원격 wowdb 조회를 하지 않는다(캐시만). 브레이커가 열려도 원격 조회 안 함
                res = self._finalize(res, job.q, rec, remote=(tier == "deep" and kw.get("wowdb", True)),
                                     pid=self.sid_pid.get(job.sid))
            except Exception:
                res["lines"] = [detokenize(x, {}) for x in res.get("lines") or []]
                res["refs"], res["entities_used"] = [], {}
            if not res.get("lines"):
                res = {"ok": False, "error": "empty answer", "meta": res.get("meta")}
        self._on_tier(job, rec, st, tier, res, ms)

    def _answer(self, st, tier, res, ms, qid=None) -> dict:
        return {"n": len(st.answers) + 1, "tier": tier, "lines": list(res["lines"]),
                "refs": self._slot_refs(res.get("refs"), qid),
                "conf": res.get("conf", "low"), "ms": ms}

    def _on_tier(self, job, rec, st, tier, res, ms):
        self._attribute(res)
        with st.lock:
            st.done[tier] = res
            ok = bool(res.get("ok"))
            killed = res.get("error") == "killed" or (tier in st.killed and not ok)
            if not killed:
                self._tier_cost_row(job, tier, res, ms)
            if rec is not None:
                t1 = round(time.time() - job.t_recv, 2)
                rec.setdefault("tier_runs", []).append({"tier": tier, "ms": ms, "ok": ok,
                                                        "t0": max(0.0, round(t1 - ms / 1000.0, 2)), "t1": t1,
                                                        "nlines": len(res.get("lines") or []),
                                                        "cost_usd": (res.get("meta") or {}).get("total_cost_usd"),
                                                        "err": None if ok else ("killed" if killed else str(res.get("error"))[:40]),
                                                        **schema_stats(res)})
            if ok:
                self.tier_ms[tier].append(ms)
            if st.final:
                return
            limited = None if ok or killed else self._limit_answer(job, rec, res, partial=bool(st.answers))
            if limited is not None:      # 한도: 다른 단계도 같은 경로라 끊고 사유 안내로 끝낸다(먼저 나간 빠른 답이 있으면 그 답을 유지)
                other = "deep" if tier == "fast" else "fast"
                if other not in st.done:
                    st.kill(other)
                if st.answers:
                    self._multi_final(job, st, st.last_ok, self._limit_err(limited))
                else:
                    self._multi_final(job, st, limited, self._limit_err(limited))
                return
            sec = round((time.time() - job.t_recv), 1)
            other = "deep" if tier == "fast" else "fast"
            if tier == "deep":
                if ok and other not in st.done:
                    st.kill("fast")  # deep 가 먼저 성공: fast 중단, 단일 최종
                if ok:
                    st.answers.append(self._answer(st, "deep", res, ms, job.qid))
                    self._say(f"자세한 답 도착 ({sec}초)")
                    if job.qid not in self._nocache and not (self.rpc and (self.rpc.get(job.qid) or None)
                                                             and self.rpc.get(job.qid).n_calls):
                        self.cache.put(job.key, res, ms, sig=answer_sig(self._job_route(job).cache_route, job.q),
                                       epoch=self.cache_epoch)  # 응답 캐시에는 최종(deep) 답만
                    self._publish_part(job, rec, st, ms, cost=(res.get("meta") or {}).get("total_cost_usd"), final=True)
                    self._multi_final(job, st, res, None)
                elif st.answers:
                    err = "deep_timeout" if res.get("error") == "timeout" else "deep_fail"
                    if err == "deep_timeout":
                        self._say("자세한 답 시간 초과(빠른 답 유지)", level="warn")
                    else:
                        self._say("자세한 답 실패(빠른 답 유지)", level="warn")
                    self._multi_final(job, st, st.last_ok, err)
                elif other in st.done:
                    self._multi_final(job, st, res, None)  # 둘 다 실패: 기존 오류 경로
                # 그 밖: fast 진행 중 → fast 결과를 기다린다
            else:  # fast
                if ok:
                    st.answers.append(self._answer(st, "fast", res, ms, job.qid))
                    st.last_ok = res
                    st.first_rel = time.time() - job.t_recv
                    self.ttfa_ms.append(int(st.first_rel * 1000))
                    self._say(f"빠른 답 도착 ({sec}초)")
                    self._publish_part(job, rec, st, ms, cost=(res.get("meta") or {}).get("total_cost_usd"),
                                       final=other in st.done)
                    if other in st.done:  # deep 가 이미 실패
                        derr = st.done[other].get("error")
                        self._multi_final(job, st, res, "deep_timeout" if derr == "timeout" else "deep_fail")
                    else:
                        self._write_part(job, st, res)
                elif other in st.done:  # deep 도 실패
                    self._multi_final(job, st, st.done[other], None)

    def _publish_part(self, job, rec, st, ms, cost=None, final=False):
        """대시보드: 답이 나올 때마다 part 이벤트 1회 + 갱신된 query 요약. ms 는 t_recv 기준 그 답이 나온 시각."""
        a = st.answers[-1]
        at = int((time.time() - job.t_recv) * 1000)
        pending = [] if final else (["deep"] if a["tier"] == "fast" else [])
        if rec is None:
            return
        rec.setdefault("answers", []).append({"n": a["n"], "tier": a["tier"], "ms": at, "lines": list(a["lines"]),
                                              "cost_usd": cost, "conf": a["conf"]})
        if rec.get("ttfa_ms") is None:
            rec["ttfa_ms"] = at
        rec.update(lines=list(a["lines"]), conf=a["conf"], tiers_pending=pending)
        if not final:
            rec["status"] = "part"
        self.bus.publish("part", {"qid": rec["qid"], "n": a["n"], "tier": a["tier"], "ms": at, "conf": a["conf"],
                                  "cost_usd": cost, "lines": list(a["lines"]), "nlines": len(a["lines"]),
                                  "final": final, "tiers_pending": pending, "t": time.time()})
        self.bus.publish("query", summary(rec))

    def _write_part(self, job, st, res):
        """첫 답(fast): status="part", 누적 answers, tiers_pending={"deep"} 를 윈도우(WINDOW_MULTI칸)에 쓴다."""
        st.phase = "part"
        with self.lock:
            if job.qid in self.giveups:
                return
        rec = {"status": "part", "qid": job.qid, "intent": job.q["intent"], "cached": False,
               "t": int(time.time()), "ms": int((time.time() - job.t_recv) * 1000),
               "lines": list(res["lines"]), "src": res.get("src", ""), "conf": res.get("conf", "low"),
               "answers": [dict(a) for a in st.answers], "total_ms": int((time.time() - job.t_recv) * 1000),
               "tiers_pending": ["deep"]}
        if st.answers[-1].get("refs"):
            rec["refs"] = st.answers[-1]["refs"]
        written, errs = self.slots.write_window(job.slot, WINDOW_MULTI, rec)
        self._note_slot_errors(errs)

    def _multi_final(self, job, st, res, final_err):
        st.final = True
        st.phase = "final"
        ok = bool(res.get("ok"))
        self._finish(job.qid, job.sid, job.q["intent"], job.key, job.slot, job.t_recv, res, False,
                     cost=sum(((r.get("meta") or {}).get("total_cost_usd") or 0.0) for r in st.done.values()),
                     has_text="text" in job.q, answers=st.answers if ok else None, final_err=final_err,
                     cost_row=False, first_rel=st.first_rel)
        st.final_ev.set()

    def _finalize(self, res: dict, q: dict, rec: dict | None, remote: bool = True, pid: str | None = None) -> dict:
        """이름 토큰을 wowdb로 병렬 해석(6개, 12초)한 뒤 finalize_refs 로 확정 (계약 15.2/15.3)."""
        ents_all = [e for e in (res.get("entities") or {}).values() if isinstance(e, dict)]
        known = {(e.get("k"), str(e.get("n", "")).lower()) for e in ents_all}
        ko_n: dict = {}
        for e in ents_all:       # 한글 이름은 한 엔티티뿐일 때만 이미 아는 이름(동명이 둘이면 원격 해석에 맡긴다)
            if e.get("ko"):
                ko_n[(e.get("k"), str(e["ko"]).lower())] = ko_n.get((e.get("k"), str(e["ko"]).lower()), 0) + 1
        known |= {kk for kk, c in ko_n.items() if c == 1}
        pairs = [(k, n) for k, n in claude_runner.collect_name_tokens(res) if (k, n.lower()) not in known]
        resolved: dict = {}
        if pairs and self.resolver is not None:
            resolved = self.resolver.resolve_many(pairs, level=q.get("level"), remote=remote,
                                                  faction=q.get("faction"), race=q.get("race"), cls=q.get("class"))
        if pairs:
            ok_n = sum(1 for v in resolved.values() if v)
            self._say(f"이름 확정 {ok_n}/{len(pairs)}건", pub=f"이름 확정 {ok_n}/{len(pairs)}건")  # 이름 내용 금지
        koKR = q.get("locale") == "koKR"
        self._keep_quest_ids(res, q, pid)
        harvested = {k: dict(v) for k, v in (res.get("entities") or {}).items() if isinstance(v, dict)}
        res = claude_runner.finalize_refs(res, q.get("meta"), ko=self.names.snapshot() if koKR else None,
                                          resolver=lambda k, n: resolved.get((k, n.strip().lower())),
                                          level=q.get("level"))
        res["lines"] = [_drop_empty_parens(x) for x in res.get("lines") or []]  # 지운 토큰 자리의 '()' 정리
        res = self._apply_local(res, koKR, q.get("meta"))
        # 결정적 자동 링크: 퀘스트 로그 제목과 wowlocal 결과의 한글 이름을 토큰으로 (모델이 토큰을 빠뜨려도 버튼)
        try:
            res = autolink.apply(res, self._log_quests(pid, q), harvested, limit=REFS_MAX,
                                 **self._link_sources(pid, q))
        except Exception as e:
            self._say(f"오류: 자동 링크 실패 ({type(e).__name__})", level="warn")
        if koKR:     # ref 가 한국어 이름을 갖게 된 자리의 '(한국어 이름 미확인)' 병기를 지운다(도구는 로컬 DB 만 본다)
            res = self._drop_ko_missing(res)
        return self._term_yeonque(res if koKR else strip_ko(res), q.get("text"))

    def _term_yeonque(self, res, question=""):
        """용어 '연퀘' 후처리(docs/14 40절): 모델이 쓴 연작·체인 퀘스트를 연퀘로. 순수 함수이지만 실패해도 답은 그대로 둔다."""
        try:
            return term_yeonque.normalize_res(res, question)
        except Exception as e:
            self._say(f"오류: 용어 후처리 실패 ({type(e).__name__})", level="warn")
            return res

    def _drop_ko_missing(self, res: dict) -> dict:
        """autolink.drop_ko_missing 을 안전하게: 후처리가 실패해도 답은 그대로 둔다(res 는 실패 시 바뀌지 않는다)."""
        try:
            return autolink.drop_ko_missing(res)
        except Exception as e:
            self._say(f"오류: 한국어 이름 미확인 병기 정리 실패 ({type(e).__name__})", level="warn")
            return res

    def _map_index(self) -> dict:
        """지도 이름 → uiMapID: 로컬 DB(areas uimap) + 애드온이 알려 준 지역 이름(NAMES m<id>)."""
        idx = {k: set(v) for k, v in (self.local.map_index() if self.local is not None else {}).items()}
        for k, name in self.names.snapshot().items():
            if k.startswith("m:") and k[2:].isdigit():
                idx.setdefault(re.sub(r"\s+", "", name).casefold(), set()).add(int(k[2:]))
        return idx

    def _gear(self, pid: str | None) -> tuple[list, list]:
        """프로필 equipment/bags → 아이템 후보(장비는 slot·eq=1, 가방은 bag=1, 로컬 DB 의 한국어 이름·품질·아이콘)."""
        if not pid or self.profiles is None or self.local is None:
            return [], []
        out = []
        for cat, flag in (("equipment", "eq"), ("bags", "bag")):
            try:
                c = self.profiles._call("get_category", pid, cat, limit=200) or {}
            except Exception:
                c = {}
            recs = [r for r in (c.get("data") or c.get("records") or []) if isinstance(r, dict)]
            ids = [r.get("itemID") or r.get("id") for r in recs]
            info = self.local.item_info([i for i in ids if isinstance(i, int)])
            items = []
            for r, i in zip(recs, ids):
                e = info.get(i)
                if not e:
                    continue
                e = dict(e)
                e[flag] = 1
                if flag == "eq" and isinstance(r.get("slot"), int):
                    e["slot"] = r["slot"]
                items.append(e)
            out.append(items)
        return out[0], out[1]

    def _link_sources(self, pid: str | None, q: dict) -> dict:
        gear, bags = self._gear(pid)
        cls, lv = q.get("class"), q.get("level")
        chain = self.local.chain_names(q.get("faction")) if self.local is not None else []
        return {"map_index": self._map_index(), "cur_map": (q.get("meta") or {}).get("mapid"),
                "cur_zone": (q.get("meta") or {}).get("zone") or None, "gear": gear,
                "chain": chain,
                "bags": bags,
                "local_lookup": (lambda ph: self.local.lookup_phrases(ph, cls, lv)) if self.local is not None else None,
                "en_lookup": self.local.lookup_english if self.local is not None else None,
                "npc_lookup": self.local.npc_info if self.local is not None else None}

    def enrich_fact_ref(self, r: dict) -> dict:
        """확인된 사실의 NPC 참조에 종류·툴팁 필드를 채운 사본(NPC 가 아니거나 로컬 DB 가 없으면 그대로)."""
        if self.local is None or r.get("k") != "g":
            return r
        tmp = {"refs": [dict(r)]}
        autolink.enrich_npc_refs(tmp, self.local.npc_info)
        return tmp["refs"][0]

    def _keep_quest_ids(self, res: dict, q: dict, pid: str | None) -> None:
        """숫자 퀘스트 토큰 {q:ID} 가 로컬/wowdb 에 없어도 플레이어 퀘스트 로그(프로필 포함)나 위키 체인 단계에서 이름이
        나오면 엔티티를 넣어 finalize_refs 가 토큰을 지우지 않게 한다."""
        texts = list(res.get("lines") or [])
        if isinstance(res.get("report"), dict):
            texts.append(json.dumps(res["report"], ensure_ascii=False))
        ids = {int(m.group(2)) for t in texts if isinstance(t, str) for m in claude_runner.TOKEN_RE.finditer(t)
               if m.group(1) == "q" and m.group(2).strip().isdigit()}
        ents = res.setdefault("entities", {}) if isinstance(res.get("entities"), dict) or "entities" not in res \
            else res["entities"]
        if not ids or not isinstance(ents, dict):
            return
        log = {x["id"]: x for x in self._log_quests(pid, q)}
        for i in ids:
            key = f"q:{i}"
            if key in ents:
                continue
            e = None
            if i in log:
                e = {"k": "q", "id": i, "ko": log[i]["title"], "src": "log"}
                if isinstance(log[i].get("lv"), int):
                    e["lv"] = log[i]["lv"]
            if self.local is not None:
                le = self.local.entity("q", i) or self.local.chain_quest(i, q.get("faction"))
                if le:
                    e = {**le, **(e or {})}  # 로그 제목이 1순위, 로컬/위키는 빈 칸(n, 좌표)만
            if e:
                if not e.get("n"):
                    e["n"] = e.get("ko", "")
                ents[key] = e

    def _log_quests(self, pid: str | None, q: dict) -> list:
        """플레이어 퀘스트 로그: Q 메타의 퀘스트 + 프로필 `quests` 카테고리(진행 중, id·한글 제목·레벨)."""
        out = {}
        for x in (q.get("meta") or {}).get("quests") or []:
            if isinstance(x, dict) and isinstance(x.get("id"), int) and x.get("title"):
                out[x["id"]] = {"id": x["id"], "title": x["title"], "lv": x.get("lv")}
        if pid and self.profiles is not None:
            try:
                cat = self.profiles._call("get_category", pid, "quests", limit=200) or {}
            except Exception:
                cat = {}
            for r in cat.get("data") or cat.get("records") or []:
                if isinstance(r, dict) and isinstance(r.get("id"), int) and r.get("title") and r["id"] not in out:
                    out[r["id"]] = {"id": r["id"], "title": r["title"], "lv": r.get("lv")}
        return list(out.values())

    def local_mcp_for(self, q: dict, pid: str | None = None) -> dict:
        """질의별 wowlocal 인자: 검증된 진영(q['faction'])을 --faction 으로 붙인다. 서버가 인자를 지원할 때만.
        pid 의 프로필 파일이 있으면 --profile(읽기 전용, local_chain 진행 대조)도 붙인다."""
        cfg = {"command": self.local_mcp["command"], "args": list(self.local_mcp.get("args") or [])}
        if self.local_mcp.get("env"):
            cfg["env"] = dict(self.local_mcp["env"])
        fac = q.get("faction")
        if fac in LOCAL_FACTIONS and self._local_faction_ok:
            cfg["args"] += ["--faction", fac]
        race = q.get("race")  # validate_query 가 이미 ^[A-Za-z_]{2,20}$ 로 검증
        if isinstance(race, str) and _RACE_RE.match(race) and self._local_race_ok:
            cfg["args"] += ["--race", race]
        cls = q.get("class")  # UnitClass 토큰(MAGE), validate_query 검증
        if isinstance(cls, str) and _RACE_RE.match(cls) and self._local_class_ok:
            cfg["args"] += ["--class", cls]
        lvl = q.get("level")  # validate_query 가 1~100 정수로 검증
        if isinstance(lvl, int) and not isinstance(lvl, bool) and 1 <= lvl <= 100 and self._local_level_ok:
            cfg["args"] += ["--level", str(lvl)]
        m = q.get("meta") or {}
        xpc, xpm = m.get("xpc"), m.get("xpm")          # validate_meta 가 짝·범위를 검증한 정수
        if isinstance(xpc, int) and isinstance(xpm, int) and not isinstance(xpc, bool) and self._local_xp_ok:
            cfg["args"] += ["--xp-cur", str(xpc), "--xp-max", str(xpm)]
        if pid and PID_RE.match(pid) and self.profiles is not None and self._local_profile_ok:
            try:
                if self.profiles.exists(pid):
                    cfg["args"] += ["--profile", str(self.profiles.profile_path(pid))]
            except Exception:
                pass                      # 프로필이 없거나 못 읽어도 진행 정보 없이 계속
        return cfg

    def _apply_local(self, res: dict, koKR: bool, meta: dict | None = None) -> dict:
        """빈 값만 채운다. 한국어 이름: 퀘스트 로그 제목 > NAMES 학습 > 로컬 name_ko.
        wowdb 로 확인한 값(포에버 기준)은 덮지 않고, 로컬은 없는 필드(한국어 이름, 좌표)만 채운다."""
        qtitles = {x["id"]: x["title"] for x in (meta or {}).get("quests") or [] if x.get("id") and x.get("title")}

        def fix(e):
            if not isinstance(e, dict) or e.get("k") not in ("q", "g", "i", "s") or not isinstance(e.get("id"), int):
                return e
            e = dict(e)
            if e["k"] in ("s", "i") and self.local is not None:  # 기술·아이템: 빈 칸(한국어, 아이콘, 품질, 랭크)만
                le = self.local.entity(e["k"], e["id"]) or {}
                for f in ("ic", "q", "lv", "rank"):
                    if f in le and f not in e:
                        e[f] = le[f]
                if e["k"] == "s":
                    if koKR and le.get("ko") and not e.get("ko"):
                        e["ko"] = le["ko"]
                    return e
            if koKR and e["k"] == "q" and e["id"] in qtitles:  # 게임이 실제로 보여 주는 제목이 1순위
                e["ko"] = qtitles[e["id"]]
            if self.local is None:
                return e
            le = self.local.entity(e["k"], e["id"])
            if not le:
                return e
            if koKR and le.get("ko") and not e.get("ko"):
                e["ko"] = le["ko"]
            if e["k"] == "g" and not any(f in e for f in ("map", "x", "y")):  # 좌표는 묶음으로만(지도 섞임 방지)
                for f in ("map", "x", "y"):
                    if f in le:
                        e[f] = le[f]
            return e
        res["refs"] = [fix(e) for e in res.get("refs") or []]
        res["entities_used"] = {k: fix(e) for k, e in (res.get("entities_used") or {}).items()}
        return res

    def _slot_refs(self, refs, qid=None) -> list:
        """슬롯에 싣는 refs 의 한 지점: 게임용 필터(ip, hp, src 제외, REFS_MAX) + 로컬 DB 보강(_addon_fields).
        슬롯 레코드를 쓰는 모든 경로(줄 먼저 쓰기 _on_lines, _finish, 누적 답, _write_part, 진행 factrefs)가 이것을 부른다."""
        out = [{a: b for a, b in r.items() if a not in ("ip", "hp", "src")} for r in (refs or [])[:REFS_MAX]
               if isinstance(r, dict)]
        out = self._addon_fields(out, qid)
        if os.environ.get("WASK_REFS_LOG") == "1":   # 진단(기본 꺼짐): 이름·대화 원문 없이 필드 유무와 길이만
            self._say(refs_summary(out, qid), level="info")
        return out

    def _addon_fields(self, refs: list, qid=None) -> list:
        """슬롯에 쓰기 직전 마지막 보강(로컬 DB 값의 애드온 전달, docs/11 19.4). 빈 칸만 채운다. 모든 출력 경로(새 답,
        캐시 적중, 확인된 사실 폴백, 누적 답, 진행 레코드 사실 버튼)가 여기를 지난다.
        - `lk`(koKR, ko 가 없을 때): 로컬 한국어 이름(엔티티 name_ko, 없으면 names_ko 표). 애드온은 클라이언트 API 이름 다음,
          영어 n 앞에 쓴다. ko 로 넣지 않는 것은 클라이언트 이름이 앞서게 하기 위해서다. `ds` = 그 이름의 출처 표기.
          앞 단계가 채운 `ko` 가 로컬 DB 이름과 같으면 그 `ko` 에도 `ds` 를 싣는다.
        - 앞 단계가 채운 NPC 좌표가 로컬 DB 대표 좌표와 같으면 `dx` 를 싣는다(다른 좌표, 예: wowdb 값에는 싣지 않는다).
        - NPC 좌표: x/y 가 없으면 로컬 대표 좌표 묶음(map, x, y). `dx` = 그 좌표의 출처 표기.
        - 퀘스트: 목표 좌표가 없으면 시작 NPC `st` {id, n?, lk?, ds?, map?, x?, y?, dx?}, 같은 목표의 택일 `alt` [{id, lk?, ds?}].
          `loc="local"` 목표 좌표에 출처가 없으면 `dx` = 기본 원천.
        출처 표기는 localdb.source_label(DB 의 ko_source, locations.origin, meta)에서만 만든다."""
        if self.local is None or not isinstance(refs, list):
            return refs
        L = self.local
        koKR = qid is not None and (self._recs.get(qid) or {}).get("locale") == "koKR"

        def name_of(k, i, ent):
            lk = (ent or {}).get("ko") or L.ko(k, i)
            return (lk, L.name_source(k, i)) if lk else (None, None)

        out = []
        for r in refs:
            if not (isinstance(r, dict) and r.get("k") in ("q", "g", "i") and type(r.get("id")) is int):
                out.append(r)
                continue
            try:
                r = dict(r)
                k, i = r["k"], r["id"]
                le = L.entity(k, i) or {}
                if koKR and not r.get("ko") and not r.get("lk"):
                    lk, ds = name_of(k, i, le)
                    if lk:
                        r["lk"] = lk
                        if ds:
                            r["ds"] = ds
                elif koKR and r.get("ko") and "ds" not in r:
                    # 앞 단계(_apply_local, 자동 링크, 로컬 도구 엔티티)가 채운 이름: 값이 로컬 DB 이름과 같을 때만 출처를 싣는다
                    # (퀘스트 로그 제목·NAMES 사전처럼 게임이 준 다른 이름에는 싣지 않는다)
                    db_ko = le.get("ko") or L.ko(k, i)
                    if db_ko and str(r["ko"]).strip() == str(db_ko).strip():
                        ds = L.name_source(k, i)
                        if ds:
                            r["ds"] = ds
                if k == "g" and (r.get("x") is None or r.get("y") is None) \
                        and le.get("x") is not None and le.get("y") is not None:
                    r.update(map=le["map"], x=le["x"], y=le["y"])
                    dx = L.coord_source("g", i)
                    if dx:
                        r["dx"] = dx
                elif k == "g" and "dx" not in r and le.get("x") is not None and _same_point(r, le):
                    # 앞 단계가 채운 좌표: 로컬 DB 대표 좌표와 같을 때만 출처를 싣는다(wowdb·게임이 준 다른 좌표에는 싣지 않는다)
                    dx = L.coord_source("g", i)
                    if dx:
                        r["dx"] = dx
                if k == "q":
                    if r.get("loc") == "local" and r.get("x") is not None and "dx" not in r:
                        dx = L.base_source()
                        if dx:
                            r["dx"] = dx
                    if "st" not in r and not (r.get("map") and r.get("x") is not None and r.get("y") is not None):
                        st = L.quest_starter(i)
                        if st:
                            ko = st.pop("ko", None)
                            if koKR and ko:
                                st["lk"] = ko
                                st.pop("n", None)   # koKR 에서 lk 가 있으면 영어 n 은 쓰이지 않는다(크기 절약)
                                ds = L.name_source("g", st["id"])
                                if ds:
                                    st["ds"] = ds
                            if st.get("x") is not None:
                                dx = L.coord_source("g", st["id"])
                                if dx:
                                    st["dx"] = dx
                            r["st"] = st
                    if "alt" not in r:
                        alt = []
                        for a in L.quest_alts(i):
                            e = {"id": a}
                            if koKR:
                                lk, ds = name_of("q", a, L.entity("q", a))
                                if lk:
                                    e["lk"] = lk     # 택일 줄 이름(애드온은 refs 밖 id 라 클라이언트 API 다음에 쓴다)
                                    if ds:
                                        e["ds"] = ds
                            alt.append(e)
                        if alt:
                            r["alt"] = alt
            except Exception as e:   # 보강 실패는 답을 막지 않는다(그때까지 채운 사본)
                self._say(f"오류: 애드온 표시 보강 실패 ({type(e).__name__})", level="warn")
            out.append(r)
        return out

    # ---------- 출력 ----------
    def _finish(self, qid, sid, intent, key, slot, t_recv, res, cached, gen_ms=None, cost=None, has_text=False,
                answers=None, final_err=None, cost_row=True, first_rel=None):
        b = self._beats.pop(qid, None)   # 최종 레코드를 쓰기 전에 하트비트를 멈춘다(덮어쓰기 방지)
        if b is not None:
            b.stop()
        ms = int((time.time() - t_recv) * 1000)
        ok = bool(res.get("ok"))
        rec = {"status": "ok" if ok else "error", "qid": qid, "intent": intent,
               "cached": cached, "t": int(time.time()), "ms": ms}
        if ok:   # 슬롯·기록·대화 기억에 들어가기 전 마지막 확정: 캐시 적중과 확인된 사실 폴백처럼 _finalize 를 거치지 않은 답도 여기서 거른다
            qtext = (self._recs.get(qid) or {}).get("question", "")
            res = self._term_yeonque(res, qtext)
            if answers:
                self._term_yeonque({"answers": answers}, qtext)
            rec.update(lines=list(res["lines"]), src=res.get("src", ""), conf=res.get("conf", "low"))
            if res.get("salvaged"):
                rec["salvaged"] = True
            noted = res.get("noted")   # 26 D5: 이번 답으로 기억한 것(선택 필드, 애드온 Query.lua 가 읽는다)
            if isinstance(noted, str) and noted.strip():
                rec["noted"] = noted.strip()[:80]
            elif isinstance(noted, list) and noted:
                rec["noted"] = [str(x)[:80] for x in noted if str(x).strip()][:3]
            if self.grounding_slot and res.get("ls"):  # --grounding-slot 일 때만
                rec["gr"], rec["ls"] = res["gr"], res["ls"]
            if res.get("refs"):
                rec["refs"] = self._slot_refs(res["refs"], qid)  # 게임용 (ip, hp 없음) + 로컬 DB 보강
        else:
            rec["err"] = str(res.get("error") or "error")[:60]
            if res.get("msg"):
                rec["msg"] = str(res["msg"])[:80]   # 예: 'wowdb 응답이 없어 중단했습니다'
            self.stats["errors"] += 1
        if ok and final_err and not answers:  # 22.1: 확인된 사실 폴백(status="ok", err=deep_timeout|deep_fail)
            rec["err"] = final_err
        if ok and answers:  # 20.2: 누적 답, 최상위 필드는 최신 답과 같다
            rec.update(answers=[dict(a) for a in answers], total_ms=ms, tiers_pending=[])
            for a in rec["answers"]:
                if isinstance(a.get("refs"), list):
                    a["refs"] = self._addon_fields(a["refs"], qid)
            if final_err:
                rec["err"] = final_err
            if first_rel is not None and self._window_used(first_rel, ms / 1000, slot_rpc=qid in self._rpc_on) \
                    >= self._win_by_qid.get(qid, WINDOW):
                rec["err"] = "slots"  # 최종 답 전에 윈도우 소진(추정)
        self._nocache.discard(qid)
        self._rpc_on.discard(qid)
        self._mcp_by_qid.pop(qid, None)
        self._game_by_qid.pop(qid, None)
        sess = self.rpc.get(qid) if self.rpc is not None else None
        win = self._win_by_qid.pop(qid, WINDOW)
        if win == WINDOW_MULTI and not answers and ask_polls(ms / 1000) >= win:  # 25.4 윈도우 소진(추정)
            rec["err"] = "slots"
        if sess is not None and sess.batches and self.rpc.window_exhausted(sess, win):
            # 호출 슬롯이 응답 슬롯을 앞당겨 소진: 윈도우가 남지 않았으면 오류 (18.4)
            rec = {"status": "error", "qid": qid, "intent": intent, "cached": cached, "t": rec["t"], "ms": ms,
                   "err": "slots"}
            ok = False
            self.stats["errors"] += 1
        want = self._want_by_qid.pop(qid, None)
        if want:
            rec["want"] = list(want)  # 다음 답에 얹는 상태 요청 (17.5)
        with self.lock:
            skip = qid in self.giveups
        with self._early_lock:
            early = self._early.pop(qid, None)
        early_same = bool(early and ok and early.get("written") and rec.get("status") == "ok"
                          and list(rec.get("lines") or []) == early["lines"])
        dash = self._recs.get(qid)
        written = []
        if skip:
            self._say(f"완료(슬롯 쓰기 생략, 취소됨) {qid} {ms}ms",
                      pub=f"완료(슬롯 쓰기 생략, 취소됨) {qid} {ms}ms")
        elif early_same:
            written = list(early["written"])
            self._say(f"완료(먼저 쓴 답과 같음, 슬롯 다시 쓰지 않음) {qid} {ms}ms",
                      pub=f"완료(먼저 쓴 답과 같음) {qid} {ms}ms")
        else:
            written, errs = self.slots.write_window(slot, win, rec)  # report/sources는 슬롯에 넣지 않는다
            self._note_slot_errors(errs)
            tag = "캐시 적중" if cached else ("완료" if ok else f"오류({rec['err']})")
            tail = (f"{ms}ms → 슬롯 {written[0] if written else '-'}~"
                    f"{written[-1] if written else '-'} ({len(written)}개)")
            self._say(f"{tag} {qid} {tail}", level="info" if ok else "error", pub=f"{tag} {qid} {tail}")
        mem = self._thread_by_qid.pop(qid, None)
        limited = bool(res.get("limit"))     # 한도 안내 답은 대화 이력·스레드 메모리에 넣지 않는다(답이 아니다)
        if dash and ok and written and not limited:  # 게임에 실제로 전달한 턴만 대화 이력에 (계약 12.3)
            self._add_turn(sid, {"intent": dash["intent"], "text": dash["question"]}, rec["lines"], ref_map(res))
        if mem is not None and dash and written and not limited:  # 26.3: 슬롯을 쓴 뒤 스레드 메모리 기록(수 ms, 모델 호출 없음)
            self._thread_turn(mem, qid, dash, res, rec, ok)
        if sess is not None:
            self.rpc.close(qid)
            if dash is not None:
                dash["rpc"] = list(sess.items)
            if sess.n_calls:
                self._say(f"게임 호출 {sess.n_calls}건(캐시 {sess.n_cached}건) 완료")
        if dash:
            if not ok and rec.get("err") == "slots":
                res = {**res, "ok": False, "error": "slots"}
            self._complete_record(dash, res, ok, cached, cost, rec, written)
        # 질문 텍스트·메타 내용은 기록하지 않는다: intent, has_text, 키 해시만
        if cost_row:
            self.costs.add({"t": time.time(), "qid": qid, "intent": intent, "has_text": bool(has_text),
                            "key_hash": key_hash(key), "cached": cached, "ok": ok,
                            "tier": None if cached else "deep", **cost_fields(cost, res),
                            "ms": gen_ms if gen_ms is not None else ms, "err": rec.get("err")})

    EXIT_PERSIST_WAIT_S = 15.0   # 러너 정리 스레드 최악 시간(grace 5 + 강제 종료 뒤 대기 5 + 배출 join 2×2 = 14초)보다 길게

    def _persist_after_exit(self, dash: dict) -> None:
        """결과 즉시 반환(docs/32 3.3)으로 러너가 먼저 돌아오면 timing.exit(result→프로세스 종료 기록)가 아직 비어 있다.
        러너의 정리 스레드가 그 dict 를 제자리에서 채우므로(dash["timing"] 이 같은 객체를 가리킨다), 끝나면 같은 qid 로 한 줄 더
        저장한다(RecordFile.load 는 같은 qid 중 마지막 줄을 쓴다). 끝나지 않으면 더하지 않는다."""
        ex = (dash.get("timing") or {}).get("exit") if isinstance(dash.get("timing"), dict) else None
        if not isinstance(ex, dict) or ex.get("done") is not False:
            return

        def run():
            end = time.monotonic() + self.EXIT_PERSIST_WAIT_S
            while time.monotonic() < end:
                if ex.get("done"):
                    try:
                        self.store.persist(dash)
                    except Exception:
                        pass
                    return
                time.sleep(0.1)
        threading.Thread(target=run, daemon=True, name="wowf-exit-persist").start()

    def _complete_record(self, dash, res, ok, cached, cost, rec, written):
        now = time.time()
        rp = res.get("report") or {}
        dash.update(status="done" if ok else "error", cached=cached, conf=rec.get("conf"), t_done=now,
                    ms=int((now - dash["t_recv"]) * 1000),
                    cost_usd=cost if cost is not None else (0.0 if cached else None),
                    **{k: True for k in ("cost_unknown", "cost_estimated") if (res.get("meta") or {}).get(k)},
                    lines=list(rec.get("lines") or []), headline=rp.get("headline", ""), err=rec.get("err", ""),
                    report=rp, sources=list(res.get("sources") or []),
                    link_conflict=list(res.get("link_conflict") or []),
                    entities=add_zone_ko({**{k: v for k, v in (dash.get("entities") or {}).items()},
                                          **dict(res.get("entities_used") or {})}, self.names.snapshot(),
                                         dash.get("locale") == "koKR"))
        dash["tiers_pending"] = []
        dash["stage_limits"] = stage_list(dash)
        dash["progress"] = None  # 진행 중일 때만 (계약 22, 대시보드 모양)
        self._stage(dash, "done" if ok else "error")
        if written:
            dash["slots"] = {"start": written[0], "end": written[-1], "written_t": now}
        self.bus.publish("query", summary(dash))
        self.bus.publish("answer", detail(dash))
        dash["log"] = self.logring.find((dash.get("qid"),), since=dash.get("t_recv"))   # 이 질의 ID 가 든 로그 줄
        try:
            self.store.persist(dash)   # 영구 기록(화이트리스트 필드만, 질문 원문 포함, 맥락 문장·보고서 본문 없음)
        except OSError as e:
            self._say(f"오류: 질의 기록 저장 실패 {type(e).__name__}", level="error")
        self._persist_after_exit(dash)
        if self.history_path:  # --keep-history: 질문, 컨텍스트, report 보관 (기본 꺼짐)
            try:
                self.history_path.parent.mkdir(parents=True, exist_ok=True)
                with open(self.history_path, "a", encoding="utf-8") as f:
                    f.write(json.dumps(detail(dash), ensure_ascii=False) + "\n")
            except OSError as e:
                self._say(f"오류: 이력 저장 실패 {e}", level="error")

    # ---------- 실행 ----------
    def start(self):
        if not self.worker.is_alive():
            self.worker.start()

    def kill_inflight(self) -> None:
        """진행 중인 질문의 claude 와 그 자식(MCP 서버)을 기존 취소 경로의 트리 종료(`claude_runner.kill_tree`)로 끝낸다. 서비스가 끝난 뒤 고아로 남지 않게 한다."""
        for st in list(self._active.values()):
            for tier in ("fast", "deep"):
                for p in list(st.procs.get(tier) or []):
                    try:
                        claude_runner.kill_tree(p)
                    except Exception:   # noqa: BLE001  (정리 실패가 종료를 막지 않는다)
                        pass

    def stop(self, wait: float = 2.0):
        self.stop_event.set()
        self.kill_inflight()
        for b in list(self._beats.values()):
            b.stop()
        if self.worker.is_alive():
            self.worker.join(timeout=wait)

    def apply_control(self, cmd: "str | None") -> None:
        """제어 파일에서 받은 명령(`service_control.COMMANDS`)을 적용한다. 없으면 아무것도 하지 않는다."""
        if cmd == "pause" and not self.paused:
            self.paused = True
            self._say("제어: 질문 처리를 멈춥니다(새 질의를 받지 않음)", pub="질문 처리를 멈춥니다")
        elif cmd == "resume" and self.paused:
            self.paused = False
            self._say("제어: 질문 처리를 다시 시작합니다", pub="질문 처리를 다시 시작합니다")
        elif cmd == "stop":
            self._say("제어: 종료 요청을 받았습니다", pub="종료 요청을 받았습니다")
            self.stop_event.set()

    def poll_control(self) -> None:
        """실행 루프가 부르는 제어 파일 확인. 제어 파일의 어떤 내용이나 읽기 오류도 서비스를 멈추게 하지 않는다(처음 한 번만 로그에 남긴다)."""
        try:
            self.apply_control(self.control.poll())
        except Exception as ex:   # noqa: BLE001
            if not self.control_error_said:
                self.control_error_said = True
                self._say(f"제어 파일을 처리하지 못했습니다(무시하고 계속합니다): {type(ex).__name__}: {ex}")

    def run(self, max_seconds: float | None = None):
        self.start()
        t0 = time.monotonic()
        self._say(f"서비스 시작: {self.service_name}, {MARKERS[self.variant]} 프레임, {self.tail.path} tail (슬롯 {self.slots.root})",
                  pub=f"서비스 시작: {self.service_name}")
        try:
            while not self.stop_event.is_set():
                mono = time.monotonic()
                if self.control is not None:
                    self.poll_control()
                self.poll_once()
                if self.rpc is not None:
                    self.rpc.tick()
                if self.collect is not None:
                    self.collect.tick()
                self.extensions.tick()
                self.retention_tick()   # 시작 시 1회 + 6시간마다 (계약 26.4)
                if max_seconds is not None and mono - t0 >= max_seconds:
                    break
                time.sleep(max(0.0, POLL_SEC - (time.monotonic() - mono)))
        except KeyboardInterrupt:
            pass
        finally:
            self.stop()
            if self.collect is not None:
                self.collect.close()    # 받은 제목과 진행 상태를 저장하고 끝낸다(이미 받은 제목은 유지)
            self.extensions.close()     # 붙은 확장이 하던 일을 저장하고 끝낸다
            self._say(f"서비스 종료: {json.dumps(self.stats, ensure_ascii=False)}")


def _as_paths(repo_or_paths) -> "wask_paths.Paths":
    """저장소 폴더(개발 체크아웃) 또는 Paths. 저장소 폴더면 개발 배치로 본다(기존 호출 호환)."""
    return repo_or_paths if isinstance(repo_or_paths, wask_paths.Paths) else wask_paths.Paths.dev(repo_or_paths)


def make_rpc(repo: "Path | wask_paths.Paths") -> "rpc_bridge.RpcBridge":
    paths = _as_paths(repo)
    cat = paths.catalog
    check = None
    try:
        import wask.api_catalog as api_catalog
        check = lambda api, entry, args: api_catalog.is_allowed(api, entry, args)  # noqa: E731  (사전 검사)
    except Exception:
        pass
    return rpc_bridge.RpcBridge(paths.rpc_dir, rpc_bridge.RpcCache(paths.rpc_cache),
                                write_calls=lambda s, r: None, catalog=str(cat) if cat.is_file() else None, check=check)


def load_lexicon(db_path: Path):
    """근거 검증 엔티티 사전(docs/16): 로컬 DB 에서 1회 적재. 실패하면 검증을 끈다."""
    try:
        import wask.grounding as grounding
        t0 = time.perf_counter()
        lex = grounding.Lexicon.from_sqlite(db_path)
        print(f"[ask] 근거 검증 사전 적재 {time.perf_counter() - t0:.2f}초")
        return lex
    except Exception as e:
        print(f"[ask] 경고: 근거 검증 꺼짐 ({type(e).__name__})")
        return None


def load_profiles(root: Path) -> "ProfileLink | None":
    """E 의 profiles.ProfileStore 를 연결한다. 없으면 상태 기억 기능을 끈다."""
    try:
        import wask.profiles as _profiles
        return ProfileLink(_profiles.ProfileStore(root), root, module=_profiles)
    except Exception as e:  # 아직 없거나 생성 실패
        print(f"[ask] 경고: 플레이어 상태 기억 꺼짐 ({type(e).__name__}: {e})")
        return None


def chain_counts(db_path) -> dict:
    """대시보드 local_db 요약용: 큐레이션 체인 표 건수(docs/14 13절). 표나 파일이 없으면 0."""
    import sqlite3
    out = {"chains": 0, "chain_steps": 0}
    if not db_path or not Path(db_path).is_file():
        return out
    try:
        con = sqlite3.connect(f"file:{Path(db_path).as_posix()}?mode=ro", uri=True)
        try:
            for tb in out:
                if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (tb,)).fetchone():
                    out[tb] = con.execute(f"SELECT COUNT(*) FROM {tb}").fetchone()[0]
        finally:
            con.close()
    except sqlite3.Error:
        pass
    return out


def local_mcp_config(paths: "wask_paths.Paths", db_path: Path) -> dict:
    """로컬 DB MCP(wowlocal) 실행 설정. 설치 환경 배치에서는 쓰기 캐시 위치(--wowf-io-cache)를 인자로 준다(개발 배치는 인자가 같다)."""
    return paths.mcp_command("local_mcp", "--db", str(db_path), *paths.wowf_io_args())


def wiki_mcp_config(repo: "Path | wask_paths.Paths") -> dict | None:
    """LLM 위키 MCP(wowwiki) 실행 설정. 위키 폴더와 서버 파일이 있을 때만."""
    wiki_dir = _as_paths(repo).wiki_dir
    if not (wiki_dir.is_dir() and wask_paths.mcp_available("wiki_mcp")):
        return None
    return wask_paths.mcp_command("wiki_mcp", "--wiki-dir", str(wiki_dir))


def main(argv=None) -> int:
    try:
        return _main(argv)
    finally:
        wask_paths.activate(None)       # 이 프로세스의 현재 배치는 main 이 도는 동안만 정한다(시험에서 main 을 여러 번 불러도 새지 않는다)


def build_parser() -> argparse.ArgumentParser:
    """서비스 옵션 파서. `wask serve`(wask.cli)가 데이터를 풀기 전에 같은 파서로 인자를 먼저 검사한다."""
    ap = argparse.ArgumentParser(description="WowAskService(정식) / WowAskService-dev(dev) 백엔드 서비스", allow_abbrev=False)   # 약어 옵션 금지: wask serve 가 옵션 이름 그대로 읽는다
    ap.add_argument("--game-root", default=None,
                    help="읽기 전용: Logs\\General.log 위치. 기본은 환경 변수 WOWF_GAME_ROOT, 없으면 " + DEFAULT_GAME_ROOT)
    ap.add_argument("--variant", choices=sorted(wask_paths.VARIANTS), default=None,
                    help="서비스 변형: prod=WowAskService(애드온 WowAsk, 프레임 WFA), dev=WowAskService-dev(애드온 WowAsk-dev, 프레임 WFD). "
                         "기본은 환경 변수 WASK_VARIANT, 없으면 설치 환경 배치는 prod, 개발 체크아웃 배치는 dev. 변형마다 슬롯·쓰기 위치·락이 달라 둘이 함께 떠도 겹치지 않는다")
    ap.add_argument("--repo", default=str(REPO), help="개발 체크아웃의 저장소 루트(위치 규칙은 wask_paths.Paths.dev)")
    ap.add_argument("--resource-dir", default=None,
                    help="설치 환경 배치: 읽기 자원(패키지) 폴더. 기본은 환경 변수 WASK_RESOURCE_DIR, 없으면 개발 체크아웃 배치(wask_paths.Paths.installed)")
    ap.add_argument("--data-dir", default=None,
                    help="쓰기 데이터 폴더(사용자 데이터 폴더). 기본은 환경 변수 WASK_DATA_DIR, 없으면 개발 배치는 --repo 아래, 설치 환경 배치는 OS 의 사용자 폴더")
    ap.add_argument("--slots-root", default=None,
                    help="기본 <repo>/dev/WowAskDevSlots(개발 체크아웃 dev), <repo>/dev/WowAskSlots(개발 체크아웃 prod), <쓰기 폴더>/slots(설치 환경 배치)")
    ap.add_argument("--cache", default=None, help="기본 data/ask/cache.json. 상대 경로는 --repo(설치 환경 배치는 쓰기 폴더) 기준")
    ap.add_argument("--costs", default=None, help="기본 data/ask/costs.jsonl")
    ap.add_argument("--persona", default=None, help="페르소나(호칭·말투) 저장 파일(기본 data/ask/persona.json, 상대 경로는 --repo 기준, git 제외)")
    ap.add_argument("--from-start", action="store_true")
    ap.add_argument("--daily-usd", type=float, default=None)
    ap.add_argument("--budget", type=float, default=None, help="요청당 --max-budget-usd (기본 없음)")
    ap.add_argument("--model", default=claude_runner.MODEL)
    ap.add_argument("--timeout", type=int, default=None, help="(호환) 깊은 답 하드 상한 초. 기본 --hard-cap")
    ap.add_argument("--hard-cap", type=int, default=HARD_CAP, help="깊은 답 하드 상한 초(계약 25, 기본 180)")
    ap.add_argument("--no-salvage", action="store_true", help="멈춤 뒤 수집 자료로 답하는 salvage 끔")
    ap.add_argument("--fast-timeout", type=int, default=FAST_TIMEOUT, help="fast(빠른 답) 타임아웃 초")
    ap.add_argument("--no-fast", action="store_true", help="(호환) 빠른 답 끔. 기본이 이미 꺼짐(계약 22)")
    ap.add_argument("--fast-answer", action="store_true", help="1Q-N답(fast+deep 병렬). 기본 꺼짐(계약 22)")
    ap.add_argument("--no-grounding", action="store_true", help="근거 검증(관찰 모드) 끔")
    ap.add_argument("--grounding-slot", action="store_true", help="근거 검증 결과(gr, ls)를 슬롯에도 씀(기본 꺼짐)")
    ap.add_argument("--no-local", action="store_true", help="로컬 DB(data/db/local.sqlite, wowlocal MCP) 끔")
    ap.add_argument("--fake-fast-delay", type=float, default=None, help="가짜 runner fast tier 지연(초)")
    ap.add_argument("--no-claude", "--fake", dest="fake", action="store_true", help="가짜 runner")
    ap.add_argument("--fake-delay", type=float, default=3.0)
    ap.add_argument("--fake-conf", default="mid", choices=["high", "mid", "low"])
    ap.add_argument("--fake-fail", default=None, help="가짜 runner가 이 오류 코드로 실패")
    ap.add_argument("--fake-mix", action="store_true", help="가짜 runner: 호출마다 conf/오류를 돌려가며")
    ap.add_argument("--fake-short", action="store_true", help="가짜 runner: 긴 답변(13줄, NPC 참조) 대신 3줄")
    ap.add_argument("--no-wowdb", action="store_true", help="이름 토큰을 wowdb로 해석하지 않음(이름 글자 폴백)")
    ap.add_argument("--forget", default=None, metavar="PID|all",
                    help="저장된 플레이어 상태와 그 pid 가 낀 스레드 메모리, 게임 호출 캐시 삭제 후 종료")
    ap.add_argument("--forget-thread", default=None, metavar="TID", help="스레드 메모리 하나 삭제 후 종료")
    ap.add_argument("--thread-memory", choices=("disk", "ram", "off"), default="disk",
                    help="스레드 메모리(계약 26.1, 최근 4턴·스레드 15개 LRU): disk=data/ask/threads, ram=종료 시 사라짐, off=기존 세션 이력 4턴")
    ap.add_argument("--retention-days", type=float, default=retention_mod.THREAD_DAYS,
                    help="스레드 메모리 보관 일수(마지막 갱신 기준, 기본 30)")
    ap.add_argument("--no-retention", action="store_true", help="보관 기간 정리 끔(계약 26.4)")
    ap.add_argument("--no-profiles", action="store_true", help="플레이어 상태 기억(STATE/want) 끔")
    ap.add_argument("--no-rpc", action="store_true", help="게임 API 프록시(wowgame MCP) 끔")
    ap.add_argument("--collect", choices=("quests", "ids"), default=None,
                    help="퀘스트 한국어 제목 수집(계약 27): 서비스 시작 뒤 첫 HELLO 에서 한 번 시작. quests=지도 단위, "
                         "ids=한국어 제목이 없는 퀘스트 ID 를 직접 조회. 요청 파일 data/ask/collect/request.json 도 감시")
    ap.add_argument("--no-collect", action="store_true", help="제목 수집(CP/QT/QS, 요청 파일 감시) 끔")
    ap.add_argument("--no-prefetch", action="store_true", help="사전 병렬 조회(prefetch.py, 계약 23) 끔")
    ap.add_argument("--local-first", action="store_true",
                    help="로컬 우선 모드: 사전 조회(로컬 DB, 위키)만으로 충분한 질문(이름이 일치하고 조회가 모두 성공, 추천/공략/비교 질문 아님)은 "
                         "깊은 답에서 웹 검색, 웹 문서 읽기, wowdb 도구를 빼서 느린 원격 호출을 만들지 않는다. 기본은 꺼짐")
    ap.add_argument("--fake-wowdb", action="store_true", help="--fake 에서도 실제 wowdb 이름 해석 사용")
    ap.add_argument("--max-seconds", type=float, default=None)
    ap.add_argument("--dashboard-port", type=ports.parse_port_arg, default=ports.AUTO, metavar="auto|N",
                    help="대시보드(FE 전용) 포트. 기본 auto: 127.0.0.1 의 18000 부터 1씩 올리며 비어 있는 첫 포트(18000번대가 모두 점유되면 19000번대로, 19999 까지. 실행마다 바뀌는 것이 정상. "
                         "주소는 시작 로그·wask doctor·service.json). N>0 은 고정(사용 중이면 오류), 0 은 OS 가 고르는 임시 포트(시험용)")
    ap.add_argument("--no-dashboard", action="store_true")
    ap.add_argument("--no-icon-fetch", action="store_true", help="대시보드 아이콘(?f=)을 받지 않고 디스크 캐시만 사용")
    ap.add_argument("--no-query-records", action="store_true",
                    help="data/ask/queries.jsonl(끝난 질의 최근 200건, 질문 원문 포함, 이 PC 로컬) 기록 끔")
    ap.add_argument("--keep-history", action="store_true",
                    help="data/ask/history.jsonl에 질문·컨텍스트·report 보관 (기본 꺼짐)")
    return ap


def _main(argv=None) -> int:
    ap = build_parser()
    a = ap.parse_args(argv)
    if a.timeout is None:
        a.timeout = a.hard_cap   # 계약 25: 깊은 답은 하드 상한만(단계별 멈춤은 러너 watchdog)
    if a.no_prefetch:
        claude_runner.PREFETCH_ENABLED = False
    if a.local_first:
        claude_runner.LOCAL_FIRST = True
    try:
        paths = wask_paths.Paths.from_options(repo=a.repo, resource_dir=a.resource_dir, data_dir=a.data_dir, variant=a.variant)
        layout_default = wask_paths.resolve_variant(None, paths.mode, {})
        _, source = wask_paths.variant_source(a.variant, paths.mode)
    except ValueError as ex:             # 환경 변수 WASK_VARIANT 의 잘못된 값
        print(f"[ask] 오류: {ex}")
        return 2
    variant_note = ""
    if source == "env" and paths.variant != layout_default:      # 환경 변수가 배치의 기본을 뒤집은 것은 눈에 띄게 적는다
        variant_note = f" [변형: 환경 변수 {wask_paths.ENV_VARIANT}, 이 배치의 기본 {layout_default} 와 다름]"
    wask_paths.activate(paths)           # 인자를 받을 수 없는 곳(실행기의 작업 폴더 등)이 같은 배치를 쓴다
    forgetting = bool(a.forget or a.forget_thread)
    lock = single_instance.InstanceLock(paths.lock, paths.service_name, paths.variant)    # 삭제 실행도 같은 락을 잡는다(실행 중인 서비스가 지운 것을 되살린다)
    try:
        lock.acquire()
    except single_instance.AlreadyRunning as ex:
        if forgetting:
            pid = ex.info.get("pid")
            print(f"[ask] 오류: {ex.holder} 가 실행 중입니다{f'(pid {pid})' if pid else ''}. "
                  "서비스를 끈 뒤 --forget / --forget-thread 를 실행하세요(실행 중인 서비스가 지운 것을 다시 저장합니다)")
            return EXIT_FORGET_BUSY
        print(f"[ask] 오류: {ex}")
        return EXIT_ALREADY_RUNNING
    except single_instance.LockUnavailable as ex:
        print(f"[ask] 오류: 락 파일을 열 수 없습니다(쓰기 위치 {paths.write_root}): {ex.cause}")
        return EXIT_LOCK_UNAVAILABLE
    _set_console_title(paths.service_name, not forgetting)
    dash_sock = None
    try:
        if not forgetting and not a.no_dashboard:       # 비어 있는 포트를 bind 한 소켓을 그대로 대시보드에 넘긴다(검사 뒤 bind 하는 경합이 없다)
            try:
                dash_sock = ports.acquire(a.dashboard_port)
            except ports.PortUnavailable as ex:
                print(f"[ask] 오류: {ex}")
                return EXIT_PORT_UNAVAILABLE
        return _serve(a, paths, variant_note, dash_sock, lock.started)
    finally:
        if dash_sock is not None:
            dash_sock.close()
        lock.release()


def _coexistence_warnings(paths) -> list:
    """개발 체크아웃 서비스가 같은 변형의 설치 환경 서비스와 함께 떠 있으면 알린다(거부하지 않는다). 둘은 같은 게임 로그의 같은 표지를 처리해
    한 질의에 답이 두 번 나올 수 있다. 설치 환경 서비스의 락을 O_CREAT 없이 열어 잠금을 시도해 판단한다(`single_instance.held_by`)."""
    if paths.mode != "dev":
        return []
    try:
        other = wask_paths.user_data_root(variant=paths.variant) / "service.lock"
    except NotImplementedError:
        return []
    if other == paths.lock:
        return []
    info = single_instance.held_by(other)
    if info is None:
        return []
    pid = info.get("pid")
    return [f"같은 변형({paths.variant})의 설치 환경 {wask_paths.service_name(paths.variant)} 가 실행 중입니다{f'(pid {pid})' if pid else ''}. "
            f"{wask_paths.marker(paths.variant)} 프레임을 둘 다 처리해 답이 두 번 나올 수 있습니다. 둘 중 하나를 끄거나 다른 변형(--variant)으로 띄우세요 ({other})"]


def _attached_to_console() -> bool:
    """표준 출력이나 표준 오류가 콘솔(tty)에 붙어 있는가. 파이프·파일로 돌리는 실행(시험, --fake 점검, 자식 프로세스)은 아니다."""
    for stream in (sys.stdout, sys.stderr):
        try:
            if stream is not None and stream.isatty():
                return True
        except (OSError, ValueError, AttributeError):
            continue
    return False


def _set_console_title(name: str, serving: bool) -> None:
    """콘솔 창 제목을 서비스 이름으로(Windows 콘솔에 붙어 있을 때만. 프로세스의 이미지 이름은 python.exe 그대로다).
    콘솔이 아니면 ctypes 를 불러오지 않는다: 네이티브 DLL 로드는 시험의 쓰기 감사 훅이 위반으로 보는 호출이다."""
    if serving and os.name == "nt" and _attached_to_console():
        try:
            import ctypes
            ctypes.windll.kernel32.SetConsoleTitleW(name)
        except (OSError, AttributeError):
            pass


def _serve(a, paths, variant_note: str = "", dash_sock=None, started=None) -> int:
    game_root = wask_paths.resolve_game_root(a.game_root)
    store = SlotStore(paths.resolve(a.slots_root, paths.slots_root), variant=paths.variant)
    if not store.root.is_dir():
        print(f"[ask] 경고: 슬롯 폴더 없음 {store.root} — 설치 환경은 `wask install`, 개발 체크아웃은 `python -X utf8 -m wask.slots init --variant {paths.variant} --root {store.root}`(tools/wowf_ask 폴더에서) 필요")
    # 설정 저장소는 하나(쓰기 주체가 서비스 하나). 연결 계층과 대시보드가 같은 객체를 쓴다. 대시보드가 없어도 선택은 읽는다
    from wask.settings_store import SettingsError, SettingsStore
    import wask.connect.selection as connect_selection
    from wask.connect.runtime import ConnectRuntime, RunDefaults
    settings = None
    try:
        settings = SettingsStore(paths.settings, validators={"selection": connect_selection.normalize})
    except SettingsError as e:      # 설정 파일을 읽지 못해도 서비스는 설정 API 없이 올라온다(선택 없음: claude.cli 와 --model)
        print(f"[ask] 경고: 설정 파일을 읽지 못함 ({e}) — 설정 API 없이 계속")
    fake_ask = make_fake_ask(a.fake_delay, a.fake_conf, a.fake_fail, mix=a.fake_mix, long=not a.fake_short,
                             fast_delay=a.fake_fast_delay) if a.fake else None
    # 연결 계층(docs/36e): 질의마다 활성 선택의 스냅샷. 선택이 없으면 claude.cli 와 --model(서명 claude_cli|<모델>, 현행 그대로).
    # --fake 는 질의 경로를 가짜 runner 로 고정하고(서명 fake|<모델>), 연결 계층은 대시보드의 모델 선택 화면에만 쓴다
    connect_rt = ConnectRuntime(settings, paths, cache_route=cache_route, src_dir=paths.code_dir, fake_ask=fake_ask,
                                defaults=RunDefaults(model=a.model, budget=a.budget, timeout=a.timeout))
    ask_fn = fake_ask if a.fake else connect_rt.claude_cli_ask(a.model)
    profiles = None if a.no_profiles else load_profiles(paths.profiles_dir)
    threads_root = paths.threads_dir
    if a.forget_thread:
        tid = memory.norm_tid(a.forget_thread)
        if not tid:
            print("[ask] 오류: --forget-thread 값은 스레드 코드(대문자·숫자 6~7자, 계약 28절) 또는 default")
            return 2
        ok = memory.ThreadStore(threads_root).delete(tid)
        print(f"[ask] 스레드 메모리 삭제: {1 if ok else 0}개")
        return 0
    if a.forget:
        target = a.forget.lower()
        if target != "all" and not PID_RE.match(target):
            print("[ask] 오류: --forget 값은 8자리 16진 pid 또는 all")
            return 2
        n = profiles._call("forget", None if target == "all" else target, default=0) if profiles is not None else 0
        ts = memory.ThreadStore(threads_root)
        nt = ts.forget_all() if target == "all" else ts.forget_pid(target)
        rc = rpc_bridge.RpcCache(paths.rpc_cache)
        if target == "all":
            nr = len(rc.data)
            rc.data.clear()
            if rc.path and rc.path.exists():
                rpc_bridge._write_json_atomic(rc.path, {})
        else:
            nr = rc.forget_pid(target)
        print(f"[ask] 삭제: 프로필 {n}개, 스레드 메모리 {nt}개, 게임 호출 캐시 {nr}건"
              + ("" if profiles is not None else " (프로필 저장소 없음)"))
        return 0
    print(f"[ask] {paths.service_name}: 변형 {paths.variant}, 프레임 {MARKERS[paths.variant]}, 쓰기 위치 {paths.write_root}{variant_note}")
    for note in _coexistence_warnings(paths):
        print(f"[ask] 경고: {note}")
    threads = None
    if a.thread_memory != "off":
        threads = memory.ThreadStore(threads_root, mode=a.thread_memory)
    local, local_cfg = None, None
    db_path = paths.db_path
    if not a.no_local:
        import wask.localdb as localdb
        local = localdb.LocalDb.open(db_path)
        if local is not None and wask_paths.mcp_available("local_mcp"):
            local_cfg = local_mcp_config(paths, db_path)
        print(f"[ask] 로컬 DB: {'연결' if local else '없음'}{', wowlocal MCP' if local_cfg else ''}")
    wiki_cfg = wiki_mcp_config(paths)
    print(f"[ask] LLM 위키: {'wowwiki MCP' if wiki_cfg else '없음'}")
    resolver = None
    if not a.no_wowdb or local is not None:
        import wask.wowdb as wowdb
        offline = a.no_wowdb or (a.fake and not a.fake_wowdb)  # 원격 wowdb 를 쓰지 않는 모드: 로컬+캐시만
        resolver = wowdb.Resolver(client=wowdb.OfflineClient() if offline else None,
                                  cache=wowdb.EntityCache(paths.entities_cache), local=local)
    svc = AskService(game_root, store, Cache(paths.resolve(a.cache, paths.cache)), CostLog(paths.resolve(a.costs, paths.costs)),
                     ask_fn=ask_fn, daily_usd=a.daily_usd, from_start=a.from_start,
                     history_path=paths.history if a.keep_history else None,
                     names=NamesKo(paths.names_ko), resolver=resolver,
                     profiles=profiles, rpc=None if a.no_rpc else make_rpc(paths),
                     catalog_path=paths.catalog,
                     fast=a.fast_answer and not a.no_fast, fast_timeout=a.fast_timeout, deep_timeout=a.timeout,
                     local=local, local_mcp=local_cfg, wiki_mcp=wiki_cfg,
                     lexicon=load_lexicon(db_path) if (local is not None and not a.no_grounding) else None,
                     grounding_slot=a.grounding_slot, threads=threads,
                     cache_epoch=compute_cache_epoch(paths.base_dir, db_path if not a.no_local else None,
                                                     src_dir=paths.code_dir, wiki_dir=paths.wiki_dir),
                     records=None if a.no_query_records else qhistory.RecordFile(paths.queries),
                     persona=persona_mod.PersonaStore(paths.resolve(a.persona, paths.persona)),
                     # 답 캐시 서명의 경로와 모델: 실제 호출에 쓰는 값. 가짜 runner 의 답은 별도 경로라 실제 실행에서 재사용되지 않는다
                     route_id=FAKE_ROUTE_ID if a.fake else ClaudeCliExecutor.route_id, model=a.model,
                     router=None if a.fake else connect_rt)
    svc.retention = retention_mod.Retention(
        threads=threads, cache=svc.cache, rpc_cache=svc.rpc.cache if svc.rpc is not None else None,
        profiles_dir=paths.profiles_dir, history_path=paths.history,
        days=a.retention_days, enabled=not a.no_retention)
    svc.retention.busy = svc.busy_tids
    import wask.playground as playground
    playground.install(svc)   # playground 입구(docs/36f 2절): 슬롯 쓰기 차단 래퍼, svc.playground
    from wask.audit_log import AuditLog
    import wask.addon_select as addon_select
    audit = AuditLog(paths.audit)   # 대시보드 쓰기와 게임 안 선택(SEL set)이 같은 감사 로그 한 개를 쓴다
    if not a.fake:
        addon_select.attach(svc, connect_rt, audit)   # 게임 안 구독·모델 선택(계약 47, docs/36i)
    print(f"[ask] 스레드 메모리: {a.thread_memory}, 보관 정리: "
          f"{'끔' if a.no_retention else f'{a.retention_days:g}일'}")
    server = None
    if not a.no_dashboard:
        import wask.dashboard_server as dashboard_server
        from wask.connect.api import ConnectApi
        try:
            server = dashboard_server.start(svc, sock=dash_sock, icons_dir=paths.icons_dir, icon_fetch=not a.no_icon_fetch,
                                            static_dir=paths.dashboard_dir, css_dir=paths.css_dir,
                                            settings=settings, audit=audit, connect=ConnectApi(connect_rt))
            svc.dashboard_port = server.server_address[1]
            print(f"[ask] 대시보드: {service_info.url_for(svc.dashboard_port)} (FE 전용 포트, 실행마다 바뀔 수 있다)")
        except OSError as e:
            print(f"[ask] 경고: 대시보드를 열지 못함 ({e}) — 서비스는 계속")
    collect_channel = None
    if not a.no_collect and not paths.collect_enabled:
        print("[ask] 제목 수집: 끔 (설치 환경 배치는 수집값을 쓰지 않는다, docs/36c 5.2)")
    if not a.no_collect and paths.collect_enabled:
        mgr = collect_mod.CollectManager(
            paths, channel=rpc_bridge.CollectChannel(svc.rpc, lambda s, c, r: svc.slots.write_window(s, c, r), svc.collect_busy),
            say=lambda m: svc._say(m), db_path=db_path)
        svc.collect = mgr
        if a.collect in ("quests", "ids"):
            mgr.request_auto(ids=a.collect == "ids")
        print(f"[ask] 제목 수집: {f'--collect {a.collect} (첫 HELLO 에서 시작)' if a.collect else '요청 파일 감시'} "
              f"(data/ask/collect/, 사이드카 data/db/collected/quest_titles_ko.json)")
        collect_channel = mgr.channel
    for hook in EXTENSIONS:        # 바깥 실행기가 넣은 시작 훅(wask.extensions). 제품 서비스는 비어 있다
        hook(svc, paths, collect_channel, db_path)
    svc.salvage_enabled = not a.no_salvage
    if not a.fake:
        connect_rt.start_background_checks()   # 경로 상태 확인 한 번(모델 호출 없음, agy 제외, docs/36e A-21)
        connect_rt.start_status_keeper(svc.stop_event)   # 이어서 TTL 보다 짧은 간격으로 상태를 다시 확인한다(서비스가 도는 동안, 모델 호출 없음, docs/36e 2.2)
    signal.signal(signal.SIGINT, lambda *_: svc.stop_event.set())
    if started is not None:      # FE 가 읽는 상태 파일: 락을 쥔 동안만 유효하고 정상 종료하면 지운다
        svc.control = service_control.Receiver(service_control.control_path(paths), started)   # 트레이의 제어 파일(같은 실행의 started 만 받는다)
        service_info.write(paths, started=started, port=svc.dashboard_port, version=VERSION)
    try:
        svc.run(a.max_seconds)
    finally:
        if started is not None:
            service_info.remove(paths, started)
        if server:
            dashboard_server.stop(server)
    return 0


if __name__ == "__main__":
    sys.exit(main())
