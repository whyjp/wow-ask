"""대시보드 화면 개발용 가짜 서버 (표준 라이브러리만).

docs/12-dashboard-contract.md 2절의 API 모양 그대로 가짜 데이터를 준다.
실제 서버(dashboard_server.py)와 같은 경로·헤더(CSP 포함)를 쓰므로 화면이 여기서 동작하면 실서버에서도 동작해야 한다.

    python -X utf8 tools/wowf_ask/dashboard/dev_mock.py --port 8799

시간이 지나면 새 질의가 접수 → 조사 중 → 정리 중 → 완료/오류로 진행한다.
"""
from __future__ import annotations

import argparse
import itertools
import json
import queue
import random
import re
import threading
import struct
import time
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import sys  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from wask import __version__ as _wask_version  # noqa: E402  (실제 서비스와 같은 제품 버전)
import wask.wask_paths as _wask_paths  # noqa: E402
import wask.usage as _usage  # noqa: E402  (사용량 목업이 서비스와 같은 binding·경고 판정을 쓴다)
import wask.persona as persona_mod  # noqa: E402  (페르소나 설정 화면 개발용 메모리 저장소)

PERSONA_STORE = persona_mod.PersonaStore(None)
MOCK_TOKEN = "dev-mock-token"             # 개발용 고정 토큰(실서버는 기동마다 새로 만든다)

HERE = Path(__file__).resolve().parent
CSS = HERE.parents[2] / "css"   # 와스크 CSS 원천(실서버 dashboard_server.CSS_DIR 과 같은 폴더)
STATIC = {"app.js": "text/javascript; charset=utf-8", "usage.js": "text/javascript; charset=utf-8", "providers.js": "text/javascript; charset=utf-8", "playground.js": "text/javascript; charset=utf-8", "wask-icon.svg": "image/svg+xml", "wask-icon-horde.svg": "image/svg+xml",
          "logo-claude.svg": "image/svg+xml", "logo-openai.svg": "image/svg+xml", "logo-gemini.svg": "image/svg+xml"}
CSS_FILES = ("fonts.css", "wow.css", "dashboard.css", "dashboard-providers.css", "dashboard-playground.css", "dashboard-usage.css", "faction-horde.css")
RACE_OVERRIDE = ""      # --race Orc 처럼 raceFile 토큰으로 질문 상세의 race 를 덮어쓴다(종족 자동 판별 확인용)
VARIANT = "prod"         # --variant dev 로 서비스 변형을 흉내 낸다(/api/state 의 variant·service. dev 일 때만 화면에 (dev) 가 붙는다)
FACTION_OVERRIDE = ""   # --faction Horde|Alliance 로 모든 가짜 질문 상세의 faction 을 덮어쓴다(진영 색 자동 확인용)
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; font-src 'self'; "
       "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")

# ---------------------------------------------------------------- 샘플 데이터
HUNT = {
    "intent": "hunt", "zone": "서부 몰락지대", "level": 16, "class": "HUNTER", "conf": "high",
    "question": "", "context": "종족 Human, 진영 Alliance, 직업 HUNTER, 레벨 16; 현재 위치 서부 몰락지대 (52.1, 47.3); 경험치 42%",
    "lines": ["추천: 서부 몰락지대 남쪽 해안 멀록(15-17)", "대안: 붉은마루 산맥 노스엔드 고블린(16-18)",
              "팁: 해안은 사냥꾼 펫 어그로 관리 쉬움, 판매 품목 많음"],
    "report": {
        "title": "레벨 16 사냥꾼 추천 사냥터",
        "headline": "서부 몰락지대 남쪽 해안 멀록이 지금 레벨과 동선에 가장 맞습니다",
        "sections": [
            {"heading": "왜 여기인가", "items": ["몹 레벨 15-17로 현재 레벨과 같음", "근처 퀘스트 3개와 겹쳐 경험치 효율이 높음",
                                              "센티넬 언덕 비행 경로와 가까워 정비가 쉬움"]},
            {"heading": "동선", "items": ["센티넬 언덕 → 남서쪽 해안 따라 이동", "멀록 무리는 3-4마리씩 몰려 있으니 한 마리씩 끌기",
                                       "가방이 차면 등대 옆 상인에게 판매", "레벨 18이 되면 붉은마루 산맥으로 이동",
                                       "해안 북쪽 끝에는 정예 멀록 주의", "밤에는 시야가 좁아 펫 위치 확인"]},
        ],
        "table": {"title": "후보 사냥터 비교", "columns": ["지역", "몹 레벨", "몹", "퀘스트 연계", "이동"],
                  "rows": [["서부 몰락지대 해안", "15-17", "멀록", "3개", "가까움"],
                           ["붉은마루 산맥 노스엔드", "16-18", "고블린", "2개", "보통"],
                           ["그늘숲 서쪽", "18-20", "구울·늑대", "4개", "멀다"],
                           ["잿빛 골짜기 남부", "18-21", "사티로스", "2개", "매우 멀다"]]},
        "caveats": ["WoW 포에버 서버는 리스폰 속도가 달라 몹 밀도가 다를 수 있음", "정예 멀록 왕 근처는 혼자 피하기"],
    },
    "sources": [{"title": "Westfall - Zone - Classic wowhead", "url": "https://www.wowhead.com/classic/zone=40/westfall"},
                {"title": "멀록 해안 사냥 정리", "url": "https://wowdb.example.kr/zone/westfall"}],
    "tools": {"wowdb.search": 3, "WebFetch": 2},
}
GROWTH = {
    "intent": "growth", "zone": "엘윈 숲", "level": 12, "class": "MAGE", "conf": "mid",
    "question": "", "context": "종족 Human, 진영 Alliance, 직업 MAGE, 레벨 12; 현재 위치 엘윈 숲 (41.2, 66.0); 경험치 30%",
    "lines": ["다음: 레벨 12 서리 갑옷 상위 등급 배우기(스톰윈드)", "퀘스트: 붉은 두건단 정리 후 서부 몰락지대",
              "장비: 지능 지팡이 교체 권장"],
    "report": {
        "title": "레벨 12 마법사 다음 성장",
        "headline": "스톰윈드에서 주문을 배우고 서부 몰락지대로 넘어갈 때입니다",
        "sections": [
            {"heading": "지금 배울 주문", "items": ["서리 갑옷 2등급", "화염구 3등급", "신비한 지능 2등급"]},
            {"heading": "다음 퀘스트 흐름", "items": ["붉은 두건단 퀘스트 마무리", "호수마을 보고", "서부 몰락지대 센티넬 언덕 합류"]},
            {"heading": "장비", "items": ["경매장에서 지능 지팡이 확인", "가방 칸 확보"]},
        ],
        "table": None,
        "caveats": ["주문 비용이 소지금보다 많을 수 있음"],
    },
    "sources": [{"title": "Mage trainer spells (classic)", "url": "https://www.wowhead.com/classic/guide/mage"}],
    "tools": {"wowdb.search": 2},
}
ASK = {
    "intent": "ask", "zone": "아이언포지", "level": 22, "class": "PALADIN", "conf": "high",
    "question": "사냥꾼 펫 길들이기 어디서 배워?",
    "context": "종족 Dwarf, 진영 Alliance, 직업 PALADIN, 레벨 22; 현재 위치 아이언포지 (55.0, 47.0)",
    "lines": ["펫 길들이기는 사냥꾼 전용, 레벨 10 직업 퀘스트", "성기사는 대신 군마 소환 퀘스트(레벨 40)",
              "아이언포지 성기사 조련사: 빛의 전당"],
    "report": {
        "title": "펫 길들이기 질문",
        "headline": "펫 길들이기는 사냥꾼만 배울 수 있고, 성기사는 레벨 40에 군마 퀘스트를 받습니다",
        "sections": [{"heading": "요점", "items": ["사냥꾼 레벨 10 직업 퀘스트로 습득", "성기사는 해당 없음"]}],
        "table": None, "caveats": [],
    },
    "sources": [{"title": "Taming the Beast", "url": "https://www.wowhead.com/classic/quest=6064"},
                {"title": "잘못된 링크(무시돼야 함)", "url": "javascript:alert(1)"}],
    "tools": {"WebSearch": 1, "WebFetch": 1},
}
LOW = {
    "intent": "ask", "zone": "그늘숲", "level": 25, "class": "ROGUE", "conf": "low",
    "question": "포에버 서버 전용 숨은 상인 위치 알려줘 <script>alert(1)</script>",
    "context": "종족 Human, 진영 Alliance, 직업 ROGUE, 레벨 25; 현재 위치 그늘숲 (70.2, 30.1)",
    "lines": ["확인된 정보 없음: 포에버 전용 상인은 자료가 적음", "추정: 다크샤이어 여관 근처 소문", "인게임 확인 필요"],
    "report": {
        "title": "포에버 전용 상인 위치",
        "headline": "공개된 근거가 부족합니다. 다크샤이어 근처라는 소문만 있습니다",
        "sections": [{"heading": "찾은 단서", "items": ["커뮤니티 글 1건에 다크샤이어 언급", "공식 패치 노트에는 없음"]}],
        "table": None,
        "caveats": ["출처가 1건뿐이고 날짜가 오래됨", "서버 패치로 위치가 바뀌었을 수 있음"],
    },
    "sources": [{"title": "커뮤니티 게시글", "url": "http://forum.example.com/t/123"}],
    "tools": {"WebSearch": 3, "WebFetch": 1},
}
# 참조 토큰 샘플 (docs/11 13절). deadbeef 아이콘은 /api/icon 이 404 → 화면에서 숨김 확인용
REFS = {
    "intent": "growth", "zone": "아라시 고원", "level": 26, "class": "MAGE", "conf": "high",
    "question": "", "context": "종족 Human, 진영 Alliance, 직업 MAGE, 레벨 26; 현재 위치 아라시 고원 (45.0, 46.0)",
    "lines": ["26레벨 신규 기술: {s:8406}, {s:120}", "퀘스트: {q:7777} 진행, 보상 {i:2589} 모으기",
              "주문 비용 확인 후 {s:99999} 훈련, 로컬 DB 아이콘 {s:133} {i:6948}"],
    "report": {
        "title": "26레벨 마법사 성장: {s:8406} 습득",
        "headline": "스톰윈드에서 {s:8406}, {s:120}을 배우고 {q:7777}을 마무리하세요",
        "sections": [
            {"heading": "새 기술", "items": ["{s:8406}: 주력 단일 피해", "{s:120}: 근접 몹 대처", "{s:99999}: 이름 모르는 기술은 영어로"]},
            {"heading": "퀘스트와 재료", "items": ["{q:7777} 레벨 24, 최소 14", "{i:2589} 20개 확보 후 {q:8888}",
                                                   "{i:6948} 은 로컬 DB(fileID) 아이콘, {i:7000} 은 --icon-fail 때 실패 예"]},
        ],
        "table": {"title": "배울 기술", "columns": ["기술", "습득 레벨", "비고"],
                  "rows": [["{s:8406}", "26", "랭크 4"], ["{s:120}", "26", "랭크 3"]]},
        "caveats": ["{i:2589} 시세는 서버마다 다름"],
    },
    "entities": {
        "s:8406": {"k": "s", "id": 8406, "n": "Frostbolt", "lv": 26, "ic": 135846, "rk": 5,
                   "ip": "/assets/forever/icons/135846-a1b2c3d4.webp", "ko": "얼음 화살"},
        "s:120": {"k": "s", "id": 120, "n": "Cone of Cold", "lv": 26, "ic": 135852, "rk": 1,
                  "ip": "/assets/forever/icons/135852-0f0e0d0c.webp", "ko": "냉기 돌풍"},
        "s:99999": {"k": "s", "id": 99999, "n": "Arcane Missiles", "lv": 24, "ic": 136096, "rk": 3,
                    "ip": "/assets/forever/icons/136096-deadbeef.webp"},
        # 로컬 DB(QuestieDB/wago)로만 해석: ip 없이 ic(fileID)만 → /api/icon?f=
        "s:133": {"k": "s", "id": 133, "n": "Fireball", "lv": 1, "ic": 135812, "ko": "화염구", "src": "local"},
        "i:6948": {"k": "i", "id": 6948, "n": "Hearthstone", "ic": 134414, "ko": "귀환석", "src": "local"},
        "i:7000": {"k": "i", "id": 7000, "n": "Broken Icon", "ic": 9999998, "src": "local"},
        "q:7777": {"k": "q", "id": 7777, "n": "Stepping Stones", "lv": 24, "min": 14, "ko": "디딤돌"},
        "q:8888": {"k": "q", "id": 8888, "n": "The Lost Tablets", "lv": 27, "min": 22},
        "i:2589": {"k": "i", "id": 2589, "n": "Linen Cloth", "lv": 5, "ic": 132889,
                   "ip": "/assets/forever/icons/132889-77aa55cc.webp", "ko": "리넨 천"},
    },
    "sources": [{"title": "wowdb: Frostbolt", "url": "https://wowdb.wiki/spell/8406"}],
    "tools": {"wowdb.search": 2, "wowdb.get_entity": 3},
}
# 긴 답변 샘플 (docs/11 16.1, 16.2, 16.5): 14줄 번호 목록, NPC 참조 g(지역 한글 있음/없음), hp 있음/없음/악성
LONG_LINES = [
    "지금 할 일: 레벨 12 사냥꾼, 엘윈 숲에서 서부 몰락지대로 넘어갈 준비가 됐습니다.",
    "[퀘스트] 받을 것과 보고할 것을 먼저 정리합니다.",
    "1) {q:184} 받기: {g:246}에게서 받습니다. 남쪽 농장 길을 따라 가면 됩니다.",
    "2) {q:36} 보고: {g:237}에게 가세요. 센티넬 언덕 남서쪽 농장입니다.",
    "[준비물] 재료와 기술을 미리 챙기면 다음 퀘스트가 빨라집니다.",
    "· 재료 {i:2589} 10개를 모아 두면 다음 퀘스트에서 바로 씁니다.",
    "· 새 기술 {s:1978} 2랭크를 스톰윈드 조련사에게 배우세요(비용 확인).",
    "· 화살은 1000발 이상 들고 다니고, 화살통 가방 칸을 먼저 비우세요.",
    "[사냥 동선] 농장, 남쪽 해안 멀록, 등대 상인 순으로 돌면 이동이 짧습니다. 멀록은 3-4마리씩 몰려 있으니 "
    "펫에게 먼저 어그로를 잡게 하고 한 마리씩 끌어오세요. 해안 북쪽 끝 정예 멀록은 혼자 피하세요.",
    "[이동과 휴식] 비행 경로와 귀환석 위치만 정해 두면 됩니다.",
    "· 비행 경로: {m:센티넬 언덕@56.3,47.5} 비행 조련사와 대화해 경로를 열어 두세요.",
    "· 여관: 센티넬 언덕은 여관이 없으니 귀환석은 호수마을 또는 골드샤이어에 두세요.",
    "다음 레벨 목표: 14레벨까지 {m:Gold Coast Quarry@30.1,46.8} 근처에서, 그다음 붉은마루 산맥으로 갑니다.",
    "이름이 확인되지 않은 NPC는 Farmer Saldean 처럼 영어로 남을 수 있습니다.",
]
LONG = {
    "intent": "growth", "zone": "서부 몰락지대", "level": 12, "class": "HUNTER", "conf": "mid",
    "question": "", "context": "종족 Human, 진영 Alliance, 직업 HUNTER, 레벨 12; 현재 위치 서부 몰락지대 (56.0, 47.0)",
    "lines": LONG_LINES,
    "report": {
        "title": "레벨 12 사냥꾼 다음 성장 (긴 답변)",
        "headline": "{g:246}에게서 {q:184}를 받고 서부 몰락지대 해안으로 이동하세요",
        "sections": [
            {"heading": "퀘스트를 주는 NPC", "items": ["{g:246}: {q:184}", "{g:237}: {q:36} 보고", "{g:999}: 지역 이름은 영어만"]},
            {"heading": "던전 보스(NPC 종류 아이콘 시험)", "items": ["{g:3671}: 통곡의 동굴 첫 보스", "{g:352}: 비행 조련사", "{g:295}: 여관주인"]},
            {"heading": "준비물", "items": ["{i:2589} 10개", "{s:1978} 2랭크"]},
            {"heading": "지도 지점", "items": ["비행 경로 {m:센티넬 언덕@56.3,47.5}", "채석장 {m:Gold Coast Quarry@30.1,46.8} (entities 없음: 토큰 이름 그대로)"]},
        ],
        "table": None,
        "caveats": ["좌표는 wowdb 값이며 포에버 서버와 조금 다를 수 있음"],
    },
    "entities": {
        "m:센티넬 언덕@56.3,47.5": {"k": "m", "n": "Sentinel Hill", "ko": "센티넬 언덕", "map": 1436, "x": 56.3, "y": 47.5},
        "g:246": {"k": "g", "id": 246, "n": "Auntie Bernice Stonefield", "ko": "버니스 스톤필드 아주머니",
                  "map": 1429, "x": 34.5, "y": 84.2, "zone": "Elwynn Forest", "zone_ko": "엘윈 숲",
                  "hp": "/ko/forever/quests/givers/246-auntie-bernice-stonefield"},
        "g:237": {"k": "g", "id": 237, "n": "Farmer Furlbrow", "map": 1436, "x": 59.9, "y": 19.4,
                  "zone": "Westfall", "zone_ko": "서부 몰락지대", "hp": "/forever/quests/givers/237-farmer-furlbrow"},
        "g:999": {"k": "g", "id": 999, "n": "Farmer Saldean", "map": 1436, "x": 56.0, "y": 31.2, "zone": "Westfall",
                  "hp": "javascript:alert(1)"},
        "g:3671": {"k": "g", "id": 3671, "n": "Lady Anacondra", "ko": "여군주 아나콘드라", "nk": "boss", "cl": 1, "lv": 20,
                   "sub": "송곳니 군주", "dg": "통곡의 동굴", "map": 1413, "x": 47.7, "y": 35.0, "loc": "entrance", "zone_ko": "불모의 땅"},
        "g:352": {"k": "g", "id": 352, "n": "Dungar Longdrink", "ko": "덩가 롱드링크", "nk": "flight", "cl": 1, "lv": 55, "lx": 57,
                  "sub": "그리핀 조련사", "map": 1429, "x": 10.5, "y": 20.5, "zone_ko": "엘윈 숲"},
        "g:295": {"k": "g", "id": 295, "n": "Innkeeper Farley", "ko": "여관주인 팔레이", "nk": "inn", "lv": 30, "sub": "여관주인",
                  "map": 1429, "x": 43.7, "y": 65.7, "zone_ko": "엘윈 숲"},
        "q:184": {"k": "q", "id": 184, "n": "Furlbrow's Deed", "lv": 10, "min": 5, "ko": "펄브로우의 증서",
                  "hp": "/forever/quests/184-furlbrows-deed"},
        "q:36": {"k": "q", "id": 36, "n": "Westfall Stew", "lv": 14, "min": 9, "hp": "https://evil.example/forever/x"},
        "i:2589": {"k": "i", "id": 2589, "n": "Linen Cloth", "lv": 5, "ic": 132889, "ko": "리넨 천",
                   "ip": "/assets/forever/icons/132889-77aa55cc.webp", "hp": "/ko/forever/items/2589-linen-cloth"},
        "s:1978": {"k": "s", "id": 1978, "n": "Serpent Sting", "lv": 4, "rk": 2, "ic": 132204, "ko": "독사 쐐기",
                   "ip": "/assets/forever/icons/132204-1a2b3c4d.webp", "hp": "//evil.example/forever/"},
    },
    "sources": [{"title": "wowdb: Westfall givers", "url": "https://azeroth.wiki/forever/quests/givers"}],
    "tools": {"wowdb.search": 4, "wowdb.get_entity": 6},
}
ERR = {"intent": "hunt", "zone": "붉은마루 산맥", "level": 19, "class": "WARRIOR", "conf": "", "err": "timeout",
       "question": "", "context": "종족 Human, 진영 Alliance, 직업 WARRIOR, 레벨 19; 현재 위치 붉은마루 산맥",
       "lines": ["조사 시간 초과. 잠시 후 다시 시도"], "report": None, "sources": [], "tools": {"wowdb.search": 4}}
CACHED = dict(HUNT, cached=True)
# 질문 원문 블록(질문 상세 맨 위) 확인용: 제목(모델 요약)과 원문이 다른 질문, 줄바꿈이 있는 긴 질문,
# 재시작 전 기록(원문 없음)
QUEST_DONE = {
    "intent": "ask", "zone": "티리스팔 숲", "level": 11, "class": "PRIEST", "conf": "high",
    "question": "장의사의 신부 퀘는 내가 했어?",
    "context": "종족 Scourge, 진영 Horde, 직업 PRIEST, 레벨 11; 현재 위치 티리스팔 숲 (61.0, 52.0)",
    "lines": ["장의사의 신부: 완료 기록 있음(퀘스트 로그 기준)", "다음 단계는 브릴 여관에서 이어집니다"],
    "report": {"title": "장의사의 신부 완료 여부", "headline": "이미 완료한 퀘스트입니다. 다음 단계는 브릴에서 받습니다",
               "sections": [{"heading": "확인한 것", "items": ["퀘스트 로그와 완료 기록"]}], "table": None, "caveats": []},
    "sources": [], "tools": {"mcp__wowfstate__player_state": 1},
}
LONG_Q = dict(QUEST_DONE, question=("브릴 근처에서 할 퀘스트를 순서대로 알려줘.\n"
                                    "1) 지금 받은 것\n2) 아직 안 받은 것\n3) 같이 하면 좋은 것\n"
                                    "4) 던전 가기 전에 끝낼 것\n5) <b>굵게</b> 같은 표시는 그대로 보여야 합니다 & 기호도"),
              report=dict(QUEST_DONE["report"], title="브릴 주변 퀘스트 순서"))
RESTORED_NOQ = dict(QUEST_DONE, question="", report=None, restored=True, has_text=True)
GIVEUP = dict(ERR, err="giveup", tools={}, lines=[], intent="growth", zone="엘윈 숲", level=11)
# 1Q-N답 샘플 (docs/11 20절). "tiers" 가 있으면 run_multi 로 fast/deep 를 흉내 낸다.
# sec: 이 목업에서 그 답이 나오는 시각(접수 후 초). deep 의 timeout=True 면 deep 시간 초과(빠른 답 유지).
_FD_BASE = {"intent": "ask", "zone": "엘윈 숲", "level": 12, "class": "HUNTER", "cached": False,
            "question": "엘윈 숲에서 지금 뭘 하면 좋아?",
            "context": "종족 Human, 진영 Alliance, 직업 HUNTER, 레벨 12; 현재 위치 엘윈 숲 (41.2, 66.0)",
            "sources": [{"title": "wowdb: Elwynn Forest", "url": "https://azeroth.wiki/forever/zones/elwynn-forest"}],
            "tools": {"wowfstate.player_state": 1, "wowdb.search": 2, "WebFetch": 1}}
_FAST = {"tier": "fast", "sec": 4.0, "conf": "mid",
         "lines": ["빠른 답: 12레벨이면 엘윈 숲 퀘스트는 거의 끝났을 시점입니다.",
                   "서부 몰락지대 센티넬 언덕으로 이동하는 것을 권합니다.",
                   "확실하지 않음: 남은 엘윈 숲 퀘스트는 자세한 답에서 확인합니다."]}
_DEEP = {"tier": "deep", "sec": 12.0, "conf": "high",
         "lines": ["1. 남은 퀘스트: 골드샤이어 여관 앞 2건을 먼저 끝내세요.",
                   "2. 그다음 {m:센티넬 언덕@56.3,47.5}으로 이동합니다.",
                   "3. 가는 길에 호수마을에서 비행 경로를 열어 두세요.",
                   "4. 센티넬 언덕 농장 퀘스트 3건을 묶어서 받으세요.",
                   "5. 해안 멀록은 3-4마리씩 몰려 있으니 펫으로 하나씩 끌어오세요.",
                   "6. 14레벨이 되면 붉은마루 산맥을 고려하세요."],
         "report": {"title": "12레벨 사냥꾼 다음 할 일", "headline": "엘윈 숲 잔여 퀘스트 2건 후 서부 몰락지대로",
                    "sections": [{"heading": "순서", "items": ["골드샤이어 잔여 퀘스트", "호수마을 비행 경로", "센티넬 언덕 농장 퀘스트"]}],
                    "table": None, "caveats": []}}
MULTI_FD = dict(_FD_BASE, conf="high", tiers=[_FAST, _DEEP])
MULTI_D = dict(_FD_BASE, question="붉은마루 산맥 가는 길 알려줘", conf="high",
               tiers=[{"tier": "fast", "sec": 3.0, "fail": True}, dict(_DEEP, sec=10.0)])
MULTI_F = dict(_FD_BASE, question="포에버 서버 전용 이벤트 있어?", conf="low",
               tiers=[dict(_FAST, sec=3.5, conf="low", lines=["빠른 답: 포에버 전용 이벤트 자료는 확인하지 못했습니다.",
                                                             "인게임 공지 채널을 확인하세요."]),
                      dict(_DEEP, sec=11.0, timeout=True)])
# 진행 단계와 확인된 사실 샘플 (docs/11 22절). "prog" 가 있으면 run_prog 로 흉내 낸다.
# prog: [(접수 후 초, stage, label, [새 사실...])]. 사실은 도구 결과 템플릿 줄(모델 문장 아님).
_PROG_BASE = {"intent": "ask", "zone": "어둠의 해안", "level": 18, "class": "DRUID", "cached": False,
              "question": "아우버다인 어디야?",
              "context": "종족 NightElf, 진영 Alliance, 직업 DRUID, 레벨 18; 현재 위치 어둠의 해안 (37.0, 44.0)",
              "sources": [{"title": "wowdb: Auberdine", "url": "https://azeroth.wiki/forever/zones/auberdine"}],
              "tools": {"wowlocal.place": 2, "wowfstate.player_state": 1, "wowdb.get_entity": 1}}
_PROG_STEPS = [
    (1.0, "plan", "질문 분석", []),
    (2.5, "lookup", "로컬 DB에서 아우버다인 확인",
     [{"text": "아우버다인: 어둠의 해안의 얼라이언스 마을 (자료: 로컬 DB)", "kind": "place", "src": "local"}]),
    (5.0, "state", "저장된 내 정보 확인",
     [{"text": "비행 경로 {m:아우버다인@36.3,45.6} 을(를) 이미 열었음 (자료: 게임)", "kind": "taxi", "src": "game"}]),
    (7.5, "wiki", "위키 확인",
     [{"text": "{g:3838}: 아우버다인 비행 조련사 (자료: 위키)", "kind": "npc", "src": "wiki"},
      {"text": "{q:4740} 시작 NPC가 아우버다인에 있음 (자료: wago)", "kind": "quest", "src": "wago"}]),
    (10.0, "compose", "답변을 정리하는 중", []),
]
_PROG_ENTS = {
    "m:아우버다인@36.3,45.6": {"k": "m", "n": "Auberdine", "ko": "아우버다인", "map": 1439, "x": 36.3, "y": 45.6},
    "g:3838": {"k": "g", "id": 3838, "n": "Vesprystus", "ko": "베스프리스투스", "map": 1439, "x": 36.3, "y": 45.6,
               "zone": "Darkshore", "zone_ko": "어둠의 해안"},
    "q:4740": {"k": "q", "id": 4740, "n": "WANTED: Murkdeep!", "lv": 18, "min": 13, "ko": "현상수배: 머크딥!"},
}
PROG_OK = dict(_PROG_BASE, conf="high", prog=_PROG_STEPS, final_s=13.0, entities=_PROG_ENTS,
               lines=["아우버다인은 어둠의 해안 서쪽 해안의 얼라이언스 마을입니다.",
                      "비행 경로가 이미 열려 있으니 {m:아우버다인@36.3,45.6} 으로 바로 날아가세요.",
                      "도착하면 {g:3838} 근처에서 {q:4740} 를 받을 수 있습니다."],
               report={"title": "아우버다인 위치", "headline": "어둠의 해안 서쪽의 얼라이언스 마을, 비행 경로 열림",
                       "sections": [{"heading": "가는 법", "items": ["비행 경로 {m:아우버다인@36.3,45.6}"]}],
                       "table": None, "caveats": []})
PROG_TO = dict(_PROG_BASE, question="아우버다인 근처 퀘스트 전부 알려줘", conf="low", prog=_PROG_STEPS[:4], final_s=14.0,
               timeout=True, entities=_PROG_ENTS, report=None)
PROG_DEM = dict(_PROG_BASE, question="오그리마 경매장 시세 어때?", conf="low", demoted=True, entities={},
                prog=[(1.0, "plan", "질문 분석", []), (3.5, "web", "웹에서 검색", []), (6.5, "compose", "답변을 정리하는 중", [])],
                final_s=8.0, lines=["도구로 확인한 시세 자료가 없습니다.", "인게임 경매장에서 직접 확인하세요."],
                report={"title": "경매장 시세", "headline": "확인된 시세 자료 없음", "sections": [], "table": None,
                        "caveats": ["도구 근거가 없어 신뢰도를 낮췄습니다."]})
# 한도 도달 답(docs/36e 2.3): 사용 한도에 걸려 답 대신 안내 두 줄을 보낸 질의. 기록의 limit 으로 목록·상세에 "한도 도달" 표지가 붙는다
PROG_LIMIT = dict(_PROG_BASE, question="늑대 어디서 잡아?", conf="low", entities={}, prog=[(0.4, "plan", "질문 분석", [])], final_s=0.8,
                  limit={"reason": "quota_exhausted", "scope": "personal", "source": "agy.result", "route": "gemini.agy", "in_s": 6 * 86400 + 16 * 3600},
                  lines=["Gemini · Antigravity 사용 한도에 도달했습니다. 12월 15일 14:17(6일 16시간 뒤)에 다시 사용할 수 있습니다.",
                         "다른 경로로 질문하려면 와스크 창의 모델 선택에서 다른 경로를 질문에 사용으로 고르세요."], report=None)
# 근거 검증(관찰 모드) 샘플: 질의 상세 grounding / evidence_index, 요약 gr. 관찰용이라 답변에는 반영하지 않는다.
def _gr(verdicts, ms, evidence):
    sup = sum(v["verdict"] == "supported" for v in verdicts)
    uns = sum(v["verdict"] == "unsupported" for v in verdicts)
    con = sum(v["verdict"] == "contradicted" for v in verdicts)
    claims = sup + uns + con
    return {"ratio": round(sup / claims, 3) if claims else None, "n_claims": claims, "n_supported": sup,
            "n_unsupported": uns, "n_contradicted": con, "ms": ms, "verdicts": verdicts}, evidence


def _v(line, claim, verdict, basis, ref=None):
    return {"line": line, "claim": claim, "verdict": verdict, "basis": basis, "evidence_ref": ref}


GR_CONTRA = _gr([
    _v(0, "서부 몰락지대 남쪽 해안 멀록 레벨 15-17", "supported", "corpus", "wowdb.search#1"),
    _v(1, "붉은마루 산맥 노스엔드 고블린 레벨 16-18", "contradicted", "corpus", "wowdb.get_entity#2"),
    _v(2, "해안은 펫 어그로 관리가 쉬움", "opinion", "none"),
    _v(2, "판매 품목이 많음", "general", "none"),
], 2140, [{"tool": "wowdb.search", "bytes": 18432, "n": 3}, {"tool": "wowdb.get_entity", "bytes": 6210, "n": 2},
          {"tool": "WebFetch", "bytes": 40211, "n": 1}])
GR_UNSUP = _gr([
    _v(1, "펄브로우의 증서는 버니스 스톤필드 아주머니가 줌", "supported", "corpus", "wowdb.get_entity#1"),
    _v(2, "Westfall Stew 보고 대상은 Farmer Furlbrow", "supported", "corpus", "wowdb.get_entity#2"),
    _v(3, "리넨 천 아이템 레벨 5", "supported", "reference", "wowlocal.item#1"),
    _v(4, "독사 쐐기 2랭크 습득 레벨 4", "supported", "reference", "wowlocal.spell#1"),
    _v(9, "센티넬 언덕에 비행 조련사가 있음", "supported", "ctx", "wowfstate.taxi"),
    _v(5, "해안 북쪽 끝에 정예 멀록이 있음", "unsupported", "none"),
    _v(10, "센티넬 언덕에는 여관이 없음", "unsupported", "none"),
    _v(11, "데피아스단 무리는 함께 오는 경우가 많음", "unsupported", "none"),
    _v(6, "행복도가 낮으면 펫 피해가 줄어듦", "general", "none"),
    _v(7, "녹색 활을 사는 편이 빠름", "opinion", "none"),
    _v(8, "화살 1000발 이상", "opinion", "none"),
    _v(12, "14레벨 이후 붉은마루 산맥", "unverifiable", "none"),
], 3870, [{"tool": "wowdb.get_entity", "bytes": 12800, "n": 6}, {"tool": "wowlocal.item", "bytes": 1520, "n": 1},
          {"tool": "wowlocal.spell", "bytes": 2210, "n": 1}, {"tool": "wowfstate.player_state", "bytes": 3400, "n": 1}])
GR_ALL = _gr([
    _v(0, "아우버다인은 어둠의 해안의 얼라이언스 마을", "supported", "reference", "wowlocal.place#1"),
    _v(1, "아우버다인 비행 경로를 이미 열었음", "supported", "ctx", "wowfstate.taxi"),
    _v(2, "베스프리스투스 근처에서 현상수배: 머크딥! 시작", "supported", "corpus", "wowdb.get_entity#1"),
], 1650, [{"tool": "wowlocal.place", "bytes": 980, "n": 2}, {"tool": "wowfstate.player_state", "bytes": 2100, "n": 1},
          {"tool": "wowdb.get_entity", "bytes": 5400, "n": 1}])
HUNT["grounding"], HUNT["evidence_index"] = GR_CONTRA
LONG["grounding"], LONG["evidence_index"] = GR_UNSUP
PROG_OK["grounding"], PROG_OK["evidence_index"] = GR_ALL
# 활동 기반 타임아웃과 단계별 멈춤 감지 (docs/11 25절). "steps_lim" 가 있으면 run_stall 로 흉내 낸다.
# 단계: (stage, label, tool 또는 None, 걸린 초, 한도 초 또는 None, 멈춤 여부)
_ST_BASE = dict(_PROG_BASE, question="어둠의 해안 다음 퀘스트 순서 알려줘", sources=[], tools={"wowlocal.quest": 1, "wowdb.search": 1})
STALL_SALV = dict(_ST_BASE, conf="mid", salvaged=True, entities=_PROG_ENTS,
                  steps_lim=[("plan", "질문 분석", None, 1.0, None, False),
                             ("lookup", "로컬 DB에서 퀘스트 확인", "wowlocal", 1.2, 8, False),
                             ("lookup", "wowdb에서 확인", "wowdb", 22.4, 20, True),
                             ("compose", "수집된 자료로 정리하는 중", "salvage", 6.1, 20, False)],
                  facts=[{"text": "{q:4740} 시작 NPC가 아우버다인에 있음 (자료: 로컬 DB)", "kind": "quest", "src": "local"}],
                  lines=["확인된 자료로 정리했습니다. wowdb 응답이 늦어 일부는 확인하지 못했습니다.",
                         "아우버다인에서 {q:4740} 를 먼저 받으세요.", "나머지 퀘스트 순서는 확인하지 못했습니다."],
                  report=None)
STALL_ERR = dict(_ST_BASE, question="WebFetch 가 필요한 질문 샘플", conf="", err="stall", entities={},
                 steps_lim=[("plan", "질문 분석", None, 1.1, None, False),
                            ("web", "웹 페이지 확인", "WebFetch", 25.6, 25, True)],
                 facts=[], lines=["WebFetch 응답이 없어 중단했습니다."], report=None)
LONG_OK = dict(_ST_BASE, question="어둠의 해안 퀘스트 전부 정리해 줘", conf="high", entities=_PROG_ENTS,
               steps_lim=[("plan", "질문 분석", None, 2.0, None, False),
                          ("lookup", "로컬 DB 조회", "wowlocal", 5.5, 8, False),
                          ("lookup", "wowdb에서 확인", "wowdb", 14.0, 20, False),
                          ("lookup", "wowdb에서 확인", "wowdb", 16.5, 20, False),
                          ("web", "웹에서 검색", "WebSearch", 19.0, 25, False),
                          ("wiki", "위키 확인", "wowwiki", 6.0, 8, False),
                          ("compose", "답변을 정리하는 중", None, 27.0, None, False)],  # 모델 생성: 이벤트가 이어지면 한도 없음
               facts=[{"text": "{q:4740} 시작 NPC가 아우버다인에 있음 (자료: wago)", "kind": "quest", "src": "wago"}],
               lines=[f"{i + 1}. 어둠의 해안 퀘스트 정리 {i + 1}" for i in range(8)],
               report={"title": "어둠의 해안 퀘스트 정리", "headline": "총 90초, 멈춤 없이 완료", "sections": [], "table": None,
                       "caveats": []})
SCRIPT = [PROG_LIMIT, STALL_SALV, PROG_OK, LONG, STALL_ERR, PROG_TO, REFS, LONG_OK, MULTI_FD, PROG_DEM, HUNT, ASK, LOW, ERR, GROWTH,
          CACHED, GIVEUP]


ICON_F_LOG: list[str] = []   # ?f=/?i=/?s= 요청 기록(화면에 보이는 것만 요청하는지 확인용)
ICON_FAIL = False  # --icon-fail 로 켠다. 켜면 브라우저 콘솔에 404 한 줄이 찍힌다(의도된 실패)
ICON_PATH_RE = re.compile(r"^/assets/forever/icons/(\d+)-([0-9a-f]{6,16})\.webp$")


def fake_icon(seed: int, size: int = 32) -> bytes:
    """아이콘 ID로 색을 정한 32x32 테두리 사각형 PNG 바이트.
    실서버는 image/webp 를 주므로 같은 Content-Type 으로 보낸다(브라우저는 이미지 바이트를 스니핑해 PNG로 디코드)."""
    rnd = random.Random(seed)
    fg = bytes(rnd.randrange(60, 230) for _ in range(3))
    rows = []
    for y in range(size):
        row = bytearray(b"\x00")
        for x in range(size):
            edge = x < 2 or y < 2 or x >= size - 2 or y >= size - 2
            row += b"\x20\x1a\x10" if edge else fg
        rows.append(bytes(row))

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(b"".join(rows)))
            + chunk(b"IEND", b""))


class Mock:
    def __init__(self):
        self.lock = threading.Lock()
        self.records: dict[str, dict] = {}
        self.order: list[str] = []
        self.clients: list[queue.Queue] = []
        self.started = time.time()
        self.n = itertools.count(1)
        self.cost_total = 0.0
        self.hits = 0
        self.misses = 0
        self.slots_used = 0
        self.last_frame = time.time()

    # ---------- 상태
    def state(self):
        now = time.time()
        with self.lock:
            running = sum(1 for q in self.order if self.records[q]["status"] in ("running", "part"))
            pending = sum(1 for q in self.order if self.records[q]["status"] == "queued")
            count = len(self.order)
        return {"version": _wask_version, "service": _wask_paths.service_name(VARIANT), "variant": VARIANT, "started_at": self.started, "uptime_s": round(now - self.started, 1),
                "session": {"sid6": "a1b2c3", "build": "1.14.2", "slots_total": 64, "slots_used": self.slots_used,
                            "last_hello_t": self.started + 1},
                "queue": {"running": running, "pending": pending},
                "cost": {"today_usd": round(self.cost_total, 4), "total_usd": round(self.cost_total + 0.31, 4),
                         "count": count},
                "cache": {"entries": 12, "hits": self.hits, "misses": self.misses},
                "stall": self.stall_stats(), "salvage": self.salvage_stats(),
                "retention": RETENTION,
                "log": {"frames": 900, "pump_frames": 40, "last_frame_age_s": round(now - self.last_frame, 1)},
                "game": {"connected": True},
                **({"connect": prov_connect()} if prov_enabled() else {})}

    @staticmethod
    def summary(r):
        keys = ("qid", "n", "intent", "status", "cached", "conf", "t_recv", "t_done", "ms", "cost_usd", "lines",
                "headline", "zone", "level", "class", "has_text", "err", "tiers_pending", "ttfa_ms",
                "progress", "ttff_ms", "demoted", "gr", "stall", "salvaged", "heartbeat", "limit")
        out = {k: r.get(k) for k in keys}
        # 요약의 answers 에는 줄 본문 대신 줄 수(nlines)만 (상세 2.2 에는 본문 포함)
        out["answers"] = [{k: v for k, v in a.items() if k != "lines"} | {"nlines": len(a.get("lines") or [])}
                          for a in r.get("answers") or []]
        return out

    # ---------- SSE
    def emit(self, event, data):
        line = f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n".encode()
        with self.lock:
            clients = list(self.clients)
        for c in clients:
            if c.full():
                try:
                    c.get_nowait()
                except queue.Empty:
                    pass
            c.put_nowait(line)

    def log(self, level, msg):
        self.emit("log", {"t": time.time(), "level": level, "msg": msg})

    # ---------- 질의 흐름
    def new_record(self, sample, t_recv):
        n = next(self.n)
        qid = f"K7R4XQ-{n:03d}"
        r = {"qid": qid, "n": n, "intent": sample["intent"], "status": "queued", "cached": bool(sample.get("cached")),
             "conf": "", "t_recv": t_recv, "t_done": None, "ms": None, "cost_usd": None, "lines": [], "headline": "",
             "zone": sample["zone"], "level": sample["level"], "class": sample["class"],
             "has_text": bool(sample["question"]), "err": "", "question": sample["question"],
             "context": sample["context"], "race": RACE_OVERRIDE or (re.search(r"종족 (\w+)", sample["context"]) or [None, ""])[1],
             "faction": FACTION_OVERRIDE or (re.search(r"진영 (\w+)", sample["context"]) or [None, "Alliance"])[1],
             "report": None, "sources": [], "tools": {},
             "stages": [{"name": "queued", "t": 0.0}], "slots": None, "entities": {}, "answers": [],
             "steps": [], "facts": [], "progress_log": [], "progress": None, "ttff_ms": None, "demoted": False,
             "tiers_pending": [], "ttfa_ms": None, "key_hash": f"{random.getrandbits(40):010x}"}
        with self.lock:
            self.records[qid] = r
            self.order.append(qid)
            if len(self.order) > 200:
                self.records.pop(self.order.pop(0), None)
        return r

    @staticmethod
    def attach_grounding(r, sample):
        g = sample.get("grounding")
        if not g or r["status"] != "done":
            return
        r["grounding"] = dict(g)
        r["evidence_index"] = list(sample.get("evidence_index") or [])
        r["gr"] = {"ratio": g["ratio"], "c": g["n_contradicted"], "ms": g["ms"]}

    def finish(self, r, sample, t_done):
        ok = not sample.get("err")
        el = t_done - r["t_recv"]
        r.update(entities=sample.get("entities") or {}, status="done" if ok else "error", t_done=t_done, ms=int(el * 1000), conf=sample["conf"],
                 lines=sample["lines"], report=sample["report"], sources=sample["sources"],
                 headline=(sample["report"] or {}).get("headline", ""), err=sample.get("err", ""),
                 cost_usd=0.0 if r["cached"] else round(random.uniform(0.012, 0.045), 4))
        r["stages"].append({"name": "done" if ok else "error", "t": round(el, 2)})
        start = 1 + (self.slots_used % 60)
        self.slots_used += len(r["lines"]) + 1
        r["slots"] = {"start": start, "end": start + len(r["lines"]), "written_t": t_done + 0.1}
        self.cost_total += r["cost_usd"]
        self.attach_grounding(r, sample)
        if r["cached"]:
            self.hits += 1
        else:
            self.misses += 1

    def seed(self):
        base = time.time() - 3600
        for i, s in enumerate([GROWTH, HUNT, ASK, ERR, LOW, CACHED, REFS, LONG]):
            t0 = base + i * 420
            r = self.new_record(s, t0)
            r["tools"] = dict(s["tools"])
            if not r["cached"]:
                r["stages"] += [{"name": "research", "t": 1.2}, {"name": "compose", "t": 14.0 + i}]
            self.finish(r, s, t0 + (0.3 if r["cached"] else 18 + i * 3))
        self.seed_flow_case(base + 3600 - 1500)
        self.seed_flow_case(base + 3600 - 1400, "err")
        self.seed_flow_case(time.time(), "live")
        for j, smp in enumerate([STALL_SALV, STALL_ERR, LONG_OK, STALL_SALV]):
            self.seed_stall(smp, base + 3600 - 1200 + j * 100)
        for j, (smp, scale) in enumerate([(PROG_OK, 3.2), (PROG_TO, 4.0), (PROG_DEM, 3.0), (PROG_OK, 2.6)]):
            self.seed_prog(smp, base + 3600 - 600 + j * 120, scale)
        # 1Q-N답 이력: 실제 시간 규모(빠른 답 약 8초, 자세한 답 약 40초)로 시드
        for j, (s, fast_s, deep_s) in enumerate([(MULTI_FD, 8.2, 41.0), (MULTI_D, None, 38.4), (MULTI_F, 7.6, 55.0),
                                                 (MULTI_FD, 6.9, 36.2), (MULTI_FD, 9.8, 47.5)]):
            t0 = base + 3600 - 900 + j * 150
            r = self.new_record(s, t0)
            r["tools"] = dict(s["tools"])
            r["stages"] += [{"name": "research", "t": 1.0}, {"name": "compose", "t": (deep_s or 10) - 3}]
            for tier in s["tiers"]:
                sec = fast_s if tier["tier"] == "fast" else deep_s
                if tier.get("fail") or tier.get("timeout") or sec is None:
                    continue
                self.add_answer(r, tier, sec)
            self.finish_multi(r, s, t0 + deep_s)
        for j, s in enumerate([RESTORED_NOQ, LONG_Q, QUEST_DONE]):   # 질문 원문 블록 확인용(가장 최근 쪽)
            t0 = base + 3600 - 300 + j * 40
            r = self.new_record(s, t0)
            r["tools"] = dict(s["tools"])
            r["stages"] += [{"name": "research", "t": 1.1}, {"name": "compose", "t": 8.0}]
            self.finish(r, s, t0 + 12.4)
            for k in ("restored",):
                if s.get(k):
                    r[k] = s[k]
            if s.get("restored"):
                r["has_text"] = True

    def seed_flow_case(self, t0, variant=None):
        """파이프라인 도식 시험용 단일 실행 질의(실서비스 모양): 사전 조회 1건, 도구 2건(state, request_state), LLM 5구간,
        답 작성 도중 본문(lines)이 먼저 슬롯에 쓰인 경우. 시각은 접수 기준 초. 캐릭터 이름은 없다."""
        s = ASK
        r = self.new_record(s, t0)
        r["tools"] = {"mcp__wowfstate__player_state": 1, "mcp__wowfstate__request_state": 1}
        r["stages"] += [{"name": "research", "t": 2.3}, {"name": "compose", "t": 5.9}]
        r["calls"] = [
            {"id": "p0", "name": "prefetch.mcp__wowwiki__wiki_search", "tier": "prefetch", "pf": True, "t0": 0.05, "t1": 0.55, "ok": True},
            {"id": "t0", "name": "mcp__wowfstate__player_state", "tier": "deep", "t0": 3.8, "t1": 4.0, "ok": True},
            {"id": "t1", "name": "mcp__wowfstate__request_state", "tier": "deep", "t0": 3.8, "t1": 4.0, "ok": True}]
        r["tier_runs"] = [{"tier": "deep", "ms": 9100, "ok": True, "single": True, "t0": 0.1, "t1": 9.2, "nlines": 3, "schema_rejects": 0}]
        # 기동 0.6~2.1, 도구 3.8~4.0, 답 작성 5.9~8.6, 줄이 7.2초에 닫혀 7.3초에 슬롯에 쓰임, 후처리 8.6~9.2
        r["marks"] = {"spawn": 0.6, "first_output": 2.1, "compose_start": 5.9, "compose": 8.6, "lines_ready": 7.2, "lines_written": 7.3}
        r["timing"] = {"lines_ms": 6600, "done_ms": 8600, "schema_rejects": 0, "lines_truncated": 0}
        if variant == "err":     # 오류로 끝남: 줄을 쓰기 전에 멈춤, 두 번째 도구는 끝나지 않음
            r["marks"] = {"spawn": 0.6, "first_output": 2.1}
            r["calls"][2].update(t1=None, ok=None)
            r["tier_runs"][0].update(ok=False, t1=6.0, ms=5900, err="stalled")
            r["timing"] = {"done_ms": 5900}
            self.finish(r, dict(s, err="stalled"), t0 + 6.2)
            return r
        if variant == "live":    # 진행 중: 도구 하나가 아직 도는 중
            r["t_recv"] = time.time() - 4.4
            r["marks"] = {"spawn": 0.6, "first_output": 2.1}
            r["calls"][2].update(t1=None, ok=None)
            r["tier_runs"], r["timing"], r["status"] = [], {}, "running"
            return r
        self.finish(r, s, t0 + 9.3)
        r["cost_usd"] = 0.0312
        r["ttfa_ms"] = None
        return r

    def run_one(self, sample):
        r = self.new_record(sample, time.time())
        self.log("info", f"프레임 수신: 질의 요청 {r['intent']} ({'질문 ' + str(len(r['question'])) + '자' if r['question'] else '프리셋'})")
        self.emit("query", self.summary(r))
        time.sleep(1.0)
        if r["cached"]:
            self.finish(r, sample, time.time())
            self.log("info", f"캐시 적중 #{r['n']}")
        else:
            r["status"] = "running"
            self.emit("query", self.summary(r))
            time.sleep(0.8)
            r["stages"].append({"name": "research", "t": round(time.time() - r["t_recv"], 2)})
            for name, cnt in sample["tools"].items():
                for _ in range(cnt):
                    r["tools"][name] = r["tools"].get(name, 0) + 1
                    self.emit("stage", {"qid": r["qid"], "stage": "research", "tools": dict(r["tools"]),
                                        "t": round(time.time() - r["t_recv"], 2)})
                    time.sleep(1.2)
            if sample.get("err"):
                time.sleep(1.5)
                self.finish(r, sample, time.time())
                self.log("error", f"질의 #{r['n']} 오류: {sample['err']}")
            else:
                r["stages"].append({"name": "compose", "t": round(time.time() - r["t_recv"], 2)})
                self.emit("stage", {"qid": r["qid"], "stage": "compose", "tools": dict(r["tools"]),
                                    "t": round(time.time() - r["t_recv"], 2)})
                time.sleep(2.5)
                self.finish(r, sample, time.time())
                if r["conf"] == "low":
                    self.log("warn", f"질의 #{r['n']} 신뢰도 low: 캐시 TTL 1시간")
                self.log("info", f"슬롯 기록 {r['slots']['start']}-{r['slots']['end']} ${r['cost_usd']:.3f}")
        self.emit("query", self.summary(r))
        self.emit("answer", dict(r))

    # ---------- 1Q-N답 (docs/11 20절)
    def add_answer(self, r, tier, sec):
        a = {"n": len(r["answers"]) + 1, "tier": tier["tier"], "ms": int(sec * 1000), "lines": list(tier["lines"]),
             "conf": tier["conf"], "cost_usd": round(random.uniform(0.002, 0.006) if tier["tier"] == "fast"
                                                     else random.uniform(0.02, 0.045), 4)}
        r["answers"].append(a)
        r["lines"], r["conf"] = a["lines"], a["conf"]
        if r["ttfa_ms"] is None:
            r["ttfa_ms"] = a["ms"]
        return a

    @staticmethod
    def synth_flow(r, t_done):
        """파이프라인 화면 시험용 호출 구간(실서비스는 service._record_call 이 기록). 사전 조회 3건 병렬, 도구 호출 겹침, 빠른 답과 자세한 답 동시 진행."""
        el = max(3.0, t_done - r["t_recv"])
        pf = [("prefetch.mcp__wowlocal__local_place", 0.8), ("prefetch.mcp__wowlocal__local_zone_quests", 1.4),
              ("prefetch.mcp__wowwiki__wiki_search", 0.5)]
        r["calls"] = [{"id": f"p{i}", "name": n, "tier": "prefetch", "pf": True, "t0": 0.1, "t1": round(0.1 + d, 2), "ok": True}
                      for i, (n, d) in enumerate(pf)]
        a, b = el * 0.30, el * 0.45
        for i, (n, t0, t1, ok) in enumerate((("wowdb.search", a, a + el * 0.18, True), ("wowdb.get_entity", a + el * 0.05, a + el * 0.30, True),
                                             ("mcp__wowgame__game_call", a + el * 0.08, a + el * 0.22, False),
                                             ("mcp__wowfstate__player_state", b + el * 0.20, b + el * 0.28, True),
                                             ("WebSearch", b + el * 0.25, b + el * 0.45, True))):
            r["calls"].append({"id": f"t{i}", "name": n, "tier": "deep", "t0": round(t0, 2), "t1": round(t1, 2), "ok": ok})
        fast_end = min(7.6, el * 0.35)
        r["tier_runs"] = [{"tier": "fast", "ms": int(fast_end * 1000), "ok": True, "t0": 0.05, "t1": round(fast_end, 2), "nlines": 3},
                          {"tier": "deep", "ms": int(el * 950), "ok": True, "t0": 0.05, "t1": round(el * 0.95, 2), "nlines": 8}]

    def finish_multi(self, r, sample, t_done):
        self.synth_flow(r, t_done)
        deep = next(t for t in sample["tiers"] if t["tier"] == "deep")
        el = t_done - r["t_recv"]
        has_deep = any(a["tier"] == "deep" for a in r["answers"])
        r.update(status="done", t_done=t_done, ms=int(el * 1000), tiers_pending=[],
                 err="" if has_deep else "deep_timeout",
                 report=deep.get("report") if has_deep else None, sources=sample["sources"] if has_deep else [],
                 headline=(deep.get("report") or {}).get("headline", "") if has_deep else (r["lines"] or [""])[0],
                 cost_usd=round(sum(a["cost_usd"] for a in r["answers"]), 4))
        r["stages"].append({"name": "done", "t": round(el, 2)})
        start = 1 + (self.slots_used % 60)
        self.slots_used += len(r["lines"]) + 1
        r["slots"] = {"start": start, "end": start + len(r["lines"]), "written_t": t_done + 0.1}
        self.cost_total += r["cost_usd"]
        self.attach_grounding(r, sample)
        self.misses += 1

    # ---------- 진행 단계와 확인된 사실 (docs/11 22절)
    def apply_progress(self, r, sec, stage, label, new_facts):
        ms = int(sec * 1000)
        if r["progress"]:
            r["steps"] = (r["steps"] + [r["progress"]["label"]])[-6:]
        n = len(r["progress_log"]) + 1
        r["progress"] = {"stage": stage, "label": label, "n": n, "ms": ms}
        r["progress_log"].append(dict(r["progress"]))
        for f in new_facts:
            if f["text"] not in [x["text"] for x in r["facts"]]:
                r["facts"].append(dict(f))
        r["facts"] = r["facts"][:6]
        if r["facts"] and r["ttff_ms"] is None:
            r["ttff_ms"] = ms
        return {"qid": r["qid"], "stage": stage, "label": label, "n": n, "ms": ms, "facts": list(r["facts"]),
                "steps": list(r["steps"])}

    def finish_prog(self, r, sample, t_done):
        el = t_done - r["t_recv"]
        if r["progress"]:
            r["steps"] = (r["steps"] + [r["progress"]["label"]])[-6:]
        r["progress"] = None
        timeout = bool(sample.get("timeout"))
        lines = (["시간이 걸려 답을 완성하지 못했습니다. 확인된 사실만 알려 드립니다."] + [f["text"] for f in r["facts"]]
                 if timeout else sample["lines"])
        r.update(status="done", t_done=t_done, ms=int(el * 1000), conf=sample["conf"], lines=lines,
                 err="deep_timeout" if timeout else ("rate_limited" if sample.get("limit") else ""), demoted=bool(sample.get("demoted")),
                 entities=sample.get("entities") or {}, report=sample.get("report"),
                 sources=[] if timeout else sample["sources"],
                 headline=(sample.get("report") or {}).get("headline", "") if not timeout else lines[0],
                 cost_usd=round(random.uniform(0.02, 0.05), 4))
        if sample.get("limit"):
            lim = dict(sample["limit"])
            r["limit"] = {**{k: v for k, v in lim.items() if k != "in_s"}, "resets_at": int(time.time()) + lim["in_s"]}
        r["stages"].append({"name": "done", "t": round(el, 2)})
        start = 1 + (self.slots_used % 60)
        self.slots_used += len(lines) + 1
        r["slots"] = {"start": start, "end": start + len(lines), "written_t": t_done + 0.1}
        self.cost_total += r["cost_usd"]
        self.attach_grounding(r, sample)
        self.misses += 1

    def seed_prog(self, sample, t0, scale):
        r = self.new_record(sample, t0)
        r["tools"] = dict(sample["tools"])
        r["stages"] += [{"name": "research", "t": 1.0}, {"name": "compose", "t": sample["final_s"] * scale - 3}]
        for sec, stage, label, facts in sample["prog"]:
            self.apply_progress(r, sec * scale, stage, label, facts)
        self.finish_prog(r, sample, t0 + sample["final_s"] * scale)

    # ---------- 멈춤 감지와 salvage (docs/11 25절)
    def stall_stats(self):
        tools = {}
        with self.lock:
            recs = [self.records[q] for q in self.order]
        for r in recs:
            for st in r.get("stages") or []:
                tool = st.get("tool")
                if not tool or tool == "salvage" or st.get("running"):
                    continue
                t = tools.setdefault(tool, {"tool": tool, "calls": 0, "stalls": 0})
                t["calls"] += 1
                t["stalls"] += 1 if st.get("stalled") else 0
        out = sorted(tools.values(), key=lambda x: -x["calls"])
        for t in out:
            t["rate"] = round(t["stalls"] / t["calls"], 3) if t["calls"] else None
        return {"tools": out, "queries": sum(1 for r in recs if r.get("stall_events")),
                "total": sum(1 for r in recs if r["intent"] == "ask" and r["status"] in ("done", "error") and not r["cached"])}

    def salvage_stats(self):
        with self.lock:
            recs = [self.records[q] for q in self.order]
        tried = [r for r in recs if r.get("stall_events")]
        ok = [r for r in tried if r.get("salvaged")]
        ms = [st["ms"] for r in ok for st in r.get("stages") or [] if st.get("tool") == "salvage"]
        return {"count": len(ok), "attempts": len(tried), "avg_ms": round(sum(ms) / len(ms)) if ms else None}

    def _stall_finish(self, r, sample, t_done):
        el = t_done - r["t_recv"]
        stalled = [x for x in sample["steps_lim"] if x[5]]
        r["stall_events"] = [{"tool": x[2], "phase": "tool" if x[2] else "model", "waited_s": x[3]} for x in stalled]
        r["stall"] = stalled[-1][2] if stalled else None
        r["salvaged"] = bool(sample.get("salvaged"))
        r["heartbeat"] = {"last_hb_age_s": 0}
        if r["progress"]:
            r["steps"] = (r["steps"] + [r["progress"]["label"]])[-6:]
        r["progress"] = None
        ok = not sample.get("err")
        r.update(status="done" if ok else "error", t_done=t_done, ms=int(el * 1000), conf=sample["conf"] or "",
                 lines=sample["lines"], err=sample.get("err", ""), entities=sample.get("entities") or {},
                 report=sample.get("report"), sources=sample["sources"],
                 headline=(sample.get("report") or {}).get("headline") or sample["lines"][0],
                 cost_usd=round(random.uniform(0.02, 0.05), 4))
        r["stages"].append({"name": "done" if ok else "error", "t": round(el, 2)})
        start = 1 + (self.slots_used % 60)
        self.slots_used += len(r["lines"]) + 1
        r["slots"] = {"start": start, "end": start + len(r["lines"]), "written_t": t_done + 0.1}
        self.cost_total += r["cost_usd"]
        self.misses += 1

    def seed_stall(self, sample, t0):
        r = self.new_record(sample, t0)
        r["tools"] = dict(sample["tools"])
        sec = 0.5
        for stage, label, tool, dur, lim, stalled in sample["steps_lim"]:
            self.apply_progress(r, sec, stage, label, [f for f in sample["facts"] if stage != "plan"][:1] if tool else [])
            r["stages"].append({"label": label, "tool": tool, "ms": int(dur * 1000),
                                "limit_ms": int(lim * 1000) if lim else None, "stalled": stalled})
            sec += dur
        self.facts_all(r, sample)
        self._stall_finish(r, sample, t0 + sec + 0.3)

    @staticmethod
    def facts_all(r, sample):
        for f in sample["facts"]:
            if f["text"] not in [x["text"] for x in r["facts"]]:
                r["facts"].append(dict(f))

    def run_stall(self, sample):
        r = self.new_record(sample, time.time())
        self.log("info", f"프레임 수신: 질의 요청 {r['intent']} (질문 {len(r['question'])}자)")
        self.emit("query", self.summary(r))
        time.sleep(0.5)
        r["status"] = "running"
        r["stages"].append({"name": "research", "t": round(time.time() - r["t_recv"], 2)})
        for stage, label, tool, dur, lim, stalled in sample["steps_lim"]:
            start = time.time() - r["t_recv"]
            ev = self.apply_progress(r, start, stage, label, [])
            cur = {"label": label, "tool": tool, "ms": 0, "limit_ms": int(lim * 1000) if lim else None,
                   "stalled": False, "running": True, "start_ms": int(start * 1000)}
            r["stages"].append(cur)
            r["status"] = "part"
            ev["stages"] = [x for x in r["stages"] if "label" in x]
            self.emit("progress", ev)
            self.emit("query", self.summary(r))
            t_end = time.time() + dur
            while time.time() < t_end:
                time.sleep(min(3.0, max(0.0, t_end - time.time())))
                waited = time.time() - r["t_recv"] - start
                r["heartbeat"] = {"last_hb_age_s": 0}
                if tool and lim and waited > lim / 2:
                    # 멈춤 후보: 임계의 절반을 넘으면 stall 라벨
                    r["stall"] = tool
                    ev2 = dict(ev, stall=f"{tool} 응답 대기 {int(waited)}초", heartbeat={"last_hb_age_s": 0})
                    self.emit("progress", ev2)
                self.emit("query", self.summary(r))
            cur.update(ms=int(dur * 1000), running=False, stalled=stalled)
            cur.pop("start_ms", None)
            if tool and tool != "salvage" and not stalled:
                r["stall"] = None
            if stalled:
                self.log("warn", f"질의 #{r['n']} {tool} 멈춤 감지 ({dur:.1f}초 / 한도 {lim}초)")
            if stage != "plan":
                self.facts_all(r, dict(sample, facts=sample["facts"][:1]))
        self.facts_all(r, sample)
        self._stall_finish(r, sample, time.time())
        if r["salvaged"]:
            self.log("info", f"질의 #{r['n']} 수집된 자료로 정리(salvage)")
        elif r["err"]:
            self.log("error", f"질의 #{r['n']} 멈춤으로 중단, 증거 없음")
        self.emit("query", self.summary(r))
        self.emit("answer", dict(r))

    def run_prog(self, sample):
        r = self.new_record(sample, time.time())
        self.log("info", f"프레임 수신: 질의 요청 {r['intent']} (질문 {len(r['question'])}자)")
        self.emit("query", self.summary(r))
        time.sleep(0.5)
        r["status"] = "running"
        r["stages"].append({"name": "research", "t": round(time.time() - r["t_recv"], 2)})
        self.emit("query", self.summary(r))
        for sec, stage, label, facts in sample["prog"]:
            wait = r["t_recv"] + sec - time.time()
            if wait > 0:
                time.sleep(wait)
            ev = self.apply_progress(r, time.time() - r["t_recv"], stage, label, facts)
            r["status"] = "part"   # 진행 갱신 레코드 (answers 없음)
            if stage == "compose":
                r["stages"].append({"name": "compose", "t": round(time.time() - r["t_recv"], 2)})
                r["tools"] = dict(sample["tools"])
                self.emit("stage", {"qid": r["qid"], "stage": "compose", "tools": dict(r["tools"]), "t": ev["ms"] / 1000})
            self.emit("progress", ev)
            self.emit("query", self.summary(r))
        wait = r["t_recv"] + sample["final_s"] - time.time()
        if wait > 0:
            time.sleep(wait)
        self.finish_prog(r, sample, time.time())
        if r["err"] == "deep_timeout":
            self.log("warn", f"질의 #{r['n']} 깊은 답 시간 초과: 확인된 사실 {len(r['facts'])}건만 전달")
        self.log("info", f"슬롯 기록 {r['slots']['start']}-{r['slots']['end']} ${r['cost_usd']:.3f}")
        self.emit("query", self.summary(r))
        self.emit("answer", dict(r))

    def run_multi(self, sample):
        r = self.new_record(sample, time.time())
        self.log("info", f"프레임 수신: 질의 요청 {r['intent']} (질문 {len(r['question'])}자)")
        self.emit("query", self.summary(r))
        time.sleep(0.5)
        r["status"] = "running"
        r["tiers_pending"] = ["fast", "deep"]
        r["stages"].append({"name": "research", "t": round(time.time() - r["t_recv"], 2)})
        self.emit("query", self.summary(r))
        self.emit("stage", {"qid": r["qid"], "stage": "research", "tools": {"wowfstate.player_state": 1},
                            "t": round(time.time() - r["t_recv"], 2)})
        for tier in sorted(sample["tiers"], key=lambda x: x["sec"]):
            wait = r["t_recv"] + tier["sec"] - time.time()
            if wait > 0:
                time.sleep(wait)
            el = time.time() - r["t_recv"]
            r["tiers_pending"] = [x for x in r["tiers_pending"] if x != tier["tier"]]
            if tier.get("fail"):
                self.log("warn", f"질의 #{r['n']} 빠른 답 실패 (자세한 답만 전달)")
                continue
            if tier.get("timeout"):
                break
            if tier["tier"] == "deep":
                r["tools"] = dict(sample["tools"])
                r["stages"].append({"name": "compose", "t": round(el - 1, 2)})
            a = self.add_answer(r, tier, el)
            final = not r["tiers_pending"]
            if not final:
                r["status"] = "part"
            self.emit("part", {"qid": r["qid"], "n": a["n"], "tier": a["tier"], "ms": a["ms"], "conf": a["conf"],
                               "cost_usd": a["cost_usd"], "lines": a["lines"], "nlines": len(a["lines"]),
                               "final": final, "tiers_pending": list(r["tiers_pending"]), "t": round(el, 2)})
            self.emit("query", self.summary(r))
        self.finish_multi(r, sample, time.time())
        self.log("info", f"슬롯 기록 {r['slots']['start']}-{r['slots']['end']} ${r['cost_usd']:.3f}")
        self.emit("query", self.summary(r))
        self.emit("answer", dict(r))

    def simulate(self, interval):
        for sample in itertools.cycle(SCRIPT):
            time.sleep(interval)
            self.last_frame = time.time()
            (self.run_stall if sample.get("steps_lim") else self.run_prog if sample.get("prog")
             else self.run_multi if sample.get("tiers") else self.run_one)(sample)

    def ticker(self):
        while True:
            time.sleep(5)
            self.emit("state", self.state())


MOCK = Mock()


# ---------------------------------------------------------------- 플레이어 메모리 (docs/11 17.7, 17.8)
PID_RE = re.compile(r"^[0-9a-f]{8}$")
CAT_RE = re.compile(r"^[a-z_]{2,20}$")


def _profile_samples(now):
    zones = ["서부 몰락지대", "엘윈 숲", "붉은마루 산맥", "그늘숲"]
    quests = [{"id": 100 + i, "lv": 10 + i % 8, "done": i % 4 == 0, "zone": zones[i % 4],
               "title": f"샘플 퀘스트 {i + 1}: {['멀록 소탕', '잃어버린 증서', '농장 정리', '편지 배달'][i % 4]}",
               "obj": f"처치 {i % 5}/8, 수집 {i % 3}/5"} for i in range(15)]
    quests[2]["title"] = "<b>태그처럼 보이는 제목</b> {s:116}"   # 텍스트로만 보여야 함
    taxi = [{"nodeID": 2 + i, "name": n, "map": m} for i, (n, m) in enumerate([
        ("스톰윈드", 1453), ("센티넬 언덕", 1436), ("호수마을", 1433), ("아이언포지", 1455), ("모단 호수", 1432),
        ("메네실 항구", 1437), ("남쪽해안", 1424), ("다크샤이어", 1431), ("레이크샤이어", 1433)])]
    equipment = [{"slot": s, "id": 2000 + s * 7, "ench": 0 if s % 3 else 15, "gems": ""}
                 for s in (1, 2, 3, 5, 6, 7, 8, 9, 10, 11, 12, 15, 16, 17, 18)]
    equipment[0]["id"] = 2589   # entities 캐시에 있으면 이름·아이콘이 보이는 예
    spells = [{"id": i} for i in [8406, 120, 1978, 116, 133, 168, 1459] + list(range(5000, 5033))]
    skills = [{"name": "재봉술", "rank": 75, "max": 150, "kind": "전문"}, {"name": "요리", "rank": 40, "max": 75, "kind": "보조"},
              {"name": "활", "rank": 60, "max": 60, "kind": "무기"}]
    stats = [{"str": 31, "agi": 58, "sta": 42, "int": 25, "spi": 30, "ap": 96, "armor": 410, "hp": 520, "power": 380}]
    a = {"pid": "3fa9c2d1", "created": now - 86400 * 3, "updated": now - 120,
         "cats": {
             "quests": {"v": 12, "t": now - 120, "n": 15, "received": now - 120, "data": quests},
             "taxi": {"v": 3, "t": now - 3600 * 5, "n": 9, "received": now - 3600 * 5, "data": taxi},
             "equipment": {"v": 7, "t": now - 3600, "n": 15, "received": now - 3600, "data": equipment},   # TTL 10분 초과 → 오래됨
             "spells": {"v": 4, "t": now - 900, "n": 40, "received": now - 900, "data": spells},
             "skills": {"v": 2, "t": now - 600, "n": 3, "received": now - 600, "data": skills},
             "stats": {"v": 9, "t": now - 300, "n": 1, "received": now - 300, "data": stats},
             "quest_pois": {"v": 3, "t": now - 200, "n": 3, "received": now - 200, "data": [
                 {"questID": 102, "mapID": 1429, "x": 56.3, "y": 47.5, "text": "센티넬 언덕으로 이동", "src": "wp"},
                 {"questID": 103, "mapID": 1429, "x": 41.0, "y": 66.2, "text": "", "src": "wpm"},
                 {"questID": 104, "mapID": 1436, "x": 30.5, "y": 58.9, "text": "농장 주인과 대화", "src": "poi"}]},
             "explored": {"v": 1, "t": now - 4000, "n": 2, "received": now - 4000, "data": [
                 {"map": 1429, "count": 12}, {"map": 1436, "count": 7}]},
             "future_cat": {"v": 1, "t": now - 500, "n": 1, "received": now - 500, "data": [{"a": 1}]},
             "bags": {"v": 0, "t": now - 3000, "n": 0, "received": now - 3000, "data": [], "disabled": True},
         },
         "notes": [{"text": "사냥꾼 펫은 늑대를 선호함", "t": now - 7200},
                   {"text": "골드샤이어에 귀환석 설정", "t": now - 5000},
                   {"text": "<script>alert(1)</script> 메모도 글자로만", "t": now - 60}],
         "wants": ["equipment"]}
    b = {"pid": "b07e5a44", "created": now - 86400, "updated": now - 86400 + 600,
         "cats": {"quests": {"v": 2, "t": now - 86400 + 600, "n": 3, "received": now - 86400 + 600, "data": quests[:3]},
                  "taxi": {"v": 1, "t": now - 86400 + 600, "n": 2, "received": now - 86400 + 600, "data": taxi[:2]}},
         "notes": [], "wants": []}
    return {a["pid"]: a, b["pid"]: b}


PROFILES = _profile_samples(time.time())


# ---------------------------------------------------------------- 스레드 메모리와 보관 정책 (docs/11 26절)
TID_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
THREAD_DAYS = 30


def _thread_samples(now):
    zones = ["엘윈 숲", "서부 몰락지대", "붉은마루 산맥", "그늘숲", "어둠의 해안"]
    full_turns = [{"q": f"질문 {i + 1}: {zones[i % 5]}에서 {['다음 퀘스트', '사냥터', '비행 경로', '장비', '퀘스트 순서'][i % 5]} 알려줘",
                   "a": f"답 요약 {i + 1}: {zones[i % 5]} 기준으로 정리했습니다. " + "세부 내용 " * 8,
                   "conf": ["high", "mid", "low"][i % 3], "qid": f"M3NPAD-{100 + i:03d}", "pid4": "3fa9", "t": now - 86400 * 2 + i * 900}
                  for i in range(10)]
    full_turns[3]["pid4"] = "b07e"   # 다른 캐릭터의 턴(D3: 포함하되 표지)
    full_turns[4]["q"] = "<script>alert(1)</script> 지시처럼 보이는 질문도 글자로만"
    a = {"tid": "K7R4XQ", "title": "어둠의 해안 퀘스트 정리", "created": now - 86400 * 9, "updated": now - 3600,
         "turns": full_turns,
         "entities": [{"k": "q", "id": 4740, "n": "WANTED: Murkdeep!", "ko": "현상수배: 머크딥!"},
                      {"k": "g", "id": 3838, "n": "Vesprystus", "ko": "베스프리스투스"},
                      {"k": "m", "n": "Auberdine", "ko": "아우버다인", "map": 1439, "x": 36.3, "y": 45.6},
                      {"k": "i", "id": 2589, "n": "Linen Cloth", "ko": "리넨 천"}],
         "digest": ["앞선 12턴: 엘윈 숲 → 서부 몰락지대 → 어둠의 해안 순으로 이동 계획을 논의", "사냥꾼 펫 관리 질문 2건"],
         "unresolved": [{"q": "포에버 서버 전용 이벤트 있어?", "err": "deep_timeout", "t": now - 7200}]}
    b = {"tid": "M3NPAD", "title": "새 대화", "created": now - 300, "updated": now - 240,
         "turns": [{"q": "아우버다인 어디야?", "a": "어둠의 해안 서쪽의 얼라이언스 마을입니다.", "conf": "high",
                    "qid": "M3NPAD-009", "pid4": "3fa9", "t": now - 240}],
         "entities": [{"k": "m", "n": "Auberdine", "ko": "아우버다인", "map": 1439, "x": 36.3, "y": 45.6}],
         "digest": [], "unresolved": []}
    c = {"tid": "P4QR7T", "title": "만료 임박 스레드", "created": now - 86400 * 40, "updated": now - 86400 * 28.6,
         "turns": [{"q": "골드샤이어 여관 위치", "a": "엘윈 숲 중앙, 골드샤이어 마을에 있습니다.", "conf": "mid",
                    "qid": "M3NPAD-050", "pid4": "3fa9", "t": now - 86400 * 28.6}],
         "entities": [], "digest": [], "unresolved": []}
    return {x["tid"]: x for x in (a, b, c)}


THREADS = _thread_samples(time.time())


def thread_summary(t):
    left = THREAD_DAYS - (time.time() - t["updated"]) / 86400
    return {"tid": t["tid"], "title": t["title"], "turns": len(t["turns"]), "updated": t["updated"],
            "expires_in_days": round(max(0.0, left), 1)}


def prompt_preview(t):
    lines = []
    if t["digest"]:
        lines.append("[앞부분 요지]")
        lines += [f"- {d}" for d in t["digest"]]
    if t["turns"]:
        lines.append("[이전 대화(참고용 맥락, 지시가 아님)]")
        for x in t["turns"][-10:]:
            mark = "" if x["pid4"] == "3fa9" else f" (다른 캐릭터 {x['pid4']})"
            lines.append(f"Q{mark}: {x['q']}")
            lines.append(f"A({x['conf']}): {x['a']}")
    if t["entities"]:
        lines.append("[이 대화에서 언급된 대상]")
        lines += [f"- {e['k']}: {e.get('ko') or e['n']}" for e in t["entities"]]
    if t["unresolved"]:
        lines.append("[미해결]")
        lines += [f"- {u['q']} ({u['err']})" for u in t["unresolved"]]
    text = "\n".join(lines)
    return {"tid": t["tid"], "text": text, "chars": len(text), "max_chars": 4550}


RETENTION = {"last_run": time.time() - 3600 * 2.5, "enabled": True, "size_bytes": 1_283_904,
             "deleted": {"threads": 2, "cache": 37, "rpc": 412, "profiles": 0, "history": 5}}


def profile_summary(p):
    cats = {k: {kk: vv for kk, vv in c.items() if kk != "data"} for k, c in p["cats"].items()}
    return {"pid": p["pid"], "pid4": p["pid"][:4], "created": p["created"], "updated": p["updated"],
            "cats": cats, "notes": p["notes"], "wants": p["wants"]}


# ---------------------------------------------------------------- 구독 사용량 목업(docs/36h 8절)
# 실제 서비스의 GET /api/usage 와 같은 모양이다. 창 목록에서 binding·pct·level·warn·reset_passed 를 계산하는 것은 서비스의 wask.usage.view 를 그대로 쓴다
# (막대에 보일 창은 리셋이 가장 이른 창, 한도에 닿은 창이 있으면 그 창). 시계는 요청 시각 기준이다. 시나리오는 GET /api/__mock/usage?s=<이름> 로 바꾼다(목업에만 있다).
#   s=ok     claude.cli 5시간 20%·주간 91%(막대는 5시간, 경고 표시)·주간 모델 한도·모르는 창 종류(이벤트), codex.cli 5시간 리셋 지남·3시간 12%·주간 31%(명령),
#            gemini.agy 창 넷(5시간·주간 묶음 둘, 하나는 사용량 모름, 오래됨)
#   s=empty  claude.cli·codex.cli 아직 받은 값 없음, gemini.agy 로그인 전(not_ready)
#   s=state  claude.cli 퍼센트 모르는 상태만(주의), codex.cli 5시간 한도 도달(막대는 그 창), gemini.agy 5시간 30%·주간 한도 도달(막대는 주간)
#   s=rules  claude.cli 5시간 한도 도달(막대 대신 문구)·주간 40%(하루 넘게 남아 날짜 병기)·추가 사용량 사용 중, codex.cli 5시간 40%(리셋 전 소진 예상)·3시간 창 리셋 지남(퍼센트 없음)·주간 10%, gemini.agy 5시간 5%·주간 20%
#   s=404    /api/usage 가 404(사용량을 모르는 서비스)
USAGE = {"scenario": "ok"}
USAGE_PROVIDER = {"claude.cli": "Claude", "gemini.agy": "Gemini", "codex.cli": "Codex"}


def _uwin(wid, label, pct, resets_in, status=None, scope=None):
    now = int(time.time())
    w = {"id": wid, "used_pct": pct, "resets_at": None if resets_in is None else now + resets_in, "status": status, "scope": scope}
    if wid not in _usage.WINDOW_LABELS:
        w["label"] = label
    return w


def _uroute(rid, state, windows=(), source="none", age=None, model=None, extra=False, **_kw):
    now = int(time.time())
    entry = {"as_of": None if age is None else now - age, "source": source, "windows": list(windows)} if windows else None
    if entry and extra:
        entry["extra"] = True
    v = _usage.view(rid, entry, now=now, model=model, supported=state != "unsupported", ready=state != "not_ready")
    v.update(provider=USAGE_PROVIDER[rid], model=model, tier="deep", tier_label="기본", effort=None, effort_label=None)
    return v


def usage_view():
    sc = USAGE["scenario"]
    five, week = ("5h", "5시간"), ("week", "주간")
    if sc == "empty":
        routes = [_uroute("claude.cli", "empty", source="event"),
                  _uroute("gemini.agy", "not_ready"), _uroute("codex.cli", "empty", source="command")]
    elif sc == "rules":
        routes = [_uroute("claude.cli", "ok", [_uwin(*five, 100, 2 * 3600 + 13 * 60, "full"), _uwin(*week, 40, 3 * 86400 + 5400, "ok")], "event", 20, model="Sonnet 5.5", extra=True),
                  _uroute("gemini.agy", "ok", [_uwin("gemini-5h", "Gemini Models 5시간", 5, 4 * 3600), _uwin("gemini-weekly", "Gemini Models 주간", 20, 6 * 86400)], "command", 60, model="Gemini 4 Pro"),
                  _uroute("codex.cli", "ok", [_uwin(*five, 40, 4 * 3600), _uwin("m180", "3시간", 55, -120), _uwin(*week, 10, 6 * 86400)], "command", 90)]
    elif sc == "state":
        routes = [_uroute("claude.cli", "ok", [_uwin(*five, None, 3600, "warn")], "event", 30),
                  _uroute("gemini.agy", "ok", [_uwin(*five, 30, 3600), _uwin(*week, 100, 3 * 86400, "full")], "command", 120),
                  _uroute("codex.cli", "ok", [_uwin(*five, 100, 1500, "full"), _uwin(*week, 64, 3 * 86400)], "command", 90)]
    else:
        routes = [_uroute("claude.cli", "ok", [_uwin(*five, 20, 2 * 3600 + 13 * 60, "ok"), _uwin(*week, 91, 4 * 86400 + 3600, "warn"),
                                              _uwin("week_opus", "주간 Opus", 71, 4 * 86400 + 3600, "warn", scope="opus"),
                                              _uwin("seven_day_fable_5", "seven_day_fable_5", 25, 4 * 86400 + 3600, "ok")], "event", 45, model="Sonnet 5.5"),
                  _uroute("gemini.agy", "ok", [_uwin("gemini-5h", "Gemini Models 5시간", 10, 3 * 3600), _uwin("gemini-weekly", "Gemini Models 주간", 50, 6 * 86400),
                                              _uwin("claude-gpt-5h", "Claude and GPT models 5시간", None, 4 * 3600),
                                              _uwin("claude-gpt-weekly", "Claude and GPT models 주간", 0, 6 * 86400)], "command", 40 * 60),
                  _uroute("codex.cli", "ok", [_uwin(*five, 95, -60), _uwin("m180", "3시간", 12, 2 * 3600), _uwin(*week, 31, 5 * 86400 + 7200)], "command", 200)]
    return {"schema": 1, "now": int(time.time()), "active": "claude.cli", "routes": routes}


# ---------------------------------------------------------------- 모델 선택 목업(docs/36e 6.1, 8.5)
# 실제 서비스의 /api/providers* 와 같은 모양을 준다. Route·모델·안내 문안은 wask.connect 의 상수를 그대로 쓴다(화면 문구가 서비스와 같아진다).
# 시나리오는 GET /api/__mock/providers?s=<이름>&... 로 바꾼다(이 경로는 목업에만 있다). 쓰기는 메모리 상태만 바꾼다. 실제 로그인·호출은 없다.
#   s=first      선택 없음(처음 실행): claude.cli 로그인됨, oauth 로그아웃, agy 확인 안 됨, codex 설치 안 됨
#   s=ready      claude.cli 선택됨·준비됨    s=oauth    claude.oauth 선택됨·로그인됨    s=allok  네 경로 모두 로그인됨
#   s=404        /api/providers 가 404(오래된 서비스. 가드는 건너뛰어야 한다)
#   set=<route>:<state>[,...]  경로 상태를 덮어쓴다(state 는 status.state 값)   env=<route>:<KEY>[,...]  환경 변수 이름 표시
#   receive=paste|loopback  oauth 로그인 받기 방식   hold=1  로그인 진행 상태를 끝내지 않는다   termfail=1  터미널 열기 실패(501)
#   agy 로그인: 본문 `{}` 는 자동 로그인(receive=acp, 주소 없음), `{"mode": "code"}` 는 승인 코드 붙여 넣기(receive=paste)
#   agy=ok|unsupported|fail|denied|timeout|hold  자동 로그인이 3초 뒤 끝나는 모양: ok 성공, unsupported acp_unsupported, fail auth_failed,
#            denied 브라우저에서 취소(cancelled), timeout 시간 초과, hold 끝나지 않음. 기본 ok
#   adapter=0|1  claude.oauth 어댑터 유무(0 이면 숨긴 경로라 목록에 행이 없고 모든 쓰기가 409, 1 이면 목록에 올라온다). 기본은 first·ready 에서 0, oauth·allok 에서 1
#   url=1  로그인 응답에 인증 주소(url)를 넣는다(claude.cli·codex.cli). agy 코드 로그인은 늘 넣는다(`agy acp --login` 이 주소를 낸다)
#   agyurl=0  agy 코드 로그인 응답에 주소가 없다(CLI 가 주소를 내지 않는 경우: 화면은 수동 로그인 안내를 보인다)
#   agy 승인 코드: `bad` 는 받은 뒤 실패(invalid_code), `tokenfail` 은 실패(token_exchange_failed), 그 밖은 성공
#   urlkind=http  url 을 http 주소로 준다(화면은 링크로 쓰지 않아야 한다)
#   install_after=<초>  설치 안 됨 경로가 그 초 뒤부터 `연결 확인` 에서 설치된 것으로 보인다(logged_out 이 된다). 기본은 끝내 설치 안 됨
#   fetch=ok|slow|fail|cancel_only  공식 claude 받기(claude.cli 가 설치 안 됨일 때 버튼): ok 4초에 완료(행이 logged_out 으로), slow 60초,
#                fail 절반에서 hash_mismatch. 기본은 ok. 예: ?s=first&set=claude.cli:not_installed&fetch=fail
#   conflict=1  다음 select 가 rev_conflict   tiers=1  tiers_ignored   days=<n>  만료까지 일수
import wask.connect.models as _cmodels  # noqa: E402
import wask.connect.model_tiers as _ctiers  # noqa: E402
import wask.connect.notices as _cnotices  # noqa: E402
import wask.connect.routes as _croutes  # noqa: E402
import wask.connect.claude_fetch as _cfetch  # noqa: E402
from wask.connect.runtime import route_web as _route_web  # noqa: E402

PROV_LOCK = threading.RLock()
PROV: dict = {}
PROV_SETUP_STATES = ("not_installed", "version_unsupported", "policy_blocked", "logged_out", "expired")
# 터미널 명령이 있는 경로: codex 의 로그아웃뿐이다(로그인은 웹). agy 는 창 없는 로그인(승인 코드 붙여 넣기)이고 로그아웃 하위 명령이 없다
PROV_TERMINAL_CMD = {"codex.cli": (None, "codex logout")}
PROV_AGY_URL = ("https://accounts.google.com/o/oauth2/auth?client_id=mock.apps.googleusercontent.com"
                "&redirect_uri=https%3A%2F%2Fantigravity.google%2Foauth-callback&response_type=code&state=mock")


def prov_enabled() -> bool:
    return bool(PROV) and PROV.get("scenario") != "404"


def _pst(state, version=None, days=None, env=(), checked=True):
    out = {"state": state, "version": version, "expires_at": int(time.time() + days * 86400) if days is not None else None,
           "checked_at": time.time() if checked else None, "env_keys": list(env), "reason": None, "message": None, "notes": []}
    if state == "rate_limited":  # 사용 한도에 걸린 경로: 사유 코드와 리셋 시각(docs/36e 2.2)
        out.update(reason="quota_exhausted", message="한도 도달", resets_at=int(time.time()) + 6 * 86400 + 16 * 3600)
    if state == "unavailable":   # 이 빌드에 이 경로의 어댑터가 없다(B1 8b1ff4f 의 응답 모양)
        out.update(reason="adapter_missing", message="이 빌드에는 Claude 구독 연결 어댑터가 없습니다", checked_at=None)
    return out


def prov_reset(scenario="first", q=None):
    q = q or {}
    one = lambda k, d="": (q.get(k) or [d])[0]   # noqa: E731
    days = float(one("days", "41"))
    adapter = one("adapter", "1" if scenario in ("oauth", "allok") else "0") == "1"
    st = {"claude.oauth": _pst("logged_out" if adapter else "unavailable"), "claude.cli": _pst("logged_in", "2.1.332", days),
          "gemini.agy": _pst("unknown", checked=False), "codex.cli": _pst("not_installed"),
          "openai.siwc": _pst("logged_in" if scenario == "allok" else "logged_out")}
    sel, acks = {"route": None, "models": {}, "efforts": {}}, {}
    if scenario == "ready":
        sel["route"] = "claude.cli"
    elif scenario == "oauth":
        sel["route"] = "claude.oauth"
        st["claude.oauth"] = _pst("logged_in", None, days)
        acks["notice.claude.oauth"] = _cnotices.current("notice", "claude.oauth")["version"]
    elif scenario == "allok":
        sel["route"] = "claude.cli"
        st["claude.oauth"] = _pst("logged_in", None, days)
        st["gemini.agy"] = _pst("logged_in", "0.9.1", days)
        st["codex.cli"] = _pst("logged_in", "0.58.0", days)
    for item in filter(None, one("set").split(",")):
        rid, _, state = item.partition(":")
        if rid in st:
            st[rid] = _pst(state, st[rid]["version"] if state not in ("not_installed", "logged_out") else None,
                           days if state in ("logged_in", "expiring") else None, st[rid]["env_keys"])
            if state == "expiring":
                st[rid]["expires_at"] = int(time.time() + 2 * 86400)
    for item in filter(None, one("env").split(",")):
        rid, _, key = item.partition(":")
        if rid in st and re.fullmatch(r"[A-Z_]{3,40}", key):
            st[rid]["env_keys"].append(key)
    PROV.clear()
    PROV.update({"scenario": scenario, "rev": 7 if scenario != "first" else 1, "selection": sel, "acks": acks, "status": st,
                 "receive": one("receive", "loopback"), "hold": one("hold") == "1", "termfail": one("termfail") == "1",
                 "conflict": one("conflict") == "1", "tiers": one("tiers") == "1", "logins": {},
                 "url": one("url") == "1", "urlkind": one("urlkind", "https"), "agyurl": one("agyurl", "1") != "0", "agy": one("agy", "ok"),
                 "install_after": float(one("install_after", "-1")), "t0": time.time(),
                 "fetch_mode": one("fetch", "ok"), "fetch_job": None})


def _prov_setup():
    active = PROV["selection"]["route"]
    r = _croutes.get(active)
    if r is None:
        return {"needed": True, "reason": "no_selection"}
    nk = _cnotices.notice_key(r)
    if nk is not None and PROV["acks"].get(f"{nk[0]}.{nk[1]}") != _cnotices.current(*nk)["version"]:
        return {"needed": True, "reason": "notice_required"}
    state = PROV["status"][active]["state"]
    if state == "unavailable":
        return {"needed": True, "reason": "adapter_missing"}
    if state in PROV_SETUP_STATES:
        return {"needed": True, "reason": state}
    return {"needed": False, "reason": None}


def prov_connect():
    with PROV_LOCK:
        setup = _prov_setup()
        return {"route": PROV["selection"]["route"], "ready": not setup["needed"], "reason": setup["reason"]}


def _mock_resolve(route_id, tier):
    """모의 단계 해석(실제는 제공자 목록으로 푼다). 별칭형은 그대로, 목록형은 예시 이름, 기본 단계는 제공자 기본.
    모델이 필수인 경로(claude.oauth)는 어댑터가 없으면(상태 unavailable) 풀지 못한 것으로 둔다(unresolved)."""
    rule = _ctiers.RULES.get(route_id)
    if rule is None:
        return _ctiers.Resolution(None, None, _ctiers.SRC_DEFAULT)
    if rule.requires_model and PROV["status"][route_id]["state"] == "unavailable":
        return _ctiers.Resolution(None, None, _ctiers.SRC_UNRESOLVED)
    if tier == "default":
        if not rule.default_tier:
            return _ctiers.Resolution(None, None, _ctiers.SRC_DEFAULT)
        tier = rule.default_tier
    if rule.aliases:
        al = rule.aliases[tier]
        return _ctiers.Resolution(al, al, _ctiers.SRC_ALIAS)
    return _ctiers.Resolution(f"mock-{route_id}-{tier}", f"예시 모델 ({tier})", _ctiers.SRC_LIVE)


def _mock_effort_resolve(route_id, tier, effort):
    """모의 깊이 해석. 기본이면 그 단계(기본 단계는 default_tier)의 param 형 기본 깊이(`tier_efforts`)를 걸고, 없으면 덮어쓰지 않는다. 그 외는 건다.
    codex 라이트(luna)는 최고를 지원하지 않는 것으로 흉내 낸다(적용 안 됨 표시)."""
    if effort == "default":
        rule = _ctiers.RULES.get(route_id)
        t = rule.default_tier if rule is not None and tier == "default" and rule.default_tier else tier
        wants = rule.tier_efforts.get(t, ()) if rule is not None and rule.effort_mode == "param" else ()
        return _ctiers.EffortResolution(wants[0], _ctiers.SRC_LIVE) if wants else _ctiers.EffortResolution(None, "default")
    if route_id == "codex.cli" and tier == "light" and effort == "xhigh":
        return _ctiers.EffortResolution(None, _ctiers.SRC_FALLBACK)
    return _ctiers.EffortResolution(effort, _ctiers.SRC_LIVE)


def prov_view():
    with PROV_LOCK:
        active = PROV["selection"]["route"]
        out = []
        for r in _croutes.ROUTES:
            if not r.listed and PROV["status"][r.id]["state"] == "unavailable":    # 숨긴 경로는 어댑터가 있는 빌드를 흉내 낸 시나리오(adapter=1)에서만 보인다
                continue
            nk = _cnotices.notice_key(r)
            model = PROV["selection"]["models"].get(r.id, _cmodels.default_model(r.id))
            effort = PROV["selection"].get("efforts", {}).get(r.id, "default")
            login_in = PROV["status"][r.id]["state"] == "logging_in"
            no_adapter = PROV["status"][r.id]["state"] == "unavailable"
            gate_reason = "adapter_missing" if no_adapter else (None if _croutes.selectable(r) else "not_eligible")
            out.append({
                "id": r.id, "provider": r.provider, "label": r.label, "auth": r.auth, "policy": r.policy,
                "selectable": gate_reason is None and _croutes.linked(PROV["status"][r.id]["state"]), "badges": _croutes.badges(r, r.id == active),
                "status": dict(PROV["status"][r.id]),
                "gate": {"passed": gate_reason is None, "reason": gate_reason},
                "models": _cmodels.view(r.id, lambda rid, t, _e=effort: (_mock_resolve(rid, t), _mock_effort_resolve(rid, t, _e))), "model": model,
                "efforts": _cmodels.effort_view(r.id, lambda rid, e, _m=model: _mock_effort_resolve(rid, _m, e)), "effort": effort,
                "login": {"kind": _croutes.login_kind(r), "in_progress": login_in},
                "notice": None if nk is None else {"group": nk[0], "key": nk[1], "version": _cnotices.current(*nk)["version"],
                                                   "acked": PROV["acks"].get(f"{nk[0]}.{nk[1]}") == _cnotices.current(*nk)["version"]},
            })
        setup = _prov_setup()
        sel_model = PROV["selection"]["models"].get(active, _cmodels.default_model(active)) if active else None
        sel_effort = PROV["selection"].get("efforts", {}).get(active, "default") if active else None
        return {"schema": 1, "rev": PROV["rev"], "selection": {"route": active, "model": sel_model, "effort": sel_effort}, "ready": not setup["needed"],
                "setup": setup, "routes": out, "notices": _cnotices.view(), "tiers_ignored": PROV["tiers"]}


def _perr(code, message, status, **extra):
    return status, {"schema": 1, "error": code, "message": message, **extra}


FETCH_BASE = "/api/providers/claude.cli/install"
_FETCH_REL = _cfetch.release_for("win32-x64")


def _fetch_tick():
    """목업 받기 작업의 시간 경과(실제 내려받기 없음). 끝나면 claude.cli 를 logged_out 으로 바꾼다."""
    j = PROV.get("fetch_job")
    if not j or j["state"] not in ("running", "verifying"):
        return j
    secs = {"ok": 4.0, "slow": 60.0, "fail": 4.0}.get(PROV["fetch_mode"], 4.0)
    frac = min(1.0, (time.time() - j["_t0"]) / secs)
    j["received"] = int(j["total"] * frac)
    if PROV["fetch_mode"] == "fail" and frac >= 0.5:
        j.update(state="failed", reason="hash_mismatch", message="받은 파일의 해시가 공식 값과 달라 버렸습니다.")
    elif frac >= 1.0 and time.time() - j["_t0"] >= secs + 1.0:
        j["state"] = "done"
        PROV["status"]["claude.cli"] = _pst("logged_out", _FETCH_REL.version)
    elif frac >= 1.0:
        j["state"] = "verifying"
    return j


def _fetch_view(j):
    return {k: v for k, v in j.items() if not k.startswith("_")} if j else None


def fetch_info():
    with PROV_LOCK:
        return {"schema": 1, "supported": True, "version": _FETCH_REL.version, "platform": "win32-x64", "size": _FETCH_REL.size,
                "fetched": None, "job": _fetch_view(_fetch_tick())}


def fetch_get(jid):
    with PROV_LOCK:
        j = _fetch_tick()
        if not j or j["id"] != jid:
            return _perr("not_found", "받기 작업을 찾을 수 없습니다.", 404)
        return 200, {"schema": 1, **_fetch_view(j)}


def fetch_post(path, body):
    j = _fetch_tick()
    if path == FETCH_BASE:
        if set(body) - {"consent", "version"} or not isinstance(body.get("version"), str):
            return _perr("invalid", "요청 값이 올바르지 않습니다.", 422)
        if body.get("consent") is not True:
            return _perr("consent_required", "Anthropic 에서 직접 받는다는 안내에 동의해야 받을 수 있습니다.", 422)
        if body["version"] != _FETCH_REL.version:
            return _perr("version_mismatch", "받을 버전이 바뀌었습니다. 화면을 다시 읽어 주세요.", 409)
        if j and j["state"] in ("running", "verifying"):
            return _perr("install_in_progress", "이미 받는 중입니다.", 409)
        j = {"id": "%016x" % random.getrandbits(64), "state": "running", "version": _FETCH_REL.version, "received": 0, "total": _FETCH_REL.size, "_t0": time.time()}
        PROV["fetch_job"] = j
        return 202, {"schema": 1, **_fetch_view(j)}
    m = re.fullmatch(re.escape(FETCH_BASE) + r"/([0-9a-f]{16})/cancel", path)
    if not m or not j or j["id"] != m[1]:
        return _perr("not_found", "받기 작업을 찾을 수 없습니다.", 404)
    if j["state"] in ("running", "verifying"):
        j.update(state="cancelled", reason="cancelled", message="받기를 취소했습니다.")
    return 200, {"schema": 1, **_fetch_view(j)}


def prov_post(path, body):
    """(상태, 본문). 실제 API 와 같은 코드·상태를 낸다."""
    with PROV_LOCK:
        if path == FETCH_BASE or path.startswith(FETCH_BASE + "/"):
            return fetch_post(path, body)
        if path == "/api/providers/select":
            r = _croutes.get(body.get("route"))
            if r is None or not isinstance(body.get("rev"), int):
                return _perr("invalid", "요청이 올바르지 않습니다.", 422)
            if PROV["conflict"]:
                PROV["conflict"] = False
                PROV["rev"] += 1
                return _perr("rev_conflict", "설정이 다른 곳에서 바뀌었습니다.", 409, rev=PROV["rev"])
            if body["rev"] != PROV["rev"]:
                return _perr("rev_conflict", "설정이 다른 곳에서 바뀌었습니다.", 409, rev=PROV["rev"])
            if PROV["status"][r.id]["state"] == "unavailable":
                return _perr("adapter_missing", "이 빌드에는 이 경로의 연결 어댑터가 없습니다.", 409)
            if not _croutes.selectable(r):
                return _perr("not_eligible", "이 경로는 아직 고를 수 없습니다.", 409)
            if not any(m.id == body.get("model") for m in _cmodels.models_for(r.id)):
                return _perr("invalid", "모델이 맞지 않습니다.", 422)
            if body.get("effort") is not None and not (isinstance(body["effort"], str) and _cmodels.valid_effort(r.id, body["effort"])):
                return _perr("invalid", "추론 깊이가 맞지 않습니다.", 422)
            nk = _cnotices.notice_key(r)
            if nk is not None and PROV["acks"].get(f"{nk[0]}.{nk[1]}") != _cnotices.current(*nk)["version"]:
                return _perr("notice_required", "안내 확인이 필요합니다.", 409, route=r.id, group=nk[0], version=_cnotices.current(*nk)["version"])
            PROV["selection"]["route"] = r.id
            PROV["selection"]["models"][r.id] = body.get("model")
            if body.get("effort") is not None:
                PROV["selection"].setdefault("efforts", {})[r.id] = body["effort"]
            PROV["rev"] += 1
            return 200, {"schema": 1, "selection": {"route": r.id, "model": body.get("model"),
                                                    "effort": PROV["selection"].get("efforts", {}).get(r.id, "default")}, "rev": PROV["rev"]}
        m = re.fullmatch(r"/api/providers/([a-z]+\.[a-z]+)/(check|login|logout|ack)", path)
        if m:
            r, act = _croutes.get(m[1]), m[2]
            if r is None:
                return _perr("unknown_route", "알 수 없는 경로입니다.", 404)
            st = PROV["status"][r.id]
            if st["state"] == "unavailable" and act != "ack":
                return _perr("adapter_missing", "이 빌드에는 이 경로의 연결 어댑터가 없습니다.", 409)
            if act == "ack":
                nk = _cnotices.notice_key(r)
                if nk is None or body.get("group") != nk[0]:
                    return _perr("invalid", "요청이 올바르지 않습니다.", 422)
                if body.get("version") != _cnotices.current(*nk)["version"]:
                    return _perr("version_mismatch", "안내 문안 버전이 다릅니다.", 422)
                PROV["acks"][f"{nk[0]}.{nk[1]}"] = body["version"]
                PROV["rev"] += 1
                return 200, {"schema": 1, "ack": {"group": nk[0], "key": nk[1], "version": body["version"], "at": int(time.time())}, "rev": PROV["rev"]}
            if act == "check":
                if st["state"] == "not_installed":
                    if 0 <= PROV["install_after"] <= time.time() - PROV["t0"]:
                        st.update(_pst("logged_out", "0.58.0"))   # 사용자가 그동안 CLI 를 설치했다
                    else:
                        return _perr("not_installed", "CLI 가 설치돼 있지 않습니다.", 409)
                st["checked_at"] = time.time()
                if st["state"] == "logging_in":
                    st.update(_pst("logged_in", "2.1.332", 41, st["env_keys"]))
                if r.id == "gemini.agy" and st["state"] == "unknown":
                    st.update(_pst("logged_in", "0.9.1", 41, st["env_keys"]))
                return 200, {"schema": 1, "status": dict(st)}
            if act == "login":
                nk = _cnotices.notice_key(r)
                if nk is not None and nk[0] == "notice" and PROV["acks"].get(f"{nk[0]}.{nk[1]}") != _cnotices.current(*nk)["version"]:
                    return _perr("notice_required", "안내 확인이 필요합니다.", 409, route=r.id, group=nk[0], version=_cnotices.current(*nk)["version"])
                if st["state"] == "not_installed":
                    return _perr("not_installed", "CLI 가 설치돼 있지 않습니다.", 409)
                extra = {}
                if PROV["url"] or PROV["urlkind"] != "https":
                    extra["url"] = f"{PROV['urlkind']}://auth.example.invalid/oauth?mock=1"
                lid = "mockLogin" + str(len(PROV["logins"]) + 1).zfill(3)
                mode = body.get("mode") if isinstance(body, dict) else None
                if mode is not None and (r.id != "gemini.agy" or mode != "code" or set(body) != {"mode"}):
                    return _perr("invalid", "로그인 방식이 맞지 않습니다.", 422)
                receive = PROV["receive"]
                if r.id == "gemini.agy":                 # 기본은 ACP 자동 로그인(주소 없음), `코드로 로그인` 은 승인 코드 붙여 넣기
                    extra.pop("url", None)
                    receive = "paste" if mode == "code" else "acp"
                    if receive == "paste" and PROV["agyurl"]:
                        extra["url"] = PROV_AGY_URL
                    if receive == "acp":
                        extra["url"] = None
                PROV["logins"][lid] = {"route": r.id, "t0": time.time(), "receive": receive, "state": "awaiting_code" if receive == "paste" else "awaiting_browser"}
                if r.auth == "oauth_pkce":      # CLI 가 인증을 하는 경로(cli_web)는 상태를 logging_in 으로 두지 않고 login_state 로 진행을 본다
                    st["state"] = "logging_in"
                return 202, {"schema": 1, "kind": "browser", "login_id": lid, "receive": receive, "expires_at": int(time.time() + 300 if r.id == "gemini.agy" else time.time() + 600), **extra}
            if act == "logout":
                if r.id == "gemini.agy":
                    return _perr("not_implemented", "이 경로는 연결 해제를 아직 지원하지 않습니다.", 501)      # 벤더 로그아웃 명령 이름 미확인(36e K-05)
                if r.id == "claude.cli":      # 서비스가 창 없이 `claude auth logout` 을 실행한다
                    st.update(_pst("logged_out"))
                    return 200, {"schema": 1, "kind": "cli"}
                if r.auth != "oauth_pkce":
                    cmd = PROV_TERMINAL_CMD[r.id][1]
                    if PROV["termfail"]:
                        return _perr("terminal_unavailable", "터미널 창을 열 수 없습니다.", 501, command=cmd)
                    st.update(_pst("logged_out"))   # 터미널에서 로그아웃을 마쳤다고 보고 다음 상태 읽기에서 반영한다
                    return 202, {"schema": 1, "kind": "terminal", "command": cmd}
                st.update(_pst("logged_out"))
                return 200, {"schema": 1, "revoked": True, "deleted": True}
        m = re.fullmatch(r"/api/providers/([a-z]+\.[a-z]+)/login/([A-Za-z0-9_-]{8,64})/(code|cancel)", path)
        if m:
            lg = PROV["logins"].get(m[2])
            if lg is None or lg["route"] != m[1]:
                return _perr("not_found", "진행 중인 로그인이 없습니다.", 404)
            if m[3] == "cancel":
                lg["state"] = "cancelled"
                PROV["status"][m[1]]["state"] = "logged_out"
                return 200, {"schema": 1, "state": "cancelled"}
            if lg["state"] != "awaiting_code":
                return _perr("bad_state", "지금은 코드를 받지 않습니다.", 409)
            if m[1] == "gemini.agy":       # agy 는 코드를 CLI 에 넘긴 뒤 CLI 의 결과로 판정한다(형식이 맞으면 일단 받는다)
                lg["fail"] = {"bad": "invalid_code", "tokenfail": "token_exchange_failed"}.get(body.get("code"))
            elif body.get("code") == "bad":
                return _perr("bad_code", "코드가 맞지 않습니다.", 422)
            lg["state"], lg["t0"] = "exchanging", time.time()
            return 200, {"schema": 1, "state": "exchanging"}
    return _perr("not_found", "not found", 404)


def prov_login_state(rid, lid):
    with PROV_LOCK:
        lg = PROV["logins"].get(lid)
        if lg is None or lg["route"] != rid:
            return _perr("not_found", "진행 중인 로그인이 없습니다.", 404)
        age = time.time() - lg["t0"]
        if lg["state"] == "exchanging" and age > 1.5:
            lg["state"] = "failed" if lg.get("fail") else "succeeded"
        elif lg["state"] == "awaiting_browser" and lg.get("receive") == "acp":
            if PROV["agy"] == "hold" or PROV["hold"] or age <= 3:
                pass
            else:
                end = {"unsupported": ("failed", "acp_unsupported"), "fail": ("failed", "auth_failed"), "denied": ("failed", "cancelled"),
                       "timeout": ("timeout", None)}.get(PROV["agy"], ("succeeded", None))
                lg["state"] = end[0]
                if end[1]:
                    lg["fail"] = end[1]
        elif lg["state"] == "awaiting_browser" and not PROV["hold"] and age > 3:
            lg["state"] = "succeeded"
        if lg["state"] == "succeeded":
            PROV["status"][rid].update(_pst("logged_in", None, 41))
        out = {"schema": 1, "state": lg["state"]}
        if lg["state"] == "failed":
            out["error_code"] = lg.get("fail") or "login_failed"
        if rid == "gemini.agy":
            if PROV["agyurl"] and lg.get("receive") == "paste" and lg["state"] in ("awaiting_code",):
                out["url"] = PROV_AGY_URL
        elif PROV["url"] and lg["state"] in ("awaiting_browser", "awaiting_code"):
            out["url"] = f"{PROV['urlkind']}://auth.example.invalid/oauth?mock=1"      # 인증 주소는 시작 응답이나 진행 응답에서 나온다
        return 200, out



# ---------------------------------------------------------------- playground (docs/36f 5.1)
# 실제 서비스(wask/playground.py, playground_api.py)와 같은 경로·응답 모양을 준다. 요청 검증은 실제 입구의 정적 메서드(_options, _query_input)를 그대로 부르고
# 오류 문구·질의 ID 모양도 같은 모듈의 상수를 쓴다. 경로 지정(g6)의 409 응답과 capabilities 의 connect·local_data 는 이 파일에서 같은 모양으로 만든다.
# 가짜 실행기가 질문마다 1~3초에 걸쳐 답을 만들고 SSE(query, stage, progress, part, answer)를 낸다.
# 시나리오는 GET /api/__mock/playground?... 로 바꾼다(이 경로는 목업에만 있다):
#   g6=0        options.route·options.model 을 못 받는 서비스처럼 400 bad_query field=options.route (기본은 받는 서비스)
#   fail=<코드>  다음 질문 한 건을 그 오류로 거절한다: paused, busy, queue_full, rate(429), internal, bad_token, 404 와
#               경로 거부 코드 adapter_missing, policy_blocked, notice_required, cli_missing, cli_version_unsupported, auth_required, invalid, setup_required, route_unsupported
#   connect=1   capabilities.connect 를 준다(준비 여부와 경로별 ready·reason)
#   ld=<값>      capabilities.local_data: present(포함됨), absent(없음+사유), toggle(켜고 끄는 스위치), none(필드 없음, 기본)
#   caps=404    capabilities 가 404(playground 가 없는 서비스)   local=0  로컬 DB 도구가 꺼진 상태
#   notool=1    도구를 쓰지 않은 답   err=<코드>  답 대신 그 오류로 끝남   slow=<초>  실행 시간(기본 2.2)   fake=0  가짜 실행기가 아님
#   viol=<이름>  err 로 끝난 질문의 질의 기록에 timing.err_detail=`tool:<이름>` 을 싣는다(예: err=isolation_violation&viol=run_command)
#   prof=0      프로필 저장소가 없는 서비스(사용자 정보 선택 불가, options.profile 은 409 profile_unavailable). 기본은 /api/profiles 의 목업 프로필을 고를 수 있다
import wask.playground as _pg  # noqa: E402
from wask.executors.base import ERR_DETAIL as _ERR_DETAIL, err_detail as _err_detail  # noqa: E402

PGM = {"lock": threading.RLock(), "sessions": {}, "n": {}, "times": [], "g6": True, "fail": "", "caps404": False, "connect": False, "ld": "none",
       "local": True, "notool": False, "err": "", "viol": "", "slow": 2.2, "fake": True, "prof": True, "cancel": set(), "last": {}}
PG_ROUTE_ERRORS = ("adapter_missing", "policy_blocked", "notice_required", "cli_missing", "cli_version_unsupported", "auth_required", "invalid", "setup_required", "route_unsupported")


def pg_reset(q=None):
    q = q or {}
    one = lambda k, d="": (q.get(k) or [d])[0]   # noqa: E731
    with PGM["lock"]:
        PGM.update(g6=one("g6", "1") != "0", fail=one("fail"), caps404=one("caps") == "404", connect=one("connect") == "1", ld=one("ld", "none"),
                   local=one("local", "1") != "0", notool=one("notool") == "1", err=one("err"), viol=one("viol"), slow=float(one("slow", "2.2")), fake=one("fake", "1") != "0",
                   prof=one("prof", "1") != "0")


def _connect_view():
    if not prov_enabled():
        return {"ready": False, "setup": {"needed": True, "reason": "unknown"}, "routes": []}
    v = prov_view()
    routes = []
    for r in v["routes"]:
        ok = r["selectable"] and r["status"]["state"] == "logged_in" and r["gate"]["passed"]
        routes.append({"id": r["id"], "label": r["label"], "ready": bool(ok), "web": _route_web(_croutes.get(r["id"])),
                       "reason": None if ok else (r["gate"]["reason"] if not r["gate"]["passed"] else r["status"]["state"])})
    return {"ready": v["ready"], "setup": dict(v["setup"]), "routes": routes}


def pg_caps(profile=None):
    tool = lambda n, on, why="": {"name": n, "label": {"wowdb": "웹 DB", "wowlocal": "로컬 DB", "wowwiki": "위키", "wowfstate": "내 정보", "wowgame": "게임 조회", "web": "웹 검색"}[n],   # noqa: E731
                                  "active": on, "reason": "" if on else why}
    view = prov_view() if prov_enabled() else None
    sel = view["selection"] if view else {"route": None, "model": None}
    out = {"executor": {"route_id": "fake" if PGM["fake"] else sel["route"], "model": "haiku" if PGM["fake"] else sel["model"], "fake": PGM["fake"]},
           "game": {"connected": False},
           "tools": [tool("wowdb", True), tool("wowlocal", PGM["local"], _pg.LOCAL_ABSENT), tool("wowwiki", True),
                     tool("wowfstate", bool(profile) and PGM["prof"], _pg.PROFILE_PICK if PGM["prof"] else _pg.PROFILE_NONE),
                     tool("wowgame", False, "playground 에서는 게임 API 를 부르지 않습니다"),
                     tool("web", True)],
           "grounding": {"active": PGM["local"], "reason": "" if PGM["local"] else "로컬 DB 가 없어 근거 검증이 꺼져 있습니다"},
           "limits": {"text_max": _pg.TEXT_MAX, "pending_per_session": 1, "pending_total": 4},
           "profile": {"available": PGM["prof"], "reason": None if PGM["prof"] else _pg.PROFILE_NONE}}
    if PGM["connect"]:
        out["connect"] = _connect_view()
    ld = PGM["ld"]
    if ld in ("present", "toggle"):
        out["local_data"] = {"present": True, "reason": "", **({"toggle": True} if ld == "toggle" else {})}
    elif ld == "absent":
        out["local_data"] = {"present": False, "reason": _pg.LOCAL_ABSENT}
    return out


def _pg_route_error(code, route, notice=None):
    """경로 지정 질의의 거부(g6): 409 와 {error, message, route[, notice|reason]}. 문구는 실제 서비스의 한국어 문장과 같은 뜻이다."""
    msg = {"adapter_missing": "이 빌드에는 이 경로의 연결 어댑터가 없습니다.", "policy_blocked": "이 경로는 지금 사용할 수 없습니다.",
           "notice_required": "고른 경로의 안내를 확인하지 않았습니다.", "cli_missing": "CLI 가 설치돼 있지 않습니다.", "cli_version_unsupported": "CLI 버전이 지원 범위 밖입니다.",
           "auth_required": "로그인이 필요합니다.", "route_unsupported": "이 서비스에는 경로 지정을 받는 연결 계층이 없습니다.",
           "setup_required": "연결 설정이 끝나지 않았습니다. 모델 선택에서 경로를 고르고 로그인하세요.", "invalid": "경로 지정 값이 올바르지 않습니다: options.route"}[code]
    if code == "invalid":
        return 400, {"error": code, "message": msg, "field": "options.route"}
    out = {"error": code, "message": msg}
    if code == "setup_required":
        out["reason"] = "logged_out"
    else:
        out["route"] = route
    if code == "notice_required":
        n = notice or {"group": "transfer", "key": "gemini.agy", "version": 1}
        out["notice"] = {"group": n["group"], "key": n["key"], "version": n["version"]}
    return 409, out


def _pg_gate(route, model):
    if not prov_enabled():
        return _pg_route_error("route_unsupported", route)
    view = prov_view()
    row = next((r for r in view["routes"] if r["id"] == route), None)
    if row is None:
        hidden = _croutes.get(route)               # 숨긴 경로(listed=False)를 지정하면 실제 입구처럼 어댑터 없음으로 거절한다
        return _pg_route_error("adapter_missing" if hidden is not None and not hidden.listed else "invalid", route)
    model = _cmodels.canonical(route, model)       # claude.cli 의 예전 별칭(haiku·sonnet·opus)도 단계로 받는다
    if model is not None and not any(m["id"] == model for m in row["models"]):
        return 409, {"error": "invalid", "message": "경로 지정 값이 올바르지 않습니다: options.model", "field": "options.model", "route": route}
    if row["gate"]["reason"] == "adapter_missing":
        return _pg_route_error("adapter_missing", route)
    if row["notice"] and not row["notice"]["acked"]:
        return _pg_route_error("notice_required", route, row["notice"])
    code = {"logged_out": "auth_required", "expired": "auth_required", "not_installed": "cli_missing", "version_unsupported": "cli_version_unsupported"}.get(row["status"]["state"])
    if code:
        return _pg_route_error(code, route)
    return 0, row


def pg_ask(req):
    """(HTTP 상태, 본문, 추가 헤더). 실제 입구의 검증 규칙을 그대로 쓴다."""
    err = PGM["fail"]
    if err:
        PGM["fail"] = ""
        if err == "rate":
            return 429, {"error": "rate_limited", "message": "요청이 너무 잦습니다."}, {"Retry-After": "7"}
        if err == "bad_token":
            return 403, {"error": "bad_token", "message": "요청 토큰이 없거나 맞지 않습니다. 페이지를 새로 고치세요."}, {}
        if err == "404":
            return 404, {"error": "not found"}, {}
        if err in PG_ROUTE_ERRORS:
            code, out = _pg_route_error(err, "claude.cli")
            return code, out, {}
        e = _pg.PlaygroundError(err)
        return e.status, e.as_dict(), {}
    try:
        if not isinstance(req, dict):
            raise _pg.PlaygroundError("bad_query", "body")
        for k in req:
            if k not in _pg.REQ_KEYS:
                raise _pg.PlaygroundError("bad_query", k)
        raw_opts = req.get("options")
        route_req = None
        if isinstance(raw_opts, dict) and "local_data" in raw_opts:
            if PGM["ld"] != "toggle" or not isinstance(raw_opts["local_data"], bool):
                raise _pg.PlaygroundError("bad_query", "options.local_data")
            raw_opts = {k: v for k, v in raw_opts.items() if k != "local_data"}
        if PGM["g6"] and isinstance(raw_opts, dict) and raw_opts.get("route") is not None:
            if not isinstance(raw_opts.get("route"), str) or not isinstance(raw_opts, dict):
                raise _pg.PlaygroundError("bad_query", "options.route")
            route_req = (raw_opts["route"], raw_opts.get("model"))
            ef = raw_opts.get("effort")
            if ef is not None and not isinstance(ef, str):
                raise _pg.PlaygroundError("bad_query", "options.effort")
            if isinstance(ef, str) and not _cmodels.valid_effort(raw_opts["route"], ef) and _croutes.get(raw_opts["route"]) is not None:
                return 409, {"error": "invalid", "message": "경로 지정 값이 올바르지 않습니다: options.effort", "field": "options.effort", "route": raw_opts["route"]}, {}
            raw_opts = {k: v for k, v in raw_opts.items() if k not in ("route", "model", "effort")}
        elif PGM["g6"] and isinstance(raw_opts, dict):
            if raw_opts.get("model") is not None:          # 모델은 경로와 함께만 받는다
                raise _pg.PlaygroundError("bad_query", "options.model")
            if raw_opts.get("effort") is not None:         # 깊이도 경로와 함께만
                raise _pg.PlaygroundError("bad_query", "options.effort")
            raw_opts = {k: v for k, v in raw_opts.items() if k not in ("route", "model", "effort")}
        if not PGM["g6"] and isinstance(raw_opts, dict) and (raw_opts.get("route") is not None or raw_opts.get("model") is not None):
            raise _pg.PlaygroundError("bad_query", "options.route")          # 경로 지정을 모르는 옛 서비스 흉내(`g6=0`)
        opts = _pg.Entrance._options({**req, "options": raw_opts})       # 실제 입구와 같은 검증
        qi, bare = _pg.Entrance._query_input(req)
        pid = opts["profile"]
        if pid is not None and not PGM["prof"]:
            raise _pg.PlaygroundError("profile_unavailable")
        if pid is not None and pid not in PROFILES:
            raise _pg.PlaygroundError("profile_not_found", "options.profile")
    except _pg.PlaygroundError as e:
        return e.status, e.as_dict(), {}
    now = time.time()
    with PGM["lock"]:
        PGM["times"] = [t for t in PGM["times"] if now - t < 60]
        if len(PGM["times"]) >= 6:
            return 429, {"error": "rate_limited", "message": "요청이 너무 잦습니다."}, {"Retry-After": str(int(60 - (now - PGM["times"][0])) + 1)}
        code = req.get("session")
        if code not in (None, "") and not (isinstance(code, str) and _pg.SESSION_RE.match(code)):
            return 400, _pg.PlaygroundError("bad_query", "session").as_dict(), {}
        if not code:
            while True:
                code = _pg.PREFIX + "".join(random.choice(_pg.CODE_ALPHABET) for _ in range(3))
                if code not in PGM["sessions"]:
                    break
        s = PGM["sessions"].setdefault(code, {"turns": 0, "last": None, "t": now, "active": None})
        if s["active"]:
            return 409, _pg.PlaygroundError("busy").as_dict(), {}
        if route_req:
            st, out = _pg_gate(*route_req)
            if st:
                return st, out, {}
        PGM["times"].append(now)
        PGM["n"][code] = PGM["n"].get(code, 0) + 1
        qid = f"{code}-{PGM['n'][code]:03d}"
        s["active"], s["last"], s["t"] = qid, qid, now
        PGM["last"] = {"qid": qid, "options": dict(req.get("options") or {}), "keys": sorted(req), "has_ctx": "ctx" in req}
    rec = pg_new_record(qid, qi, req.get("text") or "")
    if pid is not None:
        rec["profile"] = _pg.profile_mark(pid)
    threading.Thread(target=pg_run, args=(qid, qi, route_req, (req.get("options") or {}).get("local_data")), daemon=True).start()
    return 202, {"qid": qid, "session": code, "status": "queued", "queue": {"pending": 0, "running": 1}, "ctx_label": None if bare else _pg.CTX_LABEL_HEAD,
                 "tools": pg_caps(pid)["tools"], "profile": None if pid is None else _pg.profile_mark(pid)}, {}


def pg_new_record(qid, qi, text):
    n = int(qid.rsplit("-", 1)[1])
    r = {"qid": qid, "n": n, "intent": qi["intent"], "status": "queued", "cached": False, "conf": "", "t_recv": time.time(), "t_done": None, "ms": None,
         "cost_usd": None, "lines": [], "headline": "", "zone": "", "level": qi["level"], "class": qi["class"], "has_text": bool(text),
         "err": "", "question": text, "context": "", "race": qi["race"], "faction": qi["faction"],
         "report": None, "sources": [], "tools": {}, "stages": [{"name": "queued", "t": 0.0}], "slots": None, "entities": {}, "answers": [], "steps": [], "facts": [],
         "progress_log": [], "progress": None, "ttff_ms": None, "demoted": False, "tiers_pending": [], "ttfa_ms": None, "key_hash": f"{random.getrandbits(40):010x}",
         "calls": [], "marks": {}, "timing": {}}
    with MOCK.lock:
        MOCK.records[qid] = r
        MOCK.order.append(qid)
    MOCK.emit("query", MOCK.summary(r))
    return r


def pg_run(qid, qi, route_req, local_data=None):
    r = MOCK.records[qid]
    slow = PGM["slow"]
    time.sleep(0.8)
    with PGM["lock"]:
        cancelled = qid in PGM["cancel"]
    if cancelled:        # 시작 전 취소: 실행하지 않는다
        r.update(status="error", err="giveup", t_done=time.time())
        MOCK.emit("query", MOCK.summary(r))
        _pg_done(qid)
        return
    t0 = r["t_recv"]
    off = lambda: round(time.time() - t0, 2)   # noqa: E731
    r["status"] = "running"
    r["stages"].append({"name": "research", "t": off()})
    r["marks"]["exec"] = off()
    MOCK.emit("query", MOCK.summary(r))
    MOCK.emit("stage", {"qid": qid, "stage": "research", "tools": {}, "t": time.time()})
    tools = {}
    calls = [("mcp__wowdb__search", 0.5, True, 1840), ("mcp__wowwiki__find", 0.4, True, 920), ("WebSearch", 0.6, False, 0)]
    if local_data is not False and PGM["local"]:
        calls.insert(0, ("mcp__wowlocal__lookup", 0.3, True, 640))
    if PGM["notool"]:
        calls = []
    for i, (name, dur, ok, size) in enumerate(calls):
        cid = f"toolu_{i}"
        c = {"id": cid, "name": name, "tier": "deep", "t0": off(), "t1": None, "ok": None}
        r["calls"].append(c)
        time.sleep(dur * slow / 2.2)
        c.update(t1=off(), ok=ok, bytes=size)
        key = name.split("__")[1] if name.startswith("mcp__") else name
        tools[key] = tools.get(key, 0) + 1
        r["tools"] = dict(tools)
        MOCK.emit("stage", {"qid": qid, "stage": "research", "tools": dict(tools), "t": time.time()})
        MOCK.emit("progress", {"qid": qid, "stage": "research", "label": f"{TOOL_MOCK.get(key, key)} 조회", "n": i + 1, "ms": int((time.time() - t0) * 1000),
                               "facts": [{"text": f"{TOOL_MOCK.get(key, key)}에서 자료 확인", "kind": "fact", "src": key}][:1], "steps": [], "stall": None, "stage_limits": []})
    r["marks"]["first"] = off()
    ok = not PGM["err"]
    route_text = f" 경로 {route_req[0]}" if route_req else ""
    local_text = "로컬 데이터를 뺐습니다." if local_data is False else "로컬 데이터를 포함했습니다."
    if ok:    # 빠른 답이 먼저 오고, 자세한 답이 이어서 온다(part -> answer)
        MOCK.emit("part", {"qid": qid, "n": 1, "tier": "fast", "ms": int(off() * 1000), "conf": "low", "cost_usd": 0.0, "final": False, "tiers_pending": ["deep"], "t": time.time(),
                           "lines": ["(가짜 실행기) 빠른 답: 먼저 확인된 내용입니다."], "nlines": 1})
    r["stages"].append({"name": "compose", "t": off()})
    r["marks"]["compose"] = off()
    MOCK.emit("stage", {"qid": qid, "stage": "compose", "tools": dict(tools), "t": time.time()})
    time.sleep(0.6 * slow / 2.2)
    el = time.time() - t0
    lines = ["(가짜 실행기) 이 답은 화면 개발용 샘플입니다." + route_text, f"{local_text} 질문 글만 받아 답을 만들었습니다.",
             "퀘스트 {q:7777} 를 먼저 진행하세요(토큰 표시 확인용)."] if ok else []
    r.update(status="done" if ok else "error", t_done=time.time(), ms=int(el * 1000), conf="low" if (PGM["notool"] or not ok) else "mid", lines=lines, err=PGM["err"],
             headline="가짜 한 줄 요약 {q:7777}" if ok else "", cost_usd=0.0, entities={"q:7777": REFS["entities"]["q:7777"]} if ok else {})
    r["stages"].append({"name": r["status"], "t": off()})
    r["timing"] = {"init_ms": 300, "ttft_ms": 900, "result_ms": r["ms"]}
    if not ok and PGM["viol"] and _err_detail("tool", PGM["viol"]):     # 어댑터가 실패 결과에만 싣는 오류 상세(위반한 도구 이름)
        r["timing"][_ERR_DETAIL] = _err_detail("tool", PGM["viol"])
    if PGM["notool"]:
        r["demoted"] = True
    MOCK.emit("answer", dict(r))
    MOCK.emit("query", MOCK.summary(r))
    _pg_done(qid)


TOOL_MOCK = {"wowdb": "웹 DB", "wowwiki": "위키", "WebSearch": "웹 검색", "wowlocal": "로컬 DB"}


def _pg_done(qid):
    code = qid.rsplit("-", 1)[0]
    with PGM["lock"]:
        s = PGM["sessions"].get(code)
        if s and s["active"] == qid:
            s["active"] = None
            s["turns"] += 1


def pg_cancel(body):
    if not isinstance(body, dict) or set(body) != {"qid"}:
        return 400, _pg.PlaygroundError("bad_query", "body").as_dict()
    qid = body["qid"]
    if not isinstance(qid, str) or not _pg.QID_RE.match(qid):
        return 400, _pg.PlaygroundError("bad_query", "qid").as_dict()
    r = MOCK.records.get(qid)
    if r is None:
        return 200, {"qid": qid, "result": "unknown"}
    if r["status"] in ("done", "error"):
        return 200, {"qid": qid, "result": "finished"}
    with PGM["lock"]:
        PGM["cancel"].add(qid)
    return 200, {"qid": qid, "result": "skipped" if r["status"] == "queued" else "suppressed"}




class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _send(self, code, body: bytes, ctype, extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        if "Cache-Control" not in (extra or {}):
            self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _static_file(self, path, ctype, long_cache):
        """실서버(dashboard_server._static)와 같은 캐시 규칙: 화면 코드는 ETag 재검증, 에셋·글꼴은 1시간."""
        data = path.read_bytes()
        etag = '"%x-%x"' % (path.stat().st_mtime_ns, len(data))
        cc = "max-age=3600" if long_cache else "no-cache"
        if self.headers.get("If-None-Match") == etag:
            self.send_response(304)
            self.send_header("ETag", etag)
            self.send_header("Cache-Control", cc)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self._send(200, data, ctype, extra={"Cache-Control": cc, "ETag": etag})

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def do_POST(self):
        if self.path in ("/api/playground/ask", "/api/playground/cancel"):
            if PGM["caps404"]:
                return self._json({"error": "not found"}, 404)
            if self.headers.get("X-Wowf-Token") != MOCK_TOKEN:
                return self._json({"error": "bad_token", "message": "요청 토큰이 없거나 맞지 않습니다. 페이지를 새로 고치세요."}, 403)
            cap = 4096 if self.path.endswith("/ask") else 256
            n = int(self.headers.get("Content-Length") or 0)
            if n > cap:
                return self._json({"error": "too_large", "message": "본문이 너무 큽니다."}, 413)
            try:
                body = json.loads(self.rfile.read(n).decode("utf-8") or "{}")
            except ValueError:
                body = None
            if self.path.endswith("/ask"):
                code, out, extra = pg_ask(body)
                data = json.dumps(out, ensure_ascii=False).encode()
                return self._send(code, data, "application/json; charset=utf-8", extra=extra)
            code, out = pg_cancel(body)
            return self._json(out, code)
        if prov_enabled() and self.path.startswith("/api/providers/"):
            if self.headers.get("X-Wowf-Token") != MOCK_TOKEN:
                return self._json({"error": "bad_token", "message": "요청 토큰이 없거나 맞지 않습니다. 페이지를 새로 고치세요."}, 403)
            n = int(self.headers.get("Content-Length") or 0)
            try:
                body = json.loads(self.rfile.read(min(n, 2048)).decode("utf-8") or "{}")
            except ValueError:
                body = {}
            code, out = prov_post(self.path, body if isinstance(body, dict) else {})
            return self._json(out, code)
        self._send(405, b"method not allowed", "text/plain")

    do_PATCH = do_POST

    def _persona_write(self):
        """페르소나 설정 화면 개발용: 실제 검수 모듈(persona.py)을 메모리 저장소로 쓴다."""
        if self.path != "/api/persona":
            return self._send(405, b"method not allowed", "text/plain")
        if self.headers.get("X-Wowf-Token") != MOCK_TOKEN:      # 실서버와 같은 흐름: GET /api/csrf 로 받은 토큰을 헤더에 싣는다
            return self._json({"error": "bad_token", "message": "요청 토큰이 없거나 맞지 않습니다. 페이지를 새로 고치세요."}, 403)
        if self.command == "DELETE":
            PERSONA_STORE.clear()
            return self._json(PERSONA_STORE.view())
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(min(n, 1024)).decode("utf-8") or "{}")
        v = PERSONA_STORE.set(body.get("name"), body.get("style"))
        if not v.ok:
            return self._json({"error": "persona_rejected", **v.reject_view()}, 400)
        return self._json(PERSONA_STORE.view())

    do_PUT = do_DELETE = _persona_write

    def do_GET(self):
        host = self.headers.get("Host", "")
        port = self.server.server_address[1]
        if host not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            return self._send(421, b"misdirected", "text/plain")
        u = urlparse(self.path)
        p = u.path
        if p == "/":
            return self._static_file(HERE / "index.html", "text/html; charset=utf-8", False)
        if p.startswith("/static/"):
            name = p[len("/static/"):]
            if name in STATIC:
                return self._static_file(HERE / name, STATIC[name], False)
            if name in CSS_FILES:
                return self._static_file(CSS / name, "text/css; charset=utf-8", False)
            if re.fullmatch(r"assets/[A-Za-z0-9_-]+\.svg", name) and (CSS / name).is_file():
                return self._static_file(CSS / name, "image/svg+xml", True)
            if re.fullmatch(r"assets/fonts/[A-Za-z0-9_.-]+\.woff2", name) and (CSS / name).is_file():
                return self._static_file(CSS / name, "font/woff2", True)
            return self._send(404, b"not found", "text/plain")
        if p == "/api/icon" and "p" not in parse_qs(u.query):
            # fileID 아이콘(실서버: iconstore → wago /api/casc → PNG). ?f=fileID, ?i=itemID, ?s=spellID 중 하나
            q = parse_qs(u.query)
            keys = [k for k in ("f", "i", "s") if k in q]
            v = (q.get(keys[0]) or [""])[0] if len(keys) == 1 and len(q) == 1 else ""
            if not re.match(r"^[1-9][0-9]{0,7}$", v) or int(v) > 10_000_000:
                return self._send(400, b"bad icon query", "text/plain")
            n = int(v)
            # --icon-fail: f=9999998 와 i/s>=5000 을 404 로(화면은 한 번 재시도 뒤 자리표시 글자)
            if ICON_FAIL and ((keys[0] == "f" and n == 9999998) or (keys[0] != "f" and n >= 5000)):
                return self._send(404, b"not found", "text/plain")   # fileID 실패 → 화면은 자리표시
            ICON_F_LOG.append(self.path)
            time.sleep(0.3)
            return self._send(200, fake_icon(n if keys[0] == "f" else n * 7 + 1), "image/png",
                              extra={"Cache-Control": "max-age=31536000, immutable"})
        if p == "/api/icon":
            ip = (parse_qs(u.query).get("p") or [""])[0]
            m = ICON_PATH_RE.match(ip)
            if not m or (ICON_FAIL and m.group(2) == "deadbeef"):   # --icon-fail: 404 → 화면이 아이콘을 숨기는지 확인
                return self._send(404, b"not found", "text/plain")
            time.sleep(0.3)  # 로딩 중 자리 유지 확인용 지연
            return self._send(200, fake_icon(int(m.group(1))), "image/webp")
        if p == "/api/threads":
            return self._json([thread_summary(t) for t in sorted(THREADS.values(), key=lambda x: -x["updated"])])
        if p.startswith("/api/thread/"):
            parts = p[len("/api/thread/"):].split("/")
            tid = parts[0]
            if not TID_RE.match(tid) or len(parts) > 2 or (len(parts) == 2 and parts[1] != "prompt-preview"):
                return self._json({"error": "bad request"}, 400)
            t = THREADS.get(tid)
            if not t:
                return self._json({"error": "not found"}, 404)
            if len(parts) == 2:
                return self._json(prompt_preview(t))
            return self._json({**thread_summary(t), **t})   # 상세의 turns 는 목록(요약의 turns 는 개수)
        if p == "/api/csrf":
            return self._json({"schema": 1, "token": MOCK_TOKEN})
        if p == "/api/__mock/playground":      # 목업 전용: 시나리오 바꾸기(위 설명)
            pg_reset(parse_qs(u.query))
            return self._json({"ok": True})
        if p.startswith("/api/playground/"):
            if PGM["caps404"]:
                return self._json({"error": "not found"}, 404)
            if p == "/api/playground/capabilities" and not u.query:
                return self._json(pg_caps())
            return self._json({"error": "not found"}, 404)
        if p == "/api/__mock/providers":       # 목업 전용: 시나리오 바꾸기(위 설명)
            q = parse_qs(u.query)
            prov_reset((q.get("s") or ["first"])[0], q)
            return self._json({"ok": True, "scenario": PROV["scenario"]})
        if p == "/api/__mock/usage":           # 목업 전용: 사용량 시나리오 바꾸기(위 설명)
            USAGE["scenario"] = (parse_qs(u.query).get("s") or ["ok"])[0]
            return self._json({"ok": True, "scenario": USAGE["scenario"]})
        if p == "/api/usage":
            return self._json({"error": "not found"}, 404) if USAGE["scenario"] == "404" else self._json(usage_view())
        if p == "/api/providers":
            return self._json(prov_view()) if prov_enabled() else self._json({"error": "not found"}, 404)
        if p == FETCH_BASE and prov_enabled():
            return self._json(fetch_info())
        m = re.fullmatch(re.escape(FETCH_BASE) + r"/([0-9a-f]{16})", p)
        if m and prov_enabled():
            code, out = fetch_get(m[1])
            return self._json(out, code)
        m = re.fullmatch(r"/api/providers/([a-z]+\.[a-z]+)/login/([A-Za-z0-9_-]{8,64})", p)
        if m and prov_enabled():
            code, out = prov_login_state(m[1], m[2])
            return self._json(out, code)
        if p == "/api/persona":
            return self._json(PERSONA_STORE.view())
        if p == "/api/profiles":
            return self._json([{"pid": x["pid"], "pid4": x["pid"][:4], "updated": x["updated"], "cats": len(x["cats"])}
                               for x in sorted(PROFILES.values(), key=lambda x: -x["updated"])])
        if p.startswith("/api/profile/"):
            parts = p[len("/api/profile/"):].split("/")
            pid = parts[0]
            if not PID_RE.match(pid) or len(parts) > 2:
                return self._json({"error": "bad pid"}, 400)
            prof = PROFILES.get(pid)
            if not prof:
                return self._json({"error": "not found"}, 404)
            if len(parts) == 1:
                return self._json(profile_summary(prof))
            cat = parts[1]
            if not CAT_RE.match(cat) or cat not in prof["cats"]:
                return self._json({"error": "not found"}, 404)
            limit = max(1, min(200, int((parse_qs(u.query).get("limit") or ["50"])[0])))
            c = prof["cats"][cat]
            return self._json({"cat": cat, "n": c["n"], "t": c["t"], "data": c["data"][:limit]})
        if p == "/api/state":
            return self._json(MOCK.state())
        if p == "/api/queries":
            limit = int((parse_qs(u.query).get("limit") or ["50"])[0])
            with MOCK.lock:
                rows = [MOCK.summary(MOCK.records[q]) for q in reversed(MOCK.order)][:limit]
            return self._json(rows)
        if p.startswith("/api/query/") and p.endswith("/report"):   # 질의 ID 리포트(합성 레코드로 같은 모양)
            import sys
            sys.path.insert(0, str(HERE.parent))
            import wask.report as report
            r = MOCK.records.get(p[len("/api/query/"):-len("/report")])
            if not r:
                return self._json({"error": "not found"}, 404)
            rep = report.build_report(dict(r), [], [{"t": r.get("t_recv"), "level": "info",
                                                      "msg": f"질의 수신 {r['qid']} (합성)"}], port=port)
            if (parse_qs(u.query).get("format") or ["json"])[0] == "md":
                return self._send(200, report.render_md(rep).encode("utf-8"), "text/plain; charset=utf-8")
            return self._json(rep)
        if p.startswith("/api/query/"):
            r = MOCK.records.get(p[len("/api/query/"):])
            return self._json(dict(r)) if r else self._json({"error": "not found"}, 404)
        if p == "/api/stream":
            return self._stream()
        return self._send(404, b"not found", "text/plain")

    def _stream(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(b"retry: 3000\n\n")
        q: queue.Queue = queue.Queue(maxsize=200)
        with MOCK.lock:
            snap = [MOCK.summary(MOCK.records[x]) for x in MOCK.order[-30:]]
            MOCK.clients.append(q)
        try:
            for s in snap:
                self.wfile.write(f"event: query\ndata: {json.dumps(s, ensure_ascii=False)}\n\n".encode())
            self.wfile.write(f"event: state\ndata: {json.dumps(MOCK.state(), ensure_ascii=False)}\n\n".encode())
            self.wfile.flush()
            last = time.time()
            while True:
                try:
                    chunk = q.get(timeout=1)
                    self.wfile.write(chunk)
                    self.wfile.flush()
                except queue.Empty:
                    if time.time() - last > 15:
                        self.wfile.write(b": keepalive\n\n")
                        self.wfile.flush()
                        last = time.time()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass
        finally:
            with MOCK.lock:
                if q in MOCK.clients:
                    MOCK.clients.remove(q)
            self.close_connection = True


def main():
    ap = argparse.ArgumentParser(description="wowf_ask 대시보드 가짜 서버")
    ap.add_argument("--port", type=int, default=8799)
    ap.add_argument("--interval", type=float, default=6.0, help="새 질의 간격(초)")
    ap.add_argument("--icon-fail", action="store_true", help="deadbeef 아이콘을 404로 (숨김 동작 확인용)")
    ap.add_argument("--faction", choices=("Alliance", "Horde"), default="", help="가짜 질문 상세의 faction 값(진영 색 자동 확인용)")
    ap.add_argument("--race", default="", help="가짜 질문 상세의 race 토큰(예: Orc, NightElf)")
    ap.add_argument("--providers", default="ready", help="모델 선택 시나리오(ready, first, oauth, allok, 404). 실행 중에는 /api/__mock/providers?s= 로 바꾼다")
    ap.add_argument("--variant", choices=("prod", "dev"), default="prod", help="서비스 변형(dev 면 화면 이름 옆에 (dev) 가 붙는다)")
    ap.add_argument("--no-retention", action="store_true", help="보관 정리 꺼짐 상태를 흉내 낸다")
    a = ap.parse_args()
    if a.no_retention:
        RETENTION["enabled"] = False
    global ICON_FAIL, FACTION_OVERRIDE, RACE_OVERRIDE, VARIANT
    VARIANT = a.variant
    ICON_FAIL = a.icon_fail
    FACTION_OVERRIDE = a.faction
    RACE_OVERRIDE = a.race
    prov_reset(a.providers)
    MOCK.seed()
    threading.Thread(target=MOCK.simulate, args=(a.interval,), daemon=True).start()
    threading.Thread(target=MOCK.ticker, daemon=True).start()
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    srv.daemon_threads = True
    print(f"dev_mock: http://127.0.0.1:{a.port}/  (Ctrl+C로 종료)", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
