/* wowf_ask 대시보드 화면 (docs/12-dashboard-contract.md 4절).
 * 바닐라 JS. 모델·웹에서 온 문자열은 모두 textContent/텍스트 노드로만 넣는다.
 * HTML 문자열 삽입 API, 문자열 코드 실행, 인라인 스타일 속성은 쓰지 않는다(CSP: script-src 'self'; style-src 'self').
 */
'use strict';

(() => {
  // ------------------------------------------------------------------ 진영/종족 색 (가장 먼저 실행)
  // 이 스크립트는 blocking="render" 라서 첫 그림 전에 속성이 정해진다(번쩍임 없음).
  // <html data-faction="alliance|horde" data-race="orc|…"> 두 속성은 서로 독립이다.
  //   data-faction: 항상 달린다. CSS 는 'horde' 만 정의한다(faction-horde.css). 'alliance' 와 속성 없음은 wow.css 그대로.
  //   data-race: 종족을 알 때만 달린다(자동일 때). 종족별 CSS 는 아직 없고, 더하려면 data-race 선택자로 얹는다.
  // 값 우선순위(자동): 유저 캐릭터의 종족 -> 진영 -> 얼라이언스. 수동 선택(얼라이언스, 호드)이면 종족은 쓰지 않는다.
  // localStorage 에는 선택값과, 자동용으로 마지막에 본 진영·종족 토큰(캐릭터명 아님)만 둔다. 접근은 모두 try/catch.
  // @pure-start color  (test_dashboard.py 가 이 구간을 node 로 실행해 검사한다. DOM 을 쓰지 않는다. localStorage 는 lsGet/lsSet/lsDel 만 거친다)
  const COLOR_CHOICES = [['auto', '자동'], ['horde', '호드'], ['alliance', '얼라이언스']];   // 화면의 테마 선택 순서
  const COLOR_KEY = 'wowf-faction';             // 선택값 auto|alliance|horde
  const FACTION_SEEN_KEY = 'wowf-faction-seen'; // alliance|horde
  const RACE_SEEN_KEY = 'wowf-race-seen';       // raceFile 토큰을 소문자로(orc, nightelf, scourge …)
  const FACTION_ICON = { alliance: '/static/wask-icon.svg', horde: '/static/wask-icon-horde.svg' };
  const FACTION_NAME = { alliance: '얼라이언스', horde: '호드' };
  // 게임 종족 토큰(UnitRace 의 둘째 값, 질문 상세의 race) -> 진영
  const RACE_FACTION = {
    human: 'alliance', dwarf: 'alliance', nightelf: 'alliance', gnome: 'alliance',
    orc: 'horde', scourge: 'horde', undead: 'horde', tauren: 'horde', troll: 'horde',   // undead 는 scourge 의 별칭(localdb/local_mcp 와 같음)
  };
  function lsGet(k) { try { return localStorage.getItem(k); } catch (_) { return null; } }
  function lsSet(k, v) { try { localStorage.setItem(k, v); } catch (_) { /* 저장 못 해도 이번 창에는 적용 */ } }
  function lsDel(k) { try { localStorage.removeItem(k); } catch (_) { /* 무시 */ } }
  function colorChoice() { const v = lsGet(COLOR_KEY); return COLOR_CHOICES.some(([k]) => k === v) ? v : 'auto'; }
  // 종족 판별 지점(한 곳). 질문 상세 d 에서 알려진 종족 토큰(소문자)을 돌려주고, 모르면 null.
  // 자료 위치: /api/query/<qid> 와 SSE answer 의 race(애드온이 보낸 raceFile 토큰), 같은 곳의 faction.
  // /api/state, /api/queries 요약에는 없다. 종족 판별을 바꾸거나 넓히려면 이 함수만 고친다.
  function resolveRaceTheme(d) {
    const r = d && typeof d.race === 'string' ? d.race.toLowerCase() : '';
    return Object.prototype.hasOwnProperty.call(RACE_FACTION, r) ? r : null;
  }
  function resolveColor(choice) {
    if (choice === 'alliance' || choice === 'horde') return { faction: choice, race: null };
    const raw = lsGet(RACE_SEEN_KEY);
    const race = Object.prototype.hasOwnProperty.call(RACE_FACTION, raw) ? raw : null;
    const seen = lsGet(FACTION_SEEN_KEY);
    const faction = race ? RACE_FACTION[race] : seen === 'horde' ? 'horde' : 'alliance';
    return { faction, race };
  }
  // 테마 선택 항목(표시용). 고른 항목은 checked, `자동` 항목의 글자는 자동이 실제로 고를 진영을 붙인다("자동 (호드)").
  // 자동이 고를 진영은 지금 적용된 진영(수동 선택 포함)이 아니라 항상 resolveColor('auto') 의 값이다.
  function colorItems(choice) {
    const autoFaction = resolveColor('auto').faction;
    return COLOR_CHOICES.map(([key, label]) => ({ key, text: key === 'auto' ? `${label} (${FACTION_NAME[autoFaction]})` : label, checked: key === choice }));
  }
  // @pure-end color

  // ------------------------------------------------------------------ 개발 모드(UI 스위치)와 하단 줄
  // 브라우저별 스위치(localStorage `wask.devmode`, 기본 꺼짐). 켜짐일 때만 모델 단계·추론 깊이를 고르는 컨트롤이 보인다(모델 선택 화면, playground).
  // 꺼짐이면 경로 선택·로그인은 그대로이고 지금 적용되는 모델·깊이가 읽기 전용 문구로만 보인다. 서비스 API 는 바뀌지 않는다: 이 스위치는 화면 한정이며 보안 경계가 아니다.
  // @pure-start devmode  (test_dashboard.py 가 이 구간을 node 로 실행해 검사한다. DOM 을 쓰지 않는다. localStorage 는 lsGet/lsSet 만 거친다)
  const DEV_KEY = 'wask.devmode';              // '1' 이면 켜짐, 그 밖은 꺼짐
  const CONTACT_EMAIL = 'whyj.park@gmail.com';  // 하단 줄의 문의 메일(한 곳)
  function devOn() { return lsGet(DEV_KEY) === '1'; }
  function devSwitchLabel(on) { return `개발 모드: ${on ? '켜짐' : '꺼짐'}`; }
  function footerModel(state, on) {
    const v = state && typeof state.version === 'string' && state.version !== '' ? state.version : null;
    return {
      version: v ? `버전 ${v}` : '버전 확인 중',
      mail: CONTACT_EMAIL, mailHref: `mailto:${CONTACT_EMAIL}`,
      dev: on, devLabel: devSwitchLabel(on),
      devTitle: on ? '모델 단계와 추론 깊이를 고르는 컨트롤이 보입니다. 눌러서 끕니다.' : '눌러서 켜면 모델 단계와 추론 깊이를 고를 수 있습니다.',
    };
  }
  // @pure-end devmode
  // 게임 애드온 연결 표시(상단 배지와 '슬롯과 세션' 블록이 같은 모델을 쓴다). 서비스가 주는 `/api/state` 의 addon(연결 상태)과 game(최근 120초 신호)만 읽는다.
  // 애드온은 이벤트가 있을 때만 신호를 보내므로 신호가 한동안 없다는 것만으로 끊김이라 하지 않는다: 세션(HELLO 또는 합류)을 알고 있으면 '세션 있음' 으로 보인다.
  // @pure-start addonlink  (test_dashboard.py 가 이 구간을 node 로 실행해 검사한다. DOM 을 쓰지 않는다)
  function linkAgo(sec) {
    if (typeof sec !== 'number' || !isFinite(sec) || sec < 0) return '-';
    if (sec < 60) return `${Math.floor(sec)}초 전`;
    if (sec < 3600) return `${Math.floor(sec / 60)}분 전`;
    return `${Math.floor(sec / 3600)}시간 전`;
  }
  function addonLinkModel(state) {
    const a = state && state.addon && typeof state.addon === 'object' ? state.addon : null;
    const live = !!(state && state.game && state.game.connected);
    if (!a) {   // addon 요약이 없는 옛 서비스: 최근 신호만으로 판정한다
      return { cls: live ? 'on' : 'warn', label: live ? '게임 연결됨' : '게임 응답 없음', rows: [], hint: live ? '최근 120초 안에 게임에서 신호(프레임)를 받았습니다' : '최근 120초 동안 게임에서 온 신호(프레임)가 없습니다' };
    }
    const pair = typeof a.pair === 'string' && a.pair !== '' ? a.pair : 'WowAsk';
    const kind = /-dev$/.test(pair) ? 'dev' : '정식';   // 서비스가 알려 주는 짝 애드온 이름(WowAsk-dev 면 dev 변형)
    const foreign = a.foreign && typeof a.foreign === 'object' ? Object.keys(a.foreign) : [];
    const wrong = foreign.length ? `${foreign.join(', ')} 애드온의 신호가 보입니다. 이 서비스는 ${kind} 변형이라 짝은 ${pair} 입니다(짝이 아닌 애드온은 이 서비스와 연결되지 않습니다).` : '';
    const rows = [];
    let cls; let label; let hint;
    if (a.state === 'linked') {
      cls = live ? 'on' : '';
      label = live ? '게임 연결됨' : `게임 세션 있음 · 마지막 신호 ${linkAgo(a.last_frame_age_s)}`;
      hint = live ? '최근 120초 안에 게임에서 신호(프레임)를 받았습니다' : '게임이 신호를 보내는 것은 이벤트가 있을 때뿐입니다. 세션은 알고 있고, 최근 120초 동안 새 신호가 없었습니다';
      rows.push(['애드온 연결', live ? '연결됨' : '세션 있음(최근 신호 없음)']);
    } else {
      cls = 'warn';
      label = '게임 신호 없음';
      hint = '이 서비스가 시작한 뒤로 게임(애드온)에서 온 세션 신호가 없습니다. 게임에서 캐릭터로 로그인하면 연결됩니다.' + (wrong ? ` ${wrong}` : '');
      rows.push(['애드온 연결', '아직 신호 없음']);
    }
    rows.push(['짝 애드온', `${pair}${a.version ? ` ${a.version}` : ''}`]);
    if (a.state === 'linked') {
      const how = a.via === 'late_join' ? '서비스가 게임보다 늦게 켜져 중간에 합류' : '게임이 시작 신호(HELLO)를 보냄';
      rows.push(['세션 시작', `${linkAgo(a.since_s)} (${how})`]);
    }
    if (typeof a.last_frame_age_s === 'number') rows.push(['마지막 신호', linkAgo(a.last_frame_age_s)]);
    if (wrong) rows.push(['주의', wrong]);
    return { cls, label, rows, hint };
  }
  // @pure-end addonlink
  // 서비스 변형 표시: dev 변형(`/api/state` 의 variant 가 'dev', 서비스 WowAskService-dev)에서만 이름 옆에 (dev) 가 붙는다. 정식은 아무것도 붙지 않는다.
  // 변형은 서비스가 주는 값 그대로 쓴다(이 화면이 정하지 않는다). 상태를 받기 전에는 정식 모양이다.
  // @pure-start brand  (test_dashboard.py 가 이 구간을 node 로 실행해 검사한다. DOM 을 쓰지 않는다)
  const BRAND = '와스크';
  const DEV_TAG = '(dev)';
  function isDevVariant(state) { return !!state && state.variant === 'dev'; }
  function brandName(state) { return isDevVariant(state) ? `${BRAND} ${DEV_TAG}` : BRAND; }
  // 브라우저 탭 제목: 전체 화면 '와스크 대시보드 (와우 애스크 · Wow Ask)', 패널 하나만 보는 창 '<패널 이름> - 와스크'
  function pageTitle(view, panelTitle, state) {
    const name = brandName(state);
    return view ? `${panelTitle} - ${name}` : `${name} 대시보드 (와우 애스크 · Wow Ask)`;
  }
  // @pure-end brand
  const devListeners = new Set();
  function devNotify() { for (const fn of [...devListeners]) { try { fn(devOn()); } catch (_) { /* 한 구독자의 오류가 나머지를 막지 않는다 */ } } }
  const DEV = Object.freeze({
    isOn: devOn,
    set(on) { lsSet(DEV_KEY, on ? '1' : '0'); renderFooter(); devNotify(); },
    toggle() { DEV.set(!devOn()); },
    subscribe(fn) { devListeners.add(fn); return () => devListeners.delete(fn); },
  });
  function applyColor(choice) {
    const { faction, race } = resolveColor(choice);
    const root = document.documentElement;
    root.setAttribute('data-faction', faction);
    if (race) root.setAttribute('data-race', race); else root.removeAttribute('data-race');
    const fav = document.querySelector('link[rel="icon"]');
    if (fav && fav.getAttribute('href') !== FACTION_ICON[faction]) fav.setAttribute('href', FACTION_ICON[faction]);
    const logo = document.querySelector('.brand-logo');
    if (logo && logo.getAttribute('src') !== FACTION_ICON[faction]) logo.setAttribute('src', FACTION_ICON[faction]);
    renderColorControl(choice);
  }
  // 테마 선택(자동 | 호드 | 얼라이언스) 표시. 고른 항목은 aria-checked, 글자는 colorItems 가 정한다.
  function renderColorControl(choice) {
    const group = document.getElementById('faction');
    if (!group) return;
    const items = new Map(colorItems(choice).map((it) => [it.key, it]));
    group.querySelectorAll('.seg-btn').forEach((b) => {
      const key = b.getAttribute('data-choice');
      const it = items.get(key);
      if (!it) return;
      b.setAttribute('aria-checked', it.checked ? 'true' : 'false');
      b.tabIndex = it.checked ? 0 : -1;
      b.textContent = it.text;   // 접근 가능한 이름은 보이는 글자 그대로(aria-label 을 따로 두지 않는다)
      b.title = key === 'auto' ? '자동: 가장 최근 질문의 캐릭터 종족을 따르고, 없으면 진영, 그것도 없으면 얼라이언스 색입니다.' : `${it.text} 색으로 고정`;
    });
  }
  // 자동 판별 값을 갱신한다. 모르는 값은 무시한다. 부르는 곳은 두 군데뿐이다: SSE answer(onAnswer)와 시작할 때 가장 최근 끝난 질문 조회.
  // 사용자가 연 오래된 질문 상세(ensureDetail)나 이력 프리패치에서는 부르지 않는다(응답 순서에 따라 색이 뒤바뀌므로). 시험이 이를 고정한다.
  function noteColor(d) {
    if (!d || typeof d !== 'object') return;
    const race = resolveRaceTheme(d);
    const faction = race ? RACE_FACTION[race] : d.faction === 'Horde' ? 'horde' : d.faction === 'Alliance' ? 'alliance' : null;
    if (!race && !faction) return;
    if (lsGet(FACTION_SEEN_KEY) === faction && (race ? lsGet(RACE_SEEN_KEY) === race : lsGet(RACE_SEEN_KEY) === null)) return;
    lsSet(FACTION_SEEN_KEY, faction);
    if (race) lsSet(RACE_SEEN_KEY, race); else lsDel(RACE_SEEN_KEY);
    if (colorChoice() === 'auto') applyColor('auto');
  }
  applyColor(colorChoice());

  // ------------------------------------------------------------------ 상수/사전
  const VIEWS = [
    ['', '대시보드'], ['report', '질문 상세'], ['console', '콘솔'], ['queries', '질문 이력'], ['stats', '통계'], ['memory', '메모리'], ['persona', '페르소나'], ['providers', '모델 선택'], ['playground', 'playground'],
  ];
  const PANEL_TITLE = { report: '질문 상세', console: '콘솔', queries: '질문 이력', stats: '통계', memory: '플레이어 메모리', persona: '페르소나 설정', providers: '모델 선택', playground: 'playground' };
  const INTENT = { hunt: '사냥터', growth: '성장', ask: '자유 질문' };
  const INTENT_TITLE = { hunt: '추천 사냥터', growth: '다음 성장', ask: '질문 답변' };
  const CONF = {
    high: { label: '신뢰 높음', icon: '●' },
    mid: { label: '신뢰 보통', icon: '◐' },
    low: { label: '신뢰 낮음', icon: '○' },
  };
  const STATUS = {
    queued: { label: '접수', icon: '…' },
    running: { label: '진행 중', icon: '↻' },
    part: { label: '빠른 답 전달', icon: '◑' },
    done: { label: '완료', icon: '✓' },
    error: { label: '오류', icon: '✕' },
  };
  const CLASS = {
    WARRIOR: '전사', PALADIN: '성기사', HUNTER: '사냥꾼', ROGUE: '도적', PRIEST: '사제',
    SHAMAN: '주술사', MAGE: '마법사', WARLOCK: '흑마법사', DRUID: '드루이드', DEATHKNIGHT: '죽음의 기사',
  };
  const STEPS = [['queued', '접수'], ['research', '조사 중'], ['compose', '답변 작성 중'], ['done', '완료']];
  // 정확히 일치를 먼저 보고, 없으면 부분 일치(예: error_max_budget_usd → budget). 모르는 코드는 원문 코드를 그대로 보인다.
  const ERRORS = [
    // 연결 계층 오류 분류(docs/36e 2.3). 'login_timeout' 이 아래 'timeout' 에 먼저 걸리지 않도록 이 묶음을 맨 앞에 둔다
    ['auth_required', '로그인이 필요합니다. 모델 선택 화면에서 다시 로그인하세요.'],
    ['rate_limited', '사용 한도에 도달했습니다. 한도가 풀린 뒤 다시 질문하거나 모델 선택에서 다른 경로를 고르세요.'],
    ['overloaded', '제공자 서버가 혼잡해 답하지 못했습니다. 잠시 뒤 다시 질문하세요.'],
    ['entitlement_missing', '이 계정으로는 고른 모델을 쓸 수 없습니다. 모델 선택 화면에서 모델이나 경로를 바꾸세요.'],
    ['policy_blocked', '고른 경로를 지금 쓸 수 없습니다. 모델 선택 화면에서 경로를 확인하세요.'],
    ['cli_version_unsupported', '설치된 CLI 버전이 지원 범위 밖입니다. 모델 선택 화면에서 상태를 확인하세요.'],
    ['cli_missing', '고른 경로의 CLI 를 찾지 못했습니다. 모델 선택 화면에서 설치 안내를 확인하세요.'],
    ['cli_unsupported_install', '이 설치 방식(.cmd·.bat 래퍼)은 질의에 쓸 수 없습니다. claude.exe 로 설치된 Claude Code 가 필요합니다. 모델 선택 화면에서 안내를 확인하세요.'],
    ['cmdline_too_long', '질문이 너무 길어 CLI 명령줄 한도를 넘었습니다. 질문을 줄여 다시 시도하세요.'],
    ['adapter_missing', '이 빌드에는 고른 경로의 연결 어댑터가 없습니다. 모델 선택 화면에서 다른 경로를 고르세요.'],
    ['model_unresolved', '고른 모델 단계에 맞는 모델을 아직 찾지 못했습니다. 연결 확인으로 모델 목록을 다시 받으세요.'],
    ['unsupported_capability', '고른 경로의 실행기가 아직 이 기능을 지원하지 않습니다.'],
    ['isolation_violation', '허용하지 않은 도구 사용이 감지되어 결과를 버렸습니다.'],
    ['transient_network', '네트워크 연결에 실패했습니다. 잠시 후 다시 질문하세요.'],
    ['login_timeout', '로그인 시간이 지나 중단됐습니다. 모델 선택 화면에서 다시 시도하세요.'],
    ['login_cancelled', '로그인을 취소했습니다.'],
    ['login_state_mismatch', '로그인 응답이 이 요청과 맞지 않아 버렸습니다. 다시 시도하세요.'],
    ['giveup', '취소됨: 조사를 시작하기 전에 취소된 질문입니다.'],
    ['deep_timeout', '자세한 답이 제한 시간 안에 끝나지 않았습니다. 빠른 답만 전달됐습니다.'],
    ['deep_fail', '자세한 답을 만들지 못했습니다. 빠른 답만 전달됐습니다.'],
    ['killed', '진행 중이던 조사가 중단됐습니다.'],
    ['slots', '게임이 답을 받을 수 있는 시간(슬롯)이 모두 지나 답을 전달하지 못했습니다.'],
    ['claude CLI not found', 'claude CLI를 찾지 못했습니다. 이 PC에 Claude Code가 설치돼 있고 PATH에 있는지 확인하세요.'],
    ['daily_budget', '오늘 쓸 수 있는 예산을 다 썼습니다. 내일 다시 질문하거나 일일 예산 설정을 늘리세요.'],
    ['budget', '요청당 예산 상한에 걸려 조사가 중단됐습니다. 질문을 좁히거나 예산 상한을 늘리세요.'],
    ['timeout', '조사가 제한 시간 안에 끝나지 않았습니다. 잠시 후 다시 질문하세요.'],
    ['stall', '단계가 응답하지 않아 중단했습니다(멈춤 감지). 수집된 자료가 없어 답을 만들지 못했습니다.'],
    ['bad_query', '질문 형식이 올바르지 않아 처리하지 않았습니다. 애드온 버전을 확인하세요.'],
  ];
  const LEVEL = { info: '정보', warn: '주의', error: '오류' };
  // 도구 이름: 화면에는 한국어 이름, 원래 키는 title(툴팁)에만 둔다
  const TOOL = {
    wowlocal: '로컬 DB', wowdb: '웹 DB', wowwiki: '위키', wowfstate: '내 정보', wowgame: '게임 조회',
    WebSearch: '웹 검색', WebFetch: '웹 문서 읽기',
  };
  const TOOL_RE = /\b(wowlocal|wowdb|wowwiki|wowfstate|wowgame|WebSearch|WebFetch)\b/g;
  const toolLabel = (t) => {
    const k = str(t).replace(/^mcp__([a-z]+)__.*$/, '$1');
    return TOOL[k] || str(t) || '-';
  };
  const toolText = (t) => str(t).replace(TOOL_RE, (m) => TOOL[m]);
  // 메모리 카테고리: 내부 키 -> 한국어 이름과 한 줄 설명. 새 키가 오면 `자료 종류(키)` 로 보인다.
  const CAT_NAME = {
    quests: '진행 중 퀘스트', quest_pois: '퀘스트 위치', quests_done: '완료한 퀘스트', taxi: '비행 경로', skills: '기술 숙련',
    spells: '알고 있는 기술', talents: '특성', equipment: '장비', stats: '능력치', reputation: '평판', group: '파티', buffs: '버프',
    bags: '가방', money: '소지금', currency: '화폐', recipes: '제작법', instances: '귀속 던전',
    mounts: '탈것', pets: '애완동물', achievements: '업적', explored: '탐험', bind: '귀환석 위치',
  };
  const CAT_DESC = {
    quests: '퀘스트 로그에 있는 퀘스트의 제목, 레벨, 지역, 목표입니다.',
    quest_pois: '진행 중인 퀘스트의 다음 목표가 지도 어디에 있는지 게임이 알려 준 좌표입니다.',
    quests_done: '완료한 퀘스트 번호 목록입니다.',
    taxi: '열어 둔 비행 경로 지점입니다.',
    skills: '전문 기술과 무기 숙련의 단계와 최대치입니다.',
    spells: '배운 기술 목록입니다.',
    talents: '특성 노드별로 찍은 단계입니다.',
    equipment: '착용 중인 장비와 마법부여, 보석입니다.',
    stats: '힘, 민첩, 체력 같은 능력치 수치입니다.',
    reputation: '진영별 평판 단계 이름(게임 표기)과 수치입니다.',
    group: '현재 파티 구성 정보입니다.',
    buffs: '적용 중인 버프 목록입니다.',
    bags: '가방에 든 아이템과 개수입니다.',
    money: '가진 돈입니다(코퍼 단위).',
    currency: '보유 중인 화폐와 수량입니다.',
    recipes: '배운 제작법 목록입니다.',
    instances: '귀속된 던전과 난이도, 초기화까지 남은 시간입니다.',
    mounts: '가진 탈것 목록입니다.',
    pets: '애완동물 수집 현황(전체 수와 보유 수)입니다.',
    achievements: '업적 점수입니다.',
    explored: '지도별로 탐험한 지역 수입니다.',
    bind: '귀환석이 묶여 있는 지역 이름입니다.',
  };
  // 퀘스트 위치 기록의 출처 코드(src)
  const POI_SRC = { wp: '게임이 알려 준 다음 목표', wpm: '상위 지도 기준 목표', poi: '지도의 퀘스트 표시' };
  const PG_QID_RE = /^PL0[2-9ACDEFGHJKMNPQRTWXY]{3}-\d{3,}$/;   // playground 입구가 내는 질의 ID(애드온 알파벳에 없는 0 으로 시작)
  const pgBadge = (qid) => (PG_QID_RE.test(str(qid)) ? chip('playground', 'pg-badge', 'playground 화면에서 보낸 질문입니다(게임 정보 없이 질문 글만 보냄).') : null);
  const intentName = (x) => INTENT[x] || (x ? `질문 유형 미상(${x})` : '');
  const MAX_LOG = 1000;

  // ------------------------------------------------------------------ 상태
  const params = new URLSearchParams(location.search);
  const rawView = params.get('view') || '';
  const VIEW = PANEL_TITLE[rawView] ? rawView : '';
  const S = {
    queries: new Map(),   // qid -> 요약(2.1)
    details: new Map(),   // qid -> 상세(2.2) 또는 {missing:true}
    live: new Map(),      // qid -> {stage, tools, t}
    inflight: new Set(),
    state: null,
    offset: 0,            // 서버시각 - 로컬시각 (초)
    selected: params.get('qid') || null,
    follow: !params.get('qid'),
    snapshotDone: false,
    connected: false,
    connecting: true,     // 첫 연결 시도 중에는 '끊김'(빨강)이 아니라 '연결 중'(중립)으로 보인다
    ctxOpen: new Set(),
    qOpen: new Set(),     // 긴 질문 원문을 펼친 qid(다시 그려도 유지)
    detailFail: new Map(), // 상세 요청이 실패한 qid -> 시각(ms). 질문 블록이 '불러오지 못함'을 보이고, 잠시 뒤 다시 시도
    consolePaused: false,
  };
  const panels = {};      // name -> {body, head, ...}
  const tickers = [];     // {el, t0} 진행 중 경과 시간 표시
  const dirty = new Set();
  let rafPending = false;

  // ------------------------------------------------------------------ DOM 도우미
  function h(tag, attrs, ...kids) {
    const el = document.createElement(tag);
    if (attrs) {
      for (const [k, v] of Object.entries(attrs)) {
        if (v === null || v === undefined || v === false) continue;
        if (k === 'text') el.textContent = String(v);
        else if (k === 'on') for (const [ev, fn] of Object.entries(v)) el.addEventListener(ev, fn);
        else el.setAttribute(k, v === true ? '' : String(v));
      }
    }
    append(el, kids);
    return el;
  }
  function append(el, kids) {
    for (const k of kids.flat(Infinity)) {
      if (k === null || k === undefined || k === false) continue;
      el.appendChild(k instanceof Node ? k : document.createTextNode(String(k)));
    }
    return el;
  }
  const SVGNS = 'http://www.w3.org/2000/svg';
  function svg(tag, attrs, ...kids) {
    const el = document.createElementNS(SVGNS, tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (k === 'text') el.textContent = String(v); else el.setAttribute(k, String(v));
    }
    for (const k of kids) if (k) el.appendChild(k);
    return el;
  }
  function clear(el) { while (el.firstChild) el.removeChild(el.firstChild); }
  const $ = (id) => document.getElementById(id);

  // ------------------------------------------------------------------ 포맷
  const str = (v) => (v === null || v === undefined ? '' : String(v));
  const arr = (v) => (Array.isArray(v) ? v : []);
  const num = (v) => (typeof v === 'number' && isFinite(v) ? v : null);
  const pad = (n) => String(n).padStart(2, '0');
  function fmtClock(sec) {
    const d = new Date(sec * 1000);
    return `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
  }
  function fmtHM(sec) {
    if (num(sec) === null) return '-';
    const d = new Date(sec * 1000);
    return `${pad(d.getHours())}:${pad(d.getMinutes())}`;
  }
  function fmtDur(sec) {
    if (num(sec) === null) return '-';
    if (sec < 60) return `${sec.toFixed(1)}초`;
    return `${Math.floor(sec / 60)}분 ${Math.round(sec % 60)}초`;
  }
  const fmtMs = (ms) => (num(ms) === null ? '-' : fmtDur(ms / 1000));
  function fmtUsd(v) {
    if (num(v) === null) return '-';
    return v < 0.01 && v > 0 ? `$${v.toFixed(4)}` : `$${v.toFixed(3)}`;
  }
  const nowSrv = () => Date.now() / 1000 + S.offset;
  const className = (c) => CLASS[str(c).toUpperCase()] || str(c);
  function errText(err) {
    const e = str(err);
    if (!e) return '처리 중 알 수 없는 오류가 났습니다.';
    for (const [k, msg] of ERRORS) if (e === k) return msg;
    for (const [k, msg] of ERRORS) if (e.includes(k)) return msg;
    return `처리 중 오류가 났습니다(오류 코드: ${e}).`;
  }
  function safeUrl(u) {
    try {
      const url = new URL(str(u));
      if (url.protocol === 'http:' || url.protocol === 'https:') return url;
    } catch (_) { /* 잘못된 URL은 링크로 만들지 않는다 */ }
    return null;
  }

  // ------------------------------------------------------------------ 참조 토큰 ({s|i|q|g:ID}, docs/11 13.6, 16.5)
  // {s|i|q|g:ID} 또는 지도 지점 {m:이름@x,y} (예 {m:엘윈 숲@55.3,16.2})
  const TOKEN_RE = /\{([siqg]):(\d{1,8})\}|\{m:([^{}@\n]{1,60})@(-?\d{1,3}(?:\.\d+)?),\s*(-?\d{1,3}(?:\.\d+)?)\}/g;
  const HAS_TOKEN_RE = /\{[siqg]:\d+\}|\{m:[^{}@\n]{1,60}@/;
  const KIND = { s: '기술', q: '퀘스트', i: '아이템', g: 'NPC' };
  const ICON_PATH_RE = /^\/assets\/forever\/icons\/\d+-[0-9a-f]{6,16}\.webp$/;
  const entityCache = new Map();   // "s:116" -> 엔티티. 이력 표처럼 상세가 없는 곳에서 이름을 찾는 데 쓴다
  function rememberEntities(ents) {
    if (!ents || typeof ents !== 'object') return;
    for (const [k, v] of Object.entries(ents)) if (v && typeof v === 'object') entityCache.set(k, v);
  }
  function lookup(ents, k, id) {
    const key = `${k}:${id}`;
    const e = ents && typeof ents === 'object' ? ents[key] : null;
    return e && typeof e === 'object' ? e : entityCache.get(key) || null;
  }
  // 서버 이름 조회(/api/names): 메모리 화면처럼 질문 상세가 없는 곳에서 ID 를 로컬 DB 이름으로 푼다.
  // 질문 이력이 비어 있어도(서비스 재시작 뒤) 이름이 나온다. 한국어가 없으면 영어 + '(한국어 이름 미확인)'.
  const NameBook = (() => {
    const cache = new Map();     // "q:123" -> {ko, en} | null(DB 에 없음)
    const waiters = new Map();   // "q:123" -> Set(span)
    let timer = null;
    const label = (v) => (v && v.ko ? v.ko : v && v.en ? `${v.en}(한국어 이름 미확인)` : null);
    function fill(key) {
      const text = label(cache.get(key));
      const set = waiters.get(key);
      waiters.delete(key);
      if (set && text) for (const span of set) if (span.isConnected) span.textContent = text;
    }
    async function flush() {
      timer = null;
      const keys = [...waiters.keys()].filter((k) => !cache.has(k));
      if (!keys.length) return;
      const byKind = {};
      for (const key of keys) {
        const [k, id] = key.split(':');
        (byKind[k] = byKind[k] || []).push(id);
      }
      const rounds = Math.max(...Object.values(byKind).map((l) => Math.ceil(l.length / 100)));
      for (let r = 0; r < rounds; r += 1) {
        const parts = [];
        const asked = [];
        for (const [k, ids] of Object.entries(byKind)) {
          const part = ids.slice(r * 100, r * 100 + 100);
          if (part.length) { parts.push(`${k}=${part.join(',')}`); for (const id of part) asked.push(`${k}:${id}`); }
        }
        try {
          const res = await fetch(`/api/names?${parts.join('&')}`, { cache: 'no-store' });
          if (!res.ok) continue;
          const data = await res.json();
          for (const key of asked) {
            const [k, id] = key.split(':');
            cache.set(key, (data && data[k] && data[k][id]) || null);
            fill(key);
          }
        } catch (_) { /* 실패하면 ID 표기를 그대로 둔다 */ }
      }
    }
    return {
      // span 의 글자를 이름으로 바꾼다(처음엔 fallback 그대로)
      bind(span, k, id) {
        const key = `${k}:${id}`;
        if (cache.has(key)) { const t = label(cache.get(key)); if (t) span.textContent = t; return; }
        if (!waiters.has(key)) waiters.set(key, new Set());
        waiters.get(key).add(span);
        if (!timer) timer = setTimeout(flush, 30);
      },
    };
  })();
  function nameSpan(k, id, fallback, cls) {
    const span = h('span', { class: cls || 'rname' }, fallback);
    const n = validId(id);
    if (n !== null) NameBook.bind(span, k, n);
    return span;
  }
  // 이름은 로케일 하나만(docs/11 14.2): ko 가 있으면 ko 만, 없으면 n 만. 병기하지 않는다.
  function entName(e, k, id) {
    const ko = str(e && e.ko).trim();
    const n = str(e && e.n).trim();
    return ko || n || `${KIND[k]} ${id}`;
  }
  function entValues(e, k) {
    const out = [];
    if (!e) return out;
    if (num(e.lv) !== null) out.push(k === 'i' ? `템렙 ${e.lv}` : `Lv ${e.lv}`);
    if (k === 's' && num(e.rk) !== null) out.push(`랭크 ${e.rk}`);
    return out;
  }
  // NPC 종류(nk, docs/11 33절): 아이콘은 종류별 마스크 SVG(css/dashboard.css), 글자는 title 과 참조 목록 값 칩. 모르는 값은 일반 NPC.
  const NPC_KIND = { boss: '보스', flight: '비행 조련사', inn: '여관주인', bank: '은행원', trainer: '교관', vendor: '상인' };
  const NPC_GRADE = { 1: '엘리트', 2: '희귀 엘리트', 3: '보스', 4: '희귀' };
  function npcKind(e) {
    const nk = str(e && e.nk);
    return Object.prototype.hasOwnProperty.call(NPC_KIND, nk) ? nk : '';
  }
  // NPC 값 칩(전부 선택 필드, 없으면 건너뜀). full=false 면 본문 한 줄용: 보스 표지와 레벨만.
  function npcValues(e, full) {
    const out = [];
    if (!e) return out;
    if (npcKind(e) === 'boss') out.push('보스');
    const lv = num(e.lv);
    const lx = num(e.lx);
    if (lv !== null && lv >= 1 && lv <= 100) out.push(lx !== null && lx > lv ? `Lv ${lv}-${lx}` : `Lv ${lv}`);
    if (!full) return out;
    const cl = num(e.cl);
    if (cl !== null && NPC_GRADE[cl] && !(cl === 3 && out.includes('보스'))) out.push(NPC_GRADE[cl]);
    const sub = str(e.sub).trim();
    if (sub) out.push(`<${sub}>`);
    const dg = str(e.dg).trim();
    if (dg) out.push(`${str(e.dk) === 'raid' ? '레이드' : '던전'} ${dg}`);
    return out;
  }
  // 마우스 올림 설명(title): 여러 줄(줄바꿈). NPC 는 종류, 값, 위치(좌표가 던전 입구면 '입구')
  function refTitle(e, k) {
    if (k !== 'g') return KIND[k];
    const loc = entLocation(e);
    const kind = NPC_KIND[npcKind(e)];
    return [kind ? `${KIND.g} (${kind})` : KIND.g, ...npcValues(e, true).filter((v) => v !== '보스'),
      loc ? `${str(e && e.loc) === 'entrance' ? '입구' : '위치'}: ${loc}` : ''].filter(Boolean).join('\n');
  }
  // NPC 위치: `지역 (x, y)`. 지역은 zone_ko 가 있으면 한글만, 없으면 영어 zone 만(병기 금지)
  function entLocation(e, bare) {
    if (!e) return '';
    const zone = str(e.zone_ko).trim() || str(e.zone).trim();
    const x = num(e.x);
    const y = num(e.y);
    const xy = x !== null && y !== null ? `${x.toFixed(1)}, ${y.toFixed(1)}` : '';
    if (bare) return [zone, xy].filter(Boolean).join(' ');   // 게임 말풍선 표기: (지역 x, y)
    if (xy) return [zone, `(${xy})`].filter(Boolean).join(' ');
    return [zone, xy].filter(Boolean).join(' ');
  }
  // wowdb 링크: hp 가 /forever/ 또는 /ko/forever/ 로 시작할 때만, 결과가 azeroth.wiki 를 벗어나지 않을 때만
  const WOWDB_ORIGIN = 'https://azeroth.wiki';
  function wowdbUrl(e) {
    const hp = str(e && e.hp);
    if (!/^\/(ko\/)?forever\//.test(hp)) return null;
    try {
      const u = new URL(WOWDB_ORIGIN + hp);
      return u.origin === WOWDB_ORIGIN ? u.href : null;
    } catch (_) { return null; }
  }
  // 이름: wowdb 경로가 있으면 링크(새 창), 없으면 글자
  function nameNode(e, k, id, cls) {
    const name = entName(e, k, id);
    const url = wowdbUrl(e);
    return url
      ? h('a', { class: `${cls} ref-link`, href: url, target: '_blank', rel: 'noopener noreferrer', title: 'wowdb에서 보기' }, name)
      : h('span', { class: cls }, name);
  }
  // 아이콘 자리: 크기가 고정된 상자. 로딩 중에도 자리를 차지하고, 실패하거나 아이콘이 없으면 종류 글자(기/퀘/템)
  const KIND_CHAR = { s: '기', q: '퀘', i: '템', g: '지' };
  // 아이콘 주소: ip(wowdb 경로)가 있으면 ?p=(종류 무관), 없으면 기술·아이템만 ic(아이콘 fileID) → ?f=,
  // 그것도 없으면 alt(?i=/?s=) 또는 없음. 퀘스트·NPC 는 ip 가 없으면 요청하지 않는다(CSS 기호 유지).
  const FID_MAX = 10000000;
  function validId(v) {
    const n = typeof v === 'string' && /^[1-9]\d{0,7}$/.test(v) ? Number(v) : v;
    return Number.isInteger(n) && n >= 1 && n <= FID_MAX ? n : null;
  }
  function iconSrc(e, k, alt) {
    const ip = str(e && e.ip);
    if (ICON_PATH_RE.test(ip)) return `/api/icon?p=${encodeURIComponent(ip)}`;
    if (k !== 's' && k !== 'i') return null;
    const ic = validId(e && e.ic);
    if (ic !== null) return `/api/icon?f=${ic}`;
    return alt || null;
  }
  // 화면에 보이는 아이콘만, 주소별로 한 번씩, 동시에 2개까지 순서대로 요청한다. 같은 주소를 기다리는 상자는 함께 채운다.
  // 결과는 주소별로 기억해 다시 그릴 때 재요청하지 않는다. ?f=/?i=/?s= 는 서버가 받는 중(대기 시간 초과)일 수 있어
  // 실패하면 8초 뒤 한 번만 다시 시도한다.
  const IconLoader = (() => {
    const state = new Map();     // src -> 'queued' | 'loading' | 'retry' | 'retrying' | 'ok' | 'fail'
    const waiters = new Map();   // src -> Set(box)
    const queue = [];            // src
    let active = 0;
    const MAX_ACTIVE = 2;
    const RETRY_MS = 8000;
    const watched = new Map();   // 관찰 중인 상자 -> 등록 시각
    const io = typeof IntersectionObserver === 'function'
      ? new IntersectionObserver((entries) => {
        for (const en of entries) {
          if (!en.isIntersecting) continue;
          io.unobserve(en.target);
          watched.delete(en.target);
          want(en.target);
        }
      }, { rootMargin: '64px' })
      : null;
    function show(box, src) {
      clear(box);
      box.appendChild(h('img', { src, width: box.dataset.size, height: box.dataset.size, alt: '', decoding: 'async' }));
    }
    function want(box) {
      const src = box.dataset.src;
      const st = state.get(src);
      if (st === 'ok') { show(box, src); return; }
      if (st === 'fail') { box.iconFail(); return; }
      if (!waiters.has(src)) waiters.set(src, new Set());
      waiters.get(src).add(box);
      if (st === undefined) { state.set(src, 'queued'); queue.push(src); pump(); }
    }
    function live(src) {
      const set = waiters.get(src);
      if (set) for (const b of set) if (!b.isConnected) set.delete(b);
      return set ? [...set] : [];
    }
    function pump() {
      while (active < MAX_ACTIVE && queue.length) {
        const src = queue.shift();
        if (!live(src).length) { state.delete(src); waiters.delete(src); continue; }  // 보는 상자가 없으면 버린다
        const second = state.get(src) === 'retry';
        state.set(src, second ? 'retrying' : 'loading');
        active += 1;
        const img = h('img', { alt: '', decoding: 'async' });
        const done = (ok) => {
          active -= 1;
          const boxes = live(src);
          if (ok) {
            state.set(src, 'ok');
            waiters.delete(src);
            for (const b of boxes) show(b, src);
          } else if (!second && !src.startsWith('/api/icon?p=')) {
            state.set(src, 'retry');
            setTimeout(() => { queue.push(src); pump(); }, RETRY_MS);
          } else {
            state.set(src, 'fail');
            waiters.delete(src);
            for (const b of boxes) b.iconFail();
          }
          pump();
        };
        img.addEventListener('load', () => done(true), { once: true });
        img.addEventListener('error', () => done(false), { once: true });
        img.setAttribute('src', src);
      }
    }
    // 다시 그려져 문서에서 빠진 상자는 관찰을 멈춘다(만든 직후 아직 붙지 않은 상자는 2초 동안 둔다)
    function sweep() {
      const now = Date.now();
      for (const [box, t] of watched) {
        if (!box.isConnected && now - t > 2000) { io.unobserve(box); watched.delete(box); }
      }
    }
    return {
      add(box) {
        const src = box.dataset.src;
        const st = state.get(src);
        if (st === 'ok') { show(box, src); return; }    // 이미 받은 아이콘은 브라우저 캐시에서 바로
        if (st === 'fail') { box.iconFail(); return; }
        if (!io) { want(box); return; }
        if (watched.size > 300) sweep();
        watched.set(box, Date.now());
        io.observe(box);
      },
    };
  })();
  function iconBox(e, k, size, alt) {
    const box = h('span', { class: `ic ic-${size} ic-${k}`, 'aria-hidden': 'true' });
    const fallback = () => {
      clear(box);
      if (k === 'g') box.classList.add('ic-npc', `ic-npc-${npcKind(e) || 'npc'}`);   // NPC: 글자 대신 종류 아이콘(마스크 SVG)
      else { box.classList.add('ic-fallback'); box.textContent = KIND_CHAR[k]; }
    };
    const src = iconSrc(e, k, alt);
    if (!src) { fallback(); return box; }
    box.dataset.src = src;
    box.dataset.size = String(size);
    box.iconFail = fallback;
    IconLoader.add(box);
    return box;
  }
  // 대시보드 본문용 인라인 참조: [표지][아이콘] 이름 [값칩]
  function refInline(k, id, ents) {
    const e = lookup(ents, k, id);
    return h('span', { class: `ref ref-${k}${k === 'g' && npcKind(e) ? ` ref-nk-${npcKind(e)}` : ''}`, title: refTitle(e, k) },
      h('span', { class: 'ref-kind' }, KIND[k]),
      h('span', { class: 'ref-head' }, iconBox(e, k, 24), nameNode(e, k, id, 'ref-name')),
      (k === 'g' ? npcValues(e, false) : entValues(e, k)).map((v) => h('span', { class: 'ref-val' }, v)));
  }
  // 제목·핵심 한 줄용: 아이콘 + 이름만 (값은 참조 목록과 title)
  function refCompact(k, id, ents) {
    const e = lookup(ents, k, id);
    const tip = k === 'g' ? refTitle(e, k) : [KIND[k], ...entValues(e, k)].join(', ');
    return h('span', { class: `ref ref-compact ref-${k}${k === 'g' && npcKind(e) ? ` ref-nk-${npcKind(e)}` : ''}`, title: tip },
      h('span', { class: 'ref-head' }, iconBox(e, k, 22), nameNode(e, k, id, 'ref-name')));
  }
  // 인게임 상자용: 게임 말풍선처럼 [아이콘16] 색 이름 (Lv N)
  function refGame(k, id, ents) {
    const e = lookup(ents, k, id);
    const vals = k === 'g' ? [] : entValues(e, k);       // NPC 위치는 본문에 쓰지 않는다: 툴팁(title)으로
    return h('span', { class: `gref gref-${k}${k === 'g' && npcKind(e) ? ` gref-nk-${npcKind(e)}` : ''}`, title: refTitle(e, k) },
      h('span', { class: 'ref-head' }, iconBox(e, k, 16), h('span', { class: 'gref-name' }, entName(e, k, id))),
      vals.length ? h('span', { class: 'gref-val' }, ` (${vals.join(', ')})`) : null);
  }
  // 지도 지점 m: entities 의 `m:<키>` 항목(키는 토큰 안쪽 `이름@x,y`)이 있으면 그 이름(ko 우선, 한 언어만)과 좌표,
  // 없으면 토큰에 적힌 이름과 좌표를 그대로 쓴다.
  function mapPoint(name, x, y, ents) {
    const key = `m:${name}@${x},${y}`;
    let e = (ents && typeof ents === 'object' && ents[key]) || entityCache.get(key) || null;
    if (!e && ents && typeof ents === 'object') {
      e = Object.values(ents).find((v) => v && v.k === 'm' && (str(v.ko) === name || str(v.n) === name)
        && Math.abs((num(v.x) ?? NaN) - Number(x)) < 0.05 && Math.abs((num(v.y) ?? NaN) - Number(y)) < 0.05) || null;
    }
    const label = str(e && e.ko).trim() || str(e && e.n).trim() || name.trim();
    const px = num(e && e.x) ?? Number(x);
    const py = num(e && e.y) ?? Number(y);
    return { label, xy: `${px.toFixed(1)}, ${py.toFixed(1)}`, map: num(e && e.map) };
  }
  let curZone = '';      // 지금 보는 질문의 현재 지역 이름(rec.zone)
  const zoneKey = (t) => str(t).replace(/\s+/g, '').toLowerCase();
  function mapBadge(name, x, y, ents, game) {
    const mp = mapPoint(name, x, y, ents);
    const here = !!curZone && zoneKey(mp.label) === zoneKey(curZone);
    // 좌표는 본문에 쓰지 않는다: 이름만 보이고 마우스를 올리면 툴팁(좌표, 지도), 게임에서는 클릭하면 지도에 표시된다.
    return h('span', { class: game ? 'mpt mpt-game' : 'mpt', role: here ? 'img' : null, 'aria-label': here ? `위치 ${mp.label}` : null,
      title: `${mp.label} (${mp.xy})${mp.map !== null ? ` · 지도 ${mp.map}` : ''} · 게임에서 클릭하면 지도에 표시됩니다` },
      h('span', { class: 'mpt-pin', 'aria-hidden': 'true' }),
      // 위치는 핀 아이콘 하나로 보인다(사용자 결정 2026-12-03). 현재 지역과 다른 곳이면 지역 이름을 글자로 함께 보인다.
      here ? null : h('span', { class: 'mpt-name' }, mp.label));
  }
  // 문자열 → 노드 배열. 토큰은 노드로, 나머지는 텍스트 노드로만 만든다.
  function rich(text, ents, mk) {
    const s = str(text);
    const out = [];
    let last = 0;
    TOKEN_RE.lastIndex = 0;
    let m;
    while ((m = TOKEN_RE.exec(s)) !== null) {
      if (m.index > last) out.push(document.createTextNode(s.slice(last, m.index)));
      out.push(m[3] !== undefined ? mapBadge(m[3], m[4], m[5], ents, mk === refGame) : (mk || refInline)(m[1], m[2], ents));
      last = m.index + m[0].length;
    }
    if (last < s.length) out.push(document.createTextNode(s.slice(last)));
    return out;
  }
  // 노드를 못 쓰는 곳(표 셀 요약, title 등)용: 토큰을 이름으로
  function plain(text, ents) {
    return str(text).replace(TOKEN_RE, (_, k, id, mn, mx, my) => {
      if (mn !== undefined) { return mapPoint(mn, mx, my, ents).label; }
      return entName(lookup(ents, k, id), k, id);
    });
  }

  // ------------------------------------------------------------------ 칩
  function chip(text, cls, title) { return h('span', { class: `chip ${cls || ''}`.trim(), title }, text); }

  // 질의 ID 칩: 눌러서 복사. 디버깅을 부탁할 때 이 ID 하나만 알려 주면 된다(python -m wask.report <ID>)
  function copyText(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      return navigator.clipboard.writeText(text).then(() => true, () => copyFallback(text));
    }
    return Promise.resolve(copyFallback(text));
  }
  function copyFallback(text) {
    const ta = h('textarea', { class: 'copy-buf', readonly: true, 'aria-hidden': 'true' });
    ta.value = text;
    document.body.appendChild(ta);
    ta.select();
    let ok = false;
    try { ok = document.execCommand('copy'); } catch (_) { ok = false; }
    ta.remove();
    return ok;
  }
  // <qid-pure> DOM 없이 도는 순수 계산(시험이 이 구간만 잘라 node 로 돌린다)
  // 질의 ID(계약 28절) `<스레드 코드 6~7자>-<일련번호>` 를 나눈다. 이 모양이 아니면 null.
  const MSG_ID_RE = /^([A-Z0-9]{6,7})-(\d{3,9})$/;
  function qidParts(qid) {
    const m = MSG_ID_RE.exec(String(qid || ''));
    return m ? { code: m[1], seq: `-${m[2]}` } : null;
  }
  // 같은 질의 ID 가 새 접수(다른 t_recv)로 다시 왔는지(계약 28.4: 끝난 질의와 같은 ID 를 서비스가 새 질의로 받은 경우)
  function isNewRun(prev, q) {
    return !!(prev && q && prev.t_recv != null && q.t_recv != null && prev.t_recv !== q.t_recv);
  }
  // 한 질의 ID 의 화면 상태를 비운다. maps: qid 를 키로 쓰는 Map 들, sets: `${qid}#n`·`${qid}@n`·`${qid}~…` 키를 담는 Set 들
  function clearQidState(qid, maps, sets) {
    for (const m of maps) m.delete(qid);
    for (const set of sets) {
      for (const k of [...set]) if (k.startsWith(`${qid}#`) || k.startsWith(`${qid}@`) || k.startsWith(`${qid}~`)) set.delete(k);
    }
  }
  // </qid-pure>
  // 같은 대화의 질의는 코드가 같다: 코드는 기본 색, 일련번호는 보조 색으로 나눠 보인다
  function idLabel(b, qid) {
    const p = qidParts(qid);
    b.textContent = '';
    if (!p) { b.textContent = `ID ${qid}`; return; }
    b.append('ID ', h('span', { class: 'qid-code' }, p.code), h('span', { class: 'qid-seq' }, p.seq));
  }
  function idChip(qid, small) {
    if (!qid) return null;
    const b = h('button', {
      type: 'button', class: `qid-chip${small ? ' qid-chip-sm' : ''}`,
      title: '눌러서 질의 ID 를 복사합니다. 디버깅을 부탁할 때 이 ID 를 알려 주세요.',
      'aria-label': `질의 ID ${qid} 복사`,
    });
    idLabel(b, qid);
    b.addEventListener('click', (e) => {
      e.stopPropagation();
      copyText(qid).then((ok) => {
        b.textContent = ok ? '복사됨' : qid;
        b.classList.toggle('copied', ok);
        setTimeout(() => { idLabel(b, qid); b.classList.remove('copied'); }, 1200);
      });
    });
    b.addEventListener('keydown', (e) => e.stopPropagation());   // 표 행의 Enter(상세 열기)와 겹치지 않게
    return b;
  }
  function confChip(conf) {
    const c = CONF[conf];
    return c ? chip(`${c.icon} ${c.label}`, `conf conf-${conf}`) : null;
  }
  // part 인데 빠른 답이 없으면 진행 갱신일 뿐이므로 '진행 중'으로 보인다
  function statusChip(status, qid) {
    if (status === 'part' && qid && !answersOf(qid).some((a) => a.tier === 'fast')) status = 'running';
    const s = STATUS[status] || { label: status ? `상태 미상(${str(status)})` : '?', icon: '' };
    return chip(`${s.icon} ${s.label}`, `st st-${status}`);
  }
  function toolChips(tools) {
    const entries = Object.entries(tools || {}).filter(([, n]) => num(n) !== null && n > 0);
    return entries.map(([name, n]) => chip(`${toolLabel(name)} ×${n}`, 'tool', name));
  }

  // ------------------------------------------------------------------ 저장소 갱신
  function latestQid() {
    let best = null;
    for (const q of S.queries.values()) {
      if (!best || (q.t_recv || 0) > (best.t_recv || 0)) best = q;
    }
    return best ? best.qid : null;
  }
  function currentQid() { return S.follow ? latestQid() : S.selected; }

  // ------------------------------------------------------------------ 1Q-N답 (docs/11 20절)
  // 답 타임라인: qid -> Map(n -> {n, tier, ms, lines?, nlines?, cost_usd, conf}). 요약, 상세, part 이벤트를 n 으로 합친다.
  const TIER = { fast: '빠른 답', deep: '자세한 답' };
  const ANSWERS = new Map();
  const loggedParts = new Set();
  function mergeAnswers(qid, list) {
    if (!qid || !Array.isArray(list)) return;
    let m = ANSWERS.get(qid);
    if (!m) { m = new Map(); ANSWERS.set(qid, m); }
    for (const a of list) {
      const n = num(a && a.n);
      if (n === null) continue;
      const old = m.get(n) || {};
      const next = Object.assign({}, old, a);
      if (!Array.isArray(a.lines) && Array.isArray(old.lines)) next.lines = old.lines;   // 본문 있는 쪽을 유지
      m.set(n, next);
    }
  }
  function answersOf(qid) {
    const m = ANSWERS.get(qid);
    return m ? [...m.values()].sort((a, b) => a.n - b.n) : [];
  }
  function answerSec(a) { return num(a && a.ms) !== null ? a.ms / 1000 : null; }
  function logParts(qid) {
    for (const a of answersOf(qid)) {
      const key = `${qid}#${a.n}`;
      if (loggedParts.has(key)) continue;
      loggedParts.add(key);
      if (!S.snapshotDone) continue;   // 연결 직후 스냅샷은 지난 일이라 콘솔에 쓰지 않는다
      flowLine(qid, 'info', `${TIER[a.tier] || str(a.tier) || '답'} 도착 (${fmtDur(answerSec(a))})`);
    }
  }
  // ------------------------------------------------------------------ 진행 단계와 확인된 사실 (docs/11 22절)
  // qid -> {log: [{stage,label,n,ms}], facts: [{text,kind,src}], steps: [...], cur: {stage,label,n,ms}|null, ttff: ms|null}
  const PROG = new Map();
  const loggedSteps = new Set();
  const STAGE = { plan: '분석', lookup: '조회', state: '내 정보', web: '웹', game: '게임', wiki: '위키', think: '추론', compose: '작성' };
  const FACT_SRC = { local: '로컬 DB', wago: 'wago', wiki: '위키', game: '게임', wowdb: 'wowdb', web: '웹', state: '내 정보' };
  function progOf(qid) {
    let pr = PROG.get(qid);
    if (!pr) { pr = { log: [], facts: [], steps: [], cur: null, ttff: null }; PROG.set(qid, pr); }
    return pr;
  }
  function mergeProgress(qid, src) {
    if (!qid || !src || typeof src !== 'object') return;
    const pr = progOf(qid);
    const addStep = (x) => {
      const n = num(x && x.n);
      if (n === null || pr.log.some((y) => y.n === n)) return;
      pr.log.push({ stage: str(x.stage), label: str(x.label), n, ms: num(x.ms) });
      pr.log.sort((a, b) => a.n - b.n);
    };
    for (const x of arr(src.progress_log)) addStep(x);
    if (src.progress && typeof src.progress === 'object') { addStep(src.progress); pr.cur = src.progress; }
    if (src.stage !== undefined && src.label !== undefined) { addStep(src); pr.cur = src; }
    if (Array.isArray(src.steps)) pr.steps = src.steps.map(str);
    // 단계별 소요/한도. 키는 stage_limits 또는 stages 중 label 이 있는 항목({name,t} 모양의 stages 와 구분)
    const lim = arr(src.stage_limits).length ? src.stage_limits : arr(src.stages).filter((x) => x && x.label !== undefined);
    if (lim.length) pr.limits = lim;
    // progress 이벤트의 stall 은 라벨(`wowdb 응답 대기 18초`), 요약의 stall 은 도구 이름
    if (src.stage !== undefined) pr.stallLabel = src.stall ? str(src.stall) : null;
    else if (src.stall !== undefined) pr.stallTool = src.stall ? str(src.stall) : null;
    pr.stall = pr.stallLabel || pr.stallTool || null;
    const hb = src.heartbeat && num(src.heartbeat.last_hb_age_s);
    if (hb !== null && hb !== undefined) pr.hbAt = nowSrv() - hb;
    if (Array.isArray(src.facts)) {
      for (const f of src.facts) {
        if (f && str(f.text) && !pr.facts.some((y) => y.text === str(f.text))) pr.facts.push({ text: str(f.text), kind: str(f.kind), src: str(f.src) });
      }
      if (pr.facts.length && pr.ttff === null && num(src.ms) !== null) pr.ttff = src.ms;
    }
    if (num(src.ttff_ms) !== null) pr.ttff = src.ttff_ms;
  }
  function logSteps(qid) {
    for (const x of progOf(qid).log) {
      const key = `${qid}@${x.n}`;
      if (loggedSteps.has(key)) continue;
      loggedSteps.add(key);
      if (S.snapshotDone) flowLine(qid, 'info', `단계: ${x.label}`);
    }
  }
  function onProgress(ev) {
    if (!ev || !ev.qid) return;
    mergeProgress(ev.qid, ev);
    const q = S.queries.get(ev.qid);
    if (q && q.status !== 'done' && q.status !== 'error') {
      S.queries.set(ev.qid, Object.assign({}, q, { status: 'part', progress: { stage: ev.stage, label: ev.label, n: ev.n, ms: ev.ms } }));
    }
    logSteps(ev.qid);
    if (ev.stall) {
      const key = `${ev.qid}~${str(ev.stall).split(' ')[0]}`;
      if (!loggedSteps.has(key)) { loggedSteps.add(key); flowLine(ev.qid, 'warn', `멈춤 후보: ${toolText(ev.stall)}`); }
    }
    mark('queries', 'stats');
    if (ev.qid === currentQid() || S.follow) mark('report');
  }

  function onPart(ev) {
    if (!ev || !ev.qid) return;
    mergeAnswers(ev.qid, [ev]);
    const q = S.queries.get(ev.qid);
    if (q) {
      const upd = Object.assign({}, q, { tiers_pending: Array.isArray(ev.tiers_pending) ? ev.tiers_pending : q.tiers_pending });
      if (!ev.final && q.status !== 'done' && q.status !== 'error') upd.status = 'part';
      if (Array.isArray(ev.lines)) upd.lines = ev.lines;
      if (ev.conf) upd.conf = ev.conf;
      S.queries.set(ev.qid, upd);
    }
    logParts(ev.qid);
    mark('queries', 'stats');
    if (ev.qid === currentQid() || S.follow) mark('report');
  }

  // 한 질의 ID 의 화면 상태(답 타임라인, 진행, 상세, 상세 실패 시각, 실시간 단계, 로그 중복 표시)를 비운다
  function resetQid(qid) {
    clearQidState(qid, [ANSWERS, PROG, S.details, S.detailFail, S.live], [loggedParts, loggedSteps]);
  }
  function onQuery(q) {
    if (!q || !q.qid) return;
    let prev = S.queries.get(q.qid);
    if (isNewRun(prev, q)) { resetQid(q.qid); prev = undefined; }   // 이전 질의의 답·진행이 겹치지 않게
    S.queries.set(q.qid, q);
    mergeAnswers(q.qid, q.answers);
    logParts(q.qid);
    mergeProgress(q.qid, q);
    logSteps(q.qid);
    if (q.status === 'done' || q.status === 'error') progOf(q.qid).cur = null;
    if (S.queries.size > 300) {
      const oldest = [...S.queries.values()].sort((a, b) => (a.t_recv || 0) - (b.t_recv || 0))[0];
      if (oldest && oldest.qid !== currentQid()) { S.queries.delete(oldest.qid); S.details.delete(oldest.qid); }
    }
    flowLog(prev, q);
    const d = S.details.get(q.qid);
    if (d && !d.missing && d.status !== q.status && (q.status === 'done' || q.status === 'error')) {
      S.details.delete(q.qid);
    }
    mark('queries', 'stats');
    if (q.qid === currentQid() || S.follow) mark('report');
  }
  function onStage(ev) {
    if (!ev || !ev.qid) return;
    const prev = S.live.get(ev.qid);
    S.live.set(ev.qid, { stage: ev.stage, tools: ev.tools || {}, t: ev.t });
    if (ev.stage === 'compose' && (!prev || prev.stage !== 'compose')) flowLine(ev.qid, 'info', '답변 작성 중');
    if (ev.stage === 'research' && !prev) flowLine(ev.qid, 'info', '조사 시작');
    if (ev.qid === currentQid()) mark('report');
  }
  function onAnswer(d) {
    if (!d || !d.qid) return;
    S.details.set(d.qid, d);
    noteColor(d);
    colorLive = true;
    rememberEntities(d.entities);
    mergeAnswers(d.qid, d.answers);
    mergeProgress(d.qid, d);
    if (d.status === 'done' || d.status === 'error') progOf(d.qid).cur = null;
    logParts(d.qid);
    mark('queries', 'stats');
    const s = S.queries.get(d.qid);
    if (!s) onQuery(d); else if (d.qid === currentQid()) mark('report');
  }
  function onState(st) {
    if (!st) return;
    S.state = st;
    if (num(st.started_at) !== null && num(st.uptime_s) !== null) {
      S.offset = st.started_at + st.uptime_s - Date.now() / 1000;
    }
    S.snapshotDone = true;
    renderTopbar();
    mark('stats');
  }
  function onLog(l) {
    if (!l) return;
    const lvl = LEVEL[l.level] ? l.level : 'info';
    pushLog({ t: num(l.t) ?? nowSrv(), level: lvl, msg: str(l.msg), src: '서비스' });
  }

  // 질문 상태 변화 → 콘솔 한 줄(접수·단계·완료)
  function flowLog(prev, q) {
    if (!S.snapshotDone && !prev) return;
    if (prev && prev.status === q.status) return;
    const it = intentName(q.intent) || '질문';
    if (q.status === 'queued' || (!prev && q.status === 'running')) {
      flowLine(q.qid, 'info', `접수: ${it}${q.has_text ? ' (질문 포함)' : ''}`);
    } else if (q.status === 'done' && q.limit) {
      flowLine(q.qid, 'warn', q.err === 'overloaded' ? '서버 혼잡(안내로 답함)' : '사용 한도 도달(안내로 답함)');
    } else if (q.status === 'done' && (q.err === 'deep_timeout' || q.err === 'deep_fail')) {
      flowLine(q.qid, 'warn', q.err === 'deep_timeout' ? '자세한 답 시간 초과(빠른 답 유지)' : '자세한 답 실패(빠른 답 유지)');
    } else if (q.status === 'done') {
      const c = CONF[q.conf];
      flowLine(q.qid, q.conf === 'low' ? 'warn' : 'info',
        `완료 ${fmtMs(q.ms)}${q.cached ? ' (저장된 답)' : ''}${c ? `, ${c.label}` : ''}`);
    } else if (q.status === 'error') {
      flowLine(q.qid, 'error', `오류: ${str(q.err) || '알 수 없음'}`);
    }
  }
  function flowLine(qid, level, msg) {
    const q = S.queries.get(qid);
    const tag = q && q.n !== undefined && q.n !== null ? `#${q.n}` : str(qid).slice(-6);
    pushLog({ t: nowSrv(), level, msg: `${tag} ${msg}`, src: '진행' });
  }

  // ------------------------------------------------------------------ 상세 가져오기
  // @pure-start detail  (test_dashboard.py 가 이 구간을 node 로 실행해 검사한다. fetch·시계·타이머는 주입받는다)
  // 질의 상세 가져오기. 실패(500, 연결 끊김, 깨진 JSON)하면 qid 별 실패 시각을 남기고, DETAIL_RETRY_MS 안에는 다시 요청하지 않으며
  // 다시 그리기를 한 번만 예약한다(상세가 이미 있고 답이 늘어 다시 받아야 하는 경우도 같다).
  const DETAIL_RETRY_MS = 5000;
  function makeDetailFetcher(o) {
    const n = (x) => (Array.isArray(x) ? x.length : 0);
    return async function ensureDetail(qid) {
      if (!qid || o.inflight.has(qid)) return;
      const s = o.queries.get(qid);
      const d = o.details.get(qid);
      const moreAnswers = d && !d.missing && s && n(s.answers) > n(d.answers);
      if (d && !moreAnswers && (d.missing || !s || d.status === s.status || (s.status !== 'done' && s.status !== 'error'))) return;
      const failedAt = o.fail.get(qid);
      if (failedAt !== undefined && o.now() - failedAt < DETAIL_RETRY_MS) return;   // 실패 직후 다시 그릴 때마다 재요청하지 않는다
      o.inflight.add(qid);
      let ok = false;
      try {
        const r = await o.fetch(`/api/query/${encodeURIComponent(qid)}`, { cache: 'no-store' });
        if (r.status === 404) { o.details.set(qid, { missing: true }); ok = true; }
        else if (r.ok) {
          const body = await r.json();   // 깨진 JSON 이면 여기서 던져 실패로 남는다
          if (body && typeof body === 'object') { o.details.set(qid, body); o.onBody(qid, body); }
          ok = true;
        }
      } catch (_) { /* 연결 끊김·깨진 JSON: 실패로 기록하고 잠시 뒤 다시 시도 */ }
      finally {
        if (ok) o.fail.delete(qid);
        else {
          o.fail.set(qid, o.now());
          if (!o.timers.has(qid)) {      // 재시도 예약은 qid 마다 하나만
            o.timers.add(qid);
            o.setTimer(() => { o.timers.delete(qid); o.onRetry(qid); }, DETAIL_RETRY_MS + 50);
          }
        }
        o.inflight.delete(qid);
        o.onSettled(qid);
      }
    };
  }
  // @pure-end detail
  const ensureDetail = makeDetailFetcher({
    details: S.details, queries: S.queries, inflight: S.inflight, fail: S.detailFail, timers: new Set(),
    fetch: (u, opt) => fetch(u, opt), now: () => Date.now(), setTimer: (fn, ms) => setTimeout(fn, ms),
    onBody: (qid, body) => {
      // 주소의 ?qid= 를 소문자로 적었으면 서버가 돌려준 질의 ID 로 맞춘다(docs/12 2.4)
      if (typeof body.qid === 'string' && body.qid && body.qid !== qid && S.selected === qid) {
        S.selected = body.qid;
        S.details.set(body.qid, body);
      }
      rememberEntities(body.entities);
      mergeAnswers(qid, body.answers);
      mergeProgress(qid, body);
      if (!S.queries.has(qid)) S.queries.set(qid, body);
      mark('queries', 'memory');
    },
    onSettled: (qid) => { if (qid === currentQid()) mark('report'); },
    onRetry: (qid) => { if (qid === currentQid()) mark('report'); },
  });

  // ------------------------------------------------------------------ 렌더 스케줄
  function mark(...names) {
    for (const n of names) if (panels[n]) dirty.add(n);
    if (!rafPending && dirty.size) {
      rafPending = true;
      requestAnimationFrame(() => {
        rafPending = false;
        const list = [...dirty];
        dirty.clear();
        for (const n of list) RENDER[n]();
      });
    }
  }

  // ------------------------------------------------------------------ 레이아웃
  function openPopup(view) {
    const url = `${location.pathname}?view=${encodeURIComponent(view)}`;
    window.open(url, '_blank', 'popup,width=520,height=720');
  }
  function makePanel(name, extraTools) {
    const title = h('h2', { class: 'panel-title', text: PANEL_TITLE[name] });
    const tools = h('div', { class: 'panel-tools' }, extraTools || []);
    if (!VIEW) {
      tools.appendChild(h('button', {
        type: 'button', class: 'btn btn-ghost', title: `${PANEL_TITLE[name]}을(를) 새 창으로 엽니다`,
        on: { click: () => openPopup(name) },
      }, '새 창으로 열기'));
    }
    const head = h('header', { class: 'panel-head' }, title, tools);
    const body = h('div', { class: 'panel-body', tabindex: name === 'console' ? '0' : null });
    const sec = h('section', { class: `panel panel-${name}`, 'aria-label': PANEL_TITLE[name] }, head, body);
    panels[name] = { sec, head, body, tools };
    return sec;
  }

  function buildNav() {
    const nav = $('views');
    for (const [v, label] of VIEWS) {
      const a = h('a', { href: v ? `?view=${v}` : location.pathname, class: 'view-link' }, label);
      if (v === VIEW) a.setAttribute('aria-current', 'page');
      nav.appendChild(a);
    }
    const cur = nav.querySelector('[aria-current="page"]');   // 탭 줄이 가로 스크롤일 때 활성 탭이 보이게
    if (cur && cur.scrollIntoView) cur.scrollIntoView({ inline: 'nearest', block: 'nearest' });
  }

  function buildLayout() {
    const main = $('main');
    main.classList.add(VIEW ? 'single' : 'grid');
    renderBrand();

    const followBtn = h('button', {
      type: 'button', class: 'btn toggle', 'aria-pressed': String(S.follow),
      title: '새 질문이 들어오면 자동으로 그 질문의 상세를 보여 줍니다. 끄면 지금 보는 질문에 머뭅니다.',
      on: { click: () => setFollow(!S.follow) },
    }, '새 질문 자동 표시');
    const clearBtn = h('button', {
      type: 'button', class: 'btn btn-ghost', on: { click: clearConsole },
    }, '지우기');
    const resumeBtn = h('button', {
      type: 'button', class: 'btn btn-ghost resume', hidden: true, on: { click: () => resumeConsole() },
    }, '맨 아래로 이동');
    const countEl = h('span', { class: 'panel-meta' });

    const want = VIEW ? [VIEW] : ['report', 'queries', 'console', 'stats', 'memory'];
    for (const name of want) {
      const extra = name === 'report' ? [followBtn]
        : name === 'console' ? [resumeBtn, clearBtn]
          : name === 'queries' ? [countEl] : [];
      main.appendChild(makePanel(name, extra));
    }
    if (panels.report) panels.report.follow = followBtn;
    if (panels.queries) panels.queries.count = countEl;
    if (panels.console) {
      panels.console.resume = resumeBtn;
      const list = h('ol', { class: 'log-list' });
      panels.console.list = list;
      panels.console.body.appendChild(list);
      panels.console.body.addEventListener('scroll', onConsoleScroll, { passive: true });
      for (const l of logBuffer) panels.console.list.appendChild(logRow(l));
      if (!logBuffer.length) panels.console.list.appendChild(consoleEmpty());
    }
  }

  function setFollow(on) {
    S.follow = on;
    if (!on && !S.selected) S.selected = latestQid();
    if (panels.report) panels.report.follow.setAttribute('aria-pressed', String(on));
    mark('report', 'queries');
  }
  function selectQid(qid) {
    S.selected = qid;
    S.follow = false;
    if (panels.report) panels.report.follow.setAttribute('aria-pressed', 'false');
    mark('report', 'queries');
  }

  // 여러 창 사이 선택 공유: 이력 창에서 고르면 열린 정리 창이 따라온다
  let chan = null;
  try { chan = new BroadcastChannel('wowf-dashboard'); } catch (_) { chan = null; }
  const pendingAcks = new Map();
  if (chan) {
    chan.onmessage = (e) => {
      const m = e.data || {};
      if (m.type === 'select' && typeof m.qid === 'string' && panels.report) {
        selectQid(m.qid);
        chan.postMessage({ type: 'ack', id: m.id });
      } else if (m.type === 'ack' && pendingAcks.has(m.id)) {
        clearTimeout(pendingAcks.get(m.id));
        pendingAcks.delete(m.id);
      }
    };
  }
  function pickFromHistory(qid) {
    if (panels.report) { selectQid(qid); return; }
    const goSame = () => { location.href = `?view=report&qid=${encodeURIComponent(qid)}`; };
    if (!chan) { goSame(); return; }
    const id = `${Date.now()}-${Math.random()}`;
    pendingAcks.set(id, setTimeout(() => { pendingAcks.delete(id); goSame(); }, 300));
    chan.postMessage({ type: 'select', qid, id });
    S.selected = qid;
    mark('queries');
  }

  // ------------------------------------------------------------------ 상단 바
  function renderTopbar() {
    const st = S.state;
    // 대시보드는 서비스가 내보내는 화면이라 이 화면이 보인다는 것이 서비스와 대시보드의 연결이다. 상단 배지는 애드온(게임)과 서비스의 연결 하나만 보인다.
    const game = $('game');
    if (st && st.game) {
      const lm = addonLinkModel(st);
      game.textContent = lm.label;
      game.className = `badge${lm.cls ? ` badge-${lm.cls}` : ''}`;
      game.title = lm.hint;
    }
    if (st && st.queue) {
      $('running').textContent = `진행 중 ${st.queue.running || 0}건 / 대기 ${st.queue.pending || 0}건`;
    }
    renderSetupBadge();
    renderBrand();
    renderFooter();
  }
  // 헤더 이름 옆 (dev) 와 탭 제목. 상태가 바뀔 때마다 불러도 같은 값이면 DOM 을 건드리지 않는다.
  function renderBrand() {
    const dev = $('brand-dev'); const on = isDevVariant(S.state);
    if (dev && dev.hidden === on) dev.hidden = !on;
    const t = pageTitle(VIEW, VIEW ? PANEL_TITLE[VIEW] : '', S.state);
    if (document.title !== t) document.title = t;
  }
  // 하단 줄: 서비스 버전(/api/state 의 version), 문의 메일, 개발 모드 전환. 틀은 index.html 에 있고 값만 채운다(레이아웃이 움직이지 않는다).
  function renderFooter() {
    const f = footerModel(S.state, devOn());
    const ver = $('foot-ver'); if (ver && ver.textContent !== f.version) ver.textContent = f.version;
    const mail = $('foot-mail');
    if (mail) { if (mail.textContent !== f.mail) mail.textContent = f.mail; if (mail.getAttribute('href') !== f.mailHref) mail.setAttribute('href', f.mailHref); }
    const btn = $('dev-toggle');
    if (btn) {
      btn.textContent = f.devLabel; btn.title = f.devTitle;
      btn.setAttribute('aria-pressed', String(f.dev));
    }
    const flag = $('dev-flag'); if (flag) flag.hidden = !f.dev;
    const foot = $('foot'); if (foot) foot.setAttribute('data-dev', f.dev ? 'on' : 'off');
  }
  function initFooter() {
    const btn = $('dev-toggle');
    if (btn) btn.addEventListener('click', () => DEV.toggle());
    window.addEventListener('storage', (e) => { if (e.key === DEV_KEY || e.key === null) { renderFooter(); devNotify(); } });   // 다른 탭에서 바꾸면 이 탭도 따른다
    renderFooter();
  }
  // 모델 선택 필요 배지(docs/36e 5.2 항 5): 서비스가 /api/state 의 connect 요약으로 준비 안 됨을 알릴 때만 보인다(connect 가 없는 옛 서비스는 안 보임).
  // 상태 줄 맨 앞에 끼워 넣는다(오른쪽 정렬이라 다른 배지의 위치는 변하지 않는다). 모델 선택 보기에서는 숨긴다.
  const SETUP_REASON = {
    no_selection: '사용할 모델 경로를 고르세요.', notice_required: '고른 경로의 안내를 확인하세요.', not_installed: '고른 경로의 CLI 가 설치돼 있지 않습니다.',
    version_unsupported: '고른 경로의 CLI 버전이 지원 범위 밖입니다.', policy_blocked: '고른 경로를 지금 쓸 수 없습니다.',
    logged_out: '고른 경로에 로그인하세요.', expired: '고른 경로의 로그인이 만료됐습니다. 다시 로그인하세요.',
    not_eligible: '고른 경로는 아직 활성 경로로 쓸 수 없습니다.', unavailable: '고른 경로를 이 빌드에서는 쓸 수 없습니다.', adapter_missing: '고른 경로를 이 빌드에서는 쓸 수 없습니다.', model_unresolved: '고른 모델 단계에 맞는 모델을 아직 찾지 못했습니다. 연결 확인으로 모델 목록을 다시 받으세요.',
  };
  function renderSetupBadge() {
    const c = S.state && S.state.connect;
    const need = !!c && c.ready === false && VIEW !== 'providers';
    let el = $('setup-badge');
    if (!need) { if (el) el.hidden = true; return; }
    if (!el) {
      el = h('a', { id: 'setup-badge', class: 'badge badge-warn', href: '?view=providers' }, '모델 선택 필요');
      $('status').insertBefore(el, $('status').firstChild);
    }
    el.hidden = false;
    el.title = `${SETUP_REASON[c.reason] || '모델을 고르고 로그인하세요.'} 누르면 모델 선택 화면을 엽니다.`;
  }
  function tick() {
    $('clock').textContent = `서비스 ${fmtClock(nowSrv())}`;
    for (let i = tickers.length - 1; i >= 0; i--) {
      const tk = tickers[i];
      if (!tk.el.isConnected) { tickers.splice(i, 1); continue; }
      if (tk.fn) tk.fn(); else tk.el.textContent = fmtDur(Math.max(0, nowSrv() - tk.t0));
    }
  }

  // ------------------------------------------------------------------ report 보기
  function merged(qid) {
    const s = S.queries.get(qid) || {};
    const d = S.details.get(qid);
    const rec = Object.assign({}, d && !d.missing ? d : {}, s);
    if (d && !d.missing) {
      for (const k of ['report', 'sources', 'question', 'context', 'stages', 'tools', 'slots', 'entities', 'grounding', 'evidence_index', 'stall_events']) {
        if (d[k] !== undefined) rec[k] = d[k];
      }
    }
    const live = S.live.get(qid);
    if (live && rec.status !== 'done' && rec.status !== 'error') {
      rec.tools = Object.assign({}, rec.tools || {}, live.tools || {});
      rec.liveStage = live.stage;
    }
    return rec;
  }

  function stageOf(rec) {
    if (rec.status === 'done') return 'done';
    if (rec.status === 'error') return 'error';
    const names = arr(rec.stages).map((x) => x && x.name);
    if (rec.liveStage === 'compose' || names.includes('compose')) return 'compose';
    if (rec.liveStage === 'research' || names.includes('research')) return 'research';
    return 'queued';
  }

  function progressBar(rec, big) {
    const cur = stageOf(rec);
    const isErr = cur === 'error';
    const last = STEPS.length - 1;
    const reached = new Set(arr(rec.stages).map((x) => x && x.name));
    reached.add('queued');
    const curIdx = STEPS.findIndex(([n]) => n === cur);
    const stageT = {};
    for (const x of arr(rec.stages)) if (x && num(x.t) !== null) stageT[x.name] = x.t;
    const ol = h('ol', { class: 'steps', 'aria-label': '진행 단계' });
    STEPS.forEach(([name, label], i) => {
      let state;
      let text = label;
      if (isErr) {
        if (i === last) { state = 'fail'; text = '오류'; } else state = reached.has(name) ? 'past' : 'todo';
      } else if (i < curIdx || (i === curIdx && cur === 'done')) state = 'past';
      else state = i === curIdx ? 'now' : 'todo';
      const sym = state === 'past' ? '✓' : state === 'fail' ? '✕' : state === 'now' ? '●' : '○';
      const t = stageT[name] ?? (isErr && i === last ? stageT.error : undefined);
      ol.appendChild(h('li', { class: `step step-${state}`, 'aria-current': state === 'now' ? 'step' : null },
        h('span', { class: 'step-mark', 'aria-hidden': 'true' }, sym),
        h('span', { class: 'step-label' }, text),
        big && t !== undefined ? h('span', { class: 'step-t' }, `${t.toFixed(1)}초`) : null));
    });
    const elapsed = h('span', { class: 'elapsed' });
    if (rec.status === 'done' || rec.status === 'error') elapsed.textContent = fmtMs(rec.ms);
    else if (num(rec.t_recv) !== null) {
      elapsed.textContent = fmtDur(Math.max(0, nowSrv() - rec.t_recv));
      tickers.push({ el: elapsed, t0: rec.t_recv });
    }
    const meta = h('div', { class: 'progress-meta' },
      h('span', { class: 'muted' }, big ? '경과 ' : '소요 '), elapsed, toolChips(rec.tools));
    return h('div', { class: `progress ${big ? 'progress-big' : 'progress-small'}` }, ol, meta);
  }

  // ------------------------------------------------------------------ 파이프라인 (n8n 스타일)
  // 시간축 위에 접수, 사전 조회(병렬), 두 답 단계(빠른 답과 자세한 답이 동시에), 모델이 부른 도구 호출(겹치면 줄을 나눔), 전달을
  // 노드(막대)와 곡선으로 잇는다. 막대의 위치와 폭은 시간(초)에 비례한다. 호출별 구간(calls)과 답 단계 구간(tier_runs)이 없는 옛 기록은 그리지 않는다.
  const FLOW_ROW = 30;
  function callLabel(c) {
    const raw = str(c.name).replace(/^prefetch\./, '');
    const m = /^mcp__([a-z]+)__(.+)$/.exec(raw);
    const kind = m ? m[1] : raw.split('.')[0];
    const fn = (m ? m[2] : raw.includes('.') ? raw.split('.').slice(1).join('.') : '').replace(/^(local|player)_/, '');
    const base = TOOL[kind] || kind;
    return fn ? `${base} · ${fn}` : base;
  }
  function packRows(items) {   // 겹치지 않는 호출은 한 줄에, 겹치면 다음 줄로(줄 수 = 최대 동시 호출 수)
    const rows = [];
    for (const it of [...items].sort((a, b) => a.t0 - b.t0)) {
      let row = rows.find((r) => r[r.length - 1].t1 + 0.05 <= it.t0);
      if (!row) { row = []; rows.push(row); }
      row.push(it);
    }
    return rows;
  }
  function concurrency(spans) {   // 최대 동시 호출 수와 겹침을 뺀 실제 소요(합집합) 시간
    const ev = [];
    for (const c of spans) ev.push([c.t0, 1], [c.t1, -1]);
    ev.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
    let cur = 0; let max = 0; let union = 0; let last = 0;
    for (const [t, d] of ev) { if (cur > 0) union += t - last; cur += d; max = Math.max(max, cur); last = t; }
    return { max, union };
  }
  function flowTicks(T) {
    const step = [0.5, 1, 2, 5, 10, 15, 30, 60, 120].find((s) => T / s <= 8) || 120;
    const out = [];
    for (let t = 0; t <= T + 1e-6; t += step) out.push(t);
    return out;
  }
  // <flow-pure> DOM 없이 도는 순수 계산(시험이 이 구간만 잘라 node 로 돌린다)
  // 도구 호출을 묶음으로: 겹치거나 맞닿은 호출은 한 묶음이다(모델은 묶음의 결과가 모두 돌아온 뒤에 다음 호출을 한다).
  function toolBatches(tools) {
    const batches = [];
    for (const c of [...tools].sort((a, b) => a.t0 - b.t0)) {
      const last = batches[batches.length - 1];
      if (last && c.t0 <= last.t1 + 0.05) { last.t1 = Math.max(last.t1, c.t1); last.calls.push(c); }
      else batches.push({ t0: c.t0, t1: c.t1, calls: [c] });
    }
    return batches;
  }
  // 자세한 답 안의 LLM 구간. 도구가 한 번에 나가고 돌아오는 묶음 사이의 틈이 모델이 생각하는 구간이다(도구를 기다리는 동안은 모델이 쉰다).
  // 시점 표시(marks)가 있으면 더 나눈다: 실행 시작~첫 출력은 CLI와 MCP 서버 기동, 마지막 도구 결과~최종 답 작성 시작은 결과를 읽고 정리하는 턴,
  // 최종 답 작성 시작~끝은 구조화된 답(lines, report)을 쓰는 시간이다.
  function llmTurns(deep, pre, tools, marks) {
    if (!deep) return [];
    const m = marks || {};
    const spawn = num(m.spawn);
    const first = num(m.first_output);
    const compose = num(m.compose);              // 완성된 답 메시지가 도착한 시점(답 작성의 끝)
    const cstart = num(m.compose_start);         // 구조화된 답을 쓰기 시작한 시점(스트림 부분 메시지)
    const segs = [];
    const boot = spawn !== null && first !== null && first > spawn + 0.05;
    if (boot) segs.push({ t0: spawn, t1: first, kind: 'boot', label: 'CLI·MCP 기동' });
    const start = first !== null ? first : Math.max(deep.t0, ...pre.map((c) => c.t1));
    // 추론 턴은 답 작성 시작(없으면 답 완성)까지, 답 작성은 시작부터 완성까지, 그 뒤는 후처리다. 후처리는 답 메시지가 완성된 뒤 실행이 끝나기까지다(추정: CLI 마무리로 보이나 StructuredOutput 의 tool_result 뒤 모델이 한 번 더 응답하는지는 미검증).
    // 서비스의 링크 확정과 근거 검증은 이 구간 밖이다(본문을 먼저 쓸 때는 쓰기 전에, 아니면 실행이 끝난 뒤 '후처리·전달' 빈 구간에서 한다).
    const reasonEnd = Math.min(cstart !== null ? cstart : compose !== null ? compose : deep.t1, deep.t1);
    const end = reasonEnd > start ? reasonEnd : deep.t1;
    const batches = toolBatches(tools);
    const turns = [];
    let cur = Math.min(start, end);
    for (const b of batches) {
      if (b.t0 > cur + 0.05) turns.push({ t0: cur, t1: Math.min(b.t0, end) });
      cur = Math.max(cur, b.t1);
    }
    if (end > cur + 0.05) turns.push({ t0: cur, t1: end });
    turns.forEach((t, i) => segs.push({ t0: t.t0, t1: t.t1, kind: 'turn', label: `LLM 턴 ${i + 1}` }));
    const composeEnd = compose !== null ? Math.min(compose, deep.t1) : deep.t1;
    if (cstart !== null && composeEnd > cstart + 0.05) segs.push({ t0: cstart, t1: composeEnd, kind: 'final', label: '답 작성(LLM)' });
    if (compose !== null && deep.t1 > compose + 0.3) segs.push({ t0: compose, t1: deep.t1, kind: 'post', label: '후처리' });
    return segs.map((g, i) => ({ id: `llm:${i}`, t0: g.t0, t1: g.t1, label: g.label, text: `${g.label} ${fmtDur(g.t1 - g.t0)}`,
      cls: `llm${g.kind === 'boot' ? ' boot' : g.kind === 'final' ? ' final' : g.kind === 'post' ? ' post' : ''}${deep.open && i === segs.length - 1 ? ' open' : ''}`, open: false, kind: g.kind }));
  }
  // 데이터가 들어가는 LLM 호출. 사전 조회는 프롬프트에 붙어 첫 LLM 호출의 입력이 되고(깊은 답만), 도구 결과는 그 묶음의 결과가 모두
  // 돌아온 뒤 시작하는 첫 LLM 호출의 입력이 된다(도구 호출 -> 결과 -> 다음 모델 호출 순서). 그런 호출이 없으면 null(확인 불가).
  // seg.n 은 LLM 호출(턴과 답 작성)의 순번이다. 기동과 후처리는 LLM 호출이 아니다.
  function llmInputs(segs, pre, tools) {
    const cand = segs.filter((g) => g.kind === 'turn' || g.kind === 'final');
    cand.forEach((g, i) => { g.n = i + 1; });
    const out = { pre: pre.length && cand.length ? cand[0] : null, tool: new Map() };
    for (const b of toolBatches(tools)) {
      const seg = cand.find((g) => g.t0 >= b.t1 - 0.06) || null;
      for (const c of b.calls) out.tool.set(c, seg);
    }
    return out;
  }
  // 본문(lines)을 게임으로 보낸 시각. 새 기록은 marks.lines_written(슬롯 파일에 쓴 시각)과 marks.lines_ready(스트림에서 lines 가 닫힌 시각)를 쓴다.
  // 옛 기록은 timing.lines_ms 로 추정한다: 러너가 쓴 값(done_ms 가 같이 있음)은 실행 시작 기준이라 spawn 을 더하고, 서비스가 줄을 쓸 때 남긴 값은 접수 기준이다.
  function lineDelivery(marks, timing) {
    const m = marks || {};
    const w = num(m.lines_written);
    const rd = num(m.lines_ready);
    if (w !== null) return { at: w, ready: rd !== null ? Math.min(rd, w) : w, est: false };
    const lm = timing ? num(timing.lines_ms) : null;
    if (lm === null) return null;
    if (num(timing.done_ms) === null) return { at: lm / 1000, ready: lm / 1000, est: true };
    const sp = num(m.spawn);
    return sp === null ? null : { at: sp + lm / 1000, ready: sp + lm / 1000, est: true };
  }
  // 본문이 나온 LLM 구간과 그 안의 위치: lines 가 닫힌 시각을 품은 구간(없으면 그 앞의 마지막 구간).
  function bodySource(segs, ready) {
    const cand = segs.filter((g) => g.kind === 'turn' || g.kind === 'final');
    const inside = cand.filter((g) => ready >= g.t0 - 0.05 && ready <= g.t1 + 0.05);
    const seg = inside.length ? inside[inside.length - 1] : [...cand].reverse().find((g) => g.t1 <= ready) || null;
    return seg ? { seg, t: Math.min(Math.max(ready, seg.t0), seg.t1) } : null;
  }
  // </flow-pure>
  // 아무 답 단계도 돌지 않는 구간: 접수 뒤 시작 전 대기, 마지막 답 단계가 끝난 뒤 후처리와 전달.
  function flowGaps(runs, endSec) {
    if (!runs.length) return [];
    const first = Math.min(...runs.map((r) => r.t0));
    const last = Math.max(...runs.map((r) => r.t1));
    const out = [];
    if (first > 0.3) out.push({ id: 'gap:head', t0: 0, t1: first, text: `시작 전 대기 ${fmtDur(first)}`, cls: 'gap' });
    if (endSec - last > 0.3) out.push({ id: 'gap:tail', t0: last, t1: endSec, text: `후처리·전달 ${fmtDur(endSec - last)}`, cls: 'gap' });
    return out;
  }
  // 질문 범주와 답하는 방식: 연관된 범주는 한 번에 답하고, 연관 없는 묶음은 나눌 수 있다(백엔드 categories.py 의 계획)
  const CAT_SHORT = { quest: '퀘스트', growth: '성장', gear: '장비', location: '위치', profession: '전문기술', reputation: '평판', situation: '상황' };
  function planChip(rec) {
    const p = rec && rec.plan;
    if (!p || !Array.isArray(p.categories) || !p.categories.length) return null;
    const names = (cats) => cats.map((c) => CAT_SHORT[c] || c).join('·');
    const split = p.mode === 'split' && Array.isArray(p.groups) && p.groups.length > 1;
    const text = split ? `범주 ${p.groups.map(names).join(' / ')}` : `범주 ${names(p.categories)}`;
    return chip(text, 'plain', `${str(p.reason)}${split ? ' (연관 없는 질문은 나눠 답할 수 있습니다)' : ''}`);
  }
  function pipelineFlow(rec) {
    const calls = arr(rec.calls).filter((c) => c && num(c.t0) !== null);
    const runs = arr(rec.tier_runs).filter((r) => r && num(r.t0) !== null && num(r.t1) !== null);
    const pending = arr(rec.tiers_pending).filter((t) => (t === 'fast' || t === 'deep') && !runs.some((r) => r.tier === t));
    const marks = rec.marks && typeof rec.marks === 'object' ? rec.marks : {};
    if (!calls.length && !runs.length && num(marks.spawn) === null) return null;
    const finished = rec.status === 'done' || rec.status === 'error';
    const nowOff = num(rec.t_recv) !== null ? Math.max(0, nowSrv() - rec.t_recv) : 0;
    const endSec = finished && num(rec.ms) !== null ? rec.ms / 1000 : nowOff;
    const spans = calls.map((c) => ({ ...c, t1: num(c.t1) !== null ? Math.max(c.t0, c.t1) : Math.max(c.t0, endSec), open: num(c.t1) === null && !finished }));
    // 답 단계 구간이 기록되지 않은 옛 기록은 접수부터 끝까지를 하나의 LLM 실행으로 본다
    const runsEff = runs.length ? runs : [{ tier: 'deep', t0: 0.05, t1: Math.max(0.1, endSec), ok: rec.status !== 'error', synthetic: true, open: !finished }];
    const T = Math.max(2, endSec, ...spans.map((c) => c.t1), ...runsEff.map((r) => r.t1)) * 1.03;
    const X = (t) => (100 * t) / T;

    // 줄 구성: 접수, 사전 조회(호출마다 한 줄), 답 단계(빠른/자세한), 도구 호출(겹치면 줄을 나눔), 전달
    const rows = [];
    const addRow = (label, nodes) => { rows.push({ label, nodes }); return rows.length - 1; };
    const recvRow = addRow('접수', [{ id: 'recv', t0: 0, t1: Math.min(T * 0.04, 0.3), text: '접수', cls: 'recv', fixedW: true }]);
    const preCalls = spans.filter((c) => c.pf);
    const preRows = preCalls.map((c, i) => addRow(i === 0 ? '사전 조회' : '', [{ id: `c:${c.id}`, ...c, text: callLabel(c), cls: `pre${c.ok === false ? ' fail' : ''}` }]));
    const runNodes = [];
    const TL = { ...TIER, salvage: '수집 자료로 정리' };     // 세 번째 LLM 호출(정리)도 보인다
    for (const tier of ['fast', 'deep', 'salvage']) {
      for (const r of runsEff.filter((x) => x.tier === tier)) {
        runNodes.push({ tier, t0: r.t0, t1: r.t1, open: !!r.open, ok: r.ok,
          text: `${TL[tier]} ${r.open ? '작성 중 ' : ''}${fmtDur(r.t1 - r.t0)}${r.ok === false ? ' (실패)' : ''}`,
          cls: `run run-${tier}${r.ok === false ? ' fail' : ''}${r.open ? ' open' : ''}` });
      }
      if (pending.includes(tier) && !runsEff.some((x) => x.tier === tier)) runNodes.push({ tier, t0: 0, t1: Math.max(0.1, endSec), open: !finished, text: `${TL[tier]} 작성 중`, cls: `run run-${tier} open` });
    }
    const runRowOf = {};
    for (const n of runNodes) { n.id = `r:${n.tier}`; runRowOf[n.tier] = addRow(runRowOf[n.tier] === undefined ? TL[n.tier] : '', [n]); }
    const toolCalls = spans.filter((c) => !c.pf);
    const deepNode = runNodes.find((n) => n.tier === 'deep');
    // LLM 구간은 자세한 답(deep)만 그린다. 빠른 답이나 정리 단계의 호출은 이 구간을 나누지도, 연결되지도 않는다.
    const deepTools = toolCalls.filter((c) => !c.tier || c.tier === 'deep');
    const turns = llmTurns(deepNode, preCalls, deepTools, marks);
    if (turns.length) addRow('LLM 구간', turns);
    // 데이터 전달 근거: 사전 조회는 프롬프트에 붙어 첫 LLM 호출로, 도구 결과는 그 뒤 처음 시작하는 LLM 호출로 간다(llmInputs). 근거 없으면 선도 안내도 없다.
    const inputs = llmInputs(turns, preCalls, deepTools);
    const llmName = (g) => `${g.n}번째 LLM 구간(${g.label})`;
    const nodeOfCall = new Map();
    const toolRows = packRows(toolCalls).map((row, i) => addRow(i === 0 ? '도구 호출' : '', row.map((c) => {
      const to = inputs.tool.get(c);
      const node = { id: `c:${c.id}`, ...c, text: callLabel(c), cls: `tool${c.ok === false ? ' fail' : ''}${c.open ? ' open' : ''}`,
        note: !turns.length ? '' : !inputs.tool.has(c) ? '자세한 답이 아닌 단계의 호출이라 LLM 구간과 잇지 않음'
          : to ? `이 도구 결과가 ${llmName(to)}의 입력` : '이 도구 결과를 받은 LLM 호출을 확인할 수 없음' };
      nodeOfCall.set(c, node);
      return node;
    })));
    for (const g of turns) {   // LLM 구간 툴팁: 이 호출의 입력이 된 데이터
      if (g.kind === 'post') g.note = '추정: 답 메시지가 완성된 뒤 실행이 끝나기까지(CLI 마무리로 보이나, 구조화된 답의 tool_result 뒤 모델이 한 번 더 응답하는지는 확인하지 못함). 링크 확정과 근거 검증은 포함하지 않음(코드 기준)';
      const ins = [];
      if (inputs.pre === g) ins.push(`사전 조회 ${preCalls.length}건`);
      const fed = deepTools.filter((c) => inputs.tool.get(c) === g);
      if (fed.length) ins.push(`도구 결과 ${fed.map(callLabel).join(', ')}`);
      if (ins.length) g.note = `입력: ${ins.join(' + ')}`;
    }
    const preNodeOf = new Map();
    preRows.forEach((i, k) => { preNodeOf.set(preCalls[k], rows[i].nodes[0]); });
    if (inputs.pre) for (const n of preNodeOf.values()) n.note = `프롬프트에 삽입되어 ${llmName(inputs.pre)}의 입력`;
    const gaps = flowGaps(runNodes, endSec);
    if (gaps.length) addRow('대기·후처리', gaps);
    const outNodes = [];
    const ttfa = num(rec.ttfa_ms) !== null ? rec.ttfa_ms / 1000 : null;
    // 본문 전달: 답 작성 중 lines 필드가 닫히면 링크 확정과 근거 검증을 거쳐 게임이 읽는 슬롯에 먼저 쓴다(나머지 필드는 LLM 이 계속 쓴다). 그래서 답 작성(LLM)이 끝나기 전에 찍힐 수 있다.
    const dl = lineDelivery(marks, rec.timing);
    const finalSeg0 = turns.find((t) => t.kind === 'final');
    const early = !!(dl && finalSeg0 && dl.at < finalSeg0.t1 - 0.05);
    const bodySrc = dl && turns.length ? bodySource(turns, dl.ready) : null;
    if (dl && (ttfa === null || Math.abs(dl.at - ttfa) > 0.5)) {
      outNodes.push({ id: 'out:lines', t0: dl.at, t1: dl.at, text: `본문 전달${early ? '(먼저)' : ''}`, cls: 'out marker', marker: true,
        note: `${dl.est ? '추정, ' : ''}게임이 읽는 슬롯에 쓴 시각(게임이 읽은 시각은 알 수 없음)${early ? ` · 답 작성(LLM)이 끝나기 전에 lines 만 먼저 씀(${dl.ready.toFixed(1)}초에 닫힘, 링크 확정·근거 검증 뒤 전달)` : ''}` });
    }
    if (ttfa !== null) outNodes.push({ id: 'out:first', t0: ttfa, t1: ttfa, text: '첫 답 전달', cls: 'out marker', marker: true });
    // 완료는 요청을 낸 애드온 쪽(접수 행)의 응답 완료이므로 접수 행에 둔다. 전달 행에는 게임으로 나간 본문과 첫 답만 둔다.
    const endNode = finished ? ({ id: 'out:end', t0: endSec, t1: endSec, text: rec.status === 'error' ? '오류로 끝남' : '완료', cls: `out marker${rec.status === 'error' ? ' fail' : ''}`, marker: true,
      note: rec.status === 'error' ? '오류로 끝남: 자세한 답 실행이 끝난 시각에서 이어져 종료(원인은 오류 항목 참고)' : '마지막 LLM 구간 뒤 서비스의 링크 확정·근거 검증 등 후처리를 거쳐 응답이 끝난 시각' }) : null;
    const outRow = addRow('전달', outNodes);
    if (endNode) rows[recvRow].nodes.push(endNode);

    // 선: 호출·순서(가는 선: 접수 → 사전 조회·답 단계, 자세한 답 → 도구 호출) / 데이터 전달(사전 조회와 도구 결과 → 입력으로 쓴 LLM 호출) /
    //     본문 흐름(답 작성 → 본문 전달, 후처리 → 완료). 근거(시점 표시)가 없는 옛 기록의 데이터 선은 점선(추정)이다.
    const rowOf = new Map();
    rows.forEach((r, i) => r.nodes.forEach((n) => rowOf.set(n, i)));
    const cy = (i) => i * FLOW_ROW + FLOW_ROW / 2;
    const edges = [];
    const edge = (x1, i1, x2, i2, cls) => edges.push({ x1: Math.min(x1, x2), y1: cy(i1), x2, y2: cy(i2), cls });   // 선은 오른쪽(나중)으로만 간다
    const recvEnd = X(rows[recvRow].nodes[0].t1);
    for (const i of preRows) edge(recvEnd, recvRow, X(rows[i].nodes[0].t0), i, 'pre');
    for (const n of runNodes) edge(recvEnd, recvRow, X(n.t0), rowOf.get(n), n.tier);
    const deepRow = runRowOf.deep;
    const dataCls = num(marks.first_output) === null ? 'data est' : 'data';
    const llmRow = turns.length ? rowOf.get(turns[0]) : undefined;
    let estEdges = false;
    if (deepRow !== undefined) {
      const deepStart = X(runNodes.find((n) => n.tier === 'deep').t0);
      for (const i of toolRows) for (const c of rows[i].nodes) edge(deepStart, deepRow, X(c.t0), i, 'tool');
      if (inputs.pre) {
        for (const n of preNodeOf.values()) edge(X(n.t1), rowOf.get(n), X(inputs.pre.t0), llmRow, dataCls);
      } else for (const i of preRows) edge(X(rows[i].nodes[0].t1), i, X(rows[i].nodes[0].t1), deepRow, 'pre');
      for (const [c, to] of inputs.tool) {
        if (to) edge(X(nodeOfCall.get(c).t1), rowOf.get(nodeOfCall.get(c)), X(to.t0), llmRow, dataCls);
      }
      estEdges = dataCls !== 'data' && (!!inputs.pre || [...inputs.tool.values()].some(Boolean));
    }
    const failEnd = rec.status === 'error';
    const lastLlm = turns.length ? turns[turns.length - 1] : null;
    const runSrc = deepRow !== undefined ? deepRow : runRowOf.fast;
    for (const n of outNodes) {
      if (n.id === 'out:lines' && bodySrc) edge(X(bodySrc.t), rowOf.get(bodySrc.seg), X(n.t0), outRow, 'flow');
      else if (runSrc !== undefined) {   // 본문 위치를 모르는 경우: 실행 막대 안의 같은 시각에서 내려온다(막대 끝에서 되돌아가지 않는다)
        const src = n.id === 'out:first' && runRowOf.fast !== undefined ? runRowOf.fast : runSrc;
        const bar = rows[src].nodes[0];
        edge(X(Math.min(bar.t1, Math.max(bar.t0, n.t0))), src, X(n.t0), outRow, 'out');
      }
    }
    if (endNode) {   // 오류로 끝나면 마지막 LLM 구간이 아니라 자세한 답 실행이 끝난 시각에서 이어진다(그 뒤는 서비스의 오류 처리)
      if (lastLlm && !failEnd) edge(X(lastLlm.t1), rowOf.get(lastLlm), X(endNode.t0), recvRow, 'flow');
      else if (runSrc !== undefined) edge(X(rows[runSrc].nodes[0].t1), runSrc, X(endNode.t0), recvRow, failEnd ? 'fail' : 'out');
    }

    // 요약 칩
    const turnSum = turns.filter((t) => t.kind === 'turn' || t.kind === 'final').reduce((a, t) => a + (t.t1 - t.t0), 0);
    const postSum = turns.filter((t) => t.kind === 'post').reduce((a, t) => a + (t.t1 - t.t0), 0);
    const bootSum = turns.filter((t) => t.kind === 'boot').reduce((a, t) => a + (t.t1 - t.t0), 0);
    const finalSeg = turns.find((t) => t.kind === 'final');
    const conc = concurrency(spans);
    const sumDur = spans.reduce((a, c) => a + (c.t1 - c.t0), 0);
    const preMax = preCalls.reduce((a, c) => Math.max(a, c.t1 - c.t0), 0);
    const slow = [...spans].sort((a, b) => (b.t1 - b.t0) - (a.t1 - a.t0))[0];
    const fails = spans.filter((c) => c.ok === false).length;
    const fastRun = runNodes.find((n) => n.tier === 'fast');
    const deepRun = runNodes.find((n) => n.tier === 'deep');
    const overlap = fastRun && deepRun && Math.min(fastRun.t1, deepRun.t1) > Math.max(fastRun.t0, deepRun.t0);
    // 구조화 출력 거부(스키마 위반·JSON 깨짐): 답 단계별 횟수와 오류 종류. 거부된 시도로 확정했으면 CLI 재작성을 기다리지 않았다
    const rejRuns = runs.filter((r) => num(r.schema_rejects) > 0);
    const rejN = rejRuns.reduce((a, r) => a + r.schema_rejects, 0);
    const rejTip = rejRuns.map((r) => `${TL[r.tier] || str(r.tier)}: ${arr(r.schema_errors).map(str).join(', ') || '종류 없음'}${r.schema_accepted ? ' (거부된 시도로 확정)' : ' (CLI 재시도)'}`).join(' / ');
    const chips = h('div', { class: 'chips flow-stats' },
      chip(`전체 ${fmtDur(endSec)}`, 'plain'),
      spans.length ? chip(`호출 ${spans.length}건`, 'plain', `사전 조회 ${preCalls.length}건, 모델이 부른 도구 ${toolCalls.length}건`) : null,
      preCalls.length > 1 ? chip(`사전 조회 ${preCalls.length}건 병렬 ${fmtDur(preMax)}`, 'plain', '여러 조회를 동시에 보내 가장 오래 걸린 조회 시간만큼 걸렸습니다') : null,
      conc.max > 1 ? chip(`최대 동시 ${conc.max}건`, 'plain', '같은 시각에 진행 중이던 호출의 최대 수') : null,
      conc.max > 1 && sumDur - conc.union >= 0.1 ? chip(`병렬로 ${fmtDur(sumDur - conc.union)} 절약`, 'plain', `호출 시간 합 ${fmtDur(sumDur)} 대신 겹쳐서 ${fmtDur(conc.union)}`) : null,
      overlap ? chip('빠른 답 ∥ 자세한 답 동시 진행', 'plain', '두 답을 동시에 만들어 먼저 끝난 쪽을 먼저 전달합니다') : null,
      turns.length ? chip(`LLM ${fmtDur(turnSum)}${finalSeg ? ` (답 작성 ${fmtDur(finalSeg.t1 - finalSeg.t0)})` : ''} · 도구 대기 ${fmtDur(Math.max(0, deepNode.t1 - deepNode.t0 - turnSum - bootSum - postSum))}${postSum ? ` · 후처리 ${fmtDur(postSum)}` : ''}${bootSum ? ` · 기동 ${fmtDur(bootSum)}` : ''}`, 'plain',
        '자세한 답 안에서 모델이 생각하고 쓴 시간의 합, 도구 결과를 기다린 시간(사전 조회 포함), CLI와 MCP 서버 기동 시간') : null,
      gaps.length ? chip(`빈 구간 ${fmtDur(gaps.reduce((a, g) => a + (g.t1 - g.t0), 0))}`, 'plain', '어떤 답 단계도 돌지 않은 시간(시작 전 대기, 후처리와 전달)') : null,
      slow && slow.t1 - slow.t0 >= 0.5 ? chip(`가장 느린 호출 ${callLabel(slow)} ${fmtDur(slow.t1 - slow.t0)}`, 'plain') : null,
      fails ? chip(`실패 ${fails}건`, 'st st-error') : null,
      rejN ? chip(`구조화 출력 거부 ${rejN}회`, 'plain', rejTip) : null);

    // 그리기: 줄(왼쪽 이름 + 시간축 칸), 막대는 CSSOM 으로 위치를 준다(CSP 로 인라인 style 속성은 못 씀)
    const grid = h('div', { class: 'flow-grid', role: 'list' });
    rows.forEach((r) => {
      const lane = h('div', { class: 'flow-lane' });
      for (const n of r.nodes) {
        const w = n.fixedW || n.marker ? 0 : Math.max(0.7, X(n.t1) - X(n.t0));
        const text = n.text;
        let tip = n.marker ? `${text} ${n.t0.toFixed(1)}초` : `${text}${n.t0 !== undefined ? ` · ${n.t0.toFixed(1)}초 시작, ${(n.t1 - n.t0).toFixed(1)}초` : ''}${n.ok === false ? ' · 실패' : ''}${n.open ? ' · 진행 중' : ''}`;
        if (n.note) tip += ` · ${n.note}`;
        const bar = h('span', { class: `fnode fn-${n.cls.replace(/ /g, ' fn-')}${n.marker ? ' fn-marker' : ''}`, role: 'listitem', title: tip, 'data-full': text },
          n.marker ? h('span', { class: 'fn-dot', 'aria-hidden': 'true' }) : null,
          h('span', { class: 'fn-text' }, text));
        const left = X(n.t0);
        bar.style.left = `${Math.min(99.5, left)}%`;
        if (!n.marker && !n.fixedW) bar.style.width = `${Math.min(100 - left, w)}%`;
        if (n.fixedW) bar.style.width = `${Math.max(3, X(n.t1))}%`;
        lane.appendChild(bar);
      }
      grid.appendChild(h('div', { class: 'flow-row', role: 'presentation' }, h('span', { class: 'flow-name' }, r.label), lane));
    });
    const H = rows.length * FLOW_ROW;
    const path = (e) => {
      const xm = (e.x1 + e.x2) / 2;
      return `M ${e.x1.toFixed(2)} ${e.y1} C ${xm.toFixed(2)} ${e.y1}, ${xm.toFixed(2)} ${e.y2}, ${e.x2.toFixed(2)} ${e.y2}`;
    };
    const edgeSvg = svg('svg', { class: 'flow-edges', viewBox: `0 0 100 ${H}`, preserveAspectRatio: 'none', 'aria-hidden': 'true' },
      ...edges.map((e) => svg('path', { d: path(e), class: `fedge ${e.cls.split(' ').map((c) => `fedge-${c}`).join(' ')}`, fill: 'none', 'vector-effect': 'non-scaling-stroke' })));
    const axis = h('div', { class: 'flow-axis', 'aria-hidden': 'true' }, h('span', { class: 'flow-name' }),
      h('div', { class: 'flow-ticks' }, flowTicks(T).map((t) => {
        const tk = h('span', { class: 'flow-tick' }, `${t % 1 ? t.toFixed(1) : t}초`);
        tk.style.left = `${X(t)}%`;
        return tk;
      })));
    // 선 범례: 선의 뜻은 색과 모양으로 구분한다. 점선은 근거(시점 표시)가 없는 추정이다.
    const legendItem = (cls, text, tip) => h('span', { class: 'flow-legend-item', title: tip }, h('span', { class: `flow-sw flow-sw-${cls}`, 'aria-hidden': 'true' }), text);
    const legend = h('div', { class: 'flow-legend', 'aria-label': '선의 뜻' },
      legendItem('call', '호출·순서', '접수에서 단계와 조회로, 자세한 답에서 도구 호출로 이어지는 순서'),
      turns.length ? legendItem('data', '데이터 전달', '사전 조회와 도구 결과가 입력으로 들어간 LLM 호출로 가는 선. 막대 위에 올리면 어느 LLM 호출인지 나옵니다') : null,
      dl || endNode ? legendItem('flow', '본문 흐름', '답 작성에서 본문 전달로, 후처리에서 완료로 이어지는 선') : null,
      estEdges ? legendItem('est', '추정', '시점 표시가 없는 옛 기록이라 구간 경계로 짐작한 연결') : null);
    const body = h('div', { class: 'flow-body' }, axis, h('div', { class: 'flow-canvas' }, edgeSvg, grid));
    const section = h('section', { class: 'block flow', 'aria-label': '답변 파이프라인 타임라인' },
      h('h3', { class: 'block-title' }, '파이프라인'), chips, legend, body);
    // 글자 위치는 실제 폭을 잰 뒤에 정한다(붙은 다음 프레임). 창 크기가 바뀌면 다시 정한다.
    requestAnimationFrame(() => requestAnimationFrame(() => layoutFlow(section)));
    return section;
  }
  // 막대 안에 글자가 들어가면 안에, 아니면 옆 노드와 겹치지 않는 쪽(오른쪽 우선) 빈 곳에 두고, 모자라면 줄임표, 너무 좁으면 숨긴다(툴팁은 그대로).
  function layoutFlow(section) {
    if (!section.isConnected) return;
    for (const lane of section.querySelectorAll('.flow-lane')) {
      const laneW = lane.clientWidth;
      if (!laneW) continue;
      const meas = h('span', { class: 'fnode fn-measure', 'aria-hidden': 'true' });
      lane.appendChild(meas);
      const width = (t) => { meas.textContent = t; return meas.getBoundingClientRect().width; };
      const bars = [...lane.querySelectorAll('.fnode:not(.fn-measure)')].sort((a, b) => a.offsetLeft - b.offsetLeft);
      let taken = 0;   // 이 줄에서 이미 막대나 글자가 차지한 가장 오른쪽 위치(px). 글자끼리 겹치지 않게 한다.
      bars.forEach((bar, i) => {
        const t = bar.querySelector('.fn-text');
        bar.classList.remove('fn-narrow', 'fn-flip', 'fn-notext');
        t.style.maxWidth = '';
        const full = bar.dataset.full || '';
        const textW = width(full);
        const barW = bar.offsetWidth;
        const marker = bar.classList.contains('fn-marker');
        if (!marker && textW + 20 <= barW) { taken = Math.max(taken, bar.offsetLeft + barW); return; }   // 안에 다 들어감
        if (!marker && barW >= 96) { taken = Math.max(taken, bar.offsetLeft + barW); return; }         // 안에서 줄임표로 보임
        const left = bar.offsetLeft;
        const prev = bars[i - 1];
        const next = bars[i + 1];
        const rightRoom = (next ? next.offsetLeft : laneW) - (left + (marker ? 7 : barW)) - 10;
        const leftRoom = left - (marker ? 7 : 0) - Math.max(taken, prev ? prev.offsetLeft + prev.offsetWidth : 0) - 10;
        let side = 'right';
        let room = rightRoom;
        if (rightRoom < textW && leftRoom > rightRoom) { side = 'left'; room = leftRoom; }
        bar.classList.add('fn-narrow');
        if (side === 'left') bar.classList.add('fn-flip');
        const edge = left + (marker ? 7 : barW);
        if (room < 34) { bar.classList.add('fn-notext'); taken = Math.max(taken, edge); return; }
        if (textW > room) t.style.maxWidth = `${Math.floor(room)}px`;
        taken = Math.max(taken, side === 'right' ? edge + 6 + Math.min(textW, room) : edge);
      });
      meas.remove();
    }
  }
  let flowResizeTimer = null;
  window.addEventListener('resize', () => {
    clearTimeout(flowResizeTimer);
    flowResizeTimer = setTimeout(() => document.querySelectorAll('.flow').forEach(layoutFlow), 120);
  });

  // 진행 타임라인: 단계마다 시작 시각(+초)과 걸린 시간. 막대(SVG)와 목록을 함께, 색과 글자를 같이 쓴다.
  function progressTimeline(rec) {
    const pr = PROG.get(rec.qid);
    if (!pr || !pr.log.length) return null;
    const finished = rec.status === 'done' || rec.status === 'error';
    const now = num(rec.t_recv) !== null ? (nowSrv() - rec.t_recv) * 1000 : null;
    const endMs = finished ? num(rec.ms) : now;
    const rows = pr.log.map((x, i) => {
      const next = pr.log[i + 1];
      const start = num(x.ms);
      const end = next ? num(next.ms) : endMs;
      return { x, start, dur: start !== null && end !== null ? Math.max(0, end - start) : null, current: !next && !finished };
    });
    const total = Math.max(1, ...rows.map((r) => (r.start || 0) + (r.dur || 0)));
    const bar = svg('svg', { class: 'pbar', viewBox: '0 0 100 8', preserveAspectRatio: 'none', role: 'img',
      'aria-label': rows.map((r) => `${r.x.label} ${fmtMs(r.dur)}`).join(', ') });
    for (const r of rows) {
      if (r.start === null) continue;
      bar.appendChild(svg('rect', { x: (100 * r.start) / total, y: 0, width: Math.max(0.6, (100 * (r.dur || 0)) / total), height: 8,
        class: `pseg pseg-${r.x.stage}${r.current ? ' pseg-now' : ''}` }));
    }
    const ol = h('ol', { class: 'plist' });
    for (const r of rows) {
      const el = h('span', { class: 'plist-dur' }, r.dur !== null ? fmtMs(r.dur) : '-');
      if (r.current && num(rec.t_recv) !== null && r.start !== null) {
        // 진행 중 단계의 걸린 시간은 1초마다 갱신
        tickers.push({ el, t0: rec.t_recv + r.start / 1000 });
      }
      ol.appendChild(h('li', { class: `plist-row pst-${r.x.stage}${r.current ? ' plist-now' : ''}` },
        h('span', { class: 'plist-mark', 'aria-hidden': 'true' }, r.current ? '●' : '✓'),
        h('span', { class: 'plist-stage' }, STAGE[r.x.stage] || r.x.stage || '단계'),
        h('span', { class: 'plist-label' }, r.x.label, r.current ? h('span', { class: 'sr-only' }, ' (진행 중)') : null),
        h('span', { class: 'plist-at' }, r.start !== null ? `+${fmtMs(r.start)}` : ''),
        el));
    }
    return h('section', { class: 'block ptimeline' },
      h('h3', { class: 'block-title' }, finished ? '진행 기록' : '진행 단계'), bar, ol);
  }
  // 확인된 사실: 모델 문장이 아니라 도구 결과에서 만든 줄. 출처 칩과 토큰 배지(같은 규칙).
  function factsCard(rec, ents) {
    const pr = PROG.get(rec.qid);
    if (!pr || !pr.facts.length) return null;
    return h('section', { class: 'facts', 'aria-label': '도구가 확인한 사실' },
      h('h3', { class: 'facts-title' }, h('span', { class: 'facts-mark', 'aria-hidden': 'true' }, '✓'), '도구가 확인한 사실'),
      h('p', { class: 'facts-note' }, '조회 도구의 결과에서 그대로 옮긴 줄입니다. 모델이 쓴 문장은 들어 있지 않습니다.'),
      h('ul', { class: 'facts-list' }, pr.facts.map((f) => h('li', null,
        chip(FACT_SRC[f.src] || f.src || '도구', `fsrc fsrc-${f.src || 'x'}`, '자료 출처'),
        h('span', { class: 'facts-text' }, rich(f.text, ents, refCompact))))));
  }
  // ------------------------------------------------------------------ 멈춤 감지와 salvage (docs/11 25절)
  function stallChips(q, short) {
    if (!q) return null;
    const finished = q.status === 'done' || q.status === 'error';
    if (q.salvaged) return chip(short ? '⟲ 수집 자료로 정리' : '⟲ 수집된 자료로 정리한 답', 'salvage', '멈춘 단계 대신 이미 수집한 도구 결과로 정리했습니다');
    const ev = arr(q.stall_events);
    const tool = str(q.stall) || (ev.length ? str(ev[ev.length - 1].tool) : '');
    if (finished && (ev.length || (q.stall && q.err === 'stall'))) {
      return chip(short ? `✕ 멈춤${tool ? `: ${toolLabel(tool)}` : ''}` : `✕ 멈춤으로 중단${tool ? ` (${toolLabel(tool)})` : ''}`, 'stalled');
    }
    return null;
  }
  function heartbeatChip(rec) {
    if (!rec || rec.status === 'done' || rec.status === 'error') return null;
    const pr = PROG.get(rec.qid);
    if (!pr || num(pr.hbAt) === null || pr.hbAt === undefined) return null;
    const el = chip('', 'hb');
    const upd = () => {
      const age = Math.max(0, nowSrv() - pr.hbAt);
      const lost = age >= 10;
      el.textContent = lost ? `⚠ 작동 신호 끊김 (${Math.round(age)}초)` : `● 작동 신호 ${Math.round(age)}초 전`;
      el.className = `chip hb${lost ? ' hb-lost' : ''}`;
    };
    upd();
    tickers.push({ el, fn: upd });
    return el;
  }
  // 단계별 소요와 한도: 막대(한도 대비 비율) + 숫자. 한도 초과는 경고색 + 글자, 멈춤 단계 강조, 진행 중 단계는 현재 대기 시간.
  function limitsBlock(rec) {
    const pr = PROG.get(rec.qid);
    const lim = pr && arr(pr.limits);
    if (!lim || !lim.length) return null;
    const finished = rec.status === 'done' || rec.status === 'error';
    const ol = h('ol', { class: 'llist' });
    // 모든 단계를 같은 축으로 비교하도록 공통 눈금(가장 긴 소요 또는 한도의 1.1배)
    const scale = Math.max(1, ...lim.map((x) => Math.max(num(x.limit_ms) || 0, num(x.ms) || 0,
      x.running && num(x.start_ms) !== null && num(rec.t_recv) !== null ? (nowSrv() - rec.t_recv) * 1000 - x.start_ms : 0))) * 1.1;
    for (const x of lim) {
      const limitMs = num(x.limit_ms);
      const running = !!x.running && !finished;
      const durOf = () => (running && num(x.start_ms) !== null && num(rec.t_recv) !== null
        ? Math.max(0, (nowSrv() - rec.t_recv) * 1000 - x.start_ms) : num(x.ms));
      const dur = durOf();
      const over = limitMs !== null && dur !== null && dur > limitMs;
      const bar = svg('svg', { class: 'lbar', viewBox: '0 0 100 6', preserveAspectRatio: 'none', 'aria-hidden': 'true' },
        svg('rect', { x: 0, y: 0, width: 100, height: 6, class: 'lbar-track' }),
        svg('rect', { x: 0, y: 0, width: Math.max(0.5, (100 * (dur || 0)) / scale), height: 6,
          class: `lbar-fill${over || x.stalled ? ' lbar-over' : ''}${running ? ' lbar-run' : ''}` }),
        limitMs !== null ? svg('rect', { x: Math.min(99.4, (100 * limitMs) / scale), y: 0, width: 0.6, height: 6, class: 'lbar-limit' }) : null);
      const sec = (ms) => (ms / 1000).toFixed(1);
      const textOf = (d) => {
        if (d === null) return '-';
        if (limitMs === null) return `${sec(d)}초 (한도 없음)`;
        const ratio = Math.round((100 * d) / limitMs);
        if (running) return `대기 ${sec(d)}초 / 한도 ${sec(limitMs)}초 (${ratio}%)`;
        return d > limitMs ? `한도 초과 ${sec(d)}/${sec(limitMs)}초 (${ratio}%)` : `${sec(d)}/${sec(limitMs)}초 (${ratio}%)`;
      };
      const num1 = h('span', { class: `lnum${over ? ' lnum-over' : ''}` }, textOf(dur));
      if (running) tickers.push({ el: num1, fn: () => { num1.textContent = textOf(durOf()); } });
      ol.appendChild(h('li', { class: `lrow${x.stalled ? ' lrow-stall' : ''}${running ? ' lrow-run' : ''}` },
        h('div', { class: 'lhead' },
          h('span', { class: 'llabel' }, str(x.label) || '단계'),
          x.tool ? chip(toolLabel(x.tool), 'plain', str(x.tool)) : null,
          x.stalled ? chip('⚠ 멈춤', 'stalled') : null,
          running ? chip('● 진행 중', 'st st-running') : null,
          num1),
        bar));
    }
    return h('section', { class: 'block' },
      h('h3', { class: 'block-title' }, '단계별 소요와 한도'),
      h('p', { class: 'muted note' }, '막대의 세로선이 단계 한도입니다. 한도를 넘긴 단계는 멈춤으로 판정될 수 있습니다.'),
      ol);
  }

  function demotedChip(q) {
    return q && q.demoted ? chip('⇩ 신뢰도 강등(도구 근거 없음)', 'demoted') : null;
  }

  // 한도 도달 답(질의 기록의 limit: 사유 코드·리셋 시각). 일반 실패와 구분한다
  function limitChip(q, short) {
    const lim = q && q.limit;
    if (!lim || typeof lim !== 'object') return null;
    const U = window.WaskUsage;
    const b = U && U.limitBadge ? U.limitBadge(lim, U.nowSec()) : { short: '한도 도달', long: '사용 한도에 도달해 답 대신 안내를 보냈습니다', level: 'danger' };
    if (!b) return null;
    return chip(short ? `⊘ ${b.short}` : `⊘ ${b.long}`, `limit-hit limit-${b.level}`, b.long);
  }

  function deepMissChip(q, short) {
    if (!q || q.status !== 'done' || q.limit) return null;
    const hasFast = answersOf(q.qid).some((a) => a.tier === 'fast');
    if (q.err === 'deep_timeout' && !hasFast) return chip(short ? '⏱ 확인된 사실만' : '⏱ 일부 확인된 사실만 전달됨', 'deep-miss');
    if (q.err === 'deep_timeout') return chip(short ? '⏱ 빠른 답만' : '⏱ 자세한 답 시간 초과 (빠른 답만 전달됨)', 'deep-miss');
    if (q.err === 'deep_fail') return chip(short ? '✕ 빠른 답만' : '✕ 자세한 답 실패 (빠른 답만 전달됨)', 'deep-miss');
    return null;
  }
  // 답 타임라인: [빠른 답 (8.2초)] → [자세한 답 (41.0초)]. 본문은 텍스트 노드로만.
  function answersTimeline(rec, ents) {
    const list = answersOf(rec.qid);
    if (!list.some((a) => a.tier === 'fast')) return null;   // 빠른 답이 없으면 진행 타임라인이 대신한다
    const finished = rec.status === 'done' || rec.status === 'error';
    let pending = Array.isArray(rec.tiers_pending) ? rec.tiers_pending.filter((t) => !list.some((a) => a.tier === t)) : [];
    if (!finished && rec.status === 'part' && !pending.length && !list.some((a) => a.tier === 'deep')) pending = ['deep'];
    if (finished) pending = [];
    const miss = deepMissChip(rec, false);
    if (!list.length && !pending.length) return null;
    const row = h('div', { class: 'answers', role: 'list', 'aria-label': '빠른 답과 자세한 답' });
    const items = [];
    for (const a of list) {
      const lines = Array.isArray(a.lines) ? a.lines : null;
      const nl = lines ? lines.length : num(a.nlines);
      const c = CONF[a.conf];
      items.push(h('article', { class: `ans ans-${a.tier}`, role: 'listitem' },
        h('header', { class: 'ans-head' },
          h('h3', { class: 'ans-title' }, `${TIER[a.tier] || str(a.tier) || '답'} (${fmtDur(answerSec(a))})`),
          h('div', { class: 'chips' },
            c ? chip(`${c.icon} ${c.label}`, `conf conf-${a.conf}`) : null,
            nl !== null ? chip(`${nl}줄`, 'plain') : null,
            num(a.cost_usd) !== null ? chip(fmtUsd(a.cost_usd), 'plain', '비용') : null)),
        lines
          ? h('ol', { class: 'ans-lines' }, lines.map((l) => { const sl = splitLevel(l); return h('li', { class: `ans-lv${sl.level}` }, rich(sl.text, ents, refCompact)); }))
          : h('p', { class: 'muted note' }, '본문을 불러오는 중입니다.')));
    }
    for (const t of pending) {
      const el = h('span', { class: 'elapsed' });
      if (num(rec.t_recv) !== null) {
        el.textContent = fmtDur(Math.max(0, nowSrv() - rec.t_recv));
        tickers.push({ el, t0: rec.t_recv });
      }
      items.push(h('article', { class: 'ans ans-pending', role: 'listitem' },
        h('header', { class: 'ans-head' }, h('h3', { class: 'ans-title' }, `${TIER[t] || str(t)} 확인 중`)),
        h('p', { class: 'muted note' }, '경과 ', el)));
    }
    items.forEach((it, i) => {
      if (i) row.appendChild(h('span', { class: 'ans-arrow', 'aria-hidden': 'true' }));
      row.appendChild(it);
    });
    return h('section', { class: 'block' },
      h('div', { class: 'ans-top' }, h('h3', { class: 'block-title' }, '빠른 답과 자세한 답'), miss), row);
  }

  // ------------------------------------------------------------------ 근거 검증(관찰 모드, 관찰용)
  // 답변에는 반영하지 않는다. 판정은 표시만 한다.
  const VERDICT = {
    supported: ['✓', '근거 있음', 'ok'], unsupported: ['?', '근거 없음', 'none'], contradicted: ['✕', '도구 결과와 모순', 'bad'],
    unverifiable: ['…', '확인 불가', 'soft'], opinion: ['…', '의견', 'soft'], general: ['…', '일반 상식', 'soft'],
  };
  const BASIS = { corpus: '조회 결과', ctx: '내 정보', reference: '참고 DB', none: '없음' };
  function grRatio(g) { const r = num(g && g.ratio); return r === null ? null : Math.max(0, Math.min(1, r)); }
  function pct(r) { return `${Math.round(r * 100)}%`; }
  function fmtBytes(b) {
    if (num(b) === null) return '-';
    return b >= 1024 ? `${(b / 1024).toFixed(1)}KB` : `${b}B`;
  }
  function verdictChip(v) {
    const [icon, label, cls] = VERDICT[v] || ['…', str(v) || '판정 없음', 'soft'];
    return chip(`${icon} ${label}`, `vd vd-${cls}`);
  }
  function jumpToLine(card, line) {
    const li = card.querySelector(`.game-lines li[data-ln="${Number(line)}"]`);
    if (!li) return;
    li.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
    li.classList.remove('line-hl');
    void li.offsetWidth;   // 같은 줄을 다시 눌러도 강조가 다시 보이게
    li.classList.add('line-hl');
    setTimeout(() => li.classList.remove('line-hl'), 2400);
  }
  function verdictItem(v, ents, card, nLines) {
    const line = num(v && v.line);
    const canJump = line !== null && line >= 0 && line < nLines;
    return h('li', { class: 'gv' },
      verdictChip(v && v.verdict),
      h('span', { class: 'gv-claim' }, rich(str(v && v.claim), ents, refCompact)),
      h('span', { class: 'gv-meta' },
        `기준: ${BASIS[v && v.basis] || str(v && v.basis) || '없음'}`,
        v && v._n > 1 ? h('span', { class: 'gv-n', title: `확인한 주장: ${arr(v._what).join(', ')}` }, ` · 주장 ${v._n}개`) : null,
        canJump ? h('button', {
          type: 'button', class: 'btn btn-ghost btn-sm gv-jump', title: '게임으로 전달한 요약에서 이 줄을 강조합니다',
          on: { click: () => jumpToLine(card, line) },
        }, `${line + 1}번째 줄 보기`) : (line !== null ? ` (${line + 1}번째 줄)` : null)));
  }
  // 같은 문장의 주장(엔티티, 좌표, 숫자 등)은 한 줄로 묶는다. 한 문장이 여러 주장을 가져도 같은 문장이 항목으로 여러 번 보이지 않는다.
  // 묶음의 판정은 가장 나쁜 쪽(모순 > 근거 없음 > 근거 있음)이고, 주장 수와 각 주장의 대상은 칩과 툴팁으로 보인다.
  const VERDICT_ORDER = ['contradicted', 'unsupported', 'supported'];
  function groupVerdicts(list) {
    const groups = new Map();
    for (const v of list) {
      const key = `${num(v.line)}:${num(v.sent)}:${str(v.sentence || v.claim)}`;
      let g = groups.get(key);
      if (!g) { g = { first: v, items: [], worst: v }; groups.set(key, g); }
      g.items.push(v);
      if (VERDICT_ORDER.indexOf(v.verdict) < VERDICT_ORDER.indexOf(g.worst.verdict)) g.worst = v;
    }
    return [...groups.values()].map((g) => ({ ...g.worst, _n: g.items.length,
      _what: [...new Set(g.items.map((x) => str(x.entity || x.span)).filter(Boolean))] }));
  }
  function groundingCard(rec, ents, card) {
    const g = rec.grounding;
    if (!g || typeof g !== 'object') return null;
    const r = grRatio(g);
    const nLines = arr(rec.lines).length;
    const vs = arr(g.verdicts).filter((v) => v && typeof v === 'object');
    const mainRaw = vs.filter((v) => VERDICT_ORDER.includes(v.verdict));
    const main = groupVerdicts(mainRaw).sort((a, b) => VERDICT_ORDER.indexOf(a.verdict) - VERDICT_ORDER.indexOf(b.verdict));
    const rest = vs.filter((v) => !mainRaw.includes(v));
    const con = num(g.n_contradicted) || 0;
    const bar = svg('svg', { class: 'grbar', viewBox: '0 0 100 8', preserveAspectRatio: 'none', role: 'img',
      'aria-label': r === null ? '근거 문장 비율 없음' : `근거 문장 비율 ${pct(r)}` },
    svg('rect', { x: 0, y: 0, width: 100, height: 8, class: 'grbar-track' }),
    r !== null ? svg('rect', { x: 0, y: 0, width: Math.max(0.5, r * 100), height: 8, class: `grbar-fill${con ? ' grbar-bad' : ''}` }) : null);
    const ev = arr(rec.evidence_index).filter((e) => e && typeof e === 'object');
    return h('section', { class: `grcard${con ? ' grcard-bad' : ''}`, 'aria-label': '근거 검증' },
      h('div', { class: 'grhead' },
        h('h3', { class: 'block-title' }, '근거 검증'),
        h('span', { class: 'chip plain' }, '관찰용 (답변에 반영 안 함)')),
      h('p', { class: 'grnote' }, '이 값은 근거 문장 비율이며 정답률이 아닙니다(누락과 대상 혼동은 잡지 못함).'),
      h('div', { class: 'grratio' },
        h('span', { class: 'grratio-num' }, r === null ? '-' : pct(r)),
        h('span', { class: 'muted' }, ` 근거 문장 비율 (주장 ${num(g.n_claims) ?? '-'}개 중 근거 있음 ${num(g.n_supported) ?? '-'}개)`)),
      bar,
      h('div', { class: 'chips' },
        chip(`✓ 근거 있음 ${num(g.n_supported) ?? 0}`, 'vd vd-ok'),
        chip(`? 근거 없음 ${num(g.n_unsupported) ?? 0}`, 'vd vd-none'),
        chip(`✕ 모순 ${con}`, con ? 'vd vd-bad' : 'vd vd-soft'),
        num(g.ms) !== null ? chip(`검증 ${fmtMs(g.ms)}`, 'plain') : null),
      main.length ? h('ul', { class: 'gvlist' }, main.map((v) => verdictItem(v, ents, card, nLines))) : null,
      rest.length ? h('details', { class: 'gvrest' },
        h('summary', null, `그 밖의 판정 ${rest.length}건 (의견, 일반 상식, 확인 불가)`),
        h('ul', { class: 'gvlist' }, rest.map((v) => verdictItem(v, ents, card, nLines)))) : null,
      ev.length ? h('details', { class: 'gvrest' },
        h('summary', null, `검증에 쓴 증거 ${ev.length}종`),
        h('div', { class: 'table-wrap' }, h('table', { class: 'rtable evtable' },
          h('thead', null, h('tr', null, ['도구', '크기', '건수'].map((c) => h('th', { scope: 'col' }, c)))),
          h('tbody', null, ev.map((e) => h('tr', null,
            h('th', { scope: 'row', title: str(e.tool) || null }, toolLabel(e.tool)),
            h('td', { class: 'num' }, fmtBytes(num(e.bytes))),
            h('td', { class: 'num' }, num(e.n) !== null ? `${e.n}건` : '-'))))))) : null);
  }
  function grChip(q) {
    const g = q && q.gr;
    const r = grRatio(g);
    if (r === null) return null;
    const c = num(g.c) || 0;
    return chip(c ? `⚠ 근거 ${pct(r)}, 모순 ${c}` : `근거 ${pct(r)}`, c ? 'grchip grchip-bad' : 'grchip',
      '근거 문장 비율(관찰용, 정답률 아님)');
  }

  // 게임으로 보낸 줄의 구조: 단락 요점 줄("[소제목] 요점"), 번호 항목("1) ", "2. "), 나열 항목("· ", "- "), 그 밖의 문장.
  // 답변 줄은 문장과 목록이 섞여 있으므로 줄 번호 칸을 따로 두지 않고 줄마다 제 표지만 보인다. 원문은 바꾸지 않는다.
  // 하위 항목은 줄 머리 '>' 개수가 단계다(백엔드 lines_clean.normalize_indent 표준형, 최대 2단계). 걷어 내고 level 로 돌려준다.
  function splitLevel(text) {
    const t = str(text);
    const m = /^(>+)((?:\d{1,2}\)|·).*)$/s.exec(t);   // 바로 뒤에 표준 표지가 올 때만 단계(`>= 10` 같은 문장은 그대로)
    return m ? { level: Math.min(m[1].length, 2), text: m[2] } : { level: 0, text: t };
  }
  const STATUS_LABELS = new Set(['진행 중', '완료', '완료 가능', '받을 수 있음', '지금 받을 수 있음', '받을 수 없음', '대기', '레벨이 모자라 대기', '선행 필요', '불가']);   // 애드온 A.STATUS_LABELS 와 같게 유지
  function lineKind(text) {
    const { level, text: t } = splitLevel(text);
    let m = /^\s*(\d{1,2})[.)]\s+(.*)$/s.exec(t);
    if (m) return { kind: 'ol', mark: `${m[1]}.`, body: m[2], level };
    m = /^\s*[·•\-*]\s+(.*)$/s.exec(t);
    if (m) return { kind: 'ul', mark: '·', body: m[1], level };
    m = /^\s*\[([^\]\r\n]{1,24})\]\s*(.*)$/s.exec(t);
    if (m && !m[2].startsWith('{') && !STATUS_LABELS.has(m[1])) return { kind: 'head', label: m[1], body: m[2], level: 0 };   // 상태 표지('[진행 중] {q:1}')는 머리말이 아니다(애드온 Wrap.lua 와 같은 규칙)
    return { kind: 'p', body: t, level };
  }

  function gameBox(lines, ents) {
    const ls = arr(lines);
    const ol = h('ol', { class: 'game-lines' });
    if (!ls.length) ol.appendChild(h('li', { class: 'game-empty' }, '아직 게임으로 보낸 줄이 없습니다'));
    ls.forEach((l, i) => {
      const k = lineKind(l);
      const body = rich(k.body, ents, refGame);
      let li;
      if (k.kind === 'ol' || k.kind === 'ul') {
        li = h('li', { class: `gl gl-${k.kind} gl-lv${k.level}`, 'data-ln': String(i) }, h('span', { class: 'gl-mark', 'aria-hidden': 'true' }, k.mark), h('span', null, body));
      } else if (k.kind === 'head') {
        li = h('li', { class: 'gl gl-head', 'data-ln': String(i) }, h('span', { class: 'gl-label' }, k.label), h('span', null, body));
      } else {
        li = h('li', { class: 'gl gl-p', 'data-ln': String(i) }, h('span', null, body));
      }
      ol.appendChild(li);
    });
    ol.setAttribute('tabindex', '0');
    ol.setAttribute('aria-label', `게임으로 전달한 요약 ${ls.length}줄`);
    return h('figure', { class: 'game-box' },
      h('figcaption', { class: 'game-cap' }, ls.length > 3 ? `게임으로 전달한 요약 (${ls.length}줄)` : '게임으로 전달한 요약'), ol);
  }

  function sectionCards(sections, ents) {
    const secs = arr(sections).filter((s) => s && (s.heading || arr(s.items).length));
    if (!secs.length) return null;
    const wrap = h('div', { class: 'sections' });
    for (const s of secs) {
      const items = arr(s.items);
      const ul = h('ul', { class: `items ${items.length > 4 ? 'items-2col' : ''}`.trim() });
      items.forEach((it) => ul.appendChild(h('li', null, rich(it, ents))));
      wrap.appendChild(h('article', { class: `sec ${items.length > 4 ? 'sec-wide' : ''}`.trim() },
        h('h3', { class: 'sec-title' }, s.heading ? rich(s.heading, ents) : '내용'), ul));
    }
    return wrap;
  }

  function reportTable(t, ents) {
    if (!t || !arr(t.columns).length) return null;
    const cols = arr(t.columns);
    const thead = h('thead', null, h('tr', null, cols.map((c) => h('th', { scope: 'col' }, plain(c, ents)))));
    const tbody = h('tbody', null, arr(t.rows).map((r) => h('tr', null,
      cols.map((_, i) => h(i === 0 ? 'th' : 'td', i === 0 ? { scope: 'row' } : null, rich(arr(r)[i], ents))))));
    return h('div', { class: 'block' },
      t.title ? h('h3', { class: 'block-title' }, rich(t.title, ents)) : null,
      h('div', { class: 'table-wrap', tabindex: '0', role: 'region', 'aria-label': plain(t.title, ents) || '표' },
        h('table', { class: 'rtable' }, thead, tbody)));
  }

  // 참조 목록: entities 표(종류, 아이콘, 이름, 값, 위치(NPC만), wowdb 링크)
  function refList(ents) {
    const list = ents && typeof ents === 'object'
      ? Object.values(ents).filter((e) => e && KIND[e.k] && num(Number(e.id)) !== null) : [];
    if (!list.length) return null;
    const order = { s: 0, q: 1, g: 2, i: 3 };
    list.sort((a, b) => order[a.k] - order[b.k]);
    const tbody = h('tbody', null, list.map((e) => {
      const vals = e.k === 'g' ? npcValues(e, true) : entValues(e, e.k);
      if (e.k === 'q' && num(e.min) !== null) vals.push(`최소 Lv ${e.min}`);
      const url = wowdbUrl(e);
      return h('tr', null,
        h('td', null, h('span', { class: `ref-kind ref-kind-${e.k}` }, KIND[e.k])),
        h('td', { class: 'ref-ic-cell' }, iconBox(e, e.k, 24)),
        h('th', { scope: 'row', class: `ref-${e.k}` }, h('span', { class: 'ref-name' }, entName(e, e.k, e.id))),
        h('td', null, vals.map((v) => h('span', { class: 'ref-val' }, v))),
        h('td', { class: 'ref-loc' }, e.k === 'g' ? `${str(e.loc) === 'entrance' && entLocation(e) ? '입구 ' : ''}${entLocation(e)}` : ''),
        h('td', null, url ? h('a', { href: url, target: '_blank', rel: 'noopener noreferrer' }, 'wowdb에서 보기') : ''));
    }));
    return h('div', { class: 'block' },
      h('h3', { class: 'block-title' }, '참조 목록'),
      h('div', { class: 'table-wrap', tabindex: '0', role: 'region', 'aria-label': '참조 목록' },
        h('table', { class: 'rtable reftable' },
          h('thead', null, h('tr', null, ['종류', '아이콘', '이름', '값', '위치', '링크'].map((c) => h('th', { scope: 'col' }, c)))),
          tbody)));
  }

  function caveatBox(caveats, ents) {
    const cs = arr(caveats).filter(Boolean);
    if (!cs.length) return null;
    return h('aside', { class: 'caveat', 'aria-label': '주의점' },
      h('h3', { class: 'caveat-title' }, h('span', { 'aria-hidden': 'true' }, '⚠ '), '주의점'),
      h('ul', null, cs.map((c) => h('li', null, rich(c, ents)))));
  }

  function sourceList(sources) {
    const ss = arr(sources).filter((s) => s && (s.url || s.title));
    if (!ss.length) return null;
    const ul = h('ul', { class: 'sources' });
    for (const s of ss) {
      const url = safeUrl(s.url);
      const domain = url ? url.hostname.replace(/^www\./, '') : '링크 없음';
      const title = str(s.title) || (url ? url.href : '제목 없음');
      ul.appendChild(h('li', { class: 'source' },
        chip(domain, url ? 'domain' : 'domain domain-none'),
        url ? h('a', { href: url.href, target: '_blank', rel: 'noopener noreferrer' }, title)
          : h('span', { class: 'muted' }, title)));
    }
    return h('div', { class: 'block' }, h('h3', { class: 'block-title' }, '출처'), ul);
  }

  // @pure-start question  (test_dashboard.py 가 이 구간을 node 로 실행해 검사한다. DOM 을 쓰지 않는다)
  // 질문 상세 맨 위 "질문" 블록의 상태. 원문은 화면에 textContent 로만 넣는다(토큰·HTML 해석 없음).
  const QUESTION_PRESET = { hunt: '추천 사냥터', growth: '다음 레벨 성장' };   // 서비스 PRESET_NAMES 와 같은 이름
  const QUESTION_FOLD_LINES = 4;     // 이 줄 수를 넘으면 접고 "더 보기"
  const QUESTION_FOLD_CHARS = 240;   // 줄바꿈이 없어도 이 글자 수를 넘으면 접는다
  // rec: 합친 질의 레코드, loaded: 상세 응답을 받았는지(받기 전에는 "원문 없음"을 띄우지 않는다), missing: 상세가 404 였는지,
  // failed: 상세 요청이 오류(500, 연결 끊김)로 끝났는지(받기 전일 때만 의미가 있다)
  function questionView(rec, loaded, missing, failed) {
    const r = rec || {};
    const text = typeof r.question === 'string' ? r.question.replace(/\r\n?/g, '\n') : '';
    if (text.trim()) {
      const lines = text.split('\n').length;
      return { kind: 'text', text, src: 'record',
        fold: lines > QUESTION_FOLD_LINES || text.length > QUESTION_FOLD_CHARS };
    }
    if (!r.has_text && QUESTION_PRESET[r.intent]) return { kind: 'preset', text: QUESTION_PRESET[r.intent], src: 'preset', fold: false };
    if (!loaded && failed) return { kind: 'failed', text: '질문을 불러오지 못했습니다. 잠시 뒤 다시 시도합니다.', src: '', fold: false };
    if (!loaded) return { kind: 'loading', text: '', src: '', fold: false };
    const why = missing ? '서비스에 이 질의의 상세가 남아 있지 않아 원문을 볼 수 없습니다.' : '이 질의는 원문이 저장되지 않았습니다.';
    return { kind: 'missing', text: why, src: '', fold: false };
  }
  // 보고서 제목이 질문과 사실상 같은지(공백·문장부호·대소문자 무시). 같으면 화면은 제목을 생략한다(같은 말을 두 번 쓰지 않음).
  function sameQuestion(a, b) {
    const f = (s) => String(s || '').replace(/[\s?!.,~…'"]+/g, '').toLowerCase();
    return !!f(a) && f(a) === f(b);
  }
  // 재시작 전 기록(restored) 안내문
  const RESTORED_NOTE = '서비스 재시작 전 기록입니다. 보고서 본문은 보관하지 않고 줄, 구간, 비용, 로그를 남깁니다. 질문 원문은 기록에 있을 때만 보입니다.';
  // @pure-end question

  function questionBlock(rec, qid) {
    const d = S.details.get(qid);
    const v = questionView(rec, !!d, !!(d && d.missing), S.detailFail.has(qid));
    if (v.kind === 'loading') {
      return h('section', { class: 'q-orig q-orig-wait', 'aria-label': '질문 원문' },
        h('div', { class: 'q-orig-label' }, '질문'),
        h('p', { class: 'q-orig-text' }, '질문을 불러오는 중입니다.'));
    }
    if (v.kind === 'missing' || v.kind === 'failed') {
      return h('section', { class: 'q-orig q-orig-none', 'aria-label': '질문 원문' },
        h('div', { class: 'q-orig-label' }, '질문'),
        h('p', { class: 'q-orig-text' }, v.text));
    }
    const open = S.qOpen.has(qid);
    const text = h('p', { class: `q-orig-text${v.fold && !open ? ' q-orig-folded' : ''}` }, v.text);   // h()는 문자열을 텍스트 노드로 넣는다
    const label = v.kind === 'preset' ? '질문 (버튼)' : '질문';
    const sec = h('section', { class: `q-orig${v.kind === 'preset' ? ' q-orig-preset' : ''}`, 'aria-label': '질문 원문' },
      h('div', { class: 'q-orig-label' }, label), text);
    if (v.fold) {
      const btn = h('button', { type: 'button', class: 'btn btn-ghost btn-sm q-orig-more', 'aria-expanded': open ? 'true' : 'false' }, open ? '접기' : '더 보기');
      btn.addEventListener('click', () => {
        if (S.qOpen.has(qid)) S.qOpen.delete(qid); else S.qOpen.add(qid);
        const now = S.qOpen.has(qid);
        text.classList.toggle('q-orig-folded', !now);
        btn.textContent = now ? '접기' : '더 보기';
        btn.setAttribute('aria-expanded', now ? 'true' : 'false');
      });
      sec.appendChild(btn);
    }
    return sec;
  }

  function contextFold(rec) {
    const c = str(rec.context);
    if (!c) return null;
    const det = h('details', { class: 'ctx' },
      h('summary', null, '질문과 함께 전달된 정보'),
      h('dl', null, h('dt', null, '함께 전달된 정보'), h('dd', null, c)));
    if (S.ctxOpen.has(rec.qid)) det.open = true;
    det.addEventListener('toggle', () => {
      if (det.open) S.ctxOpen.add(rec.qid); else S.ctxOpen.delete(rec.qid);
    });
    return det;
  }

  function renderReport() {
    const body = panels.report.body;
    const qid = currentQid();
    clear(body);
    if (!qid) {
      body.appendChild(h('div', { class: 'empty' },
        h('p', { class: 'empty-title' }, '아직 질문이 없습니다'),
        h('p', null, '게임 애드온에서 질문하면 여기에 질문 상세가 나타납니다. 처리 단계도 함께 보입니다.')));
      return;
    }
    ensureDetail(qid);
    const rec = merged(qid);
    curZone = str(rec.zone);     // 위치 아이콘 옆에 지역 이름을 쓸지(현재 지역과 다를 때만) 정하는 기준
    const report = rec.report && typeof rec.report === 'object' ? rec.report : null;
    const done = rec.status === 'done' || rec.status === 'error';
    const card = h('article', { class: 'report' });

    card.appendChild(questionBlock(rec, qid));   // 사용자가 실제로 입력한 질문이 맨 위(제목은 모델이 붙인 요약)
    if (!done) card.appendChild(progressBar(rec, true));
    if (rec.conf === 'low') {
      card.appendChild(h('div', { class: 'banner-low', role: 'note' },
        h('span', { 'aria-hidden': 'true' }, '○ '),
        '근거가 약합니다. 인게임에서 직접 확인한 뒤 따르세요.'));
    }

    const ents = rec.entities && typeof rec.entities === 'object' ? rec.entities : null;
    const lvl = num(rec.level) !== null ? `${rec.level}레벨` : '';
    const where = [str(rec.zone), lvl, className(rec.class)].filter(Boolean).join(' ');
    // 제목은 모델이 붙인 요약(없으면 의도 이름). 맨 위 질문과 사실상 같으면 같은 말을 두 번 쓰지 않게 제목을 뺀다.
    const titleText = report && report.title ? report.title : INTENT_TITLE[rec.intent] || '질문';
    const qv = questionView(rec, true, false, false);
    const dupTitle = (qv.kind === 'text' || qv.kind === 'preset') && sameQuestion(plain(titleText, ents), qv.text);
    card.appendChild(h('header', { class: 'r-head' },
      dupTitle ? null : h('h2', { class: 'r-title', title: report && report.title ? '답변 요약 제목' : null },
        report && report.title ? rich(report.title, ents, refCompact) : titleText),
      h('div', { class: 'chips' },
        idChip(rec.qid, false), pgBadge(rec.qid),
        chip(INTENT[rec.intent] || str(rec.intent) || '질문', 'intent'),
        done ? null : statusChip(rec.status, rec.qid),
        confChip(rec.conf),
        rec.cached ? chip('저장된 답', 'cache', '이미 저장된 답을 다시 사용했습니다') : null,
        demotedChip(rec), limitChip(rec, false), deepMissChip(rec, false), stallChips(rec, false), heartbeatChip(rec),
        planChip(rec),
        rec.local_only ? chip('로컬만으로 답함', 'plain', '사전 조회가 충분해 웹과 wowdb 없이 로컬 자료로만 답했습니다') : null,
        num(rec.cost_usd) !== null ? chip(`${rec.cost_estimated ? '≈' : ''}${fmtUsd(rec.cost_usd)}`, 'plain', rec.cost_estimated ? '비용(토큰 사용량으로 추정)' : '비용') : null,
        rec.cost_unknown && num(rec.cost_usd) === null ? chip('비용 모름', 'plain', 'CLI 결과 전에 끝내 비용을 받지 못했고 추정도 못 했습니다(0원 아님)') : null,
        num(rec.ms) !== null ? chip(fmtMs(rec.ms), 'plain', '소요 시간') : null,
        where ? chip(where, 'plain') : null,
        num(rec.t_recv) !== null ? chip(`${fmtHM(rec.t_recv)} 접수`, 'plain') : null)));

    append(card, [pipelineFlow(rec), progressTimeline(rec), limitsBlock(rec), factsCard(rec, ents), answersTimeline(rec, ents)]);
    const headline = str((report && report.headline) || rec.headline);
    if (headline) card.appendChild(h('p', { class: 'headline' }, rich(headline, ents, refCompact)));
    else if (!done) card.appendChild(h('p', { class: 'headline headline-wait' }, '조사가 끝나면 한 줄 요약이 여기에 나옵니다.'));

    if (rec.status === 'error') {
      card.appendChild(h('div', { class: 'err-box', role: 'alert' },
        h('strong', null, '✕ 처리하지 못했습니다. '), errText(rec.err),
        rec.err ? h('span', { class: 'err-code' }, ` (${str(rec.err)})`) : null));
    }

    if (arr(rec.lines).length || done) card.appendChild(gameBox(rec.lines, ents));
    append(card, [groundingCard(rec, ents, card)]);
    if (report) {
      append(card, [sectionCards(report.sections, ents), reportTable(report.table, ents),
        caveatBox(report.caveats, ents)]);
    }
    append(card, [refList(ents)]);
    if (rec.restored) {
      card.appendChild(h('p', { class: 'muted note' },
        RESTORED_NOTE));
    } else if (!report && rec.status === 'done' && (!S.details.get(qid) || S.details.get(qid).missing)) {
      const d = S.details.get(qid);
      card.appendChild(h('p', { class: 'muted note' }, d && d.missing
        ? '서비스에 상세가 남아 있지 않습니다(서비스 재시작 또는 보관 한도 초과). 게임 요약만 볼 수 있습니다.'
        : '질문 상세를 불러오는 중입니다.'));
    }
    append(card, [sourceList(rec.sources)]);
    if (done) card.appendChild(progressBar(rec, false));
    append(card, [contextFold(rec)]);
    body.appendChild(card);
  }

  // ------------------------------------------------------------------ queries 보기
  function renderQueries() {
    const p = panels.queries;
    const body = p.body;
    const prevScroll = body.scrollTop;
    clear(body);
    const rows = [...S.queries.values()].sort((a, b) => (b.t_recv || 0) - (a.t_recv || 0)).slice(0, 200);
    p.count.textContent = `${rows.length}건`;
    if (!rows.length) {
      body.appendChild(h('div', { class: 'empty' }, h('p', null, '아직 기록된 질문이 없습니다.')));
      return;
    }
    const cur = currentQid();
    // 핵심 한 줄에 참조 토큰이 있으면 이름을 알기 위해 상세를 받아 둔다(최근 30건, 한 번씩)
    for (const q of rows.slice(0, 30)) {
      if ((q.status === 'done' || q.status === 'error') && !S.details.has(q.qid) && HAS_TOKEN_RE.test(str(q.headline))) {
        ensureDetail(q.qid);
      }
    }
    const heads =['시각', '질문 유형', '지역/레벨', '상태', '신뢰도', '비용', '시간', '저장된 답', '한 줄 요약', ''];
    const table = h('table', { class: 'qtable' },
      h('thead', null, h('tr', null, heads.map((x, i) => h('th', { scope: 'col', class: `c${i}` }, x)))));
    const tb = h('tbody');
    for (const q of rows) {
      const tr = h('tr', {
        tabindex: '0', class: q.qid === cur ? 'sel' : null,
        'aria-selected': q.qid === cur ? 'true' : 'false',
        title: '눌러서 이 질문의 상세를 봅니다',
      });
      const open = () => pickFromHistory(q.qid);
      tr.addEventListener('click', open);
      tr.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); open(); } });
      const lvl = num(q.level) !== null ? `${q.level}레벨` : '';
      const where = [str(q.zone), lvl].filter(Boolean).join(' ') || '-';
      append(tr, [
        h('td', { class: 'c0 num' }, fmtHM(q.t_recv), idChip(q.qid, true)),
        h('td', { class: 'c1' }, intentName(q.intent) || '-', pgBadge(q.qid)),
        h('td', { class: 'c2' }, where),
        h('td', { class: 'c3' }, statusChip(q.status, q.qid), limitChip(q, true), deepMissChip(q, true), demotedChip(q) ? chip('⇩ 신뢰도 강등', 'demoted') : null,
          stallChips(q, true),
          q.status !== 'done' && q.status !== 'error' && progOf(q.qid).cur
            ? h('div', { class: 'qstep' }, `단계: ${str(progOf(q.qid).cur.label)}`,
              progOf(q.qid).stall ? h('span', { class: 'qstall' }, ` (응답 대기: ${toolText(progOf(q.qid).stall)})`) : null) : null),
        h('td', { class: 'c4' }, confChip(q.conf) || '-', grChip(q)),
        h('td', { class: 'c5 num' }, fmtUsd(q.cost_usd)),
        h('td', { class: 'c6 num' }, fmtMs(q.ms)),
        h('td', { class: 'c7' }, q.cached ? '저장된 답' : ''),
        h('td', { class: 'c8 hl' }, plain(q.headline) || (q.status === 'error' ? errText(q.err) : '')),
        h('td', { class: 'c9' }, h('button', {
          type: 'button', class: 'btn btn-ghost btn-sm', title: '이 질문의 상세를 새 창으로 엽니다',
          on: {
            click: (e) => {
              e.stopPropagation();
              window.open(`${location.pathname}?view=report&qid=${encodeURIComponent(q.qid)}`, '_blank',
                'popup,width=520,height=720');
            },
          },
        }, '새 창으로 열기')),
      ]);
      tb.appendChild(tr);
    }
    table.appendChild(tb);
    body.appendChild(h('div', { class: 'table-wrap' }, table));
    body.scrollTop = prevScroll;
  }

  // ------------------------------------------------------------------ console 보기
  const logBuffer = [];
  function consoleEmpty() { return h('li', { class: 'log-empty' }, '새 질문이 들어오면 접수, 단계, 완료가 한 줄씩 쌓입니다.'); }
  function logRow(l) {
    return h('li', { class: `log log-${l.level}` },
      h('time', { class: 'log-t' }, fmtClock(l.t)),
      h('span', { class: 'log-lv' }, LEVEL[l.level]),
      h('span', { class: 'log-src' }, l.src),
      h('span', { class: 'log-msg' }, l.msg));
  }
  function pushLog(l) {
    logBuffer.push(l);
    if (logBuffer.length > MAX_LOG) logBuffer.shift();
    const p = panels.console;
    if (!p) return;
    const empty = p.list.querySelector('.log-empty');
    if (empty) empty.remove();
    p.list.appendChild(logRow(l));
    while (p.list.childElementCount > MAX_LOG) p.list.removeChild(p.list.firstElementChild);
    if (!S.consolePaused) p.body.scrollTop = p.body.scrollHeight;
  }
  function onConsoleScroll() {
    const b = panels.console.body;
    const atBottom = b.scrollHeight - b.scrollTop - b.clientHeight < 24;
    S.consolePaused = !atBottom;
    panels.console.resume.hidden = atBottom;
  }
  function resumeConsole() {
    S.consolePaused = false;
    panels.console.resume.hidden = true;
    panels.console.body.scrollTop = panels.console.body.scrollHeight;
  }
  function clearConsole() {
    logBuffer.length = 0;
    clear(panels.console.list);
    panels.console.list.appendChild(consoleEmpty());
    resumeConsole();
  }

  // ------------------------------------------------------------------ stats 보기
  function tile(label, value, sub, tip) {
    return h('div', { class: 'tile', title: tip || null },
      h('div', { class: 'tile-v' }, value),
      h('div', { class: 'tile-l' }, label),
      sub ? h('div', { class: 'tile-s' }, sub) : null);
  }
  function percentile(xs, p) {
    if (!xs.length) return null;
    const s = [...xs].sort((a, b) => a - b);
    return s[Math.min(s.length - 1, Math.ceil(p * s.length) - 1)];
  }
  function intentBars(counts) {
    const entries = Object.entries(counts);
    const max = Math.max(1, ...entries.map(([, n]) => n));
    const rowH = 26;
    const W = 300;
    const labelW = 72;
    const g = svg('svg', {
      class: 'chart bars', viewBox: `0 0 ${W} ${entries.length * rowH}`, role: 'img',
      'aria-label': entries.map(([k, n]) => `${intentName(k) || k} ${n}건`).join(', '),
    });
    entries.forEach(([k, n], i) => {
      const y = i * rowH;
      const w = ((W - labelW - 36) * n) / max;
      g.appendChild(svg('text', { x: 0, y: y + 17, class: 'bar-label', text: INTENT[k] || k }));
      g.appendChild(svg('rect', { x: labelW, y: y + 5, width: W - labelW - 36, height: 16, rx: 3, class: 'bar-track' }));
      g.appendChild(svg('rect', { x: labelW, y: y + 5, width: Math.max(n ? 2 : 0, w), height: 16, rx: 3, class: `bar bar-${k}` }));
      g.appendChild(svg('text', { x: W, y: y + 17, class: 'bar-value', 'text-anchor': 'end', text: `${n}` }));
    });
    return g;
  }
  function sparkline(vals) {
    const W = 300;
    const H = 64;
    const P = 4;
    const max = Math.max(...vals);
    const min = Math.min(...vals);
    const span = max - min || 1;
    const pts = vals.map((v, i) => [
      P + (vals.length === 1 ? (W - 2 * P) / 2 : (i * (W - 2 * P)) / (vals.length - 1)),
      H - P - ((v - min) * (H - 2 * P)) / span,
    ]);
    const d = pts.map(([x, y], i) => `${i ? 'L' : 'M'}${x.toFixed(1)},${y.toFixed(1)}`).join(' ');
    const area = `${d} L${pts[pts.length - 1][0].toFixed(1)},${H - P} L${pts[0][0].toFixed(1)},${H - P} Z`;
    const last = pts[pts.length - 1];
    return svg('svg', {
      class: 'chart spark', viewBox: `0 0 ${W} ${H}`, preserveAspectRatio: 'none', role: 'img',
      'aria-label': `최근 ${vals.length}건 응답 시간, 최소 ${fmtMs(min)}, 최대 ${fmtMs(max)}`,
    },
    svg('path', { d: area, class: 'spark-area' }),
    svg('path', { d, class: 'spark-line', 'vector-effect': 'non-scaling-stroke' }),
    svg('circle', { cx: last[0], cy: last[1], r: 3, class: 'spark-dot' }));
  }
  // 보관 정책(retention) 카드: /api/state.retention
  const RET_CAT = [['threads', '대화 메모리'], ['cache', '응답 캐시'], ['rpc', '게임 호출 캐시'], ['profiles', '플레이어 상태'], ['history', '질문 이력']];
  function retentionCard(st) {
    const r = st && st.retention;
    if (!r || typeof r !== 'object') return null;
    const off = r.enabled === false;
    const del = r.deleted && typeof r.deleted === 'object' ? r.deleted : {};
    const size = num(r.size_bytes);
    const sizeText = size === null ? '-' : size >= 1048576 ? `${(size / 1048576).toFixed(2)}MB` : `${(size / 1024).toFixed(1)}KB`;
    return h('div', { class: `block retention${off ? ' retention-off' : ''}` },
      h('h3', { class: 'block-title' }, '보관 정책 ', off ? chip('○ 꺼짐', 'stalled') : chip('● 켜짐', 'mst mst-fresh')),
      off ? h('p', { class: 'muted note' }, '보관 정리가 꺼져 있습니다(--no-retention). 오래된 데이터가 자동으로 지워지지 않습니다.') : null,
      h('dl', { class: 'kv' },
        h('dt', null, '마지막 실행'), h('dd', null, num(r.last_run) !== null ? `${ago(r.last_run)} (${fmtHM(r.last_run)})` : '-'),
        h('dt', null, '현재 저장 용량'), h('dd', null, sizeText),
        RET_CAT.map(([k, label]) => [h('dt', null, `${label} 삭제`), h('dd', null, num(del[k]) !== null ? `${del[k]}건` : '-')])));
  }
  function stallToolsOf(st) {
    const raw = st && st.stall && st.stall.tools;
    if (Array.isArray(raw)) return raw.filter((t) => t && t.tool);
    if (raw && typeof raw === 'object') return Object.entries(raw).map(([tool, v]) => Object.assign({ tool }, v));
    return [];
  }
  function stallTiles(st, askStall, askDone) {
    const sv = (st && st.salvage) || {};
    const stq = st && st.stall;
    const stalls = num(stq && stq.queries) ?? askStall;
    const total = num(stq && stq.total) ?? askDone;
    const attempts = num(sv.attempts);
    const rate = num(sv.rate) ?? (attempts ? (num(sv.count) || 0) / attempts : null);
    return [
      tile('멈춤 발생률', total ? `${Math.round((100 * stalls) / total)}%` : '-', total ? `${stalls} / ${total}건` : null),
      tile('수집 자료 정리 비율', rate !== null ? `${Math.round(rate * 100)}%` : '-', attempts ? `${num(sv.count) || 0} / ${attempts}건` : null),
      tile('수집 자료 정리 평균 시간', fmtMs(num(sv.avg_ms)), num(sv.count) ? `${sv.count}건` : null),
    ];
  }
  function stallToolTable(st) {
    const tools = stallToolsOf(st);
    if (!tools.length) return null;
    return h('div', { class: 'block' },
      h('h3', { class: 'block-title' }, '도구별 멈춤'),
      h('div', { class: 'table-wrap' }, h('table', { class: 'rtable tiertable' },
        h('thead', null, h('tr', null, ['도구', '호출 수', '멈춤 수', '비율'].map((c) => h('th', { scope: 'col' }, c)))),
        h('tbody', null, tools.map((t) => {
          const calls = num(t.calls);
          const stalls = num(t.stalls) || 0;
          const rate = num(t.rate) ?? (calls ? stalls / calls : null);
          return h('tr', { class: stalls ? 'stall-row' : null },
            h('th', { scope: 'row', title: str(t.tool) || null }, toolLabel(t.tool)),
            h('td', { class: 'num' }, calls !== null ? `${calls}회` : '-'),
            h('td', { class: 'num' }, stalls ? `⚠ ${stalls}회` : '0회'),
            h('td', { class: 'num' }, rate !== null ? `${Math.round(rate * 100)}%` : '-'));
        })))));
  }
  function tierTable(tierMs, ttfa) {
    const rows = [['빠른 답', tierMs.fast], ['자세한 답', tierMs.deep], ['첫 답까지', ttfa]];
    return h('div', { class: 'block' },
      h('h3', { class: 'block-title' }, '답 단계별 소요 시간'),
      h('div', { class: 'table-wrap' }, h('table', { class: 'rtable tiertable' },
        h('thead', null, h('tr', null, ['단계', '건수', '중앙값', '90% 이내'].map((c) => h('th', { scope: 'col' }, c)))),
        h('tbody', null, rows.map(([label, xs]) => h('tr', null,
          h('th', { scope: 'row' }, label),
          h('td', { class: 'num' }, `${xs.length}건`),
          h('td', { class: 'num' }, fmtMs(percentile(xs, 0.5))),
          h('td', { class: 'num' }, fmtMs(percentile(xs, 0.9)))))))));
  }
  function renderStats() {
    const body = panels.stats.body;
    clear(body);
    const st = S.state || {};
    const qs = [...S.queries.values()];
    const finished = qs.filter((q) => q.status === 'done' && !q.cached && num(q.ms) !== null)
      .sort((a, b) => (a.t_recv || 0) - (b.t_recv || 0));
    const ms = finished.map((q) => q.ms);
    const avg = ms.length ? ms.reduce((a, b) => a + b, 0) / ms.length : null;
    const p95 = percentile(ms, 0.95);
    const cache = st.cache || {};
    const lookups = (cache.hits || 0) + (cache.misses || 0);
    const hitRate = lookups ? `${Math.round((100 * (cache.hits || 0)) / lookups)}%` : '-';
    const cost = st.cost || {};
    const errors = qs.filter((q) => q.status === 'error').length;
    // 단계(tier)별 소요와 첫 답까지(TTFA). 답 타임라인이 없는 단일 답 질문은 완료 시간을 첫 답으로 본다(캐시 제외).
    const tierMs = { fast: [], deep: [] };
    const ttfa = [];
    for (const q of qs) {
      const as = answersOf(q.qid);
      for (const a of as) if (tierMs[a.tier] && num(a.ms) !== null) tierMs[a.tier].push(a.ms);
      const first = num(q.ttfa_ms) ?? (as.length ? Math.min(...as.map((a) => num(a.ms) ?? Infinity)) : null);
      if (first !== null && isFinite(first)) ttfa.push(first);
      else if (!as.length && q.status === 'done' && !q.cached && num(q.ms) !== null) ttfa.push(q.ms);
    }
    const ttfaMedian = percentile(ttfa, 0.5);
    // 첫 확인된 사실까지, 깊은 답(자유 질문 최종 답) 시간, 시간 초과율
    const ttff = [];
    const deepMs = [];
    let askDone = 0;
    let askTimeout = 0;
    let askStall = 0;
    const grRatios = [];
    const grMs = [];
    let grContra = 0;
    for (const q of qs) {
      const g = q.gr || (S.details.get(q.qid) || {}).grounding;
      if (!g) continue;
      const r = grRatio(g);
      if (r !== null) grRatios.push(r);
      grContra += num(g.c ?? g.n_contradicted) || 0;
      if (num(g.ms) !== null) grMs.push(g.ms);
    }
    const avgOf = (xs) => (xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : null);
    for (const q of qs) {
      const t = num(q.ttff_ms) ?? (PROG.get(q.qid) ? PROG.get(q.qid).ttff : null);
      if (t !== null) ttff.push(t);
      if (q.intent === 'ask' && !q.cached && (q.status === 'done' || q.status === 'error')) {
        askDone += 1;
        if (q.stall || arr(q.stall_events).length || q.err === 'stall') askStall += 1;
        if ((q.err === 'deep_timeout' || q.err === 'timeout') && !q.stall) askTimeout += 1;
        else if (q.status === 'done' && num(q.ms) !== null) {
          const deep = answersOf(q.qid).find((a) => a.tier === 'deep');
          deepMs.push(deep && num(deep.ms) !== null ? deep.ms : q.ms);
        }
      }
    }

    body.appendChild(h('div', { class: 'tiles' },
      tile('오늘 비용', fmtUsd(num(cost.today_usd)), num(cost.total_usd) !== null ? `누적 ${fmtUsd(cost.total_usd)}` : null),
      tile('질문 수', `${num(cost.count) ?? qs.length}건`, errors ? `오류 ${errors}건` : '오류 없음'),
      tile('저장된 답 재사용률', hitRate, lookups ? `${cache.hits || 0} / ${lookups}회` : null, '같은 질문에 이미 저장된 답을 다시 쓴 비율입니다'),
      tile('평균 응답', fmtMs(avg), ms.length ? `저장된 답 제외 ${ms.length}건` : null),
      tile('응답 시간 95번째 백분위', fmtMs(p95), null, '전체 응답의 95%가 이 시간 안에 끝났습니다(p95)'),
      tile('첫 답까지 걸린 시간', fmtMs(ttfaMedian), ttfa.length ? `중앙값, ${ttfa.length}건` : null, '질문을 받은 뒤 빠른 답 또는 자세한 답이 처음 도착하기까지의 중앙값입니다'),
      tile('첫 확인 사실까지', fmtMs(percentile(ttff, 0.5)), ttff.length ? `중앙값, ${ttff.length}건` : null),
      tile('자세한 답 소요 시간', deepMs.length ? `${fmtMs(percentile(deepMs, 0.5))} / ${fmtMs(percentile(deepMs, 0.9))}` : '-',
        deepMs.length ? `중앙값 / 90% 이내, 자유 질문 ${deepMs.length}건` : null, '중앙값(p50)과 전체의 90%가 끝난 시간(p90)'),
      tile('시간 초과율', askDone ? `${Math.round((100 * askTimeout) / askDone)}%` : '-',
        askDone ? `${askTimeout} / ${askDone}건 (멈춤 ${askStall}건 별도)` : null),
      stallTiles(st, askStall, askDone),
      tile('근거 문장 비율 평균', grRatios.length ? pct(avgOf(grRatios)) : '-', grRatios.length ? `관찰용, ${grRatios.length}건` : null),
      tile('모순 건수', grRatios.length ? `${grContra}건` : '-', null),
      tile('근거 검증 평균 시간', fmtMs(avgOf(grMs)), grMs.length ? `${grMs.length}건` : null)));
    body.appendChild(tierTable(tierMs, ttfa));
    append(body, [stallToolTable(st), retentionCard(st)]);

    const counts = { hunt: 0, growth: 0, ask: 0 };
    for (const q of qs) if (q.intent) counts[q.intent] = (counts[q.intent] || 0) + 1;
    body.appendChild(h('div', { class: 'block' }, h('h3', { class: 'block-title' }, '질문 유형별 건수'), intentBars(counts)));

    const recent = ms.slice(-30);
    body.appendChild(h('div', { class: 'block' },
      h('h3', { class: 'block-title' }, '응답 시간 추이'),
      recent.length >= 2
        ? h('div', { class: 'spark-wrap' }, sparkline(recent),
          h('div', { class: 'spark-axis' },
            h('span', null, `최근 ${recent.length}건`), h('span', null, `마지막 ${fmtMs(recent[recent.length - 1])}`)))
        : h('p', { class: 'muted' }, '저장된 답이 아닌 완료 질문이 두 건 이상 쌓이면 추이를 그립니다.')));

    const sess = st.session || {};
    const total = num(sess.slots_total);
    let left = num(sess.slots_left);
    if (left === null && total !== null && num(sess.slots_used) !== null) left = Math.max(0, total - sess.slots_used);
    const slotItems = [];
    for (const row of addonLinkModel(st).rows) slotItems.push(row);   // 맨 위: 게임 애드온 연결 상태
    if (total !== null) slotItems.push(['슬롯 전체', `${total}칸`]);
    if (left !== null) slotItems.push(['남은 슬롯', `${left}칸`]);
    if (sess.sid6) slotItems.push(['세션', str(sess.sid6)]);
    if (sess.build) slotItems.push(['빌드', str(sess.build)]);
    const lg = st.log || {};
    if (num(lg.frames) !== null) slotItems.push(['받은 신호(프레임)', `${lg.frames}`]);
    if (num(lg.last_frame_age_s) !== null) slotItems.push(['마지막 신호 수신', `${fmtDur(lg.last_frame_age_s)} 전`]);
    if (num(cache.entries) !== null) slotItems.push(['저장된 답 개수', `${cache.entries}개`]);
    if (num(st.uptime_s) !== null) slotItems.push(['서비스 가동 시간', fmtDur(st.uptime_s)]);

    const block = h('div', { class: 'block' }, h('h3', { class: 'block-title', title: '게임 애드온과의 연결 상태, 게임으로 답을 보낼 때 쓰는 슬롯의 사용 현황과 현재 세션 정보입니다' }, '게임 연결과 슬롯'));
    if (total !== null && left !== null && total > 0) {
      const used = Math.min(1, Math.max(0, (total - left) / total));
      const W = 300;
      block.appendChild(svg('svg', {
        class: 'chart meter', viewBox: `0 0 ${W} 14`, preserveAspectRatio: 'none', role: 'img',
        'aria-label': `슬롯 ${total}칸 중 ${left}칸 남음`,
      },
      svg('rect', { x: 0, y: 0, width: W, height: 14, rx: 4, class: 'bar-track' }),
      svg('rect', { x: 0, y: 0, width: Math.max(2, W * used), height: 14, rx: 4, class: 'bar meter-fill' })));
    }
    block.appendChild(h('dl', { class: 'kv' }, slotItems.map(([k, v]) => [h('dt', null, k), h('dd', null, v)])));
    if (!slotItems.length) block.appendChild(h('p', { class: 'muted' }, '서비스 상태를 기다리는 중입니다.'));
    body.appendChild(block);
  }

  // ------------------------------------------------------------------ memory 보기 (docs/11 17.8)
  // 읽기 전용. /api/profiles, /api/profile/<pid>, /api/profile/<pid>/<cat>?limit=50. pid 는 앞 4자만 보인다.
  const CAT_TTL = { quests: 600, equipment: 600, stats: 600, skills: 1800 };   // 초. 나머지는 이벤트 기반(시간으로 오래됨 판정 안 함)
  const SLOT_NAME = {
    1: '머리', 2: '목', 3: '어깨', 4: '셔츠', 5: '가슴', 6: '허리', 7: '다리', 8: '발', 9: '손목', 10: '손',
    11: '반지 1', 12: '반지 2', 13: '장신구 1', 14: '장신구 2', 15: '등', 16: '주무기', 17: '보조무기', 18: '원거리', 19: '휘장',
  };
  const FIELD_NAME = {
    name: '이름', rank: '숙련', max: '최대', kind: '종류', id: 'ID', str: '힘', agi: '민첩', sta: '체력', int: '지능',
    spi: '정신', ap: '공격력', armor: '방어도', hp: '최대 생명력', power: '최대 자원', factionID: '진영 ID', standing: '평판 단계',
    value: '값', count: '개수', quantity: '수량', itemID: '아이템 ID', nodeID: '노드 ID',
    questID: '퀘스트 번호', mapID: '지도 번호', map: '지도 번호', x: '가로 좌표', y: '세로 좌표', text: '안내 문구', src: '출처',
    ench: '마법부여', gem1: '보석 1', gem2: '보석 2', gem3: '보석 3', gem4: '보석 4', copper: '소지금(코퍼)',
    total: '전체 수', owned: '보유 수', points: '업적 점수', key: '항목', diff: '난이도', reset: '초기화까지(초)', locked: '잠김',
    done: '완료', title: '제목', zone: '지역', obj: '목표', slot: '슬롯', lv: '레벨',
    grade: '단계 이름', grade_src: '이름 출처', parent: '머리글', flags: '표시(w 전쟁, i 비활성)',
  };
  // 카테고리마다 뜻이 다른 필드는 여기서 덮어쓴다(평판의 total 은 절대 평판 수치, 펫의 total 은 전체 수).
  // 평판: 사람이 읽는 단계는 게임 표기 이름(grade)이고 standing 은 1~8 내부 비교용 번호다.
  const FIELD_NAME_BY_CAT = { reputation: { total: '절대 평판 수치', standing: '단계 번호(내부용)', grade: '단계 이름(게임 표기)' } };
  const fname = (cat, k) => (FIELD_NAME_BY_CAT[cat] && FIELD_NAME_BY_CAT[cat][k]) || FIELD_NAME[k] || k;
  // 값 표시 덮어쓰기: grade_src=fallback 은 클라이언트 문자열이 아니라 내장 한국어 표로 채운 이름(미검증)
  const FIELD_VALUE_BY_CAT = { reputation: { grade_src: { fallback: '내장 표(미검증)' } } };
  const fval = (cat, k, v) => {
    const m = FIELD_VALUE_BY_CAT[cat] && FIELD_VALUE_BY_CAT[cat][k];
    return m && Object.prototype.hasOwnProperty.call(m, v) ? m[v] : v;
  };
  const PID_RE = /^[0-9a-f]{8}$/;
  const M = { profiles: [], pid: null, prof: null, cat: null, rec: null, error: '' };
  const catName = (c) => CAT_NAME[c] || `자료 종류(${str(c)})`;
  const catDesc = (c) => `${CAT_DESC[c] || '자료 종류 미상입니다.'} (내부 키: ${str(c)})`;
  const pid4 = (p) => str(p).slice(0, 4);
  function ago(t) {
    if (num(t) === null) return '-';
    const s = Math.max(0, nowSrv() - t);
    if (s < 60) return '방금';
    if (s < 3600) return `${Math.floor(s / 60)}분 전`;
    if (s < 86400) return `${Math.floor(s / 3600)}시간 전`;
    return `${Math.floor(s / 86400)}일 전`;
  }
  function catStatus(c, name) {
    if (!c) return 'stale';
    if (c.disabled || c.off || c.status === 'off') return 'off';
    if (c.status === 'stale' || c.status === 'fresh') return c.status;
    const ttl = CAT_TTL[name];
    return ttl && num(c.t) !== null && nowSrv() - c.t > ttl ? 'stale' : 'fresh';
  }
  const CAT_STATUS = { fresh: ['●', '최신'], stale: ['◐', '오래됨'], off: ['○', '꺼짐'] };
  function statusTag(st) {
    const [icon, label] = CAT_STATUS[st] || CAT_STATUS.stale;
    return chip(`${icon} ${label}`, `mst mst-${st}`);
  }
  async function getJson(url) {
    const r = await fetch(url, { cache: 'no-store' });
    if (!r.ok) throw new Error(String(r.status));
    return r.json();
  }
  async function loadProfiles() {
    try {
      const body = await getJson('/api/profiles');
      const list = Array.isArray(body) ? body : arr(body && body.profiles);
      M.profiles = list.filter((x) => x && PID_RE.test(str(x.pid)));
      M.error = '';
      if (!M.pid || !M.profiles.some((x) => x.pid === M.pid)) {
        M.pid = M.profiles.length ? M.profiles[0].pid : null;
        M.prof = null; M.cat = null; M.rec = null;
      }
      if (M.pid) await loadProfile();
    } catch (_) {
      M.error = '서비스에서 메모리를 읽지 못했습니다. 서비스가 이 기능을 지원하는 버전인지 확인하세요.';
    }
    mark('memory');
  }
  async function loadProfile() {
    if (!M.pid) return;
    const pid = M.pid;
    try {
      const prof = await getJson(`/api/profile/${encodeURIComponent(pid)}`);
      if (pid !== M.pid) return;
      M.prof = prof && typeof prof === 'object' ? prof : null;
      const cats = Object.keys((M.prof && M.prof.cats) || {});
      if (!M.cat || !cats.includes(M.cat)) M.cat = cats.includes('quests') ? 'quests' : cats[0] || null;
      if (M.cat && VIEW === 'memory') await loadRecords();
    } catch (_) { if (pid === M.pid) M.prof = null; }
    mark('memory');
  }
  async function loadRecords() {
    if (!M.pid || !M.cat) return;
    const want = `${M.pid}/${M.cat}`;
    try {
      const body = await getJson(`/api/profile/${encodeURIComponent(M.pid)}/${encodeURIComponent(M.cat)}?limit=50`);
      if (`${M.pid}/${M.cat}` !== want) return;
      M.rec = { key: want, data: Array.isArray(body) ? body : arr(body && body.data) };
    } catch (_) {
      if (`${M.pid}/${M.cat}` === want) M.rec = { key: want, data: [], error: true };
    }
    mark('memory');
  }

  // 아이템·기술 ID: entities 캐시에 있으면 아이콘과 이름(한 언어만), 없으면 아이콘(서버가 로컬 DB 로 찾음)과 ID
  function idCell(k, id) {
    const e = entityCache.get(`${k}:${id}`);
    const n = validId(id);
    const alt = n !== null ? `/api/icon?${k === 's' ? 's' : 'i'}=${n}` : null;
    if (!e) {
      return alt ? h('span', { class: `ref-head ref-${k} mref` }, iconBox(null, k, 16, alt),
        nameSpan(k, id, str(id), 'ref-name'), h('span', { class: 'mref-id' }, ` ${id}`))
        : h('span', { class: 'num' }, str(id));
    }
    return h('span', { class: `ref-head ref-${k} mref` }, iconBox(e, k, 16, alt),
      h('span', { class: 'ref-name' }, entName(e, k, id)), h('span', { class: 'mref-id' }, ` ${id}`));
  }
  function recordTable(cat, rows) {
    let cols;
    let cells;
    if (cat === 'quests') {
      cols = ['제목', '레벨', '완료', '지역', '목표'];
      cells = (r) => [str(r.title) || nameSpan('q', r.id, `퀘스트 ${str(r.id)}`), str(r.lv), r.done ? '✓ 완료' : '진행 중', str(r.zone), str(r.obj)];
    } else if (cat === 'taxi') {
      cols = ['이름', '지도'];
      cells = (r) => [str(r.name), str(r.map)];
    } else if (cat === 'quest_pois') {
      cols = ['퀘스트', '지도', '좌표', '안내 문구', '출처'];
      cells = (r) => [nameSpan('q', r.questID, `퀘스트 ${str(r.questID)}`), nameSpan('m', r.mapID, `지도 ${str(r.mapID)}`), `${str(r.x)}, ${str(r.y)}`, str(r.text) || '-', POI_SRC[r.src] || (r.src ? `출처 미상(${str(r.src)})` : '-')];
    } else if (cat === 'equipment') {
      cols = ['슬롯', '아이템'];
      cells = (r) => [SLOT_NAME[r.slot] || `슬롯 ${str(r.slot)}`, idCell('i', str(r.id ?? r.item ?? r.itemID))];
    } else if (cat === 'spells') {
      cols = ['기술'];
      cells = (r) => [idCell('s', str(r && typeof r === 'object' ? r.id ?? r.spell : r))];
    } else if (rows.length === 1 && rows[0] && typeof rows[0] === 'object') {
      // 기록이 하나(능력치 등)면 항목/값 두 열로 세워서 보인다
      const one = rows[0];
      return h('div', { class: 'table-wrap' }, h('table', { class: `rtable mtable mtable-${cat}` },
        h('thead', null, h('tr', null, h('th', { scope: 'col' }, '항목'), h('th', { scope: 'col' }, '값'))),
        h('tbody', null, Object.keys(one).map((k) => h('tr', null, h('th', { scope: 'row' }, fname(cat, k)),
          h('td', { class: 'num' }, one[k] !== null && typeof one[k] === 'object' ? JSON.stringify(one[k]) : str(fval(cat, k, one[k]))))))));
    } else {
      const keys = [];
      for (const r of rows) if (r && typeof r === 'object') for (const k of Object.keys(r)) if (!keys.includes(k)) keys.push(k);
      cols = keys.length ? keys.map((k) => fname(cat, k)) : ['값'];
      cells = (r) => (keys.length ? keys.map((k) => {
        const v = r && typeof r === 'object' ? r[k] : '';
        return v !== null && typeof v === 'object' ? JSON.stringify(v) : str(fval(cat, k, v));
      }) : [str(r)]);
    }
    return h('div', { class: 'table-wrap', tabindex: '0', role: 'region', 'aria-label': `${catName(cat)} 기록` },
      h('table', { class: `rtable mtable mtable-${cat}` },
        h('thead', null, h('tr', null, cols.map((c) => h('th', { scope: 'col' }, c)))),
        h('tbody', null, rows.map((r) => h('tr', null,
          cells(r || {}).map((c, i) => h(i === 0 ? 'th' : 'td', i === 0 ? { scope: 'row' } : null, c)))))));
  }
  function catRows(prof) {
    const cats = (prof && prof.cats) || {};
    return Object.entries(cats).map(([name, c]) => ({ name, c: c || {}, st: catStatus(c, name) }))
      .sort((a, b) => (num(b.c.t) || 0) - (num(a.c.t) || 0));
  }
  function memoryEmpty(body) {
    body.appendChild(h('div', { class: 'empty' },
      h('p', { class: 'empty-title' }, '아직 기억한 플레이어 정보가 없습니다'),
      h('p', null, '게임 애드온의 설정 창 기억 탭에서 카테고리를 켜면, 접속하거나 질문할 때 이 PC의 백엔드에 저장됩니다.')));
  }
  function renderMemoryCompact(body) {
    if (M.error) { body.appendChild(h('p', { class: 'muted' }, M.error)); return; }
    if (!M.prof) { memoryEmpty(body); return; }
    const rows = catRows(M.prof);
    body.appendChild(h('p', { class: 'mem-head' },
      h('strong', null, `프로필 ${pid4(M.prof.pid || M.pid)}`),
      h('span', { class: 'muted' }, ` 최근 갱신 ${ago(M.prof.updated)}, 카테고리 ${rows.length}개, 메모 ${arr(M.prof.notes).length}개`)));
    const ul = h('ul', { class: 'mem-mini' });
    for (const r of rows.slice(0, 6)) {
      ul.appendChild(h('li', { title: catDesc(r.name) }, h('span', { class: 'mem-cat' }, catName(r.name)),
        h('span', { class: 'num' }, `${num(r.c.n) ?? 0}건`), h('span', { class: 'muted' }, ago(r.c.t)), statusTag(r.st)));
    }
    body.appendChild(ul);
  }
  // ------------------------------------------------------------------ 메모리 탭 (docs/11 26절): 플레이어 상태 / 전체 메모리 / 대화 메모리
  const MEM_TABS = [['state', '플레이어 상태'], ['notes', '전체 메모리'], ['threads', '대화 메모리']];
  const TID_RE = /^[A-Za-z0-9_-]{1,40}$/;
  const THREAD_DAYS = 30;
  const T = { tab: MEM_TABS.some(([k]) => k === params.get('tab')) ? params.get('tab') : 'state',
    list: null, tid: null, thread: null, preview: null, error: '' };
  function setMemTab(tab) {
    T.tab = tab;
    try {
      const u = new URL(location.href);
      u.searchParams.set('tab', tab);
      history.replaceState(null, '', u.pathname + u.search);
    } catch (_) { /* 주소 갱신 실패는 무시 */ }
    if (tab === 'threads') loadThreads();
    mark('memory');
  }
  async function loadThreads() {
    try {
      const body = await getJson('/api/threads');
      T.list = (Array.isArray(body) ? body : arr(body && body.threads)).filter((x) => x && TID_RE.test(str(x.tid)));
      T.error = '';
      if (!T.tid || !T.list.some((x) => x.tid === T.tid)) T.tid = T.list.length ? T.list[0].tid : null;
      if (T.tid) await loadThread(T.tid);
    } catch (_) {
      T.list = T.list || [];
      T.error = '서비스에서 대화 메모리를 읽지 못했습니다. 서비스가 이 기능을 지원하는 버전인지 확인하세요.';
    }
    mark('memory');
  }
  async function loadThread(tid) {
    try {
      const [th, pv] = await Promise.all([
        getJson(`/api/thread/${encodeURIComponent(tid)}`),
        getJson(`/api/thread/${encodeURIComponent(tid)}/prompt-preview`).catch(() => null),
      ]);
      if (tid !== T.tid) return;
      T.thread = th && typeof th === 'object' ? th : null;
      T.preview = pv && typeof pv === 'object' ? pv : null;
    } catch (_) {
      if (tid === T.tid) { T.thread = null; T.preview = null; }
    }
    mark('memory');
  }
  function daysLeft(x) {
    const d = num(x && x.expires_in_days);
    if (d !== null) return d;
    return num(x && x.updated) !== null ? Math.max(0, THREAD_DAYS - (nowSrv() - x.updated) / 86400) : null;
  }
  function threadEnts(th) {
    // 엔티티 칩과 토큰 배지용: 배열이면 "k:id" 키 객체로 바꾼다
    const out = {};
    const list = Array.isArray(th.entities) ? th.entities : Object.values(th.entities || {});
    for (const e of list) if (e && e.k && e.id !== undefined) out[`${e.k}:${e.id}`] = e;
    return out;
  }
  function entityChip(e) {
    if (e.k === 'm' && num(e.x) !== null && num(e.y) !== null) return mapBadge(str(e.ko).trim() || str(e.n).trim() || '지점', e.x, e.y, null, false);
    const kind = e.k === 'm' ? '지도' : KIND[e.k] || str(e.k);
    const name = str(e.ko).trim() || str(e.n).trim() || str(e.name).trim() || `${kind} ${str(e.id)}`;
    return h('span', { class: `ref ref-compact ref-${e.k === 'm' ? 'g' : e.k}` },
      h('span', { class: 'ref-kind' }, kind), h('span', { class: 'ref-name' }, name));
  }
  function renderNotesTab(body) {
    body.appendChild(h('p', { class: 'mem-note' },
      '전체 메모리(목표, 취향, 완료, 주제 노트)는 다음 단계에서 켜집니다. 아직 사용되지 않습니다.'));
    const notes = arr(M.prof && M.prof.mem_notes);
    const tb = h('tbody');
    if (!notes.length) {
      tb.appendChild(h('tr', null, h('td', { colspan: '6', class: 'muted empty-cell' }, '아직 저장된 노트가 없습니다.')));
    } else {
      for (const n of notes) {
        tb.appendChild(h('tr', null,
          h('td', null, str(n.kind)), h('td', null, str(n.key)), h('th', { scope: 'row' }, str(n.text)), h('td', null, str(n.src)),
          h('td', null, `${num(n.valid_from) !== null ? fmtHM(n.valid_from) : '-'} ~ ${num(n.valid_to) !== null ? fmtHM(n.valid_to) : '계속'}`),
          h('td', null, str(n.status))));
      }
    }
    body.appendChild(h('div', { class: 'block' }, h('h3', { class: 'block-title' }, '노트'),
      h('div', { class: 'table-wrap' }, h('table', { class: 'rtable mtable' },
        h('thead', null, h('tr', null, ['종류', '키', '내용', '출처', '유효 구간', '상태'].map((c) => h('th', { scope: 'col' }, c)))), tb))));
  }
  function renderThreadsTab(body) {
    body.appendChild(h('p', { class: 'mem-note' },
      '이 PC의 data/ask/threads 에만 저장되고 30일 뒤 삭제되며 원격으로 올라가지 않습니다. 읽기 전용입니다. 삭제는 ',
      h('code', null, 'wask serve --forget-thread <tid>'), ' 로 합니다.'));
    if (T.error) { body.appendChild(h('p', { class: 'err-box' }, T.error)); return; }
    if (!T.list) { body.appendChild(h('p', { class: 'muted' }, '불러오는 중입니다.')); return; }
    if (!T.list.length) {
      body.appendChild(h('div', { class: 'empty' }, h('p', { class: 'empty-title' }, '저장된 대화가 없습니다'),
        h('p', null, '게임에서 대화 기억을 켜고 질문하면 대화 단위로 이전 질문과 답 요약이 쌓입니다.')));
      return;
    }
    const tb = h('tbody');
    for (const x of T.list) {
      const on = x.tid === T.tid;
      const left = daysLeft(x);
      const tr = h('tr', { tabindex: '0', class: on ? 'sel' : null, 'aria-selected': on ? 'true' : 'false', title: '눌러서 대화 내용을 봅니다' },
        h('td', { class: 'num' }, str(x.tid)),   // tid = 스레드 코드 전체(질의 ID 앞부분과 같다, --forget-thread <tid>)
        h('th', { scope: 'row' }, str(x.title) || '제목 없음'),
        h('td', { class: 'num' }, `${num(x.turns) ?? '-'}턴`),
        h('td', null, ago(x.updated)),
        h('td', { class: 'num' }, left === null ? '-' : left < 3
          ? chip(`삭제까지 ${left.toFixed(1)}일`, 'expiring') : `삭제까지 ${Math.floor(left)}일`));
      const pick = () => { T.tid = x.tid; T.thread = null; T.preview = null; mark('memory'); loadThread(x.tid); };
      tr.addEventListener('click', pick);
      tr.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); pick(); } });
      tb.appendChild(tr);
    }
    body.appendChild(h('div', { class: 'block' }, h('h3', { class: 'block-title' }, `대화 ${T.list.length}개`),
      h('div', { class: 'table-wrap' }, h('table', { class: 'rtable qtable mcats' },
        h('thead', null, h('tr', null, ['ID', '제목', '턴', '갱신', '보관'].map((c) => h('th', { scope: 'col' }, c)))), tb))));

    const th = T.thread;
    if (!th) { body.appendChild(h('p', { class: 'muted' }, '대화를 불러오는 중입니다.')); return; }
    const ents = threadEnts(th);
    const turns = arr(th.turns);
    const ol = h('ol', { class: 'turns' });
    turns.forEach((t, i) => {
      const c = CONF[t && t.conf];
      ol.appendChild(h('li', { class: 'turn' },
        h('div', { class: 'turn-meta' }, h('span', { class: 'num' }, `${i + 1}턴`), h('span', { class: 'muted' }, num(t.t) !== null ? fmtHM(t.t) : ''),
          c ? chip(`${c.icon} ${c.label}`, `conf conf-${t.conf}`) : null,
          t.pid4 && M.prof && pid4(M.prof.pid) !== str(t.pid4) ? chip(`다른 캐릭터 ${str(t.pid4)}`, 'plain') : null),
        h('p', { class: 'turn-q' }, h('span', { class: 'turn-tag' }, '질문'), rich(str(t.q).slice(0, 200), ents, refCompact)),
        h('p', { class: 'turn-a' }, h('span', { class: 'turn-tag' }, '답 요약'), rich(str(t.a).slice(0, 400), ents, refCompact))));
    });
    const entList = Array.isArray(th.entities) ? th.entities : Object.values(th.entities || {});
    const digest = arr(th.digest);
    const unresolved = arr(th.unresolved);
    body.appendChild(h('div', { class: 'block' },
      h('h3', { class: 'block-title' }, `${str(th.title) || '대화'} `, h('span', { class: 'muted' }, `턴 ${turns.length}/10`)),
      entList.length ? h('div', { class: 'chips ent-chips' }, h('span', { class: 'muted' }, '언급된 대상'), entList.filter(Boolean).map(entityChip)) : null,
      digest.length ? h('div', { class: 'digest' }, h('h4', null, '앞부분 요지'), h('ul', null, digest.map((d) => h('li', null, str(d))))) : null,
      unresolved.length ? h('div', { class: 'unresolved' }, h('h4', null, `미해결 ${unresolved.length}건`),
        h('ul', null, unresolved.map((u) => h('li', null, str(u && u.q), h('span', { class: 'muted' }, ` (${str(u && u.err) || '오류'})`))))) : null,
      turns.length ? ol : h('p', { class: 'muted' }, '아직 턴이 없습니다.')));

    const pv = T.preview;
    const blk = h('div', { class: 'block' }, h('h3', { class: 'block-title' }, '다음 질문에 들어갈 맥락 미리보기'));
    if (!pv) blk.appendChild(h('p', { class: 'muted' }, '미리보기를 받지 못했습니다.'));
    else {
      const chars = num(pv.chars) ?? str(pv.text).length;
      const max = num(pv.max_chars) || 4550;
      const r = Math.min(1, chars / max);
      blk.appendChild(h('p', { class: 'pv-meta' }, h('strong', null, `${chars.toLocaleString('ko-KR')}자`),
        h('span', { class: 'muted' }, ` / 최대 한도 ${max.toLocaleString('ko-KR')}자 (${Math.round(r * 100)}%)`)));
      blk.appendChild(svg('svg', { class: 'grbar', viewBox: '0 0 100 8', preserveAspectRatio: 'none', role: 'img',
        'aria-label': `맥락 ${chars}자, 한도 ${max}자의 ${Math.round(r * 100)}%` },
      svg('rect', { x: 0, y: 0, width: 100, height: 8, class: 'grbar-track' }),
      svg('rect', { x: 0, y: 0, width: Math.max(0.5, r * 100), height: 8, class: r > 0.9 ? 'grbar-fill grbar-bad' : 'grbar-fill' })));
      blk.appendChild(h('pre', { class: 'pv-text', tabindex: '0' }, str(pv.text)));
    }
    body.appendChild(blk);
  }
  function renderMemory() {
    const body = panels.memory.body;
    clear(body);
    if (VIEW !== 'memory') { renderMemoryCompact(body); return; }
    const bar = h('div', { class: 'mem-tabs', role: 'tablist', 'aria-label': '메모리 종류' });
    for (const [k, label] of MEM_TABS) {
      bar.appendChild(h('button', { type: 'button', role: 'tab', class: 'mem-tab', 'aria-selected': String(T.tab === k),
        on: { click: () => setMemTab(k) } }, label));
    }
    body.appendChild(bar);
    if (T.tab === 'notes') { renderNotesTab(body); return; }
    if (T.tab === 'threads') { renderThreadsTab(body); return; }
    renderStateTab(body);
  }
  function renderStateTab(body) {
    body.appendChild(h('p', { class: 'mem-note' },
      '읽기 전용입니다. 애드온이 게임에서 얻은 정보를 이 PC의 백엔드가 기억해 AI 답변에 씁니다. 지우려면 서비스를 ',
      h('code', null, '--forget <pid|all>'), ' 옵션으로 실행하세요.'));
    if (M.error) { body.appendChild(h('p', { class: 'err-box' }, M.error)); return; }
    if (!M.profiles.length) { memoryEmpty(body); return; }

    const sel = h('select', { id: 'mem-pid', class: 'mem-select' });
    for (const p of M.profiles) {
      const o = h('option', { value: p.pid }, `프로필 ${pid4(p.pid)} (갱신 ${ago(p.updated)}, 카테고리 ${num(p.cats) ?? '-'}개)`);
      if (p.pid === M.pid) o.selected = true;
      sel.appendChild(o);
    }
    sel.addEventListener('change', () => {
      M.pid = sel.value; M.prof = null; M.cat = null; M.rec = null;
      mark('memory');
      loadProfile();
    });
    body.appendChild(h('div', { class: 'mem-bar' }, h('label', { for: 'mem-pid' }, '프로필'), sel));
    if (!M.prof) { body.appendChild(h('p', { class: 'muted' }, '불러오는 중입니다.')); return; }

    const rows = catRows(M.prof);
    const tb = h('tbody');
    for (const r of rows) {
      const on = r.name === M.cat;
      const tr = h('tr', { tabindex: '0', class: on ? 'sel' : null, 'aria-selected': on ? 'true' : 'false', title: `${catDesc(r.name)} 눌러서 기록을 봅니다` },
        h('th', { scope: 'row', title: catDesc(r.name) }, catName(r.name),
          h('small', { class: 'mcat-desc' }, CAT_DESC[r.name] || '자료 종류 미상입니다.')),
        h('td', { class: 'num' }, `${num(r.c.n) ?? 0}건`),
        h('td', { title: num(r.c.t) !== null ? `${fmtHM(r.c.t)} 갱신${r.c.received_utc ? ` (수신 ${r.c.received_utc})` : ''}` : null },
          ago(r.c.t),
          r.c.received_utc ? h('small', { class: 'mcat-desc' }, r.c.received_utc.replace('T', ' ').replace('Z', ' UTC')) : null,
          r.c.has_old ? chip('이전 값 있음', 'plain', '직전 상태도 기억해 두어 이전과 지금의 변화를 비교할 수 있습니다') : null),
        h('td', null, statusTag(r.st)));
      const pick = () => { M.cat = r.name; M.rec = null; mark('memory'); loadRecords(); };
      tr.addEventListener('click', pick);
      tr.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); pick(); } });
      tb.appendChild(tr);
    }
    const wants = arr(M.prof.wants).map(catName);
    body.appendChild(h('div', { class: 'block' },
      h('h3', { class: 'block-title' }, '카테고리'),
      h('div', { class: 'table-wrap' }, h('table', { class: 'rtable qtable mcats' },
        h('thead', null, h('tr', null, ['이름', '건수', '마지막 갱신', '상태'].map((c) => h('th', { scope: 'col' }, c)))), tb)),
      wants.length ? h('p', { class: 'muted note' }, `다음 답변 때 게임에 갱신을 요청할 카테고리: ${wants.join(', ')}`) : null));

    const notes = arr(M.prof.notes);
    body.appendChild(h('div', { class: 'block' },
      h('h3', { class: 'block-title' }, `메모 ${notes.length}개`),
      notes.length
        ? h('ol', { class: 'mem-notes' }, notes.map((n) => h('li', null, h('span', null, str(n && n.text)),
          h('span', { class: 'muted' }, ` ${ago(n && n.t)}`))))
        : h('p', { class: 'muted' }, 'AI가 남긴 메모가 없습니다.')));

    if (M.cat) {
      const c = (M.prof.cats || {})[M.cat] || {};
      const blk = h('div', { class: 'block' }, h('h3', { class: 'block-title' },
        `${catName(M.cat)} 기록`, h('span', { class: 'muted' }, ` 전체 ${num(c.n) ?? '-'}건 중 최대 50건`)));
      if (catStatus(c, M.cat) === 'off') blk.appendChild(h('p', { class: 'muted' }, '게임 애드온에서 이 카테고리가 꺼져 있습니다.'));
      else if (!M.rec || M.rec.key !== `${M.pid}/${M.cat}`) blk.appendChild(h('p', { class: 'muted' }, '불러오는 중입니다.'));
      else if (M.rec.error) blk.appendChild(h('p', { class: 'muted' }, '기록을 읽지 못했습니다.'));
      else if (!M.rec.data.length) blk.appendChild(h('p', { class: 'muted' }, '저장된 기록이 없습니다.'));
      else blk.appendChild(recordTable(M.cat, M.rec.data));
      body.appendChild(blk);
    }
  }

  // ------------------------------------------------------------------ 페르소나(호칭·말투) 설정
  // 값은 서버 저장소 하나가 원천이고(게임 안에서 저장해도 같은 값), 검수는 서버가 한다. 이 화면은 글자 수 한도도 서버 응답에서 받는다.
  const PS = { limits: null, saved: {}, els: null, note: '', noteKind: '', busy: false, loadErr: false };
  const PERSONA_FIELDS = [
    ['name', '호칭', '와스크가 플레이어를 부를 이름', '예: 형, 대장님'],
    ['style', '말투/성격', '답변 어투나 성격(한 줄)', '예: 차분하고 간결하게, 존댓말'],
  ];
  function psCount(v) { return Array.from(v || '').length; }
  async function loadPersona() {
    try {
      const d = await getJson('/api/persona');
      PS.limits = d && d.limits;
      PS.samples = (d && Array.isArray(d.samples)) ? d.samples : [];
      PS.saved = (d && d.persona) || {};
      PS.loadErr = !PS.limits;
    } catch (_) { PS.loadErr = true; }
    mark('persona');
  }
  function psSetNote(text, kind) { PS.note = text || ''; PS.noteKind = kind || ''; mark('persona'); }
  // 쓰기 요청(docs/22 5.2 W5): 서비스가 기동마다 만드는 토큰을 GET /api/csrf 로 받아 X-Wowf-Token 헤더에 싣는다. 토큰은 메모리에만 둔다.
  // 서비스를 다시 띄우면 토큰이 바뀌므로, 토큰 거부(403 bad_token)를 받으면 한 번만 새로 받아 다시 보낸다.
  // <write-fetch>
  // @pure-start write  (test_dashboard.py 가 이 구간을 node 로 실행해 검사한다. fetch 는 주입받는다)
  // 쓰기 요청 한 벌(P5a W5): 토큰을 받아 X-Wowf-Token 에 싣고, bad_token 403 이면 토큰을 다시 받아 한 번 더 보낸다. init 은 생략할 수 있다.
  function makeWriteFetch(fetchFn) {
    let token = '';
    async function csrf(refresh) {
      if (refresh || !token) {
        const r = await fetchFn('/api/csrf', { cache: 'no-store' });
        const d = r.ok ? await r.json().catch(() => null) : null;
        token = (d && typeof d.token === 'string') ? d.token : '';
      }
      return token;
    }
    return async function writeFetch(url, init = {}) {
      let r;
      for (let i = 0; i < 2; i++) {
        r = await fetchFn(url, { ...init, headers: { ...(init.headers || {}), 'X-Wowf-Token': await csrf(i > 0) } });
        if (r.status !== 403 || i) break;
        const d = await r.clone().json().catch(() => null);
        if (!d || d.error !== 'bad_token') break;
      }
      return r;
    };
  }
  // @pure-end write
  const writeFetch = makeWriteFetch((...a) => fetch(...a));
  // </write-fetch>
  async function psSend(method, payload) {
    PS.busy = true; mark('persona');
    try {
      const init = { method, cache: 'no-store' };
      if (payload) { init.headers = { 'Content-Type': 'application/json' }; init.body = JSON.stringify(payload); }
      const r = await writeFetch('/api/persona', init);
      const d = await r.json().catch(() => ({}));
      if (r.ok) {
        PS.saved = d.persona || {};
        if (PS.els) for (const [k] of PERSONA_FIELDS) PS.els[k].value = PS.saved[k] || '';
        psSetNote(method === 'DELETE' ? '초기화했습니다. 이제 기본 어투로 답합니다.' : '저장했습니다. 다음 질문부터 적용됩니다.', 'ok');
      } else if (d && (d.error === 'persona_rejected' || d.error === 'persona_save_failed')) {
        psSetNote(str(d.message) || '이 내용은 저장할 수 없습니다.', 'err');
      } else {
        psSetNote(`저장하지 못했습니다(${r.status}).`, 'err');
      }
    } catch (_) {
      psSetNote('서비스에 연결하지 못했습니다.', 'err');
    }
    PS.busy = false; mark('persona');
  }
  function buildPersonaForm(body) {
    PS.els = {};
    const form = h('form', { class: 'persona-form', autocomplete: 'off', on: { submit: (e) => {
      e.preventDefault();
      psSend('PUT', { name: PS.els.name.value, style: PS.els.style.value });
    } } });
    form.appendChild(h('p', { class: 'muted' }, '와스크가 플레이어를 부를 이름과 답변 말투를 정합니다. 게임 안에서 질문할 때도 같은 값을 씁니다. 지정하지 않으면 존댓말 합쇼체로 답합니다.'));
    // 샘플 줄: 누르면 입력칸만 채운다(저장은 저장하기 버튼). 샘플이 없으면 줄 자체를 만들지 않는다(renderPersona)
    PS.els.samples = h('div', { class: 'persona-samples', role: 'group', 'aria-label': '샘플' });
    form.appendChild(PS.els.samples);
    for (const [key, label, hint, ex] of PERSONA_FIELDS) {
      const id = `persona-${key}`;
      const input = h('input', { id, type: 'text', class: 'persona-input', name: key, placeholder: ex, 'aria-describedby': `${id}-hint ${id}-count`, spellcheck: 'false', disabled: true });
      const count = h('span', { id: `${id}-count`, class: 'persona-count', 'aria-live': 'off' }, '0');
      input.addEventListener('input', () => { mark('persona'); });
      PS.els[key] = input;
      PS.els[`${key}Count`] = count;
      form.appendChild(h('div', { class: 'persona-field' },
        h('label', { for: id, class: 'persona-label' }, label),
        h('div', { class: 'persona-row' }, input, count),
        h('p', { id: `${id}-hint`, class: 'muted persona-hint' }, hint)));
    }
    PS.els.save = h('button', { type: 'submit', class: 'btn' }, '저장하기');
    PS.els.reset = h('button', { type: 'button', class: 'btn btn-ghost', on: { click: () => psSend('DELETE') } }, '초기화하기');
    PS.els.status = h('p', { class: 'persona-status', role: 'status', 'aria-live': 'polite' });
    form.appendChild(h('div', { class: 'persona-actions' }, PS.els.save, PS.els.reset, PS.els.status));
    form.appendChild(h('p', { class: 'muted persona-hint' }, '지시문, 기호(괄호, 따옴표, 슬래시 등), 주소는 서버가 검수해서 저장하지 않습니다. 한글, 영문, 숫자와 ~ ! ? . , - \' 만 쓸 수 있습니다.'));
    body.appendChild(form);
    PS.synced = false;
  }
  // 샘플 버튼 줄. 목록이 바뀐 때만 다시 만든다. 누르면 입력칸을 채우고 저장은 하지 않는다
  function renderPersonaSamples() {
    const box = PS.els.samples;
    const list = (PS.limits && PS.samples) || [];
    const sig = JSON.stringify(list);
    if (PS.samplesSig === sig) return;
    PS.samplesSig = sig;
    box.textContent = '';
    box.hidden = list.length === 0;
    if (!list.length) return;
    box.appendChild(h('span', { class: 'persona-samples-label muted' }, '샘플'));
    for (const sm of list) {
      box.appendChild(h('button', { type: 'button', class: 'btn btn-ghost persona-sample', title: `호칭 ${sm.name || ''} / 말투 ${sm.style || ''}`, on: { click: () => {
        PS.els.name.value = sm.name || '';
        PS.els.style.value = sm.style || '';
        psSetNote('입력칸을 채웠습니다. 저장하려면 저장하기를 누르세요.', '');
      } } }, str(sm.label) || str(sm.name)));
    }
  }
  function renderPersona() {
    const body = panels.persona && panels.persona.body;
    if (!body) return;
    if (!PS.els) buildPersonaForm(body);
    const lim = PS.limits;
    for (const [key] of PERSONA_FIELDS) {
      const input = PS.els[key];
      if (lim && !PS.synced) { input.value = PS.saved[key] || ''; }
      if (lim) input.setAttribute('maxlength', String(lim[key]));
      input.disabled = !lim || PS.busy;
      const n = psCount(input.value);
      PS.els[`${key}Count`].textContent = lim ? `${n}/${lim[key]}` : '';
      PS.els[`${key}Count`].classList.toggle('persona-count-full', !!lim && n >= lim[key]);
    }
    renderPersonaSamples();
    if (lim) PS.synced = true;
    PS.els.save.disabled = !lim || PS.busy;
    PS.els.reset.disabled = !lim || PS.busy;
    PS.els.status.textContent = PS.loadErr ? '서비스에서 페르소나를 읽지 못했습니다. 서비스가 이 기능을 지원하는 버전인지 확인하세요.' : PS.note;
    PS.els.status.className = `persona-status${PS.noteKind ? ` persona-${PS.noteKind}` : ''}`;
  }

  const RENDER = { report: renderReport, queries: renderQueries, console: () => {}, stats: renderStats, memory: renderMemory, persona: renderPersona, providers: () => {}, playground: () => {} };

  // ------------------------------------------------------------------ 보기 등록부 (docs/36e 5.6, 36f 4.2)
  // 보기 파일(providers.js 등)은 app.js 안의 함수를 직접 쓰지 못하므로 작은 등록부 하나만 내보낸다.
  //   registerView(id, mount): id 는 PANEL_TITLE·VIEWS 에 있는 보기. 그 패널이 이미 있으면 바로 mount(panel.body) 를 부르고,
  //                            없으면 start() 가 패널을 만든 뒤에 부른다. 같은 id 는 한 번만 등록한다. mount 가 던져도 화면은 무너지지 않는다.
  //   writeFetch(url, init):   쓰기 요청(P5a W5 토큰 포함). 아래 writeFetch 와 같다.
  //   onSse(name, fn):         서버 이벤트 구독. 보기 파일은 자기 EventSource 를 열지 않는다. fn(data) 는 JSON 으로 푼 값을 받고,
  //                            재연결 때마다 새 연결에 다시 붙는다. app.js 가 직접 쓰지 않는 이벤트 이름(예: pg_trace)도 받는다.
  // @pure-start registry  (test_dashboard.py 가 이 구간을 node 로 실행해 검사한다. 패널·연결·실패 표시는 주입받는다)
  function createRegistry(d) {   // d: { panels(): id -> {body}, src(): 지금 연결(없으면 null), attach(src, name, fn), fail(body) }
    const viewMounts = new Map();   // id -> mount
    const mountedViews = new Set();
    const sseSubs = [];             // [name, fn]
    function mountView(id) {
      const p = d.panels()[id];
      if (!viewMounts.has(id) || mountedViews.has(id) || !p) return;
      mountedViews.add(id);
      try { viewMounts.get(id)(p.body); } catch (_) { d.fail(p.body); }
    }
    function registerView(id, mount) {
      if (typeof id !== 'string' || typeof mount !== 'function' || viewMounts.has(id)) return;
      viewMounts.set(id, mount);
      mountView(id);
    }
    function mountAll() { for (const id of viewMounts.keys()) mountView(id); }
    function onSse(name, fn) {
      if (typeof name !== 'string' || typeof fn !== 'function') return;
      sseSubs.push([name, fn]);
      const src = d.src();
      if (src) d.attach(src, name, fn);
    }
    function attachAll(src) { for (const [name, fn] of sseSubs) d.attach(src, name, fn); }   // 재연결마다 새 연결에 다시 붙인다
    return { registerView, onSse, mountAll, attachAll };
  }
  // @pure-end registry
  function attachSse(src, name, fn) {
    src.addEventListener(name, (e) => { armWatchdog(); if (!S.connected) setConnected(true); fn(parse(e)); });
  }
  const REG = createRegistry({
    panels: () => panels, src: () => es, attach: attachSse,
    fail: (body) => body.appendChild(h('p', { class: 'empty', role: 'alert' }, '이 화면을 그리지 못했습니다. 페이지를 새로 고치세요.')),
  });
  const { registerView, onSse } = REG;

  // ------------------------------------------------------------------ SSE
  let es = null;
  let backoff = 1000;
  let watchdog = null;
  let reconnectTimer = null;
  function setConnected(on) {
    const first = !on && S.connecting;
    if (!on) S.connecting = false;
    if (S.connected === on && !first) return;
    S.connected = on;
    renderTopbar();
    pushLog({ t: nowSrv(), level: on ? 'info' : 'warn', msg: on ? '서비스에 연결했습니다' : '서비스 연결이 끊겼습니다. 다시 연결합니다', src: '화면' });
  }
  function armWatchdog() {
    clearTimeout(watchdog);
    // state가 5초마다 오므로 20초 동안 아무 이벤트도 없으면 끊긴 것으로 본다
    watchdog = setTimeout(() => { setConnected(false); restart(); }, 20000);
  }
  function restart() {
    if (es) { es.close(); es = null; }
    clearTimeout(reconnectTimer);
    reconnectTimer = setTimeout(connect, backoff);
    backoff = Math.min(backoff * 2, 15000);
  }
  function parse(e) {
    try { return JSON.parse(e.data); } catch (_) { return null; }
  }
  function connect() {
    S.snapshotDone = false;
    try { es = new EventSource('/api/stream'); } catch (_) { restart(); return; }
    armWatchdog();
    es.onopen = () => { backoff = 1000; setConnected(true); armWatchdog(); };
    es.onerror = () => {
      setConnected(false);
      if (!es || es.readyState === EventSource.CLOSED) restart();
    };
    const on = (name, fn) => es.addEventListener(name, (e) => { armWatchdog(); if (!S.connected) setConnected(true); fn(parse(e)); });
    on('query', onQuery);
    on('stage', onStage);
    on('answer', onAnswer);
    on('part', onPart);
    on('progress', onProgress);
    on('state', onState);
    on('log', onLog);
    REG.attachAll(es);
  }

  // 첫 실행 가드(docs/36e 5.2): 준비가 안 됐으면 모델 선택 보기로 보낸다. 모델 선택 보기, 새 창 보기(window.open 으로 연 창),
  // 이번 세션에 `나중에` 를 누른 같은 설정 판(rev)에서는 보내지 않는다. /api/providers 가 없거나 실패하면(오래된 서비스, 목업) 건너뛴다.
  const SETUP_LATER_KEY = 'wowf-setup-later';   // providers.js 의 `나중에` 가 같은 키에 그 시점의 rev 를 적는다
  // @pure-start guard  (test_dashboard.py 가 이 구간을 node 로 실행해 검사한다)
  // o: { view, opener, ok(응답 성공), data(/api/providers 본문), later(`나중에` 가 적은 rev 문자열, 없으면 null) } -> 보낼 주소 또는 null
  function guardTarget(o) {
    if (o.view === 'providers' || o.opener || !o.ok) return null;
    const d = o.data;
    if (!d || !d.setup || d.setup.needed !== true) return null;
    if (o.later !== null && o.later !== undefined && o.later === String(d.rev)) return null;
    return `?view=providers&from=setup${o.view ? `&back=${encodeURIComponent(o.view)}` : ''}`;
  }
  // @pure-end guard
  async function guardSetup() {
    if (VIEW === 'providers' || window.opener) return;
    try {
      const r = await fetch('/api/providers', { cache: 'no-store' });
      const data = r.ok ? await r.json() : null;
      let later = null;
      try { later = sessionStorage.getItem(SETUP_LATER_KEY); } catch (_) { later = null; }
      const to = guardTarget({ view: VIEW, opener: !!window.opener, ok: r.ok, data, later });
      if (to) location.replace(to);
    } catch (_) { /* 가드는 화면을 막지 않는다 */ }
  }

  async function bootstrap() {
    try {
      const [st, qs] = await Promise.all([
        fetch('/api/state', { cache: 'no-store' }).then((r) => (r.ok ? r.json() : null)),
        fetch('/api/queries?limit=50', { cache: 'no-store' }).then((r) => (r.ok ? r.json() : null)),
      ]);
      if (Array.isArray(qs)) for (const q of qs) if (q && q.qid && !S.queries.has(q.qid)) S.queries.set(q.qid, q);
      // 진영 색이 자동이면 가장 최근 끝난 질문의 상세(읽기 전용 GET)에서 종족과 진영을 한 번 확인한다
      if (colorChoice() === 'auto' && Array.isArray(qs)) {
        const last = qs.find((q) => q && q.qid && q.status === 'done');
        if (last) colorFromLatest(last.qid);
      }
      if (st) {
        S.state = st;
        if (num(st.started_at) !== null && num(st.uptime_s) !== null) S.offset = st.started_at + st.uptime_s - Date.now() / 1000;
        renderTopbar();
      }
    } catch (_) { /* SSE가 다시 채운다 */ }
    mark('report', 'queries', 'stats');
  }

  // ------------------------------------------------------------------ 테마
  const THEME_KEYS = ['auto', 'light', 'dark'];   // wowf-theme 의 값
  function loadTheme() {
    try { return localStorage.getItem('wowf-theme') || 'auto'; } catch (_) { return 'auto'; }
  }
  function applyTheme(t) {
    const root = document.documentElement;
    if (t === 'auto') root.removeAttribute('data-theme'); else root.setAttribute('data-theme', t);
    renderModeButton(t);
  }
  // 라이트/다크 아이콘 버튼. 지금 보이는 모드를 아이콘(다크=달, 라이트=해)으로 보이고, 라벨은 눌렀을 때 가는 쪽과 지금 상태를 말한다.
  // 저장값은 auto(시스템 설정 따름)|light|dark. 처음에는 auto 이고, 누르면 반대 모드로 바뀐다.
  // 바뀐 쪽이 시스템 설정과 같으면 auto 로 돌아가 시스템을 다시 따른다(그래서 아이콘 버튼 하나로 자동으로 돌아올 수 있다).
  // 그래서 시스템 설정과 같은 모드로의 고정은 따로 없다(그 모드가 곧 자동이다). 상태는 라벨에 보인다.
  // @pure-start mode  (test_dashboard.py 가 이 구간을 node 로 실행해 검사한다. 시스템 모드는 인자로 받는다)
  function shownMode(t, system) { return t === 'light' || t === 'dark' ? t : system; }
  function nextTheme(t, system) { const target = shownMode(t, system) === 'dark' ? 'light' : 'dark'; return target === system ? 'auto' : target; }
  function modeState(t, system) {
    const mode = shownMode(t, system);
    const next = mode === 'dark' ? '라이트' : '다크';
    const state = t === 'light' ? '라이트로 고정' : t === 'dark' ? '다크로 고정' : '시스템 설정을 따름';
    return { mode, label: `${next} 모드로 전환 (${state})` };
  }
  // @pure-end mode
  const lightMQ = window.matchMedia ? window.matchMedia('(prefers-color-scheme: light)') : null;
  function systemMode() { return lightMQ && lightMQ.matches ? 'light' : 'dark'; }
  function renderModeButton(t) {
    const btn = $('mode');
    if (!btn) return;
    const { mode, label } = modeState(t, systemMode());
    btn.setAttribute('data-mode', mode);
    btn.setAttribute('aria-label', label);
    btn.title = label;
  }
  function initTheme() {
    let cur = loadTheme();
    if (!THEME_KEYS.includes(cur)) cur = 'auto';
    applyTheme(cur);
    $('mode').addEventListener('click', () => {
      cur = nextTheme(cur, systemMode());
      try { localStorage.setItem('wowf-theme', cur); } catch (_) { /* 저장 못 해도 이번 창에는 적용 */ }
      applyTheme(cur);
    });
    if (lightMQ && lightMQ.addEventListener) lightMQ.addEventListener('change', () => { if (cur === 'auto') renderModeButton(cur); });
  }

  let colorLive = false;   // SSE answer 로 이미 색을 정했으면 늦게 온 시작 조회가 덮어쓰지 않는다
  async function colorFromLatest(qid) {
    try {
      const r = await fetch(`/api/query/${encodeURIComponent(qid)}`, { cache: 'no-store' });
      if (r.ok && !colorLive) noteColor(await r.json());
    } catch (_) { /* 연결 끊김이면 이전에 본 값 그대로 */ }
  }
  function initColor() {
    const group = $('faction');
    const buttons = () => [...group.querySelectorAll('.seg-btn')];
    const choose = (key) => { lsSet(COLOR_KEY, key); applyColor(key); };
    group.addEventListener('click', (e) => {
      const b = e.target.closest('.seg-btn');
      if (b) choose(b.getAttribute('data-choice'));
    });
    // 라디오 그룹 키보드: 방향키는 이웃 항목을 고르고 포커스를 옮기며(처음과 끝은 이어짐), Home/End 는 양 끝. Tab 은 고른 항목에만 멈춘다.
    group.addEventListener('keydown', (e) => {
      const list = buttons();
      const i = list.indexOf(document.activeElement);
      if (i < 0) return;
      let j = null;
      if (e.key === 'ArrowRight' || e.key === 'ArrowDown') j = (i + 1) % list.length;
      else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') j = (i - 1 + list.length) % list.length;
      else if (e.key === 'Home') j = 0;
      else if (e.key === 'End') j = list.length - 1;
      if (j === null) return;
      e.preventDefault();
      choose(list[j].getAttribute('data-choice'));
      list[j].focus();
    });
    applyColor(colorChoice());   // 선택 표시(스크립트 첫 실행 때와 같은 값, 버튼이 늦게 생긴 경우 대비)
  }

  // ------------------------------------------------------------------ 탭 전환 스냅샷
  // 보기(탭)를 바꾸면 페이지를 새로 읽는다. 직전 화면의 상태·질문 목록을 sessionStorage 에 넘겨 두면
  // 첫 그림부터 내용이 차 있고(빈 틀 → 채움 번쩍임, 연결 배지 빨강 → 초록 번쩍임 제거) 이어서 서버가 최신 값으로 바로잡는다.
  const SNAP_KEY = 'wowf-snap';
  const SNAP_TTL_MS = 60000;
  function saveSnap() {
    try {
      const qid = currentQid();
      const d = qid ? S.details.get(qid) : null;
      let detail = d && !d.missing ? [qid, d] : null;
      let mem = M.pid && M.prof ? { pid: M.pid, prof: M.prof } : null;
      if (!detail || !mem) {   // 질문 상세·메모리가 없는 보기(콘솔·통계 등)를 거쳐도 직전 값을 이어 넘긴다
        const old = JSON.parse(sessionStorage.getItem(SNAP_KEY) || 'null');
        if (!detail && old && old.detail && old.detail[0] === qid) detail = old.detail;
        if (!mem && old && old.mem) mem = old.mem;
      }
      sessionStorage.setItem(SNAP_KEY, JSON.stringify({
        at: Date.now(), connected: S.connected, state: S.state, offset: S.offset,
        queries: [...S.queries.values()].slice(-50),
        detail,
        mem,
      }));
    } catch (_) { /* 저장 못 해도 화면은 정상: 다음 보기가 빈 틀에서 시작할 뿐 */ }
  }
  function loadSnap() {
    try {
      const snap = JSON.parse(sessionStorage.getItem(SNAP_KEY) || 'null');
      if (!snap || Date.now() - snap.at > SNAP_TTL_MS) return;
      if (snap.state) S.state = snap.state;
      if (num(snap.offset) !== null) S.offset = snap.offset;
      S.connected = snap.connected === true;
      for (const q of arr(snap.queries)) if (q && q.qid) S.queries.set(q.qid, q);
      if (snap.detail && snap.detail[0]) {
        S.details.set(snap.detail[0], snap.detail[1]);
        rememberEntities(snap.detail[1].entities);
        mergeAnswers(snap.detail[0], snap.detail[1].answers);
        mergeProgress(snap.detail[0], snap.detail[1]);
      }
      if (snap.mem && PID_RE.test(str(snap.mem.pid)) && snap.mem.prof && typeof snap.mem.prof === 'object') {
        M.pid = snap.mem.pid; M.prof = snap.mem.prof;
      }
      // rAF 로 미루지 않고 바로 그린다: 첫 그림이 빈 틀이면 내용이 채워지며 아래 패널이 밀리는(레이아웃 시프트) 번쩍임이 생긴다
      for (const n of ['report', 'queries', 'stats', 'memory']) if (panels[n]) RENDER[n]();
    } catch (_) { /* 깨진 스냅샷은 무시 */ }
  }

  // ------------------------------------------------------------------ 시작
  function start() {
    initTheme();
    initColor();
    buildNav();
    buildLayout();
    initFooter();
    REG.mountAll();
    loadSnap();
    // 탭을 누르는 순간 저장한다: 페이지를 떠나면 브라우저가 SSE 를 먼저 끊어 pagehide 시점엔 '끊김'으로 보이기 때문
    $('views').addEventListener('click', saveSnap);
    window.addEventListener('pagehide', () => { if (S.connected) saveSnap(); });
    renderTopbar();
    tick();
    setInterval(tick, 1000);
    guardSetup();
    bootstrap();
    connect();
    if (panels.persona) {
      renderPersona();
      loadPersona();
      // 게임 안에서 저장했을 수 있으니 창으로 돌아오면 다시 읽는다(입력 중인 값은 건드리지 않는다)
      document.addEventListener('visibilitychange', () => {
        const clean = PS.els && PERSONA_FIELDS.every(([k]) => PS.els[k].value === (PS.saved[k] || ''));
        if (!document.hidden && clean && !PS.busy) { PS.synced = false; loadPersona(); }
      });
    }
    if (panels.memory) {
      if (VIEW === 'memory') {
        // 장비·기술 ID에 이름과 아이콘을 붙이려고 최근 질문 상세(entities)를 미리 받아 둔다
        setTimeout(() => {
          const done = [...S.queries.values()].filter((q) => q.status === 'done').slice(-20);
          for (const q of done) ensureDetail(q.qid);
        }, 1500);
      }
      loadProfiles();
      if (VIEW === 'memory' && T.tab === 'threads') loadThreads();
      setInterval(() => { loadProfiles(); if (VIEW === 'memory' && T.tab === 'threads') loadThreads(); }, 15000);   // 프로필 변화는 SSE 이벤트가 없으므로 15초마다 다시 읽는다
    }
  }
  window.WaskDash = Object.freeze({ registerView, writeFetch, onSse, dev: DEV });
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();
