"""계약 19.6: wago.tools DB2 공개 CSV 내보내기(포에버 빌드 고정) 받기와 잠금.

- CSV 경로만(`/db2/<Table>/csv?build=...&locale=...`). HTML(`/db2`) 은 요청하지 않는다.
- 핫픽스 변형: 로케일 뒤에 `.hotfix` 를 붙인 키(`enUS.hotfix`)는 같은 표의 핫픽스 적용 내보내기(`&useHotfixes=1`)다. 캐시 파일은
  `<Table>.enUS.hotfix.csv`. 기본 내보내기에 없는 핫픽스 전용 행이 더 들어 있다. koKR 는 useHotfixes 를 무시하므로 enUS 만 받는다.
- 테이블·로케일당 1회, 순차, 요청 간격 >= 1.2초, UA `wowf-db/1.0 (open-source data build)`. 받은 파일은 캐시를 재사용한다.
  잠금의 `user_agent` 는 그 파일들을 실제로 받을 때 보낸 값이다(이미 받은 파일을 캐시로만 읽을 때는 바꾸지 않는다).
- 파일별 SHA-256 을 SOURCES.lock.json 의 `wago.files` 에 고정한다. 잠금과 다르면 실패한다.
- 표준 라이브러리만 쓴다. 변환은 wago_transform.py.
"""
from __future__ import annotations

import csv
import hashlib
import io
import time
import urllib.error
import urllib.request
from pathlib import Path

WAGO_BUILD = "1.60.1.71346"
WAGO_PRODUCT = "wowf"
WAGO_BASE = "https://wago.tools/db2/{table}/csv"
# 데이터 팩을 만들 때 보내는 요청의 식별 문자열(사실 기반). 사용자 PC 의 아이콘 캐시(iconstore.py)는 따로 쓴다.
USER_AGENT = "wowf-db/1.0 (open-source data build)"
MIN_INTERVAL = 1.25
WAGO_LICENSE = "Blizzard Entertainment game data via wago.tools DB2 export; no open-source license claimed"
HOTFIX_VARIANT = "hotfix"      # 로케일 키 접미사(`enUS.hotfix`): `&useHotfixes=1` 로 받은 같은 표

# (테이블, 로케일들). enUS 는 locale 파라미터 없이 요청(사이트 기본값).
WAGO_TABLES: list[tuple[str, tuple[str, ...]]] = [
    ("SpellName", ("koKR", "enUS")),
    ("Spell", ("koKR",)),
    ("SpellMisc", ("enUS",)),
    ("SpellLevels", ("enUS",)),
    ("SkillLine", ("koKR", "enUS")),
    ("SkillLineAbility", ("enUS",)),
    ("SkillRaceClassInfo", ("enUS",)),
    ("Talent", ("enUS",)),
    ("TalentTab", ("koKR", "enUS")),
    ("ChrSpecialization", ("koKR",)),
    ("TraitNode", ("enUS",)),
    ("TraitDefinition", ("enUS",)),
    ("TraitNodeEntry", ("enUS",)),
    ("TraitNodeXTraitNodeEntry", ("enUS",)),
    ("TraitEdge", ("enUS",)),
    ("TraitCond", ("enUS",)),
    ("TraitNodeGroupXTraitCond", ("enUS",)),
    ("TraitNodeGroupXTraitNode", ("enUS",)),
    ("SkillLineXTraitTree", ("enUS",)),
    ("SpellReagents", ("enUS",)),
    ("SpellEffect", ("enUS",)),
    # 주문 수치와 설명 변수 풀이(spell_data.py)
    ("SpellDuration", ("enUS",)),
    ("SpellRange", ("enUS",)),
    ("SpellRadius", ("enUS",)),
    ("SpellCastTimes", ("enUS",)),
    ("SpellCooldowns", ("enUS",)),
    ("SpellPower", ("enUS",)),
    ("SpellAuraOptions", ("enUS",)),
    ("SpellTargetRestrictions", ("enUS",)),
    ("SpellCategories", ("enUS",)),
    ("SpellCategory", ("enUS",)),
    ("SpellDescriptionVariables", ("enUS",)),
    ("SpellXDescriptionVariables", ("enUS",)),
    ("SpellProcsPerMinute", ("enUS",)),
    ("ItemEffect", ("enUS",)),
    ("ItemXItemEffect", ("enUS",)),
    ("SpellItemEnchantment", ("koKR", "enUS")),
    ("Achievement", ("koKR", "enUS")),
    ("Achievement_Category", ("koKR", "enUS")),
    ("Faction", ("koKR", "enUS")),
    ("FactionTemplate", ("enUS",)),
    ("ChrRaces", ("koKR", "enUS")),
    ("ChrClasses", ("koKR", "enUS")),
    ("LFGDungeons", ("koKR", "enUS")),
    ("DungeonEncounter", ("koKR", "enUS")),
    ("Map", ("koKR", "enUS")),
    ("AreaTable", ("koKR", "enUS")),
    ("UiMap", ("koKR", "enUS")),
    ("UiMapAssignment", ("enUS",)),                 # OpenMap 던전 입구 대륙 야드 → 존 지도 좌표
    ("ItemSparse", ("koKR", "enUS", "enUS.hotfix")),    # enUS.hotfix: 핫픽스 전용 아이템의 영어 이름·속성(wago_transform.fill_item_hotfix)
    ("Item", ("enUS",)),
    ("ContentTuning", ("enUS",)),                   # 던전 조율 레벨(LFGDungeons/MapDifficulty.ContentTuningID)
    ("MapDifficulty", ("enUS",)),                   # 인스턴스 지도 ↔ ContentTuningID, 입장 레벨 문구
    ("ItemExtendedCost", ("enUS",)),                # 명예·평판·화폐 비용 표(어느 상품에 붙는지는 서버 상점 표)
    ("TaxiNodes", ("enUS", "koKR")),                # 비행 지점(이름, 대륙 좌표, 진영별 탈것) → travel.py
    ("TaxiPath", ("enUS",)),                        # 비행 경로(이웃, 비용) → travel.py
    ("Creature", ("koKR", "enUS")),                 # 클라이언트 NPC 이름(일부: 소환수·탈것 등). 빈 한국어 이름 채우기
    ("GameObjects", ("koKR", "enUS")),              # 클라이언트 고정 배치 오브젝트(표지판 등) 이름. 빈 한국어 이름 채우기
    ("ItemSet", ("koKR", "enUS")),                  # 아이템 세트 구성품과 이름
    ("ItemSetSpell", ("enUS",)),                    # 세트 효과(필요 개수, 주문)
]


class WagoError(RuntimeError):
    pass


def to_int(v):
    """CSV 칸 → int. 정수로 읽히지 않으면 None(`3.0` 은 3)."""
    try:
        return int(v)
    except (TypeError, ValueError):
        try:
            f = float(v)
            return int(f) if f.is_integer() else None
        except (TypeError, ValueError):
            return None


def to_float(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def nonblank(v):
    """공백이 아닌 문자열만."""
    return v if isinstance(v, str) and v.strip() else None


def split_locale(locale: str) -> tuple[str, str | None]:
    """`enUS.hotfix` → ("enUS", "hotfix"). 접미사가 없으면 변형은 None."""
    base, _, variant = locale.partition(".")
    return base, (variant or None)


def url_for(table: str, locale: str, build: str = WAGO_BUILD) -> str:
    base, variant = split_locale(locale)
    if variant not in (None, HOTFIX_VARIANT):
        raise WagoError(f"모르는 로케일 변형: {locale}")
    u = WAGO_BASE.format(table=table) + f"?build={build}"
    u += f"&locale={base}" if base != "enUS" else ""
    return u + ("&useHotfixes=1" if variant else "")


def cache_path(raw_dir: Path, table: str, locale: str, build: str = WAGO_BUILD) -> Path:
    return Path(raw_dir) / "wago" / build / f"{table}.{locale}.csv"


def sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


class Fetcher:
    """순차 HTTP GET. 요청 사이 최소 간격을 지킨다. 테스트는 fetch 함수를 주입한다."""

    def __init__(self, interval: float = MIN_INTERVAL, sleep=time.sleep, clock=time.monotonic):
        self.interval, self.sleep, self.clock = interval, sleep, clock
        self.last = None
        self.count = 0

    def __call__(self, url: str) -> bytes:
        if self.last is not None:
            wait = self.interval - (self.clock() - self.last)
            if wait > 0:
                self.sleep(wait)
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/csv"})
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                ctype = r.headers.get("Content-Type", "")
                data = r.read()
        except urllib.error.HTTPError as ex:
            raise WagoError(f"{url}: HTTP {ex.code}") from None
        except urllib.error.URLError as ex:
            raise WagoError(f"{url}: {ex.reason}") from None
        finally:
            self.last = self.clock()
            self.count += 1
        if "text/csv" not in ctype:
            raise WagoError(f"{url}: CSV 가 아님({ctype}): {data[:120]!r}")
        return data


def recorded_user_agent(prev: str | None, requested: int, update: bool) -> str:
    """잠금에 적을 UA. 요청을 보내지 않았으면 기록된 값을 그대로 둔다(이미 보낸 요청의 기록을 바꾸지 않는다).
    새로 받았으면 지금 값. 이전 값과 지금 값으로 받은 파일이 섞이면 둘 다 적는다(update 는 전부 다시 받으므로 지금 값만)."""
    if not requested and prev:
        return prev
    if update or not prev:
        return USER_AGENT
    if USER_AGENT in prev.split("; "):            # 이미 둘 다 적힌 기록에 같은 값을 또 붙이지 않는다
        return prev
    return f"{prev}; {USER_AGENT}"


def fetch_tables(lock_wago: dict, raw_dir: Path, update: bool = False, fetch=None, log=print,
                 tables=WAGO_TABLES) -> dict:
    """잠금(`lock_wago['files']`)에 맞춰 캐시를 채운다. 반환: 갱신된 lock_wago 와 통계.

    - 캐시가 있고 잠금 sha256 과 같으면 요청하지 않는다.
    - 캐시가 없으면 1회 받는다. 잠금에 기록이 있으면 sha256 이 같아야 하고(다르면 실패), 없으면 기록한다.
    - update=True 면 잠금을 무시하고 모두 새로 받아 기록한다."""
    fetch = fetch or Fetcher()
    build = lock_wago.get("build", WAGO_BUILD)
    files = {} if update else {(f["table"], f["locale"]): f for f in lock_wago.get("files", [])}
    stats = {"requested": 0, "cached": 0, "bytes": 0}
    out = []
    for table, locales in tables:
        for loc in locales:
            p = cache_path(raw_dir, table, loc, build)
            want = files.get((table, loc))
            if p.is_file() and not update:
                data = p.read_bytes()
                if want and sha256(data) != want["sha256"]:
                    raise WagoError(f"캐시 {p.name} 의 SHA-256 이 잠금과 다르다")
                if want:
                    stats["cached"] += 1
                    stats["bytes"] += len(data)
                    out.append(want)
                    continue
            else:
                url = url_for(table, loc, build)
                log(f"  wago 받기 {table} {loc}")
                data = fetch(url)
                stats["requested"] += 1
                if want and sha256(data) != want["sha256"]:
                    raise WagoError(f"{table} {loc}: 받은 파일 SHA-256 이 잠금과 다르다(서버 쪽 변경). --update 로만 갱신")
                p.parent.mkdir(parents=True, exist_ok=True)
                tmp = p.with_name(p.name + ".tmp")
                tmp.write_bytes(data)
                tmp.replace(p)
            stats["bytes"] += len(data)
            rows = max(0, data.count(b"\n") - 1)
            out.append({"table": table, "locale": loc, "url": url_for(table, loc, build), "sha256": sha256(data),
                        "size": len(data), "lines": rows})
    new = dict(lock_wago)
    new.update({"product": WAGO_PRODUCT, "build": build, "used": True, "files": out,
                "user_agent": recorded_user_agent(lock_wago.get("user_agent"), stats["requested"], update),
                "min_interval_s": MIN_INTERVAL})
    if update or "acquired" not in new:
        new["acquired"] = time.strftime("%Y-%m-%d")
    for k in ("reason", "build_listed", "csv_endpoint", "client_build"):
        new.pop(k, None)
    return {"lock": new, "stats": stats}


def read_csv(raw_dir: Path, table: str, locale: str, required: list[str], build: str = WAGO_BUILD) -> list[dict]:
    """CSV 를 dict 행으로. 기대 열이 하나라도 없으면 실패(값을 추측하지 않는다)."""
    p = cache_path(raw_dir, table, locale, build)
    if not p.is_file():
        raise WagoError(f"{table} {locale} CSV 캐시가 없다. build --wago 로 받는다")
    text = p.read_bytes().decode("utf-8-sig")
    rd = csv.DictReader(io.StringIO(text, newline=""))
    cols = rd.fieldnames or []
    missing = [c for c in required if c not in cols]
    if missing:
        raise WagoError(f"{table}({locale}) 에 기대 열이 없다: {', '.join(missing)}")
    return list(rd)
