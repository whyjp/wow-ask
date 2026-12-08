/* playground 채팅 보기 (docs/36f 4절). `?view=playground`.
 * app.js 가 만든 등록부(window.WaskDash)에 자신을 등록한다. app.js 의 함수는 쓰지 않고, 도움 함수는 이 파일 안에 작게 둔다.
 * 모델·도구·서비스에서 온 문자열은 모두 textContent/텍스트 노드로만 넣는다(HTML 문자열 삽입 API, 인라인 스타일 속성 없음. CSP style-src 'self').
 * 쓰기 요청은 WaskDash.writeFetch(P5a 토큰)로만 보낸다. 서버 이벤트 연결을 따로 열지 않고 WaskDash.onSse 로 받는다.
 * 화면 로직(컨텍스트 문장, 요청 본문, 경로 선택, 오류 문구, 질문 상태)은 `@pure-start` 구간에 모아 node 로 시험한다.
 */
'use strict';

(() => {
  if (!window.WaskDash) return;

  // @pure-start pgbase  (test_dashboard.py 가 이 구간을 node 로 실행해 검사한다. DOM 을 쓰지 않는다)
  const str = (v) => (v === null || v === undefined ? '' : String(v));
  const arr = (v) => (Array.isArray(v) ? v : []);
  const num = (v) => (typeof v === 'number' && isFinite(v) ? v : null);
  const QID_RE = /^PL0[2-9ACDEFGHJKMNPQRTWXY]{3}-\d{3,}$/;      // 서비스 입구가 내는 질의 ID(애드온 알파벳에 없는 0 으로 시작)
  const SESSION_RE = /^PL0[2-9ACDEFGHJKMNPQRTWXY]{3}$/;
  const isPgQid = (q) => typeof q === 'string' && QID_RE.test(q);
  const isPgSession = (s) => typeof s === 'string' && SESSION_RE.test(s);
  const INTENTS = [['ask', '자유 질문'], ['hunt', '사냥터'], ['growth', '성장']];
  const TOOL = { wowlocal: '로컬 DB', wowdb: '웹 DB', wowwiki: '위키', wowfstate: '내 정보', wowgame: '게임 조회', WebSearch: '웹 검색', WebFetch: '웹 문서 읽기' };
  const toolLabel = (t) => {
    const k = str(t).replace(/^mcp__([a-z]+)__.*$/, '$1').replace(/^([a-z]+)\..*$/, '$1');
    return TOOL[k] || str(t) || '-';
  };
  const FINAL = ['done', 'error'];
  const isFinal = (s) => FINAL.indexOf(s) >= 0;
  const fmtSec = (n) => (num(n) === null ? '-' : `${n.toFixed(1)}초`);
  const fmtMs = (n) => (num(n) === null ? '-' : n >= 1000 ? `${(n / 1000).toFixed(1)}초` : `${Math.round(n)}ms`);
  const fmtCost = (rec) => {
    if (!rec) return '-';
    if (rec.cost_unknown) return '알 수 없음';
    const c = num(rec.cost_usd);
    return c === null ? '-' : `$${c.toFixed(c < 0.1 ? 4 : 3)}`;
  };
  // @pure-end pgbase

  // @pure-start pgctx  (가정 캐릭터 컨텍스트: 값, 검증, 요청 모양, 화면 문장)
  const ASSUMED = { race: 'Human', faction: 'Alliance', class: 'WARRIOR', level: 60 };
  const ASSUMED_HEAD = '가정 캐릭터(게임 정보 아님)';
  const RACES = [['Human', '인간', 'Alliance'], ['Dwarf', '드워프', 'Alliance'], ['NightElf', '나이트 엘프', 'Alliance'], ['Gnome', '노움', 'Alliance'],
    ['Orc', '오크', 'Horde'], ['Scourge', '언데드', 'Horde'], ['Tauren', '타우렌', 'Horde'], ['Troll', '트롤', 'Horde']];
  const FACTIONS = [['Alliance', '얼라이언스'], ['Horde', '호드']];
  const CLASSES = [['WARRIOR', '전사'], ['PALADIN', '성기사'], ['HUNTER', '사냥꾼'], ['ROGUE', '도적'], ['PRIEST', '사제'],
    ['SHAMAN', '주술사'], ['MAGE', '마법사'], ['WARLOCK', '흑마법사'], ['DRUID', '드루이드']];
  const nameOf = (list, key) => { const f = list.find((x) => x[0] === key); return f ? f[1] : str(key); };
  const raceFaction = (race) => { const f = RACES.find((x) => x[0] === race); return f ? f[2] : null; };
  function ctxDefaults() {
    return { race: ASSUMED.race, faction: ASSUMED.faction, class: ASSUMED.class, level: String(ASSUMED.level), zone: '', subzone: '', xp: '', spec: '' };
  }
  // 입력값 하나라도 서버 규칙(레벨 1~100, 경험치 0~100, 지역 40자, 특성 20자)을 벗어나면 첫 문제 한 건을 돌려준다. 문제가 없으면 null
  function ctxProblem(c) {
    const lv = str(c.level).trim();
    if (!/^\d{1,3}$/.test(lv) || Number(lv) < 1 || Number(lv) > 100) return { field: 'level', message: '레벨은 1에서 100 사이 숫자여야 합니다.' };
    const xp = str(c.xp).trim();
    if (xp !== '' && (!/^\d{1,3}$/.test(xp) || Number(xp) > 100)) return { field: 'xp', message: '경험치는 0에서 100 사이 숫자여야 합니다.' };
    if (str(c.zone).trim().length > 40) return { field: 'zone', message: '지역 이름은 40자까지입니다.' };
    if (str(c.subzone).trim().length > 40) return { field: 'subzone', message: '하위 지역 이름은 40자까지입니다.' };
    if (str(c.spec).trim().length > 20) return { field: 'spec', message: '특성 이름은 20자까지입니다.' };
    return null;
  }
  // 요청의 ctx(36f 2.2): 값이 없는 칸은 빈 문자열·null 로 둔다
  function ctxBody(c) {
    const xp = str(c.xp).trim();
    return {
      preset: 'assumed', race: c.race, faction: c.faction, class: c.class, level: Number(str(c.level).trim()),
      zone: str(c.zone).trim(), subzone: str(c.subzone).trim(), xp: xp === '' ? null : Number(xp), spec: str(c.spec).trim(),
    };
  }
  // 화면에 늘 보이는 문장. 값과 함께 "가정 캐릭터(게임 정보 아님)" 문구가 붙는다
  function ctxLabel(c) {
    const head = `${nameOf(RACES, c.race)} ${nameOf(CLASSES, c.class)} ${str(c.level).trim()}레벨(${nameOf(FACTIONS, c.faction)})`;
    const extra = [];
    if (str(c.zone).trim()) extra.push(`지역 ${str(c.zone).trim()}${str(c.subzone).trim() ? ` ${str(c.subzone).trim()}` : ''}`);
    else if (str(c.subzone).trim()) extra.push(`지역 ${str(c.subzone).trim()}`);
    if (str(c.xp).trim() !== '') extra.push(`경험치 ${str(c.xp).trim()}%`);
    if (str(c.spec).trim()) extra.push(`특성 ${str(c.spec).trim()}`);
    return `${ASSUMED_HEAD}: ${head}${extra.length ? ` · ${extra.join(' · ')}` : ''}`;
  }
  // @pure-end pgctx

  // @pure-start pgreq  (요청 본문: 옵션과 경로 지정)
  // 기본 경로(route 비어 있음)는 options 에 route·model 키를 넣지 않는다. 서비스가 설정에서 고른 경로를 쓴다.
  // 경로를 지정하면 route 와 model(모델 id 또는 null)을 함께 보낸다.
  function askOptions(o) {
    const out = { cache_read: !!o.cacheRead, cache_write: !!o.cacheWrite, persona: o.persona !== false, followup: o.followup !== false };
    if (typeof o.route === 'string' && o.route !== '') {
      out.route = o.route;
      out.model = typeof o.model === 'string' && o.model !== '' ? o.model : null;
    }
    return out;
  }
  function askBody(o) {
    const body = { intent: o.intent, ctx: ctxBody(o.ctx), options: askOptions(o) };
    if (o.session) body.session = o.session;
    if (o.intent === 'ask') body.text = str(o.text).trim();
    return body;
  }
  // @pure-end pgreq

  // @pure-start pgroute  (실행 경로 선택: GET /api/providers 의 행을 그대로 따른다)
  const STATE_TEXT = {
    not_installed: '설치 안 됨', version_unsupported: '지원하지 않는 버전', logged_out: '로그아웃', logging_in: '로그인 진행 중',
    logged_in: '로그인됨', expiring: '곧 만료', expired: '만료됨', rate_limited: '구독 한도에 도달함', policy_blocked: '사용할 수 없음',
    unavailable: '이 빌드에서는 쓸 수 없음', unknown: '확인 안 됨',
  };
  const GATE_TEXT = { adapter_missing: '이 빌드에는 연결 어댑터가 없음', not_eligible: '관문 전' };
  const BAD_STATES = ['not_installed', 'version_unsupported', 'logged_out', 'expired', 'policy_blocked', 'rate_limited', 'unavailable'];
  const stateText = (st) => STATE_TEXT[st && st.state] || `확인하지 못한 상태(${str(st && st.state) || '없음'})`;
  // 경로 행 하나의 사유: 상태, 관문, 고를 수 없음 순. 고를 수 있는 행에도 상태는 늘 붙는다
  function routeReason(r) {
    const parts = [stateText(r.status)];
    const gate = r.gate || {};
    if (gate.passed === false) {
      const g = GATE_TEXT[gate.reason] || (gate.reason ? `관문: ${str(gate.reason)}` : '관문 전');
      parts.push(r.selectable === true ? `${g}(개발 시험으로 고를 수 있음)` : g);
    }
    if (r.selectable !== true) parts.push('고를 수 없음');
    return parts.join(' · ');
  }
  // 고를 수 있지만 보내면 서버가 거부할 수 있는 상태
  const routeWarn = (r) => (r.selectable === true && BAD_STATES.indexOf(r.status && r.status.state) >= 0 ? '이 경로는 지금 상태에서 질문을 거부할 수 있습니다.' : '');
  // 고를 수 있는지는 서버가 준 selectable 하나만 본다(관문 통과 여부나 상태로 따로 막지 않는다)
  function routeChoices(data) {
    return arr(data && data.routes).filter((r) => r && typeof r.id === 'string').map((r) => ({
      id: r.id, label: str(r.label) || r.id, enabled: r.selectable === true, reason: routeReason(r), warn: routeWarn(r),
      models: arr(r.models).map((m) => ({ id: m && typeof m.id === 'string' ? m.id : null, label: str(m && m.label) || str(m && m.id) || 'CLI 기본', def: !!(m && m.default) })),
    }));
  }
  function defaultModel(choice) {
    const d = choice.models.find((m) => m.def) || choice.models[0];
    return d ? d.id : null;
  }
  // 저장된 선택이 지금 목록에서 고를 수 있는 경로인지 확인한다. 아니면 기본 경로(빈 값)로 돌아간다.
  function routeSelection(choices, route, model) {
    if (!route) return { route: '', model: null };
    const c = choices.find((x) => x.id === route);
    if (!c || !c.enabled) return { route: '', model: null };
    const ok = c.models.some((m) => m.id === model);
    return { route: c.id, model: ok ? model : defaultModel(c) };
  }
  // 기본 경로 항목의 글자와, 그 경로가 지금 가리키는 곳(설정에서 고른 경로와 모델)
  const DEFAULT_ROUTE_LABEL = '기본 경로(설정에서 고른 경로)';
  function defaultRouteDetail(data) {
    const sel = data && data.selection;
    if (!sel || !sel.route) return '설정에서 고른 경로가 없습니다';
    const r = arr(data.routes).find((x) => x && x.id === sel.route);
    const m = r ? arr(r.models).find((x) => x && x.id === sel.model) : null;
    return `${r ? str(r.label) : sel.route}${m ? ` · ${str(m.label)}` : ''}`;
  }
  // 머리의 "실행" 한 줄. providers 응답을 우선하고, 없으면(404 등) capabilities.executor 로 대신한다.
  function execText(prov, caps) {
    if (prov && prov.selection) {
      const sel = prov.selection;
      if (!sel.route) return '실행: 선택한 경로 없음';
      const r = arr(prov.routes).find((x) => x && x.id === sel.route);
      const m = r ? arr(r.models).find((x) => x && x.id === sel.model) : null;
      const model = m ? `${str(m.label)}${m.id ? `(${m.id})` : ''}` : (sel.model || '모델 기본');
      return `실행: ${r ? str(r.label) : sel.route} · ${model} · ${r ? stateText(r.status) : '상태 미상'}`;
    }
    const ex = caps && caps.executor;
    if (!ex) return '실행: 확인하지 못함';
    return `실행: ${ex.route_id || '경로 미상'} · ${ex.model || '모델 기본'}`;
  }
  const SETUP_REASON = {
    no_selection: '사용할 모델 경로를 고르지 않았습니다.', notice_required: '고른 경로의 안내를 확인하지 않았습니다.',
    not_installed: '고른 경로의 CLI 가 설치돼 있지 않습니다.', version_unsupported: '고른 경로의 CLI 버전이 지원 범위 밖입니다.',
    policy_blocked: '고른 경로를 지금 쓸 수 없습니다.', logged_out: '고른 경로에 로그인하지 않았습니다.', expired: '고른 경로의 로그인이 만료됐습니다.',
    unknown: '모델 경로의 상태를 확인하지 못했습니다.', not_eligible: '고른 경로는 아직 활성 경로로 쓸 수 없습니다.',
    unavailable: '고른 경로를 이 빌드에서는 쓸 수 없습니다.', adapter_missing: '고른 경로를 이 빌드에서는 쓸 수 없습니다.',
  };
  const setupText = (prov) => {
    const s = prov && prov.setup;
    return `${(s && SETUP_REASON[s.reason]) || '모델 경로가 준비되지 않았습니다.'} 모델 선택에서 경로를 준비한 뒤 보내세요.`;
  };
  // @pure-end pgroute

  // @pure-start pgerr  (오류 문구. 요청 응답의 오류와 질의 기록의 err 는 서로 다른 표다)
  const FIELD_NAME = {
    body: '요청 본문', text: '질문', intent: '질문 유형', session: '대화', ctx: '가정 캐릭터', options: '옵션',
    'ctx.race': '종족', 'ctx.faction': '진영', 'ctx.class': '직업', 'ctx.level': '레벨', 'ctx.zone': '지역', 'ctx.subzone': '하위 지역',
    'ctx.xp': '경험치', 'ctx.spec': '특성 이름', 'ctx.preset': '가정 캐릭터', 'options.cache_read': '캐시 읽기', 'options.cache_write': '캐시 쓰기',
    'options.persona': '페르소나', 'options.followup': '후속 질문', 'options.route': '실행 경로', 'options.model': '모델',
    race: '종족', faction: '진영', class: '직업', level: '레벨',
  };
  const fieldName = (f) => FIELD_NAME[str(f)] || str(f) || '알 수 없는 항목';
  // 질문 보내기(POST /api/playground/ask)가 거부될 때의 문구. status 는 HTTP 상태, body 는 JSON 본문(없으면 null)
  function askErrorText(status, body, retryAfter) {
    const code = body && typeof body.error === 'string' ? body.error : '';
    const field = body && typeof body.field === 'string' ? body.field : '';
    if (status === 400 && code === 'bad_query') {
      if (field === 'options.route' || field === 'options.model') return '이 서비스는 질문마다 경로를 지정받지 못합니다. 실행 경로를 기본 경로로 두고 보내세요.';
      return `질문 형식이 올바르지 않습니다: ${fieldName(field)}`;
    }
    if (status === 409 && code === 'paused') return '질문 처리가 멈춰 있습니다. 트레이에서 다시 시작한 뒤 보내세요.';
    if (status === 409 && code === 'busy') return '이 대화의 앞 질문이 아직 끝나지 않았습니다.';
    if (status === 409 && code === 'queue_full') return 'playground 대기 질문이 많습니다. 잠시 뒤 다시 보내세요.';
    if (status === 409 && code === 'gate') {
      const g = body && body.gate && typeof body.gate.reason === 'string' ? body.gate.reason : '';
      return `고른 경로의 관문을 통과하지 못했습니다${g ? `: ${GATE_TEXT[g] || g}` : '.'}`;
    }
    if (status === 429) {
      const n = Math.ceil(Number(retryAfter));
      return `요청이 너무 잦습니다. ${n > 0 && isFinite(n) ? `${n}초 뒤` : '잠시 뒤'} 다시 보내세요.`;
    }
    if (status === 413) return '질문이 너무 깁니다. 질문을 줄여 다시 보내세요.';
    if (status === 415) return '요청 형식을 서비스가 받지 못했습니다(415). 페이지를 새로 고치세요.';
    if (status === 403) return code === 'bad_token' ? '요청 토큰이 맞지 않습니다. 페이지를 새로 고치세요.' : '서비스가 요청을 거부했습니다(403). 페이지를 새로 고친 뒤 다시 보내세요.';
    if (status === 421) return '서비스가 이 주소의 요청을 받지 않습니다(421). 대시보드를 서비스가 알려 준 주소로 여세요.';
    if (status === 404) return '이 서비스에는 playground 가 없습니다. 서비스를 새 버전으로 바꾸세요.';
    if (status === 500) return '질문을 접수하지 못했습니다. 서비스 로그를 확인하세요.';
    const msg = body && typeof body.message === 'string' ? body.message : '';
    return msg || `보내지 못했습니다(${status || '연결 실패'}).`;
  }
  // 질의 기록의 err 코드. 정확히 일치를 먼저 보고, 없으면 부분 일치. 모르는 코드는 코드를 그대로 보인다.
  // bad_query 와 slots 는 대시보드 기본 문구가 게임·애드온 안내라서 playground 용으로 바꾼다.
  const REC_ERRORS = [
    ['auth_required', '로그인이 필요합니다. 모델 선택 화면에서 다시 로그인하세요.'],
    ['rate_limited', '구독 한도에 도달했습니다. 한도가 풀린 뒤 다시 질문하세요.'],
    ['entitlement_missing', '이 계정으로는 고른 모델을 쓸 수 없습니다. 모델 선택 화면에서 모델이나 경로를 바꾸세요.'],
    ['policy_blocked', '고른 경로를 지금 쓸 수 없습니다. 모델 선택 화면에서 경로를 확인하세요.'],
    ['cli_version_unsupported', '설치된 CLI 버전이 지원 범위 밖입니다. 모델 선택 화면에서 상태를 확인하세요.'],
    ['cli_missing', '고른 경로의 CLI 를 찾지 못했습니다. 모델 선택 화면에서 설치 안내를 확인하세요.'],
    ['cmdline_too_long', '질문이 너무 길어 CLI 명령줄 한도를 넘었습니다. 질문을 줄여 다시 시도하세요.'],
    ['adapter_missing', '이 빌드에는 고른 경로의 연결 어댑터가 없습니다. 모델 선택 화면에서 다른 경로를 고르세요.'],
    ['unsupported_capability', '고른 경로의 실행기가 아직 이 기능을 지원하지 않습니다.'],
    ['isolation_violation', '허용하지 않은 도구 사용이 감지되어 결과를 버렸습니다.'],
    ['transient_network', '네트워크 연결에 실패했습니다. 잠시 후 다시 질문하세요.'],
    ['login_timeout', '로그인 시간이 지나 중단됐습니다. 모델 선택 화면에서 다시 시도하세요.'],
    ['login_cancelled', '로그인을 취소했습니다.'],
    ['login_state_mismatch', '로그인 응답이 이 요청과 맞지 않아 버렸습니다. 다시 시도하세요.'],
    ['giveup', '취소됨: 조사를 시작하기 전에 취소된 질문입니다.'],
    ['deep_timeout', '자세한 답이 제한 시간 안에 끝나지 않았습니다.'],
    ['deep_fail', '자세한 답을 만들지 못했습니다.'],
    ['killed', '진행 중이던 조사가 중단됐습니다.'],
    ['slots', 'playground 에는 해당 없는 오류입니다(게임 슬롯을 쓰지 않습니다). 서비스 로그를 확인하세요.'],
    ['claude CLI not found', 'claude CLI를 찾지 못했습니다. 이 PC에 Claude Code가 설치돼 있고 PATH에 있는지 확인하세요.'],
    ['daily_budget', '오늘 쓸 수 있는 예산을 다 썼습니다. 내일 다시 질문하거나 일일 예산 설정을 늘리세요.'],
    ['budget', '요청당 예산 상한에 걸려 조사가 중단됐습니다. 질문을 좁히거나 예산 상한을 늘리세요.'],
    ['timeout', '조사가 제한 시간 안에 끝나지 않았습니다. 잠시 후 다시 질문하세요.'],
    ['stall', '단계가 응답하지 않아 중단했습니다(멈춤 감지). 수집된 자료가 없어 답을 만들지 못했습니다.'],
    ['internal', '질문을 접수하지 못했습니다. 서비스 로그를 확인하세요.'],
    ['bad_query', '질문 형식이 올바르지 않아 처리하지 않았습니다. 가정 캐릭터와 질문 내용을 확인하세요.'],
  ];
  function recErrorText(err) {
    const e = str(err);
    if (!e) return '';
    const hit = REC_ERRORS.find(([k]) => k === e) || REC_ERRORS.find(([k]) => e.indexOf(k) >= 0);
    return hit ? hit[1] : `오류(${e})`;
  }
  const CANCEL_TEXT = {
    skipped: '취소했습니다. 조사를 시작하기 전이라 비용이 들지 않았습니다.',
    suppressed: '취소했습니다. 이미 시작한 조사는 끝날 때까지 돌고 결과는 보이지 않습니다.',
    finished: '이미 끝난 질문이라 취소할 것이 없습니다.',
    unknown: '이 질문은 취소할 수 없습니다(서비스가 모르는 질문입니다).',
  };
  const cancelText = (result) => CANCEL_TEXT[result] || `취소 결과를 확인하지 못했습니다(${str(result) || '없음'}).`;
  // @pure-end pgerr

  // @pure-start pgturn  (질문 한 건의 상태: SSE 이벤트를 받아 갱신한다)
  function newTurn(resp, info) {
    return {
      qid: str(resp.qid), session: str(resp.session), question: str(info.question), intent: str(info.intent), ctx: info.ctx || null,
      ctxLabel: info.ctx ? ctxLabel(info.ctx) : str(resp.ctx_label), routeText: str(info.routeText),
      status: str(resp.status) || 'queued', stage: 'queued', tools: {}, progress: null, facts: [], sum: null, detail: null, trace: [],
      tracePrompt: null, err: '', cancel: '', t0: Date.now() / 1000, sendTools: arr(resp.tools),
    };
  }
  // 이 질문의 이벤트만 받는다(버스는 하나라 다른 질문의 이벤트도 흐른다). 바뀌었으면 true
  function applyEvent(turn, name, d) {
    if (!turn || !d || typeof d !== 'object' || d.qid !== turn.qid) return false;
    switch (name) {
      case 'query':
        turn.sum = d;
        turn.status = str(d.status) || turn.status;
        if (d.err) turn.err = str(d.err);
        return true;
      case 'stage':
        turn.stage = str(d.stage) || turn.stage;
        turn.tools = d.tools && typeof d.tools === 'object' ? d.tools : turn.tools;
        return true;
      case 'progress':
        turn.progress = { stage: str(d.stage), label: str(d.label), n: num(d.n), ms: num(d.ms) };
        for (const f of arr(d.facts)) if (f && str(f.text) && !turn.facts.some((x) => x === str(f.text))) turn.facts.push(str(f.text));
        if (!isFinal(turn.status)) turn.status = turn.status === 'queued' ? 'running' : turn.status;
        return true;
      case 'answer':
        turn.detail = d;
        turn.status = str(d.status) || turn.status;
        if (d.err) turn.err = str(d.err);
        return true;
      case 'pg_trace':
        if (turn.trace.some((e) => e.seq === d.seq)) return false;
        turn.trace.push(d);
        turn.trace.sort((a, b) => a.seq - b.seq);
        if (turn.trace.length > 500) turn.trace.splice(0, turn.trace.length - 500);
        return true;
      default:
        return false;
    }
  }
  // 토큰({q:123} 등)을 이름으로. 이름을 모르면 종류와 번호로 보인다
  const KIND_KO = { s: '기술', i: '아이템', q: '퀘스트', g: 'NPC' };
  function lineText(line, ents) {
    return str(line).replace(/\{([siqg]):(\d{1,8})\}|\{m:([^{}@\n]{1,60})@(-?\d{1,3}(?:\.\d+)?),\s*(-?\d{1,3}(?:\.\d+)?)\}/g, (_, k, id, mn, mx, my) => {
      if (mn !== undefined) return `${mn} (${mx}, ${my})`;
      const e = ents && ents[`${k}:${Number(id)}`];
      return (e && (e.ko || e.n)) || `${KIND_KO[k]} ${id}`;
    });
  }
  const turnRec = (t) => t.detail || t.sum || {};
  const toolTotal = (rec) => Object.values(rec.tools && typeof rec.tools === 'object' ? rec.tools : {}).reduce((a, n) => a + (num(n) || 0), 0);
  // 도구를 하나도 쓰지 않은 완료 답(캐시 적중 제외). 하네스가 신뢰도를 낮춘다
  function noToolAnswer(turn) {
    const rec = turnRec(turn);
    return turn.status === 'done' && !rec.cached && !!turn.detail && toolTotal(rec) === 0 && arr(rec.calls).length === 0;
  }
  function turnActive(t) { return !!t && !isFinal(t.status); }
  // 보내기를 막는 사유(없으면 빈 문자열). 막는 순서가 곧 화면에 보이는 우선순위다.
  function sendBlock(s) {
    if (s.noService) return '이 서비스에는 playground 가 없습니다. 서비스를 새 버전으로 바꾸세요.';
    if (s.active) return '앞 질문이 끝나기를 기다리는 중입니다. 끝나면 보낼 수 있습니다.';
    if (s.intent === 'ask' && !str(s.text).trim()) return '';
    if (s.intent === 'ask' && str(s.text).length > s.textMax) return `질문은 ${s.textMax}자까지입니다.`;
    if (s.ctxProblem) return s.ctxProblem.message;
    if (!s.route && s.ready === false) return s.setupText;
    if (s.route && s.routeBlocked) return s.routeBlocked;
    return '';
  }
  // @pure-end pgturn

  // @pure-start pgtrace  (트레이스 패널의 표시용 값)
  const STAGE_NAME = { queued: '접수', research: '조사 중', compose: '답변 작성 중', done: '완료', error: '오류' };
  const MARK_NAME = { exec: '실행 시작', first: '첫 출력', compose: '답 작성 시작' };
  const stageName = (n) => STAGE_NAME[n] || str(n);
  // 단계 막대: 각 단계가 다음 단계 시작까지 걸린 시간. 마지막 단계는 0 으로 둔다.
  function stageBars(detail) {
    const st = arr(detail && detail.stages).filter((x) => x && typeof x.name === 'string');
    return st.map((x, i) => {
      const next = st[i + 1];
      const t = num(x.t) === null ? 0 : x.t;
      return { name: stageName(x.name), t, dur: next && num(next.t) !== null ? Math.max(0, next.t - t) : 0 };
    });
  }
  function markRows(detail) {
    const m = detail && detail.marks && typeof detail.marks === 'object' ? detail.marks : {};
    return Object.keys(m).filter((k) => num(m[k]) !== null).map((k) => ({ name: MARK_NAME[k] || k, t: m[k] })).sort((a, b) => a.t - b.t);
  }
  // 도구 호출 표 한 줄: 시작·끝은 질문 접수 기준 초. 끝이 없으면 아직 돌고 있는 호출이다
  function callRows(detail) {
    return arr(detail && detail.calls).filter((c) => c && typeof c === 'object').map((c) => ({
      name: toolLabel(c.name), full: str(c.name), tier: str(c.tier), t0: num(c.t0), t1: num(c.t1),
      state: c.ok === true ? '성공' : c.ok === false ? '실패' : (num(c.t1) === null ? '진행 중' : '-'),
      bytes: num(c.bytes), prefetch: !!c.pf,
    }));
  }
  function usageRows(detail) {
    const t = detail && detail.timing && typeof detail.timing === 'object' ? detail.timing : {};
    const u = t.usage && typeof t.usage === 'object' ? t.usage : null;
    const rows = [];
    if (u) {
      for (const [k, label] of [['input_tokens', '입력 토큰'], ['output_tokens', '출력 토큰'], ['cache_read_input_tokens', '캐시 읽기 토큰'], ['cache_creation_input_tokens', '캐시 쓰기 토큰']]) {
        if (num(u[k]) !== null) rows.push([label, String(u[k])]);
      }
    } else {
      rows.push(['토큰', '기록 없음(가짜 실행기는 토큰을 세지 않습니다)']);
    }
    rows.push(['비용', fmtCost(detail)]);
    if (num(detail && detail.ms) !== null) rows.push(['걸린 시간', fmtMs(detail.ms)]);
    return rows;
  }
  // 이벤트 한 줄(요약): "#3 tool_result wowdb ok 1.2KB"
  function eventLine(e) {
    const parts = [`#${e.seq}`, str(e.type)];
    if (e.tier) parts.push(`[${e.tier}]`);
    if (e.name) parts.push(toolLabel(e.name));
    if (e.ok === true) parts.push('성공'); else if (e.ok === false) parts.push('실패');
    if (num(e.bytes) !== null) parts.push(`${e.bytes}B`);
    if (num(e.ms) !== null) parts.push(fmtMs(e.ms));
    return parts.join(' ');
  }
  // @pure-end pgtrace

  // ------------------------------------------------------------------ 도움 함수
  function h(tag, attrs, ...kids) {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v === null || v === undefined || v === false) continue;
      if (k === 'text') el.textContent = String(v);
      else if (k === 'on') for (const [ev, fn] of Object.entries(v)) el.addEventListener(ev, fn);
      else if (k === 'value') el.value = String(v);
      else el.setAttribute(k, v === true ? '' : String(v));
    }
    for (const k of kids.flat(Infinity)) {
      if (k === null || k === undefined || k === false) continue;
      el.appendChild(k instanceof Node ? k : document.createTextNode(String(k)));
    }
    return el;
  }
  const lsGet = (k) => { try { return localStorage.getItem(k); } catch (_) { return null; } };
  const lsSet = (k, v) => { try { localStorage.setItem(k, v); } catch (_) { /* 저장하지 못해도 이번 창에는 적용 */ } };
  const KEY_CACHE_READ = 'wowf-pg-cache-read';
  const KEY_CACHE_WRITE = 'wowf-pg-cache-write';
  const POLL_MS = 2500;          // SSE 가 늦거나 끊겨도 진행 중 질문의 기록을 읽는 간격
  const REFRESH_MS = 20000;      // 실행 경로·도구 상태를 다시 읽는 간격

  async function jget(url) {
    const r = await fetch(url, { cache: 'no-store' });
    let data = null;
    try { data = await r.json(); } catch (_) { /* 본문이 JSON 이 아님 */ }
    return { ok: r.ok, status: r.status, data };
  }

  // ------------------------------------------------------------------ 상태
  const S = {
    root: null, els: {},
    caps: null, capsStatus: 0,            // GET /api/playground/capabilities
    prov: null, provStatus: 0,            // GET /api/providers
    choices: [],
    route: '', model: null,               // 질문마다 고르는 실행 경로(빈 값이 기본 경로)
    ctx: ctxDefaults(), intent: 'ask',
    opts: { cacheRead: lsGet(KEY_CACHE_READ) === '1', cacheWrite: lsGet(KEY_CACHE_WRITE) === '1', persona: true, followup: true },
    session: null, sessions: [],
    turns: [], selected: null, traceOpen: true, rawOpen: false, raw: {}, confirmCancel: false,
    note: '', noteKind: '', queue: null, sending: false, turnEls: new Map(), announced: new Map(),
  };
  const turnOf = (qid) => S.turns.find((t) => t.qid === qid) || null;
  const sessionTurns = () => S.turns.filter((t) => t.session === S.session);
  const activeTurn = () => sessionTurns().find(turnActive) || null;
  const selectedTurn = () => turnOf(S.selected) || sessionTurns().slice(-1)[0] || null;
  const textMax = () => num(S.caps && S.caps.limits && S.caps.limits.text_max) || 200;

  function setNote(text, kind) { S.note = text || ''; S.noteKind = kind || ''; renderNote(); }

  // ------------------------------------------------------------------ 데이터 읽기
  async function loadCaps() {
    try {
      const r = await jget('/api/playground/capabilities');
      S.capsStatus = r.status;
      S.caps = r.ok ? r.data : null;
    } catch (_) { S.capsStatus = 0; S.caps = null; }
  }
  async function loadProviders() {
    try {
      const r = await jget('/api/providers');
      S.provStatus = r.status;
      S.prov = r.ok ? r.data : null;
    } catch (_) { S.provStatus = 0; S.prov = null; }
    S.choices = routeChoices(S.prov);
    const sel = routeSelection(S.choices, S.route, S.model);
    S.route = sel.route; S.model = sel.model;
  }
  async function loadSessions() {
    try {
      const r = await jget('/api/playground/sessions');
      S.sessions = r.ok && Array.isArray(r.data) ? r.data : [];
    } catch (_) { S.sessions = []; }
  }
  async function refreshAll() {
    await Promise.all([loadCaps(), loadProviders(), loadSessions()]);
    renderAll();
  }

  // ------------------------------------------------------------------ 질문 보내기·취소
  function routeLabelText() {
    if (!S.route) return '기본 경로';
    const c = S.choices.find((x) => x.id === S.route);
    const m = c ? c.models.find((x) => x.id === S.model) : null;
    return `${c ? c.label : S.route}${m ? ` · ${m.label}` : ''}`;
  }
  function currentBlock() {
    const c = S.route ? S.choices.find((x) => x.id === S.route) : null;
    return sendBlock({
      noService: S.capsStatus === 404, active: !!activeTurn() || S.sending, intent: S.intent, text: S.els.text ? S.els.text.value : '', textMax: textMax(),
      ctxProblem: ctxProblem(S.ctx), route: S.route, ready: S.prov ? S.prov.ready : null, setupText: setupText(S.prov),
      routeBlocked: S.route && (!c || !c.enabled) ? '고른 경로를 지금은 쓸 수 없습니다. 기본 경로로 보내세요.' : '',
    });
  }
  function canSend() {
    if (S.intent === 'ask' && !str(S.els.text.value).trim()) return false;
    return currentBlock() === '';
  }
  async function submit() {
    const block = currentBlock();
    if (block) { setNote(block, 'warn'); return; }
    if (S.intent === 'ask' && !str(S.els.text.value).trim()) { S.els.text.focus(); return; }
    const info = { question: S.intent === 'ask' ? str(S.els.text.value).trim() : '', intent: S.intent, ctx: { ...S.ctx }, routeText: routeLabelText() };
    const body = askBody({ intent: S.intent, text: S.els.text.value, ctx: S.ctx, session: S.session, route: S.route, model: S.model, ...S.opts });
    S.sending = true; renderComposer();
    try {
      const r = await window.WaskDash.writeFetch('/api/playground/ask', {
        method: 'POST', cache: 'no-store', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
      });
      let data = null;
      try { data = await r.json(); } catch (_) { /* 본문이 JSON 이 아님 */ }
      if (!r.ok || !data || typeof data.qid !== 'string') {
        setNote(askErrorText(r.status, data, r.headers.get('Retry-After')), 'err');
      } else {
        const turn = newTurn(data, info);
        S.session = turn.session || S.session;
        S.turns.push(turn);
        S.selected = turn.qid;
        S.els.text.value = '';
        S.raw = {};
        setNote('', '');
        if (isFinal(turn.status)) fetchDetail(turn.qid);
        loadSessions().then(renderSessions);
        loadTrace(turn.qid);
      }
    } catch (_) {
      setNote('서비스에 연결하지 못했습니다. 서비스가 켜져 있는지 확인하세요.', 'err');
    }
    S.sending = false;
    renderAll();
    if (!S.els.text.disabled) S.els.text.focus();
  }
  async function cancel() {
    const t = activeTurn();
    S.confirmCancel = false;
    if (!t) { renderComposer(); return; }
    try {
      const r = await window.WaskDash.writeFetch('/api/playground/cancel', {
        method: 'POST', cache: 'no-store', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ qid: t.qid }),
      });
      let data = null;
      try { data = await r.json(); } catch (_) { /* 본문이 JSON 이 아님 */ }
      if (r.ok && data && typeof data.result === 'string') {
        t.cancel = data.result;
        setNote(cancelText(data.result), data.result === 'unknown' ? 'warn' : 'ok');
        if (data.result === 'skipped') { t.status = 'error'; t.err = t.err || 'giveup'; }
      } else {
        setNote(`취소하지 못했습니다(${r.status}).`, 'err');
      }
    } catch (_) {
      setNote('서비스에 연결하지 못해 취소하지 못했습니다.', 'err');
    }
    renderAll();
  }
  async function fetchDetail(qid) {
    const t = turnOf(qid);
    if (!t) return;
    try {
      const r = await jget(`/api/query/${encodeURIComponent(qid)}`);
      if (r.ok && r.data && r.data.qid === qid) { t.detail = r.data; t.status = str(r.data.status) || t.status; if (r.data.err) t.err = str(r.data.err); }
    } catch (_) { /* 다음 이벤트나 폴링이 다시 읽는다 */ }
    renderTurn(t);
    renderTrace();
    if (isFinal(t.status)) loadTrace(qid);
  }
  async function loadTrace(qid, raw) {
    const t = turnOf(qid);
    if (!t) return;
    try {
      const r = await jget(`/api/playground/trace/${encodeURIComponent(qid)}${raw ? '?raw=1' : ''}`);
      if (r.ok && r.data) {
        if (raw) S.raw[qid] = r.data;
        else { t.tracePrompt = r.data.prompt || null; t.traceTruncated = !!r.data.truncated; }
      }
    } catch (_) { /* 트레이스는 없어도 질문은 돈다 */ }
    renderTrace();
  }

  // ------------------------------------------------------------------ SSE
  const CHANGED = new Set();
  let flushTimer = null;
  function flushSoon(qid) {
    CHANGED.add(qid);
    if (flushTimer) return;
    flushTimer = setTimeout(() => {
      flushTimer = null;
      const list = [...CHANGED]; CHANGED.clear();
      for (const q of list) {
        const t = turnOf(q);
        if (!t) continue;
        renderTurn(t);
        if (isFinal(t.status) && !t.detail) fetchDetail(q);
        if (isFinal(t.status) && !t.finalSeen) { t.finalSeen = true; loadTrace(q); loadSessions().then(renderSessions); loadCaps().then(renderHead); }
      }
      renderComposer();
      renderTrace();
    }, 60);
  }
  function onEvent(name) {
    return (d) => {
      if (!d || typeof d !== 'object' || !isPgQid(d.qid)) return;
      const t = turnOf(d.qid);
      if (t && applyEvent(t, name, d)) flushSoon(d.qid);
    };
  }
  function onState(st) {
    if (st && st.queue) { S.queue = st.queue; renderHead(); }
  }

  // ------------------------------------------------------------------ 그리기: 머리
  function renderHead() {
    const e = S.els;
    if (!e.head) return;
    e.exec.textContent = execText(S.prov, S.caps);
    e.fake.hidden = !(S.caps && S.caps.executor && S.caps.executor.fake);
    e.tools.replaceChildren(h('span', { class: 'pg-tools-label', text: '도구' }), ...arr(S.caps && S.caps.tools).map((t) => {
      const on = !!t.active;
      return h('span', { class: `pg-tool ${on ? 'pg-tool-on' : 'pg-tool-off'}`, title: str(t.reason) || (on ? '붙어 있습니다' : '붙지 않습니다'), 'aria-label': `${str(t.label)} ${on ? '켜짐' : '꺼짐'}${t.reason ? `: ${t.reason}` : ''}` },
        h('span', { class: 'pg-dot', 'aria-hidden': 'true', text: on ? '●' : '○' }), ` ${str(t.label)}`);
    }));
    if (S.caps && S.caps.grounding) e.tools.appendChild(h('span', { class: `pg-tool ${S.caps.grounding.active ? 'pg-tool-on' : 'pg-tool-off'}`, title: str(S.caps.grounding.reason) || '근거 검증이 켜져 있습니다' },
      h('span', { class: 'pg-dot', 'aria-hidden': 'true', text: S.caps.grounding.active ? '●' : '○' }), ' 근거 검증'));
    const q = S.queue;
    e.queue.textContent = q ? `대기 ${num(q.pending) || 0} · 실행 ${num(q.running) || 0}` : '';
    const needSetup = S.prov && S.prov.ready === false;
    e.setup.hidden = !needSetup;
    if (needSetup) e.setupText.textContent = setupText(S.prov);
    const noSvc = S.capsStatus === 404;
    e.nosvc.hidden = !noSvc;
  }

  // ------------------------------------------------------------------ 그리기: 컨텍스트·옵션·경로
  function field(label, control, id, note) {
    return h('div', { class: 'pg-field' }, h('label', { for: id, class: 'pg-label', text: label }), control, note || null);
  }
  function selectOf(id, list, value, onChange) {
    const el = h('select', { id, class: 'pg-input' }, list.map(([k, label]) => h('option', { value: k, text: label })));
    el.value = value;
    el.addEventListener('change', () => onChange(el.value));
    return el;
  }
  function buildContext() {
    const e = S.els;
    const sync = () => { e.ctxLabel.textContent = ctxLabel(S.ctx); const p = ctxProblem(S.ctx); e.ctxProblem.textContent = p ? p.message : ''; renderComposer(); };
    e.race = selectOf('pg-race', RACES.map((r) => [r[0], r[1]]), S.ctx.race, (v) => {
      S.ctx.race = v;
      const f = raceFaction(v);
      if (f) { S.ctx.faction = f; e.faction.value = f; }
      sync();
    });
    e.faction = selectOf('pg-faction', FACTIONS, S.ctx.faction, (v) => { S.ctx.faction = v; sync(); });
    e.klass = selectOf('pg-class', CLASSES, S.ctx.class, (v) => { S.ctx.class = v; sync(); });
    const inp = (id, key, extra) => {
      const el = h('input', { id, class: 'pg-input', type: 'text', autocomplete: 'off', spellcheck: 'false', ...extra, value: S.ctx[key] });
      el.addEventListener('input', () => { S.ctx[key] = el.value; sync(); });
      return el;
    };
    e.level = inp('pg-level', 'level', { inputmode: 'numeric', maxlength: '3' });
    e.zone = inp('pg-zone', 'zone', { maxlength: '60', placeholder: '비워 두면 쓰지 않음' });
    e.subzone = inp('pg-subzone', 'subzone', { maxlength: '60', placeholder: '비워 두면 쓰지 않음' });
    e.xp = inp('pg-xp', 'xp', { inputmode: 'numeric', maxlength: '3', placeholder: '0~100' });
    e.spec = inp('pg-spec', 'spec', { maxlength: '30', placeholder: '예: 야생' });
    e.ctxLabel = h('p', { class: 'pg-ctx-label', id: 'pg-ctx-label' });
    e.ctxProblem = h('p', { class: 'pg-problem', role: 'alert' });
    const reset = h('button', { type: 'button', class: 'btn btn-ghost btn-sm', on: { click: () => {
      S.ctx = ctxDefaults();
      e.race.value = S.ctx.race; e.faction.value = S.ctx.faction; e.klass.value = S.ctx.class;
      for (const k of ['level', 'zone', 'subzone', 'xp', 'spec']) e[k].value = S.ctx[k];
      sync();
    } } }, '기본값으로');
    const box = h('section', { class: 'pg-box pg-ctx', 'aria-labelledby': 'pg-ctx-title' },
      h('h3', { class: 'pg-h', id: 'pg-ctx-title', text: '가정 캐릭터' }),
      e.ctxLabel,
      h('p', { class: 'pg-hint', text: '게임에 연결하지 않아 실제 캐릭터 정보가 없습니다. 이 값은 모델에게 보내는 가정입니다.' }),
      field('종족', e.race, 'pg-race'), field('진영', e.faction, 'pg-faction'), field('직업', e.klass, 'pg-class'), field('레벨', e.level, 'pg-level'),
      field('지역', e.zone, 'pg-zone'), field('하위 지역', e.subzone, 'pg-subzone'), field('경험치(%)', e.xp, 'pg-xp'), field('특성 이름', e.spec, 'pg-spec'),
      e.ctxProblem, h('div', { class: 'pg-row' }, reset));
    sync();
    return box;
  }
  function toggleBtn(label, title, get, set) {
    const b = h('button', { type: 'button', class: 'btn toggle', title, 'aria-pressed': String(!!get()) }, label);
    b.addEventListener('click', () => { set(!get()); b.setAttribute('aria-pressed', String(!!get())); });
    return b;
  }
  function buildOptions() {
    return h('section', { class: 'pg-box pg-opts', 'aria-labelledby': 'pg-opt-title' },
      h('h3', { class: 'pg-h', id: 'pg-opt-title', text: '옵션' }),
      h('div', { class: 'pg-toggles', role: 'group', 'aria-labelledby': 'pg-opt-title' },
        toggleBtn('캐시 읽기', '켜면 같은 질문의 저장된 답을 먼저 찾습니다. 끄면 하네스를 실제로 돌립니다.', () => S.opts.cacheRead, (v) => { S.opts.cacheRead = v; lsSet(KEY_CACHE_READ, v ? '1' : '0'); }),
        toggleBtn('캐시 쓰기', '켜면 이 답을 답 캐시에 저장합니다. 가정 캐릭터로 만든 답이 게임 질문에 돌아갈 수 있습니다.', () => S.opts.cacheWrite, (v) => { S.opts.cacheWrite = v; lsSet(KEY_CACHE_WRITE, v ? '1' : '0'); }),
        toggleBtn('페르소나', '페르소나 설정(이름·말투)을 질문에 붙입니다.', () => S.opts.persona, (v) => { S.opts.persona = v; }),
        toggleBtn('후속 질문', '같은 대화의 앞 질문(최근 4턴)을 맥락으로 붙입니다. 켜면 답 캐시를 쓰지 않습니다.', () => S.opts.followup, (v) => { S.opts.followup = v; })));
  }
  function renderRoute() {
    const e = S.els;
    if (!e.route) return;
    e.route.replaceChildren(h('option', { value: '', text: DEFAULT_ROUTE_LABEL }),
      ...S.choices.map((c) => h('option', { value: c.id, disabled: c.enabled ? null : true, text: `${c.label} — ${c.reason}` })));
    e.route.value = S.route;
    const c = S.route ? S.choices.find((x) => x.id === S.route) : null;
    e.model.replaceChildren(...(c ? c.models : []).map((m) => h('option', { value: m.id === null ? '' : m.id, text: `${m.label}${m.id ? `(${m.id})` : ''}` })));
    e.model.disabled = !c || c.models.length < 2;
    if (c) e.model.value = S.model === null ? '' : S.model;
    const off = S.choices.filter((x) => !x.enabled);
    e.routeOff.replaceChildren(...off.map((x) => h('li', {}, h('strong', { text: x.label }), `: ${x.reason}`)));
    e.routeOffWrap.hidden = off.length === 0;
    e.routeWarn.textContent = c && c.warn ? c.warn : '';
    e.routeInfo.textContent = S.route ? `이 질문은 ${routeLabelText()} 경로로 보냅니다.` : `기본 경로로 보냅니다: ${defaultRouteDetail(S.prov)}.`;
  }

  // ------------------------------------------------------------------ 그리기: 입력창
  function buildComposer() {
    const e = S.els;
    e.route = h('select', { id: 'pg-route', class: 'pg-input', 'aria-describedby': 'pg-route-info pg-route-cache' });
    e.model = h('select', { id: 'pg-model', class: 'pg-input', 'aria-label': '모델' });
    e.route.addEventListener('change', () => {
      const sel = routeSelection(S.choices, e.route.value, null);
      S.route = sel.route; S.model = sel.model;
      renderRoute(); renderComposer();
    });
    e.model.addEventListener('change', () => { S.model = e.model.value === '' ? null : e.model.value; renderRoute(); });
    e.routeInfo = h('p', { class: 'pg-hint', id: 'pg-route-info' });
    e.routeWarn = h('p', { class: 'pg-problem', role: 'status' });
    e.routeOff = h('ul', { class: 'pg-off' });
    e.routeOffWrap = h('details', { class: 'pg-off-wrap' }, h('summary', { text: '고를 수 없는 경로와 사유' }), e.routeOff);
    const routeBox = h('div', { class: 'pg-route' },
      h('div', { class: 'pg-route-row' }, field('실행 경로', e.route, 'pg-route'), field('모델', e.model, 'pg-model')),
      e.routeInfo, e.routeWarn,
      h('p', { class: 'pg-hint', id: 'pg-route-cache', text: '경로를 지정한 질문은 답 캐시를 읽거나 쓰지 않습니다.' }), e.routeOffWrap);

    e.intent = h('div', { class: 'seg pg-intent', role: 'radiogroup', 'aria-label': '질문 유형' },
      INTENTS.map(([k, label]) => h('button', { type: 'button', class: 'seg-btn', role: 'radio', 'data-intent': k, 'aria-checked': 'false', tabindex: '-1', text: label })));
    e.intent.addEventListener('click', (ev) => {
      const b = ev.target.closest('[data-intent]');
      if (b) { S.intent = b.getAttribute('data-intent'); renderComposer(); }
    });
    e.intent.addEventListener('keydown', (ev) => {
      if (ev.key !== 'ArrowLeft' && ev.key !== 'ArrowRight') return;
      const i = INTENTS.findIndex((x) => x[0] === S.intent);
      const n = INTENTS[(i + (ev.key === 'ArrowRight' ? 1 : INTENTS.length - 1)) % INTENTS.length][0];
      S.intent = n; renderComposer();
      const b = e.intent.querySelector(`[data-intent="${n}"]`);
      if (b) b.focus();
      ev.preventDefault();
    });
    e.text = h('input', { type: 'text', id: 'pg-text', class: 'pg-input pg-text', autocomplete: 'off', spellcheck: 'false', 'aria-label': '질문', 'aria-describedby': 'pg-count pg-note', placeholder: '게임 질문을 한 줄로 입력하세요' });
    e.text.addEventListener('input', renderComposer);
    e.count = h('span', { class: 'pg-count', id: 'pg-count' });
    e.send = h('button', { type: 'submit', class: 'btn pg-send', 'aria-disabled': 'true' }, '보내기');
    e.cancel = h('button', { type: 'button', class: 'btn btn-ghost', hidden: true, on: { click: () => { S.confirmCancel = true; renderComposer(); const b = S.els.confirmYes; if (b) b.focus(); } } }, '취소');
    e.fresh = h('button', { type: 'button', class: 'btn btn-ghost', title: '새 대화를 시작합니다. 앞 질문은 맥락으로 붙지 않습니다.', on: { click: () => {
      S.session = null; S.selected = null; S.confirmCancel = false; renderAll(); e.text.focus();
    } } }, '새 대화');
    e.confirmYes = h('button', { type: 'button', class: 'btn', on: { click: cancel } }, '취소하기');
    e.confirmNo = h('button', { type: 'button', class: 'btn btn-ghost', on: { click: () => { S.confirmCancel = false; renderComposer(); e.text.focus(); } } }, '계속 기다리기');
    e.confirm = h('div', { class: 'pg-confirm', role: 'alertdialog', 'aria-label': '질문 취소 확인', hidden: true },
      h('span', { text: '진행 중인 질문을 취소할까요? 이미 시작한 조사는 끝날 때까지 돌고 결과는 보이지 않습니다.' }), e.confirmYes, e.confirmNo);
    e.note = h('p', { class: 'pg-note', id: 'pg-note', role: 'status' });
    e.sessionSel = h('select', { id: 'pg-session', class: 'pg-input pg-session', 'aria-label': '대화 이력' });
    e.sessionSel.addEventListener('change', () => {
      S.session = e.sessionSel.value === '' ? null : e.sessionSel.value;
      S.selected = null; S.confirmCancel = false; renderAll();
    });
    e.ctxEcho = h('p', { class: 'pg-ctx-echo', 'aria-live': 'off' });
    const form = h('form', { class: 'pg-compose', 'aria-label': '질문 보내기', novalidate: true },
      routeBox,
      h('div', { class: 'pg-row pg-intent-row' }, e.intent, e.sessionSel),
      e.ctxEcho,
      h('div', { class: 'pg-row pg-input-row' }, e.text, e.count),
      h('div', { class: 'pg-row' }, e.send, e.cancel, e.fresh),
      e.confirm, e.note);
    form.addEventListener('submit', (ev) => { ev.preventDefault(); submit(); });
    return form;
  }
  function renderSessions() {
    const e = S.els;
    if (!e.sessionSel) return;
    const known = new Map(S.sessions.map((s) => [s.session, s]));
    for (const t of S.turns) if (t.session && !known.has(t.session)) known.set(t.session, { session: t.session, turns: S.turns.filter((x) => x.session === t.session).length });
    const list = [...known.values()];
    e.sessionSel.replaceChildren(h('option', { value: '', text: '새 대화(다음 질문에서 만듭니다)' }),
      ...list.map((s) => h('option', { value: s.session, text: `${s.session} · 질문 ${num(s.turns) || 0}개` })));
    e.sessionSel.value = S.session && known.has(S.session) ? S.session : '';
  }
  function renderComposer() {
    const e = S.els;
    if (!e.send) return;
    for (const b of e.intent.children) b.setAttribute('aria-checked', String(b.getAttribute('data-intent') === S.intent)), b.setAttribute('tabindex', b.getAttribute('data-intent') === S.intent ? '0' : '-1');
    const ask = S.intent === 'ask';
    e.text.disabled = !ask || S.capsStatus === 404;
    e.text.placeholder = ask ? '게임 질문을 한 줄로 입력하세요' : '이 유형은 질문 글이 필요 없습니다. 가정 캐릭터 기준으로 바로 보냅니다.';
    e.text.maxLength = textMax();
    const len = str(e.text.value).length;
    e.count.textContent = ask ? `${len}/${textMax()}` : '';
    e.count.classList.toggle('pg-count-over', len > textMax());
    e.ctxEcho.textContent = ctxLabel(S.ctx);
    const active = activeTurn();
    e.send.setAttribute('aria-disabled', String(!canSend()));
    e.send.textContent = S.sending ? '보내는 중' : '보내기';
    e.cancel.hidden = !active;
    e.confirm.hidden = !(active && S.confirmCancel);
    e.text.setAttribute('aria-busy', String(!!active));
    renderSessions();
    renderRoute();
    renderNote();
  }
  function renderNote() {
    const e = S.els;
    if (!e.note) return;
    const text = S.note || (currentBlockQuiet());
    e.note.textContent = text;
    e.note.className = `pg-note${S.note && S.noteKind ? ` pg-note-${S.noteKind}` : (text ? ' pg-note-warn' : '')}`;
  }
  // 막힌 사유는 눌러 보지 않아도 바로 보인다(질문 글이 비어 있는 경우는 사유가 없다)
  function currentBlockQuiet() { try { return currentBlock(); } catch (_) { return ''; } }

  // ------------------------------------------------------------------ 그리기: 대화 목록
  function chip(text, cls, title) { return h('span', { class: `chip ${cls || ''}`.trim(), title }, text); }
  const CONF = { high: ['● 신뢰 높음', 'conf-high'], mid: ['◐ 신뢰 보통', 'conf-mid'], low: ['○ 신뢰 낮음', 'conf-low'] };
  const STATUS = { queued: '… 접수', running: '↻ 진행 중', part: '◑ 빠른 답 전달', done: '✓ 완료', error: '✕ 오류' };
  function renderTurn(t) {
    const old = S.turnEls.get(t.qid);
    if (!old) return;
    const rec = turnRec(t);
    const ents = t.detail && t.detail.entities;
    const active = turnActive(t);
    const lines = arr(rec.lines);
    const sel = selectedTurn() === t;
    const suppressed = t.cancel === 'suppressed';
    old.classList.toggle('pg-turn-sel', sel);
    const chips = h('div', { class: 'chips' },
      chip('playground', 'pg-badge', 'playground 화면에서 보낸 질문입니다(게임 정보가 아닌 가정 캐릭터).'),
      h('code', { class: 'pg-qid', text: t.qid }),
      suppressed ? chip('취소됨', 'st st-error') : chip(STATUS[t.status] || str(t.status), `st st-${t.status}`),
      !active && !suppressed && CONF[rec.conf] ? chip(CONF[rec.conf][0], `conf ${CONF[rec.conf][1]}`) : null,
      !active && rec.demoted ? chip('⇩ 신뢰도 강등', 'demoted') : null,
      rec.cached ? chip('답 캐시 적중', 'cache') : null);
    const kids = [
      chips,
      h('p', { class: 'pg-bubble pg-bubble-q' }, h('span', { class: 'pg-intent-tag', text: INTENTS.find((x) => x[0] === t.intent)?.[1] || t.intent }), t.question ? ` ${t.question}` : ' (질문 글 없음, 가정 캐릭터 기준)'),
      h('p', { class: 'pg-ctxline', text: t.ctxLabel }),
      h('p', { class: 'pg-ctxline', text: `경로: ${t.routeText || '기본 경로'}` }),
    ];
    const ans = h('div', { class: 'pg-bubble pg-bubble-a' });
    if (active) {
      const p = t.progress;
      ans.appendChild(h('p', { class: 'pg-prog', 'aria-hidden': 'true' }, `${stageName(t.stage)}${p && p.label ? ` · ${p.label}` : ''}`,
        t.facts.length ? h('span', { class: 'pg-facts', text: ` · 확인된 사실 ${t.facts.length}개` }) : null));
      if (t.facts.length) ans.appendChild(h('ul', { class: 'pg-fact-list', 'aria-hidden': 'true' }, t.facts.slice(-3).map((f) => h('li', { text: f }))));
      const tl = Object.entries(t.tools || {}).filter(([, n]) => n > 0).map(([k, n]) => `${toolLabel(k)} ${n}`);
      if (tl.length) ans.appendChild(h('p', { class: 'pg-meta', 'aria-hidden': 'true', text: `도구 호출: ${tl.join(', ')}` }));
    }
    if (t.cancel) ans.appendChild(h('p', { class: 'pg-cancel-note', text: cancelText(t.cancel) }));
    if (!suppressed) {
      if (lines.length && (!active || rec.lines)) ans.appendChild(h('ul', { class: 'pg-lines' }, lines.map((l) => h('li', { text: lineText(l, ents) }))));
      const head = str(rec.headline);
      if (head && !active) ans.appendChild(h('p', { class: 'pg-headline' }, h('strong', { text: '한 줄 요약 ' }), lineText(head, ents)));
      if (noToolAnswer(t)) ans.appendChild(h('p', { class: 'pg-notool', text: '도구를 쓰지 않은 답(신뢰 낮음으로 표시)입니다. 조회 결과가 아니라 모델의 기억일 수 있습니다.' }));
      if (t.status === 'error' && t.err && t.cancel !== 'skipped') ans.appendChild(h('p', { class: 'pg-err', role: 'alert', text: recErrorText(t.err) }));
      else if (t.status === 'error' && t.cancel === 'skipped') ans.appendChild(h('p', { class: 'pg-err', text: recErrorText('giveup') }));
    }
    if (!active && (t.detail || t.sum)) {
      const m = [];
      if (num(rec.ms) !== null) m.push(`걸린 시간 ${fmtMs(rec.ms)}`);
      m.push(`비용 ${fmtCost(rec)}`);
      const tt = toolTotal(rec);
      m.push(`도구 호출 ${tt}회`);
      ans.appendChild(h('p', { class: 'pg-meta', text: m.join(' · ') }));
    }
    kids.push(ans);
    const acts = h('div', { class: 'pg-acts' },
      h('button', { type: 'button', class: 'btn btn-ghost btn-sm', 'aria-pressed': String(sel && S.traceOpen), on: { click: () => { S.selected = t.qid; S.traceOpen = true; renderAll(); } } }, '트레이스 보기'),
      isFinal(t.status) ? h('a', { class: 'btn btn-ghost btn-sm pg-link', href: `?view=report&qid=${encodeURIComponent(t.qid)}`, target: '_blank', rel: 'noopener' }, '질문 상세에서 보기') : null,
      isFinal(t.status) ? h('button', { type: 'button', class: 'btn btn-ghost btn-sm', title: '같은 질문과 가정 캐릭터를 입력창에 되돌립니다. 실행 경로를 바꿔 다시 보낼 수 있습니다.', on: { click: () => reask(t) } }, '이 질문으로 다시 묻기') : null);
    kids.push(acts);
    old.replaceChildren(...kids);
    announce(t);
    scrollLog();
  }
  function announce(t) {
    const key = `${t.qid}:${t.stage}:${t.status}`;
    if (S.announced.get(t.qid) === key) return;
    S.announced.set(t.qid, key);
    S.els.sr.textContent = isFinal(t.status) ? `${t.qid} ${STATUS[t.status] || t.status}` : `${t.qid} ${stageName(t.stage)}`;
  }
  function reask(t) {
    S.ctx = { ...(t.ctx || ctxDefaults()) };
    S.intent = t.intent || 'ask';
    const e = S.els;
    e.race.value = S.ctx.race; e.faction.value = S.ctx.faction; e.klass.value = S.ctx.class;
    for (const k of ['level', 'zone', 'subzone', 'xp', 'spec']) e[k].value = S.ctx[k];
    e.text.value = t.question;
    e.ctxLabel.textContent = ctxLabel(S.ctx);
    renderComposer();
    e.text.focus();
  }
  function scrollLog() {
    const l = S.els.log;
    if (l) l.scrollTop = l.scrollHeight;
  }
  function renderLog() {
    const e = S.els;
    const list = sessionTurns();
    S.turnEls = new Map();
    const items = list.map((t) => {
      const art = h('article', { class: 'pg-turn', 'aria-label': `질문 ${t.qid}` });
      S.turnEls.set(t.qid, art);
      return art;
    });
    e.log.replaceChildren(...(items.length ? items : [h('p', { class: 'empty pg-empty' },
      S.session ? '이 화면에 남은 질문이 없습니다. 같은 대화로 이어서 물을 수 있습니다.' : '질문을 보내면 이곳에 답이 보입니다. 가정 캐릭터는 왼쪽에서 바꿉니다.')]));
    for (const t of list) renderTurn(t);
    scrollLog();
  }

  // ------------------------------------------------------------------ 그리기: 트레이스
  function dl(rows) {
    return h('dl', { class: 'pg-dl' }, rows.flatMap(([k, v]) => [h('dt', { text: k }), h('dd', { text: v })]));
  }
  function renderTrace() {
    const e = S.els;
    if (!e.trace) return;
    e.trace.hidden = !S.traceOpen;
    e.traceToggle.setAttribute('aria-expanded', String(S.traceOpen));
    e.traceToggle.textContent = S.traceOpen ? '트레이스 접기' : '트레이스 펴기';
    e.cols.classList.toggle('pg-cols-nt', !S.traceOpen);
    if (!S.traceOpen) return;
    const t = selectedTurn();
    if (!t) { e.traceBody.replaceChildren(h('p', { class: 'empty', text: '질문을 보내면 단계, 도구 호출, 프롬프트 요약이 보입니다.' })); return; }
    const rec = turnRec(t);
    const kids = [h('p', { class: 'pg-hint' }, h('code', { text: t.qid }), ` · ${STATUS[t.status] || t.status}`)];
    const stages = stageBars(t.detail);
    if (stages.length) {
      const total = Math.max(0.1, ...stages.map((s) => s.t + s.dur));
      kids.push(h('h4', { class: 'pg-h2', text: '단계' }),
        h('ol', { class: 'pg-stages' }, stages.map((s) => h('li', {}, h('span', { class: 'pg-st-name', text: s.name }),
          h('progress', { max: String(total), value: String(s.dur), 'aria-label': `${s.name} ${fmtSec(s.dur)}` }), h('span', { class: 'pg-st-t', text: `${fmtSec(s.t)} 시점` })))));
      const marks = markRows(t.detail);
      if (marks.length) kids.push(h('p', { class: 'pg-hint', text: marks.map((m) => `${m.name} ${fmtSec(m.t)}`).join(' · ') }));
    } else {
      kids.push(h('h4', { class: 'pg-h2', text: '단계' }), h('p', { class: 'pg-hint', text: `${stageName(t.stage)}${t.progress && t.progress.label ? ` · ${t.progress.label}` : ''} (끝나면 구간별 시간이 보입니다)` }));
    }
    const calls = callRows(t.detail);
    kids.push(h('h4', { class: 'pg-h2', text: '도구 호출' }));
    if (calls.length) {
      kids.push(h('div', { class: 'table-wrap pg-table-wrap' }, h('table', { class: 'pg-table' },
        h('caption', { class: 'pg-sr-only', text: '도구 호출 목록' }),
        h('thead', {}, h('tr', {}, ['도구', '시작', '끝', '결과', '크기'].map((c) => h('th', { scope: 'col', text: c })))),
        h('tbody', {}, calls.map((c) => h('tr', {}, h('td', { title: c.full, text: `${c.name}${c.prefetch ? ' (사전 조회)' : ''}` }),
          h('td', { class: 'num', text: fmtSec(c.t0) }), h('td', { class: 'num', text: fmtSec(c.t1) }), h('td', { text: c.state }),
          h('td', { class: 'num', text: c.bytes === null ? '-' : `${c.bytes}B` })))))));
    } else {
      kids.push(h('p', { class: 'pg-hint', text: isFinal(t.status) ? '이 질문에서 도구를 부르지 않았습니다.' : '아직 부른 도구가 없습니다.' }));
    }
    kids.push(h('h4', { class: 'pg-h2', text: '프롬프트 요약' }));
    const pr = t.tracePrompt;
    if (pr) {
      kids.push(dl([['길이', `${pr.len}자`], ['해시', str(pr.sha12)], ['범주', arr(pr.categories).join(', ') || '-'], ['모드', str(pr.mode) || '-'],
        ['시스템 프롬프트 해시', str(pr.system_sha12)], ['붙은 도구', arr(pr.tools).map(toolLabel).join(', ') || '-']]),
      h('pre', { class: 'pg-pre', text: str(pr.head) }));
    } else {
      kids.push(h('p', { class: 'pg-hint', text: '프롬프트 요약이 아직 없습니다.' }));
    }
    kids.push(h('h4', { class: 'pg-h2', text: '토큰과 비용' }), dl(usageRows(rec)));
    const raw = S.raw[t.qid];
    const evs = raw ? arr(raw.events) : t.trace;
    const det = h('details', { class: 'pg-raw', open: S.rawOpen ? true : null });
    det.addEventListener('toggle', () => { S.rawOpen = det.open; });
    det.appendChild(h('summary', { text: `이벤트 ${evs.length}개(비밀 값과 경로는 가려서 보입니다)` }));
    det.appendChild(h('div', { class: 'pg-row' }, h('button', { type: 'button', class: 'btn btn-ghost btn-sm', on: { click: () => loadTrace(t.qid, true) } }, raw ? '원시 본문 다시 읽기' : '원시 본문 읽기')));
    det.appendChild(h('ol', { class: 'pg-events' }, evs.map((ev) => h('li', {}, h('span', { class: 'pg-ev-line', text: eventLine(ev) }),
      ['input', 'body', 'text'].filter((k) => ev[k]).map((k) => h('pre', { class: 'pg-pre', text: `${k}: ${ev[k]}` }))))));
    if (t.traceTruncated || (raw && raw.truncated)) det.appendChild(h('p', { class: 'pg-hint', text: '이벤트가 많거나 길어서 일부를 잘랐습니다.' }));
    kids.push(h('h4', { class: 'pg-h2', text: '원시 이벤트' }), det);
    e.traceBody.replaceChildren(...kids);
  }

  // ------------------------------------------------------------------ 조립
  function renderAll() {
    renderHead(); renderComposer(); renderLog(); renderTrace(); renderNote();
  }
  function build(body) {
    const e = S.els;
    e.exec = h('span', { class: 'pg-exec' });
    e.fake = h('span', { class: 'badge badge-warn pg-fake', hidden: true, text: '가짜 실행기' });
    e.queue = h('span', { class: 'meta pg-queue' });
    e.tools = h('div', { class: 'pg-tools' });
    e.setupText = h('span', { class: 'pg-banner-text' });
    e.setup = h('div', { class: 'pg-banner pg-banner-warn', role: 'status', hidden: true }, e.setupText, h('a', { class: 'btn btn-sm', href: '?view=providers' }, '모델 선택으로'));
    e.nosvc = h('div', { class: 'pg-banner pg-banner-warn', role: 'alert', hidden: true }, h('span', { class: 'pg-banner-text', text: '이 서비스에는 playground 가 없습니다. 서비스를 새 버전으로 바꾼 뒤 다시 여세요.' }));
    e.head = h('header', { class: 'pg-head' }, h('div', { class: 'pg-head-row' }, e.exec, e.fake, e.queue), e.tools, e.setup, e.nosvc);
    e.sr = h('p', { class: 'pg-sr-only', role: 'status', 'aria-live': 'polite' });
    e.log = h('div', { class: 'pg-log', role: 'log', 'aria-live': 'polite', 'aria-label': '질문과 답', tabindex: '0' });
    e.traceToggle = h('button', { type: 'button', class: 'btn btn-ghost btn-sm', 'aria-expanded': 'true', 'aria-controls': 'pg-trace', on: { click: () => { S.traceOpen = !S.traceOpen; renderTrace(); } } });
    e.traceBody = h('div', { class: 'pg-trace-body' });
    e.trace = h('aside', { class: 'pg-trace pg-box', id: 'pg-trace', 'aria-label': '트레이스' }, h('h3', { class: 'pg-h', text: '트레이스' }), e.traceBody);
    const left = h('div', { class: 'pg-left' }, buildContext(), buildOptions());
    const chat = h('div', { class: 'pg-chat' }, buildComposer(), e.log);
    e.cols = h('div', { class: 'pg-cols' }, left, chat, e.trace);
    const root = h('div', { class: 'pg-root' }, e.head, h('div', { class: 'pg-trace-switch' }, e.traceToggle), e.cols, e.sr);
    root.addEventListener('keydown', (ev) => {
      if (ev.key !== 'Escape') return;
      if (S.confirmCancel) { S.confirmCancel = false; renderComposer(); S.els.text.focus(); ev.preventDefault(); return; }
      if (activeTurn()) { S.confirmCancel = true; renderComposer(); S.els.confirmYes.focus(); ev.preventDefault(); }
    });
    body.replaceChildren(root);
    S.root = root;
  }

  window.WaskDash.registerView('playground', (body) => {
    build(body);
    renderAll();
    for (const name of ['query', 'stage', 'progress', 'answer', 'pg_trace']) window.WaskDash.onSse(name, onEvent(name));
    window.WaskDash.onSse('state', onState);
    refreshAll();
    setInterval(() => { if (!document.hidden) { loadProviders().then(() => { renderRoute(); renderHead(); renderComposer(); }); loadCaps().then(renderHead); } }, REFRESH_MS);
    setInterval(() => {
      for (const t of S.turns) if (turnActive(t) && Date.now() / 1000 - t.t0 > POLL_MS / 1000) fetchDetailPoll(t);
    }, POLL_MS);
    document.addEventListener('visibilitychange', () => { if (!document.hidden) refreshAll(); });
  });
  // SSE 를 놓쳤을 때의 보충: 진행 중인 질문의 기록이 끝났으면 가져온다
  async function fetchDetailPoll(t) {
    try {
      const r = await jget(`/api/query/${encodeURIComponent(t.qid)}`);
      if (r.ok && r.data && isFinal(r.data.status)) { t.detail = r.data; t.status = r.data.status; if (r.data.err) t.err = str(r.data.err); flushSoon(t.qid); }
    } catch (_) { /* 다음 간격에 다시 */ }
  }
})();
